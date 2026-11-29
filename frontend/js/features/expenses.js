import { registerCard } from '../registry.js';
import { h } from '../ui.js';
import { dataTable, moneyPaise, timeOf } from './galla.js';

const CATEGORIES = {
  bijli: 'Bijli', kiraya: 'Kiraya', transport: 'Aana-jana', salary: 'Pagaar',
  chai_nashta: 'Chai nashta', safai: 'Safai', recharge: 'Recharge', other: 'Doosra kharcha',
};

const modeLabel = (mode) => mode === 'cash' ? 'Nakad' : 'UPI';

export function renderExpenses(expenses) {
  if (!expenses) return null;
  const { entries, total_paise: total } = expenses;
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Aaj ka kharcha'),
      h('strong', { class: 'num' }, moneyPaise(total))),
    entries.length ? dataTable('Kharcha', ['Kharcha', 'Samay', 'Kaise diya', 'Rakam'], entries.map((entry) => [
      CATEGORIES[entry.category], timeOf(entry.created_at), modeLabel(entry.pay_mode), moneyPaise(entry.amount_paise),
    ])) : h('p', { class: 'empty' }, 'Aaj koi kharcha nahi likha.'),
  );
}

registerCard('expenses.entry', (entry) => h('section', { class: 'card galla-card' },
  h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, CATEGORIES[entry.category]),
    h('strong', { class: 'num' }, moneyPaise(entry.amount_paise))),
  h('p', {}, modeLabel(entry.pay_mode)),
));
