"""Tests for the cqa_store file-name codec and store client (Citizen QA shared store).

Run with:  pytest tests/test_citizen_qa_store.py -v

Offline only: the WXO REST API is replaced by the FakeWxo pattern of test_citizen_qa_tools.py.
These tests show the codec and client logic is right, not that the real instance accepts the
file names (that is the live check in plans/citizen-qa-shared-store-plan.md, Sub-task 1).
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from tools.citizen_qa import kbclient as pkg_kbclient  # noqa: E402
from tools.citizen_qa import storeclient as sc  # noqa: E402
from tools.citizen_qa import storecodec as codec  # noqa: E402
from tools.citizen_qa.data import unanswered  # noqa: E402

from test_citizen_qa_tools import FakeWxo  # noqa: E402, I001

WHEN = datetime(2026, 12, 3, 6, 56, 58, tzinfo=UTC)


class StoreWxo(FakeWxo):
    """FakeWxo whose knowledge-base list holds cqa_store (and optionally cqa_city_faq)."""

    def __call__(self, method, url, headers, body):
        if url.endswith("/knowledge-bases") and method == "GET":
            self.calls.append((method, url))
            kbs = [{"id": f"kb-{i}", "name": "cqa_store"} for i in range(self.kb_count)]
            return 200, json.dumps(kbs)
        return super().__call__(method, url, headers, body)


def open_store(fake: StoreWxo, sleeps: list | None = None) -> sc.Store:
    record = (lambda s: None) if sleeps is None else sleeps.append
    return sc.Store.open("key-secret", "https://x/instances/1", http=fake, sleep=record)


def log(fake, restatement, category="city", language="en", when=WHEN):
    return sc.record_gap(open_store(fake), category, language, restatement, when=when)


# ---------------------------------------------------------------------------
# Repo conventions
# ---------------------------------------------------------------------------
def test_kbclient_copies_of_the_two_tool_packages_are_identical():
    a = (_REPO_ROOT / "tools" / "citizen_qa" / "kbclient.py").read_bytes()
    b = (_REPO_ROOT / "tools" / "citizen_qa_writer" / "kbclient.py").read_bytes()
    assert a == b
    assert pkg_kbclient.KbClient.__name__ == "KbClient"


def test_kb_definition_matches_store_name_and_lists_an_existing_placeholder():
    folder = _REPO_ROOT / "knowledge" / "citizen-qa-store"
    text = (folder / "cqa_store.yaml").read_text(encoding="utf-8")
    assert f"name: {sc.STORE_KB_NAME}\n" in text
    assert "  - STORE_README.txt\n" in text
    assert (folder / "STORE_README.txt").is_file()
    assert codec.decode_name("STORE_README.txt") is None


# ---------------------------------------------------------------------------
# Store name override
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("connection, expected", [
    (None, "cqa_store"), ({}, "cqa_store"), ({"store_kb": ""}, "cqa_store"),
    ({"store_kb": "cqa_store_eval"}, "cqa_store_eval"),
    ({"store_kb": "bad name!"}, "cqa_store"), ({"store_kb": "x" * 65}, "cqa_store"),
])
def test_store_kb_name_with_optional_override(connection, expected):
    assert sc.store_kb_name(connection) == expected


# ---------------------------------------------------------------------------
# Sanitizing
# ---------------------------------------------------------------------------
def test_sanitize_drops_tokens_with_digits_or_at_and_short_words():
    tokens = codec.sanitize_tokens(
        "Can I get a fishing permit? call 040-1234567 or mail kari@example.fi, id U-002 now")
    # "a" and "I" are too short; the phone number, the e-mail address and "U-002" are dropped
    # whole; the list is then cut at 8 words ("now" would be the 9th).
    assert tokens == ["can", "get", "fishing", "permit", "call", "or", "mail", "id"]
    assert "kari" not in tokens and "example" not in tokens and "u" not in tokens


def test_sanitize_caps_word_count_word_length_and_total_length():
    many = codec.sanitize_tokens(" ".join(f"w{chr(97 + i)}" for i in range(20)))
    assert len(many) == codec.MAX_TOKENS
    assert codec.sanitize_tokens("x" * 80 + " yy")[0] == "x" * codec.MAX_TOKEN_CHARS
    wide = codec.sanitize_tokens(" ".join(chr(97 + i) * 20 for i in range(8)))
    assert len("-".join(wide)) <= codec.MAX_SLUG_CHARS and len(wide) == 2


def test_sanitize_removes_duplicates_and_punctuation():
    assert codec.sanitize_tokens("Fishing, fishing! permit?? Permit") == ["fishing", "permit"]
    assert codec.sanitize_tokens("") == [] and codec.sanitize_tokens("12 34 a@b.c") == []


def test_ascii_fold_switch_and_default():
    # live check 2026-12-03: non-ASCII names are accepted and listed as sent, so default is off
    assert codec.ASCII_FOLD_DEFAULT is False
    assert codec.sanitize_tokens("Milloin auraus alkaa lumisateen jälkeen?") == [
        "milloin", "auraus", "alkaa", "lumisateen", "jälkeen"]
    assert codec.sanitize_tokens("Milloin auraus alkaa lumisateen jälkeen?", ascii_fold=True) == [
        "milloin", "auraus", "alkaa", "lumisateen", "jalkeen"]
    assert codec.sanitize_tokens("jälkeen", ascii_fold=False) == ["jälkeen"]
    assert codec.sanitize_tokens("jälkeen") == ["jälkeen"]
    assert codec.sanitize_tokens("Как получить", ascii_fold=True) == ["kak", "poluchit"]
    assert codec.sanitize_tokens("Как получить", ascii_fold=False) == ["как", "получить"]
    assert codec.fold_text("Åke Öberg ß", True) == "Ake Oberg ss"


def test_default_can_be_changed_for_the_whole_module(monkeypatch):
    monkeypatch.setattr(codec, "ASCII_FOLD_DEFAULT", True)
    assert codec.sanitize_tokens("jälkeen") == ["jalkeen"]
    assert codec.fold_text("Päivi") == "Paivi"


@pytest.mark.parametrize("text, code", [
    ("fi", "fi"), ("Finnish", "fi"), ("English", "en"), ("sv-SE", "sv"), ("ru", "ru"),
    ("", "und"), ("français!", "und"), ("x" * 40, "und")])
def test_language_normalisation(text, code):
    assert codec.normalize_language(text) == code


# ---------------------------------------------------------------------------
# Encode / decode round trips
# ---------------------------------------------------------------------------
def test_gap_round_trip_and_name_shape():
    name = codec.encode_gap("city", "en", ["fishing", "permit", "lake"], "a1b2c3", WHEN)
    assert name == "GAP_CITY_en_20261203065658_a1b2c3_fishing-permit-lake.txt"
    rec = codec.decode_name(name)
    assert rec == {"type": "GAP", "category": "city", "language": "en", "stamp": "20261203065658",
                   "date": "2026-12-03", "key": "a1b2c3", "gap_id": "L-A1B2C3",
                   "tokens": ["fishing", "permit", "lake"]}


def test_category_is_in_the_gap_name_and_round_trips():
    city = codec.encode_gap("city", "en", ["lake"], "a1b2c3", WHEN)
    other = codec.encode_gap("not_city", "en", ["football"], "b1b2c3", WHEN)
    assert city.startswith("GAP_CITY_") and other.startswith("GAP_NOTCITY_")
    assert codec.decode_name(city)["category"] == "city"
    assert codec.decode_name(other)["category"] == "not_city"
    assert codec.encode_gap("NOT-CITY", "en", ["x1"], "a1b2c3", WHEN).startswith("GAP_NOTCITY_")


@pytest.mark.parametrize("old_name", [
    "GAP_PARK_fi_20261120101010_a1b2c3_asuntovaunu-yli-yon.txt",
    "GAP_LEISURE_en_20261120101010_a1b2c3_fishing-permit.txt",
    "GAP_NOPE_en_20261120101010_a1b2c3_fishing-permit.txt"])
def test_old_topic_gap_names_decode_as_city(old_name):
    rec = codec.decode_name(old_name)
    assert rec["category"] == "city" and rec["gap_id"] == "L-A1B2C3" and "topic" not in rec


def test_old_topic_gap_is_listed_as_a_city_gap_and_is_not_a_not_city_gap():
    decoded = codec.decode_all(["GAP_PARK_fi_20261120101010_a1b2c3_asuntovaunu-yli-yon.txt"])
    live = [r for r in codec.merge_gaps(decoded, "city", limit=50) if r["gap_id"].startswith("L-")]
    assert [(r["gap_id"], r["category"]) for r in live] == [("L-A1B2C3", "city")]
    assert not [r for r in codec.merge_gaps(decoded, "not_city", limit=50)
                if r["gap_id"].startswith("L-")]


def test_non_ascii_gap_round_trip_when_folding_is_off():
    tokens = codec.sanitize_tokens("jälkeen Как", ascii_fold=False)
    name = codec.encode_gap("city", "fi", tokens, "00ff00", WHEN)
    assert codec.decode_name(name)["tokens"] == ["jälkeen", "как"]


def test_res_round_trip_for_live_and_baseline_ids():
    for gap in ("U-002", "L-A1B2C3"):
        name = codec.encode_res(gap, "QA-005", 1)
        assert name == f"RES_{gap}_QA-005_v1.txt"
        assert codec.decode_name(name) == {"type": "RES", "gap_id": gap,
                                           "entry_id": "QA-005", "version": 1}


def test_res_with_an_old_entry_id_already_in_the_store_still_decodes_but_is_not_written():
    old = "RES_U-002_QA-LEISURE-005_v1.txt"
    assert codec.decode_name(old)["entry_id"] == "QA-LEISURE-005"
    assert codec.resolved_ids(codec.decode_all([old])) == {"U-002"}
    with pytest.raises(ValueError):
        codec.encode_res("U-002", "QA-LEISURE-005", 1)


def test_hc_always_writes_none_and_old_topic_names_still_decode():
    name = codec.encode_hc("HC-123456", "Finnish", WHEN)
    assert name == "HC_123456_fi_NONE_20261203.txt"
    expected = {"type": "HC", "case_id": "HC-123456", "language": "fi", "date": "2026-12-03"}
    assert codec.decode_name(name) == expected
    assert codec.decode_name("HC_123456_fi_PARK_20261203.txt") == expected
    assert codec.decode_name(codec.encode_hc("HC-123456", "xx!", WHEN))["language"] == "und"


def test_dis_and_pro_round_trip():
    for kind, encode in (("DIS", codec.encode_dis), ("PRO", codec.encode_pro)):
        for gap in ("U-006", "L-A1B2C3"):
            name = encode(gap, WHEN)
            assert name == f"{kind}_{gap}_20261203065658.txt"
            assert codec.decode_name(name) == {"type": kind, "gap_id": gap,
                                               "stamp": "20261203065658", "date": "2026-12-03"}


@pytest.mark.parametrize("call", [
    lambda: codec.encode_gap("NOPE", "en", ["a"], "a1b2c3", WHEN),
    lambda: codec.encode_gap("PARK", "en", ["aa"], "a1b2c3", WHEN),  # a topic is not a category
    lambda: codec.encode_gap("city", "en", ["aa"], "XYZ", WHEN),
    lambda: codec.encode_gap("city", "en", [], "a1b2c3", WHEN),
    lambda: codec.encode_res("X-1", "QA-001", 1),
    lambda: codec.encode_res("U-001", "qa-001", 1),
    lambda: codec.encode_res("U-001", "QA-PARK-001", 1),
    lambda: codec.encode_res("U-001", "QA-001", 0),
    lambda: codec.encode_hc("HC-12", "en", WHEN),
    lambda: codec.encode_dis("X-1", WHEN),
    lambda: codec.encode_pro("U-02", WHEN),
])
def test_encoders_reject_invalid_input(call):
    with pytest.raises(ValueError):
        call()


@pytest.mark.parametrize("name", [
    "", "seed.txt", "QA-001_v1.txt", "QA-PARK-001_v1.txt", "STORE_README.txt",
    "GAP_CITY_en_20261303065658_a1b2c3_word.txt",      # month 13
    "GAP_CITY_en_20261203065658_a1b2c3.txt",           # no slug
    "GAP_CITY_en_20261203065658_a1b2c3_word2.txt",     # digit in slug
    "RES_U-02_QA-001_v1.txt", "HC_123_en_NONE_20261203.txt",
    "HC_123456_en_NONE_20261340.txt", "GAP_CITY_en_x.txt.bak",
    "DIS_U-02_20261203065658.txt", "DIS_X-001_20261203065658.txt",
    "DIS_U-001_20261303065658.txt", "PRO_L-12345_20261203065658.txt",
    "PRO_U-001_2026120306.txt", "DIS_U-001_20261203065658.txt.bak",
    "OFF_O-201_PARK_Aino-Virtanen.txt", "OFF_O-201_NOPE_Aa-Bb.txt"])  # OFF_ records are gone
def test_decode_ignores_names_that_are_not_records(name):
    assert codec.decode_name(name) is None


def test_gap_name_stays_within_the_byte_limit_by_dropping_trailing_words():
    tokens = ["abcdefghijklmnopqrst"] * 1 + [f"w{chr(97 + i)}" * 10 for i in range(8)]
    name = codec.encode_gap("not_city", "ru", tokens, "ffffff", WHEN)
    assert len(name.encode("utf-8")) <= codec.MAX_NAME_BYTES
    assert codec.decode_name(name)["tokens"][0] == "abcdefghijklmnopqrst"
    # worst case with folding off: Cyrillic is two bytes per letter, the limit still holds
    cyr = ["ж" * 20] * 4
    assert len(codec.encode_gap("not_city", "ru", cyr, "ffffff", WHEN).encode("utf-8")) \
        <= codec.MAX_NAME_BYTES


def test_decode_all_is_sorted_and_ignores_other_files_including_old_off_records():
    names = [codec.encode_res("U-002", "QA-005", 1), "STORE_README.txt",
             codec.encode_hc("HC-123456", "en", WHEN),
             codec.encode_dis("U-001", WHEN), codec.encode_pro("U-006", WHEN),
             "OFF_O-201_PARK_Aino-Virtanen.txt",
             codec.encode_gap("city", "fi", ["auraus"], "aaaaaa", WHEN), "QA-001_v1.txt"]
    decoded = codec.decode_all(names)
    assert [len(decoded[k]) for k in ("gaps", "res", "hc", "dis", "pro")] == [1, 1, 1, 1, 1]
    assert set(decoded) == {"gaps", "res", "hc", "dis", "pro"}
    assert codec.decode_all(None) == {"gaps": [], "res": [], "hc": [], "dis": [], "pro": []}


def test_document_body_carries_no_question_text():
    assert "cqa_store GAP record" in codec.body_text("GAP")


# ---------------------------------------------------------------------------
# Grouping, counting, open vs resolved
# ---------------------------------------------------------------------------
def test_repeat_with_enough_word_overlap_joins_the_same_key():
    fake = StoreWxo()
    first = log(fake, "Can I get a fishing permit for the lake?")
    second = log(fake, "Is a fishing permit for the lake available?",
                 when=WHEN + timedelta(seconds=5))
    assert first["logged"] and first["new_gap"] and first["times_asked"] == 1
    assert second["logged"] and not second["new_gap"] and second["times_asked"] == 2
    assert second["gap_id"] == first["gap_id"] and first["gap_id"].startswith("L-")
    assert len(fake.written) == 2


def test_different_question_category_or_language_opens_a_new_key():
    fake = StoreWxo()
    a = log(fake, "Can I get a fishing permit for the lake?")
    b = log(fake, "When does the library open on Sundays?")
    c = log(fake, "Can I get a fishing permit for the lake?", category="not_city")
    d = log(fake, "Can I get a fishing permit for the lake?", language="sv")
    ids = {r["gap_id"] for r in (a, b, c, d)}
    assert len(ids) == 4 and all(r["new_gap"] for r in (a, b, c, d))


def test_grouping_happens_only_within_the_same_category_and_language():
    fake = StoreWxo()
    first = log(fake, "Which football team will win the league", category="not_city",
                when=WHEN)
    same = log(fake, "Which football team will win the league this year", category="not_city",
               when=WHEN + timedelta(seconds=3))
    other_category = log(fake, "Which football team will win the league", category="city",
                         when=WHEN + timedelta(seconds=6))
    other_language = log(fake, "Which football team will win the league", category="not_city",
                         language="sv", when=WHEN + timedelta(seconds=9))
    assert not same["new_gap"] and same["gap_id"] == first["gap_id"] and same["times_asked"] == 2
    assert other_category["new_gap"] and other_category["gap_id"] != first["gap_id"]
    assert other_language["new_gap"] and other_language["gap_id"] != first["gap_id"]
    names = list(fake.written)
    assert sum(n.startswith("GAP_NOTCITY_") for n in names) == 3
    assert sum(n.startswith("GAP_CITY_") for n in names) == 1


def test_invalid_category_is_reported_and_an_empty_one_means_city():
    fake = StoreWxo()
    bad = log(fake, "anything useful", category="PARK")
    assert bad["logged"] is False and bad["error_code"] == "UNKNOWN_CATEGORY"
    assert fake.written == {}
    default = log(fake, "anything useful", category="")
    assert default["logged"] and next(iter(fake.written)).startswith("GAP_CITY_")


def test_count_is_the_number_of_gap_files_with_the_key():
    fake = StoreWxo()
    for i in range(4):
        out = log(fake, "Can I get a fishing permit for the lake?",
                  when=WHEN + timedelta(seconds=i))
    assert out["times_asked"] == 4
    rows = codec.open_gap_rows(open_store(fake).load())
    assert [(r["gap_id"], r["times_asked"], r["last_asked"]) for r in rows] == [
        (out["gap_id"], 4, "2026-12-03")]


def test_same_second_same_text_still_gets_a_new_file_name():
    fake = StoreWxo()
    log(fake, "Can I get a fishing permit?")
    again = log(fake, "Can I get a fishing permit?")
    assert again["logged"] and again["times_asked"] == 2 and len(fake.written) == 2


def test_resolved_live_gap_is_closed_and_a_repeat_starts_a_new_gap():
    fake = StoreWxo()
    first = log(fake, "Can I get a fishing permit for the lake?")
    res = sc.record_resolved(open_store(fake), first["gap_id"], "QA-005", 1)
    assert res["resolved"] and not res["already_recorded"]
    assert codec.open_gap_rows(open_store(fake).load()) == []
    again = log(fake, "Can I get a fishing permit for the lake?", when=WHEN + timedelta(seconds=9))
    assert again["new_gap"] and again["times_asked"] == 1 and again["gap_id"] != first["gap_id"]


def test_resolving_twice_is_idempotent():
    fake = StoreWxo()
    store = open_store(fake)
    assert sc.record_resolved(store, "U-002", "QA-005", 1)["resolved"]
    again = sc.record_resolved(store, "U-002", "QA-005", 1)
    assert again["resolved"] and again["already_recorded"]
    assert len(fake.written) == 1


def test_baseline_gap_id_resolved_hides_the_baseline_row():
    fake = StoreWxo(files=[codec.encode_res("U-002", "QA-005", 1)])
    rows, ok = sc.merged_gaps(open_store(fake))
    assert ok and "U-002" not in [r["gap_id"] for r in rows]
    assert [r["gap_id"] for r in rows] == ["U-001", "U-004", "U-003", "U-005"]


def test_non_ascii_restatement_is_stored_and_counted_with_the_default():
    fake = StoreWxo()
    first = log(fake, "Milloin auraus aloitetaan lumisateen jälkeen?", "city", "fi")
    again = log(fake, "Milloin auraus alkaa lumisateen jälkeen?", "city", "fi",
                when=WHEN + timedelta(seconds=3))
    assert again["gap_id"] == first["gap_id"] and again["times_asked"] == 2
    assert any("jälkeen" in name for name in fake.written)
    assert codec.open_gap_rows(open_store(fake).load())[0]["question"].endswith("jälkeen")


def test_record_functions_report_invalid_input_without_writing():
    fake = StoreWxo()
    store = open_store(fake)
    assert log(fake, "anything", category="NOPE")["error_code"] == "UNKNOWN_CATEGORY"
    assert log(fake, "0401234567 kari@example.fi 12:30")["error_code"] == "NO_WORDS"
    assert sc.record_resolved(store, "bad", "QA-001", 1)["error_code"] == "INVALID"
    assert sc.record_handoff(store, "HC-1", "en")["error_code"] == "INVALID"
    assert fake.written == {}


# ---------------------------------------------------------------------------
# Writes wait for the index (live check: a write during a rebuild gets HTTP 500)
# ---------------------------------------------------------------------------
def test_second_write_waits_until_the_index_is_ready_again():
    fake = StoreWxo(ready_after=3)  # three 'rebuilding' polls after every write
    sleeps: list = []
    store = open_store(fake, sleeps)
    assert sc.record_gap(store, "city", "fi", "auraus lumisateen", when=WHEN)["logged"]
    assert sleeps == []  # the first write found the index ready
    assert sc.record_gap(store, "not_city", "fi", "roskat", when=WHEN)["logged"]
    # the file listing before the write used one of the three 'rebuilding' polls
    assert len(sleeps) == 2 and set(sleeps) == {2}
    puts = [i for i, (m, _) in enumerate(fake.calls) if m == "PUT"]
    assert fake.calls[puts[1] - 1][1].endswith("/status")  # status poll right before the write


def test_a_failed_write_is_retried_once_after_waiting():
    class FlakyOnce(StoreWxo):
        def __init__(self):
            super().__init__()
            self.puts = 0

        def __call__(self, method, url, headers, body):
            if method == "PUT":
                self.puts += 1
                if self.puts == 1:
                    self.calls.append((method, url))
                    return 500, "busy"
            return super().__call__(method, url, headers, body)

    fake = FlakyOnce()
    out = log(fake, "Can I get a fishing permit?")
    assert out["logged"] and fake.puts == 2 and len(fake.written) == 1


def test_a_write_that_fails_twice_is_reported_and_other_errors_are_not_retried():
    class Always500(StoreWxo):
        puts = 0

        def __call__(self, method, url, headers, body):
            if method == "PUT":
                self.puts += 1
            return super().__call__(method, url, headers, body)

    fake = Always500(put_status=500)
    out = log(fake, "Can I get a fishing permit?")
    assert out["logged"] is False and out["error_code"] == "WRITE_FAILED" and fake.puts == 2


def test_an_existing_file_name_is_never_sent_again():
    name = codec.encode_res("U-002", "QA-005", 1)
    fake = StoreWxo(files=[name])
    out = sc.record_resolved(open_store(fake), "U-002", "QA-005", 1)
    assert out["already_recorded"] and "PUT" not in [m for m, _ in fake.calls]


# ---------------------------------------------------------------------------
# Caps
# ---------------------------------------------------------------------------
def test_cap_on_events_per_key(monkeypatch):
    monkeypatch.setattr(codec, "MAX_EVENTS_PER_KEY", 3)
    fake = StoreWxo()
    outs = [log(fake, "Can I get a fishing permit?", when=WHEN + timedelta(seconds=i))
            for i in range(5)]
    assert [o["logged"] for o in outs] == [True, True, True, False, False]
    assert outs[3]["error_code"] == "CAP_REACHED" and len(fake.written) == 3


def test_cap_on_total_events(monkeypatch):
    monkeypatch.setattr(codec, "MAX_EVENTS_TOTAL", 2)
    fake = StoreWxo()
    assert log(fake, "fishing permit lake")["logged"]
    assert log(fake, "library opening hours")["logged"]
    out = log(fake, "sauna building permit")
    assert out["logged"] is False and out["error_code"] == "CAP_REACHED"
    assert len(fake.written) == 2


def test_total_cap_counts_gap_res_hc_dis_and_pro_but_not_old_off_files_or_other_files():
    decoded = codec.decode_all([
        codec.encode_gap("city", "fi", ["auraus"], "aaaaaa", WHEN),
        codec.encode_res("U-001", "QA-006", 1), codec.encode_hc("HC-123456", "en", WHEN),
        codec.encode_dis("U-002", WHEN), codec.encode_pro("U-006", WHEN),
        "OFF_O-201_PARK_Aa-Bb.txt", "STORE_README.txt"])
    assert codec.total_events(decoded) == 5


# ---------------------------------------------------------------------------
# Handoff cases
# ---------------------------------------------------------------------------
def test_handoff_is_recorded_once_per_case_id():
    fake = StoreWxo()
    store = open_store(fake)
    first = sc.record_handoff(store, "HC-123456", "Finnish", when=WHEN)
    again = sc.record_handoff(store, "HC-123456", "Finnish", when=WHEN + timedelta(days=1))
    assert first == {"recorded": True, "case_id": "HC-123456", "already_recorded": False,
                     "file_name": "HC_123456_fi_NONE_20261203.txt"}
    assert again["recorded"] and again["already_recorded"] and len(fake.written) == 1
    assert [c["case_id"] for c in codec.handoff_cases(store.load())] == ["HC-123456"]


# ---------------------------------------------------------------------------
# Merge with the baseline
# ---------------------------------------------------------------------------
def test_merge_without_store_events_equals_the_baseline_exactly():
    rows = codec.merge_gaps(codec.decode_all([]))
    assert rows == unanswered.list_gaps("city")
    assert all(r["category"] == "city" for r in rows)
    assert codec.merge_gaps(codec.decode_all([]), "not_city") == unanswered.list_gaps("not_city")
    assert codec.merge_gaps(codec.decode_all([]), "all") == unanswered.list_gaps("all")


def test_merge_keeps_baseline_counts_when_the_same_question_is_logged_live():
    before = {g["gap_id"]: dict(g) for g in unanswered.UNANSWERED}
    fake = StoreWxo()
    for i in range(3):
        log(fake, "Can I get a fishing permit for the lake in town?",
            when=WHEN + timedelta(seconds=i))
    rows, ok = sc.merged_gaps(open_store(fake))
    by_id = {r["gap_id"]: r for r in rows}
    assert ok and by_id["U-002"]["times_asked"] == 4 == before["U-002"]["times_asked"]
    live = [r for r in rows if r["gap_id"].startswith("L-")]
    assert len(live) == 1 and live[0]["times_asked"] == 3 and live[0]["category"] == "city"
    assert set(live[0]) == set(before["U-002"])
    assert {g["gap_id"]: g for g in unanswered.UNANSWERED} == before  # baseline data untouched


def test_merge_sort_rule_limit_and_category_filter():
    names = []
    for i in range(12):
        names.append(codec.encode_gap("city", "fi", [f"asia{chr(97 + i)}", "kysymys"],
                                      f"{i:06x}", WHEN + timedelta(seconds=i)))
    decoded = codec.decode_all(names)
    rows = codec.merge_gaps(decoded)
    assert len(rows) == 10
    counts = [(-r["times_asked"], r["gap_id"]) for r in rows]
    assert counts == sorted(counts)
    assert rows[0]["gap_id"] == "U-001"  # 9 asked beats every single live event
    city = codec.merge_gaps(decoded, "city", limit=50)
    assert all(r["category"] == "city" for r in city)
    assert len(city) == len(unanswered.list_gaps("city")) + 12
    assert codec.merge_gaps(decoded, "not_city") == unanswered.list_gaps("not_city")
    assert len(codec.merge_gaps(decoded, "all", limit=50)) == len(unanswered.UNANSWERED) + 12
    assert codec.merge_gaps(decoded, "NOT-CITY") == unanswered.list_gaps("not_city")
    with pytest.raises(ValueError):
        codec.merge_gaps(decoded, "PARK")


def test_officials_code_is_gone_from_both_store_modules_and_the_data_package():
    for mod in (codec, sc):
        assert not any("official" in name.lower() or "_off" in name.lower() for name in dir(mod))
    for pkg in ("citizen_qa", "citizen_qa_writer"):
        assert not (_REPO_ROOT / "tools" / pkg / "data" / "officials.py").exists()


def test_old_off_files_in_the_store_do_not_change_gap_listing():
    decoded = codec.decode_all(["OFF_O-101_PARK_Aino-Virtanen.txt"])
    assert codec.merge_gaps(decoded) == unanswered.list_gaps("city")


def test_merged_rows_never_alias_baseline_objects():
    rows = codec.merge_gaps(codec.decode_all([]))
    rows[0]["times_asked"] = 999
    assert unanswered.UNANSWERED[0]["times_asked"] == 9


# ---------------------------------------------------------------------------
# Store down: the merge helpers fall back to the baseline, writes never raise
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("fake", [StoreWxo(kb_count=0), StoreWxo(kb_count=2)])
def test_open_raises_kb_error_when_the_store_kb_is_missing_or_ambiguous(fake):
    with pytest.raises(pkg_kbclient.KbError) as err:
        open_store(fake)
    assert err.value.code == "KB_NOT_FOUND"


def test_open_raises_on_auth_failure():
    with pytest.raises(pkg_kbclient.KbError) as err:
        open_store(StoreWxo(token_status=401))
    assert err.value.code == "AUTH_FAILED" and "key-secret" not in str(err.value)


def test_merge_helpers_fall_back_to_baseline_when_listing_fails():
    class Broken(sc.Store):
        def names(self):
            raise pkg_kbclient.KbError("API_ERROR", "Reading status failed (HTTP 500).")

    store = Broken(None, "kb-0")
    rows, ok = sc.merged_gaps(store)
    assert ok is False and rows == unanswered.list_gaps("city")


def test_merge_helpers_accept_no_store_at_all():
    assert sc.merged_gaps(None) == (unanswered.list_gaps("city"), False)
    assert sc.merged_gaps(None, "not_city", limit=1) == (
        unanswered.list_gaps("not_city")[:1], False)


def test_write_helpers_return_a_result_instead_of_raising_when_the_write_fails():
    fake = StoreWxo(put_status=500)
    store = open_store(fake)
    gap = sc.record_gap(store, "city", "fi", "auraus lumisateen jalkeen", when=WHEN)
    assert gap["logged"] is False and gap["error_code"] == "WRITE_FAILED"
    res = sc.record_resolved(store, "U-001", "QA-006", 1)
    assert res["resolved"] is False and res["error_code"] == "WRITE_FAILED"
    hc = sc.record_handoff(store, "HC-123456", "en", when=WHEN)
    assert hc["recorded"] is False and hc["error_code"] == "WRITE_FAILED"
    act = sc.record_gap_action(store, "U-001", "dismiss", when=WHEN)
    assert act["done"] is False and act["error_code"] == "WRITE_FAILED"
    for out in (gap, res, hc, act):
        assert "key-secret" not in json.dumps(out)


def test_store_only_adds_new_files_and_never_touches_the_city_faq():
    fake = StoreWxo(files=["STORE_README.txt"])
    log(fake, "Can I get a fishing permit?")
    sc.record_resolved(open_store(fake), "U-002", "QA-005", 1)
    methods = [m for m, _ in fake.calls]
    assert set(methods) <= {"GET", "POST", "PUT"} and methods.count("PUT") == 2
    assert all("/documents" in u for m, u in fake.calls if m == "PUT")


# ---------------------------------------------------------------------------
# Maintainer actions: dismiss (DIS) and promote (PRO)
# ---------------------------------------------------------------------------
def _ids(rows):
    return [r["gap_id"] for r in rows]


def test_dismiss_hides_a_live_gap_from_every_list():
    fake = StoreWxo()
    city = log(fake, "Can I get a fishing permit for the lake?")
    other = log(fake, "Which football team will win", category="not_city",
                when=WHEN + timedelta(seconds=5))
    store = open_store(fake)
    for gap in (city, other):
        out = sc.record_gap_action(store, gap["gap_id"], "dismiss", when=WHEN)
        assert out["done"] is True and out["already_done"] is False
        assert out["file_name"] == f"DIS_{gap['gap_id']}_20261203065658.txt"
    for category in ("city", "not_city", "all"):
        rows, ok = sc.merged_gaps(open_store(fake), category, limit=50)
        assert ok and not {city["gap_id"], other["gap_id"]} & set(_ids(rows))


def test_dismiss_hides_a_baseline_gap_whatever_its_category():
    fake = StoreWxo()
    store = open_store(fake)
    assert sc.record_gap_action(store, "U-001", "dismiss", when=WHEN)["done"]
    assert sc.record_gap_action(store, "U-006", "dismiss", when=WHEN)["done"]
    rows, _ = sc.merged_gaps(open_store(fake), "all", limit=50)
    assert "U-001" not in _ids(rows) and "U-006" not in _ids(rows)
    assert {"U-002", "U-007"} <= set(_ids(rows))


def test_promote_moves_a_not_city_gap_to_the_city_list():
    fake = StoreWxo()
    store = open_store(fake)
    before, _ = sc.merged_gaps(store, "city", limit=50)
    assert "U-006" not in _ids(before)
    out = sc.record_gap_action(store, "U-006", "promote", when=WHEN)
    assert out["done"] and out["already_done"] is False
    assert out["file_name"] == "PRO_U-006_20261203065658.txt"
    city, _ = sc.merged_gaps(open_store(fake), "city", limit=50)
    other, _ = sc.merged_gaps(open_store(fake), "not_city", limit=50)
    assert "U-006" in _ids(city) and "U-006" not in _ids(other)
    assert next(r for r in city if r["gap_id"] == "U-006")["category"] == "city"
    assert next(r for r in city if r["gap_id"] == "U-006")["times_asked"] == 3


def test_promote_moves_a_live_not_city_gap_and_a_repeat_then_joins_it_as_city():
    fake = StoreWxo()
    first = log(fake, "Where can I rent a boat on the lake", category="not_city")
    assert sc.record_gap_action(open_store(fake), first["gap_id"], "promote", when=WHEN)["done"]
    city, _ = sc.merged_gaps(open_store(fake), "city", limit=50)
    assert first["gap_id"] in _ids(city)
    assert first["gap_id"] not in _ids(sc.merged_gaps(open_store(fake), "not_city", limit=50)[0])
    again = log(fake, "Where can I rent a boat on the lake", category="city",
                when=WHEN + timedelta(seconds=9))
    assert not again["new_gap"] and again["gap_id"] == first["gap_id"] and again["times_asked"] == 2


def test_dismiss_and_promote_are_idempotent():
    fake = StoreWxo()
    store = open_store(fake)
    for kind, gap in (("promote", "U-006"), ("dismiss", "U-001")):
        first = sc.record_gap_action(store, gap, kind, when=WHEN)
        again = sc.record_gap_action(store, gap, kind, when=WHEN + timedelta(seconds=30))
        assert first["done"] and first["already_done"] is False
        assert again["done"] and again["already_done"] is True and "file_name" not in again
    assert sorted(fake.written) == ["DIS_U-001_20261203065658.txt", "PRO_U-006_20261203065658.txt"]
    # the same file name already in the store is never sent again either
    seeded = StoreWxo(files=["DIS_U-001_20261203065658.txt"])
    done = sc.record_gap_action(open_store(seeded), "U-001", "dismiss", when=WHEN)
    assert done["done"] and done["already_done"] and seeded.written == {}


def test_action_input_is_trimmed_and_case_insensitive():
    fake = StoreWxo()
    out = sc.record_gap_action(open_store(fake), " u-001 ", " Dismiss ", when=WHEN)
    assert out["done"] and out["gap_id"] == "U-001" and out["action"] == "dismiss"


@pytest.mark.parametrize("gap, action, code", [
    ("U-001", "delete", "INVALID_ACTION"), ("U-001", "", "INVALID_ACTION"),
    ("bad", "dismiss", "INVALID_GAP_ID"), ("", "promote", "INVALID_GAP_ID"),
    ("U-999", "dismiss", "GAP_NOT_FOUND"), ("L-ABCDEF", "promote", "GAP_NOT_FOUND"),
    ("U-001", "promote", "ALREADY_CITY"),
])
def test_invalid_actions_write_nothing_and_return_a_clear_error(gap, action, code):
    fake = StoreWxo()
    out = sc.record_gap_action(open_store(fake), gap, action, when=WHEN)
    assert out["done"] is False and out["error_code"] == code and out["message"]
    assert fake.written == {}


def test_actions_on_dismissed_or_resolved_gaps_are_refused():
    fake = StoreWxo(files=[codec.encode_dis("U-006", WHEN), codec.encode_res("U-001", "QA-001", 1)])
    store = open_store(fake)
    assert sc.record_gap_action(store, "U-006", "promote")["error_code"] == "ALREADY_DISMISSED"
    assert sc.record_gap_action(store, "U-001", "dismiss")["error_code"] == "ALREADY_RESOLVED"
    assert sc.record_gap_action(store, "U-006", "dismiss")["already_done"] is True
    assert fake.written == {}


def test_a_dismissed_live_gap_stays_hidden_when_it_is_asked_again():
    fake = StoreWxo()
    first = log(fake, "Which football team will win the league", category="not_city")
    assert sc.record_gap_action(open_store(fake), first["gap_id"], "dismiss", when=WHEN)["done"]
    again = log(fake, "Which football team will win the league", category="not_city",
                when=WHEN + timedelta(seconds=9))
    assert again["gap_id"] == first["gap_id"] and not again["new_gap"]
    rows, _ = sc.merged_gaps(open_store(fake), "all", limit=50)
    assert first["gap_id"] not in _ids(rows)


def test_find_gap_reports_the_state_of_baseline_and_live_gaps():
    decoded = codec.decode_all([codec.encode_pro("U-006", WHEN), codec.encode_dis("U-002", WHEN),
                                codec.encode_res("U-003", "QA-001", 1)])
    assert codec.find_gap(decoded, "U-006") == {
        "gap_id": "U-006", "base_category": "not_city", "category": "city",
        "resolved": False, "dismissed": False, "promoted": True}
    assert codec.find_gap(decoded, "U-002")["dismissed"] is True
    assert codec.find_gap(decoded, "U-003")["resolved"] is True
    assert codec.find_gap(decoded, "U-999") is None and codec.find_gap(decoded, "L-ABCDEF") is None