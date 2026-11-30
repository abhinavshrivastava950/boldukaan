import { registerCard, registerView } from '../registry.js';
import { formatMoney, formatWhen, h, rupees, safeUrl, spokenAliases } from '../ui.js';
import { renderRequests } from './requests.js';

const amount = (paise) => paise == null ? '—' : formatMoney(rupees(paise));
const quantity = (qty, unit) => `${qty.toLocaleString('en-IN', { maximumFractionDigits: 4 })} ${unit}`;

function card(title, ...body) {
  return h('section', { class: 'card inventory-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, title)), ...body);
}

function table(headers, rows) {
  return h('div', { class: 'inventory-table-wrap', tabindex: '0', role: 'region', 'aria-label': headers.join(', ') },
    h('table', { class: 'table inventory-table' },
      h('thead', {}, h('tr', {}, headers.map(label => h('th', { scope: 'col' }, label)))),
      h('tbody', {}, rows.map(row => h('tr', {}, row.map((cell, index) => index === 0
        ? h('th', { scope: 'row' }, cell)
        : h('td', {}, cell)))))));
}

function orderLink(url, supplier) {
  const href = url && safeUrl(url);
  return href ? h('a', { class: 'btn', href, target: '_blank', rel: 'noopener noreferrer',
    'data-say': spokenAliases(`${supplier} का ऑर्डर`, `${supplier} ka order`, `order from ${supplier}`, 'WhatsApp order'),
  }, 'WhatsApp order') : null;
}

function reorder(groups, hasProducts = true) {
  if (!hasProducts) return h('p', { class: 'empty' }, 'Saamaan jodne ke baad kam stock yahan dikhega.');
  if (!groups.length) return h('p', { class: 'empty' }, 'Abhi mangwane ki zarurat nahi hai.');
  return groups.map(group => h('section', { class: 'inventory-group' },
    h('header', { class: 'inventory-group-head' }, h('h3', {}, group.supplier), orderLink(group.draft, group.supplier)),
    table(['Saamaan', 'Bacha', 'Limit', 'Mangwana', 'Khareed rate'], group.items.map(item => [
      item.name, quantity(item.stock, item.unit), quantity(item.reorder_level, item.unit),
      quantity(item.suggested_qty, item.unit),
      item.supplier_rate_paise == null ? '—' : `${amount(item.supplier_rate_paise)}/${item.unit}`,
    ]))));
}

function purchaseHistory(purchases) {
  if (!purchases.length) return h('p', { class: 'empty' }, 'Jab naya saamaan aaye, uski ginti aur khareed daam boliye.');
  return table(['Saamaan', 'Kitna', 'Supplier', 'Bill', 'Daam / unit', 'Kab'], purchases.map(item => [
    item.name, quantity(item.qty, item.unit), item.supplier ?? '—', amount(item.total_paise),
    amount(item.unit_cost_paise), formatWhen(item.created_at),
  ]));
}

function stockList(products) {
  if (!products.length) return h('p', { class: 'empty' },
    'Stock ki list abhi khaali hai. Pehle saamaan ka bikri daam likhiye. Phir boliye, “aaj 5 kilo aloo aaye”.');
  return table(['Saamaan', 'Bacha', 'Limit', 'Bikri ka daam'], products.map(item => [
    h('span', { class: 'inventory-item' }, item.name,
      item.stock <= item.reorder_level ? h('span', { class: 'pill' }, 'Kam stock') : null),
    h('span', { class: 'num' }, quantity(item.stock, item.unit)),
    quantity(item.reorder_level, item.unit), h('span', { class: 'num' }, amount(item.price_paise)),
  ]));
}

function expiryList(items) {
  if (!items.length) return h('p', { class: 'empty' }, 'Agle dino mein koi likhi hui expiry nahi hai.');
  return table(['Saamaan', 'Expiry', 'Kitna waqt'], items.map(item => [
    item.name, h('time', { datetime: item.expires_on }, item.expires_on),
    item.days_left < 0 ? 'Guzar gayi' : item.days_left === 0 ? 'Aaj' : `${item.days_left} din`,
  ]));
}

function deadStockList(items) {
  if (!items.length) return h('p', { class: 'empty' }, 'Is list mein abhi koi saamaan nahi hai.');
  return table(['Saamaan', 'Bacha', 'Aakhri bikri'], items.map(item => [
    item.name, quantity(item.stock, item.unit), item.last_sale ? formatWhen(item.last_sale) : 'Darj nahi',
  ]));
}

registerView({
  id: 'stock',
  badge: state => state.features?.stock?.reorder?.reduce((sum, group) => sum + group.items.length, 0) || null,
  render(state, ctx) {
    const { products = [], purchases = [], reorder: groups = [], expiry_alerts: expiry = [],
      dead_stock: dead = [] } = state.features?.stock ?? {};
    return h('div', { class: 'inventory-view' },
      h('div', { class: 'inventory-actions' },
        h('button', { type: 'button', class: 'btn', 'data-say': 'मँगवाने की लिस्ट|mangwane ki list|reorder list',
          onclick: () => ctx.send('kal kya mangwana hai', { source: 'button' }) }, 'Mangwane ki list'),
        h('button', { type: 'button', class: 'btn', 'data-say': 'हफ़्ते का मुनाफ़ा|hafte ka munafa|weekly profit',
          onclick: () => ctx.send('is hafte kitna kamaya', { source: 'button' }) }, 'Hafte ka munafa'),
        h('button', { type: 'button', class: 'btn', 'data-say': 'सबसे ज़्यादा बिका|sabse zyada bika|best sellers',
          onclick: () => ctx.send('sabse zyada kya bik raha hai', { source: 'button' }) }, 'Sabse zyada bika'),
        h('button', { type: 'button', class: 'btn', 'data-say': 'हफ़्ते की तुलना|hafte ki tulna|compare weeks',
          onclick: () => ctx.send('is hafte vs pichhle hafte', { source: 'button' }) }, 'Hafte ki tulna')),
      card('Stock ki list', stockList(products)),
      card('Mangwane ki list', reorder(groups, products.length > 0)),
      expiry.length ? card('Expiry', expiryList(expiry)) : null,
      dead.length ? card('30 din se bina bikri', deadStockList(dead)) : null,
      card('Recent khareed', purchaseHistory(purchases)),
      renderRequests(state));
  },
});

const descriptions = { receive: 'Stock mein jodna', damage: 'Kharab stock', count: 'Nayi stock ginti', limit: 'Mangwane ka limit' };

registerCard('stock.confirm', data => card(descriptions[data.op],
  h('p', { class: 'inventory-highlight' }, data.item, ' · ', quantity(data.qty, data.unit)),
  data.supplier ? h('p', {}, 'Supplier ', data.supplier) : null,
  data.amount_paise == null ? null : h('p', {}, 'Bill ', h('strong', { class: 'num' }, amount(data.amount_paise)))));

registerCard('stock.reorder', data => card('Mangwane ki list', reorder(data.groups)));
registerCard('supplier_rates.compare', data => card(`${data.item} ke supplier rate`,
  data.rows.length ? table(['Supplier', 'Khareed rate', 'Aakhri khareed'], data.rows.map(row => [
    row.supplier, `${amount(row.rate_paise)}/${data.unit}`,
    row.last_purchase_date ? h('time', { datetime: row.last_purchase_date }, row.last_purchase_date) : 'Darj nahi',
  ])) : h('p', { class: 'empty' }, 'Abhi koi supplier rate darj nahi hai.')));
registerCard('stock.expiry_confirm', data => card('Expiry likhna',
  h('p', { class: 'inventory-highlight' }, data.name, ' · ',
    h('time', { datetime: data.expires_on }, data.expires_on))));
registerCard('stock.expiry_list', data => card('Expiry', expiryList(data.items)));
registerCard('stock.dead_stock', data => card(`${data.days} din se bina bikri`, deadStockList(data.items)));
registerCard('stock.change', data => card('Cash ka hisaab',
  table(['Rakam', 'Kitna'], [
    ['Diye', amount(data.received_paise)],
    ['Bill', amount(data.bill_paise)],
    data.short_paise ? ['Aur chahiye', amount(data.short_paise)] : ['Wapas', amount(data.change_paise)],
  ])));
registerCard('stock.profit', data => card(`${data.period} ka munafa · Andaaza`,
  data.sale_lines === 0 ? h('p', { class: 'empty' }, 'Abhi bikri nahi likhi gayi.') : null,
  table(['Munafa', 'Rakam'], [
    ['Kharid daam ghata kar', amount(data.profit_paise)],
    ['Kharcha bhi ghata kar', amount(data.net_profit_paise)],
  ]),
  data.missing_cost_lines ? h('p', {}, `${data.missing_cost_lines} bikri lines ka kharid daam baaki hai.`) : null));

registerCard('stock.best', data => card(`${data.period} ki bikri`,
  data.items.length ? table(['Saamaan', 'Bika', 'Bikri'], data.items.map(item => [
    item.name, quantity(item.qty, item.unit), amount(item.sales_paise),
  ])) : h('p', { class: 'empty' }, 'Abhi bikri nahi hui.')));

registerCard('stock.trend', data => {
  if (!data.items.length && !data.previous.length) {
    return card('Hafte ki bikri', h('p', { class: 'empty' }, 'Dono hafton mein abhi bikri nahi likhi gayi.'));
  }
  const current = new Map(data.items.map(item => [item.id, item]));
  const previous = new Map(data.previous.map(item => [item.id, item]));
  const ids = [...new Set([...current.keys(), ...previous.keys()])];
  return card('Hafte ki bikri',
    table(['Saamaan', 'Is hafte', 'Pichhle hafte'], [
      ['Kul bikri', amount(data.sales_paise), amount(data.previous_sales_paise)],
      ...ids.map(id => {
        const item = current.get(id) ?? previous.get(id);
        return [item.name, quantity(current.get(id)?.qty ?? 0, item.unit), quantity(previous.get(id)?.qty ?? 0, item.unit)];
      }),
    ]));
});
