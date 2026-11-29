import { registerCard } from '../registry.js';
import { formatMoney, h } from '../ui.js';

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

export function commandButton(label, command, ctx) {
  return h('button', { class: 'btn', type: 'button', onclick: () => ctx.send(command, { source: 'button' }) }, label);
}

const DRAWER_LINES = {
  opening: 'Shuru ki rakam',
  cash_sales: 'Nakad bikri',
  cash_repayments: 'Nakad jama',
  payouts: 'Galle se diye',
};

function entryLabel(key, entry, ctx) {
  if (key === 'cash_sales') return commandButton(`Bill ${entry.bill_id}`, `bill number ${entry.bill_id} dikhao`, ctx);
  if (key === 'cash_repayments') return `${entry.note || 'Khata jama'} · #${entry.id}`;
  if (key === 'payouts' && entry.source === 'expense') return `Kharcha ${entry.category.replace('_', ' ')} · #${entry.id}`;
  if (key === 'opening') return `Shuruat · #${entry.id}`;
  return `${entry.note || 'Galle se diye'} · #${entry.id}`;
}

export function drawerLines(lines, ctx) {
  return Object.entries(DRAWER_LINES).map(([key, label]) => {
    const line = lines[key];
    const total = moneyPaise(key === 'payouts' ? -line.amount_paise : line.amount_paise);
    return h('details', { class: 'galla-detail' },
      h('summary', {}, h('span', {}, label), h('span', { class: 'num' }, total)),
      line.entries.length ? dataTable(label, ['Entry', 'Samay', 'Rakam'], line.entries.map((entry) => [
        entryLabel(key, entry, ctx), timeOf(entry.created_at), moneyPaise(entry.amount_paise),
      ])) : h('p', { class: 'empty' }, 'Koi entry nahi.'),
    );
  });
}

function countLabel(difference) {
  if (difference === 0) return 'Galla mil gaya';
  return `${moneyPaise(Math.abs(difference))} ${difference < 0 ? 'kam' : 'zyada'}`;
}

export function drawerCard(drawer, ctx) {
  const counting = drawer.counted_paise != null;
  const last = drawer.latest_count;
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, counting ? 'Galle ka milaan' : 'Galla')),
    h('p', {}, 'Galle mein hona chahiye ', h('strong', { class: 'num' }, moneyPaise(drawer.expected_paise))),
    counting ? h('p', {}, `Gine ${moneyPaise(drawer.counted_paise)} · ${countLabel(drawer.difference_paise)}`) : null,
    drawerLines(drawer.lines, ctx),
    !counting && last ? h('details', { class: 'galla-detail' },
      h('summary', {}, h('span', {}, `Aakhiri ginti · ${timeOf(last.created_at)}`), countLabel(last.difference_paise)),
      h('p', {}, `Gine ${moneyPaise(last.amount_paise)} · Hisaab ${moneyPaise(last.expected_paise)}`),
      drawerLines(last.lines, ctx),
    ) : null,
    !counting && !last ? h('p', { class: 'empty' }, 'Aaj ki ginti baaki hai.') : null,
  );
}

registerCard('galla.drawer', drawerCard);
registerCard('galla.count', drawerCard);
