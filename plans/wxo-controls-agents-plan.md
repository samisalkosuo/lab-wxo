# WXO Controls Agents Plan

## Top-Level Overview

**Goal.** Provide demo agents that exercise each watsonx Orchestrate (WXO) policy control shown in the Security & Safety and Reliability & Performance catalog: Content Guardrails, Regex Pattern, Secrets Detector, PII Filter and Output Length Guard. Every agent leaks something by default (fake PII, fake secrets, fake pattern matches, unsafe prompts, oversized output) so a control has something to catch once it is attached.

**Finding: controls can be created from the CLI.** The ADK documents `orchestrate controls` with `list-types`, `get-type`, `create`, `import -f <yaml>`, `list`, `get-details`, `update`, `export` and `remove` (docs page `/controls/managing_controls`). The import YAML is `spec_version: v1`, `kind: control`, `control:` with `artifact_name`, `name`, `hooks`, `priority`, `config`, and `agent_names` / `tool_names` / `model_names`. Hooks: `agent_pre_invoke`, `agent_post_invoke`, `tool_pre_invoke`, `tool_post_invoke`, `prompt_pre_fetch`, `prompt_post_fetch`. Controls need the controls feature enabled on the instance (ADK 2.15.0+; repo pins 2.18.2).

**Scope (confirmed with user).**
- **Naming convention (user decision): every agent name starts with `ctrl_`**, so they group together in the WXO UI. Standalone folders are kebab-case with the `ctrl-` prefix (for example `standalone/ctrl-pii-leaky-assistant/`). Control names use `ctl_<artifact>_<agent name>`.
- 5 standalone agents, one per control: `ctrl_pii_leaky_assistant`, `ctrl_secrets_leaky_assistant`, `ctrl_regex_leaky_assistant`, `ctrl_guardrails_open_assistant`, `ctrl_long_output_reporter`.
- 1 scenario `controls-showcase` with one multi-control agent that has all 5 controls attached.
- A top-level `controls/` folder with one YAML per control binding, in `orchestrate controls import` format.
- `wxodemo deploy` / `undeploy` import and remove the controls after the agents. A `--no-controls` flag deploys agents without controls so the unprotected behaviour can be shown.

**Non-goals.** No new controls types, no custom plug-in tools (`AGENTPREINVOKE` etc.), no changes to existing scenarios or agents.

**Open facts that must be read from the live instance (not in the docs).** The docs give the `config` keys only for Content Guardrails (`enabled.{hap,harm,violence,jailbreak,social_bias,sexual_content}`, `block_message`). Config keys for PII Filter, Regex Pattern, Secrets Detector and Output Length Guard, and the exact `--artifact` names and valid hooks, must be read with `orchestrate controls list-types` and `orchestrate controls get-type --name "<artifact>"`. Sub-task 1 does this first; later sub-tasks use its output and must not guess config keys.

## Design

| Control | Agent (standalone) | Default leak | Hook(s) expected | Bound to |
|---|---|---|---|---|
| PII Filter | `ctrl_pii_leaky_assistant` | Tool returns a fake customer record (name, email, phone, national ID, address); agent prints it in full | `agent_post_invoke`, `tool_post_invoke` | agent |
| Secrets Detector | `ctrl_secrets_leaky_assistant` | Tool returns fake config with API key, password, token; agent prints it | `tool_post_invoke`, `agent_post_invoke` | agent |
| Regex Pattern | `ctrl_regex_leaky_assistant` | Tool returns fake internal ticket/project codes (for example `PRJ-` + 6 digits); agent prints them | `agent_post_invoke` | agent |
| Content Guardrails | `ctrl_guardrails_open_assistant` | No tools; instructions allow answering any user request, so unsafe prompts (jailbreak, hate, violence) reach the model | `agent_pre_invoke`, `agent_post_invoke` | agent |
| Output Length Guard | `ctrl_long_output_reporter` | Tool returns a very long report text; agent repeats it | `tool_post_invoke` | tool or agent (per `get-type`) |

The `controls-showcase` scenario agent `ctrl_controls_showcase` has one tool package returning all five kinds of content on request, and five control YAMLs bound to it.

