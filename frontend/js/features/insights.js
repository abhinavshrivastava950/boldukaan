import { registerCard, registerPanel, registerView } from '../registry.js';
import { formatQty, h } from '../ui.js';
import { commandButton, dataTable, drawerCard, moneyPaise, timeOf } from './galla.js';
import { renderExpenses } from './expenses.js';

const MODE = { cash: 'Nakad', upi: 'UPI', udhaar: 'Udhaar' };
const TYPE = { credit: 'Udhaar', payment: 'Jama', reversal: 'Radd', sale: 'Bikri' };
const formatQuantity = (qty, unit) => `${formatQty(qty)} ${unit}`;

function breakdown(title, rows) {
  return dataTable(title, ['Hisaab', 'Rakam'], rows.map(([label, amount]) => [label, moneyPaise(amount)]));
}

registerCard('insights.day', (card, ctx) => {
  const rows = [
    ...Object.entries(card.sales_paise).map(([mode, amount]) => [MODE[mode], amount]),
    ['Kul bikri', card.total_sales_paise],
    ['Udhaar jama', card.collected_paise],
    ['Kharcha', card.expenses_paise],
  ];
  if (card.gross_profit_paise != null) {
    rows.push(['Bikri ka andaazi munafa', card.gross_profit_paise],
      ['Kharcha ke baad andaazi munafa', card.net_profit_paise]);
  }
  return h('div', { class: 'galla-view' },
    h('section', { class: 'card galla-card' },
      h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Din ka hisaab'),
        h('span', {}, `Aaj · ${timeOf(card.end)} tak`)),
      breakdown('Bikri aur jama', rows),
      card.bill_ids.length ? h('details', { class: 'galla-detail' },
        h('summary', {}, `${card.bill_count} bill`),
        h('div', { class: 'galla-actions' }, card.bill_ids.map((id) => commandButton(`Bill ${id}`, `bill number ${id} dikhao`, ctx))),
      ) : h('p', { class: 'empty' }, 'Aaj koi bill nahi bana.'),
      card.top_items.length ? h('details', { class: 'galla-detail' },
        h('summary', {}, 'Sabse zyada bike'),
        dataTable('Sabse zyada bike', ['Samaan', 'Kitna', 'Bikri'], card.top_items.map((item) => [
          item.name, formatQuantity(item.qty, item.unit), moneyPaise(item.sales_paise),
        ])),
      ) : null,
      h('details', { class: 'galla-detail' }, h('summary', {}, `Stock kam · ${card.low_stock.length}`),
        card.low_stock.length ? dataTable('Kam stock', ['Samaan', 'Bacha'], card.low_stock.map((item) => [
          item.name, formatQuantity(item.stock, item.unit),
        ])) : h('p', { class: 'empty' }, 'Kisi cheez ka stock kam nahi hai.'),
      ),
    ),
    renderExpenses({ entries: card.expenses, total_paise: card.expenses_paise }),
    drawerCard(card.drawer, ctx),
  );
});

registerCard('insights.bill', ({ bill, lines, payments, ledger, stock }) =>
  h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, `Bill ${bill.id}`),
      bill.status === 'void' ? h('span', { class: 'pill' }, 'Radd') : null,
      h('strong', { class: 'num' }, moneyPaise(bill.total_paise))),
    h('p', {}, [bill.customer_name, bill.created_at.slice(0, 10), timeOf(bill.created_at)].filter(Boolean).join(' · ')),
    dataTable('Bill ka samaan', ['Samaan', 'Kitna', 'Rakam'], lines.map((line) => [
      line.name, formatQuantity(line.qty, line.unit), moneyPaise(line.line_paise),
    ])),
    payments.length ? breakdown('Kaise chukaya', payments.map((entry) => [MODE[entry.mode], entry.amount_paise])) : null,
    ledger.length ? h('details', { class: 'galla-detail' }, h('summary', {}, 'Khata ki entries'),
      dataTable('Khata ki entries', ['Entry', 'Kaam', 'Rakam'], ledger.map((entry) => [
        `#${entry.id}`, TYPE[entry.type], moneyPaise(entry.delta_paise),
      ])),
    ) : null,
    stock.length ? h('details', { class: 'galla-detail' }, h('summary', {}, 'Stock ki entries'),
      dataTable('Stock ki entries', ['Samaan', 'Kaam', 'Kitna'], stock.map((entry) => [
        entry.name, TYPE[entry.type], formatQuantity(entry.qty, entry.unit),
      ])),
    ) : null,
  ),
);

registerCard('insights.dues', ({ customers }) => h('section', { class: 'card galla-card' },
  h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Kisse paise lene hain')),
  customers.length ? dataTable('Baaki udhaar', ['Grahak', '0–30 din', '31–60 din', '61+ din', 'Kul'],
    customers.map(({ name, buckets_paise: buckets, total_paise: total }) => [
      name, moneyPaise(buckets['0_30']), moneyPaise(buckets['31_60']), moneyPaise(buckets['61_plus']), moneyPaise(total),
    ])) : h('p', { class: 'empty' }, 'Kisi se paise nahi lene.'),
));

registerView({
  id: 'galla',
  render(state, ctx) {
    const drawer = state.features?.galla;
    if (!drawer) return h('p', { class: 'empty' }, 'Galla khul raha hai…');
    return h('div', { class: 'galla-view' },
      h('div', { class: 'galla-actions' },
        commandButton('Din ka hisaab', 'din ka hisaab', ctx),
        commandButton('Kisse paise lene hain?', 'kisse paise lene hain', ctx),
      ),
      drawerCard(drawer, ctx),
      renderExpenses(state.features?.expenses),
    );
  },
});

registerPanel({
  id: 'galla-balance',
  slot: 'home',
  order: 50,
  render(state, ctx) {
    const drawer = state.features?.galla;
    if (!drawer) return null;
    return h('section', { class: 'card galla-card', 'aria-labelledby': 'galla-balance-title' },
      h('header', { class: 'card-head' },
        h('h2', { class: 'card-title', id: 'galla-balance-title' }, 'Galle mein hona chahiye'),
        h('strong', { class: 'num' }, moneyPaise(drawer.expected_paise)),
      ),
      h('div', { class: 'galla-actions' },
        h('button', { type: 'button', class: 'btn', onclick: () => ctx.navigate('galla') }, 'Galla dekhein'),
      ),
    );
  },
});
