from typing import Dict, List, Optional, Tuple

from .model import BLANKS, BS, INHERITS, NAME_CHARS, NAME_START, REJECTED, VALUE, Item, label_key

KEY_CHARS = NAME_CHARS + ".-"
ESCAPES = {"n": chr(10), "r": chr(13), "t": chr(9), BS: BS, chr(34): chr(34), "$": "$"}


def expand(text: str, env: Dict[str, str], escapes: bool) -> Optional[str]:
    """Compose interpolation against earlier keys of the file; None when a required variable is missing."""
    out: List[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if escapes and c == BS and text[i + 1:i + 2] in ESCAPES:
            out.append(ESCAPES[text[i + 1]])
            i += 2
        elif c == "$" and text[i + 1:i + 2] == "$":
            out.append("$")
            i += 2
        elif c == "$" and text[i + 1:i + 2] == "{" and "}" in text[i:]:
            end = text.index("}", i)
            inner = text[i + 2:end]
            j = 0
            while j < len(inner) and inner[j] in NAME_CHARS and (j > 0 or inner[0] in NAME_START):
                j += 1
            name, op, word = inner[:j], "", inner[j:]
            for candidate in (":-", ":?", ":+", "-", "?", "+"):
                if word.startswith(candidate):
                    op, word = candidate, word[len(candidate):]
                    break
            if name == "" or (op == "" and word != ""):
                out.append(text[i:end + 1])
            else:
                have, filled = name in env, env.get(name, "") != ""
                missing = not (filled if op.startswith(":") else have)
                if op.endswith("?") and missing:
                    return None
                if op.endswith("-"):
                    out.append(word if missing else env[name])
                elif op.endswith("+"):
                    out.append("" if missing else word)
                else:
                    out.append(env.get(name, ""))
            i = end + 1
        elif c == "$" and text[i + 1:i + 2] != "" and text[i + 1] in NAME_START:
            j = i + 1
            while j < len(text) and text[j] in NAME_CHARS:
                j += 1
            out.append(env.get(text[i + 1:j], ""))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def read_double(t: str, start: int) -> int:
    j = start
    while j < len(t):
        if t[j] == BS:
            j += 2
        elif t[j] == chr(34):
            return j
        else:
            j += 1
    return -1


def key_of(body: str) -> Tuple[str, str]:
    if body.startswith("export") and body[6:7] in (" ", chr(9)):
        body = body[6:].lstrip(BLANKS)
    i = 0
    while i < len(body) and body[i] in KEY_CHARS:
        i += 1
    return body[:i], body[i:]


def parse_compose(text: str) -> List[Item]:
    """docker compose .env syntax (compose-go dotenv parser)."""
    t = text.replace(chr(13) + chr(10), chr(10))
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
        key, rest = key_of(body)
        rest = rest.lstrip(BLANKS)
        reject = ""
        if key == "":
            reject = "invalid character in the variable name"
        elif rest == "" or rest.startswith("#"):
            items.append(Item(line, key, INHERITS, "", ""))
            pos, line = eol + 1, line + 1
            continue
        elif rest[0] not in "=:":
            reject = "unexpected character after the variable name"
        if reject:
            items.append(Item(line, label_key(raw), REJECTED, "", reject))
            pos, line = eol + 1, line + 1
            continue
        part = rest[1:].lstrip(BLANKS)
        start = pos + len(raw) - len(part)
        value: Optional[str]
        stop = eol
        if part.startswith("'") or part.startswith(chr(34)):
            end = t.find("'", start + 1) if part[0] == "'" else read_double(t, start + 1)
            if end < 0:
                end_line = line + t.count(chr(10), pos, n)
                items.append(Item(line, key, REJECTED, "", "unterminated quoted value", end_line))
                break
            inner = t[start + 1:end]
            value = inner if part[0] == "'" else expand(inner, env, True)
            stop = t.find(chr(10), end)
            stop = n if stop < 0 else stop
        else:
            cut = len(part)
            for k, ch in enumerate(part):
                if ch == "#" and (k == 0 or part[k - 1] in BLANKS):
                    cut = k
                    break
            value = expand(part[:cut].strip(BLANKS), env, False)
        end_line = line + t.count(chr(10), pos, stop)
        if value is None:
            items.append(Item(line, key, REJECTED, "", "required variable is missing a value", end_line))
        else:
            env[key] = value
            items.append(Item(line, key, VALUE, value, "", end_line))
        line = end_line + 1
        pos = stop + 1
    return items
