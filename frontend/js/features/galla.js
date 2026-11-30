import { registerCard } from '../registry.js';
import { formatMoney, h, spokenAliases } from '../ui.js';

const clock = new Intl.DateTimeFormat('en-IN', {
  hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});

export const moneyPaise = (paise) => formatMoney(paise / 100);
export const timeOf = (iso) => clock.format(new Date(iso));

export function dataTable(label, headers, rows) {
  return h('div', { class: 'galla-table-wrap' },
    h('table', { class: 'table galla-table', 'aria-label': label },
      h('thead', {}, h('tr', {}, headers.map((header) => h('th', { scope: 'col' }, header)))),
      h('tbody', {}, rows.map((row) => h('tr', {}, row.map((cell) => h('td', {}, cell))))),
    ),
  );
}

export function commandButton(label, command, ctx, english) {
  return h('button', { class: 'btn', type: 'button', 'data-say': spokenAliases(label, command, english),
    onclick: () => ctx.send(command, { source: 'button' }) }, label);
}

const DRAWER_LINES = {
  opening: ['Shuru ki rakam', 'opening cash'],
  cash_sales: ['Nakad bikri', 'cash sales'],
  cash_repayments: ['Nakad jama', 'cash repayments'],
  payouts: ['Galle se diye', 'cash paid out'],
};

function entryLabel(key, entry, ctx) {
  if (key === 'cash_sales') return commandButton(`Bill ${entry.bill_id}`, `bill number ${entry.bill_id} dikhao`, ctx,
    `show bill ${entry.bill_id}`);
  if (key === 'cash_repayments') return `${entry.note || 'Khata jama'} · #${entry.id}`;
  if (key === 'payouts' && entry.source === 'expense') return `Kharcha ${entry.category.replace('_', ' ')} · #${entry.id}`;
  if (key === 'opening') return `Shuruat · #${entry.id}`;
  return `${entry.note || 'Galle se diye'} · #${entry.id}`;
}

export function drawerLines(lines, ctx) {
  return Object.entries(DRAWER_LINES).map(([key, [label, english]]) => {
    const line = lines[key];
    const total = moneyPaise(key === 'payouts' ? -line.amount_paise : line.amount_paise);
    return h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': spokenAliases(label, english) }, h('span', {}, label), h('span', { class: 'num' }, total)),
      line.entries.length ? dataTable(label, ['Entry', 'Samay', 'Rakam'], line.entries.map((entry) => [
        entryLabel(key, entry, ctx), timeOf(entry.created_at), moneyPaise(entry.amount_paise),
      ])) : h('p', { class: 'empty' }, 'Koi entry nahi.'),
    );
  });
}

const ESTIMATE_LINES = [
  ['counted', 'Gine hue nakad', 1, 'counted cash'],
  ['opening', 'Shuru ki rakam', -1, 'opening cash'],
  ['payouts', 'Galle se diye', 1, 'cash paid out'],
  ['cash_repayments', 'Nakad khata jama', -1, 'cash khata payments'],
  ['upi_received', 'UPI se aaye', 1, 'UPI received'],
  ['upi_repayments', 'UPI khata jama', -1, 'UPI khata payments'],
];

function estimateEntry(key, entry, ctx) {
  if (key === 'counted') return entry.id ? `Ginti #${entry.id}` : 'Abhi ki ginti';
  if (entry.source === 'upi_inbox') {
    return commandButton(entry.reference || `UPI receipt #${entry.id}`, `UPI inbox ${entry.id}`, ctx,
      `show UPI receipt ${entry.id}`);
  }
  if (entry.source === 'bill_payment') return entryLabel('cash_sales', entry, ctx);
  if (key === 'upi_repayments' || entry.source === 'ledger') return `Khata jama · #${entry.id}`;
  return entryLabel(key, entry, ctx);
}

export function estimateCard(estimate, ctx) {
  if (!estimate) return null;
  const { lines, total_paise: total, cash_paise: cash, upi_paise: upi } = estimate;
  const missing = lines.opening.entries.length ? 'Galla giniye.' : 'Galle ki shuru ki rakam boliye.';
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Andaazi bikri'),
      total == null ? null : h('strong', { class: 'num galla-estimate-total' }, moneyPaise(total))),
    total == null ? h('p', { class: 'empty' }, missing) : null,
    h('p', {}, `Nakad ${cash == null ? '—' : moneyPaise(cash)} · UPI ${moneyPaise(upi)}`),
    ESTIMATE_LINES.map(([key, label, sign, english]) => {
      const { entries, amount_paise: amount } = lines[key];
      const change = amount == null || (key === 'opening' && !entries.length)
        ? '—' : `${sign < 0 ? '−' : '+'}${moneyPaise(amount)}`;
      return h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': spokenAliases(label, english) }, h('span', {}, label), h('span', { class: 'num' }, change)),
        entries.length ? dataTable(label, ['Entry', 'Samay', 'Rakam'], entries.map((entry) => [
          estimateEntry(key, entry, ctx), timeOf(entry.created_at), moneyPaise(entry.amount_paise),
        ])) : h('p', { class: 'empty' }, 'Koi entry nahi.'),
      );
    }),
  );
}

function countLabel(difference) {
  if (difference === 0) return 'Galla mil gaya';
  return `${moneyPaise(Math.abs(difference))} ${difference < 0 ? 'kam' : 'zyada'}`;
}

export function drawerCard(drawer, ctx) {
  if (drawer.show_estimate) return estimateCard(drawer.sales_estimate, ctx);
  const counting = drawer.counted_paise != null;
  const last = drawer.latest_count;
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, counting ? 'Galle ka milaan' : 'Galla')),
    h('p', {}, 'Galle mein hona chahiye ', h('strong', { class: 'num' }, moneyPaise(drawer.expected_paise))),
    counting ? h('p', {}, `Gine ${moneyPaise(drawer.counted_paise)} · ${countLabel(drawer.difference_paise)}`) : null,
    drawerLines(drawer.lines, ctx),
    !counting && last ? h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': 'आख़िरी गिनती|aakhiri ginti|last cash count' },
        h('span', {}, `Aakhiri ginti · ${timeOf(last.created_at)}`), countLabel(last.difference_paise)),
      h('p', {}, `Gine ${moneyPaise(last.amount_paise)} · Hisaab ${moneyPaise(last.expected_paise)}`),
      drawerLines(last.lines, ctx),
    ) : null,
    !counting && !last ? h('p', { class: 'empty' }, 'Aaj ki ginti baaki hai.') : null,
  );
}

registerCard('galla.drawer', drawerCard);
registerCard('galla.count', drawerCard);
