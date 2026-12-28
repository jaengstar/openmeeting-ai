// 16 kHz mono. One frame is 20 ms. /stt accepts at most 8 seconds.
const FRAME = 320, PRE = 10 * FRAME, OVERLAP = 30 * FRAME;
class VoiceGate {
  constructor(emit) {
    this.emit = emit;
    this.pcm = new Int16Array(16000 * 8);
    this.noise = 0;
    this.reset(false);
  }
  reset(overlap) {
    this.overlap = overlap;
    this.quiet = this.speech = 0;
    this.length = overlap ? OVERLAP : 0;
    if (overlap) this.pcm.copyWithin(0, this.pcm.length - OVERLAP);
  }
  push(input) {
    for (const sample of input) {
      this.pcm[this.length++] = Math.round(Math.min(1, Math.max(-1,sample)) * 32767);
      if (this.length % FRAME === 0) this.frame();
    }
  }
  frame() {
    let power = 0;
    for (let i=this.length-FRAME; i<this.length; i++) power += this.pcm[i] ** 2;
    const rms = Math.sqrt(power / FRAME);
    // Estimate the floor only between utterances. Keep softer word endings.
    const threshold = Math.min(220, Math.max(90, this.noise * 2.5));
    if (rms > threshold * (this.speech ? .75 : 1)) {
      this.speech += FRAME;
      this.quiet = 0;
    } else {
      this.quiet += FRAME;
      if (!this.speech) this.noise += .05 * (rms - this.noise);
    }
    if (!this.speech && !this.overlap) {
      if (this.length > PRE) {
        this.pcm.copyWithin(0, FRAME, this.length);
        this.length -= FRAME;
      }
      return;
    }
    // Prefer a word boundary in the last two seconds of the buffer.
    const pause = this.length >= 6 * 16000 ? 10 * FRAME : 20 * FRAME;
    const full = this.length === this.pcm.length;
    if (!full && this.quiet < pause) return;
    const cut = full && this.quiet < pause;
    // Replay context only on a forced cut. It never counts as fresh speech.
    this.reset(this.send() && cut);
  }
  send() {
    const ready = this.speech >= (this.overlap ? FRAME : 6 * FRAME);
    if (ready) this.emit(this.pcm.slice(0,this.length), this.quiet / 16, this.overlap);
    return ready;
  }
  // Keep what a participant said just before the AI voice starts.
  flush() {
    this.send();
    this.reset(false);
  }
}
if (typeof AudioWorkletProcessor !== "undefined") {
  registerProcessor("meeting-gate", class extends AudioWorkletProcessor {
    constructor() {
      super();
      this.port.onmessage = ({data})=>{this.paused=data;this.gate.flush();};
      this.gate = new VoiceGate((pcm, tailMs, overlap) =>
        this.port.postMessage({pcm,tailMs,overlap,at:currentTime},[pcm.buffer]));
    }
    process(inputs) {
      if (!this.paused && inputs[0]?.[0]) this.gate.push(inputs[0][0]);
      return true;
    }
  });
} else if (typeof module !== "undefined") module.exports = VoiceGate;
