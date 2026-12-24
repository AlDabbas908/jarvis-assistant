"use strict";
/* Tonight's sky (jarvis/heavens.py): he opens out into the real stars over the user's head, with the roofs of the town along the
   horizon. What is where was worked out by Jarvis, but for the turning of the sky, which this does by the clock, so it is always right.
   The stars and figures are in heavens.json (tools/heavens.py). Drawn by solid.js. Not the user's notes as stars, which are sky.js. */

const Heavens = (() => {
  const RAD = Math.PI / 180, NONE = [0, 0, 0], COMPASS = ["North", "North-east", "East", "South-east", "South", "South-west", "West", "North-west"];
  const TINTS = [[[150, 185, 255], [232, 241, 255]], [[255, 206, 140], [255, 248, 232]], [[255, 132, 58], [255, 222, 184]]];  // stars are hot and blue, or like the Sun, or cooler
  const LEVEL = 5;  // degrees of the horizon a row of four houses takes
  const toward = (ra, dec) => [Math.cos(dec * RAD) * Math.cos(ra * RAD), Math.cos(dec * RAD) * Math.sin(ra * RAD), Math.sin(dec * RAD)];
  const aloft = (way, high) => [Math.cos(high * RAD) * Math.sin(way * RAD), Math.cos(high * RAD) * Math.cos(way * RAD), Math.sin(high * RAD)];  // east, north, up
  const chance = (n) => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };
  let raw = null, asked = false, meshes = {}, names = [], way = 180, high = 20, zoom = 1, to = null, push = 0, when = 0, done = "", drawn = "", ground = "", facing = "";
  const line = (out, a, b, light, width, turn = Math.random()) => out.push(...a, ...b, ...NONE, light, width, turn);
  const swap = (paint, k, data) => { paint.free(meshes[k]); meshes[k] = data.length ? paint.load(new Float32Array(data)) : null; };

  function arc(out, a, b, light, width) {  // along the dome, not through it
    const d = Math.acos(Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))), n = Math.max(1, Math.ceil(d / 0.07));
    const at = (t) => d < 1e-4 ? a : a.map((v, i) => (Math.sin((1 - t) * d) * v + Math.sin(t * d) * b[i]) / Math.sin(d));
    for (let i = 0; i < n; i++) line(out, at(i / n), at((i + 1) / n), light, width);
  }
  function star(out, q, mag, turn) {
    const light = Math.max(0.42, Math.min(1.6, 1.35 - 0.19 * mag));
    line(out, q, q, light, Math.max(1.25, 3.9 - 0.62 * mag), turn);
    if (mag < 2.2) line(out, q, q, 0.17, 11 - 2.4 * mag, turn);  // the glow round a bright one
  }
  function build(paint) {
    const tints = [[], [], []], sparkle = [], lines = [], dust = [];
    for (let i = 0; i < raw.stars.length; i += 4) {
      const q = toward(raw.stars[i] / 100, raw.stars[i + 1] / 100), mag = raw.stars[i + 2] / 10, hue = raw.stars[i + 3] / 10;
      star(tints[hue < 0.25 ? 0 : hue < 1.1 ? 1 : 2], q, mag);
      if (mag < 3) line(sparkle, q, q, 0.5, Math.max(1.6, 4 - 0.7 * mag));
    }
    for (const s of raw.shapes) for (const p of s[6]) for (let i = 2; i < p.length; i += 2) arc(lines, toward(p[i - 2] / 10, p[i - 1] / 10), toward(p[i] / 10, p[i + 1] / 10), 0.5, 1);
    for (let i = 0; i < raw.dust.length; i += 2) { const q = toward(raw.dust[i] / 10, raw.dust[i + 1] / 10), k = chance(i); line(dust, q, q, 0.16 + 0.2 * k, 1.2 + 2.6 * k * k); }
    tints.forEach((t, i) => { meshes[`stars${i}`] = paint.load(new Float32Array(t)); });
    for (const [k, v] of Object.entries({ sparkle, lines, dust })) meshes[k] = paint.load(new Float32Array(v));
  }
  function moonlight(lit) {  // its lit side to the right; it is turned towards the Sun as it moves
    const w = Math.abs(1 - 2 * lit);
    return `<svg viewBox="-1.1 -1.1 2.2 2.2"><circle r="1"/><path d="M0 -1A1 1 0 0 1 0 1A${w.toFixed(3)} 1 0 0 ${lit > 0.5 ? 1 : 0} 0 -1Z"/></svg>`;
  }
  /* Everything with a name, the ones that matter most first: a name that would lie over an earlier one is left out. */
  function label(c) {
    const list = [], add = (cls, text, q, more = {}) => list.push({ cls, text, q, ...more });
    if (c.find && c.find.ra != null && !c.bodies.some((b) => b.name === c.find.name)) add("found", c.find.name, toward(c.find.ra, c.find.dec));
    for (const m of (c.path && c.path.marks) || []) add("mark", m[2], aloft(m[0], m[1]), { fixed: true, middle: true, drop: -20 });
    for (const b of c.bodies) add(c.find && c.find.name === b.name ? "body found" : "body", b.name, toward(b.ra, b.dec), { moon: b.kind === "moon" ? b.lit : null });
    COMPASS.forEach((n, i) => add(i % 2 ? "way half" : "way", n, aloft(i * 45, 0), { fixed: true, middle: true, drop: 15 }));
    for (const s of raw.shapes) if (c.find && c.find.shape === s[0]) add("shape found", s[1], toward(s[4], s[5]), { middle: true });
    for (const n of raw.names) if (raw.stars[n[0] * 4 + 2] <= 17 && !(c.find && c.find.name === n[1])) add("star", n[1], toward(raw.stars[n[0] * 4] / 100, raw.stars[n[0] * 4 + 1] / 100));
    for (const r of [1, 2]) for (const s of raw.shapes) if (s[3] === r && !(c.find && c.find.shape === s[0])) add("shape", s[1], toward(s[4], s[5]), { middle: true });
    $("heavens-names").innerHTML = list.map((n) => (n.moon != null ? `<i class="moon">${moonlight(n.moon)}</i>` : /found/.test(n.cls) && !n.middle ? '<i class="ring"></i>' : "") + `<span class="${n.cls}">${esc(n.text)}</span>`).join("");
    const els = [...$("heavens-names").children];
    names = list.map((n) => { const mark = els[0].tagName === "I" ? els.shift() : null, el = els.shift(); return { ...n, el, mark, w: el.offsetWidth, h: el.offsetHeight }; });
  }
  /* The matrix that turns a direction (east, north, up) to the screen (right, up, towards us), and the one that first turns the sky by the clock. */
  const camera = () => {
    const [s, c, d, e] = [Math.sin(way * RAD), Math.cos(way * RAD), Math.sin(high * RAD), Math.cos(high * RAD)];
    return [c, -s * d, s * e, -s, -c * d, c * e, 0, e, d];
  };
  function skywards(cam, c) {
    const a = (280.46061838 + 360.98561228785 * (when / 864e5 - 10957.5) + c.lon) * RAD, [s, k, d, e] = [Math.sin(a), Math.cos(a), Math.sin(c.lat * RAD), Math.cos(c.lat * RAD)];
    const columns = [[-s, -d * k, e * k], [k, -d * s, e * s], [0, e, d]];
    return columns.flatMap((q) => Solid.times(cam, q));
  }
  const wide = () => Math.max(innerWidth * 0.5, innerHeight * 0.8);
  const middle = () => innerHeight * 0.43;
  const level = () => Math.asin(Math.max(0.12, Math.min(0.6, (innerHeight * 0.74 - middle()) / wide()))) / RAD;  // how high to look for the horizon to be near the foot of the window
  const nearest = (from, want) => want + Math.round((from - want) / 360) * 360;

  function roofs(cam, x0, y0, R) {  // low houses side by side, a few taller, and now and then a minaret
    const put = (a, h) => { const v = Solid.times(cam, aloft(a, h)); return `${(x0 + v[0] * R).toFixed(1)} ${(y0 - v[1] * R).toFixed(1)}`; };
    const from = Math.ceil((way - 88) / LEVEL), till = Math.floor((way + 88) / LEVEL), skyline = [], lamps = [];
    for (let i = from; i < till; i++) {
      const n = ((i % (360 / LEVEL)) + 360 / LEVEL) % (360 / LEVEL);
      for (let k = 0, a = i * LEVEL; k < 4; k++) {
        const w = LEVEL / 4, h = 0.5 + 1.5 * chance(n * 7 + k) + (chance(n * 3 + k + 50) > 0.88 ? 1.4 : 0);
        skyline.push(put(a, h), put(a + w * 0.96, h));
        if (n % 9 === 4 && k === 2) skyline.push(put(a + w * 0.97, 4.4), put(a + w * 1.03, 5), put(a + w * 1.09, 4.4));
        for (let j = 0; j < 3; j++) if (chance(n * 31 + k * 5 + j) > 0.62) { const la = a + w * (0.2 + 0.28 * j), lh = h * (0.25 + 0.5 * chance(n + k * 3 + j * 11)); lamps.push(`M${put(la, lh)}L${put(la + 0.09, lh)}`); }
        a += w;
      }
    }
    const foot = innerHeight + 40, [svg, path, edge, lamp] = [$("heavens-ground"), ...$("heavens-ground").children];
    svg.setAttribute("viewBox", `0 0 ${innerWidth} ${innerHeight}`);
    path.setAttribute("d", `M-40 ${foot}L-40 ${skyline[0].split(" ")[1]}L${skyline.join("L")}L${innerWidth + 40} ${skyline[skyline.length - 1].split(" ")[1]}L${innerWidth + 40} ${foot}Z`);
    edge.setAttribute("d", `M${skyline.join("L")}`);
    lamp.setAttribute("d", lamps.join(""));
  }
  function words(el) { const range = document.createRange(); range.selectNodeContents(el); return el.hidden ? [] : [range.getBoundingClientRect()]; }
  function place(cam, sky, x0, y0, R, c) {
    const stage = $("stage").getBoundingClientRect(), beside = stage.width && stage.left > innerWidth * 0.4 ? stage.left - 12 : innerWidth, taken = [];
    for (const el of [$("core-state"), $("mic"), $("heard"), $("answer"), ...document.querySelectorAll(".now, .glance")]) for (const q of words(el)) taken.push([q.left, q.top, q.right, q.bottom]);  // what is written there already
    const sun = Solid.times(sky, toward(...c.sun)), moon = names.find((n) => n.moon != null);
    for (const n of names) {
      const v = Solid.times(n.fixed ? cam : sky, n.q), up = n.fixed ? 1 : v[1] * cam[7] + v[2] * cam[8];  // how far above the horizon
      const x = x0 + v[0] * R, y = y0 - v[1] * R + (n.drop || 0), gap = n.moon != null ? 24 : n.mark ? 34 : 13, left = n.middle ? x - n.w / 2 : x + gap + n.w > beside ? x - gap - n.w : x + gap, top = y - n.h / 2;
      let seen = v[2] > 0.1 && up > 0.035 && left > 4 && left + n.w < beside && top > 62 && top + n.h < innerHeight - 70;
      const there = v[2] > 0.1 && up > 0 && x > 0 && x < beside && y > 40;
      if (seen && !/found|body/.test(n.cls)) seen = !taken.some((q) => left < q[2] + 6 && left + n.w > q[0] - 6 && top < q[3] && top + n.h > q[1]);
      if (seen) taken.push([left, top, left + n.w, top + n.h]);
      n.el.style.transform = `translate(${left.toFixed(1)}px, ${top.toFixed(1)}px)`; n.el.style.opacity = seen ? 1 : 0;
      if (n.mark) {
        const tilt = n === moon ? Math.atan2(-(sun[1] - v[1]), sun[0] - v[0]) / RAD : 0;
        n.mark.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%) rotate(${tilt.toFixed(1)}deg)`; n.mark.style.opacity = there ? 1 : 0;
        if (there) taken.push([x - 18, y - 18, x + 18, y + 18]);
      }
    }
  }
  return {
    him: true,
    async load(paint) {
      if (raw || asked) return;
      asked = true;
      try { raw = await (await fetch("heavens.json")).json(); } catch { asked = false; return; }
      if (solid.kind === "heavens" && solid.paint === paint) { solid.grown = still.matches ? 1 : 0; done = ""; this.show(solid.card, true); }
    },
    arrive(c) { way = c.look.way - (still.matches ? 0 : 22); high = Math.max(level(), c.look.high || 0); zoom = 1; push = 0; when = c.at ? c.at * 1000 : Date.now(); done = drawn = ground = ""; this.load(solid.paint); },
    show(c) {
      if (!raw) return;
      if (!meshes.lines) build(solid.paint);
      if (done === String(c.n)) return;
      done = String(c.n); drawn = "";
      to = [nearest(way, c.look.way), Math.max(level(), Math.min(80, c.look.high || 0)), c.find ? 1.15 : 1]; push = 0;
      const bodies = [], chosen = [], path = [];
      for (const b of c.bodies) if (b.kind !== "moon") star(bodies, toward(b.ra, b.dec), Math.min(1, b.mag), 0.3);
      if (c.find && c.find.shape) for (const s of raw.shapes) if (s[0] === c.find.shape) for (const p of s[6]) for (let i = 2; i < p.length; i += 2) arc(chosen, toward(p[i - 2] / 10, p[i - 1] / 10), toward(p[i] / 10, p[i + 1] / 10), 1, 1.7);
      if (c.path) c.path.line.forEach((q, i, all) => { if (i) line(path, aloft(...all[i - 1]), aloft(...q), 1, 2, i / all.length * 0.9); });
      swap(solid.paint, "bodies", bodies); swap(solid.paint, "chosen", chosen); swap(solid.paint, "path", path);
      label(c);
    },
    told(what) {
      const now = to || [way, high, zoom], turn = { left: -45, right: 45, around: 180 }[what], tip = { up: 20, down: -20 }[what];
      if (turn) to = [now[0] + turn, now[1], now[2]];
      else if (tip) to = [now[0], Math.max(level(), Math.min(80, now[1] + tip)), now[2]];
      else if (what === "bigger" || what === "smaller") this.closer(what === "bigger" ? 1.6 : 1 / 1.6);
    },
    drag(dx, dy) { const k = 1 / (wide() * zoom * RAD); to = null; way -= dx * k / Math.max(0.35, Math.cos(high * RAD)); high = Math.max(4, Math.min(88, high + dy * k)); push = -dx * k * 30; },
    closer(k) { const now = to || [way, high, zoom]; to = [now[0], now[1], Math.min(5, Math.max(0.85, now[2] * k))]; },
    frame(s, all, dt, ease, him) {
      const c = s.card;
      if (!meshes.lines || !names.length) { s.grown = 0; s.paint.clear(); return; }
      if (to) { way = ease(way, to[0], 2.2); high = ease(high, to[1], 2.2); zoom = ease(zoom, to[2], 2.2); }
      else if (!s.held && push) { way += push * dt; push *= Math.exp(-dt * 3); if (Math.abs(push) < 0.3) push = 0; }
      const time = c.at ? c.at * 1000 : Date.now(), day = 86164090;
      if (Math.abs(time - when) > day) when = time - (time - when) % day;
      when = Math.abs(time - when) < 1500 ? time : ease(when, time, 1.7);  // another hour: the sky wheels round to it
      const cam = camera(), sky = skywards(cam, c), R = wide() * zoom, x0 = core.x, y0 = middle(), shine = 0.95 * (1 + 0.45 * him.voice + 0.25 * him.kick);
      const cool = (t, k) => t.map((v, i) => v + (COOL[i] - v) * him.hears * k), gold = { body: cool(core.tones[1], 0.7), bright: cool(core.tones[2], 0.7) };
      const f = { ...all, ball: true, view: sky, scale: zoom, centre: [x0 * all.dpr, y0 * all.dpr], reach: wide() * all.dpr }, faded = c.find && c.find.shape ? 0.5 : 1;
      s.paint.draw(f, [
        { mesh: meshes.dust, body: [198, 190, 204], bright: [240, 236, 240], glow: 0.55 * shine }, { ...gold, mesh: meshes.lines, glow: 0.62 * faded * (1 + 0.6 * him.voice + 0.4 * him.hears) },
        ...TINTS.map(([body, bright], i) => ({ mesh: meshes[`stars${i}`], body, bright, glow: shine })), { mesh: meshes.sparkle, body: [255, 236, 206], bright: [255, 255, 255], glow: still.matches ? 0 : 0.3, march: true },
        { mesh: meshes.bodies, body: [255, 214, 150], bright: [255, 250, 238], glow: 1.1 * shine }, { ...gold, mesh: meshes.chosen, glow: 1.1 }, { mesh: meshes.path, view: cam, body: [120, 200, 255], bright: [240, 250, 255], glow: 0.9, march: !still.matches },
      ]);
      const layer = $("heavens"), seen = s.going ? s.grown : Math.max(0, s.grown * 2 - 1);
      layer.style.opacity = seen;
      const at = [way.toFixed(2), high.toFixed(2), zoom.toFixed(3), innerWidth, innerHeight, x0.toFixed(0)].join(), then = `${at} ${Math.round(when / 4000)} ${$("answer").textContent.length}`;
      if (ground !== at) { ground = at; roofs(cam, x0, y0, R); }
      if (drawn !== then) { drawn = then; place(cam, sky, x0, y0, R, c); }
      const look = COMPASS[Math.round((((way % 360) + 360) % 360) / 45) % 8].toLowerCase(), el = $("heavens-facing");
      if (el && (facing !== look || el.textContent === "")) { facing = look; el.textContent = `Facing ${look}`; }
    },
    forget(paint) { for (const m of Object.values(meshes)) paint.free(m); meshes = {}; names = []; done = drawn = ground = ""; $("heavens-names").innerHTML = ""; $("heavens").style.opacity = 0; },
    /* the card beside it */
    html(c) {
      const day = c.at && new Date(c.at * 1000).toDateString() !== new Date().toDateString() ? new Date(c.at * 1000).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }) : "";
      const row = (r) => { const t = `<b>${esc(r.name)}</b><span>${esc(r.where)}</span>`; return `<li${r.later ? ' class="later"' : ""}>${r.say ? `<button type="button" data-say="${esc(r.say)}">${t}</button>` : `<div>${t}</div>`}</li>`; };
      return `<div class="night"><p class="far">${c.at ? esc(c.clock) : "Now"}</p><p class="there">${day ? `${esc(day)}<br>` : ""}Over ${esc(c.over)}<br><span id="heavens-facing"></span></p><ul>${c.rows.map(row).join("")}</ul></div>`;
    },
  };
})();
solid.scenes.heavens = Heavens;
for (const [e, f] of [["pointerdown", "hold"], ["wheel", "wheel"]]) document.body.addEventListener(e, (ev) => { if (solid.kind === "heavens" && !solid.going && !ev.target.closest("button, a, input, .panel, .top, .foot, .home")) solid[f](ev); }, { passive: false });  // the sky is all round him: it is turned anywhere
