# Plan: `apps/` directory and the Citizen QA chat app

## Overview

Create a new top-level `apps/` directory for custom applications that sit on top of the
agents in this repo. The first app is `apps/citizen-chat`: a public-facing chat for the
`cqa_citizen` agent (scenario `citizen-qa`, see `agents/citizen-qa/agent.yaml`,
`scenarios/citizen-qa/scenario.yaml`).

Decisions confirmed with the user:

- **Runs on localhost only.** The server binds to `127.0.0.1`; the Orchestrate credentials stay
  server-side and are never sent to the browser.
- **Server:** Python, FastAPI + uvicorn. Dependencies live in `apps/requirements.txt`, separate
  from the root `requirements.txt` (which only holds the ADK).
- **UI:** Carbon Design, no build step. Carbon Web Components and styles are loaded from a CDN
  in plain HTML + JS, served as static files by the Python server (no Node needed).
- **Configuration:** reuse `load_config` / `Config` from `src/wxodemo/config.py` to read
  `env.cfg`, with real environment variables overriding the file values (`WXO_API_KEY`,
  `WXO_URL`, `WXO_ENV_NAME`, `WXO_ENV_TYPE`). The agent name is fixed by the server
  (default `cqa_citizen`, overridable by an env var, never chosen by the client) and is
  resolved to an agent ID at startup.
- **Replies:** streamed to the browser with server-sent events (SSE).
- **Public-use safeguards for v1 (minimal):** input length limit, per-session in-memory rate
  limit, generic error messages (no upstream details), only the one fixed agent is reachable.
  No disclaimer banner, no feedback buttons in v1.

### How it fits together

```mermaid
flowchart LR
    Browser[Carbon chat UI] -->|POST /api/chat| Server[FastAPI on 127.0.0.1]
    Server -->|SSE stream| Browser
    Server -->|API key to bearer token| IAM[IBM IAM or MCSP]
    Server -->|chat completions, thread id| WXO[watsonx Orchestrate]
    WXO --> Agent[cqa_citizen]
```

### Facts the plan relies on (from the repo and the ADK docs)

- Token exchange (IAM / MCSP by `WXO_ENV_TYPE`) already exists in `get_token` and the retrying
  `Api` class in `src/wxodemo/chats.py`; `Config` has no extra fields beyond the four keys.
- The agent catalog is read with `GET /v1/orchestrate/agents` in `src/wxodemo/chats.py`.
- Documented chat endpoint: `POST /v1/orchestrate/{agent_id}/chat/completions`, body
  `messages`, `stream` (default true), optional `context`; optional `X-IBM-THREAD-ID` header
  to continue a thread; the response includes `thread_id`.
- Alternative documented streaming endpoint: `POST /v1/orchestrate/runs/stream`
  (`traffic-gen/app.py` already uses the non-streaming `runs` API).
- `cqa_citizen` has a `cqa_request_handoff` flow with a confirmation form; a public chat UI
  must decide how to treat form responses (see Open risks).
- Root test conventions: pytest with `pythonpath = ["src", "tests"]`, ruff line length 100,
  Python >= 3.11; tests must not need network, login or `env.cfg`.

### Open risks to resolve during implementation

1. **Exact streaming event shape (RESOLVED via live probe 2026-12-02):**
   - Live probe against `POST /v1/orchestrate/{agent_id}/chat/completions` showed:
     - Header `X-IBM-THREAD-ID: {thread_id}` on the request successfully continues the thread.
     - Stream lines can arrive either as raw JSON objects (e.g. `{"id": "...", "event": "run.step.intermediate", "data": {"thread_id": "...", ...}}`) or prefixed with `data: ` (e.g. `data: {"id": "...", "object": "thread.message.delta", "thread_id": "...", "choices": [{"delta": {"role": "assistant", "content": "..."}}]}`).
     - Both line formats carry `thread_id` (either top-level `thread_id` or `data.thread_id`).
     - Text deltas arrive in `choices[0].delta.content` (when non-empty string).
     - Completed message arrives in `object: "thread.message.completed"`.
     - Tool calls arrive with `step_details.type == "tool_calls"`.
