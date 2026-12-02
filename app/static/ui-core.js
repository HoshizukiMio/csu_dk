/**
 * Universal UI Micro-Utilities (ui-core.js)
 * Domain-neutral browser utilities:
 *   1. Dual-Theme Glass Controller: UI.theme.set('light' | 'dark' | 'system'), UI.theme.toggle()
 *      - 'light': White-Frost Translucent Glass
 *      - 'dark':  Smoked-Navy Frosted Glass
 *   2. Safe HTML escaping: UI.escapeHtml(str)
 *   3. Delegated clipboard copy via [data-copy="..."] + Toast feedback
 *   4. Accessible Modal & Popover open/close with Escape & click-outside support
 *   5. Optional lightweight declarative i18n: UI.i18n.init({ zh, en })
 */
(function () {
  const THEME_STORAGE_KEY = 'ui_theme';
  const THEME_COLORS = { dark: '#050816', light: '#090d1f' };
  const darkMedia = window.matchMedia
    ? window.matchMedia('(prefers-color-scheme: dark)')
    : { matches: true };

  function getSavedThemePref() {
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    } catch {}
    return 'system';
  }

  let themePref = getSavedThemePref();

  function resolveTheme(pref = themePref) {
    if (pref === 'light' || pref === 'dark') return pref;
    return darkMedia.matches ? 'dark' : 'light';
  }

  function applyTheme(pref = themePref) {
    const resolved = resolveTheme(pref);
    document.documentElement.setAttribute('data-theme', resolved);

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute('content', THEME_COLORS[resolved]);
    }

    document.querySelectorAll('[data-theme-btn]').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.themeBtn === pref);
    });

    window.dispatchEvent(
      new CustomEvent('theme-change', { detail: { preference: pref, theme: resolved } })
    );
  }

  function setTheme(pref) {
    if (pref !== 'light' && pref !== 'dark' && pref !== 'system') return;
    themePref = pref;
    try {
      localStorage.setItem(THEME_STORAGE_KEY, pref);
    } catch {}
    applyTheme(pref);
  }

  function toggleTheme() {
    setTheme(resolveTheme() === 'dark' ? 'light' : 'dark');
  }

  if (typeof darkMedia.addEventListener === 'function') {
    darkMedia.addEventListener('change', () => {
      if (themePref === 'system') applyTheme('system');
    });
  }

  applyTheme(themePref);
  document.addEventListener('DOMContentLoaded', () => applyTheme(themePref));

  /* ==================== OPTIONAL LIGHTWEIGHT I18N ==================== */
  let localeKey = 'ui_locale';
  let dict = {
    zh: { common: { copied: '已复制到剪贴板' } },
    en: { common: { copied: 'Copied to clipboard' } },
  };

  function detectLocale() {
    try {
      const saved = localStorage.getItem(localeKey);
      if (saved === 'zh' || saved === 'en') return saved;
    } catch {}
    const nav = (navigator.language || 'zh').toLowerCase();
    return nav.startsWith('zh') ? 'zh' : 'en';
  }

  let currentLocale = detectLocale();

  function lookup(obj, path) {
    return String(path)
      .split('.')
      .reduce((acc, k) => (acc != null ? acc[k] : undefined), obj);
  }

  function t(key, vars) {
    let val = lookup(dict[currentLocale], key);
    if (val === undefined) val = lookup(dict.zh, key);
    if (typeof val !== 'string') return key;
    if (!vars) return val;
    return val.replace(/\{(\w+)\}/g, (_, k) =>
      vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : `{${k}}`
    );
  }

  function applyStaticI18n() {
    document.documentElement.lang = currentLocale === 'en' ? 'en' : 'zh-CN';
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder));
    });
    document.querySelectorAll('[data-i18n-title]').forEach((el) => {
      el.setAttribute('title', t(el.dataset.i18nTitle));
    });
    document.querySelectorAll('[data-lang-btn]').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.langBtn === currentLocale);
    });
  }

  function setLocale(lang) {
    if (lang !== 'zh' && lang !== 'en') return;
    currentLocale = lang;
    try {
      localStorage.setItem(localeKey, lang);
    } catch {}
    applyStaticI18n();
    window.dispatchEvent(new CustomEvent('locale-change', { detail: { locale: lang } }));
  }

  function initI18n(messages, storageKey) {
    if (storageKey) {
      localeKey = storageKey;
      currentLocale = detectLocale();
    }
    if (messages) {
      dict = {
        zh: { ...dict.zh, ...(messages.zh || {}) },
        en: { ...dict.en, ...(messages.en || {}) },
      };
    }
    applyStaticI18n();
  }

  /* ==================== DOM & OVERLAY UTILITIES ==================== */
  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, (m) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[m]));
  }

  function ensureToastEl() {
    let el = document.getElementById('ui-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'ui-toast';
      el.className = 'toast';
      el.setAttribute('role', 'status');
      el.setAttribute('aria-live', 'polite');
      document.body.appendChild(el);
    }
    return el;
  }

  function showToast(msg, durationMs = 2200) {
    const el = ensureToastEl();
    el.textContent = msg;
    el.classList.add('is-visible');
    clearTimeout(window.__uiToastTimer);
    window.__uiToastTimer = setTimeout(() => el.classList.remove('is-visible'), durationMs);
  }

  async function copyText(text, customMsg) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    showToast(customMsg || t('common.copied'));
  }

  function openModal(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
  }

  function closeModal(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.add('hidden');
    if (!document.querySelector('.modal-backdrop:not(.hidden)')) {
      document.body.style.overflow = '';
    }
  }

  function closeAllPopovers() {
    document.querySelectorAll('.popover').forEach((p) => p.classList.add('hidden'));
  }

  function togglePopover(popoverId, ev) {
    if (ev) ev.stopPropagation();
    const pop = document.getElementById(popoverId);
    if (!pop) return;
    const willOpen = pop.classList.contains('hidden');
    closeAllPopovers();
    pop.classList.toggle('hidden', !willOpen);
  }

  document.addEventListener('click', (ev) => {
    const copyBtn = ev.target.closest?.('[data-copy]');
    if (copyBtn) {
      ev.stopPropagation();
      copyText(copyBtn.getAttribute('data-copy') || '');
      return;
    }
    const themeBtn = ev.target.closest?.('[data-theme-btn]');
    if (themeBtn) {
      setTheme(themeBtn.dataset.themeBtn);
      return;
    }
    if (!ev.target.closest?.('.popover')) {
      closeAllPopovers();
    }
  });

  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') {
      closeAllPopovers();
      document.querySelectorAll('.modal-backdrop:not(.hidden)').forEach((m) => {
        m.classList.add('hidden');
      });
      document.body.style.overflow = '';
    }
  });

  window.UI = {
    theme: {
      get preference() {
        return themePref;
      },
      get current() {
        return resolveTheme();
      },
      set: setTheme,
      toggle: toggleTheme,
      apply: applyTheme,
    },
    escapeHtml,
    showToast,
    copyText,
    openModal,
    closeModal,
    togglePopover,
    closeAllPopovers,
    i18n: {
      get locale() {
        return currentLocale;
      },
      init: initI18n,
      t,
      setLocale,
      apply: applyStaticI18n,
    },
  };
})();
