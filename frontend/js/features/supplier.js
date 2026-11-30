import { registerCard, registerPanel, registerView } from '../registry.js';
import { formatMoney, h, icon, spokenAliases } from '../ui.js';

const quantities = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 9 });
const dates = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });

const qty = (value, unit) => `${quantities.format(value)} ${unit}`;
const paise = (value) => formatMoney(value / 100);
const due = (date) => dates.format(new Date(date));

function openIssues(state) {
  return (state.features?.supplier?.issues ?? []).filter(({ status }) => status === 'open');
}

function statusPill(issue) {
  const [label, tone] = issue.status === 'resolved' ? ['Resolved', 'ok']
    : issue.status === 'closed' ? ['Closed', 'neutral']
    : issue.overdue ? ['Overdue', 'overdue']
    : issue.undated ? ['No date set', 'warn'] : ['Open', 'neutral'];
  return h('span', { class: 'pill supplier-status', dataset: { tone } }, label);
}

function dateLabel(issue) {
  return issue.promised_by
    ? h('time', { datetime: issue.promised_by }, due(issue.promised_by))
    : null;
}

function tile(label, value, extraClass = '') {
  return h('div', { class: `tile ${extraClass}`.trim() },
    h('dt', {}, label), h('dd', { class: 'num' }, value),
  );
}

function fact(label, value) {
  return h('div', {}, h('dt', {}, label), h('dd', {}, value));
}

function followUpButton(ctx, supplierId, supplierName) {
  return h('button', {
    type: 'button',
    class: 'btn supplier-follow-up',
    'data-say': supplierName
      ? spokenAliases(`${supplierName} को याद दिलाएँ`, `${supplierName} ko yaad dilayein`, `follow up with ${supplierName}`)
      : 'सप्लायर को याद दिलाएँ|supplier ko yaad dilayein|follow up with supplier',
    disabled: supplierId == null,
    onclick: () => ctx.send(`supplier follow up ${supplierId}`, { source: 'button' }),
  }, icon('chat'), supplierId == null ? 'Follow up after saving' : 'Prepare WhatsApp draft');
}

function renderReview(deal, ctx) {
  const hasCounts = deal.promised_qty != null && deal.received_qty != null;
  return h('section', { class: 'card supplier-review', 'aria-label': 'Check supplier deal' },
    h('header', { class: 'card-head' },
      h('div', {},
        h('h2', { class: 'card-title' }, 'Check supplier deal'),
        h('p', { class: 'card-sub' }, `${deal.supplier_name} · ${deal.item}`),
      ),
      h('span', { class: 'pill' }, deal.unit),
    ),
    h('dl', { class: 'tiles supplier-counts', 'data-single': hasCounts ? null : 'true' },
      hasCounts ? tile('Promised', quantities.format(deal.promised_qty)) : null,
      hasCounts ? tile('Received', quantities.format(deal.received_qty)) : null,
      tile('Pending', quantities.format(deal.pending_qty), 'supplier-pending-tile'),
    ),
    deal.quoted_unit_paise != null || deal.received_unit_paise != null
      ? h('dl', { class: 'supplier-costs', 'aria-label': `Cost per ${deal.unit}` },
        deal.quoted_unit_paise != null ? fact('Quoted cost',
          h('span', {}, h('strong', { class: 'num' }, paise(deal.quoted_unit_paise)), ` / ${deal.unit}`)) : null,
        deal.received_unit_paise != null ? fact('Cost as received',
          h('span', {}, h('strong', { class: 'num' }, paise(deal.received_unit_paise)), ` / ${deal.unit}`)) : null,
      ) : null,
    h('dl', { class: 'supplier-facts' },
      deal.total_paise != null ? fact('Bill total', paise(deal.total_paise)) : null,
      fact('Reference', deal.reference || 'None provided'),
      deal.promised_by ? fact('Due by', dateLabel(deal)) : null,
    ),
    h('footer', { class: 'supplier-actions' }, followUpButton(ctx, null)),
  );
}

function issueSummary(issue) {
  const closedWithShortfall = issue.status === 'closed' && issue.pending_qty > 0;
  return h('div', { class: 'supplier-issue' },
    h('header', { class: 'supplier-issue-head' },
      h('strong', {}, issue.item),
      statusPill(issue),
    ),
    h('dl', { class: 'supplier-facts' },
      issue.pending_qty > 0
        ? fact(closedWithShortfall ? 'Pending when closed' : 'Pending',
          h('span', { class: 'num' }, qty(issue.pending_qty, issue.unit))) : null,
      issue.promised_by ? fact('Due by', dateLabel(issue)) : null,
      issue.reference ? fact('Reference', issue.reference) : null,
      issue.credit_paise > 0 ? fact('Credit', paise(issue.credit_paise)) : null,
      issue.refund_paise > 0 ? fact('Refund', paise(issue.refund_paise)) : null,
    ),
  );
}

