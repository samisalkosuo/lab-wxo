# Plan: Raw unanswered questions in the store, Q&A entries as CSV, complete entry listing

> Supersedes, for the parts named here, `citizen-qa-shared-store-plan.md` (GAP file-name slug, fixed
> body text) and `citizen-qa-no-topics-plan.md` (entry document format `Tunnus:/Kysymys:/...` in `.txt`).
> Everything else in those plans (record types RES, HC, DIS, PRO, the publish flow, baseline gaps
> U-001 to U-005, versioning rules, store caps, the "never raises" write policy) stays.

## Overview

Three problems, one rework, no external dependencies (everything stays inside watsonx Orchestrate):

1. **Maintainer does not see the real unanswered question.** A live gap (`L-xxxxxx`) is stored only as
   a shortened slug in the file name: at most 8 words, 20 characters each, 48 characters joined, words
   with digits or `@` dropped, and the whole name at most 140 bytes
   (`storecodec.sanitize_tokens`, `MAX_TOKENS`, `MAX_SLUG_CHARS`, `MAX_NAME_BYTES`). The file body is
   fixed text (`storecodec.body_text`) and a KB document cannot be read back, so the file name is the
   only place to keep the text.
2. **Q&A entries are stored as key-value text (`.txt`).** The platform docs recommend CSV with a
   `Question` and an `Answer` column, one pair per row, so each pair is processed as one unit.
3. **`cqa_list_kb_entries` and `cqa_get_kb_entry` miss entries published live.** Question and answer
   text comes from the in-code `ENTRIES` (`data/entries.py`, `get_entry`); `register_entry` only fills
   memory of the current process. A fresh process lists a live-published entry (for example `QA-023`)
   with empty text.

### Decisions confirmed with the user

- Store the **raw original question** the citizen wrote (transparency: the official sees what was
  really asked). Not a neutral restatement and not scrubbed of digits. The raw text goes into the
  GAP **file name**, encoded (base64url, compressed first if needed), so no KB read-back is needed.
- **Old `GAP_...` records are not kept compatible.** The codec decodes only the new format. The
  stores are recreated (no delete API exists): remove and re-import `cqa_store` and `cqa_city_faq`.
- **Fix the `list_entries()` gap** by mirroring: one extra **`ENT` record** per published entry version
  in `cqa_store`. The entry text is compressed and base64-encoded into file-name shard(s).
  `list_entries()` and `cqa_get_kb_entry` decode it. Baseline seed entries stay in code.
- Q&A as CSV; **the main question and each paraphrase get their own row** with the same answer
  (proposed, to be verified by the probe, see Sub-task 0).

### Open questions that Sub-task 0 answers (the design branches on them)

| # | Question | Why it matters |
|---|---|---|
| A | What is the real maximum file-name length, and are mixed-case letters, `-`, `_` kept exactly? Earlier probe proved only ASCII up to 255 characters and non-ASCII up to 122 bytes, all listed as sent | Decides whether one raw question or one ENT record fits in one file, or must be split into shards. **Answered (see Sub-task 0 result): the limit is the index chunk size, not the name listing** |
| B | Does the platform accept `.csv` through `PUT .../documents` with `Content-Type: text/csv`, and what does a retrieved chunk look like (header row, extra columns, one row per chunk)? | Decides the CSV column layout (metadata columns vs. metadata inside the Answer cell) and the agent prompt wording |
| C | Does one entry with 4 to 6 near-identical rows crowd the retrieval results (top_k default 10) or confuse the version check? | Decides whether paraphrase rows stay |

### Design (after the probe confirms it)

**Index chunk size (new, from probe A).** `knowledge/citizen-qa-store/cqa_store.yaml` gets
`vector_index.chunk_size: 2000` and `chunk_overlap: 100`. With the default chunk size (400) a file name
of about 500 characters already breaks the index; with 2000 a 1500 character name stayed healthy. The
store is attached to no agent, so a larger chunk size costs nothing.

**GAP record (new format).** `GAP_<CITY|NOTCITY>_<lang>_<yyyymmddhhmmss>_<key>_<payload>.txt`. The
payload is the **last** field, so a `_` inside base64url cannot break parsing. Payload = base64url
(padding stripped) of the UTF-8 raw question, compressed with zlib first when that makes it shorter
(a marker in the first character says which). Grouping of repeats still uses a word overlap
(Jaccard), now computed from the **decoded raw text** (letters only, lower-cased, for matching only;
nothing is dropped from what is stored). **One file per event, no shards for gaps.** The raw question
is capped at 500 characters and the whole file name at **1000 characters** (a margin under the 1500
that was proven healthy); if the encoded payload does not fit, the text is shortened further and the
tool result says `truncated: true`. The codec refuses to build a longer name, because a name that is
too long is not rejected: it is listed first, then dropped, and the KB index goes to `error` (probe A).
All names are ASCII (the payload is base64url), so the non-ASCII behaviour of names does not matter.

**Listing.** A gap row keeps `gap_id, language, category, times_asked, last_asked` and gets the **full
first raw question** as `question`, plus `asked_as`: up to 5 distinct raw wordings, so the official
sees how citizens phrased it. Baseline rows are unchanged.

**ENT record (mirror of a published version).** `ENT_<QA-nnn>_v<n>_<part>of<total>_<payload>.txt`;
payload = base64url of zlib-compressed JSON of the normalized entry fields (version, replaces, status,
effective date, question, paraphrases, answer, source). Each shard carries at most about 800
characters of payload (name under 1000 characters); a typical seed entry (about 600 characters of text)
needs one shard, a long one several, with a hard cap on the number of shards and a clear refusal
above it (an entry field may be 2000 characters, `entry.MAX_FIELD`). `write_entry` writes it after the entry file
is stored and **never turns a stored entry into an error** if the mirror fails (same policy as
`_resolve_gap`; the result gets `mirror_written` and a note). Decoding order: code seed first
(`entries_data`), then ENT records. A version missing from both lists with an empty text and
`text_available: false`, so a failure is visible and never silent.

**CSV entry document.** One file per entry version, still append-only: `QA-006_v2.csv`. One header row
and one row per phrasing (canonical question first, then each paraphrase). Proposed columns, subject
to probe B: `Question, Answer, Entry, Version, Replaces, Status, Effective, Source, Owner`. The first two
columns follow the documented recommendation; the other columns carry what the citizen agent needs for
the version check and the source line. If probe B shows extra columns are not retrieved with the row,
the fallback is to put the metadata into the Answer cell as labelled text. CSV quoting uses Python
`csv` (stdlib). The parsed form is the same dict as today, so `validate`, `version_ref`, the flow and the
write tool keep their contracts; only `render`, `parse`, `filename` and the `.txt` checks change.

**Honest limits to state in the hand-over:** no delete, so test runs leave records; a raw question may
contain personal data (the user chose transparency over scrubbing; only officials see the list, and the
store is attached to no agent); two writes at the same moment can still lose one; an entry mirror can
need several shards (several index rebuilds, so publish takes longer); retrieval quality with CSV rows
is checked live, not assumed.

---

## Sub-task 0: Live probe (gate for everything else)

- **Intent:** Answer open questions A, B, C with the real instance before any design is frozen.
- **Expected outcomes:** A recorded result table in this plan: maximum accepted name length (ASCII and
  Unicode), case and character preservation for base64url payloads, CSV upload accepted or not,
  how a retrieved chunk looks, and a verdict on column layout and paraphrase rows.
- **Todo list:**
  1. Extend `scripts/probe_cqa_store.py` (or add a sibling script) to create a throwaway KB, write
     names of 150, 255, 400, 800 and 1500 characters with mixed-case base64url payloads and read them
     back through the status listing; compare exactly. Probe KB names use a `probe_` prefix so the real
     stores are untouched.
  2. Upload a 6-row CSV (canonical question plus paraphrases, Finnish) with the same multipart call as
     `put_new_file` but `Content-Type: text/csv`; wait for the index.
  3. Ask the user to run it and, with a throwaway agent that has only the probe KB (pattern used in
     `plans/incident-triage-plan.md` line 172, because no direct retrieve call works), send 6 questions
     and record the returned passages and citations.
  4. Record results here; choose: one file or shards, metadata columns or in-cell metadata, keep or drop
     paraphrase rows. Remove the throwaway agent.
- **Relevant context:** `tools/citizen_qa_writer/kbclient.py` (`put_new_file` hard-codes `text/plain`,
  `file_names` reads `original_file_name`), `scripts/probe_cqa_store.py`, `plans/citizen-qa-shared-store-plan.md`
  "Sub-task 1 result", ADK docs "Creating built-in Milvus knowledge bases" (supported types, 5 MB for csv).
- **Status:** [x] done (2026-12-08). A, B and C are answered with live runs (round 1, round 2, `--ask`);
  results and verdicts below. Not tested and left to Sub-task 6: whether an index in `error` recovers by
  itself, and non-ASCII names under `chunk_size: 2000` (not needed: gap and ENT names are ASCII).

### Sub-task 0 result

**Files added** (nothing existing was edited; codec, tools, agents, seeds, docs and `kbclient.py` are
untouched):

| File | Purpose |
|---|---|
| `scripts/probe_cqa_csv.py` | The live probe: `python scripts/probe_cqa_csv.py` (A and the CSV upload of B), `--ask` (retrieval, B and C), `--cleanup`. Credentials only through `wxodemo.config.load_config`; nothing secret printed. The content type is a parameter of the probe's own `put_file`, not of `kbclient`. |
| `scripts/probe_cqa_csv_agent.yaml` | Throwaway agent `probe_cqa_csv_agent`: only KB `probe_cqa_csv`, no tools, copies every returned passage. |
| `tests/test_probe_cqa_csv.py` | 19 offline tests of the pure helpers (name builder, exact comparison, bisection, CSV render, multipart body identical to `kbclient.put_new_file` for `text/plain`). |

