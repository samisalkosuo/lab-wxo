"""Citizen QA tools for watsonx Orchestrate (fictional city of Koivuranta).

Read-only tools for the maintainer agent:
  cqa_list_unanswered_questions, cqa_validate_entry
Management tool for the maintainer agent:
  cqa_manage_unanswered_question  dismisses or promotes an unanswered-question gap
Tools for the citizen assistant:
  cqa_log_unanswered_question  logs an unanswered question to cqa_store
Write tools, NOT attached to any agent (only flows call them, after a human decision):
  cqa_create_handoff_case  mock write (cqa_request_handoff flow)

Tool names are prefixed cqa_ to keep them unique across the WXO instance.
All data is fictional; baseline data is in the code, extended by the cqa_store knowledge base.
"""

import hashlib
import json

from ibm_watsonx_orchestrate.agent_builder.connections import ConnectionType
from ibm_watsonx_orchestrate.agent_builder.tools import tool
from ibm_watsonx_orchestrate.run import connections

try:
    from . import entry as entry_mod
    from . import kbclient, storeclient, storecodec
except ImportError:
    import entry as entry_mod
    import kbclient
    import storeclient
    import storecodec

KB_APP_ID = "cqa_kb_writer"
LOG_WAIT_SECONDS = 15  # maximum seconds cqa_log_unanswered_question may wait on index readiness

_CHAR_CAP = 8000  # maximum characters returned in any tool output


def _kb_credentials():
    """(api_key, base_url, iam_url, kb_name) from the cqa_kb_writer connection, or None."""
    try:
        creds = connections.key_value(KB_APP_ID)
        api_key = creds.get("api_key")
        base_url = creds.get("url")
        iam_url = creds.get("iam_url") or ""
        kb_name = storeclient.store_kb_name(creds)
    except Exception:  # the connection is missing or not configured for this environment
        return None
    return (api_key, base_url, iam_url, kb_name) if api_key and base_url else None


def _open_store(wait_seconds: int = storeclient.WAIT_SECONDS, http=None, sleep=None):
    """Open the cqa_store knowledge base, or None if connection is missing or store unreachable."""
    creds = _kb_credentials()
    if not creds:
        return None
    api_key, base_url, iam_url, kb_name = creds
    try:
        kw = {}
        if http is not None:
            kw["http"] = http
        if sleep is not None:
            kw["sleep"] = sleep
        return storeclient.Store.open(api_key, base_url, iam_url, kb_name=kb_name,
                                      wait_seconds=wait_seconds, **kw)
    except kbclient.KbError:
        return None


def _error(code: str, message: str, hint: str) -> str:
    return json.dumps({"status": "error", "error_code": code, "message": message, "hint": hint},
                      indent=2, ensure_ascii=False)


def _cap(text: str) -> str:
    if len(text) <= _CHAR_CAP:
        return text
    return text[:_CHAR_CAP] + f"\n[... truncated to {_CHAR_CAP} characters]"


