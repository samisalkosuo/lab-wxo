# Citizen chat internationalization (i18n) plan

## Overview

**Goal:** the citizen chat UI ([`web/`](web/)) can be shown in English, Finnish or Swedish. A
language dropdown in the upper right corner of the header switches the whole UI at once.
Translations live in per-language `.properties` files so they can be edited later without touching
code. All existing UI text is translated into Finnish and Swedish as part of this work.

**Scope**
- In: everything the browser renders from `index.html` and `app.js`, `<html lang>`, the
  document title, time formatting, screen-reader announcements, and the language dropdown itself.
- In (decided with the user): the three server texts a citizen can actually see are translated
  by sending stable codes instead of English text: `FORM_FALLBACK_TEXT` and `RESET_NOTICE_TEXT`
  in `citizen_chat/stream.py`, and the generic stream error in `citizen_chat/server.py`
  (`"An error occurred while processing your request."`). The English text stays in the event
  as a fallback.
- Out (decided with the user): the other server `detail` messages (429 "Too many requests", 400
  validation messages). The browser already shows its own translated alerts for 429, and the 400
  cases are blocked in the browser first. Whether the *agent* answers in the selected language is
  also out of scope (the `citizen-qa` scenario already says it serves "any language").

**Approach** (keeps the repo convention of plain static files, no Node build step)
- `web/i18n/en.properties`, `fi.properties`, `sv.properties`: flat `key=value` files, UTF-8,
  `#` comments, `{name}` placeholders, plural variants as separate keys (`.one` / `.other`).
- A small `web/i18n.js` module: fetch and parse the property files, `t(key, params)`,
  `tn(key, count, params)` for plurals, `applyTranslations()` for `data-i18n*` attributes,
  `setLanguage(code)`.
- Static HTML text and attributes get `data-i18n` / `data-i18n-attr` markers; text built in
  `app.js` calls `t()`.
- Language choice is kept in `sessionStorage` (consistent with the app's "tab only" privacy
  stance; an existing test asserts that `localStorage` is not used in `app.js`). First visit:
  use the browser language if it is `en`, `fi` or `sv`, otherwise `en`.
- English is the fallback for any missing key, and English text stays in `index.html` as the
  no-JS / pre-load default.

**Constraints found in the code**
- [`tests/test_citizen_chat_endpoints.py`](../../tests/test_citizen_chat_endpoints.py) asserts that
  `/` contains `Citizen Services Assistant` and `id="chat-input"`, and that `app.js` contains
  `citizen_chat_state_v1`, `sessionStorage`, `/api/chat`, `/api/config`, no `localStorage` and no
  `/api/session/reset`. New files must stay inside `web/` so the static mount serves them.
- The CSP meta tag in `index.html` has `script-src 'self'` and `connect-src 'self'`, so a local
  `i18n.js` and `fetch('/i18n/xx.properties')` are allowed with no CSP change.
- `conversation.title` is stored in session state and compared with `NEW_TITLE` in `app.js`
  (`sendMessage`). A stored English title would not follow a language change, so untitled
  conversations must be represented without a stored text.
- The welcome message is not stored (rendered in `renderMessages`), so it re-translates on a
  language change for free.
- Server notices are currently merged into the streamed `delta` text (`_extract_content_text`
  and `ChatStreamParser.finish` in `stream.py`), so the browser cannot tell them from agent text.
  They need their own SSE event. Notices become part of the stored message text, so they are
  translated in the language active when they arrive and do not change on a later language switch
  (the same is true for agent replies).

**Server notice contract (new)**
- New SSE event `notice`: `{"code": "form_fallback" | "flow_reset", "text": "<English fallback>"}`.
- Existing `error` event gains a `code`: `{"code": "generic_error", "message": "<English>"}`.
  `message` is kept, so unknown or missing codes still show English text.
- `FORM_FALLBACK_TEXT` and `RESET_NOTICE_TEXT` constants stay as the English fallback values.

---

## Sub-task 1: i18n core, language dropdown, header and static HTML

