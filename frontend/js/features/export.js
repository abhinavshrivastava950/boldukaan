import { registerCard, registerPanel } from '../registry.js';
import { h, spokenAliases } from '../ui.js';

const files = {
  khata: ['Khata', 'खाता'],
  ledger: ['Ledger', 'लेजर'],
  sales: ['Bikri', 'बिक्री'],
  upi: ['UPI', 'यूपीआई'],
  closes: ['Saved closes', 'गल्ले के हिसाब'],
};

const filesByLabel = Object.fromEntries(Object.values(files).map(([label, hindi]) => [label, hindi]));

function downloads(links) {
  return h('div', { class: 'galla-actions' }, links.map(({ label, url }) =>
    h('a', { class: 'btn', href: url, download: true,
      'data-say': spokenAliases(`${filesByLabel[label]} डाउनलोड करें`, `${label} download karo`, `download ${label}`),
    }, label)));
}

registerCard('export.links', (card) => downloads(card.links));

registerPanel({
  id: 'hisaab-download', slot: 'settings',
  render(state) {
    return h('section', { 'aria-label': 'Hisaab download' },
      h('h2', { class: 'card-title' }, 'Hisaab download (CSV)'),
      state.shop?.locked ? h('p', { class: 'empty' }, 'Download ke liye owner PIN daaliye.')
        : downloads(Object.entries(files).map(([kind, [label]]) => ({ label, url: `/api/export/${kind}.csv` }))));
  },
});
