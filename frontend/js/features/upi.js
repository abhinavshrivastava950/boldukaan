import { registerCard, registerPanel, registerView } from '../registry.js';
import { formatMoney, h } from '../ui.js';
import { loadQr } from '../upi-qr.js';

const rupees = (paise) => formatMoney(paise / 100);

function command(ctx, label, send, { aliases = `${label}|${send}`, choice } = {}) {
  return h('button', {
    type: 'button', class: choice ? 'action upi-classify-btn' : 'action',
    'data-choice': choice, 'data-say': aliases,
    onclick: () => ctx.send(send, { source: 'button' }),
  }, label);
}

function upiLink(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'upi:' && url.hostname === 'pay' ? url.href : null;
  } catch {
    return null;
  }
}

registerCard('upi.qr', (card) => {
  const qr = h('div', { class: 'upi-qr', hidden: true });
  const link = upiLink(card.upi_url);
  const status = h('p', { class: 'card-sub', role: 'status', hidden: true });
  loadQr(qr, card.svg_url).then((loaded) => {
    if (!loaded) {
      status.textContent = 'UPI QR nahi khul paaya.';
      status.hidden = false;
    }
  });
  return h('section', { class: 'upi-qr', 'aria-label': 'UPI payment' },
    h('strong', { class: 'num' }, rupees(card.amount_paise)),
    card.demo ? h('small', {}, 'Demo QR · Isse payment nahi hoti') : null,
    qr, status, link ? h('a', { class: 'action', href: link, 'data-say': 'UPI app kholein|Open UPI app' }, 'UPI app kholein') : null,
  );
});

registerCard('upi.inbox', (card, ctx) => {
  const waiting = card.inbox.filter((entry) => !entry.matched).length;
  const hint = card.needs_statement ? 'Milaan karne ke liye UPI statement ki CSV daliye.'
    : card.no_bill ? 'Koi bill khula nahi hai. Payment ka SMS UPI inbox mein daliye.'
      : card.inbox.length ? `${waiting} payment khate ya bill se nahi jude`
      : 'Paise aane ka SMS ya app notification inbox mein daliye.';
  return h('div', { class: 'upi-actions' },
    h('p', {}, hint),
    h('button', { type: 'button', class: 'action', 'data-say': 'UPI inbox kholein|Open UPI inbox',
      onclick: () => ctx.navigate('upi') }, 'UPI inbox kholein'),
  );
});

function reconcileGroup(title, entries, english) {
  return h('details', { class: 'upi-group', open: entries.length > 0 },
    h('summary', { 'data-say': `${title}|${english}` }, `${title} (${entries.length})`),
    h('ul', {}, entries.map((entry) => h('li', {},
      h('span', {}, entry.reference || new Date(entry.timestamp).toLocaleString('en-IN', {
        dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kolkata',
      })),
      h('strong', { class: 'num' }, rupees(entry.amount_paise)),
    ))),
  );
}

registerCard('upi.reconciliation', (card) => h('div', { class: 'upi-stack' },
  reconcileGroup('Mile hue payment', card.matched.map(({ statement }) => statement), 'Matched payments'),
  reconcileGroup('Sirf statement mein', card.statement_only, 'Statement only'),
  reconcileGroup('Sirf dukaan ke hisaab mein', card.books_only, 'Books only'),
));

registerCard('upi.bulk', (card, ctx) => {
  const skipped = [
    card.duplicates ? `${card.duplicates} pehle se` : '',
    card.conflicts ? `${card.conflicts} ki rakam alag` : '',
    card.unread ? `${card.unread} samajh nahi aaye` : '',
  ].filter(Boolean);
  const waiting = card.rows.filter((row) => row.needs_choice).length;
  return h('section', { class: 'upi-stack' },
    h('header', { class: 'card-head' }, h('h3', { class: 'card-title' }, `${card.rows.length} naye UPI payment`),
      card.total_paise ? h('strong', { class: 'num upi-total' }, `${rupees(card.total_paise)} abhi likhenge`) : null),
    waiting ? h('p', {}, `${waiting} payment ke khate chuniye. Tab tak ye payment nahi likhe jayenge.`) : null,
    skipped.length ? h('p', {}, skipped.join(' · ')) : null,
    h('ul', { class: 'upi-entries' }, card.rows.map((row) => h('li', {},
      h('span', {}, h('strong', {}, row.payer || row.vpa || 'Naam nahi mila'),
        h('small', {}, row.customer ? `${row.customer} ka khata`
          : row.needs_choice ? 'Khata chuniye' : 'Sirf UPI mein'),
        row.needs_choice ? h('span', { class: 'upi-actions' }, row.choices.map(({ id, label }) =>
          command(ctx, label, `UPI bulk choose ${card.batch_id} ${row.row_id} ${id}`,
            { aliases: `${label}|${id ? `Choose ${label.replace(/\?$/, '')}` : 'Record UPI only'}` }))) : null,
        row.reference ? h('small', {}, row.reference) : null),
      h('strong', { class: 'num' }, rupees(row.amount_paise)),
    ))),
  );
});

