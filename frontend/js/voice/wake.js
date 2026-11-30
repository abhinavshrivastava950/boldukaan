import { speechLabel } from './router.js';

const words = [
  'hey boldukaan', 'hey bol dukaan', 'hey bol dukan', 'hey boldukan',
  'suno dukaan', 'suno dukan', 'bol dukaan', 'bol dukan',
  'हे बोल दुकान', 'हे बोलदुकान', 'सुनो दुकान', 'बोल दुकान',
  'હે બોલ દુકાન', 'સુનો દુકાન', 'બોલ દુકાન', 'બોલ દુકાન',
  'হে বোল দোকান', 'সুনো দোকান', 'বোল দোকান', 'বোল দুকান',
  'ಹೇ ಬೋಲ್ ದುಕಾನ್', 'ಸುನೋ ದುಕಾನ್', 'ಬೋಲ್ ದುಕಾನ್', 'ಬೋಲ್ ದುಕಾನ',
  'ஹே போல் துகான்', 'சுனோ துகான்', 'போல் துகான்', 'போல் டுகான்',
  'హే బోల్ దుకాన్', 'సునో దుకాన్', 'బోల్ దుకాన్',
  'ਹੇ ਬੋਲ ਦੁਕਾਨ', 'ਸੁਣੋ ਦੁਕਾਨ', 'ਬੋਲ ਦੁਕਾਨ',
  'ഹേ ബോൽ ദുകാൻ', 'സുനോ ദുകാൻ', 'ബോൽ ദുകാൻ',
  'بول دکان', 'ھی بول دکان', 'سنو دکان',
];
const separator = String.raw`[\s\p{P}]`;
function pattern(aliases) {
  const prefixes = [...new Set(aliases)].sort((a, b) => b.length - a.length)
    .map((word) => word.replaceAll(' ', String.raw`\s*`));
  return new RegExp('^(?:' + prefixes.join('|') + ')(?=$|' + separator + ')' + separator + '*', 'iu');
}
const siteWake = pattern(words);
const bhaiyaWake = pattern([...words, 'bhaiya', 'bhayya', 'भैया', 'भइया']);
const replyCommands = new Set([
  'haan', 'han', 'हाँ', 'हां', 'nahi', 'nahin', 'नहीं', 'नही',
  'galat ho gaya', 'गलत हो गया', 'undo', 'wapas', 'vapas', 'वापस',
]);

export function stripWake(text, wake) {
  const prefix = wake === 'bhaiya' ? bhaiyaWake : siteWake;
  const match = text.trimStart().match(prefix);
  return match ? text.trimStart().slice(match[0].length).trim() : null;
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
