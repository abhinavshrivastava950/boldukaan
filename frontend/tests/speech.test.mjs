import assert from 'node:assert/strict';
import { test } from 'node:test';

let recognizer;
globalThis.matchMedia = () => ({ matches: false });
globalThis.SpeechRecognition = class {
  constructor() { recognizer = this; }
  start() { this.onstart(); }
  abort() { this.onend(); }
};
const { Speaker, VoiceInput, speechChunks } = await import('../js/voice/speech.js');

function result(text, isFinal = false) {
  return Object.assign([{ transcript: text }], { isFinal });
}

function input() {
  const previews = [];
  const finals = [];
  const voice = new VoiceInput({
    onListening() {}, onError() {}, onEnd() {},
    onTranscript: (text) => previews.push(text),
    onFinal: (text) => finals.push(text),
  });
  return { voice, previews, finals };
}

test('continuous listening emits each final segment once without waiting for onend', () => {
  const { voice, previews, finals } = input();
  voice.start({ continuous: true });
  assert.equal(recognizer.continuous, true);
  const wake = result('Hey Bol Dukaan', true);
  const next = result('aaj ki bikri', true);
  recognizer.onresult({ resultIndex: 0, results: [result('Hey Bol')] });
  recognizer.onresult({ resultIndex: 0, results: [wake, result('aaj ki')] });
  recognizer.onresult({ resultIndex: 1, results: [wake, next] });
  recognizer.onresult({ resultIndex: 0, results: [wake, next, result('stock')] });
  assert.deepEqual(previews, ['Hey Bol', 'aaj ki', 'stock']);
  assert.deepEqual(finals, ['Hey Bol Dukaan', 'aaj ki bikri']);
  assert.equal(voice.active, true);
  recognizer.onend();
  assert.deepEqual(finals, ['Hey Bol Dukaan', 'aaj ki bikri']);
});

test('one-shot dictation returns a final only when recognition ends', () => {
  const { voice, finals } = input();
  voice.start();
  assert.equal(recognizer.continuous, false);
  recognizer.onresult({ resultIndex: 0, results: [result('Ramesh', true)] });
  assert.deepEqual(finals, []);
  recognizer.onend();
  assert.deepEqual(finals, ['Ramesh']);
});

test('Hindi replies use the preferred Hindi voice and stay in one speaking turn across chunks', () => {
  const english = { lang: 'en-IN', name: 'English' };
  const local = { lang: 'hi-IN', name: 'Hindi local', localService: true };
  const swara = { lang: 'hi-IN', name: 'Microsoft Swara Online' };
  const spoken = [];
  globalThis.speechSynthesis = {
    addEventListener() {}, getVoices: () => [english, local, swara],
    speak: (item) => spoken.push(item), cancel() {},
  };
  globalThis.SpeechSynthesisUtterance = class {
    constructor(text) { this.text = text; }
  };
  const speaker = new Speaker();
  speaker.setLanguage('en-IN');
  const changes = [];
  speaker.onSpeakingChange = (value) => changes.push(value);
  const long = 'रमेश के खाते में दो सौ रुपये लिख दिए। '.repeat(20).trim();
  speaker.speak(long);
  assert.equal(spoken[0].voice, swara);
  assert.equal(spoken[0].lang, 'hi-IN');
  const chunks = speechChunks(long);
  assert.ok(chunks.length > 1);
  for (let i = 0; i < chunks.length; i++) {
    assert.equal(spoken[i].text, chunks[i]);
    assert.equal(speaker.speaking, true);
    spoken[i].onend();
  }
  assert.equal(spoken.map(({ text }) => text).join(' '), long);
  assert.deepEqual(changes, [true, false]);
  speaker.speak(long);
  speaker.cancel();
  spoken.at(-1).onend();
  speaker.muted = true;
  speaker.speak(long);
  assert.equal(spoken.length, chunks.length + 1);
});
