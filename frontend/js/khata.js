import { $, clock, dayLabel, errorText, formatMoney, formatWhen, h, initials, langOf, rupees, setMoney, spokenAliases, toDate } from './ui.js';

const els = {
  khataTotal: $('#khata-total'),
  khataList: $('#khata-list'),
  khataEmpty: $('#khata-empty'),
  drawer: $('#drawer'),
  drawerWho: $('#drawer-who'),
  drawerBody: $('#drawer-body'),
  drawerClose: $('#drawer-close'),
};
let drawerRequest = 0;
let drawerCustomerId = null;
const ENTRY_TYPES = {
  credit: { label: 'Udhaar', sign: '+' },
  opening: { label: 'Purana baaki', sign: '+' },
  payment: { label: 'Jama', sign: '−' },
  reversal: { label: 'Reversal', sign: '' },
};

export function renderKhata(khata, focusId, ctx, firstPaint) {
  const locked = ctx.state()?.shop?.locked === true;
  const customers = locked ? [] : khata?.customers ?? [];
  els.khataTotal.parentElement.hidden = locked;
  els.khataList.hidden = locked;
  setMoney(els.khataTotal, locked ? 0 : rupees(khata?.total_outstanding_paise, khata?.total_outstanding),
    !locked && !firstPaint);

  // A highlighted row glows where it is; the page is not scrolled to it,
  // so the reply the shopkeeper is reading stays put.
  const items = customers.map((customer) => {
    const row = h(
      'button',
      {
        type: 'button',
        class: customer.id === focusId ? 'khata-row is-highlight' : 'khata-row',
        title: `Open ${customer.name}'s khata`,
        'data-say': spokenAliases(`${customer.name} का खाता खोलें`, `${customer.name} ka khata kholo`, `open ${customer.name}'s khata`),
        onclick: () => openCustomer(customer.id, ctx),
      },
      h('span', { class: 'avatar', 'aria-hidden': 'true' }, initials(customer.name)),
      h(
        'span',
        { class: 'khata-who' },
        h('span', { class: 'khata-name' }, customer.name),
        customer.name_hi && customer.name_hi !== customer.name ? h('span', { class: 'khata-name-hi', lang: 'hi' }, customer.name_hi) : null,
      ),
      daysChip(customer.days_since),
      h('span', { class: 'khata-amount num' }, formatMoney(rupees(customer.balance_paise, customer.balance))),
    );
    return h('li', {}, row);
  });

  els.khataList.replaceChildren(...items);
  const customerCount = Number.isInteger(khata?.customer_count) ? khata.customer_count : customers.length;
  const hasDues = customers.some((customer) => rupees(customer.balance_paise, customer.balance) > 0);
  if (customerCount === 0 && !ctx.state()?.shop?.is_demo) {
    els.khataEmpty.textContent = 'Abhi koi khata nahi. Boliye: “Ramesh ko 200 udhaar likho”.';
  } else if (customerCount > 0 && !hasDues) {
    els.khataEmpty.textContent = 'Sab hisaab saaf. Kisi ka udhaar baaki nahi.';
  } else {
    els.khataEmpty.textContent = '';
  }
  els.khataEmpty.hidden = locked || (customerCount > 0 && hasDues);
}

export function clearCustomerDrawer() {
  drawerRequest++;
  drawerCustomerId = null;
  if (els.drawer.open) els.drawer.close();
  renderDrawerHead({ name: 'Khata' });
  els.drawerBody.replaceChildren();
}

/** "aaj" / "3 din", warming in colour as a debt gets older. */
function daysChip(days) {
  if (days == null) return h('span', { class: 'days', 'aria-hidden': 'true' }, '—');
  const age = days >= 15 ? 'stale' : days >= 7 ? 'old' : 'fresh';
  const label = days <= 0 ? 'aaj' : `${days} din`;
  const title = days <= 0 ? 'Last activity today' : `Last activity ${days} day${days === 1 ? '' : 's'} ago`;
  return h('span', { class: 'days', dataset: { age }, title }, label);
}

export async function openCustomer(id, ctx) {
  if (ctx.state()?.shop?.locked) return;
  drawerCustomerId = id;
  const known = ctx.state()?.khata?.customers?.find((customer) => customer.id === id);
  renderDrawerHead(known ?? { name: 'Khata' });
  els.drawerBody.replaceChildren(h('p', { class: 'drawer-status' }, 'Khata khul raha hai…'));
  if (!els.drawer.open) els.drawer.showModal();
  await refreshCustomerDrawer(ctx);
}

