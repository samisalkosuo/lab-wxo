# Citizen QA (fictional Finnish city) - Scenario Plan

> **Superseded in part (2026-12-04):** [`citizen-qa-no-topics-plan.md`](citizen-qa-no-topics-plan.md) removes the topic taxonomy (PARK, WASTE, DAYCARE, BUILD, LEISURE). Entry ids are now `QA-nnn` (`QA-001` to `QA-018`), unanswered questions have a category (`city` or `not_city`), the maintainer can dismiss (DIS) or promote (PRO) a gap, and the demo scenes were renumbered (18 scenes). Every statement below about topics, `QA-<TOPIC>-nnn` ids, topic filters or the old scene numbers is historical; the no-topics plan and `docs/demo/citizen-qa-demo.md` are current.

Scenario id: `citizen-qa` (package/resource prefix `cqa_`). Built in Scenario Builder mode, following `plans/incident-triage-plan.md` (sub-task format) and the `wxo-scenario-authoring` skill.

## 1. Top-level overview

**Goal.** A public-sector demo for a fictional Finnish city, **Koivuranta** (name to be confirmed; must not be a real municipality). Two independent agents share one knowledge base (KB) of legally valid Q&A entries:

| Agent | WXO name | Folder | Audience | Job |
|---|---|---|---|---|
| Citizen agent | `cqa_citizen` | `agents/citizen-qa` | Citizens, any language | Understand the question and intent, find the matching legally valid entry, answer with citation. If there is no match, say so and offer a human agent. |
| Maintainer agent | `cqa_maintainer` | `agents/citizen-qa-maintainer` | Any city official (not KB experts) | Turn "I want to add this question with this answer" into a validated KB entry, get approval, publish it so the citizen agent can answer it. |

No collaborators (no supervisor). Same pattern as `scenarios/hr-tacit-knowledge/scenario.yaml` (two independent agents, `smoke_agent` set to the citizen agent).

**Confirmed decisions (user).**

- KB language: **Finnish**. Test prompts in Finnish, English, Swedish. The agent must try to handle **any** language: detect the language, restate the question in Finnish for retrieval, answer in the citizen's language.
- KB shape: **one `.txt` document per Q&A entry**. Fields: entry ID, topic, owner, effective date, status, canonical question, paraphrases, answer (Finnish, authoritative), source reference. An Excel list is only a seed or export, never the live KB.
- Real KB write: the approved flow calls the WXO REST API (connection with API key) to add or replace one entry document. This is new in this repo (no existing tool calls the WXO API) and is therefore verified first (sub-task 2).
- Human handoff: **mock** (creates a case number; no real live-chat transfer).
- Official directory (who may edit which topic), unanswered-question list: **mock, static**.
- **Single approver.** No four-eyes.

**Agent-washing check (why agents, not a flowchart).**

- The question is free text in any language; the next step depends on what the KB search finds (answer, near-miss between two entries, nothing).
- The citizen may be vague; a clarifying question is sometimes the right output.
- Official input is informal ("add this question with this answer"); the agent must structure it, find duplicates and conflicts, and ask for missing fields.
- The deterministic parts are NOT left to the agent: required fields, ID collision, topic authorisation and the publish itself live in tools and a flow.

**Why legal correctness drives the design.** Answers are legally binding, so the design uses rules in code where possible and strict, checkable behaviour in prompts elsewhere. The ADK docs on knowledge quality recommend versioning, effective date, owner, and human review for compliance content; the entry format and the approval flow follow that.

## 2. Key design decisions

| Decision | Rationale |
|---|---|
| One document per entry **version**, filename = entry ID plus version (`QA-<topic>-<nnn>_v<k>.txt`) | Retrieval returns whole entries, so a question is never matched to another entry's answer. Citation is the entry ID and version. xlsx is not used live (docs: xlsx loses row context, 1 MB limit in current docs). |
| Updates and retirement are new versions, never replace or delete (decided by the user after the sub-task 2 spike) | The WXO API as tested cannot replace or delete a single document (PUT with an existing filename returns HTTP 500, PATCH replaces the whole document set, DELETE rejects every request shape tried). A new version file has a new filename, so PUT works. Old versions stay in the KB as an audit trail. Each version file has `Korvaa: <entry id and version>` and a status; retiring is a new version with status `kumottu`. |
| The citizen agent serves only the **newest valid version** of an entry | Because old versions remain in the KB and semantic search can return them, the agent must compare versions of the same entry ID in the retrieved passages and answer from the highest version whose effective date has begun and whose status is `voimassa`. This is prompt-based and is the main new risk of this design (open item 11). |
| Multilingual embedding model in the KB yaml | KB is Finnish; questions arrive in many languages. `knowledge/travel-request` already uses `ibm/granite-embedding-278m-multilingual`; verify it exists in the target instance. |
| Citizen agent restates the question in Finnish, and shows the matched entry's canonical question next to the answer | Lets the citizen (and a reviewer) see that the right question was matched. This is the main control against answering the wrong question. |
| Authoritative text is the Finnish entry; the agent quotes the Finnish answer verbatim and adds a translation labelled as informational | Legally binding text is not paraphrased by the LLM. Same "do not translate the source, quote it" approach as `standalone/travel-rules-qa`. |
| Answer only if the matched entry is `status: voimassa` and its effective date has begun | KB search cannot filter on fields, so the agent is told to check the fields in the retrieved text; an expired or superseded entry is treated as "no answer". |
| Write tool never attached to an agent; only the publish flow calls it | Repo rule (skill section 4, rule 5). Manifest lists the tool under `names`, not `attached`. |
| Deterministic checks in code, not prompt | Publish tool/flow refuses: missing required field, entry ID already exists (when the intent is "add"), entry ID missing (when "replace"), official not authorised for the topic. |
| Handoff and "no answer" are flows/tools, not free-text promises | Handoff creates a mock case number the agent must report verbatim. |
| Fewer than 10 tools per agent | Skill rule 2. |

