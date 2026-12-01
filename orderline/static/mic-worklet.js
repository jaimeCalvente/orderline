// Microphone capture for the test call: downsample to 16 kHz mono, 16-bit, and post 20 ms chunks to the page.
class MicCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;
    this.position = 0;
    this.chunk = new Int16Array(320);
    this.filled = 0;
    this.level = 0;
  }

  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;
    for (; this.position < channel.length; this.position += this.step) {
      const sample = Math.max(-1, Math.min(1, channel[Math.floor(this.position)]));
      this.level = Math.max(this.level, Math.abs(sample));
      this.chunk[this.filled++] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      if (this.filled === this.chunk.length) {
        this.port.postMessage({ pcm: this.chunk.buffer.slice(0), level: this.level });
        this.filled = 0;
        this.level = 0;
      }
    }
    this.position -= channel.length;
    return true;
  }
}

registerProcessor("mic-capture", MicCapture);
