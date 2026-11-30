import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createWakeGate } from '../js/voice/wake.js';

test('recognizes a wake word and command in Roman and regional scripts', () => {
  const gate = createWakeGate();
  for (const prefix of ['Hey BolDukaan', 'Suno Dukaan', 'बोल दुकान', 'હે બોલ દુકાન', 'బోల్ దుకాన్']) {
    assert.deepEqual(gate.accept(prefix + ', khata kholo', 'BolDukaan'), { command: 'khata kholo' });
  }
  assert.deepEqual(gate.accept('boldukaanwala khata kholo', 'BolDukaan'), {});
  assert.deepEqual(gate.accept('bhaiya, khata kholo', 'bhaiya'), { command: 'khata kholo' });
});

test('a wake-only cue opens a single, time-limited command turn', () => {
  let time = 0;
  const gate = createWakeGate(() => time);
  assert.equal(gate.preview('background conversation', 'BolDukaan'), false);
  assert.deepEqual(gate.accept('Suno Dukaan!', 'BolDukaan'), { ready: true });
  assert.equal(gate.preview('khata kholo', 'BolDukaan'), true);
  assert.deepEqual(gate.accept('khata kholo', 'BolDukaan'), { command: 'khata kholo' });
  assert.deepEqual(gate.accept('haan', 'BolDukaan'), {});
  gate.arm(15000);
  time = 15001;
  assert.deepEqual(gate.accept('haan', 'BolDukaan'), {});
});

test('an armed follow-up accepts a bare command and expires after ten seconds', () => {
  let time = 0;
  const gate = createWakeGate(() => time);
  gate.arm();
  time = 9999;
  assert.equal(gate.preview('aaj ki bikri', 'BolDukaan', true), true);
  assert.deepEqual(gate.accept('aaj ki bikri', 'BolDukaan', true), { command: 'aaj ki bikri' });
  assert.equal(gate.armed, false);

  gate.arm();
  time += 10000;
  assert.equal(gate.preview('aaj ki bikri', 'BolDukaan', true), false);
  assert.deepEqual(gate.accept('aaj ki bikri', 'BolDukaan', true), {});
});

test('an open reply still allows exact confirmations, undo and back after the window expires', () => {
  let time = 0;
  const gate = createWakeGate(() => time);
  gate.arm();
  time = 10000;
  for (const text of ['haan', 'Nahi.', 'galat ho gaya', 'undo', 'wapas', 'हाँ।', 'नहीं', 'गलत हो गया', 'वापस']) {
    assert.equal(gate.preview(text, 'BolDukaan', true), true, text);
    assert.deepEqual(gate.accept(text, 'BolDukaan', true), { command: text }, text);
    assert.equal(gate.preview(text, 'BolDukaan', false), false, text);
    assert.deepEqual(gate.accept(text, 'BolDukaan', false), {}, text);
  }
  for (const text of ['galat ho gaya kal', 'haan aaj ki bikri', 'stock dekho']) {
    assert.equal(gate.preview(text, 'BolDukaan', true), false, text);
    assert.deepEqual(gate.accept(text, 'BolDukaan', true), {}, text);
  }
});
