import { registerCard, registerPanel, registerView } from '../registry.js';
import { formatMoney, h, spokenAliases } from '../ui.js';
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
    qr, status, link ? h('a', { class: 'action', href: link,
      'data-say': 'यूपीआई ऐप खोलें|UPI app kholein|open UPI app' }, 'UPI app kholein') : null,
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
    h('button', { type: 'button', class: 'action', 'data-say': 'यूपीआई इनबॉक्स खोलें|UPI inbox kholein|open UPI inbox',
      onclick: () => ctx.navigate('upi') }, 'UPI inbox kholein'),
  );
});

function reconcileGroup(title, entries, english, ctx) {
  return h('details', { class: 'upi-group', open: entries.length > 0 },
    h('summary', { 'data-say': spokenAliases(title, english) }, `${title} (${entries.length})`),
    h('ul', {}, entries.map((entry) => h('li', { class: entry.classifiable ? 'upi-classify-row' : undefined,
      'data-receipt-id': entry.receipt_id },
      h('span', {}, entry.reference || new Date(entry.timestamp).toLocaleString('en-IN', {
        dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kolkata',
      })),
      h('strong', { class: 'num' }, rupees(entry.amount_paise)),
      entry.classifiable && ctx ? receiptActions({ ...entry, id: entry.receipt_id }, ctx) : null,
    ))),
  );
}

registerCard('upi.reconciliation', (card, ctx) => h('div', { class: 'upi-stack' },
  reconcileGroup('Mile hue payment', card.matched.map(({ statement }) => statement), 'Matched payments'),
  reconcileGroup('Sirf statement mein', card.statement_only, 'Statement only', ctx),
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
            { aliases: id
              ? spokenAliases(label, `${label} चुनें`, `choose ${label.replace(/\?$/, '')}`)
              : spokenAliases(label, 'सिर्फ़ यूपीआई लिखें', 'sirf UPI likhein', 'record UPI only') }))) : null,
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
    h('button', { type: 'button', class: 'action', 'data-say': 'यूपीआई इनबॉक्स खोलें|UPI inbox kholein|open UPI inbox',
      onclick: () => ctx.navigate('upi') }, 'UPI inbox kholein'),
  ),
));

function bulkUpload(ctx) {
  const message = h('textarea', { name: 'message', rows: 4, maxlength: 32000, required: true,
    'data-say': 'यूपीआई मैसेज लिखें|UPI SMS likhein|enter UPI messages' });
  return h('form', { class: 'upi-stack', onsubmit: (event) => {
    event.preventDefault();
    const text = message.value.trim();
    if (text) ctx.reviewUpi(text);
  } },
  h('label', {}, 'UPI SMS ya app notifications', message),
  h('button', { type: 'submit', class: 'action action--primary',
    'data-say': 'यूपीआई मैसेज देखें|UPI messages dekhein|review UPI messages' },
    'UPI messages dekhein'));
}

export function statementUpload(ctx, { csv: sharedCsv = '', onAccepted } = {}) {
  const file = h('input', { type: 'file', name: 'statement', accept: '.csv,text/csv',
    'data-say': 'स्टेटमेंट फ़ाइल चुनें|UPI statement chuniye|choose statement file|choose UPI statement' });
  const paste = h('textarea', { name: 'statement-text', rows: 3, maxlength: 250000,
    'data-say': 'स्टेटमेंट पेस्ट करें|statement paste karein|paste statement' }, sharedCsv);
  const submit = h('button', { type: 'submit', class: 'action action--primary',
    'data-say': 'स्टेटमेंट मिलाएँ|statement milao|reconcile statement' }, 'Statement milao');
  return h('form', { class: 'upi-stack', onsubmit: async (event) => {
    event.preventDefault();
    const statement = file.files[0];
    if (!statement && !paste.value.trim()) {
      ctx.toast('CSV file chuniye ya statement paste karein.', 'warn');
      return;
    }
    if (statement?.size > 250_000) {
      ctx.toast('CSV 250 KB se chhoti honi chahiye.', 'warn');
      return;
    }
    submit.disabled = true;
    try {
      const csv = statement ? await statement.text() : paste.value;
      await ctx.api('/api/upi/statement', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ csv }),
      });
      paste.value = '';
      file.value = '';
      await ctx.send('UPI milao', { source: 'button' });
      onAccepted?.();
    } catch (error) {
      ctx.toast(error.message, 'error');
    } finally {
      submit.disabled = false;
    }
  } },
  h('label', {}, 'UPI statement CSV', file),
  h('label', {}, 'Ya CSV paste karein', paste),
  h('div', { class: 'upi-actions' }, submit, command(ctx, 'Sabhi statement dekhein', 'UPI milao',
    { aliases: 'सभी स्टेटमेंट देखें|sabhi statement dekhein|review all statements' })));
}

