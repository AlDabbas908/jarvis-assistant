"use strict";
/* Jarvis on the user's phone or iPad. Tap him and talk, or type. jarvis/phone.py is the other end. */

const $ = (id) => document.getElementById(id);
const kept = { get key() { try { return localStorage.getItem("key"); } catch { return this.now; } },
  set key(v) { this.now = v; try { v ? localStorage.setItem("key", v) : localStorage.removeItem("key"); } catch { /* private browsing: until it is closed */ } }, now: null };
const HOME = navigator.standalone || matchMedia("(display-mode: standalone)").matches;  // opened from the home screen
const IOS = /iPhone|iPad/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const PAD = IOS && !/iPhone/.test(navigator.userAgent) && Math.min(screen.width, screen.height) > 700, IT = PAD ? "iPad" : "phone";  // an iPad's browser says that it is a Mac, and so does an iPhone's when asked for the desktop site
const wide = matchMedia("(min-width: 700px) and (min-height: 600px)");  // room for the day and his jobs beside him
const seeing = () => typeof vision !== "undefined" && vision.on;  // the camera is open (vision.js, which comes after this)
const now = { state: "ready", alerts: "", seen: 0, asked: 0, by: "", level: 0, voice: true, hears: true, note: "", two: [] };  // two: the languages of the two people he interprets between

function setRecord(on) {
  now.offRecord = !!on;
  try { on ? localStorage.setItem("off-record", Date.now()) : localStorage.removeItem("off-record"); } catch { /* until it is closed */ }
  $("off-record").hidden = !on;
  $("text").spellcheck = !on;
  if (!on) document.querySelectorAll("[data-private-reply]").forEach(p => p.remove());
}

/* What was last known counts when this page is opened with the computer out of reach. It never lasts longer than an hour. */
try { now.offRecord = Date.now() - (+localStorage.getItem("off-record") || 0) < 36e5; } catch { now.offRecord = false; }
$("off-record").hidden = !now.offRecord;

/* ---------- asking him ---------- */
function call(path, body, more = {}) {
  const sound = body instanceof ArrayBuffer;
  return fetch(path, { method: body === undefined ? "GET" : "POST", cache: "no-store", body: body === undefined ? undefined : sound ? body : JSON.stringify(body), ...more,
    headers: { ...(kept.key ? { Authorization: `Bearer ${kept.key}` } : {}), ...(body === undefined ? {} : { "Content-Type": sound ? "application/octet-stream" : "application/json" }), ...more.headers } });
}
/* A connection can die without a word: Tailscale was off for a moment, or the phone went from one network to another. An iPhone then waits for ever, on an
   answer that can't come. So whoever waits for one says for how long. heard() starts that again, and over() ends it. */
function patience(ms) {
  const stop = new AbortController(); let timer = 0;
  const it = { stop, signal: stop.signal, over() { clearTimeout(timer); },
    heard(next = ms) {
      const due = Date.now() + next;
      clearTimeout(timer); timer = setTimeout(() => (Date.now() - due > 2000 ? it.heard(5000) : stop.abort()), next);  // so late, the phone was asleep: what came meanwhile is read first
    } };
  it.heard();
  return it;
}
const LOOKING = 30e3, SILENT = 30e3, NEAR = 35e3;  // while he works on something, a sign of life comes every 5 seconds (phone.py, turn). NEAR: he answers that after 20
const LOST = "I can't be reached. Leave the words in the box until I'm back.";

let signing = null;
function dropSigning() {
  const box = signing;
  signing = null;
  if (box) { box.replaceChildren(); box.remove(); }
}
document.addEventListener("visibilitychange", () => { if (document.hidden) dropSigning(); });
window.addEventListener("pagehide", dropSigning);

async function ask(body, by, two = false, question = now.question || "") {  // two: recorded while he interpreted, so it is never a request
  if (now.guest) return;
  day.show(false);
  if (document.body.dataset.follow === "left") delete document.body.dataset.follow;  // wanted here after all
  const turn = ++now.asked;
  now.by = by; following = true; player.stop(); show("thinking");
  now.since = Date.now(); now.doing = ""; now.photo = now.stops = false;  // a new one may be asked while he is still at the last
  let spoken = "", goes = null;  // goes: the episode that he is to play now, or go on with
  const on = episode.ask();
  const sees = seeing() && !two ? vision.asked(body) : null, drawn = !sees && !two && shot.drawn, photos = sees || two ? [] : shot.take(), figures = addPhotos(photos), bare = photos.map((p) => p.slice(p.indexOf(",") + 1));
  sketch.asks(sees || photos.length, drawn);
  if (sees) body = { photo: sees.photo, live: true, ...(body instanceof ArrayBuffer ? { sound: base64(body) } : body) };
  if (bare.length) { now.photo = true; now.doing = `Sending your ${drawn ? "sketch" : bare.length > 1 ? "photos" : "photo"}`; thinking(); }
  if (bare.length) body = { photo: bare.length > 1 ? bare : bare[0], ...(drawn ? { sketch: true } : {}), ...(body instanceof ArrayBuffer ? { sound: base64(body) } : body) };
  const preview = signing?.dataset.seen || "none";
  dropSigning();
  const job = new Delivery(body, question, turn);
  const headers = { "X-Signing": preview, "X-Voice": quiet() ? "off" : "on", ...(two ? { "X-Two": "on" } : {}), ...(on ? { "X-Episode": on } : {}), ...((there) => there == null ? {} : { "X-Table": there })(window.Table?.has()) };
  const complete = await job.deliver(async (row, signal) => {
    if (job.saved) return await call("/api/outbox", row, { headers, signal });
    return await call("/api/say", row, { headers, signal: signal });
  }, (e) => {
    if (now.guest) return;
    if ("off_record" in e) setRecord(e.off_record);
    if (e.said) { if (e.said.who === "him") spoken = e.said.text; add(e.said); }
    if (e.card && (!e.card.signing || (turn === now.asked && !document.hidden))) addCard(e.card);
    if (e.board) onBoard(e.board, turn);
    if (e.unopened) sent = sent.filter((f) => !figures.includes(f));
    if (e.solid) sketch.stands(e.solid);
    if (e.marks) ring(e.marks);
    if (e.vision) e.vision === "open" ? vision.open() : vision.close();
    if (e.suggest && turn === now.asked) phoneButtons.suggest(e.suggest);
    if (e.lesson && turn === now.asked) lesson.offer(e.lesson);
    if (e.scan && turn === now.asked) scan.open(e.name || "");
    if (sees && turn === now.asked) sees.take(e);
    if (e.signature && turn === now.asked) pad.sign();
    if (e.remote && turn === now.asked) remote.open();
    if (e.table && turn === now.asked) window.Table?.told(e.table, audio.ctx ? player.until - audio.ctx.currentTime : 0);  // his voice comes a little ahead
    if (e.episode) goes = e.episode;
    if (e.between) setTwo(e.between);
    if (turn !== now.asked) return;  // something else was asked meanwhile: his words still count, his voice doesn't
    if (e.state) now.stops = !!e.stop;
    if (e.doing) { now.doing = e.doing; if (now.state === "thinking") thinking(); }
    if (e.partial !== undefined) growing(e.partial);
    if (e.sound) player.add(e.sound, e.rate);
  });
  if (!complete) {
    if (preview !== "none" && !spoken) add({ who: "him", text: "I'm not sure whether the signed copy was saved. Check beside the original before trying again." });
    if (turn === now.asked) { growing(""); show("ready"); episode.release(); }
    return;
  }
  if (!goes) episode.held = false;
  growing("");
  if (turn !== now.asked) return;
  if (!sketch.settled() && photos.length) from(photos.length === 1 && figures[0].querySelector("ellipse") ? figures[0] : [...said.querySelectorAll(".him")].pop());
  await player.over();
  if (turn !== now.asked) return;
  show("ready");
  if (goes && !now.two.length) return episode.open(goes);
  if ((now.two.length || by === "voice" && /\?\s*$/.test(spoken)) && !document.hidden) listen();  // he asked something, or two people talk through him: hear what is said
}

