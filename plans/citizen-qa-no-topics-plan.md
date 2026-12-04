# Citizen QA: remove topics, add not-city category and maintainer dismiss/promote

## Overview

Goal: improve the demo by showing that the citizen agent answers any question without a topic
taxonomy, and give maintainers control over the unanswered-question list.

Three changes:

1. **Remove topics completely.** No PARK, WASTE, DAYCARE, BUILD or LEISURE anywhere. Entry ids
   become `QA-nnn`. Topic is removed from validation, listing, gap logging, handoff, flows,
   instructions, evaluation and demo docs.
2. **Separate "not city related" category.** When the citizen agent decides a question is not
   about city services, it is logged with category `not_city`. The maintainer sees these in a
   separate list from the valid unanswered questions (category `city`).
3. **Maintainer actions on unanswered questions.** The maintainer can dismiss (block, cancel,
   mark invalid, delete: one action) a gap by id, and promote a `not_city` gap to a valid
   unanswered question. Direct action after chat confirmation, no approval flow.

Decisions already confirmed with the user:

- Topics removed fully, seed entries renamed (not just hidden).
- The new management tool is attached to `cqa_maintainer` and acts directly after the maintainer
  confirms in chat. This is a deliberate exception to the repo rule that write tools are
  flow-only, because it only writes bookkeeping records in `cqa_store`, never FAQ entries.
- Dismiss / block / cancel / invalid / delete are one `dismiss` action. `cqa_store` is
  append-only, so "delete" means hidden from all lists.

Design choices made in this plan (flag if you disagree):

- Seed id mapping (18 ids, 20 files; v2 files keep their version):
  PARK-001..005 to QA-001..005, WASTE-001..003 to QA-006..008, DAYCARE-001..004 to QA-009..012,
  LEISURE-001..004 to QA-013..016, BUILD-001..002 to QA-017..018. Next free id is QA-019.
- Two new store record types, same file-name-only convention as the existing ones:
  - `DIS_<gap id>_<yyyymmddhhmmss>.txt`: gap hidden from every list.
  - `PRO_<gap id>_<yyyymmddhhmmss>.txt`: a `not_city` gap is treated as `city`.
- Gap file names keep the slot that held the topic. It now holds the category: `CITY` or
  `NOTCITY`. The decoder reads any older topic code (`PARK`, ...) as `city`, so existing store
  data keeps working. New handoff records always write `NONE` in their topic slot (no format
  change); old handoff records with a topic code still decode.
- Baseline mock data (`data/unanswered.py`) replaces `topic_hint` with `category`. Existing U-001
  to U-005 become `city`. One or two baseline `not_city` examples are added so the not-city list
  is never empty in the demo.
- Effective category of a gap = `city` if it has a PRO record, else the category in its
  name. A DIS record hides the gap whatever its category. `promote` on a `city` gap and any action
  on an unknown or already dismissed gap return a clear error or "already" result.
- The same 50 percent word-overlap grouping applies, but only within the same category and
  language.

Behaviour of the tools after the change:

| Tool | Change |
|---|---|
| `cqa_log_unanswered_question(language, neutral_restatement, category="city")` | `category` is `city` or `not_city`; replaces `topic_hint`. |
| `cqa_list_unanswered_questions(category="city")` | `city` (default), `not_city` or `all`. `all` returns both as separate sections. Dismissed and resolved gaps are never shown. |
| `cqa_manage_unanswered_question(gap_id, action)` (new) | `action` is `dismiss` or `promote`. Works on `L-xxxxxx` and `U-nnn`. Writes one DIS or PRO record. Never raises; returns structured JSON. |
| `cqa_validate_entry`, `cqa_write_kb_entry`, `cqa_list_kb_entries`, `cqa_publish_entry` | `topic` parameter removed. Entry id format `QA-nnn`. `next_free_entry_id` is a single value. |
| `cqa_create_handoff_case`, `cqa_request_handoff` | `topic_hint` removed. |

## Sub-tasks

Each sub-task is independent and reviewable. Do them in order.

### 1. Store codec and client: category, DIS and PRO records

- **Intent:** Make the store layer topic-free and able to hide or promote gaps. Everything else
  builds on it.