registerCard('upi.today', (card, ctx) => h('section', { class: 'upi-stack' },
  h('header', { class: 'card-head' }, h('h3', { class: 'card-title' }, 'Aaj UPI se aaye'),
    h('strong', { class: 'num upi-total' }, rupees(card.received_paise))),
  card.received_paise ? h('dl', { class: 'upi-entries' },
    h('dt', {}, 'Khate mein jama'), h('dd', { class: 'num' }, rupees(card.khata_paise)),
    h('dt', {}, 'Bina khata milaye'), h('dd', { class: 'num' }, rupees(card.unassigned_paise)),
  ) : h('div', { class: 'upi-actions' },
    h('p', {}, 'Aaj ke UPI payment likhne ke liye SMS inbox mein daliye.'),
    h('button', { type: 'button', class: 'action', 'data-say': 'UPI inbox kholein|Open UPI inbox',
      onclick: () => ctx.navigate('upi') }, 'UPI inbox kholein'),
  ),
));

function bulkUpload(ctx) {
  const message = h('textarea', { name: 'message', rows: 4, maxlength: 32000, required: true,
    'data-say': 'UPI SMS likhein|Enter UPI messages' });
  return h('form', { class: 'upi-stack', onsubmit: (event) => {
    event.preventDefault();
    const text = message.value.trim();
    if (text) ctx.reviewUpi(text);
  } },
  h('label', {}, 'UPI SMS ya app notifications', message),
  h('button', { type: 'submit', class: 'action action--primary', 'data-say': 'UPI messages dekhein|Review UPI messages' },
    'UPI messages dekhein'));
}

function statementUpload(ctx) {
  const file = h('input', { type: 'file', name: 'statement', accept: '.csv,text/csv', required: true,
    'data-say': 'UPI statement chuniye|Choose UPI statement' });
  const submit = h('button', { type: 'submit', class: 'action action--primary',
    'data-say': 'Statement milao|Reconcile statement' }, 'Statement milao');
  return h('form', { class: 'upi-stack', onsubmit: async (event) => {
    event.preventDefault();
    const statement = file.files[0];
    if (!statement) return;
    if (statement.size > 250_000) {
      ctx.toast('CSV 250 KB se chhoti honi chahiye.', 'warn');
      return;
    }
    submit.disabled = true;
    try {
      const csv = await statement.text();
      await ctx.api('/api/upi/statement', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ csv }),
      });
      await ctx.send('UPI milao', { source: 'button' });
    } catch (error) {
      ctx.toast(error.message, 'error');
    } finally {
      submit.disabled = false;
    }
  } },
  h('label', {}, 'UPI statement CSV', file),
  h('div', { class: 'upi-actions' }, submit, command(ctx, 'Pichhla statement', 'UPI milao',
    { aliases: 'Pichhla statement|Previous statement' })));
}

function receiptSplit(entry, ctx) {
  const input = h('input', { type: 'text', inputmode: 'decimal', required: true, name: 'old-udhaar',
    'data-say': `Purana udhaar rakam ${entry.id}|Old credit amount ${entry.id}`,
    value: entry.old_udhaar_paise && entry.sale_paise ? String(entry.old_udhaar_paise / 100) : undefined });
  const form = h('form', { class: 'upi-stack', hidden: true, onsubmit: (event) => {
      event.preventDefault();
      const parts = /^(\d+)(?:\.(\d{1,2}))?$/.exec(input.value.trim());
      const old = parts ? Number(parts[1]) * 100 + Number((parts[2] || '').padEnd(2, '0')) : NaN;
      if (!Number.isSafeInteger(old) || old <= 0 || old >= entry.amount_paise) {
        ctx.toast(`Purana udhaar ${rupees(entry.amount_paise)} se kam aur zero se zyada rakhiye.`, 'warn');
        return;
      }
      ctx.send(`UPI classify ${entry.id} split ${entry.amount_paise - old} ${old}`, { source: 'button' });
    } },
    h('label', {}, 'Purana udhaar (₹)', input),
    h('button', { class: 'action', type: 'submit', 'data-say': `Rakam dekhein ${entry.id}|Review split ${entry.id}` }, 'Rakam dekhein'));
  const toggle = h('button', { type: 'button', class: 'action upi-classify-btn', 'data-choice': 'split',
    'data-say': `Rakam baantein ${entry.id}|Split receipt ${entry.id}`, 'aria-expanded': 'false',
    onclick: () => {
      form.hidden = !form.hidden;
      toggle.setAttribute('aria-expanded', String(!form.hidden));
      if (!form.hidden) input.focus();
    },
  }, 'Rakam baantein');
  return h('div', { class: 'upi-stack' }, toggle, form);
}

