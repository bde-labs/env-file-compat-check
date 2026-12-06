from typing import Callable, Dict, List, NamedTuple

MAX_FILE_BYTES = 200000
TARGETS = ("docker-run", "compose", "node", "python-dotenv", "sh")
BS = chr(92)
BOM = chr(0xFEFF)
BLANKS = " " + chr(9)
NAME_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
NAME_CHARS = NAME_START + "0123456789"
VALUE, REJECTED, DROPPED, UNSET, INHERITS, RUNS = "value", "rejected", "dropped", "unset", "inherits-host", "runs-command"


class InputError(Exception):
    pass


class Item(NamedTuple):
    line: int
    key: str
    kind: str
    value: str
    reason: str
    end_line: int = 0
    continuation: bool = False


class Finding(NamedTuple):
    file: str
    line: int
    check: str
    severity: str
    targets: List[str]
    message: str


Parser = Callable[[str], List[Item]]
Table = Dict[str, Dict[str, Item]]


def label_key(raw: str) -> str:
    """Best-effort key name of a physical line, for rejected, dropped and runs-command lines."""
    text = raw.replace(BOM, "").strip(BLANKS + chr(13))
    if text.startswith("export") and text[6:7] in (" ", chr(9)):
        text = text[6:].strip(BLANKS)
    cut = len(text)
    for mark in ("=", ":"):
        found = text.find(mark)
        cut = found if 0 <= found < cut else cut
    return text[:cut].strip(BLANKS)


def escape(value: str) -> str:
    out: List[str] = []
    for ch in value:
        if ch == chr(10):
            out.append(BS + "n")
        elif ch == chr(13):
            out.append(BS + "r")
        elif ch == chr(9):
            out.append(BS + "t")
        elif ch == BS:
            out.append(BS + BS)
        elif ord(ch) > 126 or ord(ch) < 32:
            out.append(BS + "u%04x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def redacted_reason(item: "Item", show_values: bool) -> str:
    if not show_values and item.continuation and item.kind == REJECTED and "contains whitespaces" in item.reason:
        return "variable contains whitespaces"
    return item.reason


def outcome_text(item: "Item", show_values: bool) -> str:
    if item.kind == VALUE:
        return "[%s]" % escape(item.value) if show_values else "<len=%d>" % len(item.value)
    if item.kind == REJECTED:
        return "rejected: " + redacted_reason(item, show_values)
    return item.kind
