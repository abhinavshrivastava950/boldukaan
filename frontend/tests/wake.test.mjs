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
