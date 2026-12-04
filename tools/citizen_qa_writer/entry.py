"""Entry format, filename rule and validation for Koivuranta Q&A entries.

One knowledge-base document = one version of one entry. Filename: QA-<nnn>_v<k>.txt.
Updates and retirement are new versions (the WXO API cannot replace or delete a single
document), so a version file is never overwritten.

Shared by cqa_validate_entry (preview) and, later, the write tool, so both apply the same rules.
"""

import re
from datetime import date

ENTRY_ID_RE = re.compile(r"^QA-(\d{3})$")
OWNER = "Koivurannan kaupunki"  # owner of every entry published through the maintainer agent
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
            "Entry id must look like QA-001 (QA and three digits).")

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
        f"Vastuuhenkilö: {OWNER}",
        f"Kysymys: {n['question']}",
        f"Vastaavat kysymykset: {'; '.join(n['paraphrases']) if n['paraphrases'] else '-'}",
        f"Vastaus: {n['answer']}",
        f"Lähde: {n['source']}",
        "Huomautus: Tämä on Koivurannan kaupungin esimerkkisisältö demoa varten.",
    ]
    return "\n".join(lines) + "\n"


def parse(text: str) -> dict:
    """Parse raw knowledge-base document text into entry fields."""
    key_map = {
        "tunnus": "entry_id",
        "versio": "version",
        "korvaa": "replaces",
        "tila": "status",
        "voimassa alkaen": "effective_date",
        "vastuuhenkilö": "owner",
        "vastuuhenkilo": "owner",
        "kysymys": "question",
        "vastaavat kysymykset": "paraphrases",
        "vastaus": "answer",
        "lähde": "source",
        "lahde": "source",
        "huomautus": "note",
    }
    fields: dict = {}
    current_key = None
    for line in (text or "").splitlines():
        m = re.match(r"^([^:]+):\s*(.*)$", line)
        if m and m.group(1).strip().lower() in key_map:
            current_key = key_map[m.group(1).strip().lower()]
            fields[current_key] = m.group(2).strip()
        elif current_key and current_key in ("answer", "question", "paraphrases", "source"):
            fields[current_key] += " " + line.strip()

    if "version" in fields:
        try:
            fields["version"] = int(fields["version"])
        except ValueError:
            pass
    if fields.get("replaces") == "-":
        fields["replaces"] = ""
    if "paraphrases" in fields:
        fields["paraphrases"] = _split_paraphrases(fields["paraphrases"])
    else:
        fields["paraphrases"] = []
    return fields
