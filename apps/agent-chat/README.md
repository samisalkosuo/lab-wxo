# Agent chat

Generic chat page for any agent of the watsonx Orchestrate instance in `env.cfg`, to demo
external use of agents. It started as the public chat for the `cqa_citizen` agent (scenario
`citizen-qa`), which is still the default agent. A small FastAPI server relays a user's message to
the selected agent and streams the answer back to a Carbon Design chat page that runs in the
browser.

The app runs on **localhost only**. The server binds to `127.0.0.1` and refuses to start on any
other host. Orchestrate credentials stay on the server and are never sent to the browser.

```mermaid
flowchart LR
    Browser[Carbon chat UI] -->|POST /api/chat| Server[FastAPI on 127.0.0.1]
    Server -->|SSE stream| Browser
    Server -->|API key to bearer token| IAM[IBM IAM or MCSP]
    Server -->|run stream, live environment, thread id| WXO[watsonx Orchestrate]
    WXO --> Agent[selected agent]
```

## Install

From the repo root:

```powershell
python -m pip install -r apps/requirements.txt
```

This installs FastAPI and uvicorn for the server, plus `httpx`, which is only needed to run the
app tests (FastAPI's `TestClient`).

The server reuses `wxodemo.config` and `wxodemo.chats` from `src/`. If you installed the repo
with `pip install -e .` nothing else is needed; otherwise `agent_chat` adds the repo `src/`
folder to `sys.path` itself.

## Configure

Credentials come from `env.cfg` (see `env.cfg.example`). Real environment variables override
the file, and when all three required values are set in the environment `env.cfg` is not needed.

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `WXO_API_KEY` | from `env.cfg` | Orchestrate API key |
| `WXO_URL` | from `env.cfg` | Service instance URL |
| `WXO_ENV_NAME` | from `env.cfg` | Environment name |
| `WXO_ENV_TYPE` | `ibm_iam` | `ibm_iam`, or `mcsp` for AWS-hosted instances |
| `agent_chat_AGENT` | `cqa_citizen` | Default agent (selected on first load); must exist at startup |
| `agent_chat_HOST` | `127.0.0.1` | Loopback address only (`127.0.0.1`, `::1`, `localhost`) |
| `agent_chat_PORT` | `8080` | Port |
| `agent_chat_MAX_MESSAGE_CHARS` | `1000` | Longest accepted message |
| `agent_chat_RATE_LIMIT_MESSAGES` | `10` | Messages allowed per window and session |
| `agent_chat_RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate limit window |

The default agent must be deployed first: `python wxodemo.py deploy citizen-qa`. Any other agent
of the instance can be chosen in the page.

## Run

From this folder:

```powershell
cd apps/agent-chat
python -m agent_chat
```

Then open `http://127.0.0.1:<port>` in a browser (`http://127.0.0.1:8080` with the defaults).
Stop the server with Ctrl+C.

Startup fails with an actionable message (exit code 2) if the configuration is incomplete, the
host is not a loopback address, the instance cannot be reached, or the agent is not found. The
API key and tokens are never printed or logged.

## What the page does

- An **agent dropdown** in the header, left of the language dropdown. It lists every visible
  (not `hidden`) agent of the Orchestrate instance alphabetically by its technical name (for example `cqa_citizen`, `entity_extractor`), with the default
  agent selected. Picking an agent starts a new conversation with that agent; nothing else is
  needed. Opening an older conversation from History switches the dropdown back to that
  conversation's agent. The list is cached for 60 seconds on the server, and an agent that was
  just deployed is found when it is chosen.
- The **title in the upper left** is the selected agent's title in the selected language
  (`agent.title.<agent name>` in `web/i18n/*.properties`). The dropdown itself always shows the technical agent name.
  An agent without a title key shows its Orchestrate display name, otherwise its name. To add a
  title, add the key to all three `.properties` files.
- The welcome message is the citizen text for `cqa_citizen` and a generic one for other agents.
- A left sidebar with a **New conversation** button and a **History** list. Each conversation
  keeps its own agent and agent thread, so switching back to an earlier one continues where it
  stopped.
- Streamed answers, a typing indicator, a character counter, and visible error and rate-limit
  messages (with a countdown when the limit is hit).
- A **language dropdown** in the header (upper right corner) lets the user pick **English**,
  **Suomi** or **Svenska**. The choice is kept for the duration of the browser tab via
  `sessionStorage`; on the first visit the browser's preferred language is used (if it is one of
  the three supported languages, otherwise English). Switching language immediately re-translates
  all static text, button labels and announcements.
