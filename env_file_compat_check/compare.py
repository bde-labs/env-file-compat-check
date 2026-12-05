from typing import Callable, Dict, List, Optional, Tuple

from .compose import parse_compose
from .docker import parse_docker_run
from .dotenv import parse_python_dotenv
from .model import BLANKS, BOM, DROPPED, INHERITS, REJECTED, RUNS, TARGETS, UNSET, VALUE, Finding, Item, Parser, Table, outcome_text
from .node import parse_node
from .shell import parse_sh

PARSERS: Dict[str, Parser] = {"docker-run": parse_docker_run, "compose": parse_compose, "node": parse_node, "python-dotenv": parse_python_dotenv, "sh": parse_sh}
RULES = ("literal-quotes", "inline-hash", "export-prefix", "expansion", "multiline", "escape-n", "crlf", "spaces-around-delimiter",
         "colon-delimiter", "trailing-space", "bom", "backtick")
BS = chr(92)


def parse_all(text: str, targets: List[str]) -> Dict[str, List[Item]]:
    return {t: PARSERS[t](text) for t in targets}


def build_table(items: Dict[str, List[Item]]) -> Table:
    table: Table = {}
    for target, found in items.items():
        for item in found:
            table.setdefault(item.key, {})[target] = item
    return table


def comparable(item: Optional[Item]) -> Tuple[str, str]:
    if item is None or item.kind in (UNSET, INHERITS):
        return ("none", "")
    return (item.kind, item.value if item.kind == VALUE else "")


def rules_for(raw: str, first_line: bool) -> List[str]:
    found = set()
    body = raw
    if first_line and body.startswith(BOM):
        found.add("bom")
    if body.endswith(chr(13)):
        found.add("crlf")
    body = body.replace(BOM, "").lstrip(BLANKS)
    if body.startswith("export") and body[6:7] in (" ", chr(9)):
        found.add("export-prefix")
        body = body[6:].lstrip(BLANKS)
    marks = [m for m in (body.find("="), body.find(":")) if m >= 0]
    if marks:
        cut = min(marks)
        head, delim, value = body[:cut], body[cut], body[cut + 1:].rstrip(chr(13))
        if delim == ":":
            found.add("colon-delimiter")
        if head != head.rstrip(BLANKS) or (value[:1] in (" ", chr(9)) and delim == "="):
            found.add("spaces-around-delimiter")
        shown = value.strip(BLANKS)
        quote = shown[:1]
        if "`" in value:
            found.add("backtick")
        if quote in ("'", chr(34), "`") and shown.count(quote) == 1:
            found.add("multiline")
        if quote == chr(34) and BS + "n" in shown:
            found.add("escape-n")
        if quote in ("'", chr(34)) and shown.count(quote) >= 2:
            found.add("literal-quotes")
        if value != value.rstrip(BLANKS) and quote not in ("'", chr(34)):
            found.add("trailing-space")
        if "#" in value and quote not in ("'", chr(34), "`"):
            found.add("inline-hash")
        if "$" in value and quote != "'":
            found.add("expansion")
    return [r for r in RULES if r in found]


def diverge_findings(path: str, lines: List[str], table: Table, targets: List[str]) -> List[Finding]:
    out: List[Finding] = []
    for key, row in table.items():
        outcomes = {t: comparable(row.get(t)) for t in targets}
        if len(set(outcomes.values())) < 2:
            continue
        number = max(item.line for item in row.values())
        raw = lines[number - 1] if number - 1 < len(lines) else ""
        if "=" not in raw and ":" not in raw:
            continue
        groups: Dict[Tuple[str, str], List[str]] = {}
        for target, value in outcomes.items():
            groups.setdefault(value, []).append(target)
        why = ", ".join(rules_for(raw, number == 1)) or "no listed rule"
        text = "key %s differs between targets (%s); caused by: %s" % (key, "; ".join("/".join(g) for g in groups.values()), why)
        out.append(Finding(path, number, "diverge", "error", list(targets), text))
    return out


