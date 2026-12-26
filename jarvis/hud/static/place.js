"use strict";
/* A place in 3D that the user moves about in: the worlds they describe (jarvis/dream.py). It has the whole window, and he stands small at its foot.

   A card of kind "place" holds `place`: what it is made of (jarvis/dream_world.py says what each word means), and `order: {n, do, to}`, the
   last thing that was said: go to a spot, tour, forward, faster, left, stop. Sizes are metres, y is up, and +z is a thing's front.
     sky: {top, low, sun, way, high, light, stars, clouds, aurora, moon}, haze: {colour, far}, land: {form, high, rough, seed, low, top, steep},
     water: {kind, level, colour} or null, air: {kind, much}, move: "fly" or "walk", start: [x, z, way],
     things: [{name, shapes, at: [[x, z, turn, size, lift]], spread: {n, x, z, r, on, size, lift}, on, move, far, speed}], spots: [{name, text, x, y, z, size}]
   The shapes are those of solid_shapes.py with a colour `c`, `glow` and `rough`, and are filled here. solid.js draws things as light instead.
   All of it is still: only the camera moves, so the ground and the shadows are worked out once. Nothing is held while no place is up. */

const Land = (() => {
  const TAU = Math.PI * 2, norm = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], minus = (a, b) => a.map((v, i) => v - b[i]);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), ramp = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }, mix = (a, b, t) => a + (b - a) * t;
  const around = (a) => [0, 1, 2].filter((i) => i !== a);
  const rgb = (hex) => [1, 3, 5].map((i) => ((parseInt(hex.slice(i, i + 2), 16) || 0) / 255) ** 2.2);
  const dice = (seed) => { let s = (Math.abs(Math.round(seed * 7919)) % 2147483645) + 1; for (let i = 0; i < 4; i++) s = (s * 16807) % 2147483647; return () => (s = (s * 16807) % 2147483647) / 2147483647; };

  /* ---------- the ground ---------- */
  const REACH = 1400, GRID = 256;  // how far it goes, and its squares each way: small ones in the middle, wide ones at the edge
  const out = (u) => REACH * u * (0.3 + 0.7 * u * u);
  function back(x) { let lo = -1, hi = 1; for (let i = 0; i < 18; i++) { const m = (lo + hi) / 2; if (out(m) < x) lo = m; else hi = m; } return (lo + hi) / 2; }
  function noise(seed) {
    const h = (x, y) => { let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed | 0, 1274126177); n = Math.imul(n ^ (n >>> 13), 1274126177); return ((n ^ (n >>> 16)) >>> 0) / 4294967295; };
    const at = (x, y) => { const i = Math.floor(x), j = Math.floor(y), f = x - i, g = y - j, u = f * f * f * (f * (f * 6 - 15) + 10), v = g * g * g * (g * (g * 6 - 15) + 10); return mix(mix(h(i, j), h(i + 1, j), u), mix(h(i, j + 1), h(i + 1, j + 1), u), v); };
    const many = (x, y, n, f = (v) => v) => { let s = 0, k = 0.5, all = 0; for (let i = 0; i < n; i++) { s += k * f(at(x, y)); all += k; k *= 0.48; [x, y] = [x * 1.62 - y * 1.21 + 17.3, x * 1.21 + y * 1.62 - 9.1]; } return s / all; };
    return { at, many, ridge: (x, y, n) => many(x, y, n, (v) => (1 - Math.abs(v * 2 - 1)) ** 2) };
  }
  /* How high the ground is, for each kind of land. The middle is always open, as that is where one arrives. */
  const FORMS = {
    flat: (n, x, z, l) => (n.many(x / 70, z / 70, 3) - 0.5) * 2 * l.rough,
    hills: (n, x, z, l) => (n.many(x / 170, z / 170, 5) - 0.42) * 1.7 * l.high * ramp(-60, 240, Math.hypot(x, z)),
    mountains: (n, x, z, l) => { const r = Math.hypot(x, z), up = n.ridge(x / 330, z / 330, 6); return l.high * (1.5 * up * up * ramp(70, 420, r) + 0.12 * n.many(x / 60, z / 60, 4)); },
    valley: (n, x, z, l) => { const side = Math.abs(x - 50 * Math.sin(z / 170)); return l.high * (1.25 * n.ridge(x / 260, z / 260, 6) * ramp(50, 330, side) + 0.06 * n.many(x / 50, z / 50, 4)); },
    dunes: (n, x, z, l) => { const w = n.many(x / 210, z / 210, 3) * 6, d = (z / 74 + w + x / 240) % 1, s = d < 0 ? d + 1 : d; return l.high * (0.72 * (s < 0.72 ? ramp(0, 0.72, s) : ramp(1, 0.72, s)) * (0.35 + 0.9 * n.many(x / 160 + 9, z / 160, 3)) + 0.25 * n.many(x / 260, z / 260, 3)); },
    canyon: (n, x, z, l) => { const side = Math.abs(x - 85 * Math.sin(z / 190) - 40 * (n.at(z / 90, 3) - 0.5)) + 34 * (n.many(x / 60, z / 60, 4) - 0.5); let h = 0; for (const [a, k] of [[36, 0.34], [70, 0.3], [112, 0.36]]) h += k * ramp(a, a + 13, side); return l.high * (h + 0.05 * n.many(x / 40, z / 40, 3)); },
    islands: (n, x, z, l) => { const r = Math.hypot(x, z), v = n.many(x / 230 + 3.7, z / 230, 5) + 0.3 * Math.exp(-((r / 130) ** 2)); return l.high * 2.2 * (v - 0.56) + 0.6; },
    crater: (n, x, z, l) => { const r = Math.hypot(x, z) + 50 * (n.many(x / 90, z / 90, 3) - 0.5); return l.high * (ramp(150, 270, r) * (1 - 0.75 * ramp(290, 620, r)) * (0.8 + 0.5 * n.ridge(x / 120, z / 120, 4)) + 0.05 * n.many(x / 40, z / 40, 3)); },
    seabed: (n, x, z, l) => l.high * (0.9 * n.many(x / 140, z / 140, 5) - 0.35) * ramp(-40, 200, Math.hypot(x, z)) + 0.7 * n.at(x / 9, z / 14),
  };
  /* The ground as a grid of heights. pads: [x, z, r], where something big stands, which are made level. water: with a `cover` it stands so high that this
     much of the land round the middle is under it, and what stands on a pad stays dry. `level` is how high that is. */
  function ground(land, pads = [], water = null) {
    const n = noise(land.seed || 1), W = GRID + 1, high = new Float32Array(W * W), line = Float32Array.from({ length: W }, (_, i) => out(2 * i / GRID - 1)), form = FORMS[land.form];
    const none = land.form === "floating" || land.form === "none", isles = none && land.form === "floating" ? float(land) : [];
    const raw = (x, z) => form(n, x, z, land); let level = water ? water.level : 0;
    if (water && water.cover && !none) { const all = []; for (let x = -240; x <= 240; x += 12) for (let z = -240; z <= 240; z += 12) all.push(raw(x, z)); level = all.sort((a, b) => a - b)[Math.floor(water.cover * (all.length - 1))]; }
    const levels = none ? [] : pads.map(([x, z, r]) => [x, z, r, water && water.cover ? Math.max(raw(x, z), level + 0.7) : raw(x, z)]);
    if (none) high.fill(-9e3);
    else for (let j = 0; j < W; j++) for (let i = 0; i < W; i++) {
      const x = line[i], z = line[j]; let h = raw(x, z);
      for (const [a, b, r, y] of levels) { const d = Math.hypot(x - a, z - b); if (d < r * 2) h = mix(h, y, 1 - ramp(r, r * 2, d)); }
      high[j * W + i] = h;
    }
    const cell = (x) => { const u = clamp((back(x) + 1) / 2 * GRID, 0, GRID - 1e-3), i = Math.floor(u); return [i, clamp((x - line[i]) / (line[i + 1] - line[i]), 0, 1)]; };
    const at = (x, z) => {
      if (land.form === "none") return 0;  // a level that isn't drawn: rooms bring a floor of their own
      if (none) { let best = -9e3; for (const s of isles) { const d = Math.hypot(x - s.x, z - s.z); if (d < s.r * 0.94) best = Math.max(best, s.y + s.top(x, z)); } return best; }
      const [i, f] = cell(x), [j, g] = cell(z), q = j * W + i;
      return mix(mix(high[q], high[q + 1], f), mix(high[q + W], high[q + W + 1], f), g);
    };
    return { at, level, high, line, W, none, isles, slope: (x, z) => Math.hypot(at(x + 1.5, z) - at(x - 1.5, z), at(x, z + 1.5) - at(x, z - 1.5)) / 3 };
  }
  /* Islands in the air: one wide one to arrive over, and others round it at other heights. */
  function float(land) {
    const r = dice(land.seed || 1), n = noise((land.seed || 1) + 5), isles = [];
    for (let i = 0, tries = 0; i < 17 && tries < 400; tries++) {
      const far = i ? 90 + 370 * Math.sqrt(r()) : 0, a = r() * TAU, one = { x: far * Math.sin(a), z: -far * Math.cos(a) - (i ? 0 : 40), y: i ? (r() - 0.45) * land.high * 1.3 : 0, r: i ? 20 + 50 * r() * r() + 8 : 74 };
      if (isles.some((s) => Math.hypot(s.x - one.x, s.z - one.z) < (s.r + one.r) * 1.12)) continue;
      one.top = (x, z) => { const d = Math.hypot(x - one.x, z - one.z) / one.r; return (n.many(x / 26, z / 26, 3) - 0.45) * one.r * 0.16 * (1 - ramp(0.6, 1, d)); };
      isles.push(one); i++;
    }
    return isles;
  }

  /* ---------- shapes, filled ---------- */
  function smooth(p, n) {
    const got = [];
    for (let i = 0; i < p.length - 1; i++) { const [a, b, c, d] = [p[i - 1] || p[i], p[i], p[i + 1], p[i + 2] || p[i + 1]]; for (let k = 0; k < n; k++) { const t = k / n; got.push(b.map((v, j) => v + 0.5 * t * (c[j] - a[j] + t * (2 * a[j] - 5 * v + 4 * c[j] - d[j] + t * (3 * (v - c[j]) + d[j] - a[j]))))); } }
    return [...got, p[p.length - 1]];
  }
  /* The triangles of a flat outline (by cutting off its ears). */
  function flat(p) {
    const area = p.reduce((s, a, i) => { const b = p[(i + 1) % p.length]; return s + a[0] * b[1] - b[0] * a[1]; }, 0), left = p.map((_, i) => i), got = [];
    if (area < 0) left.reverse();
    const side = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    for (let guard = 0; left.length > 3 && guard < 400; guard++) {
      const i = left.findIndex((_, k) => { const [a, b, c] = [left.at(k - 1), left[k], left[(k + 1) % left.length]].map((q) => p[q]); return side(a, b, c) > 1e-12 && !left.some((q) => ![a, b, c].includes(p[q]) && side(a, b, p[q]) >= 0 && side(b, c, p[q]) >= 0 && side(c, a, p[q]) >= 0); });
      const k = i < 0 ? 0 : i; got.push([left.at(k - 1), left[k], left[(k + 1) % left.length]]); left.splice(k, 1);
    }
    return [...got, left];
  }
  /* Each gives its corners three at a time: add(a, b, c) for a flat face, with three ways it faces for a round one. */
  const SHAPES = {
    lathe(s, add) {
      const [u, v] = around(s.a), wide = Math.max(...s.p.map((q) => q[1])), N = wide > 6 ? 22 : wide > 0.6 ? 14 : 8, line = s.smooth ? smooth(s.p, 4).map(([a, r]) => [a, Math.max(0, r)]) : s.p;
      const at = ([a, r], i) => { const q = [...s.at]; q[s.a] += a; q[u] += r * Math.cos(i * TAU / N); q[v] += r * Math.sin(i * TAU / N); return q; };
      const face = (da, dr, i) => { const n = [0, 0, 0]; n[s.a] = -dr; n[u] = da * Math.cos(i * TAU / N); n[v] = da * Math.sin(i * TAU / N); return norm(n); };
      const lean = line.map((q, k) => { const [a, b] = [line[k - 1] || q, line[k + 1] || q]; return [b[0] - a[0], b[1] - a[1]]; });
      for (let k = 0; k < line.length - 1; k++) for (let i = 0; i < N; i++) {
        const [a, b, c, d] = [at(line[k], i), at(line[k], i + 1), at(line[k + 1], i + 1), at(line[k + 1], i)], own = [line[k + 1][0] - line[k][0], line[k + 1][1] - line[k][1]], [p, q] = s.smooth ? [lean[k], lean[k + 1]] : [own, own];
        add(a, b, c, face(...p, i), face(...p, i + 1), face(...q, i + 1)); add(a, c, d, face(...p, i), face(...q, i + 1), face(...q, i));
      }
      for (const k of [0, line.length - 1]) if (line[k][1] > 0.01) for (let i = 0; i < N; i++) add(at([line[k][0], 0], 0), at(line[k], i), at(line[k], i + 1));
    },
    ring(s, add) { SHAPES.lathe({ a: s.a, at: s.at, smooth: false, p: Array.from({ length: 9 }, (_, i) => [s.thick * Math.sin(i * TAU / 8), s.r + s.thick * Math.cos(i * TAU / 8)]) }, add); },
    ball(s, add) {
      const big = Math.max(...s.size), [M, N] = big > 8 ? [12, 18] : big > 1 ? [8, 12] : [5, 8], at = (j, i) => { const la = (j / M - 0.5) * Math.PI, c = Math.cos(la); return [c * Math.cos(i * TAU / N), Math.sin(la), c * Math.sin(i * TAU / N)]; };
      const put = (q) => q.map((v, i) => s.at[i] + v * s.size[i]), face = (q) => norm(q.map((v, i) => v / (s.size[i] || 1)));
      for (let j = 0; j < M; j++) for (let i = 0; i < N; i++) { const [a, b, c, d] = [at(j, i), at(j, i + 1), at(j + 1, i + 1), at(j + 1, i)]; if (j) add(put(a), put(b), put(c), face(a), face(b), face(c)); if (j < M - 1) add(put(a), put(c), put(d), face(a), face(c), face(d)); }
    },
    tube(s, add) {
      const path = s.smooth ? smooth(s.p, Math.max(2, Math.min(6, Math.ceil(26 / s.p.length)))) : s.p, N = Math.max(...s.r) > 0.8 ? 10 : 6, last = path.length - 1; let n = null, was = null;
      path.forEach((q, k) => {
        const way = norm(minus(path[k + 1] || q, path[k - 1] || q)); n ??= Math.abs(way[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
        const d = n[0] * way[0] + n[1] * way[1] + n[2] * way[2]; n = norm(n.map((v, i) => v - d * way[i])); const mine = n, o = cross(way, mine), r = s.r[0] + (s.r[1] - s.r[0]) * k / last;
        const face = (i) => mine.map((v, j) => v * Math.cos(i * TAU / N) + o[j] * Math.sin(i * TAU / N)), rim = (i) => face(i).map((v, j) => q[j] + v * r), now = { face, rim };
        if (was) for (let i = 0; i < N; i++) { const [a, b, c, e] = [was.rim(i), was.rim(i + 1), rim(i + 1), rim(i)]; add(a, b, c, was.face(i), was.face(i + 1), face(i + 1)); add(a, c, e, was.face(i), face(i + 1), face(i)); }
        if ((!k || k === last) && r > 0.01) for (let i = 0; i < N; i++) add(q, rim(i), rim(i + 1));
        was = now;
      });
    },
    box(s, add) {
      const [a, b, c] = s.turn.map((d) => d * Math.PI / 180), spin = ([x, y, z]) => {
        [y, z] = [y * Math.cos(a) - z * Math.sin(a), y * Math.sin(a) + z * Math.cos(a)]; [x, z] = [x * Math.cos(b) + z * Math.sin(b), z * Math.cos(b) - x * Math.sin(b)];
        return [x * Math.cos(c) - y * Math.sin(c), x * Math.sin(c) + y * Math.cos(c), z];
      }, put = (q) => spin(q.map((v, i) => v * s.size[i] / 2)).map((v, i) => v + s.at[i]);
      for (let i = 0; i < 3; i++) for (const p of [-1, 1]) { const [u, v] = around(i), q = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([m, n]) => { const w = [0, 0, 0]; w[i] = p; w[u] = m; w[v] = n; return put(w); }); add(q[0], q[1], q[2]); add(q[0], q[2], q[3]); }
    },
    blades(s, add) {
      const [u, v] = around(s.a), turn = s.twist * Math.PI / 180;
      for (let i = 0; i < s.n; i++) {
        const at = (k, side) => { const r = s.from + (s.to - s.from) * k, lean = turn * (0.35 + 0.65 * k), a = i * TAU / s.n + side * s.wide / 2 * Math.sin(lean) / Math.max(r, 0.05), q = [...s.at]; q[s.a] += side * s.wide / 2 * Math.cos(lean); q[u] += r * Math.cos(a); q[v] += r * Math.sin(a); return q; };
        for (let k = 0; k < 3; k++) { const q = [at(k / 3, -1), at(k / 3, 1), at((k + 1) / 3, 1), at((k + 1) / 3, -1)]; add(q[0], q[1], q[2]); add(q[0], q[2], q[3]); }
      }
    },
    plate(s, add) {
      const [u, v] = around(s.a), at = ([a, b], side) => { const q = [...s.at]; q[s.a] += side * s.thick / 2; q[u] += a; q[v] += b; return q; };
      for (const side of [-1, 1]) for (const t of flat(s.p)) if (t.length === 3) add(...t.map((i) => at(s.p[i], side)));
      s.p.forEach((p, i) => { const q = s.p[(i + 1) % s.p.length]; add(at(p, -1), at(q, -1), at(q, 1)); add(at(p, -1), at(q, 1), at(p, 1)); });
    },
    line(s, add) { SHAPES.tube({ p: s.p, r: [0.04, 0.04], smooth: false }, add); },
    cloud(s, add) {  // leaves, sparks or petals, each a small flat face
      const r = dice(s.n + s.size[0] * 13 + s.at[1] * 7), big = 0.16 * Math.cbrt(s.size[0] * s.size[1] * s.size[2]) + 0.02;
      for (let i = 0; i < Math.min(s.n, 260); i++) { let q; do q = [r() * 2 - 1, r() * 2 - 1, r() * 2 - 1]; while (Math.hypot(...q) > 1); q = q.map((v, k) => s.at[k] + v * s.size[k]); const e = () => q.map((v) => v + (r() - 0.5) * 2 * big); add(e(), e(), e()); }
    },
  };
  const STEP = 10;  // numbers a corner: where, which way it faces, colour and glow
  /* A thing as triangles for the graphics card, how far it reaches and what shines in it. */
  function mesh(shapes) {
    const got = [], glows = []; let low = 1e9, tall = 0, wide = 0;
    for (const s of shapes) {
      const c = rgb(s.c || "#b9b2a6"), glow = s.glow || 0, rep = s.repeat, n = rep ? rep.n : 1, jag = s.rough ? noise(Math.round((s.at || s.p[0])[1] * 31 + 5)) : null, big = s.rough && Math.max(...(s.size || [Math.max(...(s.p || []).map((q) => Math.abs(q[1]))) || 1]));
      const lump = (q) => { const k = 1 + s.rough * 1.15 * (jag.at(q[0] * 2.1 / big + q[1] * 1.7 / big + 40, q[2] * 2.1 / big - q[1] * 1.3 / big + 40) - 0.5); return q.map((v, i) => { const m = s.at ? s.at[i] : 0; return m + (v - m) * k; }); };
      for (let i = 0; i < n; i++) {
        const a = rep && rep.around != null ? i * TAU / n : 0, [u, v] = around(rep && rep.around != null ? rep.around : 0), move = (q, by) => { const p = [...q]; if (a) { p[u] = q[u] * Math.cos(a) - q[v] * Math.sin(a); p[v] = q[u] * Math.sin(a) + q[v] * Math.cos(a); } if (by && rep && rep.by) rep.by.forEach((d, k) => { p[k] += d * i; }); return p; };
        const mid = [0, 0, 0]; let count = 0, far = 0; const from = got.length;
        SHAPES[s.k](s, (p, q, r, np, nq, nr) => {
          if (jag) { [p, q, r] = [lump(p), lump(q), lump(r)]; np = null; }
          const corner = [move(p, true), move(q, true), move(r, true)], face = np ? [np, nq, nr].map((w) => move(w)) : Array(3).fill(norm(cross(minus(corner[1], corner[0]), minus(corner[2], corner[0]))));
          corner.forEach((w, k) => { got.push(...w, ...face[k], ...c, glow); low = Math.min(low, w[1]); tall = Math.max(tall, w[1]); wide = Math.max(wide, Math.hypot(w[0], w[2])); w.forEach((x, j) => { mid[j] += x; }); count++; });
        });
        if (glow > 0.35 && count) { const m = mid.map((x) => x / count); for (let k = from; k < got.length; k += STEP) far = Math.max(far, Math.hypot(got[k] - m[0], got[k + 1] - m[1], got[k + 2] - m[2])); glows.push([...m, far, ...c, glow]); }
      }
    }
    return { data: new Float32Array(got), corners: got.length / STEP, low: low > 1e8 ? 0 : low, tall, wide, glows };
  }

  /* ---------- where everything stands ---------- */
  const MOST = 900_000;  // corners in all, so a slow graphics card can still draw it
  /* Each thing with its mesh and its places: x, y, z, size, turn, and a number of its own. */
  function settle(place, earth) {
    const water = place.water ? place.water.level : -1e9, seen = [];
    place.things.forEach((t, k) => {
      const m = mesh(t.shapes), rows = [], r = dice((place.land.seed || 1) * 31 + k + 1);
      const stand = (x, z, turn, size, lift, on) => {
        let y = earth.at(x, z);
        if (y < -8e3) {  // over nothing: on the nearest island, or where it would be
          const s = on === "air" || on === "water" ? null : earth.isles.reduce((a, b) => !a || Math.hypot(b.x - x, b.z - z) - b.r < Math.hypot(a.x - x, a.z - z) - a.r ? b : a, null);
          if (s) { const d = Math.hypot(x - s.x, z - s.z) || 1, to = s.r * 0.6 / d; x = s.x + (x - s.x) * to; z = s.z + (z - s.z) * to; y = earth.at(x, z); } else y = 0;
        }
        rows.push([x, (on === "water" ? Math.max(water, -5e3) : on === "air" ? Math.max(y, water, -200) : y) + lift - (lift || on ? 0 : 0.12), z, size, turn * Math.PI / 180, r()]);
      };
      for (const [x, z, turn = 0, size = 1, lift = 0] of t.at || []) stand(x, z, turn, size, lift, t.on === "water" || t.on === "air" ? t.on : "");
      const s = t.spread;
      if (s) for (let i = 0, tries = 0; i < s.n && tries < s.n * 14; tries++) {
        const a = r() * TAU, d = s.r * Math.sqrt(r()), x = s.x + d * Math.cos(a), z = s.z + d * Math.sin(a), y = earth.at(x, z), on = s.on;
        if (on === "land" && (y < water + 0.12 || y < -8e3 || earth.slope(x, z) > 0.75) || on === "shore" && !(y > water - 0.6 && y < water + 2.6) || on === "water" && y > water - 0.8 || on === "high" && (y < place.land.high * 0.35 || y < water) || on === "steep" && earth.slope(x, z) < 0.6) continue;
        if (on !== "air" && Math.hypot(x - place.start[0], z - place.start[1]) < m.wide * s.size[1] + 5) continue;  // nobody arrives inside a tree
        if (on !== "air" && (place.keep || []).some(([kx, kz, kr]) => Math.hypot(x - kx, z - kz) < kr + m.wide * s.size[0] * 0.5)) continue;  // nor does one stand in the castle
        stand(x, z, r() * 360, mix(s.size[0], s.size[1], r() ** 1.6), mix(s.lift[0], s.lift[1], r()), on === "water" || on === "air" ? on : ""); i++;
      }
      seen.push({ ...t, mesh: m, rows });
    });
    const all = seen.reduce((n, t) => n + t.mesh.corners * t.rows.length, 0), share = Math.min(1, MOST / Math.max(1, all));
    if (share < 1) for (const t of seen) if (t.rows.length > 12) t.rows.length = Math.max(12, Math.floor(t.rows.length * share));
    return seen;
  }
  /* Where the big things that were put somewhere stand: that is made level, and kept clear. */
  function pads(place) {
    const got = [];
    for (const t of place.things) if ((t.at || []).length && t.on !== "air" && t.on !== "water") { const w = mesh(t.shapes).wide; for (const [x, z, , size = 1, lift = 0] of t.at) if (w * size > 3 && lift < 3) got.push([x, z, w * size * 1.05]); }
    return got;
  }
  return { REACH, GRID, STEP, FORMS, SHAPES, dice, noise, ground, mesh, settle, pads, flat, rgb, norm, cross, clamp, ramp, mix };
})();
if (typeof module !== "undefined") module.exports = Land;
