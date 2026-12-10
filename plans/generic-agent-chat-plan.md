# Generic agent chat plan

## Overview

Turn `apps/citizen-chat` into a generic chat page that can talk to any agent in the watsonx
Orchestrate instance named in `env.cfg`. A new **agent dropdown** sits to the left of the language
dropdown in the header. It lists every agent in Orchestrate alphabetically, with `cqa_citizen`
selected by default. Picking an agent sends all further messages to that agent. The header title
(upper left) changes to the selected agent's title in the selected language (en / fi / sv).
Chat interaction stays as it is. Agent forms and approvals are not handled (out of scope).

Decisions confirmed with the user:
- Titles: per-agent translated titles for all 19 repo agents in the `.properties` files; other
  agents fall back to their Orchestrate display name, then the technical name.
- Header: generic translated prefix (for example "Agent chat") plus the translated agent title.
- Welcome message: citizen-specific text only for `cqa_citizen`; a generic one for all others.
- Each conversation remembers its agent. Changing the dropdown starts a fresh conversation (fresh
  thread) for the new agent. Clicking an older conversation in History restores its agent in the
  dropdown and header.

Approach in short: server exposes an agent catalog and resolves the agent per request from a name
that must exist in that catalog; the browser stores the agent per conversation and renders the
dropdown and header from i18n keys.

## Findings from the code (grounding)

- `server.py` `create_app(settings, client, agent_id)` holds one fixed `agent_id`; `/api/chat`
  passes it to `iter_orchestrate_stream(...)` in `stream.py`. `ChatRequestBody` has only
  `session_id` and `message`.
- `orchestrate.py` already has `AGENTS_PATH`, `agent_items()` and `resolve_agent_id()` (reads
  `/v1/orchestrate/agents`). Catalog items carry `name` and `id`; a display name field is not
  confirmed in the repo, so the code must read it defensively (only `name` is relied upon).
- `settings.py`: `CITIZEN_CHAT_AGENT` default `cqa_citizen` becomes the default selection.
- Web: `index.html` header has `header-brand` (prefix + title, i18n keys `header.prefix`,
  `header.title`) and `header-language` select; `i18n.js` handles static `data-i18n` and fires
  `onLanguageChange`; `app.js` keeps `state.conversations[]` in sessionStorage and posts
  `{session_id, message}`; `welcome.message` is rendered in `renderMessages()`.
- 19 agents in `agents/*/agent.yaml` (names: `cqa_citizen`, `cqa_maintainer`, `ctrl_controls_showcase`,
  `pipeline_doc_gap`, `field_maintenance`, `incident_triage`, `hr_tk_guide`, `hr_tk_curator`,
  `yel_income_assessment`, `travel_request`, `hr_onboarding`, `pension_disability_triage`,
  `pension_ove_advisor`, `cloud_finops`, `release_readiness`, `rr_security`, `rr_qa`, `rr_ops`,
  `customer_returns`). No `display_name` field in the YAMLs.
- Existing tests that touch this: `tests/test_citizen_chat_endpoints.py` (uses
  `create_app(settings, orchestrate, AGENT_ID)` and asserts the client cannot choose the agent),
  `tests/test_citizen_chat_i18n.py` (create_app call and key parity across languages),
  `tests/test_citizen_chat_orchestrate.py`, `tests/test_citizen_chat_settings.py`.

## Sub-tasks

### 1. Server: agent catalog and per-request agent

**Intent**: Let the server list Orchestrate agents and route a chat request to the chosen one,
without letting the browser send an arbitrary agent ID.

**Expected outcomes**
- `GET /api/agents` returns `{"default": "cqa_citizen", "agents": [{"name": ..., "display_name": ...}]}`
  sorted alphabetically by name (case-insensitive). No IDs or secrets are exposed.
- `POST /api/chat` accepts an optional `agent` (name). Missing means the default agent. An unknown
  name gets HTTP 400. The server maps name to ID from its own catalog.
- Catalog is cached briefly (so a newly deployed agent appears without a restart) and refreshed on
  a miss; failure to read it gives the existing generic error behavior.
- Startup still fails with the existing actionable message if the default agent is not found.

**Todo list**
1. In `orchestrate.py` add a small function that returns the sorted catalog (name, id, optional
   display name) from `agent_items()`; keep `resolve_agent_id` working.
2. In `server.py` replace the fixed `agent_id` in `app.state` with a catalog holder (short TTL cache
   plus lookup by name); keep `create_app` easy to test (inject the catalog/clock).
3. Add `GET /api/agents`; add `agent` to `ChatRequestBody`; resolve name to ID in `/api/chat`;
   reject unknown names with 400 and a fixed message.
4. Keep the thread store keyed by `session_id` (the browser uses a new conversation id per agent,
   so threads never mix agents).
5. Update docstrings and the app title string in `create_app`.

**Relevant context**: `apps/citizen-chat/citizen_chat/server.py`, `orchestrate.py`, `settings.py`
(`DEFAULT_AGENT_NAME`), `stream.py` (`iter_orchestrate_stream(agent_id=...)`).

**Status**: [x] done

### 2. Web UI: agent dropdown and per-conversation agent

**Intent**: Add the dropdown left of the language selector and make the agent part of each
conversation.

**Expected outcomes**
- `#agent-select` appears left of `#language-select`, styled like it, with a visually hidden
  translated label; options are filled from `/api/agents`, alphabetical, `cqa_citizen` selected on
  first load (server `default`).
