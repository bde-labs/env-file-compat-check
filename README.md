# env-file-compat-check

Compare how Docker, Compose, Node, python-dotenv, and POSIX sh read one .env file.

[![Checks](https://github.com/bde-labs/env-file-compat-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/env-file-compat-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/env-file-compat-check env-file-compat-check path/to/app.env

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/env-file-compat-check
env-file-compat-check path/to/app.env

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/env-file-compat-check.git && cd env-file-compat-check
python3 -B -m env_file_compat_check samples/portable.env
```

The bundled portable sample exits 0:

```
samples/portable.env key APP_MODE: docker-run=<len=4> compose=<len=4> node=<len=4> python-dotenv=<len=4> sh=<len=4>
samples/portable.env key APP_TIER: docker-run=<len=4> compose=<len=4> node=<len=4> python-dotenv=<len=4> sh=<len=4>
samples/portable.env key BASE: docker-run=<len=4> compose=<len=4> node=<len=4> python-dotenv=<len=4> sh=<len=4>
files: 1, errors: 0, warnings: 0
```

An offline tool that reads a `.env` file and shows what each program that might load it would actually see: `docker run --env-file`, `docker compose`, `node --env-file`, python-dotenv and a POSIX shell doing `set -a; . ./.env`. It flags every key where they disagree and every line one of them rejects or silently drops. It only reads the file: it never runs, sources or evaluates it, never starts a shell, Docker, Node or python-dotenv, and never reads the host environment. By default values are not printed, only their lengths, so it is safe to point at a real `.env`. The samples use made-up placeholder values only.

## Run

```
python3 -B -m env_file_compat_check [--targets LIST] [--show-values] [--json] FILE...
bash check
```

`LIST` is comma-separated from `docker-run,compose,node,python-dotenv,sh` (default: all five). Output is one line per finding, `<file>:<line> <check> <severity> [<targets>]: <message>`, then one table row per key with each target's outcome (`<len=N>` or `[value]` with `--show-values`, `rejected: <reason>`, `dropped`, `unset`, `inherits-host`, `runs-command`). Exit 1 if any `error`, 0 otherwise, 2 for an unreadable file, an unknown target or bytes that are not UTF-8.

## What it checks

1. **parse** (error): a line a target rejects, drops or would run as a command.
2. **diverge** (error): a key whose final outcome differs between two selected targets, with the cause from a closed list: `literal-quotes`, `inline-hash`, `export-prefix`, `expansion`, `multiline`, `escape-n`, `crlf`, `spaces-around-delimiter`, `colon-delimiter`, `trailing-space`, `bom`, `backtick`.
3. **bytes** (warning): CRLF line endings, a UTF-8 byte order mark, a tab or trailing whitespace in a value, no newline at the end. Each names the targets whose outcome changes when the problem is fixed.
4. **keys**: a repeated key (warning; every target keeps the last, docker-run passes both lines) and a key with no `=` (info).

## The five models

Each model is re-implemented from the documentation and observed behaviour, not copied. Sources and what was measured on 2026-11-26 (docker/cli `2ca2ee70`, compose-go `52f714c4`, Node v24.22.1, python-dotenv 1.2.4, bash 5):

- **docker-run**: https://docs.docker.com/reference/cli/docker/container/run/ and `pkg/kvfile/kvfile.go` in docker/cli. Values are verbatim: quotes, `#`, `$` and trailing spaces are kept; a key with whitespace is rejected; a key with no `=` inherits the host value.
- **compose**: https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/ and `dotenv/parser.go` in compose-go. A key with no `=` is modelled as inheriting the host value (from the documentation, not measured).
- **node**: https://nodejs.org/api/environment_variables.html and `src/node_dotenv.cc`. Carriage returns are removed and a key outside letters, digits and underscore is dropped silently.
- **python-dotenv**: https://github.com/theskumar/python-dotenv, sections "File format" and "Variable expansion". Only `${VAR}` and `${VAR:-default}` are expanded.
- **sh**: the POSIX Shell Command Language, quoting and parameter expansion. Only `NAME=word` lines are assignments; a line that is a command, a backtick or a `$(` is reported as `runs-command`. Several assignments on one line are reported as `runs-command` too.

## Limits

Only the checked cases are claimed. Not tested: how Docker Engine treats a repeated key after the CLI passes both lines, shell-environment precedence per target, and python-dotenv escape and comment edge cases beyond the test list. Not covered: `.envrc`, systemd `EnvironmentFile=`, Kubernetes ConfigMaps, dotenvx, Compose `format: raw`, Windows shells, and secret detection.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/env-file-compat-check/issues) or start a [discussion](https://github.com/bde-labs/env-file-compat-check/discussions). Run `bash check` from the repository root to verify all tests offline.
