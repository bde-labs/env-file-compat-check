import json
import sys
from typing import Callable, Dict, List, NamedTuple, Optional, TextIO

from .compare import analyze, table_text
from .model import MAX_FILE_BYTES, TARGETS, Finding, InputError

USAGE = "expected [--targets LIST] [--show-values] [--json] FILE..."
Reader = Callable[[str], bytes]
NL = chr(10)


class Options(NamedTuple):
    as_json: bool
    show_values: bool
    targets: List[str]
    files: List[str]


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")


def parse_args(argv: List[str]) -> Options:
    as_json = show = False
    targets: Optional[List[str]] = None
    files: List[str] = []
    items = list(argv)
    while items:
        arg = items.pop(0)
        if arg == "--json" and not as_json:
            as_json = True
        elif arg == "--show-values" and not show:
            show = True
        elif arg == "--targets" and targets is None and items:
            targets = [x for x in items.pop(0).split(",")]
        elif arg.startswith("--"):
            raise InputError(USAGE)
        else:
            files.append(arg)
    if not files:
        raise InputError(USAGE)
    chosen = list(TARGETS) if targets is None else targets
    for name in chosen:
        if name not in TARGETS:
            raise InputError("unknown target %s (use %s)" % (name, ",".join(TARGETS)))
    return Options(as_json, show, [t for t in TARGETS if t in chosen], files)


def decode(raw: bytes) -> str:
    if len(raw) > MAX_FILE_BYTES:
        raise InputError("the file is over %d bytes" % MAX_FILE_BYTES)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("the file is not valid UTF-8")


def label(f: Finding) -> str:
    return "%s:%d %s %s [%s]: %s" % (f.file, f.line, f.check, f.severity, ",".join(f.targets) or "none", f.message)


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, reader: Reader = read_file) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    current = ""
    found: List[Finding] = []
    tables: Dict[str, Dict[str, Dict[str, str]]] = {}
    try:
        options = parse_args(argv)
        for path in options.files:
            current = path
            more, table = analyze(path, decode(reader(path)), options.targets, options.show_values)
            found.extend(more)
            tables[path] = table_text(table, options.targets, options.show_values)
    except InputError as problem:
        err.write("error: %s%s%s" % (current + ": " if current else "", problem, NL))
        return 2
    errors = sum(1 for f in found if f.severity == "error")
    warnings = sum(1 for f in found if f.severity == "warning")
    line = "files: %d, errors: %d, warnings: %d" % (len(options.files), errors, warnings)
    if options.as_json:
        rows = [{"file": f.file, "line": f.line, "check": f.check, "severity": f.severity, "targets": f.targets, "message": f.message} for f in found]
        out.write(json.dumps({"summary": line, "findings": rows, "keys": tables}, indent=2) + NL)
    else:
        text = "".join(label(f) + NL for f in found)
        for path, rows_by_key in tables.items():
            text += "".join("%s key %s: %s" % (path, key, " ".join("%s=%s" % (t, v) for t, v in row.items())) + NL for key, row in rows_by_key.items())
        out.write(text + line + NL)
    return 1 if errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
