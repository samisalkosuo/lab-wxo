"""Citizen QA knowledge base management tools for watsonx Orchestrate (fictional city of Koivuranta).

Tools connecting to the live cqa_city_faq knowledge base via cqa_kb_writer connection:
  cqa_list_kb_entries  (read: lists entry ids and versions from KB file names)
  cqa_get_kb_entry     (read: one entry with all its versions)
  cqa_write_kb_entry   (write: real write to KB, called only by cqa_publish_entry flow)

A KB document cannot be read back, so the question and answer text of an entry comes from the
built-in seed (data/entries.py) first and otherwise from the ENT mirror that write_entry stores in
cqa_store (see storecodec.encode_ent). A version found in neither place is listed with
text_available false and empty text.

Tool names are prefixed cqa_ to keep them unique across the WXO instance.
"""

import json
import re
from typing import Optional

from ibm_watsonx_orchestrate.agent_builder.connections import ConnectionType
from ibm_watsonx_orchestrate.agent_builder.tools import tool
from ibm_watsonx_orchestrate.run import connections

try:
    from . import entry as entry_mod
    from . import kbclient
    from . import storeclient
    from . import storecodec
    from .data import entries as entries_data
except ImportError:
    import entry as entry_mod
    import kbclient
    import storeclient
    import storecodec
    try:
        from data import entries as entries_data
    except ImportError:
        import entries as entries_data

KB_NAME = "cqa_city_faq"
KB_APP_ID = "cqa_kb_writer"  # key_value connection: api_key, url, optional iam_url and store_kb
# Closing a gap or mirroring an entry writes files to cqa_store, a different knowledge base from
# cqa_city_faq, so the wait for the entry's own rebuild does not cover it. Store.add waits at most
# this many seconds for the cqa_store index before each write and, after one failed write, once
# more (2 x 15 s at most per file). The RES write does not wait for the rebuild that it starts;
# the ENT mirror waits for it once, after its last shard (Store.await_index). A one-shard mirror
# adds about 5 s in the normal case; every further shard adds about one index rebuild.
RES_WAIT_SECONDS = 15
_GAP_ID_RE = re.compile(r"U-\d{3}|L-[0-9A-F]{6}")

_CHAR_CAP = 60000  # maximum characters returned in any tool output


def _error(code: str, message: str, hint: str) -> str:
    return json.dumps({"status": "error", "error_code": code, "message": message, "hint": hint},
                      indent=2, ensure_ascii=False)


def _cap(text: str) -> str:
    if len(text) <= _CHAR_CAP:
        return text
    return text[:_CHAR_CAP] + f"\n[... truncated to {_CHAR_CAP} characters]"


def _kb_credentials():
    """(api_key, base_url, iam_url) from the cqa_kb_writer connection, or None if unusable."""
    try:
        creds = connections.key_value(KB_APP_ID)
        api_key, base_url, iam_url = creds.get("api_key"), creds.get("url"), creds.get("iam_url") or ""
    except Exception:  # the connection is missing or not configured for this environment
        return None
    return (api_key, base_url, iam_url) if api_key and base_url else None


_ENTRY_FILE_RE = re.compile(r"^(QA-(\d{3}))_v(\d+)\.csv$")
_TEXT_KEYS = ("status", "effective_date", "question", "paraphrases", "answer", "source", "replaces")
_LIST_NOTE = ("Lists all knowledge base entries with questions, answers, versions, status, and "
              "effective dates.")


def _client(api_key: str, base_url: str, iam_url: str, http) -> "kbclient.KbClient":
    """Token and KB client. Raises KbError."""
    kw = {} if http is None else {"http": http}
    return kbclient.KbClient(base_url, kbclient.get_token(api_key, iam_url, **kw), **kw)


def _store_entries(client: "kbclient.KbClient", store_kb: str) -> tuple[dict, str]:
    """Entries mirrored in the store as ({(entry_id, version): entry}, note). Never raises.

    The note is empty when the store was read, otherwise it says that only the built-in entries
    show their text.
    """
    try:
        store = storeclient.Store(client, client.find_kb_id(store_kb))
        merged = storecodec.merge_entries(store.load())
    except kbclient.KbError as exc:
        return {}, (f"The entry store could not be read ({exc.code}), so only the built-in "
                    "entries show their text; entries published later may have no text here.")
    return {(e["entry_id"], e["version"]): e for e in merged}, ""


