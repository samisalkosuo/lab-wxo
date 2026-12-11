# Plan: Traffic Generator — Automatic Thumbs Up/Down Feedback

## Top-Level Overview
`traffic-gen/app.py` sends one run per window to a random agent as a random user, then polls until
the run is terminal. Goal: after a **completed** run, send a thumbs up/down rating to the agent's
response for a share of runs, so the feedback numbers move in the WXO dashboard. The rating does
not need to be real, but it should not be uniform noise either: the positive rate varies per agent.

Decisions (confirmed with user):
- Global feedback rate: **35%** of completed runs (env var `FEEDBACK_RATE_PERCENT`).
- Positive rate per agent from a new `traffic-gen/feedback.yaml`, with a `default` for unlisted agents.
- No slow-run or adversarial-prompt adjustments.
- Feedback is **on by default**; `FEEDBACK_ENABLED=false` turns it off.
- Stdlib only (the app has no third-party dependencies).

Mechanism (reuse, do not reinvent): [`OrchestrateClient.patch_message_feedback()`](../apps/agent-chat/agent_chat/orchestrate.py)
PATCHes `/v1/orchestrate/threads/{thread_id}/messages/{message_id}` with
`message_state.content["1"].feedback.is_positive`. `POST /v1/orchestrate/runs` returns
`thread_id`, `run_id`, `task_id`, `message_id` (OpenAPI `AssistantRunResponse`); app.py currently
reads only `run_id`.

Non-goals: scheduling logic, prompts, agent discovery, `wxodemo` CLI, feedback on fire-and-forget
(flow-triggering) runs, feedback comments or categories.

Key risk: WXO docs say feedback is stored by WXO but document no public REST endpoint for it, and
nothing in the repo proves the PATCH shows in the Home dashboard. Sub-task 1 verifies this first.

Suggested defaults for `feedback.yaml` (demo-tuning values, not IBM benchmarks; percent positive):

| Agent | Positive % |
|---|---|
| `default` (unlisted, incl. scenario agents) | 75 |
| `hello_world` | 90 |
| `document_classifier` | 85 |
| `information_redactor` | 80 |
| `metadata_extractor` | 75 |
| `priority_assessor` | 70 |
| `translator` | 85 |
| `travel_rules_qa` | 75 |

Expected overall: about 35% of completed runs rated, about 78% of those positive.

---

## Sub-Tasks

### Sub-Task 1: Verify the feedback mechanism against the live WXO instance
- **Intent**: Confirm a PATCH sent with the same user token as the run is accepted and changes the
  Home dashboard Feedback numbers, before coding against an assumption.
- **Expected Outcomes**:
  - Known which `message_id` identifies the assistant response (the run response `message_id`,
    or the last assistant message from the thread list).
  - Known correct path prefix (`/v1/orchestrate/threads/...` as in agent-chat vs `/v1/threads/...` in the OpenAPI docs).
  - Known that the rating appears in the dashboard (and for the `live` environment, per the live-environment plan).
  - Known whether the content key `"1"` in the payload is stable for these agents' responses.
- **Todo List**:
  - [x] Run one agent through `traffic-gen` style call (live environment) and capture the run response keys.
  - [x] PATCH a thumbs-up and a thumbs-down using the recorded payload shape; API acceptance and read-back verified.
  - [ ] **Manual (user)**: check the Home dashboard Feedback numbers (see "Manual dashboard check" below).
  - [x] Record findings in this plan under Sub-Task 2 context; stop and reassess if nothing shows in the dashboard.
- **Relevant Context**: [`apps/agent-chat/agent_chat/orchestrate.py:104-164`](../apps/agent-chat/agent_chat/orchestrate.py),
  [`plans/feedback-and-actions-plan.md`](feedback-and-actions-plan.md),
  [`plans/traffic-gen-live-environment-plan.md`](traffic-gen-live-environment-plan.md),
  `traffic-gen/app.py` `send_prompt()` (line 515).
- **Status**: `[x] done - PATCH is the same call agent-chat uses, and agent-chat feedback is visible in the dashboard (only with the environment filter set to "all environments"; feedback is not tied to live/draft). See "Dashboard check result".`

#### Findings (verified 2026-12-11, instance `techzone1`, EU-DE, agent `hello_world`, `live` environment)
Method: a throwaway stdlib probe reused `traffic-gen/app.py` `Api`/`TokenManager` (same token type and
headers as a traffic-gen run, key from `env.cfg`), then was deleted. Two runs, one rated up and one down.

