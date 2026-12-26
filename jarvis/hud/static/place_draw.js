"use strict";
/* Draws a place (place.js) with the graphics card: ground, water, sky, things with their shadows, and what is in the air.
   While he builds it there is only a grid of light over dark; the ground, the things and the colours of the sky come up as a wave runs out. */

const PlaceDraw = (() => {
  const COMMON = `#version 300 es
  precision highp float; precision highp sampler2DShadow;
  uniform mat4 cam, shade; uniform vec3 eye, sun, sunlit, top, low, haze, gold; uniform vec4 sky;  // sky: light, stars, clouds, aurora
  uniform float far, time, wave, sunsize, moon, inside, ambient; uniform vec2 from;
  float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
  float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + 1.), f.x), f.y); }
  float fbm(vec2 p) { float v = 0., k = .5; for (int i = 0; i < 4; i++) { v += k * noise(p); p = mat2(1.6, 1.2, -1.2, 1.6) * p; k *= .5; } return v; }
  float built() { return clamp(wave / 700., 0., 1.); }
  vec3 heaven(vec3 d) {  // the colours of the sky, with no stars or clouds
    float up = max(d.y, 0.); vec3 c = mix(low, top, pow(clamp(up * 1.35, 0., 1.), .62));
    float near = max(dot(d, sun), 0.); c += sunlit * (.34 * pow(near, 7.) * (1. - up * .6) + .5 * pow(near, 90.)) * (1. - moon * .75);
    return mix(vec3(.003, .005, .011), c, built());
  }
  vec3 fogged(vec3 c, vec3 p) {
    vec3 d = p - eye; float l = length(d), k = 1. - exp(-pow(l / far, 1.6) * 1.5); d /= max(l, .001);
    vec3 h = mix(haze, heaven(normalize(vec3(d.x, max(d.y, 0.) * .6 + .02, d.z))), .55 * (1. - inside)); return mix(c, mix(vec3(.003, .005, .011), h, built()), k);
  }
  vec3 shown(vec3 c) { c = c * (1. + c * .12) / (1. + c * .62); return pow(clamp(c, 0., 1.), vec3(1. / 2.2)); }`;
  const LIT = `
  uniform sampler2DShadow shadows; uniform float shaded;
  float open(vec3 p, vec3 n) {
    if (shaded < .5) return 1.;
    vec3 q = (shade * vec4(p + n * .55, 1.)).xyz * .5 + .5; if (any(lessThan(q.xy, vec2(0))) || any(greaterThan(q.xy, vec2(1)))) return 1.;
    float s = 0.; for (int i = 0; i < 4; i++) s += texture(shadows, vec3(q.xy + (vec2(i & 1, i >> 1) - .5) * 1.4 / 4096., q.z - .0007)); return s * .25;
  }
  vec3 lit(vec3 c, vec3 n, vec3 p, float glow, float shut) {
    float l = max(dot(n, sun), 0.) * open(p, n), up = n.y * .5 + .5;
    vec3 all = sunlit * sky.x * 2.1 * l + mix(haze * .5, top * .8 + low * .6, up) * (.5 + .5 * min(sky.x, 1.)) * shut + ambient;
    vec3 d = normalize(eye - p); all += low * .3 * pow(1. - max(dot(n, d), 0.), 3.) * shut;
    return c * all + c * glow * 2.6;
  }`;
  const NEW = `
  vec4 fresh(vec2 xz, vec3 c) {  // the edge of what he is building, and the grid of light beyond it
    float d = length(xz - from) - wave, edge = exp(-abs(d) * .06), l = length(xz - eye.xz); vec2 g = abs(fract(xz / 10. + .5) - .5) * 10. / fwidth(xz) / 1.5 * 1.; g = abs(fract(xz / 10. - .5) - .5) / fwidth(xz / 10.);
    float line = 1. - min(min(g.x, g.y) / 1.4, 1.), run = .5 + .5 * sin(l * .09 - time * 2.4);
    vec3 grid = gold * line * (.16 + .5 * run * run) * exp(-l / 170.);
    return vec4(d > 0. ? grid + gold * edge * line * 2. : c + gold * edge * (line * 1.6 + .35), step(d, 0.));
  }`;
  const GROUND = [`${COMMON}
  layout(location=0) in vec3 at; layout(location=1) in vec3 face; out vec3 p, n;
  void main() { p = at; float d = length(at.xz - from) - wave; p.y = mix(at.y, 0., smoothstep(-90., 0., d)); n = face; gl_Position = cam * vec4(p, 1.); }`, `${COMMON}${LIT}${NEW}
  in vec3 p, n; out vec4 colour; uniform vec3 deep, high, steep; uniform vec4 land;  // land: water, height, wet
  void main() {
    vec3 m = normalize(n); float rough = fbm(p.xz * .13), fine = noise(p.xz * 1.7) * .6 + noise(p.xz * 5.3) * .4, slope = 1. - m.y, up = p.y / max(land.y, 1.);
    m = normalize(m + (vec3(noise(p.xz * 2.3), .5, noise(p.zx * 2.3 + 7.)) - .5) * .22);
    vec3 c = mix(deep, high, smoothstep(.42, .72, up + (rough - .5) * .4)); c = mix(c, steep, smoothstep(.17, .4, slope + (rough - .5) * .22));
    c *= .74 + .34 * rough + .22 * fine; float wet = smoothstep(1.7, .1, p.y - land.x) * land.z; c *= 1. - .45 * wet;
    vec4 f = fresh(p.xz, lit(c, m, p, 0., 1.)); colour = vec4(shown(f.w > .5 ? fogged(f.rgb, p) : f.rgb), 1.);
  }`];
  const THING = [`${COMMON}
  layout(location=0) in vec3 at; layout(location=1) in vec3 face; layout(location=2) in vec4 tint; layout(location=3) in vec4 where; layout(location=4) in vec2 turn;
  uniform vec4 moves; uniform float tall, grown; out vec3 p, n; out vec4 c; out float shut;  // moves: kind, how far, how fast
  void main() {
    float a = turn.x, s = where.w, t = time * moves.z + turn.y * 6.2832; vec3 q = at * s, base = where.xyz;
    if (moves.x == 1.) q.xz += vec2(sin(t * 1.3 + q.y * .12), cos(t)) * (at.y * at.y / max(tall * tall, .01)) * tall * s * .018 * moves.y;
    if (moves.x == 2.) a += t; if (moves.x == 3.) base.y += sin(t) * moves.y;
    if (moves.x == 4.) { float r = moves.y * (.6 + .8 * turn.y), w = t * 9. / max(r, 1.); base += vec3(cos(w) * r, sin(w * 1.7) * r * .07, sin(w) * r); a = -w; }
    float k = moves.x == 4. ? smoothstep(0., 60., wave - length(where.xz - from)) : clamp((wave - length(where.xz - from)) / 34., 0., 1.); k = k * (1. + .5 * sin(k * 3.1416) * (1. - k)) * grown; q *= k;
    float x = cos(a), y = sin(a); p = base + vec3(x * q.x + y * q.z, q.y, x * q.z - y * q.x); n = vec3(x * face.x + y * face.z, face.y, x * face.z - y * face.x); c = tint;
    shut = mix(.5, 1., smoothstep(0., 1., at.y / max(tall * .35, .2))); gl_Position = cam * vec4(p, 1.);
  }`, `${COMMON}${LIT}
  in vec3 p, n; in vec4 c; in float shut; out vec4 colour; uniform float marked;
  void main() {
    vec3 m = normalize(n); if (dot(m, eye - p) < 0.) m = -m;
    float edge = exp(-abs(length(p.xz - from) - wave) * .035); vec3 v = lit(c.rgb, m, p, c.a, shut) + gold * (edge * .7 + marked * (.12 + .5 * pow(1. - max(dot(m, normalize(eye - p)), 0.), 2.)));
    colour = vec4(shown(fogged(v, p)), 1.);
  }`];
  const DARK = [`${COMMON}
  layout(location=0) in vec3 at; layout(location=3) in vec4 where; layout(location=4) in vec2 turn; uniform float one;
  void main() { vec3 q = at; if (one > .5) { q *= where.w; float x = cos(turn.x), y = sin(turn.x); q = where.xyz + vec3(x * q.x + y * q.z, q.y, x * q.z - y * q.x); } gl_Position = shade * vec4(q, 1.); }`, `#version 300 es
  precision mediump float; void main() {}`];
  const WATER = [`${COMMON}
  layout(location=0) in vec3 at; layout(location=1) in float under; out vec3 p; out float d; uniform float level, kind;
  void main() { p = vec3(at.x, level, at.z); d = level - under; if (kind > 2.5) p.y += 5. * noise(at.xz * .02 + time * .02); gl_Position = cam * vec4(p, 1.); }`, `${COMMON}
  in vec3 p; in float d; out vec4 colour; uniform vec3 water; uniform float kind;  // 0 water, 1 lava, 2 ice, 3 clouds
  void main() {
    if (length(p.xz - from) > wave || d < 0. && kind < 2.5) discard;
    vec3 v = normalize(p - eye), c; float a = 1., l = length(p - eye), calm = exp(-l * .006);
    if (kind > 2.5) { float w = fbm(p.xz * .012 + time * .006), z = fbm(p.xz * .05 - time * .01); c = water * (sunlit * sky.x * .8 + low * .5 + top * .5) * (.55 + .8 * w * z * 2.) + ambient * water; a = clamp(.35 + 1.5 * w, 0., .97); }
    else if (kind > .5 && kind < 1.5) { float w = fbm(p.xz * .09 + vec2(time * .03, -time * .02)), k = fbm(p.xz * .3 - time * .04); float hot = smoothstep(.62, .3, abs(w - .45) * 3. + k * .5); c = mix(water * .05, water * 3.4 + vec3(.5, .2, 0.) * hot, hot) + water * 2. * exp(-d * 1.6); }
    else {
      vec2 q = p.xz * .32; float t = kind > 1.5 ? 0. : time;
      vec3 n = normalize(vec3((noise(q + t * .55) + noise(q * 2.7 - t * .8) * .6 - .8) * .22 * calm + .0001, 1., (noise(q.yx * 1.1 - t * .5) + noise(q * 2.3 + t * .7) * .6 - .8) * .22 * calm)); if (kind > 1.5) n = normalize(mix(n, vec3(0, 1, 0), .8));
      float fresnel = .03 + .97 * pow(1. - max(dot(-v, n), 0.), 5.); vec3 r = reflect(v, n); r.y = abs(r.y);
      float deepness = 1. - exp(-d * (kind > 1.5 ? .8 : .2)); vec3 body = water * (sunlit * sky.x * .7 * max(sun.y, .15) + top * .5 + low * .35 + ambient) * mix(1.8, .8, deepness);
      c = mix(body, heaven(r), fresnel * .85); c += sunlit * sky.x * (pow(max(dot(r, sun), 0.), 260.) * 7. + pow(max(dot(r, sun), 0.), 24.) * .22);
      float foam = smoothstep(.75, 0., d + .35 * noise(p.xz * .8 + t * .3) + .22 * sin(t * .8 + noise(p.xz * .1) * 8.)); c = mix(c, (sunlit * sky.x + top + low) * .6, foam * (kind > 1.5 ? .15 : .6));
      a = clamp(mix(.38, .97, deepness) + fresnel + foam * .5, 0., 1.);
    }
    c = fogged(c, p) + gold * exp(-abs(length(p.xz - from) - wave) * .05) * .6; colour = vec4(shown(c), a);
  }`];
  const SKY = [`${COMMON}
  layout(location=0) in vec2 at; uniform mat3 look; uniform vec2 wide; out vec3 v; void main() { v = look * vec3(at * wide, -1.); gl_Position = vec4(at, 1., 1.); }`, `${COMMON}
  in vec3 v; out vec4 colour;
  void main() {
    vec3 d = normalize(v), c = heaven(d); float up = d.y, on = built() * (1. - inside);
    if (up > -.05) {
      vec2 g = vec2(atan(d.x, d.z) * 60., asin(clamp(d.y, -1., 1.)) * 78.) * 1.6; vec2 cell = floor(g); float h = hash(cell), k = smoothstep(.9, 1., h);  // the stars
      vec2 q = fract(g) - .5 - (vec2(hash(cell + 3.), hash(cell + 9.)) - .5) * .6; q.x *= cos(asin(clamp(d.y, -1., 1.)));
      c += mix(vec3(.75, .85, 1.), vec3(1., .86, .7), hash(cell + 5.)) * sky.y * k * exp(-dot(q, q) * 190.) * (1.6 + 1.8 * h) * (.7 + .3 * sin(time * 2. * h + h * 90.)) * smoothstep(0., .25, up) * on;
      c += vec3(.32, .36, .6) * sky.y * .12 * smoothstep(.45, .8, fbm(vec2(dot(d, vec3(.6, .5, .3)) * 9., dot(d, vec3(-.5, .2, .8)) * 3.))) * exp(-pow(dot(d, normalize(vec3(.5, -.55, .67))) * 3.2, 2.)) * on;
      if (sky.w > 0.) { float b = 0.; for (int i = 0; i < 3; i++) { vec2 w = d.xz / (up + .16) * (1.2 + .4 * float(i)); float s = abs(w.y) + 1.5 * fbm(w * .8 + time * .02 + float(i) * 5.) - 1.5 - .8 * float(i); b += exp(-s * s * 9.) * (.45 + .8 * noise(vec2(w.x * 9. + time * .3, float(i)))); } c += mix(vec3(.08, .95, .5), vec3(.5, .2, .95), smoothstep(.15, .75, up)) * b * sky.w * smoothstep(.02, .25, up) * (1. - .6 * up) * 1.5 * on; }
      float away = acos(clamp(dot(d, sun), -1., 1.)), rim = smoothstep(sunsize, sunsize * .9, away);
      if (moon > .5) { vec3 s = normalize(cross(sun, vec3(0, 1, 0))), t = cross(s, sun); vec2 m = vec2(dot(d, s), dot(d, t)) / sunsize; float ball = sqrt(max(0., 1. - dot(m, m))), day = clamp(dot(normalize(vec3(m, ball)), normalize(vec3(-.5, .35, .75))), 0., 1.); c = mix(c, sunlit * (.05 + 1.5 * day) * (.62 + .5 * fbm(m * 3.4 + 4.)), rim * on); c += sunlit * .14 * exp(-away / sunsize * .7) * on; }
      else c += sunlit * (rim * 5. + .35 * exp(-away * 9.)) * on;
      if (sky.z > 0. && up > .015) { vec2 w = d.xz / (up + .1) * 1.15 + time * .006; float f = fbm(w), e = fbm(w * 1.9 + 3. + f), k2 = smoothstep(.78 - .5 * sky.z, 1.02 - .3 * sky.z, f * .62 + e * .55) * smoothstep(.015, .2, up); vec3 cloud = (low * .75 + top * .3 + sunlit * sky.x * (.35 + .8 * pow(max(dot(d, sun), 0.), 5.))) * (1.05 - .5 * e); c = mix(c, cloud, k2 * .88 * on); }
    }
    c = mix(c, mix(vec3(.003, .005, .011), haze, built()), max(smoothstep(.07, -.03, up) * .8, inside)); c += (hash(gl_FragCoord.xy + fract(time)) - .5) / 340.; colour = vec4(shown(c), 1.);
  }`];
  const GLOW = [`${COMMON}
  layout(location=0) in vec2 at; layout(location=1) in vec4 where; layout(location=2) in vec4 tint; uniform vec3 right, over; uniform float grown; out vec2 q; out vec4 c;
  void main() { float k = clamp((wave - length(where.xz - from)) / 40., 0., 1.) * grown; vec3 p = where.xyz + (right * at.x + over * at.y) * where.w; q = at; float l = length(p - eye);
    c = vec4(tint.rgb, tint.a * k * exp(-pow(l / far, 1.6) * 1.1) * (.9 + .1 * sin(time * 2.3 + where.x))); gl_Position = cam * vec4(p + normalize(eye - p) * min(where.w * .3, l * .5), 1.); }`, `#version 300 es
  precision highp float; in vec2 q; in vec4 c; out vec4 colour; void main() { float d = dot(q, q); colour = vec4(pow(c.rgb, vec3(.6)) * c.a * (exp(-d * 5.) * .5 + exp(-d * 26.) * .5) * smoothstep(1., .6, d), 0.); }`];
  /* Snow, rain, embers and the rest: a box of them that goes with the camera, and each comes back in on the other side. */
  const AIR = [`${COMMON}
  layout(location=0) in vec2 at; layout(location=1) in vec4 me; uniform vec3 right, over, fall, box; uniform vec4 look_; out vec2 q; out float a;  // look_: size, stretch, wander, blink
  void main() {
    vec3 p = me.xyz * box + fall * time * (.7 + .6 * me.w) + vec3(sin(time * .7 + me.w * 40.), sin(time * .5 + me.x * 30.), cos(time * .6 + me.y * 50.)) * look_.z; p = eye + mod(p - eye, box) - box * .5;
    vec3 up = look_.y > 1. ? normalize(fall) : over; float l = length(p - eye); q = at; p += (right * at.x + up * at.y * look_.y) * look_.x * (.6 + .8 * me.w);
    a = smoothstep(box.x * .5, box.x * .34, l) * smoothstep(.4, 2., l) * mix(1., pow(.5 + .5 * sin(time * (1. + 2. * me.w) + me.x * 60.), 3.), look_.w) * built(); gl_Position = cam * vec4(p, 1.);
  }`, `${COMMON}
  in vec2 q; in float a; out vec4 colour; uniform vec4 tint; uniform float hollow;
  void main() { float d = dot(q, q), k = mix(smoothstep(1., .1, d), smoothstep(.55, .85, d) * smoothstep(1., .9, d) + .1 * step(d, .9), hollow); vec3 c = tint.a > .5 ? tint.rgb * 2.4 : tint.rgb * (sunlit * sky.x + top + low + ambient); k *= a * step(d, 1.); colour = tint.a > .5 ? vec4(shown(c) * k, 0.) : vec4(shown(c) * k, k); }`];
  const AIRS = {  // which way, box, [size, stretch, wander, blink], colour, whether it shines, how many
    snow: { fall: [0.6, -1.7, 0.3], box: [70, 44, 70], look: [0.06, 1, 0.8, 0], tint: "#ffffff", n: 4200 }, rain: { fall: [1.4, -21, 0.6], box: [50, 40, 50], look: [0.013, 38, 0, 0], tint: "#b9c9da", n: 4200 },
    embers: { fall: [0.4, 1.5, 0.2], box: [80, 50, 80], look: [0.05, 1, 1.6, 0.5], tint: "#ff7a24", shines: 1, n: 1300 }, fireflies: { fall: [0.02, 0.03, 0.02], box: [70, 26, 70], look: [0.09, 1, 2.4, 1], tint: "#d9ff6e", shines: 1, n: 520 },
    petals: { fall: [1, -0.9, 0.5], box: [64, 40, 64], look: [0.09, 0.6, 1.8, 0], tint: "#ffb6cf", n: 1500 }, leaves: { fall: [1.2, -1.1, 0.4], box: [64, 40, 64], look: [0.11, 0.6, 2, 0], tint: "#d9782d", n: 1100 },
    bubbles: { fall: [0.1, 1.1, 0], box: [56, 40, 56], look: [0.09, 1, 0.7, 0], tint: "#dff6ff", hollow: 1, n: 900 }, dust: { fall: [0.3, 0.05, 0.2], box: [60, 34, 60], look: [0.028, 1, 1.2, 0.4], tint: "#ffe2b0", shines: 1, n: 1100 }, sparks: { fall: [0.05, 0.25, 0.05], box: [70, 40, 70], look: [0.05, 1, 1.4, 0.8], tint: "#9fd8ff", shines: 1, n: 1000 },
  };

  function mount(canvas) {
    const gl = canvas.getContext("webgl2", { antialias: true, alpha: false, powerPreference: "high-performance", depth: true, stencil: false }); if (!gl) return null;
    const linked = (texts) => {
      const program = gl.createProgram();
      texts.forEach((text, i) => { const s = gl.createShader(i ? gl.FRAGMENT_SHADER : gl.VERTEX_SHADER); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s)); });
      gl.linkProgram(program); if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { if (!gl.isContextLost()) console.error(gl.getProgramInfoLog(program)); return null; }
      return { program, u: new Proxy({}, { get: (known, n) => known[n] ??= gl.getUniformLocation(program, n) }) };
    };
    const [soil, thing, dark, sea, sky, glow, air] = [GROUND, THING, DARK, WATER, SKY, GLOW, AIR].map(linked); if (![soil, thing, dark, sea, sky, glow, air].every(Boolean)) return null;
    let held = [], world = null; const keep = (kind, x) => (held.push([kind, x]), x);
    const buffer = (data, to = gl.ARRAY_BUFFER) => { const b = keep("Buffer", gl.createBuffer()); gl.bindBuffer(to, b); gl.bufferData(to, data, gl.STATIC_DRAW); return b; };
    const set = (parts) => {  // [data, [[place, numbers], ...], one for each]
      const v = keep("VertexArray", gl.createVertexArray()); gl.bindVertexArray(v);
      for (const [data, fields, each] of parts) { buffer(data); const all = fields.reduce((n, f) => n + f[1], 0); let from = 0; for (const [at, n] of fields) { gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, n, gl.FLOAT, false, all * 4, from * 4); if (each) gl.vertexAttribDivisor(at, 1); from += n; } }
      return v;
    };
    const QUAD = new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), SIDE = 4096;
    const free = () => { gl.bindVertexArray(null); for (const [kind, x] of held) gl[`delete${kind}`](x); held = []; world = null; };

    /* earth: Land.ground, things: Land.settle */
    function load(place, earth, things) {
      free(); const w = { place, things: [], quad: set([[QUAD, [[0, 2]]]]) }, { W, high, line } = earth, index = new Uint32Array(Land.GRID ** 2 * 6);
      for (let j = 0, k = 0; j < W - 1; j++) for (let i = 0; i < W - 1; i++) { const a = j * W + i; index.set([a, a + W, a + 1, a + 1, a + W, a + W + 1], k); k += 6; }
      if (!earth.none) {
        const data = new Float32Array(W * W * 6);
        for (let j = 0, k = 0; j < W; j++) for (let i = 0; i < W; i++, k += 6) {
          const a = Math.max(0, i - 1), b = Math.min(W - 1, i + 1), c = Math.max(0, j - 1), d = Math.min(W - 1, j + 1);
          data.set([line[i], high[j * W + i], line[j], ...Land.norm([-(high[j * W + b] - high[j * W + a]) / (line[b] - line[a]), 1, -(high[d * W + i] - high[c * W + i]) / (line[d] - line[c])])], k);
        }
        w.soil = set([[data, [[0, 3], [1, 3]]]]); buffer(index, gl.ELEMENT_ARRAY_BUFFER); w.squares = index.length;
      }
      if (place.water) {
        const data = new Float32Array(W * W * 4); for (let j = 0, k = 0; j < W; j++) for (let i = 0; i < W; i++, k += 4) data.set([line[i], 0, line[j], earth.none ? -400 : high[j * W + i]], k);
        w.sea = set([[data, [[0, 3], [1, 1]]]]); buffer(index, gl.ELEMENT_ARRAY_BUFFER); w.waves = index.length;
      }
      for (const isle of earth.isles) things = [...things, rock(isle, place.land)];
      const lamps = {};
      for (const t of things) {
        if (!t.rows.length || !t.mesh.corners) continue;
        const rows = new Float32Array(t.rows.flat()), moves = ["still", "sway", "spin", "bob", "circle"].indexOf(t.move || "still");
        w.things.push({ name: t.name, count: t.rows.length, corners: t.mesh.corners, tall: t.mesh.tall, moves: [moves, t.far ?? 1, t.speed ?? 1, 0], grown: 1, set: set([[t.mesh.data, [[0, 3], [1, 3], [2, 4]]], [rows, [[3, 4], [4, 2]], true]]) });
        if (moves < 2 && t.mesh.glows.length) { const own = lamps[t.name] ||= []; for (const [x, y, z, s, a] of t.rows) for (const g of t.mesh.glows) { if (own.length > 1500 * 8) break; const c = Math.cos(a), d = Math.sin(a); own.push(x + (c * g[0] + d * g[2]) * s, y + g[1] * s, z + (c * g[2] - d * g[0]) * s, (Math.min(g[3], 2.2) * 2.4 + 0.5) * s, g[4], g[5], g[6], g[7] * 0.55); } }
      }
      w.lamps = Object.entries(lamps).map(([name, rows]) => ({ name, count: rows.length / 8, set: set([[QUAD, [[0, 2]]], [new Float32Array(rows), [[1, 4], [2, 4]], true]]) }));
      const kind = place.air && AIRS[place.air.kind];
      if (kind) { const n = Math.round(kind.n * place.air.much), r = Land.dice(5); w.air = { ...kind, count: n, set: set([[QUAD, [[0, 2]]], [Float32Array.from({ length: n * 4 }, r), [[1, 4]], true]]) }; }
      world = w; light(place);
    }
    /* An island in the air: its top as the ground is, and rock hanging under it. */
    function rock(isle, land) {
      const got = [], N = 40, rings = 9, n = Land.noise(Math.round(isle.x * 3 + isle.z)), [grass, stone] = [Land.rgb(land.low), Land.rgb(land.steep)], at = (i, k) => {
        const a = i * Math.PI * 2 / N, r = isle.r * k * (0.9 + 0.16 * n.at(Math.cos(a) * 2 + 20, Math.sin(a) * 2 + 20)), x = isle.x + r * Math.cos(a), z = isle.z + r * Math.sin(a); return [x, isle.y + isle.top(x, z), z]; };
      const under = (i, k) => { const a = i * Math.PI * 2 / N, x = Math.cos(a), z = Math.sin(a), r = isle.r * (1 - k) ** 0.75 * (0.94 + 0.3 * k * n.at(x * 3 + k * 6 + 30, z * 3 + 30)) * (0.9 + 0.16 * n.at(x * 2 + 20, z * 2 + 20)), edge = at(i, 1); return [isle.x + x * r, edge[1] - isle.r * 1.05 * k * (0.7 + 0.7 * n.at(x * 2.6 + 9, z * 2.6 + k * 3 + 9)), isle.z + z * r]; };
      const face = (a, b, c, tint, flip) => { let m = Land.norm(Land.cross(b.map((v, i) => v - a[i]), c.map((v, i) => v - a[i]))); if (flip && m[1] < 0) m = m.map((v) => -v); const k = 0.82 + 0.36 * n.at(a[0] / 5, a[2] / 5 + a[1] / 4); for (const q of [a, b, c]) got.push(...q, ...m, ...tint.map((v) => v * k), 0); };
      for (let i = 0; i < N; i++) for (let j = 0; j < rings; j++) {
        const quad = (f, a, b, tint, flip) => { const [p, q, r, s] = [f(i, a), f(i + 1, a), f(i + 1, b), f(i, b)]; face(p, q, r, tint, flip); face(p, r, s, tint, flip); };
        quad(at, j / rings, (j + 1) / rings, grass, true); quad(under, j / rings, (j + 1) / rings, j ? stone : grass.map((v, q) => (v + stone[q]) / 2), false);
      }
      return { name: "", mesh: { data: new Float32Array(got), corners: got.length / Land.STEP, tall: 0.01, glows: [] }, rows: [[0, 0, 0, 1, 0, 0]] };
    }
    /* The sun, the sky and the shadows. Asked for again when only the time of day is changed. */
    function light(place) {
      const s = place.sky, a = s.way * Math.PI / 180, e = Math.max(s.high, 7) * Math.PI / 180, seen = s.high * Math.PI / 180, toward = (h) => [Math.sin(a) * Math.cos(h), Math.sin(h), -Math.cos(a) * Math.cos(h)], w = world, land = place.land;
      Object.assign(w, { place, sun: toward(e), disc: toward(seen), dark: !s.inside });
      w.tones = { top: Land.rgb(s.top), low: Land.rgb(s.low), sunlit: Land.rgb(s.sun), haze: Land.rgb(place.haze.colour), deep: Land.rgb(land.low), high: Land.rgb(land.top), steep: Land.rgb(land.steep), water: place.water ? Land.rgb(place.water.colour) : [0, 0, 0] };
      if (!w.dark) return;
      const z = w.sun, x = Land.norm(Land.cross([0, 1, 0], z)), y = Land.cross(z, x), wide = 460, deep = 900;
      w.shade = [x[0] / wide, y[0] / wide, -z[0] / deep, 0, x[1] / wide, y[1] / wide, -z[1] / deep, 0, x[2] / wide, y[2] / wide, -z[2] / deep, 0, 0, 0, 0, 1];
      if (!w.shadows) {
        w.shadows = keep("Texture", gl.createTexture()); gl.bindTexture(gl.TEXTURE_2D, w.shadows); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, SIDE, SIDE);
        for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE], [gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
        w.frame = keep("Framebuffer", gl.createFramebuffer());
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, w.frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, w.shadows, 0); gl.viewport(0, 0, SIDE, SIDE); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.useProgram(dark.program); gl.uniformMatrix4fv(dark.u.shade, false, w.shade);
      if (w.soil) { gl.uniform1f(dark.u.one, 0); gl.bindVertexArray(w.soil); gl.drawElements(gl.TRIANGLES, w.squares, gl.UNSIGNED_INT, 0); }
      gl.uniform1f(dark.u.one, 1);
      for (const t of w.things) if (t.moves[0] < 2 && t.grown > 0.5) { gl.bindVertexArray(t.set); gl.drawArraysInstanced(gl.TRIANGLES, 0, t.corners, t.count); }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.bindVertexArray(null);
    }
    /* f: eye, yaw, pitch, roll, time, wave (how far out it is built), from, gold, marked (the thing he tells about). */
    function draw(f) {
      const w = world, p = w.place, t = w.tones, wide = canvas.width, tall = canvas.height, near = 0.12, end = 2600, k = 1 / Math.tan(f.angle / 2), [a, b, r] = [f.yaw, f.pitch, f.roll];
      const fwd = [Math.sin(a) * Math.cos(b), Math.sin(b), -Math.cos(a) * Math.cos(b)], side = [Math.cos(a), 0, Math.sin(a)], up0 = Land.cross(side, fwd), right = side.map((v, i) => v * Math.cos(r) + up0[i] * Math.sin(r)), up = up0.map((v, i) => v * Math.cos(r) - side[i] * Math.sin(r));
      const kx = k * tall / wide, dot = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2], c = (end + near) / (near - end), d = 2 * end * near / (near - end), cam = new Float32Array(16);
      for (let i = 0; i < 3; i++) { cam[i * 4] = right[i] * kx; cam[i * 4 + 1] = up[i] * k; cam[i * 4 + 2] = -fwd[i] * c; cam[i * 4 + 3] = fwd[i]; }
      cam[12] = -dot(right, f.eye) * kx; cam[13] = -dot(up, f.eye) * k; cam[14] = dot(fwd, f.eye) * c + d; cam[15] = -dot(fwd, f.eye); w.cam = cam;
      const use = ({ program, u }, disc) => {
        gl.useProgram(program); gl.uniformMatrix4fv(u.cam, false, cam); gl.uniform3f(u.eye, ...f.eye); gl.uniform3f(u.sun, ...(disc ? w.disc : w.sun)); for (const n of ["sunlit", "top", "low", "haze"]) gl.uniform3f(u[n], ...t[n]);
        gl.uniform3f(u.gold, ...f.gold); gl.uniform4f(u.sky, p.sky.light, p.sky.stars, p.sky.clouds, p.sky.aurora); gl.uniform1f(u.far, p.haze.far); gl.uniform1f(u.time, f.time); gl.uniform1f(u.wave, f.wave); gl.uniform2f(u.from, ...f.from);
        gl.uniform1f(u.sunsize, p.sky.size); gl.uniform1f(u.moon, p.sky.moon ? 1 : 0); gl.uniform1f(u.inside, p.sky.inside ? 1 : 0); gl.uniform1f(u.ambient, p.sky.ambient || 0);
        if (w.dark) { gl.uniformMatrix4fv(u.shade, false, w.shade); gl.uniform1i(u.shadows, 0); } gl.uniform1f(u.shaded, w.dark ? 1 : 0); return u;
      };
      gl.viewport(0, 0, wide, tall); gl.clearColor(0, 0, 0, 1); gl.depthMask(true); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.disable(gl.BLEND); gl.activeTexture(gl.TEXTURE0); if (w.dark) gl.bindTexture(gl.TEXTURE_2D, w.shadows);
      let u = use(thing);
      for (const one of w.things) if (one.grown > 0.004) { gl.uniform4f(u.moves, ...one.moves); gl.uniform1f(u.tall, one.tall); gl.uniform1f(u.grown, one.grown); gl.uniform1f(u.marked, f.marked && one.name === f.marked ? 1 : 0); gl.bindVertexArray(one.set); gl.drawArraysInstanced(gl.TRIANGLES, 0, one.corners, one.count); }
      if (w.soil) { u = use(soil); gl.uniform3f(u.deep, ...t.deep); gl.uniform3f(u.high, ...t.high); gl.uniform3f(u.steep, ...t.steep); gl.uniform4f(u.land, p.water ? p.water.level : -9e3, p.land.high, p.water ? 1 : 0, 0); gl.bindVertexArray(w.soil); gl.drawElements(gl.TRIANGLES, w.squares, gl.UNSIGNED_INT, 0); }
      u = use(sky, true); gl.uniformMatrix3fv(u.look, false, [...right, ...up, ...fwd.map((v) => -v)]); gl.uniform2f(u.wide, 1 / kx, 1 / k); gl.bindVertexArray(w.quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.enable(gl.BLEND); gl.depthMask(false);
      if (w.sea) { u = use(sea); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.uniform3f(u.water, ...t.water); gl.uniform1f(u.level, p.water.level); gl.uniform1f(u.kind, ["water", "lava", "ice", "clouds"].indexOf(p.water.kind)); gl.bindVertexArray(w.sea); gl.drawElements(gl.TRIANGLES, w.waves, gl.UNSIGNED_INT, 0); }
      if (w.lamps.length) { u = use(glow); gl.blendFunc(gl.ONE, gl.ONE); gl.uniform3f(u.right, ...right); gl.uniform3f(u.over, ...up); for (const l of w.lamps) { const of = w.things.find((x) => x.name === l.name); gl.uniform1f(u.grown, (of ? of.grown : 1) * (1.25 - 0.8 * Math.min(1, p.sky.light))); gl.bindVertexArray(l.set); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, l.count); } }
      if (w.air && w.air.count) { const o = w.air; u = use(air); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.uniform3f(u.right, ...right); gl.uniform3f(u.over, ...up); gl.uniform3f(u.fall, ...o.fall); gl.uniform3f(u.box, ...o.box); gl.uniform4f(u.look_, ...o.look); gl.uniform4f(u.tint, ...Land.rgb(p.air.colour || o.tint), o.shines ? 1 : 0); gl.uniform1f(u.hollow, o.hollow || 0); gl.bindVertexArray(o.set); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, o.count); }
      gl.depthMask(true); gl.bindVertexArray(null);
    }
    return { load, light, draw, free, seen: () => world && world.things, cam: () => world && world.cam };
  }
  return { mount, AIRS };
})();
