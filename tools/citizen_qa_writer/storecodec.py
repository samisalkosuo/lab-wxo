"""File-name codec for the cqa_store knowledge base (standard library only, no network).

The KB API only adds new files and nothing reads a document back, so every record is ONE new
file (an ENT record may be several shards) and everything a tool needs is in the FILE NAME.
Six record types, fields separated by '_':

  GAP_<CITY|NOTCITY>_<lang>_<yyyymmddhhmmss>_<key>_<payload>.txt
                                       an unanswered-question event; the payload is the raw
                                       question the citizen wrote (see below)
  RES_<gap id>_<entry id>_v<n>.txt     a resolved event (U-002, L-A1B2C3)
  HC_<nnnnnn>_<lang>_NONE_<yyyymmdd>.txt   a handoff case (HC-nnnnnn)
  DIS_<gap id>_<yyyymmddhhmmss>.txt    a dismissed gap: hidden from every list
  PRO_<gap id>_<yyyymmddhhmmss>.txt    a not_city gap promoted to city
  ENT_<QA-nnn>_v<n>_<part>of<total>_<payload>.txt
                                       a mirror of one published entry version (shards)

Payloads are the LAST field of a name, so a '_' inside base64url cannot break parsing. All names
are ASCII: the payload is base64url without padding, so the text of a question or an entry
(Finnish, Swedish, Russian, emoji, quotes, digits, '@') comes back exactly.

GAP payload: one marker character, then base64url. Marker '0' = the UTF-8 text, marker '1' = the
zlib-compressed UTF-8 text; the shorter of the two is written. The marker is a digit on purpose:
the old slug names (GAP_CITY_..._word-word.txt) never contain a digit, so they do not decode and
are ignored like any other garbage name.

ENT payload: base64url of zlib-compressed JSON of the normalized entry fields (`ENT_FIELDS`),
cut into shards of at most `ENT_SHARD_CHARS` characters; at most `ENT_MAX_SHARDS` shards. A set of
shards is used only when every part 1..total is present and the JSON checks out; an incomplete
or damaged set is ignored.

Limits (plans/citizen-qa-csv-and-raw-gaps-plan.md, Sub-task 0, result A): the index chunk size,
not the API, limits a file name. `cqa_store.yaml` sets chunk_size 2000, and every name is capped
at `MAX_NAME_BYTES` (1000). A longer name is not rejected by the KB: it is listed, then dropped,
and the index goes to `error`. So every encoder REFUSES (ValueError) to build a longer name.
`fit_question` shortens a question until its name fits and reports that it did.

Files that match none of the patterns (for example the placeholder README, an old OFF_ file or
an old GAP_ slug name) are ignored.

Baseline data (data/unanswered.py) is never modified; live rows are added next to it and never
change a baseline count.
"""

import base64
import hashlib
import json
import re
import unicodedata
import zlib
from datetime import UTC, datetime

try:
    from .data import unanswered
except ImportError:
    from data import unanswered

MAX_NAME_BYTES = 1000      # file name incl. '.txt' (all names are ASCII, so bytes = characters)
MAX_QUESTION_CHARS = 500   # raw question of a gap
MIN_WORD_CHARS = 2         # shorter words are not used for repeat matching
MATCH_THRESHOLD = 0.5      # Jaccard overlap of words that joins a repeat to an open live gap
MAX_ASKED_AS = 5           # distinct raw wordings listed with a live gap
MAX_EVENTS_PER_KEY = 25    # gap events per live gap
MAX_EVENTS_TOTAL = 300     # all recognised files in the store (every ENT shard counts as one)
ENT_SHARD_CHARS = 800      # payload characters per ENT shard (name stays near 830)
ENT_MAX_SHARDS = 12        # about 7000 bytes of compressed JSON; more is refused
ENT_MAX_PLAIN_BYTES = 100_000  # decoder limit for the inflated ENT JSON
ENT_FIELDS = ("entry_id", "version", "replaces", "status", "effective_date", "question",
              "paraphrases", "answer", "source")