**Intent:** build the translation mechanism and the visible language switcher, and move the static
`index.html` text into property files. English only at first so the mechanism can be checked in
isolation.

**Expected outcomes**
- A dropdown in the upper right of the header lists English, Suomi and Svenska (each language
  named in its own language).
- Picking a language swaps the static text, placeholders, `aria-label`s, document title and
  `<html lang>`; the choice survives a page reload in the same tab.
- Missing keys fall back to English without errors.
- `web/i18n/en.properties` holds every key used by `index.html`.

**Todo list**
1. Create `web/i18n.js` with the loader/parser, `t`, `tn`, `applyTranslations`, `setLanguage`,
   `getLanguage`, and a change event/callback that `app.js` can subscribe to.
2. Create `web/i18n/en.properties` with keys for all `index.html` strings (page title, skip link,
   header prefix/title, new conversation, history heading, sidebar note, nav and region
   `aria-label`s, "Your message", placeholder, input help, Send and its `aria-label`,
   "Thinking...").
3. Add `data-i18n` (text) and attribute markers in `index.html`; keep English text in place.
4. Add the language `<select>` (Carbon-styled native select, with a visible or visually hidden
   label) to `.header-inner` in `index.html` and style it in `styles.css` for light and dark
   themes and narrow screens.
5. Make `cds-inline-loading` `description` and `cds-button` content update through
   `applyTranslations` (they are web components, so check attributes vs slot text).
6. Add the dropdown's own label and option names as keys (option names fixed per language).
7. Load `i18n.js` before `app.js` in `index.html`; decide the initial language and apply it
   before the first render to avoid a flash of English.

**Relevant context**
- [`web/index.html`](web/index.html:31) header, lines 28-104 for all static strings
- [`web/styles.css`](web/styles.css:149) `.chat-header`, `.header-inner` (already
  `justify-content: space-between`, so a second child lands on the right)
- Carbon select docs for styling (`cds--select`), CSP at `index.html:6`

**Status:** [x] done

**Notes for sub-task 2 (what was built)**
- `web/i18n.js` is a classic (non-module) script loaded in `<head>` before the `app.js` module, so
  `window.i18n` already exists when `app.js` runs. API on `window.i18n`:
  `t(key, params)`, `tn(key, count, params)` (uses `<key>.one` when `count === 1`, else
  `<key>.other`; `{count}` is added to params automatically; falls back to the plain `key`),
  `applyTranslations(root?)`, `setLanguage(code)` (returns a Promise), `getLanguage()`,
  `onLanguageChange(cb)` (cb receives the code; returns an unsubscribe function), `ready`
  (Promise: initial language loaded and applied) and `LANGUAGES`. A DOM event
  `i18n:languagechange` (`detail.language`) is also dispatched on `document`.
- In `app.js`, `await window.i18n.ready` at the start of `init` before the first render, then call
  `window.i18n.onLanguageChange(() => { renderAll(); updateCharCount(); })`. Note `onLanguageChange`
  is also called once for the initial language (before `app.js` subscribes, so no callback then).
- Language is stored in `sessionStorage` under `citizen_chat_language` (done in `i18n.js`, not in
  `app.js`). `<html lang>` and `document.title` are updated on every change.
- The page is hidden with `html.i18n-loading body { visibility: hidden }` until the first language
  is applied (class removed in `i18n.ready`, also on failure).
- Missing key in the selected language falls back to English; if also missing in English `t()`
  returns the key itself. Missing/failed `.properties` files yield an empty catalog (no errors).
- Key naming: dotted lowercase groups, e.g. `page.*`, `header.*`, `language.*`, `sidebar.*`,
  `typing.*`, `input.*`, `send.*`, `alerts.aria`, `messages.aria`, `composer.aria`. Suggested groups
  for sub-task 2: `welcome.*`, `author.*`, `message.*`, `copy.*`, `announce.*`, `alert.<kind>.title`
  / `alert.<kind>.subtitle`, `rate.wait.one` / `rate.wait.other`, `counter.*`.
