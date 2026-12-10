# apps/

Custom applications that sit on top of the agents in this repo. They are not demo scenarios and
are not deployed to watsonx Orchestrate; they call the agents that are already deployed.

| App | What it is |
| :--- | :--- |
| [`agent-chat/`](agent-chat/README.md) | Generic chat page for any Orchestrate agent (default: `cqa_citizen`, scenario `citizen-qa`). |

## Convention

- **One folder per app.** Each app has its own `README.md`, a Python server package, and (when it
  has a UI) a `web/` folder of plain static files. No Node build step.
- **Localhost only.** Servers bind to a loopback address (`127.0.0.1`) and refuse to start on any
  other host. Orchestrate credentials stay on the server and are never sent to the browser.
- **Secrets come from `env.cfg` or the environment.** Apps read `env.cfg` through
  `wxodemo.config.load_config`; real environment variables (`WXO_API_KEY`, `WXO_URL`,
  `WXO_ENV_NAME`, `WXO_ENV_TYPE`) override the file. Nothing prints or logs the API key or a token.
- **Own dependencies.** Install them from [`requirements.txt`](requirements.txt) in this folder
  (FastAPI and uvicorn, pinned; `httpx` is there for the tests only). The repo root
  `requirements.txt` stays ADK-only.
- **Tests live in the repo-level `tests/` folder** (`tests/test_<app>_*.py`) and run with
  `python -m pytest -q`. They use no network, no login and no `env.cfg`, and the FastAPI-based
  ones skip themselves when the app dependencies are not installed.

```powershell
python -m pip install -r apps/requirements.txt
```

## Layout

```text
apps/
  README.md            this file
  requirements.txt     pinned dependencies shared by the apps
  agent-chat/
    README.md
    agent_chat/      server package (run with: python -m agent_chat)
    web/               static UI files
    scripts/           probe_chat.py, a live probe of the chat stream
```
