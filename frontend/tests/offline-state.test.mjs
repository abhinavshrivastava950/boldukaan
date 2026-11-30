import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createOfflineStateCache, offlineStateKey, offlineStatus, paintOfflineStatus } from '../js/voice/offline-state.js';

const timestamp = new Date(2026, 10, 30, 10, 42).getTime();
const state = {
  shop: { id: 4, name: 'Test shop', pin_set: false, locked: false },
  today: { sales_total_paise: 8000, cash_total_paise: 5000, upi_total_paise: 3000, udhaar_given_paise: 2000 },
  khata: { total_outstanding_paise: 2000, customers: [{ name: 'Test customer', balance_paise: 2000, phone: 'private' }] },
  features: { stock: { products: [{ name: 'Aata', stock: 3, unit: 'kg' }] } },
  pending: { prompt: 'private' },
};

function storage() {
  const values = new Map();
  return { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) };
}

test('loads the last matching shop snapshot after reload and omits private fields', () => {
  const disk = storage();
  const cache = createOfflineStateCache(() => disk, () => timestamp);
  cache.save(state);
  const reloaded = createOfflineStateCache(() => disk);
  assert.equal(reloaded.read(9), null);
  const snapshot = reloaded.read(4);
  assert.equal(snapshot.syncedAt, timestamp);
  assert.equal(snapshot.today.sales, 8000);
  assert.deepEqual(snapshot.khata.customers, [{ name: 'Test customer', balance: 2000 }]);
  assert.deepEqual(snapshot.stock, [{ name: 'Aata', qty: 3, unit: 'kg' }]);
  assert.doesNotMatch(disk.getItem(offlineStateKey), /private|pending|phone/);
  cache.save(null);
  assert.deepEqual(reloaded.read(4), snapshot);
});

test('PIN and lock changes remove old snapshots, including copies held by another tab', () => {
  const disk = storage();
  const cache = createOfflineStateCache(() => disk, () => timestamp);
  cache.save(state);
  const otherTab = createOfflineStateCache(() => disk);
  assert.equal(otherTab.read(4).shop.id, '4');
  cache.save({ ...state, shop: { ...state.shop, pin_set: true } });
  otherTab.invalidate();
  assert.equal(cache.read(4), null);
  assert.equal(otherTab.read(4), null);
  assert.equal(disk.getItem(offlineStateKey), undefined);
});

test('bad localStorage data and exceptions do not break offline reads', () => {
  const disk = storage();
  disk.setItem(offlineStateKey, '{incomplete');
  assert.equal(createOfflineStateCache(() => disk).read(4), null);
  const unavailable = createOfflineStateCache(() => { throw new Error('storage blocked'); }, () => timestamp);
  unavailable.save(state);
  assert.equal(unavailable.read(4).today.cash, 5000);
  assert.equal(unavailable.read(5), null);
});

test('the offline banner shows sync time, no-cache state and recovery', () => {
  const banner = {};
  assert.equal(offlineStatus({ syncedAt: timestamp }, timestamp), 'Offline · last synced 10:42');
  assert.match(offlineStatus({ syncedAt: timestamp }, timestamp + 86400000), /30 Nov.*10:42/);
  paintOfflineStatus(banner, true, null);
  assert.deepEqual(banner, { hidden: false, textContent: 'Offline · no saved shop data' });
  paintOfflineStatus(banner, true, { syncedAt: timestamp });
  assert.match(banner.textContent, /^Offline · last synced .*10:42$/);
  paintOfflineStatus(banner, false);
  assert.deepEqual(banner, { hidden: true, textContent: '' });
});
