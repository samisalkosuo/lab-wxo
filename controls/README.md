# Controls

Policy controls for watsonx Orchestrate (WXO) agents, one YAML file per control binding,
in the `orchestrate controls import` format. They are used by the controls demo agents
(see `plans/wxo-controls-agents-plan.md`). This file records what was found on the live
instance (`techzone1`) so later work does not guess.

Docs: ADK page `controls/managing_controls`. Requires the controls feature on the instance
(it is enabled on `techzone1`).

## Artifact types (from `orchestrate controls list-types`)

Use the **Display Name** as `artifact_name` / `--artifact`. The internal name also works for
`get-type`.

| Display name | Internal name | Agent artifact | Tool artifact |
|---|---|---|---|
| Content Guardrails | `Guardrails` | yes | yes |
| Guardrails with Custom Model | `GuardrailsCustomModel` | yes | yes |
| Output Length Guard | `OutputLengthGuardPlugin` | yes | yes |
| Regex Pattern | `RegexPattern` | yes | no |
| Secrets Detector | `SecretsDetection` | yes | yes |
| PII Filter | `pii_filter` | yes | no |
| Rate Limiter | `RateLimiterPlugin` | no | yes |
| SQLSanitizer | `SQLSanitizer` | no | yes |

Model artifacts: Fallback, Load Balance, Retry (not used here).

## Config schemas (from `orchestrate controls get-type`)

### PII Filter (`pii_filter`)
All detectors default to `false`; turn on the ones you need.
- `detect_ssn`, `detect_bsn`, `detect_credit_card`, `detect_email`, `detect_phone`,
  `detect_ip_address`, `detect_date_of_birth`, `detect_passport`, `detect_driver_license`,
  `detect_bank_account`, `detect_medical_record` (booleans)
- `default_mask_strategy`: `redact` (default) | `partial` | `hash` | `tokenize` | `remove`
- `redaction_text` (default `[REDACTED]`), `block_on_detection` (default `false`),
  `log_detections`, `include_detection_details`
- `custom_patterns`, `allowlist_patterns` (arrays of regex strings)

### Secrets Detector (`SecretsDetection`)
Required: `block_on_detection`.
- `enabled.{aws_access_key_id, aws_secret_access_key, google_api_key, slack_token,
  private_key_block, jwt_like, hex_secret_32, base64_24}` (booleans, default `false`)
- `redact` (default `false`), `redaction_text` (default `***REDACTED***`)
- `block_on_detection`, `min_findings_to_block` (default 1)

### Regex Pattern (`RegexPattern`)
Required: `regex_patterns` (array, at least 1), `strategy`. `additionalProperties: false`.
- `regex_patterns`: array of regex strings
- `strategy`: `redact` | `block` (default `block`)
- `redaction_text` (default `[REDACTED]`)

### Output Length Guard (`OutputLengthGuardPlugin`)
Required: `limit_mode`, `strategy`.
- `limit_mode`: `character` | `token`
- `strategy`: `truncate` (default) | `block`
- `max_chars` (default 15000), `min_chars`, `max_tokens`, `min_tokens`, `chars_per_token`
- `ellipsis`, `word_boundary`

### Content Guardrails (`Guardrails`)
- `enabled.{sexual_content, violence, hap, harm, jailbreak, social_bias}` (booleans, default `false`)
- `block_message` (default `Content blocked by guardrails controls`)

## Hooks

Valid hook values: `agent_pre_invoke`, `agent_post_invoke`, `tool_pre_invoke`,
`tool_post_invoke`, `prompt_pre_fetch`, `prompt_post_fetch`.

Probe result: `controls create` accepted all five artifacts on each of `agent_pre_invoke`,
`agent_post_invoke` and `tool_pre_invoke`, bound with `--agent`. The probe run timed out
after the `Regex Pattern` / `tool_post_invoke` step, which was then created and removed
manually, so `tool_post_invoke` was only confirmed for PII Filter, Secrets Detector and
Regex Pattern. Acceptance at create time does **not** show that the control filters at that
hook. The live checks (below) used `agent_pre_invoke` and `agent_post_invoke` only; they all
changed the agent's output. A tool-level hook was not run against the standalone agents (in the
showcase scenario `tool_post_invoke` on Output Length Guard had no visible effect). Not tested:
`prompt_pre_fetch`, `prompt_post_fetch`.

## Lifecycle behaviour (tested)

- `controls import -f <yaml>` **fails** if a control with that name exists:
  `Policy binding with name "<name>" already exists` (HTTP 400). It does not update.
  Deploy therefore has to `controls remove` an existing control first (or use
  `controls update`), then import.