- Files: `fi.properties` and `sv.properties` already have every key that `en.properties` has (formal
  tone: Finnish "Te", Swedish "ni"); add new keys to all three files each time.
- HTML markers: `data-i18n="key"` for text, `data-i18n-attr="attr:key;attr2:key2"` for attributes.
  `cds-button` content is plain light-DOM text (so `data-i18n` works) and `cds-inline-loading` takes
  `description` as an attribute (`data-i18n-attr="description:typing.thinking"`). Dynamically created
  elements can be translated with `i18n.applyTranslations(rootElement)`.
- The dropdown is `#language-select` in `.header-inner`; `i18n.js` binds its `change` event itself.
- Verified: `python -m pytest -q tests/test_citizen_chat_endpoints.py` passes (36 tests);
  `node --check web/i18n.js` is clean. Browser check is left for sub-task 5.

---

## Sub-task 2: Externalize strings in `app.js`

**Intent:** remove every hard-coded user-visible string from `app.js` so it reads from the
property files and re-renders on language change.

**Expected outcomes**
- No literal UI text remains in `app.js` (apart from `console`/code identifiers).
- Switching language mid-session re-translates the welcome message, conversation list entries for
  untitled conversations, button labels, any visible alert, and the character counter hint.
- The rate-limit countdown uses plural-aware keys (`rate.wait.one` / `rate.wait.other` in English;
  Finnish and Swedish follow the same shape).
- Message times use the selected language for `toLocaleTimeString`.

**Todo list**
1. Add keys to `en.properties`: welcome text, "New conversation", author labels (`You`,
   `Assistant`), message `aria-label`, copy button labels/titles ("Copy your message", "Copy
   assistant response", "Copied", "Copy failed"), announcements ("Copied to clipboard.", "Could not
   copy to clipboard.", "Assistant finished responding.", "Opened conversation: {title}", "New
   conversation started.", "Rate limit lifted. ..."), alert titles/subtitles (rate limit, message
   too long with `{max}`, invalid request, service unavailable, error, connection error).
2. Replace each literal in `app.js` with `t()` / `tn()`.
3. Stop storing the translated "New conversation" in `conversation.title`: store an empty/null
   title for untitled conversations and resolve the label at render time (`renderConversationList`,
   `announce` in `switchTo`, and the `title === NEW_TITLE` check in `sendMessage`). Treat a legacy
   stored `'New conversation'` as untitled.
4. Subscribe to the language-change callback and re-run `renderAll()` plus `updateCharCount()`;
   re-render the active alert or clear it (decide when implementing; simplest is to rebuild it from
   the stored key and params).
5. Pass the selected language to `formatTime`.
6. Keep the remaining server-supplied text (`errorData.detail` for 400) untranslated as agreed; the
   fixed English fallback strings in `app.js` become translated keys. Handling of the server
   `notice` and `error` codes is done in sub-task 3.

**Relevant context**
- [`web/app.js`](web/app.js:14) `WELCOME_TEXT`, `NEW_TITLE`; `showAlert` (213), `buildCopyButton`
  (300), `buildMessage` (329), `handleRateLimit` (414), `sendMessage` (451), `switchTo` (588),
  `startNewConversation` (601), `init` (621)
- Existing test constraints on `app.js` listed in the overview

**Status:** [x] done

**Notes for sub-task 3 (what was built)**
- All user-visible strings in `app.js` are externalized to `i18n.t(key, params)` and `i18n.tn(key, count, params)`.
- Keys added across `en.properties`, `fi.properties`, and `sv.properties`:
  `welcome.message`, `conversation.untitled`, `author.you`, `author.assistant`, `message.aria.user`, `message.aria.assistant`, `copy.message.user`, `copy.message.assistant`, `copy.status.copied`, `copy.status.failed`, `announce.copied`, `announce.copy_failed`, `announce.assistant_finished`, `announce.opened_conversation`, `announce.new_conversation_started`, `announce.rate_limit_lifted`, `rate.wait.one`, `rate.wait.other`, `alert.rate_limit.title`, `alert.rate_limit.subtitle`, `alert.message_too_long.title`, `alert.message_too_long.subtitle`, `alert.invalid_request.title`, `alert.invalid_request.subtitle`, `alert.service_unavailable.title`, `alert.service_unavailable.subtitle`, `alert.error.title`, `alert.error.subtitle`, `alert.connection_error.title`, `alert.connection_error.subtitle`.
