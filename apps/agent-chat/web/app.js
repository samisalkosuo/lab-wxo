/**
 * Agent Chat Application
 * Carbon Web Components + Plain JavaScript (No build step)
 *
 * Conversations live in this browser tab only (sessionStorage). Nothing is stored on the
 * server: its session -> thread map is in memory and is lost when the server stops.
 */

(() => {
  'use strict';

  // Configuration and constants
  const STATE_STORAGE_KEY = 'agent_chat_state_v1';
  const TITLE_MAX_CHARS = 40;
  const CITIZEN_AGENT = 'cqa_citizen'; // the only agent with its own welcome text

  // Agents of the Orchestrate instance (from /api/agents): [{ name, display_name }], by name.
  let agents = [];
  let defaultAgent = CITIZEN_AGENT;

  let maxMessageChars = 1000;
  let isStreaming = false;
  let rateLimitTimer = null;
  let updateActiveRateAlert = null;
  let currentAlert = null;

  /**
   * State: { activeId, conversations: [{ id, agent, title, createdAt, messages: [{role, text, time}] }] }
   * `agent` is the technical agent name the conversation talks to.
   */
  let state = { activeId: null, conversations: [] };

  // DOM Elements
  const messagesContainer = document.getElementById('messages-container');
  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  const btnSend = document.getElementById('btn-send');
  const btnNewChat = document.getElementById('btn-new-chat');
  const agentSelect = document.getElementById('agent-select');
  const headerTitle = document.getElementById('header-title');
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
    state.conversations.forEach((c) => {
      if (!c.agent) c.agent = defaultAgent; // conversations saved before agent selection existed
    });
    if (!state.conversations.some((c) => c.id === state.activeId)) {
      state.activeId = state.conversations.length ? state.conversations[0].id : null;
    }
    if (!state.activeId) {
      createConversation();
    }
  }

  function createConversation(agent) {
    const conversation = {
      id: newId(),
      agent: agent || defaultAgent,
      title: null,
      createdAt: Date.now(),
      messages: [],
    };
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

  // ---------------------------------------------------------------------------
  // Agents
  // ---------------------------------------------------------------------------

  /**
   * Fetch the agents of the Orchestrate instance. On failure only the default agent is offered.
   */
  async function loadAgents() {
    try {
      const resp = await fetch('/api/agents');
      if (resp.ok) {
        const data = await resp.json();
        if (typeof data.default === 'string' && data.default) defaultAgent = data.default;
        if (Array.isArray(data.agents)) {
          agents = data.agents.filter((a) => a && typeof a.name === 'string' && a.name);
        }
      }
    } catch {
      // Keep the fallback below.
    }
    if (agents.length === 0) agents = [{ name: defaultAgent, display_name: '' }];
  }

  /**
   * Title of an agent in the selected language: translation key `agent.title.<name>`, else the
   * display name from Orchestrate, else the technical name.
   */
  function agentTitle(name) {
    const key = codeKey('agent.title', name);
    if (key) return t(key);
    const info = agents.find((a) => a.name === name);
    return (info && info.display_name) || name;
  }

  /**
   * Fill the agent dropdown (technical agent names, alphabetical), select the active conversation's agent, and update header and page title.
   */
  function renderAgentUi() {
    const conversation = activeConversation();
    const current = conversation ? conversation.agent : defaultAgent;
    const names = agents.map((a) => a.name);
    if (!names.includes(current)) names.push(current);
    names.sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()) || a.localeCompare(b));

    agentSelect.replaceChildren();
    names.forEach((name) => {
      const option = document.createElement('option');
      option.value = name;
      option.textContent = name; // technical agent name; only the header title is translated
      agentSelect.appendChild(option);
    });
    agentSelect.value = current;

    const title = agentTitle(current);
    headerTitle.textContent = title;
    document.title = `${t('header.prefix')} - ${title}`;
  }

  /**
   * Switching agent starts a new conversation (new thread) for that agent; an empty one is reused.
   */
  function changeAgent(name) {
    if (isStreaming) {
      renderAgentUi();
      return;
    }
    clearRateLimit();
    clearAlert();
    const current = activeConversation();
    if (current && current.messages.length === 0) {
      current.agent = name;
      saveState();
    } else {
      createConversation(name);
    }
    chatInput.value = '';
    renderAll();
    updateCharCount();
    chatInput.focus();
    announce(t('announce.agent_changed', { agent: agentTitle(name) }));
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
    agentSelect.disabled = busy;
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

  // Carbon 32px icon paths (copy, checkmark, close, thumbsUp, thumbsDown)
  const ICON_PATHS = {
    copy: [
      'M28,10V28H10V10H28m0-2H10a2,2,0,0,0-2,2V28a2,2,0,0,0,2,2H28a2,2,0,0,0,2-2V10a2,2,0,0,0-2-2Z',
      'M4,18H2V4A2,2,0,0,1,4,2H18V4H4Z',
    ],
    check: ['M13 24L4 15 5.414 13.586 13 21.172 26.586 7.586 28 9 13 24z'],
    close: ['M24 9.4L22.6 8 16 14.6 9.4 8 8 9.4 14.6 16 8 22.6 9.4 24 16 17.4 22.6 24 24 22.6 17.4 16z'],
    thumbsUp: [
      'M26.4 10.6A4.01 4.01 0 0 0 23.4 9H17V5a3 3 0 0 0-3-3 3.003 3.003 0 0 0-3 3v2.59l-4.71-4.7a2.003 2.003 0 0 0-2.83 2.83L6.17 8.43A4 4 0 0 0 5 11.26V26a4 4 0 0 0 4 4h12.55a4 4 0 0 0 3.73-2.56l4.28-10.7a4 4 0 0 0 .44-1.84v-2.14a4 4 0 0 0-3.6-2.16zM9 28a2 2 0 0 1-2-2V11.26a2 2 0 0 1 .59-1.41L11 6.41V28zm18.86-13.84l-4.28 10.7a2 2 0 0 1-1.86 1.14H13V11h10.4a2 2 0 0 1 1.99 1.8z',
    ],
    thumbsDown: [
      'M5.6 21.4A4.01 4.01 0 0 0 8.6 23H15v4a3 3 0 0 0 3 3 3.003 3.003 0 0 0 3-3v-2.59l4.71 4.7a2.003 2.003 0 0 0 2.83-2.83l-2.71-2.71A4 4 0 0 0 27 20.74V6a4 4 0 0 0-4-4H10.45a4 4 0 0 0-3.73 2.56l-4.28 10.7A4 4 0 0 0 2 17.1v2.14a4 4 0 0 0 3.6 2.16zM23 4a2 2 0 0 1 2 2v14.74a2 2 0 0 1-.59 1.41L21 25.59V4zm-18.86 13.84l4.28-10.7a2 2 0 0 1 1.86-1.14H19v17H8.6a2 2 0 0 1-1.99-1.8z',
    ],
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

  function buildCopyButton(role, getText, className = 'message__copy') {
    const labelKey = role === 'user' ? 'copy.message.user' : 'copy.message.assistant';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = className;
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

  async function sendFeedback(sessionId, messageId, isPositive) {
    if (!sessionId) return;
    try {
      await fetch('/api/feedback', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          session_id: sessionId,
          message_id: messageId || null,
          is_positive: isPositive,
        }),
      });
    } catch {
      // Ignore network errors in feedback reporting
    }
  }

  function buildAssistantActions(messageObj, sessionId, getText) {
    const container = document.createElement('div');
    container.className = 'message__actions';

    const thumbsUpBtn = document.createElement('button');
    thumbsUpBtn.type = 'button';
    thumbsUpBtn.className = 'message__action-btn message__action-btn--thumbs-up';
    thumbsUpBtn.setAttribute('aria-label', t('feedback.thumbs_up'));
    thumbsUpBtn.title = t('feedback.thumbs_up');
    setIcon(thumbsUpBtn, 'thumbsUp');
    if (messageObj && messageObj.feedback === 'positive') {
      thumbsUpBtn.classList.add('message__action-btn--active');
      thumbsUpBtn.setAttribute('aria-pressed', 'true');
    }

    const thumbsDownBtn = document.createElement('button');
    thumbsDownBtn.type = 'button';
    thumbsDownBtn.className = 'message__action-btn message__action-btn--thumbs-down';
    thumbsDownBtn.setAttribute('aria-label', t('feedback.thumbs_down'));
    thumbsDownBtn.title = t('feedback.thumbs_down');
    setIcon(thumbsDownBtn, 'thumbsDown');
    if (messageObj && messageObj.feedback === 'negative') {
      thumbsDownBtn.classList.add('message__action-btn--active');
      thumbsDownBtn.setAttribute('aria-pressed', 'true');
    }

    const copyBtn = buildCopyButton('assistant', getText, 'message__action-btn');

    thumbsUpBtn.addEventListener('click', () => {
      const isCurrentlyPositive = messageObj
        ? messageObj.feedback === 'positive'
        : thumbsUpBtn.classList.contains('message__action-btn--active');
      const newRating = isCurrentlyPositive ? null : true;
      if (messageObj) {
        messageObj.feedback = isCurrentlyPositive ? null : 'positive';
      }

      thumbsUpBtn.classList.toggle('message__action-btn--active', !isCurrentlyPositive);
      thumbsUpBtn.setAttribute('aria-pressed', (!isCurrentlyPositive).toString());
      thumbsDownBtn.classList.remove('message__action-btn--active');
      thumbsDownBtn.setAttribute('aria-pressed', 'false');

      saveState();
      sendFeedback(sessionId, messageObj ? messageObj.messageId : null, newRating);
      announce(t(isCurrentlyPositive ? 'announce.feedback_cleared' : 'announce.feedback_positive'));
    });

    thumbsDownBtn.addEventListener('click', () => {
      const isCurrentlyNegative = messageObj
        ? messageObj.feedback === 'negative'
        : thumbsDownBtn.classList.contains('message__action-btn--active');
      const newRating = isCurrentlyNegative ? null : false;
      if (messageObj) {
        messageObj.feedback = isCurrentlyNegative ? null : 'negative';
      }

      thumbsDownBtn.classList.toggle('message__action-btn--active', !isCurrentlyNegative);
      thumbsDownBtn.setAttribute('aria-pressed', (!isCurrentlyNegative).toString());
      thumbsUpBtn.classList.remove('message__action-btn--active');
      thumbsUpBtn.setAttribute('aria-pressed', 'false');

      saveState();
      sendFeedback(sessionId, messageObj ? messageObj.messageId : null, newRating);
      announce(t(isCurrentlyNegative ? 'announce.feedback_cleared' : 'announce.feedback_negative'));
    });

    container.appendChild(thumbsUpBtn);
    container.appendChild(thumbsDownBtn);
    container.appendChild(copyBtn);

    return container;
  }

  function buildMessage(role, text, timestamp, messageObj = null, sessionId = null) {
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
    if (role === 'user') {
      meta.appendChild(buildCopyButton(role, () => textEl.textContent));
    }

    bubble.appendChild(textEl);
    article.appendChild(meta);
    article.appendChild(bubble);

    if (role === 'assistant') {
      article.appendChild(buildAssistantActions(messageObj, sessionId, () => textEl.textContent));
    }

    return { article, textEl };
  }

  function appendMessage(role, text, timestamp, messageObj = null, sessionId = null) {
    const { article, textEl } = buildMessage(role, text, timestamp, messageObj, sessionId);
    messagesContainer.appendChild(article);
    scrollToBottom();
    return textEl;
  }

  function renderMessages() {
    messagesContainer.replaceChildren();
    const conversation = activeConversation();
    const welcome = conversation.agent === CITIZEN_AGENT
      ? t('welcome.message')
      : t('welcome.generic', { agent: agentTitle(conversation.agent) });
    appendMessage('assistant', welcome, conversation.createdAt, null, conversation.id);
    conversation.messages.forEach((m) => appendMessage(m.role, m.text, m.time, m, conversation.id));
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
    renderAgentUi();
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
          agent: conversation.agent,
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
                  assistantMessage = { role: 'assistant', text: '', time: now, messageId: null, feedback: null };
                  assistantTextElement = appendMessage('assistant', '', now, assistantMessage, sessionId);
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
                    assistantMessage = { role: 'assistant', text: '', time: now, messageId: null, feedback: null };
                    assistantTextElement = appendMessage('assistant', '', now, assistantMessage, sessionId);
                    conversation.messages.push(assistantMessage);
                  }
                  assistantTextElement.textContent += noticeText;
                  assistantMessage.text += noticeText;
                  scrollToBottom();
                }
              } else if (currentEvent === 'done') {
                if (data.message_id && assistantMessage) {
                  assistantMessage.messageId = data.message_id;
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
      createConversation(current ? current.agent : defaultAgent);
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
    await loadAgents();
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
    agentSelect.addEventListener('change', () => changeAgent(agentSelect.value));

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
