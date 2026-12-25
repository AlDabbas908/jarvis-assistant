"use strict";
/* Jarvis on the user's phone or iPad. Tap him and talk, or type. jarvis/phone.py is the other end. */

const $ = (id) => document.getElementById(id);
const kept = { get key() { try { return localStorage.getItem("key"); } catch { return this.now; } },
  set key(v) { this.now = v; try { v ? localStorage.setItem("key", v) : localStorage.removeItem("key"); } catch { /* private browsing: until it is closed */ } }, now: null };
const HOME = navigator.standalone || matchMedia("(display-mode: standalone)").matches;  // opened from the home screen
const IOS = /iPhone|iPad/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const PAD = IOS && !/iPhone/.test(navigator.userAgent) && Math.min(screen.width, screen.height) > 700, IT = PAD ? "iPad" : "phone";  // an iPad's browser says that it is a Mac, and so does an iPhone's when asked for the desktop site
const wide = matchMedia("(min-width: 700px) and (min-height: 600px)");  // room for the day and his jobs beside him
const now = { state: "ready", alerts: "", seen: 0, asked: 0, by: "", level: 0, voice: true, hears: true, note: "" };

/* ---------- asking him ---------- */
function call(path, body, more = {}) {
  const sound = body instanceof ArrayBuffer;
  return fetch(path, { method: body === undefined ? "GET" : "POST", cache: "no-store", body: body === undefined ? undefined : sound ? body : JSON.stringify(body), ...more,
    headers: { ...(kept.key ? { Authorization: `Bearer ${kept.key}` } : {}), ...(body === undefined ? {} : { "Content-Type": sound ? "application/octet-stream" : "application/json" }), ...more.headers } });
}
const LOST = "I can't be reached. Check that Tailscale is on here, and that your computer is on.";

async function ask(body, by) {
  day.show(false);
  const turn = ++now.asked;
  now.by = by; following = true; player.stop(); show("thinking");
  let done = false, spoken = "", got = null;
  const photo = shot.take(), figure = photo && addPhoto(photo);
  if (photo) body = { photo: photo.slice(photo.indexOf(",") + 1), ...(body instanceof ArrayBuffer ? { sound: base64(body) } : body) };
  try {
    got = await call("/api/say", body, { headers: { "X-Voice": quiet() ? "off" : "on" } });
    if (got.status === 401) return pairing(`This ${IT} was disconnected. Say “connect my ${IT}” to Jarvis on your computer to let it back in.`);
    if (!got.ok) throw new Error(got.status);
    const reader = got.body.getReader(), text = new TextDecoder();
    let rest = "";
    for (;;) {
      const { value, done: over } = await reader.read();
      if (over) break;
      rest += text.decode(value, { stream: true });
      const lines = rest.split("\n"); rest = lines.pop();
      for (const l of lines) {
        if (!l.trim()) continue;
        const e = JSON.parse(l);
        if (e.done) done = true;
        if (e.said) { if (e.said.who === "him") spoken = e.said.text; add(e.said); }
        if (e.card) addCard(e.card);
        if (e.board) onBoard(e.board, turn);
        if (e.marks) ring(e.marks);
        if (turn !== now.asked) continue;  // something else was asked meanwhile: his words still count, his voice doesn't
        if (e.partial !== undefined) growing(e.partial);
        if (e.sound) player.add(e.sound, e.rate);
      }
    }
    if (!done) throw new Error("cut off");
  } catch {
    if (photo && !got && !shot.pic) { figure.remove(); shot.put(photo); }  // it never left: they can ask again
    if (turn === now.asked) { show("lost"); setTimeout(look, 2500); }
    return;
  }
  growing("");
  if (turn !== now.asked) return;
  if (photo) from(figure.querySelector("ellipse") ? figure : [...said.querySelectorAll(".him")].pop());
  await player.over();
  if (turn !== now.asked) return;
  show("ready");
  if (by === "voice" && /\?\s*$/.test(spoken) && !document.hidden) listen();  // he asked something: hear the answer
}

