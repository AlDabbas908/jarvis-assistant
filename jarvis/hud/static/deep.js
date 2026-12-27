"use strict";
/* What is behind him: deep space, as if the whole room were part of the hologram. Stars at many depths turn slowly round him, wherever he
   stands, and thin clouds of dust catch his light. It is his too: his voice and the beat of a song run out through the stars as rings, what
   he hears draws in, and when he sets to work the sky turns faster for a few seconds and the stars draw out into arcs.
   One canvas under everything (jarvis/hud/static/core.js draws it with him), a few times a second while nothing happens. It keeps clear of
   the words, and is out, costing nothing, in games and wherever something else has the whole window. */

const Deep = (() => {
  const SIZE = 8, STARS = 2400, MOTES = 46, RINGS = 24, CLEAR = 18;
  const PIXELS = 2.1e6;  // never more than an ordinary full HD screen has, however large the monitor: stars are soft anyway

  /* Each: angle, distance from him (in window heights), depth 0 to 1, size, brightness, tint (-1 blue, 0 white, 1 his own), twinkle, soft */
  function build() {
    let seed = 7;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    const d = new Float32Array((STARS + MOTES) * SIZE);
    for (let i = 0; i < STARS + MOTES; i++) {
      const mote = i >= STARS, bright = rnd() ** 7, tint = rnd();
      d.set(mote ? [rnd() * 6.2832, 0.25 + 1.5 * Math.sqrt(rnd()), 0.75 + 0.25 * rnd(), 3 + 7 * rnd(), 0.06 + 0.09 * rnd(), 1, rnd(), 1]
        : [rnd() * 6.2832, 2.1 * Math.sqrt(rnd()), rnd() ** 1.6, 0.62 + 0.55 * rnd() + 1.5 * bright, 0.24 + 0.46 * rnd() + 0.8 * bright, tint < 0.3 ? -1 : tint < 0.62 ? 0 : 1, rnd(), 0], i * SIZE);
    }
    return d;
  }

  const SHARED = `#version 300 es
  precision highp float;
  uniform vec2 view, him; uniform float px, time, level, spin, hears, ring[${RINGS}];
  uniform vec3 bg, low, mid, high, cool;
  /* how loud he was when what is now this far from him left him */
  float sound(float far) {
    float at = clamp((far - .22) * 14., 0., ${RINGS - 1}.); int i = int(at);
    return mix(ring[i], ring[min(i + 1, ${RINGS - 1})], fract(at)) * smoothstep(2., .3, far);
  }`;
  const STAR = [`${SHARED}
  layout(location=0) in vec2 corner; layout(location=1) in vec4 a; layout(location=2) in vec4 b;
  uniform float turned, warp; uniform vec4 clear[${CLEAR}];
  out vec2 at; out vec4 light; flat out float soft, longer;
  void main() {
    float far = a.y, depth = a.z, angle = a.x + turned * (.25 + depth);
    soft = b.w;
    if (soft > .5) far += .05 * sin(time * .11 + a.x * 9.);
    float hit = sound(far), size = a.w * (1. + .5 * hit * (1. - soft)) + .7 * px * (1. - soft);
    vec2 out_ = vec2(cos(angle), sin(angle)), along = vec2(-out_.y, out_.x);
    vec2 mid_ = mix(view * .5, him, .45 + .55 * depth);  // the far ones stay behind when he moves
    vec2 p = mid_ + out_ * (far * view.y + hit * 7. * depth * (1. - 2. * hears));
    float arc = min(warp * far * view.y * (.25 + depth) * .16, 46.) * (1. - soft);  // drawn out along its way round him
    longer = arc / size;
    float shine = b.x * (1. - .45 * b.z * (.5 + .5 * sin(time * (.5 + 2.2 * b.z) + a.x * 40.))) * (1. + 2.4 * hit) / (1. + .22 * longer);
    float near = length(p - him) / view.y;
    shine *= mix(.3, 1., smoothstep(.1, .36, near));   // he is seen in front of them
    for (int i = 0; i < ${CLEAR}; i++) {               // and so are words
      vec2 gap = max(clear[i].xy - p, p - clear[i].zw);
      shine *= mix(.16, 1., smoothstep(-6., 34., max(gap.x, gap.y)));
    }
    vec3 tint = b.y < -.5 ? vec3(.62, .78, 1.) : b.y < .5 ? vec3(1., .97, .92) : mix(mid, high, .45);
    light = vec4(mix(tint, cool, hears * .75 * smoothstep(1.1, .2, near)), shine * level);
    at = corner * vec2(1. + longer, 1.);
    p += (along * at.x + out_ * corner.y) * size * 1.6;
    gl_Position = vec4(p.x / view.x * 2. - 1., 1. - p.y / view.y * 2., 0., 1.);
  }`, `#version 300 es
  precision highp float;
  in vec2 at; in vec4 light; flat in float soft, longer; out vec4 c;
  void main() {
    float d = length(vec2(max(abs(at.x) - longer, 0.), at.y));
    float v = soft > .5 ? smoothstep(1., .25, d) : exp(-d * d * 5.) * smoothstep(1., .8, d);
    c = vec4(light.rgb * light.a * v, 0.);
  }`];
  /* The clouds are made once, small, and tile: two slow sheets of them sliding over each other never look the same twice. */
  const CLOUD = [`#version 300 es
  layout(location=0) in vec2 corner; out vec2 uv; void main() { uv = corner * .5 + .5; gl_Position = vec4(corner, 0., 1.); }`, `#version 300 es
  precision highp float; in vec2 uv; out vec4 c;
  float hash(vec2 p, float n) { p = mod(p, n); vec3 q = fract(vec3(p.xyx) * .1031 + n * .013); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
  float noise(vec2 p, float n) { vec2 i = floor(p), f = fract(p); f = f * f * f * (f * (f * 6. - 15.) + 10.);
    return mix(mix(hash(i, n), hash(i + vec2(1, 0), n), f.x), mix(hash(i + vec2(0, 1), n), hash(i + 1., n), f.x), f.y); }
  float cloud(vec2 p, float n) { float v = 0., k = .5; for (int i = 0; i < 6; i++) { v += k * noise(p * n, n); n *= 2.; k *= .52; } return v; }
  void main() { vec2 w = vec2(cloud(uv, 3.), cloud(uv + .37, 3.)) - .5; c = vec4(cloud(uv + w * .32, 4.), cloud(uv.yx + w.yx * .4 + .5, 3.), 0., 1.); }`];
  const SPACE = [`${SHARED}
  layout(location=0) in vec2 corner; out vec2 p;
  void main() { p = (corner * vec2(.5, -.5) + .5) * view; gl_Position = vec4(corner, 0., 1.); }`, `${SHARED}
  in vec2 p; out vec4 c; uniform sampler2D clouds; uniform vec4 fall; uniform float falling, heard;
  void main() {
    vec2 q = (p - him) / view.y; float far = length(q), s = sin(spin), k = cos(spin);
    vec2 r = mat2(k, s, -s, k) * q;
    float a = texture(clouds, r * .31 + vec2(time * .0011, .2)).r, b = texture(clouds, r * .19 + vec2(.6, time * -.0008)).g;
    float fine = texture(clouds, r * 1.07 + vec2(time * .0009, .7)).r;
    float dust = smoothstep(.42, .86, a * .62 + b * .5) * (.45 + 1.1 * fine), veil = smoothstep(.4, .72, b), lane = smoothstep(.62, .42, a);
    float hit = sound(far), open = smoothstep(.16, .75, far);
    vec3 v = vec3(.075, .13, .29) * (.22 + veil) * (.35 + .65 * open) * (1. - .55 * lane);
    v += mix(low, mid, .35) * dust * (.07 + .19 * open) * (1. - .4 * lane);
    vec3 own = mix(mix(low, mid, .4), cool, hears * .8);
    v += own * exp(-far * 3.1) * (.07 + .34 * dust) * heard;       // the dust near him has his light on it
    v += own * hit * (.03 + .2 * dust) * exp(-far * 1.1);          // and his voice passes through it
    if (falling > 0.) {                                            // now and then, a shooting star
      vec2 way = fall.zw - fall.xy; float on = clamp(dot(p - fall.xy, way) / dot(way, way), 0., 1.);
      v += vec3(1., .93, .82) * falling * on * on * exp(-pow(length(p - fall.xy - way * on) / (.5 + on), 2.));
    }
    vec2 e = (p / view - vec2(.5, .45)) / vec2(1.2, .9);
    vec3 base = mix(bg, vec3(.094, .173, .329), .2 * smoothstep(.35, 1., length(e)));  // what is there without all this (hud.css, body)
    float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715)))) - .5;
    c = vec4(base + v * level + grain / 255., 1.);                 // without the grain such dark colours show steps
  }`];

  function mount(canvas) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "low-power", depth: false, stencil: false });
    if (!gl) return null;
    const compile = ([vertex, fragment]) => {
      const program = gl.createProgram(), known = {};
      for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s));
      }
      gl.linkProgram(program);
      return gl.getProgramParameter(program, gl.LINK_STATUS) ? { program, at: (n) => known[n] ??= gl.getUniformLocation(program, n) } : null;
    };
    const cloud = compile(CLOUD), space = compile(SPACE), star = compile(STAR);
    if (!cloud || !space || !star) return null;
    const buffer = (d) => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); };
    buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    const all = 512, tile = gl.createTexture(), frame = gl.createFramebuffer();
    gl.bindTexture(gl.TEXTURE_2D, tile); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, all, all);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tile, 0);
    gl.viewport(0, 0, all, all); gl.useProgram(cloud.program); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.deleteFramebuffer(frame); gl.deleteProgram(cloud.program);
    buffer(build());
    for (let i = 0; i < 2; i++) { gl.enableVertexAttribArray(i + 1); gl.vertexAttribPointer(i + 1, 4, gl.FLOAT, false, SIZE * 4, i * 16); gl.vertexAttribDivisor(i + 1, 1); }
    gl.blendFunc(gl.ONE, gl.ONE);
    return (s) => {
      gl.viewport(0, 0, canvas.width, canvas.height);
      for (const { program, at } of [space, star]) {
        gl.useProgram(program);
        gl.uniform2f(at("view"), ...s.view); gl.uniform2f(at("him"), ...s.him); gl.uniform1fv(at("ring"), s.ring);
        for (const k of ["px", "time", "level", "spin", "hears", "turned", "warp", "falling", "heard"]) gl.uniform1f(at(k), s[k]);
        gl.uniform4f(at("fall"), ...s.fall); gl.uniform4fv(at("clear"), s.clear);
        for (const k of ["bg", "low", "mid", "high", "cool"]) gl.uniform3f(at(k), ...s.tones[k].map((v) => v / 255));
        if (program === space.program) { gl.disable(gl.BLEND); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }
        else { gl.enable(gl.BLEND); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, STARS + MOTES); }
      }
    };
  }

  const canvas = document.getElementById("deep");
  let paint, level = 0, shown = 0, turned = 0, warp = 0, spin = 0, time = 0, tones = null, words = new Float32Array(CLEAR * 4), looked = 0, still_ = "", heard = [];
  let fall = [0, 0, 1, 1], fell = -99, next = 25;
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); paint = null; });
  canvas.addEventListener("webglcontextrestored", () => { paint = undefined; still_ = ""; });

  /* How much of it there is now: all, less behind the notes as stars and song words, none where something else has the window. */
  function wanted() {
    if (hud.stage.space === false || Place.flying() || hud.game || party.on || inFilm() || document.body.classList.contains("dead") || document.querySelector(".night")) return 0;
    if (core.fell) return 0.25;
    if (core.enter && !core.enter.hit) return core.enter.mend ? 0.2 : 0;  // he brings it with him
    return hud.stage.sky ? 0.3 : lyricsUp() ? 0.55 : hud.state === "offline" ? 0.5 : 1;
  }
  function measure() {  // where the words are
    const is = (c) => document.body.classList.contains(c), found = [];
    for (const el of document.querySelectorAll(`.now, #glance-wx, #glance-timer, .state, .mic, .caption p, #wall-next, .stage .panel, #insides-names.seen button, .song${is("resting") ? "" : ", .home > *"}${is("bare") ? "" : ", .ask, .shelf"}`)) {
      const b = el.getBoundingClientRect();
      if (b.width && b.height && found.length < CLEAR) found.push([b.left, b.top, b.right, b.bottom]);
    }
    words.fill(-9e3); found.forEach((b, i) => words.set(b, i * 4));
  }
  const hex = (v) => [1, 3, 5].map((i) => parseInt(v.slice(i, i + 2), 16) || 0);
  const COLD = [[32, 74, 210], [96, 146, 255], [226, 236, 255]];  // Ultron's

  /* s: how loud he is or what he hears, whether that comes in, how hard he works (0 to 1), the beat, and whether nothing at all is going on */
  function step(now, dt, s) {
    const fixed = still.matches || (!DEMO && Wall.plain), to = wanted();
    level = fixed || hud.game ? to : level + (to - level) * (1 - Math.exp(-dt * (to < level ? 3 : 1.3)));
    if (Math.abs(to - level) < 0.004) level = to;
    canvas.hidden = !level;
    if (!level) { if (canvas.width > 1) canvas.width = canvas.height = 1; heard = []; still_ = ""; return; }  // its memory goes back too
    if (paint === undefined) paint = mount(canvas);
    if (!paint) { canvas.hidden = true; return; }
    const own = core.host === "ultron" ? COLD : core.host === "friday" ? TONES.friday : core.host === "own" ? core.its : core.host === "edith" ? TONES.edith : TONES[hud.stage.colour] || TONES.gold;
    tones ??= own.map((t) => [...t]);
    tones.forEach((t, i) => t.forEach((v, k) => { t[k] = fixed ? own[i][k] : v + (own[i][k] - v) * (1 - Math.exp(-dt * 2)); }));
    warp += (s.effort - warp) * (1 - Math.exp(-dt * (s.effort > warp ? 1.4 : 0.9)));
    if (!fixed) { turned += dt * (0.0042 + 0.075 * warp + 0.012 * s.kick); spin += dt * (0.0016 + 0.012 * warp); time += dt; }
    const loud = fixed ? 0 : Math.min(1.2, Math.max(s.loud, 0.8 * s.kick));
    heard.push([now, loud]); while (heard.length > 220 || (heard.length && now - heard[0][0] > 2600)) heard.shift();
    const lively = loud > 0.02 || warp > 0.02 || s.moving || level !== to || heard.some((h) => h[1] > 0.02) || time - fell < 1;
    if (now - shown < (lively ? 30 : 64)) return;  // the sky turns so slowly that this is plenty
    if (now - looked > 500) { looked = now; measure(); }
    const w = innerWidth, h = innerHeight, fit = Math.min(devicePixelRatio || 1, 1.5, Math.sqrt(PIXELS / (w * h))), wide = Math.round(w * fit), tall = Math.round(h * fit);
    if (fixed) {  // one picture, until something about it changes
      const key = [wide, tall, level, Math.round(core.x), Math.round(core.y), own, words].join();
      if (key === still_) return;
      still_ = key;
    }
    shown = now;
    if (canvas.width !== wide || canvas.height !== tall) { canvas.width = wide; canvas.height = tall; }
    if (time > next && !lively) {  // only while all is quiet
      const x = w * (0.12 + 0.76 * Math.random()), y = h * (0.05 + 0.3 * Math.random()), a = 0.35 + 0.5 * Math.random(), long = h * (0.35 + 0.3 * Math.random()), way = x > w / 2 ? -1 : 1;
      fall = [x, y, x + way * Math.cos(a) * long, y + Math.sin(a) * long]; fell = time; next = time + 40 + 80 * Math.random();
    }
    const gone = Math.min(1, (time - fell) / 0.9), head = [0, 1].map((i) => fall[i] + (fall[i + 2] - fall[i]) * gone), tail = [0, 1].map((i) => fall[i] + (fall[i + 2] - fall[i]) * Math.max(0, gone - 0.35));
    const ring = Float32Array.from({ length: RINGS }, (_, i) => {
      const ago = (s.inward ? RINGS - 1 - i : i) * 62;
      for (let n = heard.length - 1; n >= 0; n--) if (heard[n][0] <= now - ago) return heard[n][1];
      return 0;
    });
    paint({ view: [w, h], him: [core.x, core.y], px: 1 / fit, time: time % 5000, level, spin, turned, warp, hears: core.chill, heard: core.fell ? 0.2 : core.dim, ring, clear: words,
      falling: gone < 1 && fell > 0 ? 0.75 * Math.sin(Math.PI * gone) : 0, fall: [...tail, ...head],
      tones: { bg: hex(getComputedStyle(document.body).getPropertyValue("--bg").trim()), low: tones[0], mid: tones[1], high: tones[2], cool: COOL } });
  }
  const api = { step, build, at(t) { time = t; turned = t * 0.0042; spin = t * 0.0016; } };
  return api;
})();