- **Expected outcomes:**
  - `storecodec.py` encodes and decodes gaps with a category, plus DIS and PRO records.
  - `merge_gaps` filters by category, hides dismissed and resolved gaps, and reclassifies
    promoted gaps.
  - `storeclient.py` has `record_gap` without topic validation and a new `record_gap_action`
    (dismiss or promote) that is idempotent.
  - Both tool packages carry identical copies of the shared modules.
- **Todo list:**
  - [x] In `storecodec.py`: remove the `topics` import; replace topic with category in
    `encode_gap`, `decode_name`, `gap_groups`, `match_key`, `new_key`, `open_gap_rows`,
    `merge_gaps`; read any non-`NOTCITY` code as `city`.
  - [x] Widen `_ENTRY_ID` and `_RES_NAME` to `QA-\d{3}`; keep tolerating old ids in RES records
    already in the store (accept `QA-[A-Z]+-\d{3}` when decoding, write `QA-\d{3}` only).
  - [x] `encode_hc` always writes `NONE`; `decode_name` still accepts old topic codes.
  - [x] Add `encode_dis`, `encode_pro`, decoder entries, a `dis` and `pro` section in
    `decode_all`, and include them in `total_events`.
  - [x] Add `dismissed_ids` and `promoted_ids` helpers; apply them in `merge_gaps`.
  - [x] In `storeclient.py`: remove the `topics` import and the `UNKNOWN_TOPIC` check; add
    `category` argument (`city` or `not_city`); add `record_gap_action(store, gap_id, action)`;
    change `merged_gaps(store, category, limit)`.
  - [x] Update `data/unanswered.py`: `category` field, `list_gaps(category)`, add not-city
    baseline example(s).
  - [x] Delete `data/topics.py` in `tools/citizen_qa/` only after all its imports are gone
    (sub-task 3 removes the last ones in `tools/citizen_qa_writer/`).
  - [x] Copy changed shared modules (`storecodec.py`, `storeclient.py`, `data/unanswered.py`)
    to `tools/citizen_qa_writer/`.
- **Relevant context:**
  - [`tools/citizen_qa/storecodec.py`](../tools/citizen_qa/storecodec.py): regexes at lines 45-56,
    `encode_*` at 150-186, `decode_name` at 197, `merge_gaps` at 323.
  - [`tools/citizen_qa/storeclient.py`](../tools/citizen_qa/storeclient.py): `record_gap` at 99,
    `merged_gaps` at 190.
  - [`tools/citizen_qa/data/unanswered.py`](../tools/citizen_qa/data/unanswered.py).
  - Tests `tests/test_citizen_qa_store.py` and `tests/test_citizen_qa_unanswered.py` check the
    codec, and the repo tests check that package copies match.
- **Status:** `[x] done`
- **Done (2026-12-04):** all todos above are done except "Delete `data/topics.py`", which is left
  for sub-task 3 (`entry.py`, `citizen_qa.py` and the writer tool still import it). The three
  shared modules are byte-identical in `tools/citizen_qa/` and `tools/citizen_qa_writer/`.
