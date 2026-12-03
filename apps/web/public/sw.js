/* KavuSalama service worker.
 *
 * - Caches the application shell (pages, JS/CSS, icons) so the app opens offline.
 * - NEVER caches API responses here: /api is always network-only. Previously viewed records
 *   are stored per user in IndexedDB by the app itself and clearly labelled as cached.
 * - Never stores credentials (the session cookie is HttpOnly and not readable here).
 * - Background Sync is not used: support is limited (Chromium only). The app syncs its
 *   outbox when it is open and online.
 */
const VERSION = "ks-v2";
const SHELL_CACHE = `${VERSION}-shell`;
const PAGE_CACHE = `${VERSION}-pages`;
const STATIC_CACHE = `${VERSION}-static`;
const PRECACHE = [
  "/offline",
  "/login",
  "/manifest.webmanifest",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];

/* A cached page is only usable offline if its JavaScript and CSS are cached too: pages
 * warmed in the background were never opened, so their chunks were never requested. */
const ASSET_RE = /\/_next\/static\/[^"'\s\\]+/g;

async function cacheAssetsOf(response) {
  try {
    const html = await response.clone().text();
    const assets = [...new Set(html.match(ASSET_RE) || [])];
    const cache = await caches.open(STATIC_CACHE);
    await Promise.all(
      assets.map(async (path) => {
        if (await cache.match(path)) return;
        const r = await fetch(path);
        if (r.ok) await cache.put(path, r);
      }),
    );
  } catch {
    /* best effort */
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then(async (cache) => {
        await cache.addAll(PRECACHE);
        const offline = await cache.match("/offline");
        if (offline) await cacheAssetsOf(offline);
      })
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => !k.startsWith(VERSION)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

function isHtml(response) {
  return (response.headers.get("content-type") || "").includes("text/html");
}

async function cachePage(request, response) {
  if (response.ok && !response.redirected && isHtml(response)) {
    const cache = await caches.open(PAGE_CACHE);
    const url = new URL(request.url);
    await cache.put(url.origin + url.pathname, response.clone());
  }
  return response;
}

async function handleNavigation(request) {
  try {
    const response = await fetch(request);
    return await cachePage(request, response);
  } catch {
    const url = new URL(request.url);
    const cached =
      (await caches.match(url.origin + url.pathname, { ignoreSearch: true })) ||
      (await caches.match(request, { ignoreSearch: true }));
    return cached || (await caches.match("/offline")) || Response.error();
  }
}

async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) (await caches.open(STATIC_CACHE)).put(request, response.clone());
  return response;
}

async function staleWhileRevalidate(request) {
  const cache = await caches.open(STATIC_CACHE);
  const cached = await cache.match(request);
  const network = fetch(request)
    .then((response) => {
      if (response.ok) cache.put(request, response.clone());
      return response;
    })
    .catch(() => cached);
  return cached || network;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // network only, handled by the app
  if (request.headers.get("RSC") === "1") return; // Next.js falls back to a full navigation offline
  if (request.mode === "navigate") {
    event.respondWith(handleNavigation(request));
    return;
  }
  if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(cacheFirst(request));
    return;
  }
  if (url.pathname.startsWith("/icons/") || url.pathname === "/manifest.webmanifest") {
    event.respondWith(staleWhileRevalidate(request));
  }
});

/* The app asks us to keep its main screens available offline after sign-in. */
self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type !== "WARM" || !Array.isArray(data.urls)) return;
  event.waitUntil(
    Promise.all(
      data.urls
        .filter((u) => typeof u === "string" && u.startsWith("/") && !u.startsWith("/api/"))
        .map((u) =>
          fetch(u, { credentials: "same-origin" })
            .then((r) => cachePage(new Request(new URL(u, self.location.origin)), r))
            .then((r) => (r.ok && isHtml(r) ? cacheAssetsOf(r) : undefined))
            .catch(() => undefined),
        ),
    ),
  );
});