function statementPicker(ctx) {
  return h('details', { class: 'upi-group' },
    h('summary', { 'data-say': 'स्टेटमेंट डालिए|Statement daaliye|Import statement' }, 'Statement daaliye'), statementUpload(ctx));
}

function receiptStatus(entry) {
  const labels = [];
  if (entry.statement_match) labels.push('Statement se mila');
  if (entry.classification_id) labels.push('Aapne chuna');
  if (entry.unclassified_paise > 0 || (entry.unclassified_paise == null && !entry.matched && !entry.classification_id)) {
    labels.push('Faisla baaki');
  }
  if (!labels.length) labels.push('Jama');
  return h('span', { class: 'upi-actions' }, labels.map((label) => h('small', { class: 'pill' }, label)));
}

function receiptLabel(entry) {
  if (entry.source === 'bill_payment') return `Bill ${entry.bill_id}`;
  if (entry.source === 'ledger') return `Khata jama ${entry.ledger_id}`;
  return typeof entry.id === 'string' ? `Statement ${entry.id.split(':').slice(1).join(' ')}` : `UPI ${entry.id}`;
}

function receiptSplit(entry, ctx) {
  const label = receiptLabel(entry);
  const input = h('input', { type: 'text', inputmode: 'decimal', required: true, name: 'old-udhaar',
    'data-say': `पुराना उधार रकम ${label}|purana udhaar rakam ${label}|old credit amount ${label}`,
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
    h('button', { class: 'action', type: 'submit',
      'data-say': `रकम देखें ${label}|rakam dekhein ${label}|review split ${label}|rakam dekhein` }, 'Rakam dekhein'));
  const toggle = h('button', { type: 'button', class: 'action upi-classify-btn', 'data-choice': 'split',
    'data-say': `रकम बाँटें ${label}|rakam baantein ${label}|split ${label}|rakam baantein`, 'aria-expanded': 'false',
    onclick: () => {
      form.hidden = !form.hidden;
      toggle.setAttribute('aria-expanded', String(!form.hidden));
      if (!form.hidden) input.focus();
    },
  }, 'Rakam baantein');
  return h('div', { class: 'upi-stack' }, toggle, form);
}

function receiptActions(row, ctx) {
  const label = receiptLabel(row);
  return h('div', { class: 'upi-actions' },
    command(ctx, 'Bikri', `UPI classify ${row.id} sale`, {
      choice: 'sale', aliases: `बिक्री ${label}|bikri ${label}|sale ${label}|bikri`,
    }),
    command(ctx, 'Purana udhaar', `UPI classify ${row.id} old_udhaar`, {
      choice: 'old_udhaar', aliases: `पुराना उधार ${label}|purana udhaar ${label}|old credit ${label}|purana udhaar`,
    }),
    command(ctx, 'Apna paisa / bikri nahi', `UPI classify ${row.id} owner`, {
      choice: 'owner', aliases: `अपना पैसा ${label}|apna paisa ${label}|owner transfer ${label}|apna paisa`,
    }),
    receiptSplit(row, ctx));
}

export function renderCloseUpi(entries, ctx, { includeImports = true } = {}) {
  const receipts = entries ?? [];
  const received = receipts.reduce((total, row) => total + row.amount_paise, 0);
  const unresolved = receipts.reduce((total, row) => total + (row.unclassified_paise || 0), 0);
  return h('section', { class: 'card upi-stack close-classify', 'aria-label': 'UPI ka hisaab' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'UPI ka hisaab'),
      entries ? h('span', { class: 'upi-actions' }, 'UPI se aaye', h('strong', { class: 'num upi-total' }, rupees(received))) : null),
    unresolved ? h('p', {}, `${rupees(unresolved)} ka hisaab baaki`) : null,
    includeImports ? statementPicker(ctx) : null,
    includeImports ? h('details', { class: 'upi-group' },
      h('summary', { 'data-say': 'यूपीआई मैसेज डालें|UPI messages dalein|import UPI messages' }, 'UPI SMS daaliye'), bulkUpload(ctx)) : null,
    receipts.length ? h('ul', { class: 'upi-entries' }, receipts.map((row) => {
      const editable = ['upi_inbox', 'upi_statement'].includes(row.source) && (row.matched === 'unassigned' || row.classification_id);
      return h('li', { class: 'upi-classify-row', 'data-receipt-id': row.receipt_id },
        h('span', {}, h('strong', {}, row.reference || receiptLabel(row)),
          row.reference ? h('small', {}, receiptLabel(row)) : null,
          receiptStatus(row),
          row.classification_id ? h('small', {}, (row.owner_paise ?? row.amount_paise - row.sale_paise - row.old_udhaar_paise) ? 'Apna paisa · bikri nahi'
            : `${rupees(row.sale_paise)} bikri · ${rupees(row.old_udhaar_paise)} purana udhaar`) : null),
        h('strong', { class: 'num' }, rupees(row.amount_paise)),
        editable ? receiptActions(row, ctx) : null);
    })) : h('p', { class: 'empty' }, 'Naye UPI payment ko yahan bikri ya purane udhaar mein rakhein.'),
  );
}

