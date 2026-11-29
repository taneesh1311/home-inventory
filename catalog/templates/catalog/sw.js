const cacheName = 'yewberry-shell-v42';
const assets = ['style.css','app.js','scanner.js','vendor/jsQR.js','offline.html','brand/manifest.webmanifest','brand/favicon.svg','brand/favicon.ico','brand/apple-touch-icon.png','brand/app-192.png','brand/app-512.png','brand/maskable-192.png','brand/maskable-512.png'].map(name => '/static/catalog/' + name);
self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(cacheName);
  await cache.addAll(assets);
  await self.skipWaiting();
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const key of await caches.keys()) {
    if ((key.startsWith('yewberry-shell-') || key.startsWith('yewbery-house-shell-')) && key !== cacheName) await caches.delete(key);
  }
  await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || event.request.method !== 'GET') return;
  if (event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).catch(() => caches.match('/static/catalog/offline.html')));
  } else if (assets.includes(url.pathname)) {
    // Network first so a new release reaches the phone at once; the cache is only for offline.
    event.respondWith(fetch(event.request).then(response => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(cacheName).then(cache => cache.put(url.pathname, copy));
      }
      return response;
    }).catch(() => caches.match(url.pathname)));
  }
});
