"""Tests for resolving a gap when an entry is published (cqa_write_kb_entry gap_id, publish flow).

Run with:  pytest tests/test_citizen_qa_resolve.py -v

Offline only: the WXO REST API is replaced by a fake with two knowledge bases (the entry KB and
the store KB). Nothing is read from env.cfg and nothing logs in. The flow cannot be built without
a logged-in instance, so its scripts and schema are read from the source with `ast` and the
scripts are run against a small stand-in for the flow object.
"""

from __future__ import annotations

import ast
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from tools.citizen_qa import storeclient as cq_store  # noqa: E402
from tools.citizen_qa_writer import citizen_qa_writer as cqa_writer  # noqa: E402
from tools.citizen_qa_writer import kbclient  # noqa: E402

from test_citizen_qa_tools import good  # noqa: E402, I001

WHEN = datetime(2026, 12, 3, 9, 0, 0, tzinfo=UTC)
API = "https://x/instances/1"
FLOW_FILE = _REPO_ROOT / "flows" / "citizen_qa" / "cqa_publish_entry.py"


class TwoKbWxo:
    """Fake of the IAM endpoint and a WXO instance with the entry KB and the store KB."""

    def __init__(self, faq_files=(), store_files=(), store_name="cqa_store", with_store=True,
                 store_put_status=200):
        self.files = {"kb-faq": list(faq_files), "kb-store": list(store_files)}
        self.names = {"kb-faq": "cqa_city_faq", "kb-store": store_name}
        self.with_store = with_store
        self.store_put_status = store_put_status
        self.calls = []

    def _kb_ids(self):
        return ["kb-faq", "kb-store"] if self.with_store else ["kb-faq"]

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        if url.endswith("/identity/token"):
            return 200, json.dumps({"access_token": "tok"})
        if url.endswith("/knowledge-bases"):
            return 200, json.dumps([{"id": i, "name": self.names[i]} for i in self._kb_ids()])
        kb_id = url.split("/knowledge-bases/")[1].split("/")[0]
        if url.endswith("/status"):
            docs = [{"id": f"d{i}", "metadata": {"original_file_name": n}}
                    for i, n in enumerate(self.files[kb_id])]
            return 200, json.dumps({"built_in_index_status": "ready", "ready": True,
                                    "documents": docs})
        if method == "PUT" and url.endswith("/documents"):
            if kb_id == "kb-store" and self.store_put_status != 200:
                return self.store_put_status, "boom"
            text = body.decode("utf-8")
            self.files[kb_id].append(text.split('filename="')[1].split('"')[0])
            return 200, json.dumps({"knowledge_base": kb_id, "documents": ["new"]})
        return 404, ""

    def store_calls(self):
        return [c for c in self.calls if "kb-store" in c[1]]


def run(fake, gap_id="", fields=None, store_kb="cqa_store"):
    kw = {"gap_id": gap_id, "store_kb": store_kb} if gap_id else {}
    return cqa_writer.write_entry(fields or good(), "key-secret", API, http=fake,
                                  sleep=lambda s: None, **kw)


def open_store(fake):
    return cq_store.Store.open("key-secret", API, http=fake, sleep=lambda s: None)


def open_gap_ids(fake):
    rows, ok = cq_store.merged_gaps(open_store(fake), limit=50)
    assert ok
    return {r["gap_id"] for r in rows}


# ---------------------------------------------------------------------------
# Repo convention: the writer package carries copies of the store modules
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", [
    "kbclient.py", "entry.py", "storecodec.py", "storeclient.py",
    "data/unanswered.py", "data/entries.py",
])
def test_writer_package_copies_match_the_citizen_qa_originals(name):
    a = (_REPO_ROOT / "tools" / "citizen_qa" / name).read_bytes()
    b = (_REPO_ROOT / "tools" / "citizen_qa_writer" / name).read_bytes()
    assert a == b


# ---------------------------------------------------------------------------
# Entry stored, then the gap is resolved
# ---------------------------------------------------------------------------
def test_entry_stored_then_live_gap_is_resolved_and_leaves_the_open_list():
    fake = TwoKbWxo()
    logged = cq_store.record_gap(open_store(fake), "city", "en",
                                 "Can I park a caravan on the street overnight", when=WHEN)
    gap = logged["gap_id"]
    assert gap in open_gap_ids(fake)

    out = run(fake, gap)
    assert out["status"] == "stored" and out["stored"] is True
    assert out["gap_id"] == gap and out["gap_resolved"] is True
    assert "gap_error_code" not in out and gap in out["gap_note"]
    assert fake.files["kb-faq"] == ["QA-019_v1.csv"]
    assert f"RES_{gap}_QA-019_v1.txt" in fake.files["kb-store"]
    assert gap not in open_gap_ids(fake)