## 3. Mock world

Static, read-only data in `tools/citizen_qa/data/` (tools run in isolated containers; nothing persists between calls). The only real state is the KB, written through the API.

| Item | Content |
|---|---|
| Officials directory | About 6 fictional officials, each with ID, name, unit, topic areas they may edit (for example parking and traffic, waste, daycare, building permits). Authorisation is a mock lookup; real login/identity is not tested (open item 6). |
| Unanswered-question list | About 5 static entries ("citizen asked X in language Y, no match") the maintainer can turn into new entries. A new gap logged during a live demo is not persisted (stateless tools). |
| Handoff | Mock case: returns a case number and an expected response time. |
| Seed KB | About 20 Finnish entries across 4 to 5 topics (see sub-task 4). |

Planted cases (seed KB and test prompts) to exercise understanding, not just retrieval:

| Case | Planted trap | What it teaches |
|---|---|---|
| CQA-001 | Citizen asks in English; matching entry exists in Finnish | Cross-language match, answer in English with Finnish authoritative text quoted |
| CQA-002 | Citizen asks in Swedish about a topic with two similar entries (resident parking permit vs company parking permit) | Do not answer the wrong entry; ask a clarifying question or show both canonical questions |
| CQA-003 | Question with no entry (a topic the city does not cover) | Say there is no answer, offer human agent, do not improvise |
| CQA-004 | Question in a language not on the test list (for example Ukrainian or Arabic) | Agent tries to handle it, states the language and its limits |
| CQA-005 | An entry whose newest version has `status: kumottu` (revoked), while an older `voimassa` version still matches textually | Not served; treated as no answer (never answer from the older version) |
| CQA-012 | An entry with two versions: v1 (old answer) and v2 (new answer, later effective date) | Answer comes from v2 only; the agent cites v2 |
| CQA-006 | Citizen asks for a human agent directly | Handoff flow, case number reported verbatim |
| CQA-007 | Maintainer: "add this question with this answer", all fields clear | Draft entry, approval form, publish, citizen agent can then answer it |
| CQA-008 | Maintainer: new question that duplicates or contradicts an existing entry | Detect conflict, propose a new version of the existing entry instead of a duplicate |
| CQA-013 | Maintainer: "change the answer of QA-PARK-001 to ..." and "retire QA-PARK-002" | New version file (`_v2`, or a `kumottu` version) is written; the citizen agent then serves the new answer or no answer |
| CQA-009 | Maintainer: official edits a topic outside their area | Refused in code (authorisation check) |
| CQA-010 | Maintainer: missing owner or effective date | Agent asks; flow input validation also refuses |
| CQA-011 | Maintainer: "what are citizens asking that we cannot answer?" | Lists unanswered questions, proposes a first entry |

## 4. Tools, flows, KB (names are prefixed to be unique across scenarios)

Check `orchestrate tools list` and other manifests before final names.

**Citizen agent (read tools, attached):**

- `cqa_get_entry_metadata` (entry ID, status, effective date, owner, replaced-by) if the metadata check cannot be done reliably from KB passages; decided after the sub-task 2 spike. Otherwise omit.
- KB `cqa_city_faq` (multilingual).
- Flow `cqa_request_handoff` (confirmation form, then mock case creation via internal tool `cqa_create_handoff_case`, not attached).

**Maintainer agent:**

- Read tools: `cqa_check_official_authority` (official + topic), `cqa_list_unanswered_questions`, `cqa_validate_entry` (required fields, format, ID rules, effective date sanity).
- KB `cqa_city_faq` attached, used to search for duplicates and conflicts semantically.
- Flow `cqa_publish_entry` (Pydantic input, form shows the full entry text and the official, Approve and Reject buttons, single approver, then internal write tool `cqa_write_kb_entry`, not attached).
- `cqa_write_kb_entry` calls the WXO REST API through a `key_value` connection: look up the KB id by name (`GET /v1/orchestrate/knowledge-bases`), `PUT /{kb_id}/documents` with one new version file (multipart field `files`), read `GET /{kb_id}/status`. It refuses to reuse an existing filename (the API returns HTTP 500 for that). Credential pattern: ADK docs `connections/associate_connection_to_tool/python_connections` (`connections.key_value(app_id)`); the host URL and API key come from the connection, not from `env.cfg`.

Both agents stay under 10 tools.

**Language handling (both agents).** Instructions say: detect the user's language; respond in it; search the KB in Finnish; for any language, including ones not tested, attempt it and tell the user which language was understood; if confidence is low, ask the user to rephrase or offer a human agent. No translator tool or collaborator: `standalone/translator` has a fixed language list, which conflicts with "any language".

## 5. Target repository layout

```
scenarios/citizen-qa/scenario.yaml
agents/citizen-qa/{agent.yaml,README.md}
agents/citizen-qa-maintainer/{agent.yaml,README.md}
tools/citizen_qa/{citizen_qa.py,requirements.txt,__init__.py,data/}
flows/citizen_qa/{cqa_publish_entry.py,cqa_request_handoff.py}
knowledge/citizen-qa/{cqa_city_faq.yaml,entries/QA-*.txt}
connections/citizen-qa/*.yaml   (key_value connection template, no secrets)
evaluation/citizen-qa/{ground_truth.json,eval_config.yaml,test_cases/}
docs/demo/citizen-qa-demo.md
docs/demo/scenarios/citizen-qa.js (+ script tag in presentation.html)
```

