import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createWakeGate, isSpeechStop, stripWake } from '../js/voice/wake.js';

test('recognizes a wake word and command in Roman and regional scripts', () => {
  const gate = createWakeGate();
  for (const prefix of ['Hey BolDukaan', 'Suno Dukaan', 'बोल दुकान', 'હે બોલ દુકાન', 'బోల్ దుకాన్']) {
    assert.deepEqual(gate.accept(prefix + ', khata kholo', 'BolDukaan'), { command: 'khata kholo' });
  }
  assert.deepEqual(gate.accept('boldukaanwala khata kholo', 'BolDukaan'), {});
  assert.deepEqual(gate.accept('bhaiya, khata kholo', 'bhaiya'), { command: 'khata kholo' });
});

test('recognizes wake variants in the first four words and preserves the original command', () => {
  for (const phrase of [
    'hey bold ukaan', 'a bol dukaan', 'ok, bol dukaan', 'hey dukaan', 'hey bol dukan',
    'hey bol dukhan', 'hey boldkaan', 'hey bolldukaan', 'hey bol dookaan',
    'हे बोलो दुकान', 'है बोल दुकान', 'हेय बोलो दुकान', 'ही बोल्ड दुकान', 'ke bold ukaan',
    'હે બોલદુકાન', 'হে বোল দুকান', 'ಹೇ ಬೋಲ್ ದುಕಾನ', 'ஹே போல் துகான்', 'హే బోల్ దుకాన్‌',
    'ਸੁਨੋ ਦੁਕਾਨ', 'ഹേ ബോൾ ദുകാൻ', 'um so actually hey boldukaan',
  ]) {
    assert.equal(stripWake(phrase, 'BolDukaan'), '', phrase);
    assert.equal(stripWake(phrase + ', Ramesh ko 200 उधार likho.', 'BolDukaan'),
      'Ramesh ko 200 उधार likho.', phrase);
  }
  for (const phrase of [
    'dukaan band karo', 'dukaan ka hisaab', 'बोल्ड दुकान का हिसाब', 'hey, chai do', 'doodh dukaan pe bhejo',
    'main abhi peeche hoon hey boldukaan', 'boldukaanwala khata kholo', 'Ramesh said hey BolDukaan yesterday',
    'open my shop', 'aaj dukaan jaldi kholna', 'bold account entry', 'सुनो दुकानदार से पूछो', 'दुकान का हिसाब',
    'દુકાન બંધ કરો', 'দোকান বন্ধ করো', 'ಅಂಗಡಿ ಮುಚ್ಚಿ', 'கடையை மூடு', 'దుకాణం మూసేయి', 'ਦੁਕਾਨ ਬੰਦ ਕਰੋ', 'കട അടയ്ക്കൂ',
  ]) {
    assert.equal(stripWake(phrase, 'BolDukaan'), null, phrase);
  }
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
  for (const text of ['haan', 'Nahi.', 'galat ho gaya', 'undo', 'wapas', 'ruko', 'bas', 'हाँ।', 'नहीं', 'गलत हो गया', 'वापस']) {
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

test('only standalone stop utterances interrupt speech', () => {
  for (const text of ['Ruko!', 'bas', 'रुको।', 'बस']) assert.equal(isSpeechStop(text), true, text);
  for (const text of ['bas 500', 'ruko zara', 'haan', '']) assert.equal(isSpeechStop(text), false, text);
});

// Google Web Speech transcripts from the Wave 6 neural-voice WAV fixtures.
const recordedAsr = [
  ["01_wake_hi_alone.wav", "wake", {"hi-IN": "ही बोल दुकान", "en-IN": "he bol Dukaan"}],
  ["02_wake_hi_udhaar.wav", "wake", {"hi-IN": "ही बोल दुकान रमेश को आईएस 200 उधर लिखो", "en-IN": "he bol dukaan Ramesh ko Rs 200 Udhar likho"}],
  ["03_haan_hi.wav", "reply", {"hi-IN": "हां", "en-IN": "han"}],
  ["04_wake_hi_khata.wav", "wake", {"hi-IN": "ही बोल दुकान खाता खोलो", "en-IN": "he bol dukaan Khata kholo"}],
  ["05_wake_hi_hisaab.wav", "wake", {"hi-IN": "ही बोल दुकान आज दिन का हिसाब कितना हुआ", "en-IN": "he bol dukaan Aaj Din Ka hisab Kitna hua"}],
  ["06_wake_mix_stock.wav", "wake", {"hi-IN": "ही बोल दुकान स्टॉक में 10 किलो चावल ऐड करो", "en-IN": "he bol dukan stock Mein 10 kilo chawal add karo"}],
  ["07_wake_mix_return.wav", "wake", {"hi-IN": "के बोल दुकान शर्मा ने वह वापस कर दिया उसके बदले गेहूं ले गया", "en-IN": "ke bol dukaan Sharma Ne vah Wapas kar diya Uske Badle gehun Le Gaya"}],
  ["08_wake_hi_close.wav", "wake", {"hi-IN": "ही बोल दुकान सुबह 5:07 है दूध वाले को 260 दिए रमेश ने 150 पुराना उधर कैश दिया और अब गले में 4200 है", "en-IN": "he bol dukaan Subah 5:07 Hai dudh Wale Ko 260 Diye Ramesh Ne 150 purana Udhar cash Diya aur ab Gale Mein 4200 Hai"}],
  ["09_wake_en_stock.wav", "wake", {"en-IN": "hey bol dukaan at 10 kg rice in the stock", "hi-IN": "ही बोल दुकान एट 10 केजी राइस इन थे स्टॉक"}],
  ["10_wake_en_query.wav", "wake", {"en-IN": "he bol dukaan how much does Ramesh o", "hi-IN": "ही बोल दुकान हाउ मच दोएस रमेश तो"}],
  ["11_wake_hinglish_payment.wav", "wake", {"en-IN": "he bol dukaan Sita ne 10050 diye", "hi-IN": "ही बोल दुकान सीता ने 10050 दिए"}],
  ["12_neg_hi_dukaan_band.wav", "ignored", {"hi-IN": "आज दुकान जल्दी बंद करनी है", "en-IN": "Aaj dukaan jaldi band karni hai"}],
  ["13_neg_en_busy.wav", "ignored", {"en-IN": "the shop is very busy today", "hi-IN": "थे शॉप इस वेरी बिजी टुडे"}],
  ["14_wake_gu_udhaar.wav", "wake", {"gu-IN": "હે બોલ દુકાન રમેશ ને 200 રૂપિયા ઉધાર લખો"}],
  ["15_undo_hi.wav", "reply", {"hi-IN": "गलत हो गया", "en-IN": "galat ho gaya"}],
  ["16_ruko_hi.wav", "stop", {"hi-IN": "रुको", "en-IN": "ruko"}],
  ["17_wake_pause_then_command.wav", "wake", {"hi-IN": "ही बोल दुकान रमेश का कितना बाकी है", "en-IN": "he bol dukaan Ramesh ka Kitna Baki Hai"}],
  ["18_ok_boldukaan_upi.wav", "wake", {"hi-IN": null, "en-IN": null}],
  ["19_wake_kn_khata.wav", "wake", {"kn-IN": "ಹೇ ಬೋಲ್ ದುಕಾನ್ ಖಾತೆ ತೋರಿಸಿ"}],
  ["20_wake_mr_udhaar.wav", "wake", {"mr-IN": "हे बोल दुकान रमेशला ₹200 उधार लिहा"}],
];

test('handles every recorded ASR transcript and the two missing results', () => {
  for (const [file, expected, transcripts] of recordedAsr) {
    for (const [locale, raw] of Object.entries(transcripts)) {
      const label = file + ' ? ' + locale;
      const text = raw ?? '';
      const gate = createWakeGate();
      const command = raw && expected === 'wake' ? raw.split(' ').slice(3).join(' ') : null;
      assert.equal(stripWake(text, 'BolDukaan'), command, label);
      assert.equal(gate.preview(text, 'BolDukaan'), command !== null, label);
      if (command !== null) {
        assert.deepEqual(gate.accept(text, 'BolDukaan'), command ? { command } : { ready: true }, label);
      } else {
        assert.deepEqual(gate.accept(text, 'BolDukaan'), {}, label);
      }
      if (expected === 'reply' || expected === 'stop') {
        assert.deepEqual(gate.accept(text, 'BolDukaan', true), { command: text }, label);
        assert.equal(isSpeechStop(text), expected === 'stop', label);
      }
      if (raw && file.startsWith('17_')) {
        const wakeOnly = raw.split(' ').slice(0, 3).join(' ');
        assert.deepEqual(gate.accept(wakeOnly, 'BolDukaan'), { ready: true }, label);
        assert.deepEqual(gate.accept(command, 'BolDukaan'), { command }, label);
      }
    }
  }
});
