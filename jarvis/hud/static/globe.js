"use strict";
/* The globe he turns into (jarvis/globe.py): "how far is London?" The land, coasts and borders are Natural Earth's, in world.json.
   He is still himself: it glows as he speaks and turns blue at the edge while he listens. Drawn by solid.js. */

const Globe = (() => {
  const RAD = Math.PI / 180, NONE = [0, 0, 0], LIGHT = [[255, 164, 44], [255, 236, 190]];
  const on = (lon, lat, r = 1) => [r * Math.cos(lat * RAD) * Math.sin(lon * RAD), r * Math.sin(lat * RAD), r * Math.cos(lat * RAD) * Math.cos(lon * RAD)];
  let world = null, asked = false, meshes = {}, land = "", ways = "", lon = 20, lat = 15, zoom = 1, to = null, spin = true, push = 0, marks = [];
  const cache = [];
  const line = (out, a, b, light, width, turn = 1) => out.push(...a, ...b, ...NONE, light, width, turn);

  /* the great circle between two places, lifted off the ground in the middle */
  function way([lon1, lat1], [lon2, lat2]) {
    const a = on(lon1, lat1), b = on(lon2, lat2), d = Math.acos(Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])));
    return Array.from({ length: 73 }, (_, i) => {
      const t = i / 72, p = Math.sin((1 - t) * d) / (Math.sin(d) || 1), q = Math.sin(t * d) / (Math.sin(d) || 1), up = 1 + Math.min(0.2, d * 0.14) * Math.sin(t * Math.PI);
      return (d < 1e-4 ? a : a.map((v, k) => p * v + q * b[k])).map((v) => v * up);
    });
  }
  function unpack(arc) { const out = []; let x = 0, y = 0; for (let i = 1; i < arc.length; i += 2) { x += arc[i]; y += arc[i + 1]; out.push(on(x / 50, y / 50)); } return out; }
  function build(paint) {
    const grid = [], ground = [], coast = [], border = [], rim = [], arcs = [];
    for (let m = -180; m < 180; m += 15) for (let p = -80; p < 80; p += 5) line(grid, on(m, p), on(m, p + 5), 0.17, 0.9, Math.random());
    for (let p = -75; p <= 75; p += 15) for (let m = -180; m < 180; m += 5) line(grid, on(m, p), on(m + 5, p), p ? 0.17 : 0.3, 0.9, Math.random());
    for (let i = 0; i < world.dots.length; i += 3) { const q = on(world.dots[i] / 10, world.dots[i + 1] / 10); line(ground, q, q, 0.8, 1.3, Math.random()); }
    world.arcs.forEach((arc, n) => { const p = cache[n] ??= unpack(arc), out = arc[0] ? border : coast; for (let i = 1; i < p.length; i++) line(out, p[i - 1], p[i], arc[0] ? 0.4 : 0.85, arc[0] ? 0.9 : 1.2, Math.random()); });
    const hoop = (out, r, from, till, light, width) => { for (let a = from; a < till; a += 0.05) line(out, [r * Math.cos(a), r * Math.sin(a), 0.4], [r * Math.cos(Math.min(till, a + 0.05)), r * Math.sin(Math.min(till, a + 0.05)), 0.4], light, width, Math.random()); };
    hoop(rim, 1, 0, 6.2832, 0.9, 1.6); hoop(rim, 1.012, 0, 6.2832, 0.3, 4);
    for (const [a, b] of [[0.1, 0.9], [2.2, 2.7], [3.6, 4.6]]) hoop(arcs, 1.09, a, b, 0.8, 3);
    for (let a = 0; a < 6.28; a += 0.0873) line(arcs, [1.13 * Math.cos(a), 1.13 * Math.sin(a), 0.4], [1.145 * Math.cos(a), 1.145 * Math.sin(a), 0.4], 0.45, 1, Math.random());
    for (const [k, v] of Object.entries({ grid, ground, coast, border, rim, arcs })) meshes[k] = paint.load(new Float32Array(v));
  }
  function swap(paint, k, data) { paint.free(meshes[k]); meshes[k] = data.length ? paint.load(new Float32Array(data)) : null; }
  const nearest = (from, want) => want + Math.round((from - want) / 360) * 360;
  return {
    him: true, on, way,
    async load(paint) {
      if (world || asked) return;
      asked = true;
      try { world = await (await fetch("world.json")).json(); } catch { asked = false; return; }
      if (solid.kind === "globe" && solid.paint === paint) { solid.grown = still.matches ? 1 : 0; ways = land = ""; this.show(solid.card, true); }
    },
    arrive(c) { lon = c.look ? c.look[0] - 70 : -20; lat = c.look ? c.look[1] * 0.5 : 15; zoom = 0.9; push = 0; ways = land = ""; this.load(solid.paint); },
    show(c, fresh) {
      if (!world) return;
      const paint = solid.paint;
      if (!meshes.coast) build(paint);
      const there = JSON.stringify([c.look, c.marks, c.routes, c.land]);
      if (fresh || there !== this.there) { this.there = there; spin = !c.look; if (c.look) to = [nearest(lon, c.look[0]), c.look[1], c.look[2]]; else to = [null, 15, 1]; }
      if (land !== (c.land || "")) {
        land = c.land || "";
        const out = [], n = world.lands.map((l, i) => l[0] === land ? i : -1).filter((i) => i >= 0);
        if (land) for (const i of n) for (const a of world.lands[i][1]) { const p = cache[a] ??= unpack(world.arcs[a]); for (let k = 1; k < p.length; k++) line(out, p[k - 1], p[k], 1.1, 2, Math.random()); }
        for (let i = 0; land && i < world.dots.length; i += 3) if (n.includes(world.dots[i + 2])) { const q = on(world.dots[i] / 10, world.dots[i + 1] / 10); line(out, q, q, 1.3, 2.4, Math.random()); }
        swap(paint, "land", out);
      }
      const key = JSON.stringify([c.marks, c.routes]);
      if (ways !== key) {
        ways = key; marks = c.marks || [];
        const out = [], spots = [];
        for (const [a, b] of c.routes || []) { const p = way(marks[a].slice(1), marks[b].slice(1)); for (let i = 1; i < p.length; i++) line(out, p[i - 1], p[i], 1, 2, i / 73 * 0.9); }
        for (const m of marks) { const q = on(m[1], m[2], 1.002); line(spots, q, q, 1.4, 4.5, 0.4); line(spots, q, q, 0.25, 13, 0.4); }
        swap(paint, "ways", out); swap(paint, "spots", spots);
        $("globe-names").innerHTML = marks.map((m) => `<span>${esc(m[0])}</span>`).join("");
      }
    },
    told(what) {
      const step = 34 / zoom, now = to && to[0] != null ? to : [lon, lat, to ? to[2] : zoom];
      if (what === "spin") { spin = true; to = [null, now[1], Math.min(now[2], 1.2)]; }
      else if (what === "stop") { spin = false; push = 0; to = null; }
      else if (what === "bigger" || what === "smaller") to = [now[0], now[1], Math.min(9, Math.max(0.8, now[2] * (what === "bigger" ? 1.7 : 1 / 1.7)))];
      else { const [x, y] = { left: [step, 0], right: [-step, 0], up: [0, step], down: [0, -step] }[what] || [0, 0]; spin = false; to = [now[0] + x, Math.max(-85, Math.min(85, now[1] + y)), now[2]]; }
    },
    drag(dx, dy) { const k = 57.3 / (core.r * zoom); to = null; spin = false; lon -= dx * k; lat = Math.max(-88, Math.min(88, lat + dy * k)); push = -dx * k * 30; },
    closer(k) { const now = to || [lon, lat, zoom]; to = [now[0], now[1], Math.min(9, Math.max(0.8, now[2] * k))]; },
    frame(s, all, dt, ease, him) {
      if (!meshes.coast) { s.grown = 0; s.paint.clear(); return; }
      if (to) {
        if (to[0] != null) lon = ease(lon, to[0], 2.2);
        lat = ease(lat, to[1], 2.2); zoom = ease(zoom, to[2], 2.2);
      }
      if (spin && !s.held && !still.matches) lon -= 5 * dt;
      if (!s.held && push) { lon += push * dt; push *= Math.exp(-dt * 3); if (Math.abs(push) < 0.3) push = 0; }
      const R = core.r * 1.04 * (1 + 0.012 * him.breath + 0.03 * him.voice), view = Solid.view(-lon * RAD, lat * RAD), tone = (t, k) => t.map((v, i) => v + (COOL[i] - v) * him.hears * k);
      const body = tone(core.tones[1], 0.35), bright = tone(core.tones[2], 0.35), base = { body, bright, view, scale: zoom, lens: true }, deep = Math.max(0.35, 1 - (zoom - 1) * 0.12);
      const f = { ...all, ball: true, view, scale: zoom, centre: [core.x * all.dpr, core.y * all.dpr], reach: R * all.dpr }, life = 0.72 * (1 + 0.5 * him.voice);
      s.paint.draw(f, [
        { ...base, mesh: meshes.grid, glow: life * 0.8 }, { ...base, mesh: meshes.ground, glow: life * 0.62 * deep }, { ...base, mesh: meshes.border, glow: life * Math.min(1, 0.35 + zoom * 0.2) }, { ...base, mesh: meshes.coast, glow: life * 0.8 },
        { ...base, mesh: meshes.land, glow: life }, { ...base, mesh: meshes.ways, glow: 0.95, march: !still.matches, lens: true, bright: [255, 250, 235] }, { ...base, mesh: meshes.spots, glow: 1, bright: [255, 252, 244] },
        { mesh: meshes.rim, view: [1, 0, 0, 0, 1, 0, 0, 0, 1], scale: 1, body: tone(core.tones[1], 1), bright: tone(core.tones[2], 0.8), glow: 0.7 + 0.8 * him.voice + 0.5 * him.kick },
        { mesh: meshes.arcs, view: [Math.cos(s.time * 0.12), Math.sin(s.time * 0.12), 0, -Math.sin(s.time * 0.12), Math.cos(s.time * 0.12), 0, 0, 0, 1], scale: 1, body: tone(core.tones[1], 1), bright: tone(core.tones[2], 1), glow: 0.6 + 0.6 * him.voice },
      ]);
      const names = $("globe-names").children, taken = [];
      marks.map((m, i) => [Solid.times(view, on(m[1], m[2])), names[i]]).forEach(([v, el]) => {
        if (!el) return;
        const x = v[0] * zoom, y = -v[1] * zoom, seen = s.grown > 0.8 && !s.going && v[2] > 0.08 && Math.hypot(x, y) < 1.02, left = x < -0.1, px = core.x + x * R + (left ? -14 : 14);
        let py = core.y + y * R;
        if (seen) { for (const q of taken) if (q.left === left && Math.abs(q.y - py) < 24 && Math.abs(q.x - px) < 170) py = q.y + (py < q.y ? -24 : 24); taken.push({ left, x: px, y: py }); }
        el.style.transform = `translate(${px.toFixed(1)}px, ${py.toFixed(1)}px) translate(${left ? "-100%" : "0"}, -50%)`; el.style.opacity = seen ? 1 : 0;
      });
    },
    forget(paint) { for (const m of Object.values(meshes)) paint.free(m); meshes = {}; ways = land = ""; marks = []; $("globe-names").innerHTML = ""; },
    /* the card beside it */
    html(c) {
      const f = c.facts || {};
      return (f.big ? `<p class="far">${esc(f.big)}</p>` : "") + (f.lines || []).map((l) => `<p class="there">${esc(l)}</p>`).join("") +
        (c.trips ? `<div class="rows">${c.trips.map((t) => `<div class="row"><b>${esc(t.place)}</b><span class="fig">${esc(t.far)}</span><span class="soft">${esc(t.when)}</span></div>`).join("")}</div>` : "") +
        (c.news ? `<ul class="stories">${c.news.map((n) => `<li><b>${esc(n.title)}</b><small>${esc(n.source)}, ${esc(n.at)}</small></li>`).join("")}</ul>` : "");
    },
  };
})();
solid.scenes.globe = Globe;