- **Notes for the next sub-tasks (final API):**
  - Categories: `storecodec.CATEGORY_CITY = "city"`, `CATEGORY_NOT_CITY = "not_city"`,
    `storecodec.CATEGORIES`. `normalize_category(value)` accepts case and `-` (`NOT-CITY`), maps
    empty to `city`, else raises `ValueError`. `category_filter(value)` returns `None` for `all`.
  - File names: `GAP_CITY_...` / `GAP_NOTCITY_...`, `HC_<n>_<lang>_NONE_<date>.txt`,
    `DIS_<gap_id>_<yyyymmddhhmmss>.txt`, `PRO_<gap_id>_<yyyymmddhhmmss>.txt`.
  - `storeclient.record_gap(store, category, language, restatement, when=None, ascii_fold=None)`
    returns `logged`, `gap_id`, `times_asked`, `new_gap`, or `logged: False` with `error_code`
    `UNKNOWN_CATEGORY`, `NO_WORDS`, `CAP_REACHED` or a KbError code (`WRITE_FAILED`, ...). The tool
    should map invalid categories itself or pass them through; empty means `city`.
  - `storeclient.record_gap_action(store, gap_id, action, when=None)`; `action` is `dismiss` or
    `promote`. Never raises. Success: `{"done": True, "gap_id", "action", "already_done",
    "file_name"?}` (`file_name` only when a record was written). Errors (`done: False`, `error_code`,
    `message`): `INVALID_ACTION`, `INVALID_GAP_ID`, `GAP_NOT_FOUND`, `ALREADY_DISMISSED` (promote
    on a dismissed gap), `ALREADY_RESOLVED`, `ALREADY_CITY` (promote on a city gap), or a KbError
    code. A repeated dismiss or promote returns `done: True, already_done: True`.
  - `storeclient.merged_gaps(store, category="city", limit=10) -> (rows, store_ok)`. Raises
    `ValueError` for a category other than `city`, `not_city`, `all` (and empty = city), so
    `cqa_list_unanswered_questions` must validate first (use `storecodec.category_filter`).
    Rows have `gap_id, language, category, times_asked, last_asked, question`; `category` is the
    effective one (a promoted gap shows `city`). `topic_hint` no longer exists in rows.
    For `all`, rows are one list sorted by count; split by `row["category"]` to build sections.
  - `storecodec.merge_gaps(decoded, category="city", limit=10)`, `open_gap_rows(decoded,
    category="all")`, `find_gap(decoded, gap_id)`, `dismissed_ids`, `promoted_ids`,
    `effective_category`. `decode_all` returns keys `gaps, res, hc, dis, pro`.
  - `storeclient.record_handoff(store, case_id, language, topic="", when=None)`: `topic` is
    ignored and kept only so `citizen_qa.py` still works; remove the parameter in sub-task 2 when
    the tool stops passing it (the tests call it without `topic`). `codec.encode_hc(case_id,
    language, when)` has no topic.
  - `storecodec.encode_res` and `_ENTRY_ID` now accept only `QA-nnn`; decoding still accepts
    `QA-PARK-006`-style ids. Until sub-task 3 changes `entry.py`/the writer tool, resolving a gap
    through `cqa_publish_entry` fails with `INVALID` (RES write rejected, entry stays published).
  - `data/unanswered.py`: rows have `category`; `list_gaps(category="city")` accepts `city`,
    `not_city`, `all`. Baseline: U-001..U-005 city, U-006 and U-007 not_city.
  - Test status after sub-task 1 (`python -m pytest tests -q`): 740 passed, 23 failed. The 23
    failures are owned by later sub-tasks: `tests/test_citizen_qa_unanswered.py` (15, the tool
    still takes `topic_hint`; sub-task 2) and `tests/test_citizen_qa_resolve.py` (8, the writer
    still builds `QA-PARK-nnn` ids; sub-task 3). The store and handoff-record tests pass.

### 2. Citizen-side tools and the new management tool

- **Intent:** Expose category in logging and listing, add the maintainer management tool, and
  remove topic from the handoff tool.
- **Expected outcomes:**
  - `cqa_log_unanswered_question` takes `category`; invalid values return a structured error.
  - `cqa_list_unanswered_questions` takes `category` and returns separate sections for `all`.
  - `cqa_manage_unanswered_question` exists, is declared in the scenario manifest and attached to
    the maintainer only.
  - `cqa_validate_entry` and `cqa_create_handoff_case` have no topic.
- **Todo list:**
  - [x] Edit [`tools/citizen_qa/citizen_qa.py`](../tools/citizen_qa/citizen_qa.py): rewrite the
    docstrings (they are what the agent reads), replace `topic_hint`/`topic` parameters, drop the
    `topics` import.
  - [x] Add `cqa_manage_unanswered_question` with `expected_credentials` for `cqa_kb_writer`,
    using `_open_store` and `storeclient.record_gap_action`. Return `status`, `gap_id`,
    `action`, `already_done`.
  - [x] Remove `topic` from `cqa_validate_entry`; `entry.py` updated in both packages to validate `^QA-(\d{3})$` and render without `Aihe:`.
  - [x] Update [`scenarios/citizen-qa/scenario.yaml`](../scenarios/citizen-qa/scenario.yaml):
    add the tool to `names` and `attached`, update the header comment.
  - [x] Update `agents/citizen-qa-maintainer/agent.yaml` tools list to include `cqa_manage_unanswered_question`.
- **Relevant context:** error format `_error(...)` and `_open_store(...)` already exist in
  `citizen_qa.py`; follow the "tools never raise" pattern.
