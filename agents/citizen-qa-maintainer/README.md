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

It can also list what citizens ask that the city cannot answer (`cqa_list_unanswered_questions`); when it drafts an entry for one of them, the question is closed when the entry is published.

## Attached tools and flows

`cqa_list_unanswered_questions`, `cqa_validate_entry`, `cqa_list_kb_entries`,
flow `cqa_publish_entry`, knowledge base `cqa_city_faq`.

It has **no write tool**. `cqa_write_kb_entry` is called only by the flow, after Approve.

## Who the official is

There are no named users. Whoever is logged in to watsonx Orchestrate and opens this agent is treated as a city official. Access to the agent is the access control (set in WXO). The control in this repo is the human approver in `cqa_publish_entry`. New entries are owned by 'Koivurannan kaupunki'. The 20 seed entries keep their named owners.

The approval form and its Approve and Reject buttons can only be tested in the WXO chat in the browser.
