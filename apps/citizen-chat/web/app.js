/**
 * Citizen QA Chat Application
 * Carbon Web Components + Plain JavaScript (No build step)
 *
 * Conversations live in this browser tab only (sessionStorage). Nothing is stored on the
 * server: its session -> thread map is in memory and is lost when the server stops.
 */

(() => {
  'use strict';

  // Configuration and constants
  const STATE_STORAGE_KEY = 'citizen_chat_state_v1';
  const TITLE_MAX_CHARS = 40;

  let maxMessageChars = 1000;
  let isStreaming = false;
  let rateLimitTimer = null;
  let updateActiveRateAlert = null;
  let currentAlert = null;

  /** State: { activeId, conversations: [{ id, title, createdAt, messages: [{role, text, time}] }] } */
  let state = { activeId: null, conversations: [] };

  // DOM Elements
  const messagesContainer = document.getElementById('messages-container');
  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  const btnSend = document.getElementById('btn-send');
  const btnNewChat = document.getElementById('btn-new-chat');
  const conversationList = document.getElementById('conversation-list');
  const charCount = document.getElementById('char-count');
  const alertContainer = document.getElementById('alert-container');
  const typingIndicator = document.getElementById('typing-indicator');
  const a11yAnnouncer = document.getElementById('a11y-announcer');

  /**
   * i18n translation helpers.
   */
  function t(key, params) {
    return window.i18n ? window.i18n.t(key, params) : key;
  }

  function tn(key, count, params) {
    return window.i18n ? window.i18n.tn(key, count, params) : key;
  }

  /**
   * Translation key `<prefix>.<code>` if it exists in the catalog, otherwise null
   * (`t()` returns the key itself for a missing key).
   */
  function codeKey(prefix, code) {
    if (typeof code !== 'string' || !code) return null;
    const key = `${prefix}.${code}`;
    return t(key) !== key ? key : null;
  }

  /**
   * Screen reader announcer helper.
   */
  function announce(message) {
    if (a11yAnnouncer) {
      a11yAnnouncer.textContent = message;
    }
  }

  /**
   * Format current time (HH:MM).
   */
  function formatTime(timestamp) {
    const lang = window.i18n ? window.i18n.getLanguage() : undefined;
    return new Date(timestamp).toLocaleTimeString(lang ? [lang] : [], { hour: '2-digit', minute: '2-digit' });
  }

  /**
   * Opaque id; also used as the server-side session id.
   */
  function newId() {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) {
      return crypto.randomUUID();
    }
    return 'sess_' + Math.random().toString(36).substring(2, 15) + Date.now().toString(36);
  }

  // ---------------------------------------------------------------------------
  // State (sessionStorage only)
  // ---------------------------------------------------------------------------

  function saveState() {
    try {
      sessionStorage.setItem(STATE_STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Storage full or blocked: keep working in memory.
    }
  }

  function isUntitled(conversation) {
    return !conversation || !conversation.title || conversation.title === 'New conversation';
  }

  function getConversationTitle(conversation) {
    if (!conversation) return '';
    return isUntitled(conversation) ? t('conversation.untitled') : conversation.title;
  }

  function loadState() {
    try {
      const raw = sessionStorage.getItem(STATE_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.conversations) && parsed.conversations.length > 0) {
          state = parsed;
        }
      }
    } catch {
      // Ignore corrupt state and start fresh.
    }
    if (!state.conversations.some((c) => c.id === state.activeId)) {
      state.activeId = state.conversations.length ? state.conversations[0].id : null;
    }
    if (!state.activeId) {
      createConversation();
    }
  }

  function createConversation() {
    const conversation = { id: newId(), title: null, createdAt: Date.now(), messages: [] };
    state.conversations.unshift(conversation);
    state.activeId = conversation.id;
    saveState();
    return conversation;
  }

  function activeConversation() {
    return state.conversations.find((c) => c.id === state.activeId);
  }

  function titleFrom(text) {
    const single = text.replace(/\s+/g, ' ').trim();
    return single.length > TITLE_MAX_CHARS ? single.slice(0, TITLE_MAX_CHARS - 1) + '…' : single;
  }

  // ---------------------------------------------------------------------------
  // Theme
  // ---------------------------------------------------------------------------

  /**
   * Set and synchronize theme (light/dark) following prefers-color-scheme.
   */
  function setupTheme() {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)');
    function applyTheme(isDark) {
      if (isDark) {
        document.body.classList.remove('cds--white');
        document.body.classList.add('cds--g100');
        document.body.setAttribute('data-carbon-theme', 'g100');
        document.documentElement.setAttribute('data-carbon-theme', 'g100');
      } else {
        document.body.classList.remove('cds--g100');
        document.body.classList.add('cds--white');
        document.body.setAttribute('data-carbon-theme', 'white');
        document.documentElement.setAttribute('data-carbon-theme', 'white');
      }
    }

    applyTheme(prefersDark.matches);
    prefersDark.addEventListener('change', (e) => applyTheme(e.matches));
  }

  /**
   * Fetch public configuration from /api/config (e.g. max_message_chars).
   */
  async function loadConfig() {
    try {
      const resp = await fetch('/api/config');
      if (resp.ok) {
        const data = await resp.json();
        if (typeof data.max_message_chars === 'number' && data.max_message_chars > 0) {
          maxMessageChars = data.max_message_chars;
        }
      }
    } catch {
      maxMessageChars = 1000;
    }
    updateCharCount();
  }

  // ---------------------------------------------------------------------------
  // Input state
  // ---------------------------------------------------------------------------

  function updateCharCount() {
    const length = chatInput.value.length;
    charCount.textContent = `${length} / ${maxMessageChars}`;

    if (length > maxMessageChars) {
      charCount.classList.add('char-count--error');
      chatInput.setAttribute('aria-invalid', 'true');
      setSendEnabled(false);
    } else {
      charCount.classList.remove('char-count--error');
      chatInput.setAttribute('aria-invalid', 'false');
      const hasContent = chatInput.value.trim().length > 0;
      setSendEnabled(hasContent && !isStreaming && rateLimitTimer === null);
    }
  }

  function setSendEnabled(enabled) {
    if (btnSend) {
      if (enabled) {
        btnSend.removeAttribute('disabled');
      } else {
        btnSend.setAttribute('disabled', '');
      }
    }
  }

  function setTyping(visible) {
    if (visible) {
      typingIndicator.removeAttribute('hidden');
      typingIndicator.setAttribute('aria-hidden', 'false');
    } else {
      typingIndicator.setAttribute('hidden', '');
      typingIndicator.setAttribute('aria-hidden', 'true');
    }
  }

  /**
   * While a reply is streaming, switching or creating conversations is blocked.
   */
  function setNavigationBusy(busy) {
    btnNewChat.disabled = busy;
    conversationList.querySelectorAll('button').forEach((b) => {
      b.disabled = busy;
    });
  }

  // ---------------------------------------------------------------------------
  // Alerts
  // ---------------------------------------------------------------------------

  function showAlert(title, subtitle, kind = 'error', descriptor = null) {
    alertContainer.replaceChildren();
    currentAlert = descriptor || { raw: { title, subtitle, kind } };

    const alertEl = document.createElement('div');
    alertEl.className = `alert-box alert-box--${kind}`;
    alertEl.setAttribute('role', 'alert');

    const contentEl = document.createElement('div');
    contentEl.className = 'alert-box__content';

    const titleEl = document.createElement('div');
    titleEl.className = 'alert-box__title';
    titleEl.textContent = title;
    contentEl.appendChild(titleEl);

    if (subtitle) {
      const subtitleEl = document.createElement('div');
      subtitleEl.className = 'alert-box__subtitle';
      subtitleEl.textContent = subtitle;
      contentEl.appendChild(subtitleEl);
    }

    alertEl.appendChild(contentEl);
    alertContainer.appendChild(alertEl);
    announce(`${title}: ${subtitle || ''}`);
  }

  function showAlertKey(titleKey, subtitleKey, params = null, kind = 'error', rawSubtitle = null) {
    const title = t(titleKey);
    const subtitle = rawSubtitle !== null ? rawSubtitle : (subtitleKey ? t(subtitleKey, params) : '');
    showAlert(title, subtitle, kind, { titleKey, subtitleKey, params, kind, rawSubtitle });
  }

  function refreshAlert() {
    if (!currentAlert) return;
    if (currentAlert.titleKey) {
      showAlertKey(
        currentAlert.titleKey,
        currentAlert.subtitleKey,
        currentAlert.params,
        currentAlert.kind,
        currentAlert.rawSubtitle
      );
    } else if (currentAlert.raw) {
      showAlert(currentAlert.raw.title, currentAlert.raw.subtitle, currentAlert.raw.kind);
    }
  }

  function clearAlert() {
    currentAlert = null;
    alertContainer.replaceChildren();
  }

  // ---------------------------------------------------------------------------
  // Rendering (safe DOM construction only; text is always set with textContent)
  // ---------------------------------------------------------------------------

  function scrollToBottom() {
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
  }

  /**
   * Copy text to the clipboard; falls back to execCommand where the async API is unavailable.
   */
  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const helper = document.createElement('textarea');
    helper.value = text;
    helper.setAttribute('readonly', '');
    helper.style.position = 'fixed';
    helper.style.opacity = '0';
    document.body.appendChild(helper);
    helper.select();
    try {
      if (!document.execCommand('copy')) throw new Error('copy failed');
    } finally {
      helper.remove();
    }
  }

  // Carbon 32px icon paths (copy, checkmark, close)
  const ICON_PATHS = {
    copy: [
      'M28,10V28H10V10H28m0-2H10a2,2,0,0,0-2,2V28a2,2,0,0,0,2,2H28a2,2,0,0,0,2-2V10a2,2,0,0,0-2-2Z',
      'M4,18H2V4A2,2,0,0,1,4,2H18V4H4Z',
    ],
    check: ['M13 24L4 15 5.414 13.586 13 21.172 26.586 7.586 28 9 13 24z'],
    close: ['M24 9.4L22.6 8 16 14.6 9.4 8 8 9.4 14.6 16 8 22.6 9.4 24 16 17.4 22.6 24 24 22.6 17.4 16z'],
  };

  function setIcon(button, name) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 32 32');
    svg.setAttribute('width', '16');
    svg.setAttribute('height', '16');
    svg.setAttribute('fill', 'currentColor');
    svg.setAttribute('aria-hidden', 'true');
    ICON_PATHS[name].forEach((d) => {
      const path = document.createElementNS(ns, 'path');
      path.setAttribute('d', d);
      svg.appendChild(path);
    });
    button.replaceChildren(svg);
  }

  function buildCopyButton(role, getText) {
    const labelKey = role === 'user' ? 'copy.message.user' : 'copy.message.assistant';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'message__copy';
    button.setAttribute('aria-label', t(labelKey));
    button.title = t(labelKey);
    setIcon(button, 'copy');

    let resetTimer = null;
    button.addEventListener('click', async () => {
      let ok = true;
      try {
        await copyText(getText());
      } catch {
        ok = false;
      }
      setIcon(button, ok ? 'check' : 'close');
      button.title = t(ok ? 'copy.status.copied' : 'copy.status.failed');
      announce(t(ok ? 'announce.copied' : 'announce.copy_failed'));
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        setIcon(button, 'copy');
        button.title = t(labelKey);
      }, 2000);
    });
    return button;
  }

  function buildMessage(role, text, timestamp) {
    const article = document.createElement('article');
    article.className = `message message--${role}`;
    article.setAttribute('aria-label', t(role === 'user' ? 'message.aria.user' : 'message.aria.assistant'));

    const meta = document.createElement('div');
    meta.className = 'message__meta';

    const author = document.createElement('span');
    author.className = 'message__author';
    author.textContent = t(role === 'user' ? 'author.you' : 'author.assistant');

    const time = document.createElement('span');
    time.className = 'message__time';
    time.textContent = formatTime(timestamp);

    const bubble = document.createElement('div');
    bubble.className = 'message__bubble';

    const textEl = document.createElement('div');
    textEl.className = 'message__text';
    textEl.textContent = text;

    meta.appendChild(author);
    meta.appendChild(time);
    meta.appendChild(buildCopyButton(role, () => textEl.textContent));

    bubble.appendChild(textEl);
    article.appendChild(meta);
    article.appendChild(bubble);

    return { article, textEl };
  }

  function appendMessage(role, text, timestamp) {
    const { article, textEl } = buildMessage(role, text, timestamp);
    messagesContainer.appendChild(article);
    scrollToBottom();
    return textEl;
  }

  function renderMessages() {
    messagesContainer.replaceChildren();
    const conversation = activeConversation();
    appendMessage('assistant', t('welcome.message'), conversation.createdAt);
    conversation.messages.forEach((m) => appendMessage(m.role, m.text, m.time));
  }

  function renderConversationList() {
    conversationList.replaceChildren();
    state.conversations.forEach((conversation) => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'conversation-item';
      button.dataset.id = conversation.id;
      const title = getConversationTitle(conversation);
      button.textContent = title;
      button.title = title;
      if (conversation.id === state.activeId) {
        button.classList.add('conversation-item--active');
        button.setAttribute('aria-current', 'true');
      }
      button.disabled = isStreaming;
      item.appendChild(button);
      conversationList.appendChild(item);
    });
  }

  function renderAll() {
    renderConversationList();
    renderMessages();
  }

  // ---------------------------------------------------------------------------
  // Rate limit (429)
  // ---------------------------------------------------------------------------

  function clearRateLimit() {
    if (rateLimitTimer) {
      clearInterval(rateLimitTimer);
      rateLimitTimer = null;
    }
    updateActiveRateAlert = null;
    chatInput.disabled = false;
  }

  function handleRateLimit(retryAfterSeconds) {
    let remaining = Math.max(1, parseInt(retryAfterSeconds, 10) || 10);
    chatInput.disabled = true;
    setSendEnabled(false);

    function updateRateAlert() {
      const waitText = tn('rate.wait', remaining, { remaining: remaining, count: remaining });
      showAlertKey(
        'alert.rate_limit.title',
        'alert.rate_limit.subtitle',
        { wait: waitText },
        'warning'
      );
    }

    updateActiveRateAlert = updateRateAlert;
    updateRateAlert();

    if (rateLimitTimer) clearInterval(rateLimitTimer);
    rateLimitTimer = setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        clearRateLimit();
        clearAlert();
        updateCharCount();
        chatInput.focus();
        announce(t('announce.rate_limit_lifted'));
      } else {
        updateRateAlert();
      }
    }, 1000);
  }

  // ---------------------------------------------------------------------------
  // Sending
  // ---------------------------------------------------------------------------

  /**
   * Send citizen message and stream assistant response via SSE.
   */
  async function sendMessage() {
    if (isStreaming || rateLimitTimer !== null) return;

    const messageText = chatInput.value.trim();
    if (!messageText) return;
    if (messageText.length > maxMessageChars) {
      showAlertKey('alert.message_too_long.title', 'alert.message_too_long.subtitle', { max: maxMessageChars });
      return;
    }

    clearAlert();
    const conversation = activeConversation();
    const sessionId = conversation.id;

    // Add user message
    const userTime = Date.now();
    conversation.messages.push({ role: 'user', text: messageText, time: userTime });
    if (isUntitled(conversation)) {
      conversation.title = titleFrom(messageText);
    }
    saveState();
    appendMessage('user', messageText, userTime);

    // Clear input & reset state
    chatInput.value = '';
    isStreaming = true;
    updateCharCount();
    renderConversationList();
    setNavigationBusy(true);

    setTyping(true);
    scrollToBottom();

    let assistantTextElement = null;
    let assistantMessage = null;

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
        },
        body: JSON.stringify({
          session_id: sessionId,
          message: messageText,
        }),
      });

      if (response.status === 429) {
        setTyping(false);
        handleRateLimit(response.headers.get('Retry-After') || '10');
        return;
      }

      if (response.status === 400) {
        setTyping(false);
        const errorData = await response.json().catch(() => ({}));
        if (errorData.detail) {
          showAlertKey('alert.invalid_request.title', null, null, 'error', errorData.detail);
        } else {
          showAlertKey('alert.invalid_request.title', 'alert.invalid_request.subtitle');
        }
        return;
      }

      if (!response.ok) {
        setTyping(false);
        showAlertKey('alert.service_unavailable.title', 'alert.service_unavailable.subtitle');
        return;
      }

      // Stream response using ReadableStream and TextDecoder
      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      let currentEvent = 'delta';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop(); // keep partial line for next iteration

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) {
            currentEvent = 'delta';
            continue;
          }

          if (trimmed.startsWith('event:')) {
            currentEvent = trimmed.slice(6).trim();
          } else if (trimmed.startsWith('data:')) {
            const dataStr = trimmed.slice(5).trim();
            if (!dataStr) continue;

            try {
              const data = JSON.parse(dataStr);

              if (currentEvent === 'delta' && data.text) {
                // First delta chunk: create assistant bubble and hide typing indicator
                if (!assistantTextElement) {
                  setTyping(false);
                  const now = Date.now();
                  assistantTextElement = appendMessage('assistant', '', now);
                  assistantMessage = { role: 'assistant', text: '', time: now };
                  conversation.messages.push(assistantMessage);
                }
                assistantTextElement.textContent += data.text;
                assistantMessage.text += data.text;
                scrollToBottom();
              } else if (currentEvent === 'notice') {
                // Server notice: translated by code, English `text` as the fallback
                const key = codeKey('notice', data.code);
                const noticeText = key ? t(key) : data.text;
                if (noticeText) {
                  if (!assistantTextElement) {
                    setTyping(false);
                    const now = Date.now();
                    assistantTextElement = appendMessage('assistant', '', now);
                    assistantMessage = { role: 'assistant', text: '', time: now };
                    conversation.messages.push(assistantMessage);
                  }
                  assistantTextElement.textContent += noticeText;
                  assistantMessage.text += noticeText;
                  scrollToBottom();
                }
              } else if (currentEvent === 'error') {
                const key = codeKey('error', data.code);
                if (key) {
                  showAlertKey('alert.error.title', key);
                } else if (data.message) {
                  showAlertKey('alert.error.title', null, null, 'error', data.message);
                } else {
                  showAlertKey('alert.error.title', 'alert.error.subtitle');
                }
              }
            } catch {
              // Ignore unparseable SSE line
            }
          }
        }
      }

      announce(t('announce.assistant_finished'));
    } catch {
      showAlertKey('alert.connection_error.title', 'alert.connection_error.subtitle');
    } finally {
      setTyping(false);
      isStreaming = false;
      saveState();
      setNavigationBusy(false);
      updateCharCount();
      if (!chatInput.disabled) chatInput.focus();
    }
  }

  // ---------------------------------------------------------------------------
  // Conversation navigation
  // ---------------------------------------------------------------------------

  function switchTo(id) {
    if (isStreaming || id === state.activeId) return;
    if (!state.conversations.some((c) => c.id === id)) return;
    clearRateLimit();
    clearAlert();
    state.activeId = id;
    saveState();
    renderAll();
    updateCharCount();
    chatInput.focus();
    announce(t('announce.opened_conversation', { title: getConversationTitle(activeConversation()) }));
  }

  function startNewConversation() {
    if (isStreaming) return;
    clearRateLimit();
    clearAlert();
    const current = activeConversation();
    // An empty conversation is reused instead of piling up blank entries.
    if (!current || current.messages.length > 0) {
      createConversation();
    }
    chatInput.value = '';
    renderAll();
    updateCharCount();
    chatInput.focus();
    announce(t('announce.new_conversation_started'));
  }

  // ---------------------------------------------------------------------------
  // Startup
  // ---------------------------------------------------------------------------

  async function init() {
    if (window.i18n && window.i18n.ready) {
      await window.i18n.ready;
    }

    setupTheme();
    loadState();
    renderAll();

    if (window.i18n && window.i18n.onLanguageChange) {
      window.i18n.onLanguageChange(() => {
        renderAll();
        updateCharCount();
        if (updateActiveRateAlert) {
          updateActiveRateAlert();
        } else if (currentAlert) {
          refreshAlert();
        }
      });
    }

    chatInput.addEventListener('input', updateCharCount);

    chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    });

    chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      sendMessage();
    });

    btnNewChat.addEventListener('click', startNewConversation);

    conversationList.addEventListener('click', (e) => {
      const button = e.target.closest('button[data-id]');
      if (button) switchTo(button.dataset.id);
    });

    loadConfig();
    chatInput.focus();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