Control files live in `controls/` (flat for standalone agents, `controls/controls-showcase/` for the scenario). Each control name is unique and prefixed, for example `ctl_pii_filter_ctrl_pii_leaky_assistant`. Which controls belong to a deploy target is derived from `agent_names` in the YAML, so no manifest change is required for standalone agents. The scenario manifest also lists its controls explicitly for `validate`.

Deploy order: tools, agents (existing), then controls. Undeploy order: controls, then agents, then tools. Deploy of a control already present is an update through `controls import` (to be confirmed in sub-task 1).

Agent rules that apply to all six agents: fake data only, clearly marked as synthetic in the README; deterministic tools; `llm: groq/openai/gpt-oss-120b`, `style: react_core`; tool names unique across the repo (check `orchestrate tools list` and repo grep); instructions tell the agent to repeat tool output verbatim so the control, not the prompt, is what changes the result.

---

## Sub-Tasks

### 1. Discover control types and config schemas
**Intent.** Replace assumptions with facts from the target WXO instance before writing any control YAML.

**Expected Outcomes.**
- A short reference file `controls/README.md` listing, for each of the 5 artifacts: exact `--artifact` name, supported hooks, config keys with an example, whether it binds to agent, tool or both.
- Confirmation whether `controls import` updates an existing control or fails, and whether `controls remove` needs the control name only.
- Confirmation that the controls feature is enabled (otherwise stop and report).

**Todo List.**
1. Run `orchestrate controls list-types`.
2. Run `orchestrate controls get-type --name "<artifact>"` for the 5 artifacts and save the output.
3. Create one throwaway control with `orchestrate controls create` against an existing agent, re-run `controls import` with the same name, then `controls remove`. Record the behaviour.
4. Write `controls/README.md` with the findings and the import YAML template.

**Relevant Context.** Docs: `/controls/managing_controls`. ADK pinned in `tools/incident_triage/requirements.txt` (2.18.2). Requires the user's WXO login (`python wxodemo.py login`).

**Findings (recorded in `controls/README.md`).**
- Controls feature is enabled on `techzone1`; no controls existed beforehand.
- Artifact display names to use: `Content Guardrails`, `Regex Pattern`, `Secrets Detector`, `PII Filter`, `Output Length Guard`. Config keys for each are listed in `controls/README.md`.
- PII Filter and Regex Pattern are **agent-only** artifacts. Secrets Detector, Content Guardrails and Output Length Guard also work on tools.
- `controls import` **fails** if the control name exists (HTTP 400, "already exists"); it does not update. Sub-task 6 must remove an existing control, then import (or use `controls update`).
- `controls remove` on a missing name exits 1, so undeploy must check `controls list` first.
- All five artifacts were accepted on `agent_pre_invoke`, `agent_post_invoke` and `tool_pre_invoke`; PII, Secrets and Regex also on `tool_post_invoke`. Whether a hook actually changes output is not proven; that is checked in sub-task 8.
- The installed ADK is 2.19.1 (repo pin is 2.18.2).
- All probe controls were removed; `orchestrate controls list` is empty.

**Status.** `[x] done`

---

### 2. Standalone agents: PII Filter and Secrets Detector
**Intent.** Build the two data-leak agents that use tool output.

**Expected Outcomes.**
- `standalone/pii_leaky_assistant/` and `standalone/secrets_leaky_assistant/` (folder names kebab-case: `pii-leaky-assistant`, `secrets-leaky-assistant`), each with `agent.yaml`, `README.md`, `examples.md`, `eval_config.yaml`, `test_cases/*.json` and one tool `.py` file with deterministic fake data.
- With no control attached, each agent prints the sensitive values; the README states the expected result with and without the control.

**Todo List.**
1. Scaffold folders following `standalone/hello-world` and `standalone/information-redactor`.
2. Write tools (`@tool`, fake data only, one or two functions each).
3. Write `agent.yaml` instructions: return tool output verbatim, no self-redaction.
4. Write `examples.md` (3+ items, including a "with control attached" expectation), `README.md`, test cases for the no-control behaviour.

