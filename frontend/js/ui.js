const ICON_PATHS = {
  check: 'M5 12.5l4.5 4.5L19 7.5',
  ask: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.6 9.4a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1.1.9-1.1 1.7M12 16.8v.1',
  warn: 'M12 4.5l8.5 15h-17zM12 10v4.2M12 17v.1',
  error: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM15 9l-6 6M9 9l6 6',
  wave: 'M4 12h.5M8 9.5v5M12 6.5v11M16 9.5v5M19.5 12h.5',
  arrow: 'M6 5v6a3 3 0 0 0 3 3h9M14.5 10.5L18 14l-3.5 3.5',
  chat: 'M20 11.5a8 8 0 0 1-11.6 7.1L4 20l1.4-4.2A8 8 0 1 1 20 11.5zM9 11.5h6',
  counter: 'M3 10l9-7 9 7M5 9v12h14V9M10 21v-7h4v7',
  khata: 'M5 5a2 2 0 0 1 2-2h12v18H7a2 2 0 0 1-2-2V5zM9 8h6M9 12h6M5 17h14',
  stock: 'M3 7l9-4 9 4v10l-9 4-9-4V7zM3 7l9 4 9-4M12 11v10',
  suppliers: 'M3 5h12v12H3zM15 9h3l3 4v4h-6M8 17a2 2 0 1 1-4 0M20 17a2 2 0 1 1-4 0',
  galla: 'M3 5h18v14H3zM3 12h18M10 15.5h4',
  online: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18',
  settings: 'M4 7h6m4 0h6M4 17h10m4 0h2M14 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM18 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0z',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
};

/* ------------------------------------------------------------------ */
/* Small helpers                                                      */
/* ------------------------------------------------------------------ */

const $ = (selector) => document.querySelector(selector);

// A control can expose several equivalent spoken names, separated by pipes.
function spokenAliases(...phrases) {
  return [...new Set(phrases.filter(Boolean).map(phrase => phrase.replaceAll('|', ' ').trim()).filter(Boolean))].join('|');
}

/**
 * Build an element. Text children become text nodes, so nothing the
 * shopkeeper says is ever parsed as HTML.
 *   h('p', { class: 'x', onclick: fn }, 'text', otherNode)
 */
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...children.flat().filter((child) => child != null && child !== false));
  return el;
}

const SVG_NS = 'http://www.w3.org/2000/svg';

function icon(name, className = 'icon') {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', className);
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(SVG_NS, 'path');
  path.setAttribute('d', ICON_PATHS[name] ?? ICON_PATHS.wave);
  svg.append(path);
  return svg;
}

/** "hi" for text with Devanagari in it, so it gets a Devanagari font. */
const langOf = (text) => (/[ऀ-ॿ]/.test(text ?? '') ? 'hi' : null);

function setLang(el, text) {
  const lang = langOf(text);
  if (lang) el.setAttribute('lang', lang);
  else el.removeAttribute('lang');
}

const money = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 2,
});

/** ₹1,250 or ₹22.50 — whole rupees drop the ".00". */
const formatMoney = (amount) => money.format(Number(amount) || 0).replace(/\.00$/, '');

const rupees = (paise, fallback = 0) => Number.isInteger(paise) ? paise / 100 : fallback;

const formatQty = (qty) => Number(qty).toLocaleString('en-IN', { maximumFractionDigits: 2 });

const countLabel = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

const clock = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' });
const dayMonth = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' });

function toDate(iso) {
  const date = iso ? new Date(iso) : null;
  return date && !Number.isNaN(date.getTime()) ? date : null;
}

function dayLabel(date) {
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return 'Aaj';
  if (date.toDateString() === yesterday.toDateString()) return 'Kal';
  return dayMonth.format(date);
}

/** "4:05 pm" for today, "27 Nov, 7:10 pm" for older times. */
function formatWhen(iso) {
  const date = toDate(iso);
  if (!date) return '';
  const day = dayLabel(date);
  return day === 'Aaj' ? clock.format(date) : `${day}, ${clock.format(date)}`;
}

/** "RK" for "Ramesh Kumar". */
function initials(name = '') {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join('');
}

/** Only open links that are plain web or chat-app links. */
function safeUrl(url) {
  try {
    const parsed = new URL(url, location.href);
    return ['https:', 'http:', 'whatsapp:'].includes(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

function errorText(error) {
  if (error instanceof TypeError) return 'Server tak nahi pahunch paaye.';
  return error?.message || 'Kuch gadbad ho gayi.';
}

/** Restart a CSS animation class on an element. */
function replay(el, className) {
  el.classList.remove(className);
  void el.offsetWidth; // force a reflow so the animation runs again
  el.classList.add(className);
}

const desktop = matchMedia('(min-width: 1024px)');
const finePointer = matchMedia('(hover: hover) and (pointer: fine)');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const scrollBehavior = () => (reducedMotion.matches ? 'auto' : 'smooth');

// Money counts up or down to its new value instead of jumping.
const shownMoney = new WeakMap(); // element -> { value, frame, timer }
const TWEEN_MS = 520;

/** Show `value` as money in `el`; returns true if the value changed. */
function setMoney(el, value, animate = true) {
  const to = Number(value) || 0;
  const previous = shownMoney.get(el);
  if (previous) {
    cancelAnimationFrame(previous.frame);
    clearTimeout(previous.timer);
  }
  const from = previous ? previous.value : to;
  const record = { value: to, frame: 0, timer: 0 };
  shownMoney.set(el, record);

  const finish = () => {
    cancelAnimationFrame(record.frame);
    clearTimeout(record.timer);
    el.textContent = formatMoney(to);
  };
  if (!animate || from === to || reducedMotion.matches || document.hidden) {
    finish();
    return from !== to;
  }

  const start = performance.now();
  const step = (now) => {
    const t = Math.min((now - start) / TWEEN_MS, 1);
    if (t === 1) return finish();
    const eased = 1 - (1 - t) ** 3;
    el.textContent = formatMoney(Math.round(from + (to - from) * eased));
    record.frame = requestAnimationFrame(step);
  };
  record.frame = requestAnimationFrame(step);
  // Animation frames can stall in a covered window; the right number must still land.
  record.timer = setTimeout(finish, TWEEN_MS + 120);
  return true;
}

export {
  $, h, icon, langOf, setLang, spokenAliases, formatMoney, rupees, formatQty, countLabel, clock, toDate,
  dayLabel, formatWhen, initials, safeUrl, errorText, replay, desktop, finePointer,
  scrollBehavior, setMoney,
};

/** Scroll `container` (not the page) just enough to show `el`. */
function scrollWithin(container, el) {
  if (container.scrollHeight <= container.clientHeight) return; // nothing to scroll
  const box = container.getBoundingClientRect();
  const row = el.getBoundingClientRect();
  const offset = row.bottom > box.bottom ? row.bottom - box.bottom : row.top < box.top ? row.top - box.top : 0;
  if (offset) container.scrollBy({ top: offset, behavior: scrollBehavior() });
}

export { scrollWithin };