- **Status:** `[x] done`
- **Done (2026-12-04):**
  - `tools/citizen_qa/citizen_qa.py`: `cqa_list_unanswered_questions` takes `category` ("city", "not_city", "all" returning separate sections) and validates category; `cqa_log_unanswered_question` takes `category` ("city" or "not_city"); `cqa_manage_unanswered_question` implements dismiss/promote; `cqa_validate_entry` and `cqa_create_handoff_case` have topic removed; topics import removed.
  - `tools/citizen_qa/entry.py` and `tools/citizen_qa_writer/entry.py` updated identically: `ENTRY_ID_RE = ^QA-(\d{3})$`, topic checks and `Aihe:` line dropped.
  - `tools/citizen_qa/storeclient.py` and `tools/citizen_qa_writer/storeclient.py` updated identically: `topic` argument removed from `record_handoff`.
  - `scenarios/citizen-qa/scenario.yaml`: `cqa_manage_unanswered_question` added to `names` and `attached`; manifest header comment updated with exception note.
  - `agents/citizen-qa-maintainer/agent.yaml`: added `cqa_manage_unanswered_question` to `tools:` list (instruction text left for sub-task 4).
  - Tests updated and added in `tests/test_citizen_qa_unanswered.py`, `tests/test_citizen_qa_tools.py`, `tests/test_citizen_qa_handoff_record.py`.
- **Notes for the next sub-task (Sub-task 3):**
  - Sub-task 3 handles `citizen_qa_writer.py`, `flows/citizen_qa/`, renaming the seed KB entries in `knowledge/citizen-qa/entries/`, and deleting `data/topics.py`.
  - Remaining test failures (34 tests) are all in `tests/test_citizen_qa_resolve.py` (24) and writer tool tests in `tests/test_citizen_qa_tools.py` (10), which expect the writer and seed KB to use `QA-001`..`QA-018` instead of `QA-PARK-006`.

### 3. Entry format, writer tools, publish flow and seed knowledge base

- **Intent:** Remove topic from entry ids, validation, writing and listing, and rename the seed
  documents.
- **Expected outcomes:**
  - Entry id is `QA-nnn`; there is no topic field or `Aihe:` line.
  - `cqa_list_kb_entries` has no topic filter and returns one `next_free_entry_id`.
  - `cqa_publish_entry` has no topic input.
  - Seed files are `QA-001_v1.txt` ... `QA-018_v1.txt` (with the two v2 files), and the
    `Tunnus:` lines inside match.
- **Todo list:**
  - [x] Edit `entry.py` in both packages: `ENTRY_ID_RE = ^QA-(\d{3})$`, drop topic checks and
    the `Aihe` line from `render`, update messages.
  - [x] Edit [`tools/citizen_qa_writer/citizen_qa_writer.py`](../tools/citizen_qa_writer/citizen_qa_writer.py):
    `_ENTRY_FILE_RE`, `list_entries`, `write_entry`, `cqa_write_kb_entry`, `cqa_list_kb_entries`,
    `_GAP_ID_RE` stays. Delete `tools/citizen_qa_writer/data/topics.py`.
  - [x] Edit [`flows/citizen_qa/cqa_publish_entry.py`](../flows/citizen_qa/cqa_publish_entry.py)
    (EntryArgs, tool mapping, required-field list, approval form text) and
    [`flows/citizen_qa/cqa_request_handoff.py`](../flows/citizen_qa/cqa_request_handoff.py)
    (remove `topic_hint` at lines 29, 38, 114).
  - [x] Rename the 20 files in `knowledge/citizen-qa/entries/` per the mapping, edit `Tunnus:`,
    `Korvaa:` and remove `Aihe:` lines, update the document list in
    [`knowledge/citizen-qa/cqa_city_faq.yaml`](../knowledge/citizen-qa/cqa_city_faq.yaml).
    Check that the text of each entry does not mention its old id.
  - [x] Update [`knowledge/citizen-qa-store/cqa_store.yaml`](../knowledge/citizen-qa-store/cqa_store.yaml)
    and `STORE_README.txt` where they list record types.
- **Relevant context:** the original id of every entry is in the mapping above; v2 files are
  `QA-WASTE-001_v2` (to `QA-006_v2`) and `QA-LEISURE-002_v2` (to `QA-014_v2`).
