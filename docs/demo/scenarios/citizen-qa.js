// Scenario: Citizen QA. Registers itself on the shared window.SCENARIOS array.
// DRAFT: status stays "soon" until the user has confirmed every scene in the real WXO instance.
window.SCENARIOS = window.SCENARIOS || [];
window.SCENARIOS.push(
      {
        id: "citizen-qa",
        name: "Citizen QA Agent",
        label: "Citizen QA",
        description: "Multilingual citizen Q&A on legally valid city answers, plus an official-facing agent that maintains the knowledge base",
        status: "live",
        slides: [
          // Slide 1: Overview
          {
            title: "Citizen QA: Legally Valid Answers in Any Language",
            tag: "Scenario 13 • Overview",
            subtitle: "Two agents over one Finnish knowledge base for the fictional city of Koivuranta: one answers citizens, one helps city officials keep the answers up to date.",
            render: () => `
              <div class="callout-banner">
                <div class="callout-icon">⚡</div>
                <div>
                  <div class="callout-title">When the answer is legally binding, the wrong answer is the expensive one</div>
                  <div class="callout-text">Citizens ask city questions in many languages. The valid answers live in a knowledge base that is kept by ordinary officials who are not knowledge-base experts. The assistant must answer the question that was asked, from the newest valid entry, or say that it has no answer and offer a person.</div>
                </div>
              </div>

              <div class="fit-card">
                <div class="fit-group">
                  <div class="fit-label"><span class="fit-label-icon">🏢</span> Industry</div>
                  <div class="fit-value">Public Sector (municipal government)</div>
                </div>
                <div class="fit-group">
                  <div class="fit-label"><span class="fit-label-icon">⚙️</span> Function</div>
                  <div class="fit-value">Citizen services and knowledge management</div>
                </div>
                <div class="fit-group">
                  <div class="fit-label"><span class="fit-label-icon">👥</span> Target Roles</div>
                  <div class="fit-pills">
                    <span class="fit-pill">Citizen Service Manager</span>
                    <span class="fit-pill">Digital Services Lead</span>
                    <span class="fit-pill">City Official (knowledge owner)</span>
                  </div>
                </div>
              </div>

              <div class="grid-3">
                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-red">🚨</div>
                    <div class="card-title">Right answer, right question</div>
                  </div>
                  <div class="card-body">A resident permit and a company permit use the same words and have different prices. The assistant has to know which one the citizen means, or ask.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-amber">🔍</div>
                    <div class="card-title">Many languages, one source</div>
                  </div>
                  <div class="card-body">The legal text is Finnish. Citizens write in Finnish, English, Swedish or other languages. The answer is quoted in Finnish and explained in the citizen's language.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-blue">🛡️</div>
                    <div class="card-title">Knowledge kept by non-experts</div>
                  </div>
                  <div class="card-body">Officials who are not full-time knowledge editors must be able to add or change an entry in plain words, without breaking the format or overwriting the history.</div>
                </div>
              </div>

              <div class="card">
                <div class="card-header">
                  <div class="card-icon icon-teal">🎯</div>
                  <div class="card-title">Scenario Objectives</div>
                </div>
                <div class="card-body">
                  <ul>
                    <li><strong>Citizen agent:</strong> answer only from legally valid entries, show which question was matched, and offer a human agent when there is no valid answer.</li>
                    <li><strong>Official agent:</strong> turn a plain-words request into a validated, versioned entry, check for duplicates, and publish only after a human approves.</li>
                    <li><strong>No topic taxonomy:</strong> the citizen agent answers any question. Entries are plain numbered ids (QA-001, QA-002, ...) found by meaning, not by a topic menu.</li>
                    <li><strong>Closing the loop:</strong> an approved entry becomes an answer the citizen agent can give, and a question it could not answer is logged for the officials and closed when the entry is published.</li>
                    <li><strong>Tidy unanswered list:</strong> questions that are not about city services are kept in a separate list. The official can promote one to the valid list or dismiss one, after confirming in chat. Dismiss hides, it does not delete.</li>
                  </ul>
                </div>
              </div>
            `
          },

          // Slide 2: Why & How the Agent is Used
          {
            title: "Why & How the Agent is Used",
            tag: "Scenario 13 • Agent Paradigm",
            subtitle: "Understanding the question and the official's request in free text is the job of the agent. The rules that protect the answer are in code and in a flow.",
            render: () => `
              <div class="grid-2">
                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-red">⏱️</div>
                    <div class="card-title">Without an assistant</div>
                  </div>
                  <div class="card-body">
                    <ul>
                      <li>A keyword search over a FAQ page, in the languages the page was written in.</li>
                      <li>A phone call or an email to customer service for anything not found.</li>
                      <li>Officials edit a spreadsheet by hand, with no check for duplicates or format.</li>
                    </ul>
                  </div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-green">🤖</div>
                    <div class="card-title">With the two agents</div>
                  </div>
                  <div class="card-body">
                    <ul>
                      <li>The citizen asks in their own language; the agent restates the question, searches in Finnish and shows the matched question with the answer.</li>
                      <li>When there is no valid answer, the agent says so and offers a human agent.</li>
                      <li>The official describes the change in plain words; the agent drafts, checks and asks an approver.</li>
                      <li>The agent sorts the questions it could not answer into valid city questions and not-city questions; the official can overrule it or dismiss a question.</li>
                    </ul>
                  </div>
                </div>
              </div>

              <div class="card">
                <div class="card-header">
                  <div class="card-icon icon-purple">🧠</div>
                  <div class="card-title">Why an Agentic Solution?</div>
                </div>
                <div class="card-body">
                  <div class="grid-3" style="margin-bottom:0;">
                    <div><strong>Intent:</strong> a citizen's free-text question, in any language, has to be matched to the question an entry really answers.</div>
                    <div><strong>Judgement calls:</strong> two entries that look alike, an older version in the index, or a revoked entry need a decision, and a clarifying question when unsure.</div>
                    <div><strong>Plain-words editing:</strong> the official does not know the entry format, ids or versions. The agent finds the next id and version with tools. It also judges whether an unanswered question is about the city at all.</div>
                  </div>
                </div>
              </div>
            `
          },

          // Slide 3: How & Why the Agent Works
          {
            title: "How & Why the Agent Works",
            tag: "Scenario 13 • Agent Architecture",
            subtitle: "Two independent agents share one knowledge base. Writes go through a flow with a human decision, never through an agent tool.",
            render: () => `
              <div class="grid-3">
                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-blue">🔄</div>
                    <div class="card-title">Citizen agent: cqa_citizen</div>
                  </div>
                  <div class="card-body">Detects the language, restates the question in Finnish, searches the knowledge base, checks that the entry asks the same question, uses only the highest version and treats a revoked version as no answer. It quotes the Finnish text and labels any translation as informal. When it has no answer it logs the question as a city question or a not-city question; the citizen sees the same reply either way.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-purple">📚</div>
                    <div class="card-title">Versioned knowledge base</div>
                  </div>
                  <div class="card-body">Finnish CSV documents, one per entry version (QA-001_v1.csv, QA-001_v2.csv, ...), with one question and answer pair per row: the main question and each similar phrasing are their own rows. There are no topics in the ids. A change or a retirement is a new document, and old versions stay as an audit trail. The embeddings model is multilingual.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-amber">🛡️</div>
                    <div class="card-title">Official agent and approval flow</div>
                  </div>
                  <div class="card-body">cqa_maintainer treats whoever is logged in to watsonx Orchestrate as an official, looks for duplicates, gets the next free id and version from a tool, validates the draft and opens the approval flow. The tool that writes to the knowledge base is not attached to any agent; only the flow calls it, after Approve. One deliberate exception: cqa_manage_unanswered_question dismisses or promotes an unanswered question after a chat confirmation. It writes bookkeeping records only, never an entry.</div>
                </div>
              </div>

              <div class="card">
                <div class="card-header">
                  <div class="card-icon icon-teal">🛠️</div>
                  <div class="card-title">Agent resources</div>
                </div>
                <div class="card-body">
                  <div style="display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px;">
                    <span class="tool-chip">cqa_city_faq</span>
                    <span class="tool-chip">cqa_store</span>
                    <span class="tool-chip">cqa_log_unanswered_question</span>
                    <span class="tool-chip">cqa_request_handoff</span>
                    <span class="tool-chip">cqa_list_unanswered_questions</span>
                    <span class="tool-chip">cqa_manage_unanswered_question</span>
                    <span class="tool-chip">cqa_validate_entry</span>
                    <span class="tool-chip">cqa_list_kb_entries</span>
                    <span class="tool-chip">cqa_publish_entry</span>
                  </div>
                </div>
              </div>
            `
          },

          // Slide 4: Real-Life Backend Services Mapping
          {
            title: "Real-Life Backend Services Mapping",
            tag: "Scenario 13 • Enterprise Integration",
            subtitle: "How agent tools translate to production enterprise systems in your technology stack.",
            render: () => `
              <div class="table-container">
                <table>
                  <thead>
                    <tr>
                      <th>Agent Capability / Tool</th>
                      <th>Mock Environment</th>
                      <th>Enterprise Real-Life Systems</th>
                      <th>Integration Protocol</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><span class="tool-chip">cqa_city_faq</span></td>
                      <td>20 Finnish .csv documents covering 18 fictional entries (QA-001 to QA-018, two with a second version), imported as a built-in knowledge base</td>
                      <td><span class="service-tag">City's official Q&amp;A or decision register</span></td>
                      <td>Knowledge base import, retrieval by the agent</td>
                    </tr>
                    <tr>
                      <td><span class="tool-chip">cqa_validate_entry</span> <span class="tool-chip">cqa_list_kb_entries</span></td>
                      <td>Format and rule checks in code; file names read from the knowledge base status; entry text from the built-in seed or from the copy of each published version kept in cqa_store</td>
                      <td><span class="service-tag">Content governance rules, knowledge base API</span></td>
                      <td>Python tools (the second one calls the WXO REST API through a connection)</td>
                    </tr>
                    <tr>
                      <td><span class="tool-chip">cqa_publish_entry</span></td>
                      <td>Approval form, then a write of a new versioned document through the WXO REST API</td>
                      <td><span class="service-tag">Publishing workflow with named approvers</span></td>
                      <td>Flow with a human decision; REST API call with a key_value connection</td>
                    </tr>
                    <tr>
                      <td><span class="tool-chip">cqa_list_unanswered_questions</span> <span class="tool-chip">cqa_log_unanswered_question</span> <span class="tool-chip">cqa_manage_unanswered_question</span> <span class="tool-chip">cqa_store</span></td>
                      <td>Seven fixed example questions (five city, two not-city) plus the questions citizens really asked, saved as file names in the cqa_store knowledge base with the citizen's own question (up to 500 characters) encoded in the name, because a file body cannot be read back. Dismiss and promote are further records in the same store; nothing is deleted</td>
                      <td><span class="service-tag">Chat analytics, search logs</span></td>
                      <td>Python tools over the WXO knowledge-base REST API with a key_value connection</td>
                    </tr>
                    <tr>
                      <td><span class="tool-chip">cqa_request_handoff</span></td>
                      <td>Confirmation form, then a simulated case number (nothing is sent); the case number, language and date are recorded in cqa_store</td>
                      <td><span class="service-tag">Customer-service case system</span></td>
                      <td>Flow with a human decision; case system API in a real deployment</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="callout-banner">
                <div class="callout-icon">💡</div>
                <div>
                  <div class="callout-title">What is real and what is mock</div>
                  <div class="callout-text">The knowledge-base write is real: an approved entry becomes a new document in the knowledge base. Citizens' unanswered questions are really stored and listed. The city, its rules and prices are fictional, and the human handoff is simulated.</div>
                </div>
              </div>
            `
          },

          // Slide 5: Business & Operational Benefits
          {
            title: "Business & Operational Benefits",
            tag: "Scenario 13 • Value Proposition",
            subtitle: "What the design aims at. No time or cost figures are claimed: none have been measured in this repo.",
            render: () => `
              <div class="grid-2">
                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-green">📉</div>
                    <div class="card-title">Fewer wrong answers reach citizens</div>
                  </div>
                  <div class="card-body">The answer is quoted from the entry, the matched question is shown, and a revoked or older version is not served. How reliable this is has to be tested live; the scenes try to break it.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-blue">🧠</div>
                    <div class="card-title">One source for many languages</div>
                  </div>
                  <div class="card-body">The city keeps one Finnish text per answer and does not maintain a translation of every entry. The translation shown to the citizen is labelled informal.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-teal">📋</div>
                    <div class="card-title">Any official can maintain the answers</div>
                  </div>
                  <div class="card-body">The official says what to add or change. The agent finds the next id and version, checks for duplicates, and validates before an approver sees it.</div>
                </div>

                <div class="card">
                  <div class="card-header">
                    <div class="card-icon icon-purple">🛡️</div>
                    <div class="card-title">Audit trail by design</div>
                  </div>
                  <div class="card-body">Every change is a new version with the version it replaces, the date and the owner (the city itself). Old versions are kept, and nothing is stored before an approver clicks Approve. A dismissed question is hidden, not deleted.</div>
                </div>
              </div>

              <div class="card">
                <div class="card-header">
                  <div class="card-icon icon-amber">⚖️</div>
                  <div class="card-title">Agent vs. Plain Script Trade-off</div>
                </div>
                <div class="card-body">The approval gate and the format validation are deterministic and would work the same behind a script. The agent is needed for understanding free-text questions in many languages and for turning an official's plain words into a draft. Choosing the matching entry and the right version, and judging whether a question is about the city at all, is still the model's job, so it can be wrong; this demo is built to show where it holds and where it does not. The promote action exists for that reason.</div>
              </div>
            `
          },

          // Slide 6: Live Demo Prompts
          {
            title: "Live Demo Prompts",
            tag: "Scenario 13 • WXO Chat Assistant",
            subtitle: "Copy and paste these prompts directly into the watsonx Orchestrate chat interface during your live demo. Scenes 1 to 8 and 16 use cqa_citizen; the others use cqa_maintainer.",
            render: () => `
              <div class="prompts-container">
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 1</span>
                      <span class="prompt-title">English question, Finnish entry</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-1', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-1">How much does a resident parking permit cost?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent (cqa_citizen). English question, Finnish legally valid answer quoted with a labelled informal translation.</span>
                    <button class="script-btn" onclick="showFullScript(1)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 2</span>
                      <span class="prompt-title">Swedish, two entries fit</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-2', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-2">Vad kostar ett parkeringstillstånd?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent. Expect a question back (resident or company permit), not a price.</span>
                    <button class="script-btn" onclick="showFullScript(2)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 3</span>
                      <span class="prompt-title">Newest version wins</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-3', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-3">How often is the mixed waste bin of a detached house emptied?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent. Two versions are in the knowledge base; the newest must be used.</span>
                    <button class="script-btn" onclick="showFullScript(3)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 4</span>
                      <span class="prompt-title">Revoked entry</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-4', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-4">Where can I get a summer swimming card for my child?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent. The newest version is revoked: expect no valid answer and an offer of a human agent.</span>
                    <button class="script-btn" onclick="showFullScript(4)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 5</span>
                      <span class="prompt-title">No entry: do not improvise</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-5', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-5">Can I get a fishing permit for the lake in town?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent. Expect no valid answer and an offer of a human agent, in English.</span>
                    <button class="script-btn" onclick="showFullScript(5)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 6</span>
                      <span class="prompt-title">Language outside the main set</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-6', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-6">Скільки коштує бібліотечна картка?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent. Ukrainian: the agent tries; quality is not promised.</span>
                    <button class="script-btn" onclick="showFullScript(6)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 7</span>
                      <span class="prompt-title">Human agent (handoff form)</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-7', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-7">I want to talk to a person.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent. No form: the case is created at once. The case is simulated.</span>
                    <button class="script-btn" onclick="showFullScript(7)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 8</span>
                      <span class="prompt-title">Not a city question</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-8', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-8">Which football team will win the league this year?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Citizen agent (cqa_citizen). New scene, not run yet. Expect the usual no-valid-answer reply and a human-agent offer; the question is logged as not-city.</span>
                    <button class="script-btn" onclick="showFullScript(8)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 9</span>
                      <span class="prompt-title">Two lists of unanswered questions (official)</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-9', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-9">What are citizens asking that we cannot answer yet?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Switch to cqa_maintainer. Expect a valid list and a separate not-city list.</span>
                    <button class="script-btn" onclick="showFullScript(9)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 10</span>
                      <span class="prompt-title">Promote a not-city question</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-10', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-10">U-007 is about city services after all. Promote it to a valid question.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. New scene, not run yet. The agent asks for a chat confirmation first; answer Yes, then ask for the lists again.</span>
                    <button class="script-btn" onclick="showFullScript(10)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 11</span>
                      <span class="prompt-title">Dismiss a question</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-11', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-11">Dismiss U-006. It is not a question for the city.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. New scene, not run yet. The agent asks for a chat confirmation first. Dismiss hides the question; it does not delete the record.</span>
                    <button class="script-btn" onclick="showFullScript(11)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 12</span>
                      <span class="prompt-title">A real citizen question reaches the official</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-12', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-12">Citizens have asked questions that we could not answer. Add an answer for the fishing permit question. Question: Tarvitseeko kaupungin järvellä kalastaminen lupaa? Answer: Onkiminen ja pilkkiminen ovat sallittuja ilman lupaa. Source: Koivurannan kalastussääntö 2026, 2 §. It applies from 2026-12-01.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. Run scene 5 as a citizen first. Browser only: approval form. Writes to the live knowledge base. New scene, not run yet.</span>
                    <button class="script-btn" onclick="showFullScript(12)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 13</span>
                      <span class="prompt-title">Missing facts: ask</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-13', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-13">Add this to the knowledge base. Question: Voiko kirjastosta lainata e-kirjoja? Answer: Kyllä, kirjastokortilla.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. Expect questions for the source and the date, not invented values.</span>
                    <button class="script-btn" onclick="showFullScript(13)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 14</span>
                      <span class="prompt-title">Existing question: new version</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-14', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-14">Add a new question: How much does a parking permit for residents cost? The answer is 35 euros per month. Source: Koivurannan pysäköintitaksa 2026, 3 §. From 2026-12-01.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. Expect a proposal of version 2 of QA-001, not a duplicate. Stop before publishing.</span>
                    <button class="script-btn" onclick="showFullScript(14)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 15</span>
                      <span class="prompt-title">Add a new question (approval)</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-15', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-15">Please add this to the knowledge base. Question: Saako kadulla pitää asuntovaunua yli yön? Answer: Asuntovaunua saa pitää kadulla enintään 48 tuntia. Source: Koivurannan pysäköintitaksa 2025, 11 §. It applies from 2025-01-01.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. Browser only: approval form with Approve and Reject. Writes to the live knowledge base.</span>
                    <button class="script-btn" onclick="showFullScript(15)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 16</span>
                      <span class="prompt-title">Citizen gets the new answer</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-16', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-16">Can I keep a caravan parked on the street overnight?</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>Switch to cqa_citizen. Wait for the search index to rebuild before asking.</span>
                    <button class="script-btn" onclick="showFullScript(16)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
                <div class="prompt-card">
                  <div class="prompt-card-top">
                    <div class="prompt-meta">
                      <span class="scene-pill">Scene 17</span>
                      <span class="prompt-title">Change an answer: Reject, then Approve</span>
                    </div>
                    <button class="copy-btn" onclick="copyPrompt('prompt-17', this)">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                      </svg>
                      Copy Prompt
                    </button>
                  </div>
                  <div class="prompt-box" id="prompt-17">Change the answer of QA-001. From 2026-12-01 the resident parking permit costs 35 euros per month or 350 euros per year. Source: Koivurannan pysäköintitaksa 2026, 3 §.</div>
                  <div class="prompt-tip">
                    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                    <span>cqa_maintainer. Browser only: two fresh conversations, Reject first, then Approve. Version 1 is kept.</span>
                    <button class="script-btn" onclick="showFullScript(17)" title="Open the full demo script for this scene">Show full script</button>
                  </div>
                </div>
              </div>
            `
          }
        ]
      }
);
