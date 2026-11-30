import { registerCard } from '../registry.js';
import { formatMoney, h, spokenAliases } from '../ui.js';
import { renderCloseUpi } from './upi.js';

const clock = new Intl.DateTimeFormat('en-IN', {
  hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});

export const moneyPaise = (paise) => formatMoney(paise / 100);
export const timeOf = (iso) => clock.format(new Date(iso));

export function dataTable(label, headers, rows) {
  return h('div', { class: 'galla-table-wrap' },
    h('table', { class: 'table galla-table', 'aria-label': label },
      h('thead', {}, h('tr', {}, headers.map((header) => h('th', { scope: 'col' }, header)))),
      h('tbody', {}, rows.map((row) => h('tr', {}, row.map((cell) => h('td', {}, cell))))),
    ),
  );
}

export function commandButton(label, command, ctx, aliases = label) {
  return h('button', { class: 'btn', type: 'button', 'data-say': aliases,
    onclick: () => ctx.send(command, { source: 'button' }) }, label);
}

const DRAWER_LINES = {
  opening: 'Shuru ki rakam',
  cash_sales: 'Nakad bikri',
  cash_repayments: 'Nakad jama',
  payouts: 'Galle se diye',
  owner_cash: 'Maalik ne nakad rakhe',
  supplier_refund: 'Supplier se nakad wapas',
};

const LINE_EN = {
  counted: 'counted cash',
  opening: 'opening cash',
  cash_sales: 'cash sales',
  cash_repayments: 'cash repayments',
  payouts: 'cash paid out',
  owner_cash: 'owner cash',
  supplier_refund: 'supplier cash refund',
  upi_received: 'UPI received',
  upi_repayments: 'UPI khata payments',
  upi_sales: 'UPI sales',
};

function entryLabel(key, entry, ctx) {
  if (key === 'cash_sales' && entry.bill_id == null && entry.return_id != null) return `Cash wapsi #${entry.return_id}`;
  if (key === 'cash_sales') return commandButton(`Bill ${entry.bill_id}`, `bill number ${entry.bill_id} dikhao`, ctx,
    `बिल ${entry.bill_id} दिखाएँ|bill number ${entry.bill_id} dikhao|show bill ${entry.bill_id}`);
  if (key === 'cash_repayments') return `${entry.note || 'Khata jama'} · #${entry.id}`;
  if (key === 'payouts' && entry.source === 'expense') return `Kharcha ${entry.category.replace('_', ' ')} · #${entry.id}`;
  if (key === 'opening') return `Shuruat · #${entry.id}`;
  return `${entry.note || 'Galle se diye'} · #${entry.id}`;
}

export function drawerLines(lines, ctx) {
  return Object.entries(DRAWER_LINES).filter(([key]) => key in lines).map(([key, label]) => {
    const line = lines[key];
    const total = moneyPaise(key === 'payouts' ? -line.amount_paise : line.amount_paise);
    return h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': spokenAliases(label, LINE_EN[key]) }, h('span', {}, label), h('span', { class: 'num' }, total)),
      line.entries.length ? dataTable(label, ['Entry', 'Samay', 'Rakam'], line.entries.map((entry) => [
        entryLabel(key, entry, ctx), timeOf(entry.created_at), moneyPaise(entry.amount_paise),
      ])) : h('p', { class: 'empty' }, 'Koi entry nahi.'),
    );
  });
}

const ESTIMATE_LINES = [
  ['counted', 'Gine hue nakad', 1],
  ['opening', 'Shuru ki rakam', -1],
  ['payouts', 'Galle se diye', 1],
  ['cash_repayments', 'Nakad khata jama', -1],
  ['owner_cash', 'Maalik ne nakad rakhe', -1],
  ['supplier_refund', 'Supplier se nakad wapas', -1],
  ['upi_received', 'UPI se aaye', 1],
  ['upi_repayments', 'UPI khata jama', -1],
  ['upi_sales', 'UPI bikri', 1],
];

function estimateEntry(key, entry, ctx) {
  if (key === 'counted') return entry.id ? `Ginti #${entry.id}` : 'Abhi ki ginti';
  if (entry.source === 'upi_inbox') {
    return commandButton(entry.reference || `UPI receipt #${entry.id}`, `UPI inbox ${entry.id}`, ctx,
      `यूपीआई रसीद ${entry.id} देखें|UPI receipt ${entry.id} dekhein|show UPI receipt ${entry.id}`);
  }
  if (entry.source === 'bill_payment') return entryLabel('cash_sales', entry, ctx);
  if (key === 'upi_repayments' || entry.source === 'ledger') return `Khata jama · #${entry.id}`;
  return entryLabel(key, entry, ctx);
}