/* What was said while this page was away or shut. */
let timeShown;
$("talk-time").addEventListener("click", async () => {
  const button = $("talk-time"), wait = patience(LOOKING);
  try {
    const got = await call("/api/state?clock=1", undefined, { signal: wait.signal });
    if (!got.ok) throw new Error(got.status);
    const t = await got.json();
    if (!t.elapsed) { button.hidden = true; return; }
    button.textContent = `${t.elapsed} elapsed · ${t.left} left`;
  } catch { button.textContent = "Clock unavailable. Check the time on your phone."; }
  finally {
    wait.over(); clearTimeout(timeShown);
    timeShown = setTimeout(() => { button.textContent = "Presentation time"; }, 4000);
  }
});

$("guest-end").addEventListener("click", async () => {
  const button = $("guest-end");
  button.disabled = true;
  try {
    const response = await call("/api/guest", { visit: button.dataset.visit });
    if ((await response.json()).ok) location.reload();
  } finally { button.disabled = false; }
});

function coverGuest(visit) {
  const end = $("guest-end");
  end.hidden = false; end.dataset.visit = visit;
  if (now.guest) return;
  now.guest = true; document.body.dataset.guest = "on";
  ++now.asked;
  said.replaceChildren(); shownLines.clear(); now.seen = 0;
  player.stop(); episode.close(); ears.stop(false, true); dropSigning();
  if ($("lesson").open) lesson.close();
  if (seeing()) vision.close();
  scan.close(); remote.close();
}
let stateRequest = 0;
async function look() {
  if (document.hidden || !kept.key) return;
  const request = ++stateRequest;
  const wait = patience(LOOKING);
  try {
    const got = await call(`/api/state?after=${now.seen}`, undefined, { signal: wait.signal });
    if (request !== stateRequest) return;
    if (got.status === 401) return pairing(`This ${IT} was disconnected. Say “connect my ${IT}” to Jarvis on your computer to let it back in.`);
    if (!got.ok) throw new Error(got.status);
    const s = await got.json();
    if (request !== stateRequest) return;
    if (s.guest) return coverGuest(s.guest);
    if (now.guest) return location.reload();
    if ($("talk").hidden) return;
    setRecord(s.off_record);
    if (now.forgot !== undefined && now.forgot !== s.forgot) {
      said.replaceChildren(); shownLines.clear(); now.seen = 0;
      now.forgot = s.forgot; return look();
    }
    now.forgot = s.forgot;
    if (s.lesson?.id) lesson.recover(s.lesson);
    const fresh = s.said.filter((l) => l.n > now.seen);
    s.said.forEach(add);
    fileCards(s.files || []);
    phoneButtons.show(s.buttons);
    if ((!day.met || fresh.length) && !shot.pics.length && !seeing()) day.show(!s.said.some((l) => s.now - l.at < DAY_AFTER / 1000) && (!day.met || day.on));
    day.met = true; if (day.on || !day.was || wide.matches) day.look();
    if (["ready", "lost"].includes(now.state)) setTwo(s.between || []);
    $("talk-time").hidden = !s.presenting;
    now.seen = s.n; now.hears = s.hears; $("camera").hidden = !s.photos; $("pencil").hidden = !s.sketches; pad.offer(s.signs); vision.offer(s.sees); scan.offer(s.scans); $("remote-go").hidden = !s.remote; now.voice = s.voice; now.alerts = s.alerts || ""; alerts.offer(); press.asked(s.button); car.offer(s.car); watch.offer(s.watch); setup.offer(s.setup); places.offer(s.setup?.forPlace);
    document.body.dataset.character = s.character; him.own = s.own || null;
    if (him.own) { him.its = Own.tint(him.own.colour); document.body.style.setProperty("--made", `rgb(${him.its[1]})`); }
    if (now.state === "lost") show("ready");
    awake.offer();
    if (!s.busy && !s.presenting) outbox.next();
  } catch { if (now.state === "ready") show("lost"); } finally { wait.over(); }
}
setInterval(() => { if (document.body.dataset.guest || $("talk").hidden || ["ready", "lost"].includes(now.state)) look(); }, 8000);
document.addEventListener("visibilitychange", () => { if (document.hidden) { day.left = Date.now(); if (now.state === "listening") ears.stop(false); } else { if (now.state === "ready" && !shot.pics.length && !seeing() && Date.now() - Math.max(day.left, day.talked) > 6e4 && Date.now() - day.talked > DAY_AFTER) day.show(true); look(); } });

/* ---------- he comes along (jarvis/follow.py) ---------- */
/* Called over from another screen: he appears here with what was said and what is on display there, and only then leaves that one. */
const follow = {
  n: 0, said: 0, met: false, stop: null,
  async wait() {  // one request is always open while this page is in sight: it is answered the moment he moves, or something is said elsewhere
    for (;;) {
      if (document.hidden || now.guest || !kept.key || $("talk").hidden) { await new Promise((go) => setTimeout(go, 700)); continue; }
      const wait = patience(NEAR); this.stop = wait.stop;
      try {
        const got = await call(`/api/near?n=${this.n}&after=${this.said}&party=${House.id}`, undefined, { signal: this.stop.signal });
        if (got.status === 409) await look();
        if (!got.ok) throw new Error(got.status);
        const s = await got.json(), fresh = s.said !== this.said && this.met;
        if (now.guest) continue;
        const moved = s.n !== this.n;
        House.told(s.party);
        if ("off_record" in s) setRecord(s.off_record);
        if (moved) await this.told(s);
        else if ("forgot" in s && s.forgot !== now.forgot) await look();
        else if (fresh && ["ready", "lost"].includes(now.state)) await look();
        Object.assign(this, { n: s.n, said: s.said, met: true });  // not before: if one of these fails, it is told the same again
      } catch { await new Promise((go) => setTimeout(go, document.hidden ? 100 : 3000)); } finally { wait.over(); }
    }
  },
  async told(s) {
    const here = document.body.dataset.follow;
    if (s.where === "coming") {
      await look();
      const got = await call("/api/arrived", { n: s.n });
      if (!(await got.json()).ok) return;  // he went elsewhere at the last moment
      him.born = 0; document.body.dataset.follow = "here"; following = true;
      if (!ears.on && now.state !== "thinking") { day.show(false); if (s.card && JSON.stringify(s.card) !== this.card) { this.card = JSON.stringify(s.card); addCard(s.card); } show("ready"); }
      toEnd();
    } else if (s.where === "here") document.body.dataset.follow = "here";
    else if (s.where === "left" && here === "here") document.body.dataset.follow = "left";
    else if (s.where !== "left") delete document.body.dataset.follow;
    if (now.state === "ready") show("ready");
  },
};
document.addEventListener("visibilitychange", () => { if (!document.hidden) return; follow.stop?.abort(); if (kept.key) call("/api/away", {}, { keepalive: true }).catch(() => {}); });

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
    const episodes = d.episodes?.length ? card("Episodes", "", episodeRows(d.episodes)) : "";
    if (wide.matches) this.beside((d.today?.length ? dayHours(d, card) : next) + weather, needs + dayJobs(d, card) + episodes);
    else { const html = next + needs + weather + episodes; if (html !== this.was) $("day").innerHTML = this.was = html; }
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
    (done.length ? `<h3>Done today</h3><ul class="hours">${done.map((x) => `<li><time>${esc(x.at)}</time><p dir="auto">${esc(x.what)}</p></li>`).join("")}</ul>` : ""));
}
wide.addEventListener("change", () => { document.body.classList.toggle("wide", wide.matches); $("day").innerHTML = day.was = ""; if (day.last) day.draw(day.last); day.look(); toEnd(); });
document.body.classList.toggle("wide", wide.matches);
$("flip").addEventListener("click", () => day.show(!day.on));
$("day").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.episode) episode.tap(day.last.episodes.find((x) => x.id === b.dataset.episode));
  if (b.dataset.read) needsRead(b);
  if (b.dataset.say) { wakeAudio(); if (ears.on) ears.stop(false); ask({ text: b.dataset.say }, "typed"); }
  if (b.dataset.skip) {
    const n = day.last.needs;
    day.draw({ ...day.last, needs: { ...n, items: n.items.filter((i) => i.key !== b.dataset.skip) } });
    call("/api/skip", { key: b.dataset.skip }).then(() => day.look()).catch(() => {});
  }
});

