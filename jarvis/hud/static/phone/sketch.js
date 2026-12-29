"use strict";
/* The sketch pad: draw something rough, and he makes it a clean diagram or a thing in 3D (jarvis/sketch.py). Goes with phone.js. */

const PAPER = { bg: "#ffffff", plain: "#14161b", axis: "#14161b", guide: "#7d8390", demand: "#1c62c4", supply: "#c8321f", other: "#6b3fc0", point: "#b36a00", good: "#1b7f4d", bad: "#c01f4a" };  // the board's inks (phone.css), on white
const pad = {
  /* A pen's colour on the page, and as he and the diagram get it, on white paper. */
  PENS: { plain: ["#f6ecdc", "#14161b", "White"], demand: ["#7cc4ff", "#1c62c4", "Blue"], supply: ["#ff7a66", "#c8321f", "Red"], good: ["#7fe0b0", "#1b7f4d", "Green"] },
  strokes: [], before: [], sent: null, ink: "plain", rubbing: false, on: null, pen: false, dpr: 1,
  aside: null,  // the sketch that was on it, while they draw their signature (sign_it.py)
  has: "",      // "kept" or "none": whether he has a signature. "" when he can't sign

  open() {
    if (ears.on) ears.stop(false);
    $("text").blur(); shot.put([]); player.stop(); this.pen = false;  // a finger may draw again
    $("pad").hidden = false; document.body.classList.add("at-pad"); this.fit(); this.tools();
  },
  close() { this.signing(false); $("pad").hidden = true; document.body.classList.remove("at-pad"); this.on = null; $("pencil").focus({ preventScroll: true }); },
  up() { return !$("pad").hidden; },

  /* ---------- their signature, kept on their computer ---------- */
  offer(has) { this.has = has || ""; $("pad-mine").hidden = !this.has; },
  signing(on) {
    if (on === !!this.aside) return;
    if (on) { this.aside = { strokes: this.strokes, before: this.before }; this.strokes = []; }
    else { this.strokes = this.aside.strokes; this.aside = null; }  // the signature is gone from the page
    this.before = []; this.on = null; this.rubbing = false; this.ink = "plain"; $("sign-note").textContent = "";
    $("pad").classList.toggle("signing", on); $("pad").setAttribute("aria-label", on ? "Your signature" : "Sketch pad");
    $("pad-hint").textContent = on ? "Sign here, as you do on paper" : "Draw it as roughly as you like";
    $("sign-keep").textContent = this.has === "kept" ? "Replace my signature" : "Keep as my signature";
    this.tools(); this.draw();
  },
  sign() { if (!this.up()) this.open(); this.signing(true); },
  async keep() {
    if (this.keeping || !this.strokes.length || !this.aside) return;
    const b = this.bounds(), room = 4, k = Math.min(4, 1200 / (Math.max(b.w, b.h) + 2 * room)), c = document.createElement("canvas"), on = c.getContext("2d"), note = $("sign-note");
    c.width = Math.ceil((b.w + 2 * room) * k); c.height = Math.ceil((b.h + 2 * room) * k);
    on.setTransform(k, 0, 0, k, (room - b.x) * k, (room - b.y) * k);
    for (const s of this.strokes) this.stroke(on, s, "#141a30");
    const wait = patience(SENDING);
    this.keeping = true; $("sign-keep").disabled = true; note.textContent = "Keeping it";
    try {
      const r = await call("/api/signature", { picture: c.toDataURL("image/png").split(",")[1], replace: this.has === "kept" }, { signal: wait.signal });
      if (r.ok) { this.offer("kept"); this.close(); add({ who: "him", text: "Your signature is kept on your computer, and nowhere else. Say “sign” and the name of a PDF." }); day.show(false); return; }
      if (r.status === 409) { this.has = "kept"; $("sign-keep").textContent = "Replace my signature"; note.textContent = "There is one already. Tap again to replace it."; }
      else if (r.status === 400) note.textContent = "That's too small to use. Clear it and sign larger.";
      else throw new Error("no receipt");
    } catch { note.textContent = "I'm not sure whether your drawing was kept. Check on your computer before trying again."; }
    finally { wait.over(); this.keeping = false; $("sign-keep").disabled = !this.strokes.length; }
  },

  /* The page was turned, or the pad opened: what was drawn stays in sight. */
  fit() {
    const c = $("pad-sheet"), w = c.clientWidth, h = c.clientHeight;
    this.dpr = Math.min(3, devicePixelRatio || 1); c.width = Math.round(w * this.dpr); c.height = Math.round(h * this.dpr);
    const b = this.bounds();
    if (b && (b.x < 0 || b.y < 0 || b.x + b.w > w || b.y + b.h > h)) {
      const k = Math.min(1, (w - 24) / b.w, (h - 24) / b.h), dx = (w - b.w * k) / 2 - b.x * k, dy = (h - b.h * k) / 2 - b.y * k;
      this.strokes = this.strokes.map((s) => ({ ...s, pts: s.pts.map(([x, y, p]) => [x * k + dx, y * k + dy, p]) })); this.before = [];
    }
    this.draw();
  },
  bounds(strokes = this.strokes) {
    let [x, y, r, b] = [1e9, 1e9, -1e9, -1e9];
    for (const s of strokes) for (const p of s.pts) { x = Math.min(x, p[0] - 4); y = Math.min(y, p[1] - 4); r = Math.max(r, p[0] + 4); b = Math.max(b, p[1] + 4); }
    return r < x ? null : { x, y, w: r - x, h: b - y };
  },
  stroke(on, s, colour, more = 1) {
    on.strokeStyle = on.fillStyle = colour; on.lineCap = on.lineJoin = "round";
    const p = s.pts, thick = (q) => (s.pen ? 1.4 + 3.4 * q[2] : 3) * more;
    if (p.length < 2) { on.beginPath(); on.arc(p[0][0], p[0][1], thick(p[0]) * 0.8, 0, 7); return on.fill(); }
    let last = p[0];
    for (let i = 1; i < p.length; i++) {
      const to = i === p.length - 1 ? p[i] : [(p[i][0] + p[i + 1][0]) / 2, (p[i][1] + p[i + 1][1]) / 2];
      on.lineWidth = thick(p[i]); on.beginPath(); on.moveTo(last[0], last[1]); on.quadraticCurveTo(p[i][0], p[i][1], to[0], to[1]); on.stroke();
      last = to;
    }
  },
  draw() {
    const c = $("pad-sheet"), on = c.getContext("2d");
    on.setTransform(this.dpr, 0, 0, this.dpr, 0, 0); on.clearRect(0, 0, c.clientWidth, c.clientHeight);
    for (const s of this.on?.pts ? [...this.strokes, this.on] : this.strokes) this.stroke(on, s, this.PENS[s.ink][0]);
  },
  later() { if (!this.due) this.due = requestAnimationFrame(() => { this.due = 0; this.draw(); }); },
  change(strokes) { this.before = [...this.before.slice(-60), this.strokes]; this.strokes = strokes; this.tools(); this.later(); },
  tools() {
    const none = !this.strokes.length;
    $("pad-hint").hidden = !none; $("pad-undo").disabled = !this.before.length; $("pad-clear").disabled = none;
    for (const b of $("pad-go").children) b.disabled = none && b.id !== "pad-mine";
    $("sign-keep").disabled = none || !!this.keeping;
    for (const b of $("pad-pens").children) b.setAttribute("aria-pressed", b.dataset.ink ? !this.rubbing && b.dataset.ink === this.ink : this.rubbing);
  },

  /* ---------- the pen ---------- */
  place(e) { const b = $("pad-sheet").getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top, e.pressure || 0.5]; },
  down(e) {
    if (e.pointerType === "pen") { if (!this.pen && this.on) this.on = null; this.pen = true; }  // what a hand began before the pencil came down was the hand resting
    else if (e.pointerType === "touch" && this.pen) return;  // with a pencil, a hand is only a hand
    if (e.button > 0 || this.on) return;
    e.preventDefault();
    try { $("pad-sheet").setPointerCapture(e.pointerId); } catch { /* it has gone already */ }
    this.on = this.rubbing ? { id: e.pointerId, from: this.strokes } : { id: e.pointerId, ink: this.ink, pen: e.pointerType === "pen", pts: [this.place(e)] };
    this.rubbing ? this.rub(this.place(e)) : this.later();
    $("pad-hint").hidden = true;
  },
  move(e) {
    if (this.on?.id !== e.pointerId) return;
    const all = e.getCoalescedEvents?.() || [];
    for (const one of all.length ? all : [e]) {
      const p = this.place(one);
      if (this.rubbing) { this.rub(p); continue; }
      const q = this.on.pts[this.on.pts.length - 1];
      if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 1.5) this.on.pts.push(p);
    }
    this.later();
  },
  end(e) {
    const it = this.on;
    if (it?.id !== e.pointerId) return;
    this.on = null;
    if (it.pts) { if (e.type === "pointercancel" && (!it.pen || it.pts.length < 4)) return this.later(); this.change([...this.strokes, { ink: it.ink, pen: it.pen, pts: it.pts }]); }
    else if (it.from !== this.strokes) { const now = this.strokes; this.strokes = it.from; this.change(now); }
  },
  /* The rubber takes away a whole line at a time. */
  rub([x, y]) {
    const near = (s) => s.pts.some((p, i) => {
      const q = s.pts[i + 1] || p, dx = q[0] - p[0], dy = q[1] - p[1], t = Math.max(0, Math.min(1, ((x - p[0]) * dx + (y - p[1]) * dy) / (dx * dx + dy * dy || 1)));
      return Math.hypot(p[0] + t * dx - x, p[1] + t * dy - y) < 13;
    }), left = this.strokes.filter((s) => !near(s));
    if (left.length !== this.strokes.length) { this.strokes = left; this.later(); }
  },

  /* ---------- to him ---------- */
  /* Only what was drawn, on white with a little room round it, as a model reads that best. */
  picture(strokes = this.strokes) {
    const b = this.bounds(strokes), room = 30, k = Math.min(3, 1600 / (Math.max(b.w, b.h) + 2 * room)), c = document.createElement("canvas");
    c.width = Math.max(200, Math.round((b.w + 2 * room) * k)); c.height = Math.max(200, Math.round((b.h + 2 * room) * k));
    const on = c.getContext("2d"); on.fillStyle = "#fff"; on.fillRect(0, 0, c.width, c.height);
    on.setTransform(k, 0, 0, k, (c.width - b.w * k) / 2 - b.x * k, (c.height - b.h * k) / 2 - b.y * k);
    for (const s of strokes) this.stroke(on, s, this.PENS[s.ink][1], Math.max(1, 1.6 / k));
    return c.toDataURL("image/jpeg", 0.9);
  },
  send(text) {
    if (this.aside || !this.strokes.length) return;
    wakeAudio(); const pic = this.picture();
    this.sent = this.strokes; this.close(); shot.put([pic], true);
    if (text) return ask({ text }, "typed");
    now.hears ? listen() : $("text").focus();  // they say what it is
  },
};

