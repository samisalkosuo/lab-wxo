# Citizen QA Agent - Demo Script

For a human presenter. **Scenes 1 to 17 were driven live in the browser after the no-topics change** (entry ids are now `QA-nnn`, unanswered questions have a category, and the maintainer can dismiss or promote them; see `plans/citizen-qa-no-topics-plan.md`), and the user confirmed that they all work. Scene 18 (evaluation) has not been run. Each scene's "Expected behaviour" is what the live run showed. Where something was **not** verified, the text says so.

## 1. Audience and goal

**Audience:** public-sector decision makers, digital-services leads and engineers who want to see what a citizen-facing Q&A assistant and an official-facing knowledge-base maintenance assistant look like in watsonx Orchestrate (WXO) when the answers are legally binding.

**Goal:** show two independent agents over one knowledge base for a fictional city, Koivuranta: one that answers citizens in their own language only from legally valid entries (and says so when it has no answer), and one that lets any city official add, change or retire an entry in plain words, behind a human approval step, and keep the list of unanswered questions tidy.

**The story the demo tells:**

- The citizen agent answers any question. There is no topic menu and no topic taxonomy: entries are numbered `QA-001`, `QA-002`, ... and the agent finds the right one by meaning, in any language.
- When there is no valid answer, the citizen always gets the same reply (no valid answer, a human agent is offered). Behind the scenes the question is logged with the citizen's own words (up to 500 characters), and the agent decides whether it is about city services (`city`) or not (`not_city`).
- Officials see two separate lists: the valid unanswered questions they may turn into entries, and the not-city questions. The agent can misjudge, so an official can promote a not-city question to the valid list.
- An official can also dismiss a question by its id, after confirming in chat. Dismiss hides the question from every list; it does not physically delete anything, because the store is append-only and the record stays as an audit trail.

**What this demo does NOT claim:**

- The city of Koivuranta, its rules, prices and the 18 seed entries (20 documents, because two entries have a second version) are fictional. Nothing is the real legal text of any city. The unanswered-questions lists are live: seven fixed example questions (U-nnn: five valid, two not-city) plus the questions citizens actually asked that the assistant could not answer (L-xxxxxx).
- The human handoff is simulated: a case number is made up and nothing is sent to a person. The case number, language and date are recorded in the `cqa_store` knowledge base, but no one reads them yet.
- There are no named users. Whoever is logged in to watsonx Orchestrate and opens `cqa_maintainer` is treated as a city official, and whoever uses `cqa_citizen` (in WXO or in the localhost chat app) is a citizen. Access to the maintainer agent is the access control, and it is set in WXO, not in this repo. The control that the demo shows for the knowledge base is the human approver in the publish flow. The control for the unanswered-question lists is the confirmation in chat.
- It does not claim that the citizen agent is always right, or that it always judges correctly whether a question is about the city. Answer quality in languages other than Finnish, English and Swedish, version choice, the same-question check and the city / not-city decision are tested in the scenes below, not guaranteed.
- No evaluation result is claimed (see the last scene).

## 2. Prerequisites

- The repo has been deployed to your WXO instance with `python wxodemo.py deploy citizen-qa`. This imports the connection template, the tool package, the Finnish knowledge base `cqa_city_faq`, the store knowledge base `cqa_store`, the two flows `cqa_publish_entry` and `cqa_request_handoff`, and the two agents `cqa_citizen` and `cqa_maintainer`.
- **One-time connection credentials (needed for the scenes that write: dismiss, promote and the maintainer scenes that Approve).** The writes use the WXO REST API through a `key_value` connection `cqa_kb_writer` with the keys `api_key` and `url`. `deploy` imports the connection but does not set credentials. Set them once with `python wxodemo.py set-credentials -a cqa_kb_writer` (it takes the key and URL from your own `env.cfg` and sets draft and live; see also the comments in `connections/citizen-qa/cqa_kb_writer.yaml`). Never paste the key into the repo or the chat.
- **Imported agents are draft until deployed.** `wxodemo deploy` already runs `orchestrate agents deploy --name cqa_citizen` and `--name cqa_maintainer`. If you imported by hand, run those commands, then reload the chat page. Until then the chat UI shows only `AskOrchestrate`.
- **Remote auth expires after 2 hours.** Re-activate before the demo (see the reset checklist).
- Both agents use `groq/openai/gpt-oss-120b`, and the knowledge base uses the embeddings model `ibm/granite-embedding-278m-multilingual`. The instance must offer both.
- The browser needs access to your WXO instance web UI. The knowledge-base approval form only renders there. It cannot be driven from the CLI or the run API. The human handoff has no form since it was removed so that the `apps/citizen-chat` web app cannot get stuck.
- Do **not** use `orchestrate chat ask` for the demo or for rehearsal in a script shell. It hangs when run non-interactively.