_LETTERS = re.compile(r"[^\W\d_]+")
_B64 = r"[A-Za-z0-9_-]+"
_KEY = re.compile(r"[0-9a-f]{6}")
_GAP_ID = re.compile(r"(?:L-[0-9A-F]{6}|U-\d{3})")
_ENTRY_ID = re.compile(r"QA-\d{3}")
_GAP_NAME = re.compile(
    rf"GAP_(?P<code>CITY|NOTCITY)_(?P<lang>[a-z]{{2,3}})_(?P<stamp>\d{{14}})_(?P<key>[0-9a-f]{{6}})"
    rf"_(?P<payload>[01]{_B64})\.txt")
# Entry ids in RES records already in the store may still carry an old topic (QA-PARK-006).
_RES_NAME = re.compile(
    r"RES_(?P<gap>(?:L-[0-9A-F]{6}|U-\d{3}))_(?P<entry>QA-(?:[A-Z]+-)?\d{3})_v(?P<version>\d+)\.txt")
_HC_NAME = re.compile(
    r"HC_(?P<num>\d{6})_(?P<lang>[a-z]{2,3})_(?P<code>[A-Z]+)_(?P<date>\d{8})\.txt")
_ACTION_NAME = re.compile(
    r"(?P<kind>DIS|PRO)_(?P<gap>(?:L-[0-9A-F]{6}|U-\d{3}))_(?P<stamp>\d{14})\.txt")
_ENT_NAME = re.compile(
    rf"ENT_(?P<entry>QA-\d{{3}})_v(?P<version>\d+)_(?P<stamp>\d{{14}})_(?P<part>\d+)of(?P<total>\d+)"
    rf"_(?P<payload>{_B64})\.txt")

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
# Folding and payload helpers
# ---------------------------------------------------------------------------
def fold_text(text: str, ascii_fold: bool = False) -> str:
    """NFC-normalise; with folding also reduce to ASCII (case is kept, unknown symbols dropped)."""
    text = unicodedata.normalize("NFC", text or "")
    if not ascii_fold:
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


def _b64(data: bytes) -> str:
    """base64url without padding."""
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    """Inverse of `_b64`. Raises ValueError on a string that is not valid base64url."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _inflate(data: bytes, limit: int) -> bytes:
    """zlib-decompress `data` to at most `limit` bytes. Raises ValueError otherwise."""
    inflater = zlib.decompressobj()
    try:
        out = inflater.decompress(data, limit + 1)
    except zlib.error as exc:
        raise ValueError("not zlib data") from exc
    if len(out) > limit or inflater.unconsumed_tail or not inflater.eof:
        raise ValueError("zlib data too long or incomplete")
    return out


def _pack_text(text: str) -> str:
    """GAP payload: marker '0' + base64url(text) or marker '1' + base64url(zlib(text)), shorter."""
    raw = text.encode("utf-8")
    plain = "0" + _b64(raw)
    packed = "1" + _b64(zlib.compress(raw, 9))
    return packed if len(packed) < len(plain) else plain


def _unpack_text(payload: str) -> str | None:
    """Inverse of `_pack_text`; None when the payload is damaged, empty or over the 500 cap."""
    try:
        data = _unb64(payload[1:])
        if payload[0] == "1":
            data = _inflate(data, MAX_QUESTION_CHARS * 4)
        text = data.decode("utf-8")
    except ValueError:
        return None
    if not text.strip() or len(text) > MAX_QUESTION_CHARS:
        return None
    return text


def match_words(text: str) -> list[str]:
    """Words used to match a repeat: letter runs, lower-cased, 2+ characters, no duplicates.

    For matching only. Digits and '@' stay in the stored text; they just do not count here.
    """
    return sorted({w for w in _LETTERS.findall((text or "").lower()) if len(w) >= MIN_WORD_CHARS})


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
    """Refuse a name over the cap: the KB would drop it silently and break its index."""
    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        raise ValueError(f"file name longer than {MAX_NAME_BYTES} bytes")
    return name


def _gap_head(code: str, language: str, key: str, stamp: str) -> str:
    return f"GAP_{code}_{normalize_language(language)}_{stamp}_{key}_"


def fit_question(text: str, category: str, language: str) -> tuple[str, bool]:
    """The raw question as it will be stored, and whether it had to be shortened.

    The text is stripped, cut to `MAX_QUESTION_CHARS` and then cut further until the GAP file
    name fits `MAX_NAME_BYTES`. Returns (text, truncated). Raises ValueError for an empty text or
    an unknown category.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("no question text to store")
    code = _CATEGORY_CODE[normalize_category(category)]
    room = MAX_NAME_BYTES - len(_gap_head(code, language, "000000", "0" * 14)) - len(".txt")
    truncated = len(text) > MAX_QUESTION_CHARS
    text = text[:MAX_QUESTION_CHARS].rstrip()
    if len(_pack_text(text)) > room:
        truncated = True
        low, high = 1, len(text)
        while low < high:  # largest prefix that fits (compression is only roughly monotonic)
            mid = (low + high + 1) // 2
            if len(_pack_text(text[:mid].rstrip())) <= room:
                low = mid
            else:
                high = mid - 1
        text = text[:low].rstrip()
        while len(text) > 1 and len(_pack_text(text)) > room:
            text = text[:-1].rstrip()
    return text, truncated


