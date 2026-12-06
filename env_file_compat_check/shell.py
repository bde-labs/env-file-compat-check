from typing import Dict, List, Optional, Tuple

from .model import BLANKS, BS, NAME_CHARS, NAME_START, REJECTED, RUNS, UNSET, VALUE, Item, label_key

SYNTAX = ";&|<>()"


MAX_EXPANSION_DEPTH = 32
PARAM_OPS = (":-", ":=", ":?", ":+", "-", "=", "?", "+")


def read_name(t: str, i: int) -> Tuple[str, int]:
    j = i
    while j < len(t) and t[j] in NAME_CHARS and (j > i or t[j] in NAME_START):
        j += 1
    return t[i:j], j


def skip_backtick(t: str, q: int) -> Tuple[int, str]:
    n = len(t)
    q += 1
    while q < n:
        if t[q] == BS and q + 1 < n:
            q += 2
        elif t[q] == "`":
            return q + 1, ""
        else:
            q += 1
    return n, "unterminated command substitution"


def skip_cmd_sub(
    t: str,
    q: int,
    env: Dict[str, str],
    assigned: List[Tuple[str, str]],
    depth: int,
) -> Tuple[int, str]:
    if depth > MAX_EXPANSION_DEPTH:
        return len(t), "unsupported parameter expansion"
    n = len(t)
    q += 2
    parens = 1
    while q < n:
        c = t[q]
        if c == BS and q + 1 < n:
            q += 2
        elif c == "'":
            end = t.find("'", q + 1)
            if end < 0:
                return n, "unexpected end of file while looking for a matching quote"
            q = end + 1
        elif c == chr(34):
            _, q, problem = read_double_span(t, q + 1, env, False, assigned, depth, False)
            if problem:
                return q, problem
        elif c == "`":
            q, problem = skip_backtick(t, q)
            if problem:
                return q, problem
        elif t.startswith("$(", q):
            q, problem = skip_cmd_sub(t, q, env, assigned, depth + 1)
            if problem:
                return q, problem
        elif t.startswith("${", q):
            _, q, problem = dollar(t, q, env, False, False, assigned, depth + 1, False)
            if problem:
                return q, problem
        elif c == "(":
            parens += 1
            q += 1
        elif c == ")":
            parens -= 1
            q += 1
            if parens == 0:
                return q, ""
        elif c == "#" and (q == 0 or t[q - 1] in BLANKS + chr(10) + ";|&("):
            eol = t.find(chr(10), q)
            q = n if eol < 0 else eol + 1
        else:
            q += 1
    return n, "unterminated command substitution"


def read_double_span(
    t: str,
    q: int,
    env: Dict[str, str],
    evaluate: bool,
    assigned: List[Tuple[str, str]],
    depth: int,
    check_runs: bool = True,
) -> Tuple[Optional[str], int, str]:
    buf: List[str] = []
    n = len(t)
    while True:
        if q >= n:
            return None, n, "unexpected end of file while looking for a matching quote"
        d = t[q]
        if d == chr(34):
            return ("".join(buf) if evaluate else ""), q + 1, ""
        if d == BS and t[q + 1:q + 2] != "" and t[q + 1] in "$`" + chr(34) + BS + chr(10):
            if evaluate:
                buf.append("" if t[q + 1] == chr(10) else t[q + 1])
            q += 2
        elif d == "`" or t.startswith("$(", q):
            if check_runs:
                return None, q, RUNS
            if d == "`":
                q, problem = skip_backtick(t, q)
            else:
                q, problem = skip_cmd_sub(t, q, env, assigned, depth + 1)
            if problem:
                return None, q, problem
        elif d == "$":
            text, q, problem = dollar(t, q, env, True, evaluate, assigned, depth + 1, check_runs)
            if problem:
                return None, q, problem
            if evaluate and text is not None:
                buf.append(text)
        else:
            if evaluate:
                buf.append(d)
            q += 1