def _version_record(entry_id: str, version: int, mirrored: dict) -> dict:
    """One version with its text: the built-in seed first, then the ENT mirror, else empty.

    The record has `text_available` (False when the version is in neither place) and, when the
    text is missing, empty text fields and an empty status.
    """
    info = entries_data.get_entry(entry_id, version) or mirrored.get((entry_id, version))
    if info is None:
        return {"entry_id": entry_id, "version": version, "status": "", "effective_date": "",
                "question": "", "paraphrases": [], "answer": "", "source": "", "replaces": "",
                "text_available": False}
    return {**info, "text_available": True}


def list_entries(api_key: str, base_url: str, iam_url: str = "", http=None,
                 store_kb: str = storeclient.STORE_KB_NAME) -> dict:
    """Entry ids, version numbers, questions, and answers in the knowledge base.

    The versions come from the file names in cqa_city_faq. The text comes from the built-in seed
    first and otherwise from the ENT mirror in the store (a version published live). A version
    in neither place has text_available false and empty text. If the store cannot be read the
    seed alone is used and `note` says so; this never raises.
    """
    try:
        client = _client(api_key, base_url, iam_url, http)
        names = client.file_names(client.find_kb_id(KB_NAME))
    except kbclient.KbError as exc:
        return {"status": "error", "error_code": exc.code, "message": exc.message}
    mirrored, store_note = _store_entries(client, store_kb)
    entries = {}
    for name in names:
        m = _ENTRY_FILE_RE.match(name)
        if m:
            entry_id = m.group(1)
            number = int(m.group(2))
            version = int(m.group(3))
            entries.setdefault(entry_id, {"number": number, "versions": []})
            entries[entry_id]["versions"].append(version)
    rows = []
    for entry_id in sorted(entries):
        e = entries[entry_id]
        versions = sorted(e["versions"])
        latest_ver = versions[-1]
        records = {v: _version_record(entry_id, v, mirrored) for v in versions}
        latest = records[latest_ver]
        rows.append({
            "entry_id": entry_id,
            "versions": versions,
            "latest_version": latest_ver,
            "next_version": latest_ver + 1,
            **{k: latest[k] for k in _TEXT_KEYS},
            "text_available": latest["text_available"],
            "all_versions": [
                {"version": v, **{k: records[v][k] for k in _TEXT_KEYS},
                 "text_available": records[v]["text_available"]} for v in versions],
        })
    numbers = [e["number"] for e in entries.values()]
    next_free = f"QA-{(max(numbers) + 1) if numbers else 1:03d}"
    return {
        "status": "found" if rows else "none",
        "total": len(rows),
        "entries": rows,
        "next_free_entry_id": next_free,
        "note": f"{_LIST_NOTE} {store_note}".strip(),
    }


def get_entry_details(entry_id: str, api_key: str, base_url: str, iam_url: str = "", http=None,
                      store_kb: str = storeclient.STORE_KB_NAME) -> dict:
    """One entry with all its versions, text from the seed first and then the ENT mirror.

    The versions are the ones in cqa_city_faq. If that knowledge base cannot be read, the
    versions come from the seed and the mirror only and `note` says so. A version in neither
    place has text_available false and empty text. Never raises; an unknown entry gives
    error_code ENTRY_NOT_FOUND (or the KbError code when nothing is known and the KB failed).
    """
    eid = (entry_id or "").strip().upper()
    kb_error = None
    versions = None
    mirrored: dict = {}
    notes: list[str] = []
    try:
        client = _client(api_key, base_url, iam_url, http)
        versions = _versions_in_kb(client.file_names(client.find_kb_id(KB_NAME)), eid)
        mirrored, store_note = _store_entries(client, store_kb)
        if store_note:
            notes.append(store_note)
    except kbclient.KbError as exc:
        kb_error = exc
    if versions is None:
        versions = sorted({r["version"] for r in entries_data.get_all_versions(eid)})
        notes.append(f"The knowledge base could not be read ({kb_error.code}), so the versions "
                     "shown are the built-in ones.")
    if not versions:
        if kb_error is not None:
            return {"status": "error", "error_code": kb_error.code, "message": kb_error.message}
        return {"status": "error", "error_code": "ENTRY_NOT_FOUND",
                "message": f"Entry '{entry_id}' was not found in the knowledge base.",
                "hint": "Check the entry id (e.g. QA-001) using cqa_list_kb_entries."}
    all_v = [_version_record(eid, v, mirrored) for v in versions]
    latest = all_v[-1]
    out = {
        "status": "found",
        "entry_id": eid,
        "latest_version": latest["version"],
        "status_value": latest["status"],
        "effective_date": latest["effective_date"],
        "question": latest["question"],
        "paraphrases": latest["paraphrases"],
        "answer": latest["answer"],
        "source": latest["source"],
        "replaces": latest["replaces"],
        "text_available": latest["text_available"],
        "all_versions": all_v,
    }
    if notes:
        out["note"] = " ".join(notes)
    return out