- **Status:** `[x] done`
- **Done (2026-12-04):**
  - `citizen_qa_writer.py`: `_ENTRY_FILE_RE = ^(QA-(\d{3}))_v(\d+)\.txt$` (old `QA-PARK-nnn` files in a live KB are ignored by the listing); `list_entries(api_key, base_url, iam_url="", http=None)` returns `next_free_entry_id` as one string (`QA-019` on the seed) and no `topic_filter`; `cqa_list_kb_entries()` and `cqa_write_kb_entry` have no `topic`; docstrings use `QA-001`.
  - `data/topics.py` deleted (`git rm`) in both packages; nothing imports it (checked tools, tests, scripts, flows).
  - `flows/citizen_qa/cqa_publish_entry.py` and `cqa_request_handoff.py`: `topic` and `topic_hint` removed from schemas, tool mapping and descriptions. The approval form had no topic text.
  - Seed KB: 20 files renamed with `git mv` per the mapping; `Tunnus:` and `Korvaa:` updated, `Aihe:` removed; no old ids remain in `knowledge/`. `cqa_city_faq.yaml` document list and description, `cqa_store.yaml` and `STORE_README.txt` (DIS, PRO, category) updated.
  - Tests updated: `test_citizen_qa_tools.py` (new no-topic list tests, `QA-019` as the new-entry id), `test_citizen_qa_resolve.py` (`QA-019`/`QA-016`, topics.py copy check removed).
  - Validation: `python -m pytest tests -q` gives 773 passed, 0 failed; `python wxodemo.py validate citizen-qa` is `[ok]`; `ruff check --select F,B` on the writer is clean. Default ruff still reports E501/I001/UP findings that exist in the untouched baseline style of these files (long lines, import order), not new.
- **Notes for the next sub-task (Sub-task 4):**
  - Agent instructions still mention topics and the old tool arguments: `agents/citizen-qa/agent.yaml` and `agents/citizen-qa-maintainer/agent.yaml` (`cqa_list_kb_entries` per topic, `QA-PARK-nnn` examples, `topic_hint`). The tool signatures changed: `cqa_list_kb_entries()` takes nothing, `cqa_publish_entry` has no `topic`, `cqa_request_handoff` has no `topic_hint`.
  - `cqa_list_kb_entries` now returns `next_free_entry_id` as a string such as `QA-019`.
  - Still referencing old ids and left for Sub-task 5: `scripts/probe_cqa_store.py` lines 85-87 (`encode_gap("LEISURE", ...)`, `encode_res("U-002", "QA-LEISURE-005", 1)` and `encode_hc(..., "PARK", ...)` use the old signatures; the script now stops with `ValueError` in `probe_names()` before it writes anything; it connects to the live store, so do not run it without intent), `evaluation/citizen-qa/` ground truth and test cases, `tests/test_citizen_qa_store.py` (intentionally uses old ids to test backward-compatible decoding). Demo docs are Sub-task 6.

### 4. Agent instructions and READMEs

- **Intent:** Teach both agents the new behaviour and make the topic-free experience visible.
- **Expected outcomes:**
  - Citizen agent: no topic mention; logs `category=not_city` when the question is not about
    city services, otherwise `city`; the no-answer reply is unchanged for the citizen. Version
    check query examples use `QA-nnn` ids.
  - Maintainer agent: explains `QA-nnn`, lists the valid list and the not-city list separately,
    and handles dismiss and promote wording.
- **Todo list:**
  - [ ] [`agents/citizen-qa/agent.yaml`](../agents/citizen-qa/agent.yaml): lines 59-61 (`Aihe`),
    76-78 (`QA-LEISURE-002` example), 120-122 (logging), 129-136 (handoff `topic_hint`),
    description text.
  - [ ] [`agents/citizen-qa-maintainer/agent.yaml`](../agents/citizen-qa-maintainer/agent.yaml):
    lines 30-33 (entry id), 57-59 (`cqa_list_kb_entries` per topic), the "Unanswered questions"
    section, tool list, "What you must not do". New rules:
    - Treat "dismiss", "block", "cancel", "invalid", "remove", "delete" plus a gap id as `dismiss`;
      "promote", "make valid", "it is city related" as `promote`.
    - Always show the question and ask for confirmation before calling
      `cqa_manage_unanswered_question`; call it once per gap; report the result verbatim.
    - Show valid and not-city lists as separate tables; offer drafting only from the valid list;
      a not-city item must be promoted first.
    - Never dismiss or promote a gap the official did not name, and never use the tool to change
      FAQ entries.
  - [ ] [`agents/citizen-qa/README.md`](../agents/citizen-qa/README.md) and
    [`agents/citizen-qa-maintainer/README.md`](../agents/citizen-qa-maintainer/README.md): tool
    tables, no topics, new tool and categories.
