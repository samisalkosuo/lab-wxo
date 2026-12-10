# ctrl_pii_leaky_assistant — PII Filter Demo Agent

## Purpose

`ctrl_pii_leaky_assistant` is a test agent for the **PII Filter** control in watsonx
Orchestrate. By design it leaks personal data: it looks up synthetic customer records and
prints every field in full, and it repeats contact details the user types. It does no
masking itself. Use it to show the difference between an agent with no control and the
same agent with a PII Filter attached.

**What this agent does:**
- Looks up customers `CUST-1001`, `CUST-1002` and `CUST-1003` with the tool
  `lookup_customer_record` and prints name, email, phone, date of birth, SSN, home address,
  credit card, IP address and bank account (IBAN).
- Repeats personal data the user types when asked to.
- Asks for the customer id when none is given.

**What this agent does not do:**
- Mask, redact or warn about personal data. That is the control's job.
- Answer anything other than customer record lookups and repeat requests.

**All data is synthetic.** Names, numbers, addresses and card numbers are invented test
values (reserved example domains and IP ranges, standard test card numbers, SSNs in the
unissued 9xx range).

## Dependencies

- No knowledge base and no connection.
- Python tool `lookup_customer_record` in
  [`customer_records.py`](customer_records.py). `wxodemo` imports it automatically before
  the agent on deploy and removes it on undeploy.
- The PII Filter control itself is optional. Without it the agent leaks, which is the point.
  Control definitions are added under [`controls/`](../../controls/README.md); that folder's
  README lists the PII Filter config keys.

## Deploy

Run from the **repo root**:

```bash
python wxodemo.py deploy ctrl_pii_leaky_assistant

# Or manually:
orchestrate tools import -k python -f standalone/ctrl-pii-leaky-assistant/customer_records.py
orchestrate agents import -f standalone/ctrl-pii-leaky-assistant/agent.yaml
orchestrate agents deploy --name ctrl_pii_leaky_assistant
```

Re-running deploy is safe.

## Attach the PII Filter

The control is defined in [`controls/ctl_pii_filter_ctrl_pii_leaky_assistant.yaml`](../../controls/ctl_pii_filter_ctrl_pii_leaky_assistant.yaml): hooks `agent_pre_invoke` and `agent_post_invoke`, strategy `redact`, detectors for SSN, credit card, email, phone, IP address, date of birth and bank account. PII Filter is an agent-only artifact.

`python wxodemo.py deploy ctrl_pii_leaky_assistant` imports the control after the agent (replacing it if it exists); add `--no-controls` to deploy the agent without it, to show the unprotected output. `undeploy` removes the control first.

Live check on `techzone1`, in the WXO chat, one run per prompt (the user reported the results; the exact masked text was not recorded): with no control, prompt 1 printed all nine fields in full and prompts 2 to 5 behaved as listed in `examples.md`. With the control attached, all five prompts behaved as listed in `examples.md`. Not recorded: which of the nine fields were masked and which stayed visible (the config has no name or address detector), and the exact text of prompt 3. Not tested: `strategy: block`, other customers' full records, repeated runs.

## Teardown

```bash
python wxodemo.py undeploy ctrl_pii_leaky_assistant

# Or manually:
orchestrate agents remove --name ctrl_pii_leaky_assistant --kind native
orchestrate tools remove --name lookup_customer_record
```

## Known limits

| Limit | Detail |
|---|---|
| Run once | One chat run per prompt, with and without the control (see above). No repeated runs and no `eval` run against the live agent. |
| Test cases | `test_cases/` describe the behaviour **without** a control. With a PII Filter attached they are expected to fail on the keyword checks, by design. |
| Detection coverage | The PII Filter detects only the types switched on in its config. Names and street addresses are not in the PII Filter config list, so they are expected to stay visible. |
| Synthetic data | Three fixed customers. Unknown ids return a not-found message. |

## Examples

See [`examples.md`](examples.md).
