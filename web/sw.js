const version = "blasters-BUILD_HASH";
self.addEventListener("install", event => event.waitUntil(
  caches.open(version).then(cache => cache.addAll([
    "./", "index.html", "game.html", "scores.js", "bad-guy-blaster.apk", "bad-guy-blaster.tar.gz", "favicon.png", "game.webmanifest"
  ]))
));
self.addEventListener("activate", event => event.waitUntil((async () => {
  for (const key of await caches.keys())
    if (key.startsWith("blasters-") && key !== version) await caches.delete(key);
  await self.clients.claim();
})()));
self.addEventListener("fetch", event => {
  const request = event.request, url = new URL(request.url);
  const runtime = url.origin === "https://pygame-web.github.io" && url.pathname.startsWith("/cdn/");
  if (request.method !== "GET" || (!runtime && (url.origin !== location.origin || url.pathname.startsWith("/api/")))) return;
  event.respondWith((async () => {
    const cache = await caches.open(runtime ? "pygbag-runtime-v1" : version);
    const hit = await cache.match(request, {ignoreSearch:true});
    // Pages redirects game.html to /game. Navigations need an unredirected response.
    if (hit?.redirected && request.mode === "navigate") {
      return new Response(hit.body, {headers:hit.headers, status:hit.status});
    }
    if (hit) return hit;
    const response = await fetch(request);
    if (response.status === 200 || response.type === "opaque") {
      try { await cache.put(request,response.clone()); } catch { /* Keep online play available. */ }
    }
    return response;
  })());
});
