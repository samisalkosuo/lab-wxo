"""Tests for the citizen-qa tools (fictional city of Koivuranta).

Run with:  pytest tests/test_citizen_qa_tools.py -v

Offline only: the WXO REST API is replaced by a fake transport, so these tests show that the
write logic is correct, not that the real instance accepts it (that is checked in live scenes).
"""

from __future__ import annotations

import csv
import inspect
import io
import json
import sys
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from tools.citizen_qa import citizen_qa as cqa  # noqa: E402
from tools.citizen_qa import entry as entry_mod  # noqa: E402
from tools.citizen_qa_writer import citizen_qa_writer as cqa_writer  # noqa: E402

SEED_DIR = _REPO_ROOT / "knowledge" / "citizen-qa" / "entries"


def good(**over) -> dict:
    d = dict(entry_id="QA-019", version=1, status="voimassa",
             effective_date="2026-01-01", question="Saako pysäköintikiekkoa käyttää torilla?",
             answer="Torilla saa pysäköidä pysäköintikiekolla enintään kaksi tuntia.",
             source="Pysäköintitaksa 2026, 9 §", replaces="", paraphrases="Torin pysäköinti")
    d.update(over)
    return d


class FakeWxo:
    """Fake of the IAM endpoint and the knowledge-base API. Records every call."""

    def __init__(self, files=(), kb_count=1, put_status=200, token_status=200, ready_after=0):
        self.files = list(files)
        self.kb_count = kb_count
        self.put_status = put_status
        self.token_status = token_status
        self.ready_after = ready_after  # number of status polls that report 'rebuilding'
        self.calls = []
        self.written = {}
        self._rebuilding = 0

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        if url.endswith("/identity/token"):
            return self.token_status, json.dumps({"access_token": "tok"})
        assert headers.get("Authorization") == "Bearer tok"
        if url.endswith("/knowledge-bases"):
            kbs = [{"id": f"kb-{i}", "name": "cqa_city_faq"} for i in range(self.kb_count)]
            return 200, json.dumps(kbs)
        if url.endswith("/status"):
            state = "rebuilding" if self._rebuilding > 0 else "ready"
            self._rebuilding = max(0, self._rebuilding - 1)
            docs = [{"id": f"d{i}", "metadata": {"original_file_name": n}} for i, n in enumerate(self.files)]
            return 200, json.dumps({"built_in_index_status": state, "ready": state == "ready", "documents": docs})
        if method == "PUT" and url.endswith("/documents"):
            if self.put_status != 200:
                return self.put_status, "boom"
            text = body.decode("utf-8")
            name = text.split('filename="')[1].split('"')[0]
            self.written[name] = text.split("\r\n\r\n", 1)[1].rsplit("\r\n--", 1)[0]
            self.files.append(name)
            self._rebuilding = self.ready_after
            return 200, json.dumps({"knowledge_base": "kb-0", "documents": ["new"]})
        return 404, ""


def run(fake, fields=None, wait=30):
    return cqa_writer.write_entry(fields or good(), "key-secret", "https://x/instances/1",
                                  http=fake, sleep=lambda s: None, wait_seconds=wait)


# ---------------------------------------------------------------------------
# write_entry
# ---------------------------------------------------------------------------
def test_new_entry_is_written_as_a_new_file_in_the_validated_format():
    fake = FakeWxo(files=["QA-001_v1.csv"])
    out = run(fake)
    assert out["status"] == "stored" and out["stored"] is True
    assert out["file_name"] == "QA-019_v1.csv" and out["reference"] == "QA-019 v1"
    assert out["index_status"] == "ready"
    assert fake.written["QA-019_v1.csv"] == entry_mod.render(entry_mod.validate(good())["normalized"])
    assert [c[0] for c in fake.calls].count("PUT") == 1  # this fake has no cqa_store: mirror fails
    assert out["mirror_written"] is False and out["mirror_error_code"] == "KB_NOT_FOUND"