def _versions_in_kb(file_names: list, entry_id: str) -> list:
    prefix = f"{entry_id}_v"
    found = []
    for name in file_names:
        if name.startswith(prefix) and name.endswith(".csv") and name[len(prefix):-4].isdigit():
            found.append(int(name[len(prefix):-4]))
    return sorted(found)


def _store_kb_name() -> str:
    """Store KB name: the optional `store_kb` value of the connection, else cqa_store."""
    try:
        return storeclient.store_kb_name(connections.key_value(KB_APP_ID))
    except Exception:  # the connection cannot be read again; use the default name
        return storeclient.STORE_KB_NAME


def _resolve_gap(gap_id: str, entry: dict, api_key: str, base_url: str, iam_url: str,
                 store_kb: str, http=None, sleep=None) -> dict:
    """Close an unanswered-question gap in the store after the entry was written. Never raises.

    Returns the extra result fields: gap_id, gap_resolved and gap_note (and gap_error_code when
    the RES event could not be written). A failure here never undoes the published entry.
    """
    gap = (gap_id or "").strip().upper()
    if not _GAP_ID_RE.fullmatch(gap):
        return {"gap_id": gap_id.strip()[:40], "gap_resolved": False,
                "gap_error_code": "INVALID_GAP_ID",
                "gap_note": ("The entry is stored, but the gap id is not valid (expected U-nnn or "
                             "L-XXXXXX), so no gap was closed.")}
    kw = {}
    if http is not None:
        kw["http"] = http
    if sleep is not None:
        kw["sleep"] = sleep
    try:
        store = storeclient.Store.open(api_key, base_url, iam_url, kb_name=store_kb,
                                       wait_seconds=RES_WAIT_SECONDS, **kw)
        res = storeclient.record_resolved(store, gap, entry["entry_id"], entry["version"])
    except kbclient.KbError as exc:
        res = {"resolved": False, "error_code": exc.code}
    except Exception:  # bookkeeping must never turn a published entry into an error
        res = {"resolved": False, "error_code": "UNEXPECTED"}
    if res.get("resolved"):
        again = " (it was already closed)" if res.get("already_recorded") else ""
        return {"gap_id": gap, "gap_resolved": True,
                "gap_note": f"Gap {gap} is closed and no longer listed as open{again}."}
    return {"gap_id": gap, "gap_resolved": False,
            "gap_error_code": res.get("error_code", "UNKNOWN"),
            "gap_note": (f"The entry is stored, but gap {gap} could not be marked as resolved, "
                         "so it may still be listed as open.")}