- Untitled conversations now store `title: null` in state; `getConversationTitle(c)` dynamically resolves to `t('conversation.untitled')` at render time and treats legacy stored `'New conversation'` as untitled.
- `formatTime(timestamp)` passes `[window.i18n.getLanguage()]` to `toLocaleTimeString`.
- `showAlertKey` stores alert descriptors so active alerts automatically re-render in the new language when `onLanguageChange` fires. Active rate-limit timers also re-render countdown alerts on language change.
- Fixed language `<select>` viewport clipping in `web/styles.css` ensuring `.header-inner` has `box-sizing: border-box; max-width: 100%;` and `.header-language` / wrapper margin is 0 with exact 16px right padding.
- For Sub-task 3: in `app.js`, when handling `event: notice` and `event: error`, look up `notice.<code>` and `error.<code>` via `t()`, falling back to `data.text` or `data.message` (keys `notice.form_fallback`, `notice.flow_reset`, `error.generic_error` to be added in sub-task 3).

---

## Sub-task 3: Translate server notices with codes

**Intent:** make the three citizen-visible server texts translatable by sending a stable code
next to the English fallback, and let the browser render the translated text.

**Expected outcomes**
- The form fallback note and the flow-reset notice reach the browser as `notice` events with
  `code` and English `text`; they are no longer merged into agent `delta` text.
- The generic stream error reaches the browser as an `error` event with `code: generic_error`
  plus the existing English `message`.
- In the browser, a notice is appended to the assistant message (and stored in history) in the
  selected language; an unknown code falls back to the English `text`.
- Existing behavior is unchanged: flow-blocked detection, thread reset, and no secret/upstream
  detail ever sent to the browser.

**Todo list**
1. `stream.py`: keep `FORM_FALLBACK_TEXT` and `RESET_NOTICE_TEXT` as English fallbacks. Stop
   inlining the form note into `_extract_content_text` output; emit it as a `notice` event
   (`form_fallback`) from `feed_line`, once per form item, in the same position relative to
   agent text. Emit `RESET_NOTICE_TEXT` from `finish()` as a `notice` event (`flow_reset`) before
   `done`. Keep `accumulated_text` and the `emitted_delta` logic correct (a form-only reply must
   still count as an emitted reply so the fallback `message`/`data.message` branches are skipped).
2. `server.py`: add `code: "generic_error"` to the streaming exception `error` event (keep
   `message`).
3. `app.js`: in the SSE loop handle `event: notice` (look up `notice.<code>` via `t()`, fall back
   to `data.text`, append to the assistant bubble and stored message, creating the bubble if no
   agent text came first) and use `error.<code>` for the `error` event with fallback to
   `data.message`.
4. Add keys `notice.form_fallback`, `notice.flow_reset` and `error.generic_error` to
   `en.properties`.
5. Update existing tests that assert the old behavior: `tests/test_citizen_chat_stream.py`
   (`texts(...)` helper and the `FORM_FALLBACK_TEXT` / `RESET_NOTICE_TEXT` assertions at
   lines 151-216) and `tests/test_citizen_chat_endpoints.py` (lines 33, 177, 193, 211, 282-306),
   and add cases for the `notice` event and `code` field.

**Relevant context**
- [`citizen_chat/stream.py`](citizen_chat/stream.py:21) constants, `_extract_content_text` (44),
  `ChatStreamParser.feed_line` (105), `finish` (183), `format_sse` (38)
