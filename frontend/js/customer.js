import { api } from './api.js';
import { $, formatMoney, h, rupees } from './ui.js';
import { loadQr, qrPath } from './upi-qr.js';

const list = $('#customer-items');
const shopName = $('#customer-shop');
const title = $('#customer-bill-title');
const total = $('#customer-total');
const status = $('#customer-status');
const qr = $('#customer-qr');
let snapshot;
let qrKey;
let qrRequest;
let timer;
let loading = false;

async function refresh() {
  if (loading || document.hidden) return;
  clearTimeout(timer);
  loading = true;
  try {
    const state = await api('/api/state', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
    renderBill(state?.shop, state?.bill);
    updateQr(state);
  } catch {
    renderBill(null, null);
    updateQr(null);
  } finally {
    loading = false;
    if (!document.hidden) timer = setTimeout(refresh, 1500);
  }
}

function renderBill(shop, bill) {
  const next = JSON.stringify([shop?.name, bill]);
  if (next === snapshot) return;
  snapshot = next;
  const items = bill?.items ?? [];
  shopName.textContent = shop?.name ?? 'BolDukaan';
  title.textContent = bill?.label ?? 'Bill';
  list.replaceChildren(...items.map((item) =>
    h('li', { class: 'bill-row' },
      h('span', { class: 'bill-qty num' }, item.qty_label),
      h('span', { class: 'bill-name-en' }, item.name),
      h('span', { class: 'bill-amount num' }, formatMoney(rupees(item.line_paise, item.line_total))),
    ),
  ));
  total.textContent = bill ? formatMoney(rupees(bill.total_paise, bill.total)) : '—';
  status.hidden = items.length > 0;
  status.textContent = bill ? 'Bill mein abhi koi saamaan nahi.' : 'Bill nahi dikh raha. Phir se connect kar rahe hain…';
}

function qrStateKey(state) {
  const upi = state?.features?.upi;
  const bill = state?.bill;
  const amount = bill?.total_paise;
  return upi?.configured && Number.isInteger(amount) && amount > 0
    ? JSON.stringify([state.shop?.id, upi.upi_id, upi.payee, amount, bill.id]) : null;
}

async function updateQr(state) {
  const key = qrStateKey(state);
  if (key === qrKey) return;
  qrKey = key;
  qrRequest?.abort();
  qr.replaceChildren();
  qr.hidden = true;
  if (key === null) return;

  const controller = new AbortController();
  qrRequest = controller;
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]);
  const image = h('div', { class: 'upi-qr', hidden: true });
  qr.append(h('h2', { class: 'card-title' }, 'Pay by UPI'), image);
  const { id, total_paise: amount } = state.bill;
  const note = id ? `Bill ${id}` : 'BolDukaan bill';
  let show = false;
  try {
    if (await loadQr(image, qrPath(amount, note), signal)) {
      // Check that the shop cookie and active bill still match after loading the QR.
      const latest = await api('/api/state', { cache: 'no-store', signal });
      show = qrStateKey(latest) === key;
    }
  } catch {
    // Leave the QR hidden until the next refresh.
  }
  if (controller.signal.aborted) return;
  qr.hidden = !show;
  if (!show) qrKey = undefined;
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(timer);
  else refresh();
});
refresh();