/* What was said while this page was away or shut. */
async function look() {
  if (document.hidden || !kept.key || $("talk").hidden) return;
  try {
    const got = await call(`/api/state?after=${now.seen}`);
    if (got.status === 401) return pairing(`This ${IT} was disconnected. Say “connect my ${IT}” to Jarvis on your computer to let it back in.`);
    if (!got.ok) throw new Error(got.status);
    const s = await got.json();
    const fresh = s.said.filter((l) => l.n > now.seen);
    s.said.forEach(add);
    if ((!day.met || fresh.length) && !shot.pic) day.show(!s.said.some((l) => s.now - l.at < DAY_AFTER / 1000) && (!day.met || day.on));
    day.met = true; if (day.on || !day.was || wide.matches) day.look();
    now.seen = s.n; now.hears = s.hears; $("camera").hidden = !s.photos; now.voice = s.voice; now.alerts = s.alerts || ""; alerts.offer(); press.offer(s.button); car.offer(s.car);
    document.body.dataset.character = s.character;
    if (now.state === "lost") show("ready");
    awake.offer();
  } catch { if (now.state === "ready") show("lost"); }
}
setInterval(() => { if (["ready", "lost"].includes(now.state)) look(); }, 8000);
document.addEventListener("visibilitychange", () => { if (document.hidden) { day.left = Date.now(); if (now.state === "listening") ears.stop(false); } else { if (now.state === "ready" && !shot.pic && Date.now() - Math.max(day.left, day.talked) > 6e4 && Date.now() - day.talked > DAY_AFTER) day.show(true); look(); } });

/* ---------- the day, as cards (jarvis/needs.py) ---------- */
/* What is next, what needs them and the weather, until the talk begins, and again when they come back to the page later. */
const DAY_AFTER = 10 * 60e3;
const day = {
  on: false, met: false, talked: 0, left: 0, was: "",  // met: the page has heard from him once
  show(on) {
    if (!on) this.talked = Date.now();
    if (on && !this.on) this.look();
    if (on) document.body.classList.remove("looking");
    this.on = on; document.body.classList.toggle("day", on); this.button();
    if (!on) toEnd();
  },
  button() {
    $("flip").hidden = this.on ? !said.children.length : !this.was;
    $("flip").textContent = this.on ? "Conversation" : wide.matches ? "Hide conversation" : "Today";
  },
  async look() {
    try {
      const got = await call(wide.matches ? "/api/day?wall=1" : "/api/day");
      if (got.ok) this.draw(await got.json());
    } catch { /* look() says so when he can't be reached */ }
  },
  draw(d) {
    this.last = d;
    const card = (title, side, body) => `<section><header><h2>${esc(title)}</h2>${side ? `<span>${esc(side)}</span>` : ""}</header>${body}</section>`, n = d.needs;
    const next = d.next ? card(d.next.title, d.next.when, `<p>${esc(d.next.text)}</p>`) : "",
      needs = n ? n.items.length ? card(needsTitle(n.items.length), "", needsRows(n.items)) : card("Needs you", "", `<p>${needsNone(n.sure)}</p>`) : "",
      weather = d.weather ? card("Weather", d.weather.temp, `<p>${esc(d.weather.text)}</p>`) : "";
    if (wide.matches) this.beside((d.today?.length ? dayHours(d, card) : next) + weather, needs + dayJobs(d, card));
    else { const html = next + needs + weather; if (html !== this.was) $("day").innerHTML = this.was = html; }
    this.button();
  },
  /* On a wide page, either side of him. A side is only drawn again when it has changed, so that it stays where it was scrolled to. */
  beside(...sides) {
    if (!$("day").querySelector(".side")) $("day").innerHTML = sides.map(() => '<div class="side"></div>').join("");
    [...$("day").children].forEach((side, i) => { if (side.was !== sides[i]) side.innerHTML = side.was = sides[i]; });
    this.was = sides.join("") || " ";
  },
};
/* Today by the hour (jarvis/needs.py, today). Of what is over, only the last. */
function dayHours(d, card) {
  const last = d.today.findLastIndex((e) => e.when === "past"), left = d.today.filter((e, i) => e.when !== "past" || i === last), n = d.next || {};
  const side = n.title === "Next" && n.when ? `next ${n.when}` : left.some((e) => ["now", "next"].includes(e.when) && e.at) ? "" : "nothing else";
  return card("Today", side, `<ul class="hours">${left.map((e) => `<li class="${esc(e.when)}"><time>${esc(e.at || "All day")}</time><p><b>${esc(e.title)}</b>` +
    `${e.where || e.to ? `<span>${esc([e.where, e.to && `until ${e.to}`].filter(Boolean).join(", "))}</span>` : ""}</p></li>`).join("")}</ul>`) + (n.title === "Tomorrow" ? card(n.title, n.when, `<p>${esc(n.text)}</p>`) : "");
}
/* What he is working on, and has done today (jarvis/phone.py, wall). */
function dayJobs(d, card) {
  const on = d.jobs || [], done = d.done || [];
  return card("Jobs", on.length ? `${on.length} in hand` : "", (on.length ? `<ul class="work">${on.map((j) => `<li data-state="${esc(j.state)}"><b>${esc(j.title)}</b><span>${esc(j.detail)}</span>` +
    `<i class="track${j.progress == null ? " open" : ""}"><i style="width:${j.progress == null ? 30 : Math.round(j.progress * 100)}%"></i></i></li>`).join("")}</ul>` : "<p>Nothing in hand.</p>") +
    (done.length ? `<h3>Done today</h3><ul class="hours">${done.map((x) => `<li><time>${esc(x.at)}</time><p>${esc(x.what)}</p></li>`).join("")}</ul>` : ""));
}
wide.addEventListener("change", () => { document.body.classList.toggle("wide", wide.matches); $("day").innerHTML = day.was = ""; if (day.last) day.draw(day.last); day.look(); toEnd(); });
document.body.classList.toggle("wide", wide.matches);
$("flip").addEventListener("click", () => day.show(!day.on));
$("day").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.read) needsRead(b);
  if (b.dataset.say) { wakeAudio(); if (ears.on) ears.stop(false); ask({ text: b.dataset.say }, "typed"); }
  if (b.dataset.skip) {
    const n = day.last.needs;
    day.draw({ ...day.last, needs: { ...n, items: n.items.filter((i) => i.key !== b.dataset.skip) } });
    call("/api/skip", { key: b.dataset.skip }).then(() => day.look()).catch(() => {});
  }
});

