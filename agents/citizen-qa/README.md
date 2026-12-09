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
| `cqa_maintainer` | City officials | Lists unanswered questions (valid and not-city lists), dismisses or promotes them after chat confirmation, finds duplicates and conflicts, drafts the entry, validates it, opens the approval flow | The FAQ write tool (only the flow calls it) |

---

## Why an Agent (Not a Script)

Not agentic, and not claimed to be: the format, ids, version chain and the write itself are
deterministic code (`entry.py`, `cqa_validate_entry`, the `cqa_publish_entry` flow).

The agents are justified for the open-ended parts: free text in any language; deciding whether a retrieved
entry asks the *same* question (resident versus company parking permit); asking a clarifying question when two
entries are close; structuring an official's informal request and spotting a duplicate or conflict.

---

## Knowledge Base Design

- One `.csv` document per entry **version**: `QA-<nnn>_v<k>.csv`, in [`knowledge/citizen-qa/entries/`](../../knowledge/citizen-qa/entries/).
  There are no topics: entry ids are sequential numbers and the next free id comes from `cqa_list_kb_entries`.
- Format: the platform's recommended CSV layout for Q&A data, one question and answer pair per row. The columns are
  `Question`, `Answer`, `Entry`, `Version`, `Replaces` (`-` when nothing is replaced), `Status` (`voimassa` in force,
  `kumottu` revoked), `Effective`, `Source`, `Owner`. The main question and each similar phrasing (at most 3) are
  separate rows with the same answer and metadata. Question, similar questions, answer and source together may be at
  most 2500 characters.
- **Versioned, never replaced or deleted.** On the instance tested, `PUT` with an existing file name returned
  HTTP 500, `PATCH` replaced the whole document set and `DELETE` rejected every request shape tried. So a change
  is a new version file and retirement is a new version with `Status: kumottu`. Old versions stay as an audit trail.
- The citizen agent serves only the newest version of an entry. That rule is in its instructions, not in code
  (the search cannot filter on fields). It is the main risk and is checked live.
- Seed: 20 files, 18 entries (`QA-001` to `QA-018`); the next free id is `QA-019`.

---

## Tools

### Attached to `cqa_citizen`

| Tool | Purpose |
|---|---|
| `cqa_log_unanswered_question` | Logs a question the knowledge base could not answer, as a file name in `cqa_store`. The citizen's own words (`original_question`, at most 500 characters) are stored encoded in the file name, because file bodies cannot be read back. `category` is `city` (default) or `not_city` (the question is not about city services at all) |

### Attached to `cqa_maintainer`

| Tool | Purpose |
|---|---|
| `cqa_list_unanswered_questions` | Fixed example questions plus the questions citizens really asked (open ones only), each with the full question and, when several wordings were asked, `asked_as`. `category` is `city` (default, the valid list), `not_city` or `all` (both, as separate sections). Dismissed and resolved questions are never shown |
| `cqa_manage_unanswered_question` | `dismiss` hides a question from all lists (block, cancel, invalid, remove and delete are all this one action); `promote` moves a `not_city` question to the valid list. Called after the official confirms in chat, one gap per call. Writes only a bookkeeping record in `cqa_store`, never a FAQ entry |
| `cqa_validate_entry` | Deterministic check of a draft; shows the exact text that would be stored; writes nothing |
| `cqa_list_kb_entries` | All entries in the KB with their question, answer, versions, status, effective date, and the next free id `next_free_entry_id`. Text comes from the built-in seed or from the copy of each published version kept in `cqa_store`; a version with no text has `text_available: false` |
| `cqa_get_kb_entry` | Question, answer, status, effective date, and version history of a specific entry by id (e.g. `QA-001`), with the same `text_available` rule |

**Deliberate exception to "write tools are flow-only":** `cqa_manage_unanswered_question` is attached to the
maintainer and writes without an approval flow. It is limited to `cqa_store` bookkeeping records (`DIS_...` and
`PRO_...` file names) and cannot create, change or delete a FAQ entry. The control is the official's confirmation
in chat. `cqa_store` is append-only, so "delete" means hidden, not physically removed.

### Flows attached to the agents

| Flow | Attached to | Purpose |
|---|---|---|
| `cqa_publish_entry` | `cqa_maintainer` | Validates, shows the entry to an approver (Approve or Reject), and only on Approve calls the write tool |
| `cqa_request_handoff` | `cqa_citizen` | No form: creates a **simulated** handoff case at once and returns its number (the citizen's request or "yes" is the confirmation; a form would block chat UIs that cannot render forms) |

### FAQ write tools (NOT attached to any agent, flow-only)

| Tool | Called by | Purpose |
|---|---|---|
| `cqa_write_kb_entry` | `cqa_publish_entry` | Writes one new version file to `cqa_city_faq` through the WXO REST API; refuses any version that is not the newest stored plus one |
| `cqa_create_handoff_case` | `cqa_request_handoff` | Mock: returns a case number, delivers nothing; also records the case in `cqa_store` |

---

## One-Time Setup For The Real Write

`cqa_write_kb_entry` and `cqa_list_kb_entries` use a `key_value` connection `cqa_kb_writer`
([`connections/citizen-qa/cqa_kb_writer.yaml`](../../connections/citizen-qa/cqa_kb_writer.yaml), no secrets).
`wxodemo deploy` imports the connection but does not set credentials. After the deploy, set them once with one
command. The API key and the instance URL come from your `env.cfg` (`WXO_API_KEY`, `WXO_URL`), so that key must
be allowed to write knowledge bases:

```
python wxodemo.py set-credentials -a cqa_kb_writer
```

It sets `api_key` and `url` on the connection for both `draft` and `live`. Add `--dry-run` to see the commands
without running them (the key is never printed). The same thing by hand:

```
orchestrate connections set-credentials -a cqa_kb_writer --env draft -e api_key=<WXO API key> -e url=<WXO service instance URL>
orchestrate connections set-credentials -a cqa_kb_writer --env live  -e api_key=<WXO API key> -e url=<WXO service instance URL>
```

`undeploy` does not remove the connection. Never commit the key.

---

## Mock Data And Limitations

- The unanswered-question lists are live: five fixed valid examples (`U-001` to `U-005`), two fixed not-city examples
  (`U-006`, `U-007`) plus the questions citizens asked, stored in the second knowledge base `cqa_store`. Older store
  records that carry a topic code are read as `city`. After importing `cqa_store`, wait until its index is ready before
  the first citizen question.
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