/* What came of it, on the page. */
const FOLLOWS = 10 * 60e3;  // a little less than he remembers what it was about
const sketch = {
  last: null, box: null, from: null, got: false, at: 0,
  /* A thing in 3D. The table takes it on an iPad, if it is there (table.js). false: it is a diagram, which phone.js puts up. */
  came(c) {
    this.got = true;
    if (!c.model) return false;
    const box = document.createElement("section"); box.className = "card";
    box.innerHTML = `<h2>${esc(c.title)}</h2>`;
    if (!window.Table?.put?.(c)) {
      const it = solidOn(c);
      if (it) box.append(it.el, it.names); else box.insertAdjacentHTML("beforeend", `<div class="md">${md(c.text)}</div>`);
    }
    this.under(box, c); this.room(true);
    atEnd(() => said.append(box));
    return true;
  },
  /* The buttons under it. Only the newest has them, as they are about what he made last. */
  under(box, c) {
    this.got = true; this.at = Date.now(); this.last?.remove(); this.box = box; this.room(true);
    const row = this.last = document.createElement("div"), button = (words, go) => { const b = document.createElement("button"); b.type = "button"; b.textContent = words; b.addEventListener("click", () => go(b)); row.append(b); };
    row.className = "sketch-do";
    if (c.scene) button("Save", () => keepPicture(c));
    button(c.scene ? "Make it 3D" : "Make it a diagram", () => this.say(c.scene ? "Make it 3D" : "Make it a diagram"));
    if (this.from) button("Change my sketch", () => { if (this.from) { pad.change(this.from); pad.open(); } });
    box.append(row);
  },
  say(text) {
    wakeAudio(); if (ears.on) ears.stop(false);
    if (Date.now() - this.at > FOLLOWS && this.from) shot.put([pad.picture(this.from)], true);  // something else was talked about since, or he has let go of it: he gets it again
    ask({ text }, "typed");
  },
  /* A request goes off. With a picture, what comes back is about that: from the pad, or a photo of paper, which can't be changed here. */
  asks(photo, drawn) { this.got = false; if (photo) this.from = drawn ? pad.sent : null; },
  room(on) { document.body.classList.toggle("sketched", on); },
  /* After each request: whether it was about a sketch. If not, the page goes back to how it was. */
  settled() {
    const got = this.got; this.got = false;
    if (!got) {
      this.at = 0; this.room(false);
      if (!this.from) for (const b of [...(this.last?.children || [])]) if (b.textContent !== "Save") b.remove();  // he no longer knows which one, and it isn't here to send
      return false;
    }
    if (this.box?.isConnected) {  // all of it in sight, with what he said above it if there is room
      const line = this.box.previousElementSibling, both = line?.classList.contains("him") && this.box.getBoundingClientRect().bottom - line.getBoundingClientRect().top < said.clientHeight - 30;
      from(both ? line : this.box);
    }
    return true;
  },
  stands(s) { this.got = true; this.at = Date.now(); if (solidUp && solidUp.c.key === s.key) solidUp.told(s); },
};