2. **Handoff form in the public chat (RESOLVED via live probe 2026-12-02):**
   - The agent transitions into a flow on handoff and sends text updates (e.g. `"A new flow has started. This chat session is currently dedicated to the flow and will resume once the flow is complete."` and `"Thanks for your input — continuing the flow now"`).
   - If non-text/form content or unhandled form types appear in `choices[0].delta` or `choices[0].message.content`, the parser emits a neutral text fallback as planned.
3. **Thread handling.** The server keeps `session id -> thread_id` in memory; the browser holds
   only an opaque session id (cookie or generated id). Orchestrate thread IDs are never
   exposed as the only access control.

---

## Sub-task 1: `apps/` scaffold and shared server foundation

- **Intent:** Establish the `apps/` convention and the config + Orchestrate client layer that
  every later app can reuse.
- **Expected outcomes:**
  - `apps/README.md` explains the convention (one folder per app, localhost only, secrets via
    `env.cfg` or environment, own `requirements.txt`).
  - `apps/requirements.txt` lists FastAPI and uvicorn (pinned; check with
    `check_package_vulnerabilities`).
  - `apps/citizen-chat/` exists with a server package that loads config (env vars override
    `env.cfg`), obtains and refreshes a bearer token, and resolves the agent name to an ID at
    startup, failing with an actionable message if missing.
  - The server refuses to start on any host other than loopback.
- **Todo list:**
  1. Create `apps/README.md` and `apps/requirements.txt`.
  2. Create the `apps/citizen-chat` skeleton (server package, `README.md`, static web folder).
  3. Implement config loading: call `load_config`, then overlay environment variables; add the
     app-specific settings (agent name default `cqa_citizen`, port, max message length, rate
     limit values) as env vars with documented defaults.
  4. Implement the token + HTTP helper by reusing `get_token` / `Api` from
     `src/wxodemo/chats.py` where it fits; add token expiry refresh because the server is
     long-running.
  5. Implement agent-name-to-ID resolution via the agent catalog call.
  6. Add an entry point (for example `python -m` from `apps/citizen-chat`) that runs uvicorn
     bound to `127.0.0.1`.
  7. Make sure `src` is importable by the app (path handling documented in the app README) and
     that nothing prints or logs the API key or token.
- **Relevant context:** `src/wxodemo/config.py` (`load_config`, `Config`, `ConfigError`,
  `repo_root`), `src/wxodemo/chats.py` (`get_token`, `Api`, `IAM_URL`, `MCSP_URL`),
  `env.cfg.example`, `.gitignore`.
- **Status:** [x] done

