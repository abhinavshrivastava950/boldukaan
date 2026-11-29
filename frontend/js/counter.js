import { renderActivity } from './activity.js';
import { renderBill } from './bill.js';
import { renderToday } from './today.js';
import { $, formatQty, h } from './ui.js';

const els = {
  stock: $('#stock'),
  stockList: $('#stock-list'),
  activity: $('#activity'),
};

export function renderCounter(state, highlight, firstPaint) {
  renderBill(state.bill, state.shop, highlight, firstPaint, Boolean(state.pending));
  renderToday(state, highlight?.type === 'today', firstPaint);
  renderLowStock(state.low_stock);
  const locked = state.shop?.locked === true;
  els.activity.hidden = locked;
  renderActivity(locked ? [] : state.activity, firstPaint);
}

function renderLowStock(products = []) {
  els.stock.hidden = products.length === 0;
  els.stockList.replaceChildren(
    ...products.map((product) => {
      const ratio = product.reorder_level > 0 ? Math.min(product.stock / product.reorder_level, 1) : 0;
      return h(
        'li',
        { class: 'stock-row' },
        h('span', { class: 'stock-name' }, product.name),
        h('span', { class: 'stock-left num' }, `${formatQty(product.stock)} ${product.unit} bacha · min ${formatQty(product.reorder_level)}`),
        h('span', { class: 'stock-bar', 'aria-hidden': 'true' }, h('span', { style: `--v: ${Math.round(ratio * 100)}%` })),
      );
    }),
  );
}
