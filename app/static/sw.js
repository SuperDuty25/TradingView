/* DesDiBot service worker: cachea solo el shell estático, nunca la API. */
const CACHE = 'desdibot-shell-v57';
const ASSETS = [
  '/', '/en', '/index.html', '/styles.css', '/theme.css', '/testnet.css', '/account.css', '/chart-studio.css', '/theme-init.js', '/locale-init.js', '/i18n.js', '/i18n-en.js', '/app.js', '/chart.js', '/vendor/lightweight-charts.js', '/manifest.webmanifest',
  '/favicon.ico', '/brand/favicon-light.png', '/brand/favicon-dark.png',
  '/brand/desdibot-wordmark-light.png', '/brand/desdibot-wordmark-dark.png',
  '/brand/desdibot-monogram-light.png', '/brand/desdibot-monogram-dark.png',
  '/brand/exchanges/okx.svg', '/brand/exchanges/binance.svg',
  '/icons/icon-180.png', '/icons/icon-192.png', '/icons/icon-512.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;
  // Shell con estrategia network-first: si el backend local está disponible, siempre
  // entrega la versión actual; el caché solo permite abrir la interfaz sin red.
  event.respondWith(
    fetch(request).then((response) => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {});
      }
      return response;
    }).catch(async () => {
      const cached = await caches.match(request, { ignoreSearch: true });
      if (cached) return cached;
      if (request.mode === 'navigate') return caches.match('/index.html');
      return new Response('Sin conexión con el backend local.', { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
    })
  );
});

// Web Push: el backend solo envía el aviso; abrir o tocar nunca ejecuta órdenes.
self.addEventListener('push', (event) => {
  let payload = {};
  try { payload = event.data ? event.data.json() : {}; } catch (_) { payload = { body: event.data ? event.data.text() : '' }; }
  const title = String(payload.title || 'DesDiBot');
  const options = {
    body: String(payload.body || 'Nuevo aviso de DesDiBot.'),
    icon: payload.icon || '/icons/icon-192.png',
    badge: payload.badge || '/icons/icon-192.png',
    tag: payload.tag || ('desdibot-' + Date.now()),
    timestamp: Number(payload.timestamp) || Date.now(),
    data: { url: payload.url || '/#dashboard', event: payload.data && payload.data.event || '', log_id: payload.data && payload.data.log_id || null },
    requireInteraction: !!payload.requireInteraction,
    renotify: !!payload.renotify,
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  let target;
  try { target = new URL((event.notification.data && event.notification.data.url) || '/#dashboard', self.location.origin); }
  catch (_) { target = new URL('/#dashboard', self.location.origin); }
  if (target.origin !== self.location.origin) target = new URL('/#dashboard', self.location.origin);
  const view = (target.hash || '#dashboard').replace('#', '');
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const client of windows) {
      if (new URL(client.url).origin !== self.location.origin) continue;
      if ('focus' in client) { try { await client.focus(); } catch (_) { /* sigue con el mensaje */ } }
      client.postMessage({ type: 'desdibot:navigate', view: ['dashboard', 'okx', 'testnet'].includes(view) ? view : 'dashboard' });
      return;
    }
    await self.clients.openWindow(target.href);
  })());
});
