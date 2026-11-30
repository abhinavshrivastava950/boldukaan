import { registerCard, registerView } from '../registry.js';
import { formatQty, h, spokenAliases } from '../ui.js';
import { closePreview, closeRecord, commandButton, dataTable, drawerCard, estimateCard, moneyPaise, timeOf } from './galla.js';
import { renderExpenses } from './expenses.js';
import { renderCloseUpi } from './upi.js';

const MODE = { cash: 'Nakad', upi: 'UPI', udhaar: 'Udhaar' };
const TYPE = { credit: 'Udhaar', payment: 'Jama', reversal: 'Radd', sale: 'Bikri' };
const formatQuantity = (qty, unit) => `${formatQty(qty)} ${unit}`;

function breakdown(title, rows) {
  return dataTable(title, ['Hisaab', 'Rakam'], rows.map(([label, amount]) => [label, moneyPaise(amount)]));
}

registerCard('insights.day', (card, ctx) => {
  const day = card.yesterday ? `Kal · ${card.start.slice(0, 10)}` : `Aaj · ${timeOf(card.end)} tak`;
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
    card.saved_close ? closeRecord(card.saved_close, ctx) : estimateCard(card.sales_estimate, ctx),
    h('section', { class: 'card galla-card' },
      h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Din ka hisaab'),
        h('span', {}, day)),
      breakdown('Bikri aur jama', rows),
      card.bill_ids.length ? h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': card.yesterday ? 'कल के बिल|kal ke bill|yesterday’s bills' : 'आज के बिल|aaj ke bill|today’s bills' },
          `${card.bill_count} bill`),
        h('div', { class: 'galla-actions' }, card.bill_ids.map((id) =>
          commandButton(`Bill ${id}`, `bill number ${id} dikhao`, ctx,
            `बिल ${id} दिखाएँ|bill number ${id} dikhao|show bill ${id}`))),
      ) : h('p', { class: 'empty' }, `${card.yesterday ? 'Kal' : 'Aaj'} koi bill nahi bana.`),
      card.top_items.length ? h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': 'सबसे ज़्यादा बिके|sabse zyada bike|top sellers' }, 'Sabse zyada bike'),
        dataTable('Sabse zyada bike', ['Samaan', 'Kitna', 'Bikri'], card.top_items.map((item) => [
          item.name, formatQuantity(item.qty, item.unit), moneyPaise(item.sales_paise),
        ])),
      ) : null,
      h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': 'कम स्टॉक|stock kam|low stock' }, `Stock kam · ${card.low_stock.length}`),
        card.low_stock.length ? dataTable('Kam stock', ['Samaan', 'Bacha'], card.low_stock.map((item) => [
          item.name, formatQuantity(item.stock, item.unit),
        ])) : h('p', { class: 'empty' }, 'Kisi cheez ka stock kam nahi hai.'),
      ),
    ),
    card.yesterday ? null : renderExpenses({ entries: card.expenses, total_paise: card.expenses_paise }),
    !card.yesterday && card.bill_count ? drawerCard(card.drawer, ctx) : null,
  );
});
registerCard('insights.week', (card, ctx) => {
  const dateLabel = new Intl.DateTimeFormat('hi-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
  const englishDate = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'पिछले 7 दिन · 7-day sales')),
    card.closed_days ? h('p', {}, `${card.closed_days} din ki andaazi bikri `,
      h('strong', { class: 'num' }, moneyPaise(card.estimated_total_paise))) : null,
    card.days.map((day) => {
      const estimate = day.sales_estimate;
      const closed = estimate.total_paise != null;
      const date = new Date(`${day.date}T00:00:00+05:30`);
      const label = dateLabel.format(date);
      const status = closed ? `Andaaza ${moneyPaise(estimate.total_paise)}`
        : day.bill_count ? `Bill ${moneyPaise(day.billed_paise)}` : 'Galla baaki';
      return h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': spokenAliases(label, `show ${englishDate.format(date)}`) },
          h('span', {}, label), h('span', { class: 'num' }, status)),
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
      line.name, line.quantity_known === 0 ? '—' : formatQuantity(line.qty, line.unit), moneyPaise(line.line_paise),
    ])),
    payments.length ? breakdown('Kaise chukaya', payments.map((entry) => [MODE[entry.mode], entry.amount_paise])) : null,
    ledger.length ? h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': 'खाते की एंट्री|khata ki entries|khata entries' }, 'Khata ki entries'),
      dataTable('Khata ki entries', ['Entry', 'Kaam', 'Rakam'], ledger.map((entry) => [
        `#${entry.id}`, TYPE[entry.type], moneyPaise(entry.delta_paise),
      ])),
    ) : null,
    stock.length ? h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': 'स्टॉक की एंट्री|stock ki entries|stock entries' }, 'Stock ki entries'),
      dataTable('Stock ki entries', ['Samaan', 'Kaam', 'Kitna'], stock.map((entry) => [
        entry.name, TYPE[entry.type], formatQuantity(entry.qty, entry.unit),
      ])),
    ) : null,
  ),
);

