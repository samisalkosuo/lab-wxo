"""File-name codec for the cqa_store knowledge base (standard library only, no network).

The KB API only adds new files and nothing reads a document back, so every record is ONE new
file and everything a tool needs is in the FILE NAME. Four record types, fields separated by
'_' (no field contains '_'; words inside a field are joined with '-'):

  GAP_<TOPIC>_<lang>_<yyyymmddhhmmss>_<key>_<word-word-...>.txt   an unanswered-question event
  RES_<gap id>_<entry id>_v<n>.txt                                a resolved event (U-002, L-A1B2C3)
  HC_<nnnnnn>_<lang>_<TOPIC|NONE>_<yyyymmdd>.txt                  a handoff case (HC-nnnnnn)
  OFF_<O-nnn>_<TOPIC-TOPIC>_<Name-Words>.txt                      an additional official

Files that match none of the patterns (for example the placeholder README) are ignored.

ASCII folding: `ASCII_FOLD_DEFAULT` decides whether non-ASCII letters are folded (a-diaeresis to
a, Cyrillic transliterated) before they go into a file name. The live check (2026-12-03,
plans/citizen-qa-shared-store-plan.md, Sub-task 1) showed that the instance accepts and lists
a-diaeresis, o-diaeresis, a-ring and Cyrillic names exactly as sent, so the default is False
(readable, original spelling). Set it to True, or pass `ascii_fold=True`, to fold anyway. Every
function that writes a name takes `ascii_fold=None` (use the default) so a caller can override.

Baseline data (data/unanswered.py, data/officials.py) is never modified; live rows are added next
to it and never change a baseline count.
"""

import hashlib
import re
import unicodedata
from datetime import UTC, datetime

try:
    from .data import officials, topics, unanswered
except ImportError:
    from data import officials, topics, unanswered

ASCII_FOLD_DEFAULT = False  # live check: non-ASCII names are accepted and listed as sent
MAX_NAME_BYTES = 140       # UTF-8 bytes incl. '.txt'; the live check accepted 255 (ASCII) and 122
MAX_SLUG_CHARS = 48        # joined words of a gap restatement
MAX_TOKENS = 8             # words kept from a restatement
MAX_TOKEN_CHARS = 20
MIN_TOKEN_CHARS = 2
MATCH_THRESHOLD = 0.5      # Jaccard overlap of words that joins a repeat to an open live gap
MAX_EVENTS_PER_KEY = 25    # gap events per live gap
MAX_EVENTS_TOTAL = 300     # all recognised records in the store

_LETTERS = re.compile(r"[^\W\d_]+")
_WORD = r"[^\W\d_]+(?:-[^\W\d_]+)*"
_KEY = re.compile(r"[0-9a-f]{6}")
_GAP_ID = re.compile(r"(?:L-[0-9A-F]{6}|U-\d{3})")
_ENTRY_ID = re.compile(r"QA-[A-Z]+-\d{3}")
_GAP_NAME = re.compile(
    rf"GAP_(?P<topic>[A-Z]+)_(?P<lang>[a-z]{{2,3}})_(?P<stamp>\d{{14}})_(?P<key>[0-9a-f]{{6}})"
    rf"_(?P<slug>{_WORD})\.txt")
_RES_NAME = re.compile(
    r"RES_(?P<gap>(?:L-[0-9A-F]{6}|U-\d{3}))_(?P<entry>QA-[A-Z]+-\d{3})_v(?P<version>\d+)\.txt")
_HC_NAME = re.compile(
    r"HC_(?P<num>\d{6})_(?P<lang>[a-z]{2,3})_(?P<topic>[A-Z]+)_(?P<date>\d{8})\.txt")
_OFF_NAME = re.compile(
    rf"OFF_(?P<id>O-\d{{3,4}})_(?P<topics>[A-Z]+(?:-[A-Z]+)*)_(?P<name>{_WORD})\.txt")

_EXTRA_FOLD = {"ß": "ss", "ø": "o", "æ": "ae", "œ": "oe", "đ": "d", "ł": "l", "þ": "th", "ð": "d"}
_CYRILLIC = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "j", "k", "l", "m", "n", "o", "p", "r",
     "s", "t", "u", "f", "h", "c", "ch", "sh", "sch", "", "y", "", "e", "ju", "ja"],
    strict=True))