/* ---------- keeping it: white paper, for a document or a print ---------- */
function drawBoard(c, k = 2) {
  const { w, h, marks } = c.scene, el = document.createElement("canvas"), on = el.getContext("2d"), ink = (m) => PAPER[m.ink] || PAPER.plain;
  el.width = w * k; el.height = h * k; on.scale(k, k); on.fillStyle = PAPER.bg; on.fillRect(0, 0, w, h); on.lineCap = on.lineJoin = "round"; on.textBaseline = "alphabetic";
  const path = (pts, shut) => { on.beginPath(); pts.forEach(([x, y], i) => (i ? on.lineTo(x, y) : on.moveTo(x, y))); if (shut) on.closePath(); };
  const tip = ([x, y], [fx, fy]) => { const a = Math.atan2(y - fy, x - fx), p = (l, s) => [x + 2.8 * Math.cos(a) - l * Math.cos(a) - s * Math.sin(a), y + 2.8 * Math.sin(a) - l * Math.sin(a) + s * Math.cos(a)]; path([p(0, 0), p(19, 9.5), p(19, -9.5)], true); on.fill(); };
  const layer = { area: 0, line: 1, arrow: 1, shape: 2, dot: 3, text: 4 };
  for (const m of [...marks].sort((a, b) => layer[a.t] - layer[b.t])) {
    on.strokeStyle = on.fillStyle = ink(m); on.setLineDash(m.dash ? [3, 8] : []); on.lineWidth = m.w || 3;
    if (m.t === "area") { path(m.pts, true); on.globalAlpha = 0.16; on.fill(); on.globalAlpha = 1; }
    else if (m.t === "shape") { path(m.pts, true); on.fillStyle = "#fff"; on.fill(); on.stroke(); }
    else if (m.t === "line") { path(m.pts); on.stroke(); }
    else if (m.t === "arrow") {
      const p = m.pts, short = ([x, y], [fx, fy]) => { const d = Math.hypot(x - fx, y - fy) || 1, by = Math.min(12, d * 0.6); return [x - (x - fx) / d * by, y - (y - fy) / d * by]; };
      const line = [...p]; line[line.length - 1] = short(p[p.length - 1], p[p.length - 2]); if (m.both) line[0] = short(p[0], p[1]);
      path(line); on.stroke(); on.setLineDash([]); tip(p[p.length - 1], p[p.length - 2]); if (m.both) tip(p[0], p[1]);
    }
    else if (m.t === "dot") { on.beginPath(); on.arc(m.x, m.y, m.r, 0, 7); on.fill(); }
    else if (m.t === "text") {
      const bits = m.s.replace(/-(?=[\d(])/g, "−").split(/(_(?:\{[^}]*\}|[^\s_,.;:=()+\-−/]+))/).filter(Boolean).map((b) => (b[0] === "_" && b.length > 1 ? [b.slice(1).replace(/[{}]/g, ""), 0.7, 0.56] : [b, 1, 0.34]));  // as Board.words()
      const face = (s) => { on.font = `500 ${m.size * s}px Saira, system-ui, sans-serif`; }, wide = bits.reduce((n, [t, s]) => { face(s); return n + on.measureText(t).width; }, 0);
      on.save(); on.translate(m.x, m.y); if (m.turn) on.rotate(-Math.PI / 2);
      let x = { start: 0, middle: -wide / 2, end: -wide }[m.at];
      for (const over of [false, true]) { let at = x; for (const [t, s, low] of bits) { face(s); if (over) on.fillText(t, at, m.size * low); else { on.strokeStyle = "#fff"; on.lineWidth = 7; on.strokeText(t, at, m.size * low); } at += on.measureText(t).width; } }
      on.restore();
    }
  }
  return el;
}
async function keepPicture(c) {
  const raw = atob(drawBoard(c).toDataURL("image/png").split(",")[1]), bytes = Uint8Array.from(raw, (x) => x.charCodeAt(0));
  const file = new File([bytes], `${c.title.replace(/[^\p{L}\p{N} -]+/gu, "").trim() || "Diagram"}.png`, { type: "image/png" });
  try {
    if (navigator.canShare?.({ files: [file] })) return await navigator.share({ files: [file] });
  } catch (e) { if (e.name === "AbortError") return; }
  const a = document.createElement("a"), url = URL.createObjectURL(file); a.href = url; a.download = file.name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 6e4);
}