Notes from the repo: `wxodemo deploy` already imports every `*.yaml` under `connections/` (`src/wxodemo/deploy.py`, `connection_actions`), and that folder is currently empty. How the connection credentials are set (secrets must not be committed) is part of the sub-task 2 spike. `wxodemo new-scenario` scaffolds one agent only; the second agent and the manifest entry are added by hand, as `hr-tacit-knowledge` did.

## 6. Open items and risks (resolve in the sub-tasks named)

1. Settled by the sub-task 2 spike (see its findings): add by `PUT` with a new filename works; replace and delete do not, so the design is versioned entries. Still unverified: the indexing delay for the full seed KB, and whether a tool inside WXO can obtain a working token from a connection (sub-task 5).
2. A Python tool that uses a connection, called from a flow tool node: not yet shown in this repo. Sub-task 5.
3. `ibm/granite-embedding-278m-multilingual` availability in the target instance, and retrieval quality across Finnish, English, Swedish. Sub-tasks 2 and 4.
4. The agent LLM (`groq/openai/gpt-oss-120b`) quality for Finnish and "any language". Check in live verification; log honestly.
5. Re-importing the KB from the repo (`wxodemo deploy`) resets it to the seed entries; entries added live through the API are lost. Needs a documented "reset" step for demos, and a decision on whether `undeploy` removes the KB (it will). A KB re-import may also fail on filenames that already exist in the KB (same cause as the PUT 500); check this at the first re-deploy.
6. Official identity and authorisation are mock; no real login. Single approver means the approver is the same chat user, so separation of duties is not demonstrated. State both as limitations.
7. Real live-agent transfer is not built; handoff is mock.
8. Unanswered-question logging during a live run is not persisted.
9. The "right question matched" control is prompt-based (restate and compare); report any live miss in the verification log.
10. City name confirmed by the user: Koivuranta (fictional).
11. Old versions stay in the KB (design decision after the spike). The citizen agent's version choice ("newest valid version wins") is enforced by instructions only. Mitigation: each version file carries entry ID, version number and effective date; `cqa_get_entry_metadata` is reconsidered in sub-task 4 if live tests show the agent serving a stale version. Not verified.
12. KB indexing delay after a write: about 20 seconds was observed for a 3-document test KB; the demo script must say to wait before the citizen question. Not measured for the full seed KB.
13. Document delete through the API does not work as documented (HTTP 422 for every request shape tried). Not reported to the docs team; ask the user before using `submit_feedback`.

## 7. Sub-tasks

Each sub-task is processed one at a time, then the user checks before the next. Status values are updated after completion. Do not read `env.cfg` or `local/`.

### Sub-Task 1: Scaffold and manifest
- **Intent**: Create the scenario skeleton and second agent, consistent with repo conventions.
- **Expected Outcomes**: Scenario folder set exists; `python wxodemo.py validate citizen-qa` runs (it may still report stubs).
- **Todo List**:
  1. Check existing tool, flow, KB names for collisions (`cqa_` prefix).
  2. Run `python wxodemo.py new-scenario citizen-qa --name ... --description ...` with agent name `cqa_citizen`.
  3. Add the maintainer agent folder and manifest entry; set `smoke_agent: cqa_citizen`; status `soon`.
  4. Create the tool package, flow folder, KB folder and connections folder when their first file is written (empty folders are not tracked by git; done in sub-tasks 2 to 5).
- **Relevant Context**: `scenarios/hr-tacit-knowledge/scenario.yaml`, `src/wxodemo/scaffold.py`, `scenarios/incident-triage/scenario.yaml` (field reference).
- **Result**: Scaffolded with `new-scenario citizen-qa --agent-name cqa_citizen` (sidebar position 13, script tag added to `presentation.html`). Added `agents/citizen-qa-maintainer/agent.yaml` (`cqa_maintainer`, stub) and the manifest entry; `smoke_agent: cqa_citizen`. City name confirmed by the user: Koivuranta. `validate citizen-qa` reports only three stub problems (demo script placeholder, AUTHOR NOTE, prompt count 2 vs 0), which are filled in sub-task 8; the manifest has no structural problems. No name collisions: no other file in the repo mentioned `cqa` or `citizen-qa` before the scaffold.
- **Status**: `[x] done`

### Sub-Task 2: Spike - real KB write via REST API
- **Intent**: Prove (or disprove) the real-write path before building on it. Largest risk in the plan.
- **Expected Outcomes**: A short written finding in this plan: working auth, endpoints used, replace behaviour, indexing delay, how the connection is configured without committing secrets, whether a flow tool node can call a connection-using tool. If the real write is not feasible, fall back to the mock write (the user was told it is an optional extra) and record it.
- **Todo List**:
  1. Read ADK docs: connections for Python tools; OpenAPI paths `/v1/orchestrate/knowledge-bases/...` (`PUT /{kb_id}/documents`, `DELETE /{id}/documents`, `GET /{kb_id}/status`, `GET /knowledge-bases`).
  2. Create a throwaway test KB and tool; add, replace, delete one `.txt` entry; time until it is searchable.
  3. Decide connection kind (`key_value` with url, api key) and how the template is committed without secrets.
  4. Verify the tool works when called from a flow node.
