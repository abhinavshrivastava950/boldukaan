import { registerCard, registerPanel } from '../registry.js';
import { h, spokenAliases } from '../ui.js';
import { moneyPaise } from './galla.js';
import { renderCloseUpi } from './upi.js';

function command(ctx, label, text, aliases) {
  return h('button', { type: 'button', class: 'btn', 'data-say': aliases,
    onclick: () => ctx.send(text, { source: 'button' }) }, label);
}

function supplierRow(issue, ctx) {
  const { id, item, supplier_name: name, pending_qty: qty, unit } = issue;
  return h('li', { class: 'supplier-issue' },
    h('strong', {}, `${name} · ${item}`),
    h('p', {}, `${qty} ${unit} baaki`),
    h('div', { class: 'supplier-actions' },
      command(ctx, 'WhatsApp draft', `yesterday supplier remind ${id}`,
        `${name} को याद दिलाएँ|${name} ko yaad dilayein|remind ${name} about ${item}`),
      command(ctx, `${qty} ${unit} mila`, `yesterday supplier received ${id}`,
        `${name} से ${item} मिला|${name} se ${item} mila|${item} received from ${name}`)));
}

function changed(card) {
  return card.before_paise != null && card.after_paise != null && card.before_paise !== card.after_paise;
}

function pendingBalances(card, state) {
  const rows = state?.features?.galla?.pending_balances ?? card.pending_balances ?? [];
  return rows.filter(row => row.close_date === card.business_date);
}

function balanceRow(row, ctx) {
  const { id, customer_name: name, collected_paise: collected, method } = row;
  const amount = h('input', { type: 'text', inputmode: 'decimal', required: true, maxlength: 18,
    'data-say': spokenAliases(`${name} का पुराना बाकी लिखें`, `${name} ka purana baaki likhein`, `enter old balance for ${name}`) });
  return h('li', { class: 'supplier-issue' },
    h('strong', {}, name),
    h('p', {}, `${moneyPaise(collected)} ${method === 'upi' ? 'UPI' : 'cash'} jama · purana baaki batayein`),
    h('form', { class: 'upi-stack', onsubmit: (event) => {
      event.preventDefault();
      const parts = /^(\d+)(?:\.(\d{1,2}))?$/.exec(amount.value.trim());
      const paise = parts ? Number(parts[1]) * 100 + Number((parts[2] || '').padEnd(2, '0')) : NaN;
      if (!Number.isSafeInteger(paise)) {
        ctx.toast('Rakam rupaye mein likhiye, jaise 450 ya 450.50.', 'warn');
        return;
      }
      ctx.send(`galla resolve balance ${id} ${paise}`, { source: 'button' });
    } },
    h('label', {}, 'Purana baaki (₹)', amount),
    h('button', { type: 'submit', class: 'btn',
      'data-say': spokenAliases(`${name} का पुराना बाकी देखें`, `${name} ka purana baaki dekhein`, `review old balance for ${name}`) },
    'Rakam dekhein')));
}

function renderFollowup(card, ctx) {
  const { receipts, supplier_issues: issues } = card;
  const balances = pendingBalances(card, ctx.state());
  return h('section', { class: 'card upi-stack', 'aria-label': 'Kal ke faisle baaki' },
    h('header', { class: 'card-head' },
      h('h2', { class: 'card-title' }, 'Kal ke faisle baaki'),
      h('time', { datetime: card.business_date, class: 'card-sub' }, card.business_date)),
    changed(card) ? h('p', { class: 'num', role: 'status' },
      `Kal ka close: ${moneyPaise(card.before_paise)} → ${moneyPaise(card.after_paise)}`) : null,
    card.close_update_available ? command(ctx, 'Kal ka close update karein', 'kal ka close update karo',
      'कल का हिसाब अपडेट करें|kal ka close update karo|update yesterday’s close') : null,
    receipts.length ? renderCloseUpi(receipts, ctx, { includeImports: false }) : null,
    balances.length ? h('div', {},
      h('h3', { class: 'card-title' }, 'Jama ka purana baaki'),
      h('ul', { class: 'upi-entries' }, balances.map((row) => balanceRow(row, ctx)))) : null,
    issues.length ? h('div', {},
      h('h3', { class: 'card-title' }, 'Supplier ka baaki samaan'),
      h('ul', { class: 'upi-entries' }, issues.map((issue) => supplierRow(issue, ctx)))) : null,
    !receipts.length && !issues.length && !balances.length ? h('p', {}, 'Saare faisle ho gaye.') : null);
}

registerCard('morning_followup.yesterday', renderFollowup);
registerPanel({ id: 'morning-followup', slot: 'morning', render: (state, ctx) => {
  const card = state.features?.morning_followup;
  return card && (card.receipts.length || card.supplier_issues.length
    || pendingBalances(card, state).length || card.close_update_available || changed(card))
    ? renderFollowup(card, ctx) : null;
} });
