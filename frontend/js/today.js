import { $, replay, rupees, setMoney } from './ui.js';

const sales = $('#today-sales');
const cash = $('#today-cash');
const upi = $('#today-upi');
const udhaar = $('#today-udhaar');

export function renderToday({ today, shop }, flashAll, firstPaint) {
  renderAmount(sales, today?.sales_total_paise, flashAll, firstPaint);
  renderAmount(udhaar, today?.udhaar_given_paise, flashAll, firstPaint);
  if (firstPaint || shop?.locked || Number.isInteger(today?.cash_paise) || Number.isInteger(today?.upi_paise)) {
    renderTodayPayments(today);
  }
}

export function renderTodayPayments(today, day) {
  renderAmount(cash, today?.cash_paise ?? day?.cash_paise, false, true);
  renderAmount(upi, today?.upi_paise ?? day?.upi_paise, false, true);
}

function renderAmount(el, amount, flashAll, firstPaint) {
  if (!Number.isInteger(amount)) {
    setMoney(el, 0, false);
    el.textContent = '—';
    return;
  }
  const changed = setMoney(el, rupees(amount), !firstPaint);
  if (!firstPaint && (changed || flashAll)) replay(el.parentElement, 'is-flash');
}
