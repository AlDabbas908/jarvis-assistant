"use strict";
/* Beyond the hologram: its broken discs open out into the room. The 32 bands are spokes
   on those discs, with threads of light running through them. One unit here is 1/1000 of
   the short side of the window. All the soft light dies away before the edge of its image. */
const PartyLight = (() => {
  const { sin, cos, PI } = Math, tau = 2 * PI;
  const ink = (c, alpha = 1) => `rgba(${c.map(Math.round).join(",")},${alpha})`;
  const white = [247, 251, 255];
  let seed = 47;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const dust = Array.from({ length: 520 }, () => [rand(), rand(), rand(), rand()]);
  // A run of missed frames costs a step of resolution and frame rate. A single hiccup costs nothing.
  class Quality {
    constructor() { this.tier = this.slow = this.average = 0; }
    get gap() { return [15, 30, 47][this.tier]; }
    get detail() { return [1, 0.78, 0.59][this.tier]; }
    frame(elapsed) {
      if (this.tier === 2) return;
      const sample = Math.min(0.16, elapsed);
      this.average += (sample - this.average) * 0.1;
      this.slow = this.average > [0.026, 0.046][this.tier] ? this.slow + sample : 0;
      if (this.slow > 1) { this.tier++; this.slow = this.average = 0; }
    }
  }

  const lamps = [];
  function lamp(i, colour) {
    const key = ink(colour);
    if (lamps[i]?.key === key) return lamps[i];
    const c = lamps[i] ||= document.createElement("canvas");
    c.width = c.height = 192; c.key = key;
    const g = c.getContext("2d"), glow = g.createRadialGradient(96, 96, 0, 96, 96, 94);
    for (const [at, a] of [[0, 1], [0.12, 0.91], [0.34, 0.53], [0.6, 0.16], [0.84, 0.023], [1, 0]]) glow.addColorStop(at, ink(colour, a));
    g.fillStyle = glow; g.fillRect(0, 0, 192, 192);
    return c;
  }

  function draw(canvas, s, colours, up, hollow) {
    const w = innerWidth, h = innerHeight, unit = Math.min(w, h) / 1000;
    if (!unit) return;
    const ratio = Math.min(devicePixelRatio || 1, 1.25, Math.sqrt(2100000 / (w * h))) * s.detail;
    const width = Math.round(w * ratio), height = Math.round(h * ratio);
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    const g = canvas.getContext("2d", { alpha: false }), W = w / (2 * unit), H = h / (2 * unit);
    const [a, b, c, d = a] = colours, lights = [a, b, c, d, white].map((v, i) => lamp(i, v));
    const t = s.time, sway = sin(t * 0.15), open = 0.5 - 0.5 * cos(t * 0.104), tilt = 0.5 - 0.5 * cos(t * 0.163);
    const r = 355 + 17 * s.bass + 21 * s.kick, reach = Math.min(W, 1090);
    const rx = (r + (reach - r) * 0.46 * open) * (1 - up) + up * Math.min(W - 66, 520 + open * 124 + s.bass * 24);
    const ry = r * (1 - 0.24 * open) * (1 - up) + (442 + 23 * sway + 12 * s.kick) * up;
    g.setTransform(width / (2 * W), 0, 0, height / (2 * H), width / 2, height / 2);
    g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
    g.fillStyle = "#01030b"; g.fillRect(-W, -H, W * 2, H * 2);
    g.globalCompositeOperation = "lighter";
    const glow = (i, x, y, w, h, alpha) => {
      g.globalAlpha = alpha; g.drawImage(lights[i], x - w, y - h, w * 2, h * 2);
    };
    const pin = (i, x, y, size, power) => {
      glow(i, x, y, size * 10, size * 10, power * 0.3);
      glow(4, x, y, size * 2, size * 2, power);
    };
    glow(1, -W * 0.57, -H * (0.31 + 0.19 * sway), W, H * 1.36, 0.29 + s.glow * 0.35);
    glow(0, W * 0.58, H * (0.23 + 0.21 * sway), W, H * 1.3, 0.24 + s.glow * 0.35);
    glow(3, -W * 0.42, H * 0.55, W * 0.9, H * 1.08, 0.17);
    glow(2, W * 0.51, -H * 0.46, W * 0.76, H * 1.03, 0.12);
    glow(0, 0, 0, 440, 490, 0.095 + s.glow);

    for (let i = 0; i < dust.length * s.detail; i++) {
      const [u, v, z, k] = dust[i], x = (2 * u - 1) * (W + 60) + 40 * sin(t * 0.07 + k * 20), y = (v * 2 - 1) * (H + 40) + 25 * cos(t * 0.12 + z * 30);
      const size = 0.6 + k * k * 1.4, alpha = (0.13 + z * 0.42) * (0.8 + 0.2 * sin(k * 80 + t * z));
      if (k > 0.94) pin(i % 4, x, y, size, alpha);
      else { g.globalAlpha = alpha; g.fillStyle = lights[i % 5].key; g.fillRect(x, y, size, size); }
    }

    /* Two fans of fibres, sometimes level with him, sometimes crossing high behind him.
       Each is wound a little further than the last one. Their bright knots travel outwards. */
    for (const side of [-1, 1]) {
      const left = side < 0, colour = left ? 1 : 0, edge = left ? c : d;
      g.save(); g.scale(side, 1);
      const span = W - 120, spread = (119 + 74 * tilt + 52 * s.bass) * Math.min(1, W / 740);
      const phase = t * 0.38 + side * 0.94;
      const thread = (q, j) => {
        const twist = 5.8 * q - phase, y = spread * (sin(twist) * (0.55 + q * 0.45) + j * 0.52 * sin(twist * 1.4 + j + phase * 0.43));
        return y + (q - 0.1) * (tilt * 330 - 95) * side + sin(10 * q + phase) * 12 * j;
      };
      const line = g.createLinearGradient(150, 0, W, 0);
      line.addColorStop(0, ink(a, 0)); line.addColorStop(0.32, ink(colours[colour])); line.addColorStop(0.7, ink(edge)); line.addColorStop(1, ink(colours[colour], 0.45));
      for (let i = 1; i <= 10; i++) {
        const q = i / 11;
        glow(colour, 150 + span * q, thread(q, 0), span * 0.25, 130 + 50 * tilt, 0.095 + s.glow * 0.18);
      }
      const n = Math.round(19 * s.detail);
      g.strokeStyle = line;
      for (let j = -n; j <= n; j++) {
        const f = j / n;
        g.beginPath();
        for (let i = 0; i <= 68; i++) {
          const q = i / 68;
          g.lineTo(150 + span * q, thread(q, f));
        }
        g.globalAlpha = 0.13 + 0.22 * (1 - Math.abs(f)); g.lineWidth = j % 5 ? 0.7 : 1.25; g.stroke();
        if (!(j % 5)) { g.globalAlpha = 0.034; g.lineWidth = 12; g.stroke(); }
        const q = (t * (0.035 + 0.015 * sin(j * 18)) + 0.33 * j + 20) % 1;
        pin(colour, 150 + span * q, thread(q, f), 0.9 + 1.6 * cos(j * j) ** 2, sin(q * PI) * 0.91);
      }
      const q = 0.35 + sin(t * 0.21 + side) * 0.12, x = 150 + span * q, y = thread(q, 0);
      glow(colour, x, y, 228, 52, 0.24 + s.glow); glow(2, x, y, 176, 3.6, 0.34); pin(colour, x, y, 4, 0.94);
      g.restore();
    }

    /* Bands run from bass at the horizon to treble towards the poles. Each bar leaves a
       divided fine trace beyond it, like the bundles of spokes at the edge of his body. */
    g.save();
    g.rotate(0.09 * sway + (1 - up) * 0.44 * open * sin(t * 0.11));
    const arc = (x, y, start, length, i, alpha, width) => {
      g.globalAlpha = alpha; g.strokeStyle = lights[i].key; g.lineWidth = width;
      g.beginPath(); g.ellipse(0, 0, x, y, 0, start, start + length); g.stroke();
    };
    const aperture = 1.47 - 0.51 * up;
    for (const side of [-1, 1]) for (const sign of [-1, 1]) {
      const colour = side < 0 ? 1 : 0, tint = sign < 0 ? 2 : 3;
      const start = (side < 0 ? PI : 0) - (side * sign < 0 ? aperture : 0);
      const angle = start + aperture * (0.5 + 0.44 * sin(t * 0.18 + side + sign * 2));
      const x = (rx - 14) * cos(angle), y = (ry - 14) * sin(angle);
      glow(colour, x, y, 190, 160, 0.19 + s.glow);
      glow(tint, x, y, 148, 2.4, 0.43); pin(tint, x, y, 3.6, 0.95);
      arc(rx - 14, ry - 14, start + 0.03, aperture - 0.06, tint, 0.48, 0.85);
      arc(rx - 18, ry - 18, angle - 0.2, 0.4, colour, 0.64, 1.4);
      arc(rx + 84, ry + 84, start + 0.17, aperture * 0.7, colour, 0.32, 0.75);
      arc(rx + 88, ry + 88, angle - 0.17, 0.22, tint, 0.56, 1.45);
      const band = g.createLinearGradient(rx * side, 0, 0, ry * sign);
      band.addColorStop(0, lights[colour].key); band.addColorStop(0.7, lights[tint].key); band.addColorStop(1, ink(white, 0.72));
      g.strokeStyle = band; g.lineCap = "round";
      for (let i = 0; i < 32; i++) {
        const angle = (i + 0.5) / 32 * aperture, x = side * cos(angle), y = sign * sin(angle);
        const power = s.bars[i], len = 5 + 4 * (1 + sin(i * 0.7 + t)) + (104 * power + s.kick * 18) * (0.84 + 0.19 * sin(i * 2.2));
        const stroke = (lo, hi, w, alpha) => {
          g.lineWidth = w; g.globalAlpha = alpha; g.beginPath();
          g.moveTo(x * (rx + lo), y * (ry + lo)); g.lineTo(x * (rx + hi), y * (ry + hi)); g.stroke();
        };
        stroke(0, len, 8, 0.055);
        stroke(0, len, i % 4 ? 1.85 : 2.65, 0.74);
        stroke(len + 5, len + 7, 2.3, 0.93);
        stroke(len + 16, len + 42 + 51 * sin(i * 6.9) ** 2, 0.88, 0.31);
        if (!(i % 4)) pin(colour, x * (rx + len + 6), y * (ry + len + 6), 2.4, 0.8);
      }
    }
    g.restore();
    if (up) {
      glow(2, 0, up * 370, 372, 55, 0.28 * up);
      glow(0, 0, up * 370, 250, 7, 0.41 * up);
    }
    if (hollow) {  // no WebGL: the light in the middle still turns and breathes
      glow(0, 0, 0, 295, 295, 0.68); glow(2, 0, 0, 166, 166, 0.57); pin(2, 0, 0, 34, 1);
      for (let i = 0; i < 52; i++) {
        const r = 38 + i * 4 + 9 * s.kick;
        arc(r, r * (0.87 + 0.12 * cos(i)), t * (i % 2 ? 0.17 : -0.12) + i * 2.4, 2 + sin(i), i % 4, 0.48, i % 7 ? 1 : 3);
      }
    }
  }
  return { draw, Quality };
})();
if (typeof module !== "undefined") module.exports = PartyLight;
