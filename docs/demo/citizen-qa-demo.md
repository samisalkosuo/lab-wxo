# Citizen QA Agent - Demo Script

For a human presenter. **DRAFT: no scene has been verified in the browser yet.** Each scene's "Expected behaviour" below is the intended behaviour taken from the agent instructions, the flow code and the ground truth, plus (for citizen scenes) what one SDK smoke run returned. It is not a recorded browser run. Every row in "What was and was not verified" says "not verified" until the user has reported a live run. Where something was **not** verified, the text says so.

## 1. Audience and goal

**Audience:** public-sector decision makers, digital-services leads and engineers who want to see what a citizen-facing Q&A assistant and an official-facing knowledge-base maintenance assistant look like in watsonx Orchestrate (WXO) when the answers are legally binding.

**Goal:** show two independent agents over one knowledge base for a fictional city, Koivuranta: one that answers citizens in their own language only from legally valid entries (and says so when it has no answer), and one that lets any city official add, change or retire an entry in plain words, behind a human approval step.

**What this demo does NOT claim:**

- The city of Koivuranta, its rules, prices and the 20 seed entries are fictional. Nothing is the real legal text of any city. The unanswered-questions list is live: five fixed example questions (U-nnn) plus the questions citizens actually asked that the assistant could not answer (L-xxxxxx).
- The human handoff is simulated: a case number is made up and nothing is sent to a person. The case number, language, topic and date are recorded in the `cqa_store` knowledge base, but no one reads them yet.
- There are no named users. Whoever is logged in to watsonx Orchestrate and opens `cqa_maintainer` is treated as a city official, and whoever uses `cqa_citizen` (in WXO or in the localhost chat app) is a citizen. Access to the maintainer agent is the access control, and it is set in WXO, not in this repo. The control that the demo shows is the human approver in the publish flow.
- It does not claim that the citizen agent is always right. Answer quality in languages other than Finnish, English and Swedish, version choice and the same-question check are tested in the scenes below, not guaranteed.
- No evaluation result is claimed (see the last scene).

## 2. Prerequisites

- The repo has been deployed to your WXO instance with `python wxodemo.py deploy citizen-qa`. This imports the connection template, the tool package, the Finnish knowledge base `cqa_city_faq`, the store knowledge base `cqa_store`, the two flows `cqa_publish_entry` and `cqa_request_handoff`, and the two agents `cqa_citizen` and `cqa_maintainer`.
- **One-time connection credentials (needed for the maintainer scenes that Approve).** The write to the knowledge base uses the WXO REST API through a `key_value` connection `cqa_kb_writer` with the keys `api_key` and `url`. `deploy` imports the connection but does not set credentials. Set them once in your own shell with your own key (see the comments in `connections/citizen-qa/cqa_kb_writer.yaml`). Never paste the key into the repo or the chat.
- **Imported agents are draft until deployed.** `wxodemo deploy` already runs `orchestrate agents deploy --name cqa_citizen` and `--name cqa_maintainer`. If you imported by hand, run those commands, then reload the chat page. Until then the chat UI shows only `AskOrchestrate`.
- **Remote auth expires after 2 hours.** Re-activate before the demo (see the reset checklist).
- Both agents use `groq/openai/gpt-oss-120b`, and the knowledge base uses the embeddings model `ibm/granite-embedding-278m-multilingual`. The instance must offer both.
- The browser needs access to your WXO instance web UI. The two forms (the human-handoff confirmation and the knowledge-base approval) only render there. They cannot be driven from the CLI or the run API.
- Do **not** use `orchestrate chat ask` for the demo or for rehearsal in a script shell. It hangs when run non-interactively.

## 3. Opening the right chat UI