function renderSaved({ issue }, ctx) {
  if (!issue) return null;
  return h('section', { class: 'card supplier-review', 'aria-label': 'Supplier note saved' },
    h('header', { class: 'card-head' },
      h('div', {},
        h('h2', { class: 'card-title' }, 'Supplier note saved'),
        h('p', { class: 'card-sub' }, issue.supplier_name),
      ),
    ),
    issueSummary(issue),
    issue.status === 'open' ? h('footer', { class: 'supplier-actions' }, followUpButton(ctx, issue.supplier_id, issue.supplier_name)) : null,
  );
}

function renderPending({ issues }) {
  return h('section', { class: 'card supplier-review', 'aria-label': 'Supplier shortfalls' },
    h('header', { class: 'card-head' },
      h('div', {},
        h('h2', { class: 'card-title' }, 'Supplier shortfalls'),
        h('p', { class: 'card-sub' }, issues[0]?.supplier_name),
      ),
    ),
    h('ul', { class: 'supplier-issues' }, issues.map((issue) => h('li', {}, issueSummary(issue)))),
  );
}

function byDue(a, b) {
  return Number(b.overdue) - Number(a.overdue)
    || Number(b.undated) - Number(a.undated)
    || (a.promised_by ?? '').localeCompare(b.promised_by ?? '');
}

function renderSuppliers(state, ctx) {
  const open = openIssues(state).sort(byDue);
  const allIssues = state.features?.supplier?.issues ?? [];
  const suppliers = state.features?.supplier?.suppliers ?? [];
  const history = allIssues.filter(({ status }) => status !== 'open');
  const groups = new Map();
  for (const issue of open) {
    if (!groups.has(issue.supplier_id)) groups.set(issue.supplier_id, []);
    groups.get(issue.supplier_id).push(issue);
  }

  return h('section', { class: 'card supplier-view', 'aria-labelledby': 'suppliers-title' },
    h('header', { class: 'card-head' },
      h('h1', { class: 'card-title', id: 'suppliers-title' }, 'Suppliers'),
      h('span', { class: 'pill' }, `${open.length} open`),
    ),
    h('div', { class: 'supplier-groups' },
      open.length === 0 ? h('p', { class: 'empty' }, suppliers.length === 0 && allIssues.length === 0
        ? 'Abhi supplier ya baaki note nahi hai. Boliye: “Sharma se 12 packet aane the, 10 aaye”.'
        : 'Supplier se kuch lena baaki nahi hai.') : null,
      [...groups].map(([id, issues]) => h('section', { class: 'supplier-group' },
        h('h2', { class: 'card-title' }, issues[0].supplier_name),
        h('ul', { class: 'supplier-issues' }, issues.map((issue) => h('li', {}, issueSummary(issue)))),
        h('div', { class: 'supplier-actions' }, followUpButton(ctx, id, issues[0].supplier_name)),
      )),
    ),
    history.length ? h('details', { class: 'supplier-history' },
      h('summary', { 'data-say': 'पुराने सप्लायर नोट|purane supplier note|previous notes' }, `Previous notes (${history.length})`),
      h('ul', { class: 'supplier-issues' },
        history.map((issue) => h('li', {}, h('p', { class: 'card-sub' }, issue.supplier_name), issueSummary(issue))),
      ),
    ) : null,
  );
}

function renderHome(state, ctx) {
  const open = openIssues(state);
  const supplierState = state.features?.supplier ?? {};
  const overdue = open.filter(({ overdue }) => overdue).length;
  return h('section', { class: 'card supplier-home', 'aria-labelledby': 'supplier-home-title' },
    h('header', { class: 'card-head' },
      h('h2', { class: 'card-title', id: 'supplier-home-title' }, 'Supplier shortfalls'),
      h('span', { class: 'pill' }, `${open.length} open`),
    ),
    overdue ? h('p', { class: 'supplier-home-overdue' }, `${overdue} overdue`) : null,
    open.length === 0 && (supplierState.suppliers ?? []).length === 0 && (supplierState.issues ?? []).length === 0
      ? h('p', { class: 'card-sub' }, 'Boliye: “Sharma se 12 packet aane the, 10 aaye”.') : null,
    h('button', { type: 'button', class: 'btn', 'data-say': 'सप्लायर देखें|supplier dekhein|view suppliers',
      onclick: () => ctx.navigate('suppliers') }, 'View suppliers'),
  );
}

registerCard('supplier.review', renderReview);
registerCard('supplier.saved', renderSaved);
registerCard('supplier.pending', renderPending);
registerView({ id: 'suppliers', render: renderSuppliers, badge: (state) => openIssues(state).length || null });
registerPanel({ id: 'supplier-shortfalls', slot: 'home', order: 40, render: renderHome });
