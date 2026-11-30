import { $, countLabel, formatMoney, h, replay, rupees, scrollWithin, setMoney, toDate } from './ui.js';

const els = {
  billItems: $('#bill-items'),
  billEmpty: $('#bill-empty'),
  billCount: $('#bill-count'),
  billTotal: $('#bill-total'),
  billHint: $('#bill-hint'),
  billTitle: $('#bill-title'),
  shop: $('#bill-shop'),
  date: $('#bill-date'),
  closed: $('#bill-closed'),
  closedLabel: $('#bill-closed-label'),
  stamp: $('#bill-stamp'),
  feedback: $('#bill-feedback'),
  openBills: $('#open-bills'),
};
let previousBill;
let previousItems = new Map();
let previousTabs;

const memoDate = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'Asia/Kolkata' });
const paymentLabels = { paid: 'PAID', udhaar: 'UDHAAR', split: 'SPLIT' };

export function renderOpenBills(bills, onSelect, onCreate) {
  const snapshot = JSON.stringify(bills);
  if (snapshot === previousTabs) return;
  previousTabs = snapshot;

  const focus = els.openBills.contains(document.activeElement) ? document.activeElement.dataset.bill : null;
  const available = Array.isArray(bills?.list);
  els.openBills.hidden = !available;
  const buttons = (available ? bills.list : []).map((bill, index) => {
    const active = bill.id === bills.active;
    return h('button', {
      type: 'button', class: 'btn bill-tab', 'aria-pressed': String(active),
      'data-say': `बिल ${index + 1} खोलें|bill ${index + 1} kholo|open bill ${index + 1}`,
      dataset: { bill: bill.id }, onclick: () => { if (!active) onSelect(bill.id); },
    },
    h('strong', {}, bill.label),
    bill.customer_name ? h('span', {}, bill.customer_name) : null,
    h('span', { class: 'num' }, `${countLabel(bill.count, 'item')} · ${formatMoney(rupees(bill.total_paise))}`));
  });
  if (available) buttons.push(h('button', {
    type: 'button', class: 'btn bill-tab', 'data-say': 'नया बिल|naya bill|new bill', dataset: { bill: '' }, onclick: onCreate,
  }, '+ New bill'));
  els.openBills.replaceChildren(...buttons);
  if (focus != null) (buttons.find((button) => button.dataset.bill === focus) ?? buttons.at(-1))?.focus();
}

export function renderBill(bill, shop, highlight, firstPaint, asking) {
  const items = bill?.items ?? [];
  const focusId = highlight?.type === 'bill' ? highlight.id : undefined;
  const sameBill = !firstPaint && bill?.id === previousBill;
  const onCommand = highlight?.type === 'bill';
  const currentItems = new Map(items.map((item) => [item.id, item]));
  if (!sameBill || currentItems.size !== previousItems.size || items.some((item) => {
    const previous = previousItems.get(item.id);
    return !previous || item.product_id !== previous.product_id || item.qty !== previous.qty;
  })) showClosedMemo();
  const changes = [];
  let newest = null;

  const rows = items.map((item) => {
    const before = sameBill ? previousItems.get(item.id) : null;
    const corrected = onCommand && before && before.qty !== item.qty;
    const isNew = sameBill && (!before || item.id === focusId || corrected);
    if (corrected) changes.push(`${item.name}: ${before.qty_label} → ${item.qty_label}`);
    const row = h(
      'li',
      { class: `bill-row${isNew ? ' is-new' : ''}${corrected ? ' is-corrected' : ''}` },
      h('span', { class: 'bill-qty num' }, item.qty_label),
      h(
        'span',
        { class: 'bill-name' },
        h('span', { class: 'bill-name-en' }, item.name),
        item.name_hi && item.name_hi !== item.name ? h('span', { class: 'bill-name-hi', lang: 'hi' }, item.name_hi) : null,
        item.quantity_known === false ? null
          : h('span', { class: 'bill-rate num' }, `${formatMoney(rupees(item.unit_price_paise, item.unit_price))} / ${item.unit}`),
      ),
      h('span', { class: 'bill-amount num' }, formatMoney(rupees(item.line_paise, item.line_total))),
    );
    if (isNew) newest = row;
    return row;
  });

  if (onCommand && sameBill) {
    for (const [id, item] of previousItems) {
      if (!currentItems.has(id)) changes.push(`${item.name} hata diya`);
    }
  }
  els.feedback.textContent = changes.join(' · ');
  els.billTitle.textContent = bill?.label || 'Bill';
  els.shop.textContent = shop?.name ?? '';
  els.shop.hidden = !shop?.name;
  if (bill) {
    const date = toDate(bill.created_at) ?? new Date();
    els.date.dateTime = date.toISOString();
    els.date.textContent = memoDate.format(date);
  }
  els.date.hidden = !bill;
  els.billItems.replaceChildren(...rows);
  previousBill = bill?.id;
  previousItems = currentItems;
  els.billEmpty.hidden = items.length > 0;
  // The "what to say next" hint steps aside while a question is waiting for an answer.
  els.billHint.hidden = items.length === 0 || asking;
  els.billCount.textContent = countLabel(bill?.count ?? items.length, 'item');

  const total = rupees(bill?.total_paise, bill?.total);
  if (setMoney(els.billTotal, total, !firstPaint) && !firstPaint) replay(els.billTotal, 'is-bump');
  // On the tall desktop layout the bill list scrolls by itself; keep the new
  // row in sight there without ever moving the page.
  if (newest) scrollWithin(els.billItems, newest);
}

export function applyMemoEvents(events) {
  if (!Array.isArray(events)) return;
  for (const event of events) {
    if (event.type === 'bill_closed') showClosedMemo(event);
    else if (event.type === 'bill_voided' && els.closed.dataset.billId === String(event.bill_id)) showClosedMemo();
  }
}

export function showClosedMemo(receipt) {
  const payment = receipt?.status;
  const label = Object.hasOwn(paymentLabels, payment) ? paymentLabels[payment] : null;
  els.closed.hidden = !label;
  els.stamp.classList.remove('bill-stamp--paid', 'bill-stamp--udhaar', 'bill-stamp--split');
  if (label) {
    els.closed.dataset.billId = receipt.bill_id;
    els.stamp.dataset.payment = payment;
    els.stamp.classList.add(`bill-stamp--${payment}`);
    els.closedLabel.textContent = `Bill ${receipt.bill_id}`;
  } else {
    delete els.closed.dataset.billId;
    delete els.stamp.dataset.payment;
    els.closedLabel.textContent = '';
  }
  els.stamp.textContent = label ?? '';
}