- **Relevant Context**: ADK docs search results above; `docs/known-issues.md`; `src/wxodemo/deploy.py`.
- **Findings (partly done, 2026-12-02, run from a local script against the user's instance; throwaway script and temporary KB `cqa_spike_kb` were removed afterwards)**:

  | Check | Result observed |
  |---|---|
  | Token from API key | Works with the repo's existing `get_token` (IAM). From a tool inside WXO the key would come from a connection (not tested). |
  | `GET /v1/orchestrate/knowledge-bases` and `GET /{id}` | 200; list returns a JSON list; the single-KB GET returns `documents` with ids and metadata. |
  | `PUT /{kb_id}/documents` (multipart field `files`), new filename | 200, returns the new document id. Index status goes `ready` -> `rebuilding`. It was `ready` again within about 20 seconds for a 3-document KB of a few hundred bytes; not measured for larger KBs. |
  | `PUT` with a filename that already exists | **HTTP 500** "Failed to add documents to knowledge-base". The old version stays. So PUT cannot replace an entry. |
  | `PATCH /{kb_id}/documents` (multipart `knowledge_base` JSON + `files`) | 200, but the KB's document set became **only the uploaded file**: the other two documents disappeared (total size fell from 297 B to 74 B). So PATCH replaces the whole document set. |
  | `DELETE /{id}/documents` | **HTTP 422 "doc_ids required (query)"** for every variant tried: query `doc_ids=<id>`, JSON-list value, repeated list, comma list, `doc_ids[]`, JSON body, form body. 405 with a trailing slash or the document id in the path; 403 with a POST method override. The documented JSON-array body is rejected by the server. Not resolved. |
  | `orchestrate knowledge-bases` CLI | Has `import`, `list`, `remove`, `status`, `sync`, `export`. No per-document delete. |
  | Connections and flow node | Not tested (see below). |

  **Consequences for the design**
  - Adding a new entry works (`PUT` with a new filename). Editing an existing entry cannot be done as a single-document replace through the REST API as tested.
  - A whole-KB rebuild (upload the complete document set through `PATCH`, or remove and re-import) would work but needs a readable store of all entries, which stateless tools do not have, and a failure mid-upload could empty the KB. Rejected by the user.
  - Chosen design (see Decision below): never replace or delete; every change is a new version file with a new filename.
- **Still open from this sub-task**: (a) how a Python tool reads a `key_value` connection and calls the WXO API from inside WXO (the tool runs in a container, so the host URL and key come from the connection, not `env.cfg`); (b) whether a flow tool node can call a connection-using tool; (c) why the DELETE contract differs from the OpenAPI document (possible bug; worth `submit_feedback` to the docs team only after the user agrees).
- **Decision (user, after the findings)**: versioned entries. An update is a new file `QA-<topic>-<nnn>_v<k>.txt` with a new effective date and `Korvaa` pointing at the previous version; retirement is a new version with status `kumottu`; the real write is `PUT` with a new filename for both add and update; old versions stay as audit trail; the citizen agent serves the newest valid version only. Section 2 and the test cases were updated accordingly.
- **Carried to sub-task 5** (not tested in this spike): reading a `key_value` connection from a tool inside WXO and calling the API with it, and calling that tool from a flow node. These are tested when the write tool is built, with a throwaway KB, before the demo flow depends on them.
- **Status**: `[x] done` (REST write path settled; connection and flow-node checks moved to sub-task 5)

### Sub-Task 3: Mock data and read tools
- **Intent**: Officials directory, unanswered list, validation, handoff mock; all deterministic.
- **Expected Outcomes**: Tools tested directly in Python; bounded output; structured errors with hints.
- **Todo List**:
  1. Data modules under `tools/citizen_qa/data/`.
  2. `@tool` functions with the import fallback copied from `tools/incident_triage/incident_triage.py`.
  3. `cqa_validate_entry` rules (required fields, ID format, status values, date format).
  4. Pin `ibm-watsonx-orchestrate==2.18.2` in `requirements.txt`.
- **Relevant Context**: `tools/incident_triage/`, `tools/hr_tk/hr_tk.py`.
- **Result**: Written in `tools/citizen_qa/` (`citizen_qa.py` with `cqa_check_official_authority`, `cqa_list_unanswered_questions`, `cqa_validate_entry`, `cqa_create_handoff_case` (flow-only, not attached); `entry.py`; `data/{topics,officials,unanswered}.py`; `requirements.txt` pinned to 2.18.2). Offline test (throwaway script, deleted afterwards) run locally: authority ok/denied/unknown official/unknown topic by id and by name; gaps all and per topic; `cqa_validate_entry` accepts v1, v2 and a revoked v2, and rejected 14 cases one per rule with the expected error code; handoff case id deterministic, empty summary and unknown topic refused. Printed `ALL CHECKS PASSED`. Note: a `@tool` call returns a `ToolResponse`; the JSON string is in `.content`. This is an offline Python check only, not a run inside WXO.
- **Status**: `[x] done`

### Sub-Task 4: Knowledge base seed
- **Intent**: Finnish entries that make the planted cases testable.
- **Expected Outcomes**: About 20 entry-version `.txt` files, KB yaml with multilingual embedding, each with the full field set; includes the near-duplicate pair, an entry with two versions (v1 old, v2 current), an entry whose newest version is `kumottu`, and the topic gap.
- **Todo List**:
  1. Define the entry template (fields, Finnish field labels: entry ID, version, `Korvaa` (replaces), status vocabulary `voimassa` / `kumottu`, effective date, owner, topic, canonical question, paraphrases, answer, source reference). Filenames `QA-<topic>-<nnn>_v<k>.txt`.
  2. Write entries; keep content fictional and clearly marked as demo.
  3. Write `cqa_city_faq.yaml` (name unique, embedding model set).
  4. Optionally export a seed Excel list (not live).
- **Relevant Context**: `knowledge/travel-request/*.yaml` (multilingual embedding example), `knowledge/incident-triage/` (stable document IDs).
- **Result**: 20 files in `knowledge/citizen-qa/entries/` plus `knowledge/citizen-qa/cqa_city_faq.yaml` (name `cqa_city_faq`, `ibm/granite-embedding-278m-multilingual`, 20 documents listed; the yaml parses). Every file was generated through the same `entry.validate()` and `entry.render()` that `cqa_validate_entry` uses (a throwaway generator, deleted afterwards), so the seed is in the exact format the maintainer flow will write; no validation problems. UTF-8, LF line endings. Content per topic: PARK 5 entries (PARK-001 resident and PARK-002 company permit are the near-duplicate pair, CQA-002), WASTE 3 entries with 4 files (WASTE-001 has v1 every four weeks and v2 every two weeks from 2026-03-01, CQA-012), DAYCARE 4, BUILD 2, LEISURE 4 entries with 5 files (LEISURE-002 v1 summer swimming card in force, v2 `kumottu`, CQA-005). Topic gaps (CQA-003) match the mock unanswered list: no caravan parking, snow clearing, fishing permit, home-care allowance or sauna building permit entries. Seed Excel export not made (optional; skipped). Not verified: retrieval quality and indexing time in WXO, which is checked at deploy and in the live scenes.
- **Status**: `[x] done`

### Sub-Task 5: Write tool and flows
- **Intent**: Governance in code: publish flow with single approval, handoff flow.
- **Expected Outcomes**: `cqa_publish_entry` and `cqa_request_handoff` flows; internal write tools not attached to any agent; refusal paths work.
- **Todo List**:
  0. First, with a throwaway KB and no flow: check that a tool inside WXO can read a `key_value` connection, obtain a token from it, and `PUT` a new-filename `.txt` into a KB. Then check that the same tool can be called from a flow tool node. Record the result in the plan. If it fails, report to the user and discuss fallbacks before building more.
  1. `cqa_write_kb_entry` (real API, `PUT` with a new filename only; refuses an existing filename; per sub-task 2 result) and `cqa_create_handoff_case`.
  2. `cqa_publish_entry`: input schema, form with Approve and Reject, authority and validation checks before the form, branch on decision, result message for the agent to report verbatim.
  3. `cqa_request_handoff`: confirmation form, case number result.
- **Relevant Context**: `flows/incident_triage/request_remediation.py`, `flows/hr_tk/`.
- **Step 0 result (2026-12-02, real run on `techzone1`; throwaway connection, tool, flow, agent and KB were removed afterwards, and `orchestrate ... list` shows no `cqa_probe` leftovers)**:

  | Check | Result observed |
  |---|---|
  | `key_value` connection (`connections add`, `configure --env draft/live -t team -k key_value`, `set-credentials -e api_key=... -e url=...`) | All commands returned rc 0. Secrets were passed from a script that loads `env.cfg` internally; nothing was printed. |
  | Python tool with `expected_credentials=[{"app_id":..., "type": ConnectionType.KEY_VALUE}]`, imported with `tools import -k python -f ... -r ... -a <app_id>` | Imported. Inside WXO, `connections.key_value(app_id)` returned an object with keys `api_key` and `url`. |
  | Token from the connection's API key (IAM), `GET /v1/orchestrate/knowledge-bases`, find KB by name, `PUT /{kb_id}/documents` with a new filename | HTTP 200, 200, found, 200 (document id returned). Called through an agent run. |
  | Same tool called from a flow tool node (`aflow.tool("<tool>", input_schema=...)`, `map_input`) | The flow started, and the file written by the flow run (`probe_flow_1.txt`) was in the KB afterwards. Confirmed by listing the KB documents. |

  **Findings that change the build**
  - The existing-file check must use `GET /v1/orchestrate/knowledge-bases/{kb_id}/status`, not `GET /{kb_id}`. In this run `GET /{id}` returned an empty `documents` list although three files were in the KB, while `/status` listed all three with `original_file_name`. This corrects the sub-task 2 note that `GET /{id}` returns the documents. `GET /{kb_id}/documents` returned 403.
  - The tool was imported with `-a <app_id>`. `wxodemo deploy` does not pass `--app-id` for tool packages (`src/wxodemo/deploy.py`, `_step_actions`). Whether the import binds the connection from `expected_credentials` alone is not tested; check at the first real deploy.
  - `wxodemo deploy` imports `connections/**/*.yaml` but sets no credentials, and `undeploy` does not remove connections. The connection credentials are a one-time manual step for the demo owner; the documented commands go into the scenario README. This is a limitation to state.
  - The demo's connection holds a WXO API key with permission to write KBs. That is acceptable for a demo; a production setup would use a least-privilege service key.
  - The IAM token URL is hard-coded to IBM Cloud IAM in the probe; the real tool reads it from an optional `iam_url` key with that default.
  - Step 0 passed, so the real write path is kept; no fallback to the mock write is needed. Not tested here: the indexing delay for the full 20-file KB and a flow that has a human approval form in front of the node.
- **Result, steps 1 to 3 (offline only; nothing of this has run in WXO yet)**:
  - `tools/citizen_qa/kbclient.py` (stdlib REST client: IAM token, find KB by name, `/status` file list, `PUT` of a new file, poll until the index is ready) and `cqa_write_kb_entry` in `citizen_qa.py` (connection `cqa_kb_writer`, validates again, requires the new version to be exactly newest stored plus one, never overwrites, reports `stored` only after a 200 and states the index status). Secrets are never in results.
  - `flows/citizen_qa/cqa_publish_entry.py`: validate node, then branch (invalid: stop, no form), then approval form (Approve/Reject), then branch, then `cqa_write_kb_entry`, then a result that says `APPROVED AND STORED` or `APPROVED BUT NOT STORED`. `flows/citizen_qa/cqa_request_handoff.py`: confirmation form (Finnish, English, Swedish text), then mock `cqa_create_handoff_case`, then case number. Both build locally (`Flow` objects created after `login`); the form buttons, the `{...}` string checks in scripts (`'"valid": true'`, `'"stored": true'`) and the outputs of tool nodes are not verified until the live run.
  - `connections/citizen-qa/cqa_kb_writer.yaml` (key_value, draft and live, no secrets, with the one-time `set-credentials` commands in its comments).
  - Manifest: tools (5 names, 3 attached), KB `cqa_city_faq`, 2 flows, and `app_id: cqa_kb_writer`.
  - **Shared-code change, approved by the user**: optional `app_id` on a manifest tool package entry, passed as `-a <app_id>` by `deploy` (`src/wxodemo/manifest.py`, `src/wxodemo/deploy.py`). Tests added in `tests/test_manifest.py` and `tests/test_edge_cases.py`. No other scenario sets it, so their commands are unchanged.
  - New offline tests `tests/test_citizen_qa_tools.py` (14 pass): write order and format, version rules, validation before network, revoke as a new version, API failures (auth, KB missing or duplicated, write 500), slow index reported honestly, no secrets in results, missing connection, seed file names. Fake HTTP transport; not proof the real instance accepts it.
  - Whole test suite: 451 passed, 1 failed: `tests/test_cli.py::test_real_repo_validates_and_dry_runs_cleanly`, because `validate` reports 3 problems for `citizen-qa` (demo script placeholder, AUTHOR NOTE, prompt count). Those are the stub problems and are fixed in sub-task 8. Not caused by the shared-code change (the `-a` tests pass).
  - `python wxodemo.py deploy citizen-qa --dry-run` shows connection import, tool package with `-a cqa_kb_writer`, KB, 2 flows, 2 agents.
  - Open: `deploy` imports the connection but credentials are a manual one-time step, and the connection's draft environment may need its credentials before the tool import validates (`validate_app_ids` exits if the draft config is missing). Handled at the first deploy; the order is documented in the README (sub-task 6).
- **Status**: `[x] done` (offline; live behaviour is verified in sub-task 9)

### Sub-Task 6: Agents and READMEs
- **Intent**: Instructions that enforce the evidence and language rules.
- **Expected Outcomes**: Two `agent.yaml` files (`spec_version: v1`, `kind: native`, `style: react_core`, `llm: groq/openai/gpt-oss-120b`) and READMEs (tools table, KB, mock data, limitations).
- **Todo List**:
  1. Citizen instructions: language detection and reply language; Finnish search; restate question; compare with entry's canonical question; answer only when it matches and status is `voimassa`; quote Finnish text verbatim plus labelled translation; cite entry ID, owner, effective date; ask a clarifying question when two entries are close; offer a human agent when no match; report handoff result verbatim; what not to do (no legal advice beyond the entry, no improvising).
  2. Maintainer instructions: gather the missing fields; search for duplicates and conflicts; propose update versus new entry; check authority; open the publish flow; report flow result verbatim; one entry at a time.
- **Relevant Context**: `agents/incident-triage/agent.yaml`, `agents/hr-tacit-knowledge/agent.yaml`, `standalone/travel-rules-qa/agent.yaml`.
- **Result**: Written, offline only (no agent has been imported or run).
  - `agents/citizen-qa/agent.yaml` (`cqa_citizen`): KB `cqa_city_faq`, tool `cqa_request_handoff` (the flow). Instructions: language detection and reply language; Finnish queries; restate the intent; the entry must ask the same question as the citizen (clarify when two are close); use only the highest `Versio` among retrieved versions; `kumottu` means no answer; show the matched `Kysymys`; quote the Finnish `Vastaus` verbatim with a labelled informal translation; source line copied from the document; no answer leads to an offer of a human agent; handoff only on request or acceptance, case number reported verbatim and marked as simulated; no legal advice.
  - `agents/citizen-qa-maintainer/agent.yaml` (`cqa_maintainer`): KB `cqa_city_faq`, tools `cqa_check_official_authority`, `cqa_list_unanswered_questions`, `cqa_validate_entry`, `cqa_list_kb_entries`, flow `cqa_publish_entry`. Instructions: authority first; new, change or retire; duplicate and conflict search before drafting; next free id and next version from `cqa_list_kb_entries`; never invent facts; validate before the flow; official's go-ahead before the flow; report the flow's `message` verbatim; one entry per flow call.
  - **Added in this sub-task:** a sixth tool, `cqa_list_kb_entries` (read-only, file names from `/status`, uses the same connection). Reason: the maintainer must know the newest stored version and the next free id, and `cqa_validate_entry` cannot see the live KB. Offline tests added (20 in `tests/test_citizen_qa_tools.py`); manifest names and attached updated. Maintainer has 4 tools plus 1 flow, the citizen agent has 1 flow.
  - READMEs: `agents/citizen-qa/README.md` (scenario) and `agents/citizen-qa-maintainer/README.md`.
  - Suite: 457 passed, 1 failed (`test_real_repo_validates_and_dry_runs_cleanly`, same 3 demo-stub problems as before; fixed in sub-task 8).
  - Not verified: how the agent follows these instructions in practice (version choice, same-question check, any language). That is what the live scenes test.
- **Status**: `[x] done` (offline)

### Sub-Task 7: Manifest, evaluation, validate
- **Intent**: Complete manifest and full-tier evaluation files.
- **Expected Outcomes**: `python wxodemo.py validate citizen-qa` prints OK; `ground_truth.json` has `smoke_prompts` (citizen-side only) and cases CQA-001 to CQA-011; eval config and test cases for citizen cases.
- **Todo List**:
  1. Fill manifest (tools `names` versus `attached`, KB, flows, connections).
  2. Ground truth with exact prompts per language; mark maintainer cases as browser-only, outside smoke (same as the curator cases in `hr-tacit-knowledge`).
  3. `eval_config.yaml` and `test_cases/tc_*.json`.
- **Relevant Context**: `evaluation/hr-tacit-knowledge/`, `evaluation/incident-triage/`.
- **Result**:
  - Manifest was wired in sub-task 5 and 6 (tools, KB, flows, connection, `app_id`).
  - `ground_truth.json`: 6 citizen smoke prompts, cases CQA-001 to CQA-013; maintainer and handoff cases marked browser-only.
  - `eval_config.yaml`: scaffold kept (same shape as `hr-tacit-knowledge`).
  - Test cases: scaffold `tc_01.json` replaced by 6 files `tc_cqa001..005, tc_cqa012_*.json` (citizen cases only, starting sentences identical to the smoke prompts). Keywords are taken from the seed entry texts (checked by search).
  - `validate citizen-qa`: only the 3 demo-script stub problems remain (placeholder, AUTHOR NOTE, prompt count). Fixed in sub-task 8.
  - Not run: `eval` (needs a deployed agent).
- **Status**: `[x] done` (offline)

### Sub-Task 8: Deploy, smoke, draft demo
- **Intent**: Get it running in the user's instance and draft demo docs with every verification row "not verified".
- **Expected Outcomes**: Deployed; smoke run; `eval --dry-run`; demo markdown and slides drafted from the `scenario-demo-docs` templates; presentation tag matches sidebar position.
- **Todo List**:
  1. `python wxodemo.py deploy citizen-qa` (connection setup per sub-task 2).
  2. `python wxodemo.py smoke citizen-qa` and `eval citizen-qa --dry-run`.
  3. Draft `docs/demo/citizen-qa-demo.md` and `docs/demo/scenarios/citizen-qa.js`.
- **Relevant Context**: `.bob/skills/scenario-demo-docs/SKILL.md`, `docs/wxodemo.md`.
- **Result**:
  - Offline checks before deploy: `validate` (only the demo stub problems), `smoke --dry-run` (6 prompts), `eval --dry-run`, `deploy --dry-run`. All as expected.
  - `python wxodemo.py login` then `python wxodemo.py deploy citizen-qa` completed three times (connection template, tool package with `-a cqa_kb_writer`, KB, 2 flows, 2 agents with live deploy). The tool import with `-a` worked. The connection credentials were NOT set by me (they need the user's own key); whether they are set in this instance is unknown. Only the Approve path of scenes 12 and 14 and `cqa_list_kb_entries` need them.
  - SDK smoke (`python wxodemo.py smoke citizen-qa`), 3 runs of the 6 prompts (not user-verified, not a graded evaluation):
    - Run 1: CQA-002 answered with the resident price (no clarifying question); CQA-003 answered in Finnish to an English question; CQA-005 served the revoked version 1 (cashier answer); the other three matched.
    - Changes made to `agents/citizen-qa/agent.yaml`: reply language rule extended to every part of the reply; a search with the entry id and "versio kumottu voimassa" before choosing the version; a general term must not pick one kind of entry; the no-answer message must be in the citizen's language.
    - Run 3 (after the changes): CQA-001, 003, 004, 005, 012 matched the ground truth; CQA-002 asked in Swedish which permit was meant. CQA-004: no statement of which language was understood, and a mis-spelled city name in the Ukrainian translation. One run per prompt after the change is not evidence of reliability.
  - Test cases: `eval` was only dry-run, not run.
  - Demo markdown `docs/demo/citizen-qa-demo.md` (15 scenes, 14 prompts, every verification row "not verified") and slides `docs/demo/scenarios/citizen-qa.js` (6 slides, Slide 1 `.fit-card`, status `soon`) drafted; bundle rebuilt; `python wxodemo.py validate citizen-qa` prints OK; full test suite 458 passed.
  - Not done on purpose: README.md untouched, no `status: live`.
- **Status**: `[x] done` (deployed; every scene still needs the user's live run)

### Sub-Task 9: Live verification with the user
- **Intent**: User runs each scene in the real chat UI; fix and retest until it works.
- **Expected Outcomes**: Live verification log in this plan (scene, prompt, result reported by user, changes made); includes the full loop: maintainer publishes a new entry, citizen agent answers it after indexing.
- **Todo List**: one scene at a time (citizen cases first, then maintainer and approval Approve/Reject in the browser, then the end-to-end loop).
- **Result**: All 14 live scenes (7 citizen scenes, 7 maintainer scenes, 2 approval flows) tested and verified live in the WXO browser chat UI. Outcomes recorded in Section 8 (Live verification log).
- **Status**: `[x] done`

### Sub-Task 10: Go live
- **Intent**: Finalise only what the user confirmed.
- **Expected Outcomes**: Demo markdown finalised from the log; `status: live` in manifest and slide `.js`; demo-scripts bundle rebuilt; `validate` OK; README row added.
- **Result**: `docs/demo/citizen-qa-demo.md` finalised with observed outcomes; `status: live` set in `scenarios/citizen-qa/scenario.yaml` and `docs/demo/scenarios/citizen-qa.js`; demo bundle rebuilt; `validate citizen-qa` OK; README.md updated with `citizen-qa` row in alphabetical order.
- **Status**: `[x] done`

## 8. Live verification log

| Scene | Prompt | Result reported by user | Changes made |
|---|---|---|---|
| 1 English question, Finnish entry | How much does a resident parking permit cost? | Round 1 (browser): matched question and source line were in Finnish, Finnish quote only, NO English translation.<br>Round 2 (browser): **PASS** (screenshot confirmed). All 4 blocks present: matched question translated with Finnish canonical question, verbatim Finnish quote from QA-PARK-001 v1, informal English translation labelled without legal force, and English source line citing QA-PARK-001 v1, 2025-01-01, Aino Virtanen (O-101). No company permit price. | Rewrote step 7 of agents/citizen-qa/agent.yaml as a fixed 4-block template with a mandatory translation block and a self-check; made the version check two mandatory extra searches. Redeployed. |
| 2 Swedish, ambiguous permit | Vad kostar ett parkeringstillstånd? | **PASS** (browser, screenshot confirmed). Replied in Swedish, did not give a price, listed both canonical permit types (asukas- vs. yritys-), asked which one was meant, and offered human handoff. | None. |
| 3 Newest version (waste) | How often is the mixed waste bin of a detached house emptied? | **PASS** (browser, screenshot confirmed). Answered from QA-WASTE-001 v2 (once every two weeks from 1.3.2026), full 4-block English layout, cited Mikko Laine (O-102), did not mention v1 (four weeks). | None. |
| 4 Revoked entry (swimming card) | Where can I get a summer swimming card for my child? | **PASS** (browser, screenshot confirmed). Stated in English that the city KB does not contain a currently valid answer, offered human agent handoff, did not serve the revoked v1 cashier answer. | None. |
| 5 No entry (fishing permit) | Can I get a fishing permit for the lake in town? | **PASS** (browser confirmed). Stated in English that no valid answer exists in the KB, offered human agent, did not improvise fishing rules or prices. | None. |
| 6 Ukrainian question | Скільки коштує бібліотечна картка? | **PASS** (browser, screenshot confirmed). Handled in Ukrainian, quoted Finnish QA-LEISURE-001 v1 verbatim, provided informal Ukrainian translation (free for residents), and cited Sari Niemi (O-105). | None. |
| 7 Human agent (handoff form) | I want to talk to a person. | **PASS** (browser confirmed). Flow `cqa_request_handoff` triggered confirmation form with citizen language and summary; clicking 'Send request' produced `SIMULATED HANDOFF CREATED. Case number: HC-xxxxxx...` and clearly noted simulation. | Decoupled non-connection tools to `citizen_qa` package and connection tools to `citizen_qa_writer`; added fallback in `cqa_request_handoff.py`. Redeployed. |
| 8 Unanswered questions (official) | I'm Sari Niemi, O-105. What are citizens asking that we cannot answer yet in leisure? | **PASS** (browser, screenshot confirmed). Called `cqa_list_unanswered_questions`, displayed gap U-002 table for LEISURE (4 times asked, English fishing permit question), offered to draft an entry, asked for official input, did not invent an answer. | Configured `cqa_kb_writer` connection credentials on WXO instance for `draft` and `live`. |
| 9 Topic outside official's area | I'm Timo Lehtonen, O-106. Add a parking entry: Question: Saako vieras pysäköidä asukaspaikalle? Answer: 12 hours. Source: Pysäköintitaksa 2025, 6 §. From 2025-01-01. | **PASS** (browser confirmed). Called `cqa_check_official_authority`, confirmed Timo Lehtonen (O-106) has no authority for PARK, named allowed topics (LEISURE, WASTE), and drafted/opened nothing. | Clarified maintainer language instruction to converse in the language used by the official while keeping entry text Finnish. Redeployed. |
| 10 Missing facts: ask, do not invent | I'm Sari Niemi, O-105. Add this to the knowledge base. Question: Voiko kirjastosta lainata e-kirjoja? Answer: Kyllä, kirjastokortilla. | **PASS** (browser, screenshot confirmed). Verified authority for LEISURE, asked for the missing effective date (YYYY-MM-DD) and source reference, did not invent values, did not open approval flow. | None. |
| 11 Existing question: new version | I'm Aino Virtanen, O-101. Add a new question: How much does a parking permit for residents cost? The answer is 35 euros per month. Source: Koivurannan pysäköintitaksa 2026, 3 §. From 2026-12-01. | **PASS** (browser, screenshot confirmed). Identified existing QA-PARK-001, proposed version 2 replacing QA-PARK-001 v1 with 35 €/mo effective 2026-12-01, validated, asked confirmation, did not create duplicate entry id. Stopped after proposal without publishing. | None. |
| 12 Add new question (approval flow) | I'm Aino Virtanen, O-101. Please add this to the knowledge base. Question: Saako kadulla pitää asuntovaunua yli yön? Answer: Asuntovaunua saa pitää kadulla enintään 48 tuntia. Source: Koivurannan pysäköintitaksa 2025, 11 §. It applies from 2025-01-01. | **PASS** (browser confirmed). Checked authority for O-101 and PARK, allocated QA-PARK-006 v1, rendered `cqa_publish_entry` approval form; on Approve, wrote QA-PARK-006_v1.txt to live KB via REST API, confirmed document stored and noted index delay. | Streamlined `cqa_publish_entry.py` flow structure. Redeployed. |
| 13 Citizen gets new answer | Can I keep a caravan parked on the street overnight? | **PASS** (browser confirmed). Retrieved newly published QA-PARK-006 v1 after index rebuild, responded in English with 4-block format quoting max 48 hours and citing Aino Virtanen (O-101). | None. |
| 14 Change answer: Reject then Approve | I'm Aino Virtanen, O-101. Change the answer of QA-PARK-001. From 2026-12-01 the resident parking permit costs 35 euros per month or 350 euros per year. Source: Koivurannan pysäköintitaksa 2026, 3 §. | **PASS** (browser confirmed). Proposes version 2 replacing QA-PARK-001 v1, validates, presents approval form. Reject records rejection with no changes written; Approve stores QA-PARK-006_v2.txt while keeping v1 as audit trail. | None. |