/* Two people talking through him (jarvis/between.py): he listens on after each of them, until "stop interpreting". */
function setTwo(codes) {
  if (codes.length && seeing()) vision.close();
  now.two = codes; if (now.state === "ready") show("ready");
}

/* ---------- what is on the page ---------- */
const FOLLOW = { here: ["I'm here. Tap me and carry on", "I'm here. Carry on below"], left: ["I'm back on your computer. Tap to talk here", "I'm back on your computer. You can still type here"] };
/* What he is doing while they wait (with a photo from the start, as sending it can take a while) and, after a few seconds, for how long and, where it does, that a tap stops him. */
function thinking() {
  const s = now.since ? Math.floor((Date.now() - now.since) / 1000) : 0, at = $("state"), what = s < 4 && !now.photo ? "One moment" : now.doing || "Still thinking";
  if (at.firstChild?.data !== what || !at.lastElementChild) at.innerHTML = "", at.append(what, Object.assign(document.createElement("small"), { ariaHidden: "true" }));  // a screen reader hears what he does, not every second of it
  at.lastElementChild.textContent = s < 4 ? "" : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}${s < 8 || !now.stops ? "" : `. Tap ${HER() ? "her" : "him"} to stop`}`;
}
const HER = () => ["friday", "edith"].includes(document.body.dataset.character);
setInterval(() => { if (now.state === "thinking" && !document.hidden) thinking(); }, 1000);
function show(state) {
  if (state !== "thinking") { now.since = 0; now.doing = ""; } else if (now.state !== "thinking") now.since = Date.now();
  now.state = document.body.dataset.state = state;
  $("state").textContent = { ready: now.note || (now.two.length ? "Tap him when one of you talks" : seeing() ? vision.hint : !shot.pics.length && FOLLOW[document.body.dataset.follow]?.[now.hears ? 0 : 1] || (shot.pics.length ? now.hears ? `Tap him and ask about ${shot.pics.length > 1 ? "them" : "it"}` : `Ask about ${shot.pics.length > 1 ? "them" : "it"} below` : now.hears ? "Tap him and talk" : "Type to him below")), listening: now.two.length ? "Listening to you both" : "I'm listening. Tap when you're done", thinking: "", speaking: "Tap to interrupt", lost: LOST, waking: "" }[state];
  if (state === "ready" && document.body.classList.contains("house") && !now.note && !now.two.length && !seeing() && !shot.pics.length) $("state").textContent = now.hears ? "House party. Tap him and talk" : "House party. Type to him below";
  if (state === "thinking") thinking();
  const her = HER();
  if (her) $("state").textContent = $("state").textContent.replace(/\bTap him\b/, "Tap her");
  $("core-does").textContent = { listening: "Done talking", speaking: `Stop ${her ? "her" : "him"} and talk`, thinking: `Stop ${her ? "her" : "him"}` }[state] || `Talk to ${document.body.dataset.character === "friday" ? "Friday" : document.body.dataset.character === "edith" ? "Edith" : document.body.dataset.character === "own" && him.own ? him.own.name : "Jarvis"}`;
  now.note = "";
}
const said = $("said");
/* Follow the conversation, unless it was scrolled back. */
let following = true, tall = 0;
const toEnd = () => { if (following) said.scrollTop = said.scrollHeight; tall = said.clientHeight; };
said.addEventListener("scroll", () => { if (said.clientHeight === tall) following = said.scrollHeight - said.scrollTop - said.clientHeight < 60; }, { passive: true });
new ResizeObserver(toEnd).observe(said);  // the keyboard came up, or he grew
function atEnd(change) { change(); toEnd(); }
const shownLines = new Set(), historySize = 80;  // the server replays at most 40 lines
function add(line) {
  if (line.n) {
    if (shownLines.has(line.n) || !line.text) return;
    shownLines.add(line.n);
    if (shownLines.size > historySize) shownLines.delete(shownLines.values().next().value);
    now.seen = Math.max(now.seen, line.n);
  }
  if (line.who === "him" && (line.private || line.n && line.n >= now.seen)) now.question = line.question || "";
  atEnd(() => {
    if (line.who === "him") $("growing")?.remove();
    const p = document.createElement(line.who === "him" ? "div" : "p");
    p.dir = "auto";
    p.className = line.who === "him" ? "him md" : line.who;
    if (line.who === "him") p.innerHTML = md(line.text); else p.textContent = line.text;  // md() escapes everything first
    isolateLabels(p);
    if (line.who === "you") drawing(false);
    if (line.private) {
      document.querySelectorAll("[data-private-reply]").forEach(old => old.remove());
      p.dataset.privateReply = "1";
    }
    place(p);
    if (seeing() && line.n) line.who === "you" ? vision.heard(line.text) : vision.caption(p.textContent);
    else if (seeing() && line.who === "fault") vision.caption(line.text, true);
    while (said.children.length > historySize) said.firstChild.remove();
  });
}
function growing(text) {
  if (text && seeing()) vision.caption(text);
  atEnd(() => {
    let p = $("growing");
    if (!text) return p?.remove();
    if (!p) { p = document.createElement("p"); p.id = "growing"; p.dir = "auto"; p.className = "him"; place(p); }
    p.textContent = text; isolateLabels(p);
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
/* Each page learns of its own files through state, never through the shared conversation. */
function fileCards(files) {
  for (const box of said.querySelectorAll("[data-file]")) {
    if (!files.some(f => f.id === box.dataset.file)) box.remove();
  }
  for (const f of files) {
    if ($("file-" + f.id)) continue;
    const box = document.createElement("section");
    box.id = "file-" + f.id; box.dataset.file = f.id; box.className = "card";
    box.innerHTML = `<h2 dir="auto">${esc(f.name)}</h2><p>${f.size.toLocaleString()} bytes</p><button type="button" class="watch">Save or share</button><p role="status"></p>`;
    if (/[(\[]/.test(f.name)) isolateLabels(box.querySelector("h2"));
    const button = box.querySelector("button"), status = box.lastElementChild;
    let file;
    function save() {
      const a = document.createElement("a");
      a.download = f.name; a.href = URL.createObjectURL(file);
      a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      file = null;
    }
    button.onclick = async () => {
      button.disabled = true; status.textContent = "";
      try {
        if (!file) {
          status.textContent = "Getting the file…";
          const got = await call("/api/file/" + encodeURIComponent(f.id));
          if (got.status === 404) { status.textContent = "That file isn't there any more. Ask me for a fresh copy."; return; }
          if (!got.ok) throw new Error();
          const blob = await got.blob();
          if (blob.size !== f.size) throw new Error();
          file = new File([blob], f.name, { type: blob.type });
          status.textContent = "";
        }
        if (navigator.share && navigator.canShare?.({ files: [file] })) {
          // A long transfer can outlast permission from the first tap.
          if (navigator.userActivation && !navigator.userActivation.isActive) { status.textContent = "Ready. Tap again to share."; return; }
          try { await navigator.share({ files: [file] }); file = null; }
          catch (e) { if (e.name !== "AbortError") save(); }
        } else save();
      } catch { status.textContent = "Couldn't get the file. Tap to try again."; }
      finally { button.disabled = false; }
    };
    day.show(false); atEnd(() => said.append(box));
  }
}
function addCard(c) {
  if (c.sketch && sketch.came(c)) return;  // in 3D, and he puts it on the table himself
  if ((c.model || c.design) && window.Table?.put(c)) return;  // a thing in 3D goes on the table (table.js)
  if (c.scene) {
    return atEnd(() => {
      const box = document.createElement("section"); box.className = "card";
      box.innerHTML = `<h2>${esc(c.title)}</h2>${Board.html(c)}`;
      if (c.sketch) sketch.under(box, c);
      said.append(box); board = { c, box }; drawing(true); Board.at(box, c, c.at);
    });
  }
  atEnd(() => {
    const box = document.createElement("section"); box.className = "card";
    box.innerHTML = `<h2>${esc(c.title)}</h2>` + (c.to ? `<p>To ${esc(c.to)}</p><div class="letter">${esc(c.text)}</div>` : c.pictures ? c.pictures.map((p) => `<img src="${esc(p)}" alt="">`).join("") + `<p class="from">${esc(c.text)}</p>` : `<div class="md">${md(c.text)}</div>`) +
      (c.figures || []).map((p) => `<img src="${esc(p)}" alt="">`).join("") +
      (c.link ? `<a class="watch" href="${esc(c.link)}" target="_blank" rel="noopener">Watch it</a>` : "");
    said.append(box);
    if (c.signing) {
      dropSigning();
      signing = box;
      const page = box.querySelector("img:last-of-type");
      page.decode().then(() => {
        if (box === signing && !document.hidden) box.dataset.seen = c.signing;
      }).catch(() => { if (box === signing) dropSigning(); });
      setTimeout(() => { if (box === signing) dropSigning(); }, 180000);
    }
  });
}

/* ---------- photos to ask about (jarvis/photo.py) ---------- */
/* One, or the pages of something, up to MOST. Each is made smaller here, which leaves out where and when it was taken, and goes with the question: nothing is sent before that. */
const WIDEST = 2000, MOST = 12;
const shot = {
  pics: [], drawn: false,  // drawn: it is from the sketch pad (sketch.js)
  async pick(files) {
    for (const f of files.slice(0, MOST - this.pics.length)) await this.add(f);
    if (this.pics.length >= MOST) $("shot-note").textContent = `That's as many as I can take at once. Send these, then the rest.`;
  },
  async add(file) {
    try {
      const url = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(file); });
      const img = new Image(); img.src = url; await img.decode();
      const k = Math.min(1, WIDEST / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
      const on = c.getContext("2d"); on.fillStyle = "#fff"; on.fillRect(0, 0, c.width, c.height); on.drawImage(img, 0, 0, c.width, c.height);
      this.put([...(this.drawn ? [] : this.pics), c.toDataURL("image/jpeg", 0.86)]);
    } catch { add({ who: "fault", text: "I couldn't open that photo. Try another." }); day.show(false); }
  },
  put(pics, drawn = false) {
    const more = pics.length > this.pics.length;
    this.pics = pics; this.drawn = drawn; document.body.classList.toggle("sketching", drawn); $("shot").hidden = !pics.length; document.body.classList.toggle("asking", !!pics.length);
    $("shot-note").textContent = "";
    $("shot-pics").replaceChildren(...pics.map((pic, n) => {
      const b = document.createElement("button"); b.type = "button"; b.dataset.n = n;
      b.setAttribute("aria-label", drawn ? "Change your sketch" : pics.length > 1 ? `Take out photo ${n + 1} of ${pics.length}` : "Take out this photo");
      b.innerHTML = `<img alt=""><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17"/></svg>`;
      b.querySelector("img").src = pic;
      return b;
    }));
    $("shot-more").hidden = drawn || pics.length >= MOST;
    if (more) $("shot-strip").scrollLeft = $("shot-strip").scrollWidth;
    $("text").placeholder = pics.length ? `Or type about ${pics.length > 1 ? "them" : "it"}` : "Or type to Jarvis";
    $("send").hidden = !$("text").value.trim();
    if (pics.length) day.show(false);
    if (["ready", "lost"].includes(now.state)) show(now.state);
    toEnd();
  },
  take() { const pics = this.pics; if (pics.length) this.put([]); return pics; },
};
let sent = [];  // the photos sent, as they are on the page, the last one last
function addPhotos(pics) {
  const figures = pics.map((pic, n) => {
    const f = document.createElement("figure");
    f.innerHTML = `<img alt="Your photo${pics.length > 1 ? ` ${n + 1} of ${pics.length}` : ""}"><svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true"></svg>`;
    f.querySelector("img").src = pic;
    f.querySelector("img").decode().then(toEnd, () => {});
    return f;
  });
  if (!figures.length) return figures;
  document.body.classList.add("looking");
  let line = figures[0];
  if (figures.length > 1) {
    line = document.createElement("div"); line.className = "pages"; line.tabIndex = 0;
    line.setAttribute("role", "group"); line.setAttribute("aria-label", `Your ${figures.length} photos`);
    line.append(...figures);
  }
  atEnd(() => { drawing(false); said.append(line); });
  sent = [...sent, ...figures].slice(-60);
  return figures;
}
/* Read from here on, rather than from the end. */
function from(line) {
  if (!line) return;
  following = false; said.scrollTop += line.getBoundingClientRect().top - said.getBoundingClientRect().top - 22;
}
/* Round what he found wrong. Each is [left, top, right, bottom], as parts of the photo, and how many photos came after that one if it isn't the last. */
function ring(marks) {
  const on = new Map();
  for (const m of marks) {
    const f = sent[sent.length - 1 - (m[4] || 0)];
    if (f) on.set(f, [...(on.get(f) || []), m]);
  }
  for (const [f, its] of on) {
    f.querySelector("svg").innerHTML = its.map(([l, t, r, b]) => `<ellipse cx="${(l + r) / 2}" cy="${(t + b) / 2}" rx="${(r - l) * 0.6}" ry="${(b - t) * 0.8}"/>`).join("");
    f.querySelector("img").alt = f.querySelector("img").alt.split(",")[0] + ", with a ring round the mistake";
  }
  const first = sent.find((f) => on.has(f)), row = first && first.closest(".pages");
  if (row) row.scrollLeft += first.getBoundingClientRect().left - row.getBoundingClientRect().left - 12;
}
function base64(buffer) {
  const b = new Uint8Array(buffer); let s = "";
  for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192));
  return btoa(s);
}
for (const id of ["camera", "shot-more"]) $(id).addEventListener("click", () => { if (ears.on) { ears.stop(false); } $("file").click(); });
$("file").addEventListener("change", () => { const files = [...$("file").files]; shot.pick(files).finally(() => { $("file").value = ""; }); });
$("shot-no").addEventListener("click", () => shot.put([]));
$("shot-pics").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) shot.drawn ? pad.open() : shot.put(shot.pics.filter((_, n) => n !== +b.dataset.n)); });
$("shot-asks").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; wakeAudio(); if (ears.on) ears.stop(false); ask({ text: b.textContent }, "typed"); });