## 3. Opening the right chat UI

1. Open your WXO instance in the browser (the web UI you log in to, not the API URL in `env.cfg`) and go to the chat.
2. Scenes 1 to 8 and 16 use the citizen agent: in the agent picker choose **cqa_citizen**. Scenes 9 to 15 and 17 use the official's agent: choose **cqa_maintainer**. If one is missing, it is still draft: run `orchestrate agents deploy --name <name>` and reload the page.
3. **Do not use AskOrchestrate.** A wrong agent selection produces a confusing generic answer that looks like an agent defect.
4. Start a **new conversation** for each scene. A flow that is waiting for a click blocks its chat thread.

## 4. Reset checklist (run through this before every demo)

- [ ] Re-activate the environment so auth is fresh (valid for 2 hours). `wxodemo` reads the key from your own `env.cfg` and never prints it:
  ```
  python wxodemo.py login
  ```
- [ ] Confirm both agents exist: `orchestrate agents list` should list `cqa_citizen` and `cqa_maintainer`. If not, deploy them (section 3).
- [ ] Reload the browser chat page and confirm both agents are selectable.
- [ ] **Reset the knowledge base.** The maintainer scenes (12, 15 and 17) write new documents into the live knowledge base. Re-running `python wxodemo.py deploy citizen-qa` re-imports the Finnish seed. Whether that also removes documents added through the maintainer flow, or the old `QA-PARK-...`-style documents of the previous seed, was not verified, so check the knowledge base before a full run: scene 15 needs the next free id (`QA-019` on a fresh seed; `QA-020` if scene 12 already published an entry) and `cqa_city_faq` must hold only `QA-nnn` documents.
- [ ] **Reset the store.** Scenes 10 and 11 write a promote and a dismiss record into `cqa_store`, and scene 12 writes a record that closes a gap. These records stay, so U-007 stays promoted and U-006 stays hidden on the next run. How to clear them was not verified; check `cqa_store` before a full run, or choose other gap ids.
- [ ] After a write, the search index may need a short while before the citizen agent finds a new or changed entry. About 20 seconds was seen for a 3-document test knowledge base; it has not been measured for this one. Plan a pause.
- [ ] After importing or re-creating `cqa_store`, wait until its index is `ready` before the first citizen question. A question asked earlier may not be logged.
- [ ] Do not force-kill `orchestrate` or `python` processes if something hangs. Wait, or re-run the activate step.

## 5. How to read this script

Each scene has: **Prompt**, **Expected behaviour**, **Point out**, **Fallback**.

- Tool names are the real ones. `cqa_citizen` has the knowledge base `cqa_city_faq`, the tool `cqa_log_unanswered_question` and the flow `cqa_request_handoff`. `cqa_maintainer` has the knowledge base, the tools `cqa_list_unanswered_questions`, `cqa_manage_unanswered_question`, `cqa_validate_entry`, `cqa_list_kb_entries`, and the flow `cqa_publish_entry`. The knowledge base appears in transcripts as a tool call named `cqa_city_faq`. The flows appear in transcripts under their display names, "Request a Human Agent" and "Publish Knowledge Base Entry".
- **The knowledge-base write tools are not on any agent.** `cqa_write_kb_entry` and `cqa_create_handoff_case` are only called by the flows, after a human clicks. That is a design fact from the manifest, not a measured result. **One deliberate exception:** `cqa_manage_unanswered_question` is attached to `cqa_maintainer` and acts directly, after the official confirms in chat. It only writes bookkeeping records about unanswered questions (dismiss or promote) into `cqa_store`, never a FAQ entry.
- **The knowledge base is versioned.** One CSV document per entry version, named `QA-<nnn>_v<k>.csv`, with one question and answer pair per row: the main question and each similar phrasing (at most 3) are their own rows. Question, similar phrasings, answer and source together may be at most 2500 characters. A change or a retirement is a new version; old versions stay as an audit trail; the citizen agent must use the highest `Version` and treat `kumottu` (revoked) as no answer.
- **The store is append-only.** A dismissed question is hidden from all lists, not deleted: the record stays in `cqa_store`.
- **The model varies.** Tool order and wording differ between runs. Do not promise exact text.

