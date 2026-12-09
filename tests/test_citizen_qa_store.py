"""Tests for the cqa_store file-name codec and store client (Citizen QA shared store).

Run with:  pytest tests/test_citizen_qa_store.py -v

Offline only: the WXO REST API is replaced by the FakeWxo pattern of test_citizen_qa_tools.py.
These tests show the codec and client logic is right, not that the real instance accepts the
file names (that is the live check in plans/citizen-qa-shared-store-plan.md, Sub-task 1).
"""

from __future__ import annotations

import json
import random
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

ENTRY = {
    "entry_id": "QA-019", "version": 1, "replaces": "", "status": "voimassa",
    "effective_date": "2026-12-01", "question": "Saako asuntovaunua pysäköidä kadulle yöksi?",
    "paraphrases": ["Voinko jättää asuntoauton kadunvarteen?", "Можно ли парковать караван?"],
    "answer": "Asuntovaunun saa pysäköidä kadulle enintään 24 tuntia. \"Lisätietoja\" 040-1234567.",
    "source": "Pysäköintiohje 2026, kohta 4",
}


def _entry(**changes) -> dict:
    return {**ENTRY, **changes}


def _random_text(n: int, seed: int) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice("abcdefghijklmnopqrstuvwxyzåäö ") for _ in range(n))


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
# Matching words and folding (for matching and language codes only; stored text is never folded)
# ---------------------------------------------------------------------------
def test_match_words_are_letters_only_lower_case_and_do_not_change_the_stored_text():
    words = codec.match_words(
        "Can I get a fishing permit? call 040-1234567 or mail kari@example.fi"
    )
    # digits and '@' are not words; "I" and "a" are too short; "Fishing" and "fishing" are one word
    assert words == sorted({"can", "get", "fishing", "permit", "call", "or", "mail", "kari",
                            "example", "fi"})
    assert codec.match_words("Fishing, fishing! permit?? Permit") == ["fishing", "permit"]
    assert codec.match_words("") == [] and codec.match_words("12 34 a@b") == []
    assert codec.match_words("Как получить jälkeen") == ["jälkeen", "как", "получить"]
    # nothing is dropped from what is stored
    name = codec.encode_gap("city", "fi", "soita 040-1234567 kari@example.fi", "a1b2c3", WHEN)
    assert codec.decode_name(name)["question"] == "soita 040-1234567 kari@example.fi"


def test_fold_text_is_only_used_for_language_codes_and_keeps_text_without_folding():
    assert codec.fold_text("jälkeen") == "jälkeen"
    assert codec.fold_text("Åke Öberg ß", True) == "Ake Oberg ss"
    assert codec.fold_text("Как", True) == "Kak"
    assert not hasattr(codec, "sanitize_tokens") and not hasattr(codec, "ASCII_FOLD_DEFAULT")


@pytest.mark.parametrize("text, code", [
    ("fi", "fi"), ("Finnish", "fi"), ("English", "en"), ("sv-SE", "sv"), ("ru", "ru"),
    ("", "und"), ("français!", "und"), ("x" * 40, "und")])
def test_language_normalisation(text, code):
    assert codec.normalize_language(text) == code


# ---------------------------------------------------------------------------
# Encode / decode round trips
# ---------------------------------------------------------------------------
def test_gap_round_trip_and_name_shape():
    name = codec.encode_gap("city", "en", "Can I get a fishing permit?", "a1b2c3", WHEN)
    # marker '0' = plain base64url of the UTF-8 text; the payload is the last field
    assert name == "GAP_CITY_en_20261203065658_a1b2c3_0Q2FuIEkgZ2V0IGEgZmlzaGluZyBwZXJtaXQ_.txt"
    assert codec.decode_name(name) == {
        "type": "GAP", "category": "city", "language": "en", "stamp": "20261203065658",
        "date": "2026-12-03", "key": "a1b2c3", "gap_id": "L-A1B2C3",
        "question": "Can I get a fishing permit?"}
    assert name.isascii()


def test_category_is_in_the_gap_name_and_round_trips():
    city = codec.encode_gap("city", "en", "lake", "a1b2c3", WHEN)
    other = codec.encode_gap("not_city", "en", "football", "b1b2c3", WHEN)
    assert city.startswith("GAP_CITY_") and other.startswith("GAP_NOTCITY_")
    assert codec.decode_name(city)["category"] == "city"
    assert codec.decode_name(other)["category"] == "not_city"
    assert codec.encode_gap("NOT-CITY", "en", "x1", "a1b2c3", WHEN).startswith("GAP_NOTCITY_")


RAW_QUESTIONS = {
    "finnish": "Milloin auraus alkaa lumisateen jälkeen? Katu on Mäkitie 5 ä ö å.",
    "swedish": "När börjar snöplogningen? Jag bor på Åkerstigen 12, Västra Örby.",
    "russian": "Как получить читательский билет в библиотеке? Мой номер 040-1234567.",
    "emoji": "Where is the dog park? \U0001f436\U0001f333 \U0001f1eb\U0001f1ee",
    "quotes": 'He said "no" and \'maybe\', also `ticks`, back\\slash, 100% <b>bold</b> & more',
    "digits and at": "Mail kari.virtanen@example.fi or call +358 40 123 4567 about permit 2026/17",
    "underscores": "snake_case_name and a_b_c and ____ -- -- ~~~ ???",
    "newline and tab": "first line\nsecond line\twith tab   and   spaces",
    "one word": "x",
}


