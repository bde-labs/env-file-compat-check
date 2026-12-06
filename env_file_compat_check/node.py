from typing import List

from .model import BS, DROPPED, NAME_CHARS, VALUE, Item, label_key

KEY_FIRST = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"


def valid_key(key: str) -> bool:
    return key != "" and all(c in NAME_CHARS for c in key) and (key[0] in KEY_FIRST)


def parse_node(text: str) -> List[Item]:
    """node --env-file (src/node_dotenv.cc): CRs removed, bad keys dropped, no expansion."""
    lines = text.replace(chr(13), "").split(chr(10))
    items: List[Item] = []
    i = 0
    while i < len(lines):
        raw, number = lines[i], i + 1
        i += 1
        s = raw.strip()
        if s == "" or s.startswith("#"):
            continue
        s = s[7:].lstrip() if s.startswith("export ") else s
        eq = s.find("=")
        key = s[:eq].strip() if eq >= 0 else ""
        if eq < 0 or not valid_key(key):
            items.append(Item(number, label_key(raw), DROPPED, "", ""))
            continue
        val = s[eq + 1:].strip()
        end_line = number
        if val[:1] in ("'", chr(34), "`"):
            quote, joined, j = val[0], val[1:], i
            close = joined.find(quote)
            while close < 0 and j < len(lines):
                joined += chr(10) + lines[j]
                j += 1
                close = joined.find(quote)
            if close >= 0:
                val, i, end_line = joined[:close], j, j
                val = val.replace(BS + "n", chr(10)) if quote == chr(34) else val
            else:
                end_line = j
        else:
            val = (val[:val.find("#")] if "#" in val else val).strip()
        items.append(Item(number, key, VALUE, val, "", end_line))
    return items
