"use strict";
/* Being woken like in the films (jarvis/wake_up.py). The screen warms up from below as the sun would, he comes down to the horizon,
   and over him stand the time and, once he knows them, the weather and what is first. Everything else is put away until it is over.
   Click, Esc or "stop" ends it, and so does anything said to him. */

const dawn = { on: false, box: null, from: null, moved: 0, over: 0, gone: 0 };
const waking = () => dawn.on || !!dawn.over;

function wakeEvent(ev, late) {
  if (ev.do === "begin") beginDawn(ev, late);
  if ((ev.do === "facts" || ev.do === "begin") && dawn.on) dawnFacts(ev);
  if (ev.do === "end") endDawn(ev.how);
}
function beginDawn(ev, late) {
  if (dawn.on || hud.game || WALL) return;
  whole(true); endWeek(true);
  if (!dawn.box) {
    const sky = document.createElement("div"); sky.id = "dawn"; sky.setAttribute("aria-hidden", "true");
    sky.innerHTML = "<i></i><i></i><i></i>";
    dawn.box = document.createElement("section"); dawn.box.id = "waking"; dawn.box.setAttribute("aria-label", "Waking you up");
    dawn.box.addEventListener("click", cutDawn);
    document.body.prepend(sky); document.body.append(dawn.box);  // the light behind him, the words in front
  }
  clearTimeout(dawn.gone);
  dawn.box.innerHTML = `<div class="hello"><time></time><p>${esc(ev.greeting || "")}</p></div><div class="wing outside"></div><div class="wing first"></div>
    <p class="wake-said" aria-live="polite"></p><p class="wake-hint">Say “Good morning, ${esc(here())}”, or “${esc(here())}, five more minutes”</p>`;
  document.body.style.setProperty("--rise", `${late || still.matches ? 2 : ev.rise || 40}s`);
  document.body.classList.remove("dusk", "daylight");
  void dawn.box.offsetWidth;  // so that it begins in the dark
  dawn.from = spotNow(); dawn.moved = performance.now();
  Object.assign(dawn, { on: true, over: 0 });
  document.body.classList.add("waking"); giveWay();
  dawnClock();
}
const wing = (title, [what, more]) => `<h2>${title}</h2><p>${esc(what)}</p>${more ? `<p class="more">${esc(more)}</p>` : ""}`;
function dawnFacts(ev) {
  if (ev.outside && ev.outside.length) dawn.box.querySelector(".outside").innerHTML = wing("Outside", ev.outside);
  if (ev.first && ev.first.length) dawn.box.querySelector(".first").innerHTML = wing("First", ev.first);
}
function dawnClock() {
  if (!dawn.on) return;
  const now = new Date(), text = `${now.getHours() % 12 || 12}:${String(now.getMinutes()).padStart(2, "0")}`, el = dawn.box.querySelector("time");
  if (el.textContent !== text && !(DEMO && el.textContent)) el.textContent = DEMO ? "7:00" : text;
}
function dawnSaid(text) { if (dawn.on) dawn.box.querySelector(".wake-said").textContent = text; }
function cutDawn() { if (!dawn.on) return; DEMO ? endDawn("up") : say("stop"); }
function endDawn(how) {
  if (!dawn.on) return;
  const dark = how === "sleep";
  dawn.from = spotNow(); dawn.on = false; dawn.over = dawn.moved = performance.now();
  document.body.classList.remove("waking"); document.body.classList.add(dark ? "dusk" : "daylight");
  if (!dark && !still.matches) core.beats.push([dawn.over / 1000, 1]);
  giveWay();
  dawn.gone = setTimeout(() => { dawn.over = 0; dawn.box.textContent = ""; document.body.classList.remove("dusk", "daylight"); }, dark ? 4200 : 2200);
}
addEventListener("keydown", (e) => { if (e.key === "Escape" && dawn.on) { e.stopImmediatePropagation(); cutDawn(); } }, true);

/* ---------------- where he is, as core.js wants it: a box ---------------- */
function spotNow() { const s = core.r ? { x: core.x, y: core.y, r: core.r } : null; if (s) return s; const b = $("core-spot").getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.width / 2, r: b.width / 2 }; }
function wakeSpot() {
  if (!waking()) return null;
  const real = $("core-spot").getBoundingClientRect(), u = unit(), tall = innerHeight > innerWidth;
  const to = dawn.on ? { x: innerWidth / 2, y: innerHeight * (tall ? 0.5 : 0.655), r: (tall ? 15 : 11.5) * u } : { x: real.left + real.width / 2, y: real.top + real.height / 2, r: real.width / 2 };
  const k = grown((performance.now() - dawn.moved) / 1000, 0, dawn.on ? 5 : 1.4), at = (n) => dawn.from[n] + (to[n] - dawn.from[n]) * k;
  return { left: at("x") - at("r"), top: at("y") - at("r"), width: at("r") * 2 };
}