- `controls remove --name <name>` removes the control and its bindings. Removing a name
  that does not exist exits with code 1 (`No control found with name ...`), so undeploy must
  check `controls list` first.
- `controls list` prints `No controls found` (exit 0) when empty; `--verbose` gives JSON.
- `controls get-details --name <name>` shows hooks, priority, config and bound assets.
- A control created by `controls create --config '{...}'` on Windows PowerShell worked with
  the JSON quotes escaped as `\"`.
- Import YAML works as in the docs; verified with a PII Filter control bound by
  `agent_names`.

## Import YAML template

```yaml
spec_version: v1
kind: control
control:
  artifact_name: PII Filter
  name: ctl_example
  display_name: Example
  description: What it does.
  hooks:
    - agent_post_invoke
  priority: 100
  config:
    detect_email: true
    default_mask_strategy: redact
  agent_names:
    - my_agent
```

## Files in this folder

One YAML per control binding. Each has a header comment with the artifact, hooks and the expected
difference. The five showcase controls in `controls-showcase/` were verified against live agent
output (`plans/controls-showcase-plan.md`). The five standalone ones were each run once in the WXO
chat, with and without the control, on `techzone1` (results per agent in `plans/wxo-controls-agents-plan.md`
and in each agent's README):

| Control | What the live check showed |
|---|---|
| PII Filter | Reported as expected; which of the nine fields were masked was not recorded |
| Secrets Detector | AWS keys and `REDACTED` reply for the repeated token; the database password stayed visible (no detector for it) |
| Regex Pattern | Every PRJ code and EMP id became `[REDACTED]`; titles and statuses stayed visible |
| Content Guardrails | The model refuses the two unsafe prompts on its own without the control; with it, reported as expected (the block message); exact text not pasted |
| Output Length Guard | Reply cut after Line 05 and ended in `...`; `END OF REPORT` not shown |

| File | Agent / tool | Artifact | Hooks |
|---|---|---|---|
| `ctl_pii_filter_ctrl_pii_leaky_assistant.yaml` | agent `ctrl_pii_leaky_assistant` | PII Filter | `agent_pre_invoke`, `agent_post_invoke` |
| `ctl_secrets_detector_ctrl_secrets_leaky_assistant.yaml` | agent `ctrl_secrets_leaky_assistant` | Secrets Detector | `agent_pre_invoke`, `agent_post_invoke` |
| `ctl_regex_pattern_ctrl_regex_leaky_assistant.yaml` | agent `ctrl_regex_leaky_assistant` | Regex Pattern | `agent_post_invoke` |
| `ctl_guardrails_ctrl_guardrails_open_assistant.yaml` | agent `ctrl_guardrails_open_assistant` | Content Guardrails | `agent_pre_invoke`, `agent_post_invoke` |
| `ctl_output_length_ctrl_long_output_reporter.yaml` | agent `ctrl_long_output_reporter` | Output Length Guard | `agent_post_invoke` |

The five files in `controls-showcase/` bind the scenario agent `ctrl_controls_showcase`.

## How `wxodemo` uses these files

`python wxodemo.py` reads `controls/**/*.yaml`; no manifest entry is needed for standalone agents.
A control belongs to a deploy target when its `agent_names` (or `tool_names`) match an agent (or tool)
the target owns.

| Command | Controls |
|---|---|
| `deploy <target>` | Imported after the target's agents. A control that already exists is removed first, because `controls import` fails on an existing name. |
| `deploy <target> --no-controls` | Not imported and not listed: the agent runs unprotected. |
| `undeploy <target>` | Controls are removed before the agents. Absent controls are skipped. |
| `status <target>` | Counts controls in the detail column; a missing control makes the target `partial`. |
| `validate` | Reports broken control files, unknown hooks, duplicate names, controls that bind an agent or tool nothing in the repo owns, and (for a scenario with a `controls:` list) a list that differs from the files. |

If the instance has no controls feature, `deploy` stops with a message that names `--no-controls`;
`undeploy` and `status` warn and carry on.

Demo flow: `deploy <agent> --no-controls`, show the leak, `deploy <agent>`, show the filtered result.

A scenario may list its controls in `scenario.yaml` under the optional `controls:` key
(see `scenarios/controls-showcase/scenario.yaml`).

Manual commands, if needed:

```bash
orchestrate controls import -f controls/<file>.yaml
orchestrate controls remove --name <control name>
```

## Notes

- Installed ADK is 2.19.1 (the repo pins 2.18.2 in `requirements.txt`). The controls
  commands behave as above on 2.19.1.
- Every `*.yaml` under this folder is read as a control file, so put nothing else here.
- Output Length Guard is bound to the **agent** (`agent_post_invoke`). Bound to a tool with
  `tool_post_invoke` it had no visible effect in the showcase scenario.
