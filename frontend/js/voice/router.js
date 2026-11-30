const controlsSelector = 'button, a[href], summary, input:is([type="button"], [type="submit"], [type="checkbox"], [type="radio"]), [role="button"], [role="tab"]';
const replySelector = '#reply-sheet';
const reviewSelector = '#reply-card, [data-voice-review]';
const press = /^(?:press|click|tap|select|दबाओ|दबाइए)\s+/iu;
const navigation = /(?:\b(?:khata|stock|galla|supplier|suppliers|upi|counter|home|settings|requests|bills|activity|dukaan online)\b.*\b(?:kholo|dikhao|open|show)\s*$|^(?:open|show)\s+|(?:दिखाओ|खोलो|दिखाइए|खोलिए|दिखाएं|दिखाएँ)$)/iu;
const reminder = /^(?:reminder bhejo|send reminder|रिमाइंडर भेजो|रिमाइंडर भेजिए)$/iu;
const closeWords = /^(?:band karo|band kijiye|close|dismiss|बंद करो|बंद करें)$/iu;
const backWords = /^(?:wapas|vapas|back|go back|वापस)$/iu;
const upWords = /^(?:upar|oopar|scroll up|ऊपर)$/iu;
const downWords = /^(?:neeche|niche|scroll down|नीचे)$/iu;
const correction = /^\s*(.+?)\s+(?:nahi|nahin|नहीं|नही|not)\s+(.+?)\s*$/iu;
const change = /^(?:badal do|badal dijiye|change to|बदल दो|बदल दीजिए)\s+(.+)/iu;
const moneyValue = /^(?:₹\s*)?\p{Nd}+(?:,\p{Nd}{2,3})*(?:\.\p{Nd}{1,2})?$/u;
const moneyClause = /[₹\p{Nd}]|\b(?:rupaye|rupees|sau|hazaar|paise)\b|(?:रुपये|सौ|हज़ार|हजार|पैसे)/iu;
const reviewIntents = new Set(['credit_amount', 'record_payment']);

export function speechLabel(text = '') {
  return text.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim();
}

const devanagari = /\p{Script=Devanagari}/u;
const romanConsonants = 'k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l'.split(' ');
const consonants = Object.fromEntries(Array.from('कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ',
  (letter, index) => [letter, romanConsonants[index]]));
const vowels = { अ:'a', आ:'aa', इ:'i', ई:'ee', उ:'u', ऊ:'oo', ऋ:'ri', ए:'e', ऐ:'ai', ओ:'o', औ:'au', ऑ:'o' };
const vowelMarks = { 'ा':'aa', 'ि':'i', 'ी':'ee', 'ु':'u', 'ू':'oo', 'ृ':'ri', 'े':'e', 'ै':'ai', 'ो':'o', 'ौ':'au', 'ॉ':'o', '्':'' };
const nasalMarks = { 'ं':'n', 'ँ':'n', 'ः':'h' };
const nukta = { क:'q', ज:'z', फ:'f', ड:'r', ढ:'rh' };

function romanLabel(text) {
  const words = text.normalize('NFD').replace(/[\u200c\u200d]/gu, '').replace(/\p{Script=Devanagari}+/gu, (word) => {
    const units = [];
    for (let i = 0; i < word.length; i++) {
      const char = word[i];
      if (consonants[char]) {
        let base = consonants[char];
        if (word[i + 1] === '़') {
          base = nukta[char] ?? base;
          i++;
        }
        const vowel = vowelMarks[word[i + 1]];
        if (vowel !== undefined) i++;
        units.push({ base, vowel: vowel ?? 'a', inherent: vowel === undefined });
      } else if (nasalMarks[char] && units.length) {
        units.at(-1).vowel += nasalMarks[char];
      } else {
        const digit = '०१२३४५६७८९'.indexOf(char);
        units.push({ base: vowels[char] ?? (digit < 0 ? char : String(digit)), vowel: '' });
      }
    }
    // Spoken Hindi drops the final inherent vowel and often drops a medial one.
    if (units.length > 1 && units.at(-1).inherent && units.at(-1).vowel === 'a') units.at(-1).vowel = '';
    for (let i = units.length - 2; i > 0; i--) {
      if (units[i].inherent && units[i].vowel === 'a' && units[i - 1].vowel && units[i + 1].vowel) units[i].vowel = '';
    }
    return units.map(({base, vowel}) => base + vowel).join('');
  });
  return speechLabel(words).replace(/aa|ee|oo/gu, (vowel) => ({ aa:'a', ee:'i', oo:'u' })[vowel]);
}

