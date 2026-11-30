import { browserSpeechLocale } from './languages.js';

const Recognition = globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition;

export class VoiceInput {
  constructor(handlers) {
    this.handlers = handlers;
    this.lang = 'hi-IN';
    this.listening = false;
    this.session = null;
  }

  get supported() {
    return Boolean(Recognition);
  }

  get active() {
    return this.session !== null;
  }

  start({ continuous = false } = {}) {
    if (!Recognition || this.active) return;
    const rec = new Recognition();
    rec.lang = browserSpeechLocale(this.lang);
    rec.interimResults = true;
    rec.continuous = continuous;
    const session = { rec, cancelled: false, failed: false, stopRequested: false, final: '', delivered: 0 };
    this.session = session;

    rec.onstart = () => {
      if (session.cancelled) return;
      this.listening = true;
      this.handlers.onListening(true);
      if (session.stopRequested) rec.stop();
    };
    rec.onresult = (event) => {
      if (session.cancelled || session.failed) return;
      const final = [];
      const interim = [];
      const first = continuous ? Math.max(event.resultIndex ?? 0, session.delivered) : 0;
      for (let i = first; i < event.results.length; i++) {
        const result = event.results[i];
        const text = result[0].transcript.trim();
        if (result.isFinal) {
          final.push(text);
          if (continuous) session.delivered = i + 1;
        } else interim.push(text);
      }
      session.final = final.join(' ').trim();
      if (continuous && session.final) {
        this.handlers.onFinal(session.final);
        if (session.cancelled || session.failed) return;
      }
      const preview = (continuous ? interim : [...final, ...interim]).join(' ').trim();
      if (preview) this.handlers.onTranscript(preview);
    };
    rec.onerror = ({ error }) => {
      if (session.cancelled) return;
      session.failed = true;
      this.handlers.onError(error);
    };
    rec.onend = () => {
      if (this.session !== session) return;
      this.session = null;
      this.listening = false;
      this.handlers.onListening(false);
      if (!continuous && !session.cancelled && !session.failed && session.final) this.handlers.onFinal(session.final);
      this.handlers.onEnd();
    };

    try {
      rec.start();
    } catch {
      this.session = null;
      this.handlers.onError('start-failed');
      this.handlers.onEnd();
    }
  }

  stop() {
    const session = this.session;
    if (!session || session.stopRequested) return;
    session.stopRequested = true;
    if (this.listening) session.rec.stop();
  }

  abort() {
    const session = this.session;
    if (!session || session.cancelled) return;
    session.cancelled = true;
    session.rec.abort();
  }
}

export class Speaker {
  constructor() {
    this.synth = globalThis.speechSynthesis;
    this.language = 'hi-IN';
    this.voice = null;
    this.utterance = null;
    this.muted = false;
    this.onSpeakingChange = () => {};
    if (this.supported) {
      this.setLanguage(this.language);
      this.synth.addEventListener('voiceschanged', () => this.setLanguage(this.language));
    }
  }

  get supported() {
    return Boolean(this.synth && globalThis.SpeechSynthesisUtterance);
  }

  get speaking() {
    return this.utterance !== null;
  }

  get voiceName() {
    return this.voice?.name ?? null;
  }

  setLanguage(language) {
    this.language = language;
    if (!this.supported) return;
    const requested = browserSpeechLocale(language).toLowerCase();
    const base = requested.split('-')[0];
    const locale = (voice) => voice.lang.replace('_', '-').toLowerCase();
    const voices = this.synth.getVoices();
    this.voice = voices.find((voice) => locale(voice) === requested)
      ?? voices.find((voice) => locale(voice).split('-')[0] === base)
      ?? voices.find((voice) => locale(voice) === 'hi-in')
      ?? null;
  }

  speak(text) {
    if (!this.supported || this.muted || !text) return;
    this.cancel();
    const voices = this.synth.getVoices();
    const hindi = voices.filter((voice) => /^hi[-_]in$/i.test(voice.lang));
    const useHindi = /\p{Script=Devanagari}/u.test(text);
    const preferred = useHindi
      ? hindi.find((voice) => /swara|स्वरा|google hindi|google हिन्दी/i.test(voice.name)) ?? hindi[0]
      : this.voice;
    const fallback = useHindi ? hindi.find((voice) => voice !== preferred && voice.localService) ?? null : null;
    const chunks = speechChunks(text);
    const next = (index, selected = preferred, retry = true) => {
      if (index === chunks.length) {
        this.utterance = null;
        this.onSpeakingChange(false);
        return;
      }
      const utterance = new SpeechSynthesisUtterance(chunks[index]);
      utterance.lang = selected?.lang.replace('_', '-') || (useHindi ? 'hi-IN' : browserSpeechLocale(this.language));
      if (selected) utterance.voice = selected;
      utterance.onend = () => {
        if (this.utterance === utterance) next(index + 1, selected);
      };
      const failed = () => {
        if (this.utterance !== utterance) return;
        if (selected && retry) next(index, fallback, false);
        else next(chunks.length);
      };
      utterance.onerror = failed;
      const starting = this.utterance === null;
      this.utterance = utterance;
      if (starting) this.onSpeakingChange(true);
      if (this.utterance !== utterance) return;
      try {
        if (this.synth.paused) this.synth.resume();
        this.synth.speak(utterance);
      } catch {
        failed();
      }
    };
    next(0);
  }

  cancel() {
    if (!this.speaking) return;
    this.utterance = null;
    this.synth.cancel();
    this.onSpeakingChange(false);
  }
}

export function speechChunks(text, limit = 180) {
  const chunks = [];
  let current = '';
  for (const word of text.trim().split(/\s+/u)) {
    const combined = current ? current + ' ' + word : word;
    if (current && combined.length > limit) {
      chunks.push(current);
      current = word;
    } else current = combined;
  }
  if (current) chunks.push(current);
  return chunks;
}
