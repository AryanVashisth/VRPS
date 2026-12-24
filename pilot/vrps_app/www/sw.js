// Offline cache for the installable web app. Same-origin files only: weather requests to
// Open-Meteo are never cached or intercepted. The cache name changes whenever any bundled
// file changes (it is derived from integrity.json), so updates replace old files.
const SHELL = ['./', './index.html', './css/app.css', './js/app.js', './js/runtime.js', './js/weather.js', './js/i18n.js', './js/icons.js',
  './fonts/Mukta-Regular.ttf', './fonts/Mukta-SemiBold.ttf', './fonts/Mukta-ExtraBold.ttf',
  './js/engine/milletiq.js', './js/engine/disease.js', './js/engine/quality.js', './js/engine/cam.js',
  './js/engine/risk.js', './manifest.webmanifest', './integrity.json',
  './icons/icon-192.png', './icons/icon-512.png', './icons/apple-touch-icon.png'];

async function cacheName() {
  const r = await fetch('./integrity.json', { cache: 'no-store' });
  const text = await r.text();
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return 'vrps-' + Array.from(new Uint8Array(d).slice(0, 8), (b) => b.toString(16).padStart(2, '0')).join('');
}

self.addEventListener('install', (e) => {
  e.waitUntil((async () => {
    const name = await cacheName();
    const files = Object.keys(await (await fetch('./integrity.json', { cache: 'no-store' })).json()).map((p) => './' + p);
    const c = await caches.open(name);
    await c.addAll([...SHELL, ...files]);
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    const keep = await cacheName().catch(() => null);
    if (keep) for (const k of await caches.keys()) if (k !== keep) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  e.respondWith((async () => {
    const hit = await caches.match(e.request, { ignoreSearch: true });
    if (hit) return hit;
    return fetch(e.request);
  })());
});
