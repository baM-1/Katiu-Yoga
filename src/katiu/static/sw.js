// Service worker mínimo de Katiu Yoga.
// - Estáticos (CSS, JS, fuentes, iconos): "stale-while-revalidate" → abre al instante con la
//   copia guardada y, por detrás, descarga la nueva; así un despliegue llega en la siguiente apertura.
// - Páginas: "network first" con PACIENCIA LIMITADA. Antes esperaba a la red sin límite: si el
//   servidor estaba dormido (Fly lo apaga cuando nadie lo usa) o la cobertura era mala, el móvil
//   se quedaba en blanco hasta cerrar la app y volver a abrirla. Ahora, si en 8 s no hay respuesta,
//   enseña "Despertando…" y lo reintenta solo cada 3 s.
// - Nunca se guardan copias de páginas con datos: verías números viejos (y podrías cobrar dos
//   veces). Sin red, aviso; con red, siempre datos frescos.
// - Nunca se tocan los POST (marcar asistencia, cobrar): eso tiene que llegar al servidor.
// Cambiar VERSION fuerza a todos los móviles a tirar la caché vieja de golpe.
const VERSION = "katiu-v4";
const PAGE_TIMEOUT_MS = 8000;
const STATIC = [
  "/static/css/fonts.css", "/static/css/tokens.css", "/static/css/base.css",
  "/static/css/components.css", "/static/css/utilities.css", "/static/js/htmx.min.js",
  "/static/js/app.js", "/static/img/logo-katiu-yoga.svg", "/static/img/contornos.svg",
  "/static/icons/icon-192.png",
];

self.addEventListener("install", (event) => {
  // Si un fichero falla, que no bloquee la instalación (antes un fallo dejaba el SW viejo).
  event.waitUntil(
    caches.open(VERSION)
      .then((c) => Promise.allSettled(STATIC.map((url) => c.add(url))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/static/")) {
    event.respondWith(staleWhileRevalidate(event, req));
    return;
  }
  if (req.mode === "navigate") {
    event.respondWith(
      withTimeout(fetch(req), PAGE_TIMEOUT_MS).catch(() => wakingPage())
    );
  }
});

function staleWhileRevalidate(event, req) {
  return caches.open(VERSION).then((cache) =>
    cache.match(req).then((hit) => {
      const fresh = fetch(req)
        .then((res) => {
          if (res.ok) cache.put(req, res.clone());
          return res;
        })
        .catch(() => hit || Response.error());
      if (hit) {
        event.waitUntil(fresh.catch(() => {}));
        return hit;
      }
      return fresh;
    })
  );
}

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), ms);
    promise.then(
      (res) => { clearTimeout(timer); resolve(res); },
      (err) => { clearTimeout(timer); reject(err); }
    );
  });
}

// Página que se recarga sola (meta refresh: sin JavaScript, así no choca con la CSP).
function wakingPage() {
  return new Response(
    "<!doctype html><html lang=es><meta charset=utf-8>" +
    "<meta name=viewport content='width=device-width, initial-scale=1'>" +
    "<meta http-equiv=refresh content=3>" +
    "<title>Katiu Yoga</title>" +
    "<body style='font-family:system-ui;padding:2rem;background:#FBF7EF;color:#14384A'>" +
    "<h1 style='font-weight:600'>Despertando la app…</h1>" +
    "<p>Inhala, exhala… En unos segundos entra sola. Si no tienes cobertura, " +
    "lo seguirá intentando.</p>",
    { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } }
  );
}
