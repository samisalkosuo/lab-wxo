"""Citizen QA tools for watsonx Orchestrate (fictional city of Koivuranta).

Read-only tools for the maintainer agent:
  cqa_check_official_authority, cqa_list_unanswered_questions, cqa_validate_entry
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
    from . import kbclient, storeclient
    from .data import officials, topics
except ImportError:
    import entry as entry_mod
    import kbclient
    import storeclient
    from data import officials, topics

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
# Tool 1: cqa_check_official_authority
# ---------------------------------------------------------------------------
@tool
def cqa_check_official_authority(official: str, topic: str) -> str:
    """Check whether a city official may add or change knowledge-base entries on a topic.

    Use this as soon as you know who the official is and which topic the entry belongs to,
    before drafting anything. This is the real rule; the official's identity is mock (no login).

    Topic codes: PARK (parking and traffic), WASTE, DAYCARE, BUILD (building control),
    LEISURE (leisure and library).

    Args:
        official (str): The official's id (for example 'O-101') or full name.
        topic (str): Topic code such as 'PARK'.

    Returns:
        str: JSON with authorised (true or false), the official, and the topics they may edit;
             or a structured error if the official or topic is unknown.
    """
    person = officials.find_official(official)
    if not person:
        return _error("UNKNOWN_OFFICIAL", f"No official matches '{official}'.",
                      f"Use an official id or full name. Known ids: "
                      f"{', '.join(officials.official_ids())}.")
    code = (topic or "").strip().upper()
    if code not in topics.TOPICS:
        return _error("UNKNOWN_TOPIC", f"Topic '{topic}' is not a known topic code.",
                      f"Use one of: {', '.join(topics.topic_codes())}.")
    allowed = officials.can_edit(person, code)
    return json.dumps({
        "status": "ok",
        "authorised": allowed,
        "official_id": person["official_id"],
        "official_name": person["name"],
        "unit": person["unit"],
        "topic": code,
        "topic_label": topics.topic_label(code),
        "topics_this_official_may_edit": person["topics"],
        "message": (
            f"{person['name']} may edit topic {code}."
            if allowed else
            f"{person['name']} may NOT edit topic {code}. Ask an official who owns that topic."
        ),
    }, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool 2: cqa_list_unanswered_questions
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_list_unanswered_questions(topic: str | None = "") -> str:
    """List questions citizens asked that the knowledge base could not answer.

    Use this when an official asks what citizens are asking that the city cannot answer yet,
    or wants ideas for new entries. Most-asked first. Baseline demo gaps are combined with open
    unanswered questions logged by the citizen assistant.

    Args:
        topic (str): Optional topic code to filter on, for example 'PARK'. Empty means all topics.

    Returns:
        str: JSON list of gaps (gap_id, language, topic_hint, times_asked, last_asked, question),
             up to 10.
    """
    code = (topic or "").strip().upper()
    if code and code not in topics.TOPICS:
        return _error("UNKNOWN_TOPIC", f"Topic '{topic}' is not a known topic code.",
                      f"Use one of: {', '.join(topics.topic_codes())}, or leave empty for all.")
    store = _open_store()
    items, _ = storeclient.merged_gaps(store, topic=code, limit=10)
    return json.dumps({
        "status": "found" if items else "none",
        "topic_filter": code or "all",
        "total": len(items),
        "gaps": items,
    }, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool 2b: cqa_log_unanswered_question
# ---------------------------------------------------------------------------
@tool(expected_credentials=[{"app_id": KB_APP_ID, "type": ConnectionType.KEY_VALUE}])
def cqa_log_unanswered_question(
    language: str,
    neutral_restatement: str,
    topic_hint: str | None = "",
) -> str:
    """Log a question the knowledge base could not answer, for review by city officials.

    Call this once when you determine the city knowledge base has no valid answer for the
    citizen's question, before offering a handoff or giving your final reply.

    Provide a neutral summary of the intent in Finnish or English (no personal details, no
    names, phone numbers, email addresses or digits).

    Topic codes: PARK (parking and traffic), WASTE (waste management),
    DAYCARE (early childhood education), BUILD (building control), LEISURE (leisure and library).

    The tool waits up to LOG_WAIT_SECONDS (15 s) for any ongoing index rebuild before writing,
    returning logged: false gracefully if the store is busy, offline, or caps are reached.

    Args:
        language (str): The citizen's language (for example 'Finnish', 'English', 'sv').
        neutral_restatement (str): Neutral summary of question intent without personal data.
        topic_hint (str): Optional topic code ('PARK', 'WASTE', 'DAYCARE', 'BUILD', 'LEISURE').

    Returns:
        str: JSON with logged (true or false).
    """
    code = (topic_hint or "").strip().upper()
    if not code or code not in topics.TOPICS:
        return json.dumps({
            "status": "error",
            "logged": False,
            "error_code": "UNKNOWN_TOPIC",
            "message": f"Topic '{topic_hint}' is not a known topic code.",
            "hint": f"Use one of: {', '.join(topics.topic_codes())}.",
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
        res = storeclient.record_gap(store, code, language, neutral_restatement)
        if res.get("logged"):
            return json.dumps({
                "status": "ok",
                "logged": True,
                "gap_id": res.get("gap_id"),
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
# Tool 3: cqa_validate_entry
# ---------------------------------------------------------------------------
@tool
def cqa_validate_entry(
    entry_id: str,
    version: int,
    topic: str,
    owner_id: str,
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
    enforces the deterministic rules: id format, topic matches the id, version and 'replaces'
    chain, status, ISO effective date, known owner who may edit the topic, required fields.
    The publish flow runs the same check again, so a draft that fails here cannot be published.

    Entries are versioned. A new question is version 1 with 'replaces' empty. A change to an
    existing answer is a new version (2, 3, ...) with 'replaces' set to the previous version,
    for example 'QA-PARK-001 v1'. Retiring an entry is a new version with status 'kumottu'.
    Existing versions are never edited or deleted. This tool cannot see the live knowledge base,
    so you must check duplicates, conflicts and the latest existing version yourself by
    searching the knowledge base first.

    Args:
        entry_id (str): Entry id such as 'QA-PARK-001'.
        version (int): Version number, 1 or higher.
        topic (str): Topic code such as 'PARK'. Must match the code inside entry_id.
        owner_id (str): Responsible official's id (for example 'O-101') or full name.
        status (str): 'voimassa' (in force) or 'kumottu' (revoked).
        effective_date (str): Date the answer applies from, YYYY-MM-DD.
        question (str): The canonical question, in Finnish.
        answer (str): The legally valid answer, in Finnish.
        source (str): Legal or official source, for example a regulation or decision reference.
        replaces (str): For version 2 or higher, the previous version, for example 'QA-PARK-001 v1'.
        paraphrases (str): Other ways to ask the same question, in Finnish, separated by semicolons.

    Returns:
        str: JSON with valid (bool), problems (each with field, code, message), and, when valid,
             the file name and the exact document text that would be written.
    """
    result = entry_mod.validate({
        "entry_id": entry_id, "version": version, "topic": topic, "owner_id": owner_id,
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
# Tool 4 (write, mock - flow only): cqa_create_handoff_case
# ---------------------------------------------------------------------------
@tool
def cqa_create_handoff_case(
    language: str,
    question_summary: str,
    topic_hint: str | None = "",
    contact: str | None = "",
) -> str:
    """Create a case for a human customer-service agent. Mock: nothing is actually sent.

    RESTRICTED: this tool must only be called by the cqa_request_handoff flow after the citizen
    has confirmed. It must never be attached to any agent.

    In a real deployment this would open a case in the city's customer-service system or
    transfer a live chat. In this demo it returns a deterministic case number and an expected
    response time, and nothing is delivered.

    Args:
        language (str): The citizen's language, for example 'English' or 'sv'.
        question_summary (str): Summary of what citizen needs. Must not be empty.
        topic_hint (str): Optional topic code such as 'PARK', if known.
        contact (str): Optional contact detail the citizen chose to give. Not validated or stored.

    Returns:
        str: JSON with simulated true, delivered false, case_id, expected_response and a note.
    """
    summary = (question_summary or "").strip()
    if not summary:
        return _error("EMPTY_SUMMARY", "question_summary must not be empty.",
                      "Describe in one or two sentences what the citizen needs.")
    code = (topic_hint or "").strip().upper()
    if code and code not in topics.TOPICS:
        return _error("UNKNOWN_TOPIC", f"Topic '{topic_hint}' is not a known topic code.",
                      f"Use one of: {', '.join(topics.topic_codes())}, or leave it empty.")
    lang = (language or "").strip() or "unknown"
    digest = hashlib.sha1(f"{lang}|{summary}|{code}".encode()).hexdigest()
    case_id = f"HC-{int(digest[:6], 16) % 900000 + 100000}"
    return json.dumps({
        "status": "success",
        "simulated": True,
        "delivered": False,
        "case_id": case_id,
        "language": lang,
        "topic_hint": code or None,
        "expected_response": "within 2 working days (demo value, not a real commitment)",
        "note": (
            "This is a simulated case. In this demo nothing is sent to a person. "
            "A real deployment would open a case in the city's customer-service system."
        ),
    }, indent=2, ensure_ascii=False)
