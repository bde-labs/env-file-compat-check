import io
import json
import os
import unittest
from typing import Dict, List, Optional, Tuple

from env_file_compat_check.cli import main
from env_file_compat_check.compare import analyze, table_text
from env_file_compat_check.model import BOM, BS, TARGETS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
NL = chr(10)
CR = chr(13)
Rows = Dict[str, Dict[str, str]]


def v(text: str) -> str:
    return "[%s]" % text


def table(text: str) -> Rows:
    found, tab = analyze("t.env", text, list(TARGETS))
    return table_text(tab, list(TARGETS), True)


def row(d: str, c: str, n: str, p: str, s: str) -> Dict[str, str]:
    return {"docker-run": d, "compose": c, "node": n, "python-dotenv": p, "sh": s}


def same(text: str) -> Dict[str, str]:
    return row(v(text), v(text), v(text), v(text), v(text))


def run(text: object, *flags: str) -> Tuple[int, str, str]:
    data = text if isinstance(text, bytes) else str(text).encode("utf-8")
    out, err = io.StringIO(), io.StringIO()
    code = main(list(flags) + ["t.env"], out, err, lambda path: data)
    return code, out.getvalue(), err.getvalue()


def lines_of(out: str, check: str) -> List[str]:
    return [r for r in out.split(NL) if (" %s " % check) in r and r.startswith("t.env:")]


def sample(name: str) -> str:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as handle:
        return handle.read()