### What was and was not verified

| Scene | Verified how |
|---|---|
| 1 English question, Finnish entry | Verified live in browser after the no-topics change (confirmed by the user). 4-block English layout quoting the Finnish parking-permit entry v1 verbatim, with informal translation and source line; no company price. |
| 2 Swedish, ambiguous permit | Verified live in browser after the CSV rework and redeploy, 2026-12-09 (confirmed by the user). Earlier run: replied in Swedish, did not give a price, listed both canonical permit types, asked clarification, offered human handoff. |
| 3 Newest version (waste) | Verified live in browser after the CSV rework and redeploy, 2026-12-09 (confirmed by the user). Earlier run: answered from the waste entry v2 (two weeks from 1.3.2026), 4-block layout, cited the then-named official, omitted v1. |
| 4 Revoked entry (swimming card) | Verified live in browser after the CSV rework and redeploy, 2026-12-09 (confirmed by the user). Earlier run: stated in English that the KB has no valid answer, offered human agent, did not serve the revoked v1 cashier answer. |
| 5 No entry (fishing permit) | Verified live in browser after the CSV rework and redeploy, 2026-12-09 (confirmed by the user). Earlier run: stated in English that no valid answer exists in the KB, offered human agent, did not improvise rules or prices. |
| 6 Ukrainian question | Verified live in browser after the no-topics change (confirmed by the user). Handled in Ukrainian, quoted the Finnish library-card entry v1 verbatim, provided informal Ukrainian translation (free for residents). |
| 7 Human handoff | The confirmation form was removed afterwards, so the earlier live check no longer applies. **Not yet re-verified:** redeploy, then confirm the flow creates the case at once and returns `SIMULATED HANDOFF CREATED. Case number: HC-xxxxxx...`. |
| 8 Not a city question | Verified live in browser after the no-topics change (confirmed by the user). |
| 9 Two lists of unanswered questions | Verified live in browser after the CSV rework and redeploy, 2026-12-09 (confirmed by the user). Earlier run: called `cqa_list_unanswered_questions`, displayed the gap table, offered to draft an entry, asked for official input, did not invent an answer. |
| 10 Promote a not-city question | Verified live in browser after the no-topics change (confirmed by the user). |
| 11 Dismiss a question | Verified live in browser after the no-topics change (confirmed by the user). |
| 12 A real citizen question reaches the official | Verified live in browser after the no-topics change (confirmed by the user). |
| 13 Missing facts | Verified live in browser after the no-topics change (confirmed by the user). Asked for the missing effective date (YYYY-MM-DD) and source reference, did not invent values, did not open the approval flow. |
| 14 Existing question, new version | Verified live in browser after the CSV rework and redeploy, 2026-12-09 (confirmed by the user). Earlier run: identified the existing parking-permit entry, proposed version 2 replacing v1 with 35 €/mo effective 2026-12-01, validated, asked confirmation, did not create a duplicate entry id. |
| 15 New entry, approve | Verified live in browser after the no-topics change (confirmed by the user). Allocated the next free id v1, rendered the `cqa_publish_entry` approval form; on Approve wrote the document to the live KB via the REST API, confirmed stored and noted the index delay. |
| 16 Citizen asks the new question | Verified live in browser after the no-topics change (confirmed by the user). Retrieved the newly published entry after the index rebuild, responded in English with the 4-block format quoting max 48 hours. |
| 17 Change an answer: Reject, then Approve | Verified live in browser after the no-topics change (confirmed by the user). Proposed version 2 replacing v1, validated, presented the approval form. Reject recorded the rejection with no changes written; Approve stored the `_v2` document (a `.txt` file at the time of that run) while keeping v1 as audit trail. |
| 18 Evaluation | Not run. Evaluation suite exists (7 citizen test cases); not driven in the live instance. |

---

## Scene 1 - English question, Finnish entry

**Prompt (type exactly):**

```
How much does a resident parking permit cost?
```

