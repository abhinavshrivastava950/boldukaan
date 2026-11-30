import { listPanels, listViews } from './registry.js';
import { $, desktop, h, icon, spokenAliases } from './ui.js';
import { renderOfflineView } from './voice/offline.js';
import { offlineViews } from './voice/offline-state.js';

const PHONE_TABS = new Set(['counter', 'khata', 'stock', 'galla']);

const EXAMPLE_EN = {
  'Ramesh ko 200 udhaar likho': 'add 200 credit for Ramesh',
  'Sita ne 150 diye': 'record 150 from Sita',
  'aaj galle mein 4200 hai': 'count 4200 cash today',
  '2 kilo aloo lijiye': 'add two kilos of potatoes',
  'kiska kitna baaki hai': 'show unpaid balances',
  'aata kitna bacha hai': 'how much flour is left',
  'aloo 30 rupaye kilo': 'set potatoes to 30 rupees a kilo',
  'customers ke liye kya mangwana hai': 'show the customer buy list',
  'Sita ko bread aate hi batana': 'tell Sita when bread arrives',
  'Sharma se kya lena baaki hai': 'show what Sharma still owes',
  'din ka hisaab': 'show the day summary',
  'galle mein 500 se shuru': 'start with 500 in the drawer',
  'UPI inbox': 'open UPI inbox',
  'dukaan ka link do': 'get the shop link',
  'ek Maggi': 'add one Maggi',
  'aaj ki bikri kitni hui': 'show today’s sales',
  'purani khata daalni hai': 'import old khata',
  'kya kya bol sakte hain': 'show voice help',
};

const SCREEN_HELP = {
  counter: {
    hint: 'Bikri, udhaar ya jama boliye.',
    examples: ['Ramesh ko 200 udhaar likho', 'Sita ne 150 diye', 'aaj galle mein 4200 hai'],
    empty: { hint: 'Aaj abhi bikri nahi. Pehla saamaan boliye:', examples: ['2 kilo aloo lijiye', 'Ramesh ko 200 udhaar likho', 'aaj galle mein 4200 hai'] },
  },
  khata: {
    hint: 'Baaki poochhein ya jama batayein.', example: 'kiska kitna baaki hai',
    empty: { hint: 'Abhi koi khata nahi. Pehla udhaar likhne ke liye yeh boliye:', example: 'Ramesh ko 200 udhaar likho' },
  },
  stock: {
    hint: 'Stock, aamad ya kami boliye.', example: 'aata kitna bacha hai',
    empty: { hint: 'Stock list khaali hai. Saamaan ka daam boliye:', example: 'aloo 30 rupaye kilo' },
  },
  requests: {
    hint: 'Grahak ki maang ya aaya saamaan poochhein.', example: 'customers ke liye kya mangwana hai',
    empty: { hint: 'Abhi koi request nahi. Pehli maang likhein:', example: 'Sita ko bread aate hi batana' },
  },
  suppliers: {
    hint: 'Supplier ka baaki ya follow-up poochhein.', example: 'Sharma se kya lena baaki hai',
    empty: { hint: 'Abhi supplier ka hisaab khaali hai. Poochhein:', example: 'Sharma se kya lena baaki hai' },
  },
  galla: {
    hint: 'Ginti, kharcha ya aaj ka hisaab boliye.', example: 'din ka hisaab',
    empty: { hint: 'Galla shuru karne ko opening rakam boliye:', example: 'galle mein 500 se shuru' },
  },
  upi: {
    hint: 'UPI message ya aaj ka jama poochhein.', example: 'UPI inbox',
    empty: { hint: 'Abhi UPI message nahi. SMS ya notification yahan paste karein:', example: 'UPI inbox' },
  },
  online: {
    hint: 'Dukaan ka link bolkar maangiye.', example: 'dukaan ka link do',
    empty: { hint: 'Abhi grahak ke khata link nahi. Pehla udhaar boliye:', example: 'Ramesh ko 200 udhaar likho' },
  },
  bills: {
    hint: 'Bill mein saamaan bolkar jodiye.', example: 'ek Maggi',
    empty: { hint: 'Bill khaali hai. Saamaan bolkar jodiye:', example: '2 kilo aloo lijiye' },
  },
  activity: {
    hint: 'Aaj ki bikri ya pichhla bill poochhein.', example: 'aaj ki bikri kitni hui',
    empty: { hint: 'Abhi koi activity nahi. Pehla udhaar boliye:', example: 'Ramesh ko 200 udhaar likho' },
  },
  settings: {
    hint: 'Purana khata import karne ko boliye.', example: 'purani khata daalni hai',
    empty: { hint: 'Apni dukaan taiyaar hai. UPI ID ya PIN yahan set karein:', example: 'purani khata daalni hai' },
  },
};

