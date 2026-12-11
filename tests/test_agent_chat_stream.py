"""ChatStreamParser, SSE formatting and the generic error mapping (no network)."""

import io
import json
import urllib.error
import urllib.request

import pytest

from agent_chat.stream import (
    FORM_FALLBACK_TEXT,
    RESET_NOTICE_TEXT,
    ChatStreamParser,
    OrchestrateStreamError,
    format_sse,
    iter_orchestrate_stream,
)
from helpers import parse_sse


def delta_line(text, *, prefix="data: ", thread_id=None):
    payload = {
        "id": "m1",
        "object": "thread.message.delta",
        "choices": [{"delta": {"role": "assistant", "content": text}}],
    }
    if thread_id:
        payload["thread_id"] = thread_id
    return prefix + json.dumps(payload)


def completed_line(content, *, prefix="data: "):
    payload = {
        "id": "m2",
        "object": "thread.message.completed",
        "choices": [{"message": {"role": "assistant", "content": content}}],
    }
    return prefix + json.dumps(payload)


def texts(events):
    return [data["text"] for name, data in parse_sse("".join(events)) if name == "delta"]


def notices(events):
    return [data for name, data in parse_sse("".join(events)) if name == "notice"]


FORM_NOTICE = {"code": "form_fallback", "text": FORM_FALLBACK_TEXT}
RESET_NOTICE = {"code": "flow_reset", "text": RESET_NOTICE_TEXT}


# --- format_sse --------------------------------------------------------------------------------


def test_format_sse_shape():
    assert format_sse("delta", {"text": "hi"}) == 'event: delta\ndata: {"text": "hi"}\n\n'
    assert format_sse("custom", "plain") == "event: custom\ndata: plain\n\n"


def test_format_sse_keeps_newlines_inside_one_data_line():
    block = format_sse("delta", {"text": "line 1\nline 2"})
    assert block.count("\n") == 3  # event line, data line, blank line: the text newline is escaped
    assert parse_sse(block) == [("delta", {"text": "line 1\nline 2"})]


# --- line formats ------------------------------------------------------------------------------


def test_data_prefixed_delta_line():
    parser = ChatStreamParser("s1")
    assert texts(parser.feed_line(delta_line("Hello"))) == ["Hello"]


def test_raw_json_delta_line_without_prefix():
    parser = ChatStreamParser("s1")
    assert texts(parser.feed_line(delta_line("Hello", prefix=""))) == ["Hello"]


def test_deltas_are_emitted_in_order_and_accumulated():
    parser = ChatStreamParser("s1")
    out = []
    for piece in ("Entry ", "CQA-1 ", "applies."):
        out += parser.feed_line(delta_line(piece))
    assert texts(out) == ["Entry ", "CQA-1 ", "applies."]
    assert parser.accumulated_text == "Entry CQA-1 applies."


def test_blank_done_and_non_json_lines_are_ignored():
    parser = ChatStreamParser("s1")
    for line in ("", "   ", "data: [DONE]", "[DONE]", "not json", "data: {broken", "data: [1, 2]"):
        assert parser.feed_line(line) == []
    assert parser.thread_id is None
    assert parser.accumulated_text == ""


def test_empty_delta_content_emits_nothing():
    parser = ChatStreamParser("s1")
    assert parser.feed_line(delta_line("")) == []
    assert parser.feed_line(delta_line(None)) == []


def test_structured_text_content_is_joined():
    parser = ChatStreamParser("s1")
    content = [{"response_type": "text", "text": "A"}, "B", {"text": "C"}]
    assert texts(parser.feed_line(delta_line(content))) == ["ABC"]


# --- thread id ---------------------------------------------------------------------------------


def test_thread_id_from_nested_data():
    parser = ChatStreamParser("s1")
    line = '{"id": "1", "event": "run.step.intermediate", "data": {"thread_id": "t-123"}}'
    assert parser.feed_line(line) == []
    assert parser.thread_id == "t-123"


def test_thread_id_from_top_level_of_a_prefixed_line():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line("x", thread_id="t-top"))
    assert parser.thread_id == "t-top"


def test_non_string_thread_id_is_ignored():
    parser = ChatStreamParser("s1")
    parser.feed_line('{"thread_id": 42}')
    assert parser.thread_id is None


# --- completed fallback ------------------------------------------------------------------------


def test_completed_message_is_used_when_no_delta_arrived():
    parser = ChatStreamParser("s1")
    assert texts(parser.feed_line(completed_line("Full answer"))) == ["Full answer"]


def test_completed_message_is_not_repeated_after_deltas():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line("Hello world"))
    assert parser.feed_line(completed_line("Hello world")) == []
    assert parser.accumulated_text == "Hello world"


def test_completed_fallback_from_data_message_content():
    parser = ChatStreamParser("s1")
    line = json.dumps({"event": "run.completed", "data": {"message": {"content": "From data"}}})
    assert texts(parser.feed_line(line)) == ["From data"]


# --- forms -------------------------------------------------------------------------------------