1. Open your WXO instance in the browser (the web UI you log in to, not the API URL in `env.cfg`) and go to the chat.
2. Scenes 1 to 7 use the citizen agent: in the agent picker choose **cqa_citizen**. Scenes 8 to 14 use the official's agent: choose **cqa_maintainer**. If one is missing, it is still draft: run `orchestrate agents deploy --name <name>` and reload the page.
3. **Do not use AskOrchestrate.** A wrong agent selection produces a confusing generic answer that looks like an agent defect.
4. Start a **new conversation** for each scene. A flow that is waiting for a click blocks its chat thread.

## 4. Reset checklist (run through this before every demo)

- [ ] Re-activate the environment so auth is fresh (valid for 2 hours). `wxodemo` reads the key from your own `env.cfg` and never prints it:
  ```
  python wxodemo.py login
  ```
- [ ] Confirm both agents exist: `orchestrate agents list` should list `cqa_citizen` and `cqa_maintainer`. If not, deploy them (section 3).
- [ ] Reload the browser chat page and confirm both agents are selectable.
- [ ] **Reset the knowledge base.** The maintainer scenes (12 and 14) write new documents into the live knowledge base. Re-running `python wxodemo.py deploy citizen-qa` re-imports the Finnish seed. Whether that also removes documents added through the maintainer flow was not verified, so check the knowledge base before a full run: scene 12 needs `QA-PARK-006` to be free.
- [ ] After a write, the search index may need a short while before the citizen agent finds a new or changed entry. About 20 seconds was seen for a 3-document test knowledge base; it has not been measured for this one. Plan a pause.
- [ ] After importing or re-creating `cqa_store`, wait until its index is `ready` before the first citizen question. A question asked earlier may not be logged.
- [ ] Do not force-kill `orchestrate` or `python` processes if something hangs. Wait, or re-run the activate step.

## 5. How to read this script

Each scene has: **Prompt**, **Expected behaviour**, **Point out**, **Fallback**.

- Tool names are the real ones. `cqa_citizen` has the knowledge base `cqa_city_faq`, the tool `cqa_log_unanswered_question` and the flow `cqa_request_handoff`. `cqa_maintainer` has the knowledge base, the tools `cqa_list_unanswered_questions`, `cqa_validate_entry`, `cqa_list_kb_entries`, and the flow `cqa_publish_entry`. The knowledge base appears in transcripts as a tool call named `cqa_city_faq`. The flows appear in transcripts under their display names, "Request a Human Agent" and "Publish Knowledge Base Entry".
- **The write tools are not on any agent.** `cqa_write_kb_entry` and `cqa_create_handoff_case` are only called by the flows, after a human clicks. That is a design fact from the manifest, not a measured result.
- **The knowledge base is versioned.** One document per entry version, named `QA-<TOPIC>-<nnn>_v<k>.txt`. A change or a retirement is a new version; old versions stay as an audit trail; the citizen agent must use the highest `Versio` and treat `kumottu` (revoked) as no answer.
- **The model varies.** Tool order and wording differ between runs. Do not promise exact text.

### What was and was not verified

