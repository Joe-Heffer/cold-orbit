// Service worker: makes the page installable and keeps a copy of what it has loaded, so an
// installed game still opens on a poor connection. Network first, so a new build is always
// picked up when online; the cache is only a fallback. Pyodide comes from its CDN and is
// left to the browser's own cache.

const CACHE = "cold-orbit-v2";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (ev) => {
  ev.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (ev) => {
  const req = ev.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || req.headers.has("range") || (url.protocol !== "http:" && url.protocol !== "https:") || url.origin !== location.origin) return;
  ev.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res.ok && res.status === 200) {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
      }
      return res;
    } catch (err) {
      const hit = await caches.match(req);
      if (hit) return hit;
      throw err;
    }
  })());
});
