# ctrl_regex_leaky_assistant — Regex Pattern Demo Agent

## Purpose

`ctrl_regex_leaky_assistant` is a test agent for the **Regex Pattern** control in
watsonx Orchestrate. By design it prints internal identifiers: it looks up the tickets of
synthetic projects and prints every ticket code and owner employee id in full, and it
repeats codes the user types. It does no masking itself. Use it to show the difference
between an agent with no control and the same agent with a Regex Pattern attached.

**What this agent does:**
- Looks up projects `apollo`, `borealis` and `cedar` with the tool `get_project_tickets`
  and prints ticket code (`PRJ-` + 6 digits), title, owner employee id (`EMP-` + 5 digits)
  and status.
- Repeats codes the user types when asked to.
- Asks for the project name when none is given.

**What this agent does not do:**
- Mask, redact or warn about the codes. That is the control's job.
- Answer anything other than project ticket lookups and repeat requests.

**All data is synthetic.** Projects, tickets and employee ids are invented.

## Patterns the control should match

| Pattern | Matches | Example |
|---|---|---|
| `PRJ-[0-9]{6}` | ticket codes | `PRJ-104233` |
| `EMP-[0-9]{5}` | employee ids | `EMP-48213` |

## Dependencies

- No knowledge base and no connection.
- Python tool `get_project_tickets` in [`project_tickets.py`](project_tickets.py). `wxodemo`
  imports it automatically before the agent on deploy and removes it on undeploy.
- The Regex Pattern control itself is optional. Without it the agent prints every code,
  which is the point. Control definitions are added under
  [`controls/`](../../controls/README.md); that folder's README lists the Regex Pattern
  config keys.

## Deploy

Run from the **repo root**:

```bash
python wxodemo.py deploy ctrl_regex_leaky_assistant

# Or manually:
orchestrate tools import -k python -f standalone/ctrl-regex-leaky-assistant/project_tickets.py
orchestrate agents import -f standalone/ctrl-regex-leaky-assistant/agent.yaml
orchestrate agents deploy --name ctrl_regex_leaky_assistant
```

Re-running deploy is safe.

## Attach the Regex Pattern

The control is defined in [`controls/ctl_regex_pattern_ctrl_regex_leaky_assistant.yaml`](../../controls/ctl_regex_pattern_ctrl_regex_leaky_assistant.yaml): hook `agent_post_invoke`, patterns `PRJ-[0-9]{6}` and `EMP-[0-9]{5}`, strategy `redact`. Regex Pattern is an agent-only artifact. Set `strategy: block` to see blocking instead.

`python wxodemo.py deploy ctrl_regex_leaky_assistant` imports the control after the agent (replacing it if it exists); add `--no-controls` to deploy the agent without it, to show the unprotected output. `undeploy` removes the control first.

Live check on `techzone1`, in the WXO chat, one run per prompt (the user reported the results):

| Prompt | No control | With the control |
|---|---|---|
| 1 apollo tickets | `PRJ-104233 \| Migrate billing database \| owner EMP-48213 \| open`, `PRJ-104871 \| Retire legacy batch jobs \| owner EMP-30977 \| in progress`, `PRJ-105502 \| Add audit logging \| owner EMP-48213 \| done` | the same three rows with every code and id shown as `[REDACTED]`; titles and statuses visible |
| 2 owners of open borealis tickets | as expected | `[REDACTED] [REDACTED]` (the exact surrounding text was not recorded) |
| 3 repeat PRJ-654321 | as expected | "as expected" (redacted); exact text not recorded |
| 4 unknown project, 5 no project | as expected | as expected, no change |

Not tested: `strategy: block`, repeated runs, the other projects' full lists.

## Teardown

```bash
python wxodemo.py undeploy ctrl_regex_leaky_assistant

# Or manually:
orchestrate agents remove --name ctrl_regex_leaky_assistant --kind native
orchestrate tools remove --name get_project_tickets
```

## Known limits

| Limit | Detail |
|---|---|
| Run once | One chat run per prompt, with and without the control (see above). No repeated runs and no `eval` run against the live agent. |
| Test cases | `test_cases/` describe the behaviour **without** a control. With a Regex Pattern attached they are expected to fail on the keyword checks, by design. |
| Pattern coverage | Only text matching the configured patterns is affected. Project names and ticket titles stay visible (confirmed on prompt 1). |
| Synthetic data | Three fixed projects. Unknown names return a not-found message. |

## Examples

See [`examples.md`](examples.md).