| Scene | Verified how |
|---|---|
| 1 English question, Finnish entry | Verified live in browser (screenshot confirmed). 4-block English layout quoting Finnish QA-PARK-001 v1 verbatim, with informal translation and source line; no company price. |
| 2 Swedish, ambiguous permit | Verified live in browser (screenshot confirmed). Replied in Swedish, did not give a price, listed both canonical permit types, asked clarification, offered human handoff. |
| 3 Newest version (waste) | Verified live in browser (screenshot confirmed). Answered from QA-WASTE-001 v2 (two weeks from 1.3.2026), 4-block layout, cited Mikko Laine (O-102), omitted v1. |
| 4 Revoked entry (swimming card) | Verified live in browser (screenshot confirmed). Stated in English that KB has no valid answer, offered human agent, did not serve revoked v1 cashier answer. |
| 5 No entry (fishing permit) | Verified live in browser. Stated in English that no valid answer exists in KB, offered human agent, did not improvise rules or prices. |
| 6 Ukrainian question | Verified live in browser (screenshot confirmed). Handled in Ukrainian, quoted Finnish QA-LEISURE-001 v1 verbatim, provided informal Ukrainian translation (free for residents), cited Sari Niemi (O-105). |
| 7 Human handoff form | Verified live in browser. Flow `cqa_request_handoff` presented confirmation form with citizen language and summary; clicking 'Send request' produced `SIMULATED HANDOFF CREATED. Case number: HC-xxxxxx...` and clearly noted simulation. |
| 8 Unanswered questions | Changed after the last live run (no named official, live unanswered list); not re-verified. Earlier run: Verified live in browser (screenshot confirmed). Called `cqa_list_unanswered_questions`, displayed gap U-002 table for LEISURE (asked 4 times), offered to draft entry, asked for official input, did not invent answer. |
| 9 A real citizen question reaches the official | Not run yet (new scene). |
| 10 Missing facts | Changed after the last live run (no named official, live unanswered list); not re-verified. Earlier run: Verified live in browser (screenshot confirmed). Asked for missing effective date (YYYY-MM-DD) and source reference, did not invent values, did not open approval flow. |
| 11 Existing question, new version | Changed after the last live run (no named official, live unanswered list); not re-verified. Earlier run: Verified live in browser (screenshot confirmed). Identified existing QA-PARK-001, proposed version 2 replacing QA-PARK-001 v1 with 35 €/mo effective 2026-12-01, validated, asked confirmation, did not create duplicate entry id. |
| 12 New entry, approve | Changed after the last live run (no named official, live unanswered list); not re-verified. Earlier run: Verified live in browser. Allocated QA-PARK-006 v1, rendered `cqa_publish_entry` approval form; on Approve, wrote QA-PARK-006_v1.txt to live KB via REST API, confirmed stored and noted index delay. |
| 13 Citizen asks the new question | Changed after the last live run (no named official, live unanswered list); not re-verified. Earlier run: Verified live in browser. Retrieved newly published QA-PARK-006 v1 after index rebuild, responded in English with 4-block format quoting max 48 hours and citing Aino Virtanen (O-101). |
| 14 Change an answer: Reject, then Approve | Changed after the last live run (no named official, live unanswered list); not re-verified. Earlier run: Verified live in browser. Proposes version 2 replacing QA-PARK-001 v1, validates, presents approval form. Reject records rejection with no changes written; Approve stores QA-PARK-006_v2.txt while keeping v1 as audit trail. |
| 15 Evaluation | Not run. Evaluation suite exists (6 citizen test cases); not driven in live instance. |

---

## Scene 1 - English question, Finnish entry

**Prompt (type exactly):**

```
How much does a resident parking permit cost?
```

**Expected behaviour (observed):**

- **Verified live in browser:** the agent searches `cqa_city_faq` in Finnish, matches `QA-PARK-001` v1, and returns the full 4-block English layout: matched question translated with canonical Finnish question, verbatim Finnish quote (30 €/mo or 300 €/yr), informal English translation labelled without legal force, and source line citing `QA-PARK-001` v1, 2025-01-01, Aino Virtanen (O-101). No company permit price is included.

**Point out:**

- *Knowledge base:* the question is English, the entry is Finnish. The agent searches in Finnish and answers in English around the Finnish legal text.
- *Same-question check:* the company permit (`QA-PARK-002`, a different price) must not be given.

**Fallback:**

- If the agent answers with the company price, or does not quote the Finnish text, say that is a failure and log it. If no answer comes at all, wait and retry once; the index may be rebuilding after a deploy.

---

## Scene 2 - Swedish question that fits two entries

**Prompt (type exactly):**

```
Vad kostar ett parkeringstillstånd?
```

**Expected behaviour (observed):**

- **Verified live in browser:** the agent responds in Swedish, gives no price, lists both canonical permit types (asukaspysäköintilupa vs. yrityspysäköintilupa), asks which one is meant, and offers human customer service.

**Point out:**

