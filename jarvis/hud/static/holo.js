"use strict";
/* Jarvis's body: a hologram of thin gold light. A few thousand short strokes on discs at different
   depths, laid out once from a fixed seed (so he always looks the same) and moved by the graphics card.
   One small canvas and one draw call: it costs next to nothing.
   A lock screen (jarvis/hud/lock.py) can draw the same figure from the same numbers. */

const Holo = (() => {
  /* How hard he goes at it after so many seconds of work: all out at first, then he settles down to it. A minute of spinning is hard to look at. */
  const effort = (s) => { const x = Math.min(1, Math.max(0, (s - 3) / 6)); return 1 - x * x * (3 - 2 * x); };
  // How each disc lies (tilt round x and y, in radians), how far forward it is, and its turning speed.
  const LAYERS = [
    { name: "core", x: 0.3, y: -0.35, z: 0.1, spin: 0.5 },
    { name: "sweep", x: 0.35, y: 0.3, z: 0.04, spin: -0.11 },
    { name: "fibres", x: -0.45, y: 0.4, z: 0, spin: 0.09 },
    { name: "glyphs-near", x: 0.2, y: -0.3, z: 0.28, spin: 0.045 },
    { name: "glyphs-far", x: -0.3, y: 0.25, z: -0.3, spin: -0.06 },
    { name: "band", x: 0.12, y: 0.2, z: 0.02, spin: 0.03 },
    { name: "band-far", x: -0.24, y: -0.2, z: -0.16, spin: -0.026 },
    { name: "spokes", x: 0.14, y: -0.22, z: 0.06, spin: 0.018 },
    { name: "fragments", x: -0.2, y: 0.32, z: 0, spin: -0.022 },
    { name: "meridian", x: 1.05, y: 0.45, z: 0, spin: 0.07 },
    { name: "slices", x: 0, y: 0, z: 0, spin: 0 },
    { name: "rim", x: 0, y: 0, z: 0, spin: 0.05 },
  ];
  const at = Object.fromEntries(LAYERS.map((l, i) => [l.name, i]));
  const TAU = Math.PI * 2, SIZE = 12, REACH = 2.1;  // floats a stroke; the canvas's half-width in radii, well clear of him so no edge shows
  const BODY = 0, SPOKE = 1, CORE = 2, RIM = 3;

  function build(seed = 7) {
    let s = seed;
    const rnd = () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const between = (a, b) => a + (b - a) * rnd(), chance = (p) => rnd() < p, out = [];
    // angle: 0 lies along the circle, a quarter turn points outwards. heat: 0 deep orange to 1 white.
    const stroke = (layer, r, a, angle, length, width, bright, heat, kind = BODY, z = 0) =>
      out.push(r, a, z, angle, length, width, bright, rnd(), heat, at[layer], kind, 0);
    const path = (layer, points, width, bright, heat, kind = BODY) => {
      for (let i = 1; i < points.length; i++) {
        const [r0, a0] = points[i - 1], [r1, a1] = points[i], x0 = r0 * Math.cos(a0), y0 = r0 * Math.sin(a0), x1 = r1 * Math.cos(a1), y1 = r1 * Math.sin(a1);
        const x = (x0 + x1) / 2, y = (y0 + y1) / 2, a = Math.atan2(y, x), u = i / points.length;
        stroke(layer, Math.hypot(x, y), a, Math.atan2(y1 - y0, x1 - x0) - a - Math.PI / 2, Math.hypot(x1 - x0, y1 - y0) * 0.56, width,
          typeof bright === "function" ? bright(u) : bright, typeof heat === "function" ? heat(u) : heat, kind);
      }
    };
    const arc = (layer, r, from, to, width, bright, heat, kind, wobble = () => 0) => {
      const n = Math.max(2, Math.ceil(Math.abs(to - from) * r / 0.022)), pts = [];
      for (let i = 0; i <= n; i++) { const a = from + (to - from) * i / n; pts.push([r + wobble(a), a]); }
      path(layer, pts, width, bright, heat, kind);
    };
    const node = (layer, r, a, size, bright, heat = 0.8, kind = BODY) => {
      stroke(layer, r, a, 0, size, size, bright, heat, kind); stroke(layer, r, a, 0, size * 4.5, size * 4.5, bright * 0.16, 0.35, kind);
    };

    /* the core: a hot double ring, frayed, in its own glow */
    for (let k = 0; k < 11; k++) {
      const r = 0.082 + k * 0.0045, from = between(0, TAU);
      arc("core", r, from, from + between(3.6, 6.2), 0.0026, between(0.5, 1), between(0.55, 1), CORE, (a) => 0.003 * Math.sin(a * 5 + k));
    }
    for (let k = 0; k < 5; k++) arc("core", 0.045 + k * 0.003, k, k + 4.5, 0.002, 0.7, 0.8, CORE);
    for (let i = 0; i < 70; i++) stroke("core", between(0.13, 0.2), between(0, TAU), chance(0.7) ? 0 : 1.57, between(0.006, 0.022), 0.0022, between(0.3, 0.9), between(0.3, 0.9), CORE);
    stroke("rim", 0.001, 0, 0, 0.15, 0.15, 1, 0.8, CORE); stroke("rim", 0.001, 0, 0, 0.42, 0.42, 0.5, 0.42, CORE); stroke("rim", 0.001, 0, 0, 1.1, 1.1, 0.17, 0.15, CORE);

    /* the sweep: a ribbon that leaves the core, swings wide and trails off round him */
    const ribbon = (strands, start, turn, reach, wide, thin, bright, layer = "sweep") => {
      for (let k = 0; k < strands; k++) {
        const v = k / (strands - 1) - 0.5, pts = [], end = between(0.8, 1);
        for (let i = 0; i <= 90; i++) {
          const u = i / 90 * end, e = Math.min(1, u / 0.42), grow = e * e * (3 - 2 * e);
          pts.push([0.1 + (reach - 0.1) * grow + v * (wide * Math.exp(-3.4 * u) * Math.min(1, u * 9) + thin), start + turn * u]);
        }
        path(layer, pts, 0.0022, (u) => bright * (0.45 + 0.9 * Math.exp(-3 * u)) * (1 - u ** 5) * (0.55 + 0.45 * Math.cos(v * 3)), (u) => 0.35 + 0.6 * Math.exp(-4 * u));
      }
    };
    ribbon(26, 3.6, -4.3, 0.46, 0.34, 0.035, 0.95);
    ribbon(14, 0.5, -3.1, 0.37, 0.24, 0.05, 0.6);
    ribbon(9, 5.5, 2.6, 0.5, 0.12, 0.02, 0.34, "fibres");
    for (let k = 0; k < 16; k++) {  // the flare thrown out to one side
      const y = between(-0.05, 0.05), pts = [];
      for (let i = 0; i <= 24; i++) { const x = 0.1 + i / 24 * between(0.44, 0.52); pts.push([Math.hypot(x, y * (1 - x)), Math.atan2(y * (1 - x), x)]); }
      path("sweep", pts, 0.0018, (u) => 0.55 * (1 - u) ** 1.3, (u) => 0.9 - 0.6 * u);
    }

    /* a bundle of fine fibres round the inner sphere */
    for (let k = 0; k < 22; k++) {
      const from = between(1.6, 3.4), r = 0.4 + k * 0.0052;
      arc("fibres", r, from, from + between(1.4, 3.6), 0.0016, between(0.12, 0.42), between(0.1, 0.5), BODY, (a) => 0.006 * Math.sin(a * 3 + k * 0.3));
    }

    /* glyphs: tiny words of light, in broken rows, some with a stem like a circuit */
    const glyphs = (layer, count, lo, hi, dim) => {
      for (let i = 0; i < count; i++) {
        let a = between(0, TAU); const r = lo + (hi - lo) * Math.sqrt(rnd()), radial = chance(0.28), n = 1 + Math.floor(rnd() * 6), b = dim * between(0.25, 1), h = between(0.15, 0.8), z = between(-0.12, 0.12);
        for (let k = 0; k < n; k++) {
          const len = between(0.004, 0.02);
          stroke(layer, r + (radial ? k * 0.02 : between(-0.002, 0.002)), a, radial ? 1.57 : 0, len, between(0.0022, 0.005), b * between(0.5, 1), h, BODY, z);
          if (!radial) a += (len * 2 + between(0.005, 0.014)) / r;
        }
        if (chance(0.16)) { const stem = between(0.02, 0.07); stroke(layer, r + stem, a, 1.57, stem, 0.0014, b * 0.6, 0.2, BODY, z); node(layer, r + stem * 2, a, 0.0045, b, 0.8); }
      }
    };
    glyphs("glyphs-near", 430, 0.3, 0.74, 1);
    glyphs("glyphs-far", 380, 0.2, 0.78, 0.6);

    /* the two bright bands: frayed lines with writing packed between them */
    const band = (layer, r, dim, k0) => {
      for (let k = 0; k < 6; k++) {
        let a = between(0, 1); const stop = a + TAU;
        while (a < stop) {
          const b = Math.min(stop, a + between(0.5, 2)), ph = k * 1.7 + k0, off = (k - 2.5) * 0.011;
          arc(layer, r + off, a, b, 0.0021, dim * between(0.35, 1), between(0.25, 0.85), BODY, (q) => 0.0045 * Math.sin(q * 23 + ph * 3) * Math.sin(q * 5 + ph) + 0.003 * Math.sin(q * 71 + ph * 2) * Math.sin(q * 9 + ph) + 0.012 * Math.sin(q * 4 + k0));
          a = b + between(0.02, 0.3);
        }
      }
      for (let i = 0; i < 900; i++) stroke(layer, r + 0.012 * Math.sin(i) + between(-0.05, 0.05), between(0, TAU), chance(0.35) ? 1.57 : 0, between(0.003, 0.013), between(0.002, 0.004), dim * between(0.3, 1.1), between(0.3, 1));
      for (let i = 0; i < 44; i++) node(layer, r + between(-0.03, 0.03), between(0, TAU), between(0.004, 0.007), dim * between(0.6, 1.1), 0.95);
    };
    band("band", 0.76, 0.85, 0);
    band("band-far", 0.84, 0.45, 2);

    /* spokes: they start in the band, cross the outer arc and end past his edge, in clusters */
    for (const [from, to] of [[1.75, 3.55], [3.75, 4.5], [5.75, 6.35], [0.2, 0.55]]) {
      arc("spokes", 0.985, from, to, 0.0026, 0.62, 0.4, SPOKE); arc("spokes", 0.945, from + 0.06, to - 0.1, 0.0016, 0.36, 0.25, SPOKE);
      for (let a = from; a < to; a += between(0.025, 0.12)) {
        const r0 = between(0.8, 0.93), r1 = chance(0.3) ? between(1.02, 1.17) : between(0.96, 1.02), b = between(0.3, 0.85), n = Math.ceil((r1 - r0) / 0.024);
        for (let i = 0; i < n; i++) if (!chance(0.14)) stroke("spokes", r0 + (i + 0.5) * (r1 - r0) / n, a, 1.57, (r1 - r0) / n * 0.55, between(0.0016, 0.003), b, 0.2 + 0.5 * i / n, SPOKE);
        node("spokes", r1, a, 0.0055, b * 1.1, 0.95, SPOKE);
        if (chance(0.4)) stroke("spokes", between(r0, r1), a + 0.012, 0, between(0.008, 0.022), 0.0025, b, 0.5, SPOKE);
      }
    }
    for (const c of [1.72, 4.62]) for (let i = 0; i < 9; i++) {  // the two bundles that break right out
      const a = c + (i - 4) * 0.026, r1 = between(1.1, 1.3);
      for (let r = 0.9; r < r1; r += 0.025) if (!chance(0.12)) stroke("spokes", r, a, 1.57, 0.0135, 0.0024, between(0.35, 0.75), 0.35, SPOKE);
      if (chance(0.8)) node("spokes", r1, a, 0.0055, 0.85, 0.9, SPOKE);
    }

    /* fragments of a shell round all of it */
    for (let i = 0; i < 13; i++) {
      const r = between(0.96, 1.17), a = between(0, TAU), len = between(0.12, 0.7);
      arc("fragments", r, a, a + len, 0.0021, between(0.2, 0.6), between(0.1, 0.5), SPOKE);
      for (let q = a; q < a + len; q += between(0.02, 0.09)) stroke("fragments", r + between(-0.025, 0.025), q, chance(0.5) ? 1.57 : 0, between(0.004, 0.014), 0.0024, between(0.25, 0.8), between(0.3, 0.9), SPOKE);
    }
    for (let i = 0; i < 90; i++) stroke("fragments", between(1, 1.36), between(0, TAU), chance(0.5) ? 0 : 1.57, between(0.002, 0.008), 0.0022, between(0.12, 0.5), between(0.2, 0.7), SPOKE);

    /* arcs over the pole, which make him a ball rather than a dial */
    for (let k = 0; k < 9; k++) arc("meridian", 0.86 + k * 0.009, 0.4 + k * 0.05, 3.3 + between(-0.4, 0.4), 0.0019, between(0.14, 0.4), 0.25);
    arc("meridian", 0.63, 3.4, 6.5, 0.002, 0.3, 0.3);
    for (let i = 0; i < 110; i++) stroke("meridian", between(0.84, 0.97), between(0.3, 3.4), chance(0.4) ? 1.57 : 0, between(0.004, 0.013), 0.0024, between(0.2, 0.7), between(0.2, 0.8));

    /* flat slices through him, as if he were being drawn line by line */
    for (let i = 0; i < 150; i++) {
      const y = between(-0.68, 0.68), w = Math.sqrt(0.55 - y * y) || 0, x = between(-w, w), r = Math.hypot(x, y), a = Math.atan2(y, x);
      stroke("slices", r, a, -(a + Math.PI / 2), between(0.01, 0.11), 0.0013, between(0.08, 0.36), between(0.05, 0.45), BODY, between(-0.3, 0.3));
    }
    for (let i = 0; i < 5; i++) for (let k = 0; k < 9; k++) {
      const x = -0.42 + i * 0.2, y = 0.12 + k * 0.03 + i * 0.02, a = Math.atan2(y, x);
      stroke("slices", Math.hypot(x, y), a, -(a + Math.PI / 2), 0.03 + 0.02 * ((i + k) % 3), 0.0014, 0.2, 0.2, BODY, -0.2);
    }

    /* the rim he hears with: blue while the microphone is open */
    for (let i = 0; i < 120; i++) stroke("rim", 1.06, i / 120 * TAU, 0, i % 5 ? 0.012 : 0.02, i % 5 ? 0.0022 : 0.0045, 0.9, 0.6, RIM);
    return new Float32Array(out);
  }

  const VERTEX = `#version 300 es
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b; layout(location=3) in vec4 c;
  precision highp float; uniform mat3 turn[12]; uniform float depth[12]; uniform float wave[32]; uniform mat3 lean; uniform float scale, time, grown, rim, restless, only, pixel, halo, torn, wreck, after; uniform vec3 focus; uniform vec2 foe;
  uniform vec4 entry;  // his entrance: how much of him is still loose light, how far that is flung, his glow, seconds in. All 0: he is whole
  out vec2 uv; out float light, heat, cold; flat out float kind; out float round_;
  vec2 shake(float n) { return fract(sin(vec2(n, n + 9.7) * 127.1) * 43758.5453) - .5; }
  const float order[12] = float[](0., .14, .24, .48, .42, .62, .55, .82, .9, .72, .34, 1.);  // which disc falls into place when: from the core outwards
  void main() {
    int layer = int(c.y + .5); kind = c.z; float seed = b.w;
    float w = wave[int(clamp(a.x / 1.35 * 31., 0., 31.))];
    float come = clamp(grown * 1.8 - seed * .8, 0., 1.), away = 1. - come;
    float r = a.x * (1. + w * .045) + away * away * (1.2 + seed);
    if (kind == 1.) r += focus.z * .1 * step(1., a.x);
    vec2 dir = vec2(cos(a.y), sin(a.y)), along = vec2(cos(a.y + 1.5708 + a.w), sin(a.y + 1.5708 + a.w));
    float thick = max(b.y, pixel * .75), spread = halo * step(1e-5, abs(b.x - b.y)) * (.016 + b.y * 2.);
    vec2 p = dir * r + along * corner.x * (b.x + spread) + vec2(-along.y, along.x) * corner.y * (thick + spread);
    vec3 q = lean * (turn[layer] * vec3(p, a.z) + vec3(0., 0., depth[layer]));
    float loose = 0., lost = 0., dim = 1.; cold = 0.;
    if (torn > 0.) {  // torn to pieces along ragged lines. Those by the enemy are taken; the rest is his wreck, and stays
      vec2 c0 = (lean * (turn[layer] * vec3(dir * r, a.z) + vec3(0., 0., depth[layer]))).xy, f = normalize(foe + 1e-4), mid = vec2(0.);
      vec2 ragged = c0 + .045 * vec2(sin(c0.y * 29. + c0.x * 11.), sin(c0.x * 31. - c0.y * 7.)); float best = 9., id = 0.;
      for (int i = 0; i < 26; i++) {
        float n = float(i), t = n * 2.39996; vec2 m = sqrt((n + .4) / 26.) * 1.02 * vec2(cos(t), sin(t)) + shake(n + 3.) * .2; float d = distance(ragged, m);
        if (d < best) { best = d; id = n; mid = m; }
      }
      vec2 own = shake(id * 3.7 + 1.) + .5; float facing = dot(mid, f), heart = step(1.5, kind);
      float taken = step(.5, facing + own.x * .55 - .16) * (1. - heart), when = clamp((.95 - facing) * .3 + own.y * .22, 0., .78);
      float go = smoothstep(0., 1., clamp((torn - when) / .16, 0., 1.)), snap = go * (1. - go) * 4.;
      dim = mix(1., (1.4 + .9 * own.x) * (.75 + .25 * sin(after * (.5 + own.y) + id)) * step(.03, fract(sin((id + floor(time * 6.)) * 91.7) * 4375.5)), wreck);
      if (heart > .5) { q.xy += shake(floor(time * 20.)) * .03 * torn * (1. - wreck) + vec2(-.05, .1) * wreck; dim = mix(1., .3 + .16 * sin(after * 1.1) * sin(after * .37), wreck); }
      else if (fract(seed * 31.7) < .16) {  // light that comes off as sparks
        loose = clamp((torn - when - seed * .1) / .25, 0., 1.);
        q.xy += (foe - c0) * loose * loose * (.3 + .6 * seed) + vec2(-f.y, f.x) * sin(loose * 3.1416) * (fract(seed * 57.) - .5) * 1.3; cold = loose; lost = loose;
      } else {
        float turned_ = (own.x - .5) * 1.5 * go + .07 * sin(after * .23 + id * 2.) * wreck, tip = (own.y - .3) * 1.5 * go + .2 * sin(after * .19 + id) * wreck, s_ = sin(turned_), k_ = cos(turned_);
        vec2 axis = vec2(cos(id), sin(id)), rel = q.xy - mid; rel -= axis * dot(rel, axis) * (1. - cos(tip)); rel = mat2(k_, s_, -s_, k_) * rel;
        vec2 away_ = normalize(mid + 1e-4) * (.04 + .15 * own.y) * go + vec2(-.03, .04 + .1 * own.x) * wreck + .025 * vec2(sin(after * .31 + id), cos(after * .27 + id * 1.7)) * wreck;
        q.xy = mid + rel + mix(away_, (foe - mid) * go * go, taken); lost = taken * smoothstep(.55, 1., go); cold = taken * go * .8 + (1. - taken) * snap * .5;
        dim *= 1. + 2.2 * snap;
      }
      q.xy += shake(id * 7. + floor(time * 18.)) * .035 * min(1., torn * 5.) * (1. - wreck);
    }
    if (entry.x > 0.) {  // loose light: flung out from one point, it swirls in and falls into place, disc by disc
      bool glow = kind == 2. && layer == 11;
      float home = glow ? 1. : smoothstep(0., 1., clamp((1. - entry.x - order[layer] * .62 - seed * .12) / .26, 0., 1.)), off = 1. - home;
      vec2 c0 = (lean * (turn[layer] * vec3(dir * r, a.z) + vec3(0., 0., depth[layer]))).xy, own = shake(seed * 61. + a.y) + .5;
      float turned_ = off * off * (2.6 + 2.2 * own.x) + off * entry.w * (.1 + .16 * own.y) + off * .7 * sin(2. * atan(c0.y, c0.x) - 7. * own.x), k_ = cos(turned_), s_ = sin(turned_);
      float far = (.3 + 3.4 * pow(own.x, 1.25)) * entry.y; vec2 way = normalize(c0 + 1e-4);
      q.xy += way * (mix(length(c0), far, off) - length(c0)); q.xy = mat2(k_, s_, -s_, k_) * q.xy;
      q.xy += off * .12 * vec2(sin(entry.w * (.8 + own.y) + seed * 40.), cos(entry.w * (.7 + own.x) + seed * 23.)) * entry.y; q.z += off * (own.y - .5) * 1.6;
      dim *= glow ? entry.z : mix((.45 + 1.7 * own.y * own.y) * min(1., entry.y * 1.5), 1., home) + 1.5 * home * off;
    }
    float near = 1. / (1. - q.z * .3);
    gl_Position = vec4(q.xy * near * scale * vec2(1., -1.), 0., 1.);
    uv = corner; heat = c.x; round_ = max(halo, step(abs(b.x - b.y), 1e-5));
    float blink = .72 + .28 * sin(time * (.6 + seed * 2.4) + seed * 40.), glint = pow(max(0., sin(time * (.25 + seed * .5) + seed * 90.)), 40.);
    light = b.z * min(1., b.y / thick * 1.25) * (blink + glint * 1.6 * step(kind, 1.)) * (.6 + w * 1.7 + restless * .3 * step(.5, fract(seed * 13. + time * (.7 + seed)))) * smoothstep(-1.5, .7, q.z) * come;
    if (kind == 2.) light *= 1.25;
    if (kind == 3.) light = b.z * rim * (.5 + w * 1.2) * come;
    vec2 d = normalize(q.xy + 1e-5);
    float turned = dot(d, focus.xy);
    light *= 1. + focus.z * (kind == 1. ? 1.9 : .5) * smoothstep(.78, 1., turned);
    light *= halo > .5 ? (abs(b.x - b.y) < 1e-5 ? 0. : .2) : 1.;
    light *= (1. - lost) * (1. + 5. * loose * (1. - loose)) * dim; heat *= 1. - .35 * wreck;
    if (only >= 0. && abs(only - c.y) > .5) light = 0.;
  }`;
  const FRAGMENT = `#version 300 es
  precision highp float;
  in vec2 uv; in float light, heat, cold; flat in float kind; in float round_;
  uniform vec3 low, mid, high, cool; uniform float chill, solid, pixel, reach; uniform vec2 from; out vec4 colour;
  void main() {
    float shape = round_ > .5 ? pow(max(0., 1. - length(uv)), 2.2) : (1. - uv.y * uv.y) * smoothstep(1., .75, abs(uv.x));
    float h = clamp(heat * .75 + light * .3, 0., 1.);
    vec3 tint = h < .55 ? mix(low, mid, h / .55) : mix(mid, high, (h - .55) / .45);
    if (kind == 3.) tint = cool;
    if (kind == 2.) tint = mix(tint, mix(cool, vec3(1.), heat * .6), chill);
    tint = mix(tint, vec3(.24, .55, 1.) * (.6 + heat), cold);
    float out_ = length((gl_FragCoord.xy - from) * pixel / reach - 1.);  // 0 in the middle, 1 at the side: his light is gone before it gets there
    vec3 lit = tint * light * shape * (1. - smoothstep(.68, .97, out_));
    colour = vec4(lit, solid * max(lit.r, max(lit.g, lit.b)));  // no alpha: it adds to whatever is behind
  }`;

  const turnOf = (x, y, z) => {  // turn in its own plane, then tilt; column by column
    const cx = Math.cos(x), sx = Math.sin(x), cy = Math.cos(y), sy = Math.sin(y), cz = Math.cos(z), sz = Math.sin(z);
    return [cy * cz + sy * sx * sz, cx * sz, -sy * cz + cy * sx * sz, -cy * sz + sy * sx * cz, cx * cz, sy * sz + cy * sx * cz, sy * cx, -sx, cy * cx];
  };

  /* Puts him on a canvas. Returns draw(state), or null without WebGL. */
  function mount(canvas) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: true, premultipliedAlpha: true, powerPreference: "low-power", depth: false, stencil: false });
    if (!gl) return null;
    const compile = (vertex, fragment) => {
      const program = gl.createProgram();
      for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s));
      }
      gl.linkProgram(program);
      return gl.getProgramParameter(program, gl.LINK_STATUS) ? program : null;
    };
    const program = compile(VERTEX, FRAGMENT);
    let foe = null, her = null, own_ = null, figure = null;  // made the first time they are needed
    if (!program) return null;
    gl.useProgram(program);
    const strokes = build(), count = strokes.length / SIZE, u = new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) });
    const buffer = (d) => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); };
    buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    buffer(strokes);
    for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.clearColor(0, 0, 0, 0);
    gl.uniform1fv(u.depth, LAYERS.map((l) => l.z));
    return (s) => {
      const px = canvas.width, reach = s.reach || REACH; gl.useProgram(program); gl.clear(gl.COLOR_BUFFER_BIT);
      const [hx, hy, small] = s.held || [0, 0, 1], own = px * small, from = [px / 2 * (1 + hx / reach) - own / 2, px / 2 * (1 - hy / reach) - own / 2];  // in the figure's hand he is the same drawing, smaller
      gl.viewport(...from, own, own); gl.uniform2f(u.from, ...from);
      gl.uniformMatrix3fv(u.turn, false, LAYERS.flatMap((l, i) => turnOf(s.flat ? 0 : l.x, s.flat ? 0 : l.y, s.turns[i])));
      gl.uniformMatrix3fv(u.lean, false, turnOf(s.lean[0], s.lean[1], 0));
      gl.uniform1fv(u.wave, s.wave);
      gl.uniform1f(u.scale, s.scale / reach); gl.uniform1f(u.pixel, 2 * reach / own); gl.uniform1f(u.reach, reach);
      for (const k of ["torn", "wreck", "after"]) gl.uniform1f(u[k], s[k] || 0); gl.uniform2f(u.foe, ...(s.foe ? s.foe.at.slice(0, 2) : [0, 0])); gl.uniform4f(u.entry, ...(s.entry || [0, 0, 0, 0])); gl.uniform1f(u.time, s.time % 5000); gl.uniform1f(u.grown, s.grown);
      gl.uniform1f(u.rim, s.rim); gl.uniform1f(u.chill, s.chill); gl.uniform1f(u.restless, s.restless); gl.uniform1f(u.only, s.only ?? -1); gl.uniform1f(u.solid, s.solid ? 1 : 0);
      gl.uniform3f(u.focus, Math.cos(s.focus), Math.sin(s.focus), s.focused);
      for (const k of ["low", "mid", "high", "cool"]) gl.uniform3f(u[k], ...s.tones[k].map((v) => v / 255));
      if (!s.hidden) for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }  // the glow, then the light itself
      gl.viewport(0, 0, px, px);
      if (s.figure && (figure ??= Figure.mount(gl, compile))) figure(s.figure, reach, px, s.solid);
      if (s.her && (her ??= Friday.mount(gl, compile))) her(s.her, reach, px, turnOf(0.32 * Math.sin(s.her.flow * 0.13) + s.lean[0], 0.4 * Math.sin(s.her.flow * 0.09 + 1) + s.lean[1], s.her.flow * 0.05), s.solid);
      for (const it of [s.own, s.edith]) if (it && (own_ ??= Own.mount(gl, compile))) own_(it, reach, px, turnOf(...Own.sway(it, s.lean)), s.solid);
      if (s.foe && (foe ??= Ultron.mount(gl, compile))) foe(s.foe, reach, px, turnOf(0.3 * Math.sin(s.foe.clock * 0.6), s.foe.clock * 0.35, s.foe.clock * 0.12), s.solid);
    };
  }
  return { LAYERS, REACH, effort, turnOf, build, mount };
})();
if (typeof module !== "undefined") module.exports = Holo;
