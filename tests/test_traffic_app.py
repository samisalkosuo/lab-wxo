"""Tests for the traffic-gen container app (traffic-gen/app.py): multi-user API keys.

The app lives outside the importable packages, so it is loaded from its file path.
No network calls are made: token exchange, catalog lookup and sending are all faked.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

APP_PATH = Path(__file__).resolve().parent.parent / "traffic-gen" / "app.py"


@pytest.fixture(scope="module")
def app():
    spec = importlib.util.spec_from_file_location("traffic_gen_app", APP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolves string annotations via sys.modules
    sys.modules["traffic_gen_app"] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop("traffic_gen_app", None)


class _StopLoop(BaseException):
    """Raised by fakes to break out of main()'s infinite scheduler loop."""


# --- load_api_keys_csv -------------------------------------------------------


def test_load_csv_basic(app, tmp_path):
    path = tmp_path / "k.csv"
    path.write_text("user,api_key\nalice,key-a\nbob,key-b\n", encoding="utf-8")
    assert app.load_api_keys_csv(path) == [("alice", "key-a"), ("bob", "key-b")]


def test_load_csv_bom_comments_blank_lines(app, tmp_path):
    path = tmp_path / "k.csv"
    path.write_text(
        "\ufeff# header comment\n\nuser,api_key\n\nalice,key-a\n"
        "# mid comment\n  ,  \nbob , key-b \n",
        encoding="utf-8",
    )
    assert app.load_api_keys_csv(path) == [("alice", "key-a"), ("bob", "key-b")]


def test_load_csv_empty_key_skipped_and_blank_user_numbered(app, tmp_path, capsys):
    path = tmp_path / "k.csv"
    path.write_text(
        "user,api_key\nalice,key-a\nbob,\n,key-c\ncarol\n", encoding="utf-8"
    )
    result = app.load_api_keys_csv(path)
    # Row numbers are 1-based data rows: blank-user row is data row 3.
    assert result == [("alice", "key-a"), ("user-3", "key-c")]
    out = capsys.readouterr().out
    assert "data row 2 has no api_key" in out
    assert "data row 4 has no api_key" in out
    assert "key-a" not in out and "key-c" not in out


def test_load_csv_without_user_column(app, tmp_path):
    path = tmp_path / "k.csv"
    path.write_text("api_key\nkey-a\nkey-b\n", encoding="utf-8")
    assert app.load_api_keys_csv(path) == [("user-1", "key-a"), ("user-2", "key-b")]


def test_load_csv_no_header_warns_and_returns_empty(app, tmp_path, capsys):
    path = tmp_path / "k.csv"
    path.write_text("alice,key-a\nbob,key-b\n", encoding="utf-8")
    assert app.load_api_keys_csv(path) == []
    out = capsys.readouterr().out
    assert "header must contain" in out
    assert "key-a" not in out


def test_load_csv_empty_file(app, tmp_path):
    path = tmp_path / "k.csv"
    path.write_text("", encoding="utf-8")
    assert app.load_api_keys_csv(path) == []


def test_load_csv_missing_file_raises(app, tmp_path):
    with pytest.raises(OSError):
        app.load_api_keys_csv(tmp_path / "nope.csv")


# --- build_user_keys ---------------------------------------------------------


def test_build_user_keys_default_first(app):
    pool = app.build_user_keys("env-key", [("alice", "key-a"), ("bob", "key-b")])
    assert pool == [("default", "env-key"), ("alice", "key-a"), ("bob", "key-b")]


def test_build_user_keys_no_csv(app):
    assert app.build_user_keys("env-key", []) == [("default", "env-key")]


def test_build_user_keys_dedupes_keys(app, capsys):
    pool = app.build_user_keys(
        "env-key", [("alice", "env-key"), ("bob", "key-b"), ("bob2", "key-b")]
    )
    assert pool == [("default", "env-key"), ("bob", "key-b")]
    out = capsys.readouterr().out
    assert "alice" in out and "bob2" in out
    assert "env-key" not in out and "key-b" not in out