registerCard('insights.dues', ({ customers }) => h('section', { class: 'card galla-card' },
  h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Kisse paise lene hain')),
  customers.length ? dataTable('Baaki udhaar', ['Grahak', '0–30 din', '31–60 din', '61+ din', 'Kul', 'Sabse purana'],
    customers.map(({ name, buckets_paise: buckets, total_paise: total, oldest_days: oldest }) => [
      name, moneyPaise(buckets['0_30']), moneyPaise(buckets['31_60']), moneyPaise(buckets['61_plus']), moneyPaise(total),
      oldest == null ? '—' : `${oldest} din`,
    ])) : h('p', { class: 'empty' }, 'Kisi se paise nahi lene.'),
));

registerView({
  id: 'galla',
  render(state, ctx) {
    const drawer = state.features?.galla;
    if (!drawer) return h('p', { class: 'empty' }, 'Galla khul raha hai…');
    const close = drawer.close_today;
    const receipts = close?.draft?.evidence.receipts || close?.updated_evidence?.receipts
      || close?.record?.evidence.receipts || drawer.sales_estimate?.lines?.upi_received?.entries;
    return h('div', { class: 'galla-view close-today' },
      h('div', { class: 'galla-actions' },
        commandButton(close?.draft ? 'Close today jaari rakhein' : 'Close today', 'close today', ctx, close?.draft
          ? 'आज का हिसाब जारी रखें|aaj ka hisaab jaari rakhein|continue close today'
          : 'आज का हिसाब बंद करें|aaj ka hisaab band karo|close today'),
        commandButton('Din ka hisaab', 'din ka hisaab', ctx, 'Din ka hisaab|Day summary'),
        commandButton('Pichhle 7 din', 'hafte ka hisaab', ctx, 'Pichhle 7 din|Last seven days'),
        commandButton('Kisse paise lene hain?', 'kisse paise lene hain', ctx, 'Kisse paise lene hain|Who owes me'),
      ),
      close?.draft ? closePreview(close.draft.evidence, ctx, true, close.draft.estimate.lines.upi_received.entries) : null,
      close?.record ? closeRecord(close.record, ctx, receipts) : null,
      close?.draft || close?.record ? null : renderCloseUpi(receipts, ctx),
      close?.yesterday_draft ? commandButton('Kal ka close jaari rakhein', 'kal ka hisaab band karo', ctx,
        'Kal ka close jaari rakhein|Resume yesterday’s close') : null,
      close?.yesterday ? h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': 'Kal ka close dekhein|Show yesterday’s close' }, 'Kal ka close'),
        closeRecord(close.yesterday, ctx, null)) : null,
      close?.draft || close?.record ? null : estimateCard(drawer.sales_estimate, ctx),
      state.today?.bills_count === 0 ? null : drawerCard(drawer, ctx),
      renderExpenses(state.features?.expenses),
    );
  },
});
