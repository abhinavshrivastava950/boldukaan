export function voiceBarFrame({ error, speaking, heard, thinking, reply, waking, listening, transcript }) {
  if (error) return ['error', error];
  if (speaking) return ['speaking', reply || 'Bol raha hoon…'];
  if (heard) return ['listening', transcript];
  if (thinking) return ['thinking', transcript || 'Samajh raha hoon…'];
  if (reply) return ['reply', reply];
  if (waking) return ['wake', transcript || 'Boliye, sun raha hoon.'];
  if (listening) return ['listening', transcript || 'Boliye, sun raha hoon.'];
  return ['idle', ''];
}

/** Bind the shared shell slot without moving the wake controls into the push-to-talk target. */
export function bindVoiceBar(press, release, { onRead, onUndo } = {}) {
  const bar = document.querySelector('#voice-bar');
  const pill = bar?.querySelector('.voice-bar-pill');
  const text = bar?.querySelector('#voice-bar-text, .voice-bar-text');
  if (!bar || !pill || !text) return null;
  text.id ||= 'voice-bar-text';
  const level = bar.querySelector('#voice-bar-level, .voice-bar-level');
  if (level) level.id ||= 'voice-bar-level';

  const sheet = document.querySelector('#reply-sheet');
  const positionSheet = () => {
    if (!sheet) return;
    const rect = bar.getBoundingClientRect();
    if (!rect.height) return;
    if (bar.dataset.placement === 'hero') {
      sheet.style.removeProperty('--reply-sheet-bottom');
      sheet.style.setProperty('--voice-reply-top', `${Math.ceil(rect.bottom) + 8}px`);
    } else {
      sheet.style.removeProperty('--voice-reply-top');
      sheet.style.setProperty('--reply-sheet-bottom', `${Math.ceil(Math.max(0, window.innerHeight - rect.top)) + 4}px`);
    }
  };
  if (sheet) {
    new ResizeObserver(positionSheet).observe(bar);
    new MutationObserver(positionSheet).observe(bar, { attributes: true, attributeFilter: ['data-placement'] });
    window.addEventListener('resize', positionSheet);
    window.addEventListener('scroll', () => {
      if (bar.dataset.placement === 'hero') positionSheet();
    }, { passive: true });
    positionSheet();
  }

  const undo = document.querySelector('#voice-bar-undo') ?? Object.assign(document.createElement('button'), {
    id: 'voice-bar-undo', type: 'button', textContent: 'Undo', hidden: true,
  });
  undo.dataset.say ||= 'गलत हो गया|galat ho gaya|undo';
  if (!undo.isConnected) bar.append(undo);
  undo.addEventListener('click', () => onUndo?.());
  const readTargets = [text, undo];
  text.tabIndex = 0;
  for (const target of readTargets) {
    for (const event of ['pointerenter', 'pointerleave', 'focus', 'blur']) {
      target.addEventListener(event, () => onRead?.());
    }
  }
  const wave = bar.querySelector('.voice-bar-wave');
  if (wave && !wave.childElementCount) {
    wave.replaceChildren(...Array.from({ length: 12 }, () => document.createElement('span')));
  }

  let pointer;
  let held;
  bar.addEventListener('pointerdown', (event) => {
    if (pointer !== undefined || !event.isPrimary || event.button !== 0
      || event.target.closest('.voice-bar-wake, .voice-bar-text, button:not(.voice-bar-pill)')) return;
    pointer = event.pointerId;
    held = press();
    bar.setPointerCapture(pointer);
  });
  function endPress(event) {
    if (pointer !== event.pointerId) return;
    release(held, event.type !== 'pointerup');
    pointer = undefined;
    held = undefined;
  }
  bar.addEventListener('pointerup', endPress);
  bar.addEventListener('pointercancel', endPress);
  bar.addEventListener('lostpointercapture', endPress);
  pill.addEventListener('click', (event) => {
    // Pointer input already ran on press. Keyboard and assistive clicks have no pointer.
    if (event.detail === 0) press();
  });

  return {
    update(state) {
      const [mode, label] = voiceBarFrame(state);
      if (bar.dataset.state !== mode) bar.dataset.state = mode;
      if (text.textContent !== label) text.textContent = label;
      text.tabIndex = state.reply ? 0 : -1;
      undo.hidden = !state.undo;
    },
    reading() { return readTargets.some((target) => target === document.activeElement || target.matches(':hover')); },
    level(value) {
      bar.style.setProperty('--voice-level', String(value));
      if (wave) Array.from(wave.children).forEach((part, i) => {
        const shape = 0.4 + 0.6 * Math.sin(Math.PI * (i + 1) / (wave.children.length + 1));
        part.style.setProperty('--voice-level', String(value * shape));
      });
    },
  };
}
