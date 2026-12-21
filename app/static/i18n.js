/* DesDiBot — traducción al inglés aplicada sobre el DOM (español = idioma fuente). */
(function () {
  'use strict';
  var lang = document.documentElement.lang === 'en' ? 'en' : 'es';
  var buttons = Array.prototype.slice.call(document.querySelectorAll('#btn-lang, #btn-lang-auth'));
  var ATTRS = ['placeholder', 'title', 'aria-label'];
  var SKIP = { SCRIPT: true, STYLE: true, NOSCRIPT: true, CODE: true, PRE: true, TEXTAREA: true, SVG: true };

  function updateButtons() {
    for (var i = 0; i < buttons.length; i += 1) {
      var button = buttons[i];
      button.textContent = lang === 'en' ? 'ES' : 'EN';
      button.title = lang === 'en' ? 'Español' : 'English';
      button.setAttribute('aria-label', lang === 'en' ? 'Switch to Spanish' : 'Cambiar a inglés');
    }
  }

  function switchTo(target) {
    try { localStorage.setItem('desdibot_lang', target); } catch (_) { /* almacenamiento no disponible */ }
    document.cookie = 'desdibot_lang=' + target + '; Path=/; Max-Age=31536000; SameSite=Lax';
    location.assign((target === 'en' ? '/en' : '/') + location.search + location.hash);
  }

  for (var i = 0; i < buttons.length; i += 1) {
    buttons[i].addEventListener('click', function () { switchTo(lang === 'en' ? 'es' : 'en'); });
  }
  updateButtons();

  if (lang !== 'en') {
    window.DesDiI18n = { lang: 'es', refresh: function () {}, translate: function (value) { return value; } };
    return;
  }

  var data = window.DesDiI18nData || {}, exact = data.exact || {}, phrases = data.phrases || {};
  var phraseKeys = Object.keys(phrases).sort(function (a, b) { return b.length - a.length; });
  function norm(value) { return value.replace(/\s+/g, ' ').trim(); }

  function translateText(raw) {
    if (!raw) return raw;
    var match = raw.match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!match) return raw;
    var middle = match[2];
    if (!middle) return raw;
    var key = norm(middle);
    if (Object.prototype.hasOwnProperty.call(exact, key)) return match[1] + exact[key] + match[3];
    var out = middle, changed = false;
    for (var i = 0; i < phraseKeys.length; i += 1) {
      var from = phraseKeys[i], to = phrases[from];
      if (from.length >= 3 && to && out.indexOf(from) !== -1) {
        out = out.split(from).join(to);
        changed = true;
      }
    }
    return changed ? match[1] + out + match[3] : raw;
  }

  function translateAttr(element, name) {
    if (!element.hasAttribute || !element.hasAttribute(name)) return;
    var raw = element.getAttribute(name), out = translateText(raw);
    if (out !== raw) element.setAttribute(name, out);
  }

  function translateNode(node) {
    if (node.nodeType === 3) {
      var parent = node.parentElement;
      if (!parent || SKIP[parent.tagName]) return;
      var out = translateText(node.nodeValue);
      if (out !== node.nodeValue) node.nodeValue = out;
      return;
    }
    if (node.nodeType !== 1 || SKIP[node.tagName]) return;
    for (var i = 0; i < ATTRS.length; i += 1) translateAttr(node, ATTRS[i]);
    for (var child = node.firstChild; child; child = child.nextSibling) translateNode(child);
  }

  translateNode(document.body);
  if (document.title) document.title = translateText(document.title);
  new MutationObserver(function (mutations) {
    for (var i = 0; i < mutations.length; i += 1) {
      var mutation = mutations[i];
      if (mutation.type === 'characterData') translateNode(mutation.target);
      else if (mutation.type === 'attributes') translateAttr(mutation.target, mutation.attributeName);
      else for (var j = 0; j < mutation.addedNodes.length; j += 1) translateNode(mutation.addedNodes[j]);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });

  window.DesDiI18n = { lang: 'en', refresh: function () { translateNode(document.body); }, translate: translateText };
})();
