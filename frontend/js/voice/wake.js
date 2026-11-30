import { speechLabel } from './router.js';

const words = [
  'hey boldukaan', 'hey bol dukaan', 'hey bol dukan', 'hey boldukan', 'hey dukaan', 'hey dukan',
  'suno dukaan', 'suno dukan', 'bol dukaan', 'bol dukan',
  'हे बोल दुकान', 'हे बोलदुकान', 'सुनो दुकान', 'बोल दुकान',
  'है बोल दुकान', 'हेय बोल दुकान', 'हे बोलो दुकान', 'है बोलो दुकान', 'हेय बोलो दुकान', 'बोलो दुकान',
  'ही बोल दुकान', 'के बोल दुकान', 'ही बोल्ड दुकान', 'हे बोल्ड दुकान', 'है बोल्ड दुकान', 'हेय बोल्ड दुकान',
  'হে বোল দুকান', 'ಹೇ ಬೋಲ್ ದುಕಾನ', 'ஹே போல் துகான்', 'ഹേ ബോൾ ദുകാൻ', 'ਸੁਨੋ ਦੁਕਾਨ',
  'હે બોલ દુકાન', 'સુનો દુકાન', 'બોલ દુકાન', 'બોલ દુકાન',
  'হে বোল দোকান', 'সুনো দোকান', 'বোল দোকান', 'বোল দুকান',
  'ಹೇ ಬೋಲ್ ದುಕಾನ್', 'ಸುನೋ ದುಕಾನ್', 'ಬೋಲ್ ದುಕಾನ್', 'ಬೋಲ್ ದುಕಾನ',
  'ஹே போல் துகான்', 'சுனோ துகான்', 'போல் துகான்', 'போல் டுகான்',
  'హే బోల్ దుకాన్', 'సునో దుకాన్', 'బోల్ దుకాన్',
  'ਹੇ ਬੋਲ ਦੁਕਾਨ', 'ਸੁਣੋ ਦੁਕਾਨ', 'ਬੋਲ ਦੁਕਾਨ',
  'ഹേ ബോൽ ദുകാൻ', 'സുനോ ദുകാൻ', 'ബോൽ ദുകാൻ',
  'بول دکان', 'ھی بول دکان', 'سنو دکان',
];
const separator = String.raw`[\s\p{P}\u200C\u200D]`;
function pattern(aliases) {
  const prefixes = [...new Set(aliases)].sort((a, b) => b.length - a.length)
    .map((word) => word.replaceAll(' ', String.raw`\s*`));
  return new RegExp('^(?:' + prefixes.join('|') + ')(?=$|' + separator + ')' + separator + '*', 'iu');
}
const siteWake = pattern(words);
const bhaiyaWake = pattern([...words, 'bhaiya', 'bhayya', 'भैया', 'भइया']);
const romanCues = new Set(['a', 'ay', 'hey', 'he', 'hi', 'ke', 'ok', 'okay', 'suno']);
const reportedSpeech = new Set(['said', 'says', 'told', 'bola', 'kaha', 'बोला', 'कहा']);
const brand = 'boldukan';
const speechStops = new Set(['ruko', 'रुको', 'bas', 'बस']);
const replyCommands = new Set([
  'haan', 'han', 'हाँ', 'हां', 'nahi', 'nahin', 'नहीं', 'नही',
  'galat ho gaya', 'गलत हो गया', 'undo', 'wapas', 'vapas', 'वापस', ...speechStops,
]);

export function isSpeechStop(text) {
  return speechStops.has(speechLabel(text));
}

function oneEditAway(key) {
  if (!key.startsWith('b') || Math.abs(key.length - brand.length) > 1) return false;
  const mismatch = [...key].findIndex((letter, index) => letter !== brand[index]);
  if (mismatch === -1) return key.length === brand.length - 1;
  return key.slice(mismatch + Number(key.length >= brand.length))
    === brand.slice(mismatch + Number(brand.length >= key.length));
}

function fuzzyEnd(words, start) {
  const first = romanCues.has(words[start][0].toLowerCase()) ? start + 1 : start;
  const candidates = [];
  let key = '';
  for (const word of words.slice(first, first + 3)) {
    if (!/^[a-z]+$/i.test(word[0])) break;
    key += word[0].toLowerCase();
    candidates.push({ key: key.replaceAll('aa', 'a').replaceAll('oo', 'u'), end: word.index + word[0].length });
  }
  return (candidates.find(({ key }) => key === brand) ?? candidates.find(({ key }) => oneEditAway(key)))?.end;
}

export function stripWake(text, wake) {
  const prefix = wake === 'bhaiya' ? bhaiyaWake : siteWake;
  const tokens = [...text.matchAll(/[\p{L}\p{M}\p{N}]+/gu)].slice(0, 7);
  for (const [i, word] of tokens.slice(0, 4).entries()) {
    if (reportedSpeech.has(word[0].toLowerCase())) return null;
    const exact = text.slice(word.index).match(prefix);
    if (exact) return text.slice(word.index + exact[0].length).trim();
    const end = fuzzyEnd(tokens, i);
    if (end !== undefined) return text.slice(end).replace(/^[\s\p{P}]+/u, '').trim();
  }
  return null;
}

export function createWakeGate(now = () => performance.now()) {
  let until = 0;
  function allowsBare(text, replyOpen) {
    return now() < until || (replyOpen && replyCommands.has(speechLabel(text)));
  }
  return {
    arm(milliseconds = 10000) { until = now() + milliseconds; },
    reset() { until = 0; },
    get armed() { return now() < until; },
    preview(text, wake, replyOpen = false) {
      return allowsBare(text, replyOpen) || stripWake(text, wake) !== null;
    },
    accept(text, wake, replyOpen = false) {
      const command = stripWake(text, wake);
      if (command === '') {
        this.arm();
        return { ready: true };
      }
      if (command === null && !allowsBare(text, replyOpen)) return {};
      this.reset();
      return { command: command ?? text };
    },
  };
}
