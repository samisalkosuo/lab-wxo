"""Tests for cqa_log_unanswered_question and merged cqa_list_unanswered_questions.

Run with:  pytest tests/test_citizen_qa_unanswered.py -v

Offline only: uses the FakeWxo / StoreWxo pattern to test tool entrypoints, store integration,
credentials resolution, error handling, redaction, caps, and baseline merging without network.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from test_citizen_qa_store import StoreWxo  # noqa: E402, I001
from tools.citizen_qa import citizen_qa as cqa  # noqa: E402
from tools.citizen_qa import kbclient  # noqa: E402
from tools.citizen_qa import storeclient as sc  # noqa: E402
from tools.citizen_qa import storecodec as codec  # noqa: E402
from tools.citizen_qa.data import unanswered  # noqa: E402

WHEN = datetime(2026, 12, 3, 7, 0, 0, tzinfo=UTC)


class CustomStoreWxo(StoreWxo):
    """StoreWxo supporting custom knowledge base names."""

    def __init__(self, *args, kb_name: str = "cqa_store", **kwargs):
        super().__init__(*args, **kwargs)
        self.kb_name = kb_name

    def __call__(self, method, url, headers, body):
        if url.endswith("/knowledge-bases") and method == "GET":
            self.calls.append((method, url))
            kbs = [{"id": f"kb-{i}", "name": self.kb_name} for i in range(self.kb_count)]
            return 200, json.dumps(kbs)
        return super().__call__(method, url, headers, body)


def _mock_store_env(monkeypatch, fake: StoreWxo, store_kb: str = "cqa_store"):
    """Patch connections.key_value and Store.open to use the fake transport."""
    creds = {
        "api_key": "k-secret",
        "url": "https://wxo.example.com/instances/inst-1",
        "iam_url": "https://iam.cloud.ibm.com/identity/token",
        "store_kb": store_kb,
    }
    monkeypatch.setattr(cqa.connections, "key_value", lambda app_id: creds)

    orig_open = sc.Store.open

    def _open(api_key, base_url, iam_url="", kb_name=sc.STORE_KB_NAME, **kwargs):
        kwargs["http"] = fake
        kwargs["sleep"] = lambda s: None
        return orig_open(api_key, base_url, iam_url=iam_url, kb_name=kb_name, **kwargs)

    monkeypatch.setattr(sc.Store, "open", _open)


def _call_log(**kwargs) -> dict:
    fn = getattr(cqa.cqa_log_unanswered_question, "fn", cqa.cqa_log_unanswered_question)
    return json.loads(fn(**kwargs))


def _call_list(**kwargs) -> dict:
    fn = getattr(cqa.cqa_list_unanswered_questions, "fn", cqa.cqa_list_unanswered_questions)
    return json.loads(fn(**kwargs))


# ---------------------------------------------------------------------------
# Logging tool: cqa_log_unanswered_question
# ---------------------------------------------------------------------------
def test_log_unanswered_question_happy_path(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="English",
        neutral_restatement="Can I get a fishing permit for Lake Koivuranta?",
        topic_hint="LEISURE",
    )
    assert data["status"] == "ok"
    assert data["logged"] is True
    assert data["gap_id"].startswith("L-")
    assert len(fake.written) == 1


def test_log_unanswered_question_redaction(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    # Contains phone numbers, emails, digits
    data = _call_log(
        language="Finnish",
        neutral_restatement="Matti Meikalainen 0401234567 matti@example.fi kysyi laituripaikkaa",
        topic_hint="LEISURE",
    )
    assert data["status"] == "ok"
    assert data["logged"] is True

    # Check written file name does not contain digits, phone numbers or email
    file_name = list(fake.written.keys())[0]
    assert "0401234567" not in file_name
    assert "matti@example.fi" not in file_name
    assert "@" not in file_name


def test_log_unanswered_question_only_digits_or_emails_fails_gracefully(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="Finnish",
        neutral_restatement="040-1234567 user@test.fi 12345",
        topic_hint="LEISURE",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "NO_WORDS"
    assert len(fake.written) == 0


def test_log_unanswered_question_topic_whitelist(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    # Unknown topic
    data = _call_log(
        language="en",
        neutral_restatement="Where can I play football?",
        topic_hint="SPORTS",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "UNKNOWN_TOPIC"

    # Empty topic
    data_empty = _call_log(
        language="en",
        neutral_restatement="Where can I play football?",
        topic_hint="",
    )
    assert data_empty["status"] == "error"
    assert data_empty["logged"] is False
    assert data_empty["error_code"] == "UNKNOWN_TOPIC"
    assert len(fake.written) == 0


def test_log_unanswered_question_missing_connection(monkeypatch):
    # Simulate missing / unconfigured connection
    def _raise_missing(app_id):
        raise RuntimeError("missing connection")

    monkeypatch.setattr(cqa.connections, "key_value", _raise_missing)

    data = _call_log(
        language="en",
        neutral_restatement="Can I get a parking permit?",
        topic_hint="PARK",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "STORE_UNAVAILABLE"


def test_log_unanswered_question_store_down_graceful(monkeypatch):
    fake = CustomStoreWxo(put_status=500)
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        neutral_restatement="Can I get a parking permit?",
        topic_hint="PARK",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "WRITE_FAILED"


def test_log_unanswered_question_total_caps_reached(monkeypatch):
    # Pre-fill store with MAX_EVENTS_TOTAL (300) events
    files = [
        codec.encode_hc(f"HC-{100000 + i}", "en", "PARK", WHEN + timedelta(seconds=i))
        for i in range(codec.MAX_EVENTS_TOTAL)
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        neutral_restatement="Can I get a parking permit?",
        topic_hint="PARK",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "CAP_REACHED"


def test_log_unanswered_question_per_key_cap_reached(monkeypatch):
    # Fill one live gap with MAX_EVENTS_PER_KEY (25) events
    key = "a1b2c3"
    files = [
        codec.encode_gap("PARK", "en", ["resident", "parking"], key, WHEN + timedelta(seconds=i))
        for i in range(codec.MAX_EVENTS_PER_KEY)
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        neutral_restatement="resident parking permit details",
        topic_hint="PARK",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "CAP_REACHED"


def test_log_unanswered_question_custom_store_kb(monkeypatch):
    fake = CustomStoreWxo(kb_name="cqa_store_custom")
    opened_kbs = []

    orig_open = sc.Store.open

    def _open(api_key, base_url, iam_url="", kb_name=sc.STORE_KB_NAME, **kwargs):
        opened_kbs.append(kb_name)
        kwargs["http"] = fake
        kwargs["sleep"] = lambda s: None
        return orig_open(api_key, base_url, iam_url=iam_url, kb_name=kb_name, **kwargs)

    _mock_store_env(monkeypatch, fake, store_kb="cqa_store_custom")
    monkeypatch.setattr(sc.Store, "open", _open)

    data = _call_log(
        language="en",
        neutral_restatement="Can I get a parking permit?",
        topic_hint="PARK",
    )
    assert data["status"] == "ok"
    assert "cqa_store_custom" in opened_kbs


# ---------------------------------------------------------------------------
# Listing tool: cqa_list_unanswered_questions
# ---------------------------------------------------------------------------
def test_list_unanswered_questions_without_connection_returns_baseline(monkeypatch):
    def _raise_missing(app_id):
        raise RuntimeError("no conn")

    monkeypatch.setattr(cqa.connections, "key_value", _raise_missing)

    data = _call_list()
    assert data["status"] == "found"
    assert data["total"] == 5
    baseline_ids = [g["gap_id"] for g in unanswered.list_gaps()]
    assert [g["gap_id"] for g in data["gaps"]] == baseline_ids


def test_list_unanswered_questions_with_store_down_returns_baseline(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    # Simulate KB_NOT_FOUND or connection failure when opening
    def _raise_not_found(*a, **k):
        raise kbclient.KbError("KB_NOT_FOUND", "not found")

    monkeypatch.setattr(sc.Store, "open", _raise_not_found)

    data = _call_list()
    assert data["status"] == "found"
    assert data["total"] == 5
    assert [g["gap_id"] for g in data["gaps"]] == ["U-001", "U-004", "U-002", "U-003", "U-005"]


def test_list_unanswered_questions_merges_baseline_and_live(monkeypatch):
    # Add 2 events for a live gap
    key = "f1f2f3"
    t1 = WHEN + timedelta(seconds=1)
    files = [
        codec.encode_gap("LEISURE", "en", ["lake", "fishing", "permit"], key, WHEN),
        codec.encode_gap("LEISURE", "en", ["lake", "fishing", "permit"], key, t1),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_list()
    assert data["status"] == "found"
    assert data["total"] == 6  # 5 baseline + 1 live gap

    # Check baseline rows remain untouched
    u002 = next(g for g in data["gaps"] if g["gap_id"] == "U-002")
    assert u002["times_asked"] == 4
    assert u002["topic_hint"] == "LEISURE"

    # Check live gap row
    live = next(g for g in data["gaps"] if g["gap_id"] == "L-F1F2F3")
    assert live["times_asked"] == 2
    assert live["topic_hint"] == "LEISURE"
    assert live["language"] == "en"


def test_list_unanswered_questions_topic_filter(monkeypatch):
    key = "f1f2f3"
    files = [
        codec.encode_gap("LEISURE", "en", ["lake", "fishing"], key, WHEN),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    # Filter PARK
    data_park = _call_list(topic="PARK")
    assert data_park["topic_filter"] == "PARK"
    assert all(g["topic_hint"] == "PARK" for g in data_park["gaps"])
    assert "L-F1F2F3" not in [g["gap_id"] for g in data_park["gaps"]]

    # Filter LEISURE
    data_leisure = _call_list(topic="LEISURE")
    assert data_leisure["topic_filter"] == "LEISURE"
    assert all(g["topic_hint"] == "LEISURE" for g in data_leisure["gaps"])
    assert "L-F1F2F3" in [g["gap_id"] for g in data_leisure["gaps"]]

    # Unknown topic
    data_unknown = _call_list(topic="INVALID")
    assert data_unknown["status"] == "error"
    assert data_unknown["error_code"] == "UNKNOWN_TOPIC"


def test_list_unanswered_questions_sort_and_limit_10(monkeypatch):
    # Create 8 live gaps each asked 10 times to push baseline items down
    files = []
    for i in range(8):
        key = f"a0b0c{i}"
        for s in range(10):
            ts = WHEN + timedelta(seconds=s)
            tokens = [f"sana{chr(97+i)}", "roskis"]
            files.append(codec.encode_gap("WASTE", "fi", tokens, key, ts))

    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_list()
    assert data["total"] == 10
    assert len(data["gaps"]) == 10

    # Top 8 must be the 10-count live gaps, followed by highest-count baseline (U-001: 9, U-004: 6)
    counts = [g["times_asked"] for g in data["gaps"]]
    assert counts == [10, 10, 10, 10, 10, 10, 10, 10, 9, 6]
    assert data["gaps"][8]["gap_id"] == "U-001"
    assert data["gaps"][9]["gap_id"] == "U-004"


def test_list_unanswered_questions_resolved_gap_hidden(monkeypatch):
    # Resolve U-002 and a live gap L-A1B2C3
    live_key = "a1b2c3"
    files = [
        codec.encode_gap("PARK", "en", ["parking", "permit"], live_key, WHEN),
        codec.encode_res("U-002", "QA-LEISURE-005", 1),
        codec.encode_res("L-A1B2C3", "QA-PARK-006", 1),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_list()
    gap_ids = [g["gap_id"] for g in data["gaps"]]
    assert "U-002" not in gap_ids
    assert "L-A1B2C3" not in gap_ids
    assert "U-001" in gap_ids
