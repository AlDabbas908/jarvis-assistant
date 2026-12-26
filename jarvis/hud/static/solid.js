"use strict";
/* Things in 3D, made of light: a jet engine that comes apart (jarvis/solids.py), and the globe he turns into (globe.js).
   Every shape becomes strokes, drawn all at once by the graphics card on one canvas the size of the window, so no light is ever
   cut off at an edge. Nothing is drawn, and no memory is held, while there is nothing to show. */

const Solid = (() => {
  const SIZE = 12;  // numbers a stroke: from, to, the way its surface faces, and light, width, turn
  const TAU = Math.PI * 2, norm = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
  const around = (a) => [0, 1, 2].filter((i) => i !== a);
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

  /* A smooth line through points, whatever they hold (Catmull-Rom). */
  function smooth(p, n) {
    const out = [];
    for (let i = 0; i < p.length - 1; i++) {
      const [a, b, c, d] = [p[i - 1] || p[i], p[i], p[i + 1], p[i + 2] || p[i + 1]];
      for (let k = 0; k < n; k++) { const t = k / n; out.push(b.map((v, j) => v + 0.5 * t * (c[j] - a[j] + t * (2 * a[j] - 5 * v + 4 * c[j] - d[j] + t * (3 * (v - c[j]) + d[j] - a[j]))))); }
    }
    out.push(p[p.length - 1]);
    return out;
  }
  const PLAIN = [0, 0, 0];
  const SHAPES = {
    lathe(s, add) {
      const [u, v] = around(s.a), N = 40, long = Math.max(...s.p.map((q) => q[0])) - Math.min(...s.p.map((q) => q[0])), wide = Math.max(...s.p.map((q) => q[1])), step = Math.max(long, wide) / 9;
      const line = s.smooth ? smooth(s.p, 6).map(([a, r]) => [a, Math.max(0, r)]) : s.p;
      const at = (a, r, i) => { const q = [...s.at]; q[s.a] += a; q[u] += r * Math.cos(i * TAU / N); q[v] += r * Math.sin(i * TAU / N); return q; };
      const faces = (da, dr, i) => { const n = [0, 0, 0]; n[s.a] = -dr; n[u] = da * Math.cos(i * TAU / N); n[v] = da * Math.sin(i * TAU / N); return norm(n); };
      const hoop = (a, r, da, dr, light, width) => { if (r > 0.004) for (let i = 0; i < N; i++) add(at(a, r, i), at(a, r, i + 1), faces(da, dr, i + 0.5), light, width); };
      let since = 1e9;
      line.forEach(([a, r], k) => {
        const [a0, r0] = line[k - 1] || line[k], [a1, r1] = line[k + 1] || line[k], end = !k || k === line.length - 1;
        if (!s.smooth || end || since >= step) { hoop(a, r, a1 - a0, r1 - r0, end || !s.smooth ? 0.8 : 0.42, end || !s.smooth ? 1.5 : 1); since = 0; }
        if (k === line.length - 1) return;
        const gone = Math.hypot(a1 - a, r1 - r); since += gone;
        const more = s.smooth ? 0 : Math.min(12, Math.floor(gone / step));
        for (let j = 1; j <= more; j++) { const t = j / (more + 1); hoop(a + (a1 - a) * t, r + (r1 - r) * t, a1 - a, r1 - r, 0.34, 1); }
        for (let i = 0; i < N; i += 2) if (Math.max(r, r1) > 0.03 || i % 10 === 0) add(at(a, r, i), at(a1, r1, i), faces(a1 - a, r1 - r, i), i % 10 ? 0.26 : 0.5, 1);
      });
    },
    ring(s, add) { SHAPES.lathe({ a: s.a, at: s.at, p: Array.from({ length: 9 }, (_, i) => [s.thick * Math.sin(i * TAU / 8), s.r + s.thick * Math.cos(i * TAU / 8)]) }, (a, b, n, l, w) => add(a, b, n, l * 0.8, w)); },
    ball(s, add) {
      const at = (la, lo) => { const c = Math.cos(la); return [c * Math.cos(lo), Math.sin(la), c * Math.sin(lo)]; }, put = (q) => q.map((v, i) => s.at[i] + v * s.size[i]), face = (q) => norm(q.map((v, i) => v / (s.size[i] || 1)));
      for (let r = -5; r <= 5; r++) for (let i = 0; i < 40; i++) { const la = r / 6 * Math.PI / 2, a = at(la, i * TAU / 40), b = at(la, (i + 1) * TAU / 40); add(put(a), put(b), face(a), r ? 0.36 : 0.6, 1); }
      for (let m = 0; m < 16; m++) for (let i = -9; i < 9; i++) { const a = at(i / 9 * Math.PI / 2, m * TAU / 16), b = at((i + 1) / 9 * Math.PI / 2, m * TAU / 16); add(put(a), put(b), face(a), 0.36, 1); }
    },
    tube(s, add) {
      const path = s.smooth ? smooth(s.p, Math.max(3, Math.min(9, Math.ceil(50 / s.p.length)))) : s.p, N = 12, last = path.length - 1;
      let side = null, before = null, gone = 1e9;
      path.forEach((q, k) => {
        const way = norm((path[k + 1] || q).map((v, i) => v - (path[k - 1] || q)[i]));
        let n = side || (Math.abs(way[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0]);
        const d = n[0] * way[0] + n[1] * way[1] + n[2] * way[2]; n = norm(n.map((v, i) => v - d * way[i])); side = n;
        const o = [way[1] * n[2] - way[2] * n[1], way[2] * n[0] - way[0] * n[2], way[0] * n[1] - way[1] * n[0]], r = s.r[0] + (s.r[1] - s.r[0]) * k / last;
        const out = (i) => n.map((v, j) => v * Math.cos(i * TAU / N) + o[j] * Math.sin(i * TAU / N)), rim = (i) => out(i).map((v, j) => q[j] + v * r);
        gone += before ? Math.hypot(...q.map((v, i) => v - before.q[i])) : 0;
        const ends = !k || k === last;
        if (ends || gone > r * 1.1 || !s.smooth) { for (let i = 0; i < N; i++) add(rim(i), rim(i + 1), ends ? PLAIN : out(i + 0.5), ends ? 0.6 : 0.42, 1); gone = 0; }
        if (before) for (let i = 0; i < N; i += 2) add(before.rim(i), rim(i), out(i), 0.62, 1.1);
        before = { q, rim };
      });
    },
    box(s, add) {
      const [a, b, c] = s.turn.map((d) => d * Math.PI / 180), spin = ([x, y, z]) => {
        [y, z] = [y * Math.cos(a) - z * Math.sin(a), y * Math.sin(a) + z * Math.cos(a)]; [x, z] = [x * Math.cos(b) + z * Math.sin(b), z * Math.cos(b) - x * Math.sin(b)];
        [x, y] = [x * Math.cos(c) - y * Math.sin(c), x * Math.sin(c) + y * Math.cos(c)]; return [x, y, z];
      };
      const put = (q) => spin(q.map((v, i) => v * s.size[i] / 2)).map((v, i) => v + s.at[i]), most = Math.max(...s.size);
      for (let i = 0; i < 3; i++) for (const p of [-1, 1]) for (const q of [-1, 1]) { const u = [0, 0, 0], w = around(i); u[w[0]] = p; u[w[1]] = q; const f = [...u], t = [...u]; f[i] = -1; t[i] = 1; add(put(f), put(t), PLAIN, 0.8, 1.4); }
      for (let i = 0; i < 3; i++) { const [u, v] = around(i); for (const p of [-1, 1]) for (const [run, over] of [[u, v], [v, u]]) { const n = Math.min(5, Math.floor(s.size[over] / most * 6)); for (let k = 1; k < n; k++) { const f = [0, 0, 0]; f[i] = p; f[over] = 2 * k / n - 1; const t = [...f]; f[run] = -1; t[run] = 1; const face = [0, 0, 0]; face[i] = p; add(put(f), put(t), PLAIN, 0.15, 1); } } }
    },
    blades(s, add) {
      const [u, v] = around(s.a), turn = s.twist * Math.PI / 180;
      for (let i = 0; i < s.n; i++) {
        const at = (k, side) => { const r = s.from + (s.to - s.from) * k, lean = turn * (0.35 + 0.65 * k), a = i * TAU / s.n + side * s.wide / 2 * Math.sin(lean) / Math.max(r, 0.05), q = [...s.at]; q[s.a] += side * s.wide / 2 * Math.cos(lean); q[u] += r * Math.cos(a); q[v] += r * Math.sin(a); return q; };
        for (let k = 0; k < 6; k++) { for (const side of [-1, 1]) add(at(k / 6, side), at((k + 1) / 6, side), PLAIN, 0.5 + k * 0.05, 1.1); if (k) add(at(k / 6, -1), at(k / 6, 1), PLAIN, 0.16, 1); }
        add(at(1, -1), at(1, 1), PLAIN, 0.85, 1.3);
      }
    },
    plate(s, add) {
      const [u, v] = around(s.a), at = ([a, b], side) => { const q = [...s.at]; q[s.a] += side * s.thick / 2; q[u] += a; q[v] += b; return q; };
      s.p.forEach((p, i) => { const next = s.p[(i + 1) % s.p.length]; for (const side of [-1, 1]) add(at(p, side), at(next, side), PLAIN, 0.75, 1.3); add(at(p, -1), at(p, 1), PLAIN, 0.55, 1); });
      const n = Math.min(9, Math.floor(s.thick / 0.1)); for (let k = 1; k < n; k++) s.p.forEach((p, i) => add(at(p, 2 * k / n - 1), at(s.p[(i + 1) % s.p.length], 2 * k / n - 1), PLAIN, 0.16, 1));
    },
    line(s, add) { for (let i = 1; i < s.p.length; i++) add(s.p[i - 1], s.p[i], PLAIN, 0.7, 1.2); },
    cloud(s, add) { for (let i = 0; i < s.n; i++) { let q; do q = [rnd() * 2 - 1, rnd() * 2 - 1, rnd() * 2 - 1]; while (Math.hypot(...q) > 1); q = q.map((v, k) => s.at[k] + v * s.size[k]); add(q, q, PLAIN, 0.3 + rnd() * 0.7, 1.4 + rnd() * 1.2); } },
  };
  /* All the strokes of a part, as numbers for the graphics card. */
  function strokes(shapes) {
    const out = [];
    for (const s of shapes) {
      const r = s.repeat, n = r ? r.n : 1;
      for (let i = 0; i < n; i++) {
        const a = r && r.around != null ? i * TAU / n : 0, [u, v] = around(r && r.around != null ? r.around : 0);
        const move = (q, by) => { const p = [...q]; if (a) { p[u] = q[u] * Math.cos(a) - q[v] * Math.sin(a); p[v] = q[u] * Math.sin(a) + q[v] * Math.cos(a); } if (by && r && r.by) r.by.forEach((d, k) => { p[k] += d * i; }); return p; };
        SHAPES[s.k](s, (from, to, face, light, width) => out.push(...move(from, true), ...move(to, true), ...move(face), light, width, rnd()));
      }
    }
    return new Float32Array(out);
  }

  /* A design of the workshop, as /api/design sends it (jarvis/workshop_solid.py, drawing): for each piece how it comes apart, and for each
     of its parts the strokes and the surface, as numbers for the graphics card. */
  function design(d) {
    const bytes = (s) => { const b = atob(s), out = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) out[i] = b.charCodeAt(i); return out.buffer; }, k = 1 / 32000;
    return d.pieces.map((p) => {
      const s = new Int16Array(bytes(p.lines)), rows = d.parts.map(() => []);
      for (let i = 0; i < s.length; i += 11) { const light = s[i + 9] * k; rows[s[i + 10]].push(s[i] * k, s[i + 1] * k, s[i + 2] * k, s[i + 3] * k, s[i + 4] * k, s[i + 5] * k, s[i + 6] * k, s[i + 7] * k, s[i + 8] * k, light, light > 0.5 ? 1.5 : 1, Math.random()); }
      const raw = new Int16Array(bytes(p.points)), points = new Float32Array(raw.length), tri = new Uint32Array(bytes(p.faces)), skins = d.parts.map(() => []);
      for (let i = 0; i < raw.length; i++) points[i] = raw[i] * k;
      for (let i = 0; i < tri.length; i += 4) skins[tri[i + 3]].push(tri[i], tri[i + 1], tri[i + 2]);
      return { name: p.name, apart: p.apart, points, paint: p.paint ? new Uint8Array(bytes(p.paint)) : null, parts: d.parts.map((part, i) => ({ name: part.name, tone: part.tone, lines: new Float32Array(rows[i]), faces: new Uint32Array(skins[i]) })) };
    });
  }

  /* turned about x, then y (what the mouse does), as the columns WebGL wants */
  const view = (yaw, pitch) => { const [c, s, d, e] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)]; return [c, e * s, -d * s, 0, d, e, s, -e * c, d * c]; };
  const turnAbout = (axis, a) => { const [u, v] = around(axis), m = [1, 0, 0, 0, 1, 0, 0, 0, 1], c = Math.cos(a), s = Math.sin(a); m[u * 3 + u] = c; m[u * 3 + v] = s; m[v * 3 + u] = -s; m[v * 3 + v] = c; return m; };
  const times = (m, v) => [0, 1, 2].map((i) => m[i] * v[0] + m[3 + i] * v[1] + m[6 + i] * v[2]);

  /* Where a part is at a moment: its turn, the point it turns about, how far it has gone and how swollen it is. */
  function posed(part, t) {
    const now = { turn: [1, 0, 0, 0, 1, 0, 0, 0, 1], about: [0, 0, 0], gone: [0, 0, 0], swell: 1 };
    for (const m of part.moves || []) {
      const wave = Math.sin((t * m.rate + (m.from || 0)) * TAU);
      if (m.k === "spin") { now.turn = turnAbout(m.a, t * m.rate * TAU); now.about = m.at; }
      else if (m.k === "swing") { now.turn = turnAbout(m.a, wave * m.far * Math.PI / 180); now.about = m.at; }
      else if (m.k === "slide") now.gone[m.a] += Math.cos((t * m.rate + (m.from || 0)) * TAU) * m.far;
      else { now.swell = 1 + m.far * Math.max(0, wave) ** 2; now.about = part.mid || now.about; }
    }
    return now;
  }

  const VERTEX = `#version 300 es
  layout(location=0) in vec2 corner; layout(location=1) in vec3 a; layout(location=2) in vec3 b; layout(location=3) in vec3 n; layout(location=4) in vec3 look;
  uniform mat3 turn, view; uniform vec3 about, gone, mid; uniform vec2 centre, size, from; uniform float swell, scale, reach, dpr, grown, time, ball, glow, march, deep, level;
  out vec2 uv; out float lit; flat out float round_;
  vec4 put(vec3 p) {
    vec3 v = view * ((about + turn * ((p - about) * swell) + gone - mid) * scale); float near = 4.2 / (4.2 - v.z);
    if (ball > .5) near = 1.;
    return vec4(centre + vec2(v.x, -v.y) * near * reach, v.z, near);
  }
  void main() {
    vec4 p = put(a), q = put(b); vec2 way = q.xy - p.xy; float far = length(way); way = far > .01 ? way / far : vec2(1., 0.);
    float k = clamp(grown * 1.75 - look.z * .75, 0., 1.); k = k * k * (3. - 2. * k);
    float wide = max(look.y * mix(1., p.w, .6), .9) * dpr * 2.6 + .5; vec2 at = mix(p.xy, q.xy, corner.x * .5 + .5) + way * corner.x * wide + vec2(-way.y, way.x) * corner.y * wide;
    if (k < 1.) { float spin = look.z * 40.; at = mix(from + vec2(cos(spin), sin(spin)) * reach * .16 * (1. - k), at, k) + vec2(way.y, -way.x) * sin(k * 3.1416) * reach * .12; }
    float z = .5 * (p.z + q.z), light = look.x;
    if (ball > .5) light *= smoothstep(-.02, .22, z / scale) + .05;
    else { light *= mix(.3, 1.15, smoothstep(-1.1, 1., z)); if (dot(n, n) > .1) light *= .3 + 1.05 * pow(1. - abs((view * turn * n).z), 1.6); }
    if (march > .5) { float d = fract(look.z - time * .3); light *= .55 + 2.2 * exp(-pow(min(d, 1. - d) * 14., 2.)); }
    if (deep > .5) { float up = level - .5 * (a.y + b.y); light *= step(0., up) * (1. + 2.6 * exp(-up * 22.) * step(level, 1.5)); }  // not there yet above the level it is built up to
    lit = light * glow * k * (1. + 1.6 * sin(k * 3.1416)); uv = vec2((corner.x * .5 + .5) * (far + 2. * wide) - wide, corner.y * wide); round_ = far;
    uv /= dpr * max(look.y * mix(1., p.w, .6), .9); round_ /= dpr * max(look.y * mix(1., p.w, .6), .9);
    gl_Position = vec4(at / size * 2. - 1., deep > .5 ? clamp(.9985 - .5 * mix(p.w, q.w, corner.x * .5 + .5), -1., 1.) : 0., 1.); gl_Position.y *= -1.;
  }`;
  const FRAGMENT = `#version 300 es
  precision highp float; in vec2 uv; in float lit; flat in float round_; uniform vec3 body, bright; uniform vec2 centre, size; uniform float solid, lens, reach; out vec4 colour;
  void main() {
    float d = length(vec2(uv.x - clamp(uv.x, 0., round_), uv.y)), core = smoothstep(1., .25, d), soft = exp(-d * d * .9) * .28;
    vec3 shown = mix(body, bright, clamp(core * lit * .75, 0., 1.)) * (core + soft) * lit * (round_ > .02 ? step(0., uv.x) * step(uv.x, round_) : 1.);  // square ends, or every joint would be a bead
    if (lens > .5) shown *= 1. - smoothstep(.94, 1.16, length(vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) - centre) / reach);  // here and not for each stroke, as near by one coast is longer than the globe is wide
    colour = vec4(shown, solid * max(shown.r, max(shown.g, shown.b)));  // as in holo.js: it adds to whatever is behind
  }`;
  /* Surfaces, for what is solid (workshop.js): dark glass that catches the light at its edges and hides what is behind it. */
  const SKIN = `#version 300 es
  layout(location=0) in vec3 a; layout(location=1) in vec3 n; layout(location=2) in vec4 paint;
  uniform mat3 turn, view; uniform vec3 gone, mid; uniform vec2 centre, size; uniform float scale, reach;
  out vec3 way; out float up; out vec4 own;
  void main() {
    vec3 v = view * ((turn * a + gone - mid) * scale); float near = 4.2 / (4.2 - v.z);
    way = view * n; up = a.y; own = paint; vec2 at = centre + vec2(v.x, -v.y) * near * reach;
    gl_Position = vec4(at / size * 2. - 1., clamp(1. - .5 * near, -1., 1.), 1.); gl_Position.y *= -1.;
  }`;
  const GLASS = `#version 300 es
  precision highp float; in vec3 way; in float up; in vec4 own; uniform vec3 body, bright; uniform float solid, glow, level; out vec4 colour;
  void main() {
    if (up > level) discard;
    vec3 n = normalize(way); float rim = pow(1. - abs(n.z), 2.6), lamp = max(0., dot(n, normalize(vec3(-.45, .75, .5)))), fresh = level < 1.5 ? exp(-(level - up) * 14.) : 0.;
    vec3 shown = (body * (.05 + .26 * lamp + .42 * rim) + bright * (.09 * pow(lamp, 6.) + .55 * fresh)) * glow;
    shown = mix(shown, (own.rgb * (.42 + .62 * lamp) + body * (.03 + .4 * rim) + bright * .55 * fresh) * min(1., glow * 1.5), own.a);  // something scanned has its own colours (scan.py)
    colour = vec4(shown, solid * max(shown.r, max(shown.g, shown.b)));
  }`;
  function mount(canvas) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: true, premultipliedAlpha: true, powerPreference: "low-power", depth: true, stencil: false });
    if (!gl) return null;
    const linked = (...texts) => {
      const program = gl.createProgram();
      texts.forEach((text, i) => {
        const s = gl.createShader(i ? gl.FRAGMENT_SHADER : gl.VERTEX_SHADER); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s));
      });
      gl.linkProgram(program);
      return gl.getProgramParameter(program, gl.LINK_STATUS) ? [program, new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) })] : [null, null];
    };
    const [program, u] = linked(VERTEX, FRAGMENT); let skin, w;
    if (!program) return null;
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.clearColor(0, 0, 0, 0); gl.vertexAttrib4f(2, 0, 0, 0, 0);  // no colour of its own, unless a surface has them
    return {
      load(data) {
        const set = gl.createVertexArray(), buffer = gl.createBuffer();
        gl.bindVertexArray(set);
        gl.bindBuffer(gl.ARRAY_BUFFER, quad); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
        for (let i = 0; i < 4; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 3, gl.FLOAT, false, SIZE * 4, i * 12); gl.vertexAttribDivisor(i + 1, 1); }
        gl.bindVertexArray(null);
        return { set, buffer, count: data.length / SIZE };
      },
      /* A surface: its points (where, which way it faces, as 16-bit numbers), its triangles, and the colour of each point if it has its own. */
      surface(points, faces, paint) {
        const set = gl.createVertexArray(), buffer = gl.createBuffer(), index = gl.createBuffer();
        gl.bindVertexArray(set); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, points, gl.STATIC_DRAW);
        for (let i = 0; i < 2; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 24, i * 12); }
        const own = paint ? gl.createBuffer() : null;
        if (own) { gl.bindBuffer(gl.ARRAY_BUFFER, own); gl.bufferData(gl.ARRAY_BUFFER, paint, gl.STATIC_DRAW); gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, 4, 0); }
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, index); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, faces, gl.STATIC_DRAW); gl.bindVertexArray(null);
        return { set, buffer, index, own, count: faces.length };
      },
      free(mesh) { if (mesh) { gl.deleteVertexArray(mesh.set); gl.deleteBuffer(mesh.buffer); if (mesh.index) gl.deleteBuffer(mesh.index); if (mesh.own) gl.deleteBuffer(mesh.own); } },
      clear() { gl.viewport(0, 0, canvas.width, canvas.height); gl.clear(gl.COLOR_BUFFER_BIT); },
      /* f: what holds for all of it. each: { mesh, body, bright, glow } and, for a part, how it is posed. */
      draw(f, each) {
        gl.viewport(0, 0, canvas.width, canvas.height); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        const skins = each.filter((p) => p.skin && p.skin.count && p.glow > 0.004);
        if (skins.length) {
          if (skin === undefined) [skin, w] = linked(SKIN, GLASS);
          gl.enable(gl.DEPTH_TEST);
          if (skin) for (const seen of [false, true]) {  // what is in front first, so that only that is lit
            gl.useProgram(skin); gl.colorMask(seen, seen, seen, seen); gl.depthMask(!seen); gl.depthFunc(gl.LEQUAL);
            gl.uniform2f(w.size, canvas.width, canvas.height); gl.uniform1f(w.solid, f.solid ? 1 : 0); gl.uniform2f(w.centre, ...f.centre); gl.uniform1f(w.reach, f.reach); gl.uniformMatrix3fv(w.view, false, f.view); gl.uniform1f(w.scale, f.scale); gl.uniform3f(w.mid, ...f.mid);
            for (const p of skins) {
              gl.uniformMatrix3fv(w.turn, false, p.turn || [1, 0, 0, 0, 1, 0, 0, 0, 1]); gl.uniform3f(w.gone, ...(p.gone || PLAIN)); gl.uniform1f(w.glow, p.glow * (f.skin ?? 1)); gl.uniform1f(w.level, p.level ?? 9);
              gl.uniform3f(w.body, ...p.body.map((v) => v / 255)); gl.uniform3f(w.bright, ...p.bright.map((v) => v / 255));
              gl.bindVertexArray(p.skin.set); gl.drawElements(gl.TRIANGLES, p.skin.count, gl.UNSIGNED_INT, 0);
            }
          }
          gl.depthMask(false);
        }
        gl.useProgram(program); gl.uniform1f(u.deep, skins.length || f.deep ? 1 : 0);
        gl.uniform2f(u.size, canvas.width, canvas.height); gl.uniform1f(u.dpr, f.dpr); gl.uniform1f(u.solid, f.solid ? 1 : 0); gl.uniform1f(u.time, f.time % 1000);
        gl.uniform2f(u.centre, ...f.centre); gl.uniform2f(u.from, ...f.from); gl.uniform1f(u.reach, f.reach); gl.uniform1f(u.grown, f.grown); gl.uniform1f(u.ball, f.ball ? 1 : 0);
        for (const hidden of skins.length ? [false, true] : [false]) for (const p of each) {
          if (skins.length) gl.depthFunc(hidden ? gl.GREATER : gl.LEQUAL);  // what is behind a surface is only just there
          if (!p.mesh || !p.mesh.count || p.glow <= 0.004) continue;
          gl.uniformMatrix3fv(u.view, false, p.view || f.view); gl.uniformMatrix3fv(u.turn, false, p.turn || [1, 0, 0, 0, 1, 0, 0, 0, 1]); gl.uniform1f(u.scale, p.scale ?? f.scale); gl.uniform3f(u.mid, ...(f.mid || PLAIN));
          gl.uniform3f(u.about, ...(p.about || PLAIN)); gl.uniform3f(u.gone, ...(p.gone || PLAIN)); gl.uniform1f(u.swell, p.swell || 1); gl.uniform1f(u.glow, p.glow * (hidden ? p.behind ?? 0.1 : 1)); gl.uniform1f(u.level, p.level ?? 9); gl.uniform1f(u.march, p.march ? 1 : 0); gl.uniform1f(u.lens, p.lens ? 1 : 0);
          gl.uniform3f(u.body, ...p.body.map((v) => v / 255)); gl.uniform3f(u.bright, ...p.bright.map((v) => v / 255));
          gl.bindVertexArray(p.mesh.set); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, p.mesh.count);
        }
        gl.bindVertexArray(null); gl.disable(gl.DEPTH_TEST); gl.depthMask(true);
      },
    };
  }
  return { SIZE, SHAPES, strokes, design, posed, view, times, mount };
})();
if (typeof module !== "undefined") module.exports = Solid;
else {
/* ---------------- on the page ---------------- */
const IN_LIGHT = { gold: [[255, 164, 44], [255, 236, 190]], hot: [[255, 104, 30], [255, 214, 160]], cool: [[84, 176, 246], [220, 242, 255]], pale: [[214, 190, 150], [255, 250, 240]] };
const LOOKS = { front: [0, 0.12], back: [Math.PI, 0.12], side: [Math.PI / 2, 0.1], "from left": [Math.PI / 2, 0.1], "from right": [-Math.PI / 2, 0.1], top: [0, 1.5], bottom: [0, -1.5], corner: [-0.55, 0.32] };
/* A card with a `model` (jarvis/solid_shapes.py makes them) is drawn here. Anything else in 3D is a scene with a file of its own,
   as globe.js is: `solid.scenes.<card kind> = { arrive(card), show(card, fresh), told(what), drag(dx, dy), closer(k), frame(solid,
   all, dt, ease, him), forget(paint) }`. It loads its strokes with solid.paint.load() and draws them all with one solid.paint.draw().
   With `him: true` the scene stands where he does and he becomes it; otherwise solid.place3d() says where its panel is. */
window.solid = {
  scenes: {}, scene: null,
  canvas: $("solid"), paint: undefined, card: null, kind: "", grown: 0, going: false, became: 0, time: 0, done: 0,
  yaw: -0.55, pitch: 0.32, to: null, push: 0, tilt: 0, spin: true, held: false, zoom: 1, wantZoom: 1, apart: 0, parts: [], names: [], on: null,
  up() { return !!this.kind; }, globe() { return !!this.scene && !!this.scene.him && !this.going; },
  /* What the display shows now. Called before the panels are drawn, as it changes how they stand. */
  stage(s) {
    const c = !inFilm() && s.panels.includes("card") && s.card && (s.card.kind === "model" || this.scenes[s.card.kind]) ? s.card : null, him = !!c && !!(this.scenes[c.kind] || {}).him;
    document.body.classList.toggle("in3d", !!c && !him); document.body.classList.toggle("globed", him);
    if (!c) { this.going = this.up(); return; }
    const fresh = this.going || !this.card || this.card.key !== c.key;
    if (this.paint === undefined) { this.paint = Solid.mount(this.canvas); this.canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.forget(false); this.paint = undefined; this.card = null; }, { once: true });
      this.canvas.addEventListener("webglcontextrestored", () => { this.paint = undefined; this.card = null; this.stage(hud.stage); }, { once: true }); }
    if (!this.paint) return;
    if (fresh) {
      this.forget(true); this.kind = c.kind; this.scene = this.scenes[c.kind] || null; this.grown = still.matches ? 1 : 0; this.done = (c.order || { n: 0 }).n; this.push = this.tilt = 0; this.to = null; this.spin = true; this.held = this.whirl = false;
      if (c.kind === "model") { [this.yaw, this.pitch] = LOOKS.corner; this.zoom = this.wantZoom = 1; this.apart = 0; this.parts = c.model.parts.map((p) => ({ ...p, mesh: this.paint.load(Solid.strokes(p.shapes)), glow: 1 })); }
      else this.scene.arrive(c);
    }
    if (fresh) this.thrown = c.pose || null;  // from the iPad (jarvis/holo_table.py): it comes up from below, held as it was there
    if (fresh && c.pose && !this.scene) { this.yaw = c.pose.yaw; this.pitch = c.pose.pitch; this.apart = c.apart ? 1 : 0; this.spin = false; }
    this.going = false; this.card = c;
    if (this.scene) this.scene.show(c, fresh);
    const o = c.order || { n: 0 };
    if (o.n !== this.done) { this.done = o.n; this.told(o.do); }
  },
  told(what) {
    const turn = { left: [-0.9, 0], right: [0.9, 0], up: [0, -0.5], down: [0, 0.5] }[what];
    if (this.scene) return this.scene.told(what);
    if (what === "stop") { this.spin = false; this.push = 0; this.to = null; }
    else if (what === "spin") { this.spin = this.whirl = true; this.to = null; }
    else if (what === "bigger" || what === "smaller") this.wantZoom = Math.min(3, Math.max(0.5, this.wantZoom * (what === "bigger" ? 1.4 : 1 / 1.4)));
    else if (turn) { const [y, p] = this.to || [this.yaw, this.pitch]; this.to = [y + turn[0], Math.max(-1.5, Math.min(1.5, p + turn[1]))]; this.spin = false; }
    else if (LOOKS[what]) { const [y, p] = LOOKS[what]; this.to = [y + Math.round((this.yaw - y) / (Math.PI * 2)) * Math.PI * 2, p]; this.spin = what === "corner"; if (what === "corner") this.wantZoom = 1; }
  },
  forget(kept) {
    if (this.paint) { for (const p of this.parts) this.paint.free(p.mesh); if (this.scene) this.scene.forget(this.paint); }
    this.parts = []; this.kind = ""; this.scene = null; this.box = null; this.became = 0;
    if (!kept && this.paint) { this.paint.clear(); this.canvas.width = this.canvas.height = 1; }
  },
  /* By the mouse, on whatever holds it: the panel of a model, or the globe where he usually is. */
  hold(e) {
    if (!this.up() || this.going || e.button) return;
    let [x, y, moved, at] = [e.clientX, e.clientY, 0, performance.now()];
    const el = e.currentTarget, move = (ev) => {
      const dx = ev.clientX - x, dy = ev.clientY - y, now = performance.now(), dt = Math.max(8, now - at) / 1000;
      moved += Math.abs(dx) + Math.abs(dy); [x, y, at] = [ev.clientX, ev.clientY, now];
      if (moved < 5) return;
      this.held = this.dragged = true; this.to = null;
      if (this.scene) this.scene.drag(dx, dy); else { this.yaw += dx * 0.008; this.pitch = Math.max(-1.5, Math.min(1.5, this.pitch + dy * 0.008)); this.push = this.push * 0.6 + 0.4 * dx * 0.008 / dt; }
    }, end = () => { if (performance.now() - at > 90) this.push = 0; this.held = false; this.let = performance.now(); el.removeEventListener("pointermove", move); setTimeout(() => { this.dragged = false; }); };
    this.push = 0; el.setPointerCapture?.(e.pointerId);
    el.addEventListener("pointermove", move); el.addEventListener("pointerup", end, { once: true }); el.addEventListener("pointercancel", end, { once: true });
  },
  wheel(e) {
    if (!this.up() || this.going) return;
    e.preventDefault();
    const k = Math.exp(-e.deltaY * 0.0012);
    if (this.scene) this.scene.closer(k); else this.wantZoom = Math.min(3, Math.max(0.5, this.wantZoom * k));
  },
  /* Where the panel's room for it is: its middle, how wide and how tall. It stays put while the panel leaves. */
  place3d() {
    const el = this.going ? null : document.querySelector(".solid-hold");
    if (el) { const b = place(el); this.box = [b.left + b.width / 2, b.top + b.height / 2, b.width, b.height]; }
    return this.box;
  },
  /* Once a frame, from core.js, with what he hears and says. */
  frame(now, dt, him) {
    if (!this.up() || !this.paint) return;
    const quick = still.matches, ease = (from, to, speed) => quick ? to : from + (to - from) * (1 - Math.exp(-dt * speed));
    this.grown = Math.max(0, Math.min(1, this.grown + (this.going ? -dt / 0.6 : dt / 1.7)));
    if (quick) this.grown = this.going ? 0 : 1;
    if (this.going && !this.grown) { this.forget(false); this.card = null; return; }
    if (!quick) this.time += dt;
    const dpr = Math.min(devicePixelRatio || 1, 1.5), w = Math.round(innerWidth * dpr), h = Math.round(innerHeight * dpr);
    if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; }
    const all = { dpr, solid: MAC, time: this.time, grown: this.grown, from: this.thrown ? [w / 2, h * 1.15] : [core.x * dpr, core.y * dpr] };
    this.became = ease(this.became, this.globe() ? 1 : 0, this.going ? 7 : 3.4); if (this.became > 0.985 && this.globe()) this.became = 1;
    if (this.scene) return this.scene.frame(this, all, dt, ease, him);
    /* the thing itself */
    if (!this.place3d()) return;
    const c = this.card, [x, y, wide, tall] = this.box, m = c.model, want = c.apart ? 1 : 0;
    this.apart = Math.abs(this.apart - want) < 0.002 ? want : ease(this.apart, want, 2.6); this.zoom = ease(this.zoom, this.wantZoom, 6);
    if (this.to) { this.yaw = ease(this.yaw, this.to[0], 5); this.pitch = ease(this.pitch, this.to[1], 5); }
    else if (!this.held && c.apart && this.spin && !this.whirl && !quick) {  // end on, the parts would be behind each other: it only sways
      if (now - (this.let || 0) > 2500) { const y = LOOKS.corner[0] + 0.45 * Math.sin(this.time * 0.4); this.yaw = ease(this.yaw, y + Math.round((this.yaw - y) / (Math.PI * 2)) * Math.PI * 2, 1.3); this.push = 0; }
    } else if (!this.held) { this.yaw += (this.push + (this.spin && !quick && now - (this.let || 0) > 2500 ? 0.22 : 0)) * dt; this.push *= Math.exp(-dt * 2.4); }
    const mix = (a, b) => a + (b - a) * this.apart, mid = m.mid.map((v, i) => mix(v, m.loose.mid[i])), scale = this.zoom / mix(m.size, m.loose.size);
    const f = { ...all, centre: [x * dpr, y * dpr], reach: Math.min(tall * 0.53, wide * 0.38) * dpr, view: Solid.view(this.yaw, this.pitch), scale, mid };
    const spots = [];
    this.paint.draw(f, this.parts.map((p, i) => {
      const pose = Solid.posed(p, this.time), gone = pose.gone.map((v, k) => v + p.apart[k] * this.apart), lit = !c.part || c.part === p.name;
      p.glow = ease(p.glow, lit ? c.part ? 1.35 : 1 : 0.2, 5);
      const v = Solid.times(f.view, p.mid.map((q, k) => (q + p.apart[k] * this.apart - mid[k]) * scale)), near = 4.2 / (4.2 - v[2]);
      spots.push([x + v[0] * near * f.reach / dpr, y - v[1] * near * f.reach / dpr]);
      const [body, bright] = p.tone === "gold" ? [core.tones[1], core.tones[2]] : IN_LIGHT[p.tone];
      return { ...pose, gone, mesh: p.mesh, body, bright, glow: p.glow * 0.62 * (1 + 0.12 * him.voice) };
    }));
    this.label(spots, dt, ease);
  },
  /* The names stand in two columns either side, each on the side its part is on, with a line to it. They don't change sides for a trifle. */
  label(spots, dt, ease) {
    const box = document.querySelector(".solid-names"); if (!box) return;
    const c = this.card, [x, y, wide, tall] = this.box, mark = `${c.key} ${this.parts.length}`;
    if (box.dataset.of !== mark) {
      box.dataset.of = mark;
      box.innerHTML = `<svg aria-hidden="true">${this.parts.map(() => "<path/>").join("")}</svg>` + this.parts.map((p) => `<button type="button" data-say="what does the ${esc(p.name.toLowerCase())} do"><b>${esc(p.name)}</b><small>${esc(p.does)}</small></button>`).join("");
      this.names = this.parts.map((p, i) => ({ el: box.children[i + 1], line: box.firstChild.children[i], side: null, y: null, x: null }));
      for (const n of this.names) { n.w = n.el.offsetWidth; n.h = n.el.offsetHeight; }
    }
    const seen = this.grown > 0.75 && !this.going ? 1 : 0, half = wide / 2, most = Math.max(1, Math.floor((tall - 10) / 54));
    this.names.forEach((n, i) => { const dx = spots[i][0] - x; if (n.side == null || Math.abs(dx) > wide * 0.05) n.side = dx < 0 ? -1 : 1; });
    for (const side of [-1, 1]) {  // no more on one side than fit
      const mine = this.names.filter((n) => n.side === side), extra = mine.length - Math.max(most, Math.ceil(this.names.length / 2));
      if (extra > 0) mine.sort((a, b) => Math.abs(spots[this.names.indexOf(a)][0] - x) - Math.abs(spots[this.names.indexOf(b)][0] - x)).slice(0, extra).forEach((n) => { n.side = -side; });
    }
    for (const side of [-1, 1]) {
      const mine = this.names.map((n, i) => [n, spots[i]]).filter(([n]) => n.side === side).sort((a, b) => a[1][1] - b[1][1]), gap = Math.min(tall / Math.max(1, mine.length), 96);
      let foot = -1e9;
      const ys = mine.map(([n, s]) => (foot = Math.max(foot + gap, Math.min(y + tall / 2 - 26, Math.max(y - tall / 2 + 26, s[1])))));
      const over = ys.length ? (ys[0] + ys[ys.length - 1]) / 2 - y : 0;  // the column stands in the middle
      mine.forEach(([n, s], i) => {
        const toY = ys[i] - over, toX = side < 0 ? 0 : wide - n.w;
        n.y = n.y == null ? toY : ease(n.y, toY, 5); n.x = n.x == null ? toX : ease(n.x, toX, 5);
        const at = this.names.indexOf(n), dim = c.part && c.part !== this.parts[at].name, left = x - half, top = y - tall / 2;
        n.el.style.transform = `translate(${n.x}px, ${n.y - top - n.h / 2}px)`; const passing = 1 - 0.85 * Math.min(1, Math.hypot(toY - n.y, toX - n.x) / 40);  // names on their way pass over each other
        n.el.style.opacity = seen * passing * (dim ? 0.35 : 1); n.el.classList.toggle("on", c.part === this.parts[at].name);
        const px = s[0] - left, py = s[1] - top, ex = n.x + (n.x + n.w / 2 < half ? n.w + 8 : -8), ey = n.y - top;
        n.line.setAttribute("d", `M${ex.toFixed(1)} ${ey.toFixed(1)}L${(ex + (px - ex) * 0.3).toFixed(1)} ${ey.toFixed(1)}L${px.toFixed(1)} ${py.toFixed(1)}`); n.line.style.opacity = seen * passing * (dim ? 0.1 : c.part ? 0.9 : 0.4);
      });
    }
  },
  html() { return '<div class="solid-hold" tabindex="0" role="group" aria-label="In 3D: the arrow keys turn it, plus and minus zoom"></div><div class="solid-names"></div>'; },
  after(body) {
    const el = body.querySelector(".solid-hold");
    if (el.held) return;
    el.held = true;
    el.addEventListener("pointerdown", (e) => this.hold(e)); el.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
    el.addEventListener("dblclick", () => (this.told("corner")));
  },
};
}