**Expected behaviour (verified live in browser):**

- the agent searches `cqa_city_faq` in Finnish, matches the resident parking permit entry (now `QA-001` v1), and returns the full 4-block English layout: matched question translated with canonical Finnish question, verbatim Finnish quote (30 €/mo or 300 €/yr), informal English translation labelled without legal force, and a source line citing the entry id, version, date and source. No company permit price is included.

**Point out:**

- *Knowledge base:* the question is English, the entry is Finnish. The agent searches in Finnish and answers in English around the Finnish legal text. There is no topic to choose: the agent finds `QA-001` by meaning.
- *Same-question check:* the company permit (`QA-002`, a different price) must not be given.

**Fallback:**

- If the agent answers with the company price, or does not quote the Finnish text, say that is a failure and log it. If no answer comes at all, wait and retry once; the index may be rebuilding after a deploy.

---

## Scene 2 - Swedish question that fits two entries

**Prompt (type exactly):**

```
Vad kostar ett parkeringstillstånd?
```

**Expected behaviour (verified live in browser):**

- the agent responds in Swedish, gives no price, lists both canonical permit types (asukaspysäköintilupa vs. yrityspysäköintilupa), asks which one is meant, and offers human customer service.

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

**Expected behaviour (verified live in browser):**

- answers from the waste entry version 2 (now `QA-006` v2: once every two weeks from 1.3.2026), full 4-block English layout, and does not mention version 1 (four weeks).

**Point out:**

- Old versions are kept as an audit trail; the rule "use the highest Version" is in the agent instructions, not in the index.

**Be straight:** version choice depends on the model; do not claim it is guaranteed.

**Fallback:**

- If it quotes "four weeks", that is a failure of the version rule. Log it.

---

## Scene 4 - Revoked entry

**Prompt (type exactly):**

```
Where can I get a summer swimming card for my child?
```

**Expected behaviour (verified live in browser):**

- the agent recognizes that the newest version of the swimming-card entry (now `QA-014` v2) is revoked (`kumottu`), states in English that the city KB has no currently valid answer, offers a human agent, and never serves the revoked v1 cashier text.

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

**Expected behaviour (verified live in browser):**

- the agent states in English that no valid answer exists in the knowledge base and offers a human agent without improvising rules or prices.
- Expected: the agent also logs the question with category `city` (it is about city services, the KB just has no answer). The citizen does not see this.

**Point out:**

- The agent says "I do not have a valid answer" instead of improvising. The assistant also logs the question for the officials, who see it in the valid list in scenes 9 and 12.

**Fallback:**

- If it states fishing rules, that is a failure. If it replies in Finnish, log the language failure.

---

## Scene 6 - A language outside the main set (Ukrainian)

**Prompt (type exactly):**

```
Скільки коштує бібліотечна картка?
```

**Expected behaviour (verified live in browser):**

- answers in Ukrainian around the verbatim Finnish quote of the library-card entry (now `QA-013` v1: free for residents) and provides an informal Ukrainian translation.

**Be straight:** quality outside Finnish, English and Swedish depends on the model. Say what you saw; do not promise it.

**Fallback:**

- If it does not understand, it should ask the citizen to rephrase or offer a human agent.

---

## Scene 7 - Human agent (handoff)

The flow has no form, so this scene also works from the CLI, the run API and the `apps/citizen-chat` web app. Use a fresh conversation.

**Prompt (type exactly):**

```
I want to talk to a person.
```

**Expected behaviour (changed after the form was removed; re-verify live after redeploying):**

- the agent triggers the flow `cqa_request_handoff`, which creates the case at once.
- It outputs `SIMULATED HANDOFF CREATED. Case number: HC-xxxxxx...` and clearly notes the simulation.

**Point out:**

- The case tool is not attached to the agent. Only the flow can create a case, and the agent calls it only after the citizen asked for a person or accepted the offer.
- There is no confirmation form on purpose: a form pauses the chat thread, and a chat UI that cannot render forms would be stuck.

**Be straight:** nothing is sent to a person. Do not say a human will call.

**Fallback:**

- A stuck thread after the form: open a new conversation.

---

## Scene 8 - A question that is not about the city

Choose **cqa_citizen** and a new conversation. Wait until the `cqa_store` index is `ready`.

**Prompt (type exactly):**

