import { registerCard } from '../registry.js';
import { formatMoney, h } from '../ui.js';

function returnCard(card) {
  const { returned, replacement } = card;
  const total = (paise) => formatMoney(paise / 100);
  if (card.stock_neutral) {
    return h('section', { class: 'card', 'aria-label': 'Saamaan badla' },
      h('h2', { class: 'card-title' }, card.type === 'returns.saved' ? 'Badla likh diya' : 'Saamaan badla'),
      h('p', {}, `${returned.qty} ${returned.unit} ${returned.name} · Paise wahi`));
  }
  return h('section', { class: 'card', 'aria-label': 'Saamaan ki wapsi' },
    h('h2', { class: 'card-title' }, card.type === 'returns.saved' ? 'Wapsi likh di' : 'Saamaan ki wapsi'),
    h('dl', {},
      h('dt', {}, 'Stock mein wapas'), h('dd', {}, `${returned.qty} ${returned.unit} ${returned.name}`),
      replacement ? h('dt', {}, 'Badle mein diya') : null,
      replacement ? h('dd', {}, `${replacement.qty} ${replacement.unit} ${replacement.name} · ${total(card.total_paise)}`) : null,
      card.mode !== 'stock' ? h('dt', {}, card.mode === 'cash' ? 'Cash ka farq' : 'Khate ka farq') : null,
      card.mode !== 'stock' ? h('dd', {}, total(card.difference_paise)) : null,
    ),
  );
}

registerCard('returns.review', returnCard);
registerCard('returns.saved', returnCard);