def test_build_user_keys_duplicate_labels_suffixed(app):
    pool = app.build_user_keys(
        "env-key",
        [("alice", "k1"), ("alice", "k2"), ("alice", "k3"), ("default", "k4")],
    )
    assert [u for u, _ in pool] == ["default", "alice", "alice-2", "alice-3", "default-2"]
    assert [k for _, k in pool] == ["env-key", "k1", "k2", "k3", "k4"]


# --- send_prompt user label --------------------------------------------------


class _FakeApi:
    def __init__(self, name: str = "fake") -> None:
        self.name = name
        self.calls: list[tuple[str, str]] = []

    def request(self, url, *, method="GET", body=None, retries=3):
        self.calls.append((method, url))
        return {}

    def stream(self, url, body, *, timeout=0):
        self.calls.append(("STREAM", url))
        return [{"event": "run.completed", "data": {"thread_id": "t-1"}}]


def _entry(app, flow_triggering=False):
    return app.PoolEntry(
        name="my_agent", agent_id="a-1", flow_triggering=flow_triggering, prompts=["hello"]
    )


def test_send_prompt_prefixes_user_label(app, capsys):
    api = _FakeApi()
    app.send_prompt(api, "https://x/instances/1", _entry(app), "alice")
    out = capsys.readouterr().out
    assert "[alice] my_agent" in out
    assert [c[0] for c in api.calls] == ["STREAM"]
    assert "/v1/orchestrate/runs/stream" in api.calls[0][1]


def test_send_prompt_flow_triggering_is_fire_and_forget(app, capsys):
    api = _FakeApi()
    app.send_prompt(api, "https://x/instances/1", _entry(app, flow_triggering=True))
    assert api.calls == [("POST", "https://x/instances/1/v1/orchestrate/runs")]
    assert "sent (fire-and-forget)" in capsys.readouterr().out


def test_send_prompt_no_user_keeps_unprefixed_log(app, capsys):
    app.send_prompt(_FakeApi(), "https://x/instances/1", _entry(app))
    out = capsys.readouterr().out
    assert "my_agent" in out
    assert "[alice]" not in out
    # label must start right after the timestamp, i.e. no "[user] " prefix
    assert out.split("Z] ", 1)[1].startswith("my_agent")


# --- main(): per-call user selection ----------------------------------------


@pytest.fixture
def main_env(app, tmp_path, monkeypatch):
    """Patch everything main() touches so it runs offline and stops after N sends."""
    monkeypatch.setenv("WXO_API_KEY", "env-key")
    monkeypatch.setenv("WXO_URL", "https://x/instances/1")
    monkeypatch.setenv("REPO_ROOT", str(tmp_path))
    monkeypatch.delenv("WXO_API_KEYS_FILE", raising=False)
    monkeypatch.delenv("AGENT_FILTER", raising=False)

    class FakeTokens:
        failing: set[str] = set()

        def __init__(self, api_key, env_type):
            self.api_key = api_key

        def get(self):
            if self.api_key in FakeTokens.failing:
                raise RuntimeError("token exchange failed")
            return "tok"

        def refresh(self):
            return self.get()

    sent: list[tuple[str, str | None]] = []
    limit = {"n": 40}

    def fake_send(api, base_url, entry, user=None, feedback=None):
        sent.append((api._tokens.api_key, user))
        if len(sent) >= limit["n"]:
            raise _StopLoop

    spec = app.AgentSpec(name="my_agent", flow_triggering=False, prompts=["hi"])
    pool_entry = app.PoolEntry(
        name="my_agent", agent_id="a-1", flow_triggering=False, prompts=["hi"]
    )
    catalog_apis: list[str] = []

    def fake_catalog(api, base_url):
        catalog_apis.append(api._tokens.api_key)
        return {"my_agent": app.CatalogEntry("a-1", {})}

    monkeypatch.setattr(app, "TokenManager", FakeTokens)
    monkeypatch.setattr(app, "discover_agents", lambda root, flt: [spec])
    monkeypatch.setattr(app, "load_catalog", fake_catalog)
    monkeypatch.setattr(app, "resolve_pool", lambda s, c, e: [pool_entry])
    monkeypatch.setattr(app, "send_prompt", fake_send)
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    app.random.seed(1234)
    return {"sent": sent, "tokens": FakeTokens, "catalog": catalog_apis, "limit": limit}


