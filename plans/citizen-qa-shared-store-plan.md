# Plan: Shared store for the Citizen QA scenario (unanswered questions, handoff cases, officials)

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
3. **Additional officials** from the store carry id, name and topics only (no `unit`).
   Default: accept; baseline officials keep their `unit`.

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

## Sub-task 4: Additional officials from the store

- **Intent:** Allow ad-hoc officials without a code change, while the six existing officials
  behave exactly as today.
- **Expected outcomes:**
  - `cqa_check_official_authority` looks in the baseline first, then in `OFF` files from the
    store; results for `O-101` to `O-106`, unknown official and unknown topic are unchanged.
  - No agent tool can write officials (the authority check is a control, changed only by an
    administrator adding a file).
  - If the store is unreachable the baseline still answers; an unknown id is "unknown official"
    (fail closed, never authorised).
- **Todo list:**
  1. Extend the tool with the store lookup; keep `find_official` / `can_edit` semantics.
  2. Tests: baseline unchanged, store official found, store down, id clash.
- **Relevant context:** `tools/citizen_qa/data/officials.py`, `tools/citizen_qa/citizen_qa.py`
  (`cqa_check_official_authority`), evaluation case CQA-009.
- **Status:** [ ] pending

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

## Sub-task 6: Regression check, deploy and live verification (no documentation edits)

- **Intent:** Show that the existing scenario still behaves as documented, and prove the new
  path live, without touching existing documentation.
- **Expected outcomes:**
  - `python -m pytest -q` and ruff on touched files pass; existing tests unchanged.
  - A short list of existing statements that become untrue, for the user to decide on. From the
    files read so far: `docs/demo/citizen-qa-demo.md` line 13 and line 256 ("static mock data",
    "does not change when citizens ask"), line 52 (tools of `cqa_citizen`), the tool docstring
    that says static (code, updated in Sub-task 2). **None of these are edited without the user's
    approval**; the user may also choose to leave them.
  - Existing evaluation cases are untouched. New evaluation cases (citizen miss is logged and
    listed, published entry closes its gap) are proposed to the user as new files only if they
    want them; `ground_truth.json` is not edited unless the user agrees.
  - The user deploys and runs the existing scenes (they must behave as before), then the new
    path: ask an unanswerable question in `apps/citizen-chat`, list it as the maintainer, publish
    an entry for it, confirm it no longer appears. Only the user's report marks this verified.
- **Todo list:**
  1. Run the repo checks; report the result.
  2. Present the list of documentation statements to the user and wait for a decision.
  3. Ask the user whether to add new evaluation cases; add only if yes.
  4. Ask the user to deploy and run the existing and new scenes and report.
- **Relevant context:** `evaluation/citizen-qa/` (text-judged cases, tool calls not pinned),
  `docs/demo/citizen-qa-demo.md`, `docs/demo/scenarios/citizen-qa.js`, `scenarios/citizen-qa/scenario.yaml`.
- **Status:** [ ] pending

---

## Out of scope

Reading document bodies back, deleting or editing store records, a separate database or REST
service, contact details in handoff cases, authentication of officials, any change to
`apps/citizen-chat`, changes to how entries are added to `cqa_city_faq`, and any edit to
existing documentation, slides or evaluation files without the user's approval.