export function estimateCard(estimate, ctx) {
  if (!estimate) return null;
  const { lines, total_paise: total, cash_paise: cash, upi_paise: upi, unclassified_upi_paise: pendingUpi } = estimate;
  const missing = lines.opening.entries.length ? 'Galla giniye.' : 'Galle ki shuru ki rakam boliye.';
  const trace = ESTIMATE_LINES.filter(([key]) =>
    key in lines && !(lines.upi_sales && ['upi_received', 'upi_repayments'].includes(key)));
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, 'Andaazi bikri'),
      total == null ? null : h('strong', { class: 'num galla-estimate-total' }, moneyPaise(total))),
    total == null ? h('p', { class: 'empty' }, missing) : null,
    h('p', {}, `Nakad ${cash == null ? '—' : moneyPaise(cash)} · UPI ${moneyPaise(upi)}`),
    pendingUpi ? h('p', {}, `${moneyPaise(pendingUpi)} UPI ka hisaab baaki`) : null,
    trace.map(([key, label, sign]) => {
      const { entries, amount_paise: amount } = lines[key];
      const change = amount == null || (key === 'opening' && !entries.length)
        ? '—' : `${amount ? (sign < 0 ? '−' : '+') : ''}${moneyPaise(amount)}`;
      return h('details', { class: 'galla-detail' },
        h('summary', { 'data-say': spokenAliases(label, LINE_EN[key]) }, h('span', {}, label), h('span', { class: 'num' }, change)),
        entries.length ? dataTable(label, ['Entry', 'Samay', 'Rakam'], entries.map((entry) => [
          estimateEntry(key, entry, ctx), timeOf(entry.created_at), moneyPaise(entry.amount_paise),
        ])) : h('p', { class: 'empty' }, 'Koi entry nahi.'),
      );
    }),
  );
}

function countLabel(difference) {
  if (difference === 0) return 'Galla mil gaya';
  return `${moneyPaise(Math.abs(difference))} ${difference < 0 ? 'kam' : 'zyada'}`;
}

export function drawerCard(drawer, ctx) {
  if (drawer.show_estimate) return estimateCard(drawer.sales_estimate, ctx);
  const counting = drawer.counted_paise != null;
  const last = drawer.latest_count;
  return h('section', { class: 'card galla-card' },
    h('header', { class: 'card-head' }, h('h2', { class: 'card-title' }, counting ? 'Galle ka milaan' : 'Galla')),
    h('p', {}, 'Galle mein hona chahiye ', h('strong', { class: 'num' }, moneyPaise(drawer.expected_paise))),
    counting ? h('p', {}, `Gine ${moneyPaise(drawer.counted_paise)} · ${countLabel(drawer.difference_paise)}`) : null,
    drawerLines(drawer.lines, ctx),
    !counting && last ? h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': 'आख़िरी गिनती|aakhiri ginti|last cash count' },
        h('span', {}, `Aakhiri ginti · ${timeOf(last.created_at)}`), countLabel(last.difference_paise)),
      h('p', {}, `Gine ${moneyPaise(last.amount_paise)} · Hisaab ${moneyPaise(last.expected_paise)}`),
      drawerLines(last.lines, ctx),
    ) : null,
    !counting && !last ? h('p', { class: 'empty' }, 'Aaj ki ginti baaki hai.') : null,
  );
}

registerCard('galla.drawer', drawerCard);
registerCard('galla.count', (card, ctx) => card.close_today ? closeRecord(card.close_today, ctx) : drawerCard(card, ctx));

const CLOSE_LINES = [
  ['counted', 'Gine hue nakad', '+'],
  ['opening', 'Shuru ki rakam', '−'],
  ['payouts', 'Galle se diye', '+'],
  ['cash_repayments', 'Purana udhaar nakad jama', '−'],
  ['owner_cash', 'Maalik ne nakad rakhe', '−'],
  ['supplier_refund', 'Supplier se nakad wapas', '−'],
  ['cash_shortfall', 'Kam nakad ka kaaran', '+'],
];