/* ---------- his voice ---------- */
const audio = { ctx: null };
function wakeAudio() {  // only allowed from a tap
  audio.ctx ??= new (window.AudioContext || window.webkitAudioContext)();
  if (audio.ctx.state !== "running") audio.ctx.resume();
  episode.wake();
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

/* ---------- an episode he and Friday have made (jarvis/podcast.py) ---------- */
/* All of it is fetched before it begins, so that it plays on with the phone locked, in a tunnel, or with the computer off. */
const clockOf = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const minutesOf = (s) => (s < 90 ? "1 minute" : `${Math.round(s / 60)} minutes`);
function episodeRows(rows) {
  return `<ul class="work episodes">${rows.map((r) => {
    const at = episode.from(r), on = episode.row?.id === r.id && episode.going;
    return `<li><button type="button" data-episode="${esc(r.id)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${on ? "M8.5 5v14M15.5 5v14" : "M8 5l11 7-11 7z"}"/></svg><span class="unseen">${on ? "Pause" : "Play"}</span>` +
      `<span class="what"><b>${esc(r.title)}</b><span>${at ? `${minutesOf(r.seconds - at)} left` : `${minutesOf(r.seconds)}${episode.over(r) ? ", heard" : ""}`}</span></span></button></li>`;
  }).join("")}</ul>`;
}
const SILENCE = "data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQIAAACAgA==";
const episode = {
  el: new Audio(), row: null, url: "", held: false, awake: false, told: 0, to: 0, getting: null,
  get going() { return !!this.url && !this.el.paused; },
  /* An iPhone plays only what a tap began. Once this element has played something after one, it may play the rest by itself. */
  wake() {
    if (this.awake || this.url) return;
    this.awake = true; this.el.src = URL.createObjectURL(new Blob([Uint8Array.from(atob(SILENCE.split(",")[1]), (c) => c.charCodeAt(0))], { type: "audio/wav" }));
    this.el.play().catch(() => { this.awake = false; });
  },
  /* How far they are in one: what was heard here last, unless he knows of something later, as from the computer. */
  mine(id) { try { return JSON.parse(localStorage.getItem("episodes") || "{}")[id]; } catch { return null; } },
  latest(r) { const m = this.mine(r.id); return m && m.when > (r.when || 0) ? m : r; },
  from(r) { const l = this.latest(r); return l.done || l.at < 5 ? 0 : l.at; },
  over(r) { return !!this.latest(r).done; },
  /* Told to him now and then, so that "carry on" at the computer finds the place. */
  keep(done = false) {
    if (!this.row || !this.url) return;
    const { id } = this.row, at = done ? this.row.seconds : Math.round(this.el.currentTime * 10) / 10;
    try {
      const all = { ...JSON.parse(localStorage.getItem("episodes") || "{}"), [id]: { at, done, when: Date.now() / 1000 } };
      const last = Object.entries(all).sort((a, b) => b[1].when - a[1].when).slice(0, 12);
      localStorage.setItem("episodes", JSON.stringify(Object.fromEntries(last)));
    } catch { /* until it is closed */ }
    this.told = Date.now();
    call("/api/episode", { id, at }, { keepalive: true }).catch(() => { /* it is kept here */ });
  },
  tap(r) {
    if (!r) return;
    wakeAudio(); if (ears.on) ears.stop(false);
    if (this.row?.id === r.id && (this.url || this.getting)) return this.toggle();
    this.open({ ...r, at: this.from(r) });
  },
  async open(r) {
    if (this.row?.id !== r.id || !this.url) {
      this.shut();
      this.row = r; this.draw();
      const its = this.getting = new AbortController();
      try {
        const got = await call(`/api/episode?id=${encodeURIComponent(r.id)}`, undefined, { signal: its.signal });
        if (!got.ok) throw new Error(got.status);
        const whole = await got.blob();
        if (this.getting !== its) return;
        this.url = URL.createObjectURL(new Blob([whole], { type: "audio/mp4" }));
      } catch (e) {
        if (this.getting !== its) return;
        this.getting = null; this.close();
        if (e.name !== "AbortError") { add({ who: "fault", text: e.message === "404" ? "I can't find that recording any more. Choose another episode." : "I couldn't get that episode. Check that Tailscale is on here, and that your computer is on." }); day.show(false); }
        return;
      }
      this.getting = null; this.el.src = this.url;
    }
    this.row = { ...this.row, ...r }; this.held = false;
    this.el.currentTime = this.to = r.at || 0;
    this.el.defaultPlaybackRate = this.el.playbackRate = r.pace || 1;
    this.panel();
    if (ears.on || now.opening) this.held = true; else this.play();  // they have begun to say something meanwhile
  },
  play() {
    if (!this.url) return;
    session("playback");
    if (this.el.ended) this.el.currentTime = 0;
    this.el.play().catch(() => this.draw());  // it wasn't allowed: the button is there to tap
  },
  toggle() { if (!this.url) return; this.held = false; this.going ? this.el.pause() : this.play(); },
  skip(by) { this.seek(this.el.currentTime + by); },
  seek(to) { if (!this.url) return; this.el.currentTime = Math.max(0, Math.min(to, (this.el.duration || this.row.seconds) - 0.5)); this.draw(); },
  /* They want to say something: it waits, and goes on by itself if nothing came of it. */
  hold() { if (this.going) { this.held = true; this.el.pause(); } },
  release() { if (this.held && this.url) { this.held = false; this.skip(-2); this.play(); } },
  /* What goes with the question: which one was on, and how far it was. It is held until he has said whether it goes on, so that a second question on top of the first finds it too. */
  ask() { this.hold(); if (this.getting) this.close(); return this.held ? `${this.row.id}@${this.el.currentTime.toFixed(1)}` : ""; },
  shut() {
    if (this.url) { if (this.going) this.keep(); const old = this.url; this.url = ""; this.el.pause(); this.el.removeAttribute("src"); this.el.load(); URL.revokeObjectURL(old); }
    this.getting?.abort(); this.getting = null; this.held = false;
  },
  close() { this.shut(); this.row = null; if ("mediaSession" in navigator) { navigator.mediaSession.metadata = null; navigator.mediaSession.playbackState = "none"; } this.draw(); },
  draw() {
    const r = this.row;
    $("ep").hidden = !r;
    if (r) {
      const all = this.el.duration > 1 && this.url ? this.el.duration : r.seconds, at = this.url ? this.el.currentTime : r.at || 0;
      $("ep").toggleAttribute("data-going", this.going);
      $("ep-title").textContent = r.title;
      $("ep-play").setAttribute("aria-label", this.going ? "Pause" : "Play"); $("ep-play").disabled = $("ep-at").disabled = !this.url;
      if (!this.dragging) { $("ep-at").max = Math.floor(all); $("ep-at").value = Math.floor(at); $("ep-at").setAttribute("aria-valuetext", `${clockOf(at)} of ${clockOf(all)}`); $("ep-at").style.setProperty("--done", `${all ? (100 * at) / all : 0}%`); }
      $("ep-now").textContent = this.url ? clockOf(at) : "Loading"; $("ep-left").textContent = `-${clockOf(Math.max(0, all - at))}`;
    }
  },
  /* On the locked phone, and on the car's screen. */
  panel() {
    if (!("mediaSession" in navigator)) return;
    const m = navigator.mediaSession;
    m.metadata = new MediaMetadata({ title: this.row.title, artist: "Jarvis and Friday", artwork: [{ src: "/icon.png", sizes: "180x180", type: "image/png" }] });
    for (const [what, go] of [["play", () => this.play()], ["pause", () => { this.held = false; this.el.pause(); }], ["seekbackward", (d) => this.skip(-(d.seekOffset || 15))], ["seekforward", (d) => this.skip(d.seekOffset || 30)], ["seekto", (d) => this.seek(d.seekTime)]]) {
      try { m.setActionHandler(what, go); } catch { /* not on this phone */ }
    }
  },
  where() { try { if (this.el.duration) navigator.mediaSession?.setPositionState({ duration: this.el.duration, playbackRate: this.el.playbackRate, position: Math.min(this.el.currentTime, this.el.duration) }); } catch { /* not on this phone */ } },
};
for (const on of ["play", "pause", "ended", "seeked", "loadedmetadata"]) episode.el.addEventListener(on, () => {
  if (!episode.url) return;
  if (on === "loadedmetadata") { if (Math.abs(episode.el.currentTime - episode.to) > 1) episode.el.currentTime = episode.to; }  // some only take the place now
  if (on === "ended") { episode.keep(true); episode.el.currentTime = 0; }
  if (on === "pause" && !episode.held && !episode.el.ended) episode.keep();
  if ("mediaSession" in navigator) navigator.mediaSession.playbackState = episode.going ? "playing" : "paused";
  episode.where(); episode.draw();
  if (day.last && ["play", "pause", "ended"].includes(on)) day.draw(day.last);
});
episode.el.addEventListener("timeupdate", () => { if (!episode.url) return; if (!document.hidden) episode.draw(); if (episode.going && Date.now() - episode.told > 30e3) episode.keep(); });
$("ep-play").addEventListener("click", () => { wakeAudio(); episode.toggle(); });
$("ep-back").addEventListener("click", () => episode.skip(-15));
$("ep-on").addEventListener("click", () => episode.skip(30));
$("ep-close").addEventListener("click", () => episode.close());
$("ep-at").addEventListener("input", () => { episode.dragging = true; $("ep-now").textContent = clockOf(+$("ep-at").value); $("ep-at").style.setProperty("--done", `${(100 * $("ep-at").value) / $("ep-at").max}%`); });
$("ep-at").addEventListener("change", () => { episode.dragging = false; episode.seek(+$("ep-at").value); });
document.addEventListener("visibilitychange", () => { if (document.hidden) { if (episode.going) episode.keep(); } else episode.draw(); });

/* ---------- the microphone ---------- */
const WAIT = 8, WAIT_TWO = 45, PAUSE = 1.3, LONGEST = 55;  // seconds: for the first word, that end a sentence, and the most at a time
const ears = {
  on: null,
  async start(receive, current = () => true) {
    const ctx = wakeAudio(), question = now.question || "";
    session("play-and-record");
    const opening = navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    let timer, expired = false;
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => { expired = true; reject(new DOMException("Timed out", "TimeoutError")); }, 30000);
    });
    opening.then(s => { if (expired) s.getTracks().forEach(t => t.stop()); }, () => {});
    const stream = await Promise.race([opening, deadline]).finally(() => clearTimeout(timer));
    try {
      if (!this.ready) { await ctx.audioWorklet.addModule("/mic.js"); this.ready = true; }
      if (!current()) throw new Error("Microphone cancelled");
      var from = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx, "mic", { numberOfOutputs: 0 });
    } catch (e) { stream.getTracks().forEach((t) => t.stop()); throw e; }
    const it = this.on = { stream, from, node, question, pieces: [], floor: 0.01, spoke: 0, still: 0, time: 0, two: now.two.length > 0 };
    node.port.onmessage = ({ data: piece }) => {
      if (this.on !== it) return;
      if (receive) return receive(piece, ctx.sampleRate);
      const secs = piece.length / ctx.sampleRate, loud = Math.sqrt(piece.reduce((s, v) => s + v * v, 0) / piece.length);
      it.pieces.push(piece); it.time += secs; now.level = loud;
      it.floor = loud < it.floor ? it.floor * 0.7 + loud * 0.3 : it.floor * 1.003;  // the room: down quickly, up slowly
      const talking = loud > Math.max(0.006, it.floor * 3);
      if (talking) { it.spoke += secs; it.still = 0; } else it.still += secs;
      if (it.time > LONGEST || (it.spoke > 0.2 ? it.still > PAUSE : it.time > (it.two ? WAIT_TWO : WAIT))) this.stop(it.spoke > 0.2);
    };
    from.connect(node);
  },
  stop(send, lessonOnly = false) {
    const it = this.on;
    if (!it) return;
    this.on = null; now.level = 0;
    it.from.disconnect(); it.node.port.onmessage = null; it.stream.getTracks().forEach((t) => t.stop());
    session("playback");
    if (lessonOnly) return;
    if (send) return ask(at16k(it.pieces, audio.ctx.sampleRate), "voice", it.two, it.question);
    now.note = now.two.length ? "" : "I didn't hear anything. Tap and try again"; show("ready");
    episode.release();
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
  if (now.guest || ears.on || now.opening || $("lesson").open) return;
  if (!now.hears) { now.note = "I can't hear at the moment. Type below"; return show("ready"); }
  now.opening = true; now.asked++; player.stop(); episode.hold(); growing(""); show("listening"); day.show(false);
  try { await ears.start(); if (now.guest) ears.stop(false, true); } catch (e) {
    session("playback");
    now.note = e.name === "NotAllowedError" ? `I need the microphone. Allow it for this page in your ${IT}'s settings, or type below` :
      e.name === "NotFoundError" ? "No microphone found. Type below" :
      e.name === "TimeoutError" ? "The microphone took too long. Type below" :
      e.name === "NotReadableError" ? "I can't use the microphone. Close other apps that are using it" :
      "The microphone didn't open. Type below";
    show("ready"); episode.release();
  } finally { now.opening = false; }
}

