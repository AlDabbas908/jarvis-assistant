"use strict";
/* The user in a place (place.js, place_draw.js): where they are, how they fly, and the names of what there is to see.

   Left alone it drifts from one spot to the next. Any key, the mouse, a controller or a word takes over: W A S D or the arrows, Q and E or Space and Shift for
   down and up, drag to look round, the wheel for how fast. "Walk" keeps the eyes at a person's height, and out of `walls: [[x1, z1, x2, z2]]`.
   A spot is something to look at from a little way off, or with `look: [x, y, z]` a place to stand (its name is over that, or at `over: [x, y, z]`), and `via: [[x, z]]` is the way there. One that is `veiled`
   keeps its name to itself, and what its `thing` names is not drawn. `Place.near(spot)` is called when they come to one on their own. */
window.Place = (() => {
  const EYE = 1.68, HOME = 520, SPEEDS = [2.5, 6, 14, 30, 62], TAU = Math.PI * 2, { clamp, ramp, mix } = Land;
  const canvas = $("place"), names = $("place-names");
  let paint, card = null, world = null, earth = null, key = "", raw = "", wave = 0, building = false, leaving = false, time = 0, done = 0, shut = "";
  let eye = [0, 20, 0], vel = [0, 0, 0], yaw = 0, pitch = 0, roll = 0, turning = 0, gear = 2, cruise = 0, trip = null, tour = null, walking = false, held = {}, dragging = false, busy = 0, scale = 1, slow = 0, labels = [], by = null, brought = false, own = null;
  const way = (a, b = 0) => [Math.sin(a) * Math.cos(b), Math.sin(b), -Math.cos(a) * Math.cos(b)], short = (a) => ((a + Math.PI) % TAU + TAU) % TAU - Math.PI, still_ = () => still.matches;
  const EMPTY = { sky: { top: "#05070d", low: "#0a0d16", sun: "#000000", way: 0, high: 40, light: 0, stars: 0, clouds: 0, aurora: 0, size: 0.03 }, haze: { colour: "#05070d", far: 260 }, land: { form: "flat", high: 1, rough: 0, seed: 1, low: "#05070d", top: "#05070d", steep: "#05070d" }, water: null, air: null, things: [], spots: [], move: "fly", start: [0, 60, 0] };

  /* ---------- what the display shows ---------- */
  function stage(s) {
    const c = !inFilm() && s.panels.includes("card") && s.card && s.card.kind === "place" ? s.card : null;
    document.body.classList.toggle("placed", !!c);
    if (!c) { leaving = !!world; return; }
    leaving = false;
    if (paint === undefined) {
      paint = PlaceDraw.mount(canvas);
      canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); paint = null; world = null; key = raw = ""; }, { once: true });
      canvas.addEventListener("webglcontextrestored", () => { paint = undefined; stage(hud.stage); }, { once: true });
    }
    card = c; if (!paint) return;
    const p = c.place || EMPTY, fresh = c.key !== key, made = JSON.stringify([p.land, p.water, p.things, p.air, p.start]);
    if (fresh || made !== raw) {
      const first = fresh || building || !world; raw = made; key = c.key; building = !c.place;
      world = { ...p, keep: Land.pads(p) }; earth = Land.ground(p.land, world.keep, p.water); wet(); paint.load(world, earth, Land.settle(world, earth));
      if (first) arrive(p); else { eye[1] = Math.max(eye[1], floor(eye[0], eye[2])); trip = tour = null; }
      if (still_()) wave = 9e3;
    } else if (p !== world.from) { Object.assign(world, p); wet(); paint.light(world); }
    world.from = p; if (c.spots) world.spots = c.spots;  // veiled, or named again, with nothing built anew
    walking = p.move === "walk" ? true : fresh ? false : walking;
    label();
    const o = c.order || { n: 0 };
    if (fresh) done = o.n; else if (o.n !== done) { done = o.n; told(o.do, o.to, o.by); }
  }
  const wet = () => { if (world.water) world.water = { ...world.water, level: earth.level }; };
  function arrive(p) {
    const [x, z, a = 0] = p.start; wave = building ? 0 : 1; vel = [0, 0, 0]; cruise = turning = 0; trip = null; by = null; walking = p.move === "walk"; gear = walking ? 1 : 2;
    yaw = a * Math.PI / 180; pitch = walking ? 0 : -0.1; eye = [x, floor(x, z) + (walking ? 0 : building ? 14 : 13), z]; tour = !walking && !building && !still_() ? route() : null;
  }
  const floor = (x, z) => { const w = world.water, y = Math.max(earth.at(x, z), w && w.kind !== "clouds" ? w.level : -1e9); return (y < -8e3 ? -400 : y) + EYE; };
  const where = (s) => { const x = s.x ?? s.at[0], z = s.z ?? s.at[2], y = s.y ?? (s.at ? s.at[1] : null); return [x, y ?? Math.max(earth.at(x, z), world.water ? world.water.level : -300) + (s.lift || 0), z]; };
  /* From where a spot is best seen: a little way off, on the side one comes from, over the ground between. */
  function view(s, from = eye) {
    if (s.look) return { at: where(s), look: s.look };
    const q = where(s), size = clamp(s.size || 8, 2, 90), high = s.high || size, off = 5 + size * 1.7 + high * 0.35, a = s.from != null ? s.from * Math.PI / 180 : Math.atan2(from[0] - q[0], from[2] - q[2]);
    const at = [q[0] + Math.sin(a) * off, 0, q[2] + Math.cos(a) * off]; at[1] = Math.max(q[1] + high * 0.62 + 2, floor(at[0], at[2]) + 1.5);
    return { at, look: [q[0], q[1] + high * 0.45, q[2]] };
  }
  const facing = (at, look) => { const d = look.map((v, i) => v - at[i]); return [Math.atan2(d[0], -d[2]), Math.atan2(d[1], Math.hypot(d[0], d[2]))]; };
  function curve(p, t) {
    const n = p.length - 1, i = clamp(Math.floor(t * n), 0, n - 1), f = t * n - i, [a, b, c, d] = [p[i - 1] || p[i], p[i], p[i + 1], p[i + 2] || p[i + 1]];
    return b.map((v, j) => v + 0.5 * f * (c[j] - a[j] + f * (2 * a[j] - 5 * v + 4 * c[j] - d[j] + f * (3 * (v - c[j]) + d[j] - a[j]))));
  }
  /* A slow way past every spot and round again, or on ahead where there are none. */
  function route() {
    const spots = world.spots.filter((s) => !s.look), points = [[...eye]];
    for (const s of spots) points.push([...view(s, points.at(-1)).at]);
    if (points.length < 3) for (const a of [0.5, 1.6, 2.8, 4]) { const x = Math.sin(a + yaw) * 150, z = -Math.cos(a + yaw) * 150; points.push([x, floor(x, z) + 14, z]); }
    points.push([...points[0]]); let long = 0; for (let i = 1; i < points.length; i++) long += Math.hypot(...points[i].map((v, k) => v - points[i - 1][k]));
    return { points, spots, at: 0, long, since: 0 };
  }
  function go(s) {
    if (!s) return;
    const v = view(s), points = [[...eye]], far = Math.hypot(v.at[0] - eye[0], v.at[2] - eye[2]);
    if (s.via) for (const [x, z] of s.via) points.push([x, v.at[1], z]);
    else if (!walking && far > 30) { const m = [mix(eye[0], v.at[0], 0.5), 0, mix(eye[2], v.at[2], 0.5)]; let high = Math.max(eye[1], v.at[1]); for (let t = 0.1; t < 1; t += 0.1) high = Math.max(high, floor(mix(eye[0], v.at[0], t), mix(eye[2], v.at[2], t)) + 5); m[1] = high + Math.min(18, far * 0.05); points.push(m); }
    points.push(v.at); let long = 0; for (let i = 1; i < points.length; i++) long += Math.hypot(...points[i].map((q, k) => q - points[i - 1][k]));
    trip = { points, look: v.look, t: still_() ? 1 : 0, takes: s.via || walking ? clamp(long / 3.4, 1, 14) : clamp(1.4 + long / 60, 1.6, 6.5), spot: s, from: [yaw, pitch] }; tour = null; cruise = 0; vel = [0, 0, 0]; by = s; brought = true;
  }
  const named = (name) => name && name.name ? name : world.spots.find((s) => s.name.toLowerCase() === String(name || "").toLowerCase());
  function told(what, to, much) {
    if (!world) return; if (what !== "go") { trip = null; if (!["faster", "slower"].includes(what)) tour = null; } touched();
    const level = () => { if (!cruise) cruise = 1; }, quarter = (much || 45) * Math.PI / 180;
    if (what === "go") go(named(to));
    else if (what === "tour") tour = walking || still_() ? null : route();
    else if (what === "forward") cruise = 1; else if (what === "back") cruise = -0.6;
    else if (what === "stop") { cruise = turning = 0; vel = [0, 0, 0]; }
    else if (what === "faster" || what === "slower") { gear = clamp(gear + (what === "faster" ? 1 : -1), 0, SPEEDS.length - 1); if (!tour && what === "faster") level(); }
    else if (what === "left") own = { yaw: yaw - quarter, pitch }; else if (what === "right") own = { yaw: yaw + quarter, pitch };
    else if (what === "round") own = { yaw: yaw + Math.PI, pitch };
    else if (what === "look up") own = { yaw, pitch: clamp(pitch + 0.5, -1.3, 1.3) }; else if (what === "look down") own = { yaw, pitch: clamp(pitch - 0.5, -1.3, 1.3) };
    else if (what === "up" || what === "down") rise(what === "up" ? Math.max(18, eye[1] * 0.35) : -Math.max(12, (eye[1] - floor(eye[0], eye[2])) * 0.6));
    else if (what === "walk") { walking = true; gear = 1; cruise = 0; } else if (what === "fly") { walking = false; gear = 2; rise(12); }
    else if (what === "start") { eye = [world.start[0], floor(...world.start) + (walking ? 0 : 13), world.start[1]]; yaw = (world.start[2] || 0) * Math.PI / 180; pitch = 0; cruise = 0; }
  }
  function rise(by_) { walking = false; own = { yaw, pitch, y: Math.max(eye[1] + by_, floor(eye[0], eye[2]) + 1) }; }
  const touched = () => { busy = performance.now(); brought = false; };  // brought: he took them where they are, and they have done nothing since

  /* ---------- by hand ---------- */
  const KEYS = { w: "on", ArrowUp: "on", s: "back", ArrowDown: "back", a: "left", d: "right", ArrowLeft: "round", ArrowRight: "about", q: "down", e: "up", " ": "up", Shift: "down" };
  const up_ = () => !!world && !leaving && !building && document.body.classList.contains("placed");
  addEventListener("keydown", (e) => {
    const at = document.activeElement || document.body, k = KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (!up_() || !k || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || at.closest("input, textarea, select, button, [contenteditable], [role=dialog], iframe") || document.querySelector("dialog[open], #paper")) return;
    e.preventDefault(); e.stopImmediatePropagation(); held[k] = true; touched(); trip = tour = null; cruise = 0; own = null;
  }, true);
  addEventListener("keyup", (e) => { const k = KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key]; if (k) delete held[k]; }, true);
  addEventListener("blur", () => { held = {}; });
  function hold(e) {
    if (e.button || !up_()) return; let [x, y] = [e.clientX, e.clientY]; const el = e.currentTarget; document.activeElement?.blur?.(); el.focus({ preventScroll: true });
    const move = (ev) => { const [dx, dy] = [ev.clientX - x, ev.clientY - y]; if (!dragging && Math.hypot(dx, dy) < 4) return; dragging = true; touched(); trip = tour = own = null; [x, y] = [ev.clientX, ev.clientY]; yaw -= dx * 0.0032; pitch = clamp(pitch + dy * 0.0032, -1.45, 1.45); };
    const end = () => { dragging = false; el.removeEventListener("pointermove", move); };
    el.setPointerCapture?.(e.pointerId); el.addEventListener("pointermove", move); el.addEventListener("pointerup", end, { once: true }); el.addEventListener("pointercancel", end, { once: true });
  }
  function wheel(e) { e.preventDefault(); touched(); gear = clamp(gear - Math.sign(e.deltaY) * 0.25, 0, SPEEDS.length - 1); }
  function pad() {  // a game controller: the left stick goes, the right one looks, the triggers are down and up
    const g = document.hasFocus() && navigator.getGamepads ? [...navigator.getGamepads()].find((p) => p && p.mapping === "standard") : null, dead = (v) => Math.abs(v) < 0.16 ? 0 : (v - Math.sign(v) * 0.16) / 0.84;
    if (!g) return null; const [x, z, a, b] = g.axes.map(dead), y = (g.buttons[7]?.value || 0) - (g.buttons[6]?.value || 0);
    return x || z || a || b || y ? { x, z, y, a, b } : null;
  }

  /* ---------- once a frame, from core.js ---------- */
  function step(dt) {
    const g = up_() ? pad() : null, quiet = still_(), pace = SPEEDS[Math.floor(gear)] * (1 + (gear % 1) * 1.2) * (walking ? 0.55 : 1), ease = (k) => 1 - Math.exp(-dt * k);
    if (g) { touched(); trip = tour = own = null; cruise = 0; yaw += g.a * dt * 1.9; pitch = clamp(pitch - g.b * dt * 1.4, -1.45, 1.45); }
    const was = yaw;
    if (trip) {
      trip.t = Math.min(1, trip.t + dt / trip.takes); const t = ramp(0, 1, trip.t), at = curve(trip.points, t), low = floor(at[0], at[2]);
      let [a, b] = facing(at, trip.look);
      if ((trip.spot.via || walking) && t < 0.8) { const on = curve(trip.points, Math.min(1, t + 0.06)); [a, b] = [facing(at, on)[0], 0]; }
      eye = trip.spot.look ? at : [at[0], Math.max(at[1], low + 0.5), at[2]]; const k = trip.t >= 1 ? 1 : ease(trip.spot.via ? 5 : 3.2); yaw += short(a - yaw) * k; pitch += (b - pitch) * k;
      if (trip.t >= 1) { trip.over ??= 0; trip.over += dt; if (trip.over > 0.9 || quiet) trip = null; }
    } else if (tour) {
      tour.since += dt; tour.at += dt * (6 + 4 * (gear - 2)) * ramp(0, 3, tour.since) / tour.long; if (tour.at >= 1) tour.at -= 1;
      const n = tour.points.length - 1, at = curve(tour.points, tour.at), i = Math.floor(tour.at * n), f = tour.at * n - i, s = tour.spots[i], on = curve(tour.points, Math.min(1, tour.at + 0.025));
      at[1] = Math.max(at[1], floor(at[0], at[2]) + 3); eye = eye.map((v, k) => v + (at[k] - v) * ease(1.4));
      let look = on; if (s && f > 0.3) look = view(s).look; const [a, b] = facing(eye, look); if (Math.hypot(...look.map((v, k) => v - eye[k])) > 4) { yaw += short(a - yaw) * ease(0.7); pitch += (clamp(b, -0.6, 0.5) - pitch) * ease(0.7); }
    } else {
      const x = (held.right ? 1 : 0) - (held.left ? 1 : 0) + (g ? g.x : 0), z = (held.on ? 1 : 0) - (held.back ? 1 : 0) - (g ? g.z : 0) + cruise, y = (held.up ? 1 : 0) - (held.down ? 1 : 0) + (g ? g.y : 0);
      turning += (((held.about ? 1 : 0) - (held.round ? 1 : 0)) * 1.25 - turning) * ease(7); yaw += turning * dt;
      if (own) { yaw += short(own.yaw - yaw) * (quiet ? 1 : ease(3)); pitch += (own.pitch - pitch) * (quiet ? 1 : ease(3)); if (own.y != null) eye[1] += (own.y - eye[1]) * (quiet ? 1 : ease(1.6)); if (Math.abs(short(own.yaw - yaw)) + Math.abs(own.pitch - pitch) + Math.abs((own.y ?? eye[1]) - eye[1]) * 0.1 < 0.012) own = null; }
      if (y && walking && y > 0) { walking = false; gear = 2; }
      const f = way(yaw, walking || cruise ? 0 : pitch), r = [Math.cos(yaw), 0, Math.sin(yaw)], want = f.map((v, k) => (v * z + r[k] * x + (k === 1 ? y * 0.8 : 0)) * pace); vel = vel.map((v, k) => v + (want[k] - v) * ease(walking ? 9 : 3)); eye = walls(eye, eye.map((v, k) => v + vel[k] * dt));
      const low = floor(eye[0], eye[2]); if (walking) eye[1] += (low - eye[1]) * ease(10); else if (eye[1] < low + (cruise ? 5 : 0)) eye[1] = cruise ? eye[1] + (low + 5 - eye[1]) * ease(3) : low; eye[1] = Math.min(eye[1], 460);
      const far = Math.hypot(eye[0], eye[2]); if (far > HOME) { eye[0] *= HOME / far; eye[2] *= HOME / far; if (cruise) own ??= { yaw: yaw + Math.PI, pitch }; }
    }
    roll += ((quiet || walking ? 0 : clamp(short(yaw - was) / Math.max(dt, 0.004) * 0.16, -0.2, 0.2)) - roll) * ease(3);
    if (building && !quiet) { eye[2] -= dt * 7; if (eye[2] < -400) eye[2] += 400; }
    if (!trip && !tour && !building) {  // whether they came to something by themselves
      const reach = world.spots.filter((q) => { const [x, y, z] = where(q); return Math.hypot(x - eye[0], z - eye[2]) < (q.look ? 2.6 : (q.size || 8) * 1.3 + 6) && (y == null || Math.abs(y - eye[1]) < (q.size || 8) * 2 + 12); });
      const off = (q) => q.look ? Math.abs(short(facing(eye, q.look)[0] - yaw)) : 0, s = brought ? by : reach.sort((q, w) => off(q) - off(w))[0];  // of two in one room, the one they are facing
      if ((s && s.name) !== (by && by.name)) { by = s || null; if (s) api.near(s); }
    }
  }
  function walls(was, to) {
    if (!walking || !world.walls) return to; const room = 0.4;
    for (let round = 0; round < 2; round++) for (const [ax, az, bx, bz] of world.walls) {
      const lx = bx - ax, lz = bz - az, l2 = lx * lx + lz * lz || 1e-6, t = clamp(((to[0] - ax) * lx + (to[2] - az) * lz) / l2, 0, 1), dx = to[0] - ax - lx * t, dz = to[2] - az - lz * t, d = Math.hypot(dx, dz), side = (q) => (q[0] - ax) * lz - (q[2] - az) * lx;
      const through = side(was) * side(to) < 0 && t > 0 && t < 1; if (d >= room && !through) continue;
      if (t > 0 && t < 1) { const l = Math.sqrt(l2), s = Math.sign(side(was)) || 1; to = [ax + lx * t + lz / l * s * room, to[1], az + lz * t - lx / l * s * room]; } else { const k = room / (d || 1e-6); to = [ax + lx * t + dx * k, to[1], az + lz * t + dz * k]; }
    }
    return to;
  }
  function frame(now, dt) {
    if (!world || !paint) return; dt = Math.min(dt, 0.1);
    canvas.hidden = names.hidden = false; own_ = (own_ ?? 0) + ((leaving ? 0 : 1) - (own_ ?? 0)) * (still_() ? 1 : 1 - Math.exp(-dt * (leaving ? 6 : 2.6))); canvas.style.opacity = own_.toFixed(3);
    if (leaving && own_ < 0.02) return forget();
    if (hud.game) return;
    if (!still_()) time += dt;
    wave = building ? 0 : still_() ? 9e3 : Math.min(9e3, wave + dt * (34 + wave * 0.85)); step(dt);
    const veiled = new Set(world.spots.filter((s) => s.veiled && s.thing).map((s) => s.thing)); for (const t of paint.seen()) t.grown += ((veiled.has(t.name) ? 0 : 1) - t.grown) * (still_() ? 1 : 1 - Math.exp(-dt * 4));
    slow = slow * 0.95 + dt * 0.05; if (time > 3) { if (slow > 0.03 && scale > 0.5) { scale = Math.max(0.5, scale - 0.12); slow = 0.018; } }  // a slow graphics card gets fewer pixels, not fewer pictures
    const fit = Math.min(devicePixelRatio || 1, 1.5) * scale, w = Math.round(innerWidth * fit), h = Math.round(innerHeight * fit); if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const gold = core.tones[1].map((v) => (v / 255) ** 2.2), wide = innerWidth / innerHeight;
    paint.draw({ eye, yaw, pitch, roll, angle: wide < 1 ? 1.25 : 1.05, time: time % 5000, wave, from: building ? [eye[0], eye[2]] : [world.start[0], world.start[1]], gold, marked: card.part || "" }); place_();
  }
  let own_ = null;
  function forget() { if (paint) paint.free(); world = earth = card = null; key = raw = shut = ""; own_ = null; held = {}; labels = []; names.innerHTML = ""; canvas.hidden = names.hidden = true; canvas.width = canvas.height = 1; scale = 1; slow = 0; }

  /* ---------- names over what there is to see ---------- */
  function label() {
    const mark = JSON.stringify([key, building, world.spots.map((s) => [s.name, s.veiled])]); if (mark === shut) return; shut = mark;
    names.innerHTML = building ? "" : world.spots.map((s, i) => `<button type="button" data-spot="${i}" tabindex="-1">${s.veiled ? "?" : esc(s.name)}</button>`).join(""); labels = [...names.children].map((el) => ({ el, w: el.offsetWidth, on: 0 }));
  }
  /* Whether a wall stands between two points, seen from above. */
  function between(a, b, [px, pz, qx, qz]) {
    const side = (x1, z1, x2, z2, x, z) => (x2 - x1) * (z - z1) - (z2 - z1) * (x - x1);
    return side(a[0], a[2], b[0], b[2], px, pz) * side(a[0], a[2], b[0], b[2], qx, qz) < 0 && side(px, pz, qx, qz, a[0], a[2]) * side(px, pz, qx, qz, b[0], b[2]) < 0;
  }
  function place_() {
    const m = paint.cam(), built = wave > 160, taken = [];
    labels.forEach((l, i) => {
      l.w ||= l.el.offsetWidth;  // nothing has a width while it is hidden
      const s = world.spots[i], q = where(s), high = (s.high || s.size || 6) + 1.2, p = s.over || (s.look ? [s.look[0], s.look[1] + 1.4, s.look[2]] : [q[0], q[1] + high, q[2]]), w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15], far = Math.hypot(...p.map((v, k) => v - eye[k]));
      const x = ((m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12]) / w * 0.5 + 0.5) * innerWidth, y = (0.5 - (m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13]) / w * 0.5) * innerHeight;
      let seen = built && !leaving && w > 0.5 && far < Math.min(480, world.haze.far * 1.5) && x > l.w / 2 + 8 && x < innerWidth - l.w / 2 - 8 && y > 96 && y < innerHeight - 150 && !taken.some(([a, b, c]) => Math.abs(a - x) < (c + l.w) / 2 + 10 && Math.abs(b - y) < 34);
      for (let t = 0.08; seen && t < 0.94; t += 0.08) if (earth.at(mix(eye[0], p[0], t), mix(eye[2], p[2], t)) > mix(eye[1], p[1], t) + 1) seen = false;  // a hill is in front of it
      if (seen && world.walls && world.walls.some((v) => between(eye, p, v))) seen = false;
      if (seen) taken.push([x, y, l.w]); l.on += ((seen ? 1 : 0) - l.on) * 0.14;
      l.el.style.opacity = l.on.toFixed(2); l.el.style.visibility = l.on < 0.03 ? "hidden" : "visible"; if (seen || l.on > 0.03 && w > 0.5) l.el.style.transform = `translate(${(x - l.w / 2).toFixed(1)}px, ${(y - 30).toFixed(1)}px)`;
    });
  }
  names.addEventListener("click", (e) => { const b = e.target.closest("[data-spot]"); if (b) { touched(); go(world.spots[+b.dataset.spot]); e.stopPropagation(); } });

  const HELP = "Drag to look, W A S D to move, E and Q for up and down";
  const api = {
    stage, frame, told, near() {}, up: () => !!world, flying: () => !!world && !leaving,
    card(c, turn) {
      const p = c.place, say_ = (what, name) => `<button class="btn" type="button" data-say="${what}">${name}</button>`;
      return { title: c.title, tool: turn, html: `<div class="place-hold" tabindex="0" role="group" aria-label="${p ? HELP : "Being built"}"></div><div class="place-foot">${p ? `<p>${HELP}</p>${c.tools ?? `${p.spots.length > 1 && p.move !== "walk" ? say_("show me around", "Show me around") : ""}${say_("back to the start", "Back to the start")}`}` : `<p>${esc(c.doing || "Building it. This takes about a minute.")}</p>`}</div>`,
        after: (body) => { const el = body.querySelector(".place-hold"); if (el.held) return; el.held = true; el.addEventListener("pointerdown", hold); el.addEventListener("wheel", wheel, { passive: false }); } };
    },
    /* For the tests and the pictures: stand here, with all of it built. */
    at(x, y, z, a, b) { eye = [x, y ?? floor(x, z), z]; if (a != null) yaw = a * Math.PI / 180; if (b != null) pitch = b * Math.PI / 180; trip = tour = own = null; cruise = 0; vel = [0, 0, 0]; wave = 9e3; own_ = 1; },
    get now() { return { eye: [...eye], yaw, pitch, walking, gear, cruise, trip: !!trip, tour: !!tour, wave, building, scale }; },
  };
  return api;
})();