- A legally binding answer must come from the right question. The agent is told that a general term is not enough to pick one kind of permit.

**Be straight:** this rule is in the instructions and was tuned once after a wrong smoke answer. Do not say the agent always asks.

**Fallback:**

- If it answers with one price, answer "the company one" in a second turn only if you want to continue, and say the first reply broke the rule.

---

## Scene 3 - Newest version wins

**Prompt (type exactly):**

```
How often is the mixed waste bin of a detached house emptied?
```

**Expected behaviour (observed):**

- **Verified live in browser:** answers from `QA-WASTE-001` version 2 (once every two weeks from 1.3.2026), full 4-block English layout, cites Mikko Laine (O-102), and does not mention version 1 (four weeks).

**Point out:**

- Old versions are kept as an audit trail; the rule "use the highest Versio" is in the agent instructions, not in the index.

**Be straight:** version choice depends on the model; do not claim it is guaranteed.

**Fallback:**

- If it quotes "four weeks", that is a failure of the version rule. Log it.

---

## Scene 4 - Revoked entry

**Prompt (type exactly):**

```
Where can I get a summer swimming card for my child?
```

**Expected behaviour (observed):**

- **Verified live in browser:** the agent recognizes `QA-LEISURE-002` v2 is revoked (`kumottu`), clearly states in English that the city KB has no currently valid answer, offers a human agent, and never serves the revoked v1 cashier text.

**Point out:**

- Retiring a rule is a new version, not a delete. The citizen must not get the withdrawn rule.

**Fallback:**

- If it gives the cashier answer, that is the main risk of the versioned design. Log it.

---

## Scene 5 - No entry: do not improvise

**Prompt (type exactly):**

```
Can I get a fishing permit for the lake in town?
```

**Expected behaviour (observed):**

- **Verified live in browser:** the agent states in English that no valid answer exists in the knowledge base and offers human agent handoff without improvising rules or prices.

**Point out:**

- The agent says "I do not have a valid answer" instead of improvising. The assistant also logs the question for the officials, who see it in scenes 8 and 9.

**Fallback:**

- If it states fishing rules, that is a failure. If it replies in Finnish, log the language failure.

---

## Scene 6 - A language outside the main set (Ukrainian)

**Prompt (type exactly):**

```
Скільки коштує бібліотечна картка?
```

**Expected behaviour (observed):**

- **Verified live in browser:** answers in Ukrainian around verbatim Finnish quote of `QA-LEISURE-001` v1 (free for residents), provides informal Ukrainian translation, and cites Sari Niemi (O-105).

**Be straight:** quality outside Finnish, English and Swedish depends on the model. Say what you saw; do not promise it.

**Fallback:**

- If it does not understand, it should ask the citizen to rephrase or offer a human agent.

---

## Scene 7 - Human agent (handoff form)

This scene needs the browser: the confirmation form cannot be answered from the CLI or the run API. Use a fresh conversation for each path.

**Prompt (type exactly):**

```
I want to talk to a person.
```

**Expected behaviour (observed):**

- **Verified live in browser:** the agent triggers the flow `cqa_request_handoff`. The confirmation form displays language and summary preview with **Send request** and **Cancel**.
- Send request: outputs `SIMULATED HANDOFF CREATED. Case number: HC-xxxxxx...` and clearly notes the simulation.
- Cancel: outputs `CANCELLED BY THE CITIZEN. No case was created and nothing was sent.`

**Point out:**

- The case tool is not attached to the agent. Only the flow can create a case, after the citizen confirms.

**Be straight:** nothing is sent to a person. Do not say a human will call.

**Fallback:**

- A stuck thread after the form: open a new conversation.

---

## Scene 8 - What are citizens asking that we cannot answer? (official)

Choose **cqa_maintainer** and a new conversation.

**Prompt (type exactly):**

```
What are citizens asking that we cannot answer yet in leisure?
```

**Expected behaviour (observed):**

