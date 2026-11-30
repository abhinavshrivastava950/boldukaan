import { formatMoney, h } from '../ui.js';
import { paintOfflineStatus } from './offline-state.js';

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

function countStored(shop) {
  return stored('readonly', (store) => store.index('shop').count(shop));
}

function clearStored(shop) {
  return stored('readwrite', (store) => {
    const request = store.index('shop').openKeyCursor(IDBKeyRange.only(shop));
    request.onsuccess = () => {
      const cursor = request.result;
      if (!cursor) return;
      store.delete(cursor.primaryKey);
      cursor.continue();
    };
    return request;
  });
}

function exclusive(work) {
  return navigator.locks ? navigator.locks.request(lockName, work) : work();
}

export function newRequestId() {
  return globalThis.crypto.randomUUID?.()
    ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function renderOfflineView(view, snapshot) {
  const title = { counter: 'Today', khata: 'Khata', stock: 'Stock' }[view];
  const money = (paise) => Number.isFinite(paise) ? formatMoney(paise / 100) : '—';
  const columns = view === 'khata' ? ['Customer', 'Balance']
    : view === 'stock' ? ['Item', 'In stock'] : ['Today', 'Amount'];
  let rows = [];
  if (snapshot) {
    if (view === 'khata') rows = snapshot.khata.customers.map(({ name, balance }) => [name, money(balance)]);
    else if (view === 'stock') rows = snapshot.stock.map(({ name, qty, unit }) => [name, `${qty} ${unit}`]);
    else rows = [[snapshot.today.salesLabel ?? 'Sales', 'sales'], ['Cash', 'cash'], ['UPI', 'upi'], ['Credit', 'credit']]
      .map(([label, key]) => [label, money(snapshot.today[key])]);
  }
  return h('section', { class: 'card inventory-card', dataset: { offlineView: view } },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, title)),
    snapshot ? h('p', { class: 'card-sub' }, `${snapshot.shop.name} · Read-only`) : null,
    snapshot && view === 'khata' ? h('p', {}, `Total outstanding ${money(snapshot.khata.total)}`) : null,
    rows.length ? h('div', { class: 'inventory-table-wrap' }, h('table', { class: 'table inventory-table' },
      h('thead', {}, h('tr', {}, columns.map(column => h('th', { scope: 'col' }, column)))),
      h('tbody', {}, rows.map(([label, value]) => h('tr', {}, h('th', { scope: 'row' }, label), h('td', {}, value))))))
      : h('p', { class: 'empty' }, snapshot ? 'No entries in the last sync.' : 'Connect to the shop to load this view.'));
}

