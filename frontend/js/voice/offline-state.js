export const offlineViews = new Set(['counter', 'khata', 'stock']);
export const offlineStateKey = 'boldukaan.offlineState.v1';

export function createOfflineStateCache(storage = () => localStorage, now = () => Date.now()) {
  let latest;
  return {
    save(state) {
      if (state?.shop?.id == null || !state.today) return;
      if (state.shop.pin_set !== false || state.shop.locked) {
        latest = null;
      } else {
        // Keep only fields used by the offline views. Never store pending commands or activity.
        const { today, khata = {}, features } = state;
        const galla = features?.galla;
        const close = galla?.close_today?.record;
        const saved = close?.update?.evidence ?? close?.estimate;
        const counted = galla?.today?.basis === 'count' ? galla.today : null;
        latest = {
          syncedAt: now(),
          shop: { id: String(state.shop.id), name: state.shop.name },
          today: {
            salesLabel: saved ? 'Estimated sales (close)' : counted ? 'Estimated sales (drawer count)' : 'Sales',
            sales: saved?.estimated_paid_sales_paise ?? counted?.sales_paise ?? today.sales_total_paise,
            cash: saved?.cash_paise ?? counted?.cash_sales_paise ?? today.cash_total_paise,
            upi: today.upi_received_paise ?? today.upi_total_paise,
            credit: today.udhaar_given_paise,
          },
          khata: {
            total: khata.total_outstanding_paise,
            customers: (khata.customers ?? []).map(({ name, balance_paise: balance }) => ({ name, balance })),
          },
          stock: (features?.stock?.products ?? []).map(({ name, stock: qty, unit }) => ({ name, qty, unit })),
        };
      }
      try {
        if (latest) storage().setItem(offlineStateKey, JSON.stringify(latest));
        else storage().removeItem(offlineStateKey);
      } catch { /* Storage can be disabled or full. Keep this tab's last good copy. */ }
    },
    read(shopId) {
      try {
        const saved = storage().getItem(offlineStateKey);
        const disk = saved ? JSON.parse(saved) : null;
        if (latest === undefined || disk?.syncedAt > latest?.syncedAt) latest = disk;
      } catch { /* Unavailable or invalid storage. */ }
      return latest?.shop?.id === String(shopId) && Number.isFinite(latest?.syncedAt)
        && Number.isFinite(new Date(latest.syncedAt).getTime())
        && latest.today && Array.isArray(latest.khata?.customers) && Array.isArray(latest.stock) ? latest : null;
    },
    invalidate() { latest = undefined; },
  };
}

export function offlineStatus(snapshot, now = Date.now()) {
  if (!snapshot) return 'Offline · no saved shop data';
  const older = new Date(snapshot.syncedAt).toDateString() !== new Date(now).toDateString();
  const time = new Intl.DateTimeFormat('en-GB', {
    ...(older ? { day: 'numeric', month: 'short' } : {}), hour: '2-digit', minute: '2-digit',
  });
  return `Offline · last synced ${time.format(snapshot.syncedAt)}`;
}

export function paintOfflineStatus(element, offline, snapshot) {
  element.hidden = !offline;
  element.textContent = offline ? offlineStatus(snapshot) : '';
}