/* ---------- what is on the page ---------- */
function show(state) {
  now.state = document.body.dataset.state = state;
  $("state").textContent = { ready: now.note || (shot.pic ? now.hears ? "Tap him and ask about it" : "Ask about it below" : now.hears ? "Tap him and talk" : "Type to him below"), listening: "I'm listening. Tap when you're done", thinking: "One moment", speaking: "Tap to interrupt", lost: LOST, waking: "" }[state];
  $("core-does").textContent = { listening: "Done talking", speaking: "Stop him and talk" }[state] || `Talk to ${document.body.dataset.character === "friday" ? "Friday" : "Jarvis"}`;
  now.note = "";
}
const said = $("said");
/* Follow the conversation, unless it was scrolled back. */
let following = true, tall = 0;
const toEnd = () => { if (following) said.scrollTop = said.scrollHeight; tall = said.clientHeight; };
said.addEventListener("scroll", () => { if (said.clientHeight === tall) following = said.scrollHeight - said.scrollTop - said.clientHeight < 60; }, { passive: true });
new ResizeObserver(toEnd).observe(said);  // the keyboard came up, or he grew
function atEnd(change) { change(); toEnd(); }
const shownLines = new Set();
function add(line) {
  if (line.n) { if (shownLines.has(line.n) || !line.text) return; shownLines.add(line.n); now.seen = Math.max(now.seen, line.n); }
  atEnd(() => {
    if (line.who === "him") $("growing")?.remove();
    const p = document.createElement(line.who === "him" ? "div" : "p");
    p.className = line.who === "him" ? "him md" : line.who;
    if (line.who === "him") p.innerHTML = md(line.text); else p.textContent = line.text;  // md() escapes everything first
    if (line.who === "you") drawing(false);
    place(p);
    while (said.children.length > 80) said.firstChild.remove();
  });
}
function growing(text) {
  atEnd(() => {
    let p = $("growing");
    if (!text) return p?.remove();
    if (!p) { p = document.createElement("p"); p.id = "growing"; p.className = "him"; place(p); }
    p.textContent = text;
  });
}
/* The drawing he is explaining. His voice comes a little ahead, so a step goes up when what was sent before it has been heard. */
let board = null;
/* While he explains it, his words go above the drawing, so that it stays in sight, and he makes room for it. */
function drawing(on) { document.body.classList.toggle("drawing", on); }
function place(p) { if (document.body.classList.contains("drawing") && board?.box.isConnected && p.classList.contains("him")) board.box.before(p); else said.append(p); }
function onBoard({ key, at, over }, turn) {
  if (board?.c.key !== key) return;
  const b = board, wait = audio.ctx ? Math.max(0, player.until - audio.ctx.currentTime) : 0;
  setTimeout(() => atEnd(() => Board.at(b.box, b.c, turn === now.asked ? at : b.c.steps.length, !over)), wait * 1000);
}
function addCard(c) {
  if (c.scene) {
    return atEnd(() => {
      const box = document.createElement("section"); box.className = "card";
      box.innerHTML = `<h2>${esc(c.title)}</h2>${Board.html(c)}`;
      said.append(box); board = { c, box }; drawing(true); Board.at(box, c, c.at);
    });
  }
  atEnd(() => {
    const box = document.createElement("section"); box.className = "card";
    box.innerHTML = `<h2>${esc(c.title)}</h2>` + (c.to ? `<p>To ${esc(c.to)}</p><div class="letter">${esc(c.text)}</div>` : c.pictures ? c.pictures.map((p) => `<img src="${esc(p)}" alt="">`).join("") + `<p class="from">${esc(c.text)}</p>` : `<div class="md">${md(c.text)}</div>`) +
      (c.link ? `<a class="watch" href="${esc(c.link)}" target="_blank" rel="noopener">Watch it</a>` : "");
    said.append(box);
  });
}

