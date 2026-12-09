"""Tests for the CSV entry document, the ENT mirror and the entry listing (Sub-task 3).

Run with:  pytest tests/test_citizen_qa_entry_csv.py -v

Offline only: the WXO REST API is replaced by fakes. Nothing here reaches a real instance, so these
tests show that the logic is right, not that the platform accepts it (that is the live check).
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from datetime import timedelta
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from tools.citizen_qa_writer import citizen_qa_writer as cqa_writer  # noqa: E402
from tools.citizen_qa_writer import entry as entry_mod  # noqa: E402
from tools.citizen_qa_writer import kbclient, storecodec  # noqa: E402
from tools.citizen_qa_writer.data import entries as entries_data  # noqa: E402

from test_citizen_qa_resolve import TwoKbWxo  # noqa: E402, I001
from test_citizen_qa_tools import SEED_DIR, SEED_FILES, good  # noqa: E402, I001

API = "https://x/instances/1"


@pytest.fixture(autouse=True)
def isolated_entries(monkeypatch):
    """write_entry registers entries in memory; keep every test on its own copy of the seed."""
    monkeypatch.setattr(entries_data, "ENTRIES", [dict(e) for e in entries_data.ENTRIES])


def normalized(**over) -> dict:
    result = entry_mod.validate(good(**over))
    assert result["problems"] == [], result["problems"]
    return result["normalized"]


def run(fake, fields=None, **kw):
    return cqa_writer.write_entry(fields or good(), "key-secret", API, http=fake,
                                  sleep=lambda s: None, **kw)


# ---------------------------------------------------------------------------
# CSV render and parse
# ---------------------------------------------------------------------------
def test_header_row_column_order_and_names():
    text = entry_mod.render(normalized())
    assert entry_mod.COLUMNS == ("Question", "Answer", "Entry", "Version", "Replaces", "Status",
                                 "Effective", "Source", "Owner")
    assert text.splitlines()[0] == "Question,Answer,Entry,Version,Replaces,Status,Effective," \
                                   "Source,Owner"


def test_one_row_per_phrasing_with_the_same_answer_and_metadata():
    n = normalized(paraphrases="Torin pysäköinti; Kiekko torilla\nTorilla pysäköinti")
    rows = list(csv.DictReader(io.StringIO(entry_mod.render(n))))
    assert [r["Question"] for r in rows] == [n["question"], "Torin pysäköinti", "Kiekko torilla",
                                             "Torilla pysäköinti"]
    for column in ("Answer", "Entry", "Version", "Replaces", "Status", "Effective", "Source",
                   "Owner"):
        assert len({r[column] for r in rows}) == 1
    assert rows[0]["Replaces"] == "-" and rows[0]["Owner"] == entry_mod.OWNER


def test_entry_without_paraphrases_has_one_row():
    n = normalized(paraphrases="")
    assert len(list(csv.DictReader(io.StringIO(entry_mod.render(n))))) == 1


def test_document_is_lf_only_and_utf8_and_filename_is_csv():
    text = entry_mod.render(normalized(question="Onko tori auki sunnuntaisin?"))
    assert "\r" not in text and text.endswith("\n")
    text.encode("utf-8")
    assert entry_mod.filename("QA-019", 3) == "QA-019_v3.csv"


ROUND_TRIP = {
    "finnish": ("Mikä on pysäköintikiekko ääkkösillä?", "Vastaus: 30 € kuukaudessa, älä unohda."),
    "swedish": ("Hur länge får jag parkera på torget?", "Du får parkera i två timmar, söndagar ö."),
    "russian": ("Сколько стоит разрешение на парковку?", "Разрешение стоит 30 евро в месяц."),
    "quotes": ('Mitä "kiekko" tarkoittaa?', 'Se on "pysäköintikiekko", jota käytetään; katso §3.'),
    "commas": ("Onko, jos, ja, vain?", "Kyllä, ei, ehkä, mutta, kenties."),
    "semicolons in the answer": ("Mitä on puolipiste?", "Ensin yksi; sitten toinen; kolmas"),
    "newlines in the answer": ("Miten haen luvan?",
                               "Vaihe 1: täytä lomake.\nVaihe 2: maksa.\n\nVaihe 3: odota."),
    "crlf in the answer": ("Miten maksan?", "Rivi yksi.\r\nRivi kaksi."),
    "leading dash and spaces": ("  - kysymys  ", "= vastaus +1"),
}


@pytest.mark.parametrize("question, answer", list(ROUND_TRIP.values()), ids=list(ROUND_TRIP))
def test_render_then_parse_gives_back_the_normalized_entry(question, answer):
    n = normalized(question=question, answer=answer, source='Laki, "3 §"; ä',
                   paraphrases="Toinen tapa kysyä; Kolmas, pilkulla")
    parsed = entry_mod.parse(entry_mod.render(n))
    assert parsed == {**n, "owner": entry_mod.OWNER}


def test_round_trip_of_a_version_two_keeps_replaces():
    n = normalized(version=2, replaces="QA-019 v1", status="kumottu")
    parsed = entry_mod.parse(entry_mod.render(n))
    assert parsed["replaces"] == "QA-019 v1" and parsed["version"] == 2
    assert parsed["status"] == "kumottu"


def test_parse_of_empty_or_header_only_text_does_not_raise():
    assert entry_mod.parse("") == {"paraphrases": []}
    assert entry_mod.parse(None) == {"paraphrases": []}
    assert entry_mod.parse(",".join(entry_mod.COLUMNS) + "\n") == {"paraphrases": []}


# ---------------------------------------------------------------------------
# Paraphrase cap
# ---------------------------------------------------------------------------
def test_three_paraphrases_are_accepted_four_are_refused_with_a_clear_code():
    assert entry_mod.MAX_PARAPHRASES == 3
    assert entry_mod.validate(good(paraphrases="a1; b2; c3"))["problems"] == []
    problems = entry_mod.validate(good(paraphrases="a1; b2; c3; d4"))["problems"]
    assert [p["code"] for p in problems] == ["TOO_MANY_PARAPHRASES"]
    assert problems[0]["field"] == "paraphrases"
    assert "maximum is 3" in problems[0]["message"] and "4" in problems[0]["message"]


def test_too_many_paraphrases_are_rejected_before_any_network_call():
    fake = TwoKbWxo()
    out = run(fake, good(paraphrases="a1; b2; c3\nd4"))
    assert out["status"] == "rejected" and out["problems"][0]["code"] == "TOO_MANY_PARAPHRASES"
    assert fake.calls == []


def test_every_in_code_entry_is_within_the_cap():
    assert max(len(e["paraphrases"]) for e in entries_data.ENTRIES) <= entry_mod.MAX_PARAPHRASES



# ---------------------------------------------------------------------------
# Total length cap (keeps the ENT mirror within ENT_MAX_SHARDS)
# ---------------------------------------------------------------------------
def _fields_with_total(total: int, alphabet: str, paraphrases: int = 3) -> dict:
    """A valid draft whose question, paraphrases, answer and source add up to `total` characters."""
    rng = random.Random(7)
    parts = paraphrases + 3
    sizes = [total // parts + (1 if i < total % parts else 0) for i in range(parts)]
    text = [("".join(rng.choice(alphabet) for _ in range(n))).strip() or "x" for n in sizes]
    text = [t + "x" * (n - len(t)) for t, n in zip(text, sizes, strict=True)]
    return good(question=text[0], answer=text[1], source=text[2],
                paraphrases="; ".join(t.replace(";", "x") for t in text[3:]))


def test_total_cap_is_2500_and_the_boundary_is_exact():
    assert entry_mod.MAX_TOTAL_CHARS == 2500
    assert entry_mod.validate(_fields_with_total(2500, "abc"))["problems"] == []
    problems = entry_mod.validate(_fields_with_total(2501, "abc"))["problems"]
    assert [p["code"] for p in problems] == ["TOO_LONG_IN_TOTAL"]
    assert problems[0]["field"] == "entry"
    assert "2501" in problems[0]["message"] and "2500" in problems[0]["message"]


def test_total_cap_counts_paraphrases_and_is_rejected_before_any_network_call():
    fake = TwoKbWxo()
    out = run(fake, _fields_with_total(2600, "abc"))
    assert out["status"] == "rejected"
    assert [p["code"] for p in out["problems"]] == ["TOO_LONG_IN_TOTAL"]
    assert fake.calls == []


@pytest.mark.parametrize("label, alphabet, max_shards", [
    ("ascii", "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ", 4),
    ("cyrillic", "".join(chr(c) for c in range(0x430, 0x450)), 5),
    ("cjk", "".join(chr(c) for c in range(0x4E00, 0x4E00 + 3000)), 9),
])
def test_a_maximum_size_valid_entry_always_fits_the_ent_mirror(label, alphabet, max_shards):
    result = entry_mod.validate(_fields_with_total(entry_mod.MAX_TOTAL_CHARS, alphabet))
    assert result["problems"] == [], label
    shards = storecodec.encode_ent(result["normalized"])
    assert len(shards) <= max_shards <= storecodec.ENT_MAX_SHARDS, label


def test_every_seed_entry_is_far_below_the_total_cap():
    for e in entries_data.ENTRIES:
        total = sum(len(v) for v in (e["question"], e["answer"], e["source"], *e["paraphrases"]))
        assert total < entry_mod.MAX_TOTAL_CHARS // 2, e["entry_id"]


# ---------------------------------------------------------------------------
# Seeds
# ---------------------------------------------------------------------------
def test_each_seed_file_equals_the_render_of_its_code_entry_byte_for_byte():
    seeds = sorted(SEED_DIR.glob("*.csv"))
    assert len(seeds) == 20
    for path in seeds:
        entry_id, _, version = path.stem.rpartition("_v")
        source = entries_data.get_entry(entry_id, int(version))
        n = entry_mod.validate({**source, "paraphrases": "; ".join(source["paraphrases"])})
        assert n["problems"] == [], path.name
        # core.autocrlf=true on Windows can check the seed out with CRLF; the content is the same
        on_disk = path.read_bytes().replace(b"\r\n", b"\n")
        assert on_disk == entry_mod.render(n["normalized"]).encode("utf-8"), path.name


def test_every_code_seed_entry_has_a_seed_file_and_there_are_no_others():
    """The listing reads this seed before the stored copies. An entry here without a file in
    knowledge/citizen-qa/entries/ would hide the text of a live entry that has the same id."""
    in_code = {f"{e['entry_id']}_v{e['version']}.csv" for e in entries_data.ENTRIES}
    on_disk = {p.name for p in SEED_DIR.glob("*.csv")}
    assert in_code == on_disk, (sorted(in_code - on_disk), sorted(on_disk - in_code))
    assert len(entries_data.ENTRIES) == len(in_code)  # no duplicate (id, version)


def test_a_live_entry_with_a_new_id_is_listed_with_its_own_text_not_a_code_entry():
    """Regression: QA-020 published live was listed with a different entry's text."""
    published = normalized(entry_id="QA-020", question="Onko kalastus luvanvaraista?",
                           answer="Ei ole.")
    mirrored = {("QA-020", 1): published}
    record = cqa_writer._version_record("QA-020", 1, mirrored)
    assert record["question"] == "Onko kalastus luvanvaraista?"
    assert record["answer"] == "Ei ole." and record["text_available"] is True


