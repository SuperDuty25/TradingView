(function () {
  'use strict';
  var theme = 'dark';
  try {
    var saved = localStorage.getItem('desdibot_theme');
    if (saved === 'light' || saved === 'dark') theme = saved;
  } catch (_) { /* almacenamiento no disponible */ }
  document.documentElement.dataset.theme = theme;
  var favicon = document.getElementById('favicon');
  if (favicon) favicon.href = '/brand/favicon-' + theme + '.png';
  var meta = document.getElementById('theme-color-meta');
  if (meta) meta.content = theme === 'light' ? '#f2f8f5' : '#08110f';
})();