@pytest.mark.parametrize("label", sorted(RAW_QUESTIONS))
@pytest.mark.parametrize("category", ["city", "not_city"])
def test_raw_question_round_trips_exactly(label, category):
    text = RAW_QUESTIONS[label]
    name = codec.encode_gap(category, "fi", text, "00ff00", WHEN)
    assert name.isascii() and name.endswith(".txt") and len(name) <= codec.MAX_NAME_BYTES
    rec = codec.decode_name(name)
    assert rec["question"] == text and rec["category"] == category and rec["key"] == "00ff00"


def test_payload_is_compressed_only_when_that_is_shorter():
    short = codec.encode_gap("city", "en", "Where is the park?", "a1b2c3", WHEN)
    repeated = codec.encode_gap("city", "en", "Milloin auraus alkaa? " * 20, "a1b2c3", WHEN)
    assert short.split("_", 5)[5][0] == "0"       # plain: compressing a short text does not pay
    assert repeated.split("_", 5)[5][0] == "1"    # compressed marker
    assert codec.decode_name(repeated)["question"] == "Milloin auraus alkaa? " * 20
    assert len(repeated) < len("GAP_CITY_en_20261203065658_a1b2c3_.txt") + len(
        "Milloin auraus alkaa? " * 20
    )


def test_text_is_not_trimmed_or_normalised_by_the_encoder():
    text = "  keep  the  spaces?  "
    name = codec.encode_gap("city", "en", text, "a1b2c3", WHEN)
    assert codec.decode_name(name)["question"] == text


def test_old_slug_gap_names_are_not_decoded():
    # old format: GAP_<code>_<lang>_<stamp>_<key>_<word-word>.txt; no compatibility on purpose
    old = ["GAP_CITY_en_20261120101010_a1b2c3_fishing-permit-lake.txt",
           "GAP_NOTCITY_fi_20261120101010_a1b2c3_football-league.txt",
           "GAP_PARK_fi_20261120101010_a1b2c3_asuntovaunu-yli-yon.txt",
           "GAP_LEISURE_en_20261120101010_a1b2c3_fishing-permit.txt",
           "GAP_CITY_en_20261120101010_a1b2c3_fishing.txt"]
    for name in old:
        assert codec.decode_name(name) is None
    decoded = codec.decode_all(old)
    assert decoded["gaps"] == []
    rows = codec.merge_gaps(decoded, "all", limit=50)
    assert not [r for r in rows if r["gap_id"].startswith("L-")]
    assert codec.total_events(decoded) == 0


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
    lambda: codec.encode_gap("NOPE", "en", "a", "a1b2c3", WHEN),
    lambda: codec.encode_gap("PARK", "en", "aa", "a1b2c3", WHEN),  # a topic is not a category
    lambda: codec.encode_gap("city", "en", "aa", "XYZ", WHEN),
    lambda: codec.encode_gap("city", "en", "", "a1b2c3", WHEN),
    lambda: codec.encode_gap("city", "en", "   \n", "a1b2c3", WHEN),
    lambda: codec.encode_gap("city", "en", None, "a1b2c3", WHEN),
    lambda: codec.encode_gap("city", "en", "x" * (codec.MAX_QUESTION_CHARS + 1), "a1b2c3", WHEN),
    lambda: codec.fit_question("", "city", "en"),
    lambda: codec.fit_question("  ", "city", "en"),
    lambda: codec.fit_question("text", "PARK", "en"),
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
    "GAP_CITY_en_20261303065658_a1b2c3_0YWJj.txt",     # month 13
    "GAP_CITY_en_20261203065658_a1b2c3.txt",           # no payload
    "GAP_CITY_en_20261203065658_a1b2c3_.txt",          # empty payload
    "GAP_CITY_en_20261203065658_a1b2c3_0.txt",         # marker only: empty text
    "GAP_CITY_en_20261203065658_a1b2c3_word2.txt",     # no marker
    "GAP_CITY_en_20261203065658_a1b2c3_2YWJj.txt",     # unknown marker
    "GAP_CITY_en_20261203065658_a1b2c3_0YW Jj.txt",    # not base64url
    "GAP_CITY_en_20261203065658_a1b2c3_0YWJj.txt.bak",
    "GAP_CITY_en_20261203065658_A1B2C3_0YWJj.txt",     # key must be lower case
    "GAP_PARK_en_20261203065658_a1b2c3_0YWJj.txt",     # a topic is not a category
    "GAP_CITY_en_20261203065658_a1b2c3_0_____.txt",    # invalid UTF-8 after decoding
    "GAP_CITY_en_20261203065658_a1b2c3_1YWJj.txt",     # marker 1 but not zlib data
    "GAP_CITY_en_20261203065658_a1b2c3_0" + "QUFB" * 400 + ".txt",   # decodes to over 500 chars
    "RES_U-02_QA-001_v1.txt", "HC_123_en_NONE_20261203.txt",
    "HC_123456_en_NONE_20261340.txt", "GAP_CITY_en_x.txt.bak",
    "DIS_U-02_20261203065658.txt", "DIS_X-001_20261203065658.txt",
    "DIS_U-001_20261303065658.txt", "PRO_L-12345_20261203065658.txt",
    "PRO_U-001_2026120306.txt", "DIS_U-001_20261203065658.txt.bak",
    "OFF_O-201_PARK_Aino-Virtanen.txt", "OFF_O-201_NOPE_Aa-Bb.txt"])  # OFF_ records are gone