- **Context for the next sub-task (as built):**
  - **Files:** `apps/README.md`, `apps/requirements.txt` (`fastapi==0.165.0`, `uvicorn==0.55.0`,
    both checked with `check_package_vulnerabilities`: no known vulnerabilities),
    `apps/citizen-chat/README.md`, `apps/citizen-chat/web/.gitkeep` (placeholder, delete when
    real files arrive).
  - **Package** `apps/citizen-chat/citizen_chat/` (run from `apps/citizen-chat` with
    `python -m citizen_chat`; exit code 2 for config / startup problems):
    - `__init__.py` calls `_bootstrap.ensure_src_on_path()`, which puts the repo `src/` first on
      `sys.path` so `import wxodemo` is the package and not the root `wxodemo.py` script.
      Always import `citizen_chat` before `wxodemo`.
    - `settings.py`: `Settings` (frozen dataclass; fields `wxo: Config`, `agent_name`, `host`,
      `port`, `max_message_chars`, `rate_limit_messages`, `rate_limit_window_seconds`; custom
      `__repr__` that hides the API key), `load_settings(env=None, env_cfg=None)`,
      `load_wxo_config(env=None, env_cfg=None)`, `is_loopback_host(host)`, `SettingsError`
      (subclass of `wxodemo.config.UsageError`). Both loaders take an `env` mapping and an
      `env_cfg` path so tests can run offline without the real `env.cfg`.
    - `orchestrate.py`: `TokenProvider(cfg, fetch=get_token, clock=time.time)` with `get()` and
      `invalidate()` (refreshes 120 s before the JWT `exp`, 50 min fallback);
      `OrchestrateClient(cfg, tokens=None)` with `base_url`, `bearer_token()` and
      `request_json(path, method="GET", body=None, retries=3)` (blocking, via `wxodemo.chats.Api`,
      raises `wxodemo.chats.ExportError`); `agent_items(result)`;
      `resolve_agent_id(client, agent_name)`; `OrchestrateError` (subclass of `UsageError`).
      Calls are blocking: use `run_in_threadpool` from async handlers. For the streaming chat
      call, sub-task 2 needs its own streaming request using `client.bearer_token()` (the `Api`
      helper only returns parsed JSON).
    - `server.py`: `create_app(settings, client, agent_id)` returns a FastAPI app with docs and
      OpenAPI disabled and `app.state.settings`, `app.state.client`, `app.state.agent_id`;
      `run_server(settings)` resolves the agent, then runs uvicorn on `settings.host` /
      `settings.port` (`log_level="warning"`); `main()` returns the exit code.
      No routes yet. `web/` is not mounted yet.
  - **Environment variables:** credentials `WXO_API_KEY`, `WXO_URL`, `WXO_ENV_NAME`,
    `WXO_ENV_TYPE` (env overrides `env.cfg`; `env.cfg` not needed when the three required keys are
    all in the environment). App settings with defaults: `CITIZEN_CHAT_AGENT=cqa_citizen`,
    `CITIZEN_CHAT_HOST=127.0.0.1` (non-loopback is rejected), `CITIZEN_CHAT_PORT=8080`,
    `CITIZEN_CHAT_MAX_MESSAGE_CHARS=1000`, `CITIZEN_CHAT_RATE_LIMIT_MESSAGES=10`,
    `CITIZEN_CHAT_RATE_LIMIT_WINDOW_SECONDS=60`. Integer values are range-checked.
  - **Secrets:** the API key is registered with `wxodemo.logging_setup.register_secret`;
    `get_token` registers tokens. The app does not set up file logging (`setup_logging` is not
    called); `get_logger()` output at DEBUG only. Sub-task 2 should log upstream errors through
    `get_logger()` and decide whether to call `setup_logging` (needs a log file path under
    `local/`).
  - **Verification done:** `python -m ruff check apps` and `ruff format --check apps` pass;
    `python -m pytest -q` still passes (458). Smoke-checked offline: env overlay and missing
    `env.cfg`, loopback rejection (`CITIZEN_CHAT_HOST=0.0.0.0` exits 2), token refresh, agent
    resolution found / not found, `create_app` with FastAPI 0.165.0. **Not verified:** a live run
    against a real instance (token exchange and `GET /v1/orchestrate/agents`); the user has to
    report that. FastAPI is not in the user's venv yet (installed only into a temp folder for the
    smoke check); install with `python -m pip install -r apps/requirements.txt`.
  - **Note for sub-task 4:** `apps/` is not yet on ruff `src` or pytest `pythonpath` in
    `pyproject.toml`; tests need `apps/citizen-chat` on the path.

## Sub-task 2: Chat API with SSE streaming

- **Intent:** Provide the single public endpoint that relays a citizen's message to
  `cqa_citizen` and streams the answer back.
- **Expected outcomes:**
  - `POST /api/chat` accepts `{session_id, message}`, validates length, applies the rate limit,
    forwards to the Orchestrate chat endpoint with the stored thread ID, and streams text
    deltas to the browser as SSE; the new thread ID is stored server-side.
  - Errors from Orchestrate or the network become a generic SSE error event; details go only
    to the server log (with secrets redacted).
  - `POST /api/session/reset` (or equivalent) starts a new conversation.
  - A health endpoint that reports only ok / not ok (no config details).
  - The observed streaming format is written into this plan.
