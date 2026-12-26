"use strict";
/* The character the user made up (jarvis/own_character.py), in one of six looks and any colour. Drawn on Jarvis's canvas by holo.js as
   Friday is, out of the same threads and sparks of light; core.js says where it is and how far it has got. What a look is made of is built
   here once, and moves in the shader: a sun's rays and a flame go with the voice, a crystal only glints, a face talks and blinks.
   Edith (jarvis/edith.py) is drawn here too, in a look that is hers alone: a pair of glasses. */

const Own = (() => {
  const LINE = 0, MOTE = 1, HEART = 2, FEATURE = 3, ORBIT = 4, DISC = 5, SIZE = 12, TAU = Math.PI * 2;
  const LOOKS = ["sun", "flame", "crystal", "swarm", "galaxy", "face"], ALL = [...LOOKS, "glasses"];

  /* Each piece: where it begins (3) and its kind, where it ends (3) and its own number, then its light, width, part and phase. */
  function build(look, seed = 11) {
    let s = seed;
    const rnd = () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const between = (a, b) => a + (b - a) * rnd(), out = [];
    const put = (p, q, kind, own, light, wide, part = 0, phase = 0) => out.push(...p, kind, ...q, own, light, wide, part, phase);
    const thread = (at, n, light, wide, { part = 0, kind = LINE, own = rnd(), from = 0, to = 1, soft = 0 } = {}) => {  // at(k): a point, k from 0 to 1
      for (let i = 0; i < n; i++) {
        const k = from + (to - from) * i / n, l = from + (to - from) * (i + 1) / n, f = (i + 0.5) / n;
        put(at(k), at(l), kind, own, light * (soft ? Math.min(1, soft * f, soft * (1 - f)) : 1), wide, part, k);
      }
    };
    const onBall = () => { const z = between(-1, 1), a = rnd() * TAU, r = Math.sqrt(1 - z * z); return [r * Math.cos(a), r * Math.sin(a), z]; };
    const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], unit = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
    const circle = (n, r) => { const u = unit(cross(n, Math.abs(n[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0])), v = cross(n, u); return (k) => { const a = k * TAU, c = Math.cos(a) * r, d = Math.sin(a) * r; return u.map((x, i) => x * c + v[i] * d); }; };
    const heart = (sizes = [0.1, 0.34, 0.95]) => sizes.forEach((w, i) => put([0, 0, 0], [0, 0, 0], HEART, i / 3, [0.7, 0.32, 0.15][i], w));
    if (look === "flame") {
      const tongue = (many, a, off, tall, wide, light, lean) => {  // several, each to its own height, are a fire and not a drop
        for (let i = 0; i < many; i++) {
          const b = i / many * TAU + between(-0.1, 0.1), twist = between(0.4, 1.2), full = Math.sqrt(between(0.25, 1)), bright = light * between(0.45, 1);
          thread((h) => { const r = wide * full * Math.sin(Math.PI * Math.min(1, 0.16 + 0.84 * h ** 0.8)) ** 0.9 * (1 - 0.35 * h), o = off * (1 - 0.35 * h) + lean * h * h; return [o * Math.cos(a) + r * Math.cos(b + twist * h), 0.68 - 3 * off * off - tall * h - 8 * (1 - h) ** 2 * r * r, o * Math.sin(a) + r * Math.sin(b + twist * h)]; },
            32, bright, 0.0022, { from: rnd() * 0.1, to: between(0.7, 1), soft: 6 });
        }
      };
      tongue(46, 0, 0, 1.56, 0.36, 0.55, 0); tongue(20, 0, 0, 1.05, 0.17, 0.9, 0);
      for (let i = 0; i < 7; i++) tongue(17, i / 7 * TAU + between(-0.2, 0.2), 0.27, between(0.72, 1.24), between(0.17, 0.23), 0.6, between(0.02, 0.2));
      for (let i = 0; i < 170; i++) { const a = rnd() * TAU, r = 0.42 * Math.sqrt(rnd()); put([r * Math.cos(a), 0.4, r * Math.sin(a)], [0, 0, 0], MOTE, rnd(), between(0.3, 1), between(0.0035, 0.008), 1, rnd()); }
      heart([0.12, 0.36, 0.8]);
    } else if (look === "crystal") {
      const gem = (r, up, down, n, turn) => { const ring = (y, k, off) => Array.from({ length: n }, (_, i) => { const a = (i + off) / n * TAU + turn; return [r * k * Math.cos(a), y, r * k * Math.sin(a)]; }); return { a: ring(-0.3 * up, 0.94, 0), b: ring(0.16 * down, 1, 0.5), top: [0, -up, 0], low: [0, down, 0] }; };
      const line = (p, q, light, wide, part) => { const n = Math.max(6, Math.round(Math.hypot(...p.map((v, i) => v - q[i])) * 46)); thread((k) => p.map((v, i) => v + (q[i] - v) * k), n, light, wide, { part }); };
      for (const [r, up, down, n, turn, light, wide] of [[0.62, 0.98, 0.92, 6, 0, 1, 0.0042], [0.4, 0.62, 0.58, 6, 0.5, 0.6, 0.0026], [0.2, 0.32, 0.3, 4, 0.2, 0.9, 0.0024]]) {
        const g = gem(r, up, down, n, turn), mix = (p, q, k) => p.map((v, i) => v + (q[i] - v) * k);
        for (let i = 0; i < n; i++) {
          const a = g.a[i], next = g.a[(i + 1) % n], b = g.b[i], after = g.b[(i + 1) % n];
          line(a, next, light, wide); line(b, after, light, wide); line(a, b, light, wide); line(b, next, light, wide); line(g.top, a, light, wide); line(b, g.low, light, wide);
          if (r > 0.5) for (let k = 1; k < 9; k++) { const f = k / 9, dim = 0.13 + 0.1 * rnd(); line(mix(g.top, a, f), mix(g.top, next, f), dim, 0.0016, 1); line(mix(b, g.low, f), mix(after, g.low, f), dim, 0.0016, 1); if (k % 2) line(mix(a, next, f), b, dim, 0.0014, 1); }
        }
      }
      for (let i = 0; i < 90; i++) { const p = onBall().map((v) => v * between(0.7, 1.15)); put(p, p, MOTE, rnd(), between(0.2, 0.8), between(0.003, 0.006), 0, rnd()); }
      heart([0.07, 0.26, 0.8]);
    } else if (look === "swarm") {
      for (let i = 0; i < 1500; i++) {
        const n = unit(onBall().map((v, k) => v + (k === 1 ? 1.1 : 0))), r = between(0.2, 1) ** 0.7 * 0.98, at = circle(n, r), quick = between(0.5, 1.5) / (0.35 + r);
        put(at(0), at(0.25), ORBIT, rnd(), between(0.25, 1), i % 9 ? between(0.0022, 0.0042) : 0.0065, quick, rnd());
      }
      heart([0.06, 0.24, 0.9]);
    } else if (look === "galaxy") {
      for (let i = 0; i < 3000; i++) {
        const r = 0.08 + 0.94 * rnd() ** 0.75, arm = Math.floor(rnd() * 3), off = (rnd() + rnd() + rnd() - 1.5) * (0.5 + 0.2 / (r + 0.2)), stray = i % 6 === 0;
        put([r, stray ? rnd() * TAU : arm / 3 * TAU + 3.4 * Math.log(r + 0.12) + off, between(-1, 1) * 0.05 * (1.3 - r)], [0, 0, 0], DISC, rnd(), between(0.2, 0.9) * (1.15 - 0.6 * r) * (stray ? 0.45 : 1), i % 23 ? between(0.0022, 0.0042) : 0.0085, 0, rnd());
      }
      heart([0.12, 0.3, 0.75]);
    } else if (look === "face") {
      const flat = (r, n) => (k) => [r * n * Math.cos(k * TAU), r * Math.sin(k * TAU), 0];
      for (let i = 0; i < 15; i++) { const from = rnd(); thread(flat(0.84 + 0.011 * i, 1), 170, (i === 3 ? 1 : 0.3) * between(0.6, 1), i === 3 ? 0.0042 : 0.0019, { from, to: from + (i === 3 ? 1 : between(0.35, 0.95)), soft: i === 3 ? 0 : 9 }); }
      for (let i = 0; i < 30; i++) { const z = between(-0.92, 0.92), r = 0.8 * Math.sqrt(1 - z * z), from = rnd(); thread((k) => [r * Math.cos(k * TAU), 0.8 * z, r * Math.sin(k * TAU)], 60, 0.12, 0.0016, { from, to: from + between(0.2, 0.6), soft: 6, part: 9 }); }
      for (const side of [-1, 1]) for (let i = 0; i < 15; i++) { const f = 1 - i / 15; thread((k) => [side * 0.3 + 0.1 * f * Math.cos(k * TAU), -0.17 + 0.155 * f * Math.sin(k * TAU), 0.02], 40, i ? 0.34 : 1.1, i ? 0.0042 : 0.005, { kind: FEATURE, part: 1, own: side * 0.3 }); }
      for (let i = 0; i < 9; i++) for (const lip of [-1, 1]) thread((k) => [(k * 2 - 1) * 0.3, lip * i / 9, 0.02], 44, i > 7 ? 1 : 0.5, 0.0042, { kind: FEATURE, part: 2, soft: 9 });
      heart([0, 0, 0.95]);
    } else if (look === "glasses") {
      /* a lens: round at the cheek, flatter at the brow. s: which side, k: how large */
      const X = 0.47, rim = (s, k = 1, z = 0) => (u) => { const a = u * TAU, c = Math.cos(a), d = Math.sin(a), p = (v, n) => Math.sign(v) * Math.abs(v) ** n, x = 0.39 * k * p(c, 0.74) * (1 - 0.17 * Math.max(0, d)); return [s * X + x, 0.28 * k * p(d, d < 0 ? 0.6 : 0.88) - 0.02 - 0.09 * s * x, z - 0.1 * (s * X + x) ** 2]; };
      for (const s of [-1, 1]) {
        for (let i = 0; i < 9; i++) thread(rim(s, 1 + 0.014 * i, 0.05 * Math.sin(i / 8 * Math.PI)), 150, i === 0 || i === 8 ? 1.05 : 0.42, i === 0 || i === 8 ? 0.0036 : 0.002);
        for (let i = 0; i < 16; i++) { const from = rnd(); thread(rim(s, between(0.9, 1.13), between(-0.03, 0.06)), 60, 0.3, 0.0017, { from, to: from + between(0.1, 0.4), soft: 7 }); }
        for (let i = 0; i < 8; i++) {  // the arms, back over the ears
          const y = (i - 3.5) * 0.009, w = i === 0 || i === 7 ? 0.95 : 0.4;
          thread((k) => { const back = Math.min(1, k / 0.74), hook = Math.max(0, (k - 0.74) / 0.26); return [s * (0.915 + 0.05 * Math.sin(back * 1.9) - 0.07 * hook), -0.13 + y + 0.03 * back + 0.24 * hook ** 1.5, -0.1 - 1.02 * back - 0.1 * hook]; }, 90, w, 0.0026);
        }
        /* what is shown in it: fine lines across, and a scale down its outer edge */
        for (let i = 1; i < 12; i++) { const y = -0.02 + (i / 12 * 2 - 1) * 0.26, half = 0.37 * (1 - Math.abs(i / 12 * 2 - 1) ** 3.4) ** 0.6; thread((k) => [s * X + (k * 2 - 1) * half, y, -0.04], 34, 0.1, 0.0014, { part: 9, soft: 5 }); }
        for (let i = 0; i < 17; i++) { const y = -0.18 + i * 0.02; thread((k) => [s * (X + 0.335 - (i % 4 ? 0.016 : 0.034) * k), y, 0.01], 2, i % 4 ? 0.4 : 0.85, 0.0022, { kind: FEATURE, part: 9, own: s * X }); }
      }
      for (let i = 0; i < 7; i++) thread((k) => { const x = k * 2 - 1; return [x * 0.105, -0.1 - 0.05 * (1 - x * x) + i * 0.008, 0.05 + 0.03 * (1 - x * x)]; }, 24, i % 6 ? 0.45 : 1.05, 0.0028);
      /* on her right a ring that turns and goes to what she looks at, on her left her voice */
      for (const [r, light, wide, gaps] of [[0.165, 0.95, 0.0034, 3], [0.142, 0.4, 0.002, 0], [0.105, 0.75, 0.0026, 4], [0.03, 1.1, 0.0036, 0]]) for (let g = 0; g < Math.max(1, gaps); g++) thread((k) => [-X + r * Math.cos(k * TAU), -0.02 + r * Math.sin(k * TAU), 0.03], gaps ? 34 : 80, light, wide, { kind: FEATURE, part: r > 0.12 ? 1 : 2, own: -X, from: gaps ? g / gaps : 0, to: gaps ? (g + 0.74) / gaps : 1 });
      for (let i = 0; i < 48; i++) { const a = i / 48 * TAU; thread((k) => [-X + (0.176 + (i % 4 ? 0.01 : 0.024) * k) * Math.cos(a), -0.02 + (0.176 + (i % 4 ? 0.01 : 0.024) * k) * Math.sin(a), 0.03], 2, i % 4 ? 0.4 : 0.9, 0.002, { kind: FEATURE, part: 1, own: -X }); }
      for (let i = 0; i < 5; i++) thread((k) => [X + (k * 2 - 1) * 0.26, -0.02, 0.03], 90, i ? 0.4 : 1.1, i ? 0.002 : 0.0036, { kind: FEATURE, part: 3 + i * 0.1, own: X, soft: 8 });
      /* and round her, loose arcs, as an instrument has */
      for (let i = 0; i < 30; i++) { const n = unit([between(-0.25, 0.25), between(-0.25, 0.25), 1]), from = rnd(); thread(circle(n, between(0.96, 1.05)), 80, between(0.12, 0.4), 0.0018, { from, to: from + between(0.06, 0.3), soft: 8, part: 1 }); }
      for (let i = 0; i < 110; i++) { const p = onBall().map((v) => v * between(0.75, 1.15)); put(p, p, MOTE, rnd(), between(0.2, 0.75), between(0.003, 0.006), 0, rnd()); }
      heart([0, 0.2, 0.95]);
    } else {
      for (let i = 0; i < 95; i++) { const from = rnd(); thread(circle(onBall(), between(0.6, 0.66)), 74, between(0.2, 0.55), 0.002, { from, to: from + between(0.2, 0.8), soft: 7 }); }
      for (let i = 0; i < 26; i++) { const from = rnd(); thread(circle(onBall(), between(0.3, 0.45)), 50, between(0.3, 0.7), 0.002, { from, to: from + between(0.3, 0.9), soft: 7 }); }
      for (let i = 0; i < 260; i++) { const n = onBall(), long = between(0.08, 0.34); thread((k) => n.map((v) => v * (0.7 + long * k)), 5, between(0.35, 0.95) * 0.8, 0.0027, { part: 1, soft: 0 }); }
      for (let i = 0; i < 150; i++) { const p = onBall().map((v) => v * between(0.75, 1.2)); put(p, p, MOTE, rnd(), between(0.2, 0.9), between(0.003, 0.007), 0, rnd()); }
      heart([0.16, 0.5, 1]);
    }
    return new Float32Array(out);
  }

  const VERTEX = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b; layout(location=3) in vec4 c;
  uniform vec3 at, focus; uniform float size, grow, fray, time, flow, reach, pixel, halo, light, voice, restless, hear, look; uniform float wave[32]; uniform mat3 turn;
  out vec2 uv; out float lit, heat, chill; flat out float round_;
  const float TAU = 6.28318530718;
  float loud(float far) { return wave[int(clamp(far * 24., 0., 31.))]; }
  vec3 stir(vec3 p, float seed, float part) {  // how a look moves, beside turning
    if (look < .5) return part > .5 ? p * (1. + (.35 * loud(length(p)) + .3 * voice) * (length(p) - .66) * 2. * (.5 + fract(seed * 17.))) : p * (1. + .03 * sin(flow * .9 + seed * 20.) + .1 * (loud(length(p)) - .24));
    if (look < 1.5) { float h = clamp((.66 - p.y) / 1.5, 0., 1.), up = h * h;
      p.x += up * (.17 * sin(flow * 1.7 + h * 4. + seed * 2.) + .08 * sin(flow * 3.1 + h * 9.)); p.z += up * .12 * sin(flow * 1.3 + h * 5. + 1.);
      p.y -= up * (.16 * voice + .1 * loud(h) + .06 * sin(flow * 2.3 + seed * 30.)); p.xz *= 1. + .16 * voice * sin(h * 3.1416); return p; }
    if (look < 2.5) return p * (1. + .05 * voice);
    if (look > 5.5 && part > .5 && part < 1.5) { float w = flow * (.03 + .09 * seed) * (seed > .5 ? 1. : -1.), k = cos(w), s = sin(w); p.xy = vec2(p.x * k - p.y * s, p.x * s + p.y * k); }  // the arcs round the glasses
    return p;
  }
  vec3 orbit(float w) { return (a.xyz * cos(w) + b.xyz * sin(w)) * (1. + .16 * sin(w * 2.3 + b.w * 40.) + .5 * voice * loud(length(a.xyz)) * fract(b.w * 7.)); }
  vec3 disc(float w) { float r = a.x * (1. + .1 * (loud(a.x) - .24)); return vec3(r * cos(w), r * sin(w) * .5 + a.z * .85, a.z * .5 - r * sin(w) * .85); }
  void main() {
    float kind = a.w, seed = b.w, wide = c.y, part = c.z, phase = c.w, now = 1.; vec3 p = a.xyz, q = b.xyz; round_ = kind == 1. || kind == 2. ? 1. : 0.; chill = 0.;
    vec3 lost = fract(sin(vec3(seed + phase * .37, seed * 3.1 + phase, seed * 7.7) * 127.1) * 43758.5453) - .5;
    float here = smoothstep(0., .3, grow * 1.3 - seed * .55 - (kind == 0. ? phase * .4 : 0.));
    if (kind == 0.) {
      p = stir(p, seed, part); q = stir(q, seed, part);
      float run = fract(phase * (look > .5 && look < 1.5 ? 1. : 2.) - flow * (.09 + .07 * seed) - seed * 5.);
      now = look > 1.5 && look < 2.5 ? .62 + 1.9 * pow(fract(phase - flow * .06 - seed * 9.), 26.) + .5 * loud(length(p)) : .55 + .75 * pow(run, 5.) + 1.4 * pow(run, 40.);
      now += restless * .8 * pow(fract(phase * 3. - flow * .5 - seed), 6.);
      now *= .65 + 1.4 * loud(min(1., length(p.xy))) * (part > 8. ? .4 : 1.) * (look > 5.5 ? 1.25 : 1.);
    } else if (kind == 1.) {
      float life = fract(flow * (.05 + .06 * seed) + phase);
      if (part > .5) { p = stir(vec3(p.x * (1. - .7 * life), .4 - 1.45 * life, p.z * (1. - .7 * life)), seed, 0.); p.x += .1 * life * sin(flow * 2. + seed * 40.); now = sin(life * 3.1416); }
      else { p *= 1. + .1 * sin(flow * .4 + seed * 30.); now = .55 + .45 * sin(time * (1. + 3. * seed) + seed * 40.); }
      q = p;
    } else if (kind == 2.) { p = q = vec3(0., look > .5 && look < 1.5 ? .26 : 0., 0.); now = (.55 + loud(0.) + .6 * voice) * smoothstep(0., .5, grow) * (1. - fray); chill = hear; here = 1.; }
    else if (kind == 3.) {
      vec2 gaze = vec2(focus.x, focus.y) * focus.z * .07 + .02 * vec2(sin(time * .37), cos(time * .29));
      if (look > 5.5) {  // what is shown in the glasses
        vec2 mid = vec2(seed, -.02);
        if (part < 2.5) {
          float w = flow * (part < 1.5 ? .22 : -.5) * (1. + restless), k = cos(w), s = sin(w), tight = 1. - .16 * restless - .1 * hear + .1 * voice;
          p.xy = mid + mat2(k, s, -s, k) * (p.xy - mid) * tight + gaze * .9; q.xy = mid + mat2(k, s, -s, k) * (q.xy - mid) * tight + gaze * .9; now = 1. + .5 * hear + .4 * restless;
        } else if (part < 8.) {
          float n = (part - 3.) * 10., tall = .012 + .15 * min(1., voice + .7 * hear * loud(.2) + .22 * restless); vec2 x = (vec2(p.x, q.x) - mid.x) / .26, hump = (1. - x * x) * (1. - x * x);
          p.y += tall * hump.x * (.4 + loud(abs(x.x))) * sin(x.x * (13. + 3. * n) + flow * (3. + n) + n); q.y += tall * hump.y * (.4 + loud(abs(x.y))) * sin(x.y * (13. + 3. * n) + flow * (3. + n) + n); now = .9 + .5 * voice;
        } else now = .55 + .9 * step(.8, fract(phase * .1 + p.y * 2.6 - flow * .11));
      } else if (part < 1.5) {  // the eyes: they blink, go to what it is working on, and narrow while it thinks
        float shut = max(pow(max(0., 1. - abs(fract(time * .23) - .5) * 26.), .6), .0), open = max(.06, (1. - shut) * (1. - .45 * restless) * (1. + .16 * hear));
        p.y = -.17 + (p.y + .17) * open; q.y = -.17 + (q.y + .17) * open; p.xy += gaze; q.xy += gaze; now = .95 + .35 * hear;
      } else {  // the mouth: a smile that opens as it talks
        float open = .012 + .16 * voice * (.55 + .9 * loud(.3)), l = 1. - (p.x / .3) * (p.x / .3), m = 1. - (q.x / .3) * (q.x / .3);
        p.y = .3 + .1 * l + p.y * open * sqrt(max(l, 0.)); q.y = .3 + .1 * m + q.y * open * sqrt(max(m, 0.)); p.xy += gaze * .4; q.xy += gaze * .4; now = .9 + .4 * voice;
      }
    } else if (kind == 4.) { float w = phase * TAU + flow * part * .5, d = (.03 + .05 * restless) * (1. + part * .4); p = orbit(w); q = orbit(w + d); now = .5 + .6 * pow(.5 + .5 * sin(flow * 2. * seed + seed * 90.), 3.) + 1.3 * loud(length(p)); }
    else { float w = a.y + flow * .05 / (a.x + .16); p = disc(w); q = disc(w + .012 / (a.x + .1)); now = .6 + .4 * sin(time * (1. + 2. * seed) + seed * 70.) + 1.1 * loud(a.x); }
    now *= here * (1. + 1.6 * here * (1. - here));
    if (kind != 2.) {
      vec3 off = fray * fray * lost * 2.4 + (1. - smoothstep(0., 1., grow)) * lost * .5;
      p = p * (.7 + .3 * smoothstep(0., .9, grow)) + off; q = q * (.7 + .3 * smoothstep(0., .9, grow)) + off; now *= 1. - .85 * smoothstep(.5, 1., fray);
      p = turn * p; q = turn * q;
    }
    vec2 way = normalize(p.xy + 1e-5); float toward = smoothstep(.55, 1., dot(way, focus.xy)) * focus.z * smoothstep(.5, .9, length(p.xy)) * (look > 4.5 ? 0. : 1.);
    p.xy += focus.xy * toward * .16; q.xy += focus.xy * toward * .16; now *= 1. + .9 * toward;
    p = at + p * size; q = at + q * size;
    float depth = (p.z - at.z) / max(size, .01); if (kind != 2. && kind != 3.) now *= .35 + .9 * smoothstep(-.6, .5, depth);
    vec2 s = p.xy / (1. - p.z * .3), e = q.xy / (1. - q.z * .3), dir = e - s; float len = length(dir); dir = len > 1e-5 ? dir / len : vec2(1., 0.);
    float thick = kind == 2. ? wide * size : max(wide, pixel * .75), spread = halo * (kind == 2. ? 0. : 1.) * (.012 + wide * 2.5);
    float ends = kind == 1. || kind == 2. ? thick + spread : kind > 3.5 ? thick : spread * .3;
    vec2 spot = mix(s, e, corner.x * .5 + .5) + dir * corner.x * ends + vec2(-dir.y, dir.x) * corner.y * (thick + spread);
    gl_Position = vec4(spot * vec2(1., -1.) / reach, 0., 1.);
    float inner = 1. - smoothstep(.1, 1., length(p.xy - at.xy) / max(size, .01));
    uv = corner; heat = clamp((look > .5 && look < 1.5 && kind < 1.5 ? .1 * smoothstep(-.5, .6, a.y) : 0.) + (kind == 3. ? .78 : kind == 2. ? .62 : (kind == 1. ? .6 : .24) + .3 * depth + .2 * now + .3 * inner), 0., 1.);
    lit = c.x * now * light * min(1., wide / thick * 1.3) * (halo > .5 ? (kind == 2. ? 0. : .13) : 1.) * (wide > 0. ? 1. : 0.);
  }`;

  function mount(gl, compile) {
    const program = compile(VERTEX, Friday.FRAGMENT);
    if (!program) return null;
    const u = new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) }), made = {};
    const buffer = (d) => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); };
    const made_ = (look) => made[look] ??= (() => {  // only the looks that are shown are ever built
      const pieces = build(look), set = gl.createVertexArray();
      gl.bindVertexArray(set);
      buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
      buffer(pieces);
      for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
      gl.bindVertexArray(null);
      return { set, count: pieces.length / SIZE };
    })();
    return (f, reach, px, turn, solid) => {
      const look = ALL.includes(f.look) ? f.look : "sun", { set, count } = made_(look);
      gl.useProgram(program); gl.bindVertexArray(set); gl.uniform1f(u.solid, solid ? 1 : 0); gl.uniform1f(u.look, ALL.indexOf(look));
      gl.uniform3f(u.at, ...(f.at || [0, 0, 0])); gl.uniform3f(u.focus, ...(f.focus || [0, 0, 0])); gl.uniformMatrix3fv(u.turn, false, turn); gl.uniform1fv(u.wave, f.wave);
      for (const k of ["size", "grow", "fray", "time", "flow", "light", "voice", "restless", "hear"]) gl.uniform1f(u[k], f[k] || 0);
      for (const k of ["low", "mid", "high", "cool"]) gl.uniform3f(u[k], ...f.tones[k].map((v) => v / 255));
      gl.uniform1f(u.reach, reach); gl.uniform1f(u.pixel, 2 * reach / px);
      for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      gl.bindVertexArray(null);
    };
  }
  /* How each look turns: [by a slow sway, by itself]. A face looks at you and a flame stands. */
  function sway(f, lean) {
    const t = f.flow, by = (x, y, z) => [x + lean[0], y + lean[1], z];
    if (f.look === "face") return by(0.05 * Math.sin(t * 0.21), 0.22 * Math.sin(t * 0.17), 0.05 * Math.sin(t * 0.13));
    if (f.look === "glasses") return by(0.1 + 0.05 * Math.sin(t * 0.19), 0.34 * Math.sin(t * 0.15), 0.02 * Math.sin(t * 0.11));
    if (f.look === "flame") return by(0.06 * Math.sin(t * 0.2), t * 0.12, 0);
    if (f.look === "crystal") return by(0.16 * Math.sin(t * 0.11), t * 0.16, 0.08);
    if (f.look === "galaxy") return by(0.16 * Math.sin(t * 0.07), 0.2 * Math.sin(t * 0.09), 0.1 * Math.sin(t * 0.05));
    return by(0.3 * Math.sin(t * 0.13), t * 0.1, t * 0.03);
  }
  /* A colour, "#rrggbb", as its three lights: dim, body and bright, made as jarvis/style.py makes them (tones). */
  function tint(colour) {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(colour.slice(i, i + 2), 16) / 255), max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min, l = (max + min) / 2;
    const s = d ? d / (1 - Math.abs(2 * l - 1)) : 0, h = !d ? 0 : max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    const rgb = (sat, light) => [0, 8, 4].map((n) => { const k = (n + h * 2) % 12; return Math.round(255 * (light - sat * Math.min(light, 1 - light) * Math.max(-1, Math.min(k - 3, 9 - k, 1)))); });
    const body = Math.max(l, 0.55);
    return [rgb(Math.min(1, s * 1.15), body * 0.55), rgb(s, body), rgb(s, body + (1 - body) * 0.8)];
  }
  return { LOOKS, build, mount, sway, tint };
})();
