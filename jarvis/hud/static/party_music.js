"use strict";
/* What can move the lights. Both the hologram and the rest of the room use this same signal. */
const PartyMusic = (() => {
  const clamp = (x) => Math.max(0, Math.min(1, x || 0));
  const smooth = (v) => { const x = clamp(v); return x * x * (3 - 2 * x); };
  const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
  const follow = (v, to, dt) => v + (to - v) * (1 - Math.exp(-dt * (to > v ? 9 : 3.6)));

  /* Seconds, and fractions of full light. Never catch up missed hits. Only shape gets the full
     beat. Even a square wave on every channel can't swing a wash by a tenth, or start four
     pulses in a sliding second. Keep red mixed with enough green and blue, even in the shadows. */
  const limit = { between: 0.36, rise: 0.13, fall: 0.68, glow: 0.085, perSecond: 0.19, greenBlue: 1.12 };
  function safe([r, g, b]) {
    const lift = Math.max(0, (r * limit.greenBlue - g - b) / 2);
    return [r, Math.min(255, g + lift), Math.min(255, b + lift)];
  }

  class Signal {
    constructor() {
      this.hit = -10;
      this.time = this.level = this.bass = this.kick = this.glow = this.push = this.peak = this.from = 0;
      this.bars = new Float32Array(32);
      this.wave = new Float32Array(32).fill(0.28);
    }
    step(now, dt, sound, beat, attention, quiet, mac) {
      if (quiet) {
        this.level = this.bass = this.kick = this.glow = this.push = this.peak = 0;
        this.bars.fill(0); this.wave.fill(0.28);
        return;
      }
      const playing = !!sound || mac;
      this.level = follow(this.level, playing ? attention : 0, dt);
      this.time += dt * (0.22 + 0.78 * this.level);
      const t = this.time;
      if (sound && beat && beat[0] > this.hit && now - beat[0] < 0.18 && now - this.hit >= limit.between) {
        this.from = this.push; this.hit = now; this.peak = clamp(beat[1]);
      }
      const age = now - this.hit;
      this.push = age < limit.rise ? this.from + (this.peak - this.from) * smooth(age / limit.rise) : this.peak * (1 - smooth((age - limit.rise) / limit.fall));
      this.kick = this.level * (mac ? 0.18 + 0.16 * Math.sin(t * 2.3) : this.push);
      this.bass = follow(this.bass, this.level * (mac ? 0.32 + 0.22 * Math.sin(t * 1.4) : clamp(sound?.bass)), dt);
      const to = limit.glow * (0.60 * this.kick + 0.32 * this.bass + 0.08 * this.level * clamp(sound?.treble));
      this.glow += Math.sign(to - this.glow) * Math.min(Math.abs(to - this.glow), dt * limit.perSecond);
      for (let i = 0; i < 32; i++) {
        const bar = mac ? 0.35 + 0.23 * Math.sin(t * 1.7 - i * 0.4) * Math.cos(i * 0.9 + t) : clamp(sound?.wave?.[i] / 99);
        this.bars[i] = follow(this.bars[i], this.level * bar, dt);
        this.wave[i] = 0.28 + this.glow + 0.045 * this.bars[i] + 0.025 * Math.sin(t * 2 - i * 0.45);
      }
    }
  }

  function sample(art, windowsSpotify, g) {
    // The same 234px square as .cover .framed in hud.css. The logo is below it.
    g.canvas.width = g.canvas.height = 48;
    if (art.classList.contains("framed") || (windowsSpotify && art.naturalWidth === 300 && art.naturalHeight === 300)) {
      g.drawImage(art, 33, 0, 234, 234, 0, 0, 48, 48);
    } else g.drawImage(art, 0, 0, 48, 48);
    return colours(g.getImageData(0, 0, 48, 48).data);
  }

  /* Group by hue, then favour populous colours unlike those already
     picked. Bring even the dark ones up far enough to draw a fine line against the night. */
  function colours(pixels) {
    const bins = new Map();
    for (let i = 0; i < pixels.length; i += 4) {
      const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2], hi = Math.max(r, g, b), d = hi - Math.min(r, g, b);
      if (pixels[i + 3] < 190 || hi < 56 || d < Math.max(22, hi * 0.16)) continue;
      const hue = hi === r ? (g - b) / d : hi === g ? 2 + (b - r) / d : 4 + (r - g) / d;
      const key = Math.round((hue + 6) * 4) % 24;
      if (!bins.has(key)) bins.set(key, { rgb: [0, 0, 0], n: 0 });
      const c = bins.get(key);
      c.rgb[0] += r; c.rgb[1] += g; c.rgb[2] += b; c.n++;
    }
    const choices = [];
    for (const { rgb, n } of bins.values()) {
      if (n < pixels.length / 1000) continue;
      const a = rgb.map((v) => v / n), hi = Math.max(...a), lo = Math.min(...a), floor = 40 + 95 * lo / hi;
      choices.push({ n, rgb: safe(a.map((v) => floor + (v - lo) / (hi - lo) * (214 + 41 * hi / 255 - floor))) });
    }
    const picked = [];
    while (picked.length < 4) {
      let best, score = 0;
      for (const c of choices) {
        const apart = Math.min(300, ...picked.map((a) => Math.hypot(...a.map((v, i) => v - c.rgb[i]))));
        if (apart > 42 && Math.sqrt(c.n) * apart > score) { best = c.rgb; score = Math.sqrt(c.n) * apart; }
      }
      if (!best) break;
      picked.push(best);
    }
    if (!picked.length) return null;
    if (picked.length === 1) picked.push(mix(picked[0], [255, 255, 255], 0.48));
    if (picked.length === 2) picked.push(mix(picked[0], [255, 255, 255], 0.24));
    return picked;
  }

  class Palette {
    constructor(own) { this.current = this.full(own); this.elapsed = 2; }
    full(c) { return c.length === 4 ? c : [...c, c[0]]; }
    change(to) {
      this.from = this.current; this.to = this.full(to); this.elapsed = 0;
    }
    step(dt) {
      if (this.elapsed >= 1.8) return;
      this.elapsed += dt;
      this.current = this.elapsed >= 1.8 ? this.to : this.to.map((c, i) => mix(this.from[i], c, smooth(this.elapsed / 1.8)));
    }
  }
  return { Signal, Palette, sample, colours, mix, safe };
})();
if (typeof module !== "undefined") module.exports = PartyMusic;