export function createOfflineCommands({ root, prefs, busy, refreshState, replay }) {
  const banner = document.createElement('div');
  banner.className = 'voice-queue';
  const status = document.createElement('p');
  const connection = document.createElement('p');
  connection.id = 'offline-read-status';
  connection.hidden = true;
  connection.setAttribute('role', 'status');
  status.setAttribute('role', 'status');
  function button(text, say) {
    const element = document.createElement('button');
    element.type = 'button';
    element.className = 'btn';
    element.textContent = text;
    element.setAttribute('data-say', say);
    element.hidden = true;
    return element;
  }
  const retry = button('Retry queued commands', 'रुकी बातें फिर भेजें|ruki baatein phir bhejein|retry queued commands');
  const clear = button('Clear offline queue', 'रुकी बातें हटाएँ|ruki baatein hatayein|clear offline queue');
  const actions = document.createElement('div');
  actions.className = 'voice-queue-actions';
  actions.append(retry, clear);
  banner.append(connection, status, actions);
  root.prepend(banner);

  const memory = new Map();
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(databaseName) : null;
  let shop = prefs.get('voice.offlineShop', null);
  let verifiedPublic = null;
  let draining = false;
  let clearing = false;
  let issue = '';
  let revision = 0;
  let disconnected = false;

  function setDisconnected(offline, snapshot) {
    disconnected = offline;
    paintOfflineStatus(connection, offline, snapshot);
    if (offline) banner.hidden = false;
    void update();
  }

  function privacyKey(scope) {
    return 'voice.offlinePrivacy.' + scope;
  }

  function isPrivate(scope) {
    return prefs.get(privacyKey(scope), '') === 'private';
  }

  function mayPersist(scope) {
    return verifiedPublic === scope && !isPrivate(scope);
  }

  function changed() {
    channel?.postMessage('changed');
    void update();
  }

  async function update() {
    const current = ++revision;
    const scope = shop;
    const inMemory = memory.get(scope)?.length ?? 0;
    let onDevice = 0;
    try {
      if (scope && !isPrivate(scope)) onDevice = await countStored(scope);
    } catch {
      // An unavailable IndexedDB must not prevent the session queue.
    }
    if (current !== revision) return;
    const count = inMemory + onDevice;
    const messages = [];
    if (!navigator.onLine) messages.push('Browser speech may need internet. You can type commands.');
    if (count) messages.push(count === 1 ? '1 queued command.' : count + ' queued commands.');
    if (inMemory) messages.push('Commands held for this session are lost when you close or reload the page.');
    if (issue) messages.push(issue);
    status.textContent = messages.join(' ');
    retry.hidden = disconnected || !navigator.onLine || !count;
    retry.disabled = draining || clearing;
    clear.hidden = !count && !issue;
    clear.disabled = clearing;
    banner.hidden = !disconnected && messages.length === 0;
  }

  async function purgePrivate(scope) {
    try {
      await clearStored(scope);
      changed();
    } catch {
      if (shop === scope) issue = 'Could not clear older commands from this device.';
      void update();
    }
  }

  function rememberShop(state, verified = false) {
    const current = state?.shop;
    if (current?.id == null) return;
    const scope = String(current.id);
    if (scope !== shop) {
      shop = scope;
      verifiedPublic = null;
      prefs.set('voice.offlineShop', scope);
      issue = '';
    }
    if (current.pin_set === true || current.locked) {
      verifiedPublic = null;
      if (!isPrivate(scope)) {
        prefs.set(privacyKey(scope), 'private');
        void purgePrivate(scope);
      }
    } else if (verified && current.pin_set === false) {
      verifiedPublic = scope;
      prefs.set(privacyKey(scope), 'public');
    }
    void update();
  }

  async function add(command) {
    const scope = shop;
    if (!scope) throw new Error('Open your shop online once before saving offline commands.');
    let persisted = false;
    if (mayPersist(scope) && !clearing) {
      try {
        await stored('readwrite', (store) => {
          if (!mayPersist(scope) || clearing) return store.count(0);
          persisted = true;
          return store.add({ ...command, shop: scope });
        });
      } catch {
        persisted = false;
      }
    }
    if (!persisted) {
      const entries = memory.get(scope) ?? [];
      entries.push(command);
      memory.set(scope, entries);
    }
    changed();
    return persisted ? 'device' : 'session';
  }

  async function clearQueue() {
    const scope = shop;
    if (!scope || clearing) return;
    clearing = true;
    memory.delete(scope);
    issue = '';
    void update();
    try {
      await clearStored(scope);
    } catch {
      if (shop === scope) issue = 'Could not clear older commands from this device.';
    } finally {
      clearing = false;
      changed();
    }
  }

  async function nextStored(scope) {
    try {
      return await stored('readonly', (store) => store.index('shop').get(scope));
    } catch {
      return null;
    }
  }

  async function run() {
    if (!shop || draining || clearing || disconnected || busy() || !navigator.onLine || document.hidden) {
      void update();
      return;
    }
    draining = true;
    issue = '';
    void update();
    try {
      await exclusive(async () => {
        const scope = shop;
        const inMemory = memory.get(scope)?.length;
        if (!inMemory && (isPrivate(scope) || !await countStored(scope))) return;
        if (busy() || clearing) return;
        let state = await refreshState();
        if (String(state?.shop?.id) !== scope) return;
        rememberShop(state, true);
        while (!busy() && !clearing && navigator.onLine && shop === scope && !document.hidden) {
          const entryOnDevice = mayPersist(scope) ? await nextStored(scope) : null;
          if (clearing || busy() || shop !== scope || (entryOnDevice && !mayPersist(scope))) break;
          const entry = entryOnDevice ?? memory.get(scope)?.[0];
          if (!entry) break;
          if (state.shop.locked) {
            issue = 'Unlock khata to send queued commands.';
            break;
          }
          if (state.pending) {
            issue = 'Answer the shop’s open question to resume the queue.';
            break;
          }
          const result = await replay(entry);
          if (!result) break;
          if (entryOnDevice) await stored('readwrite', (store) => store.delete(entry.sequence));
          else {
            const entries = memory.get(scope);
            if (entries?.[0] === entry) entries.shift();
          }
          changed();
          state = result.state;
          if (!state || String(state.shop?.id) !== scope) break;
        }
      });
    } catch {
      if (!clearing) issue = 'Queued commands will stay here until the shop reconnects.';
    } finally {
      draining = false;
      void update();
    }
  }

  if (shop && isPrivate(shop)) void purgePrivate(shop);
  retry.addEventListener('click', run);
  clear.addEventListener('click', clearQueue);
  window.addEventListener('online', run);
  window.addEventListener('offline', update);
  window.addEventListener('storage', (event) => {
    const prefix = 'boldukaan.voice.offlinePrivacy.';
    if (event.key?.startsWith(prefix) && event.newValue === 'private') {
      const scope = event.key.slice(prefix.length);
      if (scope === shop) verifiedPublic = null;
      void purgePrivate(scope);
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) void run();
  });
  channel?.addEventListener('message', update);
  void update();

  return {
    setDisconnected,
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