def parse_findings(path: str, items: Dict[str, List[Item]]) -> List[Finding]:
    grouped: Dict[Tuple[int, str], List[str]] = {}
    for target, found in items.items():
        for item in found:
            if item.kind in (REJECTED, DROPPED, RUNS):
                text = item.kind if item.kind != REJECTED else "rejected: " + item.reason
                grouped.setdefault((item.line, "key %s %s" % (item.key, text)), []).append(target)
    return [Finding(path, line, "parse", "error", targets, text) for (line, text), targets in sorted(grouped.items())]


def keys_findings(path: str, items: Dict[str, List[Item]], lines: List[str]) -> List[Finding]:
    out: List[Finding] = []
    seen: Dict[str, List[int]] = {}
    for found in items.values():
        counts: Dict[str, List[int]] = {}
        for item in found:
            if item.kind == VALUE:
                counts.setdefault(item.key, []).append(item.line)
        for key, where in counts.items():
            if len(where) > 1 and key not in seen:
                seen[key] = where
    for key, where in seen.items():
        out.append(Finding(path, where[-1], "keys", "warning", list(items), "key %s is set on lines %s; every target keeps the last (docker-run passes both lines)" % (key, ", ".join(str(w) for w in where))))
    bare: Dict[int, Dict[str, str]] = {}
    for target, found in items.items():
        for item in found:
            raw = lines[item.line - 1] if item.line - 1 < len(lines) else ""
            if item.kind in (INHERITS, UNSET, DROPPED) and "=" not in raw and ":" not in raw:
                bare.setdefault(item.line, {})[target] = item.kind
    for line, kinds in sorted(bare.items()):
        out.append(Finding(path, line, "keys", "info", list(kinds), "a key with no = : " + ", ".join("%s %s" % (t, k) for t, k in kinds.items())))
    return out


def changed(text: str, fixed: str, targets: List[str]) -> List[str]:
    return [t for t in targets if PARSERS[t](text) != PARSERS[t](fixed)]


def byte_findings(path: str, text: str, targets: List[str]) -> List[Finding]:
    out: List[Finding] = []
    lines = text.split(chr(10))

    def add(line: int, fixed: str, message: str) -> None:
        hit = changed(text, fixed, targets)
        out.append(Finding(path, line, "bytes", "warning", hit, message + ("" if hit else " (no selected target changes a value)")))
    if chr(13) + chr(10) in text:
        add(next(i for i, ln in enumerate(lines, 1) if ln.endswith(chr(13))), text.replace(chr(13) + chr(10), chr(10)), "CRLF line endings")
    if text.startswith(BOM):
        add(1, text[1:], "UTF-8 byte order mark")
    tidy = []
    first = 0
    for number, ln in enumerate(lines, 1):
        body = ln[:-1] if ln.endswith(chr(13)) else ln
        part = body.partition("=")[2]
        dirty = "=" in body and not body.lstrip(BLANKS).startswith("#") and (chr(9) in part or part != part.rstrip(BLANKS))
        first = first or (number if dirty else 0)
        tail = ln[len(body):]
        tidy.append((body.rstrip(BLANKS).replace(chr(9), " ") if dirty else body) + tail)
    if first:
        add(first, chr(10).join(tidy), "a tab or trailing whitespace in a value")
    if text != "" and not text.endswith(chr(10)):
        add(len(lines), text + chr(10), "no newline at the end of the file")
    return out


def analyze(path: str, text: str, targets: List[str]) -> Tuple[List[Finding], Table]:
    items = parse_all(text, targets)
    table = build_table(items)
    lines = text.split(chr(10))
    found = parse_findings(path, items) + diverge_findings(path, lines, table, targets) + byte_findings(path, text, targets) + keys_findings(path, items, lines)
    found.sort(key=lambda f: (f.line, ("parse", "diverge", "bytes", "keys").index(f.check)))
    return found, table


def table_text(table: Table, targets: List[str], show_values: bool) -> Dict[str, Dict[str, str]]:
    rows: Dict[str, Dict[str, str]] = {}
    for key, row in table.items():
        rows[key] = {t: outcome_text(row[t], show_values) if t in row else "unset" for t in targets}
    return rows
