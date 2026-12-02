# Citizen QA - Maintainer Agent

Agent: `cqa_maintainer` (city officials of the fictional Koivuranta).  
Scenario README, design, tools and limitations: [`agents/citizen-qa/README.md`](../citizen-qa/README.md).

## What it does

An official says in plain words what to add, change or retire. The agent:

1. checks the official may edit the topic (`cqa_check_official_authority`),
2. searches the knowledge base for duplicates and conflicts,
3. gets the next free entry id or the next version number (`cqa_list_kb_entries`),
4. asks for missing facts (owner, effective date, source) and never invents them,
5. validates the draft (`cqa_validate_entry`) and shows it for the official's go-ahead,
6. opens the approval flow `cqa_publish_entry`; nothing is stored until the approver clicks Approve.

It can also list what citizens ask that the city cannot answer (`cqa_list_unanswered_questions`).

## Attached tools and flows

`cqa_check_official_authority`, `cqa_list_unanswered_questions`, `cqa_validate_entry`, `cqa_list_kb_entries`,
flow `cqa_publish_entry`, knowledge base `cqa_city_faq`.

It has **no write tool**. `cqa_write_kb_entry` is called only by the flow, after Approve.

## Demo officials (fictional)

| Id | Name | May edit |
|---|---|---|
| O-101 | Aino Virtanen | PARK |
| O-102 | Mikko Laine | WASTE |
| O-103 | Helena Koskinen | DAYCARE |
| O-104 | Jukka Heikkinen | BUILD |
| O-105 | Sari Niemi | LEISURE |
| O-106 | Timo Lehtonen | LEISURE, WASTE |

The approval form and its Approve and Reject buttons can only be tested in the WXO chat in the browser.