- Light and dark theme that follows the browser preference; keyboard and screen-reader friendly.
- Agent text is shown as plain text (never as HTML); line breaks are kept so citations such as
  entry ID, version and effective date stay readable.
- **History lives in the browser tab only** (`sessionStorage`, key `agent_chat_state_v1`).
  Closing the tab clears it. Nothing is stored on the server side beyond the in-memory
  conversation-to-thread map described below.
- Carbon styles, Carbon Web Components and IBM Plex are loaded from a CDN, so the browser needs
  internet access. There is no Node build step.

## Safeguards

- **Loopback only**: any other `agent_chat_HOST` is rejected at startup.
- **Input limit**: empty messages and messages over `agent_chat_MAX_MESSAGE_CHARS` get HTTP 400.
- **Rate limit per session**: a sliding window; the answer is HTTP 429 with a `Retry-After`
  header.
- **Generic errors**: failures talking to Orchestrate reach the browser as one fixed message;
  details go only to the server log, with secrets masked. The API docs endpoints are disabled.
- **Agents come from the server's catalog**: the request names an agent, and the server maps
  the name to an ID with its own catalog of the instance. Agent IDs are never sent to the browser
  or accepted from it; an unknown name gets HTTP 400.

## Live environment and feedback

Chats run through `POST /v1/orchestrate/runs/stream` in the agent's **`live` environment** (an agent
without a live environment runs as its draft). That is what makes the WXO Home dashboard count the
chat as live usage and show its thumbs up/down feedback under the **Live agents only** filter. The
older `chat/completions` endpoint cannot be pointed at an environment, and its feedback only showed
under "all environments". The same applies to [`traffic-gen`](../../traffic-gen/README.md).

## Known limits

- Conversation threads are held in memory. After a server restart an old conversation in the
  browser still shows its messages, but the agent starts a new thread and does not remember the
  earlier turns.