Offline: `python -m pytest -q` 830 passed; `ruff check` clean on the new files.

Throwaway objects (nothing real is touched): KBs `probe_cqa_names` and `probe_cqa_csv`, agent
`probe_cqa_csv_agent`. `cqa_store` and `cqa_city_faq` are never read or written.

**How the user runs it**

```powershell
python scripts/probe_cqa_csv.py                                  # A + CSV upload; paste the SUMMARY block
orchestrate agents import -f scripts/probe_cqa_csv_agent.yaml    # throwaway agent (after step 1)
python scripts/probe_cqa_csv.py --ask                            # 6 questions; paste the whole output
python scripts/probe_cqa_csv.py --cleanup                        # removes agent and both probe KBs
```

The probe writes names of 150, 255, 400, 800 and 1500 characters, ASCII and non-ASCII (2-, 3- and 4-byte
characters), each with a mixed-case base64url payload (letters, digits, `-`, `_`), compares the status
listing with what was sent character for character, and bisects between the last exact and the first
failing length. It uploads `QA-901_v1.csv` and `QA-901_v2.csv` (6 near-identical rows each),
`QA-902_v1.csv`, `QA-903_v1.csv` (close library topics) and `QA-904_v1.csv` (unrelated) as `text/csv`.
The six `--ask` questions are fixed in the script (`QUESTIONS`): the canonical wording (Q1), one
paraphrase (Q2), a wording in no row (Q3), the version-check query with and without an existing next
version (Q4, Q5) and a close topic that the 12 QA-901 rows could crowd out (Q6).

**Result A, round 1 (run 2026-12-08T10:46Z, Python 3.14.3): the name listing is NOT enough**

| Variant | Length (chars / bytes) | PUT | Listing vs. sent | Index after the write |
|---|---|---|---|---|
| ASCII | 150 / 150 | accepted | exact | ready after 4.4 s |
| ASCII | 255 / 255 | accepted | exact | ready after 4.4 s |
| ASCII | 400 / 400 | accepted | exact | ready after 4.2 s |
| ASCII | 800 / 800 | accepted | exact | **never ready** (no `ready` seen) |
| ASCII | 1500 / 1500 | accepted | exact | **never ready** |
| Non-ASCII | 150 / 164 | accepted | exact | ready after 4.1 s |
| Non-ASCII | 255 / 269 | accepted | exact | ready after 4.2 s |
| Non-ASCII | 400 / 414 | accepted | exact | ready after 4.6 s |
| Non-ASCII | 800 / 814 | accepted | exact | never ready |
| Non-ASCII | 1500 / 1514 | accepted | exact | never ready |

The probe's own verdict ("no limit found up to 1500") is **wrong as a design input**. Checking the KB
afterwards with `orchestrate knowledge-bases status --name probe_cqa_names`:

- `built_in_index_status` is **`error`**, message: *Error during indexing process: Metadata length
  (1126) is longer than chunk size (400). Consider increasing the chunk size or decreasing the size of
  your metadata.*
- Checked afterwards (2026-12-08, listing via the API): `probe_cqa_names` lists only the placeholder and
  the 150, 150, 255, 255, 400 and 400 character names. The 800 and 1500 character names (ASCII and
  non-ASCII) are **gone from the listing** although the probe saw them as "exact" right after the write.
  So a too-long name is listed for a moment, then dropped, and the index stays in `error`
  (`ready: false`).

**Result A, round 2 (run 2026-12-08T11:04Z): ascending lengths, fresh KB per variant, index checked after every write**

| KB | Chunk size | Name (chars / bytes) | Listing | Index |
|---|---|---|---|---|
| `probe_cqa_n_ascii` | 400 (default) | 300, 350, 400, 450 | exact | ready (3.9 to 4.1 s) |
| `probe_cqa_n_ascii` | 400 | **500** / 500 | exact at first, later gone | **error**: *Metadata length (423) is longer than chunk size (400)* |
| `probe_cqa_n_unicode` | 400 | 300 to 450 / 314 to 464 | exact | ready (4.1 to 4.7 s) |
| `probe_cqa_n_unicode` | 400 | **500** / 514 | exact at first, later gone | **error**: *Metadata length (417) is longer than chunk size (400)* |
| `probe_cqa_n_big` | **2000** | 800, 1500 (ASCII) | exact | ready (4.7 s, 4.5 s) |
| `probe_cqa_n_big` | 2000 | **3000** (ASCII) | write rejected: HTTP 500 also after a retry | not reached |

State of the four probe KBs after the run: `probe_cqa_names`, `probe_cqa_n_ascii` and `probe_cqa_n_unicode`
are still in `error` (`ready: false`) and do not list the name that broke them (their listings stop at
450 and 400 characters); `probe_cqa_n_big` is `ready` and lists the placeholder, 800 and 1500.

Reading of A:
- The limit is the **index chunk size**, not a name length limit of the API. At the default 400 a name
  of 450 characters is healthy and 500 is not; the metadata length reported (423, 417) is slightly
  smaller than the name length and not proportional (1126 for the round 1 failure), so the exact
  threshold depends on the content and is not reproducible from the length alone. Do not build on 450.
- `chunk_size: 2000` in the knowledge base definition works (the same 1500 character name that
  broke the default KB stayed healthy), and the import accepted the field.
- Mixed-case base64url (letters, digits, `-`, `_`) was listed exactly in every healthy case; no case
  change or character loss was seen.
- Non-ASCII behaves like ASCII at 400: 450 characters (464 bytes) healthy, 500 failing. Not needed for
  the design (names will be ASCII).
- Above 1500 at `chunk_size` 2000 the next tested size (3000) is refused by the API (HTTP 500). The real
  limit between 1500 and 3000 was not searched.

**Consequences for the design:** (1) set `chunk_size: 2000` in `cqa_store.yaml`; (2) cap file names at
1000 characters in the codec, as a hard refusal, not a hope; (3) gaps fit in one file, so no shards for
gaps; (4) only the ENT mirror needs shards, at about 800 characters of payload each; (5) a write that
breaks the index is silent (the API says accepted), so the plan checks the index of `cqa_store` in
Sub-task 6 after a maximum-size gap and a maximum-size entry; (6) whether a KB in `error` recovers when
a later, shorter name is written is **not known**. If it does not, the recovery is to remove and
re-import the store, as in the redeploy step, which is why the codec cap is a refusal.

**Result B: CSV accepted and how a chunk looks** (run 2026-12-08)

| Check | Result |
|---|---|
| `PUT .../documents` with `Content-Type: text/csv` accepted, listed as sent | Yes, all five files, exact names, listed after 1.3 to 1.8 s, index ready after 4.0 to 4.4 s |
| KB status record of a `.csv` document | `id` and `metadata` (`file_size`, `original_file_name`, `created_on`, `updated_on`); nothing about rows or columns |
| Passage (`search_results[].body`) | One passage is **three consecutive CSV rows** of the same file, each row complete: `Question: ... \| Answer: ... \| Entry: ... \| Version: ... \| Replaces: ... \| Status: ... \| Effective: ... \| Source: ... \| Owner: ...`. Every column comes back, with the **header name as a label**, so the plain header row itself is not returned as a passage. Extra columns are therefore usable |
| Result title | The file name (`QA-901_v2.csv`), so the version is visible even without the metadata columns |
| Citation fields | `content[0].citations[]` (title, body, range_start/range_end, search_result_idx) and `content[0].search_results[]` (id, title, body, `result_metadata.score`) in the thread message, saved in `.bob/tmp/probe_cqa_csv_ask.json` |
| Labels | The labels are the **English CSV header names** (`Question`, `Answer`, `Entry`, `Version`, `Replaces`, `Status`, `Effective`, `Source`, `Owner`), not the Finnish `Tunnus/Versio/Korvaa/Tila` of today's prompts. The agent prompts must be changed to match (Sub-task 4) |

**Result C: crowding and version check** (run 2026-12-08, `QA-901` v1 and v2 each with 6 rows = 2 passages per version)

| Question | Passages | QA-901 v1 | QA-901 v2 | Other | Verdict |
|---|---|---|---|---|---|
| Q1 canonical | 5 | 2 | 2 | QA-903 (renewal, close topic) | Right entry found, both versions returned (4 of 5 passages from one entry). The canonical row's own passage contains rows 1 to 3 |
| Q2 paraphrase | 2 | 1 | 1 | none | Found; the passage holds the paraphrase row with its own full metadata |
| Q3 wording in no row | 5 | 2 | 2 | QA-903 | Still found QA-901 (semantic match), both versions |
| Q4 version check (Finnish labels) | 5 | 1 | 2 | QA-903, placeholder README | Both versions returned, v2 ranked first; the placeholder text came back as noise |
| Q5 version check (no v3) | 3 | 1 | 2 | none | v2 is the highest present, v1 also returned |
| Q6 close topic QA-902 | 1 | 0 | 0 | QA-902 first (score 0.11, best) | Not crowded out; the QA-901 rows are in the result list but ranked lower |

Reading of C: paraphrase rows work for matching (Q2, Q3) and each row is self-contained, so the
agent can read version and status from any returned row. The cost is slots: with 6 rows per version, a
two-version entry takes 4 of the 5 returned passages (Q1). Both versions always come back, as in today's
design, so the existing "use only the highest Version" rule stays necessary. The reply of the LLM in the
probe garbled a name twice ("Virtvirtanen"): LLM copy noise, not data.

