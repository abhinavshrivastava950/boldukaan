import { api } from './api.js';
import { $, formatMoney, h, rupees } from './ui.js';

const chart = $('#sales-chart');
const daysList = $('#sales-chart-days');
const weekday = new Intl.DateTimeFormat('en-IN', { weekday: 'short', timeZone: 'UTC' });
let request;
let shop;

export async function updateSalesChart(shopId, onToday) {
  request?.abort();
  if (shopId !== shop) clearChart();
  shop = shopId;
  const controller = new AbortController();
  request = controller;
  try {
    const result = await api('/api/sales/summary?days=7', {
      signal: controller.signal, cache: 'no-store',
    });
    if (controller.signal.aborted) return;
    const days = result?.days;
    if (!Array.isArray(days) || !days.length) {
      onToday(null);
      clearChart();
      return;
    }
    onToday(days.at(-1));
    const max = Math.max(1, ...days.map(({ total_paise: total }) => total));
    daysList.replaceChildren(...days.map(({ date, total_paise: total }) => {
      const amount = formatMoney(rupees(total));
      return h('li', { class: 'sales-chart-day' },
        h('span', { class: 'sales-chart-amount num' }, amount),
        h('span', { class: 'sales-chart-track', 'aria-hidden': 'true' },
          h('span', { style: `--bar-height: ${100 * total / max}%` })),
        h('time', { datetime: date }, weekday.format(new Date(date))),
      );
    }));
    chart.hidden = false;
  } catch {
    if (!controller.signal.aborted) {
      onToday(null);
      clearChart();
    }
  }
}

function clearChart() {
  daysList.replaceChildren();
  chart.hidden = true;
}
