/* Minimal service worker — caching only.
   OneSignal uses its own worker (OneSignalSDKWorker.js) for push. */
const CACHE = 'moju-v2';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) =>
      cache.addAll(['/', '/static/css/style.css', '/static/js/app.js', '/static/img/placeholder.svg']).catch(() => {})
    )
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
    return;
  }
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(event.request).then((c) =>
        c ||
        fetch(event.request).then((r) => {
          const clone = r.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, clone));
          return r;
        })
      )
    );
  }
});