**Verdicts**
- CSV accepted: **yes** (`text/csv`, `.csv`).
- Metadata columns or in-cell metadata: **metadata columns**, one set per row (they come back as labelled text).
- Keep or drop paraphrase rows: **keep, but cap**. Proposal: the canonical question plus at most 3
  paraphrases per version (4 rows, about 2 passages), to limit slot use; revisit after Sub-task 6.
- One file or shards: **one file per gap; ENT mirror in shards of about 800 characters of payload**.
- `MAX_NAME_BYTES`: **1000** (was 140), together with `chunk_size: 2000` in `cqa_store.yaml`.
- Raw question cap: **500 characters**, shortened further if the encoded name would exceed 1000.

**Reminder: remove the throwaway objects** with `python scripts/probe_cqa_csv.py --cleanup` (agent
`probe_cqa_csv_agent`, KBs `probe_cqa_csv`, `probe_cqa_names`, `probe_cqa_n_ascii`,
`probe_cqa_n_unicode`, `probe_cqa_n_big`; the API cannot delete single files). Check with
`orchestrate agents list` and `orchestrate knowledge-bases list` that no `probe_` object is left.
Remove the earlier `PROBE_*` files only through the planned recreate of `cqa_store`.

## Sub-task 1: Codec for raw GAP and ENT records

- **Intent:** Store the full raw question and the entry mirror in file names; remove the lossy slug.
- **Expected outcomes:** `storecodec` encodes and decodes the new GAP and ENT names (single file or
  shards, as Sub-task 0 decides); round trip is exact for Finnish, Swedish, Russian, emoji, quotes,
  digits, `@`; legacy GAP names are no longer decoded; caps (`MAX_EVENTS_*`) count files correctly.
  Grouping works from the decoded raw text.
- **Todo list:**
  1. Replace `encode_gap` / `_GAP_NAME` / `sanitize_tokens` usage for gaps; add payload encode and
     decode helpers (base64url, optional zlib, 500 character cap, 1000 character name cap with a
     hard refusal, truncation flag). `MAX_NAME_BYTES` becomes 1000.
  2. Add `encode_ent` / ENT decode and a merge helper that turns ENT records into entry dicts.
     Add `vector_index.chunk_size: 2000` and `chunk_overlap: 100` to
     `knowledge/citizen-qa-store/cqa_store.yaml` (takes effect at the re-import in Sub-task 6) and
     update its description (GAP now holds the raw question, ENT is new).
  3. Rework `gap_groups`, `match_key`, `new_key`, `open_gap_rows` to carry raw text and `asked_as`.
  4. Update module docstring and `MAX_NAME_BYTES` per probe A; remove the old-topic fallback text.
  5. Apply the same change to both package copies (`tools/citizen_qa` and `tools/citizen_qa_writer`;
     `kbclient.py` is checked byte-identical by `tests/test_citizen_qa_store.py`, keep that true).
  6. Rewrite the codec tests in `tests/test_citizen_qa_store.py` (names, decode, round trip, shards,
     garbage names ignored, caps).
- **Relevant context:** `tools/citizen_qa_writer/storecodec.py` (lines 42-66 constants and regexes,
  173-193 `encode_gap`, 239-265 `decode_name`, 301-385 grouping), `tests/test_citizen_qa_store.py`.
- **Status:** [x] done (2026-12-08)

### Sub-task 1 result

Codec done in `tools/citizen_qa/storecodec.py`; `tools/citizen_qa_writer/storecodec.py` is
byte-identical. `kbclient.py` untouched. Full suite 912 passed; ruff clean on all changed files.

**Constants:** `MAX_NAME_BYTES=1000`, `MAX_QUESTION_CHARS=500`, `MIN_WORD_CHARS=2`,
`MATCH_THRESHOLD=0.5`, `MAX_ASKED_AS=5`, `MAX_EVENTS_PER_KEY=25`, `MAX_EVENTS_TOTAL=300` (now also
counts ENT shards), `ENT_SHARD_CHARS=800`, `ENT_MAX_SHARDS=12` (about 7000 bytes of compressed
JSON; a typical entry needs 1 shard, a worst case of 3x2000 random characters needs 8),
`ENT_MAX_PLAIN_BYTES=100_000` (decompression guard), `ENT_FIELDS=(entry_id, version, replaces,
status, effective_date, question, paraphrases, answer, source)`.

**Name formats:**
- GAP: `GAP_<CAT>_<lang>_<yyyymmddHHMMSS>_<key>_<payload>.txt`. First payload character is the marker:
  `0` plain base64url, `1` zlib then base64url. Payload is the last field and may end in `_`, so
  split with `name.split("_", 5)[5]`, not `split("_")[-1]`. Old slug names (letters and hyphens
  only) do not match the decoder and are ignored.
- ENT: `ENT_<QA-nnn>_v<n>_<part>of<total>_<payload>.txt`, payload base64url of zlib-compressed JSON.

**Removed:** `ASCII_FOLD_DEFAULT`, `sanitize_tokens`, `MAX_TOKENS`, `MAX_SLUG_CHARS`,
`MAX_TOKEN_CHARS`, `MIN_TOKEN_CHARS`. `fold_text(text, ascii_fold=False)` stays, used only for
language codes.

**New functions:** `match_words(text)` (letters only, lower-cased, for matching only);
`fit_question(text, category, language) -> (text, truncated)` (raises `ValueError` for empty text or
unknown category; shortens until the name fits 1000); `encode_gap(category, language, text, key,
when)` (raises `ValueError` for empty text, text over 500 characters, or a name over 1000);
`encode_ent(entry) -> list[str]` (raises `ValueError` for a missing or malformed field or more than
`ENT_MAX_SHARDS` shards); `merge_entries(decoded) -> list[dict]` (complete shard sets only; an
incomplete or damaged set is ignored). Private: `_pack_text`, `_unpack_text`, `_b64`, `_unb64`,
`_inflate`.

**Changed signatures:** `match_key(text, category, language, decoded)`;
`new_key(category, language, text, decoded)`; `decode_name` for GAP returns `question` instead of
`tokens`; `decode_all` returns an extra `"ent"` list (shard records have `type`, `entry_id`,
`version`, `part`, `total`, `payload`); `gap_groups` groups have `question`, `asked_as`, `events`;
`open_gap_rows` rows have `gap_id`, `language`, `category`, `times_asked`, `last_asked`,
`question` (full first raw text) and `asked_as` (up to 5 distinct raw wordings; baseline rows have
no `asked_as`). `_check_length` refuses names over `MAX_NAME_BYTES` for every encoder.

**`storeclient.record_gap(store, category, language, restatement, when=None)`** (minimal adaptation
only; both copies identical): `ascii_fold` removed; the text goes through `fit_question`; empty text
gives `error_code: "NO_WORDS"` (message "The question text is empty."); success result adds
`"truncated": bool` and still returns `file_name`; `UNKNOWN_CATEGORY`, `CAP_REACHED`, `NAME_TAKEN`,
`INVALID` and KbError codes unchanged. It never raises (returns the error dict).

**`cqa_store.yaml`:** description updated (GAP holds the raw question, ENT new, OFF removed);
`vector_index.chunk_size: 2000`, `chunk_overlap: 100` added.

**Tests:** `tests/test_citizen_qa_store.py` codec section rewritten (Finnish, Swedish, Russian, emoji,
quotes, digits and `@`, underscores, newlines, truncation, name cap refusal, ENT shards, incomplete
ENT set ignored, garbage and legacy GAP names ignored, `MAX_EVENTS_*`, grouping from raw text).
`tests/test_citizen_qa_unanswered.py` adapted mechanically (token lists became text strings; the
"digits or emails only" test became `test_log_unanswered_question_empty_text_fails_gracefully`).

**Context for Sub-task 2:**
- `tools/citizen_qa/citizen_qa.py` `cqa_log_unanswered_question` still passes `neutral_restatement`
  as the text to `record_gap`. Rename to `original_question`, drop the "no digits" wording in its
  docstring, and surface `truncated` in the tool result.
- `cqa_list_unanswered_questions` rows now carry `asked_as`; the writer tools and agent texts that
  describe gap rows still talk about restatements.
- `NO_WORDS` now means empty text only.
- ENT files count toward `MAX_EVENTS_TOTAL`; writing them is Sub-task 3.
- Out of scope and now broken: `scripts/probe_cqa_store.py` line 85 still calls the old
  `encode_gap(..., ["fishing","permit","lake"], ...)` token-list signature. Fix it in Sub-task 2 (or
  retire the script).
- The working tree uses CRLF line endings; keep them when editing the package files.

## Sub-task 2: Store client and tools use the raw question

