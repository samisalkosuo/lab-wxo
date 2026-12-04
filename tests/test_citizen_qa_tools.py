"""Tests for the citizen-qa tools (fictional city of Koivuranta).

Run with:  pytest tests/test_citizen_qa_tools.py -v

Offline only: the WXO REST API is replaced by a fake transport, so these tests show that the
write logic is correct, not that the real instance accepts it (that is checked in live scenes).
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from tools.citizen_qa import entry as entry_mod  # noqa: E402
from tools.citizen_qa_writer import kbclient  # noqa: E402
from tools.citizen_qa import citizen_qa as cqa  # noqa: E402
from tools.citizen_qa_writer import citizen_qa_writer as cqa_writer  # noqa: E402

SEED_DIR = _REPO_ROOT / "knowledge" / "citizen-qa" / "entries"


def good(**over) -> dict:
    d = dict(entry_id="QA-PARK-006", version=1, topic="PARK", status="voimassa",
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
    fake = FakeWxo(files=["QA-PARK-001_v1.txt"])
    out = run(fake)
    assert out["status"] == "stored" and out["stored"] is True
    assert out["file_name"] == "QA-PARK-006_v1.txt" and out["reference"] == "QA-PARK-006 v1"
    assert out["index_status"] == "ready"
    assert fake.written["QA-PARK-006_v1.txt"] == entry_mod.render(entry_mod.validate(good())["normalized"])
    assert [c[0] for c in fake.calls].count("PUT") == 1


def test_next_version_is_accepted_and_skipped_or_repeated_versions_are_refused():
    files = ["QA-PARK-006_v1.txt"]
    v2 = good(version=2, replaces="QA-PARK-006 v1", answer="Kolme tuntia.", effective_date="2026-06-01")
    assert run(FakeWxo(files=files), v2)["status"] == "stored"
    for bad in (good(version=1), good(version=3, replaces="QA-PARK-006 v2")):
        fake = FakeWxo(files=files)
        out = run(fake, bad)
        assert out["status"] == "rejected" and out["error_code"] == "VERSION_CONFLICT"
        assert out["latest_existing_version"] == 1
        assert "PUT" not in [c[0] for c in fake.calls]


def test_version_two_of_an_entry_missing_from_the_kb_is_refused():
    fake = FakeWxo(files=[])
    out = run(fake, good(version=2, replaces="QA-PARK-006 v1"))
    assert out["error_code"] == "VERSION_CONFLICT" and out["latest_existing_version"] is None


def test_invalid_entry_is_rejected_before_any_network_call():
    fake = FakeWxo()
    out = run(fake, good(topic="MOON"))
    assert out["status"] == "rejected" and out["error_code"] == "INVALID_ENTRY" and out["problems"]
    assert fake.calls == []


def test_revoking_is_a_new_version_with_status_kumottu():
    fake = FakeWxo(files=["QA-PARK-006_v1.txt"])
    out = run(fake, good(version=2, replaces="QA-PARK-006 v1", status="kumottu", answer="Kumottu."))
    assert out["status"] == "stored" and out["entry_status"] == "kumottu"
    assert "Tila: kumottu" in fake.written["QA-PARK-006_v2.txt"]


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
SEED_FILES = [p.name for p in sorted(SEED_DIR.glob("*.txt"))]


def list_all(topic="", fake=None):
    return cqa_writer.list_entries(topic, "key-secret", "https://x/instances/1", http=fake or FakeWxo(files=SEED_FILES))


def test_list_entries_reports_versions_and_next_version_for_the_seed():
    out = list_all("WASTE")
    by_id = {e["entry_id"]: e for e in out["entries"]}
    assert by_id["QA-WASTE-001"]["versions"] == [1, 2] and by_id["QA-WASTE-001"]["next_version"] == 3
    assert by_id["QA-WASTE-002"]["latest_version"] == 1
    assert out["next_free_entry_id"] == {"WASTE": "QA-WASTE-004"}
    assert all(e["entry_id"].startswith("QA-WASTE-") for e in out["entries"])


def test_list_entries_all_topics_gives_a_next_free_id_per_topic():
    out = list_all("")
    assert out["next_free_entry_id"] == {
        "PARK": "QA-PARK-006", "WASTE": "QA-WASTE-004", "DAYCARE": "QA-DAYCARE-005",
        "BUILD": "QA-BUILD-003", "LEISURE": "QA-LEISURE-005"}
    assert len(out["entries"]) == 18  # 20 files: WASTE-001 and LEISURE-002 have two versions


def test_list_entries_ignores_other_files_and_handles_an_empty_kb():
    out = list_all("PARK", FakeWxo(files=["seed.txt", "notes.docx", "QA-PARK-007_v1.txt"]))
    assert [e["entry_id"] for e in out["entries"]] == ["QA-PARK-007"]
    assert out["next_free_entry_id"] == {"PARK": "QA-PARK-008"}
    empty = list_all("PARK", FakeWxo(files=[]))
    assert empty["status"] == "none" and empty["next_free_entry_id"] == {"PARK": "QA-PARK-001"}


def test_list_entries_reports_api_errors_without_secrets():
    out = list_all("", FakeWxo(kb_count=0))
    assert out["status"] == "error" and out["error_code"] == "KB_NOT_FOUND"
    assert "key-secret" not in json.dumps(out)


def test_list_tool_validates_topic_and_connection(monkeypatch):
    bad = json.loads(cqa_writer.cqa_list_kb_entries.fn(topic="NOPE"))
    assert bad["error_code"] == "UNKNOWN_TOPIC"
    monkeypatch.setattr(cqa_writer, "_kb_credentials", lambda: None)
    assert json.loads(cqa_writer.cqa_list_kb_entries.fn(topic="PARK"))["error_code"] == "CONNECTION_MISSING"


def test_list_tool_does_not_write(monkeypatch):
    fake = FakeWxo(files=SEED_FILES)
    monkeypatch.setattr(cqa_writer, "_kb_credentials", lambda: ("k", "https://x/instances/1", ""))
    real = cqa_writer.list_entries
    monkeypatch.setattr(cqa_writer, "list_entries", lambda topic, *a: real(topic, *a, http=fake))
    assert json.loads(cqa_writer.cqa_list_kb_entries.fn(topic="LEISURE"))["status"] == "found"
    assert "PUT" not in [c[0] for c in fake.calls]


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
# no named officials: the owner is the city, the topic is still validated
# ---------------------------------------------------------------------------
def _problem_codes(**over):
    return {p["code"] for p in entry_mod.validate(good(**over))["problems"]}


def test_topic_is_still_validated():
    assert "UNKNOWN_TOPIC" in _problem_codes(topic="MOON")
    assert "UNKNOWN_TOPIC" in _problem_codes(topic="")
    assert "TOPIC_MISMATCH" in _problem_codes(topic="WASTE")  # entry id is QA-PARK-006
    assert _problem_codes() == set()


def test_validation_has_no_owner_or_authority_rule_and_ignores_an_old_owner_id():
    assert entry_mod.validate(good())["problems"] == []
    assert entry_mod.validate(good(owner_id="O-106"))["problems"] == []  # extra key is ignored
    for code in ("UNKNOWN_OFFICIAL", "NOT_AUTHORISED"):
        assert code not in _problem_codes(topic="LEISURE", entry_id="QA-LEISURE-005")
    normalized = entry_mod.validate(good())["normalized"]
    assert not [k for k in normalized if k.startswith("owner")]


def test_entry_text_owner_line_is_the_city_without_id_or_unit():
    text = entry_mod.render(entry_mod.validate(good())["normalized"])
    assert "Vastuuhenkilö: Koivurannan kaupunki\n" in text
    owner_line = next(line for line in text.splitlines() if line.startswith("Vastuuhenkilö:"))
    assert owner_line == "Vastuuhenkilö: Koivurannan kaupunki"
    assert "O-1" not in text and "(" not in owner_line
    assert entry_mod.OWNER == "Koivurannan kaupunki"


def test_written_document_carries_the_city_owner_line():
    fake = FakeWxo(files=[])
    out = run(fake)
    assert out["status"] == "stored"
    assert "Vastuuhenkilö: Koivurannan kaupunki\n" in fake.written["QA-PARK-006_v1.txt"]


def _params(tool):
    return list(inspect.signature(getattr(tool, "fn", tool)).parameters)


def test_tool_schemas_have_no_owner_id():
    assert "owner_id" not in _params(cqa.cqa_validate_entry)
    assert "owner_id" not in _params(cqa_writer.cqa_write_kb_entry)
    assert _params(cqa_writer.cqa_write_kb_entry)[-1] == "gap_id"  # the optional gap id stays last
    out = json.loads(cqa.cqa_validate_entry.fn(**good()))
    assert out["valid"] is True
    assert "Vastuuhenkilö: Koivurannan kaupunki" in out["document_text"]
    assert json.loads(cqa.cqa_validate_entry.fn(**good(topic="MOON")))["valid"] is False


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
    files = sorted(SEED_DIR.glob("*.txt"))
    assert len(files) == 20
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "\r" not in text
        stem_id, _, v = path.stem.rpartition("_v")
        assert f"Tunnus: {stem_id}" in text and f"Versio: {v}" in text
        assert entry_mod.filename(stem_id, int(v)) == path.name