- [`citizen_chat/server.py`](citizen_chat/server.py:146) streaming error handler
- [`web/app.js`](web/app.js:519) SSE loop in `sendMessage`
- Note: ordering of the form note inside agent text will change from inline to a separate event;
  verify the rendered result still reads sensibly (the note appears after the text streamed so far).

**Status:** [x] done

**Notes for sub-task 4 (what was built)**
- `stream.py`: `FORM_FALLBACK_TEXT` / `RESET_NOTICE_TEXT` stay as English fallbacks and are sent as
  `notice` events (`NOTICE_FORM_FALLBACK = "form_fallback"`, `NOTICE_FLOW_RESET = "flow_reset"`).
  `_extract_content_text` / `_has_form` were replaced by `_content_segments` (ordered text and form
  parts) and `ChatStreamParser._emit_content`, so a form notice sits exactly where the form item was
  between streamed agent text. A form-only reply sets `emitted_delta = True` (completed-message
  fallbacks stay skipped) but its notice is not added to `accumulated_text`. The reset notice is
  emitted from `finish()` right before `done`.
- `server.py`: streaming exception `error` event is now
  `{"code": "generic_error", "message": "<English>"}`.
- `app.js`: SSE `notice` handler (looks up `notice.<code>`, falls back to `data.text`; appends to the
  assistant bubble and stored message, creating the bubble if no agent text came first). `error`
  events use `error.<code>` as the alert subtitle, then `data.message`, then `alert.error.subtitle`.
  Helper `codeKey(prefix, code)` returns the key only if it exists in the catalog. Text is stored
  translated, in the language active on arrival (no re-translation on a later switch).
- Keys added to **all three** files (`en`, `fi`, `sv`): `notice.form_fallback`, `notice.flow_reset`,
  `error.generic_error`. The notice values start with literal `\n\n` (`i18n.js` turns `\n` into a
  line break), same as the English constants. Key sets are identical across the three files.
- Tests updated/added in `tests/test_citizen_chat_stream.py` and `tests/test_citizen_chat_endpoints.py`
  (notice events, positions, `emitted_delta`, `code` on `error`). Verified: the five citizen-chat
  test modules pass (134 tests) and `node --check web/app.js` is clean.
- For sub-task 4: **fi and sv already contain every key, including the three new ones** (formal
  "Te" / "ni"), so sub-task 4 is now a review and polish pass, not a translation from scratch:
  re-read all fi/sv wording, check the plural keys, and refine the header comments. The fi/sv
  `notice.*` and `error.generic_error` texts mirror the English meaning (the Finnish flow-reset
  text uses first person "nollasin", the Swedish one "jag har återställt").

---

## Sub-task 4: Finnish and Swedish translations

**Intent:** provide `fi.properties` and `sv.properties` with every key from `en.properties`
(including the server notice and error keys from sub-task 3).

**Expected outcomes**
- `fi.properties` and `sv.properties` have exactly the same key set as `en.properties`.
- Wording is natural for a city-services context (formal "Te"/"ni" vs informal tone chosen once
  and applied consistently), plural forms correct for each language.
- Keys are grouped and commented in the files so translators can find and change text easily.

**Todo list**
1. Translate each key into Finnish and Swedish; keep placeholders (`{max}`, `{title}`, `{count}`)
   identical.
2. Write the dropdown option names as `English`, `Suomi`, `Svenska`.
3. Add a short header comment in each file explaining format, placeholders and plural keys.
4. Review wording with the user (translations are machine-written and should be checked by a
   native speaker before real use).

**Relevant context**
- `web/i18n/en.properties` from sub-tasks 1-2 as the source of truth

**Status:** [x] done

**Result:** `fi.properties` and `sv.properties` were already complete from sub-tasks 1-3, so this
sub-task was a review pass. A script check confirmed 54 keys in each of the three files, no
missing or extra keys, and identical placeholders (`{remaining}`, `{wait}`, `{max}`, `{title}`)
and `\n` counts per key. One wording fix: Finnish `notice.flow_reset` now says "palautin sen
alkutilaan" instead of the colloquial "nollasin sen". Tone is formal throughout (Finnish "Te",
Swedish "ni"). The wording is machine-written and still needs a native-speaker review before
real use. Placeholder name for sub-task 5 tests: placeholders are `{name}` word tokens.

