import { $, countLabel, replay, setMoney } from './ui.js';

const els = {
  todayBills: $('#today-bills'),
  todaySales: $('#today-sales'),
  todayCash: $('#today-cash'),
  todayUdhaar: $('#today-udhaar'),
  todayCollected: $('#today-collected'),
};

export function renderToday(today, flashAll, firstPaint) {
  if (!today) return;
  els.todayBills.textContent = countLabel(today.bills_count ?? 0, 'bill');
  const tiles = [
    [els.todaySales, today.sales_total],
    [els.todayCash, today.cash_total],
    [els.todayUdhaar, today.udhaar_given],
    [els.todayCollected, today.collected],
  ];
  for (const [el, value] of tiles) {
    const changed = setMoney(el, value);
    if (!firstPaint && (changed || flashAll)) replay(el.parentElement, 'is-flash');
  }
}
