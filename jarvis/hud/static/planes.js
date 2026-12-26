"use strict";
/* The planes above, live (jarvis/planes.py): he opens out into a round piece of the sky with the user in the middle, north at the back.
   Each plane flies on between two looks by its own speed and direction. Heights are drawn about three times too tall, or all would lie
   flat. Drawn by solid.js, in one unit for the edge of the circle. */

const Planes = (() => {
  const RAD = Math.PI / 180, NONE = [0, 0, 0], TALL = 0.034;  // a kilometre of height, where one over the ground is 1 / reach
  const LOOK = [-0.32, 0.5, 1];
  let meshes = {}, marks = [], planes = [], yaw = LOOK[0], pitch = LOOK[1], zoom = 1, to = null, push = 0, key = "";
  const line = (out, a, b, light, width, turn = Math.random()) => out.push(...a, ...b, ...NONE, light, width, turn);
  const hoop = (out, r, light, width, y = 0, n = 120) => { for (let i = 0; i < n; i++) { const a = i / n * 2 * Math.PI, b = (i + 1) / n * 2 * Math.PI; line(out, [r * Math.sin(a), y, -r * Math.cos(a)], [r * Math.sin(b), y, -r * Math.cos(b)], light, width); } };
  const outline = (out, p, light, width) => { for (let i = 1; i < p.length; i++) for (const s of [-1, 1]) line(out, [s * p[i - 1][0], p[i - 1][1], p[i - 1][2]], [s * p[i][0], p[i][1], p[i][2]], light, width); };

  function build(paint) {
    const ground = [], beacon = [], jet = [], heli = [], stem = [], trail = [], ring = [], ahead = [];
    for (const [r, light] of [[0.25, 0.4], [0.5, 0.45], [1, 0.9]]) hoop(ground, r, light, r === 1 ? 1.7 : 1);
    hoop(ground, 1.03, 0.25, 3);
    for (let i = 0; i < 72; i++) { const a = i * 5 * RAD, far = i % 18 ? i % 6 ? 1.05 : 1.07 : 1.1; line(ground, [1.03 * Math.sin(a), 0, -1.03 * Math.cos(a)], [far * Math.sin(a), 0, -far * Math.cos(a)], 0.6, 1.1); }
    for (let i = 0; i < 12; i++) { const a = i * 30 * RAD; line(ground, [0.06 * Math.sin(a), 0, -0.06 * Math.cos(a)], [Math.sin(a), 0, -Math.cos(a)], 0.13, 0.9); }
    for (let i = 0; i < 700; i++) { const a = i * 2.39996, r = Math.sqrt((i + 0.5) / 700), q = [r * Math.sin(a), 0, -r * Math.cos(a)]; line(ground, q, q, 0.3, 1.1); }
    line(beacon, NONE, [0, 0.2, 0], 0.7, 1.6, 0.1); line(beacon, NONE, NONE, 1.6, 6, 0.1); line(beacon, NONE, NONE, 0.4, 24, 0.1); hoop(beacon, 0.035, 0.9, 1.4, 0, 32);
    /* An airliner, a unit from nose to tail, flying north. The body in hoops, the wings and tail in outline with ribs. */
    const body = (z) => 0.052 * Math.sqrt(Math.max(0, 1 - Math.max(0, (-0.36 - z) / 0.14) ** 2)) * (z > 0.2 ? Math.max(0.12, 1 - (z - 0.2) / 0.34) : 1);
    const at = (z, i) => [body(z) * Math.cos(i * Math.PI / 4), body(z) * Math.sin(i * Math.PI / 4) + (z > 0.2 ? (z - 0.2) * 0.1 : 0), z];
    for (let k = 0; k < 14; k++) for (let i = 0; i < 8; i++) { const z = -0.5 + k / 13; line(jet, at(z, i), at(z, i + 1), 0.45, 1); if (k < 13) line(jet, at(z, i), at(z + 1 / 13, i), 0.75, 1.1); }
    outline(jet, [[0.05, -0.02, -0.14], [0.47, 0.03, 0.14], [0.47, 0.03, 0.19], [0.2, 0, 0.09], [0.05, -0.02, 0.1]], 1, 1.5); outline(jet, [[0.03, 0.03, 0.36], [0.18, 0.04, 0.46], [0.18, 0.04, 0.5], [0.03, 0.03, 0.46]], 0.9, 1.3);
    for (let k = 1; k < 8; k++) { const t = k / 8, x = 0.05 + 0.42 * t; for (const s of [-1, 1]) line(jet, [s * x, -0.02 + 0.05 * t, -0.14 + 0.28 * t], [s * x, -0.02 + 0.05 * t, t < 0.36 ? 0.1 : 0.09 + 0.1 * (t - 0.36) / 0.64], 0.4, 1); }
    for (const s of [-1, 1]) for (const [a, b] of [[[0.16, -0.05, -0.13], [0.16, -0.05, 0]], [[0.19, -0.05, -0.13], [0.19, -0.05, 0]], [[0.175, -0.07, -0.13], [0.175, -0.07, 0]]]) line(jet, [s * a[0], a[1], a[2]], [s * b[0], b[1], b[2]], 0.9, 1.3);
    for (const [a, b] of [[[0, 0.06, 0.3], [0, 0.2, 0.44]], [[0, 0.2, 0.44], [0, 0.2, 0.5]], [[0, 0.2, 0.5], [0, 0.05, 0.46]]]) line(jet, a, b, 1, 1.5);
    /* and a helicopter */
    for (let k = 0; k < 8; k++) for (let i = 0; i < 8; i++) { const r = (z) => 0.11 * Math.sqrt(Math.max(0, 1 - ((z + 0.15) / 0.26) ** 2)), p = (z, j) => [r(z) * Math.cos(j * Math.PI / 4), r(z) * Math.sin(j * Math.PI / 4), z], z = -0.41 + k * 0.52 / 8; line(heli, p(z, i), p(z, i + 1), 0.5, 1); line(heli, p(z, i), p(z + 0.065, i), 0.75, 1.1); }
    line(heli, [0, 0.04, 0.08], [0, 0.08, 0.5], 1, 1.8); line(heli, [0, 0, 0.44], [0, 0.2, 0.52], 1, 1.5); line(heli, [0, 0.1, -0.13], [0, 0.17, -0.13], 1, 1.5); hoop(heli, 0.44, 0.7, 1.2, 0.17, 40);
    for (let i = 0; i < 4; i++) { const a = i * Math.PI / 2 + 0.5; line(heli, [0, 0.17, -0.13], [0.44 * Math.sin(a), 0.17, -0.44 * Math.cos(a)], 0.9, 1.3); }
    for (const s of [-1, 1]) line(heli, [s * 0.09, -0.15, -0.33], [s * 0.09, -0.15, 0.08], 0.9, 1.3);
    for (let i = 0; i < 10; i++) line(stem, [0, i / 10, 0], [0, (i + 0.55) / 10, 0], 0.5, 1);
    for (let i = 0; i < 16; i++) line(trail, [0, 0, i / 16], [0, 0, (i + 1) / 16], 1.05 * (1 - i / 16) ** 1.4, 2.2 - i / 10);
    for (let i = 0; i < 24; i++) line(ahead, [0, 0, -i / 24], [0, 0, -(i + 0.5) / 24], 0.8 * (1 - i / 30), 1.3, i / 24);
    hoop(ring, 1, 0.9, 1.4, 0, 40);
    for (const [k, v] of Object.entries({ ground, beacon, jet, heli, stem, trail, ring, ahead })) meshes[k] = paint.load(new Float32Array(v));
  }
  /* Where it is now, in the circle: right (east), up, and towards us (south). */
  function where(p, c, late) {
    const s = Math.min(75, Math.max(0, (Date.now() / 1000 - c.at))), km = p.track == null ? 0 : p.speed * s / 3600, a = (p.track || 0) * RAD;
    return [(p.x + km * Math.sin(a)) / c.reach, Math.max(0, (p.up + p.climb * s / 60) / 1000) * TALL, -(p.y + km * Math.cos(a)) / c.reach];
  }
  const turned = (track) => { const s = Math.sin((track || 0) * RAD), c = Math.cos((track || 0) * RAD); return [c, 0, s, 0, 1, 0, -s, 0, c]; };
  const stretched = (m, k) => m.map((v, i) => i > 5 ? v * k : v);

  function names(c) {
    const list = [...c.planes].sort((a, b) => (b.id === c.on) - (a.id === c.on)).map((p) => ({ id: p.id, cls: p.id === c.on ? "on" : "", html: `<b>${esc(p.name)}</b>${p.from ? `<small>${esc(p.from)} → ${esc(p.to)}</small>` : p.id === c.on ? "<small>Route not known</small>" : ""}` }));
    for (const [n, x, y] of [["North", 0, 1], ["East", 1, 0], ["South", 0, -1], ["West", -1, 0]]) list.push({ cls: "way", html: n, at: [x * 1.17, 0, -y * 1.17] });
    list.push({ cls: "you", html: esc(c.over), at: [0, 0, 0.075] });
    for (const [n, x, y] of c.towns) list.push({ cls: "town", html: esc(n), at: [x / c.reach, 0, -y / c.reach], dot: true });
    for (const r of [25, 50]) list.push({ cls: "far", html: `${r} km`, at: [r / c.reach * 0.707, 0, r / c.reach * 0.707] });
    const now = JSON.stringify(list);
    if (now === key) return;
    key = now;
    $("planes-names").innerHTML = list.map((n) => `<span class="${n.cls}">${n.html}</span>`).join("");
    marks = list.map((n, i) => { const el = $("planes-names").children[i]; return { ...n, el, w: el.offsetWidth, h: el.offsetHeight }; });
  }
  /* The names beside their places. One that would lie over an earlier one stands on another side of its plane, or is left out. */
  function label(s, view, x0, y0, R, spots) {
    const stage = $("stage").getBoundingClientRect(), beside = stage.width && stage.left > innerWidth * 0.4 ? stage.left - 12 : innerWidth, taken = [], seen = s.going ? s.grown : Math.max(0, s.grown * 2 - 1);
    for (const el of [$("core-state"), $("answer"), $("heard"), ...document.querySelectorAll(".now, .glance")]) { if (el.hidden || !el.textContent.trim()) continue; const range = document.createRange(); range.selectNodeContents(el); const q = range.getBoundingClientRect(); if (q.width) taken.push([q.left, q.top, q.right, q.bottom]); }
    const screen = (q) => { const v = Solid.times(view, q).map((n) => n * zoom), near = 4.2 / (4.2 - v[2]); return [x0 + v[0] * near * R, y0 - v[1] * near * R]; };
    for (const p of spots) { const [x, y] = screen(p.q); p.on = [x, y]; taken.push([x - 21, y - 14, x + 21, y + 14]); }
    for (const n of marks) {
      const p = n.id && spots.find((q) => q.id === n.id), [x, y] = p ? p.on : n.at ? screen(n.at) : [-999, 0], gap = p ? n.cls ? 46 : 24 : 9;
      const ways = p || n.dot ? [[x + gap, y - n.h / 2], [x - gap - n.w, y - n.h / 2], [x - n.w / 2, y - gap - n.h], [x - n.w / 2, y + gap]] : [[x - n.w / 2, y - n.h / 2]];
      const free = ways.find(([l, t]) => l > 6 && l + n.w < beside && t > 58 && t + n.h < innerHeight - 60 && !taken.some((q) => l < q[2] + 3 && l + n.w > q[0] - 3 && t < q[3] && t + n.h > q[1]));
      const on = free || (n.cls === "on" ? ways[0] : null);
      if (on) { taken.push([on[0], on[1], on[0] + n.w, on[1] + n.h]); n.el.style.transform = `translate(${on[0].toFixed(1)}px, ${on[1].toFixed(1)}px)`; }
      n.el.style.opacity = on ? seen : 0;
    }
  }
  return {
    him: true,
    arrive() { [yaw, pitch, zoom] = LOOK; if (!still.matches) yaw -= 0.5; to = [...LOOK]; push = 0; key = ""; planes = []; if (!meshes.jet) build(solid.paint); },
    show(c) {
      const old = new Map(planes.map((p) => [p.id, p]));
      planes = c.planes.map((p) => ({ ...p, q: old.has(p.id) ? old.get(p.id).q : where(p, c), size: old.has(p.id) ? old.get(p.id).size : 0 }));
      const dots = [];
      for (const [, x, y] of c.towns) { const q = [x / c.reach, 0, -y / c.reach]; line(dots, q, q, 0.9, 2.2); line(dots, q, q, 0.25, 8); }
      solid.paint.free(meshes.towns); meshes.towns = dots.length ? solid.paint.load(new Float32Array(dots)) : null;
      names(c);
    },
    told(what) {
      const now = to || [yaw, pitch, zoom], turn = { left: 0.8, right: -0.8 }[what];
      if (turn) to = [now[0] + turn, now[1], now[2]];
      else if (what === "up") to = [now[0], 1.45, now[2]]; else if (what === "down") to = [now[0], 0.12, now[2]];
      else if (what === "bigger" || what === "smaller") this.closer(what === "bigger" ? 1.5 : 1 / 1.5);
    },
    drag(dx, dy) { to = null; yaw += dx * 0.006; pitch = Math.max(0.06, Math.min(1.5, pitch + dy * 0.006)); push = dx * 0.006 * 30; },
    closer(k) { const now = to || [yaw, pitch, zoom]; to = [now[0], now[1], Math.min(2.6, Math.max(0.7, now[2] * k))]; },
    frame(s, all, dt, ease, him) {
      const c = s.card;
      if (!meshes.jet) return;
      if (to) { yaw = ease(yaw, to[0], 2.2); pitch = ease(pitch, to[1], 2.2); zoom = ease(zoom, to[2], 2.2); }
      else if (!s.held && push) { yaw += push * dt; push *= Math.exp(-dt * 3); if (Math.abs(push) < 0.01) push = 0; }
      const stage = $("stage").getBoundingClientRect(), room = stage.width && stage.left > innerWidth * 0.4 ? stage.left : innerWidth, x0 = room / 2, y0 = innerHeight * 0.42, R = Math.min(room * 0.34, innerHeight * 0.5), view = Solid.view(yaw, pitch);
      const cool = (t, k) => t.map((v, i) => v + (COOL[i] - v) * him.hears * k), gold = { body: cool(core.tones[1], 0.7), bright: cool(core.tones[2], 0.7) }, live = 1 + 0.45 * him.voice + 0.2 * him.kick;
      const each = [{ ...gold, mesh: meshes.ground, glow: 0.62 * live }, { ...gold, mesh: meshes.towns, glow: 0.8 }, { ...gold, mesh: meshes.beacon, glow: 0.9 * live }];
      for (const p of planes) {
        const q = where(p, c), on = p.id === c.on, small = Math.min(1, 6 / Math.max(6, planes.length)) * 0.05 + 0.05, turn = turned(p.track);
        p.q = p.q.map((v, i) => Math.hypot(...q.map((n, k) => n - p.q[k])) > 0.3 ? q[i] : ease(v, q[i], 2)); p.size = ease(p.size, on ? 0.19 : small, 4);
        const glow = on ? 1.35 * live : 0.85, lit = on ? { body: gold.body, bright: [255, 252, 240] } : gold, foot = [p.q[0], 0, p.q[2]];
        each.push({ ...lit, mesh: p.turns ? meshes.heli : meshes.jet, turn, gone: p.q, swell: p.size, glow }, { ...gold, mesh: meshes.stem, turn: [1, 0, 0, 0, p.q[1], 0, 0, 0, 1], gone: foot, glow: on ? 0.9 : 0.45 }, { ...gold, mesh: meshes.ring, gone: foot, swell: on ? 0.03 : 0.012, glow: on ? 1 : 0.6 });
        if (p.track != null && p.speed > 60) {
          const behind = p.q.map((v, i) => v + turn[6 + i] * p.size * 0.5), before = p.q.map((v, i) => v - turn[6 + i] * p.size * 0.6);
          each.push({ ...lit, mesh: meshes.trail, turn: stretched(turn, p.speed / 60 * 1.5 / c.reach), gone: behind, glow: on ? 1.1 : 0.7 });
          if (on) each.push({ body: [120, 200, 255], bright: [240, 250, 255], mesh: meshes.ahead, turn: stretched(turn, 0.34), gone: before, glow: 0.9, march: !still.matches });
        }
      }
      s.paint.draw({ ...all, view, scale: zoom, centre: [x0 * all.dpr, y0 * all.dpr], reach: R * all.dpr, mid: [0, 0.12, 0] }, each);
      label(s, view, x0, y0 + 0.12 * R * zoom * Math.cos(pitch), R, planes);
    },
    forget(paint) { for (const m of Object.values(meshes)) paint.free(m); meshes = {}; planes = []; marks = []; key = ""; $("planes-names").innerHTML = ""; },
    /* the card beside it */
    html(c) {
      const on = c.planes.find((p) => p.id === c.on), up = (p) => p.up >= 1000 ? `${(Math.round(p.up / 100) * 100).toLocaleString("en")} m up` : `${Math.max(50, Math.round(p.up / 50) * 50)} m up`;
      const row = (p) => { const t = `<b>${esc(p.name)}</b><span>${p.from ? `${esc(p.from)} → ${esc(p.to)}` : esc(p.where)}</span>`; return `<li>${p.say ? `<button type="button" data-say="${esc(p.say)}">${t}</button>` : `<div>${t}</div>`}</li>`; };
      const first = on ? `<p class="flight">${esc(on.name)}</p>${on.from ? `<dl><dt>From</dt><dd>${esc(on.from)}</dd><dt>To</dt><dd>${esc(on.to)}</dd></dl>` : '<p class="there">Where it’s from and going isn’t known</p>'}<p class="there">${on.kind ? `${esc(on.kind)}<br>` : ""}${up(on)}${on.climb > 120 ? ", climbing" : on.climb < -120 ? ", coming down" : ""}${on.speed ? `<br>${on.speed.toLocaleString("en")} km/h` : ""}</p>` : `<p class="there">${c.planes.length ? "" : `No planes within ${c.reach} km that say where they are`}</p>`;
      const rest = c.planes.filter((p) => p !== on), site = { "adsb.lol": "https://www.adsb.lol", "adsb.fi": "https://adsb.fi" }[c.from];
      return `<div class="night air">${first}${rest.length ? `<ul>${rest.slice(0, 5).map(row).join("")}</ul>` : ""}${rest.length > 3 ? `<p class="there">${c.planes.length} planes in all</p>` : ""}<p class="source">${c.late ? `Can’t look just now. This is from ${esc(c.clock)}.` : "Live"}${site ? ` from <a href="${site}" target="_blank" rel="noopener noreferrer">${esc(c.from)}</a>` : ""}. Routes go by the flight number.</p></div>`;
    },
  };
})();
solid.scenes.planes = Planes;
for (const [e, f] of [["pointerdown", "hold"], ["wheel", "wheel"]]) document.body.addEventListener(e, (ev) => { if (solid.kind === "planes" && !solid.going && !ev.target.closest("button, a, input, .panel, .top, .foot, .home")) solid[f](ev); }, { passive: false });  // it is turned anywhere, as the sky is