def encode_gap(category: str, language: str, text: str, key: str, when: datetime) -> str:
    """GAP file name carrying `text` exactly. Raises ValueError, never shortens by itself.

    Refuses an empty text, a text over `MAX_QUESTION_CHARS` and a name over `MAX_NAME_BYTES`
    (use `fit_question` first to shorten a long question).
    """
    code = _CATEGORY_CODE[normalize_category(category)]
    if not _KEY.fullmatch(key or ""):
        raise ValueError("key must be 6 lower-case hex characters")
    if not (text or "").strip():
        raise ValueError("no question text to store")
    if len(text) > MAX_QUESTION_CHARS:
        raise ValueError(f"question longer than {MAX_QUESTION_CHARS} characters")
    return _check_length(_gap_head(code, language, key, _stamp(when)) + _pack_text(text) + ".txt")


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


def encode_ent(entry: dict, when: datetime | None = None) -> list[str]:
    """ENT shard file names for one published entry version, in part order.

    `entry` is the normalized dict of `entry.validate` (the `ENT_FIELDS` are used, others are
    ignored). All shards of one write carry the same time stamp (`when`, default now), so that
    `merge_entries` can tell a newer record of the same entry version from a stale one. Raises
    ValueError for a missing or malformed field, and for an entry that needs more than
    `ENT_MAX_SHARDS` shards. All shards must be written; a partial set is ignored.
    """
    missing = [f for f in ENT_FIELDS if f not in entry]
    if missing:
        raise ValueError(f"entry field missing: {', '.join(missing)}")
    entry_id = entry["entry_id"]
    if not _ENTRY_ID.fullmatch(entry_id or ""):
        raise ValueError("entry id must look like QA-006")
    version = int(entry["version"])
    if version < 1:
        raise ValueError("version must be 1 or higher")
    paraphrases = entry["paraphrases"]
    if not isinstance(paraphrases, list) or not all(isinstance(p, str) for p in paraphrases):
        raise ValueError("paraphrases must be a list of text")
    text_fields = [f for f in ENT_FIELDS if f not in ("version", "paraphrases")]
    if not all(isinstance(entry[f], str) for f in text_fields):
        raise ValueError("entry fields other than version and paraphrases must be text")
    data = {f: entry[f] for f in ENT_FIELDS}
    data["version"] = version
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    payload = _b64(zlib.compress(blob.encode("utf-8"), 9))
    chunks = [payload[i:i + ENT_SHARD_CHARS] for i in range(0, len(payload), ENT_SHARD_CHARS)]
    if len(chunks) > ENT_MAX_SHARDS:
        raise ValueError(f"entry needs {len(chunks)} shards; the maximum is {ENT_MAX_SHARDS}")
    stamp = _stamp(when or now_utc())
    return [_check_length(f"ENT_{entry_id}_v{version}_{stamp}_{i}of{len(chunks)}_{chunk}.txt")
            for i, chunk in enumerate(chunks, start=1)]