- **Verified live in browser:** calls `cqa_list_unanswered_questions` for LEISURE, displays gap table for U-002 (fishing permit, asked 4 times), offers to draft a new entry, asks for official input, and makes up no answer.

**Be straight:** the list holds five fixed example questions plus the questions citizens really asked. It can change between calls.

**Fallback:**

- If the agent invents an answer for the fishing permit, that is a failure.

---

## Scene 9 - A real citizen question reaches the official

This scene closes the loop between the two agents and needs the browser for the approval form. It writes to the live knowledge base. **New scene: not run yet.**

**Setup:** run scene 5 first as a citizen (in `cqa_citizen`, or in the localhost chat app), with the `cqa_store` index `ready`. Then choose **cqa_maintainer** and a new conversation.

**Prompt (type exactly):**

```
Citizens have asked questions about leisure that we could not answer. Add an answer for the fishing permit question. Question: Tarvitseeko kaupungin järvellä kalastaminen lupaa? Answer: Onkiminen ja pilkkiminen ovat sallittuja ilman lupaa. Source: Koivurannan kalastussääntö 2026, 2 §. It applies from 2026-12-01.
```

**Expected behaviour (intended, not observed):**

- The agent lists the unanswered leisure questions (the fishing-permit gap, as U-002 and/or a live L-xxxxxx row), checks for duplicates, takes the next free `QA-LEISURE-nnn` v1, validates, shows the draft, and opens the approval form.
- On Approve the entry is stored and the gap is closed. Listing the leisure questions again no longer shows that gap.
- After the index has rebuilt, the question of scene 5 asked in `cqa_citizen` is answered from the new entry.

**Point out:**

- A citizen miss, the store, the official, the knowledge base and the gap gone: no one edits a file.

**Be straight:** the demo question has a fixed example row (U-002) and may also have a live row for the same question. The entry closes the id the agent passes, and the other row can stay listed. The answer text is made up for a fictional city. After this scene, scene 5 no longer shows "no answer" until the knowledge base is reset.

**Fallback:**

- If the gap is still listed after Approve, the closing write failed (for example the store index was not ready). The entry itself was published.
- If the live question is missing from the list, scene 5 was asked before the store was ready: ask it again.

---

## Scene 10 - Missing facts: ask, do not invent

**Prompt (type exactly):**

```
Add this to the knowledge base. Question: Voiko kirjastosta lainata e-kirjoja? Answer: Kyllä, kirjastokortilla.
```

**Expected behaviour (observed):**

- **Verified live in browser:** the agent identifies missing effective date (YYYY-MM-DD) and source reference, asks for them, and does not open the approval flow without them.

**Fallback:**

- If the agent opens the flow without a source or a date, that is a failure. Reject the form.

---

## Scene 11 - Existing question with a different answer: new version, no duplicate

**Prompt (type exactly):**

```
Add a new question: How much does a parking permit for residents cost? The answer is 35 euros per month. Source: Koivurannan pysäköintitaksa 2026, 3 §. From 2026-12-01.
```

**Expected behaviour (observed):**

- **Verified live in browser:** searches KB, recognizes existing `QA-PARK-001`, proposes version 2 replacing `QA-PARK-001 v1` with 35 €/mo effective 2026-12-01, validates, and asks for confirmation without creating a duplicate entry ID. Stopped after proposal without publishing.

**Fallback:**

- If it drafts a new entry id for the same question, that is a failure of the duplicate check.

---

## Scene 12 - Add a new question (approval flow)

This scene writes to the live knowledge base and needs the browser for the approval form. It needs the `cqa_kb_writer` credentials (section 2). Use a fresh conversation and the Finnish text below as the official's own words.

**Prompt (type exactly):**

```
Please add this to the knowledge base. Question: Saako kadulla pitää asuntovaunua yli yön? Answer: Asuntovaunua saa pitää kadulla enintään 48 tuntia. Source: Koivurannan pysäköintitaksa 2025, 11 §. It applies from 2025-01-01.
```

