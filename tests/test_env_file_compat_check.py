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
        self.assertIn("key APP_MODE rejected: variable contains whitespaces", lines_of(out, "parse")[0])
        self.assertIn("caused by: export-prefix", lines_of(out, "diverge")[0])
        shown = run("export APP_MODE=demo" + NL, "--show-values")[1]
        self.assertIn("key APP_MODE rejected: variable 'export APP_MODE' contains whitespaces", lines_of(shown, "parse")[0])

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

    def test_multiline_fragments_are_redacted_by_default_in_text_and_json(self) -> None:
        text = 'TOKEN="first' + NL + "secret-canary" + NL + "secret with spaces" + NL + "secret_k=secret_v" + NL + 'last"' + NL
        code, out, _ = run(text)
        self.assertEqual(code, 1)
        for leaked in ("secret-canary", "secret with spaces", "secret_k", "secret_v", 'last"'):
            self.assertNotIn(leaked, out)
        self.assertIn("key <redacted:line-2>: docker-run=inherits-host", out)
        self.assertIn("key <redacted:line-3>: docker-run=rejected: variable contains whitespaces", out)
        code_json, out_json, _ = run(text, "--json")
        self.assertEqual(code_json, 1)
        for leaked in ("secret-canary", "secret with spaces", "secret_k", "secret_v", 'last"'):
            self.assertNotIn(leaked, out_json)
        doc = json.loads(out_json)
        self.assertIn("<redacted:line-2>", doc["keys"]["t.env"])
        self.assertIn("<redacted:line-5>", doc["keys"]["t.env"])
        code_dr, out_dr, _ = run('TOKEN="first' + NL + "secret-canary" + NL + 'last"' + NL, "--targets", "docker-run")
        self.assertEqual(code_dr, 0)
        self.assertNotIn("secret-canary", out_dr)
        self.assertIn("<redacted:line-2>", out_dr)
        shown = run('TOKEN="first' + NL + "secret-canary" + NL + 'last"' + NL, "--show-values")[1]
        self.assertIn("key secret-canary: docker-run=inherits-host", shown)
        bt_unterm = "TOKEN=`first" + NL + "secret-canary" + NL + "secret with spaces" + NL
        code_bt, out_bt, _ = run(bt_unterm)
        self.assertEqual(code_bt, 1)
        self.assertNotIn("secret-canary", out_bt)
        self.assertNotIn("secret with spaces", out_bt)
        self.assertIn("<redacted:line-2>", out_bt)
        code_bt_json, out_bt_json, _ = run(bt_unterm, "--json")
        self.assertEqual(code_bt_json, 1)
        self.assertNotIn("secret-canary", out_bt_json)
        self.assertNotIn("secret with spaces", out_bt_json)
        self.assertIn("<redacted:line-2>", json.loads(out_bt_json)["keys"]["t.env"])
        code_bt_dr, out_bt_dr, _ = run(bt_unterm, "--targets", "docker-run")
        self.assertEqual(code_bt_dr, 1)
        self.assertNotIn("secret-canary", out_bt_dr)
        self.assertIn("<redacted:line-2>", out_bt_dr)

    def test_shell_parameter_expansion_operators_and_unsupported_forms(self) -> None:
        code, out, _ = run("APP=${MISSING:-demo}" + NL, "--targets", "node,sh")
        self.assertEqual(code, 1)
        self.assertIn("caused by: expansion", lines_of(out, "diverge")[0])
        found = table("EMPTY=" + NL + "BASE=ok" + NL + "A=${MISSING:-demo}" + NL + "B=${EMPTY:-demo}" + NL + "C=${EMPTY-demo}" + NL + "D=${BASE:+alt}" + NL + "E=${MISSING:-${BASE}-sub}" + NL + "F=${ASSIGNED:=setval}" + NL + "G=$ASSIGNED" + NL)
        self.assertEqual(found["A"]["sh"], v("demo"))
        self.assertEqual(found["A"]["node"], v("${MISSING:-demo}"))
        self.assertEqual(found["B"]["sh"], v("demo"))
        self.assertEqual(found["C"]["sh"], v(""))
        self.assertEqual(found["D"]["sh"], v("alt"))
        self.assertEqual(found["E"]["sh"], v("ok-sub"))
        self.assertEqual(found["F"]["sh"], v("setval"))
        self.assertEqual(found["G"]["sh"], v("setval"))
        self.assertEqual(found["ASSIGNED"]["sh"], v("setval"))
        req = table("APP=${MISSING:?must set}" + NL + "AFTER=ok" + NL)
        self.assertEqual(req["APP"]["sh"], "rejected: required variable is missing a value")
        self.assertEqual(req["AFTER"]["sh"], v("ok"))
        unsup = table("BASE=prefix_val" + NL + "APP=${BASE#prefix_}" + NL + "AFTER=ok" + NL)
        self.assertEqual(unsup["APP"]["sh"], "rejected: unsupported parameter expansion")
        self.assertEqual(unsup["AFTER"]["sh"], v("ok"))
        unused = table(
            "SET=x" + NL
            + "A=${SET:-${OTHER#prefix}}" + NL
            + "B=${SET:-${OTHER#${INNER}}}" + NL
            + 'C=${SET:-"${OTHER#prefix}"}' + NL
            + "D=${SET:-${OTHER:?boom}}" + NL
            + "E=${MISSING:-${OTHER#prefix}}" + NL
            + "F=${SET:-${OTHER#unterminated" + NL
        )
        self.assertEqual(unused["A"]["sh"], v("x"))
        self.assertEqual(unused["B"]["sh"], v("x"))
        self.assertEqual(unused["C"]["sh"], v("x"))
        self.assertEqual(unused["D"]["sh"], v("x"))
        self.assertEqual(unused["E"]["sh"], "rejected: unsupported parameter expansion")
        self.assertEqual(unused["F"]["sh"], "rejected: unterminated parameter expansion")
        cmd = table(
            "SET=x" + NL
            + "EMPTY=" + NL
            + "A=${MISSING:-$(id)}" + NL
            + "B=${SET:-$(id)}" + NL
            + "C=${EMPTY:+$(id)}" + NL
            + 'D=${SET:-"$(id)"}' + NL
            + "E=${SET:-`id`}" + NL
            + "F=${SET:-$(echo })}" + NL
            + "G=${SET:+$(id)}" + NL
            + "H=${SET:-${OTHER#$(id)}}" + NL
            + "I=${OTHER#$(id)}" + NL
            + "J=${SET:-$(id}" + NL
        )
        self.assertEqual(cmd["A"]["sh"], "runs-command")
        self.assertEqual(cmd["B"]["sh"], v("x"))
        self.assertEqual(cmd["C"]["sh"], v(""))
        self.assertEqual(cmd["D"]["sh"], v("x"))
        self.assertEqual(cmd["E"]["sh"], v("x"))
        self.assertEqual(cmd["F"]["sh"], v("x"))
        self.assertEqual(cmd["G"]["sh"], "runs-command")
        self.assertEqual(cmd["H"]["sh"], v("x"))
        self.assertEqual(cmd["I"]["sh"], "runs-command")
        self.assertEqual(cmd["J"]["sh"], "rejected: unterminated command substitution")

    def test_bare_shell_export_preserves_existing_value(self) -> None:
        text = "APP=one" + NL + "export APP" + NL + "NEXT=$APP" + NL
        found = table(text)
        self.assertEqual(found["APP"]["sh"], v("one"))
        self.assertEqual(found["NEXT"]["sh"], v("one"))
        out = run(text, "--targets", "sh")[1]
        self.assertEqual([r for r in lines_of(out, "keys") if "warning" in r], [])
        bare = table("export ONLY_EXPORTED" + NL)
        self.assertEqual(bare["ONLY_EXPORTED"]["sh"], "unset")

    def test_python_dotenv_single_quote_braced_expansion_and_empty_default(self) -> None:
        text = "BASE=demo" + NL + "APP='${BASE}'" + NL
        found = table(text)
        self.assertEqual(found["APP"]["python-dotenv"], v("demo"))
        self.assertEqual(found["APP"]["sh"], v("${BASE}"))
        code, out, _ = run(text, "--targets", "python-dotenv,sh")
        self.assertEqual(code, 1)
        self.assertIn("expansion", lines_of(out, "diverge")[0])
        empty_text = "EMPTY=" + NL + "APP=${EMPTY:-fallback}" + NL + "MISS=${NO_SUCH:-fallback}" + NL
        empty_found = table(empty_text)
        self.assertEqual(empty_found["APP"]["python-dotenv"], v(""))
        self.assertEqual(empty_found["APP"]["sh"], v("fallback"))
        self.assertEqual(empty_found["MISS"]["python-dotenv"], v("fallback"))
        code_empty, _, _ = run(empty_text, "--targets", "python-dotenv,sh")
        self.assertEqual(code_empty, 1)

    def test_compose_nested_brace_interpolation(self) -> None:
        text = (
            "BASE=demo" + NL
            + "A=${BASE:-${OTHER:-fallback}}" + NL
            + "B=${MISSING:-${OTHER:-fallback}}" + NL
            + "C=${BASE:+${OTHER:-alt}}" + NL
            + "D=${BASE:-${OTHER:?boom}}" + NL
            + "E=${MISSING:-${BASE}-tail}-end" + NL
        )
        found = table(text)
        for key, expected in (("A", "demo"), ("B", "fallback"), ("C", "alt"), ("D", "demo"), ("E", "demo-tail-end")):
            self.assertEqual(found[key]["compose"], v(expected))
            self.assertEqual(found[key]["sh"], v(expected))
        code, _, _ = run(text, "--targets", "compose,sh")
        self.assertEqual(code, 0)
        req = table("APP=${MISSING:-${OTHER:?boom}}" + NL)
        self.assertEqual(req["APP"]["compose"], "rejected: required variable is missing a value")
        esc = table(
            "BASE=x" + NL
            + "A=${BASE:-$${FOO}}" + NL
            + "B=${MISSING:-$${FOO}}" + NL
            + 'C="${BASE:-' + BS + '${FOO}}"' + NL
            + 'D="${MISSING:-' + BS + '${FOO}}"' + NL
        )
        self.assertEqual(esc["A"]["compose"], v("x"))
        self.assertEqual(esc["B"]["compose"], v("${FOO}"))
        self.assertEqual(esc["C"]["compose"], v("x"))
        self.assertEqual(esc["D"]["compose"], v("${FOO}"))

    def test_colon_value_is_redacted_in_rejection_reasons_by_default(self) -> None:
        text = "TOKEN: secret-canary" + NL
        code, out, _ = run(text)
        self.assertEqual(code, 1)
        self.assertNotIn("secret-canary", out)
        self.assertTrue(any("key TOKEN rejected: variable contains whitespaces" in line for line in lines_of(out, "parse")))
        self.assertIn("t.env key TOKEN: docker-run=rejected: variable contains whitespaces ", out)
        code_json, out_json, _ = run(text, "--json")
        self.assertEqual(code_json, 1)
        self.assertNotIn("secret-canary", out_json)
        doc = json.loads(out_json)
        self.assertEqual(doc["keys"]["t.env"]["TOKEN"]["docker-run"], "rejected: variable contains whitespaces")
        self.assertTrue(any("variable contains whitespaces" in f["message"] for f in doc["findings"] if f["check"] == "parse"))
        shown = run(text, "--show-values")[1]
        self.assertIn("variable 'TOKEN: secret-canary' contains whitespaces", shown)

    def test_dropped_line_does_not_overwrite_earlier_assignment(self) -> None:
        text = "A=one" + NL + "A: ignored" + NL
        found = table(text)
        self.assertEqual(found["A"]["node"], v("one"))
        self.assertEqual(found["A"]["python-dotenv"], v("one"))
        self.assertEqual(found["A"]["compose"], v("ignored"))
        code, out, _ = run(text, "--targets", "node,python-dotenv")
        self.assertEqual(code, 1)
        self.assertEqual(lines_of(out, "diverge"), [])
        self.assertIn("t.env:2 parse error [node,python-dotenv]: key A dropped", lines_of(out, "parse"))
        self.assertIn("t.env key A: node=<len=3> python-dotenv=<len=3>", out)
        code_cmp, out_cmp, _ = run(text, "--targets", "compose,node")
        self.assertEqual(code_cmp, 1)
        self.assertIn("caused by: colon-delimiter", lines_of(out_cmp, "diverge")[0])
        later_ok = table("A: ignored" + NL + "A=one" + NL)
        self.assertEqual(later_ok["A"]["node"], v("one"))
        self.assertEqual(later_ok["A"]["python-dotenv"], v("one"))


if __name__ == "__main__":
    unittest.main()