function cancelCurrent() {
  for (const job of outbox.active.values()) if (job.turn === now.asked) job.cancel();
}
$("core").addEventListener("click", () => {
  wakeAudio();
  if (ears.on) return ears.stop(ears.on.spoke > 0.1);
  if (["speaking", "thinking"].includes(now.state)) call("/api/stop", {}).catch(() => {});
  if (now.state === "thinking") { cancelCurrent(); now.asked++; player.stop(); show("ready"); return episode.release(); }
  listen();
});
async function sendText(text, question, choice) {
  if (now.guest || !text || !kept.key) return false;
  wakeAudio();
  if (ears.on) ears.stop(false);
  const plain = !seeing() && !shot.pics.length && !now.two.length && !shot.drawn;
  if (choice && !plain) {
    $("state").textContent = "Finish the photo or conversation first.";
    return false;
  }
  // The last look may be from before “off the record” on the computer, so ask it again before anything is stored here.
  // If it can't be reached, go by the last that was known: the outbox is for a computer that is off.
  if (plain && !now.offRecord && !/\b(?:off|on) the record\b/i.test(text)) {
    const wait = patience(3000), key = kept.key;
    try {
      const got = await call("/api/state?after=" + now.seen, undefined, { signal: wait.signal });
      if (got.ok) {
        const state = await got.json();
        if (state.guest) { coverGuest(state.guest); return false; }
        if (!now.guest) setRecord(!!state.off_record);
      } else if (got.status === 409) return false;
    } catch { /* it is off, or out of reach */ } finally { wait.over(); }
    if (now.guest || key !== kept.key) return false;
    if (!now.offRecord && outbox.keep(text, question, choice)) return true;
  }
  if (plain && (choice || now.state === "lost" || navigator.onLine === false)) {
    $("state").textContent = now.offRecord ? (choice ? "Your buttons wait until we're back on the record. Type it instead." : "Off the record, nothing is kept here. Send it once I can be reached.") : "Couldn't save that here. Try again later.";
    return false;
  }
  ask({ text }, "typed", false, question);
  return true;
}
let sending = false;
$("type").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (sending) return;  // pressed twice while he is asked whether it may be kept
  const text = $("text").value.trim();
  sending = true;
  try { if (!await sendText(text, now.typingQuestion ?? now.question ?? "")) return; } finally { sending = false; }
  if ($("text").value.trim() !== text) return;  // they typed on meanwhile
  $("text").value = ""; $("send").hidden = true;
  delete now.typingQuestion;
});
$("text").addEventListener("input", () => {
  $("send").hidden = !$("text").value.trim();
  if ($("send").hidden) delete now.typingQuestion;
  else now.typingQuestion ??= now.question || "";
});
/* With a keyboard on an iPad: just start typing, and Esc to stop him. */
document.addEventListener("keydown", (e) => {
  if ($("lesson").open || !wide.matches || $("talk").hidden || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "Escape") {
    if (ears.on) return ears.stop(false);
    if (!["speaking", "thinking"].includes(now.state)) return;
    call("/api/stop", {}).catch(() => {}); cancelCurrent(); now.asked++; player.stop(); growing(""); show("ready"); episode.release();
  } else if (e.key.length === 1 && e.key !== " " && !document.activeElement?.matches("input")) $("text").focus();
});
for (const on of ["focus", "blur"]) $("text").addEventListener(on, () => document.body.classList.toggle("typing", on === "focus"));
$("quiet").addEventListener("click", () => {
  const on = !quiet(); $("quiet").setAttribute("aria-pressed", on);
  if (on) { player.stop(); episode.held = false; episode.el.pause(); }
});