- Option text is the translated agent title (see sub-task 3); sorting follows the technical name so
  the order does not change with language.
- Changing the dropdown starts a new (or reuses the empty) conversation for that agent; messages
  are sent with `agent` in the `/api/chat` body. Sending is blocked while streaming (same as New
  conversation).
- Each conversation stores its `agent`; older sessionStorage state without `agent` is treated as
  the default agent. Clicking a conversation in History sets the dropdown and header to its agent.
- If `/api/agents` fails, the page keeps working with the default agent only.
- Chat rendering, streaming, rate limit and alerts remain unchanged.

**Todo list**
1. `index.html`: add the select wrapper in `.header-inner` before `.header-language` (same Carbon
   `cds--select` markup and arrow).
2. `styles.css`: lay out the two selects side by side on the right; keep it responsive and
   readable in light and dark themes.
3. `app.js`: load agents on init, populate the dropdown, store `agent` on conversations, include it
   in the chat request, handle dropdown change and History switch, keep dropdown disabled while
   streaming.

**Relevant context**: `apps/citizen-chat/web/index.html` (header), `styles.css`, `app.js`
(`state`, `createConversation`, `switchTo`, `startNewConversation`, `sendMessage`, `init`),
`i18n.js` (`onLanguageChange`).

**Status**: [x] done

### 3. Translated titles, header and welcome message

**Intent**: Header title and welcome text follow the selected agent and language.

**Expected outcomes**
- Header shows a generic translated prefix (for example "Agent chat" / "Agenttichat" /
  "Agentchatt") and the translated title of the selected agent; switching language or agent updates
  it immediately (no reload). Browser tab title updates accordingly.
- `.properties` files (en, fi, sv) contain `agent.title.<technical_name>` for all 19 repo agents.
  Agents without a key show their Orchestrate display name, else the technical name.
- Welcome message: existing `welcome.message` for `cqa_citizen`; a new generic key (with an
  `{agent}` placeholder) for all other agents, translated in all three languages.
- New labels (agent dropdown label/aria) added to all three files; key parity across languages
  holds.

**Todo list**
1. Add keys to `en.properties`, `fi.properties`, `sv.properties`: `header.prefix` (generic),
   `agent.label`, `agent.title.*` (19), `welcome.generic`; keep `header.title` only if still used
   as the default-agent fallback.
2. `app.js`: a helper `agentTitle(name)` using `codeKey('agent.title', name)` with fallback to the
   catalog display name or name; update header text, `document.title`, dropdown option text on
   language and agent change; choose welcome key by agent in `renderMessages()`.
3. Note in the README that Finnish and Swedish titles are machine-written (existing caveat).

**Relevant context**: `apps/citizen-chat/web/i18n/*.properties`, `i18n.js` (`applyTranslations`
only handles static `data-i18n`, so dynamic text is set from `app.js`), `index.html`
(`header-prefix`, `header-title`).

**Status**: [x] done

### 4. Tests

**Intent**: Keep the suite green and cover the new behavior.

**Expected outcomes**
- Existing tests updated for the new `create_app` signature and the "client cannot choose an
  arbitrary agent" rule (now: only catalog names are accepted; unknown name gives 400; IDs are never
  accepted from the client).
- New tests: `/api/agents` sorting and default, chat with and without `agent`, unknown agent,
  catalog refresh on miss, i18n key parity incl. all `agent.title.*` keys for the three languages,
  and a check that every `agents/*/agent.yaml` name has a title key in `en.properties`.

**Todo list**
1. Update `tests/test_citizen_chat_endpoints.py`, `tests/test_citizen_chat_i18n.py`,
   `tests/test_citizen_chat_orchestrate.py` as needed.
2. Add the new test cases listed above.
3. Run `python -m pytest -q tests/test_citizen_chat_*.py` and `ruff` on the touched Python files.

**Relevant context**: `tests/test_citizen_chat_*.py`, `pyproject.toml` (ruff config).

**Status**: [x] done

### 5. Docs

**Intent**: Describe the app as a generic agent chat.

**Expected outcomes**
- `apps/citizen-chat/README.md` updated: purpose, new `GET /api/agents`, `agent` field of
  `POST /api/chat`, replaced "Fixed agent" safeguard (now: agent must be one in the server's
  catalog), known limits (forms and approvals not supported, titles for non-repo agents fall back),
  how to add a title for a new agent, `CITIZEN_CHAT_AGENT` described as the default agent.
- `apps/README.md` entry checked for wording.

**Todo list**
1. Edit the README sections above (mermaid diagram stays; agent node becomes any agent).
2. Check `apps/README.md` and `docs/demo/citizen-qa-demo.md` for statements that are now wrong
   (only fix factual breakage).

**Relevant context**: `apps/citizen-chat/README.md`, `apps/README.md`, `docs/demo/citizen-qa-demo.md`.

**Status**: [x] done

## Out of scope

- Rendering or answering agent forms/approvals (existing flow-blocked fallback stays as is).
- Authentication, non-loopback hosting, renaming the app folder or package.
- Server-side persistence of conversations.

## Open points to verify during implementation

- Whether the Orchestrate agent catalog response includes a display name field (check with
  `scripts/probe_chat.py`-style live call or the ADK docs); the plan only relies on `name` and `id`.
- Whether the catalog includes non-callable entries (for example external or collaborator-only
  agents) that should be filtered; list everything unless the live catalog shows a clear flag.
