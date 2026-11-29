// app.js
// BolDukaan counter screen.
//
// The server owns every shop rule. This file only:
//   1. turns speech, typing, chips and buttons into POST /api/command,
//   2. reads the reply aloud, and
//   3. redraws every panel from the State the server sends back.

import { VoiceInput, Speaker } from './speech.js';

/* ------------------------------------------------------------------ */
/* Copy                                                               */
/* ------------------------------------------------------------------ */

// Example phrases, sent exactly as a shopkeeper would say them.
const EXAMPLES = [
  'do kilo aata, ek Surf aur aadha kilo cheeni',
  'aur ek Maggi',
  'Ramesh ke khaate mein daal do',
  'Ramesh ka kitna baaki hai',
  'Ramesh ne 200 diye',
  'Ramesh ko reminder bhej do',
  'Sunil ko 300 udhaar likho', // two Sunils: shows the "which one?" question
  'aaj kitni sale hui',
  'galat ho gaya',
  'दो किलो चीनी और एक मैगी',
  'paise mil gaye',
  'kya kya bol sakte hain',
];

const STATUS = {
  idle: 'Tap the mic or hold Space, then speak',
  idleTouch: 'Tap the mic and speak',
  pending: 'Jawab boliye, ya button dabaiye',
  listening: 'Listening… boliye',
  thinking: 'Samajh raha hoon…',
  noVoice: 'Voice needs Chrome or Edge — you can type below',
  insecure: 'Voice needs localhost or https — you can type below',
};

const VOICE_ERRORS = {
  'no-speech': 'Kuch suna nahi. Mic ke paas phir se boliye.',
  'audio-capture': 'Mic nahi mila. Mic lagakar phir try karein.',
  'not-allowed': 'Mic ki permission chahiye. Address bar se allow karein, ya type karein.',
  'service-not-allowed': 'Mic ki permission chahiye. Address bar se allow karein, ya type karein.',
  network: 'Speech service tak nahi pahunch paaye. Neeche type kar sakte hain.',
  'language-not-supported': 'Yeh bhasha is browser mein nahi chalti. English try karein.',
  'start-failed': 'Mic shuru nahi ho paaya. Ek baar phir dabaiye.',
  default: 'Awaaz samajh nahi aayi. Phir se boliye.',
};

// The server takes commands up to this length. Speech can run past it.
const MAX_COMMAND_CHARS = 500;
const TOO_LONG = {
  text: 'Bahut lamba hai — chhota karke boliye.',
  say: 'बहुत लंबा है, छोटा करके बोलिए।',
};

const TONES = {
  idle: { icon: 'wave' },
  busy: { icon: 'wave' },
  ok: { icon: 'check' },
  ask: { icon: 'ask', label: 'Question' },
  warn: { icon: 'warn', label: 'Note' },
  error: { icon: 'error', label: 'Problem' },
};

const ENTRY_TYPES = {
  credit: { label: 'Udhaar', sign: '+' },
  payment: { label: 'Jama', sign: '−' },
  reversal: { label: 'Reversal', sign: '' },
};

const ACTIVITY_STATUS = { done: 'Done', asked: 'Asked a question', failed: 'Not understood' };

const ICON_PATHS = {
  check: 'M5 12.5l4.5 4.5L19 7.5',
  ask: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.6 9.4a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1.1.9-1.1 1.7M12 16.8v.1',
  warn: 'M12 4.5l8.5 15h-17zM12 10v4.2M12 17v.1',
  error: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM15 9l-6 6M9 9l6 6',
  wave: 'M4 12h.5M8 9.5v5M12 6.5v11M16 9.5v5M19.5 12h.5',
  arrow: 'M6 5v6a3 3 0 0 0 3 3h9M14.5 10.5L18 14l-3.5 3.5',
  chat: 'M20 11.5a8 8 0 0 1-11.6 7.1L4 20l1.4-4.2A8 8 0 1 1 20 11.5zM9 11.5h6',
};

/* ------------------------------------------------------------------ */
/* Small helpers                                                      */
/* ------------------------------------------------------------------ */

