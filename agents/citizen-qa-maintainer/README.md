# Citizen QA - Maintainer Agent

Agent: `cqa_maintainer` (city officials of the fictional Koivuranta).  
Scenario README, design, tools and limitations: [`agents/citizen-qa/README.md`](../citizen-qa/README.md).

## What it does

An official says in plain words what to add, change or retire. The agent:

1. searches the knowledge base for duplicates and conflicts,
2. gets the next free entry id or the next version number (`cqa_list_kb_entries`),
3. asks for missing facts (effective date, source) and never invents them,
4. validates the draft (`cqa_validate_entry`) and shows it for the official's go-ahead,
5. opens the approval flow `cqa_publish_entry`; nothing is stored until the approver clicks Approve.

Entry ids are `QA-<nnn>` (no topics); the next free number comes from `cqa_list_kb_entries`. A draft has the question,
at most 3 similar questions (each becomes its own CSV row), the answer and the source, together at most 2500
characters (`TOO_MANY_PARAPHRASES`, `TOO_LONG_IN_TOTAL`). A version listed with `text_available: false` is shown as
having no readable text, never as an empty entry.

It can also list what citizens ask that the city cannot answer (`cqa_list_unanswered_questions`), each with the
citizen's full question and the other wordings asked (`asked_as`). The valid
questions (`city`) and the questions the citizen agent judged not to be about city services (`not_city`) are shown
as two separate tables. Only the valid list is used for drafting; a not-city question must be promoted first. When it
drafts an entry for a listed question, the question is closed when the entry is published.

The official can also say, for example, "dismiss L-A1B2C3" (or block, cancel, invalid, remove, delete: all one
`dismiss` action) or "promote U-006" (or "make valid"). The agent always shows the question, asks for confirmation in
chat, then calls `cqa_manage_unanswered_question` once per gap and reports the result as returned. A dismissed
question is hidden from all lists, not physically deleted.

## Attached tools and flows

`cqa_list_unanswered_questions`, `cqa_manage_unanswered_question`, `cqa_validate_entry`, `cqa_list_kb_entries`, `cqa_get_kb_entry`,
flow `cqa_publish_entry`, knowledge base `cqa_city_faq`.

It has **no FAQ write tool**. `cqa_write_kb_entry` is called only by the flow, after Approve.

**Deliberate exception:** `cqa_manage_unanswered_question` is a write tool attached directly to this agent, with no
approval flow. It only writes bookkeeping records (dismiss or promote) in `cqa_store`, never a FAQ entry, and the agent
calls it only after the official confirms in chat.

## Who the official is

There are no named users. Whoever is logged in to watsonx Orchestrate and opens this agent is treated as a city official. Access to the agent is the access control (set in WXO). The control in this repo is the human approver in `cqa_publish_entry`. New entries are owned by 'Koivurannan kaupunki'. All 20 seed entries have the owner 'Koivurannan kaupunki'.

The approval form and its Approve and Reject buttons can only be tested in the WXO chat in the browser.
