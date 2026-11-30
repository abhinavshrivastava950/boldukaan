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
      if (session.cancelled || error === 'aborted') return;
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
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = this.voice?.lang.replace('_', '-') || browserSpeechLocale(this.language);
    if (this.voice) utterance.voice = this.voice;
    const finished = () => {
      if (this.utterance !== utterance) return;
      this.utterance = null;
      this.onSpeakingChange(false);
    };
    utterance.onend = finished;
    utterance.onerror = finished;
    if (this.synth.paused) this.synth.resume();
    this.utterance = utterance;
    this.onSpeakingChange(true);
    try {
      this.synth.speak(utterance);
    } catch {
      finished();
    }
  }

  cancel() {
    if (!this.speaking) return;
    this.utterance = null;
    this.synth.cancel();
    this.onSpeakingChange(false);
  }
}
