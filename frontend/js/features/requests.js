import { registerCard, registerPanel, registerView } from '../registry.js';
import { formatWhen, h, safeUrl, spokenAliases } from '../ui.js';

function requestRows(entries, ready) {
  if (!entries.length) return h('p', { class: 'empty' }, ready ? 'Abhi kisi ka saamaan nahi aaya.'
    : 'Abhi koi request baaki nahi hai. Boliye, “Meena ko aloo aate hi batana”.');
  return h('ul', { class: 'request-list' }, entries.map(entry => {
    const href = entry.draft && safeUrl(entry.draft);
    return h('li', { class: 'request-row' },
      h('div', {},
        h('strong', {}, entry.item_name),
        h('span', { class: 'request-details' }, entry.customer_name, ' · ', formatWhen(entry.created_at))),
      ready && href ? h('a', { class: 'btn', href, target: '_blank', rel: 'noopener noreferrer',
        'data-say': spokenAliases(`${entry.customer_name} को खबर दें`, `${entry.customer_name} ko khabar dein`,
          `notify ${entry.customer_name}`, 'WhatsApp draft'),
      }, 'WhatsApp draft') : null);
  }));
}

function requestSection(title, entries, ready = false) {
  return h('section', { class: 'card requests-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, title)),
    requestRows(entries, ready));
}

export function renderRequests(state) {
  const { open = [], ready = [] } = state.features?.requests ?? {};
  const orders = state.features?.orders?.open ?? [];
  return h('div', { class: 'requests-view' },
    orderSection(orders),
    requestSection('Grahakon ke liye mangwana hai', open),
    requestSection('Saamaan aa gaya', ready, true));
}

function orderSection(orders) {
  return h('section', { class: 'card requests-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Delivery orders')),
    orders.length ? h('ul', { class: 'request-list' }, orders.map(order =>
      h('li', { class: 'request-row' },
        h('div', {},
          h('strong', {}, order.customer_name),
          h('span', { class: 'request-details' }, order.items.map(item =>
            `${item.qty} ${item.unit} ${item.name}`).join(' · ')),
          h('span', { class: 'request-details' }, `Delivery ${order.delivery_text}`,
            order.helper_name ? ` · ${order.helper_name} delivers` : '')))))
      : h('p', { class: 'empty' }, 'Abhi koi delivery order nahi hai.'));
}

function orderCard(title, data) {
  const order = data.order ?? data;
  const items = order.items ?? [];
  return h('section', { class: 'card requests-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, title)),
    h('p', {}, order.customer_name),
    items.length ? h('ul', { class: 'request-list' }, items.map(item =>
      h('li', { class: 'request-row' }, `${item.qty} ${item.unit} ${item.name}`))) : null,
    order.helper_name ? h('p', { class: 'request-details' }, `${order.helper_name} delivers`) : null,
    order.delivery_text ? h('p', { class: 'request-details' }, `Delivery ${order.delivery_text}`) : null);
}

registerView({
  id: 'requests', label: 'Requests', labelHi: 'रिक्वेस्ट', icon: 'chat', order: 35,
  badge: state => state.features?.requests?.ready?.length || null,
  render: renderRequests,
});

registerPanel({
  id: 'ready-requests', slot: 'counter', order: 70,
  render(state, ctx) {
    const count = state.features?.requests?.ready?.length ?? 0;
    return h('section', { class: 'card requests-card', hidden: count === 0 },
      h('header', { class: 'card-head' },
        h('h2', { class: 'card-title' }, 'Grahakon ka saamaan aa gaya'),
        h('span', { class: 'pill num' }, String(count))),
      h('button', { type: 'button', class: 'btn', 'data-say': 'ग्राहकों की माँग देखें|grahakon ki maang dekhein|view requests',
        onclick: () => ctx.navigate('requests') }, 'Requests dekhein'));
  },
});

registerCard('requests.confirm', data => h('section', { class: 'card requests-card' },
  h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Grahak ki request')),
  h('p', {}, h('strong', {}, data.item), ' · ', data.customer)));
registerCard('orders.review', data => orderCard('Order review', data));
registerCard('orders.saved', data => orderCard('Order saved', data));
registerCard('orders.assign_review', data => orderCard('Delivery helper review', data));
registerCard('orders.bill_review', data => orderCard('Order to bill', data));
registerCard('orders.cancel_review', data => orderCard('Cancel delivery order', data));
registerCard('orders.assigned', data => orderCard('Delivery helper assigned', data));
registerCard('orders.cancelled', data => orderCard('Order cancelled', data));
registerCard('orders.billed', data => orderCard('Bill opened', data));
registerCard('requests.open', data => requestSection('Grahakon ke liye mangwana hai', data.items));
registerCard('requests.ready', data => requestSection('Saamaan aa gaya', data.items, true));
registerCard('stock.received', data => data.ready.length ? requestSection('Saamaan aa gaya', data.ready, true) : null);
