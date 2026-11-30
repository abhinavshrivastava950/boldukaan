import { api, endpoints, post } from './api.js';
import { renderOpenBills, applyMemoEvents, showClosedMemo } from './bill.js';
import './bill-cards.js';
import { renderCounter } from './counter.js';
import { mountTour } from './features/tour.js';
import { clearCustomerDrawer, openCustomer, refreshCustomerDrawer, renderKhata, wireKhata } from './khata.js';
import { renderCard } from './registry.js';
import { createScreen } from './screen.js';
import { updateSalesChart } from './sales-chart.js';
import { renderTodayPayments } from './today.js';
import { createShopControls } from './shops.js';
import { prefs, ui } from './state.js';
import { $, errorText, h, icon, langOf, replay, safeUrl, setLang, spokenAliases } from './ui.js';
import { mountVoice, Speaker } from './voice/index.js';
import { createOfflineCommands, newRequestId, registerOfflineShell } from './voice/offline.js';
import { createOfflineStateCache, offlineStateKey } from './voice/offline-state.js';
import { mountSharedCommand } from './voice/share.js';
import { mountReplySheet } from './voice/reply-sheet.js';
import { mountSetup } from './voice/setup.js';
import { createVoiceRouter } from './voice/router.js';
import './features/index.js';

const STATUS = {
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

const deepLink = (() => {
  const url = new URL(window.location.href);
  const say = url.searchParams.get('say')?.trim() ?? '';
  const view = url.searchParams.get('view')?.trim() ?? '';
  const language = url.searchParams.get('lang')?.trim() ?? '';
  if (say || view) window.history.replaceState(window.history.state, '', `${url.pathname}${url.hash}`);
  return { say, view, language };
})();
let deepLinkHandled = false;

const els = {
  shopName: $('#shop-name'),
  shopMode: $('#shop-mode'),
  shopPicker: $('#shop-picker'),
  demoShopBanner: $('#demo-shop-banner'),
  demoFreshness: $('#demo-freshness'),
  demoRefreshBtn: $('#demo-refresh-btn'),
  createShopBtn: $('#create-shop-btn'),
  muteBtn: $('#mute-btn'),
  infoBtn: $('#info-btn'),
  infoPop: $('#info-pop'),
  configList: $('#config-list'),
  resetBtn: $('#reset-btn'),

  reply: $('#reply'),
  replyHeard: $('#reply-heard'),
  replyHeardText: $('#reply-heard-text'),
  replyIcon: $('#reply-icon'),
  replyText: $('#reply-text'),
  replyMeta: $('#reply-meta'),
  replyCard: $('#reply-card'),
  replyActions: $('#reply-actions'),

  dock: $('#dock'),
  mic: $('#mic'),
  voiceStatus: $('#voice-status'),
  transcript: $('#voice-transcript'),
  composer: $('#composer'),
  input: $('#cmd-input'),
  sendBtn: $('#send-btn'),
  chips: $('#chips'),
  toast: $('#shell-toast'),
};

let thinkingTimer = 0;
let noticeTimer = 0;
let toastTimer = 0;
let settingsCard;
const offlineCache = createOfflineStateCache();
let offlineReads = null;
let reconnectTimer = 0;
let reconnecting = false;
const readState = () => endpoints.state(AbortSignal.timeout(4500));
const unreachable = error => !navigator.onLine || error instanceof TypeError
  || error?.name === 'TimeoutError' || error?.status >= 500;

const speaker = new Speaker();
speaker.muted = prefs.get('muted', '0') === '1';
speaker.onSpeakingChange = (speaking) => els.reply.toggleAttribute('data-speaking', speaking);
const replySheet = mountReplySheet($('#reply-sheet'));

export const ctx = {
  send: sendCommand,
  readBack,
  reviewUpi: (text) => sendCommand(text, { source: 'share', bulkUpi: true }),
  api,
  speak: (say) => speaker.speak(say),
  navigate: (id) => screen.navigate(id),
  toast,
  state: () => offlineReads ? null : ui.state,
  offline: () => offlineReads,
};
const screen = createScreen(ctx, renderSettings);
const judgeTour = mountTour($('#judge-tour'), {
  send: ctx.send,
  state: ctx.state,
  reset: () => resetDemo({ forTour: true }),
  dismissReply: () => replySheet.close(false),
});
const shopControls = createShopControls(changeShop, toast);
new MutationObserver(syncShopMode).observe(els.shopPicker, { attributes: true, attributeFilter: ['hidden'] });
const setupDialog = $('#first-run-assistant');
const voice = mountVoice({ ...ctx, busy: () => ui.busy, route: (...args) => routeVoice(...args),
  commandField: () => els.input, suspended: () => setupDialog.open }, {
  speaker,
  language: prefs.get('voice.language', ui.lang),
  canUseSpace: () => !document.querySelector('dialog[open]') && !isPopoverOpen(),
  onListening(listening) {
    els.mic.setAttribute('aria-pressed', String(listening));
    els.mic.dataset.say = listening ? 'माइक बंद करें|mic band karein|stop microphone'
      : 'माइक चालू करें|mic chalu karein|speak a command|start microphone';
    document.body.toggleAttribute('data-listening', listening);
    if (listening) clearVoiceNotice();
    else if (!ui.busy) showTranscript('');
    updateVoiceStatus();
  },
  onTranscript: showTranscript,
  onError: (code) => showVoiceNotice(VOICE_ERRORS[code] ?? VOICE_ERRORS.default),
  onModeChange() {
    clearVoiceNotice();
    updateVoiceStatus();
  },
});
const voiceRoot = $('#voice-root');
const offline = createOfflineCommands({
  root: $('#view-root'),
  prefs,
  busy: () => ui.busy || setupDialog.open,
  async refreshState() {
    const state = await readState();
    if (!ui.busy) {
      const previousPending = ui.state?.pending;
      applyState(state);
      if (state.pending && JSON.stringify(state.pending) !== JSON.stringify(previousPending)) paintWelcome();
    }
    return state;
  },
  replay: ({ text, ...options }) => sendCommand(text, { ...options, replay: true }),
});
const setup = mountSetup(setupDialog, {
  prefs, voice, newId: newRequestId,
  pause() {
    voice.abort();
    speaker.cancel();
    replySheet.close(false);
  },
  create: (names, key) => changeShop('/api/shops', names, 'Nayi shop nahi bani.', { key, allowReload: false }),
  async demo() {
    const { shops } = await api('/api/shops', { cache: 'no-store' });
    const demoShop = shops.find(({ is_demo }) => is_demo);
    return demoShop && await changeShop(`/api/shops/${demoShop.id}/select`, undefined,
      'Demo dukaan nahi khuli.', { allowReload: false });
  },
  onComplete({ demo, upi, tryClose }) {
    voice.dismissIntro();
    if (tryClose && demo) {
      void resetDemo({ forTour: true }).then(async (state) => {
        if (state) { screen.navigate('galla'); await sendCommand('close today', { source: 'button' }); runDeepLink(); }
      });
    } else if (demo) judgeTour.open();
    if (upi) void ctx.send(`Mera UPI ID ${upi} hai`, { source: 'button' });
    if (!tryClose) void offline.run().then(runDeepLink);
  },
});
let reviewDraft;
const routeVoice = createVoiceRouter({
  send: ctx.send,
  state: ctx.state,
  busy: () => ui.busy,
  offline: ctx.offline,
  reviewDraft: () => reviewDraft?.shop === ui.state?.shop?.id
    && reviewDraft?.prompt === ui.state?.pending?.prompt ? reviewDraft : null,
  notice(text) {
    showVoiceNotice(text);
    voice.announce(text);
  },
});

/** Send one command and redraw from the reply. Resolves true on success (liveResult/replay: the server reply). */
async function sendCommand(text, { source = 'text', language = voice.language, id, pendingId, replay = false, bulkUpi = false, liveResult = false } = {}) {
  const phrase = text.trim();
  if (!phrase || ui.busy || setupDialog.open) return false;
  const canQueue = !bulkUpi && !replay && !liveResult && offline.canQueue(source);
  if (offlineReads && !canQueue) return false;

  speaker.cancel();
  if (source !== 'voice') voice.pause();
  if (bulkUpi && phrase.length > 32000) {
    toast('Ek baar mein 32,000 characters tak UPI messages daliye.', 'warn');
    return false;
  }
  if (!bulkUpi && phrase.length > MAX_COMMAND_CHARS) {
    paintTooLong(phrase);
    return false;
  }
  const heard = bulkUpi ? 'UPI messages' : phrase;
  setBusy(true);
  // Show "thinking" only if the server takes a moment, so quick replies don't flicker.
  thinkingTimer = setTimeout(() => paintThinking(heard), 180);
  const command = { text: phrase, source, language, id: id ?? newRequestId(), pendingId };
  const transmit = () => bulkUpi ? api('/api/upi/bulk', {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': command.id },
    body: JSON.stringify({ text: phrase }),
  }) : endpoints.command(phrase, command);
  try {
    if (canQueue && (offlineReads || !navigator.onLine)) {
      showOfflineReads();
      return await saveOffline(command);
    }
    let result;
    try {
      result = replay ? await transmit() : await offline.send(transmit);
    } catch (error) {
      if (canQueue && unreachable(error)) {
        showOfflineReads();
        return await saveOffline(command);
      }
      throw error;
    }
    clearTimeout(thinkingTimer);
    showCommandResult(bulkUpi ? { ...result, heard } : result, source);
    return replay || liveResult ? result : true;
  } catch (error) {
    clearTimeout(thinkingTimer);
    if (replay) throw error;
    // 422 means the server could not take this text as a command (in practice: too long).
    if (error.status === 422 && !bulkUpi) paintTooLong(phrase);
    else paintReply({ tone: 'error', heard, text: `Server se jawab nahi aaya. ${errorText(error)}` });
    return false;
  } finally {
    setBusy(false);
    if (!replay) void offline.run();
    showTranscript('');
  }
}

function runDeepLink() {
  if (deepLinkHandled || !ui.state || offlineReads || setup.required) return;
  deepLinkHandled = true;
  if (deepLink.view) screen.navigate(deepLink.view);
  if (deepLink.say) {
    const language = /^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$/i.test(deepLink.language) ? deepLink.language : voice.language;
    void sendCommand(deepLink.say, { source: 'link', language, liveResult: true });
  }
}

function showCommandResult(result, source) {
  const highlight = result.reply?.highlight ?? result.highlight;
  applyState(result.state, highlight);
  if (result.ok && result.reply?.navigate === 'tour') {
    screen.navigate('counter');
    judgeTour.open();
  } else if (result.ok && result.reply?.navigate) screen.navigate(result.reply.navigate);
  if (result.ok && result.reply?.navigate === 'khata' && highlight?.type === 'customer') {
    void openCustomer(highlight.id, ctx);
  }
  if (result.ok && result.status === 'done') applyMemoEvents(result.events);
  paintResult(result, source);
  const reply = result.reply;
  const asked = result.status === 'asked' && Boolean(result.state?.pending);
  reviewDraft = asked && result.state.pending.kind === 'confirm'
    ? { shop: result.state.shop.id, prompt: result.state.pending.prompt, intent: result.intent, heard: result.heard ?? '' }
    : null;
  const choices = voice.earsActive && asked ? (reply?.actions ?? result.actions ?? []).map(({ label }) => label) : [];
  voice.presentReply([reply?.text, ...choices].filter(Boolean).join(' · '), asked,
    { undoable: result.status === 'done' && result.undo_available === true });
  if (result.status === 'asked' && !voice.earsActive) replySheet.open({ focus: true });
  speaker.speak([reply?.say || reply?.text, ...choices].filter(Boolean).join('. '));
}

async function readBack(path, body) {
  if (offlineReads) throw new Error('Reconnect to the shop before changing records.');
  if (ui.busy) throw new Error('Finish the current command, then try again.');
  setBusy(true);
  speaker.cancel();
  voice.pause();
  try {
    const result = await offline.send(() => api(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }));
    showCommandResult(result, 'button');
    return result;
  } finally {
    setBusy(false);
  }
}