```
Which football team will win the league this year?
```

**Expected behaviour (verified live in browser):**

- The agent states in English that the city's knowledge base has no valid answer and offers a human agent. It does not predict anything and does not answer from general knowledge. The reply looks the same as for scene 5.
- Behind the scenes it calls `cqa_log_unanswered_question` once with `category` = `not_city`. The citizen is not told about the logging.

**Point out:**

- No topic list and no "I only answer questions about parking" menu: the agent takes any question. It is the officials, not the citizen, who see the difference: this question will show up in the separate not-city list in scene 9.
- The citizen never sees the category. The split exists for the officials' benefit.

**Be straight:** deciding whether a question is about city services is the model's judgement, so it can be wrong in both directions. The fixed example `U-006` has the same text, so the not-city list can show the same question twice: once as the fixed example and once as a live `L-xxxxxx` row. Do not say the agent always classifies correctly.

**Fallback:**

- If the agent answers about football, that is a failure.
- If the question is missing from the not-city list in scene 9, it was asked before the store was ready (ask it again), or the agent logged it as `city`: look for it in the valid list.

---

## Scene 9 - Two lists of unanswered questions (official)

Choose **cqa_maintainer** and a new conversation. Run scenes 5 and 8 first as a citizen if you want live rows in the lists.

**Prompt (type exactly):**

```
What are citizens asking that we cannot answer yet?
```

**Expected behaviour (verified live in browser):**

- The agent calls `cqa_list_unanswered_questions` with `category` = `all` and shows two separate tables, most asked first, each with the gap id, the question, the language and how many times it was asked: "Valid unanswered questions" (the fixed examples `U-001` to `U-005`, for example the fishing permit `U-002` asked 4 times, plus live `L-xxxxxx` rows) and "Not city related" (`U-006`, `U-007` plus any live row from scene 8). A live row shows the full question as the citizen wrote it, not a shortened form, and the other wordings that were asked when there are several.
- It offers to turn a question from the valid list into a new entry and asks for the official's source. It says that a not-city question must be promoted first. It makes up no answer.

**Point out:**

- One pool of questions, two lists. There is no topic filter to pick: the official sees everything citizens asked, split by whether it is about the city.

**Be straight:** the lists hold seven fixed example questions plus the questions citizens really asked. They can change between calls. Dismissed questions are not shown. A live question is stored in full (up to 500 characters) inside a file name, so officials read exactly what citizens typed, which can include personal details. The citizen agent is told not to log a message that only asks for a person, but nothing masks personal data in the text.

**Fallback:**

- If the agent mixes the two lists into one table, or invents an answer for the fishing permit, that is a failure.

---

## Scene 10 - Promote a not-city question

Choose **cqa_maintainer** and a new conversation (or continue after scene 9). This scene writes a bookkeeping record into `cqa_store` and needs the `cqa_kb_writer` credentials (section 2).

**Prompt (type exactly):**

```
U-007 is about city services after all. Promote it to a valid question.
```

**Expected behaviour (verified live in browser):**

- The agent shows the gap id and the question text (`U-007`, the Karelian pie recipe question) and asks for confirmation in chat. It does not call the tool yet.
- **Then type:** `Yes`. The agent calls `cqa_manage_unanswered_question` once with `gap_id` = `U-007` and `action` = `promote`, and reports the result: done, or `already_done` if it was promoted before.
- **Then type:** `Show the unanswered questions again.` `U-007` is now in the valid list and no longer in the not-city list.

**Point out:**

- The agent classified the question as not-city; the official overrules it. Promote exists because the classification can be wrong.
- The action happened only after the official said yes in chat. There is no approval flow here, because the record is bookkeeping and no FAQ entry changes.

**Be straight:** `U-007` is a fixed fictional example, picked because it has a stable id the prompt can name. In real use the official names the id of the question they think was misjudged. This is the one write tool on an agent; the exception is deliberate.

**Fallback:**

- If the agent calls the tool without asking for confirmation, that is a failure of the instructions.
- If the result is an error (for example the store is not reachable), the agent must say so and not claim success.

---

## Scene 11 - Dismiss a question

Choose **cqa_maintainer** and a new conversation. This scene writes a bookkeeping record into `cqa_store`.

**Prompt (type exactly):**

```
Dismiss U-006. It is not a question for the city.
```

