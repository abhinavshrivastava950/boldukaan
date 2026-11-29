// speech.js
// Small wrappers around the browser's Web Speech API, with no dependencies.
//   VoiceInput turns one spoken phrase into text (tap to start, tap again to stop).
//   Speaker reads a reply aloud with the best Hindi voice the device has.

const Recognition = globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition;

export class VoiceInput {
  /**
   * @param {object} handlers
   * @param {(listening: boolean) => void} handlers.onListening  mic opened or closed
   * @param {(text: string) => void} handlers.onTranscript       live text while speaking
   * @param {(text: string) => void} handlers.onFinal            the finished phrase, once
   * @param {(code: string) => void} handlers.onError            a SpeechRecognition error code
   */
  constructor(handlers) {
    this.handlers = handlers;
    this.lang = 'hi-IN';
    this.listening = false;
    this.session = null; // the live recogniser, from start() until it ends
  }

  get supported() {
    return Boolean(Recognition);
  }

  /** True from the moment start() is called until the session has ended. */
  get active() {
    return this.session !== null;
  }

  start() {
    if (!Recognition || this.session) return;

    // A fresh recogniser for every phrase, so no results carry over between taps.
    const rec = new Recognition();
    rec.lang = this.lang;
    rec.interimResults = true;
    rec.continuous = false; // one phrase per tap; the browser stops after a pause
    rec.maxAlternatives = 1;

    const session = { rec, cancelled: false, failed: false, delivered: false, heard: '' };
    this.session = session;

    const deliver = (text) => {
      const phrase = text.trim();
      if (session.delivered || session.cancelled || session.failed || !phrase) return;
      session.delivered = true;
      this.handlers.onFinal(phrase);
    };

    rec.onstart = () => this.#setListening(true);

    rec.onresult = (event) => {
      let final = '';
      let interim = '';
      for (const result of event.results) {
        if (result.isFinal) final += result[0].transcript;
        else interim += result[0].transcript;
      }
      session.heard = `${final} ${interim}`.replace(/\s+/g, ' ').trim();
      this.handlers.onTranscript(session.heard);
      if (final && !interim) deliver(final);
    };

    rec.onerror = (event) => {
      if (event.error === 'aborted') return; // we cancelled it ourselves
      session.failed = true;
      this.handlers.onError(event.error);
    };

    rec.onend = () => {
      if (this.session === session) this.session = null;
      this.#setListening(false);
      // Some devices end without marking the last result final; keep what was heard.
      deliver(session.heard);
    };

    try {
      rec.start();
    } catch {
      this.session = null;
      this.handlers.onError('start-failed');
    }
  }

  /** Stop listening but keep what was said: the browser delivers the final text. */
  stop() {
    this.session?.rec.stop();
  }

  /** Stop listening and throw away anything heard so far. */
  abort() {
    if (!this.session) return;
    this.session.cancelled = true;
    this.session.rec.abort();
  }

  #setListening(listening) {
    if (this.listening === listening) return;
    this.listening = listening;
    this.handlers.onListening(listening);
  }
}

export class Speaker {
  constructor() {
    this.synth = globalThis.speechSynthesis ?? null;
    this.voice = null;
    this.muted = false;
    this.onSpeakingChange = () => {};

    if (this.supported) {
      this.#pickVoice();
      // Chrome and Edge load their voice list asynchronously.
      this.synth.addEventListener?.('voiceschanged', () => this.#pickVoice());
    }
  }

  get supported() {
    return Boolean(this.synth && globalThis.SpeechSynthesisUtterance);
  }

  get voiceName() {
    return this.voice?.name ?? null;
  }

  /** Speak `text`, cutting off anything still being said. */
  speak(text) {
    if (!this.supported || this.muted || !text) return;
    this.cancel();

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = this.voice?.lang.replace('_', '-') || 'hi-IN';
    if (this.voice) utterance.voice = this.voice;
    utterance.rate = 1;
    utterance.onstart = () => this.onSpeakingChange(true);
    utterance.onend = () => this.onSpeakingChange(false);
    utterance.onerror = () => this.onSpeakingChange(false);

    if (this.synth.paused) this.synth.resume(); // Chrome can get stuck paused
    this.synth.speak(utterance);
  }

  cancel() {
    if (!this.supported) return;
    this.synth.cancel();
    this.onSpeakingChange(false);
  }

  // Prefer a Google or Microsoft Hindi voice (the natural-sounding ones),
  // then any Hindi voice. With none, the browser default reads hi-IN text.
  #pickVoice() {
    const score = (voice) =>
      (/google|microsoft/i.test(voice.name) ? 4 : 0) +
      (/natural|online|neural/i.test(voice.name) ? 2 : 0) +
      (/^hi[-_]IN$/i.test(voice.lang) ? 1 : 0);

    const hindi = this.synth
      .getVoices()
      .filter((voice) => /^hi([-_]|$)/i.test(voice.lang))
      .sort((a, b) => score(b) - score(a));

    this.voice = hindi[0] ?? null;
  }
}