def test_next_version_is_accepted_and_skipped_or_repeated_versions_are_refused():
    files = ["QA-019_v1.csv"]
    v2 = good(version=2, replaces="QA-019 v1", answer="Kolme tuntia.", effective_date="2026-06-01")
    assert run(FakeWxo(files=files), v2)["status"] == "stored"
    for bad in (good(version=1), good(version=3, replaces="QA-019 v2")):
        fake = FakeWxo(files=files)
        out = run(fake, bad)
        assert out["status"] == "rejected" and out["error_code"] == "VERSION_CONFLICT"
        assert out["latest_existing_version"] == 1
        assert "PUT" not in [c[0] for c in fake.calls]


def test_version_two_of_an_entry_missing_from_the_kb_is_refused():
    fake = FakeWxo(files=[])
    out = run(fake, good(version=2, replaces="QA-019 v1"))
    assert out["error_code"] == "VERSION_CONFLICT" and out["latest_existing_version"] is None


def test_invalid_entry_is_rejected_before_any_network_call():
    fake = FakeWxo()
    out = run(fake, good(answer=""))
    assert out["status"] == "rejected" and out["error_code"] == "INVALID_ENTRY" and out["problems"]
    assert fake.calls == []


def test_revoking_is_a_new_version_with_status_kumottu():
    fake = FakeWxo(files=["QA-019_v1.csv"])
    out = run(fake, good(version=2, replaces="QA-019 v1", status="kumottu", answer="Kumottu."))
    assert out["status"] == "stored" and out["entry_status"] == "kumottu"
    parsed = entry_mod.parse(fake.written["QA-019_v2.csv"])
    assert parsed["status"] == "kumottu" and parsed["replaces"] == "QA-019 v1"


@pytest.mark.parametrize("fake, code", [
    (FakeWxo(token_status=401), "AUTH_FAILED"),
    (FakeWxo(kb_count=0), "KB_NOT_FOUND"),
    (FakeWxo(kb_count=2), "KB_NOT_FOUND"),
    (FakeWxo(put_status=500), "WRITE_FAILED"),
])
def test_api_failures_are_reported_and_nothing_is_claimed_stored(fake, code):
    out = run(fake)
    assert out["status"] == "error" and out["stored"] is False and out["error_code"] == code


def test_slow_index_is_reported_honestly_not_as_ready():
    out = run(FakeWxo(ready_after=99), wait=10)
    assert out["status"] == "stored" and out["index_status"] == "rebuilding"
    assert "still 'rebuilding'" in out["note"]


def test_secrets_never_appear_in_results():
    fake = FakeWxo(token_status=401)
    assert "key-secret" not in json.dumps(run(fake))
    assert "key-secret" not in json.dumps(run(FakeWxo()))


# ---------------------------------------------------------------------------
# list_entries (cqa_list_kb_entries)
# ---------------------------------------------------------------------------
SEED_FILES = [p.name for p in sorted(SEED_DIR.glob("*.csv"))]


def list_all(fake=None):
    return cqa_writer.list_entries("key-secret", "https://x/instances/1", http=fake or FakeWxo(files=SEED_FILES))


def test_list_entries_reports_versions_and_next_version_for_the_seed():
    out = list_all()
    by_id = {e["entry_id"]: e for e in out["entries"]}
    assert by_id["QA-006"]["versions"] == [1, 2] and by_id["QA-006"]["next_version"] == 3
    assert by_id["QA-014"]["versions"] == [1, 2]
    assert by_id["QA-007"]["latest_version"] == 1
    assert all(e["entry_id"].startswith("QA-") for e in out["entries"])


def test_list_entries_gives_one_next_free_id():
    out = list_all()
    assert out["next_free_entry_id"] == "QA-019"
    assert len(out["entries"]) == 18  # 20 files: QA-006 and QA-014 have two versions
    assert "topic_filter" not in out


def test_list_entries_ignores_other_files_and_handles_an_empty_kb():
    out = list_all(FakeWxo(files=["seed.txt", "notes.docx", "QA-007_v1.csv", "QA-007_v2.txt",
                                  "QA-PARK-009_v1.csv"]))
    assert [e["entry_id"] for e in out["entries"]] == ["QA-007"]
    assert out["next_free_entry_id"] == "QA-008"
    empty = list_all(FakeWxo(files=[]))
    assert empty["status"] == "none" and empty["next_free_entry_id"] == "QA-001"