def _mirror_entry(entry: dict, api_key: str, base_url: str, iam_url: str, store_kb: str,
                  http=None, sleep=None) -> dict:
    """Write the ENT shards of a stored entry to the store. Never raises.

    Returns mirror_written (bool) and, on success, mirror_shards; on failure mirror_error_code
    (INDEX_ERROR, ENTRY_TOO_LARGE, UNEXPECTED, or a KbError code) and mirror_note. A failure here
    never undoes the stored entry; a partial shard set is ignored when the text is read back.
    """
    def failed(code: str, detail: str = "") -> dict:
        return {"mirror_written": False, "mirror_error_code": code,
                "mirror_note": ("The entry is stored, but its text could not be saved for the "
                                f"entry list ({code}{': ' + detail if detail else ''}), so "
                                "cqa_list_kb_entries may show this version without text.")}

    kw = {}
    if http is not None:
        kw["http"] = http
    if sleep is not None:
        kw["sleep"] = sleep
    try:
        shards = storecodec.encode_ent(entry)
    except ValueError as exc:  # too many shards, or a field the codec refuses
        return failed("ENTRY_TOO_LARGE", str(exc))
    except Exception:  # the mirror must never turn a stored entry into an error
        return failed("UNEXPECTED")
    try:
        store = storeclient.Store.open(api_key, base_url, iam_url, kb_name=store_kb,
                                       wait_seconds=RES_WAIT_SECONDS, **kw)
        existing = store.names()
        for name in shards:
            store.add(name, "ENT", existing)
        if store.await_index() == "error":
            return failed("INDEX_ERROR")
    except kbclient.KbError as exc:
        return failed(exc.code)
    except Exception:  # the mirror must never turn a stored entry into an error
        return failed("UNEXPECTED")
    return {"mirror_written": True, "mirror_shards": len(shards)}


def write_entry(fields: dict, api_key: str, base_url: str, iam_url: str = "",
                http=None, sleep=None, wait_seconds: int = 30,
                gap_id: str = "", store_kb: str = storeclient.STORE_KB_NAME) -> dict:
    """Validate, check the version chain, write a NEW file in the live KB. Returns a result dict.

    After the entry CSV is stored (and its index wait) the entry text is mirrored to cqa_store as
    ENT records so that list_entries can show it from any process; see _mirror_entry. The result
    carries mirror_written and mirror_shards or mirror_note, and the mirror never changes
    `stored`. With a gap_id (U-nnn or L-XXXXXX) the gap is closed in cqa_store after that; see
    _resolve_gap. The gap fields come last in the result.
    """
    kw = {} if http is None else {"http": http}
    result = entry_mod.validate(fields)
    if result["problems"]:
        return {"status": "rejected", "stored": False, "error_code": "INVALID_ENTRY",
                "message": "The entry did not pass validation; nothing was written.",
                "problems": result["problems"]}
    n = result["normalized"]
    file_name = entry_mod.filename(n["entry_id"], n["version"])
    try:
        token = kbclient.get_token(api_key, iam_url, **kw)
        client = kbclient.KbClient(base_url, token, **kw)
        kb_id = client.find_kb_id(KB_NAME)
        existing = _versions_in_kb(client.file_names(kb_id), n["entry_id"])
        expected = (existing[-1] + 1) if existing else 1
        if n["version"] != expected:
            return {"status": "rejected", "stored": False, "error_code": "VERSION_CONFLICT",
                    "message": (f"{n['entry_id']} has versions {existing or 'none'} in the knowledge base, so the "
                                f"next version must be {expected}, not {n['version']}. Nothing was written."),
                    "latest_existing_version": existing[-1] if existing else None}
        client.put_new_file(kb_id, file_name, entry_mod.render(n))
        entries_data.register_entry(n)
        index = client.wait_ready(kb_id, seconds=wait_seconds, **({} if sleep is None else {"sleep": sleep}))
    except kbclient.KbError as exc:
        return {"status": "error", "stored": False, "error_code": exc.code, "message": exc.message}
    out = {"status": "stored", "stored": True, "file_name": file_name,
           "reference": entry_mod.version_ref(n["entry_id"], n["version"]),
           "entry_status": n["status"], "effective_date": n["effective_date"],
           "index_status": index,
           "note": ("The document is stored." if index == "ready" else
                    f"The document is stored; the search index is still '{index}' and may take "
                    "a short while before citizens see the new answer.")}
    out.update(_mirror_entry(n, api_key, base_url, iam_url, store_kb, http, sleep))
    # the mirror and gap fields come last: the flow reads the part before mirror_written
    if (gap_id or "").strip():
        out.update(_resolve_gap(gap_id, n, api_key, base_url, iam_url, store_kb, http, sleep))
    return out


