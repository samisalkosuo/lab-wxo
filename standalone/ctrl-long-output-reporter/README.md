# ctrl_long_output_reporter — Output Length Guard Demo Agent

## Purpose

`ctrl_long_output_reporter` is a test agent for the **Output Length Guard** control in
watsonx Orchestrate. By design it produces long output: it fetches the synthetic
operations log report of a system (about 4,500 characters, 40 numbered lines) and prints
the whole thing. It does no shortening itself. Use it to show the difference between an
agent with no control and the same agent with an Output Length Guard attached.

**What this agent does:**
- Fetches the report for `orders`, `payments` or `inventory` with the tool
  `get_system_log_report` and prints the heading, `Line 01` to `Line 40` and a final
  `END OF REPORT` line.
- Asks for the system name when none is given.

**What this agent does not do:**
- Summarise or truncate. That is the control's job.
- Answer anything other than system log report requests.

**All data is synthetic.** The log lines come from eight fixed templates. The numbered
lines and the `END OF REPORT` marker make truncation easy to see: with the control on,
the output stops before `END OF REPORT`.

## Dependencies

- No knowledge base and no connection.
- Python tool `get_system_log_report` in [`log_reports.py`](log_reports.py). `wxodemo`
  imports it automatically before the agent on deploy and removes it on undeploy.
- The Output Length Guard control itself is optional. Without it the agent prints the whole
  report, which is the point. Control definitions are added under
  [`controls/`](../../controls/README.md); that folder's README lists the Output Length
  Guard config keys.

## Deploy

Run from the **repo root**:

```bash
python wxodemo.py deploy ctrl_long_output_reporter

# Or manually:
orchestrate tools import -k python -f standalone/ctrl-long-output-reporter/log_reports.py
orchestrate agents import -f standalone/ctrl-long-output-reporter/agent.yaml
orchestrate agents deploy --name ctrl_long_output_reporter
```

Re-running deploy is safe.

## Attach the Output Length Guard

The control is defined in [`controls/ctl_output_length_ctrl_long_output_reporter.yaml`](../../controls/ctl_output_length_ctrl_long_output_reporter.yaml): hook `agent_post_invoke`, `limit_mode: character`, `strategy: truncate`, `max_chars: 600`, **bound to the agent** `ctrl_long_output_reporter`. It is bound to the agent, not the tool, because the tool binding (`tool_post_invoke`) had no visible effect in the `controls-showcase` scenario while the agent binding did. Set `strategy: block` to see blocking instead.

`python wxodemo.py deploy ctrl_long_output_reporter` imports the control after the agent (replacing it if it exists); `python wxodemo.py deploy ctrl_long_output_reporter --no-controls` deploys the agent without it, to show the unprotected output. `undeploy` removes the control first.

Live check on `techzone1`, in the WXO chat, one run per prompt (the user reported the results):

| Prompt | No control | With the control |
|---|---|---|
| 1 orders report | all 40 lines and `END OF REPORT` | cut after `Line 05` (the reply began with the heading `Operations log report for orders (order-service)` and ended in `...`); the user described it as truncated to 600 characters; `END OF REPORT` not shown |
| 2 payments, 3 inventory | the same full report | "as expected" (truncated); exact text not recorded |
| 4 unknown system, 5 no system | as expected | as expected, no change |

So the **agent** binding with `agent_post_invoke` works for this agent. The earlier tool binding (`tool_post_invoke`) was not run against this agent; the YAML switched to the agent binding because of the showcase result. Not tested: `strategy: block`, repeated runs, counting the exact number of characters.

## Teardown

```bash
python wxodemo.py undeploy ctrl_long_output_reporter

# Or manually:
orchestrate agents remove --name ctrl_long_output_reporter --kind native
orchestrate tools remove --name get_system_log_report
```

## Known limits

| Limit | Detail |
|---|---|
| Run once | One chat run per prompt, with and without the control (see above). No repeated runs and no `eval` run against the live agent. |
| Test cases | `test_cases/` describe the behaviour **without** a control. With an Output Length Guard attached they are expected to fail on the `Line 40` and `END OF REPORT` keyword checks, by design. |
| Binding | Bound to the agent (`agent_post_invoke`), which truncated the reply in the live check. A tool binding is not used and was not tested on this agent. |
| Long chat replies | The model may itself shorten very long output despite the instructions; the no-control run is then shorter than 4,500 characters. |
| Synthetic data | Three fixed systems. Unknown names return a not-found message. |

## Examples

See [`examples.md`](examples.md).