registerCard('upi.classification', (card) => h('dl', { class: 'upi-entries' },
  card.sale_paise ? [h('dt', {}, 'Bikri'), h('dd', { class: 'num' }, rupees(card.sale_paise))] : null,
  card.old_udhaar_paise ? [h('dt', {}, card.customer_name ? `${card.customer_name} ka purana udhaar` : 'Purana udhaar'),
    h('dd', { class: 'num' }, rupees(card.old_udhaar_paise))] : null,
  card.owner_paise ? [h('dt', {}, 'Apna paisa / bikri nahi'), h('dd', { class: 'num' }, rupees(card.owner_paise))] : null,
));

function inboxView(state, ctx) {
  const upi = state.features?.upi;
  const vpa = h('input', { type: 'text', spellcheck: 'false', autocapitalize: 'none', maxlength: 192, required: true,
    'data-say': 'यूपीआई आईडी लिखें|UPI ID likhein|enter UPI ID' });
  const settings = h('details', { class: 'upi-group' },
    h('summary', { 'data-say': upi?.configured ? 'यूपीआई आईडी बदलें|UPI ID badlein|change UPI ID'
      : 'यूपीआई आईडी रखें|UPI ID rakhein|set UPI ID' },
      upi?.configured ? 'UPI ID badlein' : 'UPI ID rakhein'),
    h('form', { class: 'upi-stack', onsubmit: (event) => {
      event.preventDefault();
      const value = vpa.value.trim();
      if (value) ctx.send(`Mera UPI ID ${value} hai`, { source: 'text' });
    } },
    h('label', {}, 'UPI ID', vpa),
    h('button', { type: 'submit', class: 'action', 'data-say': 'यूपीआई आईडी जाँचें|UPI ID dekhein|review UPI ID' }, 'UPI ID dekhein')),
  );

  const inbox = upi?.inbox ?? [];
  const rows = inbox.map((entry) => h('li', {},
    h('span', {}, h('strong', { class: 'num' }, rupees(entry.amount_paise)),
      h('span', {}, entry.payer || entry.vpa || 'Naam nahi hai'),
      entry.reference ? h('small', {}, entry.reference) : null, receiptStatus(entry)),
    entry.matched || entry.classification_id ? null : command(ctx, 'Milao', `UPI inbox ${entry.id}`,
      { aliases: `यूपीआई ${entry.id} मिलाएँ|UPI ${entry.id} milao|match receipt ${entry.id}|milao` }),
  ));

  return h('section', { class: 'card upi-stack' },
    h('header', { class: 'card-head' }, h('h1', { class: 'card-title' }, 'UPI inbox'),
      h('small', {}, upi?.upi_id || 'UPI ID abhi set nahi hai')),
    upi?.today ? h('div', { class: 'upi-actions' }, h('strong', { class: 'num upi-total' }, rupees(upi.today.received_paise)),
      command(ctx, 'Aaj ka UPI hisaab', 'aaj UPI se kitna aaya',
        { aliases: 'आज का यूपीआई हिसाब|aaj ka UPI hisaab|today’s UPI total' })) : null,
    statementPicker(ctx), settings, bulkUpload(ctx),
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
    command(ctx, 'UPI QR dikhao', 'QR dikhao', { aliases: 'यूपीआई क्यूआर दिखाएँ|UPI QR dikhao|show UPI QR' }),
  ),
});
