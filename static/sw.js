const CACHE = "cacciaprezzi-v29";
const VERSION = "?v=29";  // la stessa di index.html: cambiarle insieme a ogni modifica dei file
const SCRIPTS = ["native", "base", "account", "navigation", "search", "price-notes", "results", "coupons", "codes", "wishlist", "import",
  "trend", "settings", "export-list", "recovery", "signup", "delete-account", "release-notes", "app"];
const SHELL = ["/", "/style.css" + VERSION, ...SCRIPTS.map(n => `/js/${n}.js${VERSION}`), "/manifest.webmanifest",
  "/icons/icon.svg" + VERSION, "/icons/icon-192.png" + VERSION];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  // Rete prima (così l'app è sempre aggiornata), cache se il server non risponde.
  e.respondWith(
    fetch(e.request).then(r => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
      return r;
    }).catch(() => caches.match(e.request).then(r => r || caches.match("/")))
  );
});

self.addEventListener("push", e => {
  let d = {};
  try { d = e.data.json(); } catch { d = { title: "Cacciaprezzi", body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Cacciaprezzi", {
    body: d.body || "", icon: "/icons/icon-192.png" + VERSION, badge: "/icons/badge-96.png" + VERSION,
    data: { url: d.url || "/" }, tag: d.url || "prezzi",
  }));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const target = e.notification.data && e.notification.data.url || "/";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
    for (const c of list) { if ("focus" in c) { c.navigate(target); return c.focus(); } }
    return self.clients.openWindow(target);
  }));
});