def test_decode_ignores_names_that_are_not_records(name):
    assert codec.decode_name(name) is None


def test_name_cap_constants():
    assert codec.MAX_NAME_BYTES == 1000
    assert codec.MAX_QUESTION_CHARS == 500
    assert codec.ENT_SHARD_CHARS == 800 and codec.ENT_MAX_SHARDS == 12


def _noise(n: int, seed: int = 7) -> str:
    """Hard-to-compress text over many scripts (worst case for the name length)."""
    rng = random.Random(seed)
    return "".join(chr(rng.choice([rng.randrange(0x21, 0x7E), rng.randrange(0x430, 0x44F),
                                   rng.randrange(0x4E00, 0x9FFF), rng.randrange(0x1F300, 0x1F5FF)]))
                   for _ in range(n))


def test_a_500_character_ascii_question_fits_without_truncation():
    text = "".join(random.Random(3).choice("abcdefghijklmnopqrstuvwxyz ÅÄÖåäö0123456789@")
                   for _ in range(500))
    kept, truncated = codec.fit_question(text, "city", "fi")
    assert kept == text and truncated is False
    name = codec.encode_gap("city", "fi", kept, "ffffff", WHEN)
    assert len(name) <= codec.MAX_NAME_BYTES and codec.decode_name(name)["question"] == text


def test_text_over_the_character_cap_is_cut_and_reported():
    kept, truncated = codec.fit_question("y" * 900, "city", "fi")
    assert truncated is True and kept == "y" * codec.MAX_QUESTION_CHARS
    kept, truncated = codec.fit_question("  " + "z" * 500 + "  ", "city", "fi")
    assert truncated is False and kept == "z" * 500   # only surrounding space is stripped


def test_text_whose_name_would_exceed_the_cap_is_shortened_further_and_reported():
    text = _noise(500)
    kept, truncated = codec.fit_question(text, "not_city", "ru")
    assert truncated is True and 0 < len(kept) < 500 and text.startswith(kept)
    name = codec.encode_gap("not_city", "ru", kept, "ffffff", WHEN)
    assert len(name) <= codec.MAX_NAME_BYTES
    assert codec.decode_name(name)["question"] == kept
    # the longest prefix that fits: one more character would be refused
    longer = text[:len(kept) + 1].rstrip()
    if longer != kept:
        with pytest.raises(ValueError, match="longer than 1000"):
            codec.encode_gap("not_city", "ru", longer, "ffffff", WHEN)


def test_encoder_refuses_a_name_over_the_cap_and_never_shortens_by_itself():
    with pytest.raises(ValueError, match="longer than 1000"):
        codec.encode_gap("not_city", "ru", _noise(500), "ffffff", WHEN)
    fake = StoreWxo()
    out = log(fake, _noise(500), category="not_city", language="ru")
    assert out["logged"] is True and out["truncated"] is True   # the client uses fit_question
    assert all(len(n) <= codec.MAX_NAME_BYTES for n in fake.written)


def test_check_length_refuses_any_record_name_over_the_cap(monkeypatch):
    monkeypatch.setattr(codec, "MAX_NAME_BYTES", 10)
    with pytest.raises(ValueError, match="longer than 10"):
        codec.encode_res("U-002", "QA-005", 1)
    with pytest.raises(ValueError, match="longer than 10"):
        codec.encode_dis("L-A1B2C3", WHEN)
    with pytest.raises(ValueError, match="longer than 10"):
        codec.encode_hc("HC-123456", "en", WHEN)
    with pytest.raises(ValueError, match="longer than 10"):
        codec.encode_gap("city", "en", "Where is the park?", "a1b2c3", WHEN)
    with pytest.raises(ValueError, match="longer than 10"):
        codec.encode_ent(ENTRY)


def test_decode_all_is_sorted_and_ignores_other_files_including_old_off_records():
    names = [codec.encode_res("U-002", "QA-005", 1), "STORE_README.txt",
             codec.encode_hc("HC-123456", "en", WHEN),
             codec.encode_dis("U-001", WHEN), codec.encode_pro("U-006", WHEN),
             "OFF_O-201_PARK_Aino-Virtanen.txt",
             "GAP_CITY_fi_20261203065658_aaaaaa_auraus.txt",       # old slug name
             codec.encode_gap("city", "fi", "Milloin auraus alkaa?", "aaaaaa", WHEN),
             *codec.encode_ent(ENTRY), "QA-001_v1.txt"]
    decoded = codec.decode_all(names)
    assert [len(decoded[k]) for k in ("gaps", "res", "hc", "dis", "pro")] == [1, 1, 1, 1, 1]
    assert len(decoded["ent"]) == 1
    assert set(decoded) == {"gaps", "res", "hc", "dis", "pro", "ent"}
    assert codec.decode_all(None) == {
        "gaps": [], "res": [], "hc": [], "dis": [], "pro": [], "ent": []}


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


