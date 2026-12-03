"""Probe script to test the watsonx Orchestrate chat/completions endpoint.

Run from the repo root or apps/citizen-chat:

    python apps/citizen-chat/scripts/probe_chat.py

This script:
1. Resolves the citizen-qa agent ID.
2. Calls POST /v1/orchestrate/{agent_id}/chat/completions with stream=false.
3. Calls the same endpoint with stream=true (inspects raw SSE lines and thread continuation).
4. Calls with a handoff trigger ("I want to talk to a human") with stream=true.

Secrets (API key and bearer tokens) are masked and never printed.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

# Ensure citizen_chat and repo src/ are on sys.path
_SCRIPT_DIR = Path(__file__).resolve().parent
_APP_DIR = _SCRIPT_DIR.parent
_REPO_ROOT = _APP_DIR.parent.parent

if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from citizen_chat.orchestrate import OrchestrateClient, resolve_agent_id  # noqa: E402
from citizen_chat.settings import load_settings  # noqa: E402
from wxodemo.logging_setup import register_secret  # noqa: E402


def _mask_token_in_headers(headers: dict[str, str]) -> dict[str, str]:
    masked = {}
    for k, v in headers.items():
        if k.lower() == "authorization":
            masked[k] = "Bearer [REDACTED]"
        else:
            masked[k] = v
    return masked


def call_chat(
    base_url: str,
    agent_id: str,
    token: str,
    prompt: str,
    *,
    stream: bool = False,
    thread_id: str | None = None,
) -> tuple[int, dict[str, str], str | None, list[str]]:
    """Call the chat completions endpoint and return status, headers, thread_id, and lines."""
    url = f"{base_url}/v1/orchestrate/{agent_id}/chat/completions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
    }
    if thread_id:
        headers["X-IBM-THREAD-ID"] = thread_id

    body = {
        "messages": [{"role": "user", "content": prompt}],
        "stream": stream,
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            status = resp.status
            resp_headers = dict(resp.headers)
            returned_thread_id = resp_headers.get("X-IBM-THREAD-ID") or resp_headers.get(
                "x-ibm-thread-id"
            )

            if not stream:
                content = resp.read().decode("utf-8", errors="replace")
                return status, resp_headers, returned_thread_id, [content]

            lines = []
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                lines.append(line)
            return status, resp_headers, returned_thread_id, lines
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        return exc.code, dict(exc.headers), None, [f"HTTP Error {exc.code}: {err_body}"]
    except Exception as exc:  # noqa: BLE001
        return 0, {}, None, [f"Request failed: {type(exc).__name__}: {exc}"]


def main() -> int:
    print("=== Watsonx Orchestrate Chat Completions Probe ===")
    try:
        settings = load_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to load settings: {exc}", file=sys.stderr)
        return 2

    # Register secrets so nothing leaks
    if settings.wxo.api_key:
        register_secret(settings.wxo.api_key)

    client = OrchestrateClient(settings.wxo)
    try:
        token = client.bearer_token()
        register_secret(token)
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to acquire bearer token: {exc}", file=sys.stderr)
        return 2

    print(f"Instance URL : {client.base_url}")
    print(f"Agent name   : {settings.agent_name}")

    try:
        agent_id = resolve_agent_id(client, settings.agent_name)
        print(f"Agent ID     : {agent_id}")
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to resolve agent ID: {exc}", file=sys.stderr)
        return 2

    print("\n--- Test 1: stream=false (JSON response) ---")
    prompt1 = "What is the dog registration fee?"
    print(f"User prompt: '{prompt1}'")
    status, headers, thread_id_header, lines = call_chat(
        client.base_url, agent_id, token, prompt1, stream=False
    )
    print(f"HTTP Status: {status}")
    print(f"Response Header X-IBM-THREAD-ID: {thread_id_header}")
    thread_id = thread_id_header
    if lines:
        try:
            parsed = json.loads(lines[0])
            print("Parsed JSON body:")
            print(json.dumps(parsed, indent=2))
            if not thread_id and isinstance(parsed, dict):
                thread_id = parsed.get("thread_id")
        except Exception:
            print("Raw body:")
            print(lines[0])

    print(f"\nCaptured thread ID for next turn: {thread_id}")

    print("\n--- Test 2: stream=true (SSE streaming with thread continuation) ---")
    prompt2 = "What are the opening hours?"
    print(f"User prompt: '{prompt2}' (thread: {thread_id})")
    status, headers, thread_id_header2, lines = call_chat(
        client.base_url, agent_id, token, prompt2, stream=True, thread_id=thread_id
    )
    print(f"HTTP Status: {status}")
    print(f"Response Header X-IBM-THREAD-ID: {thread_id_header2}")
    print("Stream raw lines:")
    for line in lines:
        print(f"[SSE] {line}")

    print("\n--- Test 3: stream=true (Handoff form trigger) ---")
    prompt3 = "I want to talk to a human"
    print(f"User prompt: '{prompt3}' (thread: {thread_id})")
    status, headers, thread_id_header3, lines = call_chat(
        client.base_url, agent_id, token, prompt3, stream=True, thread_id=thread_id
    )
    print(f"HTTP Status: {status}")
    print(f"Response Header X-IBM-THREAD-ID: {thread_id_header3}")
    print("Stream raw lines:")
    for line in lines:
        print(f"[SSE] {line}")

    print("\n=== Probe complete ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