| Question | Result |
|---|---|
| Path prefix | `/v1/orchestrate/threads/{thread_id}/messages[/{message_id}]` works (as in agent-chat). `/v1/threads/...` (OpenAPI docs) returns **404** on this instance. |
| PATCH accepted with the run's user token | **Yes**: HTTP 200, empty `{}` body, no extra headers needed. |
| Persisted | **Yes**: re-reading `GET .../messages` shows `message_state.content["1"].feedback.is_positive` = `true` / `false` as sent. |
| `message_id` source | The run response `message_id` is the **user** message, not the answer. The thread list (`role: "user"` then `role: "assistant"`, in order) has the assistant message id. **Use the last `role == "assistant"` message of the thread.** |
| Payload content key | The assistant message `content` is `[{"response_type":"text","id":"1","text":...}]`; key `"1"` equals that content item's `id`. Only checked for `hello_world`; other agents (documents, tools, multi-part answers) not tested. |
| Run response keys | `a2a_task_id, a2a_task_status, message_id, run_id, task_id, thread_id, trace_id` (all present; `thread_id` is available for the PATCH). |
| Polling | Both runs reached `completed` within one 5 s poll; the run status object also has `thread_id`. |
| Dashboard effect | **Not verifiable programmatically** (no dashboard/analytics API tried or documented). Needs the manual check below. |

Side effect to know about: PATCHing the run response `message_id` also succeeded and stored feedback on the
**user** message. Only the assistant message should be rated in traffic-gen; do not PATCH the user message
(it would double-count or pollute if the dashboard counts per message).

Two test threads now carry feedback on `hello_world` (`live`): thread `a342349c-e2c3-4667-b4b6-f3a9a6b41d43` (thumbs up) and
`08a630bb-2da1-4a41-a965-55b094b1cbdb` (thumbs down). Each has feedback on both its user and assistant message.

#### Manual dashboard check (user)
1. Open watsonx Orchestrate (`techzone1`, EU-DE) > **Home** dashboard, agent `hello_world`, environment **live**, time range covering 2026-12-11 (today, UTC).
2. Look at the **Feedback** tile/section: expect thumbs-up count +1 and thumbs-down count +1 compared with before (feedback may take a few minutes to aggregate).
3. Optionally open the two threads above in the Chat history/Analyze view and confirm the thumbs icon state on the assistant reply.
4. Tell me: (a) counts moved, and by how much (1 each, or 2 each because the user message was also rated), and (b) whether it appears for `live` only or also for `draft`.
If nothing moves, stop and reassess before Sub-Task 2 (the PATCH works but may feed a different store than the dashboard).

#### Dashboard check result (user, 2026-12-11) - final root cause
Two checks, in order:
1. Feedback from agent-chat showed only under the "all environments" filter. Feedback from traffic-gen did not show
   under any filter, although the PATCH was identical and the stored `message_state` was the same.
2. The only difference found between the two answer messages was `trace_id`: messages created through
   `POST /v1/orchestrate/{agent_id}/chat/completions` (agent-chat) have one; messages created through the plain run API
   `POST /v1/orchestrate/runs` (traffic-gen) have `trace_id = None`. Runs started through
   `POST /v1/orchestrate/runs/stream` with `environment_id` = the agent's `live` environment also save a `trace_id`.
   The user rated two such `hello_world` runs by PATCH and saw 1 thumbs up and 1 thumbs down under **Live agents only**.

Conclusion (verified on the instance, reasoning about the trace is an inference from that result):
- The Home dashboard counts feedback only for answers that have a trace, and attributes it to `live` only when the run
  was started with the live `environment_id`. `chat/completions` has no environment setting (the request schema has
  only `messages`, `additional_parameters`, `context`, `stream`), so agent-chat feedback was never "live".
- Fix: both apps start runs with `POST /v1/orchestrate/runs/stream` + live `environment_id` (see Sub-Task 5).
---

### Sub-Task 2: Add feedback configuration and decision logic to `traffic-gen`
- **Intent**: Decide, per completed run, whether to rate it and with which polarity.
- **Expected Outcomes**:
  - New `traffic-gen/feedback.yaml` with flat `agent: percent` entries plus `default`.
  - A loader in `app.py` using the same flat-YAML approach as `_load_standalone_prompts()`; missing
    file means the `default` of 75 is used and a warning is logged.
  - Env vars read in `main()`: `FEEDBACK_ENABLED` (default true), `FEEDBACK_RATE_PERCENT` (default 35).
  - A small pure function that, given agent name, returns None (no feedback), True or False; easy to unit test with a seeded `random`.
  - Startup log lines show feedback status, rate and per-agent positive rates.
- **Todo List**:
  - [ ] Create `traffic-gen/feedback.yaml` with the values above and short comments.
  - [ ] Add loader and decision function in `app.py`; validate values are 0-100, warn and ignore bad entries.
  - [ ] Read the two env vars in `main()`; update the module docstring env var list.
  - [ ] Log the feedback configuration at startup next to the existing config lines.
- **Relevant Context**: `traffic-gen/app.py` (`_load_standalone_prompts`, `main`, module docstring),
  `traffic-gen/prompts.yaml` (agent key naming).
  **Sub-Task 1 findings that shape this and Sub-Task 3** (see "Findings" above): use the
  `/v1/orchestrate/threads/...` prefix; the run response `message_id` is the user message, so resolve the
  **last `role == "assistant"` message** via `GET /v1/orchestrate/threads/{thread_id}/messages` and PATCH only that;
  payload `{"message_state":{"content":{"1":{"feedback":{"is_positive":<bool>}}}}}`, preferring the key from the
  assistant message's first `content[].id` and falling back to `"1"`; PATCH returns `{}` on success.
  `thread_id` comes from the run response. This replaces the plan's earlier assumption that the run `message_id` is the rated message.