def test_non_ascii_raw_question_is_stored_exactly_and_repeats_are_counted():
    fake = StoreWxo()
    first = log(fake, "Milloin auraus aloitetaan lumisateen jälkeen?", "city", "fi")
    again = log(fake, "Milloin auraus alkaa lumisateen jälkeen?", "city", "fi",
                when=WHEN + timedelta(seconds=3))
    assert again["gap_id"] == first["gap_id"] and again["times_asked"] == 2
    assert first["truncated"] is False and first["new_gap"] is True
    assert all(name.isascii() for name in fake.written)
    row = codec.open_gap_rows(open_store(fake).load())[0]
    assert row["question"] == "Milloin auraus aloitetaan lumisateen jälkeen?"
    assert row["asked_as"] == ["Milloin auraus aloitetaan lumisateen jälkeen?",
                               "Milloin auraus alkaa lumisateen jälkeen?"]


def test_digits_and_at_are_stored_but_do_not_count_for_matching():
    fake = StoreWxo()
    first = log(fake, "Soita 0401234567 tai kari@example.fi lupa-asiassa")
    assert first["logged"] is True
    row = codec.open_gap_rows(open_store(fake).load())[0]
    assert row["question"] == "Soita 0401234567 tai kari@example.fi lupa-asiassa"
    # a different number does not stop a repeat from joining the gap: only letters are compared
    again = log(fake, "Soita 0509998888 tai kari@example.fi lupa-asiassa",
                when=WHEN + timedelta(seconds=2))
    assert again["gap_id"] == first["gap_id"] and again["times_asked"] == 2


def test_record_functions_report_invalid_input_without_writing():
    fake = StoreWxo()
    store = open_store(fake)
    assert log(fake, "anything", category="NOPE")["error_code"] == "UNKNOWN_CATEGORY"
    assert log(fake, "   ")["error_code"] == "NO_WORDS"
    assert log(fake, None)["error_code"] == "NO_WORDS"
    assert sc.record_resolved(store, "bad", "QA-001", 1)["error_code"] == "INVALID"
    assert sc.record_handoff(store, "HC-1", "en")["error_code"] == "INVALID"
    assert fake.written == {}


# ---------------------------------------------------------------------------
# Writes wait for the index (live check: a write during a rebuild gets HTTP 500)
# ---------------------------------------------------------------------------
def test_second_add_waits_until_the_index_is_ready_again():
    fake = StoreWxo(ready_after=3)  # three 'rebuilding' polls after every write
    sleeps: list = []
    store = open_store(fake, sleeps)
    assert store.add(codec.encode_res("U-002", "QA-005", 1), "RES") == "written"
    assert sleeps == []  # the first write found the index ready
    assert store.add(codec.encode_res("U-003", "QA-006", 1), "RES") == "written"
    assert len(sleeps) >= 1 and set(sleeps) == {2}
    puts = [i for i, (m, _) in enumerate(fake.calls) if m == "PUT"]
    assert fake.calls[puts[1] - 1][1].endswith("/status")  # status poll right before the write


def test_record_gap_waits_for_the_rebuild_before_it_reports_success():
    fake = StoreWxo(ready_after=3)
    sleeps: list = []
    store = open_store(fake, sleeps)
    out = sc.record_gap(store, "city", "fi", "auraus lumisateen", when=WHEN)
    assert out["logged"] is True
    assert sleeps == [2, 2, 2]  # three 'rebuilding' polls after the write, then 'ready'
    # the next write finds the index ready and needs no further waiting
    assert sc.record_gap(store, "not_city", "fi", "roskat", when=WHEN)["logged"]
    assert sleeps == [2, 2, 2, 2, 2, 2]


def test_await_index_does_not_believe_an_early_ready_for_a_while():
    fake = StoreWxo()  # always 'ready', also right after a write
    sleeps: list = []
    store = open_store(fake, sleeps)
    assert store.await_index(seconds=15, step=2, trust_ready_after=6) == "ready"
    assert sum(sleeps) == 6  # waited the trust period, then accepted 'ready'


def test_await_index_gives_up_after_the_time_limit():
    fake = StoreWxo(ready_after=999)  # 'rebuilding' for ever after the write
    sleeps: list = []
    store = open_store(fake, sleeps)
    assert store.add(codec.encode_res("U-002", "QA-005", 1), "RES") == "written"
    assert store.await_index(seconds=6, step=2) == "rebuilding"
    assert sum(sleeps) == 6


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


def test_record_gap_detects_index_error_after_write():
    class IndexErrorStore(StoreWxo):
        def __call__(self, method, url, headers, body):
            if url.endswith("/status") and method == "GET" and len(self.written) > 0:
                self.calls.append((method, url))
                docs = [{"id": f"d-{i}", "metadata": {"original_file_name": n}}
                        for i, n in enumerate(self.files)]
                return 200, json.dumps({
                    "built_in_index_status": "error", "ready": False, "documents": docs,
                })
            return super().__call__(method, url, headers, body)

    fake = IndexErrorStore()
    out = log(fake, "Can I get a fishing permit?")
    assert out["logged"] is False
    assert out["error_code"] == "INDEX_ERROR"
    assert "error" in out["message"].lower()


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