/* ---------- a thing in 3D, where there is no table for it ---------- */
/* It turns under a finger, and touching a name lights that part. The shapes and the light are solid.js's. */
let solidUp = null;
function solidOn(c) {
  solidUp?.rest();
  const el = document.createElement("canvas"), names = document.createElement("div"), paint = Solid.mount(el);
  if (!paint) return null;
  const TONES = { gold: [[255, 164, 44], [255, 236, 190]], hot: [[255, 104, 30], [255, 214, 160]], cool: [[84, 176, 246], [220, 242, 255]], pale: [[214, 190, 150], [255, 250, 240]] };
  const LOOKS = { front: [0, 0.12], back: [Math.PI, 0.12], side: [Math.PI / 2, 0.1], "from left": [Math.PI / 2, 0.1], "from right": [-Math.PI / 2, 0.1], top: [0, 1.5], bottom: [0, -1.5], corner: [-0.55, 0.32] };
  const m = c.model, parts = m.parts.map((p) => ({ ...p, mesh: paint.load(Solid.strokes(p.shapes)), glow: 1 })), quick = matchMedia("(prefers-reduced-motion: reduce)");
  const it = { c, el, names, yaw: -0.55, pitch: 0.32, zoom: 1, apart: 0, want: c.apart ? 1 : 0, part: c.part || "", done: c.order?.n || 0, spin: true, held: null, time: 0, grown: quick.matches ? 1 : 0, was: 0 };
  el.className = "sketch-solid"; names.className = "sketch-parts"; el.setAttribute("role", "img"); el.setAttribute("aria-label", `${c.title} in 3D. Drag it to turn it.`);
  const light = () => { for (const b of names.children) b.setAttribute("aria-pressed", b.dataset.part === undefined ? !!it.want : b.dataset.part === it.part); };
  const button = (words, part, go) => { const b = document.createElement("button"); b.type = "button"; b.textContent = words; if (part !== undefined) b.dataset.part = part; b.addEventListener("click", () => { go(); light(); }); names.append(b); };
  button("Take apart", undefined, () => { it.want = it.want ? 0 : 1; it.part = ""; });
  for (const p of parts) button(p.name, p.name, () => { it.part = it.part === p.name ? "" : p.name; });
  light();
  it.told = (s) => {
    it.want = s.apart ? 1 : 0; it.part = s.part || ""; light();
    if (!s.order || s.order.n === it.done) return;
    it.done = s.order.n; const what = s.order.do, by = { left: [-0.9, 0], right: [0.9, 0], up: [0, -0.5], down: [0, 0.5] }[what];
    if (what === "stop") it.spin = false; else if (what === "spin") it.spin = true;
    else if (what === "bigger" || what === "smaller") it.zoom = Math.min(3, Math.max(0.5, it.zoom * (what === "bigger" ? 1.4 : 1 / 1.4)));
    else if (by) { it.yaw += by[0]; it.pitch = Math.max(-1.5, Math.min(1.5, it.pitch + by[1])); it.spin = false; }
    else if (LOOKS[what]) { [it.yaw, it.pitch] = LOOKS[what]; it.spin = what === "corner"; }
  };
  const held = new Map();
  el.addEventListener("pointerdown", (e) => { held.set(e.pointerId, [e.clientX, e.clientY]); el.setPointerCapture(e.pointerId); });
  el.addEventListener("pointermove", (e) => {
    const at = held.get(e.pointerId); if (!at) return;
    const other = [...held].find(([id]) => id !== e.pointerId)?.[1], far = (p) => Math.hypot(p[0] - other[0], p[1] - other[1]);
    if (other) it.zoom = Math.min(3, Math.max(0.5, it.zoom * far([e.clientX, e.clientY]) / (far(at) || 1)));  // two fingers
    else { it.yaw += (e.clientX - at[0]) * 0.008; it.pitch = Math.max(-1.5, Math.min(1.5, it.pitch + (e.clientY - at[1]) * 0.008)); }
    it.spin = false; held.set(e.pointerId, [e.clientX, e.clientY]);
  });
  for (const over of ["pointerup", "pointercancel"]) el.addEventListener(over, (e) => held.delete(e.pointerId));
  it.frame = (ms) => { if (!it.resting) { requestAnimationFrame(it.frame); it.draw(ms); } };
  it.draw = (ms) => {
    const dt = Math.min(0.05, (ms - it.was) / 1000); it.was = ms;
    if (!el.isConnected || document.hidden || !el.clientWidth) return;
    const b = el.getBoundingClientRect(); if (b.bottom < 0 || b.top > innerHeight) return;
    const ease = (a, z, v) => quick.matches ? z : a + (z - a) * (1 - Math.exp(-dt * v)), dpr = Math.min(2, devicePixelRatio || 1), w = Math.round(b.width * dpr), h = Math.round(b.height * dpr);
    if (el.width !== w || el.height !== h) { el.width = w; el.height = h; }
    it.grown = Math.min(1, it.grown + dt / 1.7); it.apart = ease(it.apart, it.want, 2.6); if (!quick.matches) { it.time += dt; if (it.spin && !held.size) it.yaw += 0.22 * dt; }
    const mix = (a, z) => a + (z - a) * it.apart, mid = m.mid.map((v, i) => mix(v, m.loose.mid[i]));
    paint.draw({ dpr, solid: true, time: it.time, grown: it.grown, from: [w / 2, h / 2], centre: [w / 2, h / 2], reach: Math.min(h * 0.5, w * 0.42), view: Solid.view(it.yaw, it.pitch), scale: it.zoom / mix(m.size, m.loose.size), mid }, parts.map((p) => {
      const pose = Solid.posed(p, it.time); p.glow = ease(p.glow, !it.part || it.part === p.name ? it.part ? 1.35 : 1 : 0.2, 5);
      const [body, bright] = TONES[p.tone] || TONES.gold;
      return { ...pose, gone: pose.gone.map((v, k) => v + p.apart[k] * it.apart), mesh: p.mesh, body, bright, glow: p.glow * 0.62 };
    }));
  };
  /* Another one has come: this one stays as a still picture, as a phone allows only so many at once. */
  it.rest = () => {
    if (it.resting) return;
    it.resting = true;
    if (el.isConnected && el.clientWidth) { it.was = 0; it.draw(performance.now()); const still = new Image(); still.className = "sketch-solid"; still.alt = c.title; still.src = el.toDataURL(); el.before(still); }
    for (const p of parts) paint.free(p.mesh); el.getContext("webgl2")?.getExtension("WEBGL_lose_context")?.loseContext(); el.remove(); names.remove();
  };
  requestAnimationFrame(it.frame);
  return solidUp = it;
}