---

## Sub-task 5: Tests and documentation

**Intent:** protect the new behavior and describe how to maintain translations.

**Expected outcomes**
- Tests fail if a language file is missing a key or has an extra one, or if placeholders differ
  between languages.
- Tests confirm the new static files are served and that `app.js` still satisfies the existing
  assertions.
- The README explains the dropdown and how to edit or add a translation.

**Todo list**
1. Add tests in `tests/` (new `test_citizen_chat_i18n.py`, no network): parse the three property
   files with a small helper that mirrors the JS format and compare key sets and placeholders;
   check `/i18n.js` and `/i18n/fi.properties` are served; check `index.html` contains the language
   select.
2. Run the existing `tests/test_citizen_chat_*.py` suite and fix any regression
   (for example the `Citizen Services Assistant` assertion).
3. Update [`README.md`](README.md): "What the page does" (language dropdown, choice kept in the
   tab), "Layout" (`web/i18n.js`, `web/i18n/*.properties`), "API" (new `notice` SSE event and the
   `code` field on `error`), a "Translations" section (file format, how to change a text, how to
   add a language), and the known limit that agent replies and the remaining server `detail`
   messages (400/429) are not translated.
4. Manual check in a browser: each language, light and dark themes, rate-limit countdown,
   keyboard use of the dropdown, screen reader labels.

**Relevant context**
- [`tests/test_citizen_chat_endpoints.py`](../../tests/test_citizen_chat_endpoints.py:335)
  static file tests and the `WEB_DIR` constant
- [`README.md`](README.md:70) "What the page does" and "Layout"

**Status:** [x] done

---

## Manual check checklist

The following checks cannot be automated and must be verified in a real browser. Start the server
(`python -m citizen_chat` from `apps/citizen-chat/`) and open `http://127.0.0.1:8080`.

- [ ] **English:** page loads, all visible text is in English. Title tab reads "Citizen Services Assistant".
- [ ] **Finnish:** open the language dropdown and select Suomi. All static text switches to Finnish (header, sidebar, input label, placeholder, send button). Title tab reads "Kansalaispalveluiden avustaja".
- [ ] **Swedish:** select Svenska. All static text switches to Swedish. Title tab reads "Medborgartjänsternas assistent".
- [ ] **Persistence:** reload the tab (same language selected) — the dropdown and all text stay in the previously chosen language (stored in `sessionStorage`).
- [ ] **New tab:** open a new tab at the same URL — it uses the browser language (or English if the browser language is unsupported) independently of the first tab.
- [ ] **Light theme:** with the OS set to light mode, the page uses the Carbon white theme.
- [ ] **Dark theme:** with the OS set to dark mode, the page uses the Carbon g100 dark theme.
- [ ] **Language dropdown in dark theme:** the dropdown is readable and the chevron icon is visible in both themes.
- [ ] **Rate-limit countdown:** send two messages quickly (the test server limit is 2 per 60 s). A "Rate limit reached" alert with a countdown appears. While counting down, switch language — the alert text and countdown re-render in the new language.
- [ ] **Keyboard use of the dropdown:** focus the dropdown with Tab, change language with arrow keys, confirm with Enter/Space — the page translates without using the mouse.
- [ ] **Screen reader labels:** verify (with a screen reader or axe DevTools) that the language select has an accessible label, the sidebar nav has an `aria-label`, the alert container has `role="alert"`, and each message article has an `aria-label` (e.g. "Assistant message" / "Your message" in the active language).
- [ ] **Notice text (Finnish):** in Finnish, trigger a flow-reset or form-fallback by sending a message that the agent routes to a form or a stuck flow. The notice text appended to the assistant bubble should be in Finnish.
