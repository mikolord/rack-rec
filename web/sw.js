/* Rack Rec — offline cache for the installed app (PWA).
   The static files are cached under the version name; a new version drops the old cache.
   Live data (API, live video, recordings) is never cached. */
const VERSION = '0.45.0';
const CACHE = 'rackrec-' + VERSION;
const STATIC = [
  '/', '/index.html', '/manifest.json', '/icon.svg', '/icon-192.png', '/icon-512.png', '/apple-touch-icon.png',
  '/app.js?v=' + VERSION, '/styles.css?v=' + VERSION,
  '/vendor/react.production.min.js', '/vendor/react-dom.production.min.js', '/vendor/hls.min.js',
];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE)
    .then(cache => cache.addAll(STATIC).catch(() => undefined))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // live data is never served from the cache
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/live/') ||
      url.pathname.startsWith('/rec/') || url.pathname.startsWith('/s/')) return;
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).catch(() => caches.match('/index.html')));
    return;
  }
  event.respondWith(caches.match(request).then(hit => hit || fetch(request).then(response => {
    if (response && response.ok && response.type === 'basic') {
      const copy = response.clone();
      caches.open(CACHE).then(cache => cache.put(request, copy));
    }
    return response;
  })));
});