def body_text(record_type: str) -> str:
    """Document text of a record: fixed, so no question text or personal data reaches the index."""
    return f"cqa_store {record_type} record. The data of this record is in the file name.\n"


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------
def decode_name(name: str) -> dict | None:
    """Decode one file name to a record dict with a 'type' key, or None if it is not a record.

    A GAP record carries the raw text as 'question'. An ENT record is one shard (entry_id,
    version, part, total, payload); use `merge_entries` to turn shards into entries.
    """
    if match := _GAP_NAME.fullmatch(name or ""):
        date = _date(match["stamp"])
        question = _unpack_text(match["payload"])
        if not date or question is None:
            return None
        category = CATEGORY_NOT_CITY if match["code"] == "NOTCITY" else CATEGORY_CITY
        return {"type": "GAP", "category": category, "language": match["lang"],
                "stamp": match["stamp"], "date": date, "key": match["key"],
                "gap_id": "L-" + match["key"].upper(), "question": question}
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
    if match := _ENT_NAME.fullmatch(name or ""):
        version, part, total = (int(match[k]) for k in ("version", "part", "total"))
        if version < 1 or not 1 <= part <= total <= ENT_MAX_SHARDS or not _date(match["stamp"]):
            return None
        return {"type": "ENT", "entry_id": match["entry"], "version": version,
                "stamp": match["stamp"], "part": part, "total": total,
                "payload": match["payload"]}
    return None


def decode_all(names) -> dict:
    """Decode every recognised name. Order is by file name, so the result is deterministic."""
    out: dict = {"gaps": [], "res": [], "hc": [], "dis": [], "pro": [], "ent": []}
    section = {"GAP": "gaps", "RES": "res", "HC": "hc", "DIS": "dis", "PRO": "pro", "ENT": "ent"}
    for name in sorted(set(names or [])):
        record = decode_name(name)
        if record:
            out[section[record["type"]]].append(record)
    return out