export function splitChain(text, isControl = () => false) {
  const next = /\s+(?:and then|then|phir|फिर)\s+/giu;
  const explicit = text.split(next).map((step) => step.trim().replace(/[,;।]+$/, '')).filter(Boolean);
  if (explicit.length > 1 && !/^(?:subah|सुबह|opening cash)(?:\s|$)/iu.test(text)) return explicit;
  const steps = text.split(/[,;।](?!\p{Nd})/u).map((step) => step.trim()).filter(Boolean);
  const first = steps[0] ?? '';
  if (steps.length > 1 && (navigation.test(first) || press.test(first) || isControl(first))) return steps;
  return [text];
}

function visible(element) {
  if (!element.getClientRects().length || element.closest('[hidden], [inert], [aria-hidden="true"]')) return false;
  const style = getComputedStyle(element);
  return style.visibility === 'visible' && style.pointerEvents !== 'none';
}

function labels(element) {
  const values = [
    ...((element.getAttribute('data-say') ?? '').split(/[|;\n]/)),
    element.getAttribute('aria-label') ?? '',
    element.textContent ?? '',
    element.value && ['button', 'submit'].includes(element.type) ? element.value : '',
    ...Array.from(element.labels ?? [], (label) => label.textContent),
    ...Array.from(element.querySelectorAll('[lang], .view-tab-label'), (node) => node.textContent),
  ];
  return new Set(values.map(speechLabel).filter(Boolean));
}

function activeModal(root) {
  return [...root.querySelectorAll('dialog[open]')].filter(visible).at(-1);
}

function matchControl(root, text, pending) {
  const key = speechLabel(text.replace(press, ''));
  const modal = activeModal(root);
  const controls = [...(modal ?? root).querySelectorAll(controlsSelector)]
    .filter((element) => !element.matches(':disabled, [aria-disabled="true"]') && visible(element))
    .map((element) => ({ element, names: labels(element) }));
  const exact = controls.filter(({ names }) => names.has(key));
  const roman = romanLabel(key);
  const hindi = devanagari.test(key);
  const matches = exact.length ? exact : controls.filter(({ names }) => [...names].some((label) =>
    hindi !== devanagari.test(label) && romanLabel(label) === roman));
  const candidates = matches.map(({ element }) => element);
  const replyActions = candidates.filter((element) => element.closest(replySelector));
  if (replyActions.length) return replyActions;
  return pending && !press.test(text) ? [] : candidates;
}

function closeCurrent(root, closeEars) {
  const ears = root.querySelector('.ears-mode:not([hidden])');
  if (ears && closeEars) {
    ears.querySelector('button').click();
    return true;
  }
  const modal = activeModal(root);
  if (modal) {
    if (!modal.dispatchEvent(new Event('cancel', { cancelable: true }))) return false;
    modal.close();
    return true;
  }
  for (const selector of ['#reply-sheet:not([hidden]) .reply-sheet-header button', '[data-voice="bubble"]:not([hidden]) [data-voice="close"]']) {
    const closeButton = root.querySelector(selector);
    if (!closeButton || !visible(closeButton)) continue;
    closeButton.click();
    return true;
  }
  return false;
}