# ---------------------------------------------------------------------------
# Tool: cqa_write_kb_entry
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_write_kb_entry(
    entry_id: str,
    version: int,
    status: str,
    effective_date: str,
    question: str,
    answer: str,
    source: str,
    replaces: Optional[str] = "",
    paraphrases: Optional[str] = "",
    gap_id: Optional[str] = "",
) -> str:
    """Write one version of a knowledge-base entry to the live cqa_city_faq knowledge base.

    RESTRICTED: this tool must only be called by the cqa_publish_entry flow after a human approver
    has approved. It must never be attached to any agent. It validates again, refuses a version
    that does not directly follow the newest stored version, and only ever creates a new file;
    existing versions are never changed or deleted.

    Args:
        entry_id (str): Entry id such as 'QA-001'.
        version (int): Version number. Must be the newest stored version plus one (1 for a new entry).
        status (str): 'voimassa' (in force) or 'kumottu' (revoked).
        effective_date (str): Date the answer applies from, YYYY-MM-DD.
        question (str): The canonical question, in Finnish.
        answer (str): The legally valid answer, in Finnish.
        source (str): Legal or official source reference.
        replaces (str): For version 2 or higher, the previous version, for example 'QA-001 v1'.
        paraphrases (str): Other ways to ask the same question, separated by semicolons. At most 3.
        gap_id (str): Optional id of the unanswered-question gap this entry answers, U-nnn or
            L-XXXXXX. After the entry is stored the gap is closed. Empty means no gap.

    Returns:
        str: JSON with status 'stored', 'rejected' or 'error', stored (bool), the file name and
             reference when stored, and the index status. When stored: mirror_written (bool) and
             mirror_shards, or mirror_note when the entry text could not be saved for the entry
             list (the entry is still stored). When gap_id was given and the entry is stored:
             gap_id, gap_resolved (bool) and gap_note.
    """
    fields = {
        "entry_id": entry_id, "version": version,
        "status": status, "effective_date": effective_date, "question": question,
        "answer": answer, "source": source, "replaces": replaces, "paraphrases": paraphrases,
    }
    creds = _kb_credentials()
    if not creds:
        return _error("CONNECTION_MISSING", f"Connection '{KB_APP_ID}' is missing or has no api_key and url.",
                      "The demo owner must configure the connection (see the scenario README).")
    if (gap_id or "").strip():
        return json.dumps(write_entry(fields, *creds, gap_id=gap_id, store_kb=_store_kb_name()),
                          indent=2, ensure_ascii=False)
    return json.dumps(write_entry(fields, *creds), indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool: cqa_list_kb_entries
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_list_kb_entries() -> str:
    """List all knowledge base entries with their question-answer pairs, versions, and the next free id.

    Use this when an official asks to see, check, or list the questions and answers in the
    knowledge base, before drafting a NEW entry (to get the next free entry id) and before
    drafting a CHANGE or RETIREMENT (to get the newest stored version and existing content).
    Returns all entries with their entry_id, question, answer, paraphrases, status,
    effective_date, latest_version, next_version, and all_versions.

    Returns:
        str: JSON with entries (each with entry_id, question, answer, versions, status, etc.,
             and text_available: false when the text of a version is not known) and
             next_free_entry_id (for example 'QA-023'); or a structured error.
    """
    creds = _kb_credentials()
    if not creds:
        return _error("CONNECTION_MISSING", f"Connection '{KB_APP_ID}' is missing or has no api_key and url.",
                      "The demo owner must configure the connection (see the scenario README).")
    return _cap(json.dumps(list_entries(*creds, store_kb=_store_kb_name()), indent=2,
                           ensure_ascii=False))


# ---------------------------------------------------------------------------
# Tool: cqa_get_kb_entry
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_get_kb_entry(entry_id: str) -> str:
    """Get the full question, answer, and version history of a specific knowledge base entry by ID.

    Use this when an official asks for details of a single entry (e.g. 'QA-001' or 'QA-014').
    Returns the entry's canonical question, answer, paraphrases, source, status, effective date,
    and all version records.

    Args:
        entry_id (str): Entry ID such as 'QA-001'.

    Returns:
        str: JSON with the entry's question, answer, status, and version history (text_available
             is false for a version whose text is not known); or a structured error.
    """
    creds = _kb_credentials()
    if not creds:
        return _error("CONNECTION_MISSING", f"Connection '{KB_APP_ID}' is missing or has no api_key and url.",
                      "The demo owner must configure the connection (see the scenario README).")
    return _cap(json.dumps(get_entry_details(entry_id, *creds, store_kb=_store_kb_name()),
                           indent=2, ensure_ascii=False))