/* ---------- a photo to ask about (jarvis/photo.py) ---------- */
/* It is made smaller here, which leaves out where and when it was taken, and goes with the question: nothing is sent before that. */
const WIDEST = 2000;
const shot = {
  pic: "",
  async pick(file) {
    if (!file) return;
    try {
      const url = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(file); });
      const img = new Image(); img.src = url; await img.decode();
      const k = Math.min(1, WIDEST / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
      const on = c.getContext("2d"); on.fillStyle = "#fff"; on.fillRect(0, 0, c.width, c.height); on.drawImage(img, 0, 0, c.width, c.height);
      this.put(c.toDataURL("image/jpeg", 0.86));
    } catch { add({ who: "fault", text: "I couldn't open that photo. Try another." }); day.show(false); }
  },
  put(pic) {
    this.pic = pic; $("shot").hidden = !pic; document.body.classList.toggle("asking", !!pic);
    pic ? $("shot-pic").src = pic : $("shot-pic").removeAttribute("src");
    $("text").placeholder = pic ? "Or type about it" : "Or type to Jarvis";
    $("send").hidden = !$("text").value.trim();
    if (pic) day.show(false);
    if (["ready", "lost"].includes(now.state)) show(now.state);
    toEnd();
  },
  take() { const pic = this.pic; if (pic) this.put(""); return pic; },
};
let asked = null;  // the last photo sent, as it is on the page
function addPhoto(pic) {
  const f = document.createElement("figure");
  f.innerHTML = `<img alt="Your photo"><svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true"></svg>`;
  f.querySelector("img").src = pic;
  document.body.classList.add("looking");
  atEnd(() => { drawing(false); said.append(f); });
  f.querySelector("img").decode().then(toEnd, () => {});
  return asked = f;
}
/* Read from here on, rather than from the end. */
function from(line) {
  if (!line) return;
  following = false; said.scrollTop += line.getBoundingClientRect().top - said.getBoundingClientRect().top - 22;
}
/* Round what he found wrong. Each is [left, top, right, bottom], as parts of the photo. */
function ring(marks) {
  if (!asked) return;
  asked.querySelector("svg").innerHTML = marks.map(([l, t, r, b]) => `<ellipse cx="${(l + r) / 2}" cy="${(t + b) / 2}" rx="${(r - l) * 0.6}" ry="${(b - t) * 0.8}"/>`).join("");
  asked.querySelector("img").alt = "Your photo, with a ring round the mistake";
}
function base64(buffer) {
  const b = new Uint8Array(buffer); let s = "";
  for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192));
  return btoa(s);
}
$("camera").addEventListener("click", () => { if (ears.on) { ears.stop(false); } $("file").click(); });
$("file").addEventListener("change", () => { const f = $("file").files[0]; shot.pick(f).finally(() => { $("file").value = ""; }); });
$("shot-no").addEventListener("click", () => shot.put(""));
$("shot-asks").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; wakeAudio(); if (ears.on) ears.stop(false); ask({ text: b.textContent }, "typed"); });

/* ---------- his voice ---------- */
const audio = { ctx: null };
function wakeAudio() {  // only allowed from a tap
  audio.ctx ??= new (window.AudioContext || window.webkitAudioContext)();
  if (audio.ctx.state !== "running") audio.ctx.resume();
  return audio.ctx;
}
const session = (type) => { try { if (navigator.audioSession) navigator.audioSession.type = type; } catch { /* not on this phone */ } };
const player = {
  until: 0, parts: new Set(), meter: null, waiting: [],
  add(sound, rate) {
    if (!audio.ctx || quiet()) return;
    const raw = atob(sound), n = raw.length >> 1, piece = audio.ctx.createBuffer(1, n, rate), to = piece.getChannelData(0);
    for (let i = 0; i < n; i++) { const v = raw.charCodeAt(2 * i) | raw.charCodeAt(2 * i + 1) << 8; to[i] = (v > 32767 ? v - 65536 : v) / 32768; }
    if (!this.meter) { this.meter = audio.ctx.createAnalyser(); this.meter.fftSize = 512; this.meter.connect(audio.ctx.destination); }
    if (audio.ctx.state !== "running") audio.ctx.resume();
    session("playback");
    const part = audio.ctx.createBufferSource(); part.buffer = piece; part.connect(this.meter);
    const at = Math.max(audio.ctx.currentTime + 0.04, this.until);
    part.start(at); this.until = at + piece.duration; this.parts.add(part);
    part.onended = () => { this.parts.delete(part); if (!this.parts.size) this.settle(); };
    if (now.state !== "speaking") show("speaking");
  },
  settle() { this.waiting.splice(0).forEach((go) => go()); if (now.state === "speaking") show("thinking"); },
  over() { return this.parts.size ? new Promise((go) => this.waiting.push(go)) : Promise.resolve(); },
  stop() { const parts = [...this.parts]; this.parts.clear(); this.until = 0; for (const p of parts) { p.onended = null; try { p.stop(); } catch { /* it hadn't begun */ } } this.waiting.splice(0).forEach((go) => go()); },
  loud() { if (!this.parts.size || !this.meter) return 0; const d = this.wave ??= new Float32Array(512); this.meter.getFloatTimeDomainData(d); return Math.sqrt(d.reduce((s, v) => s + v * v, 0) / d.length); },
};
const quiet = () => $("quiet").getAttribute("aria-pressed") === "true";

