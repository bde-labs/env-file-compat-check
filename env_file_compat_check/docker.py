from typing import List

from .model import BLANKS, BOM, INHERITS, REJECTED, VALUE, Item, label_key


def parse_docker_run(text: str) -> List[Item]:
    """docker run --env-file (docker/cli pkg/kvfile): verbatim values, no quoting, no expansion."""
    items: List[Item] = []
    for number, raw in enumerate(text.split(chr(10)), 1):
        line = raw[:-1] if raw.endswith(chr(13)) else raw
        line = line[1:] if number == 1 and line.startswith(BOM) else line
        line = line.lstrip(BLANKS)
        if line == "" or line.startswith("#"):
            continue
        key, equals, value = line.partition("=")
        if key == "":
            items.append(Item(number, label_key(raw), REJECTED, "", "no variable name on the line"))
        elif any(c in key for c in BLANKS):
            items.append(Item(number, label_key(raw), REJECTED, "", "variable '%s' contains whitespaces" % key))
        elif equals == "":
            items.append(Item(number, key, INHERITS, "", ""))
        else:
            items.append(Item(number, key, VALUE, value, ""))
    return items
