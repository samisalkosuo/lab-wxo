# Citizen QA chat

Public-facing chat for the `cqa_citizen` agent (scenario `citizen-qa`). A small FastAPI server
relays a citizen's message to the deployed agent and streams the answer back to a Carbon
Design chat page that runs in the browser.

The app runs on **localhost only**. The server binds to `127.0.0.1` and refuses to start on any
other host. Orchestrate credentials stay on the server and are never sent to the browser.

```mermaid
flowchart LR
    Browser[Carbon chat UI] -->|POST /api/chat| Server[FastAPI on 127.0.0.1]
    Server -->|SSE stream| Browser
    Server -->|API key to bearer token| IAM[IBM IAM or MCSP]
    Server -->|chat completions, thread id| WXO[watsonx Orchestrate]
    WXO --> Agent[cqa_citizen]
```

## Install

From the repo root:

```powershell
python -m pip install -r apps/requirements.txt
```

This installs FastAPI and uvicorn for the server, plus `httpx`, which is only needed to run the
app tests (FastAPI's `TestClient`).

The server reuses `wxodemo.config` and `wxodemo.chats` from `src/`. If you installed the repo
with `pip install -e .` nothing else is needed; otherwise `citizen_chat` adds the repo `src/`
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
| `CITIZEN_CHAT_AGENT` | `cqa_citizen` | Agent name; resolved to an ID at startup |
| `CITIZEN_CHAT_HOST` | `127.0.0.1` | Loopback address only (`127.0.0.1`, `::1`, `localhost`) |
| `CITIZEN_CHAT_PORT` | `8080` | Port |
| `CITIZEN_CHAT_MAX_MESSAGE_CHARS` | `1000` | Longest accepted message |
| `CITIZEN_CHAT_RATE_LIMIT_MESSAGES` | `10` | Messages allowed per window and session |
| `CITIZEN_CHAT_RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate limit window |

The agent must be deployed first: `python wxodemo.py deploy citizen-qa`.

## Run

From this folder:

```powershell
cd apps/citizen-chat
python -m citizen_chat
```

Then open `http://127.0.0.1:<port>` in a browser (`http://127.0.0.1:8080` with the defaults).
Stop the server with Ctrl+C.

Startup fails with an actionable message (exit code 2) if the configuration is incomplete, the
host is not a loopback address, the instance cannot be reached, or the agent is not found. The
API key and tokens are never printed or logged.

## What the page does

- A left sidebar with a **New conversation** button and a **History** list. Each conversation
  keeps its own agent thread, so switching back to an earlier one continues where it stopped.
- Streamed answers, a typing indicator, a character counter, and visible error and rate-limit
  messages (with a countdown when the limit is hit).
- Light and dark theme that follows the browser preference; keyboard and screen-reader friendly.
- Agent text is shown as plain text (never as HTML); line breaks are kept so citations such as
  entry ID, version and effective date stay readable.
- **History lives in the browser tab only** (`sessionStorage`, key `citizen_chat_state_v1`).
  Closing the tab clears it. Nothing is stored on the server side beyond the in-memory
  conversation-to-thread map described below.
- Carbon styles, Carbon Web Components and IBM Plex are loaded from a CDN, so the browser needs
  internet access. There is no Node build step.

## Safeguards

- **Loopback only**: any other `CITIZEN_CHAT_HOST` is rejected at startup.
- **Input limit**: empty messages and messages over `CITIZEN_CHAT_MAX_MESSAGE_CHARS` get HTTP 400.
- **Rate limit per session**: a sliding window; the answer is HTTP 429 with a `Retry-After`
  header.
- **Generic errors**: failures talking to Orchestrate reach the browser as one fixed message;
  details go only to the server log, with secrets masked. The API docs endpoints are disabled.
- **Fixed agent**: the agent ID comes from server configuration only. The request body cannot
  choose another agent.

## Known limits

- Conversation threads are held in memory. After a server restart an old conversation in the
  browser still shows its messages, but the agent starts a new thread and does not remember the
  earlier turns.
- The agent's handoff flow (`cqa_request_handoff`) has no form, so it completes in one turn. The
  app still cannot render or answer forms. If any flow ever pauses the thread for input (a form
  item, a `flow.slot.listen` event, only the "A new flow has started" notice, or the "continuing the
  flow now" reply), the app adds a short note, forgets the server-side thread and the next message
  starts a fresh thread. The agent does not remember the earlier turns of that conversation.
- There is **no authentication**. Do not expose the port beyond localhost (no tunnel, no reverse
  proxy, no port forwarding).
- `POST /api/session/reset` still exists on the server (it forgets the thread of a session) but
  the page does not call it.

## API

| Method and path | Purpose |
| :--- | :--- |
| `GET /health`, `GET /api/health` | `{"status": "ok"}`, no configuration details |
| `GET /api/config` | `{"max_message_chars": <int>}`, used by the character counter |
| `POST /api/chat` | Body `{"session_id", "message"}`; answers with server-sent events `delta`, `done` or `error` |
| `POST /api/session/reset` | Body `{"session_id"}`; forgets the thread of that session |
| `GET /` and static files | The chat page from `web/` |

## Tests

The tests are in the repo-level `tests/` folder (`tests/test_citizen_chat_*.py`) and run with the
rest of the suite. They use no network, no login and no `env.cfg`:

```powershell
python -m pytest -q tests/test_citizen_chat_settings.py tests/test_citizen_chat_session.py `
    tests/test_citizen_chat_stream.py tests/test_citizen_chat_orchestrate.py `
    tests/test_citizen_chat_endpoints.py
```

The endpoint tests need FastAPI and `httpx` (`python -m pip install -r apps/requirements.txt`) and
are skipped when they are missing; the other test files run without them.

## Layout

```text
citizen_chat/
  settings.py      Settings, env.cfg + environment overlay, loopback check
  orchestrate.py   TokenProvider (refreshing), OrchestrateClient, resolve_agent_id
  session.py       SessionStore: session -> thread map and sliding-window rate limiter
  stream.py        ChatStreamParser, SSE formatting, streaming call to Orchestrate
  server.py        create_app (routes, static mount), run_server, main
  __main__.py      python -m citizen_chat
web/               index.html, styles.css, app.js (plain static files)
scripts/
  probe_chat.py    live probe of the chat completions stream (needs a real instance)
```
