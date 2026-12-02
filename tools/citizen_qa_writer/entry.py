"""Entry format, filename rule and validation for Koivuranta Q&A entries.

One knowledge-base document = one version of one entry. Filename: QA-<TOPIC>-<nnn>_v<k>.txt.
Updates and retirement are new versions (the WXO API cannot replace or delete a single
document), so a version file is never overwritten.

Shared by cqa_validate_entry (preview) and, later, the write tool, so both apply the same rules.
"""

import re
from datetime import date

try:
    from .data import officials, topics
except ImportError:
    from data import officials, topics

ENTRY_ID_RE = re.compile(r"^QA-([A-Z]+)-(\d{3})$")
STATUSES = ("voimassa", "kumottu")  # in force / revoked
MAX_FIELD = 2000


def filename(entry_id: str, version: int) -> str:
    return f"{entry_id}_v{version}.txt"


def version_ref(entry_id: str, version: int) -> str:
    return f"{entry_id} v{version}"


def _clean(value) -> str:
    return (value or "").strip()


def _split_paraphrases(text: str) -> list[str]:
    parts = re.split(r"[;\n]", text or "")
    return [p.strip() for p in parts if p.strip()]


def validate(fields: dict) -> dict:
    """Check an entry draft. Returns {'problems': [...], 'normalized': {...}}.

    Each problem is {'field', 'code', 'message'}. 'normalized' is only filled when valid.
    Existence checks (is this filename already in the KB, does the previous version exist)
    need the live KB and are done by the write tool, not here.
    """
    problems: list[dict] = []

    def bad(field: str, code: str, message: str) -> None:
        problems.append({"field": field, "code": code, "message": message})

    entry_id = _clean(fields.get("entry_id")).upper()
    m = ENTRY_ID_RE.match(entry_id)
    if not m:
        bad("entry_id", "BAD_ENTRY_ID",
            "Entry id must look like QA-PARK-001 (QA, topic code, three digits).")
        topic_from_id = ""
    else:
        topic_from_id = m.group(1)

    topic = _clean(fields.get("topic")).upper()
    if topic not in topics.TOPICS:
        bad("topic", "UNKNOWN_TOPIC", f"Topic must be one of: {', '.join(topics.topic_codes())}.")
    elif topic_from_id and topic != topic_from_id:
        bad("topic", "TOPIC_MISMATCH",
            f"Topic '{topic}' does not match the topic code '{topic_from_id}' in the entry id.")

    try:
        version = int(fields.get("version"))
        if version < 1:
            raise ValueError
    except (TypeError, ValueError):
        version = 0
        bad("version", "BAD_VERSION", "Version must be a whole number, 1 or higher.")

    replaces = _clean(fields.get("replaces"))
    if version == 1 and replaces:
        bad("replaces", "REPLACES_ON_FIRST_VERSION",
            "Version 1 is a new entry and must not replace anything. Leave 'replaces' empty.")
    if version > 1:
        expected = version_ref(entry_id, version - 1) if m else ""
        if replaces != expected:
            bad("replaces", "BAD_REPLACES",
                f"Version {version} must replace the previous version. Expected '{expected}'.")

    status = _clean(fields.get("status")).lower()
    if status not in STATUSES:
        bad("status", "BAD_STATUS", "Status must be 'voimassa' (in force) or 'kumottu' (revoked).")

    eff = _clean(fields.get("effective_date"))
    try:
        date.fromisoformat(eff)
    except ValueError:
        bad("effective_date", "BAD_DATE", "Effective date must be an ISO date, YYYY-MM-DD.")

    owner = officials.find_official(_clean(fields.get("owner_id")))
    if not owner:
        bad("owner_id", "UNKNOWN_OFFICIAL",
            f"Owner must be a known official id or name. Known ids: {', '.join(officials.official_ids())}.")
    elif topic in topics.TOPICS and not officials.can_edit(owner, topic):
        bad("owner_id", "NOT_AUTHORISED",
            f"{owner['name']} ({owner['official_id']}) may not edit topic {topic}. "
            f"Allowed topics for this official: {', '.join(owner['topics'])}.")

    question = _clean(fields.get("question"))
    answer = _clean(fields.get("answer"))
    source = _clean(fields.get("source"))
    paraphrases = _split_paraphrases(fields.get("paraphrases"))
    for name, value in (("question", question), ("answer", answer), ("source", source)):
        if not value:
            bad(name, "MISSING_FIELD", f"'{name}' is required.")
        elif len(value) > MAX_FIELD:
            bad(name, "TOO_LONG", f"'{name}' is longer than {MAX_FIELD} characters.")

    if problems:
        return {"problems": problems, "normalized": {}}

    return {
        "problems": [],
        "normalized": {
            "entry_id": entry_id,
            "version": version,
            "replaces": replaces,
            "status": status,
            "effective_date": eff,
            "topic": topic,
            "owner_id": owner["official_id"],
            "owner_name": owner["name"],
            "owner_unit": owner["unit"],
            "question": question,
            "paraphrases": paraphrases,
            "answer": answer,
            "source": source,
        },
    }


def render(n: dict) -> str:
    """Render a normalized entry as the knowledge-base document text (Finnish labels)."""
    lines = [
        f"Tunnus: {n['entry_id']}",
        f"Versio: {n['version']}",
        f"Korvaa: {n['replaces'] or '-'}",
        f"Tila: {n['status']}",
        f"Voimassa alkaen: {n['effective_date']}",
        f"Aihe: {n['topic']} - {topics.topic_label(n['topic'])}",
        f"Vastuuhenkilö: {n['owner_name']} ({n['owner_id']}), {n['owner_unit']}",
        f"Kysymys: {n['question']}",
        f"Vastaavat kysymykset: {'; '.join(n['paraphrases']) if n['paraphrases'] else '-'}",
        f"Vastaus: {n['answer']}",
        f"Lähde: {n['source']}",
        "Huomautus: Tämä on Koivurannan kaupungin esimerkkisisältö demoa varten.",
    ]
    return "\n".join(lines) + "\n"