def test_list_entries_reports_api_errors_without_secrets():
    out = list_all(FakeWxo(kb_count=0))
    assert out["status"] == "error" and out["error_code"] == "KB_NOT_FOUND"
    assert "key-secret" not in json.dumps(out)


def test_list_tool_has_no_topic_parameter_and_checks_the_connection(monkeypatch):
    assert _params(cqa_writer.cqa_list_kb_entries) == []
    assert "topic" not in _params(cqa_writer.cqa_write_kb_entry)
    monkeypatch.setattr(cqa_writer, "_kb_credentials", lambda: None)
    assert json.loads(cqa_writer.cqa_list_kb_entries.fn())["error_code"] == "CONNECTION_MISSING"


def test_list_tool_does_not_write(monkeypatch):
    fake = FakeWxo(files=SEED_FILES)
    monkeypatch.setattr(cqa_writer, "_kb_credentials", lambda: ("k", "https://x/instances/1", ""))
    real = cqa_writer.list_entries
    monkeypatch.setattr(cqa_writer, "list_entries", lambda *a, **k: real(*a, http=fake, **k))
    out = json.loads(cqa_writer.cqa_list_kb_entries.fn())
    assert out["status"] == "found" and out["next_free_entry_id"] == "QA-019"
    assert "PUT" not in [c[0] for c in fake.calls]


def test_list_entries_includes_questions_answers_and_all_version_details():
    out = list_all()
    by_id = {e["entry_id"]: e for e in out["entries"]}
    assert by_id["QA-001"]["question"] == "Paljonko asukaspysäköintilupa maksaa?"
    assert "30 euroa kuukaudessa" in by_id["QA-001"]["answer"]
    assert by_id["QA-001"]["status"] == "voimassa"
    assert by_id["QA-001"]["effective_date"] == "2025-01-01"

    # QA-006 has version 2 as latest
    assert by_id["QA-006"]["latest_version"] == 2
    assert "1.3.2026 alkaen kerran kahdessa viikossa" in by_id["QA-006"]["answer"]
    assert len(by_id["QA-006"]["all_versions"]) == 2
    assert by_id["QA-006"]["all_versions"][0]["version"] == 1
    assert "neljässä viikossa" in by_id["QA-006"]["all_versions"][0]["answer"]

    # QA-014 has version 2 revoked (kumottu)
    assert by_id["QA-014"]["latest_version"] == 2
    assert by_id["QA-014"]["status"] == "kumottu"


def test_get_kb_entry_tool(monkeypatch):
    fake = FakeWxo(files=SEED_FILES)
    monkeypatch.setattr(cqa_writer, "_kb_credentials", lambda: ("k", "https://x/instances/1", ""))
    real = cqa_writer.get_entry_details
    monkeypatch.setattr(cqa_writer, "get_entry_details", lambda *a, **k: real(*a, http=fake, **k))
    out = json.loads(cqa_writer.cqa_get_kb_entry.fn("QA-013"))
    assert out["status"] == "found"
    assert out["entry_id"] == "QA-013"
    assert out["question"] == "Paljonko kirjastokortti maksaa?"
    assert "maksuton Koivurannan asukkaille" in out["answer"]

    not_found = json.loads(cqa_writer.cqa_get_kb_entry.fn("QA-999"))
    assert not_found["status"] == "error"
    assert not_found["error_code"] == "ENTRY_NOT_FOUND"


def test_entry_parse_function():
    seed_file = SEED_DIR / "QA-001_v1.csv"
    parsed = entry_mod.parse(seed_file.read_text(encoding="utf-8"))
    assert parsed["entry_id"] == "QA-001"
    assert parsed["version"] == 1
    assert parsed["status"] == "voimassa"
    assert parsed["effective_date"] == "2025-01-01"
    assert parsed["question"] == "Paljonko asukaspysäköintilupa maksaa?"
    assert "30 euroa" in parsed["answer"]
    assert "Koivurannan kaupungin pysäköintitaksa 2025" in parsed["source"]
    assert len(parsed["paraphrases"]) == 3


