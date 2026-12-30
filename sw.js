const V = "mtab-v26";
const CORE = [
  "./",
  "index.html",
  "manifest.webmanifest",
  "blackhole.gif",
  "icon-192.png",
  "icon-512.png",
  "icon-maskable-512.png",
  "apple-touch-icon.png"
];

self.addEventListener("install", e => {
  e.waitUntil(
    caches.open(V)
      .then(c => c.addAll(CORE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== V).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", e => {
  const r = e.request;
  const u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin) return;

  // Haber JSON dosyası: önce ağ, başarısız olursa son kaydedilen haber (sorgu parametresi yok sayılır)
  if (u.pathname.endsWith("/news.json") || u.pathname.endsWith("news.json")) {
    e.respondWith(
      fetch(r)
        .then(res => {
          if (res.ok) {
            const cp = res.clone();
            caches.open(V).then(c => c.put("news.json", cp));
          }
          return res;
        })
        .catch(() => caches.match("news.json"))
    );
    return;
  }

  // Sayfa geçişleri: önce ağ, çevrimdışıysa önbellekteki index.html
  if (r.mode === "navigate") {
    e.respondWith(
      fetch(r)
        .then(res => {
          if (res.ok) {
            const cp = res.clone();
            caches.open(V).then(c => c.put("index.html", cp));
          }
          return res;
        })
        .catch(() => caches.match(r, { ignoreSearch: true }).then(x => x || caches.match("index.html")))
    );
    return;
  }

  // Statik dosyalar: önce önbellek, yoksa ağdan al ve önbelleğe ekle
  e.respondWith(
    caches.match(r, { ignoreSearch: true }).then(cached => {
      if (cached) return cached;
      return fetch(r).then(res => {
        if (res.ok) {
          const cp = res.clone();
          caches.open(V).then(c => c.put(r, cp));
        }
        return res;
      });
    })
  );
});