def test_entry_stored_then_baseline_gap_is_resolved_and_hidden_from_the_merged_listing():
    fake = TwoKbWxo()
    assert "U-002" in open_gap_ids(fake)
    out = run(fake, "U-002", good(entry_id="QA-016"))
    assert out["status"] == "stored" and out["gap_resolved"] is True and out["gap_id"] == "U-002"
    assert "RES_U-002_QA-016_v1.txt" in fake.files["kb-store"]
    ids = open_gap_ids(fake)
    assert "U-002" not in ids and {"U-001", "U-003", "U-004", "U-005"} <= ids


def test_gap_id_is_trimmed_and_upper_cased():
    fake = TwoKbWxo()
    out = run(fake, " u-004 ")
    assert out["gap_id"] == "U-004" and out["gap_resolved"] is True


def test_resolving_the_same_gap_twice_is_idempotent():
    fake = TwoKbWxo(store_files=["RES_U-001_QA-019_v1.txt"])
    out = run(fake, "U-001")
    assert out["gap_resolved"] is True and "already closed" in out["gap_note"]
    res = [n for n in fake.files["kb-store"] if n.startswith("RES_")]
    assert res == ["RES_U-001_QA-019_v1.txt"]


def test_store_kb_override_is_used():
    # the default name is not found when the store has another name
    assert run(TwoKbWxo(store_name="cqa_store_eval"), "U-003")["gap_resolved"] is False
    fake = TwoKbWxo(store_name="cqa_store_eval")
    out = run(fake, "U-003", store_kb="cqa_store_eval")
    assert out["gap_resolved"] is True
    assert "RES_U-003_QA-019_v1.txt" in fake.files["kb-store"]


# ---------------------------------------------------------------------------
# Entry stored, RES write fails: the entry stays published
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("fake", [
    TwoKbWxo(store_put_status=500),   # the write is refused (after the one retry)
    TwoKbWxo(with_store=False),       # cqa_store does not exist
])
def test_entry_stays_published_when_the_res_write_fails(fake):
    out = run(fake, "U-002")
    assert out["status"] == "stored" and out["stored"] is True
    assert fake.files["kb-faq"] == ["QA-019_v1.csv"]
    assert out["gap_id"] == "U-002" and out["gap_resolved"] is False
    assert out["gap_error_code"] in {"WRITE_FAILED", "KB_NOT_FOUND"}
    assert "could not be marked as resolved" in out["gap_note"]
    assert "key-secret" not in json.dumps(out)


def test_res_failure_never_raises_even_on_unexpected_errors(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(cqa_writer.storeclient, "record_resolved", boom)
    out = run(TwoKbWxo(), "U-002")
    assert out["stored"] is True and out["gap_resolved"] is False
    assert out["gap_error_code"] == "UNEXPECTED"


def test_unreachable_store_auth_failure_is_reported_without_raising(monkeypatch):
    def refuse(*a, **k):
        raise kbclient.KbError("NETWORK", "Could not reach the WXO API: URLError.")

    monkeypatch.setattr(cqa_writer.storeclient.Store, "open", refuse)
    out = run(TwoKbWxo(), "L-ABCDEF")
    assert out["stored"] is True and out["gap_resolved"] is False
    assert out["gap_error_code"] == "NETWORK"


# ---------------------------------------------------------------------------
# No gap id: exactly as before
# ---------------------------------------------------------------------------
def test_without_gap_id_the_result_has_the_mirror_fields_and_no_gap_fields():
    fake = TwoKbWxo()
    out = run(fake)
    assert list(out) == ["status", "stored", "file_name", "reference", "entry_status",
                         "effective_date", "index_status", "note", "mirror_written",
                         "mirror_shards"]
    assert out["note"] == "The document is stored."
    assert out["mirror_written"] is True and out["mirror_shards"] == 1
    assert [n for n in fake.files["kb-store"] if not n.startswith("ENT_")] == []


@pytest.mark.parametrize("empty", ["", "   ", None])
def test_empty_gap_id_behaves_like_no_gap_id(empty):
    fake = TwoKbWxo()
    out = cqa_writer.write_entry(good(), "key-secret", API, http=fake, sleep=lambda s: None,
                                 gap_id=empty)
    assert "gap_id" not in out
    assert [n for n in fake.files["kb-store"] if not n.startswith("ENT_")] == []


def test_rejected_or_conflicting_entries_never_touch_the_store():
    fake = TwoKbWxo(faq_files=["QA-019_v1.csv"])
    conflict = run(fake, "U-001")  # version 1 again
    assert conflict["error_code"] == "VERSION_CONFLICT" and "gap_id" not in conflict
    invalid = run(fake, "U-001", good(answer=""))
    assert invalid["status"] == "rejected" and "gap_id" not in invalid
    assert fake.store_calls() == []


# ---------------------------------------------------------------------------
# Invalid gap id format
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["X-001", "U-2", "U-0001", "L-12345", "L-GGGGGG", "u 002",
                                 "../U-002", "U-002_QA-001"])