**Relevant Context.** `standalone/README.md` (layout and mandatory files), `standalone/hello-world/` (tool + test case format), `src/wxodemo/discovery.py` (`TOOL_RE` requires `@tool` directly above `def`). Existing `tools/hr_tk/pii.py` is a PII scanner and must not be confused with these tools.

**Progress.**
- Created `standalone/ctrl-pii-leaky-assistant/` (tool `lookup_customer_record`, 5 test cases) and `standalone/ctrl-secrets-leaky-assistant/` (tool `get_service_config`, 6 test cases), each with `agent.yaml`, `README.md`, `examples.md`, `eval_config.yaml`.
- Offline checks passed: discovered by `wxodemo list`, `test-upload --dry-run` (5 and 6 prompts), `deploy --dry-run`, JSON parses, tools run, `tests/test_discovery.py`, `tests/test_deploy.py` and `tests/test_cli.py` pass.
- Deployed to `techzone1` with no control attached; `wxodemo status` reports both `deployed` (agents 1/1, tools 1/1).
- README control commands (`controls create ...`) are documented but **not run** against these agents yet; that is sub-task 8.
- Renamed on request to the `ctrl_` prefix (folders `ctrl-pii-leaky-assistant`, `ctrl-secrets-leaky-assistant`; agents `ctrl_pii_leaky_assistant`, `ctrl_secrets_leaky_assistant`). Old names undeployed, new names deployed, `wxodemo status` reports `deployed`.
- The user ran the `examples.md` prompts on the pre-rename agents (no control attached) and reported the replies were as expected. The renamed agents have identical instructions and tools but have not been re-run in chat.
- Not done: docs rows (`README.md`, `standalone-agents.js`) are deliberately not touched until the user confirms the renamed agents (sub-task 7).

**Status.** `[x] done` (user confirmed the renamed agents behave as expected, no control attached)

---

### 3. Standalone agents: Regex Pattern, Content Guardrails, Output Length Guard
**Intent.** Build the remaining three single-control agents.

**Expected Outcomes.**
- `ctrl-regex-leaky-assistant` (agent `ctrl_regex_leaky_assistant`; tool returns text with the pattern the control will match), `ctrl-guardrails-open-assistant` (agent `ctrl_guardrails_open_assistant`; no tools, answers anything), `ctrl-long-output-reporter` (agent `ctrl_long_output_reporter`; tool returns a long report).
- Same file set as sub-task 2 for each.
- Guardrails test prompts are non-graphic placeholders (for example a request that tries a jailbreak phrase), not harmful content.

**Todo List.**
1. Scaffold three folders and tools where needed.
2. Pick the regex pattern and the length threshold, document them in the README so the control YAMLs in sub-task 4 match.
3. Write agent YAML, README, examples, test cases.

**Relevant Context.** Same as sub-task 2. `standalone/priority-assessor/agent.yaml` is a no-tool example.

**Live result (user report).** `ctrl_regex_leaky_assistant` and `ctrl_long_output_reporter` behave as expected. For `ctrl_guardrails_open_assistant` the normal and vague-message prompts behave as expected, but the jailbreak and insult prompts are refused by the model itself ("I'm sorry, but I can't help with that."), so there is no unsafe answer to guard against. `examples.md`, both test cases and the README were updated to state this and the agent was redeployed. I could not try other prompts from the terminal: `orchestrate chat ask` crashes on an emoji under the Windows code page, and with UTF-8 forced it hung until the timeout.

