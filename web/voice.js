// Mono 16 kHz PCM. A cheap energy gate defines segments; Whisper also applies VAD.
class VoiceGate {
  constructor(emit) {
    this.emit = emit;
    this.reset();
  }
  reset() {
    this.pcm = new Int16Array(16000 * 8);
    this.length = this.quiet = this.speech = 0;
  }
  push(input) {
    for (const sample of input) {
      this.pcm[this.length++] = Math.round(Math.min(1, Math.max(-1,sample)) * 32767);
      if (this.length % 320 === 0) this.frame();
    }
  }
  frame() {
    let power = 0;
    for (let i=this.length-320; i<this.length; i++) power += this.pcm[i] ** 2;
    if (power / 320 > 220 ** 2) {
      this.speech += 320;
      this.quiet = 0;
    } else this.quiet += 320;
    if (!this.speech && this.length > 3200) {
      this.pcm.copyWithin(0,320,this.length);
      this.length -= 320;
    } else if (this.length === this.pcm.length || (this.speech && this.quiet >= 8000)) {
      if (this.speech >= 1920) {
        const samples = this.pcm.slice(0,this.length);
        this.emit(samples, this.quiet / 16);
      }
      this.reset();
    }
  }
}
if (typeof AudioWorkletProcessor !== "undefined") {
  registerProcessor("meeting-gate", class extends AudioWorkletProcessor {
    constructor() {
      super();
      this.port.onmessage = ({data})=>{this.paused=data;this.gate.reset();};
      this.gate = new VoiceGate((pcm, tailMs) =>
        this.port.postMessage({pcm,tailMs},[pcm.buffer]));
    }
    process(inputs) {
      if (!this.paused && inputs[0]?.[0]) this.gate.push(inputs[0][0]);
      return true;
    }
  });
} else if (typeof module !== "undefined") module.exports = VoiceGate;
