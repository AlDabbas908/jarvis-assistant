"use strict";
/* Jarvis on his feet: "stand up" (stage.py). A tall figure in a long coat, drawn in the same thin light as the hologram, with
   no face. The hologram itself shrinks and comes to rest over his open hand, so it is still him: his voice and what he hears run
   from it through the rest of him. Friday stands in a long gown of ribbons with her knot of light beside her, and Ultron is
   put together from broken plates, with his shell hanging from his claws and the last of Jarvis shut in it. They are drawn on the
   same canvas by holo.js, and core.js says how far they have formed, what they are doing, which way they look, and how they go when
   they are shut down. Original drawings: figures made up from the numbers below, not after anyone. */

const Figure = (() => {
  const LINE = 0, DOT = 1, FLOOR = 2, GLOW = 3, SIZE = 16;
  const FEET = -1.15;  // in the hologram's radii. Below, each is 1 tall and stands on 0; x to the viewer's right, z to the viewer
  const LOOKS = { jarvis: { tall: 2.38, shoulder: 0.108 }, friday: { tall: 2.26, shoulder: 0.089 }, ultron: { tall: 2.46, shoulder: 0.146 }, own: { tall: 2.38, shoulder: 0.108 }, edith: { tall: 2.32, shoulder: 0.1 } };  // how tall, and where the arms hang
  const BODY = 0, HEAD = 1, ARM = [2, 5];  // bones: the arm that holds the hologram (on the viewer's left), then the free one: upper arm, forearm, hand
  const TOP = 0.806, ELBOW = 0.634, WRIST = 0.489;

  // height, middle (x, z), half width, half depth
  const TORSO = [[0.5, 0, 0, 0.088, 0.058], [0.56, 0, 0, 0.083, 0.055], [0.615, 0, 0, 0.074, 0.05], [0.67, 0, 0.002, 0.084, 0.056], [0.73, 0, 0.004, 0.101, 0.065], [0.775, 0, 0.002, 0.114, 0.061],
    [0.804, 0, -0.002, 0.117, 0.05], [0.822, 0, -0.004, 0.096, 0.042], [0.838, 0, -0.004, 0.056, 0.037], [0.853, 0, -0.002, 0.034, 0.034], [0.866, 0, 0.002, 0.028, 0.031], [0.885, 0, 0.003, 0.027, 0.03]];
  const SKULL = [[0.868, 0, 0.018, 0.014, 0.018], [0.876, 0, 0.014, 0.024, 0.029], [0.893, 0, 0.009, 0.0335, 0.041], [0.915, 0, 0.004, 0.0395, 0.049], [0.94, 0, 0, 0.0425, 0.053], [0.963, 0, -0.003, 0.0405, 0.051],
    [0.982, 0, -0.004, 0.031, 0.04], [0.994, 0, -0.004, 0.017, 0.023], [1, 0, -0.004, 0.002, 0.003]];
  const COAT = [[0.13, 0, -0.016, 0.119, 0.1], [0.25, 0, -0.012, 0.113, 0.092], [0.4, 0, -0.006, 0.104, 0.08], [0.5, 0, -0.002, 0.095, 0.069], [0.57, 0, 0, 0.086, 0.059], [0.62, 0, 0, 0.076, 0.052]];
  const leg = (s) => [[0.035, s * 0.05, -0.012, 0.019, 0.021], [0.09, s * 0.05, -0.012, 0.022, 0.025], [0.19, s * 0.049, -0.012, 0.031, 0.035], [0.28, s * 0.047, 0, 0.032, 0.034], [0.4, s * 0.045, 0.002, 0.043, 0.046], [0.5, s * 0.043, 0, 0.049, 0.054]];
  const sleeve = (x) => [[0.493, x, 0, 0.0205, 0.0195], [0.54, x, 0, 0.0235, 0.0225], [0.6, x, 0, 0.0265, 0.0255], [0.64, x, 0, 0.0265, 0.0265], [0.7, x, 0, 0.031, 0.032], [0.76, x, 0, 0.0325, 0.036], [0.795, x, -0.001, 0.029, 0.034], [0.813, x, -0.002, 0.018, 0.024], [0.821, x, -0.002, 0.003, 0.004]];

  /* Friday: slighter, in a gown that opens to the floor */
  const BODICE = [[0.5, 0, 0, 0.076, 0.057], [0.56, 0, 0, 0.066, 0.049], [0.62, 0, 0, 0.056, 0.042], [0.67, 0, 0.002, 0.063, 0.047], [0.73, 0, 0.005, 0.077, 0.056], [0.775, 0, 0.003, 0.088, 0.05],
    [0.804, 0, -0.001, 0.093, 0.041], [0.822, 0, -0.003, 0.074, 0.035], [0.838, 0, -0.003, 0.041, 0.03], [0.853, 0, -0.001, 0.025, 0.026], [0.866, 0, 0.002, 0.021, 0.024], [0.885, 0, 0.003, 0.02, 0.023]];
  const HERS = SKULL.map(([y, x, z, w, d]) => [y, x, z, w * 0.9, d * 0.92]);
  const GOWN = [[0.008, 0, -0.03, 0.194, 0.158], [0.05, 0, -0.026, 0.17, 0.138], [0.14, 0, -0.018, 0.139, 0.118], [0.27, 0, -0.01, 0.105, 0.088], [0.4, 0, -0.003, 0.087, 0.07], [0.5, 0, 0, 0.077, 0.058], [0.57, 0, 0, 0.065, 0.049], [0.63, 0, 0, 0.056, 0.042]];
  const slim = (x) => sleeve(x).map(([y, x_, z, w, d]) => [y, x_, z, w * 0.72, d * 0.74]);
  /* Ultron: wide above, narrow below, and all of it in pieces */
  const CHEST = [[0.47, 0, 0, 0.069, 0.05], [0.53, 0, 0, 0.056, 0.044], [0.58, 0, 0, 0.052, 0.041], [0.635, 0, 0.002, 0.07, 0.052], [0.7, 0, 0.006, 0.112, 0.072], [0.755, 0, 0.005, 0.141, 0.078], [0.795, 0, -0.002, 0.146, 0.062],
    [0.82, 0, -0.008, 0.112, 0.048], [0.84, 0, -0.008, 0.06, 0.038], [0.86, 0, -0.003, 0.034, 0.031], [0.885, 0, 0.002, 0.027, 0.028]];
  const WEDGE = [[0.862, 0, 0.026, 0.006, 0.01], [0.88, 0, 0.017, 0.0195, 0.028], [0.906, 0, 0.008, 0.0325, 0.042], [0.938, 0, 0.002, 0.0385, 0.05], [0.968, 0, -0.007, 0.0365, 0.049], [0.992, 0, -0.016, 0.025, 0.036], [1.01, 0, -0.022, 0.006, 0.01]];
  const shank = (s) => [[0.005, s * 0.088, 0.012, 0.004, 0.006], [0.05, s * 0.084, 0.004, 0.0125, 0.015], [0.15, s * 0.078, -0.012, 0.022, 0.028], [0.23, s * 0.072, -0.012, 0.028, 0.034], [0.285, s * 0.066, 0.002, 0.025, 0.03], [0.4, s * 0.052, 0.002, 0.04, 0.045], [0.49, s * 0.04, 0, 0.044, 0.049]];
  const plated = (x) => sleeve(x).map(([y, x_, z, w, d]) => [y, x_, z, w * (y > 0.68 ? 1.22 : 1.06), d * 1.1]);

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
  function on(shape, y, round) {  // (a shape can be a sum of its own, too) a point on it (0: towards the viewer, a quarter turn: to the right) and which way it faces
    if (typeof shape === "function") return shape(y, round);
    const [x, z, w, d] = ring(shape, y), [, , w1] = ring(shape, y + 0.004), s = Math.sin(round), c = Math.cos(round);
    const n = [s / Math.max(w, 0.002), -(w1 - w) / 0.004 / Math.max(w, 0.002), c / Math.max(d, 0.002)], l = Math.hypot(...n);
    return [[x + w * s, y, z + d * c], n.map((v) => v / l)];
  }
  const joint = (first) => (y) => {  // which bone moves a point of an arm: it bends softly at the elbow and the wrist
    const bend = (at, r) => smooth(Math.min(1, Math.max(0, (at + r - y) / (2 * r))));
    return first + (y > 0.56 ? bend(ELBOW, 0.024) : 1 + bend(WRIST, 0.006)) * 0.9999;
  };
  const neck = (y) => 0.9999 * smooth(Math.min(1, Math.max(0, (y - 0.845) / 0.03)));

  function build(who = "jarvis", seed = 11) {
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

    const SHOULDER = LOOKS[who].shoulder;
    if (who === "friday") friday(); else if (who === "ultron") ultron(); else jarvis();
    return new Float32Array(out);

    function jarvis() {
      /* head */
      threads(SKULL, () => HEAD, 46, 0.872, 0.999, 0.72, { lean: 0.1, gap: 0.12 });
      slices(SKULL, () => HEAD, 26, 0.874, 0.996, 0.5);
      words(SKULL, () => HEAD, 26, 0.885, 0.975, 0.8);
      if (who === "edith") for (const side of [-1, 1]) {  // the glasses she is, on a face that isn't there
        for (let k = 0; k < 5; k++) { const r = 1 + 0.05 * k; let last = null; for (let i = 0; i <= 44; i++) { const a = i / 44 * TAU, p = [side * 0.0195 + 0.0155 * r * Math.cos(a), 0.938 + 0.0105 * r * Math.sin(a), 0.0605 - 6 * (side * 0.0195 + 0.0155 * r * Math.cos(a)) ** 2]; if (last) put(last, HEAD, p, HEAD, [0, 0, 1], k % 4 ? 1 : 2, 0.0028); last = p; } }
        for (let k = 0; k < 4; k++) put([side * 0.0355, 0.941 + k * 0.001, 0.052], HEAD, [side * 0.045, 0.943 + k * 0.001, 0], HEAD, [side, 0, 0.3], 1.4, 0.0024);
        put([0, 0.9405, 0.0615], HEAD, [side * 0.005, 0.939, 0.061], HEAD, [0, 0, 1], 2, 0.0034);
      }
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
      /* the floor he stands on: rings that carry his voice, and blue while he hears */
      for (const [r, b, n] of [[0.068, 0.5, 60], [0.104, 1, 90], [0.11, 0.45, 90], [0.142, 0.35, 110], [0.17, 0.7, 130], [0.174, 0.35, 130], [0.206, 0.2, 140]]) {
        const from = rnd() * TAU, all = r === 0.104 ? TAU : between(3.4, 5.9);
        for (let i = 0; i < n; i++) { const a = from + i / n * all, c = from + (i + 0.86) / n * all; put([r * Math.sin(a), 0, r * Math.cos(a)], BODY, [r * Math.sin(c), 0, r * Math.cos(c)], BODY, [0, 1, 0], b, 0.0023, FLOOR); }
      }
      for (let i = 0; i < 72; i++) { const a = i / 72 * TAU, r = 0.18, l = i % 6 ? 0.006 : 0.015; put([r * Math.sin(a), 0, r * Math.cos(a)], BODY, [(r + l) * Math.sin(a), 0, (r + l) * Math.cos(a)], BODY, [0, 1, 0], 0.6, 0.0026, FLOOR); }
      /* soft light: in his chest, behind his head, and under his feet */
      for (const [y, w, b] of [[0.72, 0.62, 0.13], [0.94, 0.26, 0.12], [0.45, 0.7, 0.07], [0.02, 0.5, 0.07]]) put([0, y, 0], y > 0.9 ? HEAD : BODY, [0, y, 0], y > 0.9 ? HEAD : BODY, [0, 0, 1], b, w, GLOW);
    }

    /* a hand, hanging down with its palm to the viewer. thumb: which side it is on */
    function hand(x, bone, thumb, slight = 1) {
      const line = (pts, bright, r) => {  // a finger: lines along a rounded, tapering rod, and its joints
        const along = (u) => { const f = Math.min(pts.length - 1.0001, u * (pts.length - 1)), k = Math.floor(f); return pts[k].map((v, j) => v + (pts[k + 1][j] - v) * (f - k)); };
        for (let k = 0; k < 7; k++) {
          const a = k / 7 * TAU, at = (u) => { const c = along(u), q = r * (1 - 0.35 * u) * Math.sqrt(Math.max(0, 1 - Math.max(0, (u - 0.86) / 0.14) ** 2)); return [x + (c[0] + q * Math.sin(a)) * slight, WRIST - c[1] * (0.5 + 0.5 * slight), (c[2] + q * Math.cos(a)) * slight]; };
          for (let i = 0; i < 9; i++) put(at(i / 9), bone, at((i + 1) / 9), bone, [Math.sin(a), 0, Math.cos(a)], bright * between(0.7, 1), 0.0018);
        }
      };
      const palm = [[0, 0.0145, 0.0125], [0.014, 0.0165, 0.012], [0.032, 0.021, 0.0115], [0.048, 0.0215, 0.0095], [0.054, 0.02, 0.007]];
      for (let k = 0; k < 22; k++) {
        const a = k / 22 * TAU, at = (i) => { const [d, w, t] = palm[i]; return [x + w * slight * Math.sin(a), WRIST - d * (0.5 + 0.5 * slight), t * slight * Math.cos(a)]; };
        for (let i = 0; i < 4; i++) if (!chance(0.1)) put(at(i), bone, at(i + 1), bone, [Math.sin(a), 0, Math.cos(a)], between(0.3, 0.6), 0.0018);
      }
      [[-0.0158, 0.036, 0.0046], [-0.0053, 0.0455, 0.005], [0.0053, 0.0485, 0.0051], [0.0155, 0.043, 0.0049]].forEach(([dx, len, r], k) => {  // from the little finger to the first
        const fan = (dx * 0.36), f = thumb * -1;
        line([[f * -dx * -1, 0.05, 0], [f * (dx + fan * 0.5), 0.05 + len * 0.5, 0.0035], [f * (dx + fan), 0.05 + len * 0.95, 0.0125 + 0.003 * (3 - k)]], 0.42, r);
      });
      line([[thumb * -0.012, 0.01, 0.003], [thumb * -0.0285, 0.032, 0.009], [thumb * -0.034, 0.055, 0.0165]], 0.42, 0.0056);
    }

    /* rings, ticks or cracks on the floor: at(k, u) is a point on line k, u along it */
    function floor(lines, pieces, at, bright, wide = 0.0023, gap = 0.86) {
      for (let k = 0; k < lines; k++) for (let i = 0; i < pieces; i++) put(at(k, i / pieces), BODY, at(k, (i + gap) / pieces), BODY, [0, 1, 0], bright(k), wide, FLOOR);
    }
    function glows(list) { for (const [y, w, b] of list) put([0, y, 0], y > 0.9 ? HEAD : BODY, [0, y, 0], y > 0.9 ? HEAD : BODY, [0, 0, 1], b, w, GLOW); }

    /* Friday: everything on her is a ribbon that winds round her, as in the knot she otherwise is */
    function friday() {
      const drop = (y) => Math.min(1, Math.max(0, (0.6 - y) / 0.58)), sway = (y) => 0.9 * drop(y) ** 1.3;
      const gown = (y, a) => {  // it falls in folds, deeper towards the hem
        const [p, n] = on(GOWN, y, a), [x, z] = ring(GOWN, y), r = 1 + drop(y) * (0.1 * Math.sin(a * 6 + y * 5) + 0.045 * Math.sin(a * 11 - y * 9)), side = 0.75 * drop(y) * Math.cos(a * 6 + y * 5);
        const m = [n[0] - side * Math.cos(a), n[1], n[2] + side * Math.sin(a)], l = Math.hypot(...m); return [[x + (p[0] - x) * r, y, z + (p[2] - z) * r], m.map((v) => v / l)];
      };
      threads(HERS, () => HEAD, 40, 0.872, 0.998, 0.66, { lean: 0.16, gap: 0.12 });
      slices(HERS, () => HEAD, 18, 0.874, 0.99, 0.4);
      threads(BODICE, neck, 70, 0.6, 0.846, 0.6, { lean: 0.22 });
      threads(BODICE, neck, 18, 0.835, 0.882, 0.5, { lean: 0.05 });
      slices(BODICE, neck, 20, 0.61, 0.83, 0.24);
      words(BODICE, neck, 60, 0.62, 0.82, 0.8);
      /* sashes of silk: from each shoulder across to the other side, and on round the gown to the floor */
      const sash = (shape, bone, wide, top, low, from, turns, bright, loose, n = 90) => {
        for (let k = 0; k < 11; k++) {
          const v = k / 10 * 2 - 1, edge = Math.abs(v) > 0.95, own = rnd();
          trace(shape, bone, steps(n, (u) => { const y = top + (low - top) * u; return [y, from + turns * u + v * wide * (0.6 + 0.4 * Math.sin(u * 5 + from))]; }),
            (u) => bright * (edge ? 1.3 : 0.8) * Math.min(1, 9 * u + 0.1, 5 * (1 - u) + 0.05), edge ? 0.0027 : 0.0018, loose, own);
        }
      };
      sash(BODICE, neck, 0.2, 0.835, 0.61, -1.05, 2.1, 1.15, null, 40);
      sash(BODICE, neck, 0.16, 0.835, 0.61, 1.05 + Math.PI, 2.1, 0.9, null, 40);
      for (const [from, turns, wide, b] of [[1.05, 3.1, 0.2, 1.15], [3.1, 2.7, 0.17, 0.95], [5, 2.9, 0.15, 0.9]]) sash(gown, body, wide, 0.622, 0.03, from, turns, b, drop);
      for (const y of [0.612, 0.618, 0.63]) trace(BODICE, neck, steps(40, (u) => [y + 0.006 * Math.sin(u * TAU), u * TAU]), 1.15, 0.0023);  // the waist
      for (let k = 0; k < 170; k++) {  // the gown itself, in fine threads that wind a little as they fall
        const a0 = (k + rnd()) / 170 * TAU, low = 0.012 + 0.05 * rnd() ** 3, b = between(0.22, 0.85);
        let y = 0.62;
        while (y > low) {
          const end = Math.max(low, y - between(0.1, 0.4)), n = Math.max(2, Math.ceil((y - end) / 0.014)), top = y;
          trace(gown, body, steps(n, (u) => { const h = top + (end - top) * u; return [h, a0 + sway(h)]; }), (u) => b * Math.min(1, 6 * (1 - u) + 0.1, 6 * u + 0.2), 0.0019, drop);
          y = end - between(0.004, 0.05);
        }
      }
      for (let k = 0; k < 4; k++) trace(gown, body, steps(130, (u) => [0.013 + k * 0.006 + 0.007 * Math.sin(u * TAU * 5), u * TAU]), k ? 0.45 : 1.15, k ? 0.0018 : 0.0026, drop);
      for (let i = 0; i < 170; i++) dot(gown, body, between(0.02, 0.4) * rnd() + 0.01, rnd() * TAU, between(0.3, 1), between(0.004, 0.0075), drop);
      /* her hair: long strands from the crown, down her back and out on the air */
      for (let k = 0; k < 150; k++) {
        const v = (k + rnd()) / 150 * 2 - 1, a = Math.PI + v * 2.15, [root, n] = on(HERS, between(0.955, 0.993), a), long = between(0.62, 1) * (1 - 0.25 * Math.abs(v)), own = rnd(), b = between(0.16, 0.6) * (k % 12 ? 1 : 1.5), wave = between(0, 6), lift = between(0.004, 0.011);
        let last = null;
        for (let i = 0; i <= 26; i++) {
          const u = i / 26, h = root[1] - (root[1] - 0.56) * u * long, round = Math.min(1, Math.max(0, (h - 0.875) / 0.05)), [on_] = on(HERS, Math.max(0.885, Math.min(h, root[1])), a), fall = Math.max(0, 0.9 - h);
          const free = [root[0] * (0.95 + 1.1 * fall) + 0.62 * fall ** 1.6 + 0.012 * Math.sin(u * 7 + wave) * u, h, -0.045 - 0.16 * fall + root[2] * 0.4 - 0.02 * Math.cos(v * 3) + 0.01 * Math.cos(u * 6 + wave) * u];
          const p = u < 0.02 ? root : [0, 1, 2].map((j) => (j === 1 ? h : (on_[j] + n[j] * lift) * round + free[j] * (1 - round)));
          if (last && !(last[0][1] < p[1])) put(last[0], neck(last[0][1]), p, neck(p[1]), n, b * Math.min(1, 6 * (1 - u) + 0.1), 0.0019, LINE, 1.5 * Math.min(1, fall * 4), own);
          last = [p];
        }
      }
      ARM.forEach((first, i) => {
        const x = (i ? 1 : -1) * SHOULDER, bone = joint(first), shape = slim(x);
        threads(shape, bone, 24, 0.494, 0.826, 0.55, { lean: 0.3 });
        slices(shape, bone, 18, 0.5, 0.82, 0.26);
        for (const [from, turns] of [[0.4, 7], [2.5, 7]]) for (let k = 0; k < 5; k++) trace(shape, bone, steps(60, (u) => [0.82 - 0.322 * u, from + (i ? 1 : -1) * turns * u + k * 0.13]), k % 4 ? 0.45 : 1.15, k % 4 ? 0.0017 : 0.0023);  // a ribbon wound round each arm
        hand(x, first + 2, i ? -1 : 1, 0.82);
      });
      /* the floor: petals */
      const petal = (r, d, k, turn) => (_, u) => { const a = u * TAU, f = r + d * Math.sin(a * k + turn); return [f * Math.sin(a), 0, f * Math.cos(a)]; };
      for (const [r, d, k, turn, b] of [[0.184, 0.017, 5, 0, 0.9], [0.184, 0.017, 5, Math.PI, 0.55], [0.202, 0.008, 10, 0, 0.3], [0.165, 0.009, 5, 1, 0.3]]) floor(1, 150, petal(r, d, k, turn), () => b);
      glows([[0.72, 0.56, 0.12], [0.94, 0.28, 0.12], [0.3, 0.8, 0.07], [0.02, 0.55, 0.07]]);
    }

    /* Ultron: plates with crooked edges and writing on them, as on the shell he otherwise is, and shards that stand off him.
       A plate has one number of its own, so that it moves, flickers and falls as one piece */
    function ultron() {
      const plates = (shape, bone, rows, lo, hi, across, light, skip = () => false) => {
        for (let r = 0; r < rows; r++) {
          const tall = (hi - lo) / rows, y0 = lo + tall * (r + 0.5), [, , w, d] = ring(shape, y0), size = tall * across, count = Math.max(3, Math.round(TAU * (w + d) / 2 / size)), turn = rnd() * TAU / count;
          for (let c = 0; c < count; c++) {
            const a0 = turn + (c + (r % 2) / 2) / count * TAU, half = Math.PI / count, own = rnd(), lift = between(0.001, 0.011), sides = 4 + Math.floor(rnd() * 2), tip = between(-0.5, 0.5);
            if (skip(y0, Math.atan2(Math.sin(a0), Math.cos(a0))) || chance(0.1)) continue;  // some are missing
            const at = (x, y, h = lift) => { const [p, n] = on(shape, Math.min(hi, Math.max(lo, y0 + y * tall * 0.52)), a0 + x * half * 1.02); return [p.map((v, j) => v + n[j] * h), n]; };
            const line = (x0, y0_, x1, y1, bright, wide, h = lift) => { const [p] = at(x0, y0_, h), [q, n] = at(x1, y1, h); put(p, bone(p[1]), q, bone(q[1]), n, bright, wide, LINE, 0, own); };
            const corner = Array.from({ length: sides }, (_, k) => { const t = tip + (k + 0.5 + between(-0.2, 0.2)) / sides * TAU, l = between(0.98, 1.3); return [Math.max(-1, Math.min(1, Math.cos(t) * l)), Math.max(-1, Math.min(1, Math.sin(t) * l))]; });
            corner.forEach((p, k) => {
              const q = corner[(k + 1) % sides], cut = chance(0.2) ? between(0.5, 0.85) : 1, m = 3;
              for (let i = 0; i < m; i++) { const u = i / m * cut, v = (i + 1) / m * cut, P = (f) => [p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f]; line(...P(u), ...P(v), light * 1.3, 0.0024); line(...P(u).map((z) => z * 0.86), ...P(v).map((z) => z * 0.86), light * 0.55, 0.0017, lift + 0.003); }
            });
            const inside = (x, y) => corner.every((p, k) => { const q = corner[(k + 1) % sides]; return (q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0]) > 0.12; });
            for (let y = -0.75; y < 0.8; y += 0.0072 / tall * 1.9) for (let x = -0.9; x < 0.9;) { const l = between(0.06, 0.4); if (inside(x, y) && inside(x + l, y) && chance(0.7)) line(x, y, x + l, y, light * between(0.25, 0.9), 0.0021); x += l + between(0.05, 0.16); }
          }
        }
      };
      /* a long splinter from p to q, wide at its foot */
      const shard = (p, q, bone, wide, light, loose = 0) => {
        const own = rnd(), along = unit(add(q, p, -1)), side = unit(cross(along, Math.abs(along[2]) > 0.8 ? [1, 0, 0] : [0, 0, 1])), out_ = cross(side, along), foot = [side, out_, side.map((v) => -v)].map((s_) => add(p, s_, wide)), knee = [side, out_, side.map((v) => -v)].map((s_) => add(p.map((v, i) => v + (q[i] - v) * 0.22), s_, wide * 1.25));
        const n = [side[0] * 0.3 + out_[0], side[1] * 0.3 + out_[1], side[2] * 0.3 + out_[2]];
        const line = (a, b, bright, thick) => put(a, bone, b, bone, n, bright, thick, LINE, loose, own);
        foot.forEach((f, i) => { line(f, knee[i], light * 1.1, 0.0022); for (let m = 0; m < 3; m++) line(knee[i].map((v, j) => v + (q[j] - v) * m / 3), knee[i].map((v, j) => v + (q[j] - v) * (m + 1) / 3), light * (i === 1 ? 1.45 : 1.15), i === 1 ? 0.0027 : 0.0021); line(f, foot[(i + 1) % 3], light, 0.0019); });
        for (let u = 0.24; u < 0.86; u += 0.05) if (chance(0.7)) { const c = p.map((v, i) => v + (q[i] - v) * u), h = wide * 1.1 * (1 - u); line(add(c, side, h * between(-1, 0)), add(c, side, h * between(0, 1)), light * between(0.4, 0.8), 0.0019); }
      };
      const face = (y, a) => Math.abs(a) < 0.34 && y > 0.875;
      plates(WEDGE, () => HEAD, 7, 0.866, 1.006, 1.15, 0.9, face);
      for (const side of [-1, 1]) for (let k = 0; k < 3; k++) trace(WEDGE, () => HEAD, steps(9, (u) => [0.872 + 0.13 * u, side * (0.1 + 0.05 * k + 0.12 * Math.abs(((u * 4.5 + k * 0.2) % 1) - 0.5) + 0.12 * u)]), k ? 0.6 : 1.7, k ? 0.0019 : 0.0027, null, 0.5);  // no face: a crack from top to bottom, with light in it
      plates(CHEST, neck, 9, 0.47, 0.842, 1.25, 0.9);
      plates(CHEST, neck, 2, 0.842, 0.882, 1.2, 0.6);
      for (let k = 0; k < 9; k++) { const u = k / 8 - 0.5; shard([u * 0.05, 0.955 + 0.03 * Math.cos(u * 3), -0.03], [u * 0.2, 1.05 - 0.09 * Math.abs(u) + 0.02 * (k % 2), -0.1 - 0.03 * (k % 3)], HEAD, 0.0065, 0.85); }  // splinters at the back of his head
      for (const side of [-1, 1]) {
        plates(shank(side), body, 9, 0.012, 0.49, 1.2, 0.88);
        shard([side * 0.07, 0.29, 0.028], [side * 0.078, 0.37, 0.06], BODY, 0.013, 0.95);  // the knee
        for (let k = 0; k < 4; k++) shard([side * (0.1 + 0.018 * k), 0.812 - 0.006 * k, -0.02 - 0.008 * k], [side * (0.15 + 0.042 * k), 0.93 - 0.028 * k + 0.012 * (k % 2), -0.06 - 0.02 * k], BODY, 0.0125, 1);  // off his shoulders
      }
      for (let k = 0; k < 17; k++) {  // a cloak of splinters down his back
        const v = k / 16 * 2 - 1, long = 0.6 - 0.2 * Math.abs(v) + between(-0.09, 0.05) + (k % 2 ? 0.05 : -0.05), top = 0.79 - 0.05 * rnd();
        shard([v * 0.125, top, -0.07 - 0.02 * Math.cos(v * 1.5)], [v * between(0.19, 0.235), top - long, -0.13 - 0.05 * Math.cos(v * 1.5)], BODY, 0.0165, 0.8, 0.4);
      }
      ARM.forEach((first, i) => {
        const side = i ? 1 : -1, x = side * SHOULDER, bone = joint(first), shape = plated(x);
        plates(shape, bone, 9, 0.497, 0.826, 1.35, 0.88);
        shard([x, 0.642, -0.024], [x + side * 0.016, 0.69, -0.1], first, 0.011, 0.95);  // the elbow
        shard([x + side * 0.026, 0.55, 0], [x + side * 0.05, 0.63, -0.02], first + 1, 0.009, 0.9);
        claw(x, first + 2, i ? -1 : 1);
      });
      function claw(x, bone, thumb) {
        const fingers = [[-0.021, 0.082, 0.004], [-0.0075, 0.1, 0.0045], [0.0075, 0.104, 0.0045], [0.021, 0.09, 0.004]].map(([dx, len, r]) => [[x - thumb * dx * 0.7, WRIST - 0.036, 0], [x - thumb * dx * 1.35, WRIST - 0.036 - len * 0.52, 0.017], [x - thumb * dx * 1.5, WRIST - 0.036 - len, 0.002], r]);
        fingers.push([[x + thumb * 0.016, WRIST - 0.012, 0.004], [x + thumb * 0.041, WRIST - 0.044, 0.018], [x + thumb * 0.042, WRIST - 0.085, 0.02], 0.0048]);
        for (const [root, knuckle, tip, r] of fingers) {
          const own = rnd(), round = (c, k, w) => [c[0] + w * Math.sin(k / 4 * TAU), c[1], c[2] + w * Math.cos(k / 4 * TAU)];
          for (let k = 0; k < 4; k++) { const n = [Math.sin(k / 4 * TAU), 0, Math.cos(k / 4 * TAU)], line = (a, b, l) => put(a, bone, b, bone, n, l, 0.0021, LINE, 0, own); line(round(root, k, r), round(knuckle, k, r * 1.15), 1.05); line(round(knuckle, k, r * 1.15), tip, 1.15); line(round(knuckle, k, r * 1.15), round(knuckle, (k + 1) % 4, r * 1.15), 1.1); }
        }
        const own = rnd();
        for (let k = 0; k < 14; k++) { const a = k / 14 * TAU, c = (k + 1) / 14 * TAU, at = (q, d, w) => [x + w * Math.sin(q), WRIST - d, 0.011 * Math.cos(q)]; for (const [d, w] of [[0.002, 0.017], [0.02, 0.021], [0.038, 0.023]]) put(at(a, d, w), bone, at(c, d, w), bone, [Math.sin(a), 0, Math.cos(a)], 0.8, 0.002, LINE, 0, own); put(at(a, 0.002, 0.017), bone, at(a, 0.038, 0.023), bone, [Math.sin(a), 0, Math.cos(a)], 0.55, 0.0018, LINE, 0, own); }
      }
      /* the floor has cracked under him */
      const cracks = Array.from({ length: 15 }, (_, k) => { let a = (k + between(-0.3, 0.3)) / 15 * TAU, r = 0.045; const pts = [[r, a]]; for (let i = 0; i < 5; i++) { r += between(0.014, 0.038); a += between(-0.24, 0.24); pts.push([r, a]); } return pts.map(([q, b]) => [q * Math.sin(b), 0, q * Math.cos(b)]); });
      floor(15, 5, (k, u) => { const f = Math.min(4.999, u * 5), i = Math.floor(f); return cracks[k][i].map((v, j) => v + (cracks[k][i + 1][j] - v) * (f - i)); }, (k) => 0.55 + 0.4 * (k % 2), 0.0026, 0.99);
      floor(15, 1, (k, u) => { const a = cracks[k][3], b = cracks[(k + 1) % 15][k % 2 ? 3 : 4]; return a.map((v, j) => v + (b[j] - v) * u); }, () => 0.4, 0.0021, 0.8);
      glows([[0.74, 0.7, 0.13], [0.94, 0.26, 0.1], [0.45, 0.7, 0.06], [0.02, 0.55, 0.09]]);
    }
  }

  /* ---------- how he stands ---------- */
  const add = (a, b, k = 1) => a.map((v, i) => v + b[i] * k), dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const unit = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); }, cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const times = (m, v) => [0, 1, 2].map((r) => m[r] * v[0] + m[3 + r] * v[1] + m[6 + r] * v[2]);  // matrices are kept column by column
  const both = (a, b) => [0, 3, 6].flatMap((c) => times(a, b.slice(c, c + 3)));
  const turnX = (a) => { const c = Math.cos(a), s = Math.sin(a); return [1, 0, 0, 0, c, s, 0, -s, c]; }, turnY = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, 0, -s, 0, 1, 0, s, 0, c]; }, turnZ = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, s, 0, -s, c, 0, 0, 0, 1]; };
  function down(d) {  // the shortest turn that takes straight down to d
    const c = -d[1], k = 1 / (1 + Math.max(c, -0.99999)), v = [-d[2], 0, d[0]];
    return [c + v[0] * v[0] * k, v[2], v[0] * v[2] * k, -v[2], c, v[0], v[0] * v[2] * k, -v[0], c + v[2] * v[2] * k];
  }
  function flat(d, palm) { const z = unit(add(palm, d, -dot3(palm, d))), y = d.map((v) => -v), x = cross(y, z); return [...x, ...y, ...z]; }  // a hand pointing along d, its palm turned to `palm`
  // for each way of standing: the free arm's upper arm, forearm and hand, and where its palm faces. end: the last thing they do, and `held` what the other arm does then
  const STANCE = {
    jarvis: {
      over: 0.12, hold: [[-0.24, -0.96, 0.08], [-0.6, 0.12, 0.78], [-0.64, 0.02, 0.76], [0, 1, 0]],
      free: {
        rest: [[0.17, -0.98, -0.02], [0.05, -0.97, 0.2], [0, -0.97, 0.22], [-0.95, 0, 0.3]],
        talk: [[0.3, -0.93, 0.12], [0.52, -0.02, 0.84], [0.62, 0.1, 0.75], [-0.25, 0.92, 0.2]],
        think: [[0.12, -0.86, 0.46], [-0.42, 0.86, 0.32], [-0.5, 0.84, -0.12], [-0.3, 0, -1]],
        show: [[0.62, -0.74, 0.24], [0.86, 0.12, 0.48], [0.9, 0.16, 0.4], [0.1, 0.75, 0.6]],
        end: [[0.3, -0.9, 0.3], [-0.74, 0.44, 0.5], [-0.92, 0.3, 0.2], [0, 0, -1]],  // a hand on his heart
        held: [[-0.4, -0.84, 0.36], [-0.5, 0.5, 0.7], [-0.5, 0.16, 0.84], [0, 1, 0]],
      },
    },
    friday: {  // her knot of light floats beside her head; the other hand is on her hip
      over: 0.12, hold: [[-0.42, -0.88, 0.2], [-0.56, 0.66, 0.5], [-0.56, 0.3, 0.76], [0, 1, 0.1]],
      free: {
        rest: [[0.56, -0.82, -0.08], [-0.68, -0.66, 0.34], [-0.6, -0.74, 0.32], [-0.5, 0, -0.86]],
        talk: [[0.36, -0.9, 0.2], [0.6, 0.3, 0.74], [0.66, 0.4, 0.6], [-0.3, 0.8, 0.5]],
        think: [[0.1, -0.86, 0.48], [-0.34, 0.9, 0.3], [-0.46, 0.86, -0.1], [-0.3, 0, -1]],
        show: [[0.68, -0.66, 0.26], [0.86, 0.3, 0.4], [0.9, 0.26, 0.34], [0.1, 0.7, 0.7]],
        end: [[0.62, -0.66, 0.36], [0.34, 0.92, 0.16], [0.16, 0.98, 0.06], [0, 0, 1]],
        held: [[-0.42, -0.86, 0.24], [-0.62, 0.7, 0.4], [-0.56, 0.4, 0.7], [0, 1, 0.1]],
      },
    },
    ultron: {  // the shell hangs under his claws
      over: -0.17, hold: [[-0.52, -0.84, 0.16], [-0.62, -0.1, 0.76], [-0.6, -0.2, 0.78], [0, -1, 0]],
      free: {
        rest: [[0.4, -0.91, -0.04], [0.16, -0.94, 0.3], [0.04, -0.96, 0.28], [-0.9, 0, 0.4]],
        talk: [[0.5, -0.8, 0.3], [0.42, 0.2, 0.88], [0.4, 0.42, 0.8], [-0.2, 0.86, 0.46]],
        think: [[0.62, -0.76, 0.16], [-0.1, 0.32, 0.94], [-0.2, 0.7, 0.68], [-0.6, 0.6, -0.5]],
        show: [[0.74, -0.62, 0.24], [0.92, 0.06, 0.38], [0.94, 0.02, 0.34], [0.1, -0.7, 0.7]],
        end: [[0.86, -0.46, 0.2], [0.72, 0.62, 0.3], [0.5, 0.84, 0.2], [-0.6, 0.2, 0.76]],
        held: [[-0.8, 0.02, 0.56], [-0.34, 0.62, 0.7], [-0.2, 0.2, 0.95], [0, -1, 0.1]],  // he lifts it up to look at
      },
    },
  };

  /* s: talk, think, hear and show (0 to 1), look (-1 left to 1 right), time, and the sound now (voice, kick).
     act and bend: his last gesture when he is shut down, and how far he bows. Gives the bones, the view, and where the hologram is, in its own radii with y down as in holo.js. */
  function pose(s) {
    const { shoulder: SHOULDER } = LOOKS[s.who || "jarvis"], { free: FREE, hold, over } = STANCE[s.who || "jarvis"] || STANCE.jarvis, act = s.act || 0;
    const t = s.time, mix = (k) => { const w = { talk: s.talk * (1 - act), think: s.think * (1 - act), show: s.show * (1 - act), end: act }, rest = Math.max(0, 1 - w.talk - w.think - w.show - act); return unit([0, 1, 2].map((i) => FREE.rest[k][i] * rest + Object.entries(w).reduce((sum, [n, v]) => sum + FREE[n][k][i] * v, 0))); };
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
    const lift = 0.03 * Math.sin(t * 0.8) + 0.05 * s.talk + 0.12 * s.think, held = hold.map((d, i) => unit(d.map((v, k) => v + (FREE.held[i][k] - v) * act)));
    held[1][1] += lift; held[0][0] -= 0.05 * s.talk; held[1][0] += 0.12 * s.think;
    const [wrist, open] = arm(-1, held);
    const hail = s.who === "friday" ? act * 0.34 * Math.sin(t * 8.5) : 0;  // she waves goodbye
    arm(1, [add(mix(0), [0.3 * beat, 0, 0]), add(mix(1), [0.4 * beat + hail, beat + still, 0]), add(mix(2), [0.3 * beat + 1.5 * hail, 1.5 * beat, 0]), mix(3)]);
    const view = both(turnX(0.16), turnY(0.16 * Math.sin(t * 0.21) - 0.1 + 0.3 * s.look));
    const orb = world(bowed(add(add(wrist, times(open, [0, -0.045, 0])), [0, over + 0.004 * Math.sin(t * 1.3), 0]), s.bend || 0), s.who);
    const [x, y, z] = times(view, orb), near = 1 / (1 - z * 0.3);
    return { bones: bones.flatMap((b) => [b[0], b[1], b[2], 0, b[3], b[4], b[5], 0, b[6], b[7], b[8], 0, b[9], b[10], b[11], 1]), view, orb, at: [x * near, -y * near] };
  }
  const world = ([x, y, z], who = "jarvis") => [x, y, z].map((v, i) => v * LOOKS[who].tall + (i === 1 ? FEET : 0));
  function bowed([x, y, z], bend) {  // from the hips up; as in the shader
    const a = bend * smooth(Math.min(1, Math.max(0, (y - 0.5) / 0.14))), h = y - 0.53;
    return [x, 0.53 + h * Math.cos(a) - z * Math.sin(a), h * Math.sin(a) + z * Math.cos(a)];
  }

  const VERTEX = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b; layout(location=3) in vec4 c; layout(location=4) in vec4 d;
  uniform mat4 bone[8]; uniform mat3 view; uniform vec3 orb; uniform float wave[32]; uniform float grow, time, flow, reach, pixel, halo, light, voice, restless, hear, size, tall, style, gone, bend;
  out vec2 uv; out float lit, heat, cold; flat out float round_;
  const float FEET = ${FEET.toFixed(3)};
  float loud(float far) { return wave[int(clamp(far * 12., 0., 31.))]; }
  vec3 posed(vec3 p, float which) { int i = int(which); vec3 one = (bone[i] * vec4(p, 1.)).xyz; float f = fract(which); return f < .001 ? one : mix(one, (bone[i + 1] * vec4(p, 1.)).xyz, f); }
  vec3 bowed(vec3 p) { float a = bend * smoothstep(.5, .64, p.y), h = p.y - .53, c = cos(a), s = sin(a); return vec3(p.x, .53 + h * c - p.z * s, h * s + p.z * c); }
  vec3 dart(float n) { return fract(sin(vec3(n, n + 9.7, n + 4.1) * 127.1) * 43758.5453) - .5; }
  /* shut down: how a piece goes. now: how bright it still is */
  vec3 leaves(vec3 p, float high, float own, inout float now) {
    if (style < .5) {  // Jarvis gives his light back: it streams up into the hologram
      float k = clamp((gone * 1.25 - high * .7 - own * .25) / .3, 0., 1.), in_ = k * k * (3. - 2. * k); now *= (1. + 2.2 * k) * (1. - smoothstep(.8, 1., k));
      return mix(p, orb, in_) + sin(k * 3.1416) * vec3(.3 * sin(own * 60. + k * 4.), .12 * cos(own * 90.), .3 * cos(own * 60. + k * 4.));
    }
    if (style < 1.5) {  // Friday comes undone, thread by thread, from the hem up
      float k = clamp((gone * 1.35 - high * .55 - own * .3) / .5, 0., 1.), a = k * k * (3. + 3. * own), c = cos(a), s = sin(a); now *= (1. + 1.4 * k) * (1. - smoothstep(.45, 1., k));
      p.xz = mat2(c, s, -s, c) * p.xz * (1. + k * (.5 + 1.3 * own)); p.y += k * k * (.2 + .7 * own) + .07 * sin(k * 9. + own * 30.) * k; return p;
    }
    float t = max(0., gone * 1.5 - own * .42 - .1 * distance(p, orb)), hit = smoothstep(0., .05, t); vec3 way = dart(own * 31.);  // Ultron breaks, and his plates come down
    now *= (1. + 2.5 * hit * exp(-t * 14.)) * (1. - smoothstep(.45, .95, t)); p += hit * way * vec3(.22, .16, .2) + t * way * vec3(1.5, .5, .9); p.y = max(p.y - 3.4 * t * t, min(p.y, FEET + .06 * own)); return p;
  }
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
    if (kind != 2.) { p = bowed(posed(p, a.w)); q = bowed(posed(q, b.w)); }
    p = p * tall + vec3(0., FEET, 0.); q = q * tall + vec3(0., FEET, 0.);
    float far = distance(p, orb), w = loud(kind == 2. ? .9 + length(p.xz) * 1.4 : far);
    vec3 swell = (mat3(bone[int(a.w)]) * c.xyz) * (w - .24) * .022 * step(kind, 1.);  // the sound goes through him
    p += swell; q += swell;
    /* he forms from the feet up, out of light that winds round where he will be */
    float late = kind == 2. ? 0. : clamp(high, 0., 1.) * .62 + own * .16, home = smoothstep(0., 1., clamp((grow - late) / .22, 0., 1.)), off = 1. - home;
    if (off > 0. && kind != 3.) {
      if (style > 1.5 && kind != 2.) { vec3 from = dart(own * 17.) * vec3(2.6, 1.6, 2.) * off * off; p += from; q += from; }  // Ultron's plates snap into place
      float turned = style > 1.5 ? 0. : off * (2.4 + 2. * own), k = cos(turned), s = sin(turned), out_ = style > 1.5 ? 1. : 1. + off * (.5 + 1.3 * own); vec3 drop = vec3(0., -off * off * (.25 + .5 * own), 0.);
      if (kind == 2.) { out_ = home; drop = vec3(0.); }
      mat3 wind = mat3(k * out_, 0., -s * out_, 0., 1., 0., s * out_, 0., k * out_); p = wind * p + drop; q = wind * q + drop; p.y = max(p.y, FEET); q.y = max(q.y, FEET);
    }
    float still_ = 1., other = 1.;
    if (gone > 0. && kind != 3.) { if (kind == 2.) still_ = 1. - smoothstep(.45, .9, gone); else { p = leaves(p, a.y, own, still_); q = leaves(q, b.y, own, other); } }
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
    now *= still_; if (kind == 3.) now *= 1. - smoothstep(0., .7, gone);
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
    const u = new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) }), made = {};
    const make = (who) => {
      const pieces = build(who), set = gl.createVertexArray();
      gl.bindVertexArray(set);
      const buffer = (d) => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); };
      buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
      buffer(pieces);
      for (let i = 0; i < 4; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
      gl.bindVertexArray(null);
      return { set, count: pieces.length / SIZE };
    };
    return (f, reach, px, solid) => {
      const who = f.who || "jarvis", { set, count } = made[who] ??= make(who);  // each is drawn up the first time they stand
      gl.useProgram(program); gl.bindVertexArray(set); gl.uniform1f(u.tall, LOOKS[who].tall); gl.uniform1f(u.style, { friday: 1, ultron: 2 }[who] || 0); gl.uniform1f(u.solid, solid ? 1 : 0);
      gl.uniformMatrix4fv(u.bone, false, f.bones); gl.uniformMatrix3fv(u.view, false, f.view); gl.uniform3f(u.orb, ...f.orb); gl.uniform1fv(u.wave, f.wave);
      for (const k of ["grow", "time", "flow", "light", "voice", "restless", "hear", "gone", "bend"]) gl.uniform1f(u[k], f[k] || 0);
      for (const k of ["low", "mid", "high", "cool"]) gl.uniform3f(u[k], ...f.tones[k].map((v) => v / 255));
      gl.uniform1f(u.size, f.size || 1); gl.uniform1f(u.reach, reach); gl.uniform1f(u.pixel, 2 * reach / px);
      for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      gl.bindVertexArray(null);
    };
  }
  return { LOOKS, build, pose, mount };
})();
if (typeof module !== "undefined") module.exports = Figure;
