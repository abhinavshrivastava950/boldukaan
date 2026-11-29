const databaseName = 'boldukaan-offline';
const storeName = 'commands';
const lockName = 'boldukaan-commands';
const queueableSources = new Set(['text', 'voice', 'flow', 'share']);

let database;
function openDatabase() {
  if (!database) {
    database = new Promise((resolve, reject) => {
      const request = indexedDB.open(databaseName, 1);
      request.onupgradeneeded = () => {
        const store = request.result.createObjectStore(storeName, { keyPath: 'sequence', autoIncrement: true });
        store.createIndex('shop', 'shop');
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    }).catch((error) => {
      database = null;
      throw error;
    });
  }
  return database;
}

async function stored(mode, operate) {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, mode);
    const request = operate(tx.objectStore(storeName));
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = () => reject(tx.error);
  });
}

function forShop(shop) {
  return stored('readonly', (store) => store.index('shop').getAll(shop));
}

function exclusive(work) {
  return navigator.locks ? navigator.locks.request(lockName, work) : work();
}

export function newRequestId() {
  return globalThis.crypto.randomUUID?.()
    ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function createOfflineCommands({ root, prefs, busy, refreshState, replay }) {
  const banner = document.createElement('div');
  banner.className = 'voice-queue';
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const retry = document.createElement('button');
  retry.type = 'button';
  retry.className = 'btn';
  retry.textContent = 'Retry queued commands';
  retry.hidden = true;
  banner.append(status, retry);
  root.append(banner);

  let shop = prefs.get('voice.offlineShop', null);
  let draining = false;
  let issue = '';
  let revision = 0;
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(databaseName) : null;

  async function update() {
    const current = ++revision;
    let count = 0;
    try {
      if (shop) count = (await forShop(shop)).length;
    } catch {
      // The composer surfaces storage errors if saving a command fails.
    }
    if (current !== revision) return;
    const messages = [];
    if (!navigator.onLine) messages.push('Offline. Browser speech recognition needs internet.');
    if (count) messages.push(count === 1 ? '1 command saved on this device.' : count + ' commands saved on this device.');
    if (issue) messages.push(issue);
    status.textContent = messages.join(' ');
    retry.hidden = !navigator.onLine || !count || draining;
    banner.hidden = messages.length === 0;
  }

  function rememberShop(state) {
    const id = state?.shop?.id;
    if (id == null || String(id) === shop) return;
    shop = String(id);
    prefs.set('voice.offlineShop', shop);
    issue = '';
    void update();
  }

  async function add(command) {
    if (!shop) throw new Error('Open your shop online once before saving offline commands.');
    await stored('readwrite', (store) => store.add({ ...command, shop }));
    channel?.postMessage('changed');
    await update();
  }

  async function run() {
    if (!shop || draining || busy() || !navigator.onLine || document.hidden) {
      void update();
      return;
    }
    draining = true;
    issue = '';
    try {
      await exclusive(async () => {
        const scope = shop;
        const entries = await forShop(scope);
        if (!entries.length || busy() || !navigator.onLine) return;
        let state = await refreshState();
        if (String(state?.shop?.id) !== scope) return;
        for (const entry of entries) {
          if (busy() || !navigator.onLine || shop !== scope || document.hidden) break;
          if (state.pending) {
            issue = 'Answer the shop’s open question to resume the queue.';
            break;
          }
          const result = await replay(entry);
          if (!result) break;
          await stored('readwrite', (store) => store.delete(entry.sequence));
          channel?.postMessage('changed');
          state = result.state;
          if (!state || String(state.shop?.id) !== scope) break;
        }
      });
    } catch {
      issue = 'Queued commands will stay here until the shop reconnects.';
    } finally {
      draining = false;
      void update();
    }
  }

  retry.addEventListener('click', run);
  window.addEventListener('online', run);
  window.addEventListener('offline', update);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) void run();
  });
  channel?.addEventListener('message', update);
  void update();

  return {
    rememberShop,
    add,
    run,
    canQueue: (source) => queueableSources.has(source),
    send: (work) => exclusive(work),
  };
}

export async function registerOfflineShell() {
  if (!navigator.serviceWorker) return;
  try {
    const registration = await navigator.serviceWorker.register('/sw.js');
    const ready = await navigator.serviceWorker.ready;
    const assets = performance.getEntriesByType('resource')
      .map(({ name }) => new URL(name))
      .filter((url) => url.origin === location.origin && /\.(js|css)$/.test(url.pathname))
      .map(({ pathname }) => pathname);
    (registration.active ?? ready.active)?.postMessage({ type: 'cache-shell', assets });
  } catch {
    // The online app keeps working where service workers are disabled.
  }
}
