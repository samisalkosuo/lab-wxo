"""Client for the cqa_store knowledge base: append one record as one new file, list the records.

Standard library only. Uses the per-package copy of kbclient.py (same convention as
tools/citizen_qa_writer: each tool package carries its own copy, the tests check they match).
`http` is any callable (method, url, headers, body) -> (status, text), so tests need no network.
Nothing here prints or returns the API key or the token.

Failure policy: a function that WRITES returns a result dict and never raises, so a store
failure cannot break a conversation; `Store.load()` raises KbError, and `merged_gaps` catches it
and falls back to the baseline in the code.
"""

import re
import time
from datetime import timedelta

try:
    from . import kbclient, storecodec
except ImportError:
    import kbclient
    import storecodec

STORE_KB_NAME = "cqa_store"
_KB_NAME_RE = re.compile(r"[A-Za-z0-9_]{1,64}")


def store_kb_name(connection: dict | None = None) -> str:
    """The store KB name: the optional `store_kb` value of the connection, else cqa_store.

    An override that is not 1 to 64 letters, digits or underscores is ignored, so a typo cannot
    point the tools at an unexpected name.
    """
    value = ((connection or {}).get("store_kb") or "").strip()
    return value if _KB_NAME_RE.fullmatch(value) else STORE_KB_NAME


# Live check: a new file is listed after about 2 s and the index is ready again after 4 to 7 s.
WAIT_SECONDS = 30
# After a write: a name that is too long for the index is accepted and listed, and only then the
# index goes to `error` (probe, Sub-task 0). Right after the write the status can still say `ready`
# from before the rebuild, so `ready` is believed only after a rebuild was seen or this long.
INDEX_CHECK_SECONDS = 15
INDEX_TRUST_READY_AFTER = 6


class Store:
    def __init__(self, client: "kbclient.KbClient", kb_id: str, sleep=time.sleep,
                 wait_seconds: int = WAIT_SECONDS):
        self.client = client
        self.kb_id = kb_id
        self.sleep = sleep
        self.wait_seconds = wait_seconds

    @classmethod
    def open(cls, api_key: str, base_url: str, iam_url: str = "", kb_name: str = STORE_KB_NAME,
             http=None, sleep=time.sleep, wait_seconds: int = WAIT_SECONDS) -> "Store":
        """Token, client and KB id. Raises KbError (AUTH_FAILED, NETWORK, KB_NOT_FOUND, ...)."""
        kw = {} if http is None else {"http": http}
        token = kbclient.get_token(api_key, iam_url, **kw)
        client = kbclient.KbClient(base_url, token, **kw)
        return cls(client, client.find_kb_id(kb_name), sleep, wait_seconds)

    def names(self) -> list[str]:
        return self.client.file_names(self.kb_id)

    def load(self) -> dict:
        """All recognised records, decoded. Raises KbError."""
        return storecodec.decode_all(self.names())

    def _wait(self) -> None:
        self.client.wait_ready(self.kb_id, seconds=self.wait_seconds, step=2, sleep=self.sleep)

    def index_status(self) -> str:
        """Current built-in index status ('ready', 'error', etc.). Raises KbError."""
        info = self.client.status(self.kb_id)
        fallback = "ready" if info.get("ready") else "unknown"
        return str(info.get("built_in_index_status") or fallback)

    def await_index(self, seconds: int = INDEX_CHECK_SECONDS, step: int = 2,
                    trust_ready_after: int = INDEX_TRUST_READY_AFTER) -> str:
        """Poll after a write; return 'error', 'ready' or the last status when the time is up.

        'ready' is returned only once a rebuild was seen or `trust_ready_after` seconds have
        passed, because the status can still show the old 'ready' right after the write.
        Raises KbError.
        """
        waited = 0
        saw_rebuilding = False
        while True:
            last = self.index_status()
            if last == "error":
                return last
            saw_rebuilding = saw_rebuilding or last != "ready"
            if last == "ready" and (saw_rebuilding or waited >= trust_ready_after):
                return last
            if waited >= seconds:
                return last
            self.sleep(step)
            waited += step

    def add(self, file_name: str, record_type: str, existing: list[str] | None = None) -> str:
        """Write one new file. Returns 'written' or 'exists' (nothing written). Raises KbError.

        The live check showed that a second write while the index is still rebuilding fails with
        HTTP 500. So the index is awaited before the write, and one failed write is retried once
        after waiting again. The write itself does not wait for the rebuild that it starts.
        """
        current = self.names() if existing is None else existing
        if file_name in current:
            return "exists"
        text = storecodec.body_text(record_type)
        self._wait()
        try:
            self.client.put_new_file(self.kb_id, file_name, text)
        except kbclient.KbError as exc:
            if exc.code != "WRITE_FAILED":
                raise
            self._wait()
            self.client.put_new_file(self.kb_id, file_name, text)
        return "written"