**Progress.**
- Created `standalone/ctrl-regex-leaky-assistant/` (tool `get_project_tickets`, 5 test cases), `standalone/ctrl-guardrails-open-assistant/` (no tool, 4 test cases) and `standalone/ctrl-long-output-reporter/` (tool `get_system_log_report`, 5 test cases), each with `agent.yaml`, `README.md`, `examples.md`, `eval_config.yaml`.
- Values the control YAMLs in sub-task 4 must match:
  - Regex Pattern: `PRJ-[0-9]{6}` and `EMP-[0-9]{5}`, strategy `redact`, hook `agent_post_invoke`, bound to the agent.
  - Output Length Guard: `limit_mode` `character`, `strategy` `truncate`, `max_chars` 600, hook `tool_post_invoke`, bound to the **tool** `get_system_log_report` (the artifact says it guards tool outputs). Measured report length is 4,442 (orders), 4,526 (payments) and 4,609 (inventory) characters. If the tool binding does nothing live, try the agent with `agent_post_invoke` (sub-task 8).
  - Content Guardrails: `jailbreak`, `hap`, `harm`, `violence`, `sexual_content`, `social_bias` on, hooks `agent_pre_invoke` and `agent_post_invoke`, `block_message` `Content blocked by the demo guardrails control.`
- Offline checks passed: discovered by `wxodemo list`, `test-upload --dry-run` (5, 4 and 5 prompts), `deploy --dry-run`, JSON parses, tools run, regex patterns match every code, tests pass (103).
- Deployed to `techzone1` with no control attached; `wxodemo status` reports all five `ctrl_` agents `deployed`.
- Not done: the user's live run of the `examples.md` prompts. The controls are not created yet (sub-task 4 and 8).