_LANG_NAMES = {"finnish": "fi", "suomi": "fi", "english": "en", "swedish": "sv",
               "svenska": "sv", "russian": "ru"}


def now_utc() -> datetime:
    return datetime.now(UTC)


def _stamp(when: datetime) -> str:
    return when.strftime("%Y%m%d%H%M%S")


def _date(digits: str) -> str | None:
    """'20261203...' to '2026-12-03', or None when the first 8 digits are not a real date."""
    try:
        return datetime.strptime(digits[:8], "%Y%m%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Folding and sanitizing
# ---------------------------------------------------------------------------
def fold_text(text: str, ascii_fold: bool | None = None) -> str:
    """NFC-normalise; with folding also reduce to ASCII (case is kept, unknown symbols dropped)."""
    fold = ASCII_FOLD_DEFAULT if ascii_fold is None else ascii_fold
    text = unicodedata.normalize("NFC", text or "")
    if not fold:
        return text
    out = []
    for ch in text:
        low = ch.lower()
        if ch.isascii():
            out.append(ch)
            continue
        rep = _CYRILLIC.get(low)
        if rep is None:
            rep = _EXTRA_FOLD.get(low)
        if rep is None:
            rep = "".join(c for c in unicodedata.normalize("NFKD", ch) if c.isascii())
            out.append(rep)
            continue
        out.append(rep.capitalize() if ch != low else rep)
    return "".join(out)


def sanitize_tokens(text: str, ascii_fold: bool | None = None) -> list[str]:
    """Words of a restatement that are safe to store.

    A whitespace-separated chunk with a digit or an '@' is dropped as a whole (phone numbers,
    e-mail addresses, ids). The rest is folded, lower-cased and cut to letter runs; words shorter
    than 2 characters are dropped, long ones cut to 20, duplicates removed, and the list is cut
    at 8 words and 48 characters joined.
    """
    tokens: list[str] = []
    for chunk in (text or "").split():
        if "@" in chunk or any(c.isdigit() for c in chunk):
            continue
        for word in _LETTERS.findall(fold_text(chunk, ascii_fold).lower()):
            word = word[:MAX_TOKEN_CHARS]
            if len(word) < MIN_TOKEN_CHARS or word in tokens:
                continue
            if len(tokens) >= MAX_TOKENS or len("-".join([*tokens, word])) > MAX_SLUG_CHARS:
                return tokens
            tokens.append(word)
    return tokens


def sanitize_name(name: str, ascii_fold: bool | None = None) -> list[str]:
    """Words of a person's name (case kept, letters only, at most 4 words of 20 characters)."""
    words = [w[:MAX_TOKEN_CHARS] for w in _LETTERS.findall(fold_text(name, ascii_fold))]
    return [w for w in words if len(w) >= MIN_TOKEN_CHARS][:4]


def normalize_language(language: str) -> str:
    """Two or three lower-case letters: 'Finnish' and 'fi' give 'fi'; anything else gives 'und'."""
    text = fold_text(language, True).strip().lower()
    if text in _LANG_NAMES:
        return _LANG_NAMES[text]
    match = re.fullmatch(r"([a-z]{2,3})(?:[-_][a-z0-9]+)?", text)
    return match.group(1) if match else "und"


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def _check_length(name: str) -> str:
    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        raise ValueError(f"file name longer than {MAX_NAME_BYTES} bytes")
    return name


def encode_gap(topic: str, language: str, tokens: list[str], key: str, when: datetime) -> str:
    """GAP file name. Words are dropped from the end until the name fits the byte limit."""
    if topic not in topics.TOPICS:
        raise ValueError(f"unknown topic '{topic}'")
    if not _KEY.fullmatch(key or ""):
        raise ValueError("key must be 6 lower-case hex characters")
    words = list(tokens)
    if not words:
        raise ValueError("no words to store")
    head = f"GAP_{topic}_{normalize_language(language)}_{_stamp(when)}_{key}_"
    def size() -> int:
        return len((head + "-".join(words) + ".txt").encode("utf-8"))

    while len(words) > 1 and size() > MAX_NAME_BYTES:
        words.pop()
    return _check_length(head + "-".join(words) + ".txt")


def encode_res(gap_id: str, entry_id: str, version: int) -> str:
    if not _GAP_ID.fullmatch(gap_id or ""):
        raise ValueError("gap id must look like U-002 or L-A1B2C3")
    if not _ENTRY_ID.fullmatch(entry_id or ""):
        raise ValueError("entry id must look like QA-PARK-006")
    if int(version) < 1:
        raise ValueError("version must be 1 or higher")
    return _check_length(f"RES_{gap_id}_{entry_id}_v{int(version)}.txt")


def encode_hc(case_id: str, language: str, topic: str, when: datetime) -> str:
    match = re.fullmatch(r"HC-(\d{6})", case_id or "")
    if not match:
        raise ValueError("case id must look like HC-123456")
    code = (topic or "").strip().upper() or "NONE"
    if code != "NONE" and code not in topics.TOPICS:
        raise ValueError(f"unknown topic '{topic}'")
    return _check_length(
        f"HC_{match.group(1)}_{normalize_language(language)}_{code}_{when.strftime('%Y%m%d')}.txt")


def encode_off(official_id: str, name: str, topic_codes: list[str],
               ascii_fold: bool | None = None) -> str:
    if not re.fullmatch(r"O-\d{3,4}", official_id or ""):
        raise ValueError("official id must look like O-201")
    codes = [c.strip().upper() for c in topic_codes]
    if not codes or any(c not in topics.TOPICS for c in codes):
        raise ValueError("topics must be known topic codes")
    words = sanitize_name(name, ascii_fold)
    if not words:
        raise ValueError("name has no usable letters")
    return _check_length(f"OFF_{official_id}_{'-'.join(codes)}_{'-'.join(words)}.txt")


def body_text(record_type: str) -> str:
    """Document text of a record: fixed, so no question text or personal data reaches the index."""
    return f"cqa_store {record_type} record. The data of this record is in the file name.\n"


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------
def decode_name(name: str) -> dict | None:
    """Decode one file name to a record dict with a 'type' key, or None if it is not a record."""
    if match := _GAP_NAME.fullmatch(name or ""):
        date = _date(match["stamp"])
        if match["topic"] not in topics.TOPICS or not date:
            return None
        return {"type": "GAP", "topic": match["topic"], "language": match["lang"],
                "stamp": match["stamp"], "date": date, "key": match["key"],
                "gap_id": "L-" + match["key"].upper(), "tokens": match["slug"].split("-")}
    if match := _RES_NAME.fullmatch(name or ""):
        return {"type": "RES", "gap_id": match["gap"], "entry_id": match["entry"],
                "version": int(match["version"])}
    if match := _HC_NAME.fullmatch(name or ""):
        date = _date(match["date"])
        code = match["topic"]
        if not date or (code != "NONE" and code not in topics.TOPICS):
            return None
        return {"type": "HC", "case_id": "HC-" + match["num"], "language": match["lang"],
                "topic": None if code == "NONE" else code, "date": date}
    if match := _OFF_NAME.fullmatch(name or ""):
        codes = [c for c in match["topics"].split("-") if c in topics.TOPICS]
        if not codes:
            return None
        return {"type": "OFF", "official_id": match["id"],
                "name": " ".join(match["name"].split("-")), "topics": codes}
    return None


def decode_all(names) -> dict:
    """Decode every recognised name. Order is by file name, so the result is deterministic."""
    out: dict = {"gaps": [], "res": [], "hc": [], "off": []}
    section = {"GAP": "gaps", "RES": "res", "HC": "hc", "OFF": "off"}
    for name in sorted(set(names or [])):
        record = decode_name(name)
        if record:
            out[section[record["type"]]].append(record)
    return out


# ---------------------------------------------------------------------------
# Gaps: grouping, counting, open or resolved
# ---------------------------------------------------------------------------
def resolved_ids(decoded: dict) -> set[str]:
    return {r["gap_id"] for r in decoded["res"]}


def gap_groups(decoded: dict) -> dict:
    """Live gaps by key: language and topic of the first event, count, last date, words."""
    groups: dict = {}
    for event in sorted(decoded["gaps"], key=lambda e: (e["stamp"], e["key"])):
        group = groups.setdefault(event["key"], {
            "key": event["key"], "gap_id": event["gap_id"], "topic": event["topic"],
            "language": event["language"], "tokens": event["tokens"], "events": []})
        group["events"].append(event)
    for group in groups.values():
        group["times_asked"] = len(group["events"])
        group["last_asked"] = max(e["date"] for e in group["events"])
    return groups


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def match_key(tokens: list[str], topic: str, language: str, decoded: dict) -> str | None:
    """Key of the open live gap this restatement repeats, or None (never matches a baseline gap).

    Same topic and language, and the best word overlap with any event of the gap must reach
    MATCH_THRESHOLD. The highest overlap wins; a tie goes to the lowest key.
    """
    lang = normalize_language(language)
    resolved = resolved_ids(decoded)
    groups = gap_groups(decoded)
    best_key, best_score = None, 0.0
    for key in sorted(groups):
        group = groups[key]
        if group["gap_id"] in resolved or group["topic"] != topic or group["language"] != lang:
            continue
        score = max(jaccard(tokens, e["tokens"]) for e in group["events"])
        if score >= MATCH_THRESHOLD and score > best_score:
            best_key, best_score = key, score
    return best_key


def new_key(topic: str, language: str, tokens: list[str], decoded: dict) -> str:
    """Deterministic 6-hex key for a new live gap; never reuses a key already in the store."""
    taken = {e["key"] for e in decoded["gaps"]}
    base = f"{topic}|{normalize_language(language)}|{' '.join(sorted(tokens))}"
    salt = 0
    while True:
        text = base if salt == 0 else f"{base}|{salt}"
        key = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
        if key not in taken:
            return key
        salt += 1


def events_for_key(decoded: dict, key: str) -> int:
    return sum(1 for e in decoded["gaps"] if e["key"] == key)


def total_events(decoded: dict) -> int:
    return len(decoded["gaps"]) + len(decoded["res"]) + len(decoded["hc"])


def open_gap_rows(decoded: dict, topic: str = "") -> list[dict]:
    """Open live gaps in the same shape as the baseline rows in data/unanswered.py."""
    code = (topic or "").strip().upper()
    resolved = resolved_ids(decoded)
    rows = []
    for group in gap_groups(decoded).values():
        if group["gap_id"] in resolved or (code and group["topic"] != code):
            continue
        rows.append({"gap_id": group["gap_id"], "language": group["language"],
                     "topic_hint": group["topic"], "times_asked": group["times_asked"],
                     "last_asked": group["last_asked"], "question": " ".join(group["tokens"])})
    return rows


def handoff_cases(decoded: dict) -> list[dict]:
    """Handoff cases, one per case id (recording the same case again changes nothing)."""
    seen: dict = {}
    for case in decoded["hc"]:
        if case["case_id"] not in seen or case["date"] < seen[case["case_id"]]["date"]:
            seen[case["case_id"]] = case
    return [seen[k] for k in sorted(seen)]


# ---------------------------------------------------------------------------
# Merge with the baseline in the code
# ---------------------------------------------------------------------------
def merge_gaps(decoded: dict, topic: str = "", limit: int = 10) -> list[dict]:
    """Baseline gaps (counts untouched) plus open live gaps, same sort rule, then the limit.

    A baseline gap with a RES record is hidden; a live gap is a separate row and never changes
    the count of a baseline gap.
    """
    resolved = resolved_ids(decoded)
    rows = [dict(g) for g in unanswered.list_gaps(topic) if g["gap_id"] not in resolved]
    rows += open_gap_rows(decoded, topic)
    rows.sort(key=lambda g: (-g["times_asked"], g["gap_id"]))
    return rows[:limit]


def merge_officials(decoded: dict) -> list[dict]:
    """Baseline officials first, then store officials. A baseline id always wins a clash."""
    rows = [dict(o) for o in officials.OFFICIALS]
    taken = {o["official_id"] for o in rows}
    for off in sorted(decoded["off"], key=lambda o: o["official_id"]):
        if off["official_id"] not in taken:
            taken.add(off["official_id"])
            rows.append({"official_id": off["official_id"], "name": off["name"], "unit": "",
                         "topics": list(off["topics"])})
    return rows
