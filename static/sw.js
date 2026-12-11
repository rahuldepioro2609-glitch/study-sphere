const CACHE_NAME = "studysphere-static-v2";
const STATIC_ASSETS = [
  "/manifest.json",
  "/static/images/icons/icon-192.png",
  "/static/images/icons/icon-512.png",
  "/static/images/illustrations/hero-student.svg",
  "/static/images/illustrations/focus-sprout.svg",
  "/static/images/illustrations/empty-desk.svg",
];
const CACHEABLE_CDN_HOSTS = new Set([
  "cdn.jsdelivr.net",
  "fonts.googleapis.com",
  "fonts.gstatic.com",
]);

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  // Cache-first for local static assets & external CDN libs (Bootstrap, Chart.js, Google Fonts)
  if ((url.origin === self.location.origin && url.pathname.startsWith("/static/")) || CACHEABLE_CDN_HOSTS.has(url.hostname)) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((resp) => {
          if (resp && (resp.ok || resp.type === "opaque")) {
            const clone = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, clone));
          }
          return resp;
        }).catch(() => cached);
      })
    );
    return;
  }

  if (url.origin !== self.location.origin) return;

  // Network-first for dynamic HTML/API routes (preserves live auth & CSRF)
  event.respondWith(
    fetch(req).catch(() =>
      new Response(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Offline · StudySphere</title><style>body{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;background:#f6f8f4;color:#132a23;text-align:center;padding:24px}div{max-width:360px;background:#fff;padding:28px;border-radius:18px;box-shadow:0 12px 32px rgba(15,23,42,.08)}button{margin-top:14px;border:0;border-radius:10px;padding:10px 18px;background:#0f766e;color:#fff;font-weight:700;cursor:pointer}</style></head><body><div><h2>You are offline</h2><p>Reconnect to the internet to sync your StudySphere workspace.</p><button onclick="location.reload()">Try Again</button></div></body></html>',
        { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }
      )
    )
  );
});