def test_newly_written_entry_is_registered_and_returned_in_list_and_get():
    fake = FakeWxo(files=list(SEED_FILES))
    new_entry_fields = {
        "entry_id": "QA-025",
        "version": 1,
        "status": "voimassa",
        "effective_date": "2026-12-04",
        "question": "Mistä saa nuorisotilan avaimet?",
        "paraphrases": "Nuorisotilan varaus; Avainten nouto",
        "answer": "Nuorisotilan avaimet noudetaan kaupungintalon infopisteeltä.",
        "source": "Nuorisopalveluiden ohje 2026, 1 §",
    }
    write_res = cqa_writer.write_entry(new_entry_fields, "k", "https://x/instances/1", http=fake, sleep=lambda s: None)
    assert write_res["status"] == "stored"
    assert "QA-025_v1.csv" in fake.files

    # Now list_entries sees QA-025 and returns its question/answer
    out = cqa_writer.list_entries("k", "https://x/instances/1", http=fake)
    by_id = {e["entry_id"]: e for e in out["entries"]}
    assert "QA-025" in by_id
    assert by_id["QA-025"]["question"] == "Mistä saa nuorisotilan avaimet?"
    assert "infopisteeltä" in by_id["QA-025"]["answer"]
    assert by_id["QA-025"]["latest_version"] == 1

    # And get_kb_entry also returns QA-025
    get_res = cqa_writer.entries_data.get_entry("QA-025")
    assert get_res is not None
    assert get_res["question"] == "Mistä saa nuorisotilan avaimet?"


# ---------------------------------------------------------------------------
# tool wrapper
# ---------------------------------------------------------------------------
def test_tool_without_connection_returns_structured_error(monkeypatch):
    def boom(app_id):
        raise RuntimeError("no connection")

    monkeypatch.setattr(cqa_writer.connections, "key_value", boom)
    out = json.loads(cqa_writer.cqa_write_kb_entry.fn(**good()))
    assert out["status"] == "error" and out["error_code"] == "CONNECTION_MISSING"


def test_tool_uses_connection_credentials(monkeypatch):
    seen = {}

    def fake_write(fields, api_key, base_url, iam_url=""):
        seen.update(api_key=api_key, base_url=base_url, iam_url=iam_url)
        return {"status": "stored"}

    monkeypatch.setattr(cqa_writer.connections, "key_value", lambda app_id: {"api_key": "k", "url": "https://u"})
    monkeypatch.setattr(cqa_writer, "write_entry", fake_write)
    assert json.loads(cqa_writer.cqa_write_kb_entry.fn(**good()))["status"] == "stored"
    assert seen == {"api_key": "k", "base_url": "https://u", "iam_url": ""}


# ---------------------------------------------------------------------------
# entry validation without topic and city ownership
# ---------------------------------------------------------------------------
def good_entry(**over) -> dict:
    d = dict(entry_id="QA-001", version=1, status="voimassa",
             effective_date="2026-01-01", question="Saako pysäköintikiekkoa käyttää torilla?",
             answer="Torilla saa pysäköidä pysäköintikiekolla enintään kaksi tuntia.",
             source="Pysäköintitaksa 2026, 9 §", replaces="", paraphrases="Torin pysäköinti")
    d.update(over)
    return d


def _entry_problem_codes(**over):
    return {p["code"] for p in entry_mod.validate(good_entry(**over))["problems"]}


def test_entry_validation_id_format_and_no_topic():
    assert "BAD_ENTRY_ID" in _entry_problem_codes(entry_id="QA-PARK-001")
    assert "BAD_ENTRY_ID" in _entry_problem_codes(entry_id="PARK-001")
    assert "BAD_ENTRY_ID" in _entry_problem_codes(entry_id="QA-1")
    assert _entry_problem_codes(entry_id="QA-001") == set()
    # topic field is ignored and does not cause problems
    assert _entry_problem_codes(topic="MOON") == set()


def test_validation_has_no_owner_or_authority_rule_and_ignores_an_old_owner_id():
    assert entry_mod.validate(good_entry())["problems"] == []
    # extra key is ignored
    assert entry_mod.validate(good_entry(owner_id="O-106"))["problems"] == []
    normalized = entry_mod.validate(good_entry())["normalized"]
    assert not [k for k in normalized if k.startswith("owner")]
    assert "topic" not in normalized


