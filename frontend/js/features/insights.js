import { registerCard, registerView } from '../registry.js';
import { formatQty, h } from '../ui.js';
import { commandButton, dataTable, drawerCard, estimateCard, moneyPaise, timeOf } from './galla.js';
import { renderExpenses } from './expenses.js';
import { renderCloseUpi } from './upi.js';

const MODE = { cash: 'Nakad', upi: 'UPI', udhaar: 'Udhaar' };
const TYPE = { credit: 'Udhaar', payment: 'Jama', reversal: 'Radd', sale: 'Bikri' };
const formatQuantity = (qty, unit) => `${formatQty(qty)} ${unit}`;

function breakdown(title, rows) {
  return dataTable(title, ['Hisaab', 'Rakam'], rows.map(([label, amount]) => [label, moneyPaise(amount)]));
}

registerCard('insights.day', (card, ctx) => {
  const rows = [
    ...(card.bill_count ? [
      ...Object.entries(card.sales_paise).map(([mode, amount]) => [`Bill · ${MODE[mode]}`, amount]),
      ['Bill ki kul bikri', card.total_sales_paise],
    ] : []),
    ['Udhaar diya', card.udhaar_given_paise],
    ['Udhaar jama', card.collected_paise],
    ['Kharcha', card.expenses_paise],
  ];
  if (card.gross_profit_paise != null) {
    rows.push(['Bikri ka andaazi munafa', card.gross_profit_paise],
      ['Kharcha ke baad andaazi munafa', card.net_profit_paise]);
  }
  return h('div', { class: 'galla-view' },
    estimateCard(card.sales_estimate, ctx),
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
    card.bill_count ? drawerCard(card.drawer, ctx) : null,
  );
});

registerCard('insights.week', (card, ctx) => {
  const dateLabel = new Intl.DateTimeFormat('hi-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'पिछले 7 दिन · 7-day sales')),
    card.closed_days ? h('p', {}, `${card.closed_days} din ki andaazi bikri `,
      h('strong', { class: 'num' }, moneyPaise(card.estimated_total_paise))) : null,
    card.days.map((day) => {
      const estimate = day.sales_estimate;
      const closed = estimate.total_paise != null;
      const label = dateLabel.format(new Date(`${day.date}T00:00:00+05:30`));
      const status = closed ? `Andaaza ${moneyPaise(estimate.total_paise)}`
        : day.bill_count ? `Bill ${moneyPaise(day.billed_paise)}` : 'Galla baaki';
      return h('details', { class: 'galla-detail' },
        h('summary', {}, h('span', {}, label), h('span', { class: 'num' }, status)),
        breakdown(label, [
          ['Udhaar diya', day.udhaar_given_paise], ['Udhaar jama', day.collected_paise],
          ...(day.bill_count && !closed ? [['Bill · Nakad', day.billed_cash_paise]] : []),
        ]),
        estimateCard(estimate, ctx),
      );
    }),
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
    const today = drawer.today ?? {};
    const upiToday = state.features?.upi?.today ?? {};
    const estimated = today.estimate === true;
    const sales = today.sales_paise ?? state.today?.sales_total_paise ?? 0;
    const amount = (value) => value == null ? 'Abhi nahi' : moneyPaise(value);
    const unassigned = Number(upiToday.unassigned_paise) || 0;
    const closeSummary = h('section', { class: 'card galla-card close-today-summary', id: 'close-today-summary' },
      h('header', { class: 'card-head close-today-head' },
        h('h2', { class: 'card-title', id: 'close-today-title' }, 'Aaj ka hisaab band karein',
          h('span', { class: 'card-title-en', lang: 'en' }, 'Close today')),
        h('span', { class: 'close-today-basis' }, estimated ? 'Andaaza' : 'Bills ke hisaab se')),
      h('strong', { class: 'num close-today-sales', 'data-close-sales': true }, amount(sales)),
      h('p', { class: 'close-today-sales-label', id: 'close-today-sales-label' }, estimated ? 'Estimated paid sales' : 'Billed sales'),
      h('dl', { class: 'close-today-totals' },
        h('div', { class: 'close-today-total' }, h('dt', {}, 'Cash sales'), h('dd', { class: 'num' }, amount(today.cash_sales_paise))),
        h('div', { class: 'close-today-total' }, h('dt', {}, 'UPI sales'), h('dd', { class: 'num' }, amount(today.upi_sales_paise))),
        h('div', { class: 'close-today-total' }, h('dt', {}, 'Udhaar diya'), h('dd', { class: 'num' }, amount(today.udhaar_given_paise))),
        h('div', { class: 'close-today-total' }, h('dt', {}, 'Wapas aaya'), h('dd', { class: 'num' }, amount(today.collected_paise))),
        h('div', { class: 'close-today-total' }, h('dt', {}, 'Kharcha'), h('dd', { class: 'num' }, amount(today.expenses_paise))),
        h('div', { class: 'close-today-total' }, h('dt', {}, 'Gine hue cash'), h('dd', { class: 'num' }, amount(today.counted_cash_paise))),
        h('div', { class: 'close-today-total' }, h('dt', {}, 'Cash hona chahiye'), h('dd', { class: 'num' }, amount(today.expected_cash_paise))),
      ),
      today.updated_at ? h('p', { class: 'close-today-updated' }, `Updated ${timeOf(today.updated_at)}`) : null,
    );
    return h('div', { class: 'galla-view close-today', id: 'close-today', role: 'region',
      'aria-labelledby': 'close-today-title' },
      closeSummary,
      h('section', { class: 'card galla-card close-today-classification', id: 'close-today-classification',
        'aria-labelledby': 'close-today-classification-title' },
        h('header', { class: 'card-head' },
          h('h2', { class: 'card-title', id: 'close-today-classification-title' }, 'UPI payments to classify'),
          h('strong', { class: 'num' }, moneyPaise(unassigned))),
        unassigned > 0
          ? h('button', { class: 'btn', type: 'button', 'data-say': 'Review UPI payments',
            onclick: () => ctx.navigate('upi') }, 'Review UPI payments')
          : h('p', { class: 'empty' }, 'Aaj koi UPI payment baaki nahi.'),
      ),
      h('div', { class: 'galla-actions' },
        commandButton('Galle ki ginti karein', 'galle mein hisaab milao', ctx),
        commandButton('Din ka hisaab', 'din ka hisaab', ctx),
        commandButton('Pichhle 7 din', 'hafte ka hisaab', ctx),
        commandButton('Kisse paise lene hain?', 'kisse paise lene hain', ctx),
      ),
      h('div', { class: 'close-today-review close-review', id: 'close-today-review' },
        estimateCard(drawer.sales_estimate, ctx),
        renderCloseUpi(drawer.sales_estimate?.lines?.upi_received?.entries, ctx),
      ),
      state.today?.bills_count === 0 ? null : drawerCard(drawer, ctx),
      renderExpenses(state.features?.expenses),
    );
  },
});