/* ---------- the microphone ---------- */
const WAIT = 8, PAUSE = 1.3, LONGEST = 55;  // seconds: for the first word, that end a sentence, and the most at a time
const ears = {
  on: null,
  async start() {
    const ctx = wakeAudio();
    session("play-and-record");
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    if (!this.ready) { await ctx.audioWorklet.addModule("/mic.js"); this.ready = true; }
    const from = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx, "mic", { numberOfOutputs: 0 });
    const it = this.on = { stream, from, node, pieces: [], floor: 0.01, spoke: 0, still: 0, time: 0 };
    node.port.onmessage = ({ data: piece }) => {
      if (this.on !== it) return;
      const secs = piece.length / ctx.sampleRate, loud = Math.sqrt(piece.reduce((s, v) => s + v * v, 0) / piece.length);
      it.pieces.push(piece); it.time += secs; now.level = loud;
      it.floor = loud < it.floor ? it.floor * 0.7 + loud * 0.3 : it.floor * 1.003;  // the room: down quickly, up slowly
      const talking = loud > Math.max(0.006, it.floor * 3);
      if (talking) { it.spoke += secs; it.still = 0; } else it.still += secs;
      if (it.time > LONGEST || (it.spoke > 0.2 ? it.still > PAUSE : it.time > WAIT)) this.stop(it.spoke > 0.2);
    };
    from.connect(node);
  },
  stop(send) {
    const it = this.on;
    if (!it) return;
    this.on = null; now.level = 0;
    it.from.disconnect(); it.node.port.onmessage = null; it.stream.getTracks().forEach((t) => t.stop());
    session("playback");
    if (send) return ask(at16k(it.pieces, audio.ctx.sampleRate), "voice");
    now.note = "I didn't hear anything. Tap and try again"; show("ready");
  },
};
/* As speech recognition wants it: 16,000 a second, 16 bit. Averaging what falls together keeps the hiss out. */
function at16k(pieces, rate) {
  const all = new Float32Array(pieces.reduce((n, p) => n + p.length, 0)); let at = 0;
  for (const p of pieces) { all.set(p, at); at += p.length; }
  const step = rate / 16000, out = new Int16Array(Math.floor(all.length / step));
  for (let i = 0; i < out.length; i++) {
    const a = Math.floor(i * step), b = Math.max(a + 1, Math.min(all.length, Math.floor((i + 1) * step))); let sum = 0;
    for (let k = a; k < b; k++) sum += all[k];
    out[i] = Math.max(-1, Math.min(1, sum / (b - a))) * 32767;
  }
  return out.buffer;
}
async function listen() {
  if (ears.on || now.opening) return;
  if (!now.hears) { now.note = "I can't hear at the moment. Type below"; return show("ready"); }
  now.opening = true; now.asked++; player.stop(); growing(""); show("listening"); day.show(false);
  try { await ears.start(); } catch (e) {
    session("playback");
    now.note = e.name === "NotAllowedError" ? `I need the microphone. Allow it for this page in your ${IT}'s settings, or type below` : "The microphone didn't open. Try again, or type below";
    show("ready");
  } finally { now.opening = false; }
}

$("core").addEventListener("click", () => {
  wakeAudio();
  if (ears.on) return ears.stop(ears.on.spoke > 0.1);
  if (["speaking", "thinking"].includes(now.state)) call("/api/stop", {}).catch(() => {});
  if (now.state === "thinking") { now.asked++; player.stop(); return show("ready"); }
  listen();
});
$("type").addEventListener("submit", (e) => {
  e.preventDefault(); wakeAudio();
  const text = $("text").value.trim();
  if (!text) return;
  $("text").value = ""; $("send").hidden = true;
  if (ears.on) { ears.stop(false); }
  ask({ text }, "typed");
});
$("text").addEventListener("input", () => { $("send").hidden = !$("text").value.trim(); });
/* With a keyboard on an iPad: just start typing, and Esc to stop him. */
document.addEventListener("keydown", (e) => {
  if (!wide.matches || $("talk").hidden || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "Escape") {
    if (ears.on) return ears.stop(false);
    if (!["speaking", "thinking"].includes(now.state)) return;
    call("/api/stop", {}).catch(() => {}); now.asked++; player.stop(); growing(""); show("ready");
  } else if (e.key.length === 1 && e.key !== " " && !document.activeElement?.matches("input")) $("text").focus();
});
for (const on of ["focus", "blur"]) $("text").addEventListener(on, () => document.body.classList.toggle("typing", on === "focus"));
$("quiet").addEventListener("click", () => {
  const on = !quiet(); $("quiet").setAttribute("aria-pressed", on);
  if (on) player.stop();
});