- **Todo list:**
  1. Provide the user a small probe command to run against their instance and record the
     streaming event format and handoff-form behaviour in this plan (Open risks 1 and 2).
  2. Implement the SSE parser for the observed format and map it to a minimal browser event
     set (for example `delta`, `done`, `error`).
  3. Implement per-session in-memory thread store and rate limiter (simple sliding window or
     token bucket; configurable).
  4. Implement input validation (non-empty, max length) and the generic error mapping.
  5. Ensure the agent ID comes only from server config, never from the request.
  6. Serve the static `web/` folder from the same app.
- **Relevant context:** ADK docs pages `/apis/orchestrate-agent/chat-with-agents` and
  `/apis/orchestrate-agent/chat-with-orchestrate-assistant-as-stream`;
  `traffic-gen/app.py` for the existing runs pattern; `agents/citizen-qa/agent.yaml` for
  agent behaviour (citation of entry ID, version, effective date; handoff).
- **Status:** [x] done

- **Context for the next sub-task (as built):**
  - **Endpoints and Contracts:**
    - `GET /health` & `GET /api/health`: 200 `{"status": "ok"}` (safe, no configuration details exposed).
    - `POST /api/session/reset`: JSON `{"session_id": "<string>"}`, returns 200 `{"status": "ok"}`.
    - `POST /api/chat`: JSON `{"session_id": "<string>", "message": "<string>"}`.
      - Input validation: `session_id` (1..128 chars), `message` non-empty (1..`max_message_chars`), returns 400 on error.
      - Rate limiting: sliding window per `session_id` (`rate_limit_messages` within `rate_limit_window_seconds`), returns 429 with `Retry-After` header when exceeded.
      - Response: `text/event-stream` with SSE browser events:
        - `event: delta\ndata: {"text": "..."}\n\n`
        - `event: done\ndata: {"session_id": "..."}\n\n`
        - `event: error\ndata: {"message": "..."}\n\n` (generic error message; upstream details logged securely).
    - Static file mount: `apps/citizen-chat/web/` served at `/` (`index.html` placeholder working).
  - **Modules Added / Updated:**
    - `citizen_chat.stream`: `ChatStreamParser(session_id)` handles live streaming formats (raw JSON intermediate lines, `data: ` prefixed lines, `choices[0].delta.content` deltas, `choices[0].message.content` / `data.message.content` completions, form fallback text, `data: [DONE]`, thread ID extraction), `format_sse(event, data)`, `iter_orchestrate_stream(...)`, `OrchestrateStreamError`.
    - `citizen_chat.session`: `SessionStore` (thread-safe in-memory `session_id -> thread_id` map, sliding window rate limiter with `Retry-After` calculation).
    - `citizen_chat.server`: `create_app` configured with all routes, session store, error handlers, and static web mount.
    - `apps/citizen-chat/scripts/probe_chat.py`: probe script for testing live chat completions endpoints.
    - `apps/citizen-chat/scripts/smoke_check.py`: offline smoke script (folded into `tests/test_citizen_chat_*.py` and deleted in sub-task 4).
  - **Verification:**
    - Live probe executed against `cqa_citizen` agent on 2026-12-02, confirming streaming format, thread continuation via `X-IBM-THREAD-ID`, and handoff form behavior.
    - Offline smoke script passing at the time (replaced by the pytest tests of sub-task 4).
    - `python -m ruff check apps` and `python -m ruff format --check apps` passing.
    - `python -m pytest -q` passing (458 passed).

## Sub-task 3: Carbon chat UI (no build step)

