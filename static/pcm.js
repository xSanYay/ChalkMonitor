class ChalkPCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.cursor = 0; this.sum = 0; this.count = 0;
    this.buffer = new ArrayBuffer(1280);
    this.view = new DataView(this.buffer);
    this.offset = 0;
  }
  process(inputs) {
    const samples = inputs[0][0];
    if (!samples) return true;
    for (const sample of samples) {
      this.sum += sample;
      this.count++;
      this.cursor += 16000;
      if (this.cursor >= sampleRate) {
        const normalized = Math.max(-1, Math.min(1, this.sum / this.count));
        this.view.setInt16(this.offset, normalized * (normalized < 0 ? 32768 : 32767), true);
        this.cursor -= sampleRate; this.sum = 0; this.count = 0; this.offset += 2;
        if (this.offset >= this.buffer.byteLength) {
          this.port.postMessage(this.buffer, [this.buffer]);
          this.buffer = new ArrayBuffer(1280);
          this.view = new DataView(this.buffer);
          this.offset = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("pcm-chalk", ChalkPCM);
