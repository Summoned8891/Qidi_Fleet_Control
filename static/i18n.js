/* QIDI Fleet Control — Lightweight i18n Loader (18 languages, localStorage persisted) */
(function () {
  const STORAGE_KEY = 'qidi_fleet_lang';
  const RTL_LANGS = new Set(['ar']);
  const LANGUAGES = [
    { id: 'en', label: 'English' },
    { id: 'pl', label: 'Polski' },
    { id: 'csb', label: 'Kaszëbsczi (Kashubian)' },
    { id: 'de', label: 'Deutsch' },
    { id: 'es', label: 'Español' },
    { id: 'fr', label: 'Français' },
    { id: 'it', label: 'Italiano' },
    { id: 'pt', label: 'Português' },
    { id: 'el', label: 'Ελληνικά' },
    { id: 'uk', label: 'Українська' },
    { id: 'sv', label: 'Svenska' },
    { id: 'da', label: 'Dansk' },
    { id: 'nb', label: 'Norsk' },
    { id: 'hi', label: 'हिन्दी' },
    { id: 'ar', label: 'العربية' },
    { id: 'zh', label: '中文' },
    { id: 'ja', label: '日本語' },
    { id: 'ko', label: '한국어' },
  ];
  const validIds = new Set(LANGUAGES.map(l => l.id));
  let dict = {};
  let currentLang = 'en';

  function getSavedLang() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved && validIds.has(saved)) return saved;
    } catch {
      // ignore storage errors
    }
    return 'en';
  }

  function t(key, fallback) {
    return (dict && Object.prototype.hasOwnProperty.call(dict, key)) ? dict[key] : (fallback || key);
  }

  function applyDomTranslations() {
    document.documentElement.lang = currentLang;
    document.documentElement.dir = RTL_LANGS.has(currentLang) ? 'rtl' : 'ltr';
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const key = el.getAttribute('data-i18n');
      if (key && Object.prototype.hasOwnProperty.call(dict, key)) {
        el.textContent = dict[key];
      }
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
      const key = el.getAttribute('data-i18n-placeholder');
      if (key && Object.prototype.hasOwnProperty.call(dict, key)) {
        el.setAttribute('placeholder', dict[key]);
      }
    });
    window.dispatchEvent(new CustomEvent('fleet-lang-change', { detail: { lang: currentLang } }));
  }

  async function setLanguage(langId) {
    const chosen = validIds.has(langId) ? langId : 'en';
    currentLang = chosen;
    try {
      localStorage.setItem(STORAGE_KEY, chosen);
    } catch {
      // ignore storage errors
    }
    const sel = document.getElementById('lang-select');
    if (sel && sel.value !== chosen) sel.value = chosen;
    try {
      const res = await fetch(`/static/i18n/${chosen}.json`, { cache: 'no-cache' });
      if (res.ok) {
        dict = await res.json();
      }
    } catch {
      dict = {};
    }
    applyDomTranslations();
  }

  function initSelector() {
    const sel = document.getElementById('lang-select');
    if (sel) {
      sel.innerHTML = LANGUAGES.map(l => `<option value="${l.id}">${l.label}</option>`).join('');
      sel.value = currentLang;
      sel.addEventListener('change', () => setLanguage(sel.value));
    }
    setLanguage(getSavedLang());
  }

  window.fleetI18n = { t, setLanguage, getLang: () => currentLang, applyDomTranslations };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSelector);
  } else {
    initSelector();
  }
})();
