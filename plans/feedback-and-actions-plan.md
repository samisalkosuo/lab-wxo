# Plan: Message Actions Toolbar (Thumbs Up / Down Feedback & Bottom Copy Button with WXO Sync)

## Top-Level Overview
Update the chat message UI and backend in `apps/agent-chat` to match the requested design and sync feedback to the actual WXO instance:
1. Move the **Copy button** from the top message header (`.message__meta`) to a bottom action toolbar below the assistant response text bubble.
2. Add **Thumbs Up** and **Thumbs Down** feedback buttons in the bottom action toolbar alongside the copy button for assistant messages.
3. Keep the feedback interaction clean and direct: single-click toggle for thumbs up/down, without additional popups/dialogs.
4. Capture `message_id` during SSE streaming in `ChatStreamParser` and emit it to the browser.
5. Implement `POST /api/feedback` on the FastAPI backend, which forwards the rating to the actual WXO instance via `PATCH /v1/threads/{thread_id}/messages/{message_id}` so feedback is recorded in WXO.

---

## Sub-Tasks

### Sub-Task 1: Add Feedback and Copy Action Toolbar to Assistant Messages
- **Intent**: Refactor `apps/agent-chat/web/app.js` and `styles.css` so that assistant messages render an action toolbar at the bottom left containing Thumbs Up, Thumbs Down, and Copy buttons.
- **Expected Outcomes**:
  - Assistant messages display the action bar below the bubble: `[ 👍 ] [ 👎 ] [ 📋 ]`.
  - Copy button is removed from the top header of assistant messages and placed in the bottom bar.
  - User messages retain their copy button in the header (or as appropriate).
  - Clicking Thumbs Up activates the positive rating; clicking Thumbs Down activates the negative rating; clicking the active one deselects it.
  - Carbon Design System 32px SVG icon paths are used for thumbs-up, thumbs-down, and copy.
  - On thumb click, client calls `POST /api/feedback` with `{ session_id, message_id, is_positive }`.
- **Todo List**:
  - [ ] Add Carbon SVG path definitions for `thumbsUp` and `thumbsDown` in `ICON_PATHS` within `apps/agent-chat/web/app.js`.
  - [ ] Build `buildActionToolbar(role, getText, messageId)` in `apps/agent-chat/web/app.js` to create the action bar for assistant messages.
  - [ ] Update `buildMessage()` and streaming message handler to store `messageId` and append the action bar below the message bubble for assistant responses.
  - [ ] Style `.message__actions`, `.message__action-btn`, `.message__action-btn--active` in `apps/agent-chat/web/styles.css` matching Carbon tokens and hover/focus states.
- **Relevant Context**: `apps/agent-chat/web/app.js:428-515`, `apps/agent-chat/web/styles.css:478-547`
- **Status**: `[x] done`

---

### Sub-Task 2: i18n Localization for Feedback and Copy Actions
- **Intent**: Ensure all new buttons and tooltips/aria-labels have localized text in `en.properties`, `fi.properties`, and `sv.properties` to pass the i18n test suite.
- **Expected Outcomes**:
  - Keys added symmetrically to `en.properties`, `fi.properties`, and `sv.properties`:
    - `feedback.thumbs_up` (e.g. "Good response" / "Hyvä vastaus" / "Bra svar")
    - `feedback.thumbs_down` (e.g. "Bad response" / "Huono vastaus" / "Dåligt svar")
    - `announce.feedback_positive`, `announce.feedback_negative`, `announce.feedback_cleared`
  - `tests/test_agent_chat_i18n.py` passes with zero discrepancies.
- **Todo List**:
  - [x] Add keys to `apps/agent-chat/web/i18n/en.properties`.
  - [x] Add keys to `apps/agent-chat/web/i18n/fi.properties`.
  - [x] Add keys to `apps/agent-chat/web/i18n/sv.properties`.
- **Relevant Context**: `apps/agent-chat/web/i18n/*.properties`, `tests/test_agent_chat_i18n.py`
- **Status**: `[x] done`

---

### Sub-Task 3: Backend WXO Feedback Sync & `POST /api/feedback` Endpoint
- **Intent**: Forward feedback ratings from `apps/agent-chat` to the actual WXO instance via WXO's `PATCH /v1/threads/{thread_id}/messages/{message_id}` API.
- **Expected Outcomes**:
  - `ChatStreamParser` extracts `message_id` from chunk JSON (`id` field) and includes it in `event: done` (`data: {"session_id": "...", "message_id": "..."}`).
  - `OrchestrateClient` has a `patch_message_feedback(thread_id, message_id, is_positive)` method that sends `PATCH /v1/threads/{thread_id}/messages/{message_id}` with `message_state`.
  - `POST /api/feedback` endpoint in `apps/agent-chat/agent_chat/server.py` validates input and calls `patch_message_feedback`.
- **Todo List**:
  - [x] Update `ChatStreamParser` in `apps/agent-chat/agent_chat/stream.py` to capture `message_id` and include it in `done` event.
  - [x] Add `patch_message_feedback()` in `apps/agent-chat/agent_chat/orchestrate.py`.
  - [x] Add `FeedbackRequestBody` model and `@app.post("/api/feedback")` endpoint in `apps/agent-chat/agent_chat/server.py`.
- **Relevant Context**: `apps/agent-chat/agent_chat/orchestrate.py`, `apps/agent-chat/agent_chat/server.py:112-198`, `apps/agent-chat/agent_chat/stream.py`
- **Status**: `[x] done`

---

### Sub-Task 4: Validation and Tests
- **Intent**: Verify that all unit tests, endpoint tests, and i18n consistency tests pass without errors.
- **Expected Outcomes**:
  - `pytest tests/test_agent_chat_*.py` succeeds.
  - Unit tests verify `POST /api/feedback` error handling, valid forwarding, and stream `message_id` emission.
  - UI visual layout matches the screenshot structure.
- **Todo List**:
  - [x] Update `tests/test_agent_chat_stream.py` for `message_id` in done event.
  - [x] Add test cases in `tests/test_agent_chat_endpoints.py` for `/api/feedback`.
  - [x] Run `pytest tests/test_agent_chat_*.py`.
- **Status**: `[x] done`
