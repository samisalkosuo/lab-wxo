"""File-name codec for the cqa_store knowledge base (standard library only, no network).

The KB API only adds new files and nothing reads a document back, so every record is ONE new
file and everything a tool needs is in the FILE NAME. Five record types, fields separated by
'_' (no field contains '_'; words inside a field are joined with '-'):

  GAP_<CITY|NOTCITY>_<lang>_<yyyymmddhhmmss>_<key>_<word-word-...>.txt
                                       an unanswered-question event
  RES_<gap id>_<entry id>_v<n>.txt     a resolved event (U-002, L-A1B2C3)
  HC_<nnnnnn>_<lang>_NONE_<yyyymmdd>.txt   a handoff case (HC-nnnnnn)
  DIS_<gap id>_<yyyymmddhhmmss>.txt    a dismissed gap: hidden from every list
  PRO_<gap id>_<yyyymmddhhmmss>.txt    a not_city gap promoted to city

There are no topics. The slot of a GAP name that once held the topic now holds the category.
Older names with a topic code (GAP_PARK_..., HC_..._PARK_...) still decode: any code other than
NOTCITY is read as the category `city`, and the topic slot of an HC name is ignored.

Files that match none of the patterns (for example the placeholder README, or an old OFF_ file
from the removed officials record type) are ignored.

ASCII folding: `ASCII_FOLD_DEFAULT` decides whether non-ASCII letters are folded (a-diaeresis to
a, Cyrillic transliterated) before they go into a file name. The live check (2026-12-03,
plans/citizen-qa-shared-store-plan.md, Sub-task 1) showed that the instance accepts and lists
a-diaeresis, o-diaeresis, a-ring and Cyrillic names exactly as sent, so the default is False
(readable, original spelling). Set it to True, or pass `ascii_fold=True`, to fold anyway. Every
function that writes a name takes `ascii_fold=None` (use the default) so a caller can override.

Baseline data (data/unanswered.py) is never modified; live rows are added next to it and never
change a baseline count.
"""

import hashlib
import re
import unicodedata
from datetime import UTC, datetime

try:
    from .data import unanswered
except ImportError:
    from data import unanswered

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
_ENTRY_ID = re.compile(r"QA-\d{3}")
_GAP_NAME = re.compile(
    rf"GAP_(?P<code>[A-Z]+)_(?P<lang>[a-z]{{2,3}})_(?P<stamp>\d{{14}})_(?P<key>[0-9a-f]{{6}})"
    rf"_(?P<slug>{_WORD})\.txt")
# Entry ids in RES records already in the store may still carry an old topic (QA-PARK-006).
_RES_NAME = re.compile(
    r"RES_(?P<gap>(?:L-[0-9A-F]{6}|U-\d{3}))_(?P<entry>QA-(?:[A-Z]+-)?\d{3})_v(?P<version>\d+)\.txt")
_HC_NAME = re.compile(
    r"HC_(?P<num>\d{6})_(?P<lang>[a-z]{2,3})_(?P<code>[A-Z]+)_(?P<date>\d{8})\.txt")
_ACTION_NAME = re.compile(
    r"(?P<kind>DIS|PRO)_(?P<gap>(?:L-[0-9A-F]{6}|U-\d{3}))_(?P<stamp>\d{14})\.txt")

CATEGORY_CITY = "city"
CATEGORY_NOT_CITY = "not_city"
CATEGORIES = (CATEGORY_CITY, CATEGORY_NOT_CITY)
_CATEGORY_CODE = {CATEGORY_CITY: "CITY", CATEGORY_NOT_CITY: "NOTCITY"}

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


def normalize_language(language: str) -> str:
    """Two or three lower-case letters: 'Finnish' and 'fi' give 'fi'; anything else gives 'und'."""
    text = fold_text(language, True).strip().lower()
    if text in _LANG_NAMES:
        return _LANG_NAMES[text]
    match = re.fullmatch(r"([a-z]{2,3})(?:[-_][a-z0-9]+)?", text)
    return match.group(1) if match else "und"


def normalize_category(category: str | None) -> str:
    """'city' or 'not_city' (case and '-' tolerated); empty gives 'city'. Else ValueError."""
    text = (category or "").strip().lower().replace("-", "_") or CATEGORY_CITY
    if text not in CATEGORIES:
        raise ValueError(f"unknown category '{category}'; use city or not_city")
    return text


def category_filter(category: str | None) -> str | None:
    """None for 'all' (no filter), else the normalised category; empty means city."""
    text = (category or "").strip().lower()
    return None if text == "all" else normalize_category(text)


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def _check_length(name: str) -> str:
    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        raise ValueError(f"file name longer than {MAX_NAME_BYTES} bytes")
    return name