def test_total_cap_counts_gap_res_hc_dis_pro_and_ent_files_but_not_garbage():
    shards = codec.encode_ent(_entry(answer=_random_text(2000, 5)))
    assert len(shards) > 1
    decoded = codec.decode_all([
        codec.encode_gap("city", "fi", "Milloin auraus alkaa?", "aaaaaa", WHEN),
        codec.encode_res("U-001", "QA-006", 1), codec.encode_hc("HC-123456", "en", WHEN),
        codec.encode_dis("U-002", WHEN), codec.encode_pro("U-006", WHEN),
        *shards,
        "GAP_CITY_fi_20261203065658_bbbbbb_auraus.txt",   # old slug name
        "OFF_O-201_PARK_Aa-Bb.txt", "STORE_README.txt"])
    assert codec.total_events(decoded) == 5 + len(shards)


def test_event_counts_per_key_and_in_total_count_files_correctly():
    names = [codec.encode_gap("city", "en", f"Where is park number {i}?", "a1b2c3",
                              WHEN + timedelta(seconds=i)) for i in range(4)]
    names += [codec.encode_gap("city", "en", "Other question", "b1b2c3", WHEN)]
    names += [codec.encode_hc("HC-123456", "en", WHEN), "STORE_README.txt"]
    decoded = codec.decode_all(names)
    assert codec.events_for_key(decoded, "a1b2c3") == 4
    assert codec.events_for_key(decoded, "b1b2c3") == 1
    assert codec.events_for_key(decoded, "ffffff") == 0
    assert codec.total_events(decoded) == 6
    assert codec.MAX_EVENTS_PER_KEY == 25 and codec.MAX_EVENTS_TOTAL == 300

# ---------------------------------------------------------------------------
# Grouping from the raw text and the listing rows
# ---------------------------------------------------------------------------
def test_match_uses_letters_of_the_raw_text_and_never_a_baseline_gap():
    decoded = codec.decode_all([
        codec.encode_gap("city", "en", "Can I get a fishing permit for the lake?", "a1b2c3", WHEN)])
    same = "Is a fishing permit for the lake available?"
    assert codec.match_key(same, "city", "en", decoded) == "a1b2c3"
    assert codec.match_key("When does the library open?", "city", "en", decoded) is None
    assert codec.match_key(same, "not_city", "en", decoded) is None
    assert codec.match_key(same, "city", "sv", decoded) is None
    # digits and '@' do not change the words: an all-digit text has none and never matches
    assert codec.match_key("0401234567 12:30", "city", "en", decoded) is None
    assert codec.match_key(same, "NOT-CITY", "en", codec.decode_all([])) is None
    with pytest.raises(ValueError):
        codec.match_key(same, "PARK", "en", decoded)


def test_new_key_is_deterministic_six_hex_and_never_reuses_a_key():
    empty = codec.decode_all([])
    key = codec.new_key("city", "fi", "Milloin auraus alkaa?", empty)
    assert len(key) == 6 and int(key, 16) >= 0
    assert key == codec.new_key("city", "fi", "milloin AURAUS alkaa", empty)  # same words
    assert key != codec.new_key("not_city", "fi", "Milloin auraus alkaa?", empty)
    taken = codec.decode_all([codec.encode_gap("city", "fi", "Milloin auraus alkaa?", key, WHEN)])
    assert codec.new_key("city", "fi", "Milloin auraus alkaa?", taken) != key
    # a text without letters still gets a key
    assert len(codec.new_key("city", "fi", "0401234567", empty)) == 6


def test_gap_group_has_the_first_raw_question_and_up_to_five_distinct_wordings():
    texts = ["Fishing permit?", "fishing permit?", "Fishing permit?", "Fishing  permit please",
             "Can I fish?", "Permit for fishing?", "Where to fish?", "Fishing licence?"]
    names = [codec.encode_gap("city", "en", t, "a1b2c3", WHEN + timedelta(seconds=i))
             for i, t in enumerate(texts)]
    group = codec.gap_groups(codec.decode_all(names))["a1b2c3"]
    assert group["question"] == "Fishing permit?"
    assert group["times_asked"] == 8
    assert group["asked_as"] == ["Fishing permit?", "fishing permit?", "Fishing  permit please",
                                 "Can I fish?", "Permit for fishing?"]
    assert len(group["asked_as"]) == codec.MAX_ASKED_AS == 5
    row = codec.open_gap_rows(codec.decode_all(names))[0]
    assert row == {"gap_id": "L-A1B2C3", "language": "en", "category": "city", "times_asked": 8,
                   "last_asked": "2026-12-03", "question": "Fishing permit?",
                   "asked_as": group["asked_as"]}


def test_gap_row_question_is_the_full_text_and_the_earliest_event_wins():
    long_text = "Milloin auraus alkaa lumisateen jälkeen? " * 11
    names = [codec.encode_gap("city", "fi", "second", "a1b2c3", WHEN + timedelta(seconds=5)),
             codec.encode_gap("city", "fi", long_text.strip(), "a1b2c3", WHEN)]
    row = codec.open_gap_rows(codec.decode_all(names))[0]
    assert row["question"] == long_text.strip() and len(row["question"]) > 400
    assert row["asked_as"] == [long_text.strip(), "second"]