function closeTotals(value) {
  const paid = value.estimated_paid_sales_paise;
  return h('div', { class: 'close-today' },
    h('div', { class: 'close-estimate' }, h('span', { class: 'close-estimate-label' }, 'Estimated paid sales'),
      h('strong', { class: 'close-estimate-amount num' }, paid == null ? '—' : moneyPaise(paid))),
    h('div', { class: 'close-unclassified', hidden: !value.unclassified_paise }, 'UPI still to classify',
      h('strong', { class: 'close-unclassified-amount num' }, moneyPaise(value.unclassified_paise))),
    h('div', { class: 'close-row' }, 'Naya udhaar',
      h('strong', { class: 'close-row-amount num' }, moneyPaise(value.udhaar_given_paise))),
  );
}

export function closePreview(value, ctx, editable = true, upiEntries = value.receipts) {
  return h('section', { class: 'close-today', 'aria-label': 'Day close' },
    closeTotals(value),
    value.shortfall_paise && value.cash_paise == null
      ? h('p', { class: 'close-missing' }, `${moneyPaise(value.shortfall_paise)} kam hai. Kam nakad ka kaaran batayein.`) : null,
    value.questions.length ? h('ul', { class: 'close-missing' }, value.questions.map((question) => h('li', {}, question))) : null,
    ...CLOSE_LINES.filter(([key]) => editable && ['owner_cash', 'supplier_refund'].includes(key)
      && !value.cash_checked.includes(key) && !value.cash_lines[key].entries.length)
      .map(([key, label]) => {
        const english = key === 'owner_cash' ? 'Owner cash' : 'Supplier cash refund';
        const amount = h('input', { class: 'close-row-amount num', type: 'number', min: '0.01', step: '0.01', required: true,
          inputmode: 'decimal', 'aria-label': label, 'data-say': `${label}|${english} amount` });
        return h('form', { class: 'close-row', 'data-kind': key, onsubmit: (event) => {
          event.preventDefault();
          if (amount.reportValidity()) ctx.send(`${label} ${amount.value}`, { source: 'button' });
        } },
        h('span', { class: 'close-row-label' }, label),
        h('div', { class: 'galla-close-controls' }, amount,
          h('button', { type: 'submit', class: 'btn', 'data-say': `${label} likhein|Record ${english}` }, 'Rakam rakhein'),
          commandButton(`${label} nahi`, `${label} nahi`, ctx, `${label} nahi|No ${english}`)),
        h('small', { class: 'close-row-note' }, 'Is rakam ko bikri se ghataayenge.'));
      }),
    editable ? renderCloseUpi(upiEntries, ctx) : null,
  );
}

function editBatchRow(row, meta, ctx, pendingId, asksPriorBalance) {
  const label = meta.label;
  const amount = h('input', { class: 'close-row-amount num', type: 'number',
    value: row.amount_paise == null ? '' : row.amount_paise / 100,
    step: '0.01', min: ['opening', 'count'].includes(row.kind) ? 0 : '0.01', required: true,
    inputmode: 'decimal', 'aria-label': label,
    'data-say': `एंट्री ${row.id} की रकम|entry ${row.id} ki rakam|row ${row.id} amount` });
  const send = (command) => ctx.send(command, { source: 'button', pendingId });
  const priorBalance = asksPriorBalance ? h('input', {
    class: 'close-row-amount num', type: 'number', step: '0.01', min: 0, required: true,
    inputmode: 'decimal', 'aria-label': 'Pehle ka baaki', 'data-say': 'पहले का बाकी|prior balance',
  }) : null;
  return h('li', {},
    h('form', { class: 'close-row', 'data-kind': row.kind,
      'data-corrected': meta.corrected || meta.status === 'correction' ? 'true' : null, onsubmit: (event) => {
      event.preventDefault();
      if (amount.reportValidity()) send(`entry ${row.id} rakam ${amount.value}`);
    } }, h('span', { class: 'close-row-label' }, label),
    h('div', { class: 'galla-close-controls' }, amount,
      h('button', { type: 'submit', class: 'btn',
        'data-say': `एंट्री ${row.id} बदलें|entry ${row.id} badlein|edit row ${row.id}` }, 'Badlein')),
    h('div', { class: 'close-row-note' },
      row.note ? h('small', {}, row.note) : null,
      ['cash_repayment', 'upi_repayment'].includes(row.kind) ? h('div', {},
        h('p', {}, row.customer_name),
        meta.customers?.map((name) => h('button', { class: 'btn', type: 'button',
          'data-say': spokenAliases(name, `एंट्री ${row.id} में ${name} चुनें`, `select ${name} for row ${row.id}`),
          onclick: () => send(`entry ${row.id} khata ${name}`) }, name))) : null)),
    priorBalance ? h('form', { class: 'close-row', onsubmit: (event) => {
      event.preventDefault();
      if (priorBalance.reportValidity()) send(`${priorBalance.value} baaki tha`);
    } }, h('span', { class: 'close-row-label' }, 'Pehle ka baaki'),
    h('div', { class: 'galla-close-controls' }, priorBalance,
      h('button', { type: 'submit', class: 'btn', 'data-say': 'पहले का बाकी दर्ज करें|record prior balance' }, 'Darj karein'))) : null,
  );
}

