"""Tests that cqa_create_handoff_case also records the case in the cqa_store knowledge base.

Run with:  pytest tests/test_citizen_qa_handoff_record.py -v

Offline only: the StoreWxo fake replaces the network. The result the citizen agent sees must be
the same with or without the store.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from test_citizen_qa_unanswered import CustomStoreWxo, _mock_store_env  # noqa: E402, I001
from tools.citizen_qa import citizen_qa as cqa  # noqa: E402
from tools.citizen_qa import storecodec as codec  # noqa: E402

ARGS = {"language": "English", "question_summary": "I need a person to look at my permit",
        "topic_hint": "PARK", "contact": "me@example.com"}


def _call(**kwargs) -> dict:
    fn = getattr(cqa.cqa_create_handoff_case, "fn", cqa.cqa_create_handoff_case)
    return json.loads(fn(**{**ARGS, **kwargs}))


def _without_store(monkeypatch) -> dict:
    def _missing(app_id):
        raise RuntimeError("missing connection")

    monkeypatch.setattr(cqa.connections, "key_value", _missing)
    return _call()


def _cases(fake) -> list[dict]:
    return codec.decode_all(list(fake.written))["hc"]


def test_case_is_recorded_with_the_same_id(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call()

    assert data["status"] == "success"
    assert data["simulated"] is True and data["delivered"] is False
    assert len(fake.written) == 1
    assert [r["case_id"] for r in _cases(fake)] == [data["case_id"]]
    assert _cases(fake)[0]["topic"] == "PARK"


def test_result_is_the_same_with_and_without_the_store(monkeypatch):
    plain = _without_store(monkeypatch)
    _mock_store_env(monkeypatch, CustomStoreWxo())

    assert _call() == plain


def test_repeat_is_idempotent(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    first = _call()
    second = _call()

    assert second["case_id"] == first["case_id"]
    assert len(fake.written) == 1


def test_store_down_does_not_fail_the_handoff(monkeypatch):
    plain = _without_store(monkeypatch)
    _mock_store_env(monkeypatch, CustomStoreWxo(put_status=500))

    assert _call() == plain


def test_store_missing_does_not_fail_the_handoff(monkeypatch):
    plain = _without_store(monkeypatch)

    assert plain["status"] == "success"
    assert plain["case_id"].startswith("HC-")


def test_no_topic_is_recorded_as_none(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call(topic_hint="")

    assert data["status"] == "success"
    assert _cases(fake)[0]["topic"] is None


def test_invalid_input_writes_nothing(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    assert _call(question_summary="  ")["error_code"] == "EMPTY_SUMMARY"
    assert _call(topic_hint="NOPE")["error_code"] == "UNKNOWN_TOPIC"
    assert fake.written == {}


def test_nothing_but_the_case_data_reaches_the_store(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    _call()

    blob = json.dumps(fake.written)
    assert "me@example.com" not in blob
    assert "permit" not in blob


def test_handoff_tool_has_the_store_connection_and_stays_unattached():
    scenario = yaml.safe_load(
        (_REPO_ROOT / "scenarios" / "citizen-qa" / "scenario.yaml").read_text(encoding="utf-8"))
    tools = next(t for t in scenario["tools"] if t["path"] == "tools/citizen_qa")
    assert tools["app_id"] == "cqa_kb_writer"
    assert "cqa_create_handoff_case" in tools["names"]
    assert "cqa_create_handoff_case" not in tools["attached"]