# ---------------------------------------------------------------------------
# Tool 1: cqa_list_unanswered_questions
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_list_unanswered_questions(category: str | None = "city") -> str:
    """List questions citizens asked that the knowledge base could not answer.

    Use this when an official asks what citizens are asking that the city cannot answer yet,
    or wants ideas for new entries. Most-asked first. Baseline demo gaps are combined with open
    unanswered questions logged by the citizen assistant. Dismissed and resolved questions are
    never shown.

    Args:
        category (str): Category filter: 'city' (default) for valid unanswered questions about
            city services, 'not_city' for questions that are not about city services, or 'all'
            to return both categories as separate sections.

    Returns:
        str: JSON list of gaps (gap_id, language, category, times_asked, last_asked, question,
             asked_as), up to 10.
    """
    raw = (category or "").strip().lower()
    if raw == "all":
        cat = "all"
    else:
        try:
            cat = storecodec.normalize_category(raw)
        except ValueError:
            return _error("UNKNOWN_CATEGORY", f"Category '{category}' is not a known category.",
                          "Use 'city', 'not_city', or 'all' (or leave empty for 'city').")

    store = _open_store()
    items, _ = storeclient.merged_gaps(store, category=cat, limit=10)

    if cat == "all":
        city_items = [g for g in items if g.get("category") == storecodec.CATEGORY_CITY]
        not_city_items = [g for g in items if g.get("category") == storecodec.CATEGORY_NOT_CITY]
        return json.dumps({
            "status": "found" if items else "none",
            "category_filter": "all",
            "total": len(items),
            "city_gaps": city_items,
            "not_city_gaps": not_city_items,
            "gaps": items,
        }, indent=2, ensure_ascii=False)

    return json.dumps({
        "status": "found" if items else "none",
        "category_filter": cat,
        "total": len(items),
        "gaps": items,
    }, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool 2: cqa_log_unanswered_question
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_log_unanswered_question(
    language: str,
    original_question: str,
    category: str | None = "city",
) -> str:
    """Log a question the knowledge base could not answer, for review by city officials.

    Call this once when you determine the city knowledge base has no valid answer for the
    citizen's question, before offering a handoff or giving your final reply.

    Provide the citizen's original question verbatim in their language as original_question.
    The raw text is stored (visible to city officials for drafting answers; never shown back to
    the citizen). Long questions are capped at 500 characters.

    Category: 'city' (default) if the question is about city services, or 'not_city' if the
    question is not about city services (e.g. general chit-chat, private businesses, other
    governmental levels, or completely unrelated topics).

    The tool waits up to LOG_WAIT_SECONDS (15 s) for any ongoing index rebuild before writing,
    returning logged: false gracefully if the store is busy, offline, or caps are reached.

    Args:
        language (str): The citizen's language (for example 'Finnish', 'English', 'sv').
        original_question (str): The citizen's raw question verbatim in their language.
        category (str): Question category: 'city' (default) or 'not_city'.

    Returns:
        str: JSON with logged (true or false), gap_id (L-xxxxxx), and truncated (bool).
    """
    try:
        cat = storecodec.normalize_category(category)
    except ValueError:
        return json.dumps({
            "status": "error",
            "logged": False,
            "error_code": "UNKNOWN_CATEGORY",
            "message": f"Category '{category}' is not a known category.",
            "hint": "Use 'city' or 'not_city' (or leave empty for 'city').",
        }, indent=2, ensure_ascii=False)

    try:
        store = _open_store(wait_seconds=LOG_WAIT_SECONDS)
        if store is None:
            return json.dumps({
                "status": "error",
                "logged": False,
                "error_code": "STORE_UNAVAILABLE",
                "message": "Store is unavailable or connection is not configured.",
            }, indent=2, ensure_ascii=False)
        res = storeclient.record_gap(store, cat, language, original_question)
        if res.get("logged"):
            return json.dumps({
                "status": "ok",
                "logged": True,
                "gap_id": res.get("gap_id"),
                "truncated": res.get("truncated", False),
            }, indent=2, ensure_ascii=False)
        return json.dumps({
            "status": "error",
            "logged": False,
            "error_code": res.get("error_code", "ERROR"),
            "message": res.get("message", "Could not log unanswered question."),
        }, indent=2, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({
            "status": "error",
            "logged": False,
            "error_code": "INTERNAL_ERROR",
            "message": str(exc),
        }, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool 3: cqa_manage_unanswered_question
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_manage_unanswered_question(gap_id: str, action: str) -> str:
    """Manage an unanswered-question gap: dismiss it or promote a not-city gap to city.

    RESTRICTED: Call this tool ONLY after the city official has explicitly confirmed the action
    and the gap id in chat. Always show the question text and ask for confirmation before calling.

    Actions:
      - 'dismiss': Dismiss a gap (covers block, cancel, mark invalid, remove, or delete).
        Hides the gap from all unanswered-question lists. Works on both city and not_city gaps.
      - 'promote': Promote a question previously categorised as 'not_city' into the valid 'city'
        unanswered-questions list so it can be drafted and answered.

    Works on both baseline gaps (U-nnn) and live gaps (L-xxxxxx). Idempotent: repeating the
    same action succeeds with already_done true.

    Args:
        gap_id (str): The gap identifier, e.g. 'U-001' or 'L-A1B2C3'.
        action (str): 'dismiss' or 'promote'.

    Returns:
        str: JSON with status ('ok' or 'error'), done (bool), gap_id, action, and already_done.
    """
    try:
        store = _open_store(wait_seconds=LOG_WAIT_SECONDS)
        if store is None:
            return json.dumps({
                "status": "error",
                "done": False,
                "gap_id": (gap_id or "").strip().upper(),
                "action": (action or "").strip().lower(),
                "error_code": "STORE_UNAVAILABLE",
                "message": "Store is unavailable or connection is not configured.",
            }, indent=2, ensure_ascii=False)
        res = storeclient.record_gap_action(store, gap_id, action)
        if res.get("done"):
            return json.dumps({
                "status": "ok",
                "done": True,
                "gap_id": res.get("gap_id"),
                "action": res.get("action"),
                "already_done": res.get("already_done", False),
            }, indent=2, ensure_ascii=False)
        return json.dumps({
            "status": "error",
            "done": False,
            "gap_id": res.get("gap_id", (gap_id or "").strip().upper()),
            "action": res.get("action", (action or "").strip().lower()),
            "error_code": res.get("error_code", "ERROR"),
            "message": res.get("message", "Could not perform action on unanswered question."),
        }, indent=2, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({
            "status": "error",
            "done": False,
            "gap_id": (gap_id or "").strip().upper(),
            "action": (action or "").strip().lower(),
            "error_code": "INTERNAL_ERROR",
            "message": str(exc),
        }, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool 4: cqa_validate_entry
# ---------------------------------------------------------------------------
@tool
def cqa_validate_entry(
    entry_id: str,
    version: int,
    status: str,
    effective_date: str,
    question: str,
    answer: str,
    source: str,
    replaces: str | None = "",
    paraphrases: str | None = "",
) -> str:
    """Check a draft knowledge-base entry and show exactly how it would be stored. Writes nothing.

    Use this on every draft before opening the publish flow, and again after any change. It
    enforces the deterministic rules: id format (QA-nnn), version and 'replaces' chain, status,
    ISO effective date, required fields.
    The publish flow runs the same check again, so a draft that fails here cannot be published.

    Entries are versioned. A new question is version 1 with 'replaces' empty. A change to an
    existing answer is a new version (2, 3, ...) with 'replaces' set to the previous version,
    for example 'QA-001 v1'. Retiring an entry is a new version with status 'kumottu'.
    Existing versions are never edited or deleted. This tool cannot see the live knowledge base,
    so you must check duplicates, conflicts and the latest existing version yourself by
    searching the knowledge base first.

    Args:
        entry_id (str): Entry id such as 'QA-001'.
        version (int): Version number, 1 or higher.
        status (str): 'voimassa' (in force) or 'kumottu' (revoked).
        effective_date (str): Date the answer applies from, YYYY-MM-DD.
        question (str): The canonical question, in Finnish.
        answer (str): The legally valid answer, in Finnish.
        source (str): Legal or official source, for example a regulation or decision reference.
        replaces (str): For version 2 or higher, the previous version, for example 'QA-001 v1'.
        paraphrases (str): Other ways to ask the same question, in Finnish, separated by semicolons.
            At most 3; a fourth is refused with TOO_MANY_PARAPHRASES.

    Returns:
        str: JSON with valid (bool), problems (each with field, code, message), and, when valid,
             the file name and the exact document text that would be written.
    """
    result = entry_mod.validate({
        "entry_id": entry_id, "version": version,
        "status": status, "effective_date": effective_date, "question": question,
        "answer": answer, "source": source, "replaces": replaces, "paraphrases": paraphrases,
    })
    if result["problems"]:
        return json.dumps({
            "status": "invalid",
            "valid": False,
            "problems": result["problems"],
            "hint": (
                "Fix every problem (ask the official for missing facts; never invent them) "
                "and run this check again."
            ),
        }, indent=2, ensure_ascii=False)
    n = result["normalized"]
    return _cap(json.dumps({
        "status": "valid",
        "valid": True,
        "problems": [],
        "reference": entry_mod.version_ref(n["entry_id"], n["version"]),
        "file_name": entry_mod.filename(n["entry_id"], n["version"]),
        "document_text": entry_mod.render(n),
        "note": (
            "Nothing has been written. Duplicates and the live latest version were "
            "not checked here."
        ),
    }, indent=2, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Tool 5 (write, mock - flow only): cqa_create_handoff_case
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_create_handoff_case(
    language: str,
    question_summary: str,
    contact: str | None = "",
) -> str:
    """Create a case for a human customer-service agent. Mock: nothing is actually sent.

    RESTRICTED: this tool must only be called by the cqa_request_handoff flow after the citizen
    has confirmed. It must never be attached to any agent.

    In a real deployment this would open a case in the city's customer-service system or
    transfer a live chat. In this demo it returns a deterministic case number and an expected
    response time, and nothing is delivered. The case is also recorded in the cqa_store
    knowledge base (case number, language and date only; no text, no contact detail).
    If recording fails the result is the same: the case is simulated either way.

    Args:
        language (str): The citizen's language, for example 'English' or 'sv'.
        question_summary (str): Summary of what citizen needs. Must not be empty.
        contact (str): Optional contact detail the citizen chose to give. Not validated or stored.

    Returns:
        str: JSON with simulated true, delivered false, case_id, expected_response and a note.
    """
    summary = (question_summary or "").strip()
    if not summary:
        return _error("EMPTY_SUMMARY", "question_summary must not be empty.",
                      "Describe in one or two sentences what the citizen needs.")
    lang = (language or "").strip() or "unknown"
    digest = hashlib.sha1(f"{lang}|{summary}".encode()).hexdigest()
    case_id = f"HC-{int(digest[:6], 16) % 900000 + 100000}"
    try:
        store = _open_store(wait_seconds=LOG_WAIT_SECONDS)
        if store is not None:
            storeclient.record_handoff(store, case_id, lang)
    except Exception:  # recording is best effort and must never fail the handoff
        pass
    return json.dumps({
        "status": "success",
        "simulated": True,
        "delivered": False,
        "case_id": case_id,
        "language": lang,
        "expected_response": "within 2 working days (demo value, not a real commitment)",
        "note": (
            "This is a simulated case. In this demo nothing is sent to a person. "
            "A real deployment would open a case in the city's customer-service system."
        ),
    }, indent=2, ensure_ascii=False)
