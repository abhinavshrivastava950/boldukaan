import { spokenAliases } from '../ui.js';

const fallback = [
  ['hi-IN', 'हिन्दी'], ['en-IN', 'English'], ['kn-IN', 'ಕನ್ನಡ'], ['ta-IN', 'தமிழ்'],
  ['te-IN', 'తెలుగు'], ['mr-IN', 'मराठी'], ['bn-IN', 'বাংলা'], ['gu-IN', 'ગુજરાતી'],
  ['pa-IN', 'ਪੰਜਾਬੀ'], ['ml-IN', 'മലയാളം'],
  ['sd-IN', 'सिंधी'], ['mwr-IN', 'मारवाड़ी'],
];
const labels = new Map(fallback);
const hindiNames = new Intl.DisplayNames('hi', { type: 'language' });
const englishNames = new Intl.DisplayNames('en', { type: 'language' });

export function speechLanguageOption([locale, label]) {
  const code = locale.split('-')[0];
  const option = new Option(label, locale);
  option.dataset.say = spokenAliases(label, hindiNames.of(code), englishNames.of(code));
  return option;
}

// The new packs accept Devanagari, and browser replies are written in Hindi.
export function browserSpeechLocale(locale) {
  return ['sd', 'mwr'].includes(locale.toLowerCase().split('-')[0]) ? 'hi-IN' : locale;
}

export function speechLanguages(languages) {
  if (!Array.isArray(languages)) return fallback;
  const supported = new Map();
  for (const entry of languages) {
    const code = typeof entry === 'string' ? entry : entry?.locale ?? entry?.tag ?? entry?.code ?? entry?.id;
    if (typeof code !== 'string') continue;
    const match = fallback.find(([locale]) => locale === code || locale.split('-')[0] === code);
    const locale = match?.[0] ?? (/^[a-z]{2,3}-[A-Z]{2}$/.test(code) ? code : null);
    if (!locale) continue;
    supported.set(locale, entry?.label ?? entry?.native_name ?? entry?.name ?? labels.get(locale) ?? locale);
  }
  return supported.size ? [...supported] : fallback;
}
