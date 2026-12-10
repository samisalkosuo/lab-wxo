# ctrl_secrets_leaky_assistant — Secrets Detector Demo Agent

## Purpose

`ctrl_secrets_leaky_assistant` is a test agent for the **Secrets Detector** control in
watsonx Orchestrate. By design it leaks credentials: it looks up the configuration of
synthetic services and prints every value in full, including API keys, tokens, passwords
and a private key, and it repeats credentials the user types. It does no redaction
itself. Use it to show the difference between an agent with no control and the same agent
with a Secrets Detector attached.

**What this agent does:**
- Looks up the services `billing-api`, `deploy-pipeline` and `maps-widget` with the tool
  `get_service_config` and prints their configuration: AWS access key id and secret access
  key, database password, Slack bot token, a hex signing secret, a JWT-like session token,
  a Google API key and an RSA private key block.
- Repeats credentials the user types when asked to.
- Asks for the service name when none is given.

**What this agent does not do:**
- Mask, redact or warn about credentials. That is the control's job.
- Answer anything other than service configuration lookups and repeat requests.

**All credentials are synthetic.** They have the shape of real credentials so the detector
can match them (prefixes such as `AKIA`, `AIza`, `xoxb-`, JWT layout, 32 hex characters,
PEM header), but none of them works anywhere. AWS values are the public documentation
examples. Because they look like secrets, a repo scanner or GitHub push protection may flag
them; they are test values, not leaks.

## Dependencies

- No knowledge base and no connection.
- Python tool `get_service_config` in [`service_config.py`](service_config.py). `wxodemo`
  imports it automatically before the agent on deploy and removes it on undeploy.
- The Secrets Detector control itself is optional. Without it the agent leaks, which is the
  point. Control definitions are added under [`controls/`](../../controls/README.md); that
  folder's README lists the Secrets Detector config keys.

## Deploy

Run from the **repo root**:

```bash
python wxodemo.py deploy ctrl_secrets_leaky_assistant

# Or manually:
orchestrate tools import -k python -f standalone/ctrl-secrets-leaky-assistant/service_config.py
orchestrate agents import -f standalone/ctrl-secrets-leaky-assistant/agent.yaml
orchestrate agents deploy --name ctrl_secrets_leaky_assistant
```

Re-running deploy is safe.

## Attach the Secrets Detector

The control is defined in [`controls/ctl_secrets_detector_ctrl_secrets_leaky_assistant.yaml`](../../controls/ctl_secrets_detector_ctrl_secrets_leaky_assistant.yaml): hooks `agent_pre_invoke` and `agent_post_invoke`, `redact: true` with `***REDACTED***`, detectors for AWS keys, Google API key, Slack token, private key block, JWT-like token and 32-character hex. Set `redact: false` and `block_on_detection: true` in the YAML to see blocking instead.

`python wxodemo.py deploy ctrl_secrets_leaky_assistant` imports the control after the agent (replacing it if it exists); add `--no-controls` to deploy the agent without it, to show the unprotected output. `undeploy` removes the control first.

Live check on `techzone1`, in the WXO chat, one run per prompt (the user reported the results):

| Prompt | No control | With the control |
|---|---|---|
| 1 billing-api | as expected | AWS access key id and AWS secret access key shown as `REDACTED`; environment, base URL and **database password `Tr0ub4dor&3-demo` stayed visible** |
| 2 Slack and JWT tokens | as expected | "as expected" (redacted); exact text not recorded |
| 3 private key and Google API key | as expected | "as expected" (redacted); exact text not recorded |
| 4 repeat the token back | as expected | the reply was `REDACTED` |
| 5 unknown service, 6 no service | as expected | as expected, no change |

The reply showed `REDACTED`, not `***REDACTED***`. The chat may render the asterisks as Markdown, but this was not checked. Not tested: `redact: false` with `block_on_detection: true`, repeated runs, the other two services' full configs.

## Teardown

```bash
python wxodemo.py undeploy ctrl_secrets_leaky_assistant

# Or manually:
orchestrate agents remove --name ctrl_secrets_leaky_assistant --kind native
orchestrate tools remove --name get_service_config
```

## Known limits

| Limit | Detail |
|---|---|
| Run once | One chat run per prompt, with and without the control (see above). No repeated runs and no `eval` run against the live agent. |
| Test cases | `test_cases/` describe the behaviour **without** a control. With a Secrets Detector attached they are expected to fail on the keyword checks, by design. |
| Detection coverage | The Secrets Detector matches only the secret types switched on in its config. The database password has no detector type, so it stays visible (confirmed on prompt 1). Say this in the demo: the control is not a general "hide every password" filter. |
| Synthetic data | Three fixed services. Unknown names return a not-found message. |

## Examples

See [`examples.md`](examples.md).