- **Intent:** A clean, accessible citizen chat in Carbon, served as plain static files.
- **Expected outcomes:**
  - `index.html`, one JS module and one CSS file under `apps/citizen-chat/web/`, loading Carbon
    Web Components, Carbon styles and IBM Plex from a CDN.
  - Welcome message, message list (user vs agent bubbles), input with length counter, send
    button, "New conversation" action, typing indicator, streamed rendering of the answer, and
    visible error and rate-limit states.
  - Light and dark theme following the browser preference; keyboard and screen-reader friendly
    (live region for new messages, labelled controls, focus handling).
  - Agent text is rendered safely (no raw HTML injection); newlines and simple formatting are
    preserved so citations such as entry ID and version stay readable.
- **Todo list:**
  1. Use the `carbon-builder` skill to confirm the correct Carbon Web Components CDN URLs and
     component tags for the pinned Carbon version, and the `carbon-accessibility-practices`
     and `carbon-styling-practices` skills for a11y and tokens.
  2. Build the page shell and layout with Carbon tokens.
  3. Implement the fetch-based SSE reader (POST body, so not `EventSource`) and incremental
     rendering.
  4. Implement session id generation, reset, and error and rate-limit display.
  5. Manually check in a browser on localhost (user confirms).
- **Relevant context:** Carbon skills in `.bob/skills`/user skills list (`carbon-builder`,
  `carbon-accessibility-practices`, `carbon-styling-practices`, `carbon-content-writer` for
  UI text).
- **Status:** [x] done (browser check pending user)

- **Context for the next sub-task (as built):**
  - **Files Built / Updated:**
    - `apps/citizen-chat/web/index.html`: Carbon Web Components shell (`cds-button`, `cds-textarea`, `cds-notification`, `cds-inline-loading`, `cds-ui-shell`, `cds-tag`), IBM Plex Sans font from IBM CDN (`https://1.www.s81c.com/common/carbon/plex/sans.css`), Carbon styles (`https://cdn.jsdelivr.net/npm/@carbon/styles@1.65.0/css/styles.min.css`), Carbon Web Components (pinned v2.24.0 on `https://1.www.s81c.com/common/carbon/web-components/version/v2.24.0/`), CSP meta tag, accessible markup and ARIA live regions.
    - `apps/citizen-chat/web/styles.css`: CSS custom properties token mapping (`--cds-*`), light and dark mode support via `prefers-color-scheme`, message bubble styles (user vs assistant), responsive layout, scroll handling, accessible focus states.
    - `apps/citizen-chat/web/app.js`: Plain JS module without build step. Features:
      - Opaque session ID management (`sessionStorage`, `crypto.randomUUID()` fallback).
      - `GET /api/config` loader for client character length counter.
      - Theme detection and dynamic switching matching `prefers-color-scheme`.
      - Streaming SSE reader via `fetch(..., { method: 'POST' })` and `ReadableStream` / `TextDecoder`, parsing `event: delta`, `done`, `error`.
      - Safe DOM construction using `textContent` only (no `innerHTML` on agent text), preserving newlines and indentation for structured citations and handoff messages.
      - 429 Rate limit display with countdown timer and input lock.
      - (Superseded by the revision below: no longer calls `POST /api/session/reset`.)
      - Accessible announcements via `#a11y-announcer`.
    - `apps/citizen-chat/citizen_chat/server.py`: Added non-sensitive `GET /api/config` returning `{"max_message_chars": settings.max_message_chars}`.
    - `apps/citizen-chat/scripts/smoke_check.py`: Updated to verify `GET /api/config` and static assets (deleted in sub-task 4, checks now in pytest).
    - Deleted placeholder `apps/citizen-chat/web/.gitkeep`.
  - **Revision after the user's first browser check (2026-12-02):**
    - Bug: the typing spinner showed while idle (`.typing-container { display: flex }` overrode
      the `hidden` attribute). Fixed with a global `[hidden] { display: none !important; }`.
    - "New conversation" no longer wipes the chat. The UI now has a left sidebar with a
      "New conversation" button and a history list of conversations. Each conversation is one
      server session: its client-generated id is sent as `session_id`, so the server keeps one
      Orchestrate thread per conversation and switching back continues the same thread.
    - **Browser-tab-only history:** conversations (id, title from the first message, messages,
      timestamps) are kept in `sessionStorage` under `citizen_chat_state_v1`. Nothing is
      persisted server-side; the server's `session_id -> thread_id` map is in memory only and
      is lost on restart (after a restart an old conversation still shows its messages but the
      agent starts a new thread, so it has no memory of earlier turns).
    - Switching and creating conversations is blocked while a reply streams. An empty
      conversation is reused instead of creating another blank one. The title is the first
      user message, cut to 40 characters.
    - `POST /api/session/reset` still exists on the server but the UI no longer calls it.
    - Narrow screens (<= 671px): the history list sits above the chat.
    - Offline checks after the revision: `node --check app.js`, smoke check (storage key
      assertion updated to `citizen_chat_state_v1`), ruff, pytest (458). Not checked in a
      browser by Bob.
  - **Endpoints Used by Web UI:**
    - `GET /api/config`: returns `{ "max_message_chars": int }`
    - `POST /api/chat`: JSON `{ "session_id": str, "message": str }` -> SSE stream (`text/event-stream`)
    - `GET /`, `GET /styles.css`, `GET /app.js`: Static file serving
  - **Considerations for Sub-task 4 (Tests & Docs):**
    - Pytest tests should cover `GET /api/config` alongside `POST /api/chat`, `POST /api/session/reset`, `GET /health`, `GET /api/health`, and static asset serving.
    - Test FastAPI dependency check / graceful skip if not installed.
    - App README and main README should document opening `http://127.0.0.1:<port>`, browser usage, configuration, and rate limiting.

