/* AudioWorklet processor: downsamples microphone input to 16 kHz mono 16-bit PCM
   and posts roughly 100 ms chunks (1600 samples = 3200 bytes). */
class HelperMicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.chunkSamples = 1600;
    this.ratio = sampleRate / this.targetRate;
    this.pos = 0;
    this.out = new Int16Array(this.chunkSamples);
    this.outIndex = 0;
  }

  process(inputs) {
    var input = inputs[0];
    if (!input || !input[0] || !input[0].length) {
      return true;
    }
    var channel = input[0];
    while (this.pos < channel.length) {
      var idx = Math.floor(this.pos);
      var frac = this.pos - idx;
      var s0 = channel[idx];
      var s1 = idx + 1 < channel.length ? channel[idx + 1] : s0;
      var sample = s0 + (s1 - s0) * frac;
      if (sample > 1) { sample = 1; }
      else if (sample < -1) { sample = -1; }
      this.out[this.outIndex] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      this.outIndex += 1;
      if (this.outIndex >= this.chunkSamples) {
        var copy = this.out.slice(0);
        this.port.postMessage(copy.buffer, [copy.buffer]);
        this.outIndex = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= channel.length;
    return true;
  }
}

registerProcessor("helper-mic", HelperMicProcessor);
