import { registerCard, registerView } from '../registry.js';
import { formatWhen, h, safeUrl } from '../ui.js';

function requestRows(entries, ready) {
  if (!entries.length) return h('p', { class: 'empty' }, ready ? 'Abhi kisi ka saamaan nahi aaya.' : 'Abhi koi request baaki nahi hai.');
  return h('ul', { class: 'request-list' }, entries.map(entry => {
    const href = entry.draft && safeUrl(entry.draft);
    return h('li', { class: 'request-row' },
      h('div', {},
        h('strong', {}, entry.item_name),
        h('span', { class: 'request-details' }, entry.customer_name, ' · ', formatWhen(entry.created_at))),
      ready && href ? h('a', { class: 'btn', href, target: '_blank', rel: 'noopener noreferrer' }, 'WhatsApp draft') : null);
  }));
}

function requestSection(title, entries, ready = false) {
  return h('section', { class: 'card requests-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, title)),
    requestRows(entries, ready));
}

registerView({
  id: 'requests', label: 'Requests', labelHi: 'रिक्वेस्ट', icon: 'chat', order: 35,
  badge: state => state.features?.requests?.ready?.length || null,
  render(state) {
    const { open = [], ready = [] } = state.features?.requests ?? {};
    return h('div', { class: 'requests-view' },
      requestSection('Grahakon ke liye mangwana hai', open),
      requestSection('Saamaan aa gaya', ready, true));
  },
});

registerCard('requests.confirm', data => h('section', { class: 'card requests-card' },
  h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Grahak ki request')),
  h('p', {}, h('strong', {}, data.item), ' · ', data.customer)));
registerCard('requests.open', data => requestSection('Grahakon ke liye mangwana hai', data.items));
registerCard('requests.ready', data => requestSection('Saamaan aa gaya', data.items, true));
registerCard('stock.received', data => data.ready.length ? requestSection('Saamaan aa gaya', data.ready, true) : null);
