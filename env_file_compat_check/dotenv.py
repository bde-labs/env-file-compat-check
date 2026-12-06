from typing import Dict, List, Tuple

from .model import BLANKS, BOM, BS, DROPPED, UNSET, VALUE, Item, label_key

DOUBLE = {"n": chr(10), "r": chr(13), "t": chr(9), "a": chr(7), "b": chr(8), "f": chr(12), "v": chr(11), BS: BS, "'": "'", chr(34): chr(34)}


def expand(text: str, env: Dict[str, str]) -> str:
    out: List[str] = []
    i = 0
    while i < len(text):
        end = text.find("}", i) if text.startswith("${", i) else -1
        name, sep, default = text[i + 2:end].partition(":-") if end > 0 else ("", "", "")
        if end > 0 and ":" not in name:
            if name in env:
                out.append(env[name])
            else:
                out.append(default if sep != "" else "")
            i = end + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def decode_double(raw: str) -> str:
    out: List[str] = []
    i = 0
    while i < len(raw):
        if raw[i] == BS and raw[i + 1:i + 2] in DOUBLE and raw[i + 1:i + 2] != "":
            out.append(DOUBLE[raw[i + 1]])
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def find_close(t: str, start: int, quote: str) -> int:
    j = start
    while j < len(t):
        if t[j] == BS:
            j += 2
        elif t[j] == quote:
            return j
        else:
            j += 1
    return -1


def trailing_ok(t: str, end: int) -> Tuple[bool, int]:
    stop = t.find(chr(10), end)
    stop = len(t) if stop < 0 else stop
    tail = t[end:stop].strip(BLANKS)
    return tail == "" or tail.startswith("#"), stop


def parse_python_dotenv(text: str) -> List[Item]:
    """python-dotenv 1.2.x: universal newlines, BOM accepted, ${VAR} and ${VAR:-default} only."""
    t = text.replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10))
    t = t[1:] if t.startswith(BOM) else t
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
        body = body[6:].lstrip(BLANKS) if body.startswith("export") and body[6:7] in (" ", chr(9)) else body
        i = 0
        while i < len(body) and body[i] not in "=#" + BLANKS:
            i += 1
        key, rest = body[:i], body[i:].lstrip(BLANKS)
        stop, value, ok = eol, "", True
        if key == "" or not (rest == "" or rest.startswith("#") or rest.startswith("=")):
            ok = False
        elif rest.startswith("="):
            part = rest[1:].lstrip(BLANKS)
            start = pos + len(raw) - len(part)
            quote = part[:1]
            close = find_close(t, start + 1, quote) if quote in ("'", chr(34)) else -1
            if close >= 0:
                good, stop = trailing_ok(t, close + 1)
                ok = good
                inner = t[start + 1:close]
                decoded = inner.replace(BS + BS, BS).replace(BS + "'", "'") if quote == "'" else decode_double(inner)
                value = expand(decoded, env)
            else:
                cut = len(part)
                for k, ch in enumerate(part):
                    if ch == "#" and k > 0 and part[k - 1] in BLANKS:
                        cut = k
                        break
                value = expand(part[:cut].rstrip(BLANKS), env)
        end_line = line + t.count(chr(10), pos, stop)
        if not ok:
            items.append(Item(line, label_key(raw), DROPPED, "", "", end_line))
        elif rest == "" or rest.startswith("#"):
            items.append(Item(line, key, UNSET, "", "", end_line))
        else:
            env[key] = value
            items.append(Item(line, key, VALUE, value, "", end_line))
        line = end_line + 1
        pos = stop + 1
    return items