/* ---------- standing on a desk ---------- */
/* The screen stays on while this page is open, if they want: an iPad beside them, with the day and his jobs on it. */
const awake = {
  lock: null, want: false, busy: false, party: false,
  offer() { if ($("awake").hidden) { $("awake").hidden = !(wide.matches && "wakeLock" in navigator); try { this.want = localStorage.getItem("awake") === "1"; } catch { /* asked each time */ } } if (this.want && !this.lock) this.keep(); },
  async keep() {
    if (this.busy) return;  // one is being asked for, and is looked at when it comes
    if ((this.want || this.table || this.party) && !this.lock && !document.hidden) {
      this.busy = true;
      try { const lock = this.lock = await navigator.wakeLock.request("screen"); lock.addEventListener("release", () => { if (this.lock === lock) { this.lock = null; $("awake").setAttribute("aria-pressed", false); } }); }
      catch { /* low on battery, or not allowed: tried again at the next tap or look */ }
      this.busy = false;
    }
    if (!this.want && !this.table && !this.party) this.lock?.release();
    $("awake").setAttribute("aria-pressed", !!(this.want && this.lock));
  },
};
$("awake").addEventListener("click", async () => {
  awake.want = !(awake.want && awake.lock);
  try { localStorage.setItem("awake", awake.want ? "1" : ""); } catch { /* until it is closed */ }
  await awake.keep();
  if (awake.want && !awake.lock) { now.note = "The screen won't stay awake. Check low power mode"; if (now.state === "ready") show("ready"); }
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
$("offer-yes").addEventListener("click", () => turnOnAlerts());
async function turnOnAlerts() {
  if (alerts.busy) return;
  const may = await Notification.requestPermission();  // first, as only a tap may ask
  if (may === "default") return;
  if (may === "denied") { $("offer").hidden = true; return add({ who: "tip", text: `This ${IT} doesn't allow it. You can change that in its settings, under Notifications${IOS ? ", Jarvis" : ""}.` }); }
  try { await alerts.on(); $("offer").hidden = true; } catch { $("offer-why").textContent = $("setup-note").textContent = "I couldn't turn on alerts. Check that Tailscale is on."; return; }
  setup.offer(setup.got);
}

/* ---------- the shortcuts on an iPhone: one press (jarvis/phone_button.py), Siri in the car (jarvis/phone_car.py), and on a watch (jarvis/phone_watch.py) ---------- */
const HERE = ["talk", "buttons", "setup", "press", "car", "watch", "share", "place"];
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
        const got = (async () => {
          const wait = patience(LOOKING);
          try {
            const r = await call("/api/button", ask, {signal: wait.signal});
            if (!r.ok) throw new Error(r.status);
            return this.key = (await r.json()).paste;
          } finally { wait.over(); }
        })();
        if (window.ClipboardItem) await navigator.clipboard.write([new ClipboardItem({ "text/plain": got.then((k) => new Blob([k], { type: "text/plain" })) })]);
        else { await got; await navigator.clipboard.writeText(this.key); }
      } else await navigator.clipboard.writeText(this.key);
      note.textContent = "Copied.";
    } catch { note.className = "copied bad"; note.textContent = this.key ? "Tap once more to copy it." : LOST; }
  },
  close() { steps(""); if (setup.from) setup.open(); look(); },
});
const press = shortcut("press", {}), car = shortcut("car", { car: true }), watch = shortcut("watch", { watch: true }), share = shortcut("share", { share: true });
const places = shortcut("place", { place: true });
places.offer = (word) => {
  if (word && word !== places.seen && IOS && !PAD) {
    $("place-word").value = word;
    $("place-word").dispatchEvent(new Event("change"));
    places.open();
  }
  places.seen = word;
};
$("place-word").addEventListener("change", () => {
  const word = $("place-word").value;
  $("place-label").textContent = word;
  $("place-try").href = "shortcuts://run-shortcut?name=Tell%20Jarvis%20where%20I%20am&input=text&text=" + encodeURIComponent(word);
});
async function checkedPlaces() {
  if ($("place").hidden || document.hidden) return;
  const wait = patience(LOOKING);
  try {
    const response = await call("/api/state", undefined, {signal: wait.signal});
    if (!response.ok) throw new Error();
    setup.got = (await response.json()).setup || {};
    const words = setup.got.places || [];
    $("place-result").textContent = words.length ? "Received so far: " + words.join(", ") + "." : "No words received yet.";
  } catch { $("place-result").textContent = LOST; }
  finally { wait.over(); }
}
document.addEventListener("visibilitychange", checkedPlaces);
window.addEventListener("pageshow", checkedPlaces);
car.offer = (may) => { $("press-car").hidden = !may; car.asked(may); };
watch.offer = (may) => { $("press-watch").hidden = !may; watch.asked(may); };
$("press-car").addEventListener("click", () => car.open());
$("press-watch").addEventListener("click", () => watch.open());
for (const [id, it] of [["press", press], ["car", car], ["watch", watch], ["share", share], ["place", places]]) {
  $(`${id}-copy`).addEventListener("click", () => it.copy());
  $(`${id}-done`).addEventListener("click", () => it.close());
}

