"use strict";
/* Friday (jarvis/friday.py): ribbons of silk-thin light that run in one endless knot round an open middle. Where Jarvis is
   circles and Ultron is corners, she is all curves: the light runs along the threads, and her voice goes through them as
   a ripple. She is drawn on his canvas by holo.js, and core.js says where she is and how far she has got. */

const Friday = (() => {
  const THREAD = 0, MOTE = 1, HEART = 2, IRIS = 3, SIZE = 8;

  function build(seed = 5) {
    let s = seed;
    const rnd = () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const between = (a, b) => a + (b - a) * rnd(), out = [];
    /* where along the knot it begins and ends, where across the ribbon (-1 to 1), which ribbon; its own number, light, width, kind */
    const ribbon = (which, threads, pieces, light, wide, gaps) => {
      for (let i = 0; i < threads; i++) {
        const v = threads < 2 ? 0 : i / (threads - 1) * 2 - 1, own = rnd(), edge = Math.abs(v) > 0.93 ? 1.9 : 1, b = light * between(0.35, 1) * edge;
        const from = rnd(), shown = 1 - gaps * rnd();  // the finer threads don't go all the way round
        for (let k = 0; k < pieces; k++) {
          const u = k / pieces, f = ((u - from) % 1 + 1) % 1 / shown;
          if (f < 1) out.push(u, (k + 1) / pieces, v, which, own, b * (gaps ? Math.min(1, 8 * f, 8 * (1 - f)) : 1), wide * edge ** 0.5, THREAD);
        }
      }
    };
    ribbon(0, 40, 240, 0.62, 0.0021, 0.55);
    ribbon(1, 15, 220, 0.5, 0.0018, 0.8);
    ribbon(2, 9, 170, 0.75, 0.0019, 0.5);
    for (let i = 0; i < 240; i++) out.push(rnd(), 0, between(-2.4, 2.4), Math.floor(rnd() * 3), rnd(), between(0.3, 1), between(0.0035, 0.0075), MOTE);
    for (let i = 0; i < 3; i++) out.push(0, 0, 0, 0, i / 3, [0.62, 0.3, 0.15][i], [0.09, 0.32, 0.95][i], HEART);
    for (let i = 0; i < 90; i++) out.push(i / 90, (i + 0.72) / 90, 0, 0, rnd(), 0.8, 0.0026, IRIS);
    return new Float32Array(out);
  }

  const VERTEX = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b;
  uniform vec3 at, focus; uniform float size, grow, fray, time, flow, reach, pixel, halo, light, voice, restless, hear; uniform float wave[32]; uniform mat3 turn;
  out vec2 uv; out float lit, heat, chill; flat out float round_;
  const float TAU = 6.28318530718;
  vec2 shake(float n) { return fract(sin(vec2(n, n + 9.7) * 127.1) * 43758.5453) - .5; }
  float loud(float far) { return wave[int(clamp(far * 24., 0., 31.))]; }
  vec3 knot(float u, float v, float which, float seed) {  // a point on a ribbon: it winds round a ring as it goes round the middle
    float t = u * TAU, twice, wind, ring, tube, across;
    if (which < .5) { twice = 2. * t; wind = 3. * t; ring = .6; tube = .3; across = .62; }
    else if (which < 1.5) { twice = 3. * t + 1.; wind = 2. * t + 2.; ring = .74; tube = .26; across = .5; }
    else { twice = t; wind = 4. * t + .6; ring = .43; tube = .15; across = .8; }
    float slow = flow * (which < .5 ? .16 : which < 1.5 ? -.11 : .23);
    wind += slow + v * across * (.72 + .4 * sin(t * 2. + flow * .21 + which));             // the silk opens and narrows
    float w = loud(ring + tube * cos(wind));
    tube *= 1. + .1 * sin(t * 5. - flow * .9 + v * 1.4) + (w - .24) * .42 + voice * .12 * sin(t * 14. - flow * 7. + v * 2.);  // and her voice ripples it
    float far = ring + tube * cos(wind);
    vec3 p = vec3(far * cos(twice), far * sin(twice), tube * 1.25 * sin(wind));
    return p;
  }
  void main() {
    float kind = b.w, seed = b.x, wide = b.z, now = 1.; vec3 p, q; round_ = kind == 1. || kind == 2. ? 1. : 0.; chill = 0.;
    vec3 lost = vec3(shake(seed * 91.) * 2.4, shake(seed * 37.).x);
    if (kind == 0.) {
      float late = fract(a.x * 2. + seed * .35), here = smoothstep(0., .16, grow * 1.5 - late * 1.1 - seed * .2);  // drawn in thread by thread, each along its way
      p = knot(a.x, a.z, a.w, seed); q = knot(a.y, a.z, a.w, seed);
      float gather = 1. - .45 * (1. - smoothstep(0., 1., grow));
      vec3 off = fray * fray * lost * (.4 + 1.2 * length(p)) + fray * .1 * sin(vec3(a.x * 60., a.x * 47. + 2., a.x * 53.) + time * 9. + seed * 20.);
      p = p * gather + off; q = q * gather + off;
      float run = fract(a.x * 2. - flow * (.05 + .035 * seed) - seed), spark = fract(a.x - flow * (.03 + .05 * fract(seed * 7.)) - seed * 3.);
      now = .5 + .75 * pow(run, 5.) + 2.2 * pow(spark, 60.) + restless * .8 * pow(fract(a.x * 4. - flow * .5 - seed), 6.);
      now *= here * (1. + 2. * here * (1. - here)) * (.65 + 1.5 * loud(length(p.xy)));
      now *= 1. - .85 * smoothstep(.5, 1., fray);
    } else if (kind == 1.) {  // motes that drift off her
      float t = flow * (.012 + .02 * seed) + seed * 5., life = fract(t);
      p = knot(a.x + floor(t) * .37, a.z * .6, a.w, seed) * (1. + .5 * life) + .06 * vec3(sin(t * 9.), cos(t * 7.), sin(t * 5.)); p += fray * lost * 1.4;
      q = p; now = sin(life * 3.1416) * smoothstep(.5, 1., grow) * (.6 + .4 * sin(time * (1. + 3. * seed) + seed * 40.)) * (1. - .6 * fray);
    } else if (kind == 2.) { p = q = vec3(0.); now = (.55 + loud(0.) + .6 * voice) * smoothstep(0., .5, grow) * (1. - fray); chill = hear; }
    else {  // the ring in her middle, which opens as she talks and listens
      float r = .115 + .022 * loud(0.) + .02 * voice + .012 * hear, wob = .004 * sin(a.x * TAU * 3. + time * 2.);
      p = vec3((r + wob) * cos(a.x * TAU), (r + wob) * sin(a.x * TAU), 0.); q = vec3((r + wob) * cos(a.y * TAU), (r + wob) * sin(a.y * TAU), 0.);
      now = smoothstep(.2, .7, grow) * (1. - fray) * (.7 + .5 * loud(0.) + .4 * hear); chill = hear;
    }
    if (kind != 2. && kind != 3.) { p = turn * p; q = turn * q; }
    vec2 way = normalize(p.xy + 1e-5); float toward = smoothstep(.55, 1., dot(way, focus.xy)) * focus.z * smoothstep(.5, .9, length(p.xy));  // she leans to what she is working on
    p.xy += focus.xy * toward * .16; q.xy += focus.xy * toward * .16; now *= 1. + .9 * toward;
    p = at + p * size; q = at + q * size;
    float depth = (p.z - at.z) / max(size, .01); if (kind < 2.) now *= .32 + .95 * smoothstep(-.42, .4, depth);
    vec2 s = p.xy / (1. - p.z * .3), e = q.xy / (1. - q.z * .3), dir = e - s; float len = length(dir); dir = len > 1e-5 ? dir / len : vec2(1., 0.);
    float thick = kind == 2. ? wide * size : max(wide, pixel * .75), spread = halo * (1. - step(1.5, kind) * step(kind, 2.5)) * (.012 + wide * 2.5);
    float ends = kind == 1. || kind == 2. ? thick + spread : spread * .3;
    vec2 spot = mix(s, e, corner.x * .5 + .5) + dir * corner.x * ends + vec2(-dir.y, dir.x) * corner.y * (thick + spread);
    gl_Position = vec4(spot * vec2(1., -1.) / reach, 0., 1.);
    uv = corner; heat = clamp(kind == 0. ? .3 + .3 * depth + .22 * now + .12 * a.z : kind == 1. ? .75 : .62, 0., 1.);
    lit = b.y * now * light * min(1., wide / thick * 1.3) * (halo > .5 ? (kind == 2. ? 0. : .13) : 1.);
  }`;
  const FRAGMENT = `#version 300 es
  precision highp float;
  in vec2 uv; in float lit, heat, chill; flat in float round_; uniform vec3 low, mid, high, cool; uniform float pixel, reach, halo, solid; out vec4 colour;
  void main() {
    float shape = round_ > .5 ? pow(max(0., 1. - length(uv)), 2.2) : halo > .5 ? pow(max(0., 1. - abs(uv.y)), 2.2) : 1. - uv.y * uv.y;
    vec3 tint = heat < .55 ? mix(low, mid, heat / .55) : mix(mid, high, (heat - .55) / .45);
    tint = mix(tint, mix(cool, vec3(1.), .25), chill);
    float out_ = length(gl_FragCoord.xy * pixel / reach - 1.);
    vec3 shown = tint * lit * shape * (1. - smoothstep(.62, .97, out_));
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
    for (let i = 0; i < 2; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
    gl.bindVertexArray(null);
    return (f, reach, px, turn, solid) => {
      gl.useProgram(program); gl.bindVertexArray(set); gl.uniform1f(u.solid, solid ? 1 : 0);
      gl.uniform3f(u.at, ...(f.at || [0, 0, 0])); gl.uniform3f(u.focus, ...(f.focus || [0, 0, 0])); gl.uniformMatrix3fv(u.turn, false, turn); gl.uniform1fv(u.wave, f.wave);
      for (const k of ["size", "grow", "fray", "time", "flow", "light", "voice", "restless", "hear"]) gl.uniform1f(u[k], f[k] || 0);
      for (const k of ["low", "mid", "high", "cool"]) gl.uniform3f(u[k], ...f.tones[k].map((v) => v / 255));
      gl.uniform1f(u.reach, reach); gl.uniform1f(u.pixel, 2 * reach / px);
      for (const halo of [1, 0]) { gl.uniform1f(u.halo, halo); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      gl.bindVertexArray(null);
    };
  }
  return { build, mount, FRAGMENT };
})();
