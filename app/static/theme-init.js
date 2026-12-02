/* Anti-FOUC synchronous theme initialization (CSP script-src 'self' compliant) */
(function () {
  try {
    var pref = localStorage.getItem('ui_theme') || 'system';
    var isDark = pref === 'dark' || (pref === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
    var resolved = isDark ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', resolved);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', isDark ? '#050816' : '#090d1f');
  } catch (e) {}
})();