def test_main_picks_random_user_per_call(app, main_env, tmp_path, monkeypatch, capsys):
    keys = tmp_path / "api-keys.csv"
    keys.write_text("user,api_key\nalice,key-a\nbob,key-b\n", encoding="utf-8")
    monkeypatch.setenv("WXO_API_KEYS_FILE", str(keys))

    with pytest.raises(_StopLoop):
        app.main()

    sent = main_env["sent"]
    assert len(sent) == 40
    used = {user for _, user in sent}
    assert used == {"default", "alice", "bob"}
    # each call's user label matches the key that was actually used
    expected = {"default": "env-key", "alice": "key-a", "bob": "key-b"}
    assert all(expected[user] == key for key, user in sent)
    # catalog uses the default user
    assert main_env["catalog"] == ["env-key"]
    out = capsys.readouterr().out
    assert "Users in pool (3): default, alice, bob" in out
    for secret in ("env-key", "key-a", "key-b"):
        assert secret not in out


def test_main_without_csv_single_default_user_unlabelled(app, main_env):
    main_env["limit"]["n"] = 5
    with pytest.raises(_StopLoop):
        app.main()
    # no CSV -> only the env key and no user label passed to send_prompt
    assert main_env["sent"] == [("env-key", None)] * 5


def test_main_missing_csv_file_falls_back_to_env_key(app, main_env, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WXO_API_KEYS_FILE", str(tmp_path / "missing.csv"))
    main_env["limit"]["n"] = 3
    with pytest.raises(_StopLoop):
        app.main()
    assert main_env["sent"] == [("env-key", None)] * 3
    assert "Cannot read WXO_API_KEYS_FILE" in capsys.readouterr().out


def test_main_drops_failing_keys(app, main_env, tmp_path, monkeypatch, capsys):
    keys = tmp_path / "api-keys.csv"
    keys.write_text("user,api_key\nalice,key-a\nbob,key-b\n", encoding="utf-8")
    monkeypatch.setenv("WXO_API_KEYS_FILE", str(keys))
    main_env["tokens"].failing = {"key-a"}

    with pytest.raises(_StopLoop):
        app.main()

    assert {user for _, user in main_env["sent"]} == {"default", "bob"}
    out = capsys.readouterr().out
    assert "User 'alice': authentication failed" in out
    assert "key-a" not in out


def test_main_default_failing_uses_first_valid_user_for_catalog(
    app, main_env, tmp_path, monkeypatch
):
    keys = tmp_path / "api-keys.csv"
    keys.write_text("user,api_key\nalice,key-a\n", encoding="utf-8")
    monkeypatch.setenv("WXO_API_KEYS_FILE", str(keys))
    main_env["tokens"].failing = {"env-key"}

    with pytest.raises(_StopLoop):
        app.main()

    assert main_env["catalog"] == ["key-a"]
    assert {user for _, user in main_env["sent"]} == {"alice"}


def test_main_all_keys_failing_exits(app, main_env, tmp_path, monkeypatch):
    keys = tmp_path / "api-keys.csv"
    keys.write_text("user,api_key\nalice,key-a\n", encoding="utf-8")
    monkeypatch.setenv("WXO_API_KEYS_FILE", str(keys))
    main_env["tokens"].failing = {"env-key", "key-a"}

    with pytest.raises(SystemExit) as exc:
        app.main()
    assert exc.value.code == 1
    assert main_env["sent"] == []


# --- synthetic feedback ------------------------------------------------------


def _write_feedback(app, monkeypatch, tmp_path, text):
    tg = tmp_path / "traffic-gen"
    tg.mkdir(exist_ok=True)
    (tg / "feedback.yaml").write_text(text, encoding="utf-8")
    # the loader looks next to app.py first; point it at the temp dir instead of the real file
    monkeypatch.setattr(app, "__file__", str(tmp_path / "elsewhere" / "app.py"))
    return tmp_path


def test_decide_rate_zero_never_rates_and_rate_hundred_always(app):
    assert {app.FeedbackConfig(rate_percent=0).decide("a") for _ in range(200)} == {None}
    assert None not in {app.FeedbackConfig(rate_percent=100).decide("a") for _ in range(200)}


def test_decide_uses_per_agent_and_default_positive_share(app):
    app.random.seed(7)
    cfg = app.FeedbackConfig(
        rate_percent=100, positive_percent={"good": 100, "bad": 0}, default_positive_percent=50
    )
    assert all(cfg.decide("good") is True for _ in range(100))
    assert all(cfg.decide("bad") is False for _ in range(100))
    mixed = {cfg.decide("unlisted") for _ in range(200)}
    assert mixed == {True, False}


def test_decide_overall_ratios_are_close_to_configuration(app):
    app.random.seed(42)
    cfg = app.FeedbackConfig(rate_percent=35, default_positive_percent=75)
    results = [cfg.decide("x") for _ in range(20000)]
    rated = [r for r in results if r is not None]
    assert 0.32 < len(rated) / len(results) < 0.38
    assert 0.72 < sum(rated) / len(rated) < 0.78


def test_load_feedback_config_reads_agents_and_default(app, monkeypatch, tmp_path):
    root = _write_feedback(app, monkeypatch, tmp_path, "default: 60\nhello_world: 90\ntranslator: 85\n")
    cfg = app.load_feedback_config(root, 20)
    assert cfg.rate_percent == 20
    assert cfg.default_positive_percent == 60
    assert cfg.positive_percent == {"hello_world": 90, "translator": 85}


def test_load_feedback_config_ignores_invalid_values(app, monkeypatch, tmp_path, capsys):
    root = _write_feedback(app, monkeypatch, tmp_path, "default: 150\nhello_world: abc\ntranslator: 85\n")
    cfg = app.load_feedback_config(root, 35)
    assert cfg.default_positive_percent == app.DEFAULT_POSITIVE_PERCENT
    assert cfg.positive_percent == {"translator": 85}
    out = capsys.readouterr().out
    assert "'default': '150'" in out and "'hello_world': 'abc'" in out


class _FeedbackApi:
    """Fake Api for a completed run: run stream -> thread messages -> PATCH."""

    def __init__(self, messages, events=None):
        self.messages = messages
        self.events = events if events is not None else [
            {"event": "run.started", "data": {"thread_id": "t-1", "run_id": "r-1"}},
            {"event": "message.created", "data": {"thread_id": "t-1", "message_id": "asst-msg"}},
            {"event": "run.completed", "data": {"thread_id": "t-1", "run_id": "r-1"}},
        ]
        self.calls: list[tuple[str, str, object]] = []

    def stream(self, url, body, *, timeout=0):
        self.calls.append(("STREAM", url, body))
        return self.events

    def request(self, url, *, method="GET", body=None, retries=3):
        self.calls.append((method, url, body))
        if url.endswith("/threads/t-1/messages"):
            return self.messages
        return {}


_THREAD = [
    {"id": "user-msg", "role": "user", "content": [{"id": "1", "text": "hi"}]},
    {"id": "asst-msg", "role": "assistant", "content": [{"id": "1", "text": "hello"}]},
]


def test_send_prompt_rates_last_assistant_message_when_completed(app, monkeypatch, capsys):
    api = _FeedbackApi(_THREAD)
    cfg = app.FeedbackConfig(rate_percent=100, default_positive_percent=100)
    app.send_prompt(api, "https://x/instances/1", _entry(app), None, cfg)
    patches = [c for c in api.calls if c[0] == "PATCH"]
    assert patches == [
        (
            "PATCH",
            "https://x/instances/1/v1/orchestrate/threads/t-1/messages/asst-msg",
            {"message_state": {"content": {"1": {"feedback": {"is_positive": True}}}}},
        )
    ]
    out = capsys.readouterr().out
    assert "completed" in out and "+thumbs-up" in out


def test_send_prompt_thumbs_down_logged(app, monkeypatch, capsys):
    api = _FeedbackApi(_THREAD)
    cfg = app.FeedbackConfig(rate_percent=100, default_positive_percent=0)
    app.send_prompt(api, "https://x/instances/1", _entry(app), None, cfg)
    assert "+thumbs-down" in capsys.readouterr().out
    assert [c[2] for c in api.calls if c[0] == "PATCH"] == [
        {"message_state": {"content": {"1": {"feedback": {"is_positive": False}}}}}
    ]


def test_send_prompt_no_feedback_when_disabled_or_not_selected(app):
    for cfg in (None, app.FeedbackConfig(rate_percent=0)):
        api = _FeedbackApi(_THREAD)
        app.send_prompt(api, "https://x/instances/1", _entry(app), None, cfg)
        assert not [c for c in api.calls if c[0] == "PATCH"]
        assert not [c for c in api.calls if c[1].endswith("/threads/t-1/messages")]


def test_send_prompt_feedback_failure_is_logged_not_raised(app, monkeypatch, capsys):
    api = _FeedbackApi(_THREAD)
    original = api.request

    def failing(url, *, method="GET", body=None, retries=3):
        if method == "PATCH":
            raise RuntimeError("HTTP 500")
        return original(url, method=method, body=body, retries=retries)

    api.request = failing
    cfg = app.FeedbackConfig(rate_percent=100)
    app.send_prompt(api, "https://x/instances/1", _entry(app), None, cfg)
    assert "feedback failed: HTTP 500" in capsys.readouterr().out


def test_send_prompt_streams_to_the_live_environment(app):
    api = _FeedbackApi(_THREAD)
    entry = _entry(app)
    entry.environment_id = "env-live"
    app.send_prompt(api, "https://x/instances/1", entry, None, None)
    method, url, body = api.calls[0]
    assert method == "STREAM"
    assert url.startswith("https://x/instances/1/v1/orchestrate/runs/stream")
    assert body == {
        "message": {"role": "user", "content": "hello"},
        "agent_id": "a-1",
        "environment_id": "env-live",
    }


@pytest.mark.parametrize(
    ("end_event", "logged"),
    [("run.failed", "failed"), ("run.cancelled", "cancelled"), (None, "incomplete")],
)
def test_send_prompt_logs_the_run_outcome_and_never_rates_unfinished_runs(
    app, capsys, end_event, logged
):
    events = [{"event": "run.started", "data": {"thread_id": "t-1"}}]
    if end_event:
        events.append({"event": end_event, "data": {"thread_id": "t-1"}})
    api = _FeedbackApi(_THREAD, events)
    app.send_prompt(api, "https://x/instances/1", _entry(app), None, app.FeedbackConfig(rate_percent=100))
    assert f"→ {logged} (" in capsys.readouterr().out
    assert not [c for c in api.calls if c[0] == "PATCH"]


def test_send_prompt_stream_error_is_logged_not_raised(app, capsys):
    api = _FeedbackApi(_THREAD)

    def boom(url, body, *, timeout=0):
        raise RuntimeError("HTTP 500 POST x")

    api.stream = boom
    app.send_prompt(api, "https://x/instances/1", _entry(app), None, None)
    assert "ERROR: HTTP 500 POST x" in capsys.readouterr().out


def test_api_stream_parses_sse_events_and_ignores_noise(app, monkeypatch):
    raw = (
        'data: {"event": "run.started", "data": {"thread_id": "t-1"}}\n\n'
        ": keep-alive\n"
        "data: [DONE]\n"
        '{"event": "run.completed", "data": {}}\n'
    ).encode()
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return raw

    def fake_urlopen(req, timeout=None):
        seen["req"], seen["timeout"] = req, timeout
        return _Resp()

    class _Tokens:
        def get(self):
            return "tok"

        def refresh(self):
            return "tok"

    monkeypatch.setattr(app.urllib.request, "urlopen", fake_urlopen)
    events = app.Api(_Tokens()).stream("https://x/runs/stream", {"a": 1})
    assert [e["event"] for e in events] == ["run.started", "run.completed"]
    assert seen["req"].get_header("Accept") == "text/event-stream"
    assert seen["req"].get_method() == "POST"