def _failed(exc: "kbclient.KbError") -> dict:
    return {"logged": False, "error_code": exc.code, "message": exc.message}


# ---------------------------------------------------------------------------
# Writes. Each returns a result dict, never raises.
# ---------------------------------------------------------------------------
def record_gap(store: Store, category: str, language: str, question: str,
               when=None) -> dict:
    """Log one unanswered question. Groups it with a live gap of the same category and language.

    `category` is 'city' or 'not_city' (empty means city). `question` is the citizen's raw question
    text; it is stored as given (digits and '@' included), shortened only to fit the file-name cap.
    Result: logged (bool), gap_id (L-xxxxxx), times_asked (events of that gap after this one),
    new_gap (bool), truncated (bool, the stored text is shorter than the given text), file_name;
    or logged False with a reason (UNKNOWN_CATEGORY, NO_WORDS, CAP_REACHED, INDEX_ERROR, or a
    KbError code).
    """
    try:
        code = storecodec.normalize_category(category)
    except ValueError as exc:
        return {"logged": False, "error_code": "UNKNOWN_CATEGORY", "message": str(exc)}
    try:
        text, truncated = storecodec.fit_question(question, code, language)
    except ValueError:
        return {"logged": False, "error_code": "NO_WORDS",
                "message": "The question text is empty."}
    when = when or storecodec.now_utc()
    try:
        names = store.names()
        decoded = storecodec.decode_all(names)
        if storecodec.total_events(decoded) >= storecodec.MAX_EVENTS_TOTAL:
            return {"logged": False, "error_code": "CAP_REACHED",
                    "message": "The store holds the maximum number of events."}
        key = storecodec.match_key(text, code, language, decoded)
        new_gap = key is None
        if new_gap:
            key = storecodec.new_key(code, language, text, decoded)
        elif storecodec.events_for_key(decoded, key) >= storecodec.MAX_EVENTS_PER_KEY:
            return {"logged": False, "error_code": "CAP_REACHED", "gap_id": "L-" + key.upper(),
                    "message": "This gap already holds the maximum number of events."}
        stamp_when = when
        for _ in range(10):  # a name that exists is a new file name one second later
            name = storecodec.encode_gap(code, language, text, key, stamp_when)
            if name not in names:
                break
            stamp_when = stamp_when + timedelta(seconds=1)
        else:
            return {"logged": False, "error_code": "NAME_TAKEN",
                    "message": "Could not find a free file name."}
        store.add(name, "GAP", names)
        if store.await_index() == "error":
            return {"logged": False, "error_code": "INDEX_ERROR",
                    "message": "The knowledge base index is in error state."}
    except kbclient.KbError as exc:
        return _failed(exc)
    except ValueError as exc:
        return {"logged": False, "error_code": "INVALID", "message": str(exc)}
    asked = storecodec.events_for_key(decoded, key) + 1
    return {"logged": True, "gap_id": "L-" + key.upper(), "times_asked": asked,
            "new_gap": new_gap, "truncated": truncated, "file_name": name}


def record_resolved(store: Store, gap_id: str, entry_id: str, version: int) -> dict:
    """Write the RES event that closes a gap (a live L-xxxxxx id or a baseline id such as U-002)."""
    try:
        name = storecodec.encode_res(gap_id, entry_id, version)
        result = store.add(name, "RES")
    except kbclient.KbError as exc:
        return {"resolved": False, "error_code": exc.code, "message": exc.message}
    except ValueError as exc:
        return {"resolved": False, "error_code": "INVALID", "message": str(exc)}
    return {"resolved": True, "gap_id": gap_id, "file_name": name,
            "already_recorded": result == "exists"}


