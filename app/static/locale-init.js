(function () {
  'use strict';
  var key = 'desdibot_lang', saved = '';
  try { saved = localStorage.getItem(key) || ''; } catch (_) { /* almacenamiento no disponible */ }
  if (!saved) {
    var cookie = document.cookie.match(/(?:^|;\s*)desdibot_lang=(en|es)/);
    if (cookie) saved = cookie[1];
  }
  var path = location.pathname.replace(/\/+$/, '') || '/';
  var isEn = path === '/en';
  // En la raíz, el idioma guardado manda; si no hay preferencia, decide el
  // idioma del dispositivo (español -> español; inglés u otro -> inglés).
  if (!isEn && (path === '/' || path === '/index.html')) {
    var deviceEnglish = !saved && !/^es(?:-|$)/i.test(navigator.language || '');
    if (saved === 'en' || deviceEnglish) {
      location.replace('/en' + location.search + location.hash);
      return;
    }
  }
  document.documentElement.lang = isEn ? 'en' : (saved === 'en' ? 'en' : 'es');
})();
