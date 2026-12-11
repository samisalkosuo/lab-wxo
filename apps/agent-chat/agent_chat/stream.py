"""SSE parser and event streaming for the watsonx Orchestrate run stream.

The chat uses `POST /v1/orchestrate/runs/stream`, which accepts the agent's `live` environment
(so the Home dashboard counts chats and their feedback as live usage) and saves a trace with the
answer. Upstream lines are `{"id", "event", "data"}` events: `message.delta` carries the text,
`message.created` the answer's message ID.

Translates upstream Orchestrate streaming lines into minimal browser SSE events:
- `event: delta` with `data: {"text": "..."}`
- `event: notice` with `data: {"code": "form_fallback" | "flow_reset", "text": "<English>"}`
- `event: done` with `data: {"session_id": "..."}`
- `event: error` with `data: {"code": "generic_error", "message": "..."}` (sent by the server)

Notices carry a stable `code` so the browser can translate them; `text` is the English fallback.
Secrets are masked; error messages sent to the browser are generic.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

from wxodemo.logging_setup import get_logger

# English fallback texts of the `notice` events (the browser translates them by `code`).
FORM_FALLBACK_TEXT = "\n\n[A form was requested by the agent. Please contact customer service.]"

# Shown when the thread is stuck in a flow this app cannot continue (see `flow_blocked`).
RESET_NOTICE_TEXT = (
    "\n\nThis conversation is waiting for a step that this chat cannot show, so I have reset it. "
    "Please send your message again."
)

NOTICE_FORM_FALLBACK = "form_fallback"
NOTICE_FLOW_RESET = "flow_reset"

# Orchestrate's own texts when a flow takes over the thread (lower case, matched as substrings).
_FLOW_STARTED_MARKER = "new flow has started"
_FLOW_RESUMED_MARKER = "continuing the flow now"


class OrchestrateStreamError(Exception):
    """Raised when the upstream Orchestrate stream fails or returns an error."""


def format_sse(event: str, data: dict[str, Any] | str) -> str:
    """Format an SSE event line block."""
    payload = json.dumps(data) if isinstance(data, dict) else str(data)
    return f"event: {event}\ndata: {payload}\n\n"


_TEXT = "text"
_FORM = "form"


def _content_segments(content: Any) -> list[tuple[str, str]]:
    """Split string or structured content into ordered `("text", str)` and `("form", "")` parts.

    Consecutive text parts are joined. Every form item becomes its own `("form", "")` part, in
    its original position between the text parts.
    """
    if isinstance(content, str):
        return [(_TEXT, content)] if content else []
    segments: list[tuple[str, str]] = []
    if isinstance(content, list):
        pending: list[str] = []

        def flush() -> None:
            joined = "".join(pending)
            pending.clear()
            if joined:
                segments.append((_TEXT, joined))

        for item in content:
            if isinstance(item, str):
                pending.append(item)
            elif isinstance(item, dict):
                resp_type = item.get("response_type")
                if resp_type == "text" and item.get("text"):
                    pending.append(str(item["text"]))
                elif resp_type in ("forms", "form_operation"):
                    flush()
                    segments.append((_FORM, ""))
                elif item.get("text"):
                    pending.append(str(item["text"]))
        flush()
    return segments


class ChatStreamParser:
    """Parses upstream Orchestrate chat completion stream events into browser events.

    `flow_blocked` becomes true when the reply shows that a flow has taken over the thread and
    waits for input this app cannot give: a form item, a `flow.slot.listen` event, only the
    "new flow has started" notice with nothing after it, or the "continuing the flow now" reply.
    The caller should then forget the thread so the next message starts a fresh one.
    """

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.thread_id: str | None = None
        self.message_id: str | None = None
        self.accumulated_text: str = ""
        self.emitted_delta: bool = False
        self.flow_blocked: bool = False
        self._form_seen = False
        self._flow_notice_seen = False
        self._text_after_notice = False

    def _note_text(self, text: str) -> None:
        """Track Orchestrate's flow notices in agent text that is being emitted."""
        lowered = text.lower()
        if _FLOW_RESUMED_MARKER in lowered:
            self._form_seen = True  # the paused flow took our message as its input
        elif _FLOW_STARTED_MARKER in lowered:
            self._flow_notice_seen = True
            self._text_after_notice = False
        elif self._flow_notice_seen:
            self._text_after_notice = True

    def _emit_content(self, raw_content: Any) -> list[str]:
        """Turn message content into `delta` events (agent text) and `notice` events (forms).

        A form counts as an emitted reply (so the completed-message fallbacks are skipped) and
        marks the flow as blocked, but its notice is not part of `accumulated_text`.
        """
        events: list[str] = []
        for kind, text in _content_segments(raw_content):
            self.emitted_delta = True
            if kind == _FORM:
                self._form_seen = True
                events.append(
                    format_sse(
                        "notice", {"code": NOTICE_FORM_FALLBACK, "text": FORM_FALLBACK_TEXT}
                    )
                )
            else:
                self._note_text(text)
                self.accumulated_text += text
                events.append(format_sse("delta", {"text": text}))
        return events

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

        data = parsed.get("data") if isinstance(parsed.get("data"), dict) else {}
        event = parsed.get("event")

        # Extract message ID and thread ID if present in top-level or data. On run-stream events
        # the top-level "id" is the stream position, not a message, so only data.message_id counts.
        if event is not None:
            mid = data.get("message_id")
        else:
            mid = parsed.get("id") or data.get("id") or data.get("message_id")
        if mid and isinstance(mid, str):
            self.message_id = mid

        tid = parsed.get("thread_id") or data.get("thread_id")
        if tid and isinstance(tid, str):
            self.thread_id = tid

        # A flow is waiting for user input (async flows end the stream with this event)
        if event == "flow.slot.listen":
            self._form_seen = True

        # Check for upstream errors
        if event in ("error", "run.failed") or "error" in parsed:
            err_msg = str(parsed.get("error") or parsed.get("data") or "Upstream error")
            get_logger().debug("Upstream error in stream: %s", err_msg)
            raise OrchestrateStreamError("Upstream stream reported an error.")

        events: list[str] = []
        if event == "message.delta" and isinstance(data.get("delta"), dict):
            events.extend(self._emit_content(data["delta"].get("content")))

        choices = parsed.get("choices")
        if isinstance(choices, list) and choices:
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta")
                if isinstance(delta, dict):
                    events.extend(self._emit_content(delta.get("content")))

                # If no delta was emitted for this run/message, fallback to message content
                message = choice.get("message")
                if isinstance(message, dict) and not self.emitted_delta:
                    events.extend(self._emit_content(message.get("content")))

        # Also inspect data.message.content (e.g. message.created / thread.message.completed)
        if not self.emitted_delta:
            data_msg = data.get("message")
            if isinstance(data_msg, dict):
                events.extend(self._emit_content(data_msg.get("content")))

        return events

    def finish(self) -> list[str]:
        """Finalize the stream: return the done event, preceded by a reset notice if blocked."""
        self.flow_blocked = self._form_seen or (
            self._flow_notice_seen and not self._text_after_notice
        )
        events: list[str] = []
        if self.flow_blocked:
            get_logger().debug("Thread is stuck in a flow this app cannot continue; resetting.")
            events.append(
                format_sse("notice", {"code": NOTICE_FLOW_RESET, "text": RESET_NOTICE_TEXT})
            )
        done_data: dict[str, Any] = {"session_id": self.session_id}
        if self.message_id:
            done_data["message_id"] = self.message_id
        events.append(format_sse("done", done_data))
        return events


def iter_orchestrate_stream(
    base_url: str,
    agent_id: str,
    token: str,
    message: str,
    *,
    thread_id: str | None = None,
    environment_id: str | None = None,
    timeout: float = 60.0,
) -> Iterator[str]:
    """Open a streaming POST request to the Orchestrate run stream and yield raw lines.

    `environment_id` selects the agent environment (the `live` one); None runs the draft agent.
    `thread_id` continues an existing conversation.
    """
    url = f"{base_url.rstrip('/')}/v1/orchestrate/runs/stream"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    body: dict[str, Any] = {
        "message": {"role": "user", "content": message},
        "agent_id": agent_id,
    }
    if environment_id:
        body["environment_id"] = environment_id
    if thread_id:
        body["thread_id"] = thread_id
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
