import { registerCard, registerPanel } from '../registry.js';
import { h } from '../ui.js';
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

function renderFollowup(card, ctx) {
  const { receipts, supplier_issues: issues } = card;
  return h('section', { class: 'card upi-stack', 'aria-label': 'Kal ke faisle baaki' },
    h('header', { class: 'card-head' },
      h('h2', { class: 'card-title' }, 'Kal ke faisle baaki'),
      h('time', { datetime: card.business_date, class: 'card-sub' }, card.business_date)),
    changed(card) ? h('p', { class: 'num', role: 'status' },
      `Kal ka close: ${moneyPaise(card.before_paise)} → ${moneyPaise(card.after_paise)}`) : null,
    card.close_update_available ? command(ctx, 'Kal ka close update karein', 'kal ka close update karo',
      'कल का हिसाब अपडेट करें|kal ka close update karo|update yesterday’s close') : null,
    receipts.length ? renderCloseUpi(receipts, ctx, { includeImports: false }) : null,
    issues.length ? h('div', {},
      h('h3', { class: 'card-title' }, 'Supplier ka baaki samaan'),
      h('ul', { class: 'upi-entries' }, issues.map((issue) => supplierRow(issue, ctx)))) : null,
    !receipts.length && !issues.length ? h('p', {}, 'Saare faisle ho gaye.') : null);
}

registerCard('morning_followup.yesterday', renderFollowup);
registerPanel({ id: 'morning-followup', slot: 'morning', render: (state, ctx) => {
  const card = state.features?.morning_followup;
  return card && (card.receipts.length || card.supplier_issues.length
    || card.close_update_available || changed(card)) ? renderFollowup(card, ctx) : null;
} });
