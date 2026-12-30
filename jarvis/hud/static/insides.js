"use strict";
/* "Take yourself apart" (jarvis/insides.py): he opens up along his own axis. The discs he is made of (holo.js) slide apart, and between
   them stands what each part of him does its work with, in the order a request goes through him. A thread of light joins them.
   What lights up is what he is really doing: each part follows the events hud.js gets (told), and a light runs from the last part that
   worked to the next. Quick ones are held for a moment, or nobody would see them; nothing lights up without a reason.
   One canvas over the whole window, so no light is cut off at an edge, and one draw call. No memory is held while he is whole. */

const Insides = (() => {
  const TAU = Math.PI * 2, SIZE = 15;  // numbers a stroke: from, to, the way its surface faces, then width, light, heat, then seed, group, kind
  const LINE = 0, FLOW = 1, BAR = 2;  // FLOW: along the thread that joins them. BAR: as tall as the sound there is
  // The parts, in the order a request goes through them, and which of his own discs each is the housing of.
  const PARTS = [
    { key: "ears", name: "Ears", discs: ["rim", "fragments"], size: 0.94 },
    { key: "words", name: "Words", discs: ["glyphs-far", "slices"], size: 0.84 },
    { key: "judgement", name: "Judgement", discs: ["fibres"], size: 0.9 },
    { key: "memory", name: "Memory", discs: ["glyphs-near"], size: 0.88 },
    { key: "mind", name: "Mind", discs: ["core", "sweep", "meridian"], size: 0.98 },
    { key: "eyes", name: "Eyes", discs: [], size: 0.8 },
    { key: "hands", name: "Hands", discs: ["spokes"], size: 0.86 },
    { key: "voice", name: "Voice", discs: ["band", "band-far"], size: 0.94 },
  ];
  const at = Object.fromEntries(PARTS.map((p, i) => [p.key, i]));
  const STEP = 0.86;  // from one part to the next, along his axis
  const along = (i) => (i - (PARTS.length - 1) / 2) * STEP;
  // What stands between the discs. spin: how fast it turns, about which of its axes, at rest and at work.
  const WORKS = [
    { part: "ears", axis: 2, rest: 0.05, work: 0.05 }, { part: "words", axis: 2, rest: -0.05, work: -0.5 },
    { part: "judgement", axis: 0, rest: 0.35, work: 3.4 }, { part: "judgement", axis: 1, rest: -0.27, work: -2.6 }, { part: "judgement", axis: 0, rest: -0.16, work: 1.7 },
    { part: "memory", axis: 2, rest: 0.04, work: 0.22 }, { part: "mind", axis: 1, rest: 0.22, work: 1.6 }, { part: "eyes", axis: 2, rest: 0.03, work: 0.12 },
    { part: "hands", axis: 2, rest: 0.1, work: 1.5 }, { part: "hands", axis: 2, rest: -0.22, work: -3.2 }, { part: "voice", axis: 2, rest: -0.05, work: -0.05 },
  ];
  const DISCS = 12, THREAD = DISCS + WORKS.length, GROUPS = THREAD + 1;

  function build() {
    const L = Holo.LAYERS, out = [];
    let s = 11;
    const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647, between = (a, b) => a + (b - a) * rnd();
    /* his own discs, stroke for stroke */
    const him = Holo.build();
    for (let i = 0; i < him.length; i += 12) {
      const [r, a, z, angle, long, width, bright, seed, heat, layer, kind] = him.slice(i, i + 11);
      if (long === width && long > 0.1) continue;  // the wide glow in his middle: that is the mind's, below
      const x = r * Math.cos(a), y = r * Math.sin(a), dot = long === width, w = a + Math.PI / 2 + angle, dx = dot ? 0 : Math.cos(w) * long, dy = dot ? 0 : Math.sin(w) * long;
      out.push(x - dx, y - dy, z, x + dx, y + dy, z, 0, 0, 0, width, bright, heat, seed, layer, LINE);
    }
    /* what each part works with. All of it stands on the axis, z, and points the way the request goes */
    let group = 0;
    const add = (from, to, n, light, width, heat = 0.42, kind = LINE) => out.push(...from, ...to, ...n, width, light, heat, rnd(), group, kind);
    const solid = (shapes, dim = 1, heat = 0.42) => { for (const x of shapes) Solid.SHAPES[x.k](x, (a, b, n, light, w) => add(a, b, n, light * dim, 0.0028 * w, heat)); };
    const lathe = (p, more = {}) => ({ k: "lathe", a: 2, at: [0, 0, 0], p, ...more }), polar = (r, a, z = 0) => [r * Math.cos(a), r * Math.sin(a), z];
    const arc = (r, from, to, z, light, width = 0.003, heat = 0.5) => { const n = Math.max(1, Math.ceil(Math.abs(to - from) / 0.08)); for (let i = 0; i < n; i++) add(polar(r, from + (to - from) * i / n, z), polar(r, from + (to - from) * (i + 1) / n, z), [0, 0, 0], light, width, heat); };
    const next = () => { group = group < DISCS ? DISCS : group + 1; };

    next();  // the ears: a horn that narrows to a drum
    solid([lathe([[-0.26, 0.86], [-0.18, 0.66], [-0.06, 0.44], [0.08, 0.27], [0.24, 0.18]], { smooth: true })], 0.8);
    for (let i = 0; i < 9; i++) arc(0.03 + i * 0.017, 0, TAU, 0.24, 0.55, 0.0024, 0.6);
    for (let i = 0; i < 24; i++) add(polar(0.89, i * TAU / 24, -0.27), polar(0.99, i * TAU / 24, -0.29), [0, 0, 0], i % 3 ? 0.4 : 0.9, 0.004, 0.6);

    next();  // the words: the sound as a ring of bars, and rows of writing it becomes
    for (let i = 0; i < 96; i++) { const a = i * TAU / 96, long = 0.03 + 0.09 * Math.abs(Math.sin(i * 0.9) * Math.sin(i * 0.37 + 1)); add(polar(0.42, a), polar(0.42 + long, a), [0, 0, 0], 0.95, 0.0062, 0.55, BAR); }
    arc(0.4, 0, TAU, 0, 0.7); arc(0.62, 0, TAU, 0, 0.35);
    for (let row = -5; row <= 5; row++) for (let x = -0.3; x < 0.3;) { const y = row * 0.052, long = between(0.015, 0.075), lim = Math.sqrt(Math.max(0, 0.115 - y * y)); if (Math.abs(x) < lim && Math.abs(x + long) < lim) add([x, y, 0.02], [x + long, y, 0.02], [0, 0, 0], between(0.4, 1), 0.0075, between(0.35, 0.8)); x += long + between(0.014, 0.03); }

    next();  // the judgement: three rings in one another, as in a gyroscope
    solid([{ k: "ring", a: 2, at: [0, 0, 0], r: 0.66, thick: 0.03 }], 0.75);
    next(); solid([{ k: "ring", a: 2, at: [0, 0, 0], r: 0.52, thick: 0.024 }], 0.85);
    for (let i = 0; i < 60; i++) add(polar(0.545, i * TAU / 60), polar(i % 5 ? 0.565 : 0.6, i * TAU / 60), [0, 0, 0], 0.5, 0.0026, 0.4);
    next(); solid([{ k: "ring", a: 2, at: [0, 0, 0], r: 0.38, thick: 0.02 }, lathe([[-0.3, 0], [-0.05, 0.05], [0, 0.11], [0.05, 0.05], [0.3, 0]])], 1, 0.6);

    next();  // the memory: a comb of cells, each with something in it
    for (let q = -4; q <= 4; q++) for (let r = -4; r <= 4; r++) {
      const x = 0.155 * (q + r / 2), y = 0.134 * r, d = Math.hypot(x, y);
      if (d > 0.6 || d < 0.05) continue;
      const deep = 0.05 + 0.13 * rnd(), light = between(0.35, 0.9), corner = (i, z, k = 0.082) => [x + k * Math.sin(i * TAU / 6), y + k * Math.cos(i * TAU / 6), z], one = rnd();
      for (let i = 0; i < 6; i++) { const from = out.length; add(corner(i, -deep), corner(i + 1, -deep), [0, 0, 0], light * 0.8, 0.003); add(corner(i, deep), corner(i + 1, deep), [0, 0, 0], light, 0.003); add(corner(i, -deep), corner(i, deep), [0, 0, 0], light * 0.45, 0.0024); for (let k = from; k < out.length; k += SIZE) out[k + 12] = one; }  // one cell lights as a whole
      for (let i = 0; i < 4; i++) { const w = between(0.01, 0.045); add([x - w, y + (i - 1.5) * 0.022, 0], [x + between(-0.01, w), y + (i - 1.5) * 0.022, 0], [0, 0, 0], between(0.3, 1), 0.005, 0.7); out[out.length - 3] = one; }
    }

    next();  // the mind: a ball of threads round his core, with knots where they meet
    const knots = Array.from({ length: 46 }, (_, i) => { const y = 1 - 2 * (i + 0.5) / 46, r = Math.sqrt(1 - y * y), a = i * 2.39996, k = between(0.5, 0.62); return [r * Math.cos(a) * k, y * k, r * Math.sin(a) * k]; });
    for (const k of knots) { add(k, k, [0, 0, 0], 1.1, 0.011, 0.95); add(k, k, [0, 0, 0], 0.13, 0.05, 0.4); }
    knots.forEach((a, i) => knots.map((b, j) => [Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]), b, j]).sort((p, q) => p[0] - q[0]).slice(1, 5).forEach(([, b, j]) => {
      if (j < i) return;
      let last = a; for (let k = 1; k <= 7; k++) { const t = k / 7, up = 1 + 0.16 * Math.sin(t * Math.PI), q = a.map((v, c) => (v + (b[c] - v) * t) * up); add(last, q, [0, 0, 0], 0.5, 0.0026, 0.35 + 0.4 * Math.abs(t - 0.5)); last = q; }
    }));
    for (const k of knots) { let last = [k[0] * 0.2, k[1] * 0.2, k[2] * 0.2]; for (let i = 1; i <= 6; i++) { const t = 0.2 + 0.8 * i / 6, w = Math.sin(t * 9 + k[0] * 9) * 0.02, q = [k[0] * t + w, k[1] * t - w, k[2] * t]; add(last, q, [0, 0, 0], 0.32 * (1.3 - t), 0.0022, 0.85 - 0.5 * t); last = q; } }
    const middle = [0, 0, 0]; add(middle, middle, [0, 0, 0], 1.1, 0.16, 0.85); add(middle, middle, [0, 0, 0], 0.42, 0.5, 0.45); add(middle, middle, [0, 0, 0], 0.13, 1.15, 0.15);

    next();  // the eyes: an iris with its lens
    for (let i = 0; i < 9; i++) {
      const a = i * TAU / 9; let last = null;
      for (let k = 0; k <= 9; k++) { const t = k / 9, q = polar(0.6 - 0.42 * t, a + 1.15 * t * t, 0.03 * t); if (last) { add(last, q, [0, 0, 0], 0.95, 0.0036, 0.55); } last = q; }
      for (let k = 1; k < 7; k++) { const t = k / 7; add(polar(0.6 - 0.42 * t, a + 1.15 * t * t), polar(0.6 - 0.42 * t * 0.94, a + 1.15 * t * t + 0.26 * (1 - 0.3 * t)), [0, 0, 0], 0.26, 0.0024, 0.3); }
    }
    solid([{ k: "ring", a: 2, at: [0, 0, 0], r: 0.64, thick: 0.035 }, lathe([[-0.17, 0.52], [-0.05, 0.62]]), lathe([[0.1, 0.17], [0.15, 0.1], [0.165, 0]], { smooth: true })], 0.7);
    for (let i = 0; i < 72; i++) add(polar(0.7, i * TAU / 72), polar(i % 6 ? 0.725 : 0.77, i * TAU / 72), [0, 0, 0], i % 6 ? 0.4 : 0.9, 0.003, 0.5);

    next();  // the hands: a gear ring, and the wheels that run in it
    const gear = (x, y, r, teeth, z, light) => { const p = (i, k) => [x + k * Math.cos(i * TAU / teeth / 4), y + k * Math.sin(i * TAU / teeth / 4)], h = 0.032; for (let i = 0; i < teeth * 4; i++) { const out_ = i % 4 < 2 ? r + h : r, then = (i + 1) % 4 < 2 ? r + h : r; for (const side of [-z, z]) add([...p(i, out_), side], [...p(i + 1, then), side], [0, 0, 0], light * (side > 0 ? 1 : 0.55), 0.0034, 0.45); if (i % 2 === 0) add([...p(i, out_), -z], [...p(i, out_), z], [0, 0, 0], light * 0.4, 0.0024, 0.3); } };
    gear(0, 0, 0.63, 48, 0.07, 0.8); arc(0.74, 0, TAU, 0.07, 0.6); arc(0.74, 0, TAU, -0.07, 0.35);
    next(); gear(0, 0, 0.17, 14, 0.07, 1);
    for (let i = 0; i < 3; i++) { const a = i * TAU / 3, x = 0.405 * Math.cos(a), y = 0.405 * Math.sin(a); gear(x, y, 0.19, 15, 0.07, 0.95); for (let k = 0; k < 5; k++) { const b = k * TAU / 5; add([x + 0.05 * Math.cos(b), y + 0.05 * Math.sin(b), 0.07], [x + 0.16 * Math.cos(b), y + 0.16 * Math.sin(b), 0.07], [0, 0, 0], 0.5, 0.004, 0.4); } add([0, 0, 0], [x, y, 0], [0, 0, 0], 0.5, 0.005, 0.5); }

    next();  // the voice: a coil, and a cone that opens outwards
    solid([lathe([[-0.24, 0.16], [-0.1, 0.24], [0.04, 0.4], [0.17, 0.62], [0.26, 0.84]], { smooth: true })], 0.85);
    for (let i = 0; i < 7; i++) arc(0.17, 0, TAU, -0.24 - i * 0.022, 0.6, 0.0034, 0.7);
    solid([lathe([[-0.18, 0.13], [-0.1, 0.09], [-0.07, 0]], { smooth: true })], 0.9, 0.7);

    group = THREAD;  // the thread through all of them. Its z runs from 0 to 1
    for (let k = 0; k < 7; k++) { const r = k < 5 ? 0.028 : 0.05, turns = k < 5 ? 34 : -21; for (let i = 0; i < 420; i++) { const p = (t) => polar(r, t * turns + k * 1.257, t); add(p(i / 420), p((i + 1) / 420), [0, 0, 0], k < 5 ? 0.42 : 0.2, 0.0024, 0.5, FLOW); } }
    return new Float32Array(out);
  }

  const VERTEX = `#version 300 es
  layout(location=0) in vec2 corner; layout(location=1) in vec3 a; layout(location=2) in vec3 b; layout(location=3) in vec3 n; layout(location=4) in vec3 look; layout(location=5) in vec3 more;
  uniform mat3 turn[${GROUPS}], view; uniform vec4 put[${GROUPS}], glow[${GROUPS}];  // put: along the axis, size, how far it has come, how much sound moves it. glow: light, how blue, a ring of light running out (its radius), restless
  uniform vec4 spark[6]; uniform float wave[32]; uniform vec2 centre, size, span; uniform float unit, dpr, time, open, halo;
  out vec2 uv; out float light, heat, cold; flat out float long_;
  vec3 stand(vec3 p, int g, float sound) {
    if (more.z == 1.) return view * vec3(p.xy, mix(span.x, span.y, p.z));
    vec4 w = put[g]; float r = length(p.xy); p.z += w.w * sound * .3 * (1. - smoothstep(.5, 1.3, r));
    return view * (turn[g] * (p * w.y) + vec3(0., 0., w.x));
  }
  vec3 seen(vec3 v) { float near = 1. / (1. - v.z * mix(.3, .05, open)); return vec3(centre + vec2(v.x, v.y) * near * unit, near); }
  void main() {
    int g = int(more.y + .5); vec4 l = glow[g]; vec3 from = a, to = b; float r = length(mix(a.xy, b.xy, .5)), w = wave[int(clamp(r / 1.2 * 31., 0., 31.))], sound = (w - .24) * put[g].w;
    if (more.z == 2.) to = mix(from, to, .55 + 5. * abs(sound) * (.4 + fract(more.x * 7.)));
    vec3 p0 = stand(from, g, w - .24), p1 = stand(to, g, w - .24), p = seen(p0), q = seen(p1); vec2 way = q.xy - p.xy; float far = length(way); way = far > .01 ? way / far : vec2(1., 0.);
    float near = .5 * (p.z + q.z), wide = look.x * near * unit, least = .62 * dpr, thick = max(wide, least), dot_ = step(length(b - a), 1e-6), spread = halo * (1. - dot_) * (thick * 1.6 + 2.6 * dpr);
    vec2 at = mix(p.xy, q.xy, corner.x * .5 + .5) + way * corner.x * (dot_ > .5 ? thick : spread + .5) + vec2(-way.y, way.x) * corner.y * (thick + spread);
    uv = corner; long_ = max(halo, dot_); heat = look.z; cold = l.y;
    float come = put[g].z < 1. ? smoothstep(0., 1., clamp(put[g].z * 1.7 - more.x * .7, 0., 1.)) : 1., z = .5 * (p0.z + p1.z);
    light = look.y * min(1., wide / thick * 1.5) * (.74 + .26 * sin(time * (.6 + more.x * 2.4) + more.x * 40.)) * come * (1. + 1.6 * come * (1. - come));
    if (dot(n, n) > .1) light *= .34 + 1.05 * pow(1. - abs((view * turn[g] * n).z), 1.5);
    light *= mix(smoothstep(-1.5, .7, z), smoothstep(-3.6, 1.4, z) + .15, open);
    float ring = exp(-pow((r - l.z) * 9., 2.)) * step(.001, l.z), fire = l.w * step(.62, fract(more.x * 13. + time * (.35 + .5 * more.x)));
    light *= l.x * (1. + 2.4 * ring + 1.5 * fire + 2. * abs(sound)); heat += .35 * ring + .3 * fire + .12 * max(0., l.x - 1.);
    if (more.z == 1.) { float hit = 0.; for (int i = 0; i < 6; i++) { float d = (a.z - spark[i].x) * (spark[i].z > 0. ? 1. : -1.); hit += spark[i].y * (exp(-d * d * 5000.) + .5 * exp(d * 26.) * step(d, 0.)); } light *= 1. + 9. * hit; heat += hit; }
    if (halo > .5) light *= dot_ > .5 ? 0. : .17;
    gl_Position = vec4(at / size * 2. - 1., 0., 1.); gl_Position.y *= -1.;
  }`;
  const FRAGMENT = `#version 300 es
  precision highp float; in vec2 uv; in float light, heat, cold; flat in float long_; uniform vec3 low, mid, high, cool; uniform float solid, open; out vec4 colour;
  void main() {
    float shape = long_ > .5 ? pow(max(0., 1. - length(uv)), 2.2) : 1. - uv.y * uv.y, h = clamp(heat * .75 + light * mix(.26, .1, open), 0., mix(1., .74, open));
    vec3 tint = h < .55 ? mix(low, mid, h / .55) : mix(mid, high, (h - .55) / .45);
    tint = mix(tint, mix(cool, vec3(1.), h * .55), cold);
    vec3 lit = tint * mix(light * shape, 1.1 * (1. - exp(-1.15 * light * shape)), open);  // opened, what is lit up stays gold where its lines cross
    colour = vec4(lit, solid * max(lit.r, max(lit.g, lit.b)));  // as in holo.js: it adds to whatever is behind
  }`;

  function mount(canvas) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: true, premultipliedAlpha: true, powerPreference: "low-power", depth: false, stencil: false });
    if (!gl) return null;
    const program = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s));
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
    gl.useProgram(program);
    const u = new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) }), quad = gl.createBuffer(); let strokes = null, count = 0;
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.clearColor(0, 0, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, quad); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    return {
      load() {
        if (strokes) return;
        const data = build(); strokes = gl.createBuffer(); count = data.length / SIZE;
        gl.bindBuffer(gl.ARRAY_BUFFER, strokes); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
        for (let i = 0; i < 5; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 3, gl.FLOAT, false, SIZE * 4, i * 12); gl.vertexAttribDivisor(i + 1, 1); }
      },
      free() { gl.clear(gl.COLOR_BUFFER_BIT); if (strokes) gl.deleteBuffer(strokes); strokes = null; },
      draw(f) {
        gl.viewport(0, 0, canvas.width, canvas.height); gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniformMatrix3fv(u.turn, false, f.turn); gl.uniformMatrix3fv(u.view, false, f.view); for (const k of ["put", "glow", "spark"]) gl.uniform4fv(u[k], f[k]);
        gl.uniform1fv(u.wave, f.wave); gl.uniform2f(u.centre, ...f.centre); gl.uniform2f(u.size, canvas.width, canvas.height); gl.uniform2f(u.span, ...f.span);
        for (const k of ["unit", "dpr", "time", "open"]) gl.uniform1f(u[k], f[k]); gl.uniform1f(u.solid, f.solid ? 1 : 0);
        for (const k of ["low", "mid", "high", "cool"]) gl.uniform3f(u[k], ...f.tones[k].map((v) => v / 255));
        for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      },
    };
  }
  return { PARTS, WORKS, STEP, SIZE, DISCS, THREAD, GROUPS, at, along, build, mount };
})();
if (typeof module !== "undefined") module.exports = Insides;
else {
/* ---------------- on the page ---------------- */
const ABOUT_PARTS = { ears: "", words: "Turn sound into writing", judgement: "Decides who should answer", memory: "Your notes, and what you've told me", mind: "ChatGPT and Claude", eyes: "Shut until you ask", hands: "Do things for you", voice: "Says it aloud" };
const modelNamed = (m) => {  // "claude-opus-5-6": Claude Opus
  const [, maker, kind] = /^(claude|gpt)-(?:[\d.]+-?)?([a-z]+)?/.exec(m || "") || [];
  return maker ? `${maker === "gpt" ? "ChatGPT" : "Claude"}${kind ? ` ${kind[0].toUpperCase()}${kind.slice(1)}` : ""}` : by(m);
};
Object.defineProperties(Insides, Object.getOwnPropertyDescriptors({
  named: modelNamed,
  canvas: $("insides"), box: $("insides-names"), paint: undefined, open: 0, became: 0, time: 0, view: null,
  energy: {}, held: {}, flash: {}, ring: {}, angles: Insides.WORKS.map((w, i) => i * 0.7), said: {}, queue: [], sparks: [], last: "ears", quietSince: 0, routed: false, notes: null, looked: 0, step: "",
  get up() { return this.open > 0; },
  /* Whether he is to be open now. Whatever else has him, or the whole window, comes first, and he opens again after it. */
  get on() {
    return !!hud.stage.opened && !WALL && !hud.game && !hud.stage.sky && !hud.stage.guard && !hud.stage.show && !hud.away && !party.on && !inFilm() && !core.fell && !core.waits && !core.change && !core.enter && !core.charge && core.host !== "own" && !Council.on && !Council.up && !solid.globe() && !Place.up() && hud.state !== "offline" && this.paint !== null;
  },

  /* ---------------- what he is doing ---------------- */
  /* Something was done by this part: the light runs on to it. what: the words beside it from then on. */
  hit(part, what) {
    const waiting = this.queue.find((q) => q.part === part);
    if (waiting) { if (what) waiting.what = what; } else if (this.queue.length < 7) this.queue.push({ part, what });
  },
  /* Every event of the page passes here, after it has been dealt with (hud.js). */
  told(ev) {
    if (!hud.stage.opened) { if (this.queue.length) this.queue = []; return; }
    const heard = (text) => `“${text.length > 60 ? `${text.slice(0, 58).trimEnd()}…` : text}”`;
    switch (ev.event) {
      case "heard": for (const p of Insides.PARTS) if (!["ears", "words"].includes(p.key)) delete this.said[p.key]; this.routed = false; this.queue = []; this.hit("words", heard(ev.text)); break;
      case "state": if (ev.state === "transcribing") this.hit("words"); if (ev.state === "routing") this.hit("judgement"); if (ev.state === "error") this.said.mind = "Stopped. Check the last reply."; break;
      case "error": this.hit("mind", ev.said || "Stopped. Check the last reply."); break;
      case "route": if (["instant", "cache"].includes(ev.model)) break; this.routed = true; this.hit("judgement", `Gave it to ${modelNamed(ev.model)}`); this.hit("mind", modelNamed(ev.model)); break;
      case "recalled": this.hit("memory", "What I know about you"); break;
      case "reply":
        if (ev.model === "cache") { this.hit("judgement", "Knew the answer already"); this.hit("memory", "Answered that before"); }
        else if (ev.model === "instant" && !this.routed) this.hit("judgement", "Needed no model for that");
        else if (ev.model !== "instant") this.said.mind = `${modelNamed(ev.model)}, ${ev.seconds} s`;
        break;
      case "stage": {
        const o = hud.stage.opened, doing = this.doing(), view = hud.stage.view;
        if (JSON.stringify(o.notes) !== JSON.stringify(this.notes)) { this.notes = o.notes; if (o.notes) this.hit("memory", o.notes === "look" ? "Looking in your notes" : o.notes.length ? `Found “${o.notes[0]}”` : "Nothing in your notes"); }
        const last = hud.stage.task && hud.stage.task.steps.filter((s) => s.state !== "todo").at(-1), mark = last ? `${hud.stage.task.started} ${last.label}` : "";
        if (mark && mark !== this.step && (doing || Date.now() / 1000 - (hud.stage.task.ended || 0) < 3)) this.hit("hands", last.label);
        this.step = mark;
        if (view && view.n !== this.looked) this.hit("eyes", view.window ? `Looking at ${view.window}` : "Looking at your screen");
        this.looked = view ? view.n : 0;
      }
    }
  },
  doing() { const t = hud.stage.task; return t && t.state === "working" ? t.steps.find((s) => s.state === "doing") : null; },
  /* How hard each part is at work this moment, 0 to 1. */
  busy(him) {
    const step = this.doing(), looks = step && ["use_screen", "watch_screen", "shown_task"].includes(step.tool), st = hud.state;
    return {
      ears: micMode() === "open" && !him.aloud ? 0.7 + 0.5 * him.ear : 0, words: st === "transcribing" ? 1 : 0, judgement: st === "routing" ? 1 : 0, memory: this.notes === "look" ? 1 : 0,
      mind: st === "thinking" && (!step || looks) ? 1 : 0, eyes: looks ? 0.8 : 0, hands: step ? 1 : 0, voice: him.aloud ? 0.65 + 0.6 * him.voice : 0,
    };
  },
  words(key, busy) {
    if (key === "ears") return hud.muted.mic ? "Muted" : busy.ears ? Date.now() - hud.lastLoud < 700 ? "Hearing you" : "Listening" : { off: "Microphone off", wake: `Waiting for “Hey ${hud.mic.named ? here() : hud.name}”` }[hud.mic.mode] || "Open for a moment";
    if (key === "words" && busy.words) return "Making out what you said";
    if (key === "judgement" && busy.judgement) return "Choosing who should answer";
    if (key === "mind" && busy.mind) return `${hud.model ? modelNamed(hud.model) : "Thinking"}, ${Math.floor((Date.now() - hud.thinkingSince) / 1000)} s`;
    if (key === "voice") return hud.muted.voice ? "Muted, so I write it" : busy.voice ? "Speaking" : this.said.voice || ABOUT_PARTS.voice;
    return this.said[key] || ABOUT_PARTS[key];
  },

  /* ---------------- once a frame, from core.js, with what he hears and says ---------------- */
  frame(now, dt, him) {
    const on = this.on, quick = still.matches;
    if (!on && !this.open) return;
    if (this.paint === undefined) {
      this.paint = Insides.mount(this.canvas);
      this.canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.paint = undefined; this.lost = true; this.open = 0; }, { once: true });
      this.canvas.addEventListener("webglcontextrestored", () => { this.lost = false; }, { once: true });
    }
    if (!this.paint || this.lost) { this.open = this.became = 0; return this.shut(); }
    if (!this.open) { this.paint.load(); this.quietSince = now; this.queue = []; this.sparks = []; this.energy = {}; this.held = {}; this.notes = hud.stage.opened.notes; this.looked = hud.stage.view ? hud.stage.view.n : 0; }
    const hurry = core.fell || core.change || core.enter || party.on || hud.game || inFilm();
    this.open = quick ? +on : Math.min(1, Math.max(0, this.open + (on ? dt / 3 : -dt / (hurry ? 0.5 : 2))));
    if (document.body.classList.contains("opened") !== on) { document.body.classList.toggle("opened", on); threads(); }
    this.became = this.open > 0 ? 1 : 0;
    if (!this.open) return this.shut();
    if (!quick) this.time += dt;
    const ease = (from, to, speed) => quick ? to : from + (to - from) * (1 - Math.exp(-dt * speed)), part = hud.stage.opened && hud.stage.opened.part, busy = this.busy(him), k = this.open;

    /* the light that runs from the last part that worked to the next */
    if (this.queue.length && !this.sparks.some((s) => !s.there) && k > 0.9) {
      const next = this.queue.shift(), way = Math.abs(Insides.at[next.part] - Insides.at[this.last]);
      this.sparks.push({ from: Insides.at[this.last], to: Insides.at[next.part], gone: 0, takes: quick || !way ? 0.01 : 0.16 + 0.09 * way, ...next }); this.last = next.part;
    }
    for (const s of this.sparks) {
      s.gone += quick ? 1 : dt / s.takes;
      if (s.gone >= 1 && !s.there) { s.there = now; this.held[s.part] = now + 1100; this.flash[s.part] = 1; this.ring[s.part] = 0.05; if (s.what) this.said[s.part] = s.what; }
    }
    this.sparks = this.sparks.filter((s) => !s.there || now - s.there < 260).slice(-6);
    if (Object.values(busy).some(Boolean) || this.queue.length || this.sparks.length) this.quietSince = now;
    if (now - this.quietSince > 45000) this.said = {};  // it is over, and they say again what they are for

    const TIP = [0.05, 1.0], roll = ramp(k, 0, 0.62), lean = him.lean, sway = quick ? 0 : 1, view = Holo.turnOf(lean[0] + (TIP[0] + 0.035 * sway * Math.sin(this.time * 0.31) - lean[0]) * roll, lean[1] + (TIP[1] + 0.06 * sway * Math.sin(this.time * 0.23) - lean[1]) * roll, 0);
    const dpr = Math.min(devicePixelRatio || 1, 1.5), w = Math.round(innerWidth * dpr), h = Math.round(innerHeight * dpr), room = document.querySelector(".self").getBoundingClientRect(); this.big = (+document.documentElement.dataset.text || 100) / 100;
    if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; }
    const fits = Math.max(60, Math.min(room.width / 7.1, core.r * 1.4, (core.y - room.top - 58 * Math.min(1.3, this.big)) / 1.24, (document.querySelector(".state").getBoundingClientRect().top - core.y) / 1.06));  // clear of the words under him, and of the names over him
    this.fit = ease(this.fit || fits, fits, 5);
    const unit = core.r * him.scale + (this.fit * (1 + 0.012 * him.breath) - core.r * him.scale) * roll, out = (i) => ramp(k, 0.14 + 0.035 * Math.abs(i - 3.5), 0.86 + 0.035 * Math.abs(i - 3.5));
    const turn = [], put = [], glow = [], parts = Insides.PARTS;
    parts.forEach((p, i) => {
      const arrives = this.queue.some((q) => q.part === p.key) || this.sparks.some((s) => s.part === p.key && !s.there), to = part ? (part === p.key ? 1.1 : p.key === "voice" ? 0.3 * busy.voice : 0) : Math.max(arrives ? 0 : busy[p.key], now < (this.held[p.key] || 0) ? 0.85 : 0);
      this.energy[p.key] = ease(this.energy[p.key] || 0, to, to > (this.energy[p.key] || 0) ? 9 : 1.9); this.flash[p.key] = quick ? 0 : (this.flash[p.key] || 0) * Math.exp(-dt * 3.2);
      const r = this.ring[p.key] || 0; this.ring[p.key] = quick || r > 1.5 ? 0 : r ? r + dt * 1.5 : (this.energy[p.key] > 0.7 && !["ears", "voice"].includes(p.key) ? 0.05 : 0);  // while it works, rings of light run out through it
    });
    const lit = (key, i) => { const e = this.energy[key], calm = quick ? 0 : Math.sin(this.time * Math.PI * 2 / 5 - i * 0.55); return (part && part !== key ? 0.34 : 0.62) + 0.1 * calm + Math.min(1, unit / 190) * e + 0.7 * this.flash[key] + 0.35 * him.kick; };
    const sound = (key) => key === "ears" ? (busy.ears ? 1 : 0) : key === "voice" ? (busy.voice ? 1 : 0) : key === "words" ? 0.5 * Math.min(1, this.energy.ears + this.energy.words) : 0, blue = (key) => key === "ears" ? him.hears : key === "words" ? 0.5 * him.hears * this.energy.ears : 0;
    Holo.LAYERS.forEach((l, g) => {
      const i = Math.max(0, parts.findIndex((p) => p.discs.includes(l.name))), p = parts[i], o = out(i), off = l.name === "band-far" ? 0.14 : l.name === "fragments" ? -0.12 : 0;
      turn.push(...Holo.turnOf(l.x * (1 - o), l.y * (1 - o), core.turns[g])); put.push(l.z + (Insides.along(i) + off - l.z) * o, 1 + (p.size - 1) * o, 1, sound(p.key) * o);
      glow.push(1 + (lit(p.key, i) * (l.name === "rim" ? 1.5 : 1) - 1) * o, blue(p.key) * o, this.ring[p.key] * o, this.energy[p.key] * o);
    });
    Insides.WORKS.forEach((m, n) => {
      const i = Insides.at[m.part], p = parts[i], e = this.energy[m.part]; if (!quick) this.angles[n] += dt * (m.rest + (m.work - m.rest) * Math.min(1, e));
      const a = this.angles[n]; turn.push(...Holo.turnOf(m.axis === 0 ? a : 0, m.axis === 1 ? a : 0, m.axis === 2 ? a : 0)); put.push(Insides.along(i) * out(i), p.size, quick ? k : ramp(k, 0.3, 1), sound(m.part)); glow.push(lit(m.part, i), blue(m.part), this.ring[m.part], e);
    });
    turn.push(1, 0, 0, 0, 1, 0, 0, 0, 1); put.push(0, 1, quick ? k : ramp(k, 0.35, 1), 0); glow.push(0.55, 0, 0, 0);
    const far = Insides.along(parts.length - 1), ends = [(-far - 0.45) * out(0), (far + 0.3) * out(7)], place = (i) => (Insides.along(i) + far + 0.45) / (2 * far + 0.75);
    const spark = new Float32Array(24); this.sparks.forEach((s, n) => { const t = Math.min(1, s.gone), fade = s.there ? 1 - (now - s.there) / 260 : 1; spark.set([place(s.from) + (place(s.to) - place(s.from)) * t, Math.max(0, fade), s.to >= s.from ? 1 : -1, 0], n * 4); });
    const tones = core.host === "ultron" ? COLD : core.host === "friday" ? core.hers : core.host === "edith" ? core.ediths : core.tones;
    this.paint.draw({ turn, put, glow, spark, view, wave: him.wave, centre: [core.x * dpr, core.y * dpr], unit: unit * dpr, span: ends, dpr, time: this.time % 1000, open: roll, solid: MAC, tones: { low: tones[0], mid: tones[1], high: tones[2], cool: COOL } });
    this.label(view, unit, busy, part, k > 0.86 && on, room);
  },
  /* The names, each over its own part with a line down to it. */
  label(view, unit, busy, part, seen, room) {
    const box = this.box, parts = Insides.PARTS;
    if (!box.children.length) {
      box.innerHTML = `<svg aria-hidden="true">${parts.map(() => "<path/>").join("")}</svg>${parts.map((p) => `<button type="button" data-say="what ${/s$/.test(p.name) ? "do" : "does"} your ${p.key} do"><b>${p.name}</b><small></small></button>`).join("")}`;
      this.names = parts.map((p, i) => ({ line: box.firstChild.children[i], el: box.children[i + 1], small: box.children[i + 1].lastChild }));
    }
    box.classList.toggle("seen", seen); box.classList.toggle("tight", unit < 125 * this.big);
    const spot = (x, y, z) => { const [a, b, c] = [0, 1, 2].map((r) => view[r] * x + view[3 + r] * y + view[6 + r] * z), near = 1 / (1 - c * 0.05); return [core.x + a * near * unit, core.y + b * near * unit]; };
    const wide = Math.min(190, 0.86 * 0.86 * unit - 8);
    this.names.forEach((n, i) => {
      const p = parts[i], [x, y] = spot(0, -p.size * 0.98, Insides.along(i)), row = spot(0, 0, Insides.along(i))[1] - 1.1 * unit, text = this.words(p.key, busy), on = part ? part === p.key : this.energy[p.key] > 0.4, high = unit < 125 * this.big && i % 2 ? 26 * this.big : 0, top = Math.min(row, y - 14) - high;
      if (n.text !== text) n.small.textContent = n.text = text;
      n.el.classList.toggle("on", on); n.el.style.maxWidth = `${wide}px`; n.line.style.opacity = on ? 0.9 : 0.35;
      n.el.style.transform = `translate(${x.toFixed(1)}px, ${top.toFixed(1)}px) translate(-50%, -100%)`;
      n.line.setAttribute("d", `M${x.toFixed(1)} ${(top + 4).toFixed(1)}V${(y + 2).toFixed(1)}`);
    });
  },
  shut() { this.became = 0; if (this.canvas.width > 1) { this.paint?.free(); this.canvas.width = this.canvas.height = 1; } this.box.innerHTML = ""; this.names = null; this.fit = 0; if (document.body.classList.contains("opened")) { document.body.classList.remove("opened"); threads(); } },
}));
$("insides-names").addEventListener("click", (e) => { const b = e.target.closest("[data-say]"); if (b) say(b.dataset.say); });
}
