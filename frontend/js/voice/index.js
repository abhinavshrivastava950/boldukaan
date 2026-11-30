import { bindVoiceBar } from './bar.js';
import { insertDictation, textField, watchDictation } from './dictation.js';
import { createEars } from './ears.js';
import { speechLanguageOption, speechLanguages } from './languages.js';
import { MicMeter } from './meter.js';
import { browserMicHint, createVoicePanel, flowReviewHint, flowShortcut, mountWakeControl } from './panel.js';
import { Speaker, VoiceInput } from './speech.js';
import { createWakeGate, isSpeechStop, stripWake } from './wake.js';

export { Speaker };

const HOLD_MS = 350;
const FOLLOW_UP_MS = 10000;
const REPLY_MS = 6000;
const HEARD_MS = 180;
const errorMessages = {
  'audio-capture': 'Mic nahi mila. Check your microphone.',
  'not-allowed': 'Allow microphone access in your browser to speak.',
  'service-not-allowed': 'The browser speech service is unavailable.',
  'language-not-supported': 'This browser could not recognize the selected language.',
  network: 'Speech connection lost.',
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
  const { toggle: wakeToggle, status: wakeStatus } = mountWakeControl();
  if (wakeStatus) controls['wake-indicator'].hidden = true;
  const gate = createWakeGate();
  const bar = bindVoiceBar(pressVoice, releaseVoice, { onRead: updateReading, onUndo: undoReply });
  const ears = bar ? null : createEars(bubbleRoot, exitEars,
    (text, source) => (ctx.route ?? ctx.send)(text, { source, language }));
  let alwaysOn = readPreference('boldukaan.voice.alwaysOn', '1') === '1';
  let microphonePermission;
  let gestureRequired = false;
  let permissionBlocked = false;
  let observingPermission = false;
  let wakeGestureTried = false;
  let micVerified = false;
  let handsFree = false;
  let earsActive = false;
  let pendingReply = false;
  let wakePreview = false;
  let interruptOnly = false;
  let sound;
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
  let retryAt = 0;
  let failures = 0;
  let wakeTimer;
  let barTimer;
  let heardUntil = 0;
  let replyUntil = 0;
  let readingSince = 0;
  let undoUntil = 0;
  let undoTimer;
  let meterActive = false;
  let error = '';
  let transcript = '';

  const meter = new MicMeter((level) => {
    controls.meter.style.setProperty('--voice-level', level);
    bar?.level(level);
  });
  const voice = new VoiceInput({
    onListening(listening) {
      onListening(listening);
      render();
    },
    onTranscript(text) {
      if (speechConnected()) render();
      if (interruptOnly || speaker.speaking || sending || ctx.busy?.()) return;
      const keyword = wakeWord();
      if (handsFree && keyword) {
        if (!gate.preview(text, keyword, replyOpen())) {
          if (wakePreview) {
            transcript = '';
            onTranscript('', 'interim');
            render();
          }
          return;
        }
        cueWake(text, keyword);
      }
      replyUntil = 0;
      readingSince = 0;
      if (bar) reply = '';
      transcript = text;
      onTranscript(text, 'interim');
      render();
    },
    onFinal(heard) {
      speechConnected();
      if (interruptOnly || speaker.speaking) {
        if (speaker.speaking && isSpeechStop(heard)) speaker.cancel();
        return;
      }
      if (sending || ctx.busy?.()) return;
      const keyword = wakeWord();
      if (handsFree && keyword) cueWake(heard, keyword);
      const open = replyOpen();
      const { command: phrase, ready } = handsFree && keyword ? gate.accept(heard, keyword, open)
        : { command: target ? heard : (stripWake(heard, keyword) ?? heard) };
      const previewed = wakePreview;
      wakePreview = false;
      if (ready) {
        transcript = '';
        reply = '';
        armTurn(FOLLOW_UP_MS);
        onTranscript('', 'final');
        render();
        return;
      }
      if (!phrase) {
        if (previewed) {
          transcript = '';
          onTranscript('', 'final');
        }
        render();
        return;
      }
      clearTimeout(wakeTimer);
      if (!target && open && isSpeechStop(phrase)) {
        speaker.cancel();
        render();
        return;
      }
      clearUndo();
      replyUntil = 0;
      readingSince = 0;
      if (bar) {
        heardUntil = performance.now() + HEARD_MS;
        scheduleBar(HEARD_MS);
      }
      transcript = phrase;
      onTranscript(phrase, 'final');
      if (target?.isConnected) insertDictation(target, phrase);
      else if (!target) void send(phrase, 'voice');
      render();
    },
    onError(code) {
      if (code === 'no-speech' && handsFree) {
        speechConnected();
        render();
        return;
      }
      if (code === 'not-allowed') {
        handsFree = false;
        permissionBlocked = microphonePermission?.state === 'denied';
        gestureRequired = alwaysOn && !permissionBlocked && !wakeGestureTried;
      } else if (handsFree) {
        retryAt = performance.now() + Math.min(30000, 500 * 2 ** Math.min(failures++, 6));
      }
      resetTurn();
      error = errorMessages[code] ?? 'Mic shuru nahi ho paaya.';
      if (gestureRequired) error = 'Tap or press a key once to start Hey BolDukaan.';
      if (handsFree) error += ' Retrying…';
      onError(code);
      render();
    },
    onEnd() {
      target = null;
      wakePreview = false;
      scheduleListening();
      render();
    },
  });

  function wakeWord() {
    return wake || (alwaysOn ? 'BolDukaan' : '');
  }

  function speechConnected() {
    const recovered = Boolean(error);
    error = '';
    failures = 0;
    retryAt = 0;
    return recovered;
  }

  function prepareChime() {
    if (!globalThis.AudioContext) return;
    try {
      sound ??= new AudioContext();
      if (sound.state !== 'running') void sound.resume().catch(() => {});
    } catch {
      // The visible wake acknowledgement still works if audio is unavailable.
    }
  }

  function cueWake(text, keyword) {
    if (wakePreview || stripWake(text, keyword) === null) return;
    wakePreview = true;
    if (sound?.state !== 'running' || speaker.muted) return;
    const now = sound.currentTime;
    const tone = sound.createOscillator();
    const volume = sound.createGain();
    tone.frequency.setValueAtTime(660, now);
    tone.frequency.setValueAtTime(880, now + 0.045);
    volume.gain.setValueAtTime(0.05, now);
    volume.gain.exponentialRampToValueAtTime(0.001, now + 0.11);
    tone.connect(volume).connect(sound.destination);
    tone.start(now);
    tone.stop(now + 0.12);
  }

  function replyOpen() {
    return Boolean((ears && earsActive && reply) || barReplyVisible()
      || document.querySelector('#reply-sheet:not([hidden])'));
  }

  function barReplyVisible(now = performance.now()) {
    if (!bar || !reply || !replyUntil) return false;
    return Boolean(readingSince || now < replyUntil || bar.reading());
  }

  function scheduleBar(duration) {
    clearTimeout(barTimer);
    barTimer = setTimeout(render, duration);
  }

  function showBarReply() {
    if (!bar || !reply) return;
    heardUntil = 0;
    const now = performance.now();
    replyUntil = Math.max(now + REPLY_MS, undoUntil);
    readingSince = bar.reading() ? now : 0;
    if (readingSince) clearTimeout(barTimer);
    else scheduleBar(replyUntil - now);
  }

  function updateReading() {
    if (!bar || !replyUntil) return;
    const now = performance.now();
    if (bar.reading()) {
      if (!readingSince && now < replyUntil) {
        readingSince = now;
        clearTimeout(barTimer);
      }
    } else if (readingSince) {
      replyUntil += now - readingSince;
      readingSince = 0;
      scheduleBar(Math.max(0, replyUntil - now));
    }
    render();
  }

  function clearUndo() {
    clearTimeout(undoTimer);
    undoUntil = 0;
  }

  function undoReply() {
    if (performance.now() >= undoUntil || ctx.busy?.() || sending) return;
    clearUndo();
    render();
    void ctx.send('galat ho gaya', { source: 'button', language });
  }

  function setMeter(active) {
    if (meterActive === active) return;
    meterActive = active;
    if (active) void meter.start();
    else meter.stop();
  }

  function resetTurn() {
    clearTimeout(wakeTimer);
    wakePreview = false;
    gate.reset();
  }

  function armTurn(duration) {
    clearTimeout(wakeTimer);
    gate.arm(duration);
    wakeTimer = setTimeout(render, duration);
  }

  function armReply() {
    if (!handsFree) return;
    if ((earsActive || alwaysOn) && reply) armTurn(FOLLOW_UP_MS);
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
    const heard = (wakePreview && transcript) || gate.armed;
    const prompt = heard ? 'Boliye, sun raha hoon.'
      : handsFree && wakeWord() ? 'Boliye “Hey BolDukaan”.' : 'Sun raha hoon.';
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
    if (wakeToggle) {
      wakeToggle.disabled = flowEnabled;
      wakeToggle.setAttribute('aria-pressed', String(alwaysOn));
    }
    const indicator = wakeStatus ?? controls['wake-indicator'];
    const [state, status] = error ? [alwaysOn ? 'retrying' : 'off', error]
      : flowEnabled ? ['off', 'Wispr Flow mode']
        : !handsFree ? ['off', alwaysOn ? 'Tap to allow the microphone' : 'Wake word off']
          : speaker.speaking ? ['speaking', 'Speaking']
            : sending || ctx.busy?.() ? ['thinking', 'Thinking']
              : heard ? ['heard', reply ? 'Listening for a follow-up…' : 'Heard you · Listening']
              : ['listening', listening ? 'Hey BolDukaan sun raha hai' : 'Waiting for the microphone…'];
    indicator.dataset.state = state;
    if (indicator.textContent !== status) indicator.textContent = status;
    controls.review.hidden = !previewField;
    controls.preview.textContent = previewField?.value.trim() ?? '';
    const command = previewField === inlineField() || previewField === controls.draft;
    controls['review-hint'].textContent = command && !(flowEnabled && autoSend)
      ? 'Waiting for Run command or Enter.' : 'Check what we heard.';
    controls.use.hidden = !command;
    controls.use.disabled = sending;
    if (earsActive && ears) {
      const mode = gate.armed && reply ? 'Listening for a follow-up…' : prompt;
      ears.update({ mode: error || (speaker.speaking ? 'Jawab bol raha hai…' : mode), transcript, reply, asking: pendingReply });
    }
    const now = performance.now();
    const showReply = barReplyVisible(now);
    const focused = voice.active && (!handsFree || wakePreview || (gate.armed && !reply));
    setMeter(listening && !speaker.speaking && (!handsFree || (Boolean(bar) && focused)));
    bar?.update({
      error: showReply ? '' : error, speaking: speaker.speaking, heard: now < heardUntil, thinking: sending || ctx.busy?.(),
      reply: speaker.speaking || showReply ? reply : '', waking: wakePreview,
      listening: focused, transcript, undo: now < undoUntil && !sending && !ctx.busy?.(),
    });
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
    const forStop = handsFree && speaker.speaking;
    if (voice.active || (!forStop && speaker.speaking) || ctx.suspended?.() || flowEnabled || document.hidden) return;
    if (!forStop && (sending || ctx.busy?.())) {
      if (handsFree) restartTimer = setTimeout(start, 100);
      return;
    }
    if (!voice.supported || !window.isSecureContext || navigator.onLine === false) {
      error = navigator.onLine === false ? 'Browser speech recognition needs internet. Type a command to save it offline.'
        : 'Voice needs Chrome or Edge on HTTPS or localhost.';
      render();
      return;
    }
    interruptOnly = forStop;
    if (!handsFree || !failures) error = '';
    if (!handsFree) transcript = '';
    target = field;
    if (!forStop) onTranscript('', 'interim');
    voice.lang = language;
    voice.start({ continuous: handsFree });
    render();
  }

  function scheduleListening() {
    clearTimeout(restartTimer);
    if (!handsFree || flowEnabled || voice.active || document.hidden || ctx.suspended?.()) return;
    const wait = Math.max(0, retryAt - performance.now());
    restartTimer = setTimeout(() => start(), wait);
  }

  function setAlwaysOn(enabled) {
    alwaysOn = enabled;
    savePreference('boldukaan.voice.alwaysOn', enabled ? '1' : '0');
  }

  function stop(keepPreference = false) {
    if (!keepPreference) setAlwaysOn(false);
    handsFree = false;
    pendingReply = false;
    speechConnected();
    resetTurn();
    earsActive = false;
    ears?.hide();
    reply = '';
    heardUntil = 0;
    replyUntil = 0;
    readingSince = 0;
    clearUndo();
    clearTimeout(barTimer);
    pause();
    transcript = '';
    onTranscript('', 'interim');
    render();
  }

  function exitEars() {
    if (!alwaysOn) {
      stop();
      return;
    }
    earsActive = false;
    ears?.hide();
    render();
  }

  function startWake(fromGesture = false) {
    if (!alwaysOn || flowEnabled || permissionBlocked || ctx.suspended?.()) return;
    gestureRequired = false;
    if (fromGesture) wakeGestureTried = true;
    handsFree = true;
    prepareChime();
    speechConnected();
    if (fromGesture) start();
    else scheduleListening();
    render();
  }

  async function resumeWake() {
    if (!alwaysOn || flowEnabled || handsFree || gestureRequired || !voice.supported) return;
    if (!observingPermission) {
      observingPermission = true;
      try {
        microphonePermission = await navigator.permissions?.query({ name: 'microphone' });
        microphonePermission?.addEventListener?.('change', () => {
          permissionBlocked = microphonePermission.state === 'denied';
          if (microphonePermission.state === 'granted') {
            gestureRequired = false;
            startWake();
          }
        });
      } catch {
        // A browser without a microphone permission query can still start from a gesture.
      }
    }
    if (!alwaysOn || flowEnabled || handsFree) return;
    permissionBlocked = microphonePermission?.state === 'denied';
    if (micVerified || microphonePermission?.state === 'granted') startWake();
    else if (!microphonePermission) {
      gestureRequired = true;
      error = 'Tap or press a key once to start Hey BolDukaan.';
      render();
    } else if (permissionBlocked) {
      error = errorMessages['not-allowed'];
      render();
    }
  }

  function pause() {
    clearTimeout(restartTimer);
    voice.abort();
    setMeter(false);
  }

  function toggle() {
    if (!bar) show();
    pressVoice();
  }

  function pressVoice(field = null) {
    if (ctx.suspended?.()) return null;
    if (flowEnabled) {
      focusCommand();
      return null;
    }
    if (speaker.speaking) speaker.cancel();
    prepareChime();
    replyUntil = 0;
    readingSince = 0;
    heardUntil = 0;
    if (handsFree) {
      if (bar) {
        reply = '';
        transcript = '';
        armTurn(FOLLOW_UP_MS);
        scheduleListening();
        render();
      } else stop();
      return null;
    }
    if (voice.active) {
      voice.stop();
      return null;
    }
    start(field);
    return { at: performance.now() };
  }

  function releaseVoice(press, cancelled = false) {
    if (!press) return;
    if (cancelled) pause();
    else if (performance.now() - press.at >= HOLD_MS) voice.stop();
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
    if (speaking) {
      resetTurn();
      replyUntil = 0;
      readingSince = 0;
      clearTimeout(barTimer);
    } else {
      armReply();
      showBarReply();
    }
    // Keep commands and the stop-only listener in separate recognition sessions.
    if (speaking || interruptOnly) pause();
    scheduleListening();
    previousSpeakingChange(speaking);
    render();
  };

  document.addEventListener('keydown', (event) => {
    if (ctx.suspended?.()) return;
    if (event.key === 'Escape' && ears && earsActive) {
      event.preventDefault();
      exitEars();
      return;
    }
    if (event.key === 'Escape' && !controls.bubble.hidden && !event.target.closest?.('#reply-sheet')) {
      event.preventDefault();
      if (!alwaysOn) stop();
      hide();
      return;
    }
    if (event.key === 'Escape' && bar && voice.active && !handsFree
      && !document.querySelector('#reply-sheet:not([hidden])')) {
      event.preventDefault();
      pause();
      transcript = '';
      heardUntil = 0;
      onTranscript('', 'interim');
      render();
      return;
    }
    if (event.code !== 'Space' || event.altKey || event.metaKey || event.isComposing) return;
    const field = textField(event.target);
    if (!event.ctrlKey && (event.target.closest?.('input, textarea, button, select, [contenteditable], a, [role="button"]') || !canUseSpace())) return;
    event.preventDefault();
    if (event.repeat || held !== null) return;
    if (!bar && !flowEnabled && !handsFree && !voice.active) show();
    held = { press: pressVoice(field) };
  }, true);

  document.addEventListener('keyup', (event) => {
    if (event.code !== 'Space' || held === null) return;
    event.preventDefault();
    releaseVoice(held.press);
    held = null;
  }, true);

  window.addEventListener('blur', () => {
    releaseVoice(held?.press, true);
    held = null;
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) pause();
    else if (handsFree) scheduleListening();
    else void resumeWake();
  });
  document.addEventListener('close', () => {
    if (handsFree) scheduleListening();
    else void resumeWake();
  }, true);
  const activateWake = (event) => {
    if (handsFree && sound?.state === 'suspended') prepareChime();
    if (gestureRequired && event.isTrusted && !event.target.closest?.('#voice-wake-toggle')) startWake(true);
  };
  document.addEventListener('pointerdown', activateWake, { passive: true });
  document.addEventListener('keydown', activateWake, true);
  window.addEventListener('online', () => {
    speechConnected();
    scheduleListening();
    render();
  });

  wakeToggle?.addEventListener('click', () => {
    if (alwaysOn) {
      stop();
      return;
    }
    prepareChime();
    speechConnected();
    setAlwaysOn(true);
    permissionBlocked = microphonePermission?.state === 'denied';
    resetTurn();
    if (voice.active) pause();
    if (!permissionBlocked) startWake(true);
    else error = errorMessages['not-allowed'];
    render();
  });
  controls.open.addEventListener('click', () => {
    if (flowEnabled) focusCommand();
    else show();
  });
  controls.close.addEventListener('click', () => {
    if (!alwaysOn) stop();
    hide();
    controls.open.focus();
  });
  controls.mic.addEventListener('click', () => {
    if (handsFree) stop();
    else toggle();
  });
  controls.hands.addEventListener('click', () => {
    if (handsFree) stop();
    else {
      prepareChime();
      speechConnected();
      handsFree = true;
      if (voice.active) pause();
      scheduleListening();
      render();
    }
  });
  controls.ears.addEventListener('click', () => {
    if (earsActive) {
      exitEars();
      return;
    }
    prepareChime();
    speechConnected();
    earsActive = true;
    handsFree = true;
    resetTurn();
    if (!wake) wake = 'BolDukaan';
    hide();
    ears?.show();
    if (voice.active) pause();
    scheduleListening();
    render();
  });
  controls.flow.addEventListener('change', () => {
    flowEnabled = controls.flow.checked;
    savePreference('boldukaan.voice.flow', flowEnabled ? '1' : '0');
    error = '';
    stop(true);
    if (flowEnabled) focusCommand();
    else void resumeWake();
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
  void resumeWake();

  return {
    toggle, pause, speaker, setLanguages, setLanguage, dismissIntro,
    abort() {
      const resume = alwaysOn && handsFree;
      stop(true);
      if (resume) {
        handsFree = true;
        scheduleListening();
        render();
      }
    },
    onIdle() {
      scheduleListening();
      render();
    },
    enableWakeAfterMicTest() {
      if (!alwaysOn) return;
      micVerified = true;
      permissionBlocked = false;
      gestureRequired = false;
      if (!ctx.suspended?.()) startWake();
    },
    presentReply(text, asked, { undoable = false } = {}) {
      clearUndo();
      if (undoable) {
        undoUntil = performance.now() + FOLLOW_UP_MS;
        undoTimer = setTimeout(render, FOLLOW_UP_MS);
      }
      reply = text;
      pendingReply = asked;
      resetTurn();
      armReply();
      showBarReply();
      if (earsActive) ears?.show();
      render();
    },
    announce(text) {
      if (!earsActive && !bar) return;
      reply = text;
      resetTurn();
      armReply();
      showBarReply();
      speaker.speak(text);
      if (earsActive) ears?.show();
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
    get earsActive() { return earsActive && !bar; },
    get barAvailable() { return Boolean(bar); },
    get idleHint() { return flowEnabled ? (autoSend ? 'Wispr Flow mode. Commands run after a pause.' : flowReviewHint)
      : browserMicHint + ' For Wispr Flow, open Voice options.'; },
  };
}