## Sub-task 4: Tests, lint and documentation

- **Intent:** Keep the repo's "no network, no login" test rule and document the app.
- **Expected outcomes:**
  - Offline pytest tests (`tests/test_citizen_chat_*.py`) for config overlay (env overrides
    `env.cfg`), loopback-only enforcement, input validation, rate limiter, thread store, SSE
    parsing and error mapping, with the Orchestrate client mocked. Tests skip cleanly if
    FastAPI is not installed (root `requirements.txt` does not include it).
  - `pyproject.toml` `pythonpath` extended only as far as needed so tests can import the app.
  - Ruff passes on the new code; `python -m pytest -q` passes.
  - `apps/citizen-chat/README.md` (install with `apps/requirements.txt`, configure, run, open
    `http://127.0.0.1:<port>`, safeguards and known limits) and a short "apps" entry in the
    top-level `README.md` ("Where things live").
- **Todo list:**
  1. Write the tests listed above using the existing mock patterns in `tests/` and
     `tests/helpers.py`.
  2. Adjust `pyproject.toml` `pythonpath` if required and add the ruff path.
  3. Run `python -m ruff check` on the new code and `python -m pytest -q`.
  4. Write the app README and the top-level README and `apps/README.md` entries.
  5. Ask the user to run the app against their live instance and report the result; only then
     mark live verification as done.
- **Relevant context:** `pyproject.toml`, `tests/helpers.py`, `tests/test_citizen_qa_tools.py`,
  `README.md` ("Development", "Where things live").
- **Status:** [x] done (live end-to-end run pending user)