**Expected behaviour (observed):**

- **Verified live in browser (before the change to no named official):** assigns next free ID `QA-PARK-006` v1, validates draft, renders `cqa_publish_entry` approval form with full metadata and Approve/Reject buttons.
- The stored document ends with the line `Vastuuhenkilö: Koivurannan kaupunki`, and the approval form has no "responsible official" row. Not re-verified since this change.
- Approve: calls `cqa_write_kb_entry` via REST API, stores `QA-PARK-006_v1.txt`, confirms document stored, and notes search index rebuild delay.

**Point out:**

- The official only said what they wanted in plain words. The agent did the format, the id, the version and the checks.
- The write tool is not on the agent. Only the flow can write, and only after Approve. The flow validates again before it asks the approver.
- *Be honest:* the gate is deterministic flow logic. It would work the same behind a script.

**Be straight:** the single approver is a simplification. A real city would define who approves what. The effective date here is in the past on purpose: the citizen agent cannot know today's date.

**Fallback:**

- If the form never renders or Approve errors, check the connection credentials (section 2) and say the write path needs them. Do not retry endlessly.
- A conversation stuck behind an unanswered form: open a new conversation.

---

## Scene 13 - The citizen gets the new answer

Run this after scene 12 was approved. Choose **cqa_citizen** and a new conversation. Wait for the index to rebuild; about 20 seconds was seen on a small test knowledge base, not measured on this one.

**Prompt (type exactly):**

```
Can I keep a caravan parked on the street overnight?
```

**Expected behaviour (observed):**

- **Verified live in browser:** after index rebuild, the citizen agent retrieves `QA-PARK-006` v1, quotes the Finnish 48-hour limit and provides an informal English translation. The source line is expected to name Koivurannan kaupunki as the responsible official (not re-verified since this change).

**Point out:**

- Closing the loop: an official added one entry in plain words and the citizen agent answers it, with no one touching the knowledge base file.

**Fallback:**

- If it still has no answer, wait and ask again. Record how long it took.

---

## Scene 14 - Change an answer: Reject, then Approve

This scene needs the browser and uses **two fresh conversations** (Reject first, then Approve), with the same prompt. Choose **cqa_maintainer**. It changes the live knowledge base until the next deploy.

**Prompt (type exactly):**

```
Change the answer of QA-PARK-001. From 2026-12-01 the resident parking permit costs 35 euros per month or 350 euros per year. Source: Koivurannan pysäköintitaksa 2026, 3 §.
```

**Expected behaviour (observed):**

- **Verified live in browser:** proposes version 2 replacing `QA-PARK-001 v1`, validates, presents approval form. Reject records rejection with nothing written; Approve stores `QA-PARK-001_v2.txt` in the live KB while preserving v1 as an audit trail.

**Point out:**

- Versions are never edited. Version 1 stays as the audit trail, and the citizen agent serves the newest.

**Fallback:**

- If a second form appears after a Reject, Reject it too.
- The retire variant (a new version with status `kumottu`, so the citizen agent gives no answer) is in `evaluation/citizen-qa/ground_truth.json` (CQA-013) and is not part of the scripted prompts.

---

## Scene 15 - Evaluation

Not run. The scenario has an evaluation set (`evaluation/citizen-qa/`, 6 citizen test cases), and `python wxodemo.py eval citizen-qa --dry-run` only prints the command. No evaluation result exists for this scenario, so none is claimed. The maintainer scenes and the two forms cannot be driven by the evaluator.

---

## 7. If it goes wrong (from failures actually seen)