const $ = (selector) => document.querySelector(selector);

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
function setMoney(el, value) {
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
  if (from === to || reducedMotion.matches || document.hidden) {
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

const prefs = {
  get(key, fallback) {
    try {
      return localStorage.getItem(`boldukaan.${key}`) ?? fallback;
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`boldukaan.${key}`, value);
    } catch {
      /* private mode: the setting just isn't remembered */
    }
  },
};

/* ------------------------------------------------------------------ */
/* API                                                                */
/* ------------------------------------------------------------------ */

async function request(path, { method = 'GET', body } = {}) {
  const response = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = [data?.detail, data?.error].find((value) => typeof value === 'string');
    const error = new Error(message ?? `Server error ${response.status}.`);
    error.status = response.status;
    throw error;
  }
  return data;
}

const api = {
  state: () => request('./api/state'),
  config: () => request('./api/config'),
  command: (text, source) => request('./api/command', { method: 'POST', body: { text, source } }),
  reset: () => request('./api/reset', { method: 'POST' }),
  customer: (id) => request(`./api/customers/${encodeURIComponent(id)}`),
};

/* ------------------------------------------------------------------ */
/* Screen state                                                       */
/* ------------------------------------------------------------------ */

const els = {
  topbar: $('.topbar'),
  shopName: $('#shop-name'),
  langButtons: [...document.querySelectorAll('[data-lang]')],
  muteBtn: $('#mute-btn'),
  infoBtn: $('#info-btn'),
  infoPop: $('#info-pop'),
  configList: $('#config-list'),
  resetBtn: $('#reset-btn'),

  console: $('#console'),
  reply: $('#reply'),
  replyHeard: $('#reply-heard'),
  replyHeardText: $('#reply-heard-text'),
  replyIcon: $('#reply-icon'),
  replyText: $('#reply-text'),
  replyMeta: $('#reply-meta'),
  replyActions: $('#reply-actions'),

  dock: $('#dock'),
  mic: $('#mic'),
  voiceStatus: $('#voice-status'),
  transcript: $('#voice-transcript'),
  composer: $('#composer'),
  input: $('#cmd-input'),
  sendBtn: $('#send-btn'),
  chips: $('#chips'),

  billItems: $('#bill-items'),
  billEmpty: $('#bill-empty'),
  billCount: $('#bill-count'),
  billTotal: $('#bill-total'),
  billHint: $('#bill-hint'),

  todayBills: $('#today-bills'),
  todaySales: $('#today-sales'),
  todayCash: $('#today-cash'),
  todayUdhaar: $('#today-udhaar'),
  todayCollected: $('#today-collected'),

  khataTotal: $('#khata-total'),
  khataList: $('#khata-list'),
  khataEmpty: $('#khata-empty'),

  stock: $('#stock'),
  stockList: $('#stock-list'),

  activityList: $('#activity-list'),
  activityEmpty: $('#activity-empty'),

  drawer: $('#drawer'),
  drawerWho: $('#drawer-who'),
  drawerBody: $('#drawer-body'),
  drawerClose: $('#drawer-close'),
};

const ui = {
  state: null, // the last State from the server
  config: null,
  lang: prefs.get('lang', 'hi-IN') === 'en-IN' ? 'en-IN' : 'hi-IN',
  busy: false, // a command is in flight
  billIds: new Set(), // bill rows on screen, to spot new ones
  activityIds: null, // activity rows on screen (null before the first paint)
  thinkingTimer: 0,
  noticeTimer: 0,
  drawerRequest: 0,
};

const speaker = new Speaker();
speaker.muted = prefs.get('muted', '0') === '1';
speaker.onSpeakingChange = (speaking) => els.reply.toggleAttribute('data-speaking', speaking);

const voice = new VoiceInput({
  onListening(listening) {
    els.mic.setAttribute('aria-pressed', String(listening));
    document.body.toggleAttribute('data-listening', listening);
    if (listening) clearVoiceNotice();
    else if (!ui.busy) showTranscript('');
    updateVoiceStatus();
  },
  onTranscript: (text) => showTranscript(text, 'interim'),
  onFinal(text) {
    showTranscript(text, 'final');
    sendCommand(text, 'voice');
  },
  onError: (code) => showVoiceNotice(VOICE_ERRORS[code] ?? VOICE_ERRORS.default),
});
voice.lang = ui.lang;