def test_the_seed_yaml_lists_exactly_the_csv_files():
    import yaml

    spec = yaml.safe_load((SEED_DIR.parent / "cqa_city_faq.yaml").read_text("utf-8"))
    assert spec["documents"] == [f"entries/{name}" for name in SEED_FILES]
    assert all(d.endswith(".csv") for d in spec["documents"])
    assert "Tunnus" not in spec["description"] and ".txt" not in spec["description"]


# ---------------------------------------------------------------------------
# kbclient content type
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("file_name, expected", [
    ("QA-019_v1.csv", "text/csv"), ("UPPER.CSV", "text/csv"),
    ("PROBE_x.txt", "text/plain"), ("RES_U-001_QA-019_v1.txt", "text/plain"),
])
def test_put_new_file_sets_the_content_type_from_the_extension(file_name, expected):
    seen = {}

    def http(method, url, headers, body):
        seen["body"] = body.decode("utf-8")
        return 200, "{}"

    kbclient.KbClient("https://x", "tok", http=http).put_new_file("kb", file_name, "a,b\nä,ö\n")
    assert f'filename="{file_name}"\r\nContent-Type: {expected}\r\n\r\na,b\nä,ö\n' in seen["body"]


def test_kbclient_copies_stay_identical():
    a = (_REPO_ROOT / "tools" / "citizen_qa" / "kbclient.py").read_bytes()
    b = (_REPO_ROOT / "tools" / "citizen_qa_writer" / "kbclient.py").read_bytes()
    assert a == b