export function createScreen(ctx, renderSettings) {
  const main = $('#view-root');
  const nav = $('#view-nav');
  const moreButton = $('#view-more-btn');
  const more = $('#view-more');
  const moreList = $('#view-more-list');
  const counter = $('#counter-view');
  const commandSurface = $('#command-surface');
  const secondary = $('#secondary-view');
  const content = $('#view-content');
  const storage = $('#view-storage');
  const bills = $('#bills-view');
  const activity = $('#activity-view');
  const chart = $('#sales-chart');
  const khata = $('#khata');
  const hint = $('#chips-label');
  const examples = $('#chips');
  const khataAnchor = document.createComment('Khata position on Counter');
  khata.before(khataAnchor);

  const defaults = [
    { id: 'counter', label: 'Counter', labelHi: 'काउंटर', icon: 'counter', order: 10, render: () => counter },
    { id: 'khata', label: 'Khata', labelHi: 'खाता', icon: 'khata', order: 20, render: () => khata },
    { id: 'stock', label: 'Stock', labelHi: 'स्टॉक', icon: 'stock', order: 30 },
    { id: 'suppliers', label: 'Suppliers', labelHi: 'सप्लायर', icon: 'suppliers', order: 40 },
    { id: 'galla', label: 'Galla', labelHi: 'गल्ला', icon: 'galla', order: 50 },
    { id: 'online', label: 'Online', labelHi: 'ऑनलाइन', icon: 'online', order: 60 },
    { id: 'bills', label: 'Bills', labelHi: 'बिल', icon: 'khata', order: 65, render: () => bills },
    { id: 'activity', label: 'Activity', labelHi: 'गतिविधि', icon: 'galla', order: 68, render: () => activity },
    { id: 'settings', label: 'Settings', labelHi: 'सेटिंग्स', icon: 'settings', order: 70, render: renderSettings },
  ];
  const homePanels = $('#home-panels');
  const morningPanels = $('#morning-panels');
  const counterPanels = $('#counter-panels');
  const settingsPanels = h('div');
  let active = 'counter';
  let loadFailed = false;
  moreButton.prepend(icon('more'));
  moreButton.addEventListener('click', () => {
    more.showModal();
    moreButton.setAttribute('aria-expanded', 'true');
  });
  more.addEventListener('click', (event) => {
    if (event.target === more) more.close();
  });
  more.addEventListener('close', () => moreButton.setAttribute('aria-expanded', 'false'));
  desktop.addEventListener('change', () => {
    const restoreFocus = desktop.matches && more.open;
    if (restoreFocus) more.close();
    drawNavigation(availableViews(), ctx.state());
    if (restoreFocus) nav.querySelector('[aria-current="page"]')?.focus();
  });

  function availableViews() {
    const views = listViews(defaults);
    return ctx.offline() ? views.filter(({ id }) => offlineViews.has(id))
      .map(view => view.id === 'counter' ? { ...view, label: 'Today', labelHi: 'आज का हिसाब' } : view) : views;
  }

  function drawNavigation(views, state) {
    const secondaryActive = !PHONE_TABS.has(active);
    moreButton.hidden = desktop.matches || !views.some(({ id }) => !PHONE_TABS.has(id));
    moreButton.toggleAttribute('data-current', secondaryActive);
    moreButton.setAttribute('aria-label', secondaryActive
      ? `More, current page ${views.find(({ id }) => id === active).label}` : 'More');
    drawNav(nav, desktop.matches ? views : views.filter(({ id }) => PHONE_TABS.has(id)), state, ctx, active);
    drawNav(moreList, views.filter(({ id }) => !PHONE_TABS.has(id)), state, ctx, active);
  }

  function render() {
    const offline = ctx.offline();
    const views = availableViews();
    if (!views.some(({ id }) => id === active)) active = 'counter';
    const view = views.find(({ id }) => id === active);
    const state = ctx.state();
    if (offline) {
      if (more.open) more.close();
      hint.textContent = 'Type or dictate a command to queue it.';
      examples.replaceChildren();
    } else renderScreenHelp(active, state);
    drawNavigation(views, state);
    main.setAttribute('aria-label', view.label);
    chart.toggleAttribute('data-active', active === 'galla');

    if (offline) {
      if (commandSurface.parentElement !== secondary) secondary.prepend(commandSurface);
      counter.hidden = true;
      secondary.hidden = false;
      placeView(renderOfflineView(active, offline.snapshot));
      return;
    }

    if (active === 'counter' && view.render === defaults[0].render) {
      if (commandSurface.parentElement !== counter) counter.prepend(commandSurface);
      placeView(null);
      drawPanels(morningPanels, 'morning', state, ctx);
      counter.hidden = false;
      secondary.hidden = true;
      return;
    }

    if (commandSurface.parentElement !== secondary) secondary.prepend(commandSurface);
    counter.hidden = true;
    secondary.hidden = false;
    const node = active === 'khata' && state?.shop?.locked ? khata : renderView(view, state, ctx, loadFailed);
    placeView(node);
    if (node === bills) drawPanels(counterPanels, 'counter', state, ctx);
    if (node === activity) drawPanels(homePanels, 'home', state, ctx);
    if (active === 'settings') {
      node.append(settingsPanels);
      drawPanels(settingsPanels, 'settings', state, ctx);
    }
  }

  function renderScreenHelp(id, state) {
    const help = SCREEN_HELP[id] ?? { hint: 'Is screen par apna sawaal boliye.', example: 'kya kya bol sakte hain' };
    const empty = help.empty && isEmptyScreen(id, state);
    hint.textContent = empty ? help.empty.hint : help.hint;
    const phrases = empty
      ? help.empty.examples ?? [help.empty.example]
      : help.examples ?? [help.example];
    examples.replaceChildren(...phrases.map((phrase) => h('li', {},
      h('button', {
        type: 'button', class: 'chip', lang: 'hi-Latn',
        'data-say': spokenAliases(phrase, EXAMPLE_EN[phrase]),
        onclick: () => ctx.send(phrase, { source: 'chip' }),
      }, phrase),
    )));
  }

  function isEmptyScreen(id, state) {
    if (!state?.shop || Boolean(state.shop.is_demo)) return false;
    const features = state.features ?? {};
    const emptyList = (value) => !Array.isArray(value) || value.length === 0;
    switch (id) {
      case 'counter':
      case 'bills':
        return !state.bill?.count && !state.today?.bills_count && !state.today?.sales_total_paise;
      case 'khata':
        return typeof state.khata?.customer_count === 'number'
          ? state.khata.customer_count === 0
          : emptyList(state.khata?.customers);
      case 'stock':
        return emptyList(features.stock?.products);
      case 'requests':
        return emptyList(features.requests?.open) && emptyList(features.requests?.ready);
      case 'suppliers':
        return emptyList(features.supplier?.issues);
      case 'galla': {
        const lines = features.galla?.lines ?? {};
        const hasEntries = Object.values(lines).some((line) => line.entries?.length);
        return !hasEntries && !features.galla?.latest_count && !state.today?.bills_count
          && !features.upi?.today?.received_paise;
      }
      case 'upi':
        return emptyList(features.upi?.inbox);
      case 'online':
        return emptyList(features.online?.customers);
      case 'activity':
        return emptyList(state.activity);
      case 'settings':
        return !state.today?.bills_count && !state.activity?.length
          && emptyList(features.stock?.products) && !state.khata?.customer_count
          && emptyList(state.khata?.customers);
      default:
        return false;
    }
  }

  function placeView(node) {
    const previous = content.firstElementChild;
    if (previous === node) return;
    if (previous === khata) khataAnchor.after(khata);
    if (previous === bills || previous === activity) storage.append(previous);
    content.replaceChildren(...(node ? [node] : []));
  }

  function navigate(id) {
    if (more.open) more.close();
    if (id === active || !availableViews().some((view) => view.id === id)) return;
    active = id;
    render();
    main.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  function setLoadFailed(failed) {
    if (loadFailed === failed) return;
    loadFailed = failed;
    render();
  }

  return { render, navigate, setLoadFailed };
}

function drawNav(nav, views, state, ctx, active) {
  const buttons = new Map([...nav.querySelectorAll('button[data-view]')].map((button) => [button.dataset.view, button]));
  for (const [index, view] of views.entries()) {
    const { id, label, labelHi } = view;
    const button = buttons.get(id) ?? h('button', {
      class: 'view-tab', type: 'button', dataset: { view: id }, onclick: () => ctx.navigate(id),
    });
    button.dataset.say = spokenAliases(labelHi, label, `${label} kholo`, `open ${label}`);
    if (button !== nav.children[index]) nav.insertBefore(button, nav.children[index] ?? null);
    buttons.delete(id);
    if (id === active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');

    const badge = typeof view.badge === 'function' ? state && view.badge(state, ctx) : view.badge;
    const graphic = view.icon instanceof Element ? view.icon.cloneNode(true) : icon(view.icon);
    graphic.setAttribute('aria-hidden', 'true');
    button.replaceChildren(
      graphic,
      h('span', { class: 'view-tab-label' }, label),
      ...(badge != null && badge !== false ? [h('span', { class: 'view-badge pill' }, String(badge))] : []),
    );
  }
  for (const button of buttons.values()) button.remove();
}

function renderView(view, state, ctx, loadFailed) {
  if (!view.render) return viewMessage(view.label, 'Jald aayega.');
  if (!state) return viewMessage(view.label, loadFailed ? 'Dukaan ka data nahi mila.' : 'Khul raha hai…');
  try {
    const node = view.render(state, ctx);
    if (node instanceof HTMLElement) return node;
  } catch (error) {
    console.error(`Could not render view ${view.id}`, error);
  }
  return viewMessage(view.label, 'Screen khul nahi paayi.');
}

function viewMessage(label, message) {
  return h('section', { class: 'card' },
    h('header', { class: 'card-head' }, h('h1', { class: 'card-title' }, label)),
    h('p', { class: 'empty' }, message),
  );
}

function drawPanels(target, slot, state, ctx) {
  const nodes = [];
  if (state) {
    for (const panel of listPanels(slot)) {
      try {
        const node = panel.render(state, ctx);
        if (node instanceof HTMLElement) nodes.push(node);
      } catch (error) {
        console.error(`Could not render panel ${panel.id}`, error);
      }
    }
  }
  target.replaceChildren(...nodes);
  target.hidden = nodes.length === 0;
}