def test_live_rows_are_listed_with_asked_as_and_baseline_rows_are_unchanged():
    decoded = codec.decode_all([codec.encode_gap("city", "fi", "Milloin auraus alkaa?",
                                                 "a1b2c3", WHEN)])
    rows = codec.merge_gaps(decoded, "city", limit=50)
    live = [r for r in rows if r["gap_id"].startswith("L-")]
    base = [r for r in rows if r["gap_id"].startswith("U-")]
    assert live[0]["asked_as"] == ["Milloin auraus alkaa?"]
    assert base == unanswered.list_gaps("city") and all("asked_as" not in r for r in base)


# ---------------------------------------------------------------------------
# ENT records: encode, shards, decode, merge
# ---------------------------------------------------------------------------
def test_ent_name_shape_and_round_trip_of_one_shard():
    names = codec.encode_ent(ENTRY, WHEN)
    stamp = WHEN.strftime("%Y%m%d%H%M%S")
    assert len(names) == 1 and names[0].startswith(f"ENT_QA-019_v1_{stamp}_1of1_")
    assert names[0].endswith(".txt") and names[0].isascii()
    assert len(names[0]) <= codec.MAX_NAME_BYTES
    rec = codec.decode_name(names[0])
    assert (rec["type"], rec["entry_id"], rec["version"], rec["stamp"], rec["part"],
            rec["total"]) == ("ENT", "QA-019", 1, stamp, 1, 1)
    assert codec.merge_entries(codec.decode_all(names)) == [{f: ENTRY[f] for f in codec.ENT_FIELDS}]


@pytest.mark.parametrize("label, entry", [
    ("finnish", ENTRY),
    ("swedish", _entry(question="När börjar snöplogningen på Åkerstigen?",
                       answer="Plogningen börjar när det snöat 5 cm. Ring 040 123 4567 eller "
                              "skriv till plog@koivuranta.example.")),
    ("russian", _entry(question="Как получить читательский билет?",
                       answer="Билет выдаётся в библиотеке при предъявлении паспорта.",
                       paraphrases=[])),
    ("emoji", _entry(answer="Koira-aita \U0001f436\U0001f333 on avoinna 6-22")),
    ("quotes", _entry(answer='"Lainausmerkit", \'heittomerkit\', `ticks`, back\\slash, <b>&</b>')),
    ("newlines", _entry(answer="Rivi 1\nRivi 2\n\n\tRivi 3")),
    ("version 2", _entry(version=2, replaces="QA-019 v1", status="kumottu")),
])
def test_ent_round_trip_is_exact(label, entry):
    names = codec.encode_ent(entry)
    assert all(n.isascii() and len(n) <= codec.MAX_NAME_BYTES for n in names)
    assert codec.merge_entries(codec.decode_all(names)) == [{f: entry[f] for f in codec.ENT_FIELDS}]


def test_ent_ignores_fields_that_are_not_part_of_the_mirror():
    names = codec.encode_ent({**ENTRY, "owner": "x", "note": "y"})
    assert codec.merge_entries(codec.decode_all(names)) == [{f: ENTRY[f] for f in codec.ENT_FIELDS}]


def test_a_long_entry_is_cut_into_shards_of_at_most_800_payload_characters():
    entry = _entry(question=_random_text(2000, 1), answer=_random_text(2000, 2),
                   source=_random_text(2000, 3))
    names = codec.encode_ent(entry, WHEN)
    total = len(names)
    assert 1 < total <= codec.ENT_MAX_SHARDS
    stamp = WHEN.strftime("%Y%m%d%H%M%S")
    for i, name in enumerate(names, start=1):
        rec = codec.decode_name(name)
        assert (rec["part"], rec["total"], rec["stamp"]) == (i, total, stamp)
        assert name.startswith(f"ENT_QA-019_v1_{stamp}_{i}of{total}_")
        assert len(rec["payload"]) <= codec.ENT_SHARD_CHARS and len(name) <= codec.MAX_NAME_BYTES
    assert all(len(codec.decode_name(n)["payload"]) == codec.ENT_SHARD_CHARS for n in names[:-1])
    decoded = codec.decode_all(list(reversed(names)))   # order of the listing does not matter
    assert codec.merge_entries(decoded) == [{f: entry[f] for f in codec.ENT_FIELDS}]


def test_a_typical_entry_needs_one_shard():
    assert len(codec.encode_ent(ENTRY)) == 1


def test_an_entry_that_needs_too_many_shards_is_refused(monkeypatch):
    monkeypatch.setattr(codec, "ENT_MAX_SHARDS", 2)
    with pytest.raises(ValueError, match="shards; the maximum is 2"):
        codec.encode_ent(_entry(answer=_random_text(2000, 9), question=_random_text(2000, 8)))
    assert len(codec.encode_ent(ENTRY)) == 1


