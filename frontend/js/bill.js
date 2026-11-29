import { $, countLabel, formatMoney, h, replay, scrollWithin, setMoney } from './ui.js';

const els = {
  billItems: $('#bill-items'),
  billEmpty: $('#bill-empty'),
  billCount: $('#bill-count'),
  billTotal: $('#bill-total'),
  billHint: $('#bill-hint'),
};
let billIds = new Set();

export function renderBill(bill, highlight, firstPaint, asking) {
  const items = bill?.items ?? [];
  const focusId = highlight?.type === 'bill' ? highlight.id : undefined;
  let newest = null;

  const rows = items.map((item) => {
    const isNew = !firstPaint && (!billIds.has(item.id) || item.id === focusId);
    const row = h(
      'li',
      { class: isNew ? 'bill-row is-new' : 'bill-row' },
      h('span', { class: 'bill-qty num' }, item.qty_label),
      h(
        'span',
        { class: 'bill-name' },
        h('span', { class: 'bill-name-en' }, item.name),
        item.name_hi && item.name_hi !== item.name ? h('span', { class: 'bill-name-hi', lang: 'hi' }, item.name_hi) : null,
        h('span', { class: 'bill-rate num' }, `${formatMoney(item.unit_price)} / ${item.unit}`),
      ),
      h('span', { class: 'bill-amount num' }, formatMoney(item.line_total)),
    );
    if (isNew) newest = row;
    return row;
  });

  els.billItems.replaceChildren(...rows);
  billIds = new Set(items.map((item) => item.id));
  els.billEmpty.hidden = items.length > 0;
  // The "what to say next" hint steps aside while a question is waiting for an answer.
  els.billHint.hidden = items.length === 0 || asking;
  els.billCount.textContent = countLabel(bill?.count ?? items.length, 'item');

  if (setMoney(els.billTotal, bill?.total) && !firstPaint) replay(els.billTotal, 'is-bump');
  // On the tall desktop layout the bill list scrolls by itself; keep the new
  // row in sight there without ever moving the page.
  if (newest) scrollWithin(els.billItems, newest);
}