def record_gap_action(store: Store, gap_id: str, action: str, when=None) -> dict:
    """Dismiss a gap or promote a not_city gap to city, by writing one DIS or PRO record.

    `action` is 'dismiss' or 'promote'; `gap_id` is L-xxxxxx or U-nnn (case and spaces are
    tolerated). Idempotent and never raises. Result keys: done (bool), gap_id, action,
    already_done (bool), file_name when a record was written; or done False with error_code
    INVALID_ACTION, INVALID_GAP_ID, GAP_NOT_FOUND, ALREADY_DISMISSED, ALREADY_RESOLVED,
    ALREADY_CITY (promote on a gap that is already city), or a KbError code.
    A repeat of the same action returns done True with already_done True and writes nothing.
    """
    kind = (action or "").strip().lower()
    gid = (gap_id or "").strip().upper()
    encode = {"dismiss": storecodec.encode_dis, "promote": storecodec.encode_pro}.get(kind)
    if encode is None:
        return {"done": False, "gap_id": gid, "action": kind, "error_code": "INVALID_ACTION",
                "message": "action must be dismiss or promote."}
    try:
        name = encode(gid, when or storecodec.now_utc())
    except ValueError as exc:
        return {"done": False, "gap_id": gid, "action": kind, "error_code": "INVALID_GAP_ID",
                "message": str(exc)}
    try:
        names = store.names()
        state = storecodec.find_gap(storecodec.decode_all(names), gid)
        if state is None:
            return {"done": False, "gap_id": gid, "action": kind, "error_code": "GAP_NOT_FOUND",
                    "message": f"No unanswered question has the id {gid}."}
        if state["dismissed"]:
            if kind == "dismiss":
                return {"done": True, "gap_id": gid, "action": kind, "already_done": True}
            return {"done": False, "gap_id": gid, "action": kind,
                    "error_code": "ALREADY_DISMISSED",
                    "message": f"{gid} is already dismissed."}
        if state["resolved"]:
            return {"done": False, "gap_id": gid, "action": kind,
                    "error_code": "ALREADY_RESOLVED",
                    "message": f"{gid} is already resolved by a published answer."}
        if kind == "promote":
            if state["promoted"]:
                return {"done": True, "gap_id": gid, "action": kind, "already_done": True}
            if state["category"] != storecodec.CATEGORY_NOT_CITY:
                return {"done": False, "gap_id": gid, "action": kind,
                        "error_code": "ALREADY_CITY",
                        "message": f"{gid} is already a valid city question."}
        written = store.add(name, "DIS" if kind == "dismiss" else "PRO", names)
    except kbclient.KbError as exc:
        return {"done": False, "gap_id": gid, "action": kind, "error_code": exc.code,
                "message": exc.message}
    return {"done": True, "gap_id": gid, "action": kind, "already_done": written == "exists",
            "file_name": name}


def record_handoff(store: Store, case_id: str, language: str, when=None) -> dict:
    """Record a handoff case. Idempotent: a case id already in the store is not written again."""
    try:
        names = store.names()
        known = {c["case_id"] for c in storecodec.decode_all(names)["hc"]}
        if case_id in known:
            return {"recorded": True, "case_id": case_id, "already_recorded": True}
        name = storecodec.encode_hc(case_id, language, when or storecodec.now_utc())
        store.add(name, "HC", names)
    except kbclient.KbError as exc:
        return {"recorded": False, "error_code": exc.code, "message": exc.message}
    except ValueError as exc:
        return {"recorded": False, "error_code": "INVALID", "message": str(exc)}
    return {"recorded": True, "case_id": case_id, "already_recorded": False, "file_name": name}


# ---------------------------------------------------------------------------
# Reads merged with the baseline. Store down means baseline only.
# ---------------------------------------------------------------------------
def _decoded_or_empty(store: Store | None) -> tuple[dict, bool]:
    empty = storecodec.decode_all([])
    if store is None:
        return empty, False
    try:
        return store.load(), True
    except kbclient.KbError:
        return empty, False


def merged_gaps(store: Store | None, category: str = "city",
                limit: int = 10) -> tuple[list[dict], bool]:
    """(rows, store_ok). With the store down or None the rows are the baseline alone.

    `category` is 'city' (default), 'not_city' or 'all'. Raises ValueError for another value.
    """
    decoded, ok = _decoded_or_empty(store)
    return storecodec.merge_gaps(decoded, category, limit), ok