def test_the_largest_valid_entry_fits_within_the_shard_cap():
    # entry.MAX_FIELD is 2000 per text field; poorly compressible text is the worst case
    entry = _entry(question=_random_text(2000, 11), answer=_random_text(2000, 12),
                   source=_random_text(2000, 13),
                   paraphrases=[_random_text(300, 20 + i) for i in range(6)])
    names = codec.encode_ent(entry)
    assert len(names) <= codec.ENT_MAX_SHARDS
    assert codec.merge_entries(codec.decode_all(names)) == [{f: entry[f] for f in codec.ENT_FIELDS}]


@pytest.mark.parametrize("entry", [
    {k: v for k, v in ENTRY.items() if k != "answer"},
    _entry(entry_id="QA-1"), _entry(entry_id="qa-019"), _entry(version=0), _entry(version="x"),
    _entry(paraphrases="a; b"), _entry(paraphrases=[1]), _entry(answer=5), _entry(source=None),
])
def test_encode_ent_refuses_a_missing_or_malformed_field(entry):
    with pytest.raises(ValueError):
        codec.encode_ent(entry)


def test_an_incomplete_shard_set_is_ignored():
    entry = _entry(answer=_random_text(2000, 4), question=_random_text(2000, 6))
    names = codec.encode_ent(entry)
    assert len(names) > 2
    other = codec.encode_ent(_entry(entry_id="QA-020"))
    for missing in range(len(names)):
        partial = [n for i, n in enumerate(names) if i != missing]
        assert codec.merge_entries(codec.decode_all(partial)) == []
        # a complete set of another entry is still found next to a broken one
        merged = codec.merge_entries(codec.decode_all(partial + other))
        assert [e["entry_id"] for e in merged] == ["QA-020"]
    assert len(codec.merge_entries(codec.decode_all(names))) == 1


def test_a_damaged_or_mismatching_shard_set_is_ignored():
    name = codec.encode_ent(ENTRY)[0]
    payload = codec.decode_name(name)["payload"]
    cases = {
        "not zlib": f"ENT_QA-019_v1_20261203101500_1of1_{'QUFB' * 10}.txt",
        "truncated": f"ENT_QA-019_v1_20261203101500_1of1_{payload[:-6]}.txt",
        "wrong entry id": name.replace("ENT_QA-019_", "ENT_QA-020_"),
        "wrong version": name.replace("_v1_", "_v2_"),
    }
    for label, bad in cases.items():
        assert codec.merge_entries(codec.decode_all([bad])) == [], label


def test_ent_with_json_that_is_not_an_entry_is_ignored():
    def shard(data) -> str:
        blob = json.dumps(data).encode("utf-8")
        return f"ENT_QA-019_v1_20261203101500_1of1_{codec._b64(codec.zlib.compress(blob))}.txt"

    good = {f: ENTRY[f] for f in codec.ENT_FIELDS}
    for label, data in {"list": [1, 2], "missing field": {k: v for k, v in good.items()
                                                           if k != "answer"},
                        "version is text": {**good, "version": "1"},
                        "version is bool": {**good, "version": True},
                        "answer is number": {**good, "answer": 5},
                        "paraphrases are numbers": {**good, "paraphrases": [1]}}.items():
        assert codec.merge_entries(codec.decode_all([shard(data)])) == [], label
    assert codec.merge_entries(codec.decode_all([shard(good)])) == [good]


def test_an_oversized_inflated_ent_payload_is_ignored(monkeypatch):
    names = codec.encode_ent(ENTRY)
    monkeypatch.setattr(codec, "ENT_MAX_PLAIN_BYTES", 50)
    assert codec.merge_entries(codec.decode_all(names)) == []


@pytest.mark.parametrize("name", [
    "ENT_QA-019_v1_20261203101500_0of1_QUFB.txt",          # part 0
    "ENT_QA-019_v1_20261203101500_2of1_QUFB.txt",          # part above total
    "ENT_QA-019_v0_20261203101500_1of1_QUFB.txt",          # version 0
    "ENT_QA-019_v1_20261203101500_1of99_QUFB.txt",         # total above the shard cap
    "ENT_QA-19_v1_20261203101500_1of1_QUFB.txt", "ENT_qa-019_v1_20261203101500_1of1_QUFB.txt",
    "ENT_QA-019_v1_20261203101500_1of1_.txt", "ENT_QA-019_v1_20261203101500_1of1_QU FB.txt",
    "ENT_QA-019_v1_20261203101500_1of1_QUFB.txt.bak", "ENT_QA-019_20261203101500_1of1_QUFB.txt",
    "ENT_QA-019_v1_1of1_QUFB.txt",                          # the old name without a stamp
    "ENT_QA-019_v1_20261399101500_1of1_QUFB.txt",           # not a real date
    "ENT_QA-019_v1_2026120310150_1of1_QUFB.txt",            # stamp too short
])
def test_decode_ignores_malformed_ent_names(name):
    assert codec.decode_name(name) is None


def test_the_same_shard_listed_twice_and_two_complete_sets_give_one_entry():
    names = codec.encode_ent(ENTRY)
    assert len(codec.merge_entries(codec.decode_all(names + names))) == 1
    # a second complete set for the same version (written in a retry) does not make a duplicate
    decoded = codec.decode_all(names)
    decoded["ent"] = decoded["ent"] + [{**decoded["ent"][0], "total": 2, "part": 2,
                                        "payload": "QUFB"}]
    assert len(codec.merge_entries(decoded)) == 1


