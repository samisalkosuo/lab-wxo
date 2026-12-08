/*
 * Citizen chat i18n (plain script, no build step).
 *
 * Loads per-language `.properties` files from /i18n/<code>.properties and exposes `window.i18n`:
 *   i18n.t(key, params)            translated text, {name} placeholders replaced, English fallback
 *   i18n.tn(key, count, params)    plural-aware: uses `<key>.one` when count === 1, else `<key>.other`
 *   i18n.applyTranslations(root)   updates data-i18n / data-i18n-attr markers under root (default: document)
 *   i18n.setLanguage(code)         loads, stores (sessionStorage), applies and announces a language
 *   i18n.getLanguage()             current language code
 *   i18n.onLanguageChange(cb)      cb(code) after every language change; returns an unsubscribe function
 *   i18n.ready                     Promise resolved when the initial language is loaded and applied
 *   i18n.LANGUAGES                 supported codes
 * A `languagechange` CustomEvent named `i18n:languagechange` (detail: { language }) is also
 * dispatched on document.
 *
 * Markers in HTML:
 *   data-i18n="key"                              replaces the element text
 *   data-i18n-attr="attr:key;attr2:key2"         replaces attribute values
 * English text stays in the HTML as the no-JS / pre-load default.
 *
 * .properties format: UTF-8, `#` comments, `key=value`, `{name}` placeholders, `\n` for a newline.
 */
