export class MicMeter {
  constructor(update) {
    this.update = update;
    this.capture = null;
  }

  async start() {
    this.stop();
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.AudioContext) return;
    const capture = {};
    this.capture = capture;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (this.capture !== capture) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      capture.stream = stream;
      const context = new AudioContext();
      capture.context = context;
      const analyser = context.createAnalyser();
      context.createMediaStreamSource(stream).connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      const draw = () => {
        analyser.getFloatTimeDomainData(samples);
        const rms = Math.sqrt(samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length);
        this.update(Math.min(1, rms * 8));
        capture.frame = requestAnimationFrame(draw);
      };
      await context.resume();
      if (this.capture === capture) draw();
    } catch {
      if (this.capture === capture) this.stop();
    }
  }

  stop() {
    const capture = this.capture;
    this.capture = null;
    if (!capture) return;
    cancelAnimationFrame(capture.frame);
    capture.stream?.getTracks().forEach((track) => track.stop());
    capture.context?.close().catch(() => {});
    this.update(0);
  }
}