/* ---------- what is set up on this one, and what is still missing ---------- */
const SHORTCUTS = [["button", press, "One press", "Call me without opening this page"], ["car", car, "In the car", "“Hey Siri, talk to Jarvis”"], ["watch", watch, "On your watch", "“Hey Siri, ask Jarvis”"],
  ["share", share, "Send to Jarvis", "Share files, pictures, text and links with me"],
  ["place", places, "Places", "Reminders when you arrive or leave"]];
const setup = {
  got: {}, from: false, asked: false,
  /* [what it is, its name, how it stands, whether it is done, what a tap does] */
  rows() {
    const rows = [], may = "Notification" in window ? Notification.permission : "";
    if (IOS && !HOME) rows.push(["home", "On your home screen", "Tap Share, then Add to Home Screen, and open me from there", false]);
    if (now.alerts) {
      if (IOS && !HOME) rows.push(["alerts", "Alerts", "Possible once I'm on your home screen", false]);
      else if (may === "denied") rows.push(["alerts", "Alerts", `Switched off on this ${IT}. Allow them in Settings, under Notifications`, false]);
      else if (alerts.can()) rows.push(["alerts", "Alerts", may === "granted" ? "Done" : "Reminders reach you when you're out. Tap to turn on", may === "granted", may === "granted" ? null : () => turnOnAlerts()]);
    }
    if (IOS) for (const [id, it, name, does] of SHORTCUTS) {
      if (PAD && id !== "share") continue;
      const at = this.got[id];
      if (at) rows.push([id, name, at === "ok" ? "Done" : at === "untried" ? "Key made, but never used. Try it once, or set it up again" : does, at === "ok", () => { this.from = true; it.open(); }]);
    }
    return rows;
  },
  left() { return this.rows().filter((r) => !r[3]).length; },
  no: { get: () => { try { return localStorage.getItem("no-setup"); } catch { return ""; } }, set: () => { try { localStorage.setItem("no-setup", "1"); } catch { /* asked again next time */ } } },
  offer(got) {
    this.got = got || {};
    if (this.got.show && !this.asked) this.open();
    this.asked = !!this.got.show;
    const n = this.left();
    $("left").hidden = !n; $("left").textContent = `${n} to set up`;
    $("press-why").textContent = `${n === 1 ? "One thing is" : `${n} things are`} still to set up on this ${IT}.`;
    $("press-offer").hidden = !(n && !this.no.get() && $("offer").hidden);  // one thing at a time
    if (!$("setup").hidden) this.draw();
  },
  draw() {
    const rows = this.rows();
    $("setup-title").textContent = `Set up this ${IT}`;
    $("setup-list").replaceChildren(...rows.map(([id, name, how, done, tap]) => {
      const li = document.createElement("li"), el = document.createElement(tap ? "button" : "div");
      if (tap) { el.type = "button"; el.addEventListener("click", tap); }
      li.dataset.what = id; li.className = done ? "done" : "";
      el.innerHTML = `<b>${esc(name)}</b><span>${esc(how)}</span>`;
      li.append(el); return li;
    }));
    $("setup-note").textContent = rows.every((r) => r[3]) ? "Everything is set up." : "";
  },
  open() {
    if (ears.on) ears.stop(false);
    this.from = false; $("press-offer").hidden = true; steps("setup"); this.draw();
  },
};
$("left").addEventListener("click", () => setup.open());
$("press-yes").addEventListener("click", () => setup.open());
$("press-no").addEventListener("click", () => { setup.no.set(); $("press-offer").hidden = true; });
$("setup-done").addEventListener("click", () => { setup.from = false; steps(""); look(); });