def encode_gap(category: str, language: str, tokens: list[str], key: str, when: datetime) -> str:
    """GAP file name. Words are dropped from the end until the name fits the byte limit."""
    code = _CATEGORY_CODE[normalize_category(category)]
    if not _KEY.fullmatch(key or ""):
        raise ValueError("key must be 6 lower-case hex characters")
    words = list(tokens)
    if not words:
        raise ValueError("no words to store")
    head = f"GAP_{code}_{normalize_language(language)}_{_stamp(when)}_{key}_"
    def size() -> int:
        return len((head + "-".join(words) + ".txt").encode("utf-8"))

    while len(words) > 1 and size() > MAX_NAME_BYTES:
        words.pop()
    return _check_length(head + "-".join(words) + ".txt")


def encode_res(gap_id: str, entry_id: str, version: int) -> str:
    if not _GAP_ID.fullmatch(gap_id or ""):
        raise ValueError("gap id must look like U-002 or L-A1B2C3")
    if not _ENTRY_ID.fullmatch(entry_id or ""):
        raise ValueError("entry id must look like QA-006")
    if int(version) < 1:
        raise ValueError("version must be 1 or higher")
    return _check_length(f"RES_{gap_id}_{entry_id}_v{int(version)}.txt")


def encode_hc(case_id: str, language: str, when: datetime) -> str:
    """HC file name. The old topic slot always holds NONE."""
    match = re.fullmatch(r"HC-(\d{6})", case_id or "")
    if not match:
        raise ValueError("case id must look like HC-123456")
    return _check_length(
        f"HC_{match.group(1)}_{normalize_language(language)}_NONE_{when.strftime('%Y%m%d')}.txt")


def _encode_action(kind: str, gap_id: str, when: datetime) -> str:
    if not _GAP_ID.fullmatch(gap_id or ""):
        raise ValueError("gap id must look like U-002 or L-A1B2C3")
    return _check_length(f"{kind}_{gap_id}_{_stamp(when)}.txt")


def encode_dis(gap_id: str, when: datetime) -> str:
    """DIS file name: the gap is hidden from every list."""
    return _encode_action("DIS", gap_id, when)


def encode_pro(gap_id: str, when: datetime) -> str:
    """PRO file name: a not_city gap is treated as city."""
    return _encode_action("PRO", gap_id, when)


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
        if not date:
            return None
        # Any code other than NOTCITY (CITY, or an old topic such as PARK) is the category city.
        category = CATEGORY_NOT_CITY if match["code"] == "NOTCITY" else CATEGORY_CITY
        return {"type": "GAP", "category": category, "language": match["lang"],
                "stamp": match["stamp"], "date": date, "key": match["key"],
                "gap_id": "L-" + match["key"].upper(), "tokens": match["slug"].split("-")}
    if match := _RES_NAME.fullmatch(name or ""):
        return {"type": "RES", "gap_id": match["gap"], "entry_id": match["entry"],
                "version": int(match["version"])}
    if match := _HC_NAME.fullmatch(name or ""):
        date = _date(match["date"])
        if not date:
            return None
        return {"type": "HC", "case_id": "HC-" + match["num"], "language": match["lang"],
                "date": date}
    if match := _ACTION_NAME.fullmatch(name or ""):
        date = _date(match["stamp"])
        if not date:
            return None
        return {"type": match["kind"], "gap_id": match["gap"], "stamp": match["stamp"],
                "date": date}
    return None


def decode_all(names) -> dict:
    """Decode every recognised name. Order is by file name, so the result is deterministic."""
    out: dict = {"gaps": [], "res": [], "hc": [], "dis": [], "pro": []}
    section = {"GAP": "gaps", "RES": "res", "HC": "hc", "DIS": "dis", "PRO": "pro"}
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


def dismissed_ids(decoded: dict) -> set[str]:
    """Gap ids with a DIS record: hidden from every list, whatever their category."""
    return {r["gap_id"] for r in decoded["dis"]}


def promoted_ids(decoded: dict) -> set[str]:
    """Gap ids with a PRO record: treated as category city."""
    return {r["gap_id"] for r in decoded["pro"]}


def effective_category(base: str, gap_id: str, decoded: dict) -> str:
    """city when the gap has a PRO record, else the category it was logged with."""
    return CATEGORY_CITY if gap_id in promoted_ids(decoded) else base


