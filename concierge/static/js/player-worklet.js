// AI の声（24kHz・16bit PCM）を順に再生する。割り込まれたら clear で捨てる
class PlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.queue = [];
    this.cur = null;
    this.idx = 0;
    this.playing = false;
    this.frames = 0;
    this.sum = 0;
    this.port.onmessage = (e) => {
      if (e.data === 'clear') { this.queue = []; this.cur = null; this.idx = 0; return; }
      const pcm = new Int16Array(e.data);
      const f = new Float32Array(pcm.length);
      for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 0x8000;
      this.queue.push(f);
    };
  }
  process(_inputs, outputs) {
    const out = outputs[0][0];
    let had = false;
    for (let i = 0; i < out.length; i++) {
      if (!this.cur || this.idx >= this.cur.length) {
        this.cur = this.queue.shift() || null;
        this.idx = 0;
      }
      if (this.cur) { out[i] = this.cur[this.idx++]; had = true; this.sum += out[i] * out[i]; }
      else out[i] = 0;
    }
    for (let c = 1; c < outputs[0].length; c++) outputs[0][c].set(out);
    if (had !== this.playing) { this.playing = had; this.port.postMessage({ playing: had }); }
    this.frames += out.length;
    if (this.frames >= 1200) {   // 50ms ごとに音量を知らせる（口パク用）
      this.port.postMessage({ level: Math.sqrt(this.sum / this.frames) });
      this.frames = 0; this.sum = 0;
    }
    return true;
  }
}
registerProcessor('player-processor', PlayerProcessor);