# ---------------------------------------------------------------------------
# ENT mirror
# ---------------------------------------------------------------------------
class ModeWxo(TwoKbWxo):
    """TwoKbWxo whose store can report an index error or fail its status call."""

    def __init__(self, *a, store_index="ready", store_status_http=200, **k):
        super().__init__(*a, **k)
        self.store_index = store_index
        self.store_status_http = store_status_http

    def __call__(self, method, url, headers, body):
        if "kb-store" in url and url.endswith("/status"):
            if self.store_status_http != 200:
                self.calls.append((method, url))
                return self.store_status_http, "boom"
            self.calls.append((method, url))
            docs = [{"id": f"d{i}", "metadata": {"original_file_name": n}}
                    for i, n in enumerate(self.files["kb-store"])]
            return 200, json.dumps({"built_in_index_status": self.store_index,
                                    "ready": self.store_index == "ready", "documents": docs})
        return super().__call__(method, url, headers, body)


def ent_names(fake):
    return [n for n in fake.files["kb-store"] if n.startswith("ENT_")]


def test_mirror_writes_the_shards_and_the_text_can_be_read_back():
    fake = ModeWxo()
    out = run(fake)
    assert out["status"] == "stored" and out["stored"] is True
    assert out["mirror_written"] is True and out["mirror_shards"] == 1
    assert "mirror_note" not in out and "mirror_error_code" not in out
    names = ent_names(fake)
    assert len(names) == 1 and names == storecodec.encode_ent(normalized())
    merged = storecodec.merge_entries(storecodec.decode_all(names))
    assert merged[0]["question"] == good()["question"] and merged[0]["answer"] == good()["answer"]


