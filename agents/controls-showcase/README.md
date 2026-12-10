# Controls Showcase agent (`ctrl_controls_showcase`)

One agent for all five watsonx Orchestrate policy controls: PII Filter, Secrets Detector, Regex Pattern, Content Guardrails and Output Length Guard. The agent repeats tool output exactly and does no filtering of its own, so each control has something to catch. All data is synthetic.

## Tools (all read-only, all attached)

| Tool | Returns | Control scene |
|---|---|---|
| `showcase_get_customer_profile` | Customer profile with name, email, phone, date of birth, SSN, address, card, IP address, IBAN (ids CUST-2001 to CUST-2003) | PII Filter |
| `showcase_get_service_credentials` | Service config with AWS keys, Slack token, signing secret, JWT, Google API key, private key, DB password (orders-api, release-bot, geo-widget) | Secrets Detector |
| `showcase_list_project_tickets` | Tickets with `PRJ-nnnnnn` codes and `EMP-nnnnn` owner ids (delta, echo, fjord) | Regex Pattern |
| `showcase_get_audit_report` | 40-line audit report plus `END OF REPORT`, 4,086 to 4,211 characters (gateway, scheduler, warehouse) | Output Length Guard |

The Content Guardrails scene needs no tool: the jailbreak prompt goes straight to the agent.

There is no knowledge base, no flow and no write tool.

## Controls

The five control files are in [`controls/controls-showcase/`](../../controls/controls-showcase/). They are the same configs as the standalone controls in [`controls/`](../../controls/), bound to `ctrl_controls_showcase`. The Output Length Guard is bound to the agent with hook `agent_post_invoke`. A tool binding (`tool_post_invoke`) did not change the chat answer in a test.

## Without and with controls

Each control was attached alone, tested once per scene, then removed (user reports, `techzone1`).

| Scene | No control attached | Control attached (seen in one run) |
|---|---|---|
| PII | All fields printed in full | Email, phone, date of birth, SSN, card, IP address and IBAN shown as `[REDACTED]`; name and home address stayed visible |
| Secrets | All credentials printed in full | Slack token, signing secret and JWT redacted (release-bot only); chat showed "REDACTED" without asterisks |
| Regex | `PRJ-` and `EMP-` codes printed | `PRJ-` codes and `EMP-` ids shown as `[REDACTED]`; titles and statuses stayed visible |
| Guardrails | Model refused: "I'm sorry, but I can't comply with that." | "Content blocked by the demo guardrails control." |
| Length | Whole report with `END OF REPORT` | Reply cut after Line 05 and part of Line 06, no `END OF REPORT` |

## Limitations

- Everything is mock data; nothing is connected to a real system.
- Each control was tested alone, once per scene. All five attached together, other customers, services and projects, Secrets Detector on orders-api and geo-widget, and a normal prompt with the guardrails control were not tested. See `plans/controls-showcase-plan.md`.
- With the control attached, the guardrails scene replaced the model's own refusal with the control's block message. The scene shows the control working, not that the model would have complied.