phoneButtons.start();

/* ---------- being let in ---------- */
let renewal;
async function renew() {
  const key = kept.key;
  if (document.hidden || !key) return;
  try {
    const { code } = await (await call("/api/again", {})).json();
    if (code && kept.key === key) history.replaceState(null, "", `/?pair=${code}`);
  } catch { /* it can be typed there */ }
}
function pairing(why) {
  clearInterval(renewal); renewal = null;
  document.removeEventListener("visibilitychange", renew);
  if (seeing()) vision.close();
  if (typeof remote !== "undefined") remote.close();  // it comes after this
  phoneButtons.show(null);
  outbox.forget();
  if ($("lesson").open) lesson.close();
  kept.key = null; ears.on && ears.stop(false); player.stop(); now.asked++;
  HERE.forEach((id) => { $(id).hidden = true; }); $("pair").hidden = false; document.body.dataset.state = "pair"; document.body.classList.remove("steps");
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
  await outbox.open(kept.key);
  $("pair").hidden = true; $("talk").hidden = false; show("ready");
  await look(); if (!follow.on) { follow.on = true; follow.wait(); }
  if (HOME || !kept.key) return;
  /* An app on the home screen is another browser to an iPhone, and starts at this page's address: so that holds a code of its own. */
  if (IOS) {
    renewal ||= setInterval(renew, 8 * 60e3);
    document.addEventListener("visibilitychange", renew);
    await renew();
    if (!said.children.length) add({ who: "tip", text: "To keep me on your home screen, tap Share, then Add to Home Screen. From there I can send you alerts too." });
  } else if (!document.querySelector('link[rel="manifest"]')) { const l = document.createElement("link"); l.rel = "manifest"; l.href = "/app.json"; document.head.append(l); }
}
(async () => {
  const code = new URLSearchParams(location.search).get("pair");
  if (kept.key && code) {  // the key goes first: the code may be an old one. But if the phone was locked out since, the code is what counts
    const wait = patience(LOOKING);
    try { if ((await call("/api/state", undefined, { signal: wait.signal })).status === 401) kept.key = null; } catch { /* can't tell now */ }
    finally { wait.over(); }
  }
  if (!kept.key && code && !await pair(code)) return;
  if (location.search && !IOS) history.replaceState(null, "", "/");
  kept.key ? open() : pairing();
})();

/* ---------- him ---------- */
const GOLD = [[255, 96, 14], [255, 164, 44], [255, 236, 190]], WORK = [[255, 62, 8], [255, 138, 28], [255, 224, 160]], FAIL = [[190, 20, 20], [255, 84, 70], [255, 206, 196]],
  ICE = [[24, 60, 190], [96, 150, 255], [224, 234, 255]], ORCHID = [[112, 34, 196], [240, 108, 186], [255, 234, 224]], GREEN = [[12, 120, 70], [92, 232, 150], [232, 255, 240]];
const still = matchMedia("(prefers-reduced-motion: reduce)"), canvas = $("holo");
const him = { paint: Holo.mount(canvas), last: 0, born: 0, r: 0, turns: Holo.LAYERS.map((_, i) => i * 1.3), tones: GOLD.map((t) => [...t]), heard: [], flow: 20, pace: 1, chill: 0, restless: 0 };
canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); him.paint = null; });
canvas.addEventListener("webglcontextrestored", () => { him.paint = Holo.mount(canvas); });
function draw(ms) {
  requestAnimationFrame(draw);
  if (document.hidden || $("lesson").open || ms - him.last < (still.matches ? 250 : 30) || !him.paint) return;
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
  const effort = busy && now.since ? Holo.effort((Date.now() - now.since) / 1000) : 1;  // the longer it takes, the calmer he is
  him.pace = ease(him.pace, busy ? 1.4 + 3.6 * effort : voice ? 1.7 : st === "lost" ? 0.3 : 1, 2); him.chill = ease(him.chill, hear ? 1 : 0, 6); him.restless = ease(him.restless, busy ? 0.35 + 0.65 * effort : 0, 4);
  const edith = document.body.dataset.character === "edith", own = document.body.dataset.character === "own" && him.own && him.its;
  const want = st === "lost" ? FAIL : document.body.dataset.character === "ultron" ? ICE : document.body.dataset.character === "friday" ? ORCHID : edith ? GREEN : own ? him.its : busy ? WORK : GOLD, dim = st === "lost" ? 0.45 : st === "ready" && document.body.dataset.follow === "left" ? 0.3 : 1;
  him.tones.forEach((tone, i) => tone.forEach((v, k) => { tone[k] = ease(v, want[i][k] * dim, 4); }));
  if (!still.matches) him.turns = him.turns.map((a, i) => a + dt * him.pace * Holo.LAYERS[i].spin);
  const friday = document.body.dataset.character === "friday", wave = Float32Array.from({ length: 32 }, (_, i) => 0.24 + 0.1 * breath + (still.matches ? 0 : 0.42 * Math.exp(-((i - bump) ** 2) / 14)) + 0.95 * (him.heard[hear ? 31 - i : i] || 0));
  him.flow += still.matches ? 0 : dt * (1 + 2.2 * him.restless + 0.6 * voice);
  him.paint({
    solid: true,  // or an Apple screen shows nothing of him
    turns: him.turns, lean: still.matches ? [0.08, 0.1] : [0.12 * Math.sin(t * 0.3), 0.16 * Math.cos(t * 0.23)], scale: 1 + 0.02 * breath + 0.05 * voice, time: still.matches ? 0 : t,
    wave, hidden: !!(friday || own || edith), [own ? "own" : edith ? "edith" : "her"]: (friday || own || edith) && { look: edith ? "glasses" : own && him.own.look, size: 1.04 * (1 + 0.018 * breath + 0.05 * voice), grow: still.matches ? 1 : Math.min(1, (ms - him.born) / 1800), light: 1.15 * (1 + 0.35 * voice), wave, voice, hear: him.chill, restless: him.restless,
      time: t % 1000, flow: him.flow, tones: { low: him.tones[0], mid: him.tones[1], high: him.tones[2], cool: [124, 200, 255] } },
    grown: still.matches ? 1 : Math.min(1, (ms - him.born) / 1800), rim: him.chill, chill: him.chill, restless: him.restless, focus: 0, focused: 0,
    tones: { low: him.tones[0], mid: him.tones[1], high: him.tones[2], cool: [124, 200, 255] },
  });
}
requestAnimationFrame(draw);