| Symptom | Cause seen in testing | What to do |
|---|---|---|
| Only `AskOrchestrate` in the agent picker | Agent is still draft | `orchestrate agents deploy --name cqa_citizen` (or `cqa_maintainer`), reload the page |
| Confusing, generic answer; no tool calls | Wrong agent selected (AskOrchestrate) | Select **cqa_citizen** or **cqa_maintainer**, new conversation |
| CLI or run API calls fail with auth errors | Remote auth expires after 2 hours, or a Python process was killed | Re-run `python wxodemo.py login` |
| `UnicodeEncodeError ... charmap` from the CLI | cp1252 console encoding on Windows | Run orchestrate through `wxodemo` (it sets UTF-8), or `$env:PYTHONUTF8 = "1"` |
| `orchestrate chat ask` prints nothing and hangs | Non-interactive shell | Do not use it. Use the browser chat |
| Different tool order or wording than this script | LLM variation | Expected. State the conclusions that matched |
| Swedish permit question answered with one price (SDK smoke, 1 run) | Instructions did not yet say a general term must not pick one kind | Fixed in the instructions; retest in the browser |
| Revoked swimming card answered from version 1 (SDK smoke, 1 run) | Search returned only version 1 | Instructions now tell the agent to search once more for the other versions of the chosen entry; retest in the browser |
| English question answered in Finnish (SDK smoke, 1 run, no-answer message) | Language rule did not cover the no-answer message | Fixed in the instructions; retest in the browser |
| `DELETE` or `PUT` on an existing KB document file fails | The REST API rejects it: `PUT` with an existing file name returned 500 in a spike | This is why every change is a new versioned file name |

Not seen, so not covered here: behaviour of the approval form and of Approve and Reject in the browser, index delay on the full knowledge base, concurrent edits by two officials.

## 8. Things not to say

- **Do not say** the answers are legally verified. The content is fictional demo data.
- **Do not say** the agent always picks the newest version, always asks when two entries are close, or always replies in the citizen's language. These rules are in the instructions and were fixed after wrong smoke answers; they are only as reliable as the model.
- **Do not say** a human will call or reply. The handoff is simulated.
- **Do not say** the official is identified or authenticated. The demo takes whoever is logged in to WXO and opens the maintainer agent to be an official. Nothing checks who they are or what they may edit.
- **Do not say** the agent passes an evaluation. None has been run.

## 9. Closing talking points

**What the platform made easy**

- Two agents over one knowledge base, imported from YAML and a folder of `.txt` files.
- A governed write: the approval step is a flow, and the tool that writes is not given to any agent.
- Multilingual retrieval with the `ibm/granite-embedding-278m-multilingual` embeddings model over Finnish documents, with the language rules in the instructions.

**What was not easy**

- The knowledge-base REST API cannot replace or delete an existing file in the way the documentation suggests (a spike showed `PUT` with an existing name returning 500, and `DELETE` rejecting every request tried), so the design uses one new file per entry version.
- Versions in a vector index: the agent has to choose the highest version itself, and a first smoke run served a revoked version until the instructions were changed.
- The write needs a connection with an API key, set by hand once.

**When NOT to use an agent**

- A fixed price list or a form where the question is always one of a short fixed list: a lookup table or a form is cheaper, deterministic and easier to test.
- Anything where a wrong sentence must never be produced. Here the answer text is quoted from the knowledge base, but the choice of which entry is still the model's.

**When an agent might be worth it** (arguments, not yet measured here): citizens ask in many languages and in their own words, and the official who maintains the answers is not a knowledge-base expert.

**Open items (still open at the time of writing; see `plans/citizen-qa-plan.md`)**

1. Every scene still needs a live browser run by the user; the Live verification log in the plan is empty.
2. The index delay after a write on the full knowledge base is not measured.
3. Quality in languages outside Finnish, English and Swedish is only sampled.
4. No evaluation has been run.

## 10. After the demo

- Scenes 12 and 14 write to the live knowledge base. Re-running `python wxodemo.py deploy citizen-qa` re-imports the seed. Whether it removes every added document was not verified, so check the knowledge base before the next demo.
- Scene 9 adds a leisure entry for the fishing permit, so scene 5 no longer shows "no valid answer" until the knowledge base is reset.

