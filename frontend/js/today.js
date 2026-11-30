import { $, formatMoney, replay, rupees, setMoney } from './ui.js';

const sales = $('#today-sales');
const salesLabel = $('#today-sales-label');
const unclassifiedUpi = $('#today-sales-unclassified');
const cash = $('#today-cash');
const upi = $('#today-upi');
const udhaar = $('#today-udhaar');

export function renderToday({ today, features }, flashAll, firstPaint) {
  const gallaToday = features?.galla?.today;
  const closedByEstimate = gallaToday?.basis === 'count' || gallaToday?.basis === 'close';
  const estimatedSales = closedByEstimate && Number.isInteger(gallaToday.sales_paise);
  renderAmount(sales, estimatedSales ? gallaToday.sales_paise : today?.sales_total_paise, flashAll, firstPaint);
  salesLabel.textContent = closedByEstimate ? 'Bikri (close se)' : 'Sales';
  const unclassified = gallaToday?.unclassified_upi_paise;
  unclassifiedUpi.hidden = !Number.isInteger(unclassified) || unclassified <= 0;
  unclassifiedUpi.textContent = unclassifiedUpi.hidden ? '' : `${formatMoney(rupees(unclassified))} UPI baaki`;
  renderAmount(udhaar, today?.udhaar_given_paise, flashAll, firstPaint);
  renderTodayPayments(today, null, gallaToday, features?.upi?.today);
}

export function renderTodayPayments(today, day, gallaToday, upiToday) {
  const closedByEstimate = gallaToday?.basis === 'count' || gallaToday?.basis === 'close';
  const estimatedCash = closedByEstimate && Number.isInteger(gallaToday.cash_sales_paise);
  renderAmount(cash, (estimatedCash ? gallaToday.cash_sales_paise : null) ?? today?.cash_paise ?? day?.cash_paise, false, true);
  renderAmount(upi, upiToday?.received_paise ?? today?.upi_paise ?? day?.upi_paise, false, true);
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
