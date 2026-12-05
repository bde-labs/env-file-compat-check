from typing import Dict, List, Optional, Tuple

from .model import BLANKS, BS, NAME_CHARS, NAME_START, REJECTED, RUNS, UNSET, VALUE, Item, label_key

SYNTAX = ";&|<>()"


def read_name(t: str, i: int) -> Tuple[str, int]:
    j = i
    while j < len(t) and t[j] in NAME_CHARS and (j > i or t[j] in NAME_START):
        j += 1
    return t[i:j], j


def dollar(t: str, q: int, env: Dict[str, str]) -> Tuple[str, int]:
    if t[q + 1:q + 2] == "{":
        end = t.find("}", q)
        name, stop = read_name(t, q + 2)
        if end > 0 and name != "" and stop == end:
            return env.get(name, ""), end + 1
        return "$", q + 1
    name, stop = read_name(t, q + 1)
    return (env.get(name, ""), stop) if name != "" else ("$", q + 1)


def read_word(t: str, q: int, env: Dict[str, str]) -> Tuple[Optional[str], int, str]:
    """Value word of NAME=word; returns (value, next index, problem) where problem is runs-command or rejected text."""
    buf: List[str] = []
    n = len(t)
    while q < n and t[q] not in BLANKS + chr(10):
        c = t[q]
        if c == "'":
            end = t.find("'", q + 1)
            if end < 0:
                return None, n, "unexpected end of file while looking for a matching quote"
            buf.append(t[q + 1:end])
            q = end + 1
        elif c == chr(34):
            q += 1
            while True:
                if q >= n:
                    return None, n, "unexpected end of file while looking for a matching quote"
                d = t[q]
                if d == chr(34):
                    q += 1
                    break
                if d == BS and t[q + 1:q + 2] != "" and t[q + 1] in "$`" + chr(34) + BS + chr(10):
                    buf.append("" if t[q + 1] == chr(10) else t[q + 1])
                    q += 2
                elif d == "`" or t.startswith("$(", q):
                    return None, q, RUNS
                elif d == "$":
                    text, q = dollar(t, q, env)
                    buf.append(text)
                else:
                    buf.append(d)
                    q += 1
        elif c == BS and q + 1 < n:
            buf.append("" if t[q + 1] == chr(10) else t[q + 1])
            q += 2
        elif c == "`" or c in SYNTAX or t.startswith("$(", q):
            return None, q, RUNS
        elif c == "$":
            text, q = dollar(t, q, env)
            buf.append(text)
        else:
            buf.append(c)
            q += 1
    return "".join(buf), q, ""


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
        if name == "" or t[q:q + 1] != "=":
            if exported and name != "" and t[q:eol].strip(BLANKS) == "":
                items.append(Item(line, name, UNSET, "", ""))
                pos, line = eol + 1, line + 1
                continue
            problem = RUNS
        else:
            value, q, problem = read_word(t, q + 1, env)
            stop = t.find(chr(10), q) if problem != RUNS or t.find(chr(10), q) >= 0 else n
            stop = n if stop < 0 else stop
            rest = t[q:stop].lstrip(BLANKS) if not problem else ""
            if not problem and rest != "" and not rest.startswith("#"):
                problem = RUNS
        if problem == RUNS:
            items.append(Item(line, label_key(raw), RUNS, "", ""))
        elif problem or value is None:
            items.append(Item(line, name, REJECTED, "", problem))
        else:
            env[name] = value
            items.append(Item(line, name, VALUE, value, ""))
        line += t.count(chr(10), pos, stop) + 1
        pos = stop + 1
    return items