- Agents that need approval forms or other interactive steps are not supported; the chat only
  shows text. The `cqa_citizen` handoff flow (`cqa_request_handoff`) has no form, so it completes
  in one turn. If any flow pauses the thread for input (a form
  item, a `flow.slot.listen` event, only the "A new flow has started" notice, or the "continuing the
  flow now" reply), the app adds a short note, forgets the server-side thread and the next message
  starts a fresh thread. The agent does not remember the earlier turns of that conversation.
- There is **no authentication**. Do not expose the port beyond localhost (no tunnel, no reverse
  proxy, no port forwarding).
- `POST /api/session/reset` still exists on the server (it forgets the thread of a session) but
  the page does not call it.
- **Agent replies and some server messages are not translated.** The agent always answers in the
  language the citizen writes in (decided by the `citizen-qa` scenario). The HTTP 400 and 429
  error details from the server are also not translated (the browser shows its own rate-limit
  countdown, and 400 cases are blocked in the browser first). The three server notices that
  citizens can see (`form_fallback`, `flow_reset`, `generic_error`) are translated.
- The Finnish and Swedish translations are machine-written and should be reviewed by a native
  speaker before real use.

## API

| Method and path | Purpose |
| :--- | :--- |
| `GET /health`, `GET /api/health` | `{"status": "ok"}`, no configuration details |
| `GET /api/config` | `{"max_message_chars": <int>}`, used by the character counter |
| `GET /api/agents` | `{"default": "<name>", "agents": [{"name", "display_name"}]}` sorted by name; no IDs; 503 if the catalog cannot be read |
| `POST /api/chat` | Body `{"session_id", "message", "agent"?}` (`agent` is a name; missing means the default agent, unknown means 400); answers with server-sent events `delta`, `done`, `notice`, or `error` |
| `POST /api/session/reset` | Body `{"session_id"}`; forgets the thread of that session |
| `GET /` and static files | The chat page from `web/` |

**SSE events from `POST /api/chat`:**

| Event | Payload | Description |
| :--- | :--- | :--- |
| `delta` | `{"text": "…"}` | A chunk of the assistant's reply |
| `done` | `{"session_id": "…"}` | Stream finished successfully |
| `notice` | `{"code": "form_fallback"\|"flow_reset", "text": "<English fallback>"}` | Server notice appended to the assistant bubble; the browser translates by `code` |
| `error` | `{"code": "generic_error", "message": "<English>"}` | Streaming error; displayed as an alert |

## Tests

The tests are in the repo-level `tests/` folder (`tests/test_agent_chat_*.py`) and run with the
rest of the suite. They use no network, no login and no `env.cfg`:

```powershell
python -m pytest -q tests/test_agent_chat_settings.py tests/test_agent_chat_session.py `
    tests/test_agent_chat_stream.py tests/test_agent_chat_orchestrate.py `
    tests/test_agent_chat_endpoints.py tests/test_agent_chat_i18n.py
```

The endpoint and i18n served-file tests need FastAPI and `httpx`
(`python -m pip install -r apps/requirements.txt`) and are skipped when they are missing; the
other test files run without them.

## Layout

```text
agent_chat/
  settings.py      Settings, env.cfg + environment overlay, loopback check
  orchestrate.py   TokenProvider (refreshing), OrchestrateClient, AgentCatalog, resolve_agent_id
  session.py       SessionStore: session -> thread map and sliding-window rate limiter
  stream.py        ChatStreamParser, SSE formatting, streaming call to Orchestrate
  server.py        create_app (routes, static mount), run_server, main
  __main__.py      python -m agent_chat
web/
  index.html       Chat page; English text as the no-JS / pre-load default
  styles.css       Carbon-based styles, light/dark themes, language switcher
  app.js           Chat application logic (module script)
  i18n.js          Translation loader: parseProperties, t(), tn(), setLanguage(), …
  i18n/
    en.properties  English translations (source of truth / fallback)
    fi.properties  Finnish translations
    sv.properties  Swedish translations
scripts/
  probe_chat.py    live probe of the older chat completions stream (needs a real instance)
```

## Translations

Translation files live in `web/i18n/` as UTF-8 `.properties` files. The format is:

```
# comment
key=value with {placeholder} tokens
plural.key.one={count} item
plural.key.other={count} items
```

- Lines starting with `#` are comments and are ignored.
- `{name}` tokens are replaced at runtime (names must match across all languages).
- Plural variants use `.one` (singular) and `.other` (all other counts); `{count}` is always
  available inside a plural value.
- `\n` in a value becomes a newline character when displayed.
- English (`en.properties`) is the fallback: a key missing from `fi` or `sv` falls back to the
  English value silently.

**To change a translation:** edit the value for the key in the relevant `.properties` file.
No build step is needed; refresh the page (hard-reload to bypass the cache).

**To add a new language:**

1. Create `web/i18n/<code>.properties` with every key from `en.properties` translated.
2. Add `'<code>'` to the `LANGUAGES` array in `web/i18n.js`.
3. Add an `<option value="<code>" lang="<code>">…</option>` inside `#language-select` in
   `index.html`.
4. Add `language.name.<code>=<Name>` to **all** existing `.properties` files.
5. Add a test case for the new language in `tests/test_agent_chat_i18n.py` by adding `'<code>'`
   to `_LANGUAGES` (or by running the existing tests to confirm coverage).
