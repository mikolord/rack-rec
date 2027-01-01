/* Viora: keep one complete version of the app shell, never live or private data. */
const VERSION = '0.62.0';
const CACHE = 'rackrec-' + VERSION;
const STATIC = [
  '/index.html', '/icon.svg', '/manifest.json?v=3', '/icon.svg?v=3', '/icon-192.png?v=3',
  '/icon-512.png?v=3', '/apple-touch-icon.png?v=3', '/demo-sites.webp',
  '/app.js?v=' + VERSION, '/styles.css?v=' + VERSION,
  '/vendor/id-google.png', '/vendor/id-yandex.svg', '/vendor/id-telegram.svg',
  '/vendor/react.production.min.js', '/vendor/react-dom.production.min.js', '/vendor/hls.min.js',
];

self.addEventListener('install', event => {
  // If any file is unavailable, keep the previous working offline version.
  event.waitUntil(caches.open(CACHE)
    .then(cache => cache.addAll(STATIC))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(key => /^rackrec-\d+\.\d+\.\d+$/.test(key) && key !== CACHE)
      .map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (request.mode === 'navigate' && (url.pathname === '/' || url.pathname === '/index.html')) {
    event.respondWith(fetch(request).catch(() => caches.match('/index.html', { cacheName: CACHE })));
    return;
  }
  if (!STATIC.includes(url.pathname + url.search)) return;
  event.respondWith(caches.match(request, { cacheName: CACHE }).then(hit => hit || fetch(request)));
});