/* ---------- standing on a desk ---------- */
/* The screen stays on while this page is open, if they want: an iPad beside them, with the day and his jobs on it. */
const awake = {
  lock: null, want: false, busy: false,
  offer() { if ($("awake").hidden) { $("awake").hidden = !(wide.matches && "wakeLock" in navigator); try { this.want = localStorage.getItem("awake") === "1"; } catch { /* asked each time */ } } if (this.want && !this.lock) this.keep(); },
  async keep() {
    if (this.busy) return;  // one is being asked for, and is looked at when it comes
    if (this.want && !this.lock && !document.hidden) {
      this.busy = true;
      try { const lock = this.lock = await navigator.wakeLock.request("screen"); lock.addEventListener("release", () => { if (this.lock === lock) { this.lock = null; $("awake").setAttribute("aria-pressed", false); } }); }
      catch { /* low on battery, or not allowed: tried again at the next tap or look */ }
      this.busy = false;
    }
    if (!this.want) this.lock?.release();
    $("awake").setAttribute("aria-pressed", !!(this.want && this.lock));
  },
};
$("awake").addEventListener("click", async () => {
  awake.want = !(awake.want && awake.lock);
  try { localStorage.setItem("awake", awake.want ? "1" : ""); } catch { /* until it is closed */ }
  await awake.keep();
  if (awake.want && !awake.lock) { now.note = "The screen can't be kept on just now"; if (now.state === "ready") show("ready"); }
});
document.addEventListener("visibilitychange", () => awake.keep());

/* ---------- alerts while this page is shut (jarvis/phone_alerts.py) ---------- */
const alerts = {
  agreed: "", busy: false,
  /* An iPhone only allows them to a page on its home screen, and there 18.4 and later show them without sw.js. */
  can: () => (HOME || !IOS) && "Notification" in window && "PushManager" in window && ("pushManager" in window || "serviceWorker" in navigator),
  offer() {
    const may = now.alerts && this.can() ? Notification.permission : "";
    $("offer").hidden = this.busy ? $("offer").hidden : may !== "default";
    if (may === "granted" && this.agreed !== now.alerts && !this.busy) this.on().catch(() => { /* tried again at the next look */ });
  },
  async on() {  // each time he is opened too, as a phone can change the address without a word
    const key = now.alerts;
    this.busy = true;
    try {
      let from = window.pushManager;
      if (!from) { await navigator.serviceWorker.register("/sw.js"); from = (await navigator.serviceWorker.ready).pushManager; }
      let at = await from.getSubscription();
      const old = at?.options?.applicationServerKey;
      if (old && btoa(String.fromCharCode(...new Uint8Array(old))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") !== key) { await at.unsubscribe(); at = null; }
      at ??= await from.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0)) });
      if (!(await call("/api/alerts", at.toJSON())).ok) throw new Error("not taken");
      this.agreed = key;
    } finally { this.busy = false; }
  },
};
$("offer-yes").addEventListener("click", async () => {
  if (alerts.busy) return;
  const may = await Notification.requestPermission();  // first, as only a tap may ask
  if (may === "default") return;
  if (may === "denied") { $("offer").hidden = true; return add({ who: "tip", text: `This ${IT} doesn't allow it. You can change that in its settings, under Notifications${IOS ? ", Jarvis" : ""}.` }); }
  try { await alerts.on(); $("offer").hidden = true; } catch { $("offer-why").textContent = "That didn't work. Check that Tailscale is on, then try again."; }
});