function scrollCurrent(root, direction) {
  const candidates = [
    root.querySelector('.ears-mode:not([hidden])'),
    activeModal(root),
    root.querySelector('#reply-sheet:not([hidden]) .reply-sheet-body'),
  ];
  const container = candidates.find((element) => element && element.scrollHeight > element.clientHeight);
  const height = container?.clientHeight ?? innerHeight;
  (container ?? window).scrollBy({ top: direction * Math.round(height * 0.75) });
}

function comparable(value) {
  const numeric = value.replace(/[₹,\s]/g, '');
  return /^\d+(?:\.\d+)?$/.test(numeric) ? String(Number(numeric)) : speechLabel(value);
}

export function parseCorrection(text) {
  const line = text.trim().replace(/[.!?।]+$/, '');
  const match = line.match(correction);
  if (match && !/^(?:haan|yes|हाँ|हां)$/iu.test(match[1])) return { before: match[1], after: match[2] };
  const replacement = line.match(change);
  return replacement ? { before: '', after: replacement[1] } : null;
}

export function reviseReview(edit, draft) {
  if (!draft || !reviewIntents.has(draft.intent)) return null;
  const money = /(?:₹\s*)?\p{Nd}+(?:,\p{Nd}{2,3})*(?:\.\p{Nd}{1,2})?/gu;
  if (moneyValue.test(edit.after) && (!edit.before || moneyValue.test(edit.before))) {
    const amounts = [...draft.heard.matchAll(money)];
    const matches = edit.before ? amounts.filter(([amount]) => comparable(amount) === comparable(edit.before)) : amounts;
    if (matches.length !== 1) return null;
    const [value] = matches[0];
    return draft.heard.slice(0, matches[0].index) + edit.after + draft.heard.slice(matches[0].index + value.length);
  }
  if (!edit.before || !/^[\p{L}\p{M}][\p{L}\p{M} .’'-]{0,69}$/u.test(edit.after)) return null;
  const name = edit.before.replace(/[.*+?^$${}()|[\]\\]/g, '\\$&');
  const matches = [...draft.heard.matchAll(new RegExp(
    '(?<![\\p{L}\\p{M}])' + name + '(?=\\s+(?:ko|ne|ke|का|को|ने|के|\\p{Nd})(?:\\s|$|(?<=\\p{Nd})))', 'giu'))];
  if (matches.length !== 1) return null;
  const [value] = matches[0];
  return draft.heard.slice(0, matches[0].index) + edit.after + draft.heard.slice(matches[0].index + value.length);
}

function editReview(root, edit) {
  const fields = [...root.querySelectorAll('input:is([type="text"], [type="number"], [inputmode="decimal"]), select, textarea')]
    .filter((field) => field.closest(reviewSelector) && visible(field) && !field.disabled && !field.readOnly);
  const old = comparable(edit.before);
  const eligible = !old && moneyValue.test(edit.after) ? fields.filter((field) => field.type === 'number'
    || field.inputMode === 'decimal' || moneyValue.test(field.value)) : fields;
  const matches = old ? eligible.filter((field) => comparable(field.selectedOptions?.[0]?.text ?? field.value) === old)
    : eligible.includes(root.activeElement) ? [root.activeElement] : eligible;
  if (!matches.length) return false;
  if (matches.length !== 1) return 'ambiguous';
  const [field] = matches;
  let value = edit.after;
  if (field.tagName === 'SELECT') {
    const options = [...field.options].filter((item) => !item.disabled && comparable(item.text) === comparable(value));
    if (options.length !== 1) return 'ambiguous';
    value = options[0].value;
  } else if (field.type === 'number') {
    value = value.replace(/[₹,\s]/g, '');
    if (!/^\d+(?:\.\d+)?$/.test(value)) return 'ambiguous';
  }
  if (field.maxLength >= 0 && value.length > field.maxLength) return 'ambiguous';
  const previous = field.value;
  field.value = value;
  if (!field.checkValidity()) {
    field.value = previous;
    return 'ambiguous';
  }
  field.dispatchEvent(new Event('input', { bubbles: true }));
  field.dispatchEvent(new Event('change', { bubbles: true }));
  return 'edited';
}

function selectedCustomer(result) {
  if (!result?.ok || result.status !== 'done' || result.intent !== 'balance_query') return null;
  const highlight = result.reply?.highlight ?? result.highlight;
  if (highlight?.type !== 'customer') return null;
  return result.state?.khata?.customers?.find(({ id }) => id === highlight.id)?.name;
}

export function createVoiceRouter(ctx, root = document) {
  async function idle() {
    const deadline = Date.now() + 15000;
    while (ctx.busy() && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 30));
    }
    return !ctx.busy();
  }

  return async function route(text, options = {}) {
    const pending = () => Boolean(ctx.state()?.pending);
    const report = (message) => { ctx.notice(message); return false; };
    const hasControl = (phrase) => matchControl(root, phrase, false).length > 0;
    const steps = pending() ? [text] : splitChain(text, hasControl);
    if (ctx.offline?.() && steps.length > 1) return ctx.send(text, options);
    if (steps.filter((step) => moneyClause.test(step)).length > 1 && !steps.some((step) => press.test(step))) {
      return ctx.send(text, options);
    }
    if (steps.length > 6) return report('Ek baar mein chhe kaam tak boliye.');
    let customer;
    let handled = false;
    for (const [index, original] of steps.entries()) {
      let step = original.trim();
      const key = speechLabel(step);
      if (!key) continue;
      if (upWords.test(key) || downWords.test(key)) {
        scrollCurrent(root, upWords.test(key) ? -1 : 1);
        handled = true;
      } else if ((closeWords.test(key) || backWords.test(key)) && closeCurrent(root, closeWords.test(key))) {
        handled = true;
      } else {
        const edit = parseCorrection(step);
        if (edit && !['galla.batch', 'galla.close_review'].includes(ctx.state()?.pending?.card?.type)) {
          const outcome = editReview(root, edit);
          if (outcome === 'ambiguous') return report('Kaunsi rakam ya naam badalna hai? Saaf boliye.');
          if (outcome === 'edited') {
            ctx.notice('Badal diya. Dekhkar aage badhiye.');
            return true;
          }
          if (pending()) {
            const draft = ctx.reviewDraft?.();
            const revised = reviseReview(edit, draft);
            if (revised) step = revised;
            else if (reviewIntents.has(draft?.intent)) return report('Jo naam ya rakam suni thi, woh poori boliye.');
          }
        }

        const spokenActions = matchControl(root, step, pending());
        if (spokenActions.length > 1) return report('Is naam ke kai button hain. Poora naam boliye.');
        const command = spokenActions[0]?.dataset.voiceCommand;
        const spokenNavigation = !ctx.offline?.() && spokenActions[0]?.dataset.view && navigation.test(key) && !press.test(step);
        if (spokenActions.length === 1 && !command && !spokenNavigation) {
          spokenActions[0].click();
          await Promise.resolve();
          const finished = await idle();
          if (!finished) return report('Agla kaam bolne se pehle pehla kaam poora hone dijiye.');
          handled = true;
        } else {
          if (press.test(step) && !command) return report('Yeh button is screen par nahi mila.');
          if (closeWords.test(key)) return report('Band karne ke liye kuch khula nahi hai.');
          if (index > 0 && reminder.test(key) && !command) {
            if (!customer) return report('Kiska reminder bhejna hai? Naam boliye.');
            step = customer + ' ko reminder bhejo';
          }
          const result = await ctx.send(command ?? step, {
            ...options,
            pendingId: spokenActions[0]?.dataset.pendingId || options.pendingId,
            liveResult: steps.length > 1 ? true : options.liveResult,
          });
          if (result === false) return handled;
          handled = true;
          if (steps.length === 1) return result;
          if (result?.ok === false || result?.status === 'failed' || result?.status === 'asked') return true;
          customer = selectedCustomer(result);
        }
      }
      if (pending() && index < steps.length - 1) return true;
    }
    return handled;
  };
}