(function () {
  'use strict';

  var LANGUAGES = ['en', 'fi', 'sv'];
  var DEFAULT_LANGUAGE = 'en';
  var STORAGE_KEY = 'citizen_chat_language';
  var BASE_PATH = '/i18n/';
  var LOADING_CLASS = 'i18n-loading';

  var catalogs = {};
  var currentLanguage = DEFAULT_LANGUAGE;
  var listeners = [];

  // Hide the page until the first language is applied (avoids a flash of English).
  document.documentElement.classList.add(LOADING_CLASS);

  function isSupported(code) {
    return LANGUAGES.indexOf(code) !== -1;
  }

  function parseProperties(text) {
    var result = {};
    var lines = String(text).replace(/^\uFEFF/, '').split(/\r?\n/);
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      if (!line || line.charAt(0) === '#') continue;
      var eq = line.indexOf('=');
      if (eq < 1) continue;
      var key = line.slice(0, eq).trim();
      var value = line.slice(eq + 1).trim().replace(/\\n/g, '\n');
      if (key) result[key] = value;
    }
    return result;
  }

  function loadCatalog(code) {
    if (catalogs[code]) return Promise.resolve(catalogs[code]);
    return fetch(BASE_PATH + code + '.properties', { cache: 'no-cache' })
      .then(function (response) {
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return response.text();
      })
      .then(function (text) {
        catalogs[code] = parseProperties(text);
        return catalogs[code];
      })
      .catch(function () {
        // A missing or broken file must never break the page: use an empty catalog.
        catalogs[code] = {};
        return catalogs[code];
      });
  }

  function interpolate(template, params) {
    if (!params) return template;
    return template.replace(/\{(\w+)\}/g, function (match, name) {
      return Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : match;
    });
  }

  function lookup(key) {
    var current = catalogs[currentLanguage];
    if (current && Object.prototype.hasOwnProperty.call(current, key)) return current[key];
    var fallback = catalogs[DEFAULT_LANGUAGE];
    if (fallback && Object.prototype.hasOwnProperty.call(fallback, key)) return fallback[key];
    return undefined;
  }

  function t(key, params) {
    var value = lookup(key);
    return interpolate(value === undefined ? key : value, params);
  }

  function tn(key, count, params) {
    var merged = { count: count };
    if (params) {
      for (var name in params) {
        if (Object.prototype.hasOwnProperty.call(params, name)) merged[name] = params[name];
      }
    }
    var pluralKey = key + (count === 1 ? '.one' : '.other');
    if (lookup(pluralKey) !== undefined) return t(pluralKey, merged);
    return t(key, merged);
  }

  function applyTranslations(root) {
    var scope = root || document;
    var textNodes = scope.querySelectorAll('[data-i18n]');
    for (var i = 0; i < textNodes.length; i++) {
      var key = textNodes[i].getAttribute('data-i18n');
      var value = lookup(key);
      if (value !== undefined) textNodes[i].textContent = value;
    }
    var attrNodes = scope.querySelectorAll('[data-i18n-attr]');
    for (var j = 0; j < attrNodes.length; j++) {
      var pairs = attrNodes[j].getAttribute('data-i18n-attr').split(';');
      for (var k = 0; k < pairs.length; k++) {
        var pair = pairs[k].trim();
        var colon = pair.indexOf(':');
        if (colon < 1) continue;
        var attr = pair.slice(0, colon).trim();
        var attrValue = lookup(pair.slice(colon + 1).trim());
        if (attrValue !== undefined) attrNodes[j].setAttribute(attr, attrValue);
      }
    }
    if (scope === document) {
      var title = lookup('page.title');
      if (title !== undefined) document.title = title;
    }
  }

  function storedLanguage() {
    try {
      var stored = sessionStorage.getItem(STORAGE_KEY);
      return isSupported(stored) ? stored : null;
    } catch (e) {
      return null;
    }
  }

  function browserLanguage() {
    var candidates = (navigator.languages && navigator.languages.length)
      ? navigator.languages
      : [navigator.language || ''];
    for (var i = 0; i < candidates.length; i++) {
      var base = String(candidates[i]).toLowerCase().split('-')[0];
      if (isSupported(base)) return base;
    }
    return DEFAULT_LANGUAGE;
  }

  function syncSelect() {
    var select = document.getElementById('language-select');
    if (select && select.value !== currentLanguage) select.value = currentLanguage;
  }

  function notify() {
    for (var i = 0; i < listeners.length; i++) {
      try {
        listeners[i](currentLanguage);
      } catch (e) {
        if (window.console) console.error(e);
      }
    }
    try {
      document.dispatchEvent(new CustomEvent('i18n:languagechange', { detail: { language: currentLanguage } }));
    } catch (e) {
      /* ignore */
    }
  }

  function setLanguage(code) {
    var language = isSupported(code) ? code : DEFAULT_LANGUAGE;
    return Promise.all([loadCatalog(DEFAULT_LANGUAGE), loadCatalog(language)]).then(function () {
      currentLanguage = language;
      try {
        sessionStorage.setItem(STORAGE_KEY, language);
      } catch (e) {
        /* storage unavailable: choice just is not remembered */
      }
      document.documentElement.setAttribute('lang', language);
      applyTranslations();
      syncSelect();
      notify();
      return language;
    });
  }

  function getLanguage() {
    return currentLanguage;
  }

  function onLanguageChange(callback) {
    listeners.push(callback);
    return function () {
      var index = listeners.indexOf(callback);
      if (index !== -1) listeners.splice(index, 1);
    };
  }

  function whenDomReady() {
    if (document.readyState !== 'loading') return Promise.resolve();
    return new Promise(function (resolve) {
      document.addEventListener('DOMContentLoaded', resolve, { once: true });
    });
  }

  var ready = whenDomReady()
    .then(function () {
      var select = document.getElementById('language-select');
      if (select) {
        select.addEventListener('change', function () {
          setLanguage(select.value);
        });
      }
      return setLanguage(storedLanguage() || browserLanguage());
    })
    .catch(function () {
      /* keep the English text from the HTML */
    })
    .then(function () {
      document.documentElement.classList.remove(LOADING_CLASS);
    });

  window.i18n = {
    LANGUAGES: LANGUAGES,
    ready: ready,
    t: t,
    tn: tn,
    applyTranslations: applyTranslations,
    setLanguage: setLanguage,
    getLanguage: getLanguage,
    onLanguageChange: onLanguageChange
  };
})();
