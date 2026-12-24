"use strict";
/* Jarvis on his feet: "stand up" (stage.py). A tall figure in a long coat, drawn in the same thin light as the hologram, with
   no face. The hologram itself shrinks and comes to rest over his open hand, so it is still him: his voice and what he hears run
   from it through the rest of him. He is drawn on the same canvas by holo.js, and core.js says how far he has formed, what he
   is doing and which way he looks. An original drawing: a figure made up from the numbers below, not after anyone. */

const Figure = (() => {
  const LINE = 0, DOT = 1, FLOOR = 2, GLOW = 3, SIZE = 16;
  const TALL = 2.38, FEET = -1.15;  // in the hologram's radii. Below, he is 1 tall and stands on 0; x to the viewer's right, z to the viewer
  const BODY = 0, HEAD = 1, ARM = [2, 5];  // bones: the arm that holds the hologram (on the viewer's left), then the free one: upper arm, forearm, hand
  const SHOULDER = 0.108, TOP = 0.806, ELBOW = 0.634, WRIST = 0.489;

  // height, middle (x, z), half width, half depth
  const TORSO = [[0.5, 0, 0, 0.088, 0.058], [0.56, 0, 0, 0.083, 0.055], [0.615, 0, 0, 0.074, 0.05], [0.67, 0, 0.002, 0.084, 0.056], [0.73, 0, 0.004, 0.101, 0.065], [0.775, 0, 0.002, 0.114, 0.061],
    [0.804, 0, -0.002, 0.117, 0.05], [0.822, 0, -0.004, 0.096, 0.042], [0.838, 0, -0.004, 0.056, 0.037], [0.853, 0, -0.002, 0.034, 0.034], [0.866, 0, 0.002, 0.028, 0.031], [0.885, 0, 0.003, 0.027, 0.03]];
  const SKULL = [[0.868, 0, 0.018, 0.014, 0.018], [0.876, 0, 0.014, 0.024, 0.029], [0.893, 0, 0.009, 0.0335, 0.041], [0.915, 0, 0.004, 0.0395, 0.049], [0.94, 0, 0, 0.0425, 0.053], [0.963, 0, -0.003, 0.0405, 0.051],
    [0.982, 0, -0.004, 0.031, 0.04], [0.994, 0, -0.004, 0.017, 0.023], [1, 0, -0.004, 0.002, 0.003]];
  const COAT = [[0.13, 0, -0.016, 0.119, 0.1], [0.25, 0, -0.012, 0.113, 0.092], [0.4, 0, -0.006, 0.104, 0.08], [0.5, 0, -0.002, 0.095, 0.069], [0.57, 0, 0, 0.086, 0.059], [0.62, 0, 0, 0.076, 0.052]];
  const leg = (s) => [[0.035, s * 0.05, -0.012, 0.019, 0.021], [0.09, s * 0.05, -0.012, 0.022, 0.025], [0.19, s * 0.049, -0.012, 0.031, 0.035], [0.28, s * 0.047, 0, 0.032, 0.034], [0.4, s * 0.045, 0.002, 0.043, 0.046], [0.5, s * 0.043, 0, 0.049, 0.054]];
  const sleeve = (x) => [[0.493, x, 0, 0.0205, 0.0195], [0.54, x, 0, 0.0235, 0.0225], [0.6, x, 0, 0.0265, 0.0255], [0.64, x, 0, 0.0265, 0.0265], [0.7, x, 0, 0.031, 0.032], [0.76, x, 0, 0.0325, 0.036], [0.795, x, -0.001, 0.029, 0.034], [0.813, x, -0.002, 0.018, 0.024], [0.821, x, -0.002, 0.003, 0.004]];

  const smooth = (t) => t * t * (3 - 2 * t);
  function ring(shape, y) {  // the section of a shape at one height
    const n = shape.length - 1;
    let i = 0;
    while (i < n - 1 && y > shape[i + 1][0]) i++;
    const [a, b] = [shape[i], shape[i + 1]], u = Math.min(1, Math.max(0, (y - a[0]) / (b[0] - a[0]))), h = b[0] - a[0];
    const before = shape[i - 1] || a, after = shape[i + 2] || b;
    return [1, 2, 3, 4].map((k) => {  // a smooth curve through the numbers
      const m0 = (b[k] - before[k]) / (b[0] - before[0]) * h, m1 = (after[k] - a[k]) / (after[0] - a[0]) * h, u2 = u * u, u3 = u2 * u;
      return (2 * u3 - 3 * u2 + 1) * a[k] + (u3 - 2 * u2 + u) * m0 + (3 * u2 - 2 * u3) * b[k] + (u3 - u2) * m1;
    });
  }
  function on(shape, y, round) {  // a point on it (0: towards the viewer, a quarter turn: to the right) and which way it faces
    const [x, z, w, d] = ring(shape, y), [, , w1] = ring(shape, y + 0.004), s = Math.sin(round), c = Math.cos(round);
    const n = [s / Math.max(w, 0.002), -(w1 - w) / 0.004 / Math.max(w, 0.002), c / Math.max(d, 0.002)], l = Math.hypot(...n);
    return [[x + w * s, y, z + d * c], n.map((v) => v / l)];
  }
  const joint = (first) => (y) => {  // which bone moves a point of an arm: it bends softly at the elbow and the wrist
    const bend = (at, r) => smooth(Math.min(1, Math.max(0, (at + r - y) / (2 * r))));
    return first + (y > 0.56 ? bend(ELBOW, 0.024) : 1 + bend(WRIST, 0.006)) * 0.9999;
  };
  const neck = (y) => 0.9999 * smooth(Math.min(1, Math.max(0, (y - 0.845) / 0.03)));

  function build(seed = 11) {
    let s = seed;
    const rnd = () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const between = (a, b) => a + (b - a) * rnd(), chance = (p) => rnd() < p, TAU = Math.PI * 2, out = [];
    const put = (p, bp, q, bq, n, bright, wide, kind = LINE, loose = 0, own = rnd()) => out.push(p[0], p[1], p[2], bp, q[0], q[1], q[2], bq, n[0], n[1], n[2], own, bright, wide, kind, loose);
    const hang = (y) => Math.max(0, 0.6 - y) / 0.45;  // how freely the coat moves, further down
    /* a line over a shape: points as [height, round] */
    const trace = (shape, bone, pts, bright, wide = 0.0021, loose = null, own = rnd()) => {
      let last = on(shape, ...pts[0]);
      for (let i = 1; i < pts.length; i++) {
        const next = on(shape, ...pts[i]);
        const b = typeof bright === "function" ? bright((i - 0.5) / (pts.length - 1)) : bright;
        put(last[0], bone(pts[i - 1][0]), next[0], bone(pts[i][0]), next[1], b, wide, LINE, loose ? loose((pts[i][0] + pts[i - 1][0]) / 2) : 0, own);
        last = next;
      }
    };
    const steps = (n, f) => Array.from({ length: n + 1 }, (_, i) => f(i / n));
    /* threads that run up and down it, in broken lengths */
    const threads = (shape, bone, count, lo, hi, light, { from = 0, to = TAU, lean = 0.12, loose = null, gap = 0.2 } = {}) => {
      for (let k = 0; k < count; k++) {
        const at = from + (to - from) * (k + rnd()) / count, sway = between(-lean, lean), ph = rnd() * 9;
        let y = lo + (hi - lo) * between(0, 0.1);
        while (y < hi) {
          const end = Math.min(hi, y + (hi - lo) * between(0.15, 0.75)), n = Math.max(2, Math.ceil((end - y) / 0.011)), b = light * between(0.3, 1);
          trace(shape, bone, steps(n, (u) => { const h = y + (end - y) * u; return [h, at + sway * Math.sin((h - lo) * 9 + ph)]; }), (u) => b * Math.min(1, 7 * u + 0.15, 7 * (1 - u) + 0.15), 0.0019, loose);
          y = end + (hi - lo) * between(0.01, gap);
        }
      }
    };
    /* flat slices round it, as if he were being drawn line by line, like the ones in the hologram */
    const slices = (shape, bone, count, lo, hi, light, { from = 0, to = TAU, loose = null } = {}) => {
      for (let k = 0; k < count; k++) {
        const y = lo + (hi - lo) * (k + between(0.2, 0.8)) / count, [, , w] = ring(shape, y);
        let a = from + between(0, 0.5);
        while (a < to) {
          const end = Math.min(to, a + between(0.5, 2.6)), n = Math.max(2, Math.ceil((end - a) * w / 0.008));
          trace(shape, bone, steps(n, (u) => [y, a + (end - a) * u]), light * between(0.3, 1), 0.0017, loose);
          a = end + between(0.08, 0.7);
        }
      }
    };
    /* tiny words of light on it, as on the hologram */
    const words = (shape, bone, count, lo, hi, light, { from = 0, to = TAU, loose = null } = {}) => {
      for (let i = 0; i < count; i++) {
        const y = between(lo, hi), [, , w] = ring(shape, y); let a = between(from, to);
        for (let k = 0, n = 1 + Math.floor(rnd() * 5); k < n; k++) {
          const len = between(0.002, 0.008) / Math.max(w, 0.02);
          if (a + len < to) trace(shape, bone, [[y, a], [y, a + len]], light * between(0.4, 1), between(0.0028, 0.0046), loose);
          a += len + 0.004 / Math.max(w, 0.02);
        }
      }
    };
    const dot = (shape, bone, y, a, bright, wide, loose = null) => { const [p, n] = on(shape, y, a); put(p, bone(y), p, bone(y), n, bright, wide, DOT, loose ? loose(y) : 0); };
    const body = () => BODY;

    /* head */
    threads(SKULL, () => HEAD, 46, 0.872, 0.999, 0.72, { lean: 0.1, gap: 0.12 });
    slices(SKULL, () => HEAD, 26, 0.874, 0.996, 0.5);
    words(SKULL, () => HEAD, 26, 0.885, 0.975, 0.8);
    /* jacket: it is cut close, with a high collar and long lapels */
    threads(TORSO, neck, 84, 0.6, 0.842, 0.62, { lean: 0.1 });
    threads(TORSO, neck, 22, 0.835, 0.882, 0.5, { lean: 0.05 });
    slices(TORSO, neck, 34, 0.6, 0.835, 0.34);
    words(TORSO, neck, 150, 0.62, 0.825, 0.95);
    for (const side of [-1, 1]) {
      for (let k = 0; k < 4; k++) {
        const edge = (u) => 0.95 - 0.95 * u ** 0.8;
        trace(TORSO, neck, steps(26, (u) => [0.853 - (0.853 - 0.655) * u, side * (edge(u) + k * 0.018 + 0.02)]), k ? 0.75 : 1.7, k ? 0.0018 : 0.0028);
        trace(TORSO, neck, steps(24, (u) => [0.85 - 0.19 * u, side * (edge(u) + 0.1 + 0.52 * Math.sin(Math.PI * Math.min(1, u * 1.02)) ** 0.8 * (1 - 0.35 * u) + k * 0.016)]), k ? 0.5 : 1.25, k ? 0.0018 : 0.0025);
      }
      trace(TORSO, neck, steps(14, (u) => [0.853 + 0.011 * Math.sin(Math.PI * u), side * (0.9 + 2.24 * u)]), 1.3, 0.0026);
      trace(TORSO, neck, steps(8, (u) => [0.739 - 0.004 * u, side === 1 ? 0.62 + 0.42 * u : -0.62 - 0.42 * u]), 0.8, 0.0024);
    }
    for (const back of [0, Math.PI]) for (const side of [-1, 1]) trace(TORSO, neck, steps(14, (u) => [0.846 - 0.044 * u, back + side * (back ? -1 : 1) * (0.7 + 0.72 * u)]), 0.75, 0.002);  // the shoulders
    for (let k = 0; k < 3; k++) dot(TORSO, neck, 0.648 - k * 0.026, 0.09, 1.5, 0.0085);
    trace(TORSO, neck, steps(30, (u) => [0.655 - 0.05 * u, 0.02]), 1.1, 0.0024);

    /* the coat: open in front, longer behind, and it comes undone into light at the hem */
    const open = (y) => 0.02 + 0.62 * Math.min(1, Math.max(0, (0.6 - y) / 0.45)) ** 0.75, hem = (a) => 0.168 + 0.045 * Math.cos(a);
    for (let k = 0; k < 150; k++) {
      const u0 = (k + rnd()) / 150, low = hem(u0 * TAU) + between(-0.015, 0.12) * rnd(), b = between(0.25, 0.95), fold = 0.03 * Math.sin(u0 * TAU * 9);
      let y = 0.617;
      while (y > low) {
        const end = Math.max(low, y - between(0.08, 0.34)), n = Math.max(2, Math.ceil((y - end) / 0.012)), top = y;
        trace(COAT, body, steps(n, (u) => { const h = top + (end - top) * u, o = open(h); return [h, o + (TAU - 2 * o) * (u0 + fold * 0.12 * hang(h))]; }), (u) => b * Math.min(1, 6 * (1 - u) + 0.05, 6 * u + 0.2), 0.0019, hang);
        y = end - between(0.004, 0.05);
      }
    }
    for (const side of [-1, 1]) for (let k = 0; k < 5; k++) trace(COAT, body, steps(36, (u) => { const h = 0.612 - (0.612 - 0.2) * u; return [h, side * (open(h) + k * 0.014)]; }), (u) => (k ? 0.5 : 1.35) * Math.min(1, 1.9 * (1 - u) + 0.04), k ? 0.0018 : 0.0027, hang);
    slices(COAT, body, 26, 0.25, 0.6, 0.24, { from: 0.68, to: TAU - 0.68, loose: hang });
    words(COAT, body, 110, 0.23, 0.6, 0.75, { from: 0.68, to: TAU - 0.68, loose: hang });
    for (let i = 0; i < 150; i++) { const a = between(0.6, TAU - 0.6); dot(COAT, body, hem(a) + between(-0.004, 0.05) * rnd(), a, between(0.3, 1), between(0.004, 0.0075), hang); }

    /* legs and shoes */
    for (const side of [-1, 1]) {
      threads(leg(side), body, 30, 0.036, 0.43, 0.85, { lean: 0.08 });
      slices(leg(side), body, 24, 0.04, 0.43, 0.3);
      trace(leg(side), body, steps(36, (u) => [0.045 + 0.38 * u, side * 0.05]), 0.8, 0.0021);  // the crease
      for (let k = 0; k < 13; k++) {  // a shoe, in outlines one above the other
        const u = k / 12, h = 0.002 + 0.036 * u, front = 0.074 * (1 - u ** 2.6) + 0.012, back = 0.03 - 0.006 * u, w = 0.0235 * (1 - 0.3 * u), turn = side * 0.16;
        const at = (a) => { const z = Math.cos(a) > 0 ? front * Math.cos(a) : back * Math.cos(a), x = w * Math.sin(a) * (Math.cos(a) > 0 ? 1 : 0.86); return [side * 0.052 + x * Math.cos(turn) + z * Math.sin(turn), h, -0.01 + z * Math.cos(turn) - x * Math.sin(turn)]; };
        for (let i = 0; i < 26; i++) if (!chance(0.12)) { const a = i / 26 * TAU, b = (i + 1) / 26 * TAU; put(at(a), BODY, at(b), BODY, [Math.sin(a), 0, 0.6 * Math.cos(a)], k ? 1.05 : 1.2, 0.002); }
      }
    }

    /* arms */
    ARM.forEach((first, i) => {
      const x = (i ? 1 : -1) * SHOULDER, bone = joint(first), shape = sleeve(x);
      threads(shape, bone, 34, 0.494, 0.829, 0.6, { lean: 0.16 });
      slices(shape, bone, 38, 0.5, 0.826, 0.34);
      words(shape, bone, 54, 0.5, 0.8, 0.85);
      for (const [y, b] of [[0.494, 1.6], [0.498, 0.7], [0.508, 0.9]]) trace(shape, bone, steps(26, (u) => [y, u * TAU]), b, 0.0023);  // the cuff
      hand(x, first + 2, i ? -1 : 1);
    });
    /* a hand, hanging down with its palm to the viewer. thumb: which side it is on */
    function hand(x, bone, thumb) {
      const line = (pts, bright, r) => {  // a finger: lines along a rounded, tapering rod, and its joints
        const along = (u) => { const f = Math.min(pts.length - 1.0001, u * (pts.length - 1)), k = Math.floor(f); return pts[k].map((v, j) => v + (pts[k + 1][j] - v) * (f - k)); };
        for (let k = 0; k < 7; k++) {
          const a = k / 7 * TAU, at = (u) => { const c = along(u), q = r * (1 - 0.35 * u) * Math.sqrt(Math.max(0, 1 - Math.max(0, (u - 0.86) / 0.14) ** 2)); return [x + c[0] + q * Math.sin(a), WRIST - c[1], c[2] + q * Math.cos(a)]; };
          for (let i = 0; i < 9; i++) put(at(i / 9), bone, at((i + 1) / 9), bone, [Math.sin(a), 0, Math.cos(a)], bright * between(0.7, 1), 0.0018);
        }
      };
      const palm = [[0, 0.0145, 0.0125], [0.014, 0.0165, 0.012], [0.032, 0.021, 0.0115], [0.048, 0.0215, 0.0095], [0.054, 0.02, 0.007]];
      for (let k = 0; k < 22; k++) {
        const a = k / 22 * TAU, at = (i) => { const [d, w, t] = palm[i]; return [x + w * Math.sin(a), WRIST - d, t * Math.cos(a)]; };
        for (let i = 0; i < 4; i++) if (!chance(0.1)) put(at(i), bone, at(i + 1), bone, [Math.sin(a), 0, Math.cos(a)], between(0.3, 0.6), 0.0018);
      }
      [[-0.0158, 0.036, 0.0046], [-0.0053, 0.0455, 0.005], [0.0053, 0.0485, 0.0051], [0.0155, 0.043, 0.0049]].forEach(([dx, len, r], k) => {  // from the little finger to the first
        const fan = (dx * 0.36), f = thumb * -1;
        line([[f * -dx * -1, 0.05, 0], [f * (dx + fan * 0.5), 0.05 + len * 0.5, 0.0035], [f * (dx + fan), 0.05 + len * 0.95, 0.0125 + 0.003 * (3 - k)]], 0.42, r);
      });
      line([[thumb * -0.012, 0.01, 0.003], [thumb * -0.0285, 0.032, 0.009], [thumb * -0.034, 0.055, 0.0165]], 0.42, 0.0056);
    }

    /* the floor he stands on: rings that carry his voice, and blue while he hears */
    for (const [r, b, n] of [[0.068, 0.5, 60], [0.104, 1, 90], [0.11, 0.45, 90], [0.142, 0.35, 110], [0.17, 0.7, 130], [0.174, 0.35, 130], [0.206, 0.2, 140]]) {
      const from = rnd() * TAU, all = r === 0.104 ? TAU : between(3.4, 5.9);
      for (let i = 0; i < n; i++) { const a = from + i / n * all, c = from + (i + 0.86) / n * all; put([r * Math.sin(a), 0, r * Math.cos(a)], BODY, [r * Math.sin(c), 0, r * Math.cos(c)], BODY, [0, 1, 0], b, 0.0023, FLOOR); }
    }
    for (let i = 0; i < 72; i++) { const a = i / 72 * TAU, r = 0.18, l = i % 6 ? 0.006 : 0.015; put([r * Math.sin(a), 0, r * Math.cos(a)], BODY, [(r + l) * Math.sin(a), 0, (r + l) * Math.cos(a)], BODY, [0, 1, 0], 0.6, 0.0026, FLOOR); }
    /* soft light: in his chest, behind his head, and under his feet */
    for (const [y, w, b] of [[0.72, 0.62, 0.13], [0.94, 0.26, 0.12], [0.45, 0.7, 0.07], [0.02, 0.5, 0.07]]) put([0, y, 0], y > 0.9 ? HEAD : BODY, [0, y, 0], y > 0.9 ? HEAD : BODY, [0, 0, 1], b, w, GLOW);
    return new Float32Array(out);
  }

  /* ---------- how he stands ---------- */
  const add = (a, b, k = 1) => a.map((v, i) => v + b[i] * k), dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const unit = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); }, cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const times = (m, v) => [0, 1, 2].map((r) => m[r] * v[0] + m[3 + r] * v[1] + m[6 + r] * v[2]);  // matrices are kept column by column
  const both = (a, b) => [0, 3, 6].flatMap((c) => times(a, b.slice(c, c + 3)));
  const turnX = (a) => { const c = Math.cos(a), s = Math.sin(a); return [1, 0, 0, 0, c, s, 0, -s, c]; }, turnY = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, 0, -s, 0, 1, 0, s, 0, c]; }, turnZ = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, s, 0, -s, c, 0, 0, 0, 1]; };
  function down(d) {  // the shortest turn that takes straight down to d
    const c = -d[1], k = 1 / (1 + Math.max(c, -0.98)), v = [-d[2], 0, d[0]];
    return [c + v[0] * v[0] * k, v[2], v[0] * v[2] * k, -v[2], c, v[0], v[0] * v[2] * k, -v[0], c + v[2] * v[2] * k];
  }
  function flat(d, palm) { const z = unit(add(palm, d, -dot3(palm, d))), y = d.map((v) => -v), x = cross(y, z); return [...x, ...y, ...z]; }  // a hand pointing along d, its palm turned to `palm`
  // for each way of standing: the free arm's upper arm, forearm and hand, and where its palm faces
  const FREE = {
    rest: [[0.17, -0.98, -0.02], [0.05, -0.97, 0.2], [0, -0.97, 0.22], [-0.95, 0, 0.3]],
    talk: [[0.3, -0.93, 0.12], [0.52, -0.02, 0.84], [0.62, 0.1, 0.75], [-0.25, 0.92, 0.2]],
    think: [[0.12, -0.86, 0.46], [-0.42, 0.86, 0.32], [-0.5, 0.84, -0.12], [-0.3, 0, -1]],
    show: [[0.62, -0.74, 0.24], [0.86, 0.12, 0.48], [0.9, 0.16, 0.4], [0.1, 0.75, 0.6]],
  };
  const HOLD = [[-0.24, -0.96, 0.08], [-0.6, 0.12, 0.78], [-0.64, 0.02, 0.76], [0, 1, 0]];
  const OVER = 0.12;  // how far the hologram floats above his palm

  /* s: talk, think, hear and show (0 to 1), look (-1 left to 1 right), time, and the sound now (voice, kick).
     Gives the bones, the view, and where the hologram is, in its own radii with y down as in holo.js. */
  function pose(s) {
    const t = s.time, mix = (k) => { const w = { talk: s.talk, think: s.think, show: s.show }, rest = Math.max(0, 1 - s.talk - s.think - s.show); return unit([0, 1, 2].map((i) => FREE.rest[k][i] * rest + Object.entries(w).reduce((sum, [n, v]) => sum + FREE[n][k][i] * v, 0))); };
    const beat = s.talk * (0.10 * Math.sin(t * 2.3) + 0.07 * Math.sin(t * 3.7 + 1)), still = 0.02 * Math.sin(t * 0.9);
    const body = [0.006 * Math.sin(t * 0.52), 0.0035 * Math.sin(t * Math.PI * 2 / 5) - 0.008 * (s.kick || 0), 0], tilt = turnZ(0.012 * Math.sin(t * 0.52 + 0.4));
    const bones = [];
    const set = (m, from, to) => { bones.push([...m, ...add(to, times(m, from), -1)]); return m; };  // turns about `from`, which ends up at `to`
    const moved = (p) => add(times(tilt, p), body);
    set(tilt, [0, 0, 0], body);
    const nod = 0.05 * Math.sin(t * 0.7) * (1 - s.think) + 0.17 * s.think + 0.05 * s.hear + 0.05 * s.talk * Math.sin(t * 2.9);
    const head = both(turnY(0.4 * s.look - 0.34 * s.think * (1 - Math.abs(s.look)) + 0.07 * Math.sin(t * 0.37)), both(turnZ(0.1 * s.hear), turnX(nod)));
    set(head, [0, 0.868, -0.004], moved([0, 0.868, -0.004]));
    const arm = (side, [upper, fore, palm, facing]) => {
      const x = side * SHOULDER, shoulder = moved([x, TOP, 0]), a = unit(upper), f = unit(fore), h = unit(palm);
      const elbow = add(shoulder, times(set(down(a), [x, TOP, 0], shoulder), [0, ELBOW - TOP, 0]));
      const wrist = add(elbow, times(set(down(f), [x, ELBOW, 0], elbow), [0, WRIST - ELBOW, 0]));
      return [wrist, set(flat(h, facing), [x, WRIST, 0], wrist)];
    };
    const lift = 0.03 * Math.sin(t * 0.8) + 0.05 * s.talk + 0.12 * s.think, held = HOLD.map((d) => [...d]);
    held[1][1] += lift; held[0][0] -= 0.05 * s.talk; held[1][0] += 0.12 * s.think;
    const [wrist, open] = arm(-1, held);
    arm(1, [add(mix(0), [0.3 * beat, 0, 0]), add(mix(1), [0.4 * beat, beat + still, 0]), add(mix(2), [0.3 * beat, 1.5 * beat, 0]), mix(3)]);
    const view = both(turnX(0.16), turnY(0.16 * Math.sin(t * 0.21) - 0.1 + 0.3 * s.look));
    const orb = add(add(wrist, times(open, [0, -0.045, 0])), [0, OVER + 0.004 * Math.sin(t * 1.3), 0]);
    const [x, y, z] = times(view, world(orb)), near = 1 / (1 - z * 0.3);
    return { bones: bones.flatMap((b) => [b[0], b[1], b[2], 0, b[3], b[4], b[5], 0, b[6], b[7], b[8], 0, b[9], b[10], b[11], 1]), view, orb: world(orb), at: [x * near, -y * near] };
  }
  const world = ([x, y, z]) => [x * TALL, FEET + y * TALL, z * TALL];

  const VERTEX = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b; layout(location=3) in vec4 c; layout(location=4) in vec4 d;
  uniform mat4 bone[8]; uniform mat3 view; uniform vec3 orb; uniform float wave[32]; uniform float grow, time, flow, reach, pixel, halo, light, voice, restless, hear, size;
  out vec2 uv; out float lit, heat, cold; flat out float round_;
  const float TALL = ${TALL.toFixed(3)}, FEET = ${FEET.toFixed(3)};
  float loud(float far) { return wave[int(clamp(far * 12., 0., 31.))]; }
  vec3 posed(vec3 p, float which) { int i = int(which); vec3 one = (bone[i] * vec4(p, 1.)).xyz; float f = fract(which); return f < .001 ? one : mix(one, (bone[i + 1] * vec4(p, 1.)).xyz, f); }
  vec3 blown(vec3 p, float loose) {  // the coat, in a breeze that isn't there
    float k = loose * loose; p.x += k * (.011 * sin(time * .9 + p.y * 9.) + .006 * sin(time * 1.7 + p.z * 40.)); p.z += k * (.012 * sin(time * .7 + p.x * 14. + p.y * 7.) + .01 * voice * sin(time * 6. + p.y * 30.)); return p;
  }
  void main() {
    float kind = d.z, own = c.w, wide = d.y, now = 1.; round_ = kind == 1. || kind == 3. ? 1. : 0.; cold = 0.;
    vec3 p = a.xyz, q = b.xyz, n;
    if (kind < 1.5) { p = blown(p, d.w); q = blown(q, d.w); }
    if (kind == 1. && d.w > 0.) {  // light that comes off the hem and floats away
      float life = fract(time * (.05 + .06 * own) + own * 7.); vec3 off = vec3(.03 * sin(own * 50. + life * 4.), .07 * life * (own - .35), .03 * cos(own * 70. + life * 5.)) * (1. + life); p += off; q = p; now = sin(life * 3.1416);
    }
    float high = a.y;
    n = normalize(view * (mat3(bone[int(a.w)]) * c.xyz));
    if (kind != 2.) { p = posed(p, a.w); q = posed(q, b.w); }
    p = vec3(p.x, p.y, p.z) * TALL + vec3(0., FEET, 0.); q = vec3(q.x, q.y, q.z) * TALL + vec3(0., FEET, 0.);
    float far = distance(p, orb), w = loud(kind == 2. ? .9 + length(p.xz) * 1.4 : far);
    vec3 swell = (mat3(bone[int(a.w)]) * c.xyz) * (w - .24) * .022 * step(kind, 1.);  // the sound goes through him
    p += swell; q += swell;
    /* he forms from the feet up, out of light that winds round where he will be */
    float late = kind == 2. ? 0. : clamp(high, 0., 1.) * .62 + own * .16, home = smoothstep(0., 1., clamp((grow - late) / .22, 0., 1.)), off = 1. - home;
    if (off > 0. && kind != 3.) {
      float turned = off * (2.4 + 2. * own), k = cos(turned), s = sin(turned), out_ = 1. + off * (.5 + 1.3 * own); vec3 drop = vec3(0., -off * off * (.25 + .5 * own), 0.);
      if (kind == 2.) { out_ = home; drop = vec3(0.); }
      mat3 wind = mat3(k * out_, 0., -s * out_, 0., 1., 0., s * out_, 0., k * out_); p = wind * p + drop; q = wind * q + drop; p.y = max(p.y, FEET); q.y = max(q.y, FEET);
    }
    p = view * p * size; q = view * q * size;
    vec2 s0 = p.xy / (1. - p.z * .3), s1 = q.xy / (1. - q.z * .3), dir = s1 - s0; float len = length(dir); dir = len > 1e-6 ? dir / len : vec2(1., 0.);
    float thick = kind == 3. ? wide : max(wide, pixel * .75), spread = halo * step(kind, 2.5) * (.012 + wide * 2.5), ends = round_ > .5 ? thick + spread : spread * .3;
    vec2 at = mix(s0, s1, corner.x * .5 + .5) + dir * corner.x * ends + vec2(-dir.y, dir.x) * corner.y * (thick + spread);
    gl_Position = vec4(at / reach, 0., 1.); uv = corner;
    float edge = 1. - abs(n.z), rim = n.z > 0. ? .2 + 1.5 * pow(edge, 2.4) : .03 + .75 * pow(edge, 4.);  // seen through, brightest where he turns away
    if (d.x > 1. && kind == 0. && high > .05) rim = n.z > 0. ? .62 + .5 * edge : .06;                     // the cut of his coat is drawn in
    if (kind == 1.) rim = n.z > 0. || d.w > 0. ? 1. : .1; if (kind > 1.5) rim = 1.;
    float run = fract(high * 1.3 - flow * (.07 + .05 * own) - own * 5.), spark = pow(run, 34.) * step(kind, .5);  // light that climbs him, faster as he works
    float blink = .78 + .22 * sin(time * (.6 + own * 2.2) + own * 40.);
    now *= rim * blink * (.62 + 1.55 * w) * (1. + 1.8 * spark * (.6 + restless)) * min(1., home * 1.4) * (1. + 1.5 * home * off);
    now *= 1. + .3 * exp(-far * 3.2) * step(kind, 1.);                                       // lit by what he holds
    if (kind == 0.) now *= mix(1., .8, smoothstep(.17, .03, high));
    if (kind == 2.) { cold = hear; now = (.5 + 1.7 * w + .5 * hear) * home; }
    if (kind == 3.) now = (.6 + 1.1 * w) * smoothstep(.35, 1., grow);
    heat = clamp(kind == 3. ? .3 : .2 + .42 * now * d.x + .3 * exp(-far * 2.5) + .3 * spark, 0., 1.);
    lit = d.x * now * light * min(1., wide / thick * 1.3) * (halo > .5 ? (kind == 3. ? 0. : .12) : 1.);
  }`;
  const FRAGMENT = `#version 300 es
  precision highp float;
  in vec2 uv; in float lit, heat, cold; flat in float round_; uniform vec3 low, mid, high, cool; uniform float pixel, reach, halo, solid; out vec4 colour;
  void main() {
    float shape = round_ > .5 ? pow(max(0., 1. - length(uv)), 2.2) : halo > .5 ? pow(max(0., 1. - abs(uv.y)), 2.2) : 1. - uv.y * uv.y;
    vec3 tint = heat < .55 ? mix(low, mid, heat / .55) : mix(mid, high, (heat - .55) / .45);
    tint = mix(tint, cool, cold);
    float out_ = length(gl_FragCoord.xy * pixel / reach - 1.);
    vec3 shown = tint * lit * shape * (1. - smoothstep(.68, .97, out_));
    colour = vec4(shown, solid * max(shown.r, max(shown.g, shown.b)));  // as in holo.js
  }`;

  function mount(gl, compile) {
    const program = compile(VERTEX, FRAGMENT);
    if (!program) return null;
    const pieces = build(), count = pieces.length / SIZE, u = new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) }), set = gl.createVertexArray();
    gl.bindVertexArray(set);
    const buffer = (d) => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); };
    buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    buffer(pieces);
    for (let i = 0; i < 4; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
    gl.bindVertexArray(null);
    return (f, reach, px, solid) => {
      gl.useProgram(program); gl.bindVertexArray(set); gl.uniform1f(u.solid, solid ? 1 : 0);
      gl.uniformMatrix4fv(u.bone, false, f.bones); gl.uniformMatrix3fv(u.view, false, f.view); gl.uniform3f(u.orb, ...f.orb); gl.uniform1fv(u.wave, f.wave);
      for (const k of ["grow", "time", "flow", "light", "voice", "restless", "hear"]) gl.uniform1f(u[k], f[k] || 0);
      for (const k of ["low", "mid", "high", "cool"]) gl.uniform3f(u[k], ...f.tones[k].map((v) => v / 255));
      gl.uniform1f(u.size, f.size || 1); gl.uniform1f(u.reach, reach); gl.uniform1f(u.pixel, 2 * reach / px);
      for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      gl.bindVertexArray(null);
    };
  }
  return { build, pose, mount };
})();
if (typeof module !== "undefined") module.exports = Figure;