def _decode_entry(payload: str) -> dict | None:
    """The entry dict of a complete ENT payload, or None when it is damaged or malformed."""
    try:
        data = json.loads(_inflate(_unb64(payload), ENT_MAX_PLAIN_BYTES).decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(data, dict) or any(f not in data for f in ENT_FIELDS):
        return None
    paraphrases = data["paraphrases"]
    texts = [data[f] for f in ENT_FIELDS if f not in ("version", "paraphrases")]
    if (not all(isinstance(t, str) for t in texts) or not isinstance(paraphrases, list)
            or not all(isinstance(p, str) for p in paraphrases)
            or not isinstance(data["version"], int) or isinstance(data["version"], bool)):
        return None
    return {f: data[f] for f in ENT_FIELDS}


def merge_entries(decoded: dict) -> list[dict]:
    """Entry dicts (the `ENT_FIELDS`) of every complete ENT shard set, sorted by id and version.

    A set is complete when parts 1..total are all present; its JSON must decode and agree with
    the entry id and version of the file names. An incomplete or damaged set is ignored. When
    several complete sets exist for one entry version (an id used again after the entry
    knowledge base was reset, or a retry), the newest time stamp wins; for equal stamps the set
    with the fewest shards, then the first in name order.
    """
    sets: dict = {}
    for rec in sorted(decoded.get("ent", []), key=lambda r: (r["part"], r["payload"])):
        sets.setdefault((rec["entry_id"], rec["version"], rec["stamp"], rec["total"]),
                        {}).setdefault(rec["part"], rec["payload"])
    entries: dict = {}
    order = sorted(sets.items(), key=lambda kv: (kv[0][0], kv[0][1], -int(kv[0][2]), kv[0][3]))
    for (entry_id, version, _stamp_value, total), parts in order:
        if (entry_id, version) in entries or len(parts) != total:
            continue
        entry = _decode_entry("".join(parts[i] for i in range(1, total + 1)))
        if entry and entry["entry_id"] == entry_id and entry["version"] == version:
            entries[(entry_id, version)] = entry
    return [entries[k] for k in sorted(entries)]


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
    """Live gaps by key.

    Each group has the language and category of the first event, the full first raw question
    (`question`), up to `MAX_ASKED_AS` distinct raw wordings in the order asked (`asked_as`, the
    first one included), the count, the last date and the events.
    """
    groups: dict = {}
    for event in sorted(decoded["gaps"], key=lambda e: (e["stamp"], e["key"], e["question"])):
        group = groups.setdefault(event["key"], {
            "key": event["key"], "gap_id": event["gap_id"], "category": event["category"],
            "language": event["language"], "question": event["question"], "events": []})
        group["events"].append(event)
    for group in groups.values():
        group["times_asked"] = len(group["events"])
        group["last_asked"] = max(e["date"] for e in group["events"])
        wordings = list(dict.fromkeys(e["question"] for e in group["events"]))
        group["asked_as"] = wordings[:MAX_ASKED_AS]
    return groups


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def match_key(text: str, category: str, language: str, decoded: dict) -> str | None:
    """Key of the live gap this raw question repeats, or None (never matches a baseline gap).

    Words come from the raw text (`match_words`). Same category (a promoted gap counts as city)
    and language, and the best word overlap with any event of the gap must reach
    MATCH_THRESHOLD. The highest overlap wins; a tie goes to the lowest key. A resolved gap is
    closed, so a repeat starts a new gap. A dismissed gap stays hidden, so a repeat joins it and
    does not come back.
    """
    category = normalize_category(category)
    lang = normalize_language(language)
    words = match_words(text)
    resolved = resolved_ids(decoded)
    best_key, best_score = None, 0.0
    for key, group in sorted(gap_groups(decoded).items()):
        if group["gap_id"] in resolved or group["language"] != lang:
            continue
        if effective_category(group["category"], group["gap_id"], decoded) != category:
            continue
        score = max(jaccard(words, match_words(e["question"])) for e in group["events"])
        if score >= MATCH_THRESHOLD and score > best_score:
            best_key, best_score = key, score
    return best_key


def new_key(category: str, language: str, text: str, decoded: dict) -> str:
    """Deterministic 6-hex key for a new live gap; never reuses a key already in the store."""
    taken = {e["key"] for e in decoded["gaps"]}
    words = " ".join(match_words(text)) or text
    base = f"{normalize_category(category)}|{normalize_language(language)}|{words}"
    salt = 0
    while True:
        seed = base if salt == 0 else f"{base}|{salt}"
        key = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:6]
        if key not in taken:
            return key
        salt += 1


def events_for_key(decoded: dict, key: str) -> int:
    return sum(1 for e in decoded["gaps"] if e["key"] == key)


def total_events(decoded: dict) -> int:
    """Recognised files in the store: gap, RES, HC, DIS, PRO events and ENT shards."""
    return sum(len(decoded[k]) for k in ("gaps", "res", "hc", "dis", "pro", "ent"))


def _hidden_ids(decoded: dict) -> set[str]:
    return resolved_ids(decoded) | dismissed_ids(decoded)


def open_gap_rows(decoded: dict, category: str = "all") -> list[dict]:
    """Open live gaps (not resolved, not dismissed) in the same shape as the baseline rows.

    A row has the baseline keys plus `asked_as`. `question` is the full first raw question.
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
                     "last_asked": group["last_asked"], "question": group["question"],
                     "asked_as": group["asked_as"]})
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