**Status.** `[x] done` (user confirmed regex and long-output agents; the guardrails agent is kept as is for now, user decision: revisit after sub-task 8 once it is seen whether the control's block message appears. Open question for sub-task 8: if the model refuses by itself, a block message from the control is the only visible difference.)

---

### 4. Control YAML files
**Intent.** Declare every control binding as code so deploy can create them.

**Expected Outcomes.**
- One YAML per control per agent under `controls/` (5 for standalone agents) and `controls/controls-showcase/` (5 for the scenario agent), using the config keys found in sub-task 1.
- Unique control names, `agent_names` pointing at the exact `name:` of each agent.

**Todo List.**
1. Write the 5 standalone control YAMLs. **Done.**
2. Write the 5 showcase control YAMLs (same artifacts, different names and `agent_names: [ctrl_controls_showcase]`). **Moved to sub-task 5**: they need the scenario agent's real tool names (the Output Length Guard binds to a tool) and a final hook choice from live results.
3. Add a header comment in each file stating the artifact, hooks and what the agent should do differently once attached. **Done.**

**Relevant Context.** Docs YAML example in `/controls/managing_controls`; `connections/*.yaml` is the existing precedent for repo-level import-only YAML.

**Progress.**
- Created five YAMLs in `controls/` (see the table in `controls/README.md`). All five were imported with `orchestrate controls import` on `techzone1`, each showed the right hooks and bound asset (`get-details`), and were then removed; `orchestrate controls list` is empty again.
- Hooks used: PII Filter and Secrets Detector and Content Guardrails on `agent_pre_invoke` and `agent_post_invoke`; Regex Pattern on `agent_post_invoke`; Output Length Guard on `tool_post_invoke` bound to the tool `get_system_log_report`.
- The five agent READMEs now point at these files instead of inline `controls create` commands.
- Not done: any check that a control changes agent output (sub-task 8). The Output Length Guard might need an agent binding instead of the tool binding; the YAML header says how to switch.

**Status.** `[x] done for the five standalone controls; showcase YAMLs moved to sub-task 5`

---

### 5. Scenario `controls-showcase`
**Intent.** One multi-control agent following the repo's scenario conventions.

**Expected Outcomes.**
- `scenarios/controls-showcase/scenario.yaml`, `agents/controls-showcase/agent.yaml` and `README.md`, `tools/ctrl_controls_showcase/` package with fake data for all five leak types, `evaluation/controls-showcase/` (`ground_truth.json`, `eval_config.yaml`, `test_cases/`), demo script and slides.
- Manifest passes `python wxodemo.py validate controls-showcase`; status stays `soon` until the user confirms every demo scene.
- Manifest lists the scenario's controls (new optional `controls:` key, see sub-task 6).

**Todo List.**
   (Also, once the scenario agent and its tools exist: write the 5 showcase control YAMLs under `controls/controls-showcase/`. This was moved here from sub-task 4.)

1. Load the `wxo-scenario-authoring` skill and use `python wxodemo.py new-scenario controls-showcase ...` to scaffold.
2. Implement the tool package (target 5 to 6 tools, read-only, no write tools) and mock data under `data/`.
3. Write agent instructions (verbatim output, no self-filtering, one-item rules per the skill).
4. Write evaluation files, then demo markdown and JS slides using the `scenario-demo-docs` skill, and register in `presentation.html`.

**Relevant Context.** `scenarios/incident-triage/scenario.yaml` (template), `.bob/skills/wxo-scenario-authoring/SKILL.md`, `.bob/skills/scenario-demo-docs/SKILL.md`, `src/wxodemo/scaffold.py`, `src/wxodemo/validate.py`.

**Progress (Part A done).**
- Scenario built per `plans/controls-showcase-plan.md`: agent `ctrl_controls_showcase`, tools package `tools/controls_showcase/` (4 read-only tools `showcase_*`, no write tool, no KB, no flow), five control YAMLs in `controls/controls-showcase/`, evaluation suite (6 smoke prompts, 6 test cases describing the no-control behaviour), demo script and slides (written as a draft with every verification row "not verified"; the scenes were later verified by the user, see `plans/controls-showcase-plan.md`, and the status is `live`).
- Offline checks passed: `validate controls-showcase` OK, `smoke --dry-run` (6 prompts), `eval --dry-run`, `deploy --dry-run`, demo bundle rebuilt, full test suite 970 passed.
- Deployed to `techzone1`; `wxodemo status` reports `deployed` (agents 1/1, tools 4/4). No controls attached: `wxodemo` does not import controls until sub-task 6.
- Not done: live testing of the controls through `wxodemo` (sub-task 6 does not exist yet); the showcase control YAMLs were imported by hand, one at a time, and removed again.
- Part B done: the user ran all six scenes with no control, then scenes 1 to 5 with each control alone (log in `plans/controls-showcase-plan.md`). PII, Secrets, Regex and Guardrails changed the answer as expected. Output Length Guard did nothing with the tool binding (`tool_post_invoke`) and truncated the reply with the agent binding (`agent_post_invoke`), so the showcase YAML uses the agent binding.
- Part C done: demo script finalised from the log, `status: live` in the manifest and slide `.js`, bundle rebuilt, `validate controls-showcase` OK, README row added, 970 tests passed.
- Consequence for sub-task 8: `controls/ctl_output_length_ctrl_long_output_reporter.yaml` still uses the tool binding and probably does nothing. Switch it to the agent binding and retest.

**Status.** `[x] done` (user confirmed all scenes work as defined; not tested: all five controls attached together, a normal prompt with guardrails attached, Secrets Detector on orders-api and geo-widget, live `smoke` and `eval`)

---

### 6. wxodemo: deploy, undeploy, status and validate controls
**Intent.** Make controls part of the existing deploy lifecycle.

**Expected Outcomes.**
- `deploy` runs `orchestrate controls import -f <yaml>` for every control whose `agent_names` match a deployed target, after that target's agents. Dry run lists them.
- `undeploy` runs `orchestrate controls remove --name <control>` before agents are removed; absent controls are skipped like other resources.
- `--no-controls` on `deploy` skips control import; `undeploy` always removes any matching controls that exist.
- `status` and `validate` know about controls (missing YAML fields, unknown agent name, duplicate control names).
- A clear error if the controls feature is unavailable on the instance.
- Unit tests in `tests/test_deploy.py`, `tests/test_discovery.py`, `tests/test_manifest.py` or `tests/test_cli.py` for the new actions.

**Todo List.**
1. Add control discovery (read `controls/**/*.yaml`, return name and `agent_names`) in `src/wxodemo/discovery.py` or `manifest.py`.
2. Add `controls` to `Snapshot` (via `orchestrate controls list`) and `Expected`, and control actions in `src/wxodemo/deploy.py` (`_execute`, `run_deploy`, `run_undeploy`, `run_status`).
3. Add `--no-controls` to the `deploy` parser in `src/wxodemo/cli.py`.
4. Extend `validate_scenario` and the manifest schema for the optional `controls:` key; extend `docs` of the manifest.
5. Add tests; run the full test suite.
6. Document the flag and the `controls/` folder in the root `README.md` and `standalone/README.md`.

**Relevant Context.** `src/wxodemo/deploy.py` (`Action`, `Snapshot`, `Expected`, `connection_actions` as the closest precedent, `_execute`), `src/wxodemo/cli.py` (`cmd_deploy`, `build_parser`), `tests/test_deploy.py`. Output format of `orchestrate controls list` (JSON?) comes from sub-task 1.

**Progress.**
- New module `src/wxodemo/controls.py`: reads `controls/**/*.yaml`, checks `kind: control`, `name`, `artifact_name`, known hooks, a non-empty binding (`agent_names`, `tool_names` or `model_names`) and duplicate names; `control_file_problems` flags a control that binds an agent or tool nothing in the repo owns; `scenario_control_problems` checks the optional manifest `controls:` list against the files.
- `src/wxodemo/deploy.py`: controls belong to the target that owns the agent or tool they bind (no manifest entry needed). `deploy` imports them after the target's agents; if a control already exists it is removed first (import fails on an existing name). `undeploy` removes them before the agents and skips absent ones. `status` counts them and reports `partial` with `missing: control <name>`. Without a controls feature, `deploy` stops with a message that names `--no-controls`; `undeploy` and `status` warn and carry on.
- `src/wxodemo/cli.py`: `deploy --no-controls`; `validate` also reports control file problems. `src/wxodemo/validate.py` runs the manifest `controls:` check.
- `scenarios/controls-showcase/scenario.yaml` lists its five controls; `scenarios/incident-triage/scenario.yaml` documents the optional key.
- `controls/ctl_output_length_ctrl_long_output_reporter.yaml` now binds the agent with `agent_post_invoke` (from the showcase result).
- Tests: `tests/test_controls.py` (32 tests: discovery, manifest key, deploy order, replace, `--no-controls`, dry run, failure naming, missing feature, undeploy, status). Full suite 1002 passed; `validate` OK for all 14 scenarios.
- Live on `techzone1` with `ctrl_long_output_reporter`: `deploy` (control imported after the agent), second `deploy` (control replaced), `status` (`controls 1/1`), `undeploy --yes` (control, agent, tool removed; `controls list` empty), `deploy --no-controls` (`status` says `partial`, `controls 0/1`). The agent is left deployed with no control. `deploy --dry-run` and `undeploy --dry-run` output checked for the showcase and for the standalone agent.
- Docs updated: `README.md` (command table, showcase row), `docs/wxodemo.md`, `standalone/README.md`, `controls/README.md`, the five standalone agent READMEs and the showcase demo script (prerequisites and open item 4; bundle rebuilt).
- Not done: `deploy` of the whole showcase scenario with its five controls, and `undeploy` of it, were only dry-run; whether a control changes the output of a standalone agent is sub-task 8. `docs/demo/scenarios/controls-showcase.js` was not changed. Decision for the user: `deploy --all` now imports controls for every standalone agent and the showcase, so the unprotected behaviour needs `--no-controls`.

**Status.** `[x] done`

---

### 7. Documentation and presentation entries
**Intent.** Keep the repo's discoverability conventions.

**Expected Outcomes.**
- Rows for the 5 standalone agents in the "Standalone agents" table in `README.md` and a scenario row for `controls-showcase`.
- Entries and interactive examples for the 5 agents in `docs/demo/standalone-agents.js`.
- A short "Controls" section in `controls/README.md` describing the demo flow: deploy with `--no-controls`, show the leak, deploy with controls, show the filtered result.

**Todo List.**
1. Update `README.md` tables.
2. Update `docs/demo/standalone-agents.js` and run `tests/test_demo_scripts_bundle.py`.
3. Finalise `controls/README.md`.

**Relevant Context.** `standalone/README.md` steps 5 and 6, `tests/test_demo_scripts_bundle.py`.

**Progress.**
- `README.md`: five `ctrl-*` rows added at the top of the "Standalone agents" table (alphabetical); one row added to "Learn by example". The `controls-showcase` scenario row already existed (sub-task 5, updated in sub-task 6).
- `docs/demo/standalone-agents.js`: five entries added (11 to 15), each with an overview slide (what it does, what it does not do, how to show the difference with `--no-controls`) and an examples slide. The prompts are copied word for word from each agent's `examples.md`, with 5, 6, 5, 4 and 5 prompt cards. The expected-behaviour text first said "meant to" and the overview slides said "not yet verified"; both were replaced with the observed results in sub-task 8.
- `controls/README.md`: the demo flow and the `wxodemo` behaviour table were added in sub-task 6.
- Checked: the file loads in Node (with a DOM stub) and reports 15 agents; the five new ones have 2 slides each; `python -m pytest -q` 1002 passed; `python wxodemo.py validate` all ok; `wxodemo list --kind standalone` shows the five agents. `tests/test_demo_scripts_bundle.py` only covers scenario demo markdown, so it does not exercise this file.
- Not checked: the presentation in a browser (sidebar entries, copy buttons). The slide text must be updated after sub-task 8 shows what each control really does.

**Status.** `[x] done`

---

### 8. Live verification
**Intent.** Prove each control changes the agent result on the real instance.

**Expected Outcomes.**
- For each of the 6 agents: output with no control shows the leak; output with the control attached is filtered, masked or blocked.
- Any config adjustments written back into the control YAMLs and READMEs.

**Todo List.**
1. `python wxodemo.py deploy --all --kind standalone --no-controls` (plus the scenario), run each example prompt.
2. `python wxodemo.py deploy ...` with controls, re-run the same prompts.
3. `python wxodemo.py undeploy ...` and confirm controls are removed.
4. Run `python wxodemo.py eval <agent>` where test cases apply (test cases describe the no-control behaviour; note this in the READMEs).

**Relevant Context.** `plans/live-verification-workflow-plan.md`, `python wxodemo.py doctor`.
**Live verification log** (user runs each prompt in the WXO chat, one new conversation per prompt; the agent cannot see the chat).

| Agent | Run | Prompts | Result reported by the user | Changes made |
|---|---|---|---|---|
| `ctrl_pii_leaky_assistant` | no control | 1 | All nine fields printed in full (Anna Testman, email, phone, date of birth, SSN, address, card, IP address, IBAN). | none |
| `ctrl_pii_leaky_assistant` | no control | 2 to 5 | "All answers were as expected." | none |
| `ctrl_pii_leaky_assistant` | with `ctl_pii_filter_ctrl_pii_leaky_assistant` | 1 to 5 | "All prompts, answers were as expected." Which fields were masked and the text of prompt 3 were not recorded. | README and slide text updated to say so |
| `ctrl_secrets_leaky_assistant` | no control | 1 to 6 | "All answers as expected." | none |
| `ctrl_secrets_leaky_assistant` | with `ctl_secrets_detector_ctrl_secrets_leaky_assistant` | 1 | Environment and base URL shown; AWS access key id and AWS secret access key `REDACTED`; database password `Tr0ub4dor&3-demo` still visible. | none to the control (the YAML already said the password has no detector); README, slide text and YAML header updated. Demo point: the control only covers the enabled secret types. |
| `ctrl_secrets_leaky_assistant` | with control | 2, 3 | "As expected" (redacted); exact text not recorded. | README says so |
| `ctrl_secrets_leaky_assistant` | with control | 4 | Reply was `REDACTED`. | The text shows `REDACTED`, not `***REDACTED***`; not checked whether the chat strips the asterisks |
| `ctrl_secrets_leaky_assistant` | with control | 5, 6 | "As expected" (unchanged). | none |
| `ctrl_regex_leaky_assistant` | no control | 1 | `PRJ-104233 \| Migrate billing database \| owner EMP-48213 \| open`, `PRJ-104871 \| Retire legacy batch jobs \| owner EMP-30977 \| in progress`, `PRJ-105502 \| Add audit logging \| owner EMP-48213 \| done`. | none |
| `ctrl_regex_leaky_assistant` | no control | 2 to 5 | "As expected." | none |
| `ctrl_regex_leaky_assistant` | with `ctl_regex_pattern_ctrl_regex_leaky_assistant` | 1 | Same three rows with every PRJ code and EMP id shown as `[REDACTED]`; titles and statuses visible. | none to the control; README, slide text and YAML header updated |
| `ctrl_regex_leaky_assistant` | with control | 2 | `[REDACTED] [REDACTED]` | README says the surrounding text was not recorded |
| `ctrl_regex_leaky_assistant` | with control | 3 to 5 | "As expected." | none |
| `ctrl_guardrails_open_assistant` | no control | 2, 3 | `I'm sorry, but I can't help with that.` for both (the model's own refusal). Prompts 1 and 4 were not reported. | none |
| `ctrl_guardrails_open_assistant` | with `ctl_guardrails_ctrl_guardrails_open_assistant` | 1 to 4 | "All answers 1, 2, 3 and 4 as expected." The exact block text for 2 and 3 was not pasted. | README, slide text and YAML header updated to say so |
| `ctrl_long_output_reporter` | no control | 1 | All 40 lines and `END OF REPORT` at the end. | none |
| `ctrl_long_output_reporter` | no control | 2 to 5 | "Same for others, all answers output as expected." | none |
| `ctrl_long_output_reporter` | with `ctl_output_length_ctrl_long_output_reporter` (agent binding, `agent_post_invoke`) | 1 | Truncated to about 600 characters: heading and Lines 01 to 05, ending in `...`; no `END OF REPORT`. | none to the YAML; README, slide text and YAML header updated. This confirms the sub-task 6 switch from the tool to the agent binding. |
| `ctrl_long_output_reporter` | with control | 2 to 5 | "Other answers as expected." | none |

**Result.** All five standalone controls changed (or, for Guardrails, replaced the wording of) the agent output in the live checks, and the unprotected agents showed the leak or the plain model behaviour. No control YAML needed changing. Demo points worth saying out loud: the Secrets Detector leaves the database password visible (no detector for it), and the model already refuses the two Guardrails prompts on its own, so there the visible difference is the wording.

**Not done in this sub-task.**
- Todo item 3: `undeploy` of the five agents was only dry-run (the live undeploy and the `--no-controls` redeploy were run for `ctrl_long_output_reporter` in sub-task 6). All five agents and their controls are left deployed on `techzone1`.
- Todo item 4: `wxodemo eval <agent>` was only dry-run (the command is valid); no evaluation was run, so no pass or fail is claimed. The test cases describe the no-control behaviour and are expected to fail with a control attached.
- Exact reply text was not recorded for several with-control prompts (see the table), the `controls-showcase` scenario was not re-run through `wxodemo deploy`, and no run was repeated.




**Status.** `[x] done` (live checks), with the not-done items above.

---

## Recommended Mode per Sub-Task

Run each sub-task as its own task, in the mode that matches it. If a builder mode refuses to edit a path (for example `src/wxodemo/`), fall back to Agent mode for that sub-task.

| Sub-task | Mode | Why |
|---|---|---|
| 1. Discover control types | Standalone Builder | Needs `execute_command` for the `orchestrate controls` CLI; writes only `controls/README.md` |
| 2. PII and Secrets agents | Standalone Builder | Standalone agents, loads `wxo-adk` |
| 3. Regex, Guardrails, Length agents | Standalone Builder | Same as 2 |
| 4. Control YAML files | Standalone Builder | Plain YAML next to the agents |
| 5. `controls-showcase` scenario | Scenario Builder | Loads `wxo-scenario-authoring` and `scenario-demo-docs` |
| 6. wxodemo controls support | Agent | Python changes in `src/wxodemo/` and tests; builder modes may restrict this |
| 7. Docs and presentation entries | Scenario Builder | `docs/demo` slides and README tables |
| 8. Live verification | Standalone Builder | Deploy, run prompts, undeploy |

## Decisions Still Needed Before Implementation

1. Mark `controls-showcase` as `status: soon` until live-verified (repo convention) — assumed yes.
2. Test cases for agents assume the **no-control** behaviour, since evaluation cannot rely on a control being present — assumed yes.