const canListen = () => voice.supported && window.isSecureContext;

/* ------------------------------------------------------------------ */
/* Commands                                                           */
/* ------------------------------------------------------------------ */

/** Send one command and redraw from the reply. Resolves true on success. */
async function sendCommand(text, source) {
  const phrase = text.trim();
  if (!phrase || ui.busy) return false;

  speaker.cancel();
  if (source !== 'voice') voice.abort();
  if (phrase.length > MAX_COMMAND_CHARS) {
    paintTooLong(phrase);
    return false;
  }
  setBusy(true);
  // Show "thinking" only if the server takes a moment, so quick replies don't flicker.
  ui.thinkingTimer = setTimeout(() => paintThinking(phrase), 180);

  try {
    const result = await api.command(phrase, source);
    clearTimeout(ui.thinkingTimer);
    applyState(result.state, result.highlight);
    paintResult(result);
    speaker.speak(result.reply?.say || result.reply?.text);
    return true;
  } catch (error) {
    clearTimeout(ui.thinkingTimer);
    // 422 means the server could not take this text as a command (in practice: too long).
    if (error.status === 422) paintTooLong(phrase);
    else paintReply({ tone: 'error', heard: phrase, text: `Server se jawab nahi aaya. ${errorText(error)}` });
    return false;
  } finally {
    setBusy(false);
    showTranscript('');
    revealReply();
  }
}

function paintTooLong(phrase) {
  const heard = phrase.length > 140 ? `${phrase.slice(0, 140)}…` : phrase;
  paintReply({ tone: 'warn', heard, text: TOO_LONG.text });
  speaker.speak(TOO_LONG.say);
}

function setBusy(busy) {
  ui.busy = busy;
  document.body.toggleAttribute('data-busy', busy);
  els.reply.setAttribute('aria-busy', String(busy));
  els.sendBtn.setAttribute('aria-disabled', String(busy));
  updateVoiceStatus();
}

async function loadEverything() {
  const [state, config] = await Promise.allSettled([api.state(), api.config()]);
  if (config.status === 'fulfilled') ui.config = config.value;

  if (state.status === 'fulfilled') {
    ui.state = null; // a first paint: nothing flashes as "new"
    ui.activityIds = null;
    applyState(state.value);
    paintWelcome();
  } else {
    paintReply({
      tone: 'error',
      text: `Server se connect nahi ho paaya. ${errorText(state.reason)}`,
      buttons: [{ label: 'Phir try karein', run: loadEverything }],
    });
  }
  renderConfig();
}

async function resetDemo() {
  if (ui.busy) return;
  const ok = window.confirm('Reset the demo? Bills, udhaar and activity go back to the starting data.');
  if (!ok) return;

  speaker.cancel();
  voice.abort();
  setBusy(true);
  try {
    const state = await api.reset();
    ui.state = null;
    ui.activityIds = null;
    applyState(state);
    paintWelcome();
    hidePopover();
  } catch (error) {
    paintReply({ tone: 'error', text: `Reset nahi ho paaya. ${errorText(error)}` });
  } finally {
    setBusy(false);
  }
}

/* ------------------------------------------------------------------ */
/* Reply area                                                         */
/* ------------------------------------------------------------------ */