def test_entry_text_owner_column_is_the_city_without_id_or_unit():
    text = entry_mod.render(entry_mod.validate(good_entry())["normalized"])
    rows = list(csv.DictReader(io.StringIO(text)))
    assert {r["Owner"] for r in rows} == {"Koivurannan kaupunki"}
    assert "O-1" not in text
    assert "Aihe" not in text.splitlines()[0]
    assert entry_mod.OWNER == "Koivurannan kaupunki"


def test_written_document_carries_the_city_owner_column():
    fake = FakeWxo(files=[])
    out = run(fake)
    assert out["status"] == "stored"
    parsed = entry_mod.parse(fake.written["QA-019_v1.csv"])
    assert parsed["owner"] == "Koivurannan kaupunki"


def _params(tool):
    return list(inspect.signature(getattr(tool, "fn", tool)).parameters)


def test_tool_schemas_have_no_owner_id_or_topic():
    assert "owner_id" not in _params(cqa.cqa_validate_entry)
    assert "topic" not in _params(cqa.cqa_validate_entry)
    assert "topic_hint" not in _params(cqa.cqa_log_unanswered_question)
    assert "neutral_restatement" not in _params(cqa.cqa_log_unanswered_question)
    assert "original_question" in _params(cqa.cqa_log_unanswered_question)
    assert "category" in _params(cqa.cqa_log_unanswered_question)
    assert "topic" not in _params(cqa.cqa_list_unanswered_questions)
    assert "category" in _params(cqa.cqa_list_unanswered_questions)
    assert "topic_hint" not in _params(cqa.cqa_create_handoff_case)
    assert hasattr(cqa, "cqa_manage_unanswered_question")
    assert _params(cqa.cqa_manage_unanswered_question) == ["gap_id", "action"]
    out = json.loads(cqa.cqa_validate_entry.fn(**good_entry()))
    assert out["valid"] is True
    assert out["file_name"] == "QA-001_v1.csv"
    assert out["document_text"] == entry_mod.render(entry_mod.validate(good_entry())["normalized"])
    assert out["document_text"].splitlines()[0] == ",".join(entry_mod.COLUMNS)
    assert "Koivurannan kaupunki" in out["document_text"]
    assert json.loads(cqa.cqa_validate_entry.fn(**good_entry(entry_id="INVALID")))["valid"] is False


def test_authority_tool_and_officials_data_are_removed():
    assert not hasattr(cqa, "cqa_check_official_authority")
    assert not hasattr(cqa, "officials") and not hasattr(entry_mod, "officials")
    for pkg in ("citizen_qa", "citizen_qa_writer"):
        assert not (_REPO_ROOT / "tools" / pkg / "data" / "officials.py").exists()


def test_scenario_manifest_and_maintainer_no_longer_list_the_authority_tool():
    manifest = _REPO_ROOT / "scenarios" / "citizen-qa" / "scenario.yaml"
    scenario = yaml.safe_load(manifest.read_text("utf-8"))
    for package in scenario["tools"]:
        assert "cqa_check_official_authority" not in package.get("names", [])
        assert "cqa_check_official_authority" not in package.get("attached", [])
    package = next(p for p in scenario["tools"] if p["path"] == "tools/citizen_qa")
    assert {"cqa_list_unanswered_questions", "cqa_validate_entry"} <= set(package["attached"])
    agent = yaml.safe_load(
        (_REPO_ROOT / "agents/citizen-qa-maintainer/agent.yaml").read_text("utf-8"))
    assert "cqa_check_official_authority" not in agent["tools"]
    assert "cqa_check_official_authority" not in agent["instructions"]
    assert "owner_id" not in agent["instructions"]


# ---------------------------------------------------------------------------
# seed knowledge base
# ---------------------------------------------------------------------------
def test_every_seed_file_matches_the_name_and_format_the_tools_produce():
    files = sorted(SEED_DIR.glob("*.csv"))
    assert len(files) == 20
    assert not list(SEED_DIR.glob("*.txt"))
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "\r" not in text
        stem_id, _, v = path.stem.rpartition("_v")
        parsed = entry_mod.parse(text)
        assert parsed["entry_id"] == stem_id and parsed["version"] == int(v)
        assert entry_mod.filename(stem_id, int(v)) == path.name
