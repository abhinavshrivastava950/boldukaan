import assert from 'node:assert/strict';
import { test } from 'node:test';
import { voiceBarFrame } from '../js/voice/bar.js';

test('a voice turn shows the live transcript, the final transcript, and the temporary reply', () => {
  assert.deepEqual(voiceBarFrame({}), ['idle', '']);
  assert.deepEqual(voiceBarFrame({ waking: true }), ['wake', 'Boliye, sun raha hoon.']);
  assert.deepEqual(voiceBarFrame({ listening: true, transcript: 'Ramesh ko' }), ['listening', 'Ramesh ko']);
  assert.deepEqual(voiceBarFrame({ heard: true, thinking: true, transcript: 'Ramesh ko 200 udhaar' }),
    ['listening', 'Ramesh ko 200 udhaar']);
  assert.deepEqual(voiceBarFrame({ thinking: true, transcript: 'Ramesh ko 200 udhaar' }),
    ['thinking', 'Ramesh ko 200 udhaar']);
  assert.deepEqual(voiceBarFrame({ speaking: true, reply: '₹200 likhun?' }), ['speaking', '₹200 likhun?']);
  assert.deepEqual(voiceBarFrame({ reply: '₹200 likhun?' }), ['reply', '₹200 likhun?']);
});

test('a voice error stays visible over the previous reply', () => {
  assert.deepEqual(voiceBarFrame({ error: 'Speech connection lost. Retrying…', reply: 'Previous reply' }),
    ['error', 'Speech connection lost. Retrying…']);
});