/** Draw the reply area: what was heard, the answer, and any buttons. */
function paintReply({ tone = 'idle', heard = '', text = '', intent = '', confidence = null, buttons = [], choose = false, link = null }) {
  const { reply } = els;
  reply.dataset.tone = TONES[tone] ? tone : 'ok';

  els.replyHeard.hidden = !heard;
  els.replyHeardText.textContent = heard;
  setLang(els.replyHeardText, heard);

  els.replyIcon.replaceChildren(icon(TONES[tone]?.icon ?? 'check'));
  els.replyText.classList.remove('thinking');
  const label = TONES[tone]?.label;
  els.replyText.replaceChildren(label ? h('span', { class: 'sr-only' }, `${label}: `) : '', text);
  setLang(els.replyText, text);

  const meta = [];
  if (intent) meta.push(h('code', { class: 'intent', title: 'What BolDukaan understood' }, intent));
  if (intent && typeof confidence === 'number') meta.push(confidenceMeter(confidence));
  els.replyMeta.replaceChildren(...meta);
  els.replyMeta.hidden = meta.length === 0;

  // When choosing between people, no option is pushed as the default.
  const controls = buttons.map((action, index) => actionButton(action, index === 0 && !choose));
  const href = link && safeUrl(link.url);
  if (href) {
    // A real link opened by the click itself, so popup blockers leave it alone.
    controls.push(h('a', { class: 'reply-link', href, target: '_blank', rel: 'noopener noreferrer' }, icon('chat'), link.label || 'Open'));
  }
  els.replyActions.replaceChildren(...controls);
  els.replyActions.hidden = controls.length === 0;

  replay(reply, 'is-fresh');
}

function paintResult(result) {
  const pending = ui.state?.pending;
  paintReply({
    tone: result.reply?.tone ?? (result.ok ? 'ok' : 'error'),
    heard: result.heard,
    text: result.reply?.text ?? '',
    intent: result.intent,
    confidence: result.confidence,
    // The reply's own buttons, plus any open question's options not already shown.
    buttons: mergeButtons(result.actions, pending?.options),
    choose: pending?.kind === 'choose',
    link: result.link,
  });
}

function paintThinking(phrase) {
  paintReply({ tone: 'busy', heard: phrase, text: 'Samajh raha hoon' });
  els.replyText.classList.add('thinking');
}

function paintWelcome() {
  const pending = ui.state?.pending;
  if (pending) {
    paintReply({
      tone: 'ask',
      text: pending.prompt,
      buttons: pending.options ?? [],
      choose: pending.kind === 'choose',
    });
    return;
  }
  const owner = (ui.state?.shop?.owner ?? '').split(/\s+/)[0];
  paintReply({ tone: 'idle', text: `Namaste${owner ? ` ${owner} ji` : ''}! Saamaan boliye, bill apne aap banega.` });
}

function mergeButtons(actions = [], options = []) {
  const buttons = [...actions];
  for (const option of options) {
    if (!buttons.some((button) => button.send === option.send)) buttons.push(option);
  }
  return buttons;
}

function actionButton(action, primary) {
  return h(
    'button',
    {
      type: 'button',
      class: primary ? 'action action--primary' : 'action',
      lang: langOf(action.label),
      onclick: () => (action.run ? action.run() : sendCommand(action.send, 'button')),
    },
    action.label,
  );
}

function confidenceMeter(value) {
  const pct = Math.round(Math.min(Math.max(value, 0), 1) * 100);
  const level = pct >= 80 ? 'high' : pct >= 55 ? 'mid' : 'low';
  return h(
    'span',
    { class: 'conf', dataset: { level }, title: 'How sure BolDukaan was about what you meant' },
    h('span', { class: 'conf-bar', 'aria-hidden': 'true' }, h('span', { style: `--v: ${pct}%` })),
    h('span', { class: 'num' }, `${pct}% sure`),
  );
}

/**
 * After a command, bring the reply back into view if the page has scrolled
 * away from it. It lands below the sticky header (see .card scroll-margin-top).
 */
function revealReply() {
  let away;
  if (desktop.matches) {
    // Only when the reply is fully out of sight (e.g. Space pressed while reading
    // the khata), so someone who scrolled a little to see the total isn't pulled back.
    const text = els.replyText.getBoundingClientRect();
    away = text.bottom <= els.topbar.getBoundingClientRect().bottom || text.top >= window.innerHeight;
  } else {
    // Phones: the reply sits at the top of the page, above the bill.
    const top = els.console.getBoundingClientRect().top;
    away = top < 0 || top > window.innerHeight * 0.5;
  }
  if (away) els.console.scrollIntoView({ block: 'start', behavior: scrollBehavior() });
}