registerCard('galla.close_review', (card, ctx) => {
  return h('section', { class: 'close-review' },
    h('h2', { class: 'card-title' }, card.estimate ? 'Close today' : 'Entries dekhiye'),
    h('ol', { class: 'galla-close-rows' }, card.rows.map((row) => editBatchRow(
      row, card.row_meta[row.id], ctx, card.pending_id, card.prior_balance_row_id === row.id))),
    card.problems.length ? h('ul', { class: 'close-missing' }, card.problems.map((problem) => h('li', {}, problem))) : null,
    card.estimate ? closePreview(card.estimate, ctx, true, card.estimate.lines.upi_received.entries) : null,
  );
});

function cashBreakdown(value) {
  return CLOSE_LINES.filter(([key]) => key in value.cash_lines).map(([key, label, sign]) => {
    const { entries, amount_paise } = value.cash_lines[key];
    return h('details', { class: 'galla-detail' },
      h('summary', { 'data-say': spokenAliases(`${label} dekhein`, `show ${LINE_EN[key]}`) },
        label, h('span', { class: 'num' }, `${amount_paise ? sign : ''}${moneyPaise(amount_paise)}`)),
      entries.length ? dataTable(label, ['Entry', 'Samay', 'Rakam'], entries.map((entry) => [
        [entry.id ? `#${entry.id}` : '', entry.note].filter(Boolean).join(' · '),
        entry.created_at ? timeOf(entry.created_at) : '—', moneyPaise(entry.amount_paise),
      ])) : h('p', { class: 'empty' }, 'Koi entry nahi.'));
  });
}

function shareClose(record) {
  const value = record.evidence;
  return [
    `BolDukaan · ${record.business_date} · Close #${record.id}`,
    `Estimated paid sales ${moneyPaise(value.estimated_paid_sales_paise)}`,
    ...CLOSE_LINES.filter(([key]) => key in value.cash_lines).map(([key, label, sign]) => {
      const { amount_paise: amount, entries } = value.cash_lines[key];
      return `${label} ${amount ? sign : ''}${moneyPaise(amount)}${key === 'cash_shortfall' ? ` · ${entries[0].note}` : ''}`;
    }),
    `UPI ki bikri +${moneyPaise(value.sale_paise)}`,
    `Naya udhaar ${moneyPaise(value.udhaar_given_paise)}`,
    `UPI still to classify ${moneyPaise(value.unclassified_paise)}`,
    ...value.receipts.map((row) => [
      row.reference || row.receipt_id, moneyPaise(row.amount_paise), `sale ${moneyPaise(row.sale_paise)}`,
      `purana udhaar ${moneyPaise(row.old_udhaar_paise)}`, row.statement_match ? 'statement mila' : '',
    ].filter(Boolean).join(' · ')),
    ...value.questions,
    record.original ? `Pehla close #${record.original.id} · ${moneyPaise(record.original.evidence.estimated_paid_sales_paise)}` : '',
  ].filter(Boolean).join('\n');
}

function printClose(record, status) {
  const page = window.open('', '_blank', 'popup');
  if (!page) {
    status.textContent = 'Print kholne ke liye pop-up ki permission dijiye.';
    return;
  }
  page.opener = null;
  const { document: doc } = page;
  const title = `BolDukaan · Close · ${record.business_date}`;
  const value = record.evidence;
  doc.title = title;
  doc.documentElement.lang = 'en-IN';
  const report = h('main', {}, h('h1', {}, title), h('p', {}, `Saved close #${record.id}`),
    closeTotals(value), cashBreakdown(value), receiptEvidence(value),
    value.questions.length ? h('ul', {}, value.questions.map((question) => h('li', {}, question))) : null);
  for (const detail of report.querySelectorAll('details')) detail.open = true;
  doc.body.replaceChildren(report);
  const print = () => { page.focus(); page.print(); };
  doc.head.append(h('link', { rel: 'stylesheet', href: new URL('../../css/close-print.css', import.meta.url).href,
    onload: print, onerror: print }));
}