- **As built (2026-12-02):**
  - **Tests** (all in `tests/`, no network, no login, no `env.cfg`; `env` and `env_cfg` are always
    passed explicitly):
    - `test_citizen_chat_settings.py`: env overlay over a temp `env.cfg`, `env.cfg` not needed when
      the three required keys are in the environment, placeholders and blank values, defaults,
      overrides, range checks, `repr` hides the API key, loopback-only (accepted and refused hosts).
    - `test_citizen_chat_session.py`: thread map, sliding-window limiter, `Retry-After`, per-session
      limits, injected clock, a concurrency check, `clear()`.
    - `test_citizen_chat_stream.py`: raw JSON lines, `data: ` lines, `[DONE]`, deltas, completed
      fallback (no duplicate after deltas), thread id extraction, form fallback text, error mapping
      (generic message, no upstream body or token), request building (fixed agent URL,
      `X-IBM-THREAD-ID`).
    - `test_citizen_chat_orchestrate.py`: `token_expiry`, `TokenProvider` cache / refresh margin /
      `invalidate` / failed exchange not cached, `OrchestrateClient`, `resolve_agent_id` found and
      not found, empty catalog, catalog failure hides upstream details.
    - `test_citizen_chat_endpoints.py`: `TestClient` with a mocked Orchestrate client and stream;
      `GET /health`, `/api/health`, `/api/config`, docs disabled, `POST /api/chat` success, thread
      continuation, 400 cases, 429 with `Retry-After`, generic SSE error events, client cannot pick
      the agent, `POST /api/session/reset`, static files (including `citizen_chat_state_v1` and no
      `localStorage` in `app.js`).
    - `tests/helpers.py` gained `parse_sse(text)`.
    - The endpoint module uses `pytest.importorskip` for `fastapi` and `httpx`; verified that with
      both blocked the other four files give 87 passed and the endpoint file skips cleanly.
  - **Config:** `pyproject.toml` pytest `pythonpath` and ruff `src` now include `apps/citizen-chat`.
    `apps/requirements.txt` gained `httpx==0.28.1`, marked test-only (checked with
    `check_package_vulnerabilities`: no known vulnerabilities).
  - **Code fix found while writing the tests:** `SessionStore.clear()` was broken
    (`self._threads.clear(...)` with an argument) and now clears both dicts.
  - **Removed:** `apps/citizen-chat/scripts/smoke_check.py` (its checks are now in pytest; no doc
    referenced it). `scripts/probe_chat.py` is kept and listed in the app README; its import order
    was fixed by `ruff --fix`.
  - **Docs:** `apps/citizen-chat/README.md` rewritten (install, configure, run, UI features,
    tab-only history, safeguards, known limits, API, tests, layout); `apps/README.md` (tests
    convention, httpx note, scripts folder); top-level `README.md` ("Where things live" and "Repo
    tests").
  - **Validation:** `python -m pytest -q` 579 passed (458 before); `ruff check` and
    `ruff format --check` clean on `apps` and the five new test files. `ruff check src tests
    wxodemo.py` still reports 69 older findings in files this task did not touch.
  - **Final file list:**
    - New: `tests/test_citizen_chat_settings.py`, `tests/test_citizen_chat_session.py`,
      `tests/test_citizen_chat_stream.py`, `tests/test_citizen_chat_orchestrate.py`,
      `tests/test_citizen_chat_endpoints.py`
    - Changed: `pyproject.toml`, `tests/helpers.py`, `apps/requirements.txt`, `apps/README.md`,
      `apps/citizen-chat/README.md`, `apps/citizen-chat/citizen_chat/session.py` (`clear()` fix),
      `apps/citizen-chat/scripts/probe_chat.py` (import order), `README.md`
    - Deleted: `apps/citizen-chat/scripts/smoke_check.py`
  - **Not done / pending the user:** a live end-to-end run against a real instance (token
    exchange, `GET /v1/orchestrate/agents`, a chat in the browser).
  - **Untracked file to watch:** `probe_chat.txt` in the repo root is untracked and not
    git-ignored. It was not touched or read. It may hold output from a live probe, so check it
    before any `git add`; delete it or add it to `.gitignore` if it is not needed.

---

## Out of scope for v1

Authentication of citizens, public internet hosting or TLS, persistence of conversations,
analytics, feedback buttons, disclaimer banner, multi-language UI chrome (the agent already
answers in the citizen's language), the maintainer agent (`cqa_maintainer`), and any Node
build tooling.