- **Intent:** The citizen assistant logs what the citizen actually wrote; the maintainer sees it.
- **Expected outcomes:** `cqa_log_unanswered_question` takes `original_question` (verbatim, in the
  citizen's language) instead of `neutral_restatement`; `record_gap` stores it and writes all parts;
  `cqa_list_unanswered_questions` returns the full text and `asked_as`; results stay `logged`
  true/false and never raise.
- **Todo list:**
  1. Change `storeclient.record_gap` (no digit or `@` dropping, length cap, shard writes with index
     wait, `NO_WORDS` becomes an empty-text check).
  2. Update the tool signature, docstring and result in `tools/citizen_qa/citizen_qa.py`
     (`cqa_log_unanswered_question`, `cqa_list_unanswered_questions` docstring).
  3. Update tests: `tests/test_citizen_qa_store.py`, `tests/test_citizen_qa_tools.py` for the new
     parameter and result keys.
  4. Update `scripts/` and `evaluation/citizen-qa/ground_truth.json` only where they pass or assert the
     old parameter (shown to the user first).
- **Relevant context:** `tools/citizen_qa/citizen_qa.py` (tool 1 and 2), `storeclient.record_gap`
  (lines 97-144), `merged_gaps`.
- **Status:** [x] done (2026-12-08)

### Sub-task 2 result

Tools and store clients updated to use the raw original question. Offline suite: `python -m pytest -q` 918 passed; `ruff check` clean on the changed non-test files and on `tests/test_citizen_qa_store.py` and `tests/test_citizen_qa_unanswered.py`. `tests/test_citizen_qa_tools.py` has 5 E501 (line too long) errors that were already there before this sub-task (the same 5 with the changes stashed); they were left alone. Both `tools/citizen_qa/storeclient.py` and `tools/citizen_qa_writer/storeclient.py` are byte-identical; `kbclient.py` is untouched.

**Tool changes:**
- `cqa_log_unanswered_question(language: str, original_question: str, category: str | None = "city") -> str`:
  - Parameter renamed `original_question` (replaces `neutral_restatement`), taking the citizen's original question verbatim in their language.
  - Stored text includes digits and `@` (no scrubbing).
  - Docstring explicitly states that raw text is stored (visible to officials for drafting; never shown to the citizen) and capped at 500 characters.
  - Return JSON on success: `{"status": "ok", "logged": true, "gap_id": "L-xxxxxx", "truncated": bool}`.
  - Return JSON on error: `{"status": "error", "logged": false, "error_code": "...", "message": "..."}`.
  - Error codes: `UNKNOWN_CATEGORY`, `NO_WORDS` (empty question text), `CAP_REACHED`, `NAME_TAKEN`, `INDEX_ERROR`, `STORE_UNAVAILABLE`, `INVALID`, `INTERNAL_ERROR`, or `KbError` code (`WRITE_FAILED`, `AUTH_FAILED`, `NETWORK`, `API_ERROR`). Never raises.
- `cqa_list_unanswered_questions(category: str | None = "city") -> str`:
  - Docstring updated to document `question` (full first raw question) and `asked_as` (up to 5 distinct raw wordings for live gaps). Baseline rows `U-001` to `U-005` remain unchanged.

**Store client changes:**
- `storeclient.record_gap(store, category, language, question, when=None) -> dict`:
  - Parameter renamed `question`; passes text through `storecodec.fit_question`.
  - Added `Store.index_status()` (reads `built_in_index_status` via `client.status(kb_id)`) and
    `Store.await_index(seconds=15, step=2, trust_ready_after=6)`. After the write, `record_gap` polls
    until the index is `error` or `ready`. A `ready` seen right after the write is not believed until a
    rebuild was seen or 6 seconds have passed, because the status can still show the old `ready`
    (the probe's `TRUST_READY_AFTER` idea). If the 15 seconds run out while still rebuilding, the gap
    counts as logged (the write was accepted and nothing says it failed). Per user decision this adds
    about 5 seconds to each log call. `INDEX_ERROR` returns `logged: False`.
  - The index-error check was a single immediate status call in the first version of this sub-task;
    that would almost always have seen the old `ready`. Replaced by the polling above. Tests:
    `test_record_gap_detects_index_error_after_write`, `test_record_gap_waits_for_the_rebuild_before_it_reports_success`,
    `test_await_index_does_not_believe_an_early_ready_for_a_while`, `test_await_index_gives_up_after_the_time_limit`.
  - Not verified live: how many seconds after the write the `error` appears (probe: it was present by
    the time the next status was read, after the 4 to 5 s rebuild). Sub-task 6 measures this and may
    adjust `INDEX_CHECK_SECONDS`.

**Retired scripts:**
- `scripts/probe_cqa_store.py` was removed via `git rm`. No live references in READMEs or tests were present. Historical references in old plans (`plans/citizen-qa-shared-store-plan.md`, `plans/citizen-qa-no-topics-plan.md`) were intentionally left unchanged.

**Files with references to be updated in Sub-tasks 4 and 5 (untouched in Sub-task 2):**
- Note: The tool parameter rename from `neutral_restatement` to `original_question` will break the citizen agent prompt until Sub-task 4 updates it.
- `agents/citizen-qa/agent.yaml` (line 148: references `neutral_restatement`)
- `agents/citizen-qa/README.md` (line 59: describes `cqa_log_unanswered_question` with no free text/no digits)
- `docs/demo/citizen-qa-demo.md` (lines 61, 269: tool description and logging text)
- `docs/demo/demo-scripts-bundle.js` (line 157: scene text mentioning logging)
- `docs/demo/scenarios/citizen-qa.js` (lines 183, 232: tool chips)
- `evaluation/citizen-qa/ground_truth.json` (line 307: logging ground truth)
- `evaluation/citizen-qa/test_cases/tc_cqa014_not_city_question.json` (line 10: response expectation)

**Context for Sub-task 3:**
- CSV entry document rendering and parsing (`entry.render`, `entry.parse`, `entry.filename` returning `QA-nnn_vN.csv`).
- Regenerating 20 seed files as `.csv` and updating `knowledge/citizen-qa/cqa_city_faq.yaml`.
- Updating `kbclient.put_new_file` in both copies to set `Content-Type: text/csv` when uploading `.csv` files.
- Adding ENT mirror writing in `write_entry` and decoding in `list_entries` and `cqa_get_kb_entry`.

## Sub-task 3: Entry document as CSV

- **Intent:** Store each entry version as a CSV so each question-answer pair is one retrieval unit.
- **Expected outcomes:** `entry.render` produces the CSV text, `entry.parse` reads it back,
  `entry.filename` returns `QA-nnn_vN.csv`; `put_new_file` sends the right content type;
  `_versions_in_kb` and `_ENTRY_FILE_RE` accept `.csv`; the validate and flow contracts are unchanged
  (tool and flow field names stay); `document_text` in `cqa_validate_entry` shows the CSV text.
  The 20 seed files exist as `.csv`, and `cqa_city_faq.yaml` lists them.
- **Todo list:**
  1. Implement CSV render and parse with the stdlib `csv` module (UTF-8, quoting, newlines inside the
     answer); keep `OWNER`, labels per probe B.
  2. Regenerate the 20 seed files from the same `render` the write tool uses (as done before: a
     throwaway generator), delete the `.txt` seeds, update `knowledge/citizen-qa/cqa_city_faq.yaml`.
  3. Update `kbclient.put_new_file` (content type from the extension) in both copies; the copies must stay
     identical.
  4. Update the `.txt` assumptions in `list_entries`, `_versions_in_kb`, the flow script text in
     `flows/citizen_qa/cqa_publish_entry.py` if it mentions the file type, and the tests
     (`tests/test_citizen_qa_tools.py` lines 85-123, 152, 240, 405; `tests/test_citizen_qa_resolve.py`).
  5. Add an ENT mirror write in `write_entry` after the entry file (see design), and switch
     `list_entries` and `cqa_get_kb_entry` to code seed plus ENT records.
- **Relevant context:** `tools/citizen_qa_writer/entry.py` (`filename`, `render`, `parse`),
  `citizen_qa_writer.py` (`list_entries` lines 69-130, `_versions_in_kb` 133-139, `write_entry` 186-227,
  `cqa_get_kb_entry` 313-349), `data/entries.py` (`get_entry`, `register_entry`), `knowledge/citizen-qa/`.
- **Status:** [x] done (2026-12-08)

### Sub-task 3 result

Offline suite after review: `python -m pytest -q` **979 passed** (973 from the sub-task, plus 6 new tests
for the total cap; three tests that used oversize entries were adapted). `ruff check` on every changed
Python file, compared with the `HEAD` version of the same file: 64 findings at `HEAD`, 62 now, no file got
worse (pre-existing: 8 in each `kbclient.py`, 14 in `citizen_qa_writer.py` (was 16), 27 in
`flows/citizen_qa/cqa_publish_entry.py`, 5 E501 in `tests/test_citizen_qa_tools.py`; `entry.py` and the
new test file `test_citizen_qa_entry_csv.py` are clean). Nothing was run against the live instance.
Package copies `entry.py`, `kbclient.py`, `storeclient.py` and `storecodec.py` are byte-identical in
`tools/citizen_qa` and `tools/citizen_qa_writer` (checked with file hashes).

**Review notes (2026-12-08, after the sub-task report)**
- **Decision: total length cap.** `entry.MAX_TOTAL_CHARS = 2500`: `validate` refuses a draft whose
  question, paraphrases, answer and source together are longer, with
  `{"field": "entry", "code": "TOO_LONG_IN_TOTAL"}` (message names the total and the maximum). This
  closes the open point on the ENT size below. The 2000 character limit per field stays. The codec
  still refuses an oversize entry on its own as a backstop (`ENTRY_TOO_LARGE`).
- **Line endings of the seeds.** `core.autocrlf=true` on this machine; after a `git stash` round trip
  the 20 `.csv` seeds were checked out with CRLF and the byte-for-byte seed test failed. The seeds on
  disk are LF again, and the test now compares after normalizing CRLF to LF. When the seeds are
  imported on a machine with `autocrlf`, the CSV may be uploaded with CRLF; the CSV reader accepts both.
- **My own measurement of the shard counts** (my random alphabets differ from the sub-task's, so the
  numbers differ a little; the conclusion is the same): three fields of 2000 characters need 8 shards
  (ASCII), 10 (Cyrillic) and 21 (CJK, refused); with 3 paraphrases of 2000 they need 16, 19 and 41. At
  a total of 2500: 4, 5 and 9 shards; at 4000: 6, 7 and 14 (CJK refused).

**Seed paraphrase counts (cap check):** the 26 in-code versions (`data/entries.py`, including QA-019 to
QA-022 demo entries) have 3 paraphrases each, except QA-005 with 2. The 20 seed files are within the cap;
nothing was dropped.

**Entry CSV (`tools/citizen_qa_writer/entry.py`, copied to `tools/citizen_qa/entry.py`)**
- `filename(entry_id, version)` returns `QA-nnn_vN.csv`.
- `COLUMNS = ("Question", "Answer", "Entry", "Version", "Replaces", "Status", "Effective", "Source",
  "Owner")`; `MAX_PARAPHRASES = 3`.
- `render(n)`: stdlib `csv`, `lineterminator="\n"`, header row, then one row per phrasing (canonical
  question, then each paraphrase) with the same Answer and metadata. An empty `replaces` is written as
  `-` (as before); `Owner` is `OWNER` ("Koivurannan kaupunki"). Quoting is the csv default (minimal).
- `parse(text)`: `csv.DictReader`; returns the same dict as before (`entry_id, version (int),
  replaces, status, effective_date, owner, question, paraphrases, answer, source`); metadata from the
  first row, paraphrases from the Question column of the other rows; `-` becomes `""`; empty or
  header-only text gives `{"paraphrases": []}`. The old `note` key is gone (no Huomautus column).
  `render` then `parse` returns the normalized dict plus `owner` exactly (tested for Finnish, Swedish,
  Russian, quotes, commas, semicolons, newlines and CRLF in the answer).
- `validate`: new problem `{"field": "paraphrases", "code": "TOO_MANY_PARAPHRASES", "message":
  "'paraphrases' has 4 entries; the maximum is 3."}`; a version with 4 paraphrases is rejected before
  any network call. Paraphrases are still split on `;` and newlines.
- `cqa_validate_entry`: `file_name` is the `.csv` name and `document_text` the CSV text (LF); the
  docstring of the `paraphrases` parameter says "at most 3". Parameter names unchanged.

**`kbclient.put_new_file`** (both copies): `Content-Type` is `text/csv` when the name ends in `.csv`
(case-insensitive), `text/plain` otherwise. `_ENTRY_FILE_RE`, `_versions_in_kb` and the flow text only
accept `.csv` for entries; GAP/RES/ENT/HC/DIS/PRO store files stay `.txt`.

**Seeds:** `knowledge/citizen-qa/entries/` now has 20 `QA-nnn_vN.csv` files (generated once by a
throwaway command calling `entry.validate` and `entry.render`, not committed); the 20 `.txt` seeds were
deleted. `cqa_city_faq.yaml` lists the `.csv` files; its description no longer mentions `Tunnus` or
`.txt`. Test `test_each_seed_file_equals_the_render_of_its_code_entry_byte_for_byte` (new, in
`tests/test_citizen_qa_entry_csv.py`) checks every seed file against `render(get_entry(...))`; another
checks the yaml document list. Files are UTF-8, LF, no BOM.

**ENT mirror (`tools/citizen_qa_writer/citizen_qa_writer.py`)**
- `_mirror_entry(entry, api_key, base_url, iam_url, store_kb, http=None, sleep=None) -> dict`; never
  raises. It calls `storecodec.encode_ent`, opens the store with `storeclient.Store.open(...,
  wait_seconds=RES_WAIT_SECONDS)`, writes every shard with `Store.add(name, "ENT", existing)` (same
  wait and one retry as the RES write) and calls `Store.await_index()` once after the last shard.
- `write_entry` calls it after the entry CSV and its `wait_ready`; result keys come in this order:
  existing keys, `mirror_written`, then `mirror_shards` (success) or `mirror_error_code` and
  `mirror_note` (failure), then the gap fields (`gap_id`, ...) if a gap id was given. `stored` stays
  true in every mirror failure.
- Mirror error codes: `ENTRY_TOO_LARGE` (`encode_ent` raised `ValueError`; the store is not touched),
  `INDEX_ERROR` (`await_index` returned `error`), `UNEXPECTED` (any other exception), or the `KbError`
  code (`KB_NOT_FOUND`, `WRITE_FAILED`, `API_ERROR`, `AUTH_FAILED`, `NETWORK`). Tested: no `cqa_store`,
  shard write refused, store status unreadable, index error, too large, network error, unexpected.
- Tool `cqa_write_kb_entry` now always passes `store_kb`; its docstring describes the new result keys.
- **Flow script (`flows/citizen_qa/cqa_publish_entry.py`, `write_result`)** needed an edit that was not
  in the todo list: it cut the result text at `gap_id` to decide `stored`, so a `"mirror_written":
  false` before it would have been read as a failed write (`"false"` in the head). It now cuts at the
  first of `gap_id` and `mirror_written`, and a failed mirror adds one sentence to the message ("The
  entry text could not be saved for the entry list, ..."); `stored` stays `yes`. Test:
  `test_result_message_keeps_the_entry_stored_when_the_mirror_failed`.
- Time cost: about 5 s extra in the normal case (one shard, one index wait); each further shard adds one
  rebuild; worst case per shard 2 x 15 s plus the final wait.

**Listing (`list_entries(api_key, base_url, iam_url="", http=None, store_kb="cqa_store")`) and
`get_entry_details(entry_id, api_key, base_url, iam_url="", http=None, store_kb="cqa_store")`
(new; `cqa_get_kb_entry` calls it)**
- Versions come from the `.csv` file names in `cqa_city_faq`. Text per version: `data/entries.py`
  first, otherwise the decoded ENT set (`storecodec.merge_entries(store.load())`), otherwise empty.
- Existing result keys are unchanged. Added: `text_available` (bool) on every row and on every
  `all_versions` item, and in `cqa_get_kb_entry` at top level; for a version in neither place the text
  fields are empty (`""`, `[]`), `status` is `""`, `text_available` is `false`. `note` of the list
  starts with the same sentence as before.
- If the store cannot be read (`KbError` from the lookup or the listing): seed only, and `note` gets
  "The entry store could not be read (CODE), so only the built-in entries show their text; ...". Never
  raises. `cqa_get_kb_entry` with an unreadable `cqa_city_faq`: the versions come from the seed and the
  note says so; if the entry is also unknown, the result is the KbError code. An unknown entry id with a
  readable KB is `ENTRY_NOT_FOUND` (same message and hint as before). `cqa_get_kb_entry` now also
  reads the KB (before: seed only), so an entry that is in the seed but not in the KB is `ENTRY_NOT_FOUND`.
- Nothing is registered in memory by reading (`register_entry` is still called by `write_entry` only).
- Tools `cqa_list_kb_entries` and `cqa_get_kb_entry` pass `store_kb` from the connection.

**Worst case for the mirror (numbers measured with `storecodec.encode_ent` logic, 800 characters per
shard, `ENT_MAX_SHARDS = 12`).** Before the total cap a maximum-size valid entry did **not** always fit:
`validate` accepted up to 2000 characters per field for `question`, `answer`, `source` and nothing at all
limited a paraphrase (a 50000 character paraphrase passed `validate`). **Resolved by the total cap of 2500
characters (see Review notes above).** The table below is the situation before the cap and explains it.

| Content (3 fields at 2000 characters, 3 paraphrases of the given length) | Shards |
|---|---|
| Seed entries (about 600 characters in all) | 1 (all 26 in-code versions) |
| Word-like Finnish text, all 6 texts at 2000 | 3 |
| Random ASCII, question, answer, source only | 9 |
| Random ASCII, + 3 paraphrases of 2000 | 18 (refused) |
| Random Cyrillic, question, answer, source only | 12 (the limit) |
| Random Cyrillic, + 3 paraphrases of 100 / 500 / 2000 | 12 / 14 / 22 (refused above 12) |
| Random CJK, + 3 paraphrases of 500 | 29 (refused) |
| Random CJK (3 bytes per character, incompressible), question, answer, source only | 23 (refused) |

Ordinary prose compresses well, so real entries fit (3 shards for six 2000-character texts of Finnish
words). Before the cap, an entry that was refused was stored anyway, with `mirror_written: false`,
`mirror_error_code: ENTRY_TOO_LARGE` and a note, and its text was then not listed (`text_available:
false`); that path still exists as a backstop but `validate` now keeps entries inside it. With the cap of
2500 characters in total, the sub-task measured 4 shards (ASCII), 5 (Cyrillic) and 10 (CJK) and the
review measured 4, 5 and 9, all within `ENT_MAX_SHARDS = 12`. The seed entries are about 600 characters
in all, so the cap does not affect the demo content (a test checks every seed is below half the cap).

**Tests:** new `tests/test_citizen_qa_entry_csv.py` (60 tests, 54 from the sub-task and 6 added in the
review for the total cap: boundary 2500 ok and 2501 refused with the code, rejected before any network
call, a maximum-size valid entry in ASCII, Cyrillic and CJK fits the mirror, every seed far below the
cap): header and column order, one row per
phrasing, round trips (Finnish, Swedish, Russian, quotes, commas, semicolons, newlines, CRLF, leading
`-`/`=`/`+` and spaces), paraphrase cap (3 ok, 4 refused with the code, before any network call, in-code
entries within the cap), seeds equal `render` byte for byte, yaml list, `put_new_file` content type for
`.csv`, `.CSV` and `.txt`, kbclient copies identical, mirror success/shards/ordering with gap fields, mirror
failure for five causes with a stored entry, an entry the codec refuses, a live-published entry (absent
from the seed, only ENT shards in the fake store) listed and fetched with full text in a fresh process,
seed wins over ENT, `text_available: false`, partial shard set ignored, KbError fallback with `note`
(missing store, unreadable store, unreadable KB, auth failure), result keys kept. Existing tests in
`test_citizen_qa_tools.py`, `test_citizen_qa_resolve.py` moved to `.csv` and adapted (a normal write now
also writes the ENT shard to the store; the "store is not touched without a gap id" tests now say the
store holds only ENT files).

**Files that still need a later edit (not touched in this sub-task)**

Sub-task 4, agent instructions:
- `agents/citizen-qa/agent.yaml` lines 59-61 (document fields in Finnish: `Tunnus`, `Versio`, `Korvaa`,
  `Tila`, `Voimassa alkaen`, `Vastuuhenkilö`, `Kysymys`, `Vastaavat kysymykset`, `Vastaus`, `Lähde`),
  62 and 66 (`Kysymys`), 77-78 (version-check queries `... versio 2 Korvaa ... Tila kumottu`), 79-80
  (`Versio`, `Korvaa`), 83 (`Tila`), 92 (`Kysymys`), 95 and 102 and 120 (`Vastaus`), 99 and 122
  (`Lähde`), 107 (`Voimassa alkaen`, `Vastuuhenkilö`, `Lähde`), 117 (`Kysymys`).
- `agents/citizen-qa-maintainer/agent.yaml` line 77 (paraphrases: say at most 3, as separate phrasings;
  each becomes one CSV row) and the part that lists entries (it should know `text_available: false` and
  the `note`); line 36 is fine.
- `agents/citizen-qa/README.md` lines 40-46 (`.txt`, `QA-<nnn>_v<k>.txt`, the Finnish field list,
  `Tila: kumottu`) and line 68-69 (tool rows: `text_available`).
- `agents/citizen-qa-maintainer/README.md` line 16 mentions only the id; check for the paraphrase cap.

Sub-task 5, docs, slides, evaluation:
- `docs/demo/citizen-qa-demo.md` lines 63 (`QA-<nnn>_v<k>.txt`, `Versio`), 87 (`_v2.txt`), 153
  (`Versio`), 453 (`Vastuuhenkilö: Koivurannan kaupunki` line), 454 (`_v1.txt`), 507 (`_v2.txt`,
  `QA-001_v2.txt`).
- `docs/demo/demo-scripts-bundle.js` line 351 (`_v2.txt`, `QA-001_v2.txt`; check how the bundle is
  generated).
- `docs/demo/scenarios/citizen-qa.js` line 162 ("Finnish text documents ... QA-001_v1.txt ...").
- `evaluation/citizen-qa/ground_truth.json` lines 7 (`Versio`, `Tila kumottu`), 55 (`Versio 1`,
  `Voimassa alkaen`), 131 (`Versio`), 177 (`QA-019_v1.txt`), 202 (`Korvaa QA-001 v1`), 277
  (`Korvaa`), 281 (`QA-001_v2.txt`).
- `scenarios/citizen-qa/scenario.yaml`: no `.txt` or `entries/` reference found; check the knowledge
  base file list and the redeploy notes in Sub-task 6.
- Older plans (`citizen-qa-plan.md`, `citizen-qa-no-topics-plan.md`, `citizen-qa-shared-store-plan.md`)
  describe the `.txt` seeds historically and stay unchanged.

**What Sub-task 4 needs**
- The labels the citizen agent now sees in a retrieved row (English header names, checked live in Sub-task
  0, Result B): `Question`, `Answer`, `Entry`, `Version`, `Replaces`, `Status`, `Effective`, `Source`,
  `Owner`, each as `Header: value`, three consecutive rows per passage, the file name as the result
  title. The metadata is repeated in every row, so any returned row shows version and status.
- The Finnish labels the prompt must stop using: `Tunnus`, `Versio`, `Korvaa`, `Tila`, `Voimassa alkaen`,
  `Vastuuhenkilö`, `Kysymys`, `Vastaavat kysymykset`, `Vastaus`, `Lähde`, `Huomautus` (the note line is
  gone). The values stay Finnish (`voimassa`, `kumottu`, the sentence text). `Replaces` is `-` when
  there is nothing to replace (was `Korvaa: -`). `Owner` is always `Koivurannan kaupunki` (no person).
- Version-check queries: the Finnish strings in step 5 (`versio 2 Korvaa ... Tila kumottu`) should
  become English-label strings, for example `"<entry id> Version 2 Replaces <entry id> v1 Status
  kumottu"`. Both versions of an entry always come back (Result C), so the rule "use only the highest
  `Version`" stays; with at most 4 rows per version a two-version entry takes about 4 passages.
- The paraphrase rows are separate rows, so `Question` of a returned row may be a paraphrase. The prompt
  says to compare with the `Kysymys` of the candidate; with the new format the canonical question is the
  `Question` of the first row of the file, and a returned row can show a paraphrase. Decide in Sub-task 4
  whether to quote the matched row's `Question` or to ask for the canonical one (a second search).
- Maintainer: paraphrases are limited to 3, so the drafting step must stop at 3 phrasings; the new
  problem codes are `TOO_MANY_PARAPHRASES` and `TOO_LONG_IN_TOTAL` (question, paraphrases, answer and
  source together at most 2500 characters; the agent should keep drafts short and shorten on that
  code). The listing tools can now return `text_available: false` and a
  `note`; the maintainer must say so instead of presenting empty text as the entry.
- Redeploy (Sub-task 6) must re-import `cqa_city_faq` (the document names changed to `.csv`) and
  `cqa_store` before the mirror and the new listing work; an entry published before the redeploy has no
  ENT mirror and shows `text_available: false` unless it is in `data/entries.py`.

**Open points for the reviewer**
1. ~~Cap proposal for the text length~~ **Decided and applied:** total of 2500 characters
   (`TOO_LONG_IN_TOTAL`). Sub-task 4 must tell the maintainer agent about this code and the 2500 limit.
2. `list_entries` and `cqa_get_kb_entry` now also read `cqa_store` on every call (one more KB lookup
   and one file listing, same token); a failure only adds a `note`.
3. `cqa_get_kb_entry` for an id that is in the seed but not in the KB is now `ENTRY_NOT_FOUND`
   (before: found from the seed). That follows from reading the KB for the version list; say if the
   seed alone should still answer there. Not decided yet; the current behaviour stands.

## Sub-task 4: Agent instructions

- **Intent:** Prompts match the new tools and the new retrieved format.
- **Expected outcomes:** the citizen agent passes the citizen's own words as `original_question`, and
  its field names and version-check queries match the CSV columns; the maintainer shows the full question
  and the `asked_as` wordings and drafts paraphrase rows as one per line.
- **Todo list:**
  1. `agents/citizen-qa/agent.yaml`: step 3 (document fields), step 5 (version-check search strings
     that mention `Versio`, `Korvaa`, `Tila`), "When there is no answer" step 1 (raw text, still never
     mention logging). Keep every other rule.
  2. `agents/citizen-qa-maintainer/agent.yaml`: "Unanswered questions" listing wording and the paraphrase
     instruction in step 4 of "Working with an official".
  3. Show both diffs to the user before committing.
- **Relevant context:** `agents/citizen-qa/agent.yaml`, `agents/citizen-qa-maintainer/agent.yaml`,
  `agents/citizen-qa/README.md`, `agents/citizen-qa-maintainer/README.md`.
- **Status:** [x] done (diffs shown and approved by the user)
- **Result:**
  - `agents/citizen-qa/agent.yaml`: step 3 describes the CSV rows and the 9 English labels; step 4 treats rows
    with the same `Entry` as one candidate; step 5 queries are `"<id> Version 2 Replaces <id> v1 Status kumottu"`
    and `"<id> Version 3 Replaces <id> v2"`; step 6 uses `Status`; the answer templates use `Question`, `Answer`,
    `Source`; block 4 shows `responsible: <Owner>` (Finnish `vastuutaho`, Swedish `ansvarig`); the matched
    question is the `Question` of the best-matching row (decided with the user, no second search); the logging
    call passes the citizen's own words as `original_question` and skips handoff-only messages.
  - `agents/citizen-qa-maintainer/agent.yaml`: CSV wording; at most 3 paraphrases and the 2500-character total
    with `TOO_MANY_PARAPHRASES` and `TOO_LONG_IN_TOTAL` handling; `text_available: false` and `note`; the
    publish message about a failed mirror (the flow adds a sentence to `message` and the raw result, it does not
    return `mirror_written` as a separate output field); full `question` and `asked_as` in the gap listing;
    the raw wording is only a hint when drafting from a gap.
  - `agents/citizen-qa/README.md` (KB design, three tool rows) and `agents/citizen-qa-maintainer/README.md`.
  - Checks: both YAML files parse, no old Finnish field labels, `neutral_restatement` or `.txt` left in the four
    files, `python -m pytest -q` 979 passed.
  - Not verifiable offline: how the model behaves with the new labels. That is Sub-task 6.

## Sub-task 5: Documentation, slides, evaluation (shown to the user first)

- **Intent:** Nothing in the scenario describes the old behaviour.
- **Expected outcomes:** `docs/demo/citizen-qa-demo.md`, `docs/demo/scenarios/citizen-qa.js`,
  `docs/demo/demo-scripts-bundle.js` (check for how it is generated), the READMEs,
  `scenarios/citizen-qa/scenario.yaml` and `evaluation/citizen-qa/ground_truth.json` agree with the
  new names (`.csv`, `original_question`, full question shown) and state the limits above.
- **Todo list:** use the `scenario-demo-docs` skill; list each proposed edit to the user and apply
  after agreement; run the repo's consistency checks and the full test suite.
- **Relevant context:** files listed above; `plans/citizen-qa-shared-store-plan.md` for the earlier
  "documentation is not changed unless necessary" rule.
- **Status:** [x] done (edits listed to the user first and approved; the user asked to leave out the
  "not re-verified" note at the top of the "What was and was not verified" table)
- **Result:**
  - `docs/demo/citizen-qa-demo.md`: `.csv` and `Version`, the 3-paraphrase and 2500-character limits, the raw
    question in the gap listing (scene 9) with a personal-data caveat, `Owner` in scene 15, `.csv` in
    scene 17, a "not seen" list extended, a "what was not easy" bullet for the encoded names and the chunk size
    of 2000, and a redeploy note in section 10. The scene-by-scene "Verified live" table is **unchanged and
    still describes runs on the old `.txt` design**; only the scene 17 and scene 15 lines say so.
  - `docs/demo/scenarios/citizen-qa.js`: slide 3 card (`.csv`, one row per phrasing) and the slide 4 rows
    (`.csv`, entry text from the seed or the `cqa_store` copy, original question in the file name).
  - `docs/demo/demo-scripts-bundle.js` rebuilt with `python docs/demo/build-demo-scripts-bundle.py`.
  - `evaluation/citizen-qa/ground_truth.json` and `test_cases/tc_cqa014_not_city_question.json`: English field
    names, `.csv`, the `source_line` uses `Owner Koivurannan kaupunki`, the not-city case expects
    `original_question`.
  - `agents/citizen-qa-maintainer/README.md`: all 20 seeds are owned by Koivurannan kaupunki.
  - `scenarios/citizen-qa/scenario.yaml`: no change needed (no `.txt`, `entries/` or restatement reference).
  - Checks: `python wxodemo.py validate citizen-qa` is `[ok]`, both JSON files parse, `python -m pytest -q`
    979 passed, no `.txt`, `Versio`, `Korvaa`, `Tila` or `Vastuuhenkilö` left in the slides or evaluation files.
  - Not done: the slides were not opened in a browser (a headless check cannot test clicks).

## Sub-task 6: Redeploy and live verification

- **Intent:** Prove it on the instance, not only offline.
- **Expected outcomes:** recorded results for: a long raw question appears in full for the maintainer;
  a repeat groups; publishing a new entry shows its text in `cqa_list_kb_entries` from a fresh process;
  the citizen agent answers from the CSV entries for the existing scenes (including near-duplicate
  permits, versions, `kumottu`, handoff) with the same answer shapes.
- **Todo list:**
  1. Ask the user to run `orchestrate knowledge-bases remove` for `cqa_store` and `cqa_city_faq`, then
     re-import both and the tool packages and agents.
  2. Run the demo scenes and the evaluation set; record failures and the retrieval behaviour of
     paraphrase rows (open question C).
  3. Write results into this plan.
- **Relevant context:** `scenarios/citizen-qa/scenario.yaml`, `evaluation/citizen-qa/`, the import
  commands in `flows/citizen_qa/cqa_publish_entry.py` docstring.
- **Status:** [x] done for this round (two defects found and fixed offline; after the second redeploy the user confirmed scenes 5 and 9 work; checks 2-4 and the new-version scene confirmed, evaluation run dropped; probe script, its agent yaml and test deleted)

### Results so far (reported by the user, 2026-12-08)

- **C. Deploy:** done. `orchestrate knowledge-bases status` answered within a couple of seconds for both
  knowledge bases (the time to `ready` was not measured separately). `cqa_city_faq` lists 20 entries (the user
  did not say whether they are all `.csv`; the seed holds only `.csv` files). Whether step A (probe cleanup) and
  step B (removing the old knowledge bases) were run, and the state of `cqa_store`, were not reported.
- **D. Live checks** (2026-12-08, browser chat, one run each):
  - **Check 6 (raw question logged): pass.** Citizen asked `Tarvitseeko kaupungin järvellä kalastaminen lupaa?`
    and got the usual no-valid-answer reply in Finnish with a human-agent offer. A second question, `Can I keep a
    boat on the municipal pier over winter, and who do I pay for the mooring?`, was asked too. The maintainer list
    showed two live rows, with the full text as typed: `L-F2E7A3` (fi, 2 times asked) and `L-812AA5` (en, 1 time).
    The 76-character boat question is longer than the old 8-word slug limit and appeared in full.
  - **Check 7 (long question): pass, with one display caveat.** The citizen asked an ice-cream-stand question of
    about 420 characters. The `cqa_store` index status was `ready` afterwards (measurement E1: a name for a
    question of that length did not break the index; the exact encoded name length was not measured). The
    maintainer table showed the row `L-AE77E3` (en, 1 time, 2026-12-08) with the text cut after "lakeside beach"
    and the note "(full text shown above)". The full question is in the `cqa_list_unanswered_questions` tool
    result when the call is opened, so storage and retrieval work; the maintainer agent shortened it in its own
    table although its instructions say to show the question whole. The user accepted this.
  - **Check 8 (grouping): pass on the count.** The user asked the boat question again in other words and
    reported that the number increased. Not reported: whether no new row appeared and whether `asked_as` showed
    both wordings.
  - **Check 9 (handoff only): pass.** The handoff works (reported as "handoff works"). Not reported: the case
    number text, and that no gap row was logged for it.
  - **Checks 1 and 5 (CSV retrieval): reported as "correct answer is shown"** for the citizen retrieval question(s)
    the user ran. Not reported: which question(s), which `Question` row the reply quoted, the source line and
    whether the `Owner` was shown. Treat this as a partial pass, not a verification of the paraphrase rows.
  - **Checks 10 and 11 (publish, list, citizen answer): the citizen answer is valid proof; the listing is NOT
    proof (see the correction below).** The caravan entry (scene 15 prompt) was approved
    and the flow reported "approved and stored". In a new `cqa_maintainer` conversation, "Show me QA-019" returned
    the full question, so the ENT mirror and the listing fix work from a fresh process. About 20 seconds later
    `cqa_citizen` answered the caravan question from `QA-019`, so the new `.csv` document written by the flow is
    retrievable. Not reported: whether the result mentioned a mirror problem (the user would have said so), the
    answer text and source line shown by the maintainer, and the exact delay before the citizen answer worked.
  - **Check 13 (limits): not run; the duplicate rule answered first (the table came from the code seed, see the
    correction below).** The user sent the caravan draft again,
    with four similar questions. The maintainer did not validate it: it found `QA-019` already in the list and
    reported id, version 1, question, answer, status `voimassa`, effective `2025-01-01` and the three stored
    similar questions (`Asuntovaunun pysäköinti kadulla; Matkailuvaunu kadulla; Voiko asuntovaunua säilyttää
    kadulla`) in a table, then asked whether to make a new version. This is a second proof that the entry text,
    including the similar questions, is read back from the new store. To test `TOO_MANY_PARAPHRASES`, the draft
    must be about a question with no entry, or the official must ask for a new version of `QA-019`.
  - **Check 13, paraphrase limit (second attempt): pass on the main path.** The fishing-permit draft with four
    similar questions was sent. The user reported that one was dropped and that the entry was approved and
    stored. So the agent applied the 3-paraphrase limit and the publish worked. Not reported: the exact message
    (`TOO_MANY_PARAPHRASES` or the agent's own words), which phrasing was dropped, the id given (`QA-020`
    expected), whether the fishing gap was closed afterwards, and whether the entry lists with its text. The
    over-2500-characters error was not run live (covered offline).
  - **Gap closing after the second publish: not established, needs a look.** After the fishing entry was stored,
    the maintainer list still showed `U-002` (en, 4 times, `Can I get a fishing permit for the lake in town?`) and
    `L-F2E7A3` (fi, 2 times, `Tarvitseeko kaupungin järvellä kalastaminen lupaa?`). `U-002` is a fixed example
    and stays unless its id is passed as `gap_id`. `L-F2E7A3` is unexplained: either the draft was a direct "add
    this" and the agent passed no `gap_id`, or the closing write failed. The publish message (a sentence "The
    unanswered-question gap ... is closed", or `gap_resolved` false with a `gap_note`) was not reported.
  - **CORRECTION, found 2026-12-09: the listing checks above did not test the ENT mirror.** After the fishing entry
    was published as `QA-020` (the flow message gave the right question, paraphrases, answer and source),
    "Show me QA-020" returned a different entry: `Voiko kirjastosta lainata e-kirjoja?` (effective 2025-01-01).
    Cause: `tools/citizen_qa_writer/data/entries.py` (and the identical copy in `tools/citizen_qa/data/`) holds
    "known demo entries" `QA-019` to `QA-022` besides the 18 real seeds: `QA-019` v1 caravan, `QA-020` v1 and v2
    e-books, `QA-021` v1 and v2 fishing, `QA-022` v1 street light. Only the first 18 entries have a seed `.csv`.
    The listing reads the seed first (`_version_record`: `entries_data.get_entry(...) or mirrored.get(...)`), so
    a live `QA-019` or `QA-020` is shown with the code demo text, not what was published. So:
    - "Show me QA-019" (check 10) showed the code demo entry, which happens to equal what was published. It is no
      proof that the ENT mirror was read. The citizen answer (check 11) is still valid proof that the `.csv` was
      written and retrieved.
    - The "already exists" reply to the second caravan draft (check 13) was the same effect.
    - The next free id after the caravan entry was `QA-020`, which collides with the code demo `QA-020`.
    Whether the ENT mirror itself works is not yet shown.
  - **Fix (2026-12-09, user agreed):** `QA-019` to `QA-022` were removed from both `data/entries.py` copies
    (26 entries to 20, the same 20 as the seed files), the docstring says why nothing else belongs there, and two
    tests were added to `tests/test_citizen_qa_entry_csv.py`: every code seed entry has a seed `.csv` and the other
    way round, and a live entry with a new id is listed with its own text. Both fail against the old seed (checked
    by putting the `HEAD` file back for the run) and pass now. `python -m pytest -q` 981 passed, the package copies
    are identical, `ruff` is clean on the new tests, and `entries.py` has fewer findings than at `HEAD` (22 against
    25, long lines and type annotations that were already there). The tool packages must be imported again before
    the live listing changes. **Checks 10 and 13 must be repeated live after that.** The next free id will be
    `QA-021`, and "Show me QA-020" should show the fishing entry.
  - **After the fix, `cqa_city_faq` was redeployed (user, 2026-12-09), so the earlier test entries are gone.**
    The caravan and first fishing entries no longer exist. The user added the fishing entry again: it became
    `QA-019` and the list gives `QA-020` as the next free id. "Show me QA-020" answered that the entry does not
    exist, which is correct. This state differs from the one the fix note above predicts (`QA-021`). Reported but
    not yet understood: "Show me QA-019" also answered that it did not exist. The cause is unknown: the id the
    agent passed was not seen, the index or file list may have lagged, or the lookup has a defect. `cqa_store` was
    not reset, so the ENT records of the earlier entries `QA-019` and `QA-020` are still in it, and the new
    `QA-019` has its own ENT record with the same entry id and version 1.
  - **Open defect (found by a throwaway check, 2026-12-09): two ENT sets for one entry id and version.** This
    happens when `cqa_city_faq` is reset and an id is used again while `cqa_store` keeps the old record.
    `storecodec.merge_entries` then keeps the set with the fewest shards, and among equal sets the first in sort
    order (payload text), so neither the newest nor the live one is chosen. In 90 trial pairs of one-shard
    entries the old record won 55 times and the new one 35 times. The listing can therefore show the text of an
    entry that no longer exists. It does not affect which versions are listed (those come from the file names in
    `cqa_city_faq`), the citizen answers (those come from the KB documents), or "does not exist" answers. The
    cause of "Show me QA-019 does not exist" is still unexplained.
    Ways to fix it (not chosen yet): (1) when resetting `cqa_city_faq` always reset `cqa_store` too, which the
    runbook step B already says; (2) put a time stamp in the ENT file name or JSON and let the newest win; (3)
    read the ENT only for versions whose document exists, which does not help for a re-used id.
  - **Fix of that defect (chosen by the user: option 2, newest wins; done 2026-12-09, offline only):**
    - The ENT file name now carries a 14-digit UTC stamp:
      `ENT_<id>_v<n>_<stamp>_<part>of<total>_<payload>.txt`. `encode_ent(entry, when=None)` puts one stamp on all
      shards of a write. `decode_name` ignores old names without a stamp and names with an invalid date.
    - `merge_entries` picks, per entry id and version, the newest stamp, then the fewest shards, then name order.
      If the newest set is incomplete, the older complete set is used.
    - **Consequence for the redeploy:** old ENT records without a stamp are ignored, so `cqa_store` and
      `cqa_city_faq` are removed and re-imported together (runbook step B).
    - Tests: store tests for newest-wins in either order, newest over fewer shards, incomplete newest set falls
      back, per-version stamps, same stamp gives one deterministic entry, and `now_utc` default. A listing test in
      `test_citizen_qa_entry_csv.py` covers the stale record after a KB reset. Mutating the merge order makes 4 of
      these fail; restored. Result: 991 passed, ruff clean, `validate citizen-qa` ok, package copies identical.
    - Still open: why "Show me QA-019" said "does not exist". Possible cause is the id typed or passed unpadded
      (`QA-19`); not changed, waiting for what the user typed.


  - **Not yet reported:** the fixed `U-` rows in that list, how the fishing question reached count 2 (asked twice
    by the user, or grouped with another wording), checks 2–4, 12 and 14. Measurement E2 is not needed: the index
    did not go to `error`.

### Sub-task 6 result (2026-12-09)

Reported by the user after the second redeploy (both KBs removed and re-imported, ENT stamp fix in place):

| Check | Result |
|---|---|
| 2 Near-duplicate (scene 2) | Pass, confirmed by the user |
| 3 Newest version (scene 3) | Pass, confirmed by the user |
| 4 Revoked (scene 4) | Pass, confirmed by the user |
| 5 / 6 / 9 / 10 / 11 (scenes 5 and 9, gap-based draft, show `QA-019`, citizen asks again) | Pass; not giving an answer, adding the answer and asking again gives the new answer |
| 12 New version | The user corrected the scene: this is scene 14, not 17. Pass, confirmed |
| 14 Evaluation smoke run | Dropped by the user: there is no scene for it. Not run |

Earlier passes (2026-12-08): checks 1, 5, 6, 7, 8, 9, 11 and 13 (see "Results so far").

Not answered, dropped by the user: the cause of "Show me QA-019" saying "does not exist" before the ENT stamp fix, the
`ENTRY_NOT_FOUND` question for `cqa_get_kb_entry`, and padding `QA-19` to `QA-019`. Nothing was changed for them.

Cleanup: `scripts/probe_cqa_csv.py`, `scripts/probe_cqa_csv_agent.yaml` and `tests/test_probe_cqa_csv.py` deleted. Final
offline state: 970 passed, `validate citizen-qa` ok.

Docs updated: the "What was and was not verified" table in `docs/demo/citizen-qa-demo.md` (scenes 2, 3, 4, 5, 9 and 14 now
cite the 2026-12-09 run), the "not re-verified" note on the scene 9 slide in `docs/demo/scenarios/citizen-qa.js`, and the
rebuilt `docs/demo/demo-scripts-bundle.js`. Scenes 7, 15, 16 and 17 keep their earlier entries, since the user did not
confirm them in this run. Row 18 (Evaluation) stays "Not run".


### Runbook (the user runs the commands; nothing is run against the instance by me)

**A. Clean up the probe objects first** (skip what does not exist)
```
orchestrate agents list
orchestrate knowledge-bases list
orchestrate agents remove --name probe_cqa_csv_agent --kind native
orchestrate knowledge-bases remove --name probe_cqa_csv
orchestrate knowledge-bases remove --name probe_cqa_names
orchestrate knowledge-bases remove --name probe_cqa_n_ascii
orchestrate knowledge-bases remove --name probe_cqa_n_unicode
orchestrate knowledge-bases remove --name probe_cqa_n_big
```

**B. Remove the two live knowledge bases** (no delete API for single documents, so the old `.txt` documents
and the old `GAP_` names can only go this way). Command from the ADK docs:
```
orchestrate knowledge-bases remove --name cqa_city_faq
orchestrate knowledge-bases remove --name cqa_store
```
Expect that the agents still name these knowledge bases. If `remove` refuses, remove the two agents first
(`orchestrate agents remove --name cqa_citizen --kind native`, same for `cqa_maintainer`); the deploy imports
them again.

**C. Deploy** (the dry run shows this exact order: connection, tool packages, `cqa_city_faq`, `cqa_store`, flows,
agents; check with `python wxodemo.py deploy citizen-qa --dry-run`)
```
python wxodemo.py deploy citizen-qa
```
Then wait until both indexes are `ready`:
```
orchestrate knowledge-bases status --name cqa_city_faq
orchestrate knowledge-bases status --name cqa_store
```
Record: how long each took, and whether `cqa_city_faq` lists 20 `.csv` documents.

**D. Live checks** (in the WXO browser chat; record what was seen, scene by scene)

| # | Check | How | Pass when |
|---|---|---|---|
| 1 | CSV retrieval, simple | scene 1 (resident permit, English) | Answers from `QA-001` v1, 4 blocks, no company price, source line shows `Owner` |
| 2 | Near-duplicate | scene 2 (Swedish, ambiguous permit) | Asks which permit, shows two questions, gives no price |
| 3 | Newest version | scene 3 (waste) | Answers from `QA-006` v2 only |
| 4 | Revoked | scene 4 (swimming card) | No valid answer, offers a human, no v1 answer |
| 5 | Paraphrase rows | ask `Mitä asukaspysäköinnin lupa maksaa?` and an English variant | Finds `QA-001` through a paraphrase row; reply quotes the `Question` of the matched row |
| 6 | No answer, raw question logged | scene 5 (fishing permit) then, in `cqa_maintainer`, scene 9 | The live row shows the question exactly as typed, not a shortened form |
| 7 | Long question | as citizen, ask a no-answer question of about 400 characters (a long, made-up question about a topic with no entry) | Logged; the maintainer sees all of it; **note whether the index of `cqa_store` stays `ready`** |
| 8 | Grouping | ask the same no-answer question twice, once reworded | One row, `times_asked` 2, `asked_as` shows both wordings |
| 9 | Handoff-only message | `I want to talk to a person` | A case number is returned and no gap is logged |
| 10 | Publish and list | scene 15 (caravan entry), Approve, then ask the maintainer to list entries and to show `QA-019` | Full question, paraphrases and answer shown, `text_available` true; a new conversation shows the same |
| 11 | Citizen answers the new entry | scene 16, after the index is `ready` | Answers from `QA-019` |
| 12 | New version | scene 17, Reject then Approve | `QA-001_v2.csv` appears, citizen gets v2 |
| 13 | Limits | ask the maintainer to add an entry with 4 similar questions, and one whose answer is over 2500 characters | `TOO_MANY_PARAPHRASES` and `TOO_LONG_IN_TOTAL` are reported, nothing is published |
| 14 | Evaluation | `python wxodemo.py eval citizen-qa` | Only smoke prompts run; record the result, do not claim more |

**E. Two measurements to record** (they decide whether the code needs changing)
1. The longest GAP name that was accepted (a 500-character question gives a name of up to 1000 bytes). After check 7,
   run `orchestrate knowledge-bases status --name cqa_store` and note `ready` or `error`.
2. If the index went to `error`: write one short question afterwards and note whether it returns to `ready`
   (open question: does an index in `error` recover?). If it does not, the recovery is B for `cqa_store`.

**F. Record results** in this plan (a "Sub-task 6 result" block: date, per-check pass or fail with the observed text
in one line, the two measurements, and what was not run). Then update the demo script table scene by scene, as the
`scenario-demo-docs` skill requires, and not before.
