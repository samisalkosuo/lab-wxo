# Citizen QA - Scenario README

Scenario ID: `citizen-qa`  
Status: `soon` (built and checked offline only; not yet deployed or verified scene by scene in a live WXO instance)  
Plan: [`plans/citizen-qa-plan.md`](../../plans/citizen-qa-plan.md)  
Maintainer agent: [`agents/citizen-qa-maintainer`](../citizen-qa-maintainer/README.md)

All content is fictional. The city of Koivuranta, its seed owners, its rules and its prices are demo data.

---

## What This Scenario Shows

A city answers citizens' questions from a knowledge base of **legally valid** answers. Citizens write in any
language; the knowledge base is Finnish. Officials who are not knowledge-base experts keep it up to date by
saying in plain words which question and answer to add, change or retire, and a human approver decides.

**Two independent agents, one shared knowledge base `cqa_city_faq`:**

| Agent | Audience | Does | Does NOT have |
|---|---|---|---|
| `cqa_citizen` | Citizens, any language | Understands the question, finds the matching entry, quotes the Finnish answer with entry id, version and date, offers a human agent when there is no valid answer | Any tool that writes to the knowledge base |
| `cqa_maintainer` | City officials | Lists unanswered questions, finds duplicates and conflicts, drafts the entry, validates it, opens the approval flow | The write tool (only the flow calls it) |

---

## Why an Agent (Not a Script)

Not agentic, and not claimed to be: the format, ids, version chain and the write itself are
deterministic code (`entry.py`, `cqa_validate_entry`, the `cqa_publish_entry` flow).

The agents are justified for the open-ended parts: free text in any language; deciding whether a retrieved
entry asks the *same* question (resident versus company parking permit); asking a clarifying question when two
entries are close; structuring an official's informal request and spotting a duplicate or conflict.

---

## Knowledge Base Design

- One `.txt` document per entry **version**: `QA-<TOPIC>-<nnn>_v<k>.txt`, in [`knowledge/citizen-qa/entries/`](../../knowledge/citizen-qa/entries/).
- Fields: `Tunnus`, `Versio`, `Korvaa`, `Tila` (`voimassa` in force, `kumottu` revoked), `Voimassa alkaen`, `Aihe`,
  `Vastuuhenkilö`, `Kysymys`, `Vastaavat kysymykset`, `Vastaus`, `Lähde`, `Huomautus`.
- **Versioned, never replaced or deleted.** On the instance tested, `PUT` with an existing file name returned
  HTTP 500, `PATCH` replaced the whole document set and `DELETE` rejected every request shape tried. So a change
  is a new version file and retirement is a new version with `Tila: kumottu`. Old versions stay as an audit trail.
- The citizen agent serves only the newest version of an entry. That rule is in its instructions, not in code
  (the search cannot filter on fields). It is the main risk and is checked live.
- Seed: 20 files, 18 entries, 5 topics (PARK, WASTE, DAYCARE, BUILD, LEISURE).

---

## Tools

### Attached to `cqa_citizen`

| Tool | Purpose |
|---|---|
| `cqa_log_unanswered_question` | Logs a question the knowledge base could not answer, as a file name in `cqa_store` (no free text, no digits) |

### Attached to `cqa_maintainer`

| Tool | Purpose |
|---|---|
| `cqa_list_unanswered_questions` | Fixed example questions plus the questions citizens really asked (open ones only) |
| `cqa_validate_entry` | Deterministic check of a draft; shows the exact text that would be stored; writes nothing |
| `cqa_list_kb_entries` | Entry ids and version numbers in the live KB, and the next free id (reads file names only) |

### Flows attached to the agents

| Flow | Attached to | Purpose |
|---|---|---|
| `cqa_publish_entry` | `cqa_maintainer` | Validates, shows the entry to an approver (Approve or Reject), and only on Approve calls the write tool |
| `cqa_request_handoff` | `cqa_citizen` | Confirmation form, then a **simulated** handoff case number |

### Write tools (NOT attached to any agent, flow-only)

| Tool | Called by | Purpose |
|---|---|---|
| `cqa_write_kb_entry` | `cqa_publish_entry` | Writes one new version file to `cqa_city_faq` through the WXO REST API; refuses any version that is not the newest stored plus one |
| `cqa_create_handoff_case` | `cqa_request_handoff` | Mock: returns a case number, delivers nothing; also records the case in `cqa_store` |

---

## One-Time Setup For The Real Write

`cqa_write_kb_entry` and `cqa_list_kb_entries` use a `key_value` connection `cqa_kb_writer`
([`connections/citizen-qa/cqa_kb_writer.yaml`](../../connections/citizen-qa/cqa_kb_writer.yaml), no secrets).
`wxodemo deploy` imports the connection but cannot set credentials. Set them once, in your own shell, with a
WXO API key that may write knowledge bases:

```
orchestrate connections set-credentials -a cqa_kb_writer --env draft -e api_key=<WXO API key> -e url=<WXO service instance URL>
orchestrate connections set-credentials -a cqa_kb_writer --env live  -e api_key=<WXO API key> -e url=<WXO service instance URL>
```

`undeploy` does not remove the connection. Never commit the key.

---

## Mock Data And Limitations

- The unanswered-question list is live: five fixed examples plus the questions citizens asked, stored in the second
  knowledge base `cqa_store`. After importing `cqa_store`, wait until its index is ready before the first citizen question.
- There are **no named users**. Whoever is logged in to WXO and opens the maintainer agent is taken to be an official.
  With a single approver, the person approving can be the person asking, so separation of duties is not shown.
- The human handoff is **simulated**: a case number is returned and nothing is sent to anyone.
- The connection holds a WXO API key. Acceptable for a demo; a real deployment would use a least-privilege key.
- After a write the search index rebuilds; a new entry may not be answerable for a short while. This delay has
  not been measured for the full knowledge base.
- Re-deploying the scenario re-imports the KB from the repo and removes entries added live through the API.
  Whether a re-import succeeds on file names that already exist has not been checked.
- Answer quality in Finnish and in languages outside the test set depends on the agent model; it is checked in
  the live scenes and reported in the plan's verification log, not assumed.
