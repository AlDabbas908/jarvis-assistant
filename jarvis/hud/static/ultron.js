"use strict";
/* What comes for Jarvis when he is shut down, and stays when it is woken by name (jarvis/ultron.py): a cold blue thing, bigger than he is. It grows from its middle in
   broken shells of plates covered in writing, and stabs him with spears. It is drawn on his canvas by holo.js, and
   core.js (fall) says where it is and how far it has got. All corners, where he is all circles. */

const Ultron = (() => {
  const BODY = 0, THREAD = 1, HEART = 2, SIZE = 12;

  function build(seed = 11) {
    let s = seed;
    const rnd = () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const between = (a, b) => a + (b - a) * rnd(), out = [];
    const add = (a, b, wide, bright, kind, own = rnd()) => out.push(...a, wide, ...b, bright, own, kind, 0, 0);
    const way = () => { const z = between(-1, 1), a = rnd() * Math.PI * 2, r = Math.sqrt(1 - z * z); return [r * Math.cos(a), r * Math.sin(a), z]; };
    const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], unit = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
    /* inside: points tied to their nearest, like nerves */
    const points = Array.from({ length: 230 }, () => { const d = way(), r = 0.1 + 0.5 * Math.pow(rnd(), 0.8); return d.map((v) => v * r); });
    points.forEach((p, i) => {
      const near = points.map((q, k) => [(p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2, k]).sort((a, b) => a[0] - b[0]);
      for (let n = 1; n < 5; n++) if (near[n][1] > i || n > 2) add(p, points[near[n][1]], between(0.0016, 0.004), between(0.3, 0.95), BODY);
    });
    /* the shells: plates with crooked edges, rows of writing on them, and some standing proud */
    for (const [r0, count, wide, dim] of [[0.42, 14, 0.24, 0.9], [0.66, 24, 0.27, 0.85], [0.9, 40, 0.29, 0.8], [1.08, 34, 0.24, 0.6]]) for (let i = 0; i < count; i++) {
      const z = 1 - 2 * (i + 0.5) / count, a = i * 2.39996 + r0 * 9, flat = Math.sqrt(1 - z * z), n = [flat * Math.cos(a), flat * Math.sin(a), z];
      const side = unit(cross(n, Math.abs(n[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0])), up = cross(n, side), own = rnd(), lift = r0 * between(0.96, 1.07), tip = between(0, 6.28), sides = 3 + Math.floor(rnd() * 4), size = wide * between(0.65, 1.15);
      const on = (x, y, h = 0) => { const q = unit(n.map((v, k) => v * r0 + side[k] * x + up[k] * y)); return q.map((v) => v * (lift + h)); };
      const corner = Array.from({ length: sides }, (_, k) => { const t = tip + (k + between(-0.25, 0.25)) / sides * 6.28, l = size * between(0.7, 1.1); return [Math.cos(t) * l, Math.sin(t) * l]; });
      corner.forEach((c, k) => {
        const d = corner[(k + 1) % sides], cut = rnd() < 0.3 ? between(0.4, 0.8) : 1;
        for (let m = 0; m < 5; m++) { const u = m / 5 * cut, v = (m + 1) / 5 * cut, at = (q, f) => on(c[0] + (d[0] - c[0]) * q, c[1] + (d[1] - c[1]) * q, f); add(at(u, 0), at(v, 0), 0.0036, dim * 1.05, BODY, own); add(at(u, 0.03), at(v, 0.03), 0.0016, dim * 0.5, BODY, own); }
        if (rnd() < 0.5) add(on(...c), on(c[0], c[1], between(0.05, 0.28)), 0.004, dim, BODY, own);  // a thorn at the corner
      });
      const lean_ = tip + 0.5, step_ = 0.026;
      for (let y = -size * 0.62; y < size * 0.62; y += step_) for (let x = -Math.sqrt(size * size * 0.42 - y * y || 0) || 0, end = -x; x < end;) {
        const l = between(0.008, 0.045), c = Math.cos(lean_), d = Math.sin(lean_);
        if (rnd() < 0.62) add(on(x * c - y * d, x * d + y * c), on((x + l) * c - y * d, (x + l) * d + y * c), 0.0026, dim * between(0.2, 0.85), BODY, own);
        x += l + between(0.008, 0.03);
      }
    }
    for (let i = 0; i < 4; i++) add([0, 0, 0], [0, 0, 0], 0.1 + i * 0.14, 0.5 - i * 0.09, HEART);
    /* spears: strands that meet in a point, with crossbars. The ends are how far along; then where on him it goes in */
    for (let i = 0; i < 13; i++) {
      const own = (i * 0.618) % 1, angle = (i / 12 - 0.5) * 3.4 + between(-0.15, 0.15), deep = between(-0.55, 0.45), n = 26;
      for (let k = 0; k < 7; k++) for (let m = 0; m < n; m++) if (k === 3 || rnd() < 0.86) out.push(m / n, angle, deep, k === 3 ? 0.0065 : 0.0028, (m + 1) / n, (k - 3) / 3, i, k === 3 ? 1.1 : 0.62, own, THREAD, 0, 0);
      for (let m = 0; m < 16; m++) { const u = between(0.05, 0.9), v = between(-1, 0.4); out.push(u, angle, deep, 0.003, u + 0.02, v, i, 0.8, own, THREAD, between(0.4, 1), 0); }
    }
    return new Float32Array(out);
  }

  const VERTEX = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b; layout(location=3) in vec4 c;
  uniform vec3 foe; uniform float size, grow, hold, clock, time, reach, pixel, halo, light, voice; uniform mat3 turn;
  out vec2 uv; out float lit, heat; flat out float heart;
  float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
  vec2 shake(float n) { return vec2(hash(n), hash(n + 9.7)) - .5; }
  float thrust(float n, float seed) {  // out in a blink, held, half back, and in again
    float t = clock - 1.75 - seed * 1.9; if (t < 0.) return 0.;
    float x = mod(t, 1.15 + seed * .5);
    return (1. - hold) * smoothstep(0., .13, x) * (1. - .5 * smoothstep(.6, 1., x) * step(t, 3.));
  }
  vec3 along(float u, float angle, float deep, float off, float n, float out_) {
    vec2 f = normalize(foe.xy + 1e-4), side = vec2(-f.y, f.x), from = foe.xy + size * .8 * normalize(-f + side * angle * .75 + 1e-4);
    vec2 end = f * -deep + side * (angle * .16 + .5 * (fract(n * .382) - .5)), way = end - from, w = normalize(way), across = vec2(-w.y, w.x);
    vec2 p = from + way * u * out_ + across * off * (.05 + .06 * fract(n * .73)) * pow(max(0., 1. - u), .8) * (1. + .25 * sin(floor(u * 13.) * 2.1 + n));
    return vec3(p, .12);
  }
  void main() {
    float kind = c.y, seed = c.x, wide = a.w, now = 1.; vec3 p, q; heart = step(1.5, kind);
    if (kind == 1.) {
      float go = thrust(b.z, seed);
      p = along(a.x, a.y, a.z, b.y, b.z, go); q = along(b.x, a.y, a.z, b.y + c.z, b.z, go);
      now = step(.02, go) * (.65 + 1.5 * smoothstep(.75, 1., a.x) + 1.2 * pow(max(0., sin(a.x * 9. - time * 14. + seed * 40.)), 10.));
    } else {
      float jump = floor(time * 9. + seed * 5.), kick = step(.96, hash(seed * 91. + jump));  // now and then a piece snaps out of place
      vec3 off = vec3(shake(jump + seed * 70.), 0.) * kick * .3;
      float far = length(a.xyz), here = clamp(grow * 1.75 - far * .85 + seed * .1, 0., 1.);  // from the middle outwards
      float open = (.55 + .45 * here) * (1. + .035 * sin(time * 2.3 + seed * 6.)) + voice * (.05 + .11 * seed * sin(far * 7. - time * 13.));  // his voice drives the plates apart
      p = foe + turn * (a.xyz * open + off) * size; q = foe + turn * (b.xyz * open + off) * size;
      now = .7 + .5 * hash(seed * 17. + floor(time * 12.)) + kick * 1.3 + 1.6 * here * (1. - here) * 4.; now *= step(.001, here) * smoothstep(0., .3, here + heart);
      now *= smoothstep(-1.3, .9, (p.z - foe.z) / max(size, .01));
    }
    vec2 s = p.xy / (1. - p.z * .3), e = q.xy / (1. - q.z * .3), dir = e - s; float len = length(dir); dir = len > 1e-5 ? dir / len : vec2(1., 0.);
    float thick = heart > .5 ? wide * size : max(wide, pixel * .7), spread = halo * (1. - heart) * (.02 + wide * 2.5);
    vec2 at = mix(s, e, corner.x * .5 + .5) + dir * corner.x * (spread + thick) + vec2(-dir.y, dir.x) * corner.y * (thick + spread);
    gl_Position = vec4(at * vec2(1., -1.) / reach, 0., 1.);
    uv = corner; heat = clamp(b.w * .6 + now * .16, 0., 1.);
    lit = b.w * now * light * min(1., wide / thick * 1.3) * (halo > .5 ? (heart > .5 ? 0. : .16) : 1.);
  }`;
  const FRAGMENT = `#version 300 es
  precision highp float;
  in vec2 uv; in float lit, heat; flat in float heart; uniform float pixel, reach, halo, solid; out vec4 colour;
  void main() {
    float shape = heart > .5 ? pow(max(0., 1. - length(uv)), 2.4) : halo > .5 ? pow(max(0., 1. - abs(uv.y)), 2.2) * smoothstep(1., .5, abs(uv.x)) : 1. - uv.y * uv.y;
    vec3 low = vec3(.05, .2, .85), mid = vec3(.3, .62, 1.), high = vec3(.9, .97, 1.);
    vec3 tint = heat < .5 ? mix(low, mid, heat * 2.) : mix(mid, high, heat * 2. - 1.);
    float out_ = length(gl_FragCoord.xy * pixel / reach - 1.);
    vec3 shown = tint * lit * shape * (1. - smoothstep(.6, .97, out_));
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
    for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
    gl.bindVertexArray(null);
    return (f, reach, px, turn, solid) => {
      gl.useProgram(program); gl.bindVertexArray(set); gl.uniform1f(u.solid, solid ? 1 : 0);
      gl.uniform3f(u.foe, ...f.at); gl.uniformMatrix3fv(u.turn, false, turn);
      for (const k of ["size", "grow", "hold", "clock", "time", "light", "voice"]) gl.uniform1f(u[k], f[k] || 0);
      gl.uniform1f(u.reach, reach); gl.uniform1f(u.pixel, 2 * reach / px);
      for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      gl.bindVertexArray(null);
    };
  }
  return { build, mount };
})();
