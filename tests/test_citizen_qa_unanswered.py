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


def _call_manage(**kwargs) -> dict:
    fn = getattr(cqa.cqa_manage_unanswered_question, "fn", cqa.cqa_manage_unanswered_question)
    return json.loads(fn(**kwargs))


# ---------------------------------------------------------------------------
# Logging tool: cqa_log_unanswered_question
# ---------------------------------------------------------------------------
def test_log_unanswered_question_happy_path(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="English",
        original_question="Can I get a fishing permit for Lake Koivuranta?",
        category="city",
    )
    assert data["status"] == "ok"
    assert data["logged"] is True
    assert data["gap_id"].startswith("L-")
    assert data["truncated"] is False
    assert len(fake.written) == 1
    file_name = list(fake.written.keys())[0]
    rec = codec.decode_name(file_name)
    assert rec["question"] == "Can I get a fishing permit for Lake Koivuranta?"


def test_log_unanswered_question_verbatim_with_digits_and_at(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    raw = "Matti Meikäläinen 0401234567 matti@example.fi kysyi laituripaikkaa klo 14:00"
    data = _call_log(
        language="Finnish",
        original_question=raw,
        category="city",
    )
    assert data["status"] == "ok"
    assert data["logged"] is True
    assert data["truncated"] is False

    # Check written file name decodes back to the verbatim raw text
    file_name = list(fake.written.keys())[0]
    rec = codec.decode_name(file_name)
    assert rec["question"] == raw


def test_log_unanswered_question_truncation_flag(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    long_question = "Mitä lupia tarvitaan rantasaunan rakentamiseen? " * 15  # > 500 chars
    data = _call_log(
        language="fi",
        original_question=long_question,
        category="city",
    )
    assert data["status"] == "ok"
    assert data["logged"] is True
    assert data["truncated"] is True
    file_name = list(fake.written.keys())[0]
    rec = codec.decode_name(file_name)
    assert len(rec["question"]) == 500


def test_log_unanswered_question_empty_text_fails_gracefully(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="Finnish",
        original_question="   ",
        category="city",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "NO_WORDS"
    assert len(fake.written) == 0


def test_log_unanswered_question_category_whitelist(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    # Unknown category (a topic code is no longer valid)
    for bad in ("SPORTS", "PARK"):
        data = _call_log(
            language="en",
            original_question="Where can I play football?",
            category=bad,
        )
        assert data["status"] == "error"
        assert data["logged"] is False
        assert data["error_code"] == "UNKNOWN_CATEGORY"
    assert len(fake.written) == 0

    # not_city is logged as GAP_NOTCITY_...
    data = _call_log(
        language="en",
        original_question="Where can I play football?",
        category="not_city",
    )
    assert data["status"] == "ok" and data["logged"] is True
    assert list(fake.written)[0].startswith("GAP_NOTCITY_en_")


def test_log_unanswered_question_missing_connection(monkeypatch):
    # Simulate missing / unconfigured connection
    def _raise_missing(app_id):
        raise RuntimeError("missing connection")

    monkeypatch.setattr(cqa.connections, "key_value", _raise_missing)

    data = _call_log(
        language="en",
        original_question="Can I get a parking permit?",
        category="city",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "STORE_UNAVAILABLE"


def test_log_unanswered_question_store_down_graceful(monkeypatch):
    fake = CustomStoreWxo(put_status=500)
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        original_question="Can I get a parking permit?",
        category="city",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "WRITE_FAILED"


def test_log_unanswered_question_index_error_detected(monkeypatch):
    class IndexErrorFake(CustomStoreWxo):
        def __call__(self, method, url, headers, body):
            if url.endswith("/status") and method == "GET" and len(self.written) > 0:
                self.calls.append((method, url))
                docs = [{"id": f"d-{i}", "metadata": {"original_file_name": n}}
                        for i, n in enumerate(self.files)]
                return 200, json.dumps({
                    "built_in_index_status": "error", "ready": False, "documents": docs,
                })
            return super().__call__(method, url, headers, body)

    fake = IndexErrorFake()
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        original_question="Can I get a parking permit?",
        category="city",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "INDEX_ERROR"


def test_log_unanswered_question_total_caps_reached(monkeypatch):
    # Pre-fill store with MAX_EVENTS_TOTAL (300) events
    files = [
        codec.encode_hc(f"HC-{100000 + i}", "en", WHEN + timedelta(seconds=i))
        for i in range(codec.MAX_EVENTS_TOTAL)
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        original_question="Can I get a parking permit?",
        category="city",
    )
    assert data["status"] == "error"
    assert data["logged"] is False
    assert data["error_code"] == "CAP_REACHED"


def test_log_unanswered_question_per_key_cap_reached(monkeypatch):
    # Fill one live gap with MAX_EVENTS_PER_KEY (25) events
    key = "a1b2c3"
    files = [
        codec.encode_gap("city", "en", "resident parking", key, WHEN + timedelta(seconds=i))
        for i in range(codec.MAX_EVENTS_PER_KEY)
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_log(
        language="en",
        original_question="resident parking permit details",
        category="city",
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
        original_question="Can I get a parking permit?",
        category="city",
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
    baseline_ids = [g["gap_id"] for g in unanswered.list_gaps("city")]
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
        codec.encode_gap("city", "en", "lake fishing permit", key, WHEN),
        codec.encode_gap("city", "en", "lake fishing permit", key, t1),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_list()
    assert data["status"] == "found"
    assert data["total"] == 6  # 5 baseline + 1 live gap

    # Check baseline rows remain untouched (no asked_as key)
    u002 = next(g for g in data["gaps"] if g["gap_id"] == "U-002")
    assert u002["times_asked"] == 4
    assert u002["category"] == "city"
    assert "question" in u002 and "asked_as" not in u002

    # Check live gap row
    live = next(g for g in data["gaps"] if g["gap_id"] == "L-F1F2F3")
    assert live["times_asked"] == 2
    assert live["category"] == "city"
    assert live["language"] == "en"
    assert live["question"] == "lake fishing permit"
    assert live["asked_as"] == ["lake fishing permit"]


def test_list_unanswered_questions_category_filter(monkeypatch):
    key = "f1f2f3"
    files = [
        codec.encode_gap("not_city", "en", "football league", key, WHEN),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    # Default: city only, the not_city gap is not shown
    data_city = _call_list()
    assert all(g["category"] == "city" for g in data_city["gaps"])
    assert "L-F1F2F3" not in [g["gap_id"] for g in data_city["gaps"]]
    assert "U-006" not in [g["gap_id"] for g in data_city["gaps"]]

    # not_city: the live gap and the baseline examples
    data_other = _call_list(category="not_city")
    ids = [g["gap_id"] for g in data_other["gaps"]]
    assert all(g["category"] == "not_city" for g in data_other["gaps"])
    assert {"L-F1F2F3", "U-006", "U-007"} <= set(ids)

    # Unknown category
    data_unknown = _call_list(category="INVALID")
    assert data_unknown["status"] == "error"
    assert data_unknown["error_code"] == "UNKNOWN_CATEGORY"

def test_list_unanswered_questions_sort_and_limit_10(monkeypatch):
    # Create 8 live gaps each asked 10 times to push baseline items down
    files = []
    for i in range(8):
        key = f"a0b0c{i}"
        for s in range(10):
            ts = WHEN + timedelta(seconds=s)
            tokens = f"sana{chr(97+i)} roskis"
            files.append(codec.encode_gap("city", "fi", tokens, key, ts))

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
        codec.encode_gap("city", "en", "parking permit", live_key, WHEN),
        codec.encode_res("U-002", "QA-005", 1),
        codec.encode_res("L-A1B2C3", "QA-006", 1),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    data = _call_list()
    gap_ids = [g["gap_id"] for g in data["gaps"]]
    assert "U-002" not in gap_ids
    assert "L-A1B2C3" not in gap_ids
    assert "U-001" in gap_ids


def test_list_unanswered_questions_all_category_sections(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_list(category="all")
    assert data["status"] == "found"
    assert data["category_filter"] == "all"
    assert "city_gaps" in data
    assert "not_city_gaps" in data
    assert "gaps" in data
    assert data["total"] == len(data["gaps"])
    assert len(data["gaps"]) == len(data["city_gaps"]) + len(data["not_city_gaps"])
    assert all(g["category"] == "city" for g in data["city_gaps"])
    assert all(g["category"] == "not_city" for g in data["not_city_gaps"])


# ---------------------------------------------------------------------------
# Management tool: cqa_manage_unanswered_question
# ---------------------------------------------------------------------------
def test_manage_dismiss_baseline_gap(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_manage(gap_id="U-001", action="dismiss")
    assert data["status"] == "ok"
    assert data["done"] is True
    assert data["gap_id"] == "U-001"
    assert data["action"] == "dismiss"
    assert data["already_done"] is False

    # Check that U-001 is now hidden from the list
    list_data = _call_list()
    assert "U-001" not in [g["gap_id"] for g in list_data["gaps"]]


def test_manage_dismiss_idempotent(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    first = _call_manage(gap_id="U-001", action="dismiss")
    assert first["done"] is True and first["already_done"] is False

    second = _call_manage(gap_id="U-001", action="dismiss")
    assert second["done"] is True and second["already_done"] is True


def test_manage_promote_baseline_gap(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    # U-006 is baseline not_city
    data = _call_manage(gap_id="U-006", action="promote")
    assert data["status"] == "ok"
    assert data["done"] is True
    assert data["gap_id"] == "U-006"
    assert data["action"] == "promote"
    assert data["already_done"] is False

    # Now U-006 appears in city list and not in not_city list
    city_list = _call_list(category="city")
    city_ids = [g["gap_id"] for g in city_list["gaps"]]
    assert "U-006" in city_ids
    u006 = next(g for g in city_list["gaps"] if g["gap_id"] == "U-006")
    assert u006["category"] == "city"

    not_city_list = _call_list(category="not_city")
    assert "U-006" not in [g["gap_id"] for g in not_city_list["gaps"]]


def test_manage_promote_idempotent(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    first = _call_manage(gap_id="U-006", action="promote")
    assert first["done"] is True and first["already_done"] is False

    second = _call_manage(gap_id="U-006", action="promote")
    assert second["done"] is True and second["already_done"] is True


def test_manage_promote_already_city(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    # U-001 is already city
    data = _call_manage(gap_id="U-001", action="promote")
    assert data["status"] == "error"
    assert data["done"] is False
    assert data["error_code"] == "ALREADY_CITY"


def test_manage_dismiss_and_promote_live_gap(monkeypatch):
    key = "c1c2c3"
    files = [
        codec.encode_gap("not_city", "en", "private taxi booking", key, WHEN),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    gap_id = "L-C1C2C3"

    # Promote live gap
    pro = _call_manage(gap_id=gap_id, action="promote")
    assert pro["status"] == "ok" and pro["done"] is True

    city_list = _call_list(category="city")
    assert gap_id in [g["gap_id"] for g in city_list["gaps"]]

    # Dismiss live gap
    dis = _call_manage(gap_id=gap_id, action="dismiss")
    assert dis["status"] == "ok" and dis["done"] is True

    city_list_after = _call_list(category="city")
    assert gap_id not in [g["gap_id"] for g in city_list_after["gaps"]]


def test_manage_unknown_gap(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_manage(gap_id="U-999", action="dismiss")
    assert data["status"] == "error"
    assert data["done"] is False
    assert data["error_code"] == "GAP_NOT_FOUND"


def test_manage_invalid_action(monkeypatch):
    fake = CustomStoreWxo()
    _mock_store_env(monkeypatch, fake)

    data = _call_manage(gap_id="U-001", action="delete")
    assert data["status"] == "error"
    assert data["done"] is False
    assert data["error_code"] == "INVALID_ACTION"


def test_manage_missing_connection(monkeypatch):
    def _raise_missing(app_id):
        raise RuntimeError("no conn")

    monkeypatch.setattr(cqa.connections, "key_value", _raise_missing)

    data = _call_manage(gap_id="U-001", action="dismiss")
    assert data["status"] == "error"
    assert data["done"] is False
    assert data["error_code"] == "STORE_UNAVAILABLE"


def test_manage_store_down(monkeypatch):
    fake = CustomStoreWxo(put_status=500)
    _mock_store_env(monkeypatch, fake)

    data = _call_manage(gap_id="U-001", action="dismiss")
    assert data["status"] == "error"
    assert data["done"] is False
    assert data["error_code"] == "WRITE_FAILED"


def test_manage_on_resolved_or_dismissed_gap(monkeypatch):
    files = [
        codec.encode_res("U-002", "QA-013", 1),
        codec.encode_dis("U-006", WHEN),
    ]
    fake = CustomStoreWxo(files=files)
    _mock_store_env(monkeypatch, fake)

    # Dismiss on resolved gap returns error
    res = _call_manage(gap_id="U-002", action="dismiss")
    assert res["status"] == "error"
    assert res["done"] is False
    assert res["error_code"] == "ALREADY_RESOLVED"

    # Promote on dismissed gap returns error
    dis = _call_manage(gap_id="U-006", action="promote")
    assert dis["status"] == "error"
    assert dis["done"] is False
    assert dis["error_code"] == "ALREADY_DISMISSED"

    # Dismiss on already dismissed gap returns already_done=True
    dis2 = _call_manage(gap_id="U-006", action="dismiss")
    assert dis2["status"] == "ok"
    assert dis2["done"] is True
    assert dis2["already_done"] is True
