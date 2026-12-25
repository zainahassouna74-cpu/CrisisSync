const CACHE = "crisissync-pwa-v16";
const SHELL = ["/", "/index.html", "/style.css?v=7", "/app.js?v=13",
  "/offline.js?v=9", "/metrics.js?v=6", "/priority.js?v=6", "/charts.js?v=5",
  "/dashboard.js?v=5", "/camp.svg", "/manifest.webmanifest"];

function isAppCode(url) {
  return url.pathname === "/" || /\.(html|js|mjs|css|webmanifest)$/.test(url.pathname);
}

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.pathname.startsWith("/api/") || url.origin !== location.origin) return;

  if (request.mode === "navigate" || isAppCode(url)) {
    event.respondWith(
      fetch(request).then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then(cache => cache.put(request, copy));
        }
        return response;
      }).catch(() => caches.match(request).then(cached => cached || caches.match("/index.html")))
    );
    return;
  }

  event.respondWith(
    caches.match(request).then(cached => cached || fetch(request).then(response => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE).then(cache => cache.put(request, copy));
      }
      return response;
    }))
  );
});