def test_invalid_gap_id_still_stores_the_entry_but_closes_nothing(bad):
    fake = TwoKbWxo()
    out = run(fake, bad)
    assert out["stored"] is True and out["gap_resolved"] is False
    assert out["gap_error_code"] == "INVALID_GAP_ID" and "not valid" in out["gap_note"]
    assert [n for n in fake.files["kb-store"] if not n.startswith("ENT_")] == []


# ---------------------------------------------------------------------------
# Tool wrapper
# ---------------------------------------------------------------------------
def _patch_tool_env(monkeypatch, fake, creds):
    monkeypatch.setattr(cqa_writer.connections, "key_value", lambda app_id: creds)
    real = cqa_writer.write_entry
    monkeypatch.setattr(cqa_writer, "write_entry",
                        lambda *a, **k: real(*a, http=fake, sleep=lambda s: None, **k))


def test_tool_passes_gap_id_and_the_store_kb_setting(monkeypatch):
    fake = TwoKbWxo(store_name="cqa_store_eval")
    _patch_tool_env(monkeypatch, fake, {"api_key": "k", "url": API, "store_kb": "cqa_store_eval"})
    out = json.loads(cqa_writer.cqa_write_kb_entry.fn(**good(), gap_id="U-005"))
    assert out["stored"] is True and out["gap_resolved"] is True
    assert "RES_U-005_QA-019_v1.txt" in fake.files["kb-store"]


def test_tool_without_gap_id_stores_and_mirrors_but_closes_no_gap(monkeypatch):
    fake = TwoKbWxo()
    _patch_tool_env(monkeypatch, fake, {"api_key": "k", "url": API})
    out = json.loads(cqa_writer.cqa_write_kb_entry.fn(**good()))
    assert out["status"] == "stored" and "gap_id" not in out and out["mirror_written"] is True


def test_tool_signature_has_gap_id_as_the_last_optional_argument():
    import inspect

    params = list(inspect.signature(cqa_writer.cqa_write_kb_entry.fn).parameters.values())
    assert params[-1].name == "gap_id" and params[-1].default == ""
    assert [p.name for p in params[:-1]][-2:] == ["replaces", "paraphrases"]


# ---------------------------------------------------------------------------
# Flow: schema, form text and result message (read from the source)
# ---------------------------------------------------------------------------
_TREE = ast.parse(FLOW_FILE.read_text(encoding="utf-8"))


def _entry_args():
    node = next(n for n in _TREE.body if isinstance(n, ast.ClassDef) and n.name == "EntryArgs")
    namespace = {"BaseModel": BaseModel, "Field": Field}
    exec(compile(ast.Module([node], []), str(FLOW_FILE), "exec"), namespace)  # noqa: S102
    return namespace["EntryArgs"]


def _script(name):
    for node in ast.walk(_TREE):
        if isinstance(node, ast.Call):
            kw = {k.arg: k.value for k in node.keywords}
            if isinstance(kw.get("name"), ast.Constant) and kw["name"].value == name \
                    and isinstance(kw.get("script"), ast.Constant):
                return kw["script"].value
    raise AssertionError(f"script {name} not found")


def _run_script(name, inp, nodes=None):
    flow = SimpleNamespace(input=SimpleNamespace(**inp), private=SimpleNamespace(),
                           nodes=nodes or {})
    exec(_script(name), {"flow": flow})  # noqa: S102
    return flow.private