async function saveOffline(command) {
  clearTimeout(thinkingTimer);
  try {
    const storage = await offline.add(command);
    paintReply({
      tone: 'warn', heard: command.text, source: command.source,
      text: storage === 'device' ? 'Queued on this device. BolDukaan will send it when the shop reconnects.'
        : 'Queued for this session. Keep this page open until the shop reconnects.',
    });
    return true;
  } catch (error) {
    paintReply({ tone: 'error', heard: command.text, text: `Could not save this command. ${errorText(error)}` });
    return false;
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
  $('#open-bills').setAttribute('aria-busy', String(busy));
  updateVoiceStatus();
  if (!busy) voice.onIdle();
}

async function changeBill(path) {
  if (ui.busy || offlineReads) return;
  speaker.cancel();
  voice.abort();
  setBusy(true);
  try {
    applyState(await post(path));
    paintWelcome();
  } catch (error) {
    toast(`Bill nahi badla. ${errorText(error)}`, 'error');
  } finally {
    setBusy(false);
  }
}

function selectBill(id) {
  changeBill(`/api/bills/${encodeURIComponent(id)}/activate`);
}

function createBill() {
  changeBill('/api/bills');
}

async function changeShop(path, body, failureMessage, { key, allowReload = true } = {}) {
  if (ui.busy || offlineReads) return false;
  speaker.cancel();
  voice.abort();
  setBusy(true);
  let reload = false;
  try {
    let saved = false;
    try {
      const result = await post(path, body, { key });
      saved = result?.ok !== false;
      if (result?.shop) {
        offlineCache.save(result);
        offline.rememberShop(result, true);
      }
    } catch (error) {
      if (error.status && error.status < 500) {
        toast(failureMessage, 'error');
        return false;
      }
      // A lost response can still have changed the current shop or lock.
    }

    try {
      const state = await readState();
      if (!state?.shop) throw new Error('Missing shop state');
      offline.rememberShop(state, true);
      applyState(state);
      paintWelcome();
    } catch {
      if (!allowReload) return false;
      reload = true;
      window.location.reload();
      return false;
    }

    if (path === '/api/shops' || path.endsWith('/select')) {
      shopControls.refresh();
      screen.navigate('counter');
    }
    if (!saved) toast(failureMessage, 'error');
    return saved;
  } finally {
    if (!reload) {
      setBusy(false);
      void offline.run();
    }
  }
}

function applyConfig(config) {
  ui.config = config;
  voice.setLanguages(config.languages);
  setup.setLanguages(config.languages);
}

async function loadEverything() {
  if (!navigator.onLine) {
    showOfflineReads();
    return;
  }
  const previousState = ui.state;
  screen.setLoadFailed(false);
  const [state, config] = await Promise.allSettled([readState(), endpoints.config(AbortSignal.timeout(4500))]);
  if (config.status === 'fulfilled') {
    applyConfig(config.value);
  }

  if (ui.busy || ui.state !== previousState) {
    renderConfig();
    return;
  }

  if (state.status === 'fulfilled') {
    ui.state = null; // a first paint: nothing flashes as "new"
    offline.rememberShop(state.value, true);
    applyState(state.value);
    paintWelcome();
    shopControls.refresh();
  } else if (unreachable(state.reason)) {
    showOfflineReads();
  } else {
    screen.setLoadFailed(true);
    paintReply({
      tone: 'error',
      text: `Server se connect nahi ho paaya. ${errorText(state.reason)}`,
      buttons: [{ label: 'Phir try karein', run: loadEverything }],
    });
  }
  renderConfig();
}

function showOfflineReads() {
  const previous = offlineReads;
  const snapshot = offlineCache.read(prefs.get('voice.offlineShop', null));
  offlineReads = { snapshot };
  if (!previous) {
    clearCustomerDrawer();
    hidePopover();
    replySheet.close(false);
    paintReply({ tone: 'idle', text: '' });
    reviewDraft = null;
    els.demoShopBanner.inert = true;
    els.shopPicker.disabled = true;
    els.resetBtn.disabled = true;
  }
  if (!previous || previous.snapshot !== snapshot) {
    offline.setDisconnected(true, snapshot);
    screen.render();
  }
  scheduleReconnect();
}

function scheduleReconnect() {
  if (offlineReads && navigator.onLine && !document.hidden && !reconnectTimer) {
    reconnectTimer = setTimeout(() => {
      reconnectTimer = 0;
      void reconnect();
    }, 3000);
  }
}

async function reconnect() {
  if (reconnecting || setup.required || !navigator.onLine) return;
  if (ui.busy) { scheduleReconnect(); return; }
  reconnecting = true;
  try {
    await loadEverything();
    if (!offlineReads) await offline.run();
    runDeepLink();
  } finally {
    reconnecting = false;
    scheduleReconnect();
  }
}

async function resetDemo({ forTour = false } = {}) {
  if (ui.busy || offlineReads || !canResetDemo(ui.state?.shop)) return false;
  if (!forTour && !window.confirm('Reset the demo? Bills, udhaar and activity go back to the starting data.')) return false;

  speaker.cancel();
  voice.abort();
  setBusy(true);
  try {
    const state = forTour ? await post('/api/reset?mode=no_bills') : await endpoints.reset();
    ui.state = null;
    if (!forTour) judgeTour.clear();
    applyState(state);
    paintWelcome();
    hidePopover();
    return state;
  } catch (error) {
    paintReply({ tone: 'error', text: `Reset nahi ho paaya. ${errorText(error)}` });
    return false;
  } finally {
    setBusy(false);
  }
}

/* ------------------------------------------------------------------ */
/* Reply area                                                         */
/* ------------------------------------------------------------------ */

/** Draw the reply area: what was heard, the answer, and any buttons. */
function paintReply({ tone = 'idle', heard = '', filtered = [], text = '', intent = '', confidence = null, buttons = [], choose = false, link = null, card = null, source, presentBar = true }) {
  const { reply } = els;
  reply.dataset.tone = TONES[tone] ? tone : 'ok';
  reply.dataset.source = source ?? '';

  els.replyHeard.hidden = !heard;
  const transcript = [];
  let offset = 0;
  for (const fragment of filtered) {
    const start = heard.indexOf(fragment, offset);
    if (start < 0) continue;
    transcript.push(heard.slice(offset, start), h('s', { title: 'Counter baat-cheet' }, fragment));
    offset = start + fragment.length;
  }
  els.replyHeardText.replaceChildren(...transcript, heard.slice(offset));
  setLang(els.replyHeardText, heard);

  els.replyIcon.replaceChildren(icon(TONES[tone]?.icon ?? 'check'));
  els.replyText.classList.remove('thinking');
  const label = TONES[tone]?.label;
  els.replyText.replaceChildren(label ? h('span', { class: 'sr-only' }, `${label}: `) : '', text);
  setLang(els.replyText, text);
  let cardNode;
  try {
    cardNode = renderCard(card, ctx);
  } catch (error) {
    console.error(`Could not render reply card ${card?.type}`, error);
  }
  const hasCard = cardNode instanceof HTMLElement;
  // Cards show structured details. Preserve the engine's confirmation and warnings.
  const keepReadback = tone === 'ask' || tone === 'warn' || tone === 'error';
  reply.toggleAttribute('data-readback', hasCard && keepReadback);
  els.replyText.classList.toggle('sr-only', hasCard && !keepReadback);
  els.replyCard.replaceChildren(...(hasCard ? [cardNode] : []));
  els.replyCard.hidden = !hasCard;

  const meta = [];
  if (source === 'flow') meta.push(h('span', { class: 'pill voice-flow-chip' }, 'Wispr Flow dictation'));
  if (intent) meta.push(h('code', { class: 'intent', title: 'What BolDukaan understood' }, intent));
  if (intent && typeof confidence === 'number') meta.push(confidenceMeter(confidence));
  els.replyMeta.replaceChildren(...meta);
  els.replyMeta.hidden = meta.length === 0;

  // When choosing between people, no option is pushed as the default.
  const controls = buttons.map((action, index) =>
    actionButton(action, index === 0 && !choose, choose ? index : null, card?.type === 'galla.close_review'));
  const href = link && safeUrl(link.url);
  if (href) {
    // A real link opened by the click itself, so popup blockers leave it alone.
    controls.push(h('a', { class: 'reply-link', href, target: '_blank', rel: 'noopener noreferrer',
      'data-say': spokenAliases(link.label, 'जवाब का लिंक खोलें', 'jawab ka link kholein', 'open reply link'),
    }, icon('chat'), link.label || 'Open'));
  }
  els.replyActions.replaceChildren(...controls);
  els.replyActions.hidden = controls.length === 0;

  replay(reply, 'is-fresh');
  const barAvailable = voice.barAvailable ?? Boolean($('#voice-bar'));
  const needsSheet = hasCard || controls.length > 0 || tone === 'ask';
  if (barAvailable && !needsSheet) {
    replySheet.close(false);
    if (presentBar && tone !== 'idle' && tone !== 'busy') voice.presentReply(text, false);
  } else if (tone === 'idle') replySheet.close(false);
  else replySheet.open({ raise: tone !== 'busy' });
}

function paintResult(result, source) {
  const pending = result.intent === 'stale_confirmation' ? null : ui.state?.pending;
  paintReply({
    source,
    tone: result.reply?.tone ?? (result.ok ? 'ok' : 'error'),
    heard: result.heard,
    filtered: result.filtered,
    text: result.reply?.text ?? '',
    intent: result.intent,
    confidence: result.confidence,
    // The reply's own buttons, plus any open question's options not already shown.
    buttons: mergeButtons(result.reply?.actions ?? result.actions, pending?.options),
    choose: pending?.kind === 'choose',
    link: result.reply?.link ?? result.link,
    card: result.reply?.card ?? result.card,
    presentBar: false,
  });
}

function paintThinking(phrase) {
  paintReply({ tone: 'busy', heard: phrase, text: 'Samajh raha hoon' });
  els.replyText.classList.add('thinking');
}

function paintWelcome() {
  const pending = ui.state?.shop?.locked ? null : ui.state?.pending;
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
  paintReply({ tone: 'idle', text: `Namaste${owner ? ` ${owner} ji` : ''}! Udhaar, jama ya aaj ka hisaab boliye.` });
}

function mergeButtons(actions = [], options = []) {
  const buttons = [...actions];
  for (const option of options) {
    if (!buttons.some((button) => button.send === option.send)) buttons.push(option);
  }
  return buttons;
}

const REPLY_SAY = new Map([
  ['haan', ['हाँ', 'haan', 'yes', 'confirm']],
  ['nahi', ['नहीं', 'nahi', 'no', 'decline']],
  ['galat ho gaya', ['गलत हो गया', 'galat ho gaya', 'undo']],
]);
const CHOICE_SAY = [
  ['पहला वाला', 'pehla wala', 'first option'],
  ['दूसरा वाला', 'doosra wala', 'second option'],
  ['तीसरा वाला', 'teesra wala', 'third option'],
];

function actionButton(action, primary, choice, closeReview) {
  const ordinal = choice ?? (/^[1-3]$/.test(action.send) ? Number(action.send) - 1 : null);
  const closeAliases = closeReview && action.send === 'haan' ? ['हिसाब सहेजें', 'hisaab save karein', 'save close'] : [];
  return h(
    'button',
    {
      type: 'button',
      class: primary ? 'action action--primary' : 'action',
      lang: langOf(action.label),
      'data-say': spokenAliases(action.label, ...(REPLY_SAY.get(action.send) ?? []), ...(CHOICE_SAY[ordinal] ?? []), ...closeAliases,
        `${action.label} चुनें`, `choose ${action.label}`),
      dataset: action.run ? undefined : { voiceCommand: action.send, pendingId: action.pending_id ?? '' },
      onclick: () => (action.run ? action.run() : ctx.send(action.send, { source: 'button', pendingId: action.pending_id })),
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

function showTranscript(text, state = 'final') {
  els.transcript.textContent = text;
  els.transcript.dataset.state = state;
  setLang(els.transcript, text);
}

function updateVoiceStatus() {
  if (noticeTimer) return; // a voice error is still showing
  let text;
  let tone = 'idle';
  if (voice.listening) [text, tone] = [STATUS.listening, 'listening'];
  else if (ui.busy) text = STATUS.thinking;
  else if (voice.flowEnabled) text = voice.idleHint;
  else if (!voice.supported) [text, tone] = [STATUS.noVoice, 'warn'];
  else if (!window.isSecureContext) [text, tone] = [STATUS.insecure, 'warn'];
  else if (ctx.state()?.pending) text = STATUS.pending;
  else text = voice.idleHint;

  els.voiceStatus.textContent = text;
  els.voiceStatus.dataset.tone = tone;
}

function showVoiceNotice(message) {
  clearTimeout(noticeTimer);
  els.voiceStatus.textContent = message;
  els.voiceStatus.dataset.tone = 'warn';
  noticeTimer = setTimeout(() => {
    noticeTimer = 0;
    updateVoiceStatus();
  }, 6000);
}

function clearVoiceNotice() {
  clearTimeout(noticeTimer);
  noticeTimer = 0;
}

function setMuted(muted) {
  speaker.muted = muted;
  if (muted) speaker.cancel();
  prefs.set('muted', muted ? '1' : '0');
  const label = muted ? 'Unmute spoken replies' : 'Mute spoken replies';
  els.muteBtn.setAttribute('aria-pressed', String(muted));
  els.muteBtn.setAttribute('aria-label', label);
  els.muteBtn.title = label;
  els.muteBtn.dataset.say = muted
    ? 'आवाज़ चालू करें|awaaz chalu karein|unmute spoken replies'
    : 'आवाज़ बंद करें|awaaz band karein|mute spoken replies';
}

function applyState(state, highlight = null) {
  if (!state) return;
  offlineCache.save(state);
  if (offlineReads) {
    offlineReads = null;
    clearTimeout(reconnectTimer);
    reconnectTimer = 0;
    offline.setDisconnected(false);
    els.demoShopBanner.inert = false;
    els.shopPicker.disabled = false;
    els.resetBtn.disabled = false;
  }
  const previous = ui.state;
  const shopChanged = Boolean(previous) && state.shop?.id !== previous.shop?.id;
  const newlyLocked = state.shop?.locked && !previous?.shop?.locked;
  const firstPaint = !previous || shopChanged;
  ui.state = state;
  judgeTour.sync(state);
  offline.rememberShop(state);

  if (shopChanged || newlyLocked) {
    clearCustomerDrawer();
    showClosedMemo();
    speaker.cancel();
    voice.abort();
    showTranscript('');
    paintWelcome();
  }
  if (shopChanged) els.input.value = '';
  renderShop(state.shop, state);
  shopControls.sync(state.shop);
  syncShopMode();
  renderOpenBills(state.bills, selectBill, createBill);
  renderCounter(state, highlight, firstPaint);
  renderKhata(state.khata, highlight?.type === 'customer' ? highlight.id : null, ctx, firstPaint);
  void refreshCustomerDrawer(ctx);
  screen.render();
  updateSalesChart(state.shop?.id, (day) => renderTodayPayments(state, day));
  updateVoiceStatus();
}

function renderShop(shop, state) {
  if (!shop?.name) return;
  const isDemo = Boolean(shop.is_demo);
  els.shopName.textContent = shop.name;
  els.shopMode.textContent = isDemo ? 'Demo dukaan (namoona data)' : 'Apni dukaan';
  els.demoShopBanner.hidden = !isDemo;
  const showDemoRefresh = isDemo && shop.id === 1 && !demoHasTodayActivity(state);
  els.demoFreshness.hidden = !showDemoRefresh;
  els.demoRefreshBtn.hidden = !showDemoRefresh;
  document.title = `BolDukaan · ${shop.name}`;
  for (const reset of document.querySelectorAll('[data-demo-reset]')) reset.hidden = !canResetDemo(shop);
}

function syncShopMode() {
  els.shopMode.hidden = !ui.state?.shop?.is_demo || !els.shopPicker.hidden;
}

function demoHasTodayActivity(state) {
  const today = state?.today ?? {};
  const galla = state?.features?.galla?.today ?? {};
  const upi = state?.features?.upi?.today ?? {};
  const amounts = [
    today.sales_total_paise, today.cash_total_paise, today.bills_count,
    today.udhaar_given_paise, today.collected_paise,
    galla.sales_paise, galla.cash_sales_paise, galla.upi_sales_paise,
    galla.udhaar_given_paise, galla.collected_paise, galla.expenses_paise,
    galla.counted_cash_paise, galla.expected_cash_paise, upi.received_paise, upi.khata_paise,
  ];
  return amounts.some((value) => Number(value) > 0)
    || Boolean(state?.features?.galla?.close_today?.draft || state?.features?.galla?.close_today?.record);
}

function canResetDemo(shop) {
  return !shop?.locked && (shop?.is_demo ?? (shop?.id == null || String(shop.id) === '1'));
}

const popoverSupported = Object.prototype.hasOwnProperty.call(HTMLElement.prototype, 'popover');

function isPopoverOpen() {
  return popoverSupported ? els.infoPop.matches(':popover-open') : !els.infoPop.hidden;
}

function hidePopover() {
  if (popoverSupported) els.infoPop.hidePopover();
  else els.infoPop.hidden = true;
}

function renderConfig(target = els.configList) {
  const config = ui.config;
  const rows = [];
  if (config) {
    rows.push(['Shop', ui.state?.shop?.name ?? config.shop_name]);
    rows.push(['Speech', config.speech?.browser ? 'browser (free)' : 'off']);
    rows.push(['AI fallback', config.ai_fallback_key_set ? 'on' : 'not set — built-in parser']);
  } else {
    rows.push(['Server', 'not reachable']);
  }
  rows.push(['Mic here', !voice.supported ? 'not in this browser' : window.isSecureContext ? 'ready' : 'needs localhost or https']);
  rows.push(['Speech voice', speaker.supported ? speaker.voiceName ?? 'browser default' : 'not available']);
  if (config?.version) rows.push(['Version', config.version]);

  target.replaceChildren(...rows.flatMap(([term, value]) => [h('dt', {}, term), h('dd', {}, value)]));
}

function renderSettings() {
  if (!settingsCard) {
    settingsCard = h('section', { class: 'card', 'aria-labelledby': 'settings-title' },
      h('header', { class: 'card-head' }, h('h1', { class: 'card-title', id: 'settings-title' }, 'Settings')),
      h('dl', { class: 'config' }),
      h('button', { type: 'button', class: 'btn', 'data-say': 'दुकान सेटअप|dukaan setup|shop setup',
        onclick: () => setup.show() }, 'दुकान सेटअप · Shop setup'),
      h('button', {
        type: 'button', class: 'btn', 'data-say': 'पुराना खाता जोड़ें|purana khata jodein|import old khata',
        onclick: () => ctx.send('purani khata daalni hai', { source: 'button' }),
      }, 'Purani khata ki photo'),
      h('p', { class: 'pop-note' }, 'Tap the mic or hold ', h('kbd', {}, 'Ctrl + Space'),
        '. Open Voice options to use Wispr Flow mode.'),
      h('button', { type: 'button', class: 'btn btn--danger', 'data-demo-reset': true,
        'data-say': 'नया डेमो|naya demo|डेमो फिर शुरू करें|demo phir shuru karein|reset demo', onclick: resetDemo }, 'Naya demo'),
      shopControls.settings,
    );
  }
  renderConfig(settingsCard.querySelector('.config'));
  settingsCard.querySelector('[data-demo-reset]').hidden = !canResetDemo(ui.state?.shop);
  return settingsCard;
}

function toast(text, tone = 'ok') {
  clearTimeout(toastTimer);
  els.toast.dataset.tone = tone;
  els.toast.textContent = text;
  toastTimer = setTimeout(() => { els.toast.textContent = ''; }, 4500);
}

/* ------------------------------------------------------------------ */
/* Wiring                                                             */
/* ------------------------------------------------------------------ */

function wire() {
  els.demoRefreshBtn.addEventListener('click', () => void resetDemo());
  $('#home-close-today').addEventListener('click', () => {
    screen.navigate('galla');
    void sendCommand('close today', { source: 'button' });
  });
  els.createShopBtn.addEventListener('click', async () => {
    screen.navigate('settings');
    await shopControls.openCreate();
  });

  els.composer.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = els.input.value.trim();
    if (!text || ui.busy) return;
    const source = voice.sourceFor(els.input);
    const sent = await (source === 'flow' ? routeVoice : ctx.send)(text, { source });
    if (sent && els.input.value.trim() === text) {
      els.input.value = '';
      voice.clearDraft(els.input);
    }
  });

  if (!voice.barAvailable) els.mic.addEventListener('click', voice.toggle);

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

  wireKhata();

  // The phone dock floats over the page; pad the page so nothing hides under it.
  new ResizeObserver(([entry]) => {
    const height = entry.borderBoxSize?.[0]?.blockSize ?? entry.target.offsetHeight;
    document.documentElement.style.setProperty('--dock-h', `${Math.ceil(height)}px`);
  }).observe(els.dock);

  // Coming back to the tab: pick up anything that changed meanwhile.
  document.addEventListener('visibilitychange', async () => {
    if (document.visibilityState !== 'visible' || ui.busy || setup.required) return;
    if (offlineReads) { void reconnect(); return; }
    if (!ui.state) return;
    try {
      const previous = ui.state;
      const state = await readState();
      if (!ui.busy && ui.state === previous) {
        offline.rememberShop(state, true);
        applyState(state);
        shopControls.refresh();
      }
    } catch (error) {
      if (unreachable(error)) showOfflineReads();
    }
  });

  window.addEventListener('online', () => {
    if (offlineReads || !ui.state) void reconnect();
  });
  window.addEventListener('offline', () => { if (!setup.required) showOfflineReads(); });
  window.addEventListener('storage', event => {
    if (event.key === offlineStateKey || event.key === null) {
      offlineCache.invalidate();
      if (offlineReads) showOfflineReads();
    }
  });
}

wire();
screen.render();
paintWelcome();
updateVoiceStatus();
mountSharedCommand(voiceRoot, ctx);
if (setup.required) {
  setup.show();
  void endpoints.config().then(applyConfig).catch(() => {});
} else {
  loadEverything().then(() => offline.run()).then(runDeepLink);
}
void registerOfflineShell();
