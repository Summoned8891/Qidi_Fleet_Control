/* QIDI Fleet Control — Theme Switcher (persisted in localStorage) */
(function () {
  const STORAGE_KEY = 'qidi_fleet_theme';
  const THEMES = [
    { id: 'midnight', label: 'Theme: Midnight Slate' },
    { id: 'workshop', label: 'Theme: Workshop Carbon' },
    { id: 'industrial', label: 'Theme: Industrial CNC' },
    { id: 'cyber', label: 'Theme: Neon Cyberdeck' },
    { id: 'nordic', label: 'Theme: Nordic Frost' },
    { id: 'olive', label: 'Theme: Tactical Olive' },
    { id: 'daylight', label: 'Theme: Clean Daylight' },
    { id: 'crt', label: 'Theme: CRT Terminal' },
  ];

  const validIds = new Set(THEMES.map(t => t.id));

  function getSavedTheme() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved && validIds.has(saved)) return saved;
    } catch {
      // ignore storage errors
    }
    return 'midnight';
  }

  function applyTheme(themeId) {
    const chosen = validIds.has(themeId) ? themeId : 'midnight';
    document.documentElement.dataset.theme = chosen;
    try {
      localStorage.setItem(STORAGE_KEY, chosen);
    } catch {
      // ignore storage errors
    }
    const sel = document.getElementById('theme-select');
    if (sel && sel.value !== chosen) sel.value = chosen;
    window.dispatchEvent(new CustomEvent('klipper-theme-change', { detail: { theme: chosen } }));
  }

  applyTheme(getSavedTheme());

  function initSelector() {
    const sel = document.getElementById('theme-select');
    if (!sel) return;
    sel.innerHTML = THEMES.map(t => `<option value="${t.id}">${t.label}</option>`).join('');
    sel.value = getSavedTheme();
    sel.addEventListener('change', () => applyTheme(sel.value));
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSelector);
  } else {
    initSelector();
  }
})();
