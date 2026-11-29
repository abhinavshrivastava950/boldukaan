const prefix = 'boldukaan-shell-';
const version = prefix + '1';
const shell = [
  '/', '/index.html', '/share.html', '/manifest.json', '/styles.css', '/css/shell.css',
  '/js/app.js', '/js/api.js', '/js/activity.js', '/js/bill.js', '/js/counter.js',
  '/js/khata.js', '/js/registry.js', '/js/screen.js', '/js/state.js', '/js/today.js', '/js/ui.js',
  '/js/features/index.js', '/js/voice/index.js', '/js/voice/panel.js', '/js/voice/dictation.js',
  '/js/voice/languages.js', '/js/voice/meter.js', '/js/voice/speech.js', '/js/voice/voice.css',
  '/js/voice/offline.js', '/js/voice/share.js', '/js/voice/icon-192.png', '/js/voice/icon-512.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(version).then((cache) => cache.addAll(shell)));
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((name) => name.startsWith(prefix) && name !== version)
      .map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

function shellAsset(path) {
  return shell.includes(path) || /^\/(?:js|css)\/[\w/.-]+\.(?:js|css)$/.test(path);
}

self.addEventListener('message', (event) => {
  const { type, assets } = event.data ?? {};
  if (type !== 'cache-shell' || !Array.isArray(assets)) return;
  const modulePaths = [...new Set(assets)].filter((path) => typeof path === 'string' && shellAsset(path));
  event.waitUntil((async () => {
    const cache = await caches.open(version);
    await Promise.allSettled(modulePaths.map(async (path) => {
      if (!await cache.match(path)) await cache.add(path);
    }));
  })());
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin || !shellAsset(url.pathname)) return;

  event.respondWith((async () => {
    const cache = await caches.open(version);
    try {
      const response = await fetch(request);
      if (response.ok && !response.redirected && !url.search) {
        await cache.put(url.pathname, response.clone()).catch(() => {});
      }
      return response;
    } catch {
      return (await cache.match(url.pathname)) ?? Response.error();
    }
  })());
});