def test_mirror_comes_after_the_entry_file_and_before_the_gap_fields():
    fake = ModeWxo()
    out = run(fake, gap_id="U-002")
    keys = list(out)
    assert keys.index("mirror_written") < keys.index("gap_id")
    assert out["gap_resolved"] is True and out["mirror_written"] is True
    puts = [c for c in fake.calls if c[0] == "PUT"]
    assert "kb-faq" in puts[0][1] and all("kb-store" in c[1] for c in puts[1:])


def test_a_long_entry_is_mirrored_in_several_shards():
    rnd = random.Random(3)
    alphabet = "abcdefghijklmnopqrstuvwxyzåäö0123456789 ,.-ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    extra = sum(len(p) for p in entry_mod.validate(good())["normalized"]["paraphrases"])
    size = entry_mod.MAX_TOTAL_CHARS - extra  # the paraphrases of good() count toward the total
    text = "".join(rnd.choice(alphabet) for _ in range(size))
    text = text.strip() + "x" * (size - len(text.strip()))
    question, answer, source = text[:800], text[800:1800], text[1800:]
    assert len(question) + len(answer) + len(source) + extra == entry_mod.MAX_TOTAL_CHARS
    fake = ModeWxo()
    out = run(fake, good(question=question, answer=answer, source=source))
    assert out["stored"] is True and out["mirror_written"] is True
    assert out["mirror_shards"] == len(ent_names(fake)) > 1
    merged = storecodec.merge_entries(storecodec.decode_all(ent_names(fake)))
    assert merged[0]["question"] == question and merged[0]["answer"] == answer


@pytest.mark.parametrize("fake, code", [
    (ModeWxo(with_store=False), "KB_NOT_FOUND"),          # cqa_store does not exist
    (ModeWxo(store_put_status=500), "WRITE_FAILED"),      # the shard write is refused after a retry
    (ModeWxo(store_status_http=500), "API_ERROR"),        # the store cannot be read
    (ModeWxo(store_index="error"), "INDEX_ERROR"),        # the index went to error after the write
])
def test_a_failing_mirror_leaves_a_stored_entry_with_a_note(fake, code):
    out = run(fake)
    assert out["status"] == "stored" and out["stored"] is True
    assert out["mirror_written"] is False and out["mirror_error_code"] == code
    assert code in out["mirror_note"] and "stored" in out["mirror_note"]
    assert fake.files["kb-faq"] == ["QA-019_v1.csv"]
    assert "key-secret" not in json.dumps(out)


