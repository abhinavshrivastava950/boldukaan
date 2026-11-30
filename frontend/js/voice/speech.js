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

  start() {
    if (!Recognition || this.active) return;
    const rec = new Recognition();
    rec.lang = browserSpeechLocale(this.lang);
    rec.interimResults = true;
    // Hands-free starts a new recognizer after each phrase and spoken reply.
    rec.continuous = false;
    const session = { rec, cancelled: false, failed: false, stopRequested: false, final: '' };
    this.session = session;

    rec.onstart = () => {
      if (session.cancelled) return;
      this.listening = true;
      this.handlers.onListening(true);
      if (session.stopRequested) rec.stop();
    };
    rec.onresult = (event) => {
      if (session.cancelled) return;
      const final = [];
      const interim = [];
      for (const result of event.results) {
        (result.isFinal ? final : interim).push(result[0].transcript.trim());
      }
      session.final = final.join(' ').trim();
      this.handlers.onTranscript([...final, ...interim].join(' ').trim());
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
      if (!session.cancelled && !session.failed && session.final) this.handlers.onFinal(session.final);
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
