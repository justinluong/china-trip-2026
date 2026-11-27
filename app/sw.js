// Caches the whole app on first load so it runs with no connection.
// __BUILD__ changes whenever the content changes, which makes the browser install a fresh cache.
const PREFIX = "china-trip-__VARIANT__-";
const CACHE = PREFIX + "__BUILD__";
const ASSETS = ["./", "index.html", "manifest.webmanifest", "icon-180.png", "icon-512.png", "__EXTRA_ASSETS__"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      // cache: "reload" skips the browser HTTP cache, so an update never stores a stale copy.
      .then((cache) => cache.addAll(ASSETS.map((url) => new Request(url, { cache: "reload" }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k.startsWith(PREFIX) && k !== CACHE).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  event.respondWith(
    caches.match(event.request, { ignoreSearch: true }).then((hit) => hit || fetch(event.request)),
  );
});
