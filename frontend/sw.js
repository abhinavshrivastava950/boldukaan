const prefix = 'boldukaan-shell-';
const version = prefix + '5';
const shell = [
  '/', '/index.html', '/share.html', '/manifest.json', '/styles.css', '/css/shell.css',
  '/js/app.js', '/js/api.js', '/js/activity.js', '/js/bill.js', '/js/counter.js',
  '/js/khata.js', '/js/registry.js', '/js/screen.js', '/js/state.js', '/js/today.js', '/js/ui.js',
  '/js/features/index.js', '/js/voice/index.js', '/js/voice/panel.js', '/js/voice/dictation.js',
  '/js/voice/languages.js', '/js/voice/meter.js', '/js/voice/speech.js', '/js/voice/voice.css',
  '/js/voice/offline.js', '/js/voice/share.js', '/js/voice/icon-192.png', '/js/voice/icon-512.png',
  '/js/voice/reply-sheet.js', '/js/voice/setup.js',
  '/js/voice/ears.js', '/js/voice/wake.js', '/js/voice/bar.js',
  '/js/voice/router.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(version).then((cache) => cache.addAll(shell)).then(() => self.skipWaiting()));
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
  if (url.origin !== self.location.origin) return;
  if (request.method === 'POST' && url.pathname === '/share.html' && request.mode === 'navigate') {
    event.respondWith((async () => {
      const data = await request.formData();
      const text = data.getAll('text').filter((entry) => typeof entry === 'string' && entry.trim()).join('\n')
        || data.get('title') || data.get('url') || '';
      if (text.length > 32000) {
        return new Response('Share up to 32,000 characters at a time.', {
          status: 413, headers: { 'Content-Type': 'text/plain;charset=utf-8' },
        });
      }
      const target = new URL('/', self.location.origin);
      target.hash = new URLSearchParams({ share: text }).toString();
      return Response.redirect(target.href, 303);
    })());
    return;
  }
  if (request.method !== 'GET' || !shellAsset(url.pathname)) return;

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
