/* Shows an alert that came while the page was shut, on phones that don't by themselves (before iOS 18.4, and Android).
   What is in it is written by jarvis/phone_alerts.py. Something must always be shown, or the phone stops taking them. */
self.addEventListener("push", (e) => {
  let it = {};
  try { it = e.data.json().notification; } catch { /* not readable: say that something came */ }
  e.waitUntil(self.registration.showNotification(it.title || "Jarvis", { body: it.body || "Open me to see what came.", icon: "/icon.png" }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((open) => (open.length ? open[0].focus() : self.clients.openWindow("/"))));
});

/* Only the empty page and its static assets. A pairing query is never used as a cache key. */
const SHELL = "jarvis-phone-1";
const ASSETS = ["/", "/phone.css", "/phone.js", "/outbox.js", "/buttons.js", "/lesson.js", "/mic.js", "/icon.png", "/saira.woff2",
  "/markdown.js", "/board.js", "/needs.js", "/friday.js", "/own.js", "/holo.js", "/party.js", "/track.js",
  "/vision.js", "/solid.js", "/table.js", "/sketch.js", "/scan.js", "/remote.js", "/vision.css",
  "/party.css", "/table.css", "/sketch.css", "/scan.css", "/remote.css"];
self.addEventListener("install", e => e.waitUntil((async () => {
  const cache = await caches.open(SHELL);
  await cache.addAll(ASSETS);
  await self.skipWaiting();
})()));
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const r = e.request, url = new URL(r.url);
  if (r.method !== "GET" || url.origin !== self.location.origin || r.headers.has("Authorization") || !ASSETS.includes(url.pathname)) return;
  e.respondWith((async () => {
    const cache = await caches.open(SHELL);
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 30000);
    try {
      const got = await fetch(r, { signal: controller.signal, redirect: "error" });
      if (got.status >= 500) return (await cache.match(url.pathname)) || got;
      if (got.ok && !url.search && got.status === 200) {
        try { await cache.put(url.pathname, got.clone()); } catch { /* an update can wait */ }
      }
      return got;  // in particular never replace an access refusal
    } catch (error) {
      const off = await cache.match(url.pathname);
      if (off) return off;
      throw error;
    } finally { clearTimeout(timer); }
  })());
});