def _flow_input(**over):
    base = dict(entry_id="QA-019", version=1, gap_id="")
    base.update(over)
    return base


def test_flow_schema_form_and_write_mapping_have_no_owner_id():
    model = _entry_args()
    assert "owner_id" not in model.model_fields
    assert "owner_id" not in model.model_json_schema()["properties"]
    assert model(**good()).entry_id == "QA-019"
    source = FLOW_FILE.read_text(encoding="utf-8")
    assert "owner_id" not in source and "owner_display" not in source
    tuples = [n for n in ast.walk(_TREE) if isinstance(n, ast.Tuple)
              and any(isinstance(e, ast.Constant) and e.value == "paraphrases" for e in n.elts)]
    assert "owner_id" not in [e.value for e in tuples[0].elts]


def test_flow_input_schema_accepts_an_optional_gap_id():
    model = _entry_args()
    required = {n for n, f in model.model_fields.items() if f.is_required()}
    assert "gap_id" not in required and model.model_fields["gap_id"].default == ""
    assert model(**good()).gap_id == ""  # existing callers need no change
    assert model(**good(), gap_id="L-A1B2C3").gap_id == "L-A1B2C3"


def test_flow_maps_gap_id_to_the_write_node():
    tuples = [n for n in ast.walk(_TREE) if isinstance(n, ast.Tuple)
              and any(isinstance(e, ast.Constant) and e.value == "paraphrases" for e in n.elts)]
    assert len(tuples) == 1
    assert [e.value for e in tuples[0].elts][-2:] == ["paraphrases", "gap_id"]


def test_form_shows_resolves_only_when_a_gap_id_is_present():
    with_gap = _run_script("init_preview", good(gap_id="U-002"))
    assert with_gap.id_preview == "QA-019   Resolves: U-002"
    for empty in ("", "   "):
        assert _run_script("init_preview", good(gap_id=empty)).id_preview == "QA-019"
    braces = _run_script("init_preview", good(gap_id="{x}"))
    assert "{" not in braces.id_preview and "}" not in braces.id_preview
    source = FLOW_FILE.read_text(encoding="utf-8")
    assert 'name="id_display", label="Entry id", message="{flow.private.id_preview}"' in " ".join(
        source.split())


def _result_message(raw, gap_id=""):
    private = _run_script("write_result", _flow_input(gap_id=gap_id),
                          {"cqa_write_kb_entry": SimpleNamespace(output=raw)})
    return private


def test_result_message_without_gap_id_is_the_old_one_when_the_mirror_worked():
    raw = json.dumps(run(TwoKbWxo()), indent=2)
    private = _result_message(raw)
    assert private.stored == "yes"
    assert private.message == (
        "APPROVED AND STORED. QA-019 version 1 is now in the knowledge base as a new "
        "document. Old versions are kept as an audit trail. The search index can take a short "
        "while before citizens get the new answer. Details: " + raw)


def test_result_message_keeps_the_entry_stored_when_the_mirror_failed():
    raw = json.dumps(run(TwoKbWxo(with_store=False)), indent=2)
    assert '"mirror_written": false' in raw and "mirror_error_code" in raw
    private = _result_message(raw)
    assert private.stored == "yes" and private.message.startswith("APPROVED AND STORED.")
    assert "could not be saved for the entry list" in private.message


def test_result_message_reports_a_closed_gap():
    raw = json.dumps(run(TwoKbWxo(), "U-002"), indent=2)
    private = _result_message(raw, "U-002")
    assert private.stored == "yes"
    assert "The unanswered-question gap U-002 is closed." in private.message


def test_result_message_keeps_the_entry_stored_when_the_gap_could_not_be_closed():
    raw = json.dumps(run(TwoKbWxo(with_store=False), "U-002"), indent=2)
    assert "gap_error_code" in raw  # the word 'error' is in the tail, not in the entry part
    private = _result_message(raw, "U-002")
    assert private.stored == "yes" and private.message.startswith("APPROVED AND STORED.")
    assert "gap U-002 could not be marked as resolved" in private.message


def test_result_message_still_reports_a_failed_entry_write_as_not_stored():
    raw = json.dumps(run(TwoKbWxo(faq_files=["QA-019_v1.csv"]), "U-002"), indent=2)
    private = _result_message(raw, "U-002")
    assert private.stored == "no" and private.message.startswith("APPROVED BUT NOT STORED.")
