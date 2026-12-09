"""Entry format, filename rule and validation for Koivuranta Q&A entries.

One knowledge-base document = one version of one entry. Filename: QA-<nnn>_v<k>.csv.
Updates and retirement are new versions (the WXO API cannot replace or delete a single
document), so a version file is never overwritten.

The document is a CSV file (UTF-8, LF line ends): a header row, then one row per phrasing, the
canonical question first and then each paraphrase. Every row carries the same answer and metadata,
so a retrieved row is complete on its own. The retrieval probe showed that the platform returns each
column as a "Header: value" label, so the header names in COLUMNS are what the citizen agent sees.

Shared by cqa_validate_entry (preview) and the write tool, so both apply the same rules.
"""

import csv
import io
import re
from datetime import date

ENTRY_ID_RE = re.compile(r"^QA-(\d{3})$")
OWNER = "Koivurannan kaupunki"  # owner of every entry published through the maintainer agent
STATUSES = ("voimassa", "kumottu")  # in force / revoked
MAX_FIELD = 2000
MAX_PARAPHRASES = 3  # per version: at most 4 rows, to limit the retrieval slots one entry takes
# Question, paraphrases, answer and source together. Keeps the ENT mirror of the entry within
# storecodec.ENT_MAX_SHARDS for any script (checked: ASCII 4, Cyrillic 5, CJK 9 shards at 2500).
MAX_TOTAL_CHARS = 2500
COLUMNS = ("Question", "Answer", "Entry", "Version", "Replaces", "Status", "Effective", "Source",
           "Owner")


def filename(entry_id: str, version: int) -> str:
    return f"{entry_id}_v{version}.csv"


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
    if len(paraphrases) > MAX_PARAPHRASES:
        bad("paraphrases", "TOO_MANY_PARAPHRASES",
            f"'paraphrases' has {len(paraphrases)} entries; the maximum is {MAX_PARAPHRASES}.")
    total = sum(len(v) for v in (question, answer, source, *paraphrases))
    if total > MAX_TOTAL_CHARS:
        bad("entry", "TOO_LONG_IN_TOTAL",
            f"Question, paraphrases, answer and source together are {total} characters; "
            f"the maximum is {MAX_TOTAL_CHARS}. Shorten the text.")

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
    """Render a normalized entry as the knowledge-base document text (CSV, see COLUMNS).

    One row per phrasing: the canonical question, then each paraphrase. An empty 'replaces' is
    written as '-'. The owner column is always OWNER.
    """
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for question in [n["question"], *n["paraphrases"]]:
        writer.writerow([question, n["answer"], n["entry_id"], n["version"], n["replaces"] or "-",
                         n["status"], n["effective_date"], n["source"], OWNER])
    return out.getvalue()


def parse(text: str) -> dict:
    """Parse knowledge-base document text (CSV from render) into entry fields.

    Returns entry_id, version (int when it is a number), replaces, status, effective_date, owner,
    question, paraphrases, answer and source; a field whose column is missing is left out. The
    metadata is read from the first row. An empty or header-only document gives only paraphrases [].
    """
    key_map = {
        "Question": "question", "Answer": "answer", "Entry": "entry_id", "Version": "version",
        "Replaces": "replaces", "Status": "status", "Effective": "effective_date",
        "Source": "source", "Owner": "owner",
    }
    rows = list(csv.DictReader(io.StringIO(text or "", newline="")))
    fields: dict = {"paraphrases": []}
    if not rows:
        return fields
    for column, key in key_map.items():
        if column in rows[0]:
            fields[key] = rows[0][column] or ""
    fields["paraphrases"] = [r["Question"] for r in rows[1:] if r.get("Question")]
    if "version" in fields:
        try:
            fields["version"] = int(fields["version"])
        except ValueError:
            pass
    if fields.get("replaces") == "-":
        fields["replaces"] = ""
    return fields