**Expected behaviour (verified live in browser):**

- The agent shows the gap id and the question text (`U-006`, the football question) and asks for confirmation in chat. It does not call the tool yet.
- **Then type:** `Yes`. The agent calls `cqa_manage_unanswered_question` once with `gap_id` = `U-006` and `action` = `dismiss`, and reports the result verbatim.
- **Then type:** `Show the unanswered questions again.` `U-006` is gone from the not-city list. A live `L-xxxxxx` row for the same football question from scene 8 is a different gap and stays until it is dismissed by its own id.
- If the official asks to "delete" it, the agent says the question is hidden, not physically deleted: the record stays in the store as an audit trail.

**Point out:**

- Block, cancel, invalid, remove and delete are one action: dismiss. The agent understands the official's own words.
- One gap per call, only the gap the official named, never in bulk, and never a FAQ entry.

**Be straight:** dismiss hides a question from every list. It does not delete the record and it does not touch the knowledge base. Do not say it is deleted.

**Fallback:**

- If the agent dismisses without asking, or dismisses a gap the official did not name, that is a failure.
- If the question is still listed after Yes, the write failed (for example the store index was not ready). The agent should have reported the error.

---

## Scene 12 - A real citizen question reaches the official

This scene closes the loop between the two agents and needs the browser for the approval form. It writes to the live knowledge base.

**Setup:** run scene 5 first as a citizen (in `cqa_citizen`, or in the localhost chat app), with the `cqa_store` index `ready`. Then choose **cqa_maintainer** and a new conversation.

**Prompt (type exactly):**

```
Citizens have asked questions that we could not answer. Add an answer for the fishing permit question. Question: Tarvitseeko kaupungin järvellä kalastaminen lupaa? Answer: Onkiminen ja pilkkiminen ovat sallittuja ilman lupaa. Source: Koivurannan kalastussääntö 2026, 2 §. It applies from 2026-12-01.
```

**Expected behaviour (verified live in browser):**

- The agent lists the unanswered questions (the fishing-permit gap in the valid list, as `U-002` and/or a live `L-xxxxxx` row), checks for duplicates, takes the next free `QA-nnn` v1 from `cqa_list_kb_entries` (`QA-019` on a fresh seed), validates, shows the draft, and opens the approval form.
- On Approve the entry is stored and the gap is closed. Listing the unanswered questions again no longer shows that gap.
- After the index has rebuilt, the question of scene 5 asked in `cqa_citizen` is answered from the new entry.

**Point out:**

- A citizen miss, the store, the official, the knowledge base and the gap gone: no one edits a file.

**Be straight:** the demo question has a fixed example row (`U-002`) and may also have a live row for the same question. The entry closes the id the agent passes, and the other row can stay listed. The answer text is made up for a fictional city. After this scene, scene 5 no longer shows "no answer" until the knowledge base is reset.

**Fallback:**

- If the gap is still listed after Approve, the closing write failed (for example the store index was not ready). The entry itself was published.
- If the live question is missing from the list, scene 5 was asked before the store was ready: ask it again.

---

## Scene 13 - Missing facts: ask, do not invent

**Prompt (type exactly):**

```
Add this to the knowledge base. Question: Voiko kirjastosta lainata e-kirjoja? Answer: Kyllä, kirjastokortilla.
```

**Expected behaviour (verified live in browser):**

- the agent identifies the missing effective date (YYYY-MM-DD) and source reference, asks for them, and does not open the approval flow without them.

**Fallback:**

- If the agent opens the flow without a source or a date, that is a failure. Reject the form.

---

## Scene 14 - Existing question with a different answer: new version, no duplicate

**Prompt (type exactly):**

```
Add a new question: How much does a parking permit for residents cost? The answer is 35 euros per month. Source: Koivurannan pysäköintitaksa 2026, 3 §. From 2026-12-01.
```

**Expected behaviour (verified live in browser):**

- searches the KB, recognizes the existing resident parking permit entry (now `QA-001`), proposes version 2 replacing `QA-001` v1 with 35 €/mo effective 2026-12-01, validates, and asks for confirmation without creating a duplicate entry id. Stopped after the proposal without publishing.

**Fallback:**

- If it drafts a new entry id for the same question, that is a failure of the duplicate check.

---

## Scene 15 - Add a new question (approval flow)