export function renderCloseUpi(entries, ctx) {
  const rows = (entries || []).filter((entry) => entry.source === 'upi_inbox' && entry.matched === 'unassigned');
  const unresolved = rows.reduce((total, row) => total + (row.unclassified_paise || 0), 0);
  return h('section', { class: 'card upi-stack close-classify', 'aria-label': 'UPI ka hisaab' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'UPI ka hisaab'),
      unresolved ? h('strong', { class: 'num upi-total' }, `${rupees(unresolved)} ka hisaab baaki`) : null),
    h('details', { class: 'upi-group' }, h('summary', { 'data-say': 'UPI messages dalein|Import UPI messages' }, 'UPI SMS ya statement daliye'),
      bulkUpload(ctx), statementUpload(ctx)),
    rows.length ? h('ul', { class: 'upi-entries' }, rows.map((row) => h('li', {
      class: 'upi-classify-row', 'data-receipt-id': row.receipt_id,
    },
      h('span', {}, h('strong', {}, row.reference || `UPI #${row.id}`), h('small', {}, `UPI #${row.id}`),
        row.classification_id ? h('small', {}, `${rupees(row.sale_paise)} bikri · ${rupees(row.old_udhaar_paise)} purana udhaar`) : null),
      h('strong', { class: 'num' }, rupees(row.amount_paise)),
      h('div', { class: 'upi-actions' },
        command(ctx, 'Bikri', `UPI classify ${row.id} sale`, { choice: 'sale', aliases: `Bikri UPI ${row.id}|Sale receipt ${row.id}` }),
        command(ctx, 'Purana udhaar', `UPI classify ${row.id} old_udhaar`,
          { choice: 'old_udhaar', aliases: `Purana udhaar UPI ${row.id}|Old credit receipt ${row.id}` }),
        receiptSplit(row, ctx)),
    ))) : h('p', { class: 'empty' }, 'Naye UPI payment ko yahan bikri ya purane udhaar mein rakhein.'),
  );
}

registerCard('upi.classification', (card) => h('dl', { class: 'upi-entries' },
  h('dt', {}, 'Bikri'), h('dd', { class: 'num' }, rupees(card.sale_paise)),
  h('dt', {}, 'Purana udhaar'), h('dd', { class: 'num' }, rupees(card.old_udhaar_paise)),
));

function inboxView(state, ctx) {
  const upi = state.features?.upi;
  const vpa = h('input', { type: 'text', spellcheck: 'false', autocapitalize: 'none', maxlength: 192, required: true,
    'data-say': 'UPI ID likhein|Enter UPI ID' });
  const settings = h('details', { class: 'upi-group' },
    h('summary', { 'data-say': upi?.configured ? 'UPI ID badlein|Change UPI ID' : 'UPI ID rakhein|Set UPI ID' },
      upi?.configured ? 'UPI ID badlein' : 'UPI ID rakhein'),
    h('form', { class: 'upi-stack', onsubmit: (event) => {
      event.preventDefault();
      const value = vpa.value.trim();
      if (value) ctx.send(`Mera UPI ID ${value} hai`, { source: 'text' });
    } },
    h('label', {}, 'UPI ID', vpa),
    h('button', { type: 'submit', class: 'action', 'data-say': 'UPI ID dekhein|Review UPI ID' }, 'UPI ID dekhein')),
  );

  const inbox = upi?.inbox ?? [];
  const rows = inbox.map((entry) => h('li', {},
    h('span', {}, h('strong', { class: 'num' }, rupees(entry.amount_paise)),
      h('span', {}, entry.payer || entry.vpa || 'Naam nahi hai'),
      entry.reference ? h('small', {}, entry.reference) : null),
    entry.matched ? h('span', { class: 'pill' }, 'Jama') : command(ctx, 'Milao', `UPI inbox ${entry.id}`,
      { aliases: `UPI ${entry.id} milao|Match receipt ${entry.id}` }),
  ));

  return h('section', { class: 'card upi-stack' },
    h('header', { class: 'card-head' }, h('h1', { class: 'card-title' }, 'UPI inbox'),
      h('small', {}, upi?.upi_id || 'UPI ID abhi set nahi hai')),
    upi?.today ? h('div', { class: 'upi-actions' }, h('strong', { class: 'num upi-total' }, rupees(upi.today.received_paise)),
      command(ctx, 'Aaj ka UPI hisaab', 'aaj UPI se kitna aaya', { aliases: 'Aaj ka UPI hisaab|Today’s UPI total' })) : null,
    settings, bulkUpload(ctx), statementUpload(ctx),
    rows.length ? h('ul', { class: 'upi-entries' }, rows)
      : h('p', { class: 'empty' }, 'Payment ka SMS yahan paste ya share karein. Bill banana zaroori nahi.'),
  );
}

registerView({
  id: 'upi', label: 'UPI', labelHi: 'यूपीआई', icon: 'wave', order: 55,
  render: inboxView, badge: (state) => state.features?.upi?.inbox.filter((entry) => !entry.matched).length || null,
});

registerPanel({
  id: 'bill-upi', slot: 'counter', order: 60,
  render: (state, ctx) => h('div', { class: 'upi-actions', hidden: !state.bill?.total_paise },
    command(ctx, 'UPI QR dikhao', 'QR dikhao', { aliases: 'UPI QR dikhao|Show UPI QR' }),
  ),
});