def _later(seconds: int):
    return WHEN + timedelta(seconds=seconds)


def test_the_newest_complete_set_wins_whatever_the_order_of_the_names():
    """An id used again after cqa_city_faq was reset: the stale record must not be listed."""
    old = _entry(question="Vanha kysymys?", answer="Vanha vastaus.")
    new = _entry(question="Uusi kysymys?", answer="Uusi vastaus.")
    old_names, new_names = codec.encode_ent(old, WHEN), codec.encode_ent(new, _later(1))
    for names in (old_names + new_names, new_names + old_names):
        merged = codec.merge_entries(codec.decode_all(names))
        assert [(e["question"], e["answer"]) for e in merged] == [
            ("Uusi kysymys?", "Uusi vastaus.")]


def test_the_newest_set_wins_over_an_older_set_with_fewer_shards():
    short = _entry(answer="Lyhyt.")
    long = _entry(answer=_random_text(2000, 31), question=_random_text(2000, 32))
    older_long, newer_short = codec.encode_ent(long, WHEN), codec.encode_ent(short, _later(60))
    assert len(older_long) > len(newer_short)
    merged = codec.merge_entries(codec.decode_all(older_long + newer_short))
    assert [e["answer"] for e in merged] == ["Lyhyt."]
    older_short, newer_long = codec.encode_ent(short, WHEN), codec.encode_ent(long, _later(60))
    merged = codec.merge_entries(codec.decode_all(older_short + newer_long))
    assert [e["answer"] for e in merged] == [long["answer"]]


def test_an_incomplete_newest_set_falls_back_to_the_older_complete_set():
    old = _entry(answer="Vanha vastaus.")
    new = _entry(answer=_random_text(2000, 33), question=_random_text(2000, 34))
    new_names = codec.encode_ent(new, _later(30))
    assert len(new_names) > 1
    names = codec.encode_ent(old, WHEN) + new_names[:-1]  # last shard of the new set is missing
    merged = codec.merge_entries(codec.decode_all(names))
    assert [e["answer"] for e in merged] == ["Vanha vastaus."]


def test_newer_stamps_win_for_each_entry_version_separately():
    v1_old, v1_new = _entry(answer="v1 vanha"), _entry(answer="v1 uusi")
    v2 = _entry(version=2, replaces="QA-019 v1", answer="v2 vastaus")
    names = [*codec.encode_ent(v1_new, _later(5)), *codec.encode_ent(v2, WHEN),
             *codec.encode_ent(v1_old, WHEN)]
    merged = codec.merge_entries(codec.decode_all(names))
    assert [(e["version"], e["answer"]) for e in merged] == [(1, "v1 uusi"), (2, "v2 vastaus")]


def test_sets_with_the_same_stamp_still_give_exactly_one_entry():
    a, b = _entry(answer="A"), _entry(answer="B")
    a_names, b_names = codec.encode_ent(a, WHEN), codec.encode_ent(b, WHEN)
    merged = codec.merge_entries(codec.decode_all(a_names + b_names))
    assert len(merged) == 1 and merged[0]["answer"] in ("A", "B")
    assert codec.merge_entries(codec.decode_all(b_names + a_names)) == merged  # same winner


def test_encode_ent_without_a_time_uses_now(monkeypatch):
    monkeypatch.setattr(codec, "now_utc", lambda: _later(3600))
    stamp = _later(3600).strftime("%Y%m%d%H%M%S")
    assert all(f"_{stamp}_" in n for n in codec.encode_ent(ENTRY))


def test_merge_entries_is_sorted_by_entry_and_version_and_handles_nothing():
    names = [*codec.encode_ent(_entry(entry_id="QA-020")),
             *codec.encode_ent(_entry(version=2, replaces="QA-019 v1")),
             *codec.encode_ent(ENTRY)]
    merged = codec.merge_entries(codec.decode_all(names))
    assert [(e["entry_id"], e["version"]) for e in merged] == [
        ("QA-019", 1), ("QA-019", 2), ("QA-020", 1)]
    assert codec.merge_entries(codec.decode_all([])) == []
    assert codec.merge_entries({}) == []


def test_ent_shards_do_not_become_gaps_and_gaps_do_not_become_entries():
    names = [*codec.encode_ent(ENTRY),
             codec.encode_gap("city", "fi", "Milloin auraus alkaa?", "aaaaaa", WHEN)]
    decoded = codec.decode_all(names)
    assert [g["gap_id"] for g in decoded["gaps"]] == ["L-AAAAAA"]
    assert len(codec.merge_entries(decoded)) == 1
    assert [r["gap_id"] for r in codec.merge_gaps(decoded, "city", limit=50)
            if r["gap_id"].startswith("L-")] == ["L-AAAAAA"]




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
    assert set(live[0]) == set(before["U-002"]) | {"asked_as"}
    assert {g["gap_id"]: g for g in unanswered.UNANSWERED} == before  # baseline data untouched


def test_merge_sort_rule_limit_and_category_filter():
    names = []
    for i in range(12):
        names.append(codec.encode_gap("city", "fi", f"asia{chr(97 + i)} kysymys",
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