- **Status**: `[x] done`

---

### Sub-Task 3: Send feedback after a completed run
- **Intent**: Wire the decision into `send_prompt()` and PATCH the rating with the run's own user.
- **Expected Outcomes**:
  - `send_prompt()` keeps `thread_id` / `message_id` from the run response.
  - When status is `completed` and the decision is not None, the rating is PATCHed using the same
    `Api` instance (same user) as the run, so the dashboard attributes it to that user.
  - Failures to send feedback are logged and never raise or affect the scheduler loop.
  - The existing log line gains a short suffix such as `+thumbs-up` / `+thumbs-down`.
  - Fire-and-forget runs, failed, cancelled and timed-out runs get no feedback.
- **Todo List**:
  - [ ] Capture `thread_id` and `message_id` from the run response.
  - [ ] Add a `send_feedback()` helper (PATCH payload and message-resolution fallback as confirmed in Sub-Task 1).
  - [ ] Call it only on `completed`; pass the flag/config into `send_prompt()` with minimal signature change.
  - [ ] Extend the log line.
- **Relevant Context**: `traffic-gen/app.py` `send_prompt()` (lines 515-559) and main loop (lines 678-693);
  `Api.request()` for retry/401 handling.
- **Status**: `[x] done`

---

### Sub-Task 4: Packaging, docs and tests
- **Intent**: Make the feature shippable and documented.
- **Expected Outcomes**:
  - `traffic-gen/Dockerfile` copies `feedback.yaml` to `/app/feedback.yaml` (same as `prompts.yaml`); the loader finds it both locally and in the container.
  - `traffic-gen/README.md` documents `FEEDBACK_ENABLED`, `FEEDBACK_RATE_PERCENT`, `feedback.yaml` format and the "feedback is synthetic" note.
  - Unit test for the decision function (rate 0, rate 100, per-agent and default positive rate with seeded `random`) and for the YAML loader, placed with the existing tests under `tests/`.
- **Todo List**:
  - [ ] Add the `COPY traffic-gen/feedback.yaml /app/feedback.yaml` line to the Dockerfile.
  - [ ] Update the README env var table and add a short Feedback section.
  - [ ] Add tests; check how existing tests import `traffic-gen/app.py` (if none do, keep the test minimal or skip).
  - [ ] Run `pytest` for the new tests and a short local run with `CALL_INTERVAL_MINUTES=1` to confirm log output.
- **Relevant Context**: `traffic-gen/Dockerfile` lines 34-47, `traffic-gen/README.md`, `tests/`.
- **Status**: `[x] done (feedback.yaml, Dockerfile COPY, README section, 9 new tests in tests/test_traffic_app.py; full suite 1035 passed). Remaining: rebuild the image (python wxodemo.py traffic redeploy) and check the dashboard with the environment filter set to all environments.`

---

### Sub-Task 5: Use the run stream with the live environment (traffic-gen and agent-chat)
- **Intent**: Make feedback from both apps appear in the Home dashboard under "Live agents only".
- **Expected Outcomes**:
  - traffic-gen non-flow runs use `Api.stream()` on `POST /v1/orchestrate/runs/stream?stream_timeout=...`
    with `environment_id`; the run outcome comes from the `run.*` events; no status polling. Flow-triggering agents keep
    the fire-and-forget `POST /v1/orchestrate/runs`.
  - agent-chat `iter_orchestrate_stream()` uses the same endpoint with `environment_id` (the agent's `live` environment
    from the agent catalog, `AgentInfo.live_environment_id`; none means draft) and continues threads with `thread_id` in the body.
  - `ChatStreamParser` reads `message.delta` events and takes the answer's message ID from `message.created`
    (`data.message_id`), because the top-level `id` of a run-stream event is only the stream position.
- **Todo List**:
  - [x] traffic-gen: `Api.stream()`, `send_prompt()` rewrite, `RUN_END_EVENTS`; tests in `tests/test_traffic_app.py`.
  - [x] agent-chat: `AgentInfo.live_environment_id`, `iter_orchestrate_stream(environment_id=...)`, parser changes, server passes the environment; tests.
  - [x] README updates for both apps.
  - [x] Verified on the instance: traffic-gen `send_prompt` rated 1 up / 1 down on `hello_world` live; agent-chat streamed two turns on one thread in live, got the answer message ID and rated it. Full test suite passes (1051).
  - [ ] User check: Home dashboard, "Live agents only", feedback from both apps visible (rebuild the traffic-gen image: `python wxodemo.py traffic redeploy`; restart agent-chat).
- **Relevant Context**: `traffic-gen/app.py` (`Api.stream`, `send_prompt`), `apps/agent-chat/agent_chat/stream.py`,
  `orchestrate.py` (`AgentInfo`, `_live_environment_id`), `server.py` (`chat`).
- **Status**: `[x] done, awaiting the dashboard check by the user`