/* ---------- the pad's buttons ---------- */
document.body.insertAdjacentHTML("beforeend", `<section id="pad" role="dialog" aria-label="Sketch pad" hidden>
  <canvas id="pad-sheet" aria-label="Draw here"></canvas>
  <p id="pad-hint">Draw it as roughly as you like</p>
  <div id="pad-top">
    <button id="pad-close" type="button">Back</button>
    <div id="pad-pens" role="group" aria-label="Pens">${Object.entries(pad.PENS).map(([ink, [colour, , name]]) => `<button type="button" data-ink="${ink}" aria-label="${name} pen" style="--pen:${colour}"><i></i></button>`).join("")}<button type="button" aria-label="Rubber"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8.5 19.5L3.8 14.8a1.5 1.5 0 0 1 0-2.1l8.4-8.4a1.5 1.5 0 0 1 2.1 0l5.4 5.4a1.5 1.5 0 0 1 0 2.1l-7.7 7.7zM8 8.5l7.5 7.5M8.5 19.5H20"/></svg></button></div>
    <div id="pad-edit"><button id="pad-undo" type="button">Undo</button><button id="pad-clear" type="button">Clear</button></div>
  </div>
  <div id="pad-go"><button type="button" data-text="Make this a clean diagram">Clean diagram</button><button type="button" data-text="Make this a 3D model">3D model</button><button type="button" data-text="">Tell him what it is</button><button id="pad-mine" type="button" hidden>My signature</button></div>
  <div id="sign-go"><p id="sign-note" role="status"></p><button id="sign-keep" type="button">Keep as my signature</button><p>It stays on your computer. I ask you before every use.</p></div>
</section>`);
$("shot-asks").insertAdjacentHTML("afterend", '<div id="sketch-asks"><button type="button">Make this a clean diagram</button><button type="button">Make this a 3D model</button></div>');
$("sketch-asks").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; wakeAudio(); if (ears.on) ears.stop(false); ask({ text: b.textContent }, "typed"); });
$("pencil").addEventListener("click", () => pad.open());
$("pad-close").addEventListener("click", () => pad.close());
$("pad-undo").addEventListener("click", () => { if (!pad.before.length) return; pad.strokes = pad.before.pop(); pad.tools(); pad.later(); });
$("pad-clear").addEventListener("click", () => { if (pad.strokes.length) pad.change([]); });
$("pad-pens").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; pad.rubbing = !b.dataset.ink; if (b.dataset.ink) pad.ink = b.dataset.ink; pad.tools(); });
$("pad-go").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) b.id === "pad-mine" ? pad.signing(true) : pad.send(b.dataset.text); });
$("sign-keep").addEventListener("click", () => pad.keep());
{
  const sheet = $("pad-sheet");
  sheet.addEventListener("pointerdown", (e) => pad.down(e)); sheet.addEventListener("pointermove", (e) => pad.move(e));
  for (const over of ["pointerup", "pointercancel"]) sheet.addEventListener(over, (e) => pad.end(e));
  for (const touch of ["touchstart", "touchmove"]) sheet.addEventListener(touch, (e) => e.preventDefault(), { passive: false });  // or an iPad selects, zooms and writes for itself
  new ResizeObserver(() => { if (pad.up()) pad.fit(); }).observe(sheet);
}
/* Before the page's own keys, which would type or stop him. */
document.addEventListener("keydown", (e) => {
  if (!pad.up()) return;
  if (e.key === "Escape") pad.close();
  else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") { e.preventDefault(); $("pad-undo").click(); }
  if (e.key !== "Tab" && e.key !== "Enter" && e.key !== " ") e.stopImmediatePropagation();
}, true);
