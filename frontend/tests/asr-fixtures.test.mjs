import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { createWakeGate, isSpeechStop, stripWake } from '../js/voice/wake.js';

const corpus = new URL('../../backend/tests/phrases_asr.tsv', import.meta.url);
const rows = readFileSync(corpus, 'utf8').trimEnd().split(/\r?\n/).slice(1);

for (const row of rows) {
  const [clip, locale, raw, wake, command] = row.split('\t');
  test(`${clip} (${locale})`, { skip: !raw }, () => {
    assert.equal(stripWake(raw, 'site'), wake ? command : null);
    if (clip.startsWith('03_')) {
      const gate = createWakeGate(() => 0);
      assert.deepEqual(gate.accept(raw, 'site', false), {});
      assert.deepEqual(gate.accept(raw, 'site', true), { command: raw });
    }
    if (clip.startsWith('16_')) assert.equal(isSpeechStop(raw), true);
  });
}
