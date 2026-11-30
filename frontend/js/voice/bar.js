export function voiceBarFrame({ error, speaking, heard, thinking, reply, waking, listening, transcript }) {
  if (error) return ['error', error];
  if (speaking) return ['speaking', reply || 'Bol raha hoon…'];
  if (heard) return ['heard', transcript];
  if (thinking) return ['thinking', transcript || 'Samajh raha hoon…'];
  if (reply) return ['reply', reply];
  if (waking) return ['wake', transcript || 'Boliye, sun raha hoon.'];
  if (listening) return ['listening', transcript || 'Boliye, sun raha hoon.'];
  return ['idle', ''];
}

/** Bind the shared shell slot without moving the wake controls into the push-to-talk target. */
export function bindVoiceBar(press, release) {
  const bar = document.querySelector('#voice-bar');
  const pill = bar?.querySelector('.voice-bar-pill');
  const text = bar?.querySelector('.voice-bar-text');
  if (!bar || !pill || !text) return null;

  const sheet = document.querySelector('#reply-sheet');
  if (sheet) {
    const positionSheet = () => {
      const offset = Math.max(0, window.innerHeight - bar.getBoundingClientRect().top);
      sheet.style.setProperty('--reply-sheet-bottom', `${Math.ceil(offset) + 4}px`);
    };
    new ResizeObserver(positionSheet).observe(bar);
    window.addEventListener('resize', positionSheet);
    positionSheet();
  }

  let pointer;
  let held;
  bar.addEventListener('pointerdown', (event) => {
    if (pointer !== undefined || !event.isPrimary || event.button !== 0
      || event.target.closest('.voice-bar-wake, button:not(.voice-bar-pill)')) return;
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
    },
    level(value) { bar.style.setProperty('--voice-level', String(value)); },
  };
}