@pytest.mark.parametrize("response_type", ["forms", "form_operation"])
def test_form_content_becomes_a_form_fallback_notice(response_type):
    parser = ChatStreamParser("s1")
    events = parser.feed_line(completed_line([{"response_type": response_type, "form": {}}]))
    assert texts(events) == []
    assert notices(events) == [FORM_NOTICE]
    assert "form" in FORM_FALLBACK_TEXT.lower()


def test_form_fallback_in_a_delta():
    parser = ChatStreamParser("s1")
    events = parser.feed_line(delta_line([{"response_type": "forms"}]))
    assert texts(events) == []
    assert notices(events) == [FORM_NOTICE]


def test_form_only_reply_counts_as_emitted_and_skips_later_fallbacks():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line([{"response_type": "forms"}]))
    assert parser.emitted_delta is True
    assert parser.accumulated_text == ""  # the notice is not agent text
    assert parser.feed_line(completed_line("Late text")) == []


def test_form_notice_keeps_its_position_between_agent_text():
    parser = ChatStreamParser("s1")
    content = [{"response_type": "text", "text": "Before "}, {"response_type": "forms"}, "after"]
    events = parse_sse("".join(parser.feed_line(delta_line(content))))
    assert events == [
        ("delta", {"text": "Before "}),
        ("notice", FORM_NOTICE),
        ("delta", {"text": "after"}),
    ]
    assert parser.accumulated_text == "Before after"


def test_each_form_item_gets_its_own_notice():
    parser = ChatStreamParser("s1")
    content = [{"response_type": "forms"}, {"response_type": "form_operation"}]
    assert notices(parser.feed_line(delta_line(content))) == [FORM_NOTICE, FORM_NOTICE]


def test_flow_notice_text_is_passed_through_as_plain_text():
    notice = "A new flow has started. This chat session is currently dedicated to the flow."
    parser = ChatStreamParser("s1")
    assert texts(parser.feed_line(delta_line(notice))) == [notice]


# --- stuck flows (flow_blocked) ----------------------------------------------------------------

STARTED = "A new flow has started. This chat session is currently dedicated to the flow."
RESUMED = "Thanks for your input — continuing the flow now"


def finish_texts(parser):
    return texts(parser.finish())


def finish_notices(parser):
    return notices(parser.finish())


def test_normal_answer_is_not_blocked():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line("Matched question: ..."))
    assert finish_texts(parser) == []
    assert parser.flow_blocked is False


def test_flow_notice_followed_by_an_answer_is_not_blocked():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line(STARTED))
    parser.feed_line(delta_line("SIMULATED HANDOFF CREATED. Case number: HC-123456."))
    assert finish_texts(parser) == []
    assert parser.flow_blocked is False


def test_flow_notice_alone_is_blocked_and_adds_a_reset_notice():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line(STARTED))
    events = parser.finish()
    assert notices(events) == [RESET_NOTICE]
    assert texts(events) == []  # no longer merged into delta text
    assert parser.flow_blocked is True


def test_continuing_the_flow_reply_is_blocked():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line(RESUMED))
    assert finish_notices(parser) == [RESET_NOTICE]
    assert parser.flow_blocked is True


@pytest.mark.parametrize("response_type", ["forms", "form_operation"])
def test_form_content_is_blocked(response_type):
    parser = ChatStreamParser("s1")
    parser.feed_line(completed_line([{"response_type": response_type}]))
    assert finish_notices(parser) == [RESET_NOTICE]
    assert parser.flow_blocked is True


def test_flow_slot_listen_event_is_blocked():
    parser = ChatStreamParser("s1")
    parser.feed_line('{"id": "1", "event": "flow.slot.listen", "data": {"thread_id": "t-1"}}')
    assert finish_notices(parser) == [RESET_NOTICE]
    assert parser.thread_id == "t-1"
    assert parser.flow_blocked is True


def test_reset_notice_comes_before_done():
    parser = ChatStreamParser("s1")
    parser.feed_line(delta_line(RESUMED))
    names = [name for name, _ in parse_sse("".join(parser.finish()))]
    assert names == ["notice", "done"]


# --- finish ------------------------------------------------------------------------------------


def test_finish_emits_done_with_the_session_id():
    parser = ChatStreamParser("sess-9")
    assert parse_sse("".join(parser.finish())) == [("done", {"session_id": "sess-9"})]


def test_finish_emits_message_id_when_present():
    parser = ChatStreamParser("sess-9")
    parser.feed_line(delta_line("Hello"))
    assert parse_sse("".join(parser.finish())) == [("done", {"session_id": "sess-9", "message_id": "m1"})]


# --- error mapping -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        'data: {"event": "error", "data": {"detail": "secret-upstream-detail-xyz"}}',
        '{"error": "secret-upstream-detail-xyz"}',
    ],
)
def test_upstream_error_event_raises_a_generic_error(line):
    parser = ChatStreamParser("s1")
    with pytest.raises(OrchestrateStreamError) as err:
        parser.feed_line(line)
    assert "secret-upstream-detail-xyz" not in str(err.value)