/** Scroll `container` (not the page) just enough to show `el`. */
function scrollWithin(container, el) {
  if (container.scrollHeight <= container.clientHeight) return; // nothing to scroll
  const box = container.getBoundingClientRect();
  const row = el.getBoundingClientRect();
  const offset = row.bottom > box.bottom ? row.bottom - box.bottom : row.top < box.top ? row.top - box.top : 0;
  if (offset) container.scrollBy({ top: offset, behavior: scrollBehavior() });
}

/* ------------------------------------------------------------------ */
/* Voice                                                              */
/* ------------------------------------------------------------------ */

function startListening() {
  if (!canListen()) {
    showVoiceNotice(voice.supported ? STATUS.insecure : STATUS.noVoice);
    els.input.focus();
    return;
  }
  if (ui.busy || voice.active) return;
  speaker.cancel(); // never listen to our own voice
  showTranscript('');
  voice.lang = ui.lang;
  voice.start();
}

function toggleListening() {
  if (voice.active) voice.stop();
  else startListening();
}

function showTranscript(text, state = 'final') {
  els.transcript.textContent = text;
  els.transcript.dataset.state = state;
  setLang(els.transcript, text);
}

function updateVoiceStatus() {
  if (ui.noticeTimer) return; // a voice error is still showing
  let text;
  let tone = 'idle';
  if (!voice.supported) [text, tone] = [STATUS.noVoice, 'warn'];
  else if (!window.isSecureContext) [text, tone] = [STATUS.insecure, 'warn'];
  else if (voice.listening) [text, tone] = [STATUS.listening, 'listening'];
  else if (ui.busy) text = STATUS.thinking;
  else if (ui.state?.pending) text = STATUS.pending;
  else text = finePointer.matches ? STATUS.idle : STATUS.idleTouch;

  els.voiceStatus.textContent = text;
  els.voiceStatus.dataset.tone = tone;
}

function showVoiceNotice(message) {
  clearTimeout(ui.noticeTimer);
  els.voiceStatus.textContent = message;
  els.voiceStatus.dataset.tone = 'warn';
  ui.noticeTimer = setTimeout(() => {
    ui.noticeTimer = 0;
    updateVoiceStatus();
  }, 6000);
}

function clearVoiceNotice() {
  clearTimeout(ui.noticeTimer);
  ui.noticeTimer = 0;
}

function setLanguage(lang) {
  ui.lang = lang;
  prefs.set('lang', lang);
  for (const button of els.langButtons) {
    button.setAttribute('aria-pressed', String(button.dataset.lang === lang));
  }
  voice.abort(); // the next tap listens in the new language
}

function setMuted(muted) {
  speaker.muted = muted;
  if (muted) speaker.cancel();
  prefs.set('muted', muted ? '1' : '0');
  const label = muted ? 'Unmute spoken replies' : 'Mute spoken replies';
  els.muteBtn.setAttribute('aria-pressed', String(muted));
  els.muteBtn.setAttribute('aria-label', label);
  els.muteBtn.title = label;
}

/* ------------------------------------------------------------------ */
/* Panels, all drawn from State                                       */
/* ------------------------------------------------------------------ */

function applyState(state, highlight = null) {
  if (!state) return;
  const firstPaint = !ui.state;
  ui.state = state;

  renderShop(state.shop);
  renderBill(state.bill, highlight, firstPaint, Boolean(state.pending));
  renderToday(state.today, highlight?.type === 'today', firstPaint);
  renderKhata(state.khata, highlight?.type === 'customer' ? highlight.id : null);
  renderLowStock(state.low_stock);
  renderActivity(state.activity);
  updateVoiceStatus();
}

function renderShop(shop) {
  if (!shop?.name) return;
  els.shopName.textContent = shop.name;
  document.title = `BolDukaan · ${shop.name}`;
}