export function closeRecord(record, ctx, upiEntries = record.estimate?.lines.upi_received.entries) {
  const { evidence: value, original, update } = record;
  const live = update?.evidence;
  const signed = (paise) => `${paise > 0 ? '+' : ''}${moneyPaise(paise)}`;
  const status = h('span', { role: 'status' });
  return h('section', { class: 'close-record', 'aria-label': 'Saved day close' },
    h('header', { class: 'card-head close-record-date' }, h('h2', { class: 'card-title' }, `Close · ${record.business_date}`),
      h('span', { class: 'pill' }, record.preview ? 'Review' : record.kind === 'correction' ? 'Sudhaar' : 'Saved')),
    closeTotals(live || value),
    live ? h('div', { class: 'close-record-correction' },
      h('p', {}, `Saved ${moneyPaise(value.estimated_paid_sales_paise)} · Badlav ${signed(update.sales_delta_paise)}`),
      update.unclassified_delta_paise ? h('p', {}, `UPI baaki ka badlav ${signed(update.unclassified_delta_paise)}`) : null,
      ctx ? commandButton('Close update karein', `${record.business_date === ctx.state()?.features?.galla?.close_today?.day ? 'aaj' : 'kal'} ka close update karo`,
        ctx, 'Close update karo|Update close') : null) : null,
    original ? h('details', { class: 'galla-detail close-record-correction' },
      h('summary', { 'data-say': 'Pehla close dekhein|Show original close' },
        `Pehla close #${original.id} · ${moneyPaise(original.evidence.estimated_paid_sales_paise)}`),
      closeTotals(original.evidence), receiptEvidence(original.evidence)) : null,
    h('div', { class: 'close-record-lines' }, cashBreakdown(value)),
    receiptEvidence(value),
    ctx && !record.preview && upiEntries ? renderCloseUpi(live?.receipts || upiEntries, ctx) : null,
    value.questions.length ? h('ul', {}, value.questions.map((question) => h('li', {}, question))) : null,
    record.preview ? null : h('div', { class: 'galla-actions' },
      h('button', { type: 'button', class: 'btn', 'data-say': 'प्रिंट करें|Hisaab print karein|Print close|Save PDF',
        onclick: () => printClose(record, status) }, 'Print / PDF'),
      h('button', { type: 'button', class: 'btn', 'data-say': 'Share close|Hisaab share karein', onclick: async () => {
        const text = shareClose(record);
        try {
          if (navigator.share) await navigator.share({ text });
          else {
            await navigator.clipboard.writeText(text);
            status.textContent = 'Hisaab copy ho gaya.';
          }
        } catch (error) {
          if (error.name !== 'AbortError') status.textContent = 'Hisaab share nahi hua.';
        }
      } }, 'Share close'), status),
  );
}

function receiptEvidence(value) {
  return h('details', { class: 'galla-detail close-record-evidence' },
    h('summary', { 'data-say': 'UPI ki bikri dekhein|Show UPI sales' }, 'UPI ki bikri',
      h('span', { class: 'num' }, moneyPaise(value.sale_paise))),
    value.receipts.length ? dataTable('UPI receipts', ['Receipt', 'Bikri', 'Purana udhaar', 'Baaki'], value.receipts.map((row) => [
      [row.reference || row.receipt_id, row.statement_match ? 'Statement mila' : ''].filter(Boolean).join(' · '),
      moneyPaise(row.sale_paise), moneyPaise(row.old_udhaar_paise), moneyPaise(row.unclassified_paise),
    ])) : h('p', { class: 'empty' }, 'Koi UPI entry nahi.'),
    value.statement_only.length ? dataTable('Statement ki bina-mili entries', ['Reference', 'Rakam'],
      value.statement_only.map((row) => [row.reference || timeOf(row.created_at), moneyPaise(row.amount_paise)])) : null,
  );
}

registerCard('galla.close_saved', closeRecord);