- **Relevant context:** keep instruction style (## sections, numbered procedures). The
  maintainer's draft-then-confirm pattern in "Unanswered questions" is the template for the new
  confirm-then-act pattern.
- **Status:** `[x] done`
- **Done (2026-12-04):**
  - `agents/citizen-qa/agent.yaml`: `Aihe` removed from the field list, example id is `QA-014`, the no-answer step logs with `language`, `neutral_restatement` and `category` (`not_city` for questions not about city services, else `city`), the citizen-facing reply is unchanged, handoff passes `language` and `question_summary` only. The description had no topic wording, so it is unchanged.
  - `agents/citizen-qa-maintainer/agent.yaml`: description updated; entry id `QA-<nnn>` with sequential numbering and `next_free_entry_id`; examples use `QA-001`; step 3 calls `cqa_list_kb_entries` with no parameter; "Unanswered questions" rewritten (listing with `category` "all" as two separate tables, drafting only from the valid list, promote first for not-city, dismiss/promote wording and synonyms, confirm in chat before every `cqa_manage_unanswered_question` call, one gap per call, verbatim result, hidden-not-deleted note); "What you must not do" extended; the intro notes the bookkeeping-write exception.
  - Both agent READMEs: tool tables, no topics, `QA-001` to `QA-018` seed, categories, new tool, deliberate exception, baseline `U-006`/`U-007` not-city examples.
  - Validation: `python wxodemo.py validate citizen-qa` is `[ok]`; `python -m pytest tests -q` gives 773 passed. grep of `agents/` for PARK/WASTE/DAYCARE/BUILD/LEISURE/topic only finds "no topics" statements and ordinary words ("parking permit", "building"). No test needed changes.
- **Notes for the next sub-task (Sub-task 5):**
  - The maintainer instructions tell the agent to call `cqa_list_unanswered_questions` with `category` = "all" and use the `city_gaps` and `not_city_gaps` keys of the response; evaluation cases for the maintainer should expect two separate lists and a chat confirmation before dismiss or promote.
  - The citizen instructions ask for `category` = "not_city" for questions that are not about city services at all; a not-city evaluation case should expect that log call and the unchanged no-answer reply.

### 5. Tests, evaluation and probe script

- **Intent:** Keep the offline suite and the evaluation consistent with the new ids and behaviour.
- **Expected outcomes:**
  - Offline tests pass and cover: category in gap names, backward-compatible decoding of old
    `GAP_PARK_...`, DIS hides a gap, PRO moves a not-city gap into the valid list, grouping only
    within a category, idempotent actions, `QA-nnn` validation, no-topic listing.
  - Evaluation cases use the new entry ids and include at least one not-city question.
- **Todo list:**
  - [x] Update `tests/test_citizen_qa_tools.py`, `test_citizen_qa_store.py`,
    `test_citizen_qa_unanswered.py`, `test_citizen_qa_resolve.py`,
    `test_citizen_qa_handoff_record.py`; add new tests for the management tool and categories.
  - [x] Update [`evaluation/citizen-qa/ground_truth.json`](../evaluation/citizen-qa/ground_truth.json)
    and the `tc_cqa001`, `004`, `005`, `012` test case files (ids and text); add a not-city case
    and update the unanswered case wording.
  - [x] Update `scripts/probe_cqa_store.py` if it uses topics.
  - [x] Run the offline test suite and the repo scenario validation (`src/wxodemo/validate.py`
    via the repo's usual command) and fix findings.
- **Relevant context:** `tests/test_demo_scripts_bundle.py` and `tests/test_scaffold_validate.py`
  also check manifests and the demo bundle.
- **Status:** `[x] done`
- **Done (2026-12-04):**
  - `evaluation/citizen-qa/ground_truth.json`: all entry IDs updated to `QA-nnn` mapping (`QA-001`, `QA-002`, `QA-006` v2, `QA-013`, `QA-014` v2 revoked, next free `QA-019`); topic mentions/filters removed from all case descriptions, prompts, and notes; added `CQA-014-not-city-question` to `smoke_prompts` and `cases`.
  - `evaluation/citizen-qa/test_cases/`: `tc_cqa001`, `004`, `005`, `012` updated to use `QA-001`, `QA-013`, `QA-014`, `QA-006`; added `tc_cqa014_not_city_question.json`.
  - `scripts/probe_cqa_store.py`: updated `probe_names` to new signatures (`encode_gap("city", ...)`, `encode_hc("HC-123456", "fi", ...)`, `encode_res("U-002", "QA-013", 1)`, `encode_dis`, `encode_pro`, `GAP_CITY_...`, `GAP_NOTCITY_...`); verified syntax with `python -m py_compile`.
  - Tests: added test coverage in `tests/test_citizen_qa_unanswered.py` (`test_manage_on_resolved_or_dismissed_gap`); existing test suite already covers DIS/PRO decode, backward-compatible decoding, QA-nnn validation, listing without topics, and flow schemas.
  - Validation: `python -m pytest tests -q` gives 774 passed; `python wxodemo.py validate citizen-qa` is `[ok]`; `ruff check` on modified files is clean.
- **Notes for the next sub-task (Sub-task 6):**
  - Update demo scripts and slides (`docs/demo/citizen-qa-demo.md` and `docs/demo/scenarios/citizen-qa.js`) using the `scenario-demo-docs` skill:
    - Use `QA-nnn` IDs throughout (`QA-001`..`QA-018`, `QA-019` for newly published).
    - Remove all topic taxonomy references (no topic choices/filters).
    - Include scenes for: citizen asks a not-city question, maintainer sees the separate valid vs not-city lists, maintainer promotes a not-city gap, maintainer dismisses a gap (with chat confirmation).
    - Regenerate `docs/demo/demo-scripts-bundle.js` with `python docs/demo/build-demo-scripts-bundle.py`.
    - Update cross-references in `plans/citizen-qa-plan.md` and `plans/citizen-qa-shared-store-plan.md`.

### 6. Demo script, slides and design docs

- **Intent:** Make the demo show the new story: any question, one pool, not-city list, dismiss
  and promote.
- **Expected outcomes:**
  - [`docs/demo/citizen-qa-demo.md`](../docs/demo/citizen-qa-demo.md) and
    [`docs/demo/scenarios/citizen-qa.js`](../docs/demo/scenarios/citizen-qa.js) use `QA-nnn` ids,
    no topics, and have scenes for: citizen asks a not-city question, maintainer sees it in the
    not-city list, promote one, dismiss one.
  - The `docs/demo/demo-scripts-bundle.js` is regenerated and consistent.
  - Verification status wording follows the repo convention: changed scenes are marked "changed
    after the last live run; not re-verified".
- **Todo list:**
  - [ ] Use the `scenario-demo-docs` skill for the script and slides.
  - [ ] Update scenes 1, 3, 4, 6, 8, 11 to 14 (ids and topic wording: lines 55, 62-75, 90-95,
    137, 161, 205, 255, 279, 324, 344-346, 375, 394-399).
  - [ ] Add the new scenes; update the scene count and the prerequisites checklist (line 44
    mentions `QA-PARK-006`, now `QA-019`).
  - [ ] Regenerate the bundle with `docs/demo/build-demo-scripts-bundle.py`.
  - [ ] Add a short note to [`plans/citizen-qa-plan.md`](citizen-qa-plan.md) and
    [`plans/citizen-qa-shared-store-plan.md`](citizen-qa-shared-store-plan.md) pointing to this plan.
- **Relevant context:** `.bob/skills/scenario-demo-docs/SKILL.md` for the script and slide rules;
  Incident Triage is the template.
- **Status:** `[x] done`
- **Done (2026-12-04):**
  - `docs/demo/citizen-qa-demo.md` rewritten: 18 scenes (was 15). Old ids and topic wording removed (`QA-PARK-nnn` etc., `QA-<TOPIC>-<nnn>`, "leisure" prompts, the topic column in the handoff text); the reset checklist now needs the next free id `QA-019` and a clean `cqa_store`. New "story" block in section 1 (no topic taxonomy, not-city list, dismiss hides and does not delete). New scenes: 8 (citizen asks a not-city question, prompt "Which football team will win the league this year?"), 9 (two lists; replaces the old leisure listing scene), 10 (promote `U-007` after a chat confirmation), 11 (dismiss `U-006` after a chat confirmation). Old scenes 9 to 15 are now 12 to 18 (real-question loop, missing facts, new version, new entry, citizen gets answer, change answer, evaluation).
  - Verification status: scenes 1 to 7 and 13 to 17 are marked "Changed after the last live run ...; not re-verified" with the earlier live result kept and labelled; scenes 8, 10, 11, 12 are "Not run yet (new scene)"; scene 9 is changed, not re-verified. Nothing is claimed as verified after the change. Evaluation scene says 7 test cases.
  - `docs/demo/scenarios/citizen-qa.js`: prompt cards 8 to 17 replaced to match the md (10 new or changed prompts, same order, `QA-001` in the change prompt); slide text updated (no topic wording, new objectives and cards, `cqa_manage_unanswered_question` tool chip and mapping row, 7 fixed examples, handoff no longer records a topic, citizen and maintainer scene split "1 to 8 and 16"). Manifest `status: live` and `demo.script` untouched (no scene count in the manifest).
  - `docs/demo/demo-scripts-bundle.js` regenerated with `python docs/demo/build-demo-scripts-bundle.py` (citizen-qa: 18 scenes, 17 prompt cards).
  - `plans/citizen-qa-plan.md` and `plans/citizen-qa-shared-store-plan.md` got a short "Superseded in part" note pointing here.
  - Leftover grep: root `README.md` and `apps/` have no topic or old-id references (README row for citizen-qa is generic); `docs/` has none outside the files above. Remaining hits are in other scenarios or in the intentionally historical plan text and in `tests/test_citizen_qa_store.py` (backward-compat decoding).
  - Validation: `python wxodemo.py validate citizen-qa` is `[ok]` (prompt equality md vs slides, bundle fresh, tool chips against manifest); `python -m pytest tests -q` gives 774 passed (including `tests/test_demo_scripts_bundle.py`); `python wxodemo.py validate` is `[ok]` for every scenario.
- **Notes for Sub-task 7 (user-run live deploy):**
  - Deploy with `python wxodemo.py deploy citizen-qa`, then check `cqa_city_faq` for old `QA-PARK-...`, `QA-WASTE-...`, `QA-DAYCARE-...`, `QA-BUILD-...`, `QA-LEISURE-...` documents (demo script section 4 and open item 5 say this is unverified).
  - Walk through scenes 5, 8, 9, 10, 11, 12 in a browser and update the verification table in `docs/demo/citizen-qa-demo.md` scene by scene (and the opening paragraph) from what you observe. The new scenes use the fixed ids `U-007` (promote) and `U-006` (dismiss); the records stay in `cqa_store`, so a second run needs other ids or a cleared store.
  - Scene 8 and 11 note that the not-city list can show a fixed `U-006` row and a live row for the same football question; dismiss by id removes only one of them.
  - If a prompt changes during live testing, change it in the md, the slide `prompt-box`, and `ground_truth.json` together, rebuild the bundle and run `validate`.

### 7. Deploy and live verification (user-run)

- **Intent:** Confirm the change works on the real instance and handle old data.
- **Expected outcomes:** Only `QA-nnn` documents exist in `cqa_city_faq`; the live agents behave
  as described; scene status in the demo doc is updated by the user.
- **Todo list:**
  - [ ] Check whether the old `QA-PARK-...`, `QA-WASTE-...`, `QA-DAYCARE-...`, `QA-BUILD-...`
    and `QA-LEISURE-...` documents remain in `cqa_city_faq` after `python wxodemo.py deploy
    citizen-qa` (the demo doc says this was not verified). If they do, delete them or recreate
    the KB, otherwise the citizen agent can retrieve duplicates.
  - [ ] Re-import the tools, agents and flows; no connection changes are needed.
  - [ ] Walk through the demo scenes in the browser; ask a not-city question, list, promote,
    dismiss, confirm the lists change.
  - [ ] Existing store records: old `GAP_<TOPIC>_...` records appear as `city`; no cleanup
    needed.
- **Relevant context:** `connections/citizen-qa/cqa_kb_writer.yaml` is unchanged.
- **Status:** `[ ] pending`

## Risks

- Renaming seed documents requires the live KB to be cleaned, or old and new entries coexist.
- The maintainer agent can now write to `cqa_store` directly. The mitigation is chat
  confirmation, one gap per call, and a tool that only writes DIS and PRO records.
- An LLM may misjudge "not city related". Promote exists for this reason, and dismissed items
  stay in the store as an audit trail.
