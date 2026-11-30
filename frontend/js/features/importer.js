import { registerCard } from '../registry.js';
import { formatMoney, h, rupees, spokenAliases } from '../ui.js';

const entryPattern = /^(.*?)\s+((?:₹\s*)?\p{Nd}[\p{Nd},]*(?:\.\p{Nd}{1,2})?)(?:\s*(?:rupees|rupaye|रुपये))?$/iu;

function dictatedRows(text) {
  return text.split(/\r?\n|;|,(?!\p{Nd})/u)
    .map((part) => part.trim().replace(/[.!?।]+$/, '')).filter(Boolean)
    .map((part) => {
      const match = part.match(entryPattern);
      return match ? { name: match[1], amount_rupees: match[2] } : { name: part, amount_rupees: '' };
    });
}

function customerKey(name) {
  return (name ?? '').normalize('NFC').trim().replace(/\s+/g, ' ').toLowerCase();
}

function openImporter(card, ctx) {
  const form = h('form', { class: 'importer' });
  const editor = h('fieldset', { class: 'importer-fields' });
  const status = h('p', { role: 'status', class: 'importer-status' });
  const bulk = h('textarea', { rows: 2, maxlength: '4000', placeholder: 'Ramesh 450, Sita 120', autocomplete: 'off',
    'data-say': 'पुरानी रकम लिखें|purani rakam likhein|type old balances' });
  const body = h('tbody');
  const customers = card.customers;
  const addButton = h('button', { type: 'button', class: 'btn', 'data-say': 'नई पंक्ति जोड़ें|nayi row jodein|add row',
    onclick: () => addRows([{}], true) }, 'Add row');
  const submit = h('button', { type: 'submit', class: 'btn',
    'data-say': 'सब ठीक है लिख दो|sab theek hai likh do|save reviewed balances' }, 'Sab theek hai, likh do');
  const rows = [];

  function updateButtons() {
    addButton.disabled = rows.length >= card.max_rows;
    submit.disabled = rows.length === 0;
  }

  function remove(row) {
    rows.splice(rows.indexOf(row), 1);
    row.element.remove();
    updateButtons();
  }

  function createRow(draft) {
    const name = h('input', { type: 'text', maxlength: 100, value: draft.name ?? '', required: true,
      'data-say': 'बही का नाम|bahi ka naam|notebook name' });
    const amount = h('input', {
      type: 'text', maxlength: 40, inputmode: 'decimal', value: draft.amount_rupees ?? '', required: true,
      'data-say': 'बही की रकम|bahi ki rakam|notebook amount',
    });
    const match = h('select', { required: true, 'data-say': 'खाता चुनें|khata chunein|choose account' },
      h('option', { value: '', 'data-say': 'खाता चुनें|khata chunein|choose account' }, 'Choose account'),
      h('option', { value: 'new', 'data-say': 'नया ग्राहक|naya grahak|new customer' }, 'New customer'),
      ...customers.map((customer) => h('option', { value: customer.id,
        'data-say': spokenAliases(customer.name, `${customer.name} चुनें`, `choose ${customer.name}`),
      }, customer.name)));
    const key = customerKey(name.value);
    const exact = customers.filter((customer) => key && [customer.name, customer.name_hi]
      .some((value) => customerKey(value) === key));
    if (exact.length === 1) match.value = String(exact[0].id);
    name.addEventListener('input', () => { match.value = ''; });

    const row = { name, amount, match };
    const cell = (label, input) => h('td', {}, h('label', {}, h('span', { class: 'importer-mobile-label' }, label), input));
    const removeButton = h('button', {
      type: 'button', class: 'btn', 'aria-label': 'Remove this row', onclick: () => remove(row),
      'data-say': 'पंक्ति हटाएँ|row hatayein|remove this row',
    }, 'Remove');
    row.element = h('tr', {}, cell('Notebook name', name), cell('Amount (₹)', amount), cell('Khata account', match),
      h('td', {}, removeButton));
    return row;
  }

  function addRows(drafts, focus = false) {
    const empty = rows.length === 1 && !rows[0].name.value && !rows[0].amount.value && !rows[0].match.value;
    if (rows.length - Number(empty && !focus) + drafts.length > card.max_rows) {
      status.textContent = 'Review up to ' + card.max_rows + ' rows per import.';
      return false;
    }
    if (empty && !focus) remove(rows[0]);
    for (const draft of drafts) {
      const row = createRow(draft);
      rows.push(row);
      body.append(row.element);
    }
    updateButtons();
    if (focus) rows.at(-1)?.name.focus();
    return true;
  }

  const addDictated = h('button', { type: 'button', class: 'btn',
    'data-say': 'जाँच की लिस्ट में जोड़ें|jaanch ki list mein jodein|add to review table', onclick: () => {
    const drafts = dictatedRows(bulk.value);
    if (drafts.length && addRows(drafts)) {
      bulk.value = '';
      bulk.dispatchEvent(new Event('input', { bubbles: true }));
      status.textContent = 'Check each name, amount and khata account.';
    }
  } }, 'Add to review table');

  async function extract(event) {
    const input = event.currentTarget;
    const file = input.files[0];
    if (!file) return;
    input.value = '';
    if (file.size > 8 * 1024 * 1024) {
      status.textContent = 'Choose a photo up to 8 MB.';
      return;
    }
    editor.disabled = true;
    status.textContent = 'Reading the notebook photo…';
    try {
      const result = await ctx.api('/api/importer/photo', {
        method: 'POST', headers: { 'Content-Type': file.type || 'application/octet-stream' }, body: file,
      });
      if (!result.ok) status.textContent = result.error + ' — type or dictate the rows below.';
      else if (!result.rows.length) status.textContent = 'No clear balances found. Type or dictate the rows below.';
      else if (addRows(result.rows)) status.textContent = 'Check the extracted rows against your notebook.';
    } catch (error) {
      status.textContent = error.message + ' You can still type or dictate the rows.';
    } finally {
      editor.disabled = false;
    }
  }

  const photoInput = (label, say, capture) => h('label', { class: 'importer-photo' }, label,
    h('input', {
      type: 'file', accept: 'image/*', capture, disabled: !card.photo_enabled, onchange: extract, 'data-say': say,
    }));
  const headings = ['Notebook name', 'Amount (₹)', 'Khata account', ''];
  editor.append(
    h('h2', { class: 'card-title' }, 'Purani khata ki photo'),
    h('p', {}, card.photo_enabled
      ? 'Photo reading sends the image to the configured AI provider. Check its results against your notebook.'
      : 'Photo reading: key not set. Type or dictate your balances below.'),
    h('div', { class: 'importer-actions' }, photoInput('Choose a photo', 'फ़ोटो चुनें|photo chunein|choose a photo'),
      photoInput('Use camera', 'कैमरा खोलें|camera kholein|use camera', 'environment')),
    h('label', {}, 'Type or dictate rows', bulk),
    addDictated,
    h('table', { class: 'table importer-table' },
      h('thead', {}, h('tr', {}, headings.map((title) => h('th', { scope: 'col' }, title)))), body),
    h('div', { class: 'importer-actions' }, addButton, submit),
  );
  form.append(editor, status);
  addRows([{}]);

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (editor.disabled || !rows.length) return;
    const batch = rows.map(({ name, amount, match }) => ({
      name: name.value.trim(), amount_rupees: amount.value.trim(),
      customer_id: match.value === 'new' ? null : Number(match.value),
    }));
    editor.disabled = true;
    status.textContent = 'Checking balances…';
    try {
      await ctx.readBack('/api/importer/review', { shop_id: card.shop_id, rows: batch });
    } catch (error) {
      status.textContent = error.message;
    } finally {
      editor.disabled = false;
    }
  });
  return form;
}

function reviewImporter(card) {
  return h('div', { class: 'importer' },
    h('h2', { class: 'card-title' }, 'Purana hisaab likhun?'),
    h('table', { class: 'table' },
      h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Khata'), h('th', { scope: 'col' }, 'Amount'))),
      h('tbody', {}, card.rows.map((row) => h('tr', {},
        h('td', {}, row.name, row.customer_id === null ? h('small', { class: 'pill' }, ' New customer') : null),
        h('td', { class: 'num' }, formatMoney(rupees(row.amount_paise))))))),
    h('p', {}, 'Kul ', h('strong', { class: 'num' }, formatMoney(rupees(card.total_paise))), ' udhaar likhun?'),
  );
}

registerCard('importer.open', openImporter);
registerCard('importer.review', reviewImporter);
