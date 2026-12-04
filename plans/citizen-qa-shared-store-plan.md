# Plan: Shared store for the Citizen QA scenario (unanswered questions, handoff cases)

> **Superseded in part (2026-12-04):** [`citizen-qa-no-topics-plan.md`](citizen-qa-no-topics-plan.md) removes topics from the store records: the topic slot of `GAP_...` names now holds a category (`CITY` or `NOTCITY`), `HC_...` records always write `NONE` there, entry ids in `RES_...` records are `QA-nnn`, and two new record types, `DIS_...` (dismiss) and `PRO_...` (promote), are added. Older records with a topic code still decode as `city`. Statements below about topic codes, `topic_hint` and topic-based gap lists are historical.

> **Revision 2026-12-03 (user decision, see Sub-task 4):** there are no named users any more.
> The logged-in WXO user of the maintainer agent is assumed to be a city official who may update the
> knowledge base, and the user of the citizen agent is a citizen (custom chat app or WXO alike).
> The officials directory, the topic-based authority check and the `OFF_` store records are
> removed instead of moved to the store; new entries are owned by `Koivurannan kaupunki`. This
> **supersedes** every statement below about officials, `O-101` to `O-106`, `OFF_` records,
> `cqa_check_official_authority` and "existing prompts, docs and tests stay unchanged" **for the
> official/owner part only**. Documentation, slides and evaluation cases for scene 9, scene 10 and
> CQA-009 are updated in this work, each change shown to the user first (Sub-task 6). Everything
> else in the "existing scenario stays as is" constraint still holds.

## Overview

Today only the knowledge base `cqa_city_faq` is real shared data. Three tools read or write
static mock data inside the tool code (`tools/citizen_qa/`):

| Tool | Mock today | Why the maintainer sees nothing from a live chat |
|---|---|---|
| `cqa_list_unanswered_questions` | 5 fixed gaps in `data/unanswered.py` | The citizen agent never records a miss |
| `cqa_create_handoff_case` | Case id from a hash, nothing stored | Nothing persists |
| `cqa_check_official_authority` | 6 fixed officials in `data/officials.py` | Directory cannot change without a code change |

Tools run in isolated, short-lived processes, so they cannot keep state themselves
(`plans/citizen-qa-plan.md`, "nothing persists between calls"). The goal is one shared store
that both agents and the publish flow work from. It has two purposes: **strengthen the demo**
(a question a citizen could not get answered shows up for the maintainer, and publishing an
entry closes it) and **allow ad-hoc use cases** (new gaps, new officials, recorded handoff cases
without a code change).

### Hard constraint: existing scenario keeps working as is

- Existing demo script, slides, READMEs, evaluation cases and the documented prompts are **not
  edited** as part of this work. If a statement in them becomes untrue, it is listed for the
  user (see Sub-task 6) and changed only after the user agrees.
- Every existing prompt must give the same answer shape it gives today. Therefore the current
  mock data stays in the code as the **baseline** and the store **adds to it**:
  - Gaps `U-001` to `U-005` (with their Finnish, Swedish and Russian question text and counts)
    stay in `tools/citizen_qa/data/unanswered.py`. A file name cannot carry that text, and scene 8
    and the ground truth expect exactly those rows (for example U-002, fishing permit, asked 4
    times).
  - Officials `O-101` to `O-106` (with `unit`) stay in `data/officials.py`.
  - Handoff results keep the same wording (`SIMULATED HANDOFF CREATED. Case number: HC-xxxxxx`);
    the case is additionally recorded.
  - Live gaps from the store are shown as **separate rows** (ids like `L-xxxxxx`); they never
    change the count of a baseline gap, so the documented "asked 4 times" stays true even when
    an eval run asks the fishing-permit question.
  - Tool names, argument names and result field names do not change; tools stay in
    `tools/citizen_qa` (so `tests/test_citizen_qa_tools.py` keeps importing them) and the package
    entry in `scenarios/citizen-qa/scenario.yaml` gets the `cqa_kb_writer` connection binding.
  - If the store is unreachable, the tools still return the baseline, so the demo does not depend
    on the store being up.

### Decisions confirmed with the user

- **SaaS instance, no new infrastructure.** The store is a **second Orchestrate knowledge
  base** `cqa_store`, written through the same REST API and `key_value` connection pattern as
  `cqa_write_kb_entry` (`tools/citizen_qa_writer/kbclient.py`).
- **Scope:** unanswered questions, handoff cases and the officials directory move from mock-only
  to baseline plus store. Adding to the legal KB (`cqa_city_faq`) stays exactly as it is now:
  validate, show draft, approval flow, new version file.
- **File-name events.** The KB API only adds new files (no replace, no delete; same finding as
  the entry-version design) and the repo has no call that reads a document back. So every
  record is one new file and everything a tool needs to list or count is in the **file name**.
  Handoff cases and officials are limited to what file names can carry.
- The platform document store (`/v1/documents`) was looked at and set aside by the user; no
  spike on it.
- **Documentation is not changed** unless necessary, and only after asking the user.

### Design

```mermaid
flowchart LR
    Citizen[cqa_citizen] -->|search| FAQ[(cqa_city_faq)]
    Citizen -->|log unanswered tool, write only| Store[(cqa_store KB, attached to no agent)]
    HFlow[cqa_request_handoff flow] -->|case event| Store
    Maint[cqa_maintainer] -->|list gaps, check authority| Store
    Maint -->|publish flow after approval| FAQ
    Maint -->|same write also adds a resolved event| Store
    Code[Baseline data in tool code] --> Maint
```

- **One store KB `cqa_store`, attached to no agent.** Tools use it only through the API
  (file-name listing). Nothing in it can come back as a search answer, so a logged citizen
  question cannot be retrieved as a "legal answer". Files are still indexed by the platform
  (about 20 s rebuild per write was observed on the legal KB); no read-back call is known.
- **Record types, by file-name prefix** (exact codec decided and tested in sub-task 1):
  - `GAP_...` an unanswered-question event: topic code, language, date, a group key and a short
    slug of the agent's neutral restatement of the question. Times asked = number of `GAP`
    files with the same key. Whether non-ASCII characters are accepted in a file name is part of
    the live check; if not, the slug is ASCII-folded (Finnish `a` for `ä`), which stays readable.
  - `RES_...` a resolved event: key of the gap (a live key or a baseline id such as `U-002`) plus
    the new entry id and version. A gap is open when it has no `RES` file; this also lets a
    published entry hide a baseline gap.
  - `HC_...` a handoff case: case id, language, topic code, date. The case id keeps today's
    deterministic `HC-xxxxxx` format, so recording the same case twice is idempotent.
  - `OFF_...` an additional official: id, name, topic codes. Baseline officials win on an id
    clash and cannot be removed or changed by the store.