def read_braced_word(
    t: str,
    q: int,
    env: Dict[str, str],
    in_double: bool,
    evaluate: bool,
    assigned: List[Tuple[str, str]],
    depth: int,
    check_runs: bool = True,
) -> Tuple[Optional[str], int, str]:
    buf: List[str] = []
    n = len(t)
    while q < n:
        c = t[q]
        if c == "}":
            return ("".join(buf) if evaluate else ""), q + 1, ""
        if c == chr(34):
            text, q, problem = read_double_span(t, q + 1, env, evaluate, assigned, depth, check_runs)
            if problem:
                return None, q, problem
            if evaluate and text is not None:
                buf.append(text)
        elif not in_double and c == "'":
            end = t.find("'", q + 1)
            if end < 0:
                return None, n, "unexpected end of file while looking for a matching quote"
            if evaluate:
                buf.append(t[q + 1:end])
            q = end + 1
        elif c == BS and q + 1 < n:
            if not in_double or t[q + 1] in "$`" + chr(34) + BS + "}" + chr(10):
                if evaluate:
                    buf.append("" if t[q + 1] == chr(10) else t[q + 1])
                q += 2
            else:
                if evaluate:
                    buf.append(c)
                q += 1
        elif c == "`" or t.startswith("$(", q):
            if check_runs:
                return None, q, RUNS
            if c == "`":
                q, problem = skip_backtick(t, q)
            else:
                q, problem = skip_cmd_sub(t, q, env, assigned, depth + 1)
            if problem:
                return None, q, problem
        elif c == "$":
            text, q, problem = dollar(t, q, env, in_double, evaluate, assigned, depth + 1, check_runs)
            if problem:
                return None, q, problem
            if evaluate and text is not None:
                buf.append(text)
        else:
            if evaluate:
                buf.append(c)
            q += 1
    return None, n, "unterminated parameter expansion"


def dollar(
    t: str,
    q: int,
    env: Dict[str, str],
    in_double: bool = False,
    evaluate: bool = True,
    assigned: Optional[List[Tuple[str, str]]] = None,
    depth: int = 0,
    check_runs: Optional[bool] = None,
) -> Tuple[Optional[str], int, str]:
    sink = assigned if assigned is not None else []
    detect_runs = evaluate if check_runs is None else check_runs
    if depth > MAX_EXPANSION_DEPTH:
        end = t.find("}", q + 2)
        return None, (end + 1 if end >= 0 else len(t)), "unsupported parameter expansion"
    if t[q + 1:q + 2] == "{":
        name, stop = read_name(t, q + 2)
        if name != "" and t[stop:stop + 1] == "}":
            return (env.get(name, "") if evaluate else ""), stop + 1, ""
        op = ""
        if name != "":
            for candidate in PARAM_OPS:
                if t.startswith(candidate, stop):
                    op = candidate
                    break
        if name != "" and op != "":
            have = name in env
            filled = env.get(name, "") != ""
            missing = not (filled if op.startswith(":") else have)
            use_word = (not missing) if op.endswith("+") else missing
            word_val, next_q, problem = read_braced_word(
                t, stop + len(op), env, in_double, evaluate and use_word, sink, depth, detect_runs and use_word
            )
            if problem:
                return None, next_q, problem
            if not evaluate:
                return "", next_q, ""
            if op.endswith("?"):
                if missing:
                    return None, next_q, "required variable is missing a value"
                return env.get(name, ""), next_q, ""
            if op.endswith("-"):
                return (word_val if missing else env.get(name, "")), next_q, ""
            if op.endswith("="):
                if missing:
                    val = word_val or ""
                    env[name] = val
                    sink.append((name, val))
                    return val, next_q, ""
                return env.get(name, ""), next_q, ""
            return (word_val if not missing else ""), next_q, ""
        _, next_q, problem = read_braced_word(t, q + 2, env, in_double, False, sink, depth, detect_runs)
        if problem:
            return None, next_q, problem
        if not evaluate:
            return "", next_q, ""
        return None, next_q, "unsupported parameter expansion"
    name, stop = read_name(t, q + 1)
    if name != "":
        return (env.get(name, "") if evaluate else ""), stop, ""
    return ("$" if evaluate else ""), q + 1, ""


