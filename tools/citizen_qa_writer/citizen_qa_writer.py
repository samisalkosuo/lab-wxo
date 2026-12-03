"""Citizen QA knowledge base management tools for watsonx Orchestrate (fictional city of Koivuranta).

Tools connecting to the live cqa_city_faq knowledge base via cqa_kb_writer connection:
  cqa_list_kb_entries  (read: lists entry ids and versions from KB file names)
  cqa_write_kb_entry   (write: real write to KB, called only by cqa_publish_entry flow)

Tool names are prefixed cqa_ to keep them unique across the WXO instance.
"""

import json
import re
from typing import Optional

from ibm_watsonx_orchestrate.agent_builder.connections import ConnectionType
from ibm_watsonx_orchestrate.agent_builder.tools import tool
from ibm_watsonx_orchestrate.run import connections

try:
    from .data import officials, topics
    from . import entry as entry_mod
    from . import kbclient
    from . import storeclient
except ImportError:
    from data import officials, topics
    import entry as entry_mod
    import kbclient
    import storeclient

KB_NAME = "cqa_city_faq"
KB_APP_ID = "cqa_kb_writer"  # key_value connection: api_key, url, optional iam_url and store_kb
# Closing a gap writes one file to cqa_store, a different knowledge base from cqa_city_faq, so the
# wait for the entry's own rebuild does not cover it. Store.add waits at most this many seconds for
# the cqa_store index before the write and, after one failed write, once more (2 x 15 s at most).
# It never waits for the rebuild that the RES write starts. Together with the entry write's own
# 30 s the tool blocks for about 60 s in the worst case and about 5 s in the normal case.
RES_WAIT_SECONDS = 15
_GAP_ID_RE = re.compile(r"U-\d{3}|L-[0-9A-F]{6}")

_CHAR_CAP = 8000  # maximum characters returned in any tool output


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


_ENTRY_FILE_RE = re.compile(r"^(QA-([A-Z]+)-(\d{3}))_v(\d+)\.txt$")


def list_entries(topic: str, api_key: str, base_url: str, iam_url: str = "", http=None) -> dict:
    """Entry ids and version numbers in the live KB for one topic (or all), from file names only."""
    kw = {} if http is None else {"http": http}
    code = (topic or "").strip().upper()
    try:
        token = kbclient.get_token(api_key, iam_url, **kw)
        client = kbclient.KbClient(base_url, token, **kw)
        names = client.file_names(client.find_kb_id(KB_NAME))
    except kbclient.KbError as exc:
        return {"status": "error", "error_code": exc.code, "message": exc.message}
    entries = {}
    for name in names:
        m = _ENTRY_FILE_RE.match(name)
        if m and (not code or m.group(2) == code):
            entries.setdefault(m.group(1), {"topic": m.group(2), "number": int(m.group(3)), "versions": []})
            entries[m.group(1)]["versions"].append(int(m.group(4)))
    rows = []
    for entry_id in sorted(entries):
        e = entries[entry_id]
        versions = sorted(e["versions"])
        rows.append({"entry_id": entry_id, "versions": versions, "latest_version": versions[-1],
                     "next_version": versions[-1] + 1})
    next_free = {}
    for t in ([code] if code else topics.topic_codes()):
        numbers = [e["number"] for e in entries.values() if e["topic"] == t]
        next_free[t] = f"QA-{t}-{(max(numbers) + 1) if numbers else 1:03d}"
    return {"status": "found" if rows else "none", "topic_filter": code or "all", "entries": rows,
            "next_free_entry_id": next_free,
            "note": ("Built from document file names only: it shows ids and version numbers, not "
                     "status or text. Search the knowledge base for the content.")}


def _versions_in_kb(file_names: list, entry_id: str) -> list:
    prefix = f"{entry_id}_v"
    found = []
    for name in file_names:
        if name.startswith(prefix) and name.endswith(".txt") and name[len(prefix):-4].isdigit():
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


def write_entry(fields: dict, api_key: str, base_url: str, iam_url: str = "",
                http=None, sleep=None, wait_seconds: int = 30,
                gap_id: str = "", store_kb: str = storeclient.STORE_KB_NAME) -> dict:
    """Validate, check the version chain, write a NEW file in the live KB. Returns a result dict.

    With a gap_id (U-nnn or L-XXXXXX) the gap is closed in cqa_store after the entry is stored; see
    _resolve_gap. Without one the result is exactly what it was before.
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
    if (gap_id or "").strip():  # the gap fields come last: the flow reads the part before gap_id
        out.update(_resolve_gap(gap_id, n, api_key, base_url, iam_url, store_kb, http, sleep))
    return out


# ---------------------------------------------------------------------------
# Tool: cqa_write_kb_entry
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_write_kb_entry(
    entry_id: str,
    version: int,
    topic: str,
    owner_id: str,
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
        entry_id (str): Entry id such as 'QA-PARK-001'.
        version (int): Version number. Must be the newest stored version plus one (1 for a new entry).
        topic (str): Topic code such as 'PARK'.
        owner_id (str): Responsible official's id or full name.
        status (str): 'voimassa' (in force) or 'kumottu' (revoked).
        effective_date (str): Date the answer applies from, YYYY-MM-DD.
        question (str): The canonical question, in Finnish.
        answer (str): The legally valid answer, in Finnish.
        source (str): Legal or official source reference.
        replaces (str): For version 2 or higher, the previous version, for example 'QA-PARK-001 v1'.
        paraphrases (str): Other ways to ask the same question, separated by semicolons.
        gap_id (str): Optional id of the unanswered-question gap this entry answers, U-nnn or
            L-XXXXXX. After the entry is stored the gap is closed. Empty means no gap.

    Returns:
        str: JSON with status 'stored', 'rejected' or 'error', stored (bool), the file name and
             reference when stored, and the index status. When gap_id was given and the entry is
             stored: gap_id, gap_resolved (bool) and gap_note.
    """
    fields = {
        "entry_id": entry_id, "version": version, "topic": topic, "owner_id": owner_id,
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
def cqa_list_kb_entries(topic: Optional[str] = "") -> str:
    """List which entry ids and version numbers exist in the live knowledge base, and the next free id.

    Use this before drafting a NEW entry (to get a free entry id) and before drafting a CHANGE
    or RETIREMENT (to get the newest stored version, so the new version is that plus one). It
    reads document file names only, so it does not show an entry's text or status: search the
    knowledge base for that. It never writes.

    Args:
        topic (str): Optional topic code such as 'PARK'. Empty means all topics.

    Returns:
        str: JSON with entries (entry_id, versions, latest_version, next_version) and
             next_free_entry_id per topic; or a structured error.
    """
    code = (topic or "").strip().upper()
    if code and code not in topics.TOPICS:
        return _error("UNKNOWN_TOPIC", f"Topic '{topic}' is not a known topic code.",
                      f"Use one of: {', '.join(topics.topic_codes())}, or leave empty for all.")
    creds = _kb_credentials()
    if not creds:
        return _error("CONNECTION_MISSING", f"Connection '{KB_APP_ID}' is missing or has no api_key and url.",
                      "The demo owner must configure the connection (see the scenario README).")
    return _cap(json.dumps(list_entries(code, *creds), indent=2, ensure_ascii=False))
