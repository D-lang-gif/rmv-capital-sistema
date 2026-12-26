/* RMV Capital · service worker de la app instalable.
 * Solo guarda en caché archivos estáticos del propio portal (HTML, JS, CSS, íconos, manifest).
 * NUNCA guarda respuestas de la API ni de otros dominios: todo lo que viene del servidor
 * de RMV (relé https://rmv-api.rmv-201258.workers.dev) siempre va directo a la red. */
const VERSION = "rmv-pwa-v6";
const BASE = new URL(self.registration.scope).pathname;
const BASICOS = [BASE, BASE + "index.html", BASE + "manifest.webmanifest", BASE + "favicon.svg",
  BASE + "iconos/icono-192.png", BASE + "iconos/icono-512.png", BASE + "iconos/apple-touch-icon.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(BASICOS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

function esEstatico(url) {
  if (url.origin !== self.location.origin) return false;
  if (!url.pathname.startsWith(BASE)) return false;
  if (url.pathname.includes("/api/")) return false;
  return /\.(js|css|svg|png|webmanifest)$/.test(url.pathname) || url.pathname === BASE || url.pathname === BASE + "index.html";
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return; // API y terceros: red directa, sin caché
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).then((r) => {
      if (r && r.ok) { const copia = r.clone(); caches.open(VERSION).then((c) => c.put(BASE + "index.html", copia)); }
      return r;
    }).catch(() => caches.match(BASE + "index.html")));
    return;
  }
  if (!esEstatico(url)) return;
  e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => {
    if (r && r.ok && r.type === "basic") { const copia = r.clone(); caches.open(VERSION).then((c) => c.put(req, copia)); }
    return r;
  })));
});
