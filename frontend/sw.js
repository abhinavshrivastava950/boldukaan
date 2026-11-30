const prefix = 'boldukaan-shell-';
const version = prefix + '6';
const statementCache = 'boldukaan-shared-statements';
const statementBytes = 250_000;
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

async function readShareForm(request) {
  const reader = request.body?.getReader();
  if (!reader) throw new Error('The share is empty.');
  const chunks = [];
  let size = 0;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 300_000) {
      await reader.cancel();
      throw new Error('Share one CSV up to 250 KB.');
    }
    chunks.push(value);
  }
  return new Response(new Blob(chunks), {
    headers: { 'Content-Type': request.headers.get('Content-Type') || '' },
  }).formData();
}

async function stashStatement(file) {
  const cache = await caches.open(statementCache);
  const now = Date.now();
  for (const key of await cache.keys()) {
    const response = await cache.match(key);
    if (Number(response?.headers.get('X-Share-Expires')) <= now) await cache.delete(key);
  }
  const id = crypto.randomUUID();
  const key = new URL(`/.shared-upi-statement/${id}`, self.location.origin);
  await cache.put(key.href, new Response(file, { headers: { 'X-Share-Expires': String(now + 15 * 60_000) } }));
  return id;
}

async function receiveShare(request) {
  const target = new URL('/', self.location.origin);
  try {
    const data = await readShareForm(request);
    const files = data.getAll('statement').filter((value) => value instanceof File && (value.name || value.size));
    if (files.length) {
      const [file] = files;
      if (files.length !== 1 || !file.size || file.size > statementBytes
          || (!/\.csv$/i.test(file.name) && file.type !== 'text/csv')) {
        throw new Error('Share one CSV up to 250 KB.');
      }
      target.searchParams.set('view', 'galla');
      target.hash = new URLSearchParams({ statement: await stashStatement(file) }).toString();
    } else {
      const text = data.getAll('text').filter((entry) => typeof entry === 'string' && entry.trim()).join('\n')
        || data.get('title') || data.get('url') || '';
      if (typeof text !== 'string' || text.length > 32000) throw new Error('Share up to 32,000 characters at a time.');
      target.hash = new URLSearchParams({ share: text }).toString();
    }
  } catch {
    target.hash = 'share-error=1';
  }
  return Response.redirect(target.href, 303);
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
    event.respondWith(receiveShare(request));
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