def test_an_entry_the_codec_refuses_is_still_stored_and_the_store_is_not_touched(monkeypatch):
    """validate keeps entries within the shard cap; lowering the cap reaches the refusal path."""
    monkeypatch.setattr(cqa_writer.storecodec, "ENT_MAX_SHARDS", 1)
    rnd = random.Random(4)
    cjk = "".join(chr(rnd.randrange(0x4E00, 0x9FA5)) for _ in range(800))
    fake = ModeWxo()
    out = run(fake, good(question=cjk, answer=cjk[::-1], source=cjk[300:] + cjk[:300]))
    assert out["status"] == "stored" and out["stored"] is True
    assert out["mirror_written"] is False and out["mirror_error_code"] == "ENTRY_TOO_LARGE"
    assert "maximum is" in out["mirror_note"]
    assert fake.files["kb-store"] == [] and fake.store_calls() == []


def test_an_unexpected_error_in_the_mirror_never_becomes_an_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(cqa_writer.storecodec, "encode_ent", boom)
    out = run(ModeWxo())
    assert out["stored"] is True and out["mirror_error_code"] == "UNEXPECTED"
    monkeypatch.undo()
    monkeypatch.setattr(cqa_writer.storeclient.Store, "open", boom)
    out = run(ModeWxo())
    assert out["stored"] is True and out["mirror_error_code"] == "UNEXPECTED"


def test_a_network_error_on_the_store_is_a_mirror_note(monkeypatch):
    def refuse(*a, **k):
        raise kbclient.KbError("NETWORK", "Could not reach the WXO API: URLError.")

    monkeypatch.setattr(cqa_writer.storeclient.Store, "open", refuse)
    out = run(ModeWxo())
    assert out["stored"] is True and out["mirror_error_code"] == "NETWORK"


def test_a_rejected_or_conflicting_entry_writes_no_mirror():
    fake = ModeWxo(faq_files=["QA-019_v1.csv"])
    assert run(fake)["error_code"] == "VERSION_CONFLICT"
    assert run(fake, good(answer=""))["status"] == "rejected"
    assert ent_names(fake) == []


# ---------------------------------------------------------------------------
# list_entries and get_entry_details: seed first, then the ENT mirror
# ---------------------------------------------------------------------------
def live_entry(entry_id="QA-077", version=1, **over):
    fields = {"question": "Saako koiran tuoda uimarannalle?",
              "answer": "Koira saa olla rannalla talvella, ei uimaranta-aikana.",
              "source": "Järjestyssääntö 2026, 4 §", "paraphrases": "Koirat rannalla", **over}
    return normalized(entry_id=entry_id, version=version,
                      replaces="" if version == 1 else f"{entry_id} v{version - 1}", **fields)


def listing(fake, **kw):
    return cqa_writer.list_entries("key-secret", API, http=fake, **kw)


def test_an_entry_published_live_is_listed_with_full_text_in_a_fresh_process():
    published = live_entry()
    assert entries_data.get_entry("QA-077") is None  # nothing in memory: a fresh process
    fake = ModeWxo(faq_files=[*SEED_FILES, "QA-077_v1.csv"],
                   store_files=storecodec.encode_ent(published))
    out = listing(fake)
    by_id = {e["entry_id"]: e for e in out["entries"]}
    row = by_id["QA-077"]
    assert row["question"] == published["question"] and row["answer"] == published["answer"]
    assert row["paraphrases"] == ["Koirat rannalla"] and row["source"] == published["source"]
    assert row["status"] == "voimassa" and row["effective_date"] == published["effective_date"]
    assert row["text_available"] is True and row["all_versions"][0]["text_available"] is True
    assert out["next_free_entry_id"] == "QA-078"
    assert entries_data.get_entry("QA-077") is None  # reading does not register anything


def test_a_stale_record_from_before_a_knowledge_base_reset_does_not_win_in_the_listing():
    """cqa_city_faq was reset, an id was used again, cqa_store still held the old record."""
    stale = live_entry(question="Voiko kirjastosta lainata e-kirjoja?", answer="Kyllä.")
    fresh = live_entry(question="Tarvitseeko kalastaminen lupaa?", answer="Ei tarvitse.")
    long_ago = storecodec.now_utc() - timedelta(days=1)
    fake = ModeWxo(faq_files=[*SEED_FILES, "QA-077_v1.csv"],
                   store_files=[*storecodec.encode_ent(stale, long_ago),
                                *storecodec.encode_ent(fresh)])
    row = {e["entry_id"]: e for e in listing(fake)["entries"]}["QA-077"]
    assert row["question"] == "Tarvitseeko kalastaminen lupaa?" and row["answer"] == "Ei tarvitse."
    details = cqa_writer.get_entry_details("QA-077", "key-secret", API, http=fake,
                                           store_kb="cqa_store")
    assert details["question"] == "Tarvitseeko kalastaminen lupaa?"