function renderBill(bill, highlight, firstPaint, asking) {
  const items = bill?.items ?? [];
  const focusId = highlight?.type === 'bill' ? highlight.id : undefined;
  let newest = null;

  const rows = items.map((item) => {
    const isNew = !firstPaint && (!ui.billIds.has(item.id) || item.id === focusId);
    const row = h(
      'li',
      { class: isNew ? 'bill-row is-new' : 'bill-row' },
      h('span', { class: 'bill-qty num' }, item.qty_label),
      h(
        'span',
        { class: 'bill-name' },
        h('span', { class: 'bill-name-en' }, item.name),
        item.name_hi && item.name_hi !== item.name ? h('span', { class: 'bill-name-hi', lang: 'hi' }, item.name_hi) : null,
        h('span', { class: 'bill-rate num' }, `${formatMoney(item.unit_price)} / ${item.unit}`),
      ),
      h('span', { class: 'bill-amount num' }, formatMoney(item.line_total)),
    );
    if (isNew) newest = row;
    return row;
  });

  els.billItems.replaceChildren(...rows);
  ui.billIds = new Set(items.map((item) => item.id));
  els.billEmpty.hidden = items.length > 0;
  // The "what to say next" hint steps aside while a question is waiting for an answer.
  els.billHint.hidden = items.length === 0 || asking;
  els.billCount.textContent = countLabel(bill?.count ?? items.length, 'item');

  if (setMoney(els.billTotal, bill?.total) && !firstPaint) replay(els.billTotal, 'is-bump');
  // On the tall desktop layout the bill list scrolls by itself; keep the new
  // row in sight there without ever moving the page.
  if (newest) scrollWithin(els.billItems, newest);
}

function renderToday(today, flashAll, firstPaint) {
  if (!today) return;
  els.todayBills.textContent = countLabel(today.bills_count ?? 0, 'bill');
  const tiles = [
    [els.todaySales, today.sales_total],
    [els.todayCash, today.cash_total],
    [els.todayUdhaar, today.udhaar_given],
    [els.todayCollected, today.collected],
  ];
  for (const [el, value] of tiles) {
    const changed = setMoney(el, value);
    if (!firstPaint && (changed || flashAll)) replay(el.parentElement, 'is-flash');
  }
}

function renderKhata(khata, focusId) {
  const customers = khata?.customers ?? [];
  setMoney(els.khataTotal, khata?.total_outstanding);

  // A highlighted row glows where it is; the page is not scrolled to it,
  // so the reply the shopkeeper is reading stays put.
  const items = customers.map((customer) => {
    const row = h(
      'button',
      {
        type: 'button',
        class: customer.id === focusId ? 'khata-row is-highlight' : 'khata-row',
        title: `Open ${customer.name}'s khata`,
        onclick: () => openCustomer(customer.id),
      },
      h('span', { class: 'avatar', 'aria-hidden': 'true' }, initials(customer.name)),
      h(
        'span',
        { class: 'khata-who' },
        h('span', { class: 'khata-name' }, customer.name),
        customer.name_hi && customer.name_hi !== customer.name ? h('span', { class: 'khata-name-hi', lang: 'hi' }, customer.name_hi) : null,
      ),
      daysChip(customer.days_since),
      h('span', { class: 'khata-amount num' }, formatMoney(customer.balance)),
    );
    return h('li', {}, row);
  });

  els.khataList.replaceChildren(...items);
  els.khataEmpty.hidden = customers.length > 0;
}

/** "aaj" / "3 din", warming in colour as a debt gets older. */
function daysChip(days) {
  if (days == null) return h('span', { class: 'days', 'aria-hidden': 'true' }, '—');
  const age = days >= 15 ? 'stale' : days >= 7 ? 'old' : 'fresh';
  const label = days <= 0 ? 'aaj' : `${days} din`;
  const title = days <= 0 ? 'Last activity today' : `Last activity ${days} day${days === 1 ? '' : 's'} ago`;
  return h('span', { class: 'days', dataset: { age }, title }, label);
}

function renderLowStock(products = []) {
  els.stock.hidden = products.length === 0;
  els.stockList.replaceChildren(
    ...products.map((product) => {
      const ratio = product.reorder_level > 0 ? Math.min(product.stock / product.reorder_level, 1) : 0;
      return h(
        'li',
        { class: 'stock-row' },
        h('span', { class: 'stock-name' }, product.name),
        h('span', { class: 'stock-left num' }, `${formatQty(product.stock)} ${product.unit} bacha · min ${formatQty(product.reorder_level)}`),
        h('span', { class: 'stock-bar', 'aria-hidden': 'true' }, h('span', { style: `--v: ${Math.round(ratio * 100)}%` })),
      );
    }),
  );
}