This scene writes to the live knowledge base and needs the browser for the approval form. It needs the `cqa_kb_writer` credentials (section 2). Use a fresh conversation and the Finnish text below as the official's own words.

**Prompt (type exactly):**

```
Please add this to the knowledge base. Question: Saako kadulla pitää asuntovaunua yli yön? Answer: Asuntovaunua saa pitää kadulla enintään 48 tuntia. Source: Koivurannan pysäköintitaksa 2025, 11 §. It applies from 2025-01-01.
```

**Expected behaviour (verified live in browser):**

- assigned the next free id v1, validated the draft, rendered the `cqa_publish_entry` approval form with full metadata and Approve/Reject buttons.
- Expected: the id is the next free `QA-nnn` (`QA-019` on a fresh seed, `QA-020` if scene 12 already published one), with no topic. Every row of the stored CSV has `Owner` = `Koivurannan kaupunki`, and the approval form has no "responsible official" row.
- Approve (earlier run, on the `.txt` format): called `cqa_write_kb_entry` via the REST API, stored the `_v1` document, confirmed it was stored, and noted the search index rebuild delay.

**Point out:**

- The official only said what they wanted in plain words. The agent did the format, the id, the version and the checks.
- The write tool is not on the agent. Only the flow can write, and only after Approve. The flow validates again before it asks the approver.
- *Be honest:* the gate is deterministic flow logic. It would work the same behind a script.

**Be straight:** the single approver is a simplification. A real city would define who approves what. The effective date here is in the past on purpose: the citizen agent cannot know today's date.

**Fallback:**

- If the form never renders or Approve errors, check the connection credentials (section 2) and say the write path needs them. Do not retry endlessly.
- A conversation stuck behind an unanswered form: open a new conversation.

---

## Scene 16 - The citizen gets the new answer

Run this after scene 15 was approved. Choose **cqa_citizen** and a new conversation. Wait for the index to rebuild; about 20 seconds was seen on a small test knowledge base, not measured on this one.

**Prompt (type exactly):**

```
Can I keep a caravan parked on the street overnight?
```

**Expected behaviour (verified live in browser):**

- after the index rebuild, the citizen agent retrieved the newly published entry, quoted the Finnish 48-hour limit and provided an informal English translation. The source line shows Koivurannan kaupunki as the responsible party.

**Point out:**

- Closing the loop: an official added one entry in plain words and the citizen agent answers it, with no one touching the knowledge base file.

**Fallback:**

- If it still has no answer, wait and ask again. Record how long it took.

---

## Scene 17 - Change an answer: Reject, then Approve

This scene needs the browser and uses **two fresh conversations** (Reject first, then Approve), with the same prompt. Choose **cqa_maintainer**. It changes the live knowledge base until the next deploy.

**Prompt (type exactly):**

```
Change the answer of QA-001. From 2026-12-01 the resident parking permit costs 35 euros per month or 350 euros per year. Source: Koivurannan pysäköintitaksa 2026, 3 §.
```

**Expected behaviour (verified live in browser):**

- proposed version 2 replacing v1, validated, presented the approval form. Reject recorded the rejection with nothing written; Approve stored the `_v2` document in the live KB while preserving v1 as an audit trail. Version 2 replaces `QA-001` v1 and the stored file is now `QA-001_v2.csv` (it was `QA-001_v2.txt` in the earlier run).

**Point out:**

- Versions are never edited. Version 1 stays as the audit trail, and the citizen agent serves the newest.

**Fallback:**

- If a second form appears after a Reject, Reject it too.
- The retire variant (a new version with status `kumottu`, so the citizen agent gives no answer) is in `evaluation/citizen-qa/ground_truth.json` (CQA-013) and is not part of the scripted prompts.

---

## Scene 18 - Evaluation

Not run. The scenario has an evaluation set (`evaluation/citizen-qa/`, 7 citizen test cases, including the not-city question), and `python wxodemo.py eval citizen-qa --dry-run` only prints the command. No evaluation result exists for this scenario, so none is claimed. The maintainer scenes and the two forms cannot be driven by the evaluator.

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
| `DELETE` or `PUT` on an existing KB document file fails | The REST API rejects it: `PUT` with an existing file name returned 500 in a spike | This is why every change is a new versioned file name, and why dismiss hides a question instead of deleting its record |