class EnvFileCompatCheckTests(unittest.TestCase):
    def test_case_01_plain_line_means_the_same_everywhere(self) -> None:
        self.assertEqual(table("APP_MODE=demo" + NL), {"APP_MODE": same("demo")})
        code, out, _ = run("APP_MODE=demo" + NL)
        self.assertEqual((code, [r for r in out.split(NL) if r.startswith("t.env:")]), (0, []))

    def test_case_02_double_quotes_reach_docker_run(self) -> None:
        self.assertEqual(table('APP_MODE="demo"' + NL), {"APP_MODE": row(v('"demo"'), v("demo"), v("demo"), v("demo"), v("demo"))})
        self.assertIn("caused by: literal-quotes", lines_of(run('APP_MODE="demo"' + NL)[1], "diverge")[0])

    def test_case_03_single_quotes_reach_docker_run(self) -> None:
        self.assertEqual(table("APP_MODE='demo'" + NL), {"APP_MODE": row(v("'demo'"), v("demo"), v("demo"), v("demo"), v("demo"))})

    def test_case_04_inline_comment_after_a_space(self) -> None:
        self.assertEqual(table("APP_MODE=demo # note" + NL), {"APP_MODE": row(v("demo # note"), v("demo"), v("demo"), v("demo"), v("demo"))})

    def test_case_05_hash_without_a_space_is_a_comment_only_for_node(self) -> None:
        self.assertEqual(table("APP_MODE=demo#note" + NL), {"APP_MODE": row(v("demo#note"), v("demo#note"), v("demo"), v("demo#note"), v("demo#note"))})
        self.assertIn("caused by: inline-hash", lines_of(run("APP_MODE=demo#note" + NL)[1], "diverge")[0])

    def test_case_06_export_prefix_is_rejected_by_docker_run(self) -> None:
        found = table("export APP_MODE=demo" + NL)
        self.assertEqual(found["APP_MODE"], row("rejected: variable 'export APP_MODE' contains whitespaces", v("demo"), v("demo"), v("demo"), v("demo")))
        out = run("export APP_MODE=demo" + NL)[1]
        self.assertIn("key APP_MODE rejected: variable 'export APP_MODE' contains whitespaces", lines_of(out, "parse")[0])
        self.assertIn("caused by: export-prefix", lines_of(out, "diverge")[0])

    def test_case_07_braced_reference_is_expanded_by_four_targets(self) -> None:
        found = table("BASE=demo" + NL + "APP_MODE=${BASE}-x" + NL)
        self.assertEqual(found["APP_MODE"], row(v("${BASE}-x"), v("demo-x"), v("${BASE}-x"), v("demo-x"), v("demo-x")))
        self.assertEqual(found["BASE"], same("demo"))
        self.assertIn("caused by: expansion", lines_of(run("BASE=demo" + NL + "APP_MODE=${BASE}-x" + NL)[1], "diverge")[0])

    def test_case_08_bare_reference_is_expanded_by_compose_and_sh(self) -> None:
        found = table("BASE=demo" + NL + "APP_MODE=$BASE-x" + NL)
        self.assertEqual(found["APP_MODE"], row(v("$BASE-x"), v("demo-x"), v("$BASE-x"), v("$BASE-x"), v("demo-x")))

    def test_case_09_multiline_double_quotes(self) -> None:
        found = table('APP_MODE="line1' + NL + 'line2"' + NL)
        joined = v("line1" + BS + "nline2")
        self.assertEqual(found["APP_MODE"], row(v('"line1'), joined, joined, joined, joined))
        self.assertEqual(found['line2"'], row("inherits-host", "unset", "unset", "unset", "unset"))
        self.assertIn("caused by: multiline", lines_of(run('APP_MODE="line1' + NL + 'line2"' + NL)[1], "diverge")[0])

    def test_case_10_backslash_n_inside_double_quotes(self) -> None:
        found = table('APP_MODE="line1' + BS + 'nline2"' + NL)
        newline = v("line1" + BS + "nline2")
        self.assertEqual(found["APP_MODE"], row(v('"line1' + BS + BS + 'nline2"'), newline, newline, newline, v("line1" + BS + BS + "nline2")))
        self.assertIn("escape-n", lines_of(run('APP_MODE="line1' + BS + 'nline2"' + NL)[1], "diverge")[0])

    def test_case_11_repeated_key_keeps_the_last(self) -> None:
        self.assertEqual(table("APP_MODE=first" + NL + "APP_MODE=second" + NL), {"APP_MODE": same("second")})
        code, out, _ = run("APP_MODE=first" + NL + "APP_MODE=second" + NL)
        self.assertEqual(code, 0)
        self.assertIn("key APP_MODE is set on lines 1, 2", lines_of(out, "keys")[0])
        self.assertIn(" keys warning ", lines_of(out, "keys")[0])

    def test_case_12_crlf_leaves_a_carriage_return_for_sh(self) -> None:
        text = "APP_MODE=demo" + CR + NL + "APP_TIER=free" + CR + NL
        found = table(text)
        self.assertEqual(found["APP_MODE"], row(v("demo"), v("demo"), v("demo"), v("demo"), v("demo" + BS + "r")))
        self.assertEqual(found["APP_TIER"], row(v("free"), v("free"), v("free"), v("free"), v("free" + BS + "r")))
        out = run(text)[1]
        self.assertIn("bytes warning [sh]: CRLF line endings", lines_of(out, "bytes")[0])
        self.assertIn("caused by: crlf", lines_of(out, "diverge")[0])
        self.assertEqual(len(lines_of(out, "diverge")), 2)

    def test_case_13_spaces_around_the_delimiter(self) -> None:
        found = table("APP_MODE = demo" + NL)
        self.assertEqual(found["APP_MODE"], row("rejected: variable 'APP_MODE ' contains whitespaces", v("demo"), v("demo"), v("demo"), "runs-command"))
        self.assertIn("caused by: spaces-around-delimiter", lines_of(run("APP_MODE = demo" + NL)[1], "diverge")[0])

    def test_case_14_trailing_spaces_are_kept_by_docker_run(self) -> None:
        found = table("APP_MODE=demo   " + NL)
        self.assertEqual(found["APP_MODE"], row(v("demo   "), v("demo"), v("demo"), v("demo"), v("demo")))
        out = run("APP_MODE=demo   " + NL)[1]
        self.assertIn("bytes warning [docker-run]: a tab or trailing whitespace in a value", lines_of(out, "bytes")[0])
        self.assertIn("trailing-space", lines_of(out, "diverge")[0])

    def test_case_15_colon_delimiter(self) -> None:
        found = table("APP_MODE: demo" + NL)
        self.assertEqual(found["APP_MODE"], row("rejected: variable 'APP_MODE: demo' contains whitespaces", v("demo"), "dropped", "dropped", "runs-command"))
        self.assertIn("caused by: colon-delimiter", lines_of(run("APP_MODE: demo" + NL)[1], "diverge")[0])

    def test_case_16_single_quoted_reference_stays_literal(self) -> None:
        found = table("BASE=demo" + NL + "APP_MODE='$BASE'" + NL)
        self.assertEqual(found["APP_MODE"], row(v("'$BASE'"), v("$BASE"), v("$BASE"), v("$BASE"), v("$BASE")))

    def test_case_17_byte_order_mark(self) -> None:
        text = BOM + "APP_MODE=demo" + NL
        found = table(text)
        self.assertEqual(found["APP_MODE"], row(v("demo"), "rejected: invalid character in the variable name", "dropped", v("demo"), "runs-command"))
        out = run(text)[1]
        self.assertIn("caused by: bom", lines_of(out, "diverge")[0])
        self.assertIn("bytes warning [compose,node,sh]: UTF-8 byte order mark", lines_of(out, "bytes")[0])

    def test_case_18_quoted_value_with_crlf(self) -> None:
        found = table('APP_MODE="demo"' + CR + NL)
        self.assertEqual(found["APP_MODE"], row(v('"demo"'), v("demo"), v("demo"), v("demo"), v("demo" + BS + "r")))

    def test_case_19_hash_inside_double_quotes_is_kept(self) -> None:
        found = table('APP_MODE="demo # kept"' + NL)
        self.assertEqual(found["APP_MODE"], row(v('"demo # kept"'), v("demo # kept"), v("demo # kept"), v("demo # kept"), v("demo # kept")))
        self.assertNotIn("inline-hash", lines_of(run('APP_MODE="demo # kept"' + NL)[1], "diverge")[0])

    def test_case_20_backticks(self) -> None:
        found = table("APP_MODE=`demo`" + NL)
        self.assertEqual(found["APP_MODE"], row(v("`demo`"), v("`demo`"), v("demo"), v("`demo`"), "runs-command"))
        self.assertIn("caused by: backtick", lines_of(run("APP_MODE=`demo`" + NL)[1], "diverge")[0])

    def test_values_are_hidden_unless_asked(self) -> None:
        code, out, _ = run('APP_MODE="demo"' + NL)
        self.assertEqual(code, 1)
        self.assertNotIn("demo", out)
        self.assertIn("docker-run=<len=6> compose=<len=4>", out)
        self.assertIn("docker-run=[" + chr(34) + "demo" + chr(34) + "] compose=[demo]", run('APP_MODE="demo"' + NL, "--show-values")[1])

    def test_show_values_escapes_control_and_non_ascii_characters(self) -> None:
        out = run("APP_MODE=caf" + chr(233) + NL, "--show-values")[1]
        self.assertIn("[caf" + BS + "u00e9]", out)

    def test_targets_option_limits_the_findings(self) -> None:
        code, out, _ = run('APP_MODE="demo"' + NL, "--targets", "compose,node")
        self.assertEqual(code, 0)
        self.assertEqual([r for r in out.split(NL) if r.startswith("t.env:")], [])
        self.assertIn("compose=<len=4> node=<len=4>", out)
        self.assertNotIn("docker-run", out)

    def test_missing_final_newline_is_a_warning(self) -> None:
        code, out, _ = run("APP_MODE=demo")
        self.assertEqual(code, 0)
        self.assertIn("bytes warning [none]: no newline at the end of the file (no selected target changes a value)", lines_of(out, "bytes")[0])

    def test_bare_key_is_an_info_line(self) -> None:
        out = run("LOOSE" + NL)[1]
        self.assertIn("keys info [docker-run,compose,node,python-dotenv]: a key with no = : docker-run inherits-host, compose inherits-host, node dropped, python-dotenv unset", lines_of(out, "keys")[0])

    def test_portable_sample_exits_zero(self) -> None:
        code, out, _ = run(sample("portable.env"))
        self.assertEqual(code, 0)
        self.assertTrue(out.endswith("files: 1, errors: 0, warnings: 0" + NL))

    def test_trouble_sample_exits_one(self) -> None:
        code, out, _ = run(sample("trouble.env"))
        self.assertEqual(code, 1)
        for rule in ("literal-quotes", "export-prefix", "inline-hash", "expansion", "colon-delimiter"):
            self.assertIn("caused by: " + rule, out)
        self.assertEqual(len(lines_of(out, "keys")), 2)

    def test_json_output_has_summary_findings_and_keys(self) -> None:
        code, out, _ = run(sample("trouble.env"), "--json")
        doc = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(set(doc), {"summary", "findings", "keys"})
        self.assertEqual(doc["keys"]["t.env"]["APP_MODE"]["docker-run"], "<len=6>")

    def test_bad_bytes_and_unknown_target_exit_two(self) -> None:
        code, out, err = run(bytes([255, 254, 61]))
        self.assertEqual((code, out, err), (2, "", "error: t.env: the file is not valid UTF-8" + NL))
        code, out, err = run("APP_MODE=demo" + NL, "--targets", "podman")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: unknown target podman (use docker-run,compose,node,python-dotenv,sh)" + NL)
        self.assertIn("over 200000 bytes", run(b"A" * 200001)[2])

    def test_usage_errors_exit_two(self) -> None:
        usage = "error: expected [--targets LIST] [--show-values] [--json] FILE..." + NL
        for argv in ([], ["--json"], ["--nope", "x.env"], ["--targets"], ["--json", "--json", "x.env"]):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(main(argv, out, err, lambda path: b""), 2)
            self.assertEqual((out.getvalue(), err.getvalue()), ("", usage))

    def test_unreadable_file_exits_two_and_nothing_runs_the_input(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["no-such-file.env"], out, err), 2)
        self.assertEqual(err.getvalue(), "error: no-such-file.env: cannot read the file" + NL)

    def test_two_files_report_in_order(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        data = {"a.env": b"APP_MODE=demo" + NL.encode(), "b.env": b'APP_MODE="demo"' + NL.encode()}
        code = main(["a.env", "b.env"], out, err, lambda path: data[path])
        lines = out.getvalue().split(NL)
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("b.env:1 diverge error"))
        self.assertIn("a.env key APP_MODE: docker-run=<len=4>", out.getvalue())
        self.assertEqual(lines[-2], "files: 2, errors: 1, warnings: 0")


if __name__ == "__main__":
    unittest.main()