def test_the_code_seed_wins_over_a_mirrored_record_of_the_same_version():
    seed = entries_data.get_entry("QA-001", 1)
    other = normalized(entry_id="QA-001", answer="Jokin muu vastaus.")
    fake = ModeWxo(faq_files=SEED_FILES, store_files=storecodec.encode_ent(other))
    row = {e["entry_id"]: e for e in listing(fake)["entries"]}["QA-001"]
    assert row["answer"] == seed["answer"]


def test_versions_come_from_both_places_and_the_latest_is_the_highest():
    v1, v2 = live_entry(), live_entry(version=2, status="kumottu")
    fake = ModeWxo(faq_files=["QA-077_v1.csv", "QA-077_v2.csv"],
                   store_files=[*storecodec.encode_ent(v1), *storecodec.encode_ent(v2)])
    row = listing(fake)["entries"][0]
    assert row["versions"] == [1, 2] and row["latest_version"] == 2 and row["status"] == "kumottu"
    assert [v["version"] for v in row["all_versions"]] == [1, 2]
    assert row["replaces"] == "QA-077 v1"


def test_a_version_in_neither_place_has_text_available_false_and_empty_text():
    fake = ModeWxo(faq_files=["QA-078_v1.csv"])
    out = listing(fake)
    row = out["entries"][0]
    assert row["entry_id"] == "QA-078" and row["text_available"] is False
    assert row["question"] == "" and row["answer"] == "" and row["paraphrases"] == []
    assert row["all_versions"][0]["text_available"] is False
    assert out["status"] == "found" and out["next_free_entry_id"] == "QA-079"


def test_a_partial_mirror_is_ignored_and_shows_as_text_not_available():
    names = storecodec.encode_ent(live_entry())
    damaged = names[0].replace("1of1", "1of2")  # part 1 of 2 only
    fake = ModeWxo(faq_files=["QA-077_v1.csv"], store_files=[damaged])
    assert listing(fake)["entries"][0]["text_available"] is False


@pytest.mark.parametrize("fake", [
    ModeWxo(faq_files=[*SEED_FILES, "QA-077_v1.csv"], with_store=False),          # no cqa_store
    ModeWxo(faq_files=[*SEED_FILES, "QA-077_v1.csv"], store_status_http=500),     # store unreadable
])
def test_an_unreadable_store_falls_back_to_the_seed_with_a_note(fake):
    out = listing(fake)
    assert out["status"] == "found"
    by_id = {e["entry_id"]: e for e in out["entries"]}
    assert by_id["QA-001"]["text_available"] is True and by_id["QA-001"]["question"]
    assert by_id["QA-077"]["text_available"] is False
    assert "could not be read" in out["note"] and "key-secret" not in json.dumps(out)


def test_the_listing_note_is_the_plain_sentence_when_the_store_is_read():
    out = listing(ModeWxo(faq_files=SEED_FILES))
    assert out["note"] == ("Lists all knowledge base entries with questions, answers, versions, "
                           "status, and effective dates.")


def test_list_keeps_the_existing_result_keys():
    out = listing(ModeWxo(faq_files=SEED_FILES))
    assert {"status", "total", "entries", "next_free_entry_id", "note"} <= set(out)
    row = out["entries"][0]
    assert {"entry_id", "versions", "latest_version", "next_version", "status", "effective_date",
            "question", "paraphrases", "answer", "source", "replaces", "all_versions"} <= set(row)
    assert set(row["all_versions"][0]) == {"version", "status", "effective_date", "question",
                                           "paraphrases", "answer", "source", "replaces",
                                           "text_available"}


