"use strict";
/* An iPad as a table of light (jarvis/holo_table.py): laid flat, or at a tap, a thing in 3D stands on it. A finger turns it. Two fingers spread
   it apart, and then enlarge it. A part that is held comes along with the finger. A flick away from you puts it on the computer's screen.
   It is drawn by solid.js, as on that screen. He stays in the corner, to be talked to. */

window.Table = (() => {
  const LIGHT = { hot: [[255, 104, 30], [255, 214, 160]], cool: [[84, 176, 246], [220, 242, 255]], pale: [[214, 190, 150], [255, 250, 240]] }, LOOK = [-0.55, 0.5], NONE = [0, 0, 0];
  const HOLD = 220, TAP = 10, FLAT = 14, UP = 55, AFTER = 8000;  // ms before a part is held, px a finger may shake, degrees that count as lying flat, and as picked up, ms after a touch in which it is only being looked at
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* until it is closed */ } } };
  const canvas = $("table-light"), hold = $("table-hold"), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  let paint, bad = false, lost = false, again = false, open = false, on = null, away = false, asking = 0, raf = 0, last = 0, time = 0, things = [], ring = null, names = [];
  let yaw, pitch, push, zoom, apart, shift, goal, fly, flying, grown, lit, spin, let_go = 0;

  const level = () => { [yaw, pitch] = LOOK; push = 0; zoom = 1; apart = 0; shift = [0, 0]; goal = null; fly = flying = 0; grown = still.matches ? 1 : 0; lit = null; spin = true; };
  level();

  /* ---------- what stands on it ---------- */
  function load(c) {
    const box = (pts) => [0, 1, 2].map((i) => { let a = 1e9, b = -1e9; for (const p of pts) { a = Math.min(a, p[i]); b = Math.max(b, p[i]); } return [a, b]; });
    if (c.model) return { mid: c.model.mid, size: c.model.size, loose: c.model.loose, units: c.model.parts.map((p) => { const s = Solid.strokes(p.shapes); return { ...p, tone: undefined, pts: some(s, Solid.SIZE), subs: [{ mesh: paint.load(s), tone: p.tone }] }; }) };
    const d = c.design, units = Solid.design(d).map((p) => {
      const pts = some(p.points, 6), b = box(pts.length ? pts : [NONE]);
      return { name: p.name, does: "", apart: p.apart, mid: b.map(([a, z]) => (a + z) / 2), pts, subs: p.parts.map((q) => ({ tone: q.tone, mesh: q.lines.length ? paint.load(q.lines) : null, skin: q.faces.length ? paint.surface(p.points, q.faces, p.paint) : null })) };
    });
    const spread = box(units.flatMap((u) => u.pts.map((q) => q.map((v, i) => v + u.apart[i])))), size = Math.hypot(...d.size) / 2 / d.unit;
    return { mid: NONE, size, units, loose: units.length > 1 ? { mid: spread.map(([a, z]) => (a + z) / 2), size: Math.max(size, Math.hypot(...spread.map(([a, z]) => z - a)) / 2) } : { mid: NONE, size } };
  }
  /* Up to 160 points of a part, to know whether a finger is on it. */
  function some(s, each) { const n = s.length / each, step = Math.max(1, Math.floor(n / 160)), out = []; for (let i = 0; i < n; i += step) out.push([s[i * each], s[i * each + 1], s[i * each + 2]]); return out; }
  function drop() { if (on && paint) for (const u of on.units) for (const q of u.subs) { paint.free(q.mesh); paint.free(q.skin); } on = null; }

  /* Put a thing on it: { title, text, model or design, and the id the computer knows it by }. False if this page can't. */
  function put(c) {
    if (!can() || !(c.model || c.design)) return false;
    enter();
    if (!paint) return false;
    const same = on && !away && c.id && on.id === c.id, was = same && { yaw, pitch, zoom, shift };
    let next; try { next = load(c); } catch (e) { console.error(e); return false; }
    asking++; let_all_go(); drop();
    on = { ...next, id: c.id || "", title: c.title, text: c.text || "", how: c.how || [] };
    for (const u of on.units) { u.pulled = [0, 0, 0]; u.glow = 1; }
    away = false; level();
    if (was) { ({ yaw, pitch, zoom, shift } = was); grown = 1; spin = false; }  // the same design, changed
    if (c.apart) goal = { apart: 1 };
    if (on.id) store.set("table", on.id);
    labels(); write(); say("");
    if (on.id && !things.some((t) => t.id === on.id)) shelf(); else mark();
    return true;
  }
  async function pick(id) {
    const turn = ++asking;
    try {
      const got = await call(`/api/table?n=${encodeURIComponent(id)}`);
      if (turn !== asking || !open) return;
      if (got.status === 401) return look();
      if (got.status === 404) { say("That isn't there any more. Pick another."); return shelf(); }
      if (!got.ok) throw new Error(got.status);
      const c = await got.json();
      if (turn === asking && open) put(c);
    } catch { if (turn === asking && open) say(LOST); }
  }

  /* ---------- the page round it ---------- */
  function can() { return wide.matches && !bad && !!window.WebGL2RenderingContext; }
  function enter() {
    if (open || !can() || $("talk").hidden) return;
    if (lost) { again = true; return; }
    if (!paint) {
      paint = Solid.mount(canvas);
      if (!paint) { bad = true; offer(); return add({ who: "tip", text: `This ${IT} can't draw the holo table. Open the design on your computer.` }); }
      const r = []; for (const [far, light] of [[1.08, 0.8], [1.14, 0.35], [0.72, 0.16]]) for (let i = 0; i < 96; i++) { const p = (k) => [far * Math.cos(k * Math.PI / 48), 0, far * Math.sin(k * Math.PI / 48)]; r.push(...p(i), ...p(i + 1), 0, 0, 0, light, 1.2, i / 96); }
      for (let i = 0; i < 72; i++) { const a = i * Math.PI / 36, k = i % 6 ? 1.11 : 1.2; r.push(1.08 * Math.cos(a), 0, 1.08 * Math.sin(a), k * Math.cos(a), 0, k * Math.sin(a), 0, 0, 0, i % 6 ? 0.4 : 0.9, 1.2, i / 72); }
      ring = paint.load(new Float32Array(r));
    }
    if (seeing()) vision.close();
    open = true; $("table").hidden = false; document.body.classList.add("table"); awake.table = true; awake.keep();
    day.show(false); last = 0; raf = requestAnimationFrame(frame); offer(); shelf(); write();
  }
  /* Opened by hand or by being laid flat: with what was on it last. */
  function start() { enter(); if (open && !on) pick(store.get("table") || "own:Jet engine"); }
  function leave() {
    if (!open) return;
    open = false; asking++; cancelAnimationFrame(raf); let_all_go();
    $("table").hidden = true; document.body.classList.remove("table"); awake.table = false; awake.keep(); offer(); toEnd();
  }
  function offer() { $("lay").hidden = open || !can(); }
  let noted = 0;
  function say(text, stays = false) { $("table-note").textContent = text || (on && !away && !store.get("thrown") ? "Or flick it up, away from you" : ""); clearTimeout(noted); if (text && !stays) noted = setTimeout(() => say(""), 6000); }
  function write() {
    const u = on && lit != null ? on.units[lit] : null, told = u && (on.how.find(([, p]) => p === u.name) || [])[0];
    $("table-title").textContent = away ? "" : u ? u.name : on ? on.title : "Holo table";
    $("table-text").textContent = away ? "" : u ? told || (u.does ? `It ${u.does}.` : "") : on ? on.text : "Pick something below, or ask me for anything in 3D.";
    $("throw").hidden = !on || !on.id; $("throw").textContent = away ? "Bring it back" : "Put it on my computer";
    names.forEach((n, i) => n.el.setAttribute("aria-pressed", i === lit));
  }
  async function shelf() {
    try {
      const got = await call("/api/table"); if (!got.ok) return;
      const next = (await got.json()).things, was = things.map((t) => t.id + t.title).join();
      things = next;
      if (was === things.map((t) => t.id + t.title).join()) return mark();
      const box = $("table-shelf"); box.innerHTML = things.map((t) => `<button type="button" data-id="${esc(t.id)}"><canvas width="176" height="124" aria-hidden="true"></canvas><span>${esc(t.title)}</span></button>`).join("");
      things.forEach((t, i) => small(box.children[i].firstChild, t)); mark();
    } catch { /* look() says so when he can't be reached */ }
  }
  function mark() { for (const b of $("table-shelf").children) { const now_ = !!on && b.dataset.id === on.id; b.setAttribute("aria-pressed", now_); } }
  /* A thing drawn small and still, for its place on the shelf. */
  function small(c, t) {
    const g = c.getContext("2d"), v = Solid.view(-0.55, 0.32), w = c.width, h = c.height, m = t.model;
    g.lineWidth = 1.6; g.globalCompositeOperation = "lighter";
    if (!m) { g.strokeStyle = "rgba(255,190,96,.8)"; const at = (x, y, z) => { const q = Solid.times(v, [x, y, z]); return [w / 2 + q[0] * 34, h / 2 - q[1] * 34]; }; for (let i = 0; i < 8; i++) for (const b of [1, 2, 4]) if (!(i & b)) { const p = (n) => at(n & 1 ? 1 : -1, n & 2 ? 1 : -1, n & 4 ? 1 : -1); g.beginPath(); g.moveTo(...p(i)); g.lineTo(...p(i | b)); g.stroke(); } return; }
    for (const p of m.parts) {
      const s = Solid.strokes(p.shapes), [body] = LIGHT[p.tone] || [[255, 176, 66]], at = (i) => { const q = Solid.times(v, [0, 1, 2].map((k) => (s[i + k] - m.mid[k]) / m.size)); return [w / 2 + q[0] * h * 0.56, h / 2 - q[1] * h * 0.56]; };
      for (const strong of [false, true]) { g.strokeStyle = `rgba(${body},${strong ? 0.7 : 0.2})`; g.beginPath(); for (let i = 0; i < s.length; i += Solid.SIZE) if (s[i + 9] > 0.45 === strong) { g.moveTo(...at(i)); g.lineTo(...at(i + 3)); } g.stroke(); }
    }
  }
  function labels() {
    $("table-names").innerHTML = `<svg aria-hidden="true">${on.units.map(() => "<path/>").join("")}</svg>` + on.units.map((u, i) => `<button type="button" data-unit="${i}">${esc(u.name)}</button>`).join("");
    const box = $("table-names"); names = on.units.map((u, i) => ({ el: box.children[i + 1], line: box.firstChild.children[i], w: 0, y: null, side: 0 }));
  }

  /* ---------- where things are ---------- */
  function lens() {
    const w = innerWidth, h = innerHeight, m = on, mix = (a, b) => a + (b - a) * apart;
    return { x: w / 2 + shift[0], y: h * 0.45 + shift[1] - fly * fly * h * 0.95, reach: Math.min(h * 0.35, w * 0.33), view: Solid.view(yaw, pitch), scale: zoom * (1 - 0.35 * fly) / mix(m.size, m.loose.size), mid: m.mid.map((v, i) => mix(v, m.loose.mid[i])) };
  }
  const seen = (l, u, p) => { const v = Solid.times(l.view, p.map((q, k) => (q + u.apart[k] * apart + u.pulled[k] - l.mid[k]) * l.scale)), near = 4.2 / (4.2 - v[2]); return [l.x + v[0] * near * l.reach, l.y - v[1] * near * l.reach, v[2], near]; };
  /* The part under a finger, or null: the nearest line to it, and of those the one in front. */
  function under(x, y) {
    if (!on || away) return null;
    const l = lens(); let best = null, least = 34;
    on.units.forEach((u, i) => { for (const p of u.pts) { const s = seen(l, u, p), far = Math.hypot(s[0] - x, s[1] - y) - s[2] * 9; if (far < least) { least = far; best = i; } } });
    return best;
  }

  /* ---------- fingers ---------- */
  const fingers = new Map(); let held = null, timer = 0, trail = [], first = null, two = null, tapped = 0;
  function pair() { const [a, b] = [...fingers.values()]; return { far: Math.max(24, Math.hypot(a.x - b.x, a.y - b.y)), turn: Math.atan2(b.y - a.y, b.x - a.x), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; }
  /* k: how much wider. It comes apart first, and only then grows. The other way round it shrinks first. */
  function wider(k) {
    goal = null;
    if (on.units.length > 1 && (k > 1 ? apart < 1 : zoom <= 1 && apart > 0)) { apart = clamp(apart + Math.log(k) * 1.5, 0, 1); if (!apart) for (const u of on.units) u.home = true; } else zoom = clamp(zoom * k, k < 1 && zoom > 1 ? 1 : 0.5, 3);
  }
  function turn(dx, dy) { goal = null; yaw += dx * 0.008; pitch = clamp(pitch + dy * 0.008, -1.5, 1.5); }
  hold.addEventListener("pointerdown", (e) => {
    if (e.button || !on) return;
    if (fingers.size > 1) return;
    hold.setPointerCapture(e.pointerId); fingers.set(e.pointerId, { x: e.clientX, y: e.clientY }); push = 0;
    if (fingers.size === 1) {
      first = { x: e.clientX, y: e.clientY, at: e.timeStamp, moved: false, alone: true, look: [yaw, pitch] }; trail = [[e.timeStamp, e.clientX, e.clientY]];
      const i = under(e.clientX, e.clientY);
      if (i != null && on.units.length > 1) timer = setTimeout(() => { if (first && !first.moved && fingers.size === 1) { held = i; choose(i); spin = false; } }, HOLD);
    } else { clearTimeout(timer); first.alone = false; if (held == null) two = pair(); }
  });
  hold.addEventListener("pointermove", (e) => {
    const f = fingers.get(e.pointerId); if (!f || !on) return;
    const dx = e.clientX - f.x, dy = e.clientY - f.y; f.x = e.clientX; f.y = e.clientY;
    if (away) return;
    if (held != null) {
      if (fingers.keys().next().value !== e.pointerId) return;  // only the finger that holds it
      const l = lens(), u = on.units[held], k = 1 / (l.reach * l.scale * seen(l, u, u.mid)[3]), v = l.view, by = [dx * k, -dy * k];
      u.home = false; u.pulled = u.pulled.map((p, i) => clamp(p + v[i * 3] * by[0] + v[i * 3 + 1] * by[1], -4 * on.size, 4 * on.size));  // back from the view: it only turns, so that is its transpose
    } else if (fingers.size > 1) {
      const next = pair(); if (!two) { two = next; return; }
      let by = next.turn - two.turn; by -= Math.round(by / (Math.PI * 2)) * Math.PI * 2;
      wider(next.far / two.far); yaw -= by; shift = [clamp(shift[0] + next.x - two.x, -innerWidth * 0.4, innerWidth * 0.4), clamp(shift[1] + next.y - two.y, -innerHeight * 0.35, innerHeight * 0.35)]; two = next; spin = false;
    } else {
      trail.push([e.timeStamp, e.clientX, e.clientY]); while (trail.length > 2 && e.timeStamp - trail[0][0] > 90) trail.shift();
      if (!first.moved) { if (Math.hypot(e.clientX - first.x, e.clientY - first.y) < TAP) return; first.moved = true; clearTimeout(timer); return; }
      turn(dx, dy);
    }
  });
  /* No finger is on it any more, whatever Safari has told: it may keep it to itself when it goes to another app. */
  function let_all_go() { fingers.clear(); clearTimeout(timer); held = first = two = null; trail = []; }
  addEventListener("blur", let_all_go); addEventListener("pagehide", let_all_go); document.addEventListener("visibilitychange", let_all_go);
  function lifted(e) {
    if (!fingers.delete(e.pointerId)) return;
    clearTimeout(timer); let_go = performance.now(); two = null;
    if (held != null) {
      const u = on && on.units[held]; if (fingers.size && e.type !== "pointercancel") return;
      held = null; if (u && Math.hypot(...u.pulled) < 0.16 * on.size) u.home = true;  // close to where it belongs: it goes there
      return;
    }
    if (fingers.size || !first || !on || e.type === "pointercancel") return;
    const [t, x, y] = trail[0], ms = Math.max(8, e.timeStamp - t), vx = (e.clientX - x) / ms, vy = (e.clientY - y) / ms, quick = e.timeStamp - first.at;
    if (!first.alone) return;
    if (!first.moved) {
      if (away) return;
      if (e.timeStamp - tapped < 320) { tapped = 0; return tidy(); }
      tapped = e.timeStamp; const i = under(e.clientX, e.clientY); return choose(i === lit ? null : i);
    }
    if (!away && quick < 450 && vy < -0.9 && Math.abs(vx) < -vy * 0.6 && first.y - e.clientY > 90) { [yaw, pitch] = first.look; return send(); }  // it goes as it was looked at, not as the flick turned it
    push = clamp(vx * 8, -9, 9);
  }
  for (const what of ["pointerup", "pointercancel", "lostpointercapture"]) hold.addEventListener(what, lifted);
  hold.addEventListener("wheel", (e) => { e.preventDefault(); if (on && !away) wider(Math.exp(-e.deltaY * 0.0015)); }, { passive: false });
  hold.addEventListener("contextmenu", (e) => e.preventDefault());
  hold.addEventListener("keydown", (e) => {
    const by = { ArrowLeft: [-30, 0], ArrowRight: [30, 0], ArrowUp: [0, -30], ArrowDown: [0, 30] }[e.key];
    if (!on || away || !by && !["+", "=", "-", "0"].includes(e.key)) return;
    e.preventDefault(); e.stopPropagation(); spin = false; by ? turn(...by) : e.key === "0" ? tidy() : wider(e.key === "-" ? 0.8 : 1.25);
  });
  function choose(i) { lit = i; write(); }
  /* Everything back in its place, and in the middle. */
  function tidy() { choose(null); goal = { yaw: LOOK[0] + Math.round((yaw - LOOK[0]) / (Math.PI * 2)) * Math.PI * 2, pitch: LOOK[1], apart: 0, zoom: 1, shift: true }; push = 0; spin = true; for (const u of on.units) u.home = true; }

  /* ---------- to the computer's screen and back ---------- */
  async function send() {
    if (!on || away || flying) return;
    if (!on.id) return say("This one can only stay here.");
    const it = on, turn_ = asking; flying = 1; choose(null);
    let why = LOST;
    try { const got = await call("/api/table/throw", { id: it.id, yaw, pitch, apart: apart > 0.5 }); if (got.ok) why = (await got.json()).why; } catch { /* he can't be reached */ }
    if (on !== it) return;
    if (why) { flying = -1; return turn_ === asking && say(why); }
    gone();
  }
  function gone() { flying = 1; away = true; store.set("thrown", "1"); write(); mark(); say("It's on your computer's screen.", true); }
  async function back() {
    const it = on; away = false; flying = -1; write(); say("");
    try { await call("/api/table/back", { id: it.id }); } catch { /* it stays there too */ }
  }
  $("throw").addEventListener("click", () => (away ? back() : send()));
  $("table-shelf").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) pick(b.dataset.id); });
  $("table-names").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) choose(+b.dataset.unit === lit ? null : +b.dataset.unit); });
  $("table-done").addEventListener("click", () => { lay.shut = true; leave(); });
  $("lay").addEventListener("click", () => { lay.ask(); start(); });

  /* ---------- what he does with it (jarvis/holo_table.py) ---------- */
  function told(t, wait) {
    if (t.open) return start();
    if (t.close) { lay.shut = true; return leave(); }
    if (!on || !open) return;
    if (t.clear) { let_all_go(); drop(); away = false; names = []; $("table-names").innerHTML = ""; write(); return mark(); }
    if (t.sent) return gone();
    const it = on, go = () => {
      if (on !== it || held != null) return;
      if (t.apart != null) { goal = { ...goal, apart: t.apart ? 1 : 0 }; if (!t.apart) for (const u of on.units) u.home = true; }
      if (t.part != null) { const i = on.units.findIndex((u) => u.name === t.part); choose(i < 0 ? null : i); }
      if (t.order) order(t.order);
    };
    wait > 0 ? setTimeout(go, wait * 1000) : go();
  }
  function order(what) {
    const by = { left: [-0.9, 0], right: [0.9, 0], up: [0, -0.5], down: [0, 0.5] }[what], to = { front: [0, 0.12], back: [Math.PI, 0.12], side: [Math.PI / 2, 0.1], "from left": [Math.PI / 2, 0.1], "from right": [-Math.PI / 2, 0.1], top: [0, 1.5], bottom: [0, -1.5], corner: LOOK }[what];
    if (what === "stop") { spin = false; push = 0; goal = null; }
    else if (what === "spin") spin = true;
    else if (what === "bigger" || what === "smaller") goal = { ...goal, zoom: clamp((goal?.zoom || zoom) * (what === "bigger" ? 1.4 : 1 / 1.4), 0.5, 3) };
    else if (by) { goal = { ...goal, yaw: (goal?.yaw ?? yaw) + by[0], pitch: clamp((goal?.pitch ?? pitch) + by[1], -1.5, 1.5) }; spin = false; }
    else if (to) { goal = { ...goal, yaw: to[0] + Math.round((yaw - to[0]) / (Math.PI * 2)) * Math.PI * 2, pitch: to[1] }; spin = false; }
  }

  /* ---------- lying flat ---------- */
  /* An iPad only tells how it lies once that was allowed at a tap, so the button asks. Where that was allowed before, it may say so by itself. */
  const lay = {
    on: false, since: 0, shut: false, by: false,
    ask() {
      const may = window.DeviceOrientationEvent?.requestPermission;
      if (this.on || !window.DeviceOrientationEvent) return;
      if (!may) return this.hear();
      DeviceOrientationEvent.requestPermission().then((said) => { store.set("lays", said === "granted" ? "1" : ""); if (said === "granted") this.hear(); })
        .catch(() => { if (store.get("lays")) addEventListener("click", () => this.ask(), { once: true }); });  // Safari has forgotten since, and only listens to a tap: the next one
    },
    hear() { if (!this.on) { this.on = true; addEventListener("deviceorientation", (e) => this.lies(e)); } },
    lies(e) {
      if (e.beta == null || document.hidden || !open && (seeing() || now.two.length || !$("pad").hidden)) return;
      const flat = Math.abs(e.beta) < FLAT && Math.abs(e.gamma) < FLAT, up = Math.abs(e.beta) > UP || Math.abs(e.gamma) > UP, t = performance.now();
      if (up) this.shut = false;  // it was closed while it lay there: it stays closed until it is picked up
      if (flat ? open || this.shut : !(up && open && this.by)) { this.since = 0; return; }
      if (fingers.size || !flat && t - let_go < AFTER || document.activeElement?.matches("input") || !["ready", "speaking", "thinking"].includes(now.state)) { this.since = t; return; }
      this.since ||= t;
      if (t - this.since < (flat ? 600 : 1500)) return;
      this.since = 0;
      if (flat) { start(); this.by = open; } else { this.by = false; leave(); }
    },
  };
  if (store.get("lays") || !window.DeviceOrientationEvent?.requestPermission) lay.ask();
  wide.addEventListener("change", () => { if (!wide.matches) leave(); offer(); });
  /* The iPad takes the drawing away from pages that aren't looked at. It comes back by itself, and then so does the table (again). */
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); const id = on?.id; again = open; lost = true; paint = null; ring = null; on = null; away = false; leave(); if (id) store.set("table", id); });
  canvas.addEventListener("webglcontextrestored", () => { lost = false; if (again) { again = false; start(); } });
  offer();

  /* ---------- a moment of it ---------- */
  function frame(ms) {
    if (!open) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden || !paint) return;
    const dt = Math.min(0.06, (ms - (last || ms)) / 1000), quiet = still.matches, ease = (a, b, k) => (quiet ? b : a + (b - a) * (1 - Math.exp(-dt * k))); last = ms;
    if (!quiet) time += dt;
    const dpr = Math.min(devicePixelRatio || 1, 1.5), w = Math.round(innerWidth * dpr), h = Math.round(innerHeight * dpr);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    if (flying) { fly = quiet ? (flying > 0 ? 1 : 0) : clamp(fly + flying * dt / 0.5, 0, 1); if (fly === (flying > 0 ? 1 : 0) && (flying < 0 || away)) flying = 0; }
    grown = quiet ? 1 : Math.min(1, grown + dt / 1.7);
    const busy = fingers.size > 0;
    if (goal && !busy) {
      if (goal.yaw != null) yaw = ease(yaw, goal.yaw, 5); if (goal.pitch != null) pitch = ease(pitch, goal.pitch, 5);
      if (goal.apart != null) { apart = ease(apart, goal.apart, 3); if (Math.abs(apart - goal.apart) < 0.002) apart = goal.apart; } if (goal.zoom != null) zoom = ease(zoom, goal.zoom, 6); if (goal.shift) shift = shift.map((v) => ease(v, 0, 6));
      const done = (k, v) => goal[k] == null || Math.abs(goal[k] - v) < 0.002;
      if (done("yaw", yaw) && done("pitch", pitch) && done("apart", apart) && done("zoom", zoom) && (!goal.shift || Math.hypot(...shift) < 0.5)) goal = null;
    }
    if (!busy && !quiet) { yaw += (push + (spin && !goal && lit == null && !apart && performance.now() - let_go > 2500 ? 0.2 : 0)) * dt; push *= Math.exp(-dt * 2.2); if (Math.abs(push) < 0.01) push = 0; } else if (quiet) push = 0;
    const tones = [him.tones[1], him.tones[2]], l = on ? lens() : { x: innerWidth / 2, y: innerHeight * 0.45, reach: Math.min(innerHeight * 0.35, innerWidth * 0.33), view: Solid.view(yaw, pitch), scale: 1, mid: NONE }, each = [], voice = Math.min(1, player.loud() * 5.5);
    if (on && fly < 1) on.units.forEach((u, i) => {
      if (u.home && held !== i) { u.pulled = u.pulled.map((v) => ease(v, 0, 9)); if (Math.hypot(...u.pulled) < 0.002) { u.pulled = [0, 0, 0]; u.home = false; } }
      u.glow = ease(u.glow, lit == null ? 1 : lit === i ? 1.4 : 0.25, 6);
      const pose = Solid.posed(u, time), gone_ = pose.gone.map((v, k) => v + u.apart[k] * apart + u.pulled[k]);
      for (const q of u.subs) { const [body, bright] = LIGHT[q.tone] || tones; each.push({ ...pose, gone: gone_, mesh: q.mesh, skin: q.skin, body, bright, glow: u.glow * (1 - fly * fly) * (0.62 + 0.08 * voice), behind: 0.09 }); }
    });
    /* the ring it stands over stays where it is on the table, however the thing is turned */
    each.push({ mesh: ring, view: Solid.view(yaw, clamp(pitch, 0.22, 1.5)), scale: 1, gone: [l.mid[0], l.mid[1] - 0.86, l.mid[2]], body: tones[0], bright: tones[1], glow: 0.42 + 0.5 * voice, behind: 1 });
    const at = him.at || [0, 0];
    paint.draw({ dpr, solid: true, time, grown, from: [at[0] * dpr, at[1] * dpr], centre: [l.x * dpr, l.y * dpr], reach: l.reach * dpr, view: l.view, scale: l.scale, mid: l.mid }, each);
    if (on) name(l, ease);
  }
  /* The names, either side: once it is apart, or the one that is lit. */
  function name(l, ease) {
    const all = on.units.length > 1 && apart > 0.4 && !fly && grown > 0.8, w = innerWidth, edge = Math.min(l.reach * 1.55, w / 2 - 24), spots = on.units.map((u) => seen(l, u, u.mid)), middle = w / 2 + shift[0];
    names.forEach((n, i) => { n.w ||= n.el.offsetWidth; const dx = spots[i][0] - middle; if (!n.side || Math.abs(dx) > 40) n.side = dx < 0 ? -1 : 1; });
    for (const side of [-1, 1]) {
      const mine = names.map((n, i) => [n, spots[i], i]).filter(([n]) => n.side === side).sort((a, b) => a[1][1] - b[1][1]), foot = innerHeight - 330; let y = 96;
      const ys = mine.map(([, s]) => (y = Math.max(y + 48, Math.min(foot, s[1])))), over = Math.max(0, (ys[ys.length - 1] || 0) - foot);
      mine.forEach(([n, s, i], k) => {
        const shown = !fly && !away && (all || lit === i) ? lit == null || lit === i ? 1 : 0.4 : 0, x = side < 0 ? Math.max(20, w / 2 - edge - n.w) : Math.min(w - 20 - n.w, w / 2 + edge);
        n.y = n.y == null ? ys[k] - over : ease(n.y, ys[k] - over, 7);
        n.el.style.transform = `translate(${x.toFixed(1)}px, ${(n.y - 22).toFixed(1)}px)`; n.el.style.opacity = n.line.style.opacity = shown; n.el.style.visibility = shown ? "visible" : "hidden";
        const from = side < 0 ? x + n.w : x; n.line.setAttribute("d", `M${from.toFixed(1)} ${n.y.toFixed(1)}L${(from - side * 18).toFixed(1)} ${n.y.toFixed(1)}L${s[0].toFixed(1)} ${s[1].toFixed(1)}`);
      });
    }
  }

  return {
    put, can, told, start, leave, get open() { return open; },
    /* What goes along with a request (jarvis/holo_table.py, begin). null: this page can't be a table. */
    has: () => (!can() ? null : !open || !on || !on.id ? "-" : away ? "~" + encodeURIComponent(on.id) : [encodeURIComponent(on.id), +((goal?.apart ?? apart) > 0.5), yaw.toFixed(3), pitch.toFixed(3)].join(";")),
    get state() { return { yaw, pitch, zoom, apart, shift, lit, away, fly, id: on?.id, units: on?.units.map((u) => ({ name: u.name, pulled: u.pulled, at: seen(lens(), u, u.mid).slice(0, 2) })) }; },  // for the tests
  };
})();