function renderActivity(rows = []) {
  const seen = ui.activityIds;
  els.activityList.replaceChildren(
    ...rows.map((row) => {
      const isNew = seen !== null && !seen.has(row.id);
      const pct = Math.round(Math.min(Math.max(Number(row.confidence) || 0, 0), 1) * 100);
      return h(
        'li',
        { class: `act act--${row.status}${isNew ? ' is-new' : ''}` },
        h('span', { class: 'act-dot', 'aria-hidden': 'true' }),
        h(
          'div',
          { class: 'act-body' },
          h(
            'div',
            { class: 'act-head' },
            h('p', { class: 'act-heard', lang: langOf(row.heard) }, h('q', {}, row.heard)),
            h('time', { class: 'act-time', datetime: row.at }, formatWhen(row.at)),
          ),
          h(
            'p',
            { class: 'act-flow' },
            icon('arrow', 'icon act-arrow'),
            h('code', { class: 'intent' }, row.intent),
            h('span', { class: 'num' }, `${pct}%`),
            h('span', { class: 'sr-only' }, ACTIVITY_STATUS[row.status] ?? row.status),
          ),
          h('p', { class: 'act-reply' }, row.reply),
        ),
      );
    }),
  );
  ui.activityIds = new Set(rows.map((row) => row.id));
  els.activityEmpty.hidden = rows.length > 0;
}

/* ------------------------------------------------------------------ */
/* Customer drawer                                                    */
/* ------------------------------------------------------------------ */

async function openCustomer(id) {
  const request = ++ui.drawerRequest;
  const known = ui.state?.khata?.customers?.find((customer) => customer.id === id);
  renderDrawerHead(known ?? { name: 'Khata' });
  els.drawerBody.replaceChildren(h('p', { class: 'drawer-status' }, 'Khata khul raha hai…'));
  if (!els.drawer.open) els.drawer.showModal();

  try {
    const detail = await api.customer(id);
    if (request === ui.drawerRequest) renderCustomer(detail);
  } catch (error) {
    if (request === ui.drawerRequest) {
      els.drawerBody.replaceChildren(h('p', { class: 'drawer-status' }, `Khata nahi khul paaya. ${errorText(error)}`));
    }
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

  const balance = Number(customer.balance) || 0;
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
      customer.phone ? h('a', { href: `tel:${customer.phone}` }, customer.phone) : h('span', {}, 'No phone saved'),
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
          const amount = type.sign ? `${type.sign}${formatMoney(Math.abs(entry.amount))}` : formatMoney(entry.amount);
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
              h('span', { class: 'entry-balance num' }, `Baaki ${formatMoney(entry.running_balance)}`),
            ),
          );
        }),
      )
    : h('p', { class: 'drawer-status' }, 'Is khaate mein abhi koi entry nahi.');

  els.drawerBody.replaceChildren(summary, h('h3', { class: 'entries-title' }, 'Hisaab'), list);
}

/* ------------------------------------------------------------------ */
/* Settings popover                                                   */
/* ------------------------------------------------------------------ */

const popoverSupported = Object.prototype.hasOwnProperty.call(HTMLElement.prototype, 'popover');

function isPopoverOpen() {
  return popoverSupported ? els.infoPop.matches(':popover-open') : !els.infoPop.hidden;
}

function hidePopover() {
  if (popoverSupported) els.infoPop.hidePopover();
  else els.infoPop.hidden = true;
}

function renderConfig() {
  const config = ui.config;
  const rows = [];
  if (config) {
    rows.push(['Shop', config.shop_name]);
    rows.push(['Speech', config.speech?.browser ? 'browser (free)' : 'off']);
    rows.push(['AI fallback', config.ai_fallback_key_set ? 'on' : 'not set — built-in parser']);
  } else {
    rows.push(['Server', 'not reachable']);
  }
  rows.push(['Mic here', !voice.supported ? 'not in this browser' : window.isSecureContext ? 'ready' : 'needs localhost or https']);
  rows.push(['Hindi voice', speaker.supported ? speaker.voiceName ?? 'browser default' : 'not available']);
  if (config?.version) rows.push(['Version', config.version]);

  els.configList.replaceChildren(...rows.flatMap(([term, value]) => [h('dt', {}, term), h('dd', {}, value)]));
}

