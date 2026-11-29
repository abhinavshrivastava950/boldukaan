import { $, countLabel, replay, rupees, setMoney } from './ui.js';

const els = {
  todayBills: $('#today-bills'),
  todaySales: $('#today-sales'),
  todayCash: $('#today-cash'),
  todayUdhaar: $('#today-udhaar'),
  todayCollected: $('#today-collected'),
  lowStock: $('#today-low-stock'),
  totalUdhaar: $('#today-total-udhaar'),
};

export function renderToday({ today, khata, low_stock: lowStock }, flashAll, firstPaint) {
  els.lowStock.parentElement.hidden = !Array.isArray(lowStock);
  els.lowStock.textContent = lowStock?.length ?? '';
  els.totalUdhaar.parentElement.hidden = khata?.total_outstanding_paise == null && khata?.total_outstanding == null;
  setMoney(els.totalUdhaar, rupees(khata?.total_outstanding_paise, khata?.total_outstanding));

  if (!today) return;
  els.todayBills.textContent = countLabel(today.bills_count ?? 0, 'bill');
  const tiles = [
    [els.todaySales, 'sales_total'],
    [els.todayCash, 'cash_total'],
    [els.todayUdhaar, 'udhaar_given'],
    [els.todayCollected, 'collected'],
  ];
  for (const [el, key] of tiles) {
    const changed = setMoney(el, rupees(today[`${key}_paise`], today[key]));
    if (!firstPaint && (changed || flashAll)) replay(el.parentElement, 'is-flash');
  }
}
