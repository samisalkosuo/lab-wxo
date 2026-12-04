"""Live check of the cqa_store knowledge base (Sub-task 1 of plans/citizen-qa-shared-store-plan.md).

Run from the repo root:

    python scripts/probe_cqa_store.py

It uses the same connection mechanism as `python wxodemo.py` (env.cfg: WXO_API_KEY, WXO_URL,
WXO_ENV_NAME, WXO_ENV_TYPE, read through wxodemo.config.load_config). Nothing else is read and
no key or token is printed (both are registered with the log masker).

What it does:

1. Finds the knowledge base `cqa_store`. If it does not exist it imports it from
   knowledge/citizen-qa-store/cqa_store.yaml with the `orchestrate` CLI, which also shows that the
   import with one placeholder document works.
2. Writes probe files one after the other. For each it reports whether the PUT was accepted,
   whether the status call lists it and under exactly the name sent, how many seconds it took to
   appear in the listing, and how many seconds until the index is 'ready' again (a ready state
   is only trusted after a 'rebuilding' state was seen or 10 seconds have passed). Names:
   ASCII of increasing length (60 to 255), the real record shapes (GAP/RES/HC/DIS/PRO) and
   non-ASCII names (a-diaeresis, o-diaeresis, a-ring, Cyrillic).
3. Writes two files back to back without waiting, to see whether a second write during a
   rebuild is accepted.

THE API CANNOT DELETE A DOCUMENT, so the probe files stay in cqa_store. Every name starts with
PROBE_<run id>_ and matches none of the record patterns, so the tools ignore them. To start
clean afterwards, remove the KB before the real deploy:
    orchestrate knowledge-bases remove --name cqa_store

Run it once and paste the whole output (SUMMARY block included) into the chat.
"""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
# src/ must come first: the root-level wxodemo.py script would otherwise shadow the package.
for _path in (_REPO_ROOT, _REPO_ROOT / "src"):
    if str(_path) in sys.path:
        sys.path.remove(str(_path))
    sys.path.insert(0, str(_path))

from tools.citizen_qa import kbclient, storecodec  # noqa: E402

from wxodemo import adk  # noqa: E402
from wxodemo.chats import ExportError, get_token  # noqa: E402
from wxodemo.config import UsageError, load_config  # noqa: E402
from wxodemo.logging_setup import register_secret  # noqa: E402

KB_NAME = "cqa_store"
KB_YAML = _REPO_ROOT / "knowledge" / "citizen-qa-store" / "cqa_store.yaml"
POLL_SECONDS = 2
MAX_WAIT_SECONDS = 150
TRUST_READY_AFTER = 10


def say(text: str = "") -> None:
    print(text, flush=True)


def kb_ids(client: kbclient.KbClient) -> list[str]:
    status, text = client.http("GET", client.api, client.headers, None)
    if status != 200:
        raise kbclient.KbError("API_ERROR", f"Listing knowledge bases failed (HTTP {status}).")
    import json

    data = json.loads(text)
    items = data if isinstance(data, list) else data.get("knowledge_bases", [])
    return [k["id"] for k in items if k.get("name") == KB_NAME]


def probe_names(run: str) -> list[tuple[str, str]]:
    """(label, file name) pairs. Every name starts with PROBE_<run>_ ."""
    when = datetime(2026, 12, 3, 6, 56, 58, tzinfo=UTC)
    p = f"PROBE_{run}_"

    def pad(head: str, size: int, filler: str = "a") -> str:
        """`head` plus filler and '.txt', `size` characters in total."""
        return head + filler * max(1, size - len(head) - 4) + ".txt"

    gap = storecodec.encode_gap("city", "en", ["fishing", "permit", "lake"], "a1b2c3", when)
    res = storecodec.encode_res("U-002", "QA-013", 1)
    hc = storecodec.encode_hc("HC-123456", "fi", when)
    dis = storecodec.encode_dis("U-002", when)
    pro = storecodec.encode_pro("U-006", when)
    return [
        ("ascii short", f"{p}ascii.txt"),
        ("real GAP shape", p + gap),
        ("real RES shape", p + res),
        ("real HC shape", p + hc),
        ("real DIS shape", p + dis),
        ("real PRO shape", p + pro),
        ("ascii 60 chars", pad(p + "len60-", 60)),
        ("ascii 100 chars", pad(p + "len100-", 100)),
        ("ascii 140 chars", pad(p + "len140-", 140)),
        ("ascii 200 chars", pad(p + "len200-", 200)),
        ("ascii 255 chars", pad(p + "len255-", 255)),
        ("a/o diaeresis, a ring", f"{p}GAP_CITY_fi_j\u00e4lkeen-\u00e4\u00f6-\u00e5ke.txt"),
        ("cyrillic",
         f"{p}GAP_NOTCITY_ru_\u043a\u0430\u043a-\u043f\u043e\u043b\u0443\u0447\u0438\u0442\u044c.txt"),
        ("non-ascii long (a-diaeresis)", pad(p + "\u00e4-", 50, "\u00e4")),
        ("cyrillic long", pad(p + "\u0436-", 70, "\u0436")),
    ]