def test_the_list_tool_passes_the_store_kb_setting(monkeypatch):
    fake = ModeWxo(faq_files=["QA-077_v1.csv"], store_name="cqa_store_eval",
                   store_files=storecodec.encode_ent(live_entry()))
    monkeypatch.setattr(cqa_writer.connections, "key_value",
                        lambda app_id: {"api_key": "k", "url": API, "store_kb": "cqa_store_eval"})
    real = cqa_writer.list_entries
    monkeypatch.setattr(cqa_writer, "list_entries", lambda *a, **k: real(*a, http=fake, **k))
    out = json.loads(cqa_writer.cqa_list_kb_entries.fn())
    assert out["entries"][0]["text_available"] is True


def details(entry_id, fake):
    return cqa_writer.get_entry_details(entry_id, "key-secret", API, http=fake)


def test_get_entry_for_a_live_published_entry_has_full_text_in_a_fresh_process():
    fake = ModeWxo(faq_files=[*SEED_FILES, "QA-077_v1.csv"],
                   store_files=storecodec.encode_ent(live_entry()))
    out = details("qa-077", fake)
    assert out["status"] == "found" and out["entry_id"] == "QA-077"
    assert out["question"] == "Saako koiran tuoda uimarannalle?"
    assert out["text_available"] is True and out["all_versions"][0]["answer"]
    assert out["status_value"] == "voimassa" and out["latest_version"] == 1
    assert "note" not in out


def test_get_entry_for_a_seed_entry_and_for_an_unknown_one():
    fake = ModeWxo(faq_files=SEED_FILES)
    out = details("QA-006", fake)
    assert out["latest_version"] == 2 and len(out["all_versions"]) == 2
    assert "kahdessa viikossa" in out["answer"]
    missing = details("QA-999", fake)
    assert missing["status"] == "error" and missing["error_code"] == "ENTRY_NOT_FOUND"


def test_get_entry_in_neither_place_has_text_available_false():
    out = details("QA-078", ModeWxo(faq_files=["QA-078_v1.csv"]))
    assert out["status"] == "found" and out["text_available"] is False
    assert out["question"] == "" and out["answer"] == "" and out["paraphrases"] == []


def test_get_entry_with_an_unreadable_store_uses_the_seed_and_says_so():
    out = details("QA-013", ModeWxo(faq_files=SEED_FILES, store_status_http=500))
    assert out["status"] == "found" and out["text_available"] is True
    assert "could not be read" in out["note"]


def test_get_entry_with_an_unreadable_kb_falls_back_to_the_seed_and_never_raises():
    class Down(ModeWxo):
        def __call__(self, method, url, headers, body):
            if url.endswith("/identity/token"):
                return 401, "no"
            return super().__call__(method, url, headers, body)

    out = details("QA-013", Down())
    assert out["status"] == "found" and out["question"] == "Paljonko kirjastokortti maksaa?"
    assert "AUTH_FAILED" in out["note"]
    unknown = details("QA-999", Down())
    assert unknown["status"] == "error" and unknown["error_code"] == "AUTH_FAILED"
    assert "key-secret" not in json.dumps([out, unknown])


def test_the_get_tool_returns_the_same_as_get_entry_details(monkeypatch):
    fake = ModeWxo(faq_files=[*SEED_FILES, "QA-077_v1.csv"],
                   store_files=storecodec.encode_ent(live_entry()))
    monkeypatch.setattr(cqa_writer.connections, "key_value",
                        lambda app_id: {"api_key": "k", "url": API})
    real = cqa_writer.get_entry_details
    monkeypatch.setattr(cqa_writer, "get_entry_details", lambda *a, **k: real(*a, http=fake, **k))
    out = json.loads(cqa_writer.cqa_get_kb_entry.fn("QA-077"))
    assert out["answer"].startswith("Koira saa olla")


# ---------------------------------------------------------------------------
# Worst case for the mirror (numbers quoted in the plan)
# ---------------------------------------------------------------------------
def test_every_in_code_entry_fits_in_one_shard():
    for e in entries_data.ENTRIES:
        assert len(storecodec.encode_ent(e)) == 1


def test_the_codec_still_refuses_an_oversize_entry_that_bypassed_validate():
    """validate caps the total at 2500 characters; the codec refuses on its own as a backstop."""
    rnd = random.Random(5)
    cjk = "".join(chr(rnd.randrange(0x4E00, 0x9FA5)) for _ in range(2000))
    n = {**normalized(), "question": cjk, "answer": cjk[::-1], "source": cjk[500:] + cjk[:500]}
    with pytest.raises(ValueError, match="shards"):
        storecodec.encode_ent(n)
