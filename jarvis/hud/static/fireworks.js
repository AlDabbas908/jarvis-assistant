"use strict";
/* The end of the clean slate protocol (jarvis/clean_slate.py): small suits of light fly in from all sides and go up as fireworks round him.
   All of it follows from how long it has been on, so a page that opens late joins in the middle. Each burst lights only its own patch of
   sky, never the whole window. With less movement nothing flies: a sky full of them comes up softly and goes. Esc or a click ends it. */

const Fireworks = {
  LONG: 16, CALM: 8, on: false, from: 0, out: 0, last: 0, shots: [], canvas: null, ctx: null, glows: {},
  TONES: { gold: [255, 190, 92], red: [255, 84, 52], ice: [112, 196, 255], white: [255, 236, 205] },

  begin(at = 0) {
    if (WALL || hud.game || this.on || inFilm() || hud.stage.show) return;
    if (!this.canvas) {
      this.canvas = document.createElement("canvas"); this.canvas.id = "fireworks"; this.canvas.setAttribute("aria-hidden", "true");
      this.ctx = this.canvas.getContext("2d"); document.body.append(this.canvas);
    }
    this.shots = this.plan();
    Object.assign(this, { on: true, was: this.key(hud.stage), from: performance.now() - at * 1000, out: 0, last: at });
    document.body.classList.add("fireworks");
    requestAnimationFrame(() => this.frame());
  },
  /* Something was put up for the user to read, such as what he would close: that comes first. */
  told(stage) { if (this.on && stage.card && this.key(stage) !== this.was) this.end(); },
  key(stage) { return stage.card ? stage.card.title + stage.card.text : ""; },
  end() {
    if (!this.on || this.out) return;
    this.out = performance.now(); document.body.classList.remove("fireworks");
  },
  frame() {
    if (!this.on) return;
    const now = performance.now(), t = (now - this.from) / 1000, long = still.matches ? this.CALM : this.LONG;
    if (hud.game) return this.gone();
    if (t > long - 1.2) this.end();
    const left = this.out ? 1 - (now - this.out) / 900 : 1;
    if (left <= 0) return this.gone();
    this.draw(t, left);
    if (!still.matches) for (const s of this.shots) if (s.at > this.last && s.at <= t && !this.out) this.heard(s);
    this.last = t;
    requestAnimationFrame(() => this.frame());
  },
  gone() { this.on = false; this.out = 0; this.canvas.width = 0; document.body.classList.remove("fireworks"); },

  /* ---------------- what goes up, and when ---------------- */
  plan() {
    let seed = 7; const any = (a, b) => { seed = (seed * 16807) % 2147483647; return a + (b - a) * seed / 2147483647; };
    // when it bursts, across and down as shares of the window, its size, its colour, its kind, and the side it flies in from
    const said = [
      [1.5, .24, .34, .8, "gold", "ball", -1], [2.4, .78, .28, .8, "ice", "ball", 1], [3.2, .52, .2, .75, "red", "ring", 0],
      [3.6, .3, .62, .6, "gold", "ball", -1], [4.1, .15, .5, .8, "red", "ball", -1], [4.6, .86, .52, .85, "gold", "willow", 1], [5.4, .36, .2, .9, "ice", "ring", -1], [6.1, .67, .24, .9, "gold", "ball", 1],
      [6.9, .2, .26, .85, "gold", "willow", -1], [7.3, .82, .3, .85, "red", "ball", 1], [8.1, .5, .16, .8, "ice", "ball", 0], [8.5, .33, .66, .7, "gold", "ball", -1], [8.75, .68, .64, .7, "gold", "ball", 1],
      [9.1, .1, .3, .8, "ice", "ring", -1], [9.35, .9, .3, .8, "ice", "ring", 1], [9.9, .3, .5, .85, "red", "ball", -1], [10.2, .7, .5, .85, "red", "ball", 1],
      [11.3, .18, .3, 1.05, "gold", "ball", -1], [11.55, .82, .3, 1.05, "gold", "ball", 1], [11.8, .34, .17, 1, "red", "ring", -1], [12.05, .66, .17, 1, "red", "ring", 1], [12.5, .5, .4, 1.9, "gold", "willow", 0],
    ];
    return said.map(([at, x, y, size, tone, kind, side]) => {
      const n = Math.round((kind === "ring" ? 110 : 165) * Math.min(1.45, size)), tilt = any(.5, 1.1), turn = any(-.6, .6), sparks = [];
      for (let i = 0; i < n; i++) {
        let vx, vy;
        if (kind === "ring") {
          const a = i / n * 2 * Math.PI, u = Math.cos(a), v = Math.sin(a) * Math.cos(tilt);
          vx = u * Math.cos(turn) - v * Math.sin(turn); vy = u * Math.sin(turn) + v * Math.cos(turn);
        } else {  // evenly over a ball, seen from the front
          const z = 1 - 2 * (i + .5) / n, a = i * 2.39996 + any(-.1, .1), r = Math.sqrt(1 - z * z); vx = r * Math.cos(a); vy = r * Math.sin(a);
        }
        const k = kind === "ring" ? any(.97, 1.03) : any(.84, 1.06);
        sparks.push([vx * k, vy * k, any(.72, 1.1), any(0, 6.28), any(0, 1) < .16]);
      }
      return { at, x, y, size, tone, kind, sparks, start: [side ? .5 + side * .62 : any(.4, .6), side ? any(.75, 1.05) : 1.08], bend: side ? any(-.22, -.05) : 0, flies: any(1.05, 1.35) };
    });
  },

  /* ---------------- drawing it ---------------- */
  draw(t, alpha) {
    const c = this.canvas, g = this.ctx, dpr = Math.min(devicePixelRatio || 1, 1.5), w = innerWidth, h = innerHeight;
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
    g.globalCompositeOperation = "lighter"; g.lineCap = "round";
    if (still.matches) {  // the same sky, held
      const seen = alpha * Math.min(1, t / 1.6);
      for (const s of this.shots.filter((_, i) => [0, 1, 5, 6, 7, 9, 10].includes(i))) this.burst(s, .8, seen, w, h);
      return;
    }
    for (const s of this.shots) {
      const age = t - s.at;
      if (age < 0) { if (age > -s.flies) this.suit(s, 1 + age / s.flies, alpha, w, h); } else if (age < this.life(s) * 1.12) this.burst(s, age, alpha, w, h);
    }
  },
  life(s) { return s.kind === "willow" ? 3.2 : 2.1; },
  /* On its way in: two bright boots, and the path they leave. */
  suit(s, k, alpha, w, h) {
    const g = this.ctx, u = Math.min(w, h) / 1000, [x0, y0] = s.start, mx = (x0 + s.x) / 2, my = (y0 + s.y) / 2 + s.bend;
    const at = (p) => { const e = 1 - (1 - p) ** 1.7, q = 1 - e; return [(q * q * x0 + 2 * q * e * mx + e * e * s.x) * w, (q * q * y0 + 2 * q * e * my + e * e * s.y) * h]; };
    const [r, gr, b] = this.TONES.white; let from = at(k);
    for (let i = 1; i <= 16; i++) {
      const to = at(Math.max(0, k - i * .021)), a = alpha * (1 - i / 17) ** 1.8 * .75;
      g.strokeStyle = `rgba(${r},${gr - i * 5},${b - i * 9},${a.toFixed(3)})`; g.lineWidth = u * (5.4 - i * .26);
      g.beginPath(); g.moveTo(...from); g.lineTo(...to); g.stroke(); from = to;
    }
    const [x, y] = at(k), [px, py] = at(Math.max(0, k - .02)), d = Math.hypot(x - px, y - py) || 1, nx = -(y - py) / d * 4.5 * u, ny = (x - px) / d * 4.5 * u;
    g.globalAlpha = alpha; this.glow("white", x, y, 34 * u);
    g.fillStyle = "#fff6e0"; for (const side of [-1, 1]) { g.beginPath(); g.arc(x + nx * side, y + ny * side, 2.7 * u, 0, 7); g.fill(); }
    g.globalAlpha = 1;
  },
  burst(s, age, alpha, w, h) {
    const g = this.ctx, u = Math.min(w, h) / 1000, x = s.x * w, y = s.y * h, long = this.life(s), willow = s.kind === "willow";
    const drag = willow ? 1.5 : 2.1, reach = 380 * u * s.size * drag, fall = (willow ? 70 : 40) * u, [r, gr, b] = this.TONES[s.tone];
    const near = (p) => (1 - Math.exp(-drag * p)) / drag, drop = (p) => fall * p * p;
    if (age < .7) { g.globalAlpha = alpha * .6 * (1 - age / .7) ** 2 * Math.min(1, age / .05 + .3); this.glow(s.tone, x, y, 280 * u * s.size); g.globalAlpha = 1; }
    const tail = willow ? .55 : .24, bits = willow ? 4 : 3;
    for (const [vx, vy, lasts, phase, twinkles] of s.sparks) {
      const k = age / (long * lasts);
      if (k >= 1) continue;
      let a = alpha * (1 - k * k) ** 1.6;
      if (k > .45 && twinkles) a *= .35 + .65 * Math.abs(Math.sin(age * 9 + phase));  // a few glitter out, each by itself
      const hot = Math.max(0, 1 - k * 5), one = (p) => [x + vx * reach * near(p), y + vy * reach * near(p) + drop(p)];
      let from = one(age);
      for (let i = 1; i <= bits; i++) {
        const to = one(Math.max(0, age - tail * i / bits)), dim = a * (1 - (i - 1) / bits) ** 1.4;
        g.strokeStyle = `rgba(${Math.round(r + (255 - r) * hot)},${Math.round(gr + (244 - gr) * hot)},${Math.round(b + (220 - b) * hot)},${dim.toFixed(3)})`;
        g.lineWidth = u * (twinkles ? 4.4 : 3.4) * (1 - k * .5); g.beginPath(); g.moveTo(...from); g.lineTo(...to); g.stroke(); from = to;
      }
    }
  },
  glow(tone, x, y, r) {  // a soft light, painted once for each colour
    let c = this.glows[tone];
    if (!c) {
      c = this.glows[tone] = document.createElement("canvas"); c.width = c.height = 128;
      const g = c.getContext("2d"), f = g.createRadialGradient(64, 64, 0, 64, 64, 64), rgb = this.TONES[tone].join(",");
      for (const [at, a] of [[0, .9], [.12, .55], [.35, .2], [.65, .05], [1, 0]]) f.addColorStop(at, `rgba(${rgb},${a})`);
      g.fillStyle = f; g.fillRect(0, 0, 128, 128);
    }
    this.ctx.drawImage(c, x - r, y - r, 2 * r, 2 * r);
  },

  /* ---------------- each one runs through him, and is heard from afar ---------------- */
  heard(s) {
    core.beats.push([performance.now() / 1000, .5 + .5 * s.size]); core.song = Math.max(core.song, .8);
    if (!hud.sounds || hud.muted.voice || micMode() === "open") return;
    try {
      const a = audio(), t = a.currentTime + .05, out = a.createGain(), side = a.createStereoPanner(), loud = .2 * s.size * (talking() ? .35 : 1);
      side.pan.value = (s.x - .5) * 1.4; out.gain.value = loud; out.connect(side).connect(a.destination);
      const thump = a.createOscillator(), tg = a.createGain();
      thump.frequency.setValueAtTime(105, t); thump.frequency.exponentialRampToValueAtTime(34, t + .5);
      tg.gain.setValueAtTime(.0001, t); tg.gain.exponentialRampToValueAtTime(1, t + .012); tg.gain.exponentialRampToValueAtTime(.0001, t + .8);
      thump.connect(tg).connect(out); thump.start(t); thump.stop(t + .85);
      if (!this.noise) { this.noise = a.createBuffer(1, a.sampleRate * 1.6, a.sampleRate); const d = this.noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
      const air = (kind, from, to, begins, lasts, level) => {
        const n = a.createBufferSource(), f = a.createBiquadFilter(), ng = a.createGain(); n.buffer = this.noise; f.type = kind;
        f.frequency.setValueAtTime(from, t + begins); f.frequency.exponentialRampToValueAtTime(to, t + begins + lasts);
        ng.gain.setValueAtTime(.0001, t + begins); ng.gain.exponentialRampToValueAtTime(level, t + begins + .02); ng.gain.exponentialRampToValueAtTime(.0001, t + begins + lasts);
        n.connect(f).connect(ng).connect(out); n.start(t + begins); n.stop(t + begins + lasts);
      };
      air("lowpass", 900, 90, 0, 1.3, .55);
      if (s.kind === "willow") air("highpass", 5200, 7600, .35, 1.1, .05);
    } catch { /* no audio device */ }
  },
};
addEventListener("keydown", (e) => { if (e.key === "Escape" && Fireworks.on && !Fireworks.out) { e.stopImmediatePropagation(); Fireworks.end(); } }, true);
addEventListener("pointerdown", () => Fireworks.end(), true);