def listed_state(client: kbclient.KbClient, kb_id: str, name: str) -> tuple[str, dict]:
    info = client.status(kb_id)
    docs = info.get("documents") or []
    names = [d.get("metadata", {}).get("original_file_name", "") for d in docs]
    if name in names:
        return "as sent", info
    close = [n for n in names if n.casefold() == name.casefold() or n.endswith(name[-12:])]
    if close:
        return f"CHANGED to {ascii(close[0])}", info
    return "not listed", info


def probe_one(client: kbclient.KbClient, kb_id: str, label: str, name: str) -> dict:
    row = {"label": label, "chars": len(name), "bytes": len(name.encode("utf-8")),
           "put": "", "listed": "", "seconds_to_listed": None, "seconds_to_ready": None}
    started = time.monotonic()
    try:
        client.put_new_file(kb_id, name, storecodec.body_text("PROBE"))
        row["put"] = "accepted"
    except kbclient.KbError as exc:
        row["put"] = f"REJECTED: {exc.message}"
        row["listed"] = "-"
        return row
    listed_at = ready_at = None
    saw_rebuilding = False
    while time.monotonic() - started < MAX_WAIT_SECONDS:
        state, info = listed_state(client, kb_id, name)
        now = time.monotonic() - started
        if listed_at is None and state != "not listed":
            listed_at, row["listed"] = now, state
        index = str(info.get("built_in_index_status") or ("ready" if info.get("ready") else ""))
        saw_rebuilding = saw_rebuilding or index not in ("ready", "")
        trusted = saw_rebuilding or now >= TRUST_READY_AFTER
        if listed_at is not None and index == "ready" and trusted:
            ready_at = now
            break
        time.sleep(POLL_SECONDS)
    row["listed"] = row["listed"] or f"not listed after {MAX_WAIT_SECONDS}s"
    row["seconds_to_listed"] = None if listed_at is None else round(listed_at, 1)
    row["seconds_to_ready"] = None if ready_at is None else round(ready_at, 1)
    return row


def back_to_back(client: kbclient.KbClient, kb_id: str, run: str) -> list[str]:
    out = []
    for i in (1, 2):
        name = f"PROBE_{run}_burst-{i}.txt"
        try:
            client.put_new_file(kb_id, name, storecodec.body_text("PROBE"))
            out.append(f"burst-{i}: accepted")
        except kbclient.KbError as exc:
            out.append(f"burst-{i}: REJECTED ({exc.message})")
    return out


def ensure_kb(cfg, client: kbclient.KbClient) -> str:
    ids = kb_ids(client)
    if len(ids) == 1:
        say(f"Knowledge base {KB_NAME}: found.")
        return ids[0]
    if len(ids) > 1:
        raise UsageError(f"{KB_NAME} exists {len(ids)} times; remove the extra ones first.")
    say(f"Knowledge base {KB_NAME}: not found, importing {KB_YAML.relative_to(_REPO_ROOT)} ...")
    adk.login(cfg)
    started = time.monotonic()
    adk.run_orchestrate(["knowledge-bases", "import", "-f", str(KB_YAML)])
    say(f"Import finished in {time.monotonic() - started:.1f}s (one placeholder document).")
    ids = kb_ids(client)
    if len(ids) != 1:
        raise UsageError(f"Expected exactly one {KB_NAME} after the import, found {len(ids)}.")
    return ids[0]


def main() -> int:
    try:
        cfg = load_config()
    except UsageError as exc:
        print(f"Cannot read the connection settings: {exc}", file=sys.stderr)
        return 2
    register_secret(cfg.api_key)
    try:
        client = kbclient.KbClient(cfg.url, get_token(cfg))
        kb_id = ensure_kb(cfg, client)
        before = client.file_names(kb_id)
    except (ExportError, kbclient.KbError, UsageError, adk.AdkError) as exc:
        print(f"Probe stopped: {exc}", file=sys.stderr)
        return 1

    run = datetime.now(UTC).strftime("%H%M%S")
    say(f"Run id {run}. Files in {KB_NAME} before the probe: {len(before)}.")
    say(f"Probe files are named PROBE_{run}_... and cannot be deleted through the API.\n")

    rows = []
    try:
        for label, name in probe_names(run):
            say(f"- {label} ({len(name)} chars, {len(name.encode('utf-8'))} bytes)")
            row = probe_one(client, kb_id, label, name)
            rows.append(row)
            say(f"    put: {row['put']}; listed: {row['listed']}; "
                f"listed after {row['seconds_to_listed']}s; ready after {row['seconds_to_ready']}s")
        say("\nTwo writes back to back (no waiting between):")
        burst = back_to_back(client, kb_id, run)
        for line in burst:
            say(f"    {line}")
    except kbclient.KbError as exc:
        print(f"Probe stopped part-way: {exc.message}", file=sys.stderr)
        return 1

    say("\n=== SUMMARY (paste this) ===")
    say(f"run={run} kb={KB_NAME} python={sys.version.split()[0]}")
    say("label | chars | bytes | put | listed | s_to_listed | s_to_ready")
    for r in rows:
        say(f"{r['label']} | {r['chars']} | {r['bytes']} | {r['put']} | {r['listed']} | "
            f"{r['seconds_to_listed']} | {r['seconds_to_ready']}")
    say("burst: " + " / ".join(burst))
    return 0


if __name__ == "__main__":
    sys.exit(main())