- **Grouping repeats.** The model's restatement is not identical each time, so exact hashes
  would split counts. The log tool matches a new question to an existing open live key by a
  deterministic token-overlap check on the slug (same topic and language), otherwise opens a new
  key. It never matches against baseline gaps.
- **Tool packaging.** The tools stay in `tools/citizen_qa`. A store client (same stdlib pattern
  and copy convention as `entry.py` / `kbclient.py` in `tools/citizen_qa_writer`) and a codec
  module are added there. The package entry in `scenario.yaml` gets `app_id: cqa_kb_writer`.
  New tool `cqa_log_unanswered_question` is attached to `cqa_citizen`.
- **Resolve on publish.** `cqa_write_kb_entry` gets an optional gap key. After the entry file is
  stored it also writes the `RES` event and reports `gap_resolved` in its result. If the `RES`
  write fails, the entry stays published and the result says so. The citizen agent has no tool
  that can close a gap. Without the optional key, behaviour is exactly as today.
- **Privilege note.** The key in the `cqa_kb_writer` connection can write to any KB. The code
  only targets `cqa_store` and `cqa_city_faq`, but the key is wider than the code.
- **Public-chat protections in code** (the app's rate limiter does not see tool calls): topic
  whitelist, length cap, drop tokens that contain digits or `@` before anything is written, a
  cap on events per key and on total events, and a graceful `logged: false` result so a store
  failure never breaks the citizen's conversation.
- **Honest limits:** the listing call has no known pagination; every write is a KB re-index; no
  delete, so evaluation runs and demos leave events behind (an optional `store_kb` setting in
  the connection lets eval runs point at a separate KB, so the main store stays clean); the
  model must call the log tool on every miss, which is prompt-based and not 100% reliable.

### Minimal prompt changes (agent YAML, not documentation)

Only two additive sentences, shown to the user for approval before they are committed:
- `cqa_citizen`: when no valid answer exists, call `cqa_log_unanswered_question` once with a
  neutral restatement (no personal details, not the raw message), then continue exactly as today
  (offer handoff, same answer blocks); never mention a logging failure.
- `cqa_maintainer`: when drafting an entry from a listed live gap, pass that gap's id to the
  publish flow.

### Open questions (defaults used in the plan)

1. **Handoff contact details are not stored** (personal data, and file names cannot carry
   them). The case records only language, topic and date. Default: accept.
2. **No new tool to read handoff cases back.** They can be seen with
   `orchestrate knowledge-bases status`. Default: not added.
3. ~~Additional officials from the store~~ - dropped (see Sub-task 4).
4. **The 20 seed entry files in `knowledge/citizen-qa/entries/`** keep their named owner line
   (`Vastuuhenkilö: Aino Virtanen (O-101), ...`), because they are existing data in the legal KB
   and the citizen agent quotes them in its source line. Only entries published from now on carry
   `Koivurannan kaupunki`. Changing the seed files is not part of this plan. Default: leave them.

---

## Sub-task 1: Store client, file-name codec and live check

- **Intent:** Establish what a file name in `cqa_store` can carry, and that listing it works on
  the real instance.
- **Expected outcomes:**
  - A store client and codec in `tools/citizen_qa` that encode and decode the four record types;
    the store KB name is one constant with the optional connection override.
  - Offline tests with the existing `FakeWxo` pattern for encode/decode, grouping and counting,
    open vs resolved, baseline merge, and caps.
  - A short live check run by the user: create `cqa_store`, confirm the chosen file names are
    accepted (characters including non-ASCII, length), listed by the status call, and how long a
    new file takes to appear. Results recorded in this plan.
- **Todo list:**
  1. Write the codec and client; keep file names conservative in length.
  2. Write the offline tests; no network, no login, no `env.cfg`.
  3. Write a small probe script and ask the user to run it.
  4. Record accepted name rules and timings here before sub-task 2 starts.
- **Relevant context:** `tools/citizen_qa_writer/kbclient.py`, `tools/citizen_qa_writer/citizen_qa_writer.py`,
  `tests/test_citizen_qa_tools.py` (`FakeWxo`), `knowledge/citizen-qa/cqa_city_faq.yaml` for the
  KB definition pattern, `plans/citizen-qa-plan.md` lines 39 and 167 (API limits).
- **Status:** [x] done (2026-12-03). Offline: `python -m pytest -q` 661 passed, ruff clean on the new
  files. Live check: run by the user, result below.

### Sub-task 1 result

**Files added** (nothing existing was edited; `tests/test_citizen_qa_tools.py` passes unchanged):

| File | Purpose |
|---|---|
| `tools/citizen_qa/storecodec.py` | File-name codec, sanitizing, grouping, counting, merge helpers. No network. |
| `tools/citizen_qa/storeclient.py` | Store client on top of `kbclient.KbClient`: open, list, add, and the write helpers. |
| `tools/citizen_qa/kbclient.py` | Already there; byte-identical to the `citizen_qa_writer` copy (a test checks this). |
| `knowledge/citizen-qa-store/cqa_store.yaml` + `STORE_README.txt` | KB definition. |
| `tests/test_citizen_qa_store.py` | 82 offline tests (FakeWxo pattern, no network, login or `env.cfg`). |
| `scripts/probe_cqa_store.py` | The live check. New `scripts/` folder (the repo had no scripts folder; `apps/citizen-chat/scripts/probe_chat.py` is app-specific). Reads credentials only through `wxodemo.config.load_config` (env.cfg), the same as `wxodemo.py`. |

**KB import needs at least one document.** The ADK refuses a KB with neither `documents`,
`index_config` nor `content_source` (`knowledge_base.py`, `validate_documents_or_index_exists`). The
definition therefore lists one placeholder, `STORE_README.txt`, a short text saying what the KB is.
Its name matches no record pattern, so the tools ignore it. No seed events.

**Live check (user ran `scripts/probe_cqa_store.py`, run 072133, Python 3.14.3):**

| Probe | Result |
|---|---|
| ASCII names 22 to 255 characters | all accepted, listed as sent |
| Real shapes GAP / RES / HC / OFF (43 to 73 characters) | accepted, listed as sent |
| ä ö å (47 bytes), Cyrillic (53 bytes), long ä (82 bytes), long Cyrillic (122 bytes) | accepted, listed **exactly as sent** (no folding by the platform) |
| Time until the new file is in the status listing | 1.4 to 2.6 s |
| Time until the index is `ready` again | 4.0 to 5.4 s (one 7.3 s) |
| Two writes back to back | the first accepted, **the second failed with HTTP 500** (index still rebuilding) |

Not proven by the probe: names above 255 characters, other punctuation, and a write racing a
rebuild by a different caller (the burst case suggests the same 500). Probe files `PROBE_072133_*`
(16 files) stay in `cqa_store`; there is no delete. Run `orchestrate knowledge-bases remove --name
cqa_store` before the real deploy to start clean.

**Decisions taken from the result**

- `ASCII_FOLD_DEFAULT = False` in `storecodec.py`: non-ASCII letters are kept, so Finnish, Swedish
  and Russian restatements stay readable. `ascii_fold=True` (argument or module constant) folds
  (ä to a, Cyrillic transliterated) if a later instance rejects them.
- `MAX_NAME_BYTES = 140` (all four record shapes are 43 to about 140 bytes, well under the 255
  accepted). Gap restatements keep at most 8 words, 20 characters each, 48 characters joined.
- Writes wait for the index before the PUT (`Store.add`: `wait_ready`, 30 s limit, 2 s steps) and
  retry once after waiting again, because of the HTTP 500 on a write during a rebuild. The write
  does not wait for the rebuild it starts. A tool call that logs a miss therefore costs up to
  about 5 s when the previous write was just before it, and can fail with `logged: false` after
  about 35 s; the citizen conversation is never broken (every write returns a result dict).
- Honest limit for Sub-task 2: two citizens missing at the same moment can still fail one write
  (the retry makes it unlikely, not impossible). That event is then lost. State this in the
  hand-over, not in the docs.

## Context for Sub-task 2 (and 3 to 5)

**Imports in a tool** (same try/except pattern as `entry_mod` in `citizen_qa.py`):
`from . import storeclient, storecodec` / `import storeclient, storecodec`. Both import
`kbclient` the same way. `tools/citizen_qa/requirements.txt` needs no change (stdlib only).

**Credentials in a tool.** The package needs the `cqa_kb_writer` binding (`app_id: cqa_kb_writer` on
the `tools/citizen_qa` entry in `scenario.yaml`, and `@tool(expected_credentials=[{"app_id":
"cqa_kb_writer", "type": ConnectionType.KEY_VALUE}])` on tools that use the store). Read it as
`citizen_qa_writer._kb_credentials()` does: `connections.key_value("cqa_kb_writer")` gives
`api_key`, `url`, optional `iam_url`; the optional `store_kb` value is read from the same dict and
passed to `storeclient.store_kb_name(creds_dict)`. Note that `_kb_credentials` in the writer
returns a tuple without the dict, so Sub-task 2 needs a small variant that also returns
`store_kb`. Every existing tool that does not use the store must keep working without the
binding, so open the store only inside the new code paths.

**Open the store:** `store = storeclient.Store.open(api_key, base_url, iam_url, kb_name)` raises
`kbclient.KbError` (codes `AUTH_FAILED`, `NETWORK`, `KB_NOT_FOUND`, `API_ERROR`). Catch it and use
`store=None` for the read helpers.

**Record formats** (`storecodec`; fields split by `_`, words by `-`, extension `.txt`):

| Type | File name | Decoded record |
|---|---|---|
| GAP | `GAP_<TOPIC>_<lang>_<yyyymmddhhmmss>_<key6hex>_<word-word>.txt` | `type, topic, language, stamp, date, key, gap_id ("L-" + KEY upper), tokens` |
| RES | `RES_<U-nnn or L-XXXXXX>_<QA-TOPIC-nnn>_v<n>.txt` | `type, gap_id, entry_id, version` |
| HC | `HC_<nnnnnn>_<lang>_<TOPIC or NONE>_<yyyymmdd>.txt` | `type, case_id ("HC-nnnnnn"), language, topic (None if NONE), date` |
| OFF | `OFF_<O-nnn>_<TOPIC-TOPIC>_<Name-Words>.txt` | `type, official_id, name, topics` |

Document body is fixed text (`storecodec.body_text`), so no question text or personal data is in
the indexed content, only in the file name. Language is normalised to 2 to 3 lower-case letters
(`normalize_language`, anything unknown becomes `und`). Words come from
`storecodec.sanitize_tokens` (drops chunks with a digit or `@`, words under 2 characters,
duplicates; max 8 words).

**Functions Sub-task 2 to 5 call:**

- Log a miss: `storeclient.record_gap(store, topic, language, restatement, when=None,
  ascii_fold=None) -> dict`. Success: `{"logged": True, "gap_id": "L-XXXXXX", "times_asked": n,
  "new_gap": bool, "file_name": ...}`. Failure (never raises): `{"logged": False, "error_code":
  UNKNOWN_TOPIC | NO_WORDS | CAP_REACHED | NAME_TAKEN | INVALID | WRITE_FAILED | API_ERROR |
  NETWORK | ..., "message": ...}`. Matching uses same topic and language, open live gaps only, word
  overlap (Jaccard) at least 0.5, never a baseline gap. Caps: `MAX_EVENTS_PER_KEY = 25`,
  `MAX_EVENTS_TOTAL = 300` (GAP + RES + HC events).
- Merged listing: `storeclient.merged_gaps(store_or_None, topic="", limit=10) -> (rows,
  store_ok)`. Rows have the baseline shape (`gap_id, language, topic_hint, times_asked,
  last_asked, question`); baseline rows come first by the existing sort rule (`-times_asked,
  gap_id`) merged with live rows, a baseline gap with a `RES` file is hidden, live rows are
  separate (`L-xxxxxx`, `question` is the stored words) and never change a baseline count. Store
  down or `None` gives exactly `unanswered.list_gaps(topic)[:limit]` and `store_ok False`.
- Resolve: `storeclient.record_resolved(store, gap_id, entry_id, version) -> {"resolved":
  True, "gap_id", "file_name", "already_recorded"}` or `{"resolved": False, "error_code",
  "message"}`. Works for a baseline id (`U-002`) and a live id; idempotent.
- Handoff: `storeclient.record_handoff(store, case_id, language, topic="", when=None) ->
  {"recorded": True, "case_id", "already_recorded", "file_name"?}` or `{"recorded": False,
  "error_code", "message"}`. Idempotent per case id.
- Officials: `storeclient.merged_officials(store_or_None) -> (rows, store_ok)`. Rows have
  `official_id, name, unit, topics`; baseline first and unchanged, a store official on a baseline
  id is ignored, store officials have `unit == ""`. Fail closed in Sub-task 4: an id found in
  neither source is unknown. `storecodec.encode_off(official_id, name, topic_codes)` makes the
  file name an administrator adds (no agent tool writes it).
- Low level: `storecodec.decode_all(names)`, `storecodec.open_gap_rows(decoded, topic)`,
  `storecodec.handoff_cases(decoded)`, `Store.load()`, `Store.names()`.

**Not yet decided for Sub-task 2:** how long `cqa_log_unanswered_question` may block (the write
waits up to 30 s for the index; the tool may want `wait_seconds` lower, passed to `Store.open`),
and whether to record language as the model-detected name or a code (both normalise).

**Eval and demo hygiene:** the optional `store_kb` connection value points a run at another KB
(for example `cqa_store_eval`). That KB is not created by this work; the user would import it by
hand with a copy of `cqa_store.yaml` under a different name.

## Sub-task 2: Unanswered questions become real

- **Intent:** The path the user hit: a question the citizen agent cannot answer is recorded and
  the maintainer sees it, without changing today's rows.
- **Expected outcomes:**
  - `cqa_log_unanswered_question` with the protections above, attached to `cqa_citizen`.
  - `cqa_list_unanswered_questions` returns the baseline rows exactly as today plus open live
    gaps from the store (same result shape, same sort rule, same limit of 10 after merging).
    Its docstring no longer says "static".
  - The two additive agent sentences above (shown to the user first).
  - `scenario.yaml` updated (connection binding, new tool, new KB entry); no change to agent
    names or existing tool names.
  - All existing tests in `tests/test_citizen_qa_tools.py` pass unchanged.
- **Todo list:**
  1. Implement the log tool and the merged listing; add `knowledge/citizen-qa-store/` with the
     KB definition (no seed events needed).
  2. Show the two prompt sentences to the user, then apply them.
  3. Add offline tests for logging, grouping, caps, redaction, listing and store-down fallback.
- **Relevant context:** `tools/citizen_qa/citizen_qa.py` (`cqa_list_unanswered_questions`,
  `_error`, `_cap`), `tools/citizen_qa/data/unanswered.py`, `agents/citizen-qa/agent.yaml`,
  `scenarios/citizen-qa/scenario.yaml`.
- **Status:** [x] done (2026-12-03). Offline: `python -m pytest -q` 676 passed, ruff clean on touched files.

### Sub-task 2 result

**Files modified / added**:
- `tools/citizen_qa/citizen_qa.py`: added `cqa_log_unanswered_question`, updated `cqa_list_unanswered_questions` with `storeclient.merged_gaps`, `LOG_WAIT_SECONDS = 15`, `_kb_credentials()`, `_open_store()`.
- `scenarios/citizen-qa/scenario.yaml`: added `app_id: cqa_kb_writer` to `tools/citizen_qa`, added `cqa_log_unanswered_question` to `names` and `attached`, added `cqa_store` to `knowledge_bases`.
- `agents/citizen-qa/agent.yaml`: added `cqa_log_unanswered_question` to tools and added additive logging sentence under `## When there is no answer` after user approval.
- `tests/test_citizen_qa_unanswered.py`: 15 comprehensive offline tests covering logging, redaction, caps, topic whitelist, store down, missing connection, listing merges, baseline preservation, topic filter, sort/limit 10, and resolved gap hiding.


**Live observation (user, 2026-12-03) and decision: operations step only, no code change.**
The first live test of `cqa_log_unanswered_question` did not log: at that time `cqa_store` had
been created but held only the placeholder `STORE_README.txt` and its first index was not built
yet. A second test, after indexing had finished, logged and the maintainer listed the new gap.
Cause not confirmed from a trace (the `error_code` of the first call was not captured). The
tool is built to return `logged: false` in that state: it waits at most `LOG_WAIT_SECONDS`
(15 s) for the index, while a first index build can take longer.

Operations rule (deploy and demo preparation):
1. Import the knowledge base `cqa_store` (it holds only the placeholder file at first).
2. Wait until its index is ready (`orchestrate knowledge-bases status --name cqa_store`, or
   `built_in_index_status` is `ready`) before the first citizen question or any demo run.
3. Do the same after any re-import or removal and re-creation of `cqa_store`.
4. If a live miss is still not listed, check the `error_code` in the `cqa_log_unanswered_question`
   trace first (for example `WRITE_FAILED` or `STORE_UNAVAILABLE`); do not assume the model skipped
   the call.

Not changed on purpose: the 15 s wait limit and the tool code. Revisit only if the trace shows a
problem on a store that was already ready.



### Context for Sub-task 3

1. **Maintainer agent prompt sentence** (drafted in Sub-task 2, to be applied in Sub-task 3):
   In `agents/citizen-qa-maintainer/agent.yaml` under `## Unanswered questions`:
   "When the official asks to create or draft an entry for an unanswered question, do NOT call `cqa_publish_entry` immediately. First check authority and existing entries, propose a canonical Finnish question, ask the official for the answer, source reference and effective date, validate with `cqa_validate_entry`, show the draft to the official, and only call `cqa_publish_entry` after they confirm the draft (passing the gap's id, such as U-002 or L-xxxxxx, to `cqa_publish_entry`)."
2. **How gap ids appear in list output**:
   - Baseline gaps: `U-001` through `U-005` (e.g. `U-002`).
   - Live gaps: `L-XXXXXX` (e.g. `L-A1B2C3`), where `XXXXXX` is 6 uppercase hex digits.
3. **RES writer helper name**:
   - `storeclient.record_resolved(store, gap_id, entry_id, version) -> dict`: encodes `RES_<gap_id>_<entry_id>_v<version>.txt` and writes it to `cqa_store`. Idempotent. Returns `{"resolved": True, "gap_id": ..., "file_name": ..., "already_recorded": ...}`.

## Sub-task 3: Resolve a gap when the entry is published

- **Intent:** Close the loop: a published entry removes its gap from the open list.
- **Expected outcomes:**
  - `cqa_write_kb_entry` accepts an optional gap id and writes the `RES` event after the entry
    file; the result reports `gap_resolved`. No gap id means unchanged behaviour.
  - `flows/citizen_qa/cqa_publish_entry.py` carries the optional id through; the approval form
    and rules are unchanged apart from showing "Resolves: ...".
  - The `cqa_maintainer` sentence from Sub-task 2 is applied.
- **Todo list:**
  1. Extend the write tool and its result contract; keep "refuses version != newest + 1".
  2. Extend the flow input schema, node mappings and approval form.
  3. Offline tests: entry stored then resolved (live and baseline gap ids); entry stored but
     `RES` write fails; no gap id.
- **Relevant context:** `tools/citizen_qa_writer/citizen_qa_writer.py` (`write_entry`),
  `flows/citizen_qa/cqa_publish_entry.py` (EntryArgs, `write_node.map_input`),
  `tests/test_citizen_qa_tools.py`.
- **Status:** [x] done (2026-12-03), offline only. `python -m pytest -q` 715 passed (the 20 tests in
  `tests/test_citizen_qa_tools.py` pass unchanged), ruff clean on the new test file and no new ruff
  findings on added lines, `python wxodemo.py validate citizen-qa` ok. **Not verified live.**

### Sub-task 3 result

**Changed**
- `tools/citizen_qa_writer/citizen_qa_writer.py`: `cqa_write_kb_entry` and `write_entry` get an
  optional trailing `gap_id` (and `write_entry` a `store_kb` argument). `_resolve_gap` runs only
  after the entry file is stored and the index wait is done; it never raises.
- `flows/citizen_qa/cqa_publish_entry.py`: optional `gap_id` input, mapped to the write node. The
  form shows `Entry id` as `QA-... Resolves: <gap id>` only when a gap id is present (a new
  private field `id_preview`; otherwise the same text as before). The result message adds one
  sentence about the gap only when a gap id was given.
- `agents/citizen-qa-maintainer/agent.yaml`: one sentence added after user approval (pass the
  listed gap's id as `gap_id` to `cqa_publish_entry`). The plan's earlier draft was cut down to the
  new part only, because the prompt already had the rest.
- New files: `tests/test_citizen_qa_resolve.py` (39 tests) and copies in `tools/citizen_qa_writer/`
  of `storecodec.py`, `storeclient.py` and `data/unanswered.py`, byte-identical to the
  `tools/citizen_qa/` originals (a new test checks them, together with `kbclient.py`, `entry.py`
  and the `data/` files). Nothing existing in `kbclient.py`, `entry.py` or the other writer files
  was touched.

**Result contract of `cqa_write_kb_entry`**
- No gap id (empty, blank or `None`): the result is exactly as before (same keys, same order, no
  contact with `cqa_store`; a test pins this).
- With a gap id and a stored entry, these keys are appended **last**: `gap_id`, `gap_resolved`, `gap_note`, and
  `gap_error_code` when it is false. Codes: `INVALID_GAP_ID` (not `U-nnn` or `L-XXXXXX`; the id is
  matched case-insensitively and trimmed), or the `KbError` code of the store (`WRITE_FAILED`,
  `KB_NOT_FOUND`, `NETWORK`, `AUTH_FAILED`, `API_ERROR`), or `UNEXPECTED`.
- A rejected entry (validation, `VERSION_CONFLICT`) or a failed entry write returns today's result
  with no gap fields and never touches the store. The version rule is unchanged.
- A failed `RES` write leaves the entry published: `stored` stays true, `gap_resolved` is false and
  the note is generic (no secrets, no raw error text). Closing a gap twice is idempotent
  (`gap_note` says it was already closed).
- The store KB is `store_kb` from the `cqa_kb_writer` connection (default `cqa_store`), read with
  `connections.key_value` only when a gap id is given, so callers without a gap id behave as before.

**Blocking time.** `RES_WAIT_SECONDS = 15` (constant in the writer, documented there). `Store.add`
waits for the `cqa_store` index (a different KB from `cqa_city_faq`) before the write and once more
after one failed write. It never waits for the rebuild that the `RES` write starts. Worst case about
30 s for the store on top of the entry write's own 30 s wait; normal case a few seconds.

**Flow detail worth knowing.** The flow decides "stored" from the raw tool output by searching for
words such as `error` and `false`. The gap fields come last and contain such words when the gap
could not be closed, so the script only reads the part of the output before `gap_id` for that
decision. A stored entry with an unclosed gap therefore reports `APPROVED AND STORED` plus a
sentence that the gap may still be listed as open. The flow could not be built offline (it needs a
logged-in instance), so the tests read the flow source with `ast` and run its two scripts against a
stand-in for the flow object. **The first live run must confirm** the form line and the message.

### Context for Sub-task 4

- **Reading the store in the writer package vs `citizen_qa`.** The writer package now has the same
  `storeclient`, `storecodec` and `data/` copies as `tools/citizen_qa`, and imports them with the
  same try/except pattern (`from . import storeclient` / `import storeclient`). Nothing in the
  writer needs officials from the store: `entry.validate` uses `data/officials.py` (the baseline
  six only). If Sub-task 4 should let a store official publish, `entry.py` in **both** packages
  must change identically (a test compares them); otherwise a store official can pass the
  authority check in the maintainer but be refused by `write_entry` with `NOT_AUTHORISED`. Decide
  this before Sub-task 4 starts (it was not in scope here).
- For `cqa_check_official_authority` in `tools/citizen_qa/citizen_qa.py` use
  `_open_store()` and `storeclient.merged_officials(store)` (returns `(rows, store_ok)`; rows have
  `official_id, name, unit, topics`). `_open_store` already returns `None` when the connection is
  missing or the store is unreachable, which gives the baseline (fail closed for unknown ids).
- Tests: `tests/test_citizen_qa_resolve.py` has `TwoKbWxo` (a fake with both KBs, optional store
  name and a store write failure) next to `StoreWxo` / `CustomStoreWxo` in the other test files.
- Operations rule from Sub-task 2 applies to resolving too: wait until `cqa_store` is `ready`
  after any import or re-creation; otherwise the `RES` write can fail and the gap stays open
  (the entry is still published).

## Sub-task 4: Remove named officials; the logged-in WXO user is the official (REPLACES the old Sub-task 4)

**Change of direction (user, 2026-12-03).** A live publish was refused because the named official
did not match. The user decided: there are no specific users. Whoever is logged in to watsonx
Orchestrate and uses the maintainer agent **is** a city official who may update the knowledge base;
whoever uses the citizen agent **is** a citizen, in the custom chat app or in WXO alike. The old
"additional officials from the store" idea is dropped, and so are `OFF_` records.

**Decisions confirmed with the user**
- **Owner of new entries:** a fixed generic owner, the city itself: `Koivurannan kaupunki`. No
  per-person identity, no lookup of the WXO user (not spiked, not needed).
- **Replace, not keep both:** the official list, the topic-based authority check and the
  `NOT_AUTHORISED` / `UNKNOWN_OFFICIAL` refusals are removed. Obsolete tests are replaced by new
  ones (the earlier rule "existing tests unchanged" no longer applies to the owner/authority tests).
- **Documentation:** the demo script, slides and evaluation cases for scene 9, scene 10 and CQA-009
  are updated in this work, **each change shown to the user before it is applied** (see Sub-task 6).
- **Control that remains:** the human approver in the `cqa_publish_entry` approval flow, and the
  "show the draft and get the official's go-ahead" step in the maintainer prompt. Anyone who can
  open the maintainer agent in WXO can propose and publish; access to the agent is the access
  control (set in WXO, not in this repo). Say so honestly in the documentation.

- **Expected outcomes:**
  - `cqa_check_official_authority` is removed: from `tools/citizen_qa/citizen_qa.py`, from
    `names` and `attached` in `scenarios/citizen-qa/scenario.yaml`, and from the maintainer's tool
    list.
  - `data/officials.py` (both packages), `find_official`, `can_edit`, `official_ids` and the
    `OFF_` record type with `merged_officials` in `storecodec.py` / `storeclient.py` (both package
    copies, kept byte-identical) are removed.
  - `entry.py` (both package copies, kept byte-identical): no `owner_id` input; the topic code is
    still validated; the stored text line reads `Vastuuhenkilö: Koivurannan kaupunki` (no id, no
    unit). `owner_id` is removed from `cqa_validate_entry`, `cqa_write_kb_entry`, the flow's
    `EntryArgs` and the approval form, and from the maintainer prompt. The existing 20 seed entry
    files keep their named owners (they are existing data in the legal KB; see open question).
  - Maintainer prompt (agent YAML, shown to the user before it is applied): remove the "find out
    who the official is / call `cqa_check_official_authority` / no login in this demo" step, the
    two "must not" lines about authority and topic, and `owner_id` from the list of fields to
    collect; replace the "This list is fixed demo data and does not grow during a session" sentence
    in the unanswered-questions paragraph, which is untrue since Sub-task 2; description line
    updated to match. Everything else stays.
  - Citizen agent: no change (it already has no identity concept; the same agent is used by the
    chat app and by WXO).
  - New offline tests replace the obsolete owner/authority tests: topic still validated, owner line
    text, tool and flow schemas have no `owner_id`, the removed tool is absent from the scenario
    manifest, copies still byte-identical, store codec ignores `OFF_` names.
- **Todo list:**
  1. Show the exact maintainer prompt diff and the exact new entry text line to the user; apply
     only after approval.
  2. Remove the tool, data and `OFF_` code; update `scenario.yaml`; adjust the flow and write tool.
  3. Replace the obsolete tests; run ruff on touched files, `python -m pytest -q`,
     `python wxodemo.py validate citizen-qa`.
  4. Update the plan with what changed and what Sub-task 6 must cover.
- **Relevant context:** `tools/citizen_qa/citizen_qa.py` (`cqa_check_official_authority`,
  `cqa_validate_entry`), `tools/citizen_qa/entry.py` and `tools/citizen_qa_writer/entry.py`
  (lines 96-103 and 127-147), `tools/*/data/officials.py`, `tools/*/storecodec.py` (`OFF`,
  line 365), `flows/citizen_qa/cqa_publish_entry.py`, `agents/citizen-qa-maintainer/agent.yaml`,
  `tests/test_citizen_qa_tools.py` (`good()` and the NOT_AUTHORISED test),
  `tests/test_citizen_qa_store.py` (OFF tests), `tests/test_citizen_qa_resolve.py`.
- **Status:** [x] code, prompt and offline tests done (2026-12-03). NOT verified live. The repo-wide
  `validate` and `tests/test_cli.py::test_real_repo_validates_and_dry_runs_cleanly` fail until
  Sub-task 6 removes the `cqa_check_official_authority` chip from the slides (see below).

### Sub-task 4 result

**Changed**
- Removed `cqa_check_official_authority` from `tools/citizen_qa/citizen_qa.py`, from `names` and
  `attached` in `scenarios/citizen-qa/scenario.yaml`, and from the maintainer's `tools`.
- Deleted `tools/citizen_qa/data/officials.py` and `tools/citizen_qa_writer/data/officials.py`
  (with `find_official`, `can_edit`, `official_ids`).
- `storecodec.py` and `storeclient.py` (both packages, byte-identical): the `OFF_` record type,
  `encode_off`, `sanitize_name`, `merge_officials` and `merged_officials` are gone. `decode_all`
  returns only `gaps`, `res` and `hc`; an `OFF_...` file name is not a record and is ignored.
- `entry.py` (both packages, byte-identical): no `owner_id`; `validate` keeps topic, id, version,
  `replaces`, status, date and required-field rules (`UNKNOWN_TOPIC`, `TOPIC_MISMATCH` still apply);
  `OWNER = "Koivurannan kaupunki"`; the stored line is `Vastuuhenkilö: Koivurannan kaupunki`. An
  `owner_id` key passed by an old caller is ignored (no error).
- `owner_id` removed from `cqa_validate_entry`, `cqa_write_kb_entry` (the optional `gap_id` is still
  the last argument and works as before), the flow's `EntryArgs`, the write-node mapping, the
  approval form (`owner_display` field) and the flow description.
- `agents/citizen-qa-maintainer/agent.yaml`: the approved diff, applied as shown. The authority
  step is gone and steps renumbered 1 to 8, `owner_id` and "who is responsible" are not asked for,
  the two "must not" lines are merged into one without authority, the unanswered-list sentence now
  says the list holds fixed examples plus questions citizens actually asked and can change between
  calls, and the description line no longer mentions authority. The `gap_id` sentence is unchanged.
- `data/topics.py` docstring (both copies): no longer says the topic decides which officials may edit.
- `scripts/probe_cqa_store.py`: removed the "real OFF shape" probe name (it called `encode_off`).
  The module docstring on line 20 still lists `OFF` (not changed, only a docstring).
- `agents/citizen-qa/agent.yaml` (citizen prompt) was **not** changed.

**Citizen prompt dependency (checked, reported, not edited).** Nothing in code parses the owner
line. The citizen prompt only tells the model to copy `Vastuuhenkilö` from the retrieved document
into the source line ("Source: ... responsible official <name>, source: <Lähde>", line 99, and
block 4, line 107). With the new line the model will quote `Koivurannan kaupunki` as the
responsible official for entries published from now on; the 20 seed entries still quote a person
with id and unit. No instruction expects the `Name (O-101), Unit` shape, so no prompt change is
needed for correctness. Optional wording only: the English example in line 99 still says
"responsible official <name>".

**Tests**
- `tests/test_citizen_qa_tools.py`: `good()` has no `owner_id`; the O-102 "not authorised" test now
  uses an unknown topic; new tests: topic still validated (`UNKNOWN_TOPIC`, `TOPIC_MISMATCH`), no
  owner/authority rule and a stale `owner_id` key ignored, owner line text, the written document
  carries the line, tool schemas of `cqa_validate_entry` and `cqa_write_kb_entry` have no
  `owner_id` (`gap_id` stays last), removed tool and `officials` absent, scenario manifest and
  maintainer YAML free of the removed tool and `owner_id`.
- `tests/test_citizen_qa_store.py`: OFF round trip, OFF encoder rejections and
  `merge_officials`/`merged_officials` tests removed; `OFF_...` names are now in the "not a record"
  list, in the `decode_all` test, and in the total-cap test; new tests that the officials code is
  gone from both modules and from both `data/` folders, and that an old `OFF_` file does not change
  the gap listing.
- `tests/test_citizen_qa_resolve.py`: `data/officials.py` removed from the byte-identical list, the
  `owner_id="O-105"` argument removed, new test that the flow schema, source, form and write-node
  mapping have no `owner_id`. `tests/test_citizen_qa_unanswered.py` needed no change.
- The byte-identical check passes for `kbclient.py`, `entry.py`, `storecodec.py`, `storeclient.py`
  and `data/topics.py`, `data/unanswered.py`. `knowledge/citizen-qa/entries/` is untouched.

**Checks (offline, 2026-12-03)**
- `python -m pytest -q`: 719 passed, 1 failed. The failure is
  `tests/test_cli.py::test_real_repo_validates_and_dry_runs_cleanly`, caused by
  `python wxodemo.py validate citizen-qa`: "demo: tool-chip names not in scenario.yaml:
  ['cqa_check_official_authority']". The chip is in `docs/demo/scenarios/citizen-qa.js` (lines 180
  and 215), which this sub-task was told not to touch. It goes away with Sub-task 6.
- The four citizen-qa test files: 161 passed.
- ruff (line length 100) on every changed line: no finding on a line I added except two `I001`
  import-order findings in `citizen_qa_writer.py` that were already there (I only dropped one name
  from those import lines); I did not mass-fix existing findings.
- Not verified live: nothing was deployed or run against watsonx Orchestrate. The first live
  publish must confirm the approval form (no "Responsible official" row), the stored text line and
  the maintainer prompt behaviour.

**Leftovers outside docs, evaluation and plans** (all expected): `agents/citizen-qa-maintainer/README.md`
and `agents/citizen-qa/README.md` (listed for Sub-task 6 below), a docstring note about old `OFF_`
files in both `storecodec.py` copies, and the new tests that assert the removal.

**Not-yet-updated statements for Sub-task 6** (file and line seen while grepping; nothing below
was edited):

`docs/demo/citizen-qa-demo.md`
- 13 (officials/list are "a fixed, mock world"; list is no longer fixed), 15 ("identity is not
  checked ... authority check is real code"), 52 (maintainer tool list includes
  `cqa_check_official_authority`; also `cqa_log_unanswered_question` is not mentioned).
- 63, 66, 73, 89, 136, 204, 362 (seed entries cited with a named person, still true for the seed
  entries; only 73 and 362 change meaning: QA-PARK-006 is now owned by `Koivurannan kaupunki`).
- 69 (status row for scene 9), 72 (scene 12 "Checked authority for O-101"), 249 (scene 8 prompt
  starts "I'm Sari Niemi, O-105"), 256 ("static mock data ... does not change when citizens ask"),
  269 (scene 9 prompt, Timo Lehtonen O-106), 274 (scene 9 expected result), 276 ("identity is only
  what they say ... no login"), 289 (scene 10 prompt, Sari Niemi O-105), 307 (scene 11 prompt),
  327 and 332 (scene 12 prompt and "verifies authority for O-101"), 381 (scene 15 prompt), 427
  ("Do not say the official is authenticated. There is no login" - still true as a statement about
  the demo, reword to the new assumption: the logged-in WXO user is taken to be an official).
  Line 186 ("on the mock unanswered list") is also no longer accurate.

`docs/demo/scenarios/citizen-qa.js`
- 103 ("no check for duplicates, authority or format" - problem statement, may stay), 180 and 215-218
  (the `cqa_check_official_authority` chip and its table row: "Fixed list of six fictional
  officials..."; the chip must go or `validate` keeps failing), 294 ("the responsible official"),
  prompts 8 (476), 9 (497, whole scene), 10 (518), 11 (539), 12 (560), 14 (602).

`docs/demo/demo-scripts-bundle.js` (generated bundle; follows the script): lines 23, 59, 113 (seed
citations, may stay), 151, 169 and 175 (scene 9), 187, 205, 227, 233 ("verifies authority for
O-101 and PARK"), 255, 271.

`evaluation/citizen-qa/ground_truth.json`
- 3 (description mentions "its officials"; fictional note, may stay), 51 (CQA-001 source line quotes
  `Aino Virtanen (O-101)`: seed entry, still true), 168-170 and 184 (CQA-007: prompt "I'm Aino
  Virtanen, O-101", `checks_authority`, tool list), 197 and 208 (CQA-008 prompt and tool list),
  218-232 (CQA-009, the whole not-authorised case, `cqa_check_official_authority` at 228, "Identity
  is mock" at 232), 238 and 246 (CQA-010 prompt and tool list), 256 (CQA-011 prompt), 274 and 284
  and 289 (CQA-012/013 prompts, retire variant and tool list). Check the test case file(s) in
  `evaluation/citizen-qa/` for the same prompts.

`agents/citizen-qa-maintainer/README.md`: 10 (step "checks the official may edit the topic
(`cqa_check_official_authority`)"), 13 ("owner" among the missing facts), 21 (tool list), 26-35
("Demo officials (fictional)" table O-101 to O-106).

`agents/citizen-qa/README.md`: 23 ("Checks authority for a topic" in the maintainer row), 29 ("topic
authority" among the things that are code), 58 (`cqa_check_official_authority` row), 97 and 99
("Officials directory and unanswered-question list are static mock data", "There is no login ...
the topic check is real code, the identity is ..."). Line 8, 15, 42 need no change.

Also stale, not in the plan before: `plans/citizen-qa-plan.md` lines 56 and 189 (history of the
original scenario; leave as a record or add a "superseded" note).

## Sub-task 5: Handoff cases are recorded

- **Intent:** `cqa_request_handoff` also leaves a stored case, with no change visible to the
  citizen or to existing prompts.
- **Expected outcomes:**
  - `cqa_create_handoff_case` writes an `HC` event in addition to returning today's result
    (same `HC-xxxxxx` id and wording, still marked simulated). Recording failure does not fail
    the flow.
  - Flow definition and citizen instructions need no change.
- **Todo list:**
  1. Add the write to the handoff tool (idempotent on the same case id).
  2. Tests: case recorded, repeat is idempotent, store down.
- **Relevant context:** `tools/citizen_qa/citizen_qa.py` (`cqa_create_handoff_case`),
  `flows/citizen_qa/cqa_request_handoff.py`.
- **Status:** [ ] pending


### Sub-task 5 result

**Status update:** code and offline tests done (2026-12-03). NOT verified live. (The status line
above still reads "pending"; this section is the current state.)

**Changed**
- `tools/citizen_qa/citizen_qa.py`, `cqa_create_handoff_case`: now declared with
  `expected_credentials` for `cqa_kb_writer` (same as the other store tools; `scenario.yaml` already
  binds `app_id: cqa_kb_writer` for the whole package, so no manifest change). After the case id is
  computed it calls `storeclient.record_handoff` (waits up to `LOG_WAIT_SECONDS`, 15 s). Any failure,
  missing connection or store error is swallowed: the returned JSON is identical with or without the
  store. The docstring says the case is also recorded (case number, language, topic, date only).
- Idempotent: the case id is derived from language, summary and topic, and `record_handoff` skips an
  id already in the store.
- Stored data: only the file name `HC_<num>_<lang>_<TOPIC|NONE>_<date>.txt` with a fixed body. The
  summary text and the contact detail are never written.
- Flow `cqa_request_handoff.py`, citizen prompt, scenario manifest: not changed. The tool stays
  unattached to any agent.

**Tests** (`tests/test_citizen_qa_handoff_record.py`, 9 new): case recorded with the same id and
topic; result identical with and without the store; repeat writes once; store write failing and
store missing do not fail the handoff; no topic stored as NONE; invalid input writes nothing; no
summary or contact text reaches the store; tool keeps the connection and stays unattached.

**Checks (offline)**: `python -m pytest -q`: 728 passed, 1 failed. The failure is still
`tests/test_cli.py::test_real_repo_validates_and_dry_runs_cleanly`, caused only by the
`cqa_check_official_authority` slide chip (Sub-task 6). ruff (line length 100) is clean on the new
test file and on `citizen_qa.py`.

**Live**: not verified. The tool must be re-imported (`deploy` binds the connection). The first
handoff after import must be run by the user, with the `cqa_store` index `ready`. Nothing reads `HC`
records yet; they are only visible in the KB's file list.



## Sub-task 6: Documentation and evaluation update (each change shown first), regression check, live verification

- **Intent:** Bring the demo script, slides and evaluation cases in line with the new behaviour,
  without changing anything unreviewed, and prove the whole path live.
- **Rule:** no documentation, slide or evaluation file is edited until the user has seen the exact
  proposed change for it. Use the `scenario-demo-docs` skill for the demo script and slides.
- **Expected outcomes:**
  - **Scene 9 (official not authorised)** is removed or replaced (it described the refusal that no
    longer exists); **scene 10 (missing facts)** loses the "verifies authority" wording but keeps
    the missing-fields behaviour; **CQA-009** in `evaluation/citizen-qa/ground_truth.json` and its
    test case file are removed or replaced the same way; prompts that start "I'm Aino Virtanen,
    O-101..." in the demo script and ground truth are rewritten without a named person. Slides in
    `docs/demo/scenarios/citizen-qa.js` and the bundle `docs/demo/demo-scripts-bundle.js` follow the
    script. `agents/citizen-qa-maintainer/README.md` and `agents/citizen-qa/README.md` are
    checked for the same statements.
  - **Other statements that are untrue since the store work**, proposed one by one:
    `docs/demo/citizen-qa-demo.md` lines 13, 14, 15, 52, 254-256, 276, 427 (static mock data,
    simulated handoff wording, "identity is not checked / no login", tools of the maintainer, the
    list "does not change when citizens ask").
  - New evaluation cases (a citizen miss is logged and listed; a published entry closes its gap)
    are proposed as new files only if the user wants them.
  - `python -m pytest -q`, ruff on touched files and `python wxodemo.py validate citizen-qa` pass.
  - The user deploys and runs the live path: ask an unanswerable question in `apps/citizen-chat`,
    list it as the maintainer, publish an entry for it, confirm it no longer appears, ask the
    citizen the new question. Only the user's report marks this verified.
- **Todo list:**
  1. List every affected statement with file and line, grouped by scene; wait for the user's
     decision per group.
  2. Apply the approved changes one group at a time, showing each diff first.
  3. Run the repo checks; report the result.
  4. Ask the user to deploy and run the existing and new scenes and report.
- **Relevant context:** `evaluation/citizen-qa/` (text-judged cases, tool calls not pinned),
  `docs/demo/citizen-qa-demo.md`, `docs/demo/scenarios/citizen-qa.js`,
  `docs/demo/demo-scripts-bundle.js`, `scenarios/citizen-qa/scenario.yaml`,
  `.bob/skills/scenario-demo-docs/SKILL.md`.
- **Status:** [ ] pending

---

### Sub-task 6 result (offline part done 2026-12-03; live part pending the user)

**Applied, each group shown to and approved by the user first**
- **Group A** `docs/demo/citizen-qa-demo.md`: the "does NOT claim" bullets (live unanswered list,
  handoff recorded in `cqa_store`, no named users), the deploy list (`cqa_store`), a reset-checklist
  item (wait for the `cqa_store` index), the tool list (no authority tool; citizen has
  `cqa_log_unanswered_question`), scene 5 and 8 wording, and the "Do not say" line.
- **Groups B and C**: the demo script's prompts for scenes 8, 10, 11, 12 and 14 lost the named
  person; "verifies authority" removed; scene 12 and 13 state the owner line
  `Vastuuhenkilö: Koivurannan kaupunki` as not re-verified; status rows 8 to 14 say "Changed after
  the last live run ... not re-verified"; **scene 9 replaced** by "A real citizen question reaches
  the official" (new prompt about the fishing permit, marked not run yet); section 10 notes that
  scene 9 changes scene 5's outcome.
- **Slides** `docs/demo/scenarios/citizen-qa.js`: same prompts and scene 9, the authority chip and
  table row removed, `cqa_store` and `cqa_log_unanswered_question` added, mock/real wording updated.
  Bundle rebuilt with `python docs/demo/build-demo-scripts-bundle.py`.
- **Evaluation** `evaluation/citizen-qa/ground_truth.json`: prompts without a named person,
  authority tool removed from expected tools, CQA-011 notes updated, **CQA-009 replaced** by the
  citizen-question-reaches-the-official case (not run yet). No test-case file needed a change (they
  are citizen-only).
- **READMEs** `agents/citizen-qa-maintainer/README.md` and `agents/citizen-qa/README.md`: authority
  step, officials table and "static mock data / no login" statements replaced.
- Not changed: the 20 seed entries (they keep named owners, so scenes 1, 3 and 6 still cite
  Aino Virtanen, Mikko Laine and Sari Niemi); `plans/citizen-qa-plan.md` (history).

**Checks (offline)**: `python -m pytest -q`: 729 passed. `python wxodemo.py validate`: all
scenarios ok, including `citizen-qa`. ruff (line length 100) clean on the new test file.

**A note on process**: the first attempt to apply Group A used several edits on the same file at
once and only two landed. The rest were re-applied in one script that checks each match, then
verified by grep (no `O-10x`, authority or "static" text left except the seed-entry citations).

**Still to do by the user (live; nothing below is verified)**
1. Before the real deploy: `orchestrate knowledge-bases remove --name cqa_store` to clear the 16
   `PROBE_072133_*` files. Then `python wxodemo.py deploy citizen-qa`, and wait until the `cqa_store`
   index is `ready` (check with the `/status` call or `scripts/probe_cqa_store.py`).
2. Redeploy also re-imports the changed tools (`cqa_create_handoff_case` now needs the connection),
   the maintainer agent (new prompt) and the flow (no `owner_id`).
3. Run the live path: scene 5 as a citizen (or in `apps/citizen-chat`), scene 8 (the miss is listed),
   scene 9 (publish an entry for it; the gap disappears), scene 5 again after the index rebuilds
   (now answered), scene 7 (handoff; a `HC_...` file appears in `cqa_store`), scene 12 (approval
   form has no responsible-official row; stored text ends with `Koivurannan kaupunki`).
4. Report what happened, including anything that failed. Only that report marks scenes verified.



## Out of scope

Reading document bodies back, deleting or editing store records, a separate database or REST
service, contact details in handoff cases, authentication or identification of officials (the
logged-in WXO user is simply assumed to be an official), reading `wxo_user_name` or
`wxo_email_id` from the run context, any change to `apps/citizen-chat`, changes to how entries are
added to `cqa_city_faq` beyond the owner line, and any edit to documentation, slides or evaluation
files that the user has not seen first.