export async function refreshCustomerDrawer(ctx) {
  const id = drawerCustomerId;
  if (id == null || !els.drawer.open || ctx.state()?.shop?.locked) return;
  const request = ++drawerRequest;
  els.drawer.setAttribute('aria-busy', 'true');
  try {
    const detail = await ctx.api(`/api/customers/${encodeURIComponent(id)}`);
    if (request === drawerRequest && drawerCustomerId === id && els.drawer.open) renderCustomer(detail);
  } catch (error) {
    if (request === drawerRequest && drawerCustomerId === id && els.drawer.open) {
      els.drawerBody.replaceChildren(h('p', { class: 'drawer-status' }, `Khata nahi khul paaya. ${errorText(error)}`));
    }
  } finally {
    if (request === drawerRequest) els.drawer.removeAttribute('aria-busy');
  }
}

function renderDrawerHead(customer) {
  els.drawerWho.replaceChildren(
    customer.id != null ? h('span', { class: 'avatar', 'aria-hidden': 'true' }, initials(customer.name)) : null,
    h(
      'h2',
      { class: 'drawer-title', id: 'drawer-title' },
      customer.name,
      customer.name_hi && customer.name_hi !== customer.name ? h('span', { class: 'drawer-title-hi', lang: 'hi' }, customer.name_hi) : null,
    ),
  );
}

function renderCustomer({ customer, entries = [] }) {
  renderDrawerHead(customer);

  const balance = rupees(customer.balance_paise, customer.balance);
  const summary = h(
    'div',
    { class: 'ledger-sum' },
    h(
      'div',
      {},
      h('p', { class: 'ledger-sum-label' }, balance > 0 ? 'Baaki' : balance < 0 ? 'Advance' : 'Hisaab'),
      h('p', { class: 'ledger-sum-value num', 'data-clear': balance <= 0 }, balance === 0 ? 'Saaf' : formatMoney(Math.abs(balance))),
    ),
    h(
      'div',
      { class: 'ledger-sum-side' },
      customer.phone ? h('a', { href: `tel:${customer.phone}`,
        'data-say': spokenAliases(`${customer.name} को फ़ोन करें`, `${customer.name} ko phone karein`, `call ${customer.name}`),
      }, customer.phone) : h('span', {}, 'No phone saved'),
      customer.last_activity ? h('p', {}, `Last: ${formatWhen(customer.last_activity)}`) : null,
    ),
  );

  // Newest first; each row carries the balance right after it.
  const time = (entry) => toDate(entry.at)?.getTime() ?? 0;
  const sorted = [...entries].sort((a, b) => time(b) - time(a) || b.id - a.id);

  const list = sorted.length
    ? h(
        'ol',
        { class: 'entries' },
        ...sorted.map((entry) => {
          const type = ENTRY_TYPES[entry.type] ?? { label: entry.type, sign: '' };
          const value = rupees(entry.amount_paise, entry.amount);
          const amount = type.sign ? `${type.sign}${formatMoney(Math.abs(value))}` : formatMoney(value);
          const date = toDate(entry.at);
          return h(
            'li',
            { class: `entry entry--${entry.type}` },
            h(
              'div',
              { class: 'entry-when' },
              h('span', {}, date ? dayLabel(date) : ''),
              h('span', { class: 'entry-time' }, date ? clock.format(date) : ''),
            ),
            h(
              'div',
              {},
              h('span', { class: 'entry-type' }, type.label),
              h('span', { class: 'entry-note', lang: langOf(entry.note) }, entry.note || '—'),
            ),
            h(
              'div',
              { class: 'entry-money' },
              h('span', { class: 'entry-amount num' }, amount),
              h('span', { class: 'entry-balance num' }, `Baaki ${formatMoney(rupees(entry.running_balance_paise, entry.running_balance))}`),
            ),
          );
        }),
      )
    : h('p', { class: 'drawer-status' }, 'Is khaate mein abhi koi entry nahi.');

  els.drawerBody.replaceChildren(summary, h('h3', { class: 'entries-title' }, 'Hisaab'), list);
}

export function wireKhata() {
  els.drawerClose.addEventListener('click', () => els.drawer.close());
  els.drawer.addEventListener('close', () => {
    if (els.drawer.open) return;
    drawerRequest++;
    drawerCustomerId = null;
    els.drawer.removeAttribute('aria-busy');
  });
  els.drawer.addEventListener('click', (event) => {
    if (event.target === els.drawer) els.drawer.close();
  });
}
