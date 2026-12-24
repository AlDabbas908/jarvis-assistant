"use strict";
/* Passes on what the microphone hears, in pieces of about 40 ms. */
registerProcessor("mic", class extends AudioWorkletProcessor {
  constructor() { super(); this.piece = new Float32Array(2048); this.at = 0; }
  process([input]) {
    const heard = input[0];
    if (heard) for (const v of heard) {
      this.piece[this.at++] = v;
      if (this.at === this.piece.length) { this.port.postMessage(this.piece.slice()); this.at = 0; }
    }
    return true;
  }
});