/* ---------- the two shortcuts on an iPhone: one press (jarvis/phone_button.py), and Siri in the car (jarvis/phone_car.py) ---------- */
const HERE = ["talk", "press", "car"];
function steps(id) { HERE.forEach((m) => { $(m).hidden = m !== (id || "talk"); }); document.body.classList.toggle("steps", !!id); }
const shortcut = (id, ask) => ({
  key: "", seen: "",
  asked(may) { if (may === "show" && this.seen !== "show" && IOS && !PAD) this.open(); this.seen = may; },
  open() {
    if (ears.on) ears.stop(false);
    $("press-offer").hidden = true; steps(id); $(id).scrollTop = 0;
    this.key = ""; $(`${id}-copied`).textContent = "";
  },
  /* The key is fetched first and copied at a second tap if need be: an iPhone lets a page copy only right after one. */
  async copy() {
    const note = $(`${id}-copied`); note.className = "copied";
    try {
      if (!this.key) {
        const got = (async () => { const r = await call("/api/button", ask); if (!r.ok) throw new Error(r.status); return this.key = (await r.json()).paste; })();
        if (window.ClipboardItem) await navigator.clipboard.write([new ClipboardItem({ "text/plain": got.then((k) => new Blob([k], { type: "text/plain" })) })]);
        else { await got; await navigator.clipboard.writeText(this.key); }
      } else await navigator.clipboard.writeText(this.key);
      note.textContent = "Copied.";
    } catch { note.className = "copied bad"; note.textContent = this.key ? "Tap once more to copy it." : LOST; }
  },
  close() { steps(""); look(); },
});
const press = shortcut("press", {}), car = shortcut("car", { car: true });
press.no = { get: () => { try { return localStorage.getItem("no-button"); } catch { return ""; } }, set: () => { try { localStorage.setItem("no-button", "1"); } catch { /* asked again next time */ } } };
press.offer = (may) => {
  press.asked(may);
  $("press-offer").hidden = !(IOS && !PAD && may === "offer" && !press.no.get() && $("offer").hidden);  // one thing at a time
};
car.offer = (may) => { $("press-car").hidden = !may; car.asked(may); };
$("press-yes").addEventListener("click", () => press.open());
$("press-no").addEventListener("click", () => { press.no.set(); $("press-offer").hidden = true; });
$("press-car").addEventListener("click", () => car.open());
for (const [id, it] of [["press", press], ["car", car]]) {
  $(`${id}-copy`).addEventListener("click", () => it.copy());
  $(`${id}-done`).addEventListener("click", () => it.close());
}

/* ---------- being let in ---------- */
function pairing(why) {
  kept.key = null; ears.on && ears.stop(false); player.stop(); now.asked++;
  $("talk").hidden = $("press").hidden = $("car").hidden = true; $("pair").hidden = false; document.body.dataset.state = "pair"; document.body.classList.remove("steps");
  $("pair-what").textContent = `Connect this ${IT}`;
  $("pair-why").textContent = why || `Say “connect my ${IT}” to Jarvis on your computer. Then type the code he shows.`;
}
async function pair(code) {
  try {
    const got = await call("/api/pair", PAD ? { code, device: "iPad" } : { code }), s = await got.json();
    if (s.key) { kept.key = s.key; return true; }
    pairing(`That code didn't work. Say “connect my ${IT}” to Jarvis for a new one.`);
  } catch { pairing(LOST); }
  $("pair-why").className = "bad";
  return false;
}
$("code").addEventListener("submit", async (e) => { e.preventDefault(); if (await pair($("code-text").value)) open(); });

async function open() {
  $("pair").hidden = true; $("talk").hidden = false; show("ready");
  await look();
  if (HOME || !kept.key) return;
  /* An app on the home screen is another browser to an iPhone, and starts at this page's address: so that holds a code of its own. */
  if (IOS) {
    const renew = async () => {
      if (document.hidden) return;
      try { const { code } = await (await call("/api/again", {})).json(); if (code) history.replaceState(null, "", `/?pair=${code}`); } catch { /* it can be typed there */ }
    };
    await renew(); setInterval(renew, 8 * 60e3); document.addEventListener("visibilitychange", renew);
    if (!said.children.length) add({ who: "tip", text: "To keep me on your home screen, tap Share, then Add to Home Screen. From there I can send you alerts too." });
  } else { const l = document.createElement("link"); l.rel = "manifest"; l.href = "/app.json"; document.head.append(l); }
}
(async () => {
  const code = new URLSearchParams(location.search).get("pair");
  if (kept.key && code) {  // the key goes first: the code may be an old one. But if the phone was locked out since, the code is what counts
    try { if ((await call("/api/state")).status === 401) kept.key = null; } catch { /* can't tell now */ }
  }
  if (!kept.key && code && !await pair(code)) return;
  if (location.search && !IOS) history.replaceState(null, "", "/");
  kept.key ? open() : pairing();
})();

/* ---------- him ---------- */
const GOLD = [[255, 96, 14], [255, 164, 44], [255, 236, 190]], WORK = [[255, 62, 8], [255, 138, 28], [255, 224, 160]], FAIL = [[190, 20, 20], [255, 84, 70], [255, 206, 196]],
  ICE = [[24, 60, 190], [96, 150, 255], [224, 234, 255]], ORCHID = [[112, 34, 196], [240, 108, 186], [255, 234, 224]];