class FakeResponse:
    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return iter(self._lines)

    def __exit__(self, *exc):
        return False


def test_http_error_message_has_no_upstream_body(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 500, "boom", {}, io.BytesIO(b"upstream-body Bearer abc.def.ghi")
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(OrchestrateStreamError) as err:
        list(iter_orchestrate_stream("https://x.example", "agent-1", "tok-secret", "hi"))
    assert str(err.value) == "HTTP 500 from Orchestrate"
    assert "upstream-body" not in str(err.value)
    assert "tok-secret" not in str(err.value)


def test_network_error_message_is_generic(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise OSError("connect failed to 10.1.2.3 with tok-secret")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(OrchestrateStreamError) as err:
        list(iter_orchestrate_stream("https://x.example", "agent-1", "tok-secret", "hi"))
    assert "10.1.2.3" not in str(err.value)
    assert "tok-secret" not in str(err.value)


# --- request building --------------------------------------------------------------------------


def capture_request(monkeypatch, lines=(b"line one\n", b"data: [DONE]\r\n")):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["req"] = req
        seen["timeout"] = timeout
        return FakeResponse(list(lines))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return seen


def test_request_targets_the_run_stream_and_starts_a_new_thread(monkeypatch):
    seen = capture_request(monkeypatch)
    lines = list(iter_orchestrate_stream("https://x.example/inst/1/", "agent-1", "tok", "Hello"))
    req = seen["req"]
    assert lines == ["line one", "data: [DONE]"]
    assert req.full_url == "https://x.example/inst/1/v1/orchestrate/runs/stream"
    assert req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer tok"
    assert req.get_header("X-ibm-thread-id") is None
    assert json.loads(req.data) == {
        "message": {"role": "user", "content": "Hello"},
        "agent_id": "agent-1",
    }


def test_request_continues_a_thread_with_the_thread_id_in_the_body(monkeypatch):
    seen = capture_request(monkeypatch)
    list(iter_orchestrate_stream("https://x.example", "agent-1", "tok", "Hi", thread_id="t-77"))
    assert json.loads(seen["req"].data)["thread_id"] == "t-77"
    assert seen["req"].get_header("X-ibm-thread-id") is None


def test_request_runs_in_the_given_environment(monkeypatch):
    seen = capture_request(monkeypatch)
    list(
        iter_orchestrate_stream(
            "https://x.example", "agent-1", "tok", "Hi", environment_id="env-live"
        )
    )
    assert json.loads(seen["req"].data)["environment_id"] == "env-live"


# --- run-stream events -------------------------------------------------------------------------


def run_event(event, **data):
    return json.dumps({"id": "1796990079664-3", "event": event, "data": data})


def test_run_stream_message_deltas_become_delta_events():
    parser = ChatStreamParser("s1")
    first = run_event(
        "message.delta",
        thread_id="t-1",
        delta={"role": "assistant", "content": [{"id": "1", "response_type": "text", "text": "Here"}]},
    )
    second = run_event(
        "message.delta",
        thread_id="t-1",
        delta={"role": "assistant", "content": [{"id": "1", "response_type": "text", "text": " you go"}]},
    )
    assert texts(parser.feed_line(first) + parser.feed_line(second)) == ["Here", " you go"]
    assert parser.thread_id == "t-1"
    assert parser.accumulated_text == "Here you go"


def test_run_stream_message_id_comes_from_message_created_not_the_stream_position():
    parser = ChatStreamParser("s1")
    parser.feed_line(run_event("run.started", thread_id="t-1", run_id="r-1"))
    assert parser.message_id is None  # the top-level "id" is only the stream position
    parser.feed_line(run_event("message.created", thread_id="t-1", message_id="msg-9"))
    assert parse_sse("".join(parser.finish())) == [
        ("done", {"session_id": "s1", "message_id": "msg-9"})
    ]


def test_run_stream_message_created_is_not_repeated_after_deltas():
    parser = ChatStreamParser("s1")
    delta = run_event(
        "message.delta", delta={"role": "assistant", "content": [{"response_type": "text", "text": "Hi"}]}
    )
    created = run_event(
        "message.created",
        message_id="msg-9",
        message={"content": [{"response_type": "text", "text": "Hi"}]},
    )
    assert texts(parser.feed_line(delta) + parser.feed_line(created)) == ["Hi"]


def test_run_stream_message_created_is_used_when_no_delta_arrived():
    parser = ChatStreamParser("s1")
    created = run_event(
        "message.created",
        message_id="msg-9",
        message={"content": [{"response_type": "text", "text": "Whole answer"}]},
    )
    assert texts(parser.feed_line(created)) == ["Whole answer"]


def test_run_stream_failed_run_raises_a_generic_error():
    parser = ChatStreamParser("s1")
    with pytest.raises(OrchestrateStreamError) as err:
        parser.feed_line(run_event("run.failed", detail="secret-upstream-detail-xyz"))
    assert "secret-upstream-detail-xyz" not in str(err.value)
