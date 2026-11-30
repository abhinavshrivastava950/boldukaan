import { h } from '../ui.js';
import { statementUpload } from '../features/upi.js';

const MAX_COMMAND = 500;
const MAX_UPI_TEXT = 32000;

function looksLikeUpi(text) {
  return /\b(?:upi|bhim|phonepe|paytm|gpay|google pay|you received)\b/i.test(text)
    && /\b(?:credited|received|has paid|paid you|deposited)\b/i.test(text)
    && /(?:₹|\b(?:inr|rs)\.?)\s*\d/i.test(text);
}

async function offerSharedStatement(root, ctx, id) {
  try {
    if (!/^[0-9a-f-]{36}$/i.test(id)) throw new Error();
    const cache = await caches.open('boldukaan-shared-statements');
    const key = new URL(`/.shared-upi-statement/${id}`, location.origin).href;
    const response = await cache.match(key);
    if (!response) throw new Error();
    await cache.delete(key);
    if (Number(response.headers.get('X-Share-Expires')) <= Date.now()) throw new Error();
    const panel = h('section', { class: 'voice-share card' });
    const dismiss = () => panel.remove();
    panel.append(h('h2', { class: 'card-title' }, 'Shared UPI statement'),
      statementUpload(ctx, { csv: await response.text(), onAccepted: dismiss }),
      h('button', { type: 'button', class: 'btn', 'data-say': 'शेयर रद्द करें|share radd karein|cancel shared statement',
        onclick: dismiss }, 'Cancel'));
    root.append(panel);
  } catch {
    root.append(h('p', { class: 'card empty', role: 'status' }, 'Shared statement nahi mila. CSV phir share karein.'));
  }
}

export function mountSharedCommand(root, ctx) {
  const { send, reviewUpi } = ctx;
  let draft;
  function offer(text, { bulk = false, shared = false } = {}) {
    if (draft) {
      if (!draft.field.readOnly) {
        draft.add(text, bulk);
        draft.field.focus();
      }
      return;
    }
    const form = document.createElement('form');
    form.className = 'voice-share card';
    form.innerHTML = '<strong></strong>'
      + '<label>Check what we received<textarea name="command" rows="4" required data-say="भेजी बात बदलें|bheji baat badlein|edit shared text"></textarea></label>'
      + '<p role="status"></p><div><button class="btn btn--primary" type="submit"></button> '
      + '<button class="btn" type="button" data-say="शेयर रद्द करें|share radd karein|cancel share|cancel">Cancel</button></div>';
    const title = form.querySelector('strong');
    const field = form.elements.namedItem('command');
    const status = form.querySelector('[role="status"]');
    const submit = form.querySelector('[type="submit"]');
    const cancel = form.querySelector('[type="button"]');
    let forceUpi = bulk;
    field.value = text.trim();

    function validate() {
      const value = field.value.trim();
      const upi = forceUpi || looksLikeUpi(value);
      const limit = upi ? MAX_UPI_TEXT : MAX_COMMAND;
      title.textContent = upi ? 'UPI messages' : 'Shared command';
      submit.textContent = upi ? 'Review UPI payments' : 'Run command';
      submit.dataset.say = upi ? 'यूपीआई पेमेंट देखें|UPI payment dekhein|review UPI payments'
        : 'भेजी बात चलाएँ|bheji baat chalayein|run shared command|run command';
      status.textContent = value.length > limit
        ? (upi ? 'Share up to 32,000 characters of UPI messages at a time.' : 'Shorten this to 500 characters before running it.')
        : value ? '' : 'Type or paste text to continue.';
      submit.disabled = !value || value.length > limit;
      return upi;
    }
    function close() {
      draft = null;
      form.remove();
    }

    draft = { field, add(value, isUpi) {
      field.value = [field.value.trim(), value.trim()].filter(Boolean).join('\n');
      forceUpi ||= isUpi;
      validate();
    } };
    field.addEventListener('input', validate);
    cancel.addEventListener('click', close);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      const upi = validate();
      submit.disabled = true;
      cancel.disabled = true;
      field.readOnly = true;
      try {
        const value = field.value.trim();
        const accepted = upi ? await reviewUpi(value) : await send(value, { source: 'share' });
        if (accepted) {
          close();
          return;
        }
        status.textContent = upi && !navigator.onLine ? 'Reconnect to review these UPI messages.'
          : 'Could not send this text. Try again.';
      } finally {
        submit.disabled = false;
        cancel.disabled = false;
        field.readOnly = false;
      }
    });
    root.append(form);
    validate();
    if (!shared) field.focus();
  }

  const params = new URLSearchParams(location.hash.slice(1));
  if (params.has('share')) {
    const text = params.getAll('share').join('\n');
    history.replaceState(null, '', location.pathname + location.search);
    offer(text, { shared: true });
  }
  if (params.has('statement') || params.has('share-error')) {
    history.replaceState(history.state, '', location.pathname + location.search);
    if (params.has('statement')) void offerSharedStatement(root, ctx, params.get('statement'));
    else root.append(h('p', { class: 'card empty', role: 'status' }, 'Share nahi hua. Ek CSV (250 KB tak) ya UPI SMS bhejiye.'));
  }

  document.addEventListener('paste', (event) => {
    if (!event.target.matches?.('#cmd-input, [data-voice="draft"]')) return;
    const text = event.clipboardData?.getData('text/plain')?.trim();
    if (!text || !looksLikeUpi(text)) return;
    event.preventDefault();
    offer(text, { bulk: true });
  });
}
