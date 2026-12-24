const CACHE_NAME = "tennis-entry-watch-b385dcb0cd56";
const PRECACHE_URLS = [
  "./archive/index.html",
  "./assets/icons/apple-touch-icon.png",
  "./assets/icons/favicon-48.png",
  "./assets/icons/icon-192.png",
  "./assets/icons/icon-512.png",
  "./index.html",
  "./install/index.html",
  "./manifest.webmanifest",
  "./pwa.js",
  "./schedules/index.html",
  "./tournaments/a-rete-park-challenger-2026.html",
  "./tournaments/almaty-open-2026.html",
  "./tournaments/ankara-challenger-2026.html",
  "./tournaments/antofagasta-challenger-2026.html",
  "./tournaments/aon-open-challenger-2026.html",
  "./tournaments/atp-finals-2026.html",
  "./tournaments/augsburg-challenger-2026.html",
  "./tournaments/bangkok-open-iii-2026.html",
  "./tournaments/bangkok-open-iv-2026.html",
  "./tournaments/blumenau-open-2026.html",
  "./tournaments/braga-open-2026.html",
  "./tournaments/brest-open-2026.html",
  "./tournaments/cali-open-2026.html",
  "./tournaments/cancun-challenger-2026.html",
  "./tournaments/cassis-open-provence-2026.html",
  "./tournaments/challenger-banque-nationale-de-drummondville-2026.html",
  "./tournaments/challenger-ciudad-de-guayaquil-2026.html",
  "./tournaments/challenger-de-buenos-aires-2026.html",
  "./tournaments/challenger-de-villa-maria-2026.html",
  "./tournaments/challenger-seguros-del-estado-2026.html",
  "./tournaments/challenger-temuco-2026.html",
  "./tournaments/champaign-challenger-2026.html",
  "./tournaments/charlottesville-men-s-pro-challenger-2026.html",
  "./tournaments/chengdu-open-2026.html",
  "./tournaments/china-open-2026.html",
  "./tournaments/cincinnati-open-2026.html",
  "./tournaments/citta-di-biella-2026.html",
  "./tournaments/city-of-playford-tennis-international-2026.html",
  "./tournaments/columbus-challenger-2026.html",
  "./tournaments/como-challenger-2026.html",
  "./tournaments/copa-sevilla-2026.html",
  "./tournaments/corcovado-tennis-open-2026.html",
  "./tournaments/costa-do-sauipe-open-2026.html",
  "./tournaments/crete-challenger-iii-2026.html",
  "./tournaments/crete-challenger-iv-2026.html",
  "./tournaments/crete-challenger-v-2026.html",
  "./tournaments/curitiba-challenger-2026.html",
  "./tournaments/de-wave-open-challenger-2026.html",
  "./tournaments/el-salvador-open-2026.html",
  "./tournaments/empire-trnava-open-2026.html",
  "./tournaments/empire-trnava-open-ii-2026.html",
  "./tournaments/engie-open-florianopolis-2026.html",
  "./tournaments/european-open-2026.html",
  "./tournaments/ferrero-challenger-2026.html",
  "./tournaments/florence-challenger-2026.html",
  "./tournaments/fort-worth-challenger-2026.html",
  "./tournaments/grand-prix-auvergne-rhone-alpes-2026.html",
  "./tournaments/guangzhou-huangpu-international-tennis-open-2026.html",
  "./tournaments/guangzhou-international-challenger-2026.html",
  "./tournaments/hamburg-ladies-gents-cup-2026.html",
  "./tournaments/hangzhou-open-2026.html",
  "./tournaments/hpp-open-2026.html",
  "./tournaments/indiana-hardcourt-championships-2026.html",
  "./tournaments/internazionali-di-sicilia-2026.html",
  "./tournaments/internazionali-di-tennis-citta-di-todi-2026.html",
  "./tournaments/istanbul-challenger-2026.html",
  "./tournaments/japan-open-2026.html",
  "./tournaments/jinan-open-2026.html",
  "./tournaments/jingshan-tennis-open-2026.html",
  "./tournaments/keio-challenger-2026.html",
  "./tournaments/kingston-1-challenger-2026.html",
  "./tournaments/kingston-2-challenger-2026.html",
  "./tournaments/kjbenhavn-open-2026.html",
  "./tournaments/knoxville-challenger-2026.html",
  "./tournaments/kobe-challenger-2026.html",
  "./tournaments/la-paz-open-2026.html",
  "./tournaments/la-paz-open-ii-2026.html",
  "./tournaments/levante-open-2026.html",
  "./tournaments/lima-challenger-2026.html",
  "./tournaments/lisboa-belem-open-2026.html",
  "./tournaments/maia-open-2026.html",
  "./tournaments/manacor-challenger-2026.html",
  "./tournaments/marketbeat-open-2026.html",
  "./tournaments/matsuyama-challenger-2026.html",
  "./tournaments/monastir-open-2026.html",
  "./tournaments/monastir-open-ii-2026.html",
  "./tournaments/monastir-open-iii-2026.html",
  "./tournaments/next-gen-atp-finals-2026.html",
  "./tournaments/ningbo-challenger-2026.html",
  "./tournaments/no-open-2026.html",
  "./tournaments/nsw-open-2026.html",
  "./tournaments/olbia-challenger-2026.html",
  "./tournaments/open-de-rennes-2026.html",
  "./tournaments/open-de-roanne-2026.html",
  "./tournaments/open-de-vendee-2026.html",
  "./tournaments/open-metzgrand-est-2026.html",
  "./tournaments/orleans-open-2026.html",
  "./tournaments/paris-masters-2026.html",
  "./tournaments/phan-thiet-challenger-iii-2026.html",
  "./tournaments/phan-thiet-challenger-iv-2026.html",
  "./tournaments/plovdiv-3-challenger-2026.html",
  "./tournaments/plovdiv-challenger-iv-2026.html",
  "./tournaments/porto-1-challenger-2026.html",
  "./tournaments/porto-open-2026.html",
  "./tournaments/prague-challenger-2026.html",
  "./tournaments/president-s-cup-2026.html",
  "./tournaments/quebec-city-challenger-2026.html",
  "./tournaments/river-city-challenger-2026.html",
  "./tournaments/roehampton-1-challenger-2026.html",
  "./tournaments/roehampton-2-challenger-2026.html",
  "./tournaments/saint-tropez-open-2026.html",
  "./tournaments/san-diego-challenger-2026.html",
  "./tournaments/santa-cruz-challenger-ii-2026.html",
  "./tournaments/santaizi-atp-challenger-2026.html",
  "./tournaments/satul-german-open-2026.html",
  "./tournaments/seoul-open-challenger-2026.html",
  "./tournaments/shanghai-challenger-2026.html",
  "./tournaments/shanghai-masters-2026.html",
  "./tournaments/sion-challenger-2026.html",
  "./tournaments/slovak-open-2026.html",
  "./tournaments/soma-bay-open-ii-2026.html",
  "./tournaments/stockholm-open-2026.html",
  "./tournaments/swiss-indoors-2026.html",
  "./tournaments/szczecin-open-2026.html",
  "./tournaments/taranto-tennis-cup-2026.html",
  "./tournaments/tiburon-challenger-2026.html",
  "./tournaments/trofeo-citta-di-san-gregorio-2026.html",
  "./tournaments/uruguay-open-2026.html",
  "./tournaments/us-open-2026.html",
  "./tournaments/vienna-open-2026.html",
  "./tournaments/winston-salem-open-2026.html",
  "./tournaments/wuning-challenger-iii-2026.html",
  "./tournaments/zhangjiagang-challenger-2026.html"
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

async function cachedNavigation(request) {
  const cache = await caches.open(CACHE_NAME);
  const direct = await cache.match(request);
  if (direct) return direct;
  const url = new URL(request.url);
  if (url.pathname.endsWith("/")) {
    url.pathname += "index.html";
    const directoryIndex = await cache.match(url.toString());
    if (directoryIndex) return directoryIndex;
  }
  return cache.match("./index.html");
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          return response;
        })
        .catch(() => cachedNavigation(request))
    );
    return;
  }

  event.respondWith(
    caches.match(request).then((cached) => cached || fetch(request).then((response) => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
      }
      return response;
    }))
  );
});