/* ------------------------------------------------------------------ */
/* Wiring                                                             */
/* ------------------------------------------------------------------ */

const HOLD_MS = 350; // holding Space longer than this means push-to-talk
let spaceDownAt = 0;

/** Space talks unless the user is typing or a panel is open. */
function isSpaceToTalk(event) {
  if (event.code !== 'Space' || event.ctrlKey || event.metaKey || event.altKey) return false;
  if (event.target.closest?.('input, textarea, select, [contenteditable]')) return false;
  return !els.drawer.open && !isPopoverOpen();
}

function wire() {
  els.chips.replaceChildren(
    ...EXAMPLES.map((phrase) =>
      h('li', {}, h('button', { type: 'button', class: 'chip', lang: langOf(phrase), onclick: () => sendCommand(phrase, 'chip') }, phrase)),
    ),
  );

  els.composer.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = els.input.value.trim();
    if (!text || ui.busy) return;
    els.input.value = '';
    const sent = await sendCommand(text, 'text');
    if (!sent && !els.input.value) els.input.value = text; // keep it for a retry
  });

  if (!canListen()) els.mic.setAttribute('aria-disabled', 'true');
  els.mic.addEventListener('click', toggleListening);

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && voice.active) {
      voice.abort();
      return;
    }
    if (!isSpaceToTalk(event)) return;
    event.preventDefault(); // keep Space from pressing a focused button or scrolling
    if (event.repeat) return;
    if (voice.active) {
      voice.stop(); // a second press ends the phrase
      spaceDownAt = 0;
      return;
    }
    spaceDownAt = performance.now();
    startListening();
  });

  document.addEventListener('keyup', (event) => {
    if (!isSpaceToTalk(event)) return;
    event.preventDefault();
    // Held down: letting go ends the phrase. A quick tap keeps listening until a pause.
    if (spaceDownAt && performance.now() - spaceDownAt >= HOLD_MS) voice.stop();
    spaceDownAt = 0;
  });

  for (const button of els.langButtons) {
    button.addEventListener('click', () => setLanguage(button.dataset.lang));
  }
  setLanguage(ui.lang);

  els.muteBtn.addEventListener('click', () => setMuted(!speaker.muted));
  setMuted(speaker.muted);

  if (popoverSupported) {
    els.infoPop.addEventListener('toggle', (event) => {
      if (event.newState === 'open') renderConfig();
    });
  } else {
    els.infoPop.hidden = true;
    els.infoBtn.addEventListener('click', () => {
      els.infoPop.hidden = !els.infoPop.hidden;
      if (!els.infoPop.hidden) renderConfig();
    });
  }
  els.resetBtn.addEventListener('click', resetDemo);

  els.drawerClose.addEventListener('click', () => els.drawer.close());
  els.drawer.addEventListener('click', (event) => {
    if (event.target === els.drawer) els.drawer.close(); // a click on the backdrop
  });

  // The phone dock floats over the page; pad the page so nothing hides under it.
  new ResizeObserver(([entry]) => {
    const height = entry.borderBoxSize?.[0]?.blockSize ?? entry.target.offsetHeight;
    document.documentElement.style.setProperty('--dock-h', `${Math.ceil(height)}px`);
  }).observe(els.dock);

  // Coming back to the tab: pick up anything that changed meanwhile.
  document.addEventListener('visibilitychange', async () => {
    if (document.visibilityState !== 'visible' || !ui.state || ui.busy) return;
    try {
      applyState(await api.state());
    } catch {
      /* keep what is on screen */
    }
  });

  finePointer.addEventListener?.('change', updateVoiceStatus);
}

wire();
paintWelcome();
updateVoiceStatus();
loadEverything();
