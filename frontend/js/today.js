import { $, formatMoney, replay, rupees, setMoney } from './ui.js';

const sales = $('#today-sales');
const salesLabel = $('#today-sales-label');
const unclassifiedUpi = $('#today-sales-unclassified');
const cash = $('#today-cash');
const upi = $('#today-upi');
const udhaar = $('#today-udhaar');
const empty = $('#today-empty');
const panel = $('#today');

function todayFigures({ today, features }, day) {
  const galla = features?.galla;
  const record = galla?.close_today?.record;
  const saved = record?.update?.evidence ?? record?.estimate;
  const count = galla?.today?.basis === 'count' ? galla.today : null;
  return {
    sales: saved?.estimated_paid_sales_paise ?? count?.sales_paise ?? today?.sales_total_paise,
    cash: saved?.cash_paise ?? count?.cash_sales_paise ?? today?.cash_total_paise ?? day?.cash_paise,
    upi: today?.upi_received_paise ?? today?.upi_total_paise ?? day?.upi_paise,
    udhaar: today?.udhaar_given_paise,
    unclassified: saved?.unclassified_paise ?? galla?.today?.unclassified_upi_paise,
    label: saved ? 'Bikri (close se)' : count ? 'Bikri (ginti se)' : 'Sales',
  };
}

export function renderToday(state, flashAll, firstPaint) {
  const figures = todayFigures(state);
  renderAmount(sales, figures.sales, flashAll, firstPaint);
  salesLabel.textContent = figures.label;
  const unclassified = figures.unclassified;
  unclassifiedUpi.hidden = !Number.isInteger(unclassified) || unclassified <= 0;
  unclassifiedUpi.textContent = unclassifiedUpi.hidden ? '' : `${formatMoney(rupees(unclassified))} UPI baaki`;
  renderAmount(udhaar, figures.udhaar, flashAll, firstPaint);
  const isEmpty = [figures.sales, figures.cash, figures.upi, figures.udhaar].every(amount => amount === 0);
  panel.classList.toggle('is-empty', isEmpty);
  empty.hidden = !isEmpty;
  renderTodayPayments(state);
}

export function renderTodayPayments(state, day) {
  const figures = todayFigures(state, day);
  renderAmount(cash, figures.cash, false, true);
  renderAmount(upi, figures.upi, false, true);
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
