# wxodemo `set-credentials` command - Plan

## Overview

Add `python wxodemo.py set-credentials -a/--agent <connection>`. It replaces the two manual commands in
[`agents/citizen-qa/README.md`](../agents/citizen-qa/README.md) (lines 99-102) with one command that reads the
WXO API key and instance URL from `env.cfg` (same as `login`, `deploy` and the other commands) and runs, for both
`draft` and `live`:

```
orchestrate connections set-credentials -a <connection> --env draft -e api_key=<WXO_API_KEY> -e url=<WXO_URL>
orchestrate connections set-credentials -a <connection> --env live  -e api_key=<WXO_API_KEY> -e url=<WXO_URL>
```

Scope: CLI command, a small function in `adk.py`, tests, and the docs that mention the manual commands.
Non-goals: no automatic call from `deploy`; no support for other credential keys or connection types; no new
`env.cfg` keys.

Design decisions (from code research):
- `-a/--agent` is the **connection app id** (value passed to `orchestrate connections set-credentials -a`), e.g. `cqa_kb_writer`. The flag name is the user's choice; help text says "connection (app id)".
- Required argument, no default.
- Pattern to follow: `cmd_login` / `_config_for` in [`src/wxodemo/cli.py`](../src/wxodemo/cli.py): `load_config()` + `register_secret(cfg.api_key)` so the key is masked in the log and on screen; `--dry-run` support; `run_orchestrate` from [`src/wxodemo/adk.py`](../src/wxodemo/adk.py) (raises `AdkError` on non-zero exit, already handled in `main`).
- Real run logs in first (`login(cfg)`) so the CLI targets the env from `env.cfg` and the token is fresh, like `deploy`. Dry run needs no `env.cfg` credentials preview beyond placeholders, matching `_config_for` (returns None on dry run); the preview prints the commands with the key shown as masked/placeholder.
- Fails with exit code 1 (AdkError) if the connection does not exist; the message from the CLI is shown. No pre-check.

## Sub-task 1 - Implement the command

**Intent:** One command sets credentials for `draft` and `live` from `env.cfg`.

**Expected outcomes:**
- `python wxodemo.py set-credentials -a cqa_kb_writer` runs the two orchestrate commands above and prints one OK line per environment.
- `--dry-run` prints both commands without running anything and without needing a filled-in `env.cfg`; the API key is never printed.
- Missing `-a` gives argparse usage error (exit 2); missing/incomplete `env.cfg` gives exit 2 with the usual explanation.

**Todo list:**
1. In `adk.py` add `set_connection_credentials(cfg, app_id)` that loops over `("draft", "live")` and calls `run_orchestrate(["connections", "set-credentials", "-a", app_id, "--env", env, "-e", f"api_key={cfg.api_key}", "-e", f"url={cfg.url}"])`.
2. In `cli.py` add `cmd_set_credentials(args)`: build config via `_config_for(args)`; on dry run print the two commands with `api_key=****`; otherwise `login(cfg)`, call the new function, `ok(...)` per env.
3. Register the subparser `set-credentials` with required `-a/--agent` (dest `agent`) and `--dry-run`, `set_defaults(func=cmd_set_credentials)`; place it after `login`.

**Relevant context:** [`src/wxodemo/cli.py`](../src/wxodemo/cli.py) (`cmd_login`, `_config_for`, `build_parser`), [`src/wxodemo/adk.py`](../src/wxodemo/adk.py) (`login`, `run_orchestrate`), [`src/wxodemo/config.py`](../src/wxodemo/config.py) (`Config`, `load_config`), `register_secret`/`mask` in `logging_setup.py`.

**Status:** [ ] pending

## Sub-task 2 - Tests

**Intent:** Cover the new command with the existing test style.

**Expected outcomes:** `pytest tests` passes; no test prints the key.

**Todo list:**
1. In [`tests/test_cli.py`](../tests/test_cli.py) add `"set-credentials"` to the expected set in `test_every_documented_command_is_registered`.
2. Add a test with the `repo` fixture, monkeypatching `cli.login` and the `run_orchestrate` used by the new function (the `FakeOrchestrate` helper in `tests/helpers.py` is the existing pattern; check how `test_deploy_runs_orchestrate_and_hides_the_key` uses it) asserting: two calls (draft, live) with `-a <name>`, `api_key=` and `url=` values from `env.cfg`, and the key absent from captured output.
3. Add a dry-run test (no orchestrate calls, key not printed) and a missing `-a` test (exit 2).

**Relevant context:** `tests/test_cli.py` (fixtures `repo`, `fake`, helper `run`), `tests/helpers.py`.

**Status:** [ ] pending

## Sub-task 3 - Docs

**Intent:** Replace the manual two-command instructions with the new command everywhere they appear, and document the command.

**Expected outcomes:** No doc tells the user to type the two raw `orchestrate connections set-credentials` lines as the primary path.

**Todo list:**
1. [`agents/citizen-qa/README.md`](../agents/citizen-qa/README.md) "One-Time Setup For The Real Write": replace the code block with `python wxodemo.py set-credentials -a cqa_kb_writer` (key and URL come from `env.cfg`; both draft and live); keep the "never commit the key" and "undeploy does not remove the connection" notes, and mention that the key in `env.cfg` must be allowed to write knowledge bases.
2. [`connections/citizen-qa/cqa_kb_writer.yaml`](../connections/citizen-qa/cqa_kb_writer.yaml) header comment (lines 6-7): point to the wxodemo command (keep the raw form as a note).
3. [`docs/wxodemo.md`](../docs/wxodemo.md): add a row to the Commands table (after `login`) and a `### set-credentials` section (usage, `--dry-run`, draft+live, reads `env.cfg`, requires the connection to be deployed first). Also update line 302 if needed ("The folder is currently empty" is stale since `connections/citizen-qa` exists - verify before touching; only fix if clearly related).
4. [`README.md`](../README.md) command table (line ~203): add `set-credentials -a <connection>` row.
5. [`plans/citizen-qa-plan.md`](citizen-qa-plan.md) lines 219 and 234 are historical verification notes: leave unchanged.
6. Check [`docs/demo/citizen-qa-demo.md`](../docs/demo/citizen-qa-demo.md) and the skill files in `.bob/skills/` for references to manual credential setup and update only if they describe it.

**Status:** [ ] pending

## Sub-task 4 - Validate

**Todo list:**
1. Run `python -m pytest tests`.
2. Run `python wxodemo.py set-credentials -a cqa_kb_writer --dry-run` and `python wxodemo.py --help`; confirm no key is printed.
3. Optional (needs real instance): run without `--dry-run` after `deploy citizen-qa`.

**Status:** [ ] pending