const still = matchMedia("(prefers-reduced-motion: reduce)"), canvas = $("holo");
const him = { paint: Holo.mount(canvas), last: 0, born: 0, r: 0, turns: Holo.LAYERS.map((_, i) => i * 1.3), tones: GOLD.map((t) => [...t]), heard: [], flow: 20, pace: 1, chill: 0, restless: 0 };
canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); him.paint = null; });
canvas.addEventListener("webglcontextrestored", () => { him.paint = Holo.mount(canvas); });
function draw(ms) {
  requestAnimationFrame(draw);
  if (document.hidden || ms - him.last < (still.matches ? 250 : 30) || !him.paint) return;
  const dt = Math.min(0.06, (ms - him.last) / 1000), t = ms / 1000, st = now.state, ease = (a, b, k) => still.matches ? b : a + (b - a) * (1 - Math.exp(-dt * k));
  him.last = ms; him.born ||= ms;
  const spot = $("talk").hidden ? null : $("core").getBoundingClientRect(), size = spot ? spot.width / 2 : Math.min(innerWidth * 0.31, innerHeight * 0.17);
  const x = spot ? spot.left + size : innerWidth / 2, y = spot ? spot.top + size : size + innerHeight * 0.1, reach = Holo.REACH;
  him.r = him.r ? ease(him.r, size, 7) : size;
  if (wide.matches && him.at) him.at = [ease(him.at[0], x, 7), ease(him.at[1], y, 7)]; else him.at = [x, y];  // there he goes from the middle to the top
  const px = Math.min(1100, Math.round(size * 2 * reach * Math.min(devicePixelRatio || 1, 2) / 20) * 20);
  if (px > 0 && Math.abs(px - canvas.width) > 10 && Math.abs(him.r - size) < 1) canvas.width = canvas.height = px;
  Object.assign(canvas.style, { width: `${him.r * 2 * reach}px`, height: `${him.r * 2 * reach}px`, left: `${him.at[0] - him.r * reach}px`, top: `${him.at[1] - him.r * reach}px` });
  const voice = Math.min(1, player.loud() * 5.5), hear = st === "listening", busy = st === "thinking", breath = still.matches ? 0 : Math.sin(t * Math.PI * 2 / 5), bump = (t * 7.2) % 40;
  him.heard.unshift(Math.max(voice, hear ? Math.min(1, now.level * 9) : 0)); him.heard.length = 32;
  him.pace = ease(him.pace, busy ? 5 : voice ? 1.7 : st === "lost" ? 0.3 : 1, 2); him.chill = ease(him.chill, hear ? 1 : 0, 6); him.restless = ease(him.restless, busy ? 1 : 0, 4);
  const want = st === "lost" ? FAIL : document.body.dataset.character === "ultron" ? ICE : document.body.dataset.character === "friday" ? ORCHID : busy ? WORK : GOLD, dim = st === "lost" ? 0.45 : 1;
  him.tones.forEach((tone, i) => tone.forEach((v, k) => { tone[k] = ease(v, want[i][k] * dim, 4); }));
  if (!still.matches) him.turns = him.turns.map((a, i) => a + dt * him.pace * Holo.LAYERS[i].spin);
  const friday = document.body.dataset.character === "friday", wave = Float32Array.from({ length: 32 }, (_, i) => 0.24 + 0.1 * breath + (still.matches ? 0 : 0.42 * Math.exp(-((i - bump) ** 2) / 14)) + 0.95 * (him.heard[hear ? 31 - i : i] || 0));
  him.flow += still.matches ? 0 : dt * (1 + 2.2 * him.restless + 0.6 * voice);
  him.paint({
    solid: true,  // or an Apple screen shows nothing of him
    turns: him.turns, lean: still.matches ? [0.08, 0.1] : [0.12 * Math.sin(t * 0.3), 0.16 * Math.cos(t * 0.23)], scale: 1 + 0.02 * breath + 0.05 * voice, time: still.matches ? 0 : t,
    wave, hidden: friday, her: friday && { size: 1.04 * (1 + 0.018 * breath + 0.05 * voice), grow: still.matches ? 1 : Math.min(1, (ms - him.born) / 1800), light: 1.15 * (1 + 0.35 * voice), wave, voice, hear: him.chill, restless: him.restless,
      time: t % 1000, flow: him.flow, tones: { low: him.tones[0], mid: him.tones[1], high: him.tones[2], cool: [124, 200, 255] } },
    grown: still.matches ? 1 : Math.min(1, (ms - him.born) / 1800), rim: him.chill, chill: him.chill, restless: him.restless, focus: 0, focused: 0,
    tones: { low: him.tones[0], mid: him.tones[1], high: him.tones[2], cool: [124, 200, 255] },
  });
}
requestAnimationFrame(draw);