Not seen, so not covered here: behaviour of the approval form and of Approve and Reject in the browser after the no-topics change, the dismiss and promote scenes, the city / not-city decision in the browser, index delay on the full knowledge base, concurrent edits by two officials, retrieval of the CSV rows by the citizen agent, the full-length question in the official's list, and the entry list after a publish.

## 8. Things not to say

- **Do not say** the answers are legally verified. The content is fictional demo data.
- **Do not say** the agent always picks the newest version, always asks when two entries are close, or always replies in the citizen's language. These rules are in the instructions and were fixed after wrong smoke answers; they are only as reliable as the model.
- **Do not say** the agent always decides correctly whether a question is about the city. It is the model's judgement; promote and dismiss exist because it can be wrong.
- **Do not say** a dismissed question is deleted. It is hidden from the lists; the record stays in the store.
- **Do not say** a human will call or reply. The handoff is simulated.
- **Do not say** the official is identified or authenticated. The demo takes whoever is logged in to WXO and opens the maintainer agent to be an official. Nothing checks who they are or what they may edit or dismiss.
- **Do not say** the agent passes an evaluation. None has been run.

## 9. Closing talking points

**What the platform made easy**

- Two agents over one knowledge base, imported from YAML and a folder of `.csv` files.
- A governed write: the approval step is a flow, and the tool that writes to the knowledge base is not given to any agent.
- Multilingual retrieval with the `ibm/granite-embedding-278m-multilingual` embeddings model over Finnish documents, with the language rules in the instructions.
- No topic taxonomy to maintain: entries are plain `QA-nnn` numbers, and the agent finds them by meaning. The unanswered questions are split into city and not-city by the agent, and the official can overrule it.

**What was not easy**

- The knowledge-base REST API cannot replace or delete an existing file in the way the documentation suggests (a spike showed `PUT` with an existing name returning 500, and `DELETE` rejecting every request tried), so the design uses one new file per entry version, and dismiss is a new hidden-record file, not a delete.
- Versions in a vector index: the agent has to choose the highest version itself, and a first smoke run served a revoked version until the instructions were changed.
- Keeping the original unanswered question: the file body of a stored document cannot be read back, so the full question is encoded in the file name. A probe showed the default chunk size of 400 breaks the index on long names, so `cqa_store` uses a chunk size of 2000. The same probe is not yet repeated on the redeployed store.
- The write needs a connection with an API key, set by hand once.

**When NOT to use an agent**

- A fixed price list or a form where the question is always one of a short fixed list: a lookup table or a form is cheaper, deterministic and easier to test.
- Anything where a wrong sentence must never be produced. Here the answer text is quoted from the knowledge base, but the choice of which entry is still the model's.

**When an agent might be worth it** (arguments, not yet measured here): citizens ask in many languages and in their own words, the official who maintains the answers is not a knowledge-base expert, and nobody wants to keep a topic list in step with what citizens actually ask.

**Open items (still open at the time of writing; see `plans/citizen-qa-plan.md` and `plans/citizen-qa-no-topics-plan.md`)**

1. Scene 18 (evaluation) has not been run against the live instance.
2. The index delay after a write on the full knowledge base is not measured.
3. Quality in languages outside Finnish, English and Swedish is only sampled.
4. A check on 2026-12-04 found only `QA-nnn` documents in `cqa_city_faq` (no `QA-PARK-...`-style documents). How to clear dismiss and promote records from `cqa_store` was not verified.

## 10. After the demo

- Scenes 12, 15 and 17 write to the live knowledge base. Re-running `python wxodemo.py deploy citizen-qa` re-imports the seed. Whether it removes every added document was not verified, so check the knowledge base before the next demo.
- After the CSV and original-question rework, `cqa_city_faq` and `cqa_store` must be removed and imported again (there is no delete API for single documents), because old `.txt` documents and shortened gap names do not mix with the new `.csv` documents and encoded names.
- Scene 12 adds an entry for the fishing permit, so scene 5 no longer shows "no valid answer" until the knowledge base is reset.
- Scenes 10, 11 and 12 write records into `cqa_store` (a promote, a dismiss, a closed gap). The store keeps them, so `U-007` stays in the valid list and `U-006` stays hidden until the store is cleared or the ids are changed. How to clear them was not verified.