def read_word(t: str, q: int, env: Dict[str, str]) -> Tuple[Optional[str], int, str, List[Tuple[str, str]]]:
    """Value word of NAME=word; returns (value, next index, problem, side-effect assignments)."""
    buf: List[str] = []
    assigned: List[Tuple[str, str]] = []
    work_env = dict(env)
    n = len(t)
    while q < n and t[q] not in BLANKS + chr(10):
        c = t[q]
        if c == "'":
            end = t.find("'", q + 1)
            if end < 0:
                return None, n, "unexpected end of file while looking for a matching quote", []
            buf.append(t[q + 1:end])
            q = end + 1
        elif c == chr(34):
            text, q, problem = read_double_span(t, q + 1, work_env, True, assigned, 0)
            if problem:
                return None, q, problem, []
            if text is not None:
                buf.append(text)
        elif c == BS and q + 1 < n:
            buf.append("" if t[q + 1] == chr(10) else t[q + 1])
            q += 2
        elif c == "`" or c in SYNTAX or t.startswith("$(", q):
            return None, q, RUNS, []
        elif c == "$":
            text, q, problem = dollar(t, q, work_env, False, True, assigned, 0)
            if problem:
                return None, q, problem, []
            if text is not None:
                buf.append(text)
        else:
            buf.append(c)
            q += 1
    return "".join(buf), q, "", assigned


def parse_sh(text: str) -> List[Item]:
    """set -a; . ./.env in a POSIX shell: only NAME=word lines are assignments, anything else runs."""
    t = text
    items: List[Item] = []
    env: Dict[str, str] = {}
    pos, line, n = 0, 1, len(t)
    while pos < n:
        eol = t.find(chr(10), pos)
        eol = n if eol < 0 else eol
        raw = t[pos:eol]
        body = raw.lstrip(BLANKS)
        if body == "" or body.startswith("#"):
            pos, line = eol + 1, line + 1
            continue
        p = pos + len(raw) - len(body)
        exported = t.startswith("export", p) and t[p + 6:p + 7] in (" ", chr(9))
        if exported:
            p += 6
            while t[p:p + 1] in (" ", chr(9)):
                p += 1
        name, q = read_name(t, p)
        stop, problem, value = eol, "", None
        assigned: List[Tuple[str, str]] = []
        if name == "" or t[q:q + 1] != "=":
            tail = t[q:eol].lstrip(BLANKS)
            if exported and name != "" and (tail == "" or tail.startswith("#")):
                if name not in env:
                    items.append(Item(line, name, UNSET, "", "", line))
                pos, line = eol + 1, line + 1
                continue
            problem = RUNS
        else:
            value, q, problem, assigned = read_word(t, q + 1, env)
            stop = t.find(chr(10), q) if problem != RUNS or t.find(chr(10), q) >= 0 else n
            stop = n if stop < 0 else stop
            rest = t[q:stop].lstrip(BLANKS) if not problem else ""
            if not problem and rest != "" and not rest.startswith("#"):
                problem = RUNS
        end_line = line + t.count(chr(10), pos, stop)
        if problem == RUNS:
            items.append(Item(line, label_key(raw), RUNS, "", "", end_line))
        elif problem or value is None:
            items.append(Item(line, name, REJECTED, "", problem, end_line))
        else:
            side_map: Dict[str, str] = {}
            for side_name, side_value in assigned:
                env[side_name] = side_value
                if side_name != name:
                    side_map[side_name] = side_value
            for side_name, side_value in side_map.items():
                items.append(Item(line, side_name, VALUE, side_value, "", end_line))
            env[name] = value
            items.append(Item(line, name, VALUE, value, "", end_line))
        line = end_line + 1
        pos = stop + 1
    return items
