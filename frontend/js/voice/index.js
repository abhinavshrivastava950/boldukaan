import { insertDictation, textField, watchDictation } from './dictation.js';
import { createEars } from './ears.js';
import { speechLanguageOption, speechLanguages } from './languages.js';
import { MicMeter } from './meter.js';
import { browserMicHint, createVoicePanel, flowReviewHint, flowShortcut } from './panel.js';
import { Speaker, VoiceInput } from './speech.js';
import { createWakeGate, stripWake } from './wake.js';

export { Speaker };

const HOLD_MS = 350;
const FOLLOW_UP_MS = 10000;
const errorMessages = {
  'audio-capture': 'Mic nahi mila. Check your microphone.',
  'not-allowed': 'Allow microphone access in your browser to speak.',
  'service-not-allowed': 'Allow microphone access in your browser to speak.',
  'language-not-supported': 'This browser could not recognize the selected language.',
  network: 'Speech service is unavailable. You can type a command.',
  'no-speech': 'Kuch suna nahi. Try speaking again.',
};

function readPreference(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function savePreference(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // The controls still work without persistent settings.
  }
}

/** Mount once in the shell. ctx.send resolves false if the draft needs to be kept. */
export function mountVoice(ctx, {
  settingsRoot = document.querySelector('#voice-root'),
  bubbleRoot = document.querySelector('#voice-bubble-root'),
  speaker = new Speaker(),
  language = readPreference('boldukaan.voice.language', 'hi-IN'),
  onLanguage = () => {},
  onListening = () => {},
  onTranscript = () => {},
  onError = () => {},
  onModeChange = () => {},
  canUseSpace = () => true,
} = {}) {
  const controls = createVoicePanel(settingsRoot, bubbleRoot);
  const gate = createWakeGate();
  const ears = createEars(bubbleRoot, stop, (text, source) => (ctx.route ?? ctx.send)(text, { source, language }));
  let handsFree = false;
  let earsActive = false;
  let pendingReply = false;
  let wakeCue = false;
  let reply = '';
  let flowEnabled = readPreference('boldukaan.voice.flow', '0') === '1';
  let autoSend = readPreference('boldukaan.voice.flowAutoSend', '0') === '1';
  let wake = readPreference('boldukaan.voice.wake', 'BolDukaan');
  if (!['BolDukaan', 'bhaiya', ''].includes(wake)) wake = 'BolDukaan';
  let target = null;
  let previewField = null;
  let sending = false;
  let held = null;
  let restartTimer;
  let wakeTimer;
  let error = '';
  let transcript = '';

  const meter = new MicMeter((level) => controls.meter.style.setProperty('--voice-level', level));
  const voice = new VoiceInput({
    onListening(listening) {
      if (listening) meter.start();
      else meter.stop();
      onListening(listening);
      render();
    },
    onTranscript(text) {
      if (handsFree && wake && !gate.preview(text, wake, replyOpen())) return;
      transcript = text;
      onTranscript(text, 'interim');
      render();
    },
    onFinal(heard) {
      const { command: phrase, ready } = handsFree && wake ? gate.accept(heard, wake, replyOpen())
        : { command: target ? heard : (stripWake(heard, wake) ?? heard) };
      if (ready) {
        transcript = '';
        reply = '';
        armTurn(FOLLOW_UP_MS);
        onTranscript('', 'final');
        if (earsActive && speaker.supported && !speaker.muted) {
          wakeCue = true;
          speaker.speak(language.startsWith('en') ? 'Go ahead.' : 'बोलिए।');
        }
        render();
        return;
      }
      if (!phrase) return;
      clearTimeout(wakeTimer);
      transcript = phrase;
      onTranscript(phrase, 'final');
      if (target?.isConnected) insertDictation(target, phrase);
      else if (!target) void send(phrase, 'voice');
      render();
    },
    onError(code) {
      if (code === 'no-speech' && handsFree) return;
      handsFree = false;
      resetTurn();
      error = errorMessages[code] ?? 'Mic shuru nahi ho paaya. Try again.';
      onError(code);
      render();
    },
    onEnd() {
      target = null;
      scheduleListening();
      render();
    },
  });

  function replyOpen() {
    return Boolean((earsActive && reply) || document.querySelector('#reply-sheet:not([hidden])'));
  }

  function resetTurn() {
    clearTimeout(wakeTimer);
    gate.reset();
  }

  function armTurn(duration) {
    clearTimeout(wakeTimer);
    gate.arm(duration);
    wakeTimer = setTimeout(render, duration);
  }

  function armReply() {
    if (!handsFree) return;
    if (earsActive && (reply || wakeCue)) armTurn(FOLLOW_UP_MS);
    else if (pendingReply) armTurn(15000);
  }

  function inlineField() {
    const field = textField(ctx.commandField?.() ?? document.querySelector('#cmd-input'));
    return field?.getClientRects().length ? field : null;
  }

  function show() {
    controls.bubble.hidden = false;
    if (controls.bubble.showPopover && !controls.bubble.matches(':popover-open')) {
      controls.bubble.showPopover();
    }
    controls.open.setAttribute('aria-expanded', 'true');
  }

  function hide() {
    if (previewField) dictation.suspend(previewField);
    if (controls.bubble.hidePopover && controls.bubble.matches(':popover-open')) controls.bubble.hidePopover();
    controls.bubble.hidden = true;
    controls.open.setAttribute('aria-expanded', 'false');
  }

  function focusCommand() {
    show();
    const field = inlineField();
    controls['draft-label'].hidden = Boolean(field);
    (field ?? controls.draft).focus();
    render();
  }

  function render() {
    const listening = voice.listening;
    const prompt = gate.armed ? 'Boliye, sun raha hoon.'
      : handsFree && wake ? 'Boliye “Hey BolDukaan”.' : 'Sun raha hoon.';
    controls.flow.checked = flowEnabled;
    controls.auto.checked = autoSend;
    controls['auto-label'].hidden = !flowEnabled;
    controls.wake.value = wake;
    controls.status.textContent = error || (flowEnabled
      ? flowShortcut + (autoSend ? ' Commands run after a pause.' : ' Review the text before running it.')
      : listening ? (handsFree ? prompt : 'Listening…') : voice.active ? 'Opening microphone…'
        : handsFree ? 'Hands-free paused' : browserMicHint + ' For Wispr Flow, turn on Wispr Flow mode below.');
    controls.meter.hidden = !listening;
    controls.transcript.hidden = !transcript || Boolean(previewField);
    controls.transcript.textContent = transcript;
    controls.mic.textContent = voice.active || handsFree ? 'Stop listening' : 'Start mic';
    controls.mic.dataset.say = voice.active || handsFree
      ? 'सुनना बंद करें|sunna band karein|stop listening'
      : 'वॉइस माइक चालू करें|voice mic chalu karein|start mic';
    controls.mic.disabled = flowEnabled;
    controls.hands.disabled = flowEnabled;
    controls.hands.setAttribute('aria-pressed', String(handsFree));
    controls.hands.dataset.say = handsFree
      ? 'हैंड्स फ्री बंद करें|hands free band karein|turn off hands-free'
      : 'बिना हाथ लगाए|bina haath lagaye|turn on hands-free|hands-free';
    controls.ears.disabled = flowEnabled;
    controls.ears.setAttribute('aria-pressed', String(earsActive));
    controls['wake-indicator'].dataset.state = !handsFree ? 'off' : voice.listening ? 'listening' : 'sleeping';
    controls['wake-indicator'].textContent = !handsFree ? 'Mic off' : voice.listening ? 'Sun raha hai' : 'Wake word ready';
    controls.review.hidden = !previewField;
    controls.preview.textContent = previewField?.value.trim() ?? '';
    const command = previewField === inlineField() || previewField === controls.draft;
    controls['review-hint'].textContent = command && !(flowEnabled && autoSend)
      ? 'Waiting for Run command or Enter.' : 'Check what we heard.';
    controls.use.hidden = !command;
    controls.use.disabled = sending;
    if (earsActive) {
      const mode = gate.armed && reply ? 'Listening for a follow-up…' : prompt;
      ears.update({ mode: error || (speaker.speaking ? 'Jawab bol raha hai…' : mode), transcript, reply, asking: pendingReply });
    }
  }

  async function send(text, source, field) {
    if (sending || !text || text.length > 500) return false;
    sending = true;
    render();
    try {
      const accepted = await (ctx.route ?? ctx.send)(text, { source, language });
      if (accepted === false) return false;
      if (field?.value.trim() === text) {
        field.value = '';
        dictation.forget(field);
      }
      if (previewField === field && !field?.value.trim()) previewField = null;
      return true;
    } catch {
      error = 'Command could not be sent. Try again.';
      return false;
    } finally {
      sending = false;
      scheduleListening();
      render();
    }
  }

  const dictation = watchDictation({
    allowField: () => !ctx.suspended?.(),
    shouldAutoSend: () => flowEnabled && autoSend,
    onUpdate(field, fromFlow, { settled = false } = {}) {
      if (!fromFlow) {
        if (previewField === field) previewField = null;
        render();
        return;
      }
      if (!settled) {
        previewField = field;
        show();
        render();
        return;
      }
      if (!ctx.suspended?.() && flowEnabled && autoSend && previewField === field
        && (field === inlineField() || field === controls.draft)) {
        void send(field.value.trim(), 'flow', field);
      }
    },
  });

  function start(field = null) {
    if (voice.active || sending || ctx.busy?.() || ctx.suspended?.() || document.hidden) return;
    if (!voice.supported || !window.isSecureContext || navigator.onLine === false) {
      handsFree = false;
      error = navigator.onLine === false ? 'Browser speech recognition needs internet. Type a command to save it offline.'
        : 'Voice needs Chrome or Edge on HTTPS or localhost.';
      render();
      return;
    }
    if (speaker.speaking) return;
    error = '';
    if (!handsFree) transcript = '';
    target = field;
    onTranscript('', 'interim');
    voice.lang = language;
    voice.start();
    render();
  }

  function scheduleListening() {
    clearTimeout(restartTimer);
    if (!handsFree || speaker.speaking || sending || voice.active || document.hidden) return;
    restartTimer = setTimeout(() => start(), 275);
  }

  function stop() {
    handsFree = false;
    pendingReply = false;
    wakeCue = false;
    resetTurn();
    earsActive = false;
    ears.hide();
    reply = '';
    pause();
    transcript = '';
    onTranscript('', 'interim');
    render();
  }

  function pause() {
    clearTimeout(restartTimer);
    voice.abort();
    meter.stop();
  }

  function toggle() {
    show();
    if (flowEnabled) {
      focusCommand();
    } else if (handsFree) {
      stop();
    } else if (voice.active) {
      voice.stop();
    } else {
      start();
    }
  }

  function setLanguage(locale) {
    if (locale === language && speaker.language === locale && controls.language.value === locale) return;
    language = locale;
    controls.language.value = locale;
    speaker.setLanguage(locale);
    savePreference('boldukaan.voice.language', locale);
    if (voice.active) voice.abort();
    onLanguage(locale);
    scheduleListening();
  }

  function setLanguages(languages) {
    const options = speechLanguages(languages);
    controls.language.replaceChildren(...options.map(speechLanguageOption));
    const chosen = options.some(([locale]) => locale === language) ? language : options[0][0];
    controls.language.value = chosen;
    if (chosen === language) speaker.setLanguage(chosen);
    else setLanguage(chosen);
  }

  const previousSpeakingChange = speaker.onSpeakingChange;
  speaker.onSpeakingChange = (speaking) => {
    if (speaking) resetTurn();
    if (speaking && voice.active) {
      voice.abort();
      meter.stop();
    }
    if (!speaking) {
      armReply();
      wakeCue = false;
      scheduleListening();
    }
    previousSpeakingChange(speaking);
    render();
  };

  document.addEventListener('keydown', (event) => {
    if (ctx.suspended?.()) return;
    if (event.key === 'Escape' && earsActive) {
      event.preventDefault();
      stop();
      return;
    }
    if (event.key === 'Escape' && !controls.bubble.hidden && !event.target.closest?.('#reply-sheet')) {
      event.preventDefault();
      stop();
      hide();
      return;
    }
    if (event.code !== 'Space' || event.altKey || event.metaKey || event.isComposing) return;
    const field = textField(event.target);
    if (!event.ctrlKey && (event.target.closest?.('input, textarea, button, select, [contenteditable], a, [role="button"]') || !canUseSpace())) return;
    event.preventDefault();
    if (event.repeat || held !== null) return;
    const wasActive = voice.active || handsFree || flowEnabled;
    if (flowEnabled || handsFree || voice.active) toggle();
    else {
      show();
      start(field);
    }
    held = { at: performance.now(), finish: !wasActive };
  }, true);

  document.addEventListener('keyup', (event) => {
    if (event.code !== 'Space' || held === null) return;
    event.preventDefault();
    if (held.finish && performance.now() - held.at >= HOLD_MS) voice.stop();
    held = null;
  }, true);

  window.addEventListener('blur', () => {
    if (held?.finish) voice.abort();
    held = null;
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      voice.abort();
      meter.stop();
    } else scheduleListening();
  });

  controls.open.addEventListener('click', () => {
    if (flowEnabled) focusCommand();
    else show();
  });
  controls.close.addEventListener('click', () => {
    stop();
    hide();
    controls.open.focus();
  });
  controls.mic.addEventListener('click', toggle);
  controls.hands.addEventListener('click', () => {
    if (handsFree) stop();
    else {
      handsFree = true;
      start();
    }
  });
  controls.ears.addEventListener('click', () => {
    if (earsActive) {
      stop();
      return;
    }
    earsActive = true;
    handsFree = true;
    resetTurn();
    if (!wake) wake = 'BolDukaan';
    hide();
    ears.show();
    start();
    render();
  });
  controls.flow.addEventListener('change', () => {
    flowEnabled = controls.flow.checked;
    savePreference('boldukaan.voice.flow', flowEnabled ? '1' : '0');
    error = '';
    stop();
    if (flowEnabled) focusCommand();
    onModeChange();
  });
  controls.auto.addEventListener('change', () => {
    autoSend = controls.auto.checked;
    savePreference('boldukaan.voice.flowAutoSend', autoSend ? '1' : '0');
    if (!autoSend && previewField) dictation.suspend(previewField);
    onModeChange();
    render();
  });
  controls.wake.addEventListener('change', () => {
    wake = controls.wake.value;
    resetTurn();
    savePreference('boldukaan.voice.wake', wake);
    render();
  });
  controls.language.addEventListener('change', () => setLanguage(controls.language.value));
  controls.use.addEventListener('click', () => {
    if (previewField) void send(previewField.value.trim(), 'flow', previewField);
  });
  controls.edit.addEventListener('click', () => {
    if (!previewField) return;
    dictation.suspend(previewField);
    previewField.focus();
  });
  controls.draft.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.isComposing) return;
    event.preventDefault();
    void send(controls.draft.value.trim(), dictation.source(controls.draft), controls.draft);
  });
  function dismissIntro() {
    controls.intro.hidden = true;
    savePreference('boldukaan.voice.intro', '1');
  }
  controls.intro.hidden = readPreference('boldukaan.voice.intro', '0') === '1';
  controls.dismiss.addEventListener('click', dismissIntro);

  setLanguages();
  render();

  return {
    toggle, abort: stop, pause, speaker, setLanguages, setLanguage, dismissIntro,
    onIdle: scheduleListening,
    presentReply(text, asked) {
      reply = text;
      pendingReply = asked;
      resetTurn();
      armReply();
      if (earsActive) ears.show();
      render();
    },
    announce(text) {
      if (!earsActive) return;
      reply = text;
      resetTurn();
      armReply();
      speaker.speak(text);
      ears.show();
      render();
    },
    sourceFor: dictation.source,
    clearDraft(field) {
      dictation.forget(field);
      if (previewField === field) previewField = null;
      render();
    },
    get language() { return language; },
    get supported() { return voice.supported; },
    get listening() { return voice.listening; },
    get flowEnabled() { return flowEnabled; },
    get earsActive() { return earsActive; },
    get idleHint() { return flowEnabled ? (autoSend ? 'Wispr Flow mode. Commands run after a pause.' : flowReviewHint)
      : browserMicHint + ' For Wispr Flow, open Voice options.'; },
  };
}
