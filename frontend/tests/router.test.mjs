import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createVoiceRouter, parseCorrection, reviseReview, speechLabel, splitChain } from '../js/voice/router.js';

test('separates deliberate chains without splitting money or item lists', () => {
  assert.deepEqual(splitChain('khata kholo, Ramesh ka hisaab dikhao, reminder bhejo'),
    ['khata kholo', 'Ramesh ka hisaab dikhao', 'reminder bhejo']);
  assert.deepEqual(splitChain('aaj 1,500 cash, 20 online'), ['aaj 1,500 cash, 20 online']);
  assert.deepEqual(splitChain('do Maggi, ek Bread'), ['do Maggi, ek Bread']);
  assert.deepEqual(splitChain('सुबह 500 थे फिर 200 दिए'), ['सुबह 500 थे फिर 200 दिए']);
});

test('normalizes labels without dropping Indic marks and detects corrections', () => {
  assert.equal(speechLabel('हाँ ✓'), 'हाँ');
  assert.equal(speechLabel('खाता दिखाओ।'), 'खाता दिखाओ');
  assert.deepEqual(parseCorrection('260 nahi 250'), { before: '260', after: '250' });
  assert.deepEqual(parseCorrection('Ramesh नहीं Mohan'), { before: 'Ramesh', after: 'Mohan' });
  assert.deepEqual(parseCorrection('badal do 250'), { before: '', after: '250' });
  assert.equal(parseCorrection('nahi'), null);
});

test('matches spoken Devanagari to Roman control labels without swallowing a Khata summary', async (t) => {
  const clicked = [];
  const globalStyle = globalThis.getComputedStyle;
  globalThis.getComputedStyle = () => ({ visibility: 'visible', pointerEvents: 'auto' });
  t.after(() => {
    if (globalStyle) globalThis.getComputedStyle = globalStyle;
    else delete globalThis.getComputedStyle;
  });
  const control = (textContent, say, dataset = {}) => ({
    textContent, dataset, getAttribute: (name) => name === 'data-say' ? say : null,
    getClientRects: () => [{}], matches: () => false, closest: () => null,
    querySelectorAll: () => [], click: () => clicked.push(textContent),
  });
  const controls = [
    control('Khata', 'khata', { view: 'khata' }),
    control('60 second demo dekhein', 'demo dikhaen|sekends ka demo dikhaen|sekands ka demo dikhaen'),
  ];
  const sent = [];
  const route = createVoiceRouter({
    state: () => ({}), busy: () => false,
    send: (text) => { sent.push(text); return true; },
  }, {
    querySelectorAll: (selector) => selector === 'dialog[open]' ? [] : controls,
  });
  for (const utterance of ['खाता', 'डेमो दिखाएं', 'सेकेंड्स का डेमो दिखाएं', 'सेकंड्स का डेमो दिखाएँ']) {
    await route(utterance, { source: 'voice' });
  }
  assert.deepEqual(clicked, ['Khata', ...Array(3).fill('60 second demo dekhein')]);
  await route('खाते का हिसाब दिखाएं', { source: 'voice' });
  assert.deepEqual(sent, ['खाते का हिसाब दिखाएं']);
});

test('revises only an unambiguous amount or fully spoken customer in a credit draft', () => {
  const draft = { intent: 'credit_amount', heard: 'Ramesh ko ₹260 udhaar likho' };
  assert.equal(reviseReview({ before: '260', after: '250' }, draft), 'Ramesh ko 250 udhaar likho');
  assert.equal(reviseReview({ before: '', after: '250' }, draft), 'Ramesh ko 250 udhaar likho');
  assert.equal(reviseReview({ before: 'Ramesh', after: 'Mohan' }, draft), 'Mohan ko ₹260 udhaar likho');
  assert.equal(reviseReview({ before: 'Ramesh', after: 'Mohan' },
    { ...draft, heard: 'Ramesh Kumar ko ₹260 udhaar likho' }), null);
});

function harness(send) {
  const log = [];
  const root = { querySelector: () => null, querySelectorAll: () => [] };
  let state = {};
  const route = createVoiceRouter({
    state: () => state,
    busy: () => false,
    notice: (text) => log.push(['notice', text]),
    send(text, options) {
      log.push([text, options]);
      return send(text, (next) => { state = next; });
    },
  }, root);
  return { route, log };
}

test('stops chaining when a step needs confirmation', async () => {
  const { route, log } = harness((text, setState) => {
    if (text.includes('udhaar')) {
      setState({ pending: { kind: 'confirm' } });
      return { ok: true, status: 'asked' };
    }
    return { ok: true, status: 'done' };
  });
  await route('khata kholo, Ramesh ko 200 udhaar likho, stock dikhao', { source: 'voice' });
  assert.deepEqual(log.map(([phrase]) => phrase), ['khata kholo', 'Ramesh ko 200 udhaar likho']);
});

test('keeps multiple financial entries together for the engine batch review', async () => {
  const { route, log } = harness(() => ({ ok: true, status: 'asked' }));
  const utterance = 'galla kholo, subah 500 the, doodh wale ko 260 diye, ab galle mein 4200 hain';
  await route(utterance, { source: 'voice' });
  assert.deepEqual(log.map(([phrase]) => phrase), [utterance]);
});

test('carries only a confirmed customer identity into a chained reminder', async () => {
  const { route, log } = harness((text) => text.startsWith('Ramesh') ? {
    ok: true, status: 'done', intent: 'balance_query', highlight: { type: 'customer', id: 42 },
    state: { khata: { customers: [{ id: 42, name: 'Ramesh Kumar' }] } },
  } : { ok: true, status: 'done' });
  await route('khata kholo, Ramesh ka hisaab dikhao, reminder bhejo');
  assert.equal(log.at(-1)[0], 'Ramesh Kumar ko reminder bhejo');
  log.length = 0;
  await route('khata kholo, reminder bhejo');
  assert.equal(log.at(-1)[0], 'notice');
});
