"""SSE parser and event streaming for watsonx Orchestrate chat completions.

Translates upstream Orchestrate streaming lines into minimal browser SSE events:
- `event: delta` with `data: {"text": "..."}`
- `event: done` with `data: {"session_id": "..."}`
- `event: error` with `data: {"message": "..."}`

Secrets are masked; error messages sent to the browser are generic.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

from wxodemo.logging_setup import get_logger

FORM_FALLBACK_TEXT = "\n\n[A form was requested by the agent. Please contact customer service.]"


class OrchestrateStreamError(Exception):
    """Raised when the upstream Orchestrate stream fails or returns an error."""


def format_sse(event: str, data: dict[str, Any] | str) -> str:
    """Format an SSE event line block."""
    payload = json.dumps(data) if isinstance(data, dict) else str(data)
    return f"event: {event}\ndata: {payload}\n\n"


def _extract_content_text(content: Any) -> str:
    """Extract plain text from string or structured content items, with form fallback."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                resp_type = item.get("response_type")
                if resp_type == "text" and item.get("text"):
                    parts.append(str(item["text"]))
                elif resp_type in ("forms", "form_operation"):
                    parts.append(FORM_FALLBACK_TEXT)
                elif item.get("text"):
                    parts.append(str(item["text"]))
        return "".join(parts)
    return ""


class ChatStreamParser:
    """Parses upstream Orchestrate chat completion stream events into browser events."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.thread_id: str | None = None
        self.accumulated_text: str = ""
        self.emitted_delta: bool = False

    def feed_line(self, line: str) -> list[str]:
        """Process one raw line from the upstream stream and return formatted SSE event strings."""
        stripped = line.strip()
        if not stripped:
            return []

        if stripped == "data: [DONE]" or stripped == "[DONE]":
            return []

        raw_json = stripped
        if raw_json.startswith("data:"):
            raw_json = raw_json[5:].strip()

        try:
            parsed = json.loads(raw_json)
        except (json.JSONDecodeError, ValueError):
            get_logger().debug("Non-JSON stream line ignored: %s", line[:100])
            return []

        if not isinstance(parsed, dict):
            return []

        # Extract thread ID if present in top-level or data
        tid = parsed.get("thread_id") or parsed.get("data", {}).get("thread_id")
        if tid and isinstance(tid, str):
            self.thread_id = tid

        # Check for upstream errors
        if parsed.get("event") == "error" or "error" in parsed:
            err_msg = str(parsed.get("error") or parsed.get("data") or "Upstream error")
            get_logger().debug("Upstream error in stream: %s", err_msg)
            raise OrchestrateStreamError("Upstream stream reported an error.")

        events: list[str] = []
        choices = parsed.get("choices")
        if isinstance(choices, list) and choices:
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta")
                if isinstance(delta, dict):
                    raw_content = delta.get("content")
                    text = _extract_content_text(raw_content)
                    if text:
                        self.emitted_delta = True
                        self.accumulated_text += text
                        events.append(format_sse("delta", {"text": text}))

                # If no delta was emitted for this run/message, fallback to message content
                message = choice.get("message")
                if isinstance(message, dict) and not self.emitted_delta:
                    raw_content = message.get("content")
                    text = _extract_content_text(raw_content)
                    if text:
                        self.emitted_delta = True
                        self.accumulated_text += text
                        events.append(format_sse("delta", {"text": text}))

        # Also inspect data.message.content (e.g. run.step / thread.message.completed)
        if not self.emitted_delta:
            data_msg = parsed.get("data", {}).get("message")
            if isinstance(data_msg, dict):
                raw_content = data_msg.get("content")
                text = _extract_content_text(raw_content)
                if text:
                    self.emitted_delta = True
                    self.accumulated_text += text
                    events.append(format_sse("delta", {"text": text}))

        return events

    def finish(self) -> list[str]:
        """Finalize the stream and return the done event."""
        return [format_sse("done", {"session_id": self.session_id})]


def iter_orchestrate_stream(
    base_url: str,
    agent_id: str,
    token: str,
    message: str,
    *,
    thread_id: str | None = None,
    timeout: float = 60.0,
) -> Iterator[str]:
    """Open a streaming POST request to Orchestrate and yield raw lines."""
    url = f"{base_url.rstrip('/')}/v1/orchestrate/{agent_id}/chat/completions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    if thread_id:
        headers["X-IBM-THREAD-ID"] = thread_id

    body = {
        "messages": [{"role": "user", "content": message}],
        "stream": True,
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw_line in resp:
                yield raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        get_logger().debug("Orchestrate stream HTTP %s: %s", exc.code, err_body)
        raise OrchestrateStreamError(f"HTTP {exc.code} from Orchestrate") from exc
    except Exception as exc:  # noqa: BLE001
        get_logger().debug("Orchestrate stream network error: %s", exc)
        raise OrchestrateStreamError("Network error while connecting to Orchestrate") from exc
