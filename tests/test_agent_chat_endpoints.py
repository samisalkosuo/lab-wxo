"""HTTP endpoints of the agent chat app through FastAPI's TestClient.

The Orchestrate client and the upstream stream are mocked: no network, no login, no env.cfg.
The module is skipped when FastAPI or httpx (needed by TestClient) is not installed; install
them with `python -m pip install -r apps/requirements.txt`.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi", reason="install apps/requirements.txt to run the app tests")
pytest.importorskip("httpx", reason="TestClient needs httpx (see apps/requirements.txt)")

from fastapi.testclient import TestClient  # noqa: E402

import agent_chat.server as server  # noqa: E402
from agent_chat.orchestrate import AgentCatalog, OrchestrateClient  # noqa: E402
from agent_chat.settings import Settings  # noqa: E402
from agent_chat.stream import (  # noqa: E402
    FORM_FALLBACK_TEXT,
    RESET_NOTICE_TEXT,
    OrchestrateStreamError,
)
from helpers import parse_sse  # noqa: E402
from wxodemo.chats import ExportError  # noqa: E402
from wxodemo.config import Config  # noqa: E402

AGENT_ID = "agent-123"
OTHER_AGENT_ID = "agent-456"
LIVE_ENV_ID = "env-live-123"
AGENT_LIST = [
    {"name": "rr_qa", "id": OTHER_AGENT_ID, "display_name": "RR QA"},
    {
        "name": "cqa_citizen",
        "id": AGENT_ID,
        "display_name": "cqa_citizen",
        "environments": [
            {"name": "draft", "id": "env-draft-123"},
            {"name": "live", "id": LIVE_ENV_ID},
        ],
    },
    {"name": "Zebra", "id": "agent-z", "display_name": "Zebra"},
    {"name": "hidden_one", "id": "agent-h", "hidden": True},
]
SECRET = "super-secret-upstream-detail"
WEB_DIR = Path(server.__file__).resolve().parent.parent / "web"
GENERIC_ERROR = {
    "code": "generic_error",
    "message": "An error occurred while processing your request.",
}
FORM_NOTICE = {"code": "form_fallback", "text": FORM_FALLBACK_TEXT}
RESET_NOTICE = {"code": "flow_reset", "text": RESET_NOTICE_TEXT}

STREAM_LINES = [
    '{"id": "1", "event": "run.step.intermediate", "data": {"thread_id": "tid-999"}}',
    'data: {"id": "2", "object": "thread.message.delta", '
    '"choices": [{"delta": {"content": "Hello"}}]}',
    'data: {"id": "3", "object": "thread.message.delta", '
    '"choices": [{"delta": {"content": " there"}}]}',
    "data: [DONE]",
]


class FakeStream:
    """Replaces `iter_orchestrate_stream`: records the calls and replays canned lines."""

    def __init__(self, lines=(), error_after=None):
        self.lines = list(lines)
        self.error_after = error_after  # raised after the lines, like a dropped connection
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        yield from self.lines
        if self.error_after:
            raise self.error_after


@pytest.fixture
def settings():
    cfg = Config(api_key="key-1234", url="https://wxo.example.com", env_name="demo")
    return Settings(
        wxo=cfg,
        max_message_chars=100,
        rate_limit_messages=2,
        rate_limit_window_seconds=60,
    )


@pytest.fixture
def orchestrate():
    client = MagicMock(spec=OrchestrateClient)
    client.base_url = "https://wxo.example.com"
    client.bearer_token.return_value = "fake-token"
    client.request_json.return_value = list(AGENT_LIST)
    return client


@pytest.fixture
def app(settings, orchestrate):
    return server.create_app(settings, orchestrate, AgentCatalog(orchestrate))


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def stream(monkeypatch):
    fake = FakeStream(STREAM_LINES)
    monkeypatch.setattr(server, "iter_orchestrate_stream", fake)
    return fake


def chat(client, message="hi", session_id="s1", **extra):
    return client.post("/api/chat", json={"session_id": session_id, "message": message, **extra})


# --- health and config -------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/health", "/api/health"])
def test_health_reports_only_ok(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_config_exposes_only_the_message_limit(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.json() == {"max_message_chars": 100}
    assert "key-1234" not in response.text


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_and_openapi_are_disabled(client, path):
    assert client.get(path).status_code == 404


# --- POST /api/chat ----------------------------------------------------------------------------


def test_chat_streams_deltas_then_done_and_remembers_the_thread(client, app, stream):
    response = chat(client)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert parse_sse(response.text) == [
        ("delta", {"text": "Hello"}),
        ("delta", {"text": " there"}),
        ("done", {"session_id": "s1", "message_id": "3"}),
    ]
    assert app.state.store.get_thread_id("s1") == "tid-999"


def test_chat_calls_upstream_with_the_server_side_agent_and_token(client, stream):
    chat(client, message="  How do I renew my permit?  ")
    assert len(stream.calls) == 1
    call = stream.calls[0]
    assert call["base_url"] == "https://wxo.example.com"
    assert call["agent_id"] == AGENT_ID
    assert call["token"] == "fake-token"
    assert call["message"] == "How do I renew my permit?"  # trimmed
    assert call["thread_id"] is None


def test_chat_runs_in_the_live_environment_of_the_agent(client, stream):
    chat(client)
    assert stream.calls[0]["environment_id"] == LIVE_ENV_ID


def test_agent_without_a_live_environment_runs_without_one(client, stream):
    chat(client, agent="rr_qa")
    assert stream.calls[0]["environment_id"] is None


def test_agent_id_cannot_be_chosen_by_the_client(client, stream):
    response = chat(client, agent_id="evil-agent")
    assert response.status_code == 200
    assert stream.calls[0]["agent_id"] == AGENT_ID  # unknown fields are ignored


def test_chat_with_a_named_agent_calls_that_agent(client, stream):
    assert chat(client, agent="rr_qa").status_code == 200
    assert stream.calls[0]["agent_id"] == OTHER_AGENT_ID


def test_blank_agent_means_the_default_agent(client, stream):
    assert chat(client, agent="  ").status_code == 200
    assert stream.calls[0]["agent_id"] == AGENT_ID


@pytest.mark.parametrize("agent", ["no_such_agent", OTHER_AGENT_ID, "hidden_one"])
def test_unknown_agent_is_rejected(client, stream, agent):
    response = chat(client, agent=agent)
    assert response.status_code == 400
    assert response.json() == {"detail": "Unknown agent."}
    assert stream.calls == []


def test_catalog_failure_on_chat_gives_503_without_details(client, orchestrate, stream):
    orchestrate.request_json.side_effect = ExportError(SECRET)
    response = chat(client)
    assert response.status_code == 503
    assert SECRET not in response.text
    assert stream.calls == []


# --- GET /api/agents ---------------------------------------------------------------------------


def test_agents_are_sorted_alphabetically_without_ids_or_hidden_agents(client):
    response = client.get("/api/agents")
    assert response.status_code == 200
    body = response.json()
    assert body["default"] == "cqa_citizen"
    assert [a["name"] for a in body["agents"]] == ["cqa_citizen", "rr_qa", "Zebra"]
    assert body["agents"][1] == {"name": "rr_qa", "display_name": "RR QA"}
    for secret in (AGENT_ID, OTHER_AGENT_ID, "key-1234", "fake-token"):
        assert secret not in response.text


def test_agents_catalog_failure_gives_503_without_details(client, orchestrate):
    orchestrate.request_json.side_effect = ExportError(SECRET)
    response = client.get("/api/agents")
    assert response.status_code == 503
    assert SECRET not in response.text


def test_second_message_in_a_session_continues_the_thread(client, stream):
    chat(client, message="first")
    chat(client, message="second")
    assert [call["thread_id"] for call in stream.calls] == [None, "tid-999"]


def test_each_session_has_its_own_thread(client, app, stream):
    chat(client, session_id="a")
    stream.lines = [STREAM_LINES[0].replace("tid-999", "tid-b")]
    chat(client, session_id="b")
    assert app.state.store.get_thread_id("a") == "tid-999"
    assert app.state.store.get_thread_id("b") == "tid-b"
    assert stream.calls[1]["thread_id"] is None  # session b did not inherit a's thread


def test_form_content_is_streamed_as_a_form_fallback_notice(client, monkeypatch):
    line = (
        'data: {"object": "thread.message.completed", '
        '"choices": [{"message": {"content": [{"response_type": "forms"}]}}]}'
    )
    monkeypatch.setattr(server, "iter_orchestrate_stream", FakeStream([line]))
    events = parse_sse(chat(client).text)
    assert events[0] == ("notice", FORM_NOTICE)
    assert not [name for name, _ in events if name == "delta"]
    assert events[-1][0] == "done"


def flow_notice_lines(text):
    delta = {"object": "thread.message.delta", "choices": [{"delta": {"content": text}}]}
    return [
        '{"id": "1", "event": "run.step.intermediate", "data": {"thread_id": "tid-flow"}}',
        "data: " + json.dumps(delta),
    ]


def test_stuck_flow_resets_the_thread_so_the_next_message_starts_fresh(client, app, monkeypatch):
    stuck = FakeStream(flow_notice_lines("A new flow has started. This chat session is dedicated."))
    monkeypatch.setattr(server, "iter_orchestrate_stream", stuck)
    events = parse_sse(chat(client).text)
    assert ("notice", RESET_NOTICE) in events
    assert all(RESET_NOTICE_TEXT not in data["text"] for name, data in events if name == "delta")
    # a run-stream event has no message ID of its own: the top-level "id" is only the position
    assert events[-1] == ("done", {"session_id": "s1"})
    assert app.state.store.get_thread_id("s1") is None

    fresh = FakeStream(STREAM_LINES)
    monkeypatch.setattr(server, "iter_orchestrate_stream", fresh)
    chat(client, message="again")
    assert fresh.calls[0]["thread_id"] is None
    assert app.state.store.get_thread_id("s1") == "tid-999"


def test_flow_that_finishes_with_an_answer_keeps_the_thread(client, app, monkeypatch):
    lines = flow_notice_lines("A new flow has started.") + [
        'data: {"object": "thread.message.delta", '
        '"choices": [{"delta": {"content": "Case number: HC-123456"}}]}'
    ]
    monkeypatch.setattr(server, "iter_orchestrate_stream", FakeStream(lines))
    events = parse_sse(chat(client).text)
    assert "notice" not in [name for name, _ in events]
    assert app.state.store.get_thread_id("s1") == "tid-flow"


# --- validation (400) --------------------------------------------------------------------------


@pytest.mark.parametrize("message", ["   ", "\n\t "])
def test_blank_message_is_rejected(client, stream, message):
    assert chat(client, message=message).status_code == 400
    assert stream.calls == []


def test_empty_message_and_missing_fields_are_rejected(client, stream):
    assert chat(client, message="").status_code in (400, 422)
    assert client.post("/api/chat", json={"message": "hi"}).status_code in (400, 422)
    assert client.post("/api/chat", json={"session_id": "s1"}).status_code in (400, 422)
    assert client.post("/api/chat", json={}).status_code in (400, 422)
    assert stream.calls == []


def test_blank_or_oversized_session_id_is_rejected(client, stream):
    assert chat(client, session_id="   ").status_code == 400
    assert chat(client, session_id="x" * 129).status_code in (400, 422)
    assert stream.calls == []


def test_too_long_message_is_rejected_and_the_limit_is_inclusive(client, stream):
    too_long = chat(client, message="x" * 101)
    assert too_long.status_code == 400
    assert "100" in too_long.json()["detail"]
    assert stream.calls == []
    assert chat(client, message="x" * 100, session_id="other").status_code == 200


def test_rejected_messages_do_not_count_against_the_rate_limit(client, stream):
    for _ in range(5):
        assert chat(client, message="  ").status_code == 400
    assert chat(client).status_code == 200


# --- rate limit (429) --------------------------------------------------------------------------


def test_rate_limit_returns_429_with_retry_after(client, stream):
    assert chat(client).status_code == 200
    assert chat(client).status_code == 200
    blocked = chat(client)
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60
    assert "Too many requests" in blocked.json()["detail"]
    assert len(stream.calls) == 2  # the blocked request never reached Orchestrate


def test_rate_limit_is_per_session(client, stream):
    chat(client, session_id="a")
    chat(client, session_id="a")
    assert chat(client, session_id="a").status_code == 429
    assert chat(client, session_id="b").status_code == 200


# --- error mapping -----------------------------------------------------------------------------


def test_upstream_failure_becomes_a_generic_error_event(client, monkeypatch):
    fake = FakeStream(error_after=OrchestrateStreamError(f"HTTP 500: {SECRET}"))
    monkeypatch.setattr(server, "iter_orchestrate_stream", fake)
    response = chat(client)
    assert response.status_code == 200  # the error is reported inside the stream
    for secret in (SECRET, "fake-token", "key-1234"):
        assert secret not in response.text
    assert parse_sse(response.text) == [("error", GENERIC_ERROR)]


def test_failure_after_some_text_keeps_the_text_and_ends_with_a_generic_error(client, monkeypatch):
    fake = FakeStream(STREAM_LINES[:2], error_after=RuntimeError(SECRET))
    monkeypatch.setattr(server, "iter_orchestrate_stream", fake)
    response = chat(client)
    assert SECRET not in response.text
    assert [name for name, _ in parse_sse(response.text)] == ["delta", "error"]


def test_token_failure_becomes_a_generic_error_event(client, orchestrate, stream):
    orchestrate.bearer_token.side_effect = RuntimeError(SECRET)
    response = chat(client)
    assert SECRET not in response.text
    assert parse_sse(response.text) == [("error", GENERIC_ERROR)]
    assert stream.calls == []


def test_upstream_error_events_in_the_stream_become_generic_errors(client, monkeypatch):
    line = f'data: {{"event": "error", "data": {{"detail": "{SECRET}"}}}}'
    monkeypatch.setattr(server, "iter_orchestrate_stream", FakeStream([line]))
    response = chat(client)
    assert SECRET not in response.text
    assert parse_sse(response.text) == [("error", GENERIC_ERROR)]


# --- POST /api/session/reset -------------------------------------------------------------------


def test_reset_forgets_the_thread_so_the_next_message_starts_a_new_one(client, app, stream):
    chat(client)
    assert app.state.store.get_thread_id("s1") == "tid-999"
    response = client.post("/api/session/reset", json={"session_id": "s1"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert app.state.store.get_thread_id("s1") is None
    chat(client)
    assert stream.calls[-1]["thread_id"] is None


def test_reset_validates_the_session_id(client):
    assert client.post("/api/session/reset", json={"session_id": "  "}).status_code == 400
    assert client.post("/api/session/reset", json={}).status_code in (400, 422)


def test_reset_of_an_unknown_session_is_ok(client):
    assert client.post("/api/session/reset", json={"session_id": "never-seen"}).status_code == 200


# --- POST /api/feedback ------------------------------------------------------------------------


def test_feedback_validates_the_session_id(client):
    assert client.post("/api/feedback", json={"session_id": "  "}).status_code == 400
    assert client.post("/api/feedback", json={}).status_code in (400, 422)


def test_feedback_without_thread_or_message_id_returns_ok_unsynced(client):
    response = client.post(
        "/api/feedback", json={"session_id": "s1", "is_positive": True}
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "synced": False}


def test_feedback_with_active_thread_calls_orchestrate(client, app, orchestrate):
    app.state.store.set_thread_id("s1", "tid-100")
    response = client.post(
        "/api/feedback",
        json={"session_id": "s1", "message_id": "msg-1", "is_positive": True},
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "synced": True}
    orchestrate.patch_message_feedback.assert_called_once_with("tid-100", "msg-1", True)


def test_feedback_handles_upstream_error_gracefully(client, app, orchestrate):
    app.state.store.set_thread_id("s1", "tid-100")
    orchestrate.patch_message_feedback.side_effect = RuntimeError("Upstream failed")
    response = client.post(
        "/api/feedback",
        json={"session_id": "s1", "message_id": "msg-1", "is_positive": False},
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "synced": False}


# --- static files ------------------------------------------------------------------------------


def test_index_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Citizen Services Assistant" in response.text
    assert 'id="chat-input"' in response.text


def test_stylesheet_is_served(client):
    response = client.get("/styles.css")
    assert response.status_code == 200
    assert "--chat-max-width" in response.text


def test_app_js_keeps_history_in_the_tab_only(client):
    response = client.get("/app.js")
    assert response.status_code == 200
    script = response.text
    assert script == (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert "agent_chat_state_v1" in script
    assert "sessionStorage" in script
    assert "localStorage" not in script  # nothing survives the browser tab
    assert "/api/chat" in script
    assert "/api/config" in script
    assert "/api/agents" in script
    assert "/api/session/reset" not in script  # the UI does not use the reset endpoint


@pytest.mark.parametrize(
    "path", ["/no-such-file.txt", "/env.cfg", "/agent_chat/settings.py", "/server.py"]
)
def test_only_the_web_folder_is_served(client, path):
    assert client.get(path).status_code == 404