def gap_groups(decoded: dict) -> dict:
    """Live gaps by key: language and category of the first event, count, last date, words."""
    groups: dict = {}
    for event in sorted(decoded["gaps"], key=lambda e: (e["stamp"], e["key"])):
        group = groups.setdefault(event["key"], {
            "key": event["key"], "gap_id": event["gap_id"], "category": event["category"],
            "language": event["language"], "tokens": event["tokens"], "events": []})
        group["events"].append(event)
    for group in groups.values():
        group["times_asked"] = len(group["events"])
        group["last_asked"] = max(e["date"] for e in group["events"])
    return groups


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def match_key(tokens: list[str], category: str, language: str, decoded: dict) -> str | None:
    """Key of the live gap this restatement repeats, or None (never matches a baseline gap).

    Same category (a promoted gap counts as city) and language, and the best word overlap with
    any event of the gap must reach MATCH_THRESHOLD. The highest overlap wins; a tie goes to the
    lowest key. A resolved gap is closed, so a repeat starts a new gap. A dismissed gap stays
    hidden, so a repeat joins it and does not come back.
    """
    category = normalize_category(category)
    lang = normalize_language(language)
    resolved = resolved_ids(decoded)
    best_key, best_score = None, 0.0
    for key, group in sorted(gap_groups(decoded).items()):
        if group["gap_id"] in resolved or group["language"] != lang:
            continue
        if effective_category(group["category"], group["gap_id"], decoded) != category:
            continue
        score = max(jaccard(tokens, e["tokens"]) for e in group["events"])
        if score >= MATCH_THRESHOLD and score > best_score:
            best_key, best_score = key, score
    return best_key


def new_key(category: str, language: str, tokens: list[str], decoded: dict) -> str:
    """Deterministic 6-hex key for a new live gap; never reuses a key already in the store."""
    taken = {e["key"] for e in decoded["gaps"]}
    words = " ".join(sorted(tokens))
    base = f"{normalize_category(category)}|{normalize_language(language)}|{words}"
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
    return sum(len(decoded[k]) for k in ("gaps", "res", "hc", "dis", "pro"))


def _hidden_ids(decoded: dict) -> set[str]:
    return resolved_ids(decoded) | dismissed_ids(decoded)


def open_gap_rows(decoded: dict, category: str = "all") -> list[dict]:
    """Open live gaps (not resolved, not dismissed) in the same shape as the baseline rows.

    `category` is 'city', 'not_city' or 'all' (empty means city); the filter uses the effective
    category, so a promoted gap is a city row.
    """
    wanted = category_filter(category)
    hidden = _hidden_ids(decoded)
    rows = []
    for group in gap_groups(decoded).values():
        effective = effective_category(group["category"], group["gap_id"], decoded)
        if group["gap_id"] in hidden or (wanted and effective != wanted):
            continue
        rows.append({"gap_id": group["gap_id"], "language": group["language"],
                     "category": effective, "times_asked": group["times_asked"],
                     "last_asked": group["last_asked"], "question": " ".join(group["tokens"])})
    return rows


def find_gap(decoded: dict, gap_id: str) -> dict | None:
    """State of a baseline (U-nnn) or live (L-xxxxxx) gap, or None when no such gap exists.

    Keys: gap_id, base_category (as logged), category (effective), resolved, dismissed, promoted.
    """
    base = None
    if gap_id.startswith("U-"):
        base = next((g["category"] for g in unanswered.UNANSWERED if g["gap_id"] == gap_id), None)
    else:
        base = next((g["category"] for g in gap_groups(decoded).values()
                     if g["gap_id"] == gap_id), None)
    if base is None:
        return None
    return {"gap_id": gap_id, "base_category": base,
            "category": effective_category(base, gap_id, decoded),
            "resolved": gap_id in resolved_ids(decoded),
            "dismissed": gap_id in dismissed_ids(decoded),
            "promoted": gap_id in promoted_ids(decoded)}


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
def merge_gaps(decoded: dict, category: str = CATEGORY_CITY, limit: int = 10) -> list[dict]:
    """Baseline gaps (counts untouched) plus open live gaps, same sort rule, then the limit.

    `category` is 'city' (default, also empty), 'not_city' or 'all'. A baseline gap with a RES
    or DIS record is hidden; a baseline not_city gap with a PRO record is a city row; a live gap
    is a separate row and never changes the count of a baseline gap.
    """
    wanted = category_filter(category)
    hidden = _hidden_ids(decoded)
    rows = []
    for gap in unanswered.list_gaps("all"):
        effective = effective_category(gap["category"], gap["gap_id"], decoded)
        if gap["gap_id"] in hidden or (wanted and effective != wanted):
            continue
        rows.append({**gap, "category": effective})
    rows += open_gap_rows(decoded, category)
    rows.sort(key=lambda g: (-g["times_asked"], g["gap_id"]))
    return rows[:limit]
