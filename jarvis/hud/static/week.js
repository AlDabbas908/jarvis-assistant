"use strict";
/* The user's week in 30 seconds (jarvis/week.py), as a short film. Python offers it, the page in sight takes it, and each scene
   begins as his line for it does. He stays in the picture throughout: he moves from place to place, and all the light in it
   comes out of him and goes back into him. Click, Esc or "stop" ends it. */

const reel = {
  scenes: null, n: -1, at: 0, before: null, out: 0,       // the film, the scene on now, when it began, the one that is fading, and since when
  from: null, moved: 0, ending: 0, asked: null, first: 0,  // where he comes from, since when he has been moving; when it ended
  dust: [], speed: 0.03, box: null, ctx: null, sound: null, kept: null,
};
const DAY_FAN = [-172, -8];  // degrees: the seven days stand round him like rays
const filming = () => !!reel.scenes;
const inFilm = () => dawn.on || (filming() && !reel.ending);  // the week's film or the sunrise has the whole window
function giveWay() { party.sync(hud.stage); solid.stage(hud.stage); renderLyrics(); }  // and what else takes the middle steps aside for it, then comes back
const since = (at) => (performance.now() - at) / 1000;
const grown = (t, a, b) => still.matches ? 1 : ramp(t, a, b);
const shoot = (t, a, long) => still.matches ? 1 : t <= a ? 0 : 1 - (1 - Math.min(1, (t - a) / long)) ** 4;  // fast, then settles
const unit = () => Math.min(innerWidth / 100, innerHeight / 56.25);
const light = (i, a) => `rgba(${core.tones[i].map(Math.round).join(",")},${Math.max(0, Math.min(1, a)).toFixed(3)})`;
function clockish(seconds) {  // "6 h 40 min"
  const m = Math.round(seconds / 60), h = Math.floor(m / 60);
  return h ? m % 60 ? `${h} h ${m % 60} min` : `${h} h` : `${m} min`;
}

/* ---------------- taking it, and letting it go ---------------- */
function weekEvent(ev) {
  if (ev.do === "offer") return void takeWeek(ev);
  if (ev.do === "scene") {
    if (filming()) scene(ev.n); else if (reel.asked) reel.asked.n = ev.n;  // it has begun before the answer that it is ours
  }
  if (ev.do === "end") { if (reel.asked) reel.asked.over = true; endWeek(ev.cut); }
}
async function takeWeek(ev) {
  if (document.hidden || hud.game || (filming() && !reel.ending)) return;
  const mine = reel.asked = { n: 0 };
  let ok = false;
  try { ok = (await (await post("/api/week", { id: ev.id })).json()).ok; } catch { /* he is gone */ }
  if (reel.asked === mine) reel.asked = null;
  if (ok && !mine.over) { beginWeek(ev.scenes); if (mine.n) scene(mine.n); }
}
function beginWeek(scenes) {
  whole(true);
  if (!reel.box) {
    reel.box = document.createElement("div"); reel.box.id = "week"; reel.box.setAttribute("aria-live", "polite");
    const c = document.createElement("canvas"); c.id = "week-light"; c.setAttribute("aria-hidden", "true");
    reel.ctx = c.getContext("2d");
    document.body.prepend(c); document.body.append(reel.box);  // the light behind him, the words in front
    reel.box.addEventListener("click", cutWeek);
  }
  Object.assign(reel, { scenes, n: -1, before: null, ending: 0, first: performance.now(), speed: 0.03 });
  reel.dust = Array.from({ length: 340 }, () => [Math.random() * 2 - 1, Math.random() * 2 - 1, Math.random()]);
  reel.box.innerHTML = '<p class="said"></p><p class="leave">Esc to leave</p>';
  document.body.classList.add("filming"); giveWay();
  startScore();
  scene(0);
}
function cutWeek() { if (!filming() || reel.ending) return; if (!DEMO) say("stop"); endWeek(true); }
function scene(n) {
  if (!filming() || n <= reel.n || !reel.scenes[n] || reel.ending) return;
  const now = performance.now(), it = reel.scenes[n];
  reel.from = weekSpot(); reel.moved = now;
  reel.before = reel.n < 0 ? null : { it: reel.scenes[reel.n], at: reel.at }; reel.out = now;
  reel.n = n; reel.at = now; reel.kept = {};
  for (const old of reel.box.querySelectorAll(".take:not(.gone)")) { old.classList.add("gone"); setTimeout(() => old.remove(), 420); }
  const take = document.createElement("section");
  take.className = `take ${it.kind}`; take.innerHTML = WORDS[it.kind](it);
  reel.box.prepend(take); reel.take = take;
  reel.box.querySelector(".said").textContent = it.say;
  core.beats.push([now / 1000, n ? 0.9 : 1.5]); core.song = Math.max(core.song, 0.8);
  if (n) { if (!calm()) reel.speed = 1.5; } else if (!calm()) flash("streak");
  if (it.kind === "end" && !calm()) setTimeout(() => filming() && flash("shock"), 500);
  hit(it, n);
}
function endWeek(cut) {
  if (!filming() || reel.ending) return;
  reel.from = weekSpot(); reel.ending = reel.moved = performance.now();
  document.body.classList.remove("filming"); giveWay();
  for (const el of reel.box.children) el.classList.add("gone");
  quietScore(cut ? 0.12 : 0.7);
  setTimeout(() => {
    if (!reel.ending) return;
    Object.assign(reel, { scenes: null, before: null, ending: 0 }); reel.box.textContent = "";
    reel.ctx.clearRect(0, 0, reel.ctx.canvas.width, reel.ctx.canvas.height);
  }, still.matches ? 0 : 1100);
}
addEventListener("keydown", (e) => { if (e.key === "Escape" && filming()) { e.stopImmediatePropagation(); cutWeek(); } }, true);
document.addEventListener("visibilitychange", () => { if (document.hidden) endWeek(true); });

/* ---------------- where he is ---------------- */
const SPOTS = {  // across, down (shares of the window), and his size
  open: [0.5, 0.36, 11], study: [0.7, 0.74, 7], subjects: [0.6, 0.47, 7.6], play: [0.5, 0.3, 6], done: [0.23, 0.46, 9.5],
  quiet: [0.5, 0.38, 11], jarvis: [0.62, 0.46, 9], end: [0.5, 0.36, 10.5],
};
function weekSpot() {  // as core.js wants it: a box
  if (!filming()) return null;
  const real = $("core-spot").getBoundingClientRect(), u = unit();
  let to = { x: real.left + real.width / 2, y: real.top + real.height / 2, r: real.width / 2 };
  if (!reel.ending && reel.n >= 0) { const [x, y, r] = SPOTS[reel.scenes[reel.n].kind]; to = { x: x * innerWidth, y: y * innerHeight, r: r * u }; }
  if (reel.from) {
    const k = grown(since(reel.moved), 0, 1.15), a = reel.from.left + reel.from.width / 2, b = reel.from.top + reel.from.width / 2;
    to = { x: a + (to.x - a) * k, y: b + (to.y - b) * k, r: reel.from.width / 2 + (to.r - reel.from.width / 2) * k };
  }
  return { left: to.x - to.r, top: to.y - to.r, width: to.r * 2 };
}

/* ---------------- the words ---------------- */
const letters = (s) => `<span class="cast">${esc(s)}</span>`;
const WORDS = {
  open: (it) => `<h2 class="title">${letters("Your week")}</h2><p class="below">${esc(it.from)} to ${esc(it.to)}</p>`,
  study: (it) => `<p class="over">Studied</p><p class="figure" data-count="${it.seconds}" data-as="time"></p>${it.note ? `<p class="below">${esc(it.note)}</p>` : ""}${it.days.map(([d, s, said], i) =>
    `<p class="ray${i === it.best ? " best" : ""}${s < 60 ? " none" : ""}" style="--i:${i}"><b>${esc(d)}</b>${s >= 60 ? `<span>${clockish(s)}</span>` : ""}</p>`).join("")}`,
  subjects: (it) => `<p class="over">What you worked on</p>${it.each.map(([name, s], i) => `<p class="slice" style="--i:${i}"><b>${esc(name)}</b><span>${clockish(s)}</span></p>`).join("")}`,
  play: (it) => `<p class="over">Played</p><h2 class="title" style="--long:${Math.max(9, it.each[0][0].length)}">${letters(it.each[0][0])}</h2><p class="figure" data-count="${it.each[0][1]}" data-as="time"></p>${it.each.length > 1 ?
    `<ul class="rest">${it.each.slice(1).map(([g, s], i) => `<li style="--i:${i}"><b>${esc(g)}</b> <span>${clockish(s)}</span></li>`).join("")}</ul>` : ""}${it.note ? `<p class="below">${esc(it.note)}</p>` : ""}`,
  done: (it) => `<p class="over">Done</p><ol class="ticks">${it.each.map(([what, how], i) => `<li style="--i:${i}"><i></i><div><b>${esc(what)}</b><span>${esc(how)}</span></div></li>`).join("")}</ol>${it.more ? `<p class="below">and ${it.more} more</p>` : ""}`,
  quiet: () => `<h2 class="title">${letters("All quiet")}</h2>`,
  jarvis: (it) => `<p class="over">Done for you</p><p class="figure" data-count="${it.count}"></p>${it.song ? `<p class="below">Most asked for: <b>${esc(it.song[0])}</b></p>` : ""}`,
  end: (it) => `<h2 class="title">${letters(it.title)}</h2><p class="below">${esc(it.from)} to ${esc(it.to)}</p>`,
};
function count(t) {
  for (const el of reel.take.querySelectorAll("[data-count]")) {
    const text = ((v) => el.dataset.as ? clockish(v) : String(Math.round(v)))(el.dataset.count * shoot(t, 0.35, 1.7));
    if (el.textContent !== text) el.textContent = text;
  }
}

/* ---------------- the light ---------------- */
function beam(c, x0, y0, x1, y1, wide, a, tone = 1) {  // brightest where it leaves him, and soft at its end
  if (a < 0.01 || Math.hypot(x1 - x0, y1 - y0) < 1) return;
  for (const [w, k, i] of [[7, 0.07, 0], [3, 0.2, tone], [1, 0.85, 2]]) {
    const g = c.createLinearGradient(x0, y0, x1, y1);
    g.addColorStop(0, light(i, 0)); g.addColorStop(0.12, light(i, a * k)); g.addColorStop(0.75, light(i, a * k)); g.addColorStop(1, light(i, 0.25 * a * k));
    c.strokeStyle = g; c.lineWidth = wide * w; c.lineCap = "round"; c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke();
  }
}
function glow(c, x, y, r, a, i = 2) {
  if (a < 0.01 || r <= 0) return;
  const g = c.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, light(i, a)); g.addColorStop(0.25, light(1, a * 0.35)); g.addColorStop(1, light(0, 0));
  c.fillStyle = g; c.fillRect(x - r, y - r, r * 2, r * 2);
}
function arc(c, x, y, r, from, to, wide, a) {
  if (to - from < 0.002 || a < 0.01) return;
  for (const [w, k, i] of [[4.5, 0.08, 0], [2, 0.28, 1], [0.7, 0.9, 2]]) { c.strokeStyle = light(i, a * k); c.lineWidth = wide * w; c.lineCap = "butt"; c.beginPath(); c.arc(x, y, r, from, to); c.stroke(); }
}
const spread = (el, x, y, a, dx = 0) => { el.style.transform = `translate(${x}px, ${y}px) translate(${dx}%, -50%)`; el.style.opacity = a; };
const LIGHT = {
  study(c, it, t, a, u, words) {
    const top = Math.max(...it.days.map((d) => d[1])), far = Math.min(31 * u, core.y - 7 * u, (innerWidth - core.x - 9 * u) * 1.02), near = core.r * 1.15;
    it.days.forEach(([, s], i) => {
      const angle = (DAY_FAN[0] + (DAY_FAN[1] - DAY_FAN[0]) * i / 6) * Math.PI / 180, k = shoot(t, 0.35 + i * 0.13, 0.9), long = near + (far - near) * (s / top) * k, best = i === it.best;
      const [cx, cy] = [Math.cos(angle), Math.sin(angle)], pulse = best ? 1 + 0.25 * Math.sin(t * 3) * (still.matches ? 0 : 1) : 1;
      if (s >= 60) {
        beam(c, core.x + cx * core.r * 0.5, core.y + cy * core.r * 0.5, core.x + cx * long, core.y + cy * long, (best ? 0.42 : 0.26) * u, a * (best ? 1 : 0.62) * pulse);
        glow(c, core.x + cx * long, core.y + cy * long, (best ? 3.4 : 2) * u * k, a * 0.8 * pulse);
      }
      if (words) spread(words[i], core.x + cx * (long + (s >= 60 ? 3.6 : 2) * u), core.y + cy * (long + (s >= 60 ? 3 : 2) * u), grown(t, 0.6 + i * 0.13, 1.1 + i * 0.13), -50 + 32 * cx);
    });
  },
  subjects(c, it, t, a, u, words) {
    const all = it.each.reduce((n, e) => n + e[1], 0), R = 15.5 * u, gap = it.each.length > 1 ? 0.05 : 0, spin = still.matches ? 0 : t * 0.02;
    let at = -Math.PI / 2 - 0.35 + spin;
    const places = it.each.map(([, s], i) => {
      const long = s / all * Math.PI * 2, k = shoot(t, 0.25 + i * 0.22, 1), from = at + gap / 2, mid = at + long / 2; at += long;
      arc(c, core.x, core.y, R, from, from + (long - gap) * k, 0.75 * u * (1 - 0.09 * i), a * (1 - 0.13 * i));
      if (k > 0.02 && k < 0.98) glow(c, core.x + Math.cos(from + (long - gap) * k) * R, core.y + Math.sin(from + (long - gap) * k) * R, 4 * u, a);
      return { i, mid, right: Math.cos(mid) >= 0, y: core.y + Math.sin(mid) * (R + 4.5 * u), k };
    });
    for (const side of [true, false]) {  // names don't stand on each other
      const here = places.filter((p) => p.right === side).sort((p, q) => p.y - q.y);
      here.forEach((p, n) => { if (n) p.y = Math.max(p.y, here[n - 1].y + 5.2 * u); });
      const over = here.length ? here[here.length - 1].y - (innerHeight - 9 * u) : 0; if (over > 0) here.forEach((p) => { p.y -= over; });
    }
    for (const p of places) {
      const x0 = core.x + Math.cos(p.mid) * (R + 1.4 * u), y0 = core.y + Math.sin(p.mid) * (R + 1.4 * u), x1 = core.x + (p.right ? 1 : -1) * Math.max(R * Math.abs(Math.cos(p.mid)) + 4.5 * u, Math.sqrt(Math.max(0, (R + 3 * u) ** 2 - (p.y - core.y) ** 2)) + u);
      const show = a * ramp(p.k, 0.5, 1);
      c.strokeStyle = light(1, show * 0.5); c.lineWidth = Math.max(1, 0.1 * u); c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, p.y); c.stroke();
      if (words) spread(words[p.i], x1 + (p.right ? 0.9 : -0.9) * u, p.y, show, p.right ? 0 : -100);
    }
  },
  done(c, it, t, a, u, words) {
    words?.forEach((li, i) => {  // a spark leaves him for each, and lights its tick
      const at = 0.5 + i * 0.42, k = still.matches ? 1 : Math.min(1, Math.max(0, (t - at) / 0.38)), b = li.firstElementChild.getBoundingClientRect(), [x, y] = [b.left + b.width / 2, b.top + b.height / 2];
      if (k > 0 && k < 1) {
        const p = (q) => [core.x + (x - core.x) * q, core.y + (y - core.y) * q - Math.sin(q * Math.PI) * 5 * u], [px, py] = p(k), [qx, qy] = p(Math.max(0, k - 0.22));
        beam(c, qx, qy, px, py, 0.24 * u, a); glow(c, px, py, 3 * u, a);
      }
      const fresh = still.matches ? 0 : Math.exp(-Math.max(0, t - at - 0.38) * 4);
      if (k >= 1) glow(c, x, y, (2.6 + 5 * fresh) * u, a * (0.4 + 0.6 * fresh));
      if (k >= 1 && !li.classList.contains("lit")) { li.classList.add("lit"); if (!still.matches) { core.beats.push([performance.now() / 1000, 0.55]); core.song = Math.max(core.song, 0.6); } }
    });
  },
  jarvis(c, it, t, a, u) {  // one mark for each thing he did, exactly
    const each = 100, rings = Math.min(6, Math.ceil(it.count / each)), shown = Math.min(it.count, each * rings) * shoot(t, 0.35, 1.7);
    for (let n = 0; n < shown; n++) {
      const ring = Math.floor(n / each), here = Math.min(each, it.count - ring * each), angle = -Math.PI / 2 + (n % each) / here * Math.PI * 2 + (still.matches ? 0 : t * 0.05 * (ring % 2 ? -1 : 1));
      const r0 = (15 + ring * 2.1) * u, long = 1.35 * u, fresh = Math.max(0, 1 - (shown - n) / 6), [x, y] = [Math.cos(angle), Math.sin(angle)];
      c.strokeStyle = light(fresh ? 2 : 1, a * (0.75 + 0.25 * fresh)); c.lineWidth = Math.max(1.2, 0.17 * u); c.lineCap = "round";
      c.beginPath(); c.moveTo(core.x + x * r0, core.y + y * r0); c.lineTo(core.x + x * (r0 + long * (1 + fresh)), core.y + y * (r0 + long * (1 + fresh))); c.stroke();
    }
  },
};
function dust(c, dt, u, a) {  // the space he moves through: it streams out of him, and rushes when the scene changes
  const it = reel.scenes[reel.n], kind = it && it.kind, home = kind === "end" || reel.ending;
  const cruise = still.matches ? 0 : reel.ending ? -1.1 : kind === "play" ? 0.62 : home ? -0.1 : kind === "quiet" ? 0.012 : 0.035;
  reel.speed += (cruise - reel.speed) * (1 - Math.exp(-dt * (home ? 5 : 2.6)));
  const far = Math.hypot(innerWidth, innerHeight) * 0.62;
  for (const p of reel.dust) {
    p[2] -= reel.speed * dt;
    if (p[2] < 0.04) p[2] += 0.96; else if (p[2] > 1) p[2] -= 0.96;
    const at = (z) => [core.x + p[0] * far * 0.34 / z, core.y + p[1] * far * 0.34 / z], [x, y] = at(p[2]), size = (1 - p[2]) ** 2;
    if (x < -40 || y < -40 || x > innerWidth + 40 || y > innerHeight + 40) continue;
    const seen = a * Math.min(1, (1 - p[2]) * 3) * Math.min(1, (p[2] - 0.04) * 9) * (0.22 + 0.6 * size + Math.min(0.3, Math.abs(reel.speed) * 0.4)), [x1, y1] = at(Math.min(1, p[2] + Math.min(0.16, Math.abs(reel.speed) * 0.075)));
    c.lineWidth = 0.8 + size * 0.22 * u; c.lineCap = "round"; c.strokeStyle = light(size > 0.4 ? 2 : 1, seen);
    c.beginPath(); c.moveTo(x, y); c.lineTo(x1 + 0.1, y1); c.stroke();
  }
}
function weekFrame(dt) {  // drawn from core.js, straight after him
  if (!filming() || reel.n < 0) return;
  const c = reel.ctx, k = Math.min(devicePixelRatio || 1, 1.5), [w, h] = [Math.round(innerWidth * k), Math.round(innerHeight * k)], u = unit(), t = since(reel.at), it = reel.scenes[reel.n];
  if (c.canvas.width !== w || c.canvas.height !== h) { c.canvas.width = w; c.canvas.height = h; }
  c.setTransform(k, 0, 0, k, 0, 0); c.globalCompositeOperation = "source-over"; c.clearRect(0, 0, innerWidth, innerHeight); c.globalCompositeOperation = "lighter";
  const gone = reel.ending ? 1 - grown(since(reel.ending), 0, 0.9) : 1;
  dust(c, dt, u, gone * grown(since(reel.first), 0, 0.8));
  glow(c, core.x, core.y, core.r * 4.2, 0.1 * gone, 1);
  if (reel.before) {  // the last scene falls back into him
    const left = 1 - grown(since(reel.out), 0, 0.42), draw = LIGHT[reel.before.it.kind];
    if (left <= 0.01) reel.before = null; else if (draw && reel.before.it.kind !== "done") draw(c, reel.before.it, Math.max(0, since(reel.before.at)), left * left, u);
  }
  const words = { study: ".ray", subjects: ".slice", done: ".ticks li" }[it.kind];
  LIGHT[it.kind]?.(c, it, t, gone, u, words && !reel.ending ? [...reel.take.querySelectorAll(words)] : undefined);
  if (!reel.ending) count(t);
  tameScore();
  if (t > 45) endWeek(true);  // he has gone quiet in the middle of it
}

/* ---------------- the sound of it, made here ---------------- */
function startScore() {
  reel.sound = null;
  if (!hud.sounds || hud.muted.voice) return;
  try {
    const a = audio(), out = a.createGain(), t = a.currentTime; out.gain.value = 0.26; out.connect(a.destination);
    reel.sound = { a, out, loud: 1 };
    if (performance.now() - core.songAt < 4000) return;  // his own music is on: that will do
    const low = a.createBiquadFilter(), pad = a.createGain(); low.type = "lowpass"; low.frequency.value = 420; low.frequency.linearRampToValueAtTime(1100, t + 26);
    pad.gain.setValueAtTime(0.0001, t); pad.gain.linearRampToValueAtTime(0.16, t + 3); low.connect(pad).connect(out);
    reel.sound.pad = [65.4, 98, 130.8, 196, 293.7].flatMap((f) => [-3, 3].map((cents) => {
      const o = a.createOscillator(); o.type = "sawtooth"; o.frequency.value = f; o.detune.value = cents;
      const g = a.createGain(); g.gain.value = 0.22 * Math.sqrt(65 / f); o.connect(g).connect(low); o.start(t); o.stop(t + 90); return o;
    }));
  } catch { reel.sound = null; /* no audio device */ }
}
function note(type, from, to, start, long, loud, peak = 0.06) {
  const { a, out } = reel.sound, t = a.currentTime + start, o = a.createOscillator(), g = a.createGain();
  o.type = type; o.frequency.setValueAtTime(from, t); o.frequency.exponentialRampToValueAtTime(to, t + long);
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(loud, t + long * peak); g.gain.exponentialRampToValueAtTime(0.0001, t + long);
  o.connect(g).connect(out); o.start(t); o.stop(t + long + 0.05);
}
function hit(it, n) {
  if (!reel.sound) return;
  note("sine", 130, 33, 0, n ? 0.9 : 1.6, 0.85, 0.03);
  const chord = [[262, 392, 523], [294, 440, 587], [330, 494, 659], [349, 523, 698]][n % 4];
  chord.forEach((f, i) => note("triangle", f, f, 0.03 + i * 0.05, 1.8, 0.07, 0.05));
  if (it.kind === "study") it.days.forEach(([, s], i) => s >= 60 && note("triangle", 392 * 2 ** ([0, 2, 4, 7, 9, 12, 14][i] / 12), 392 * 2 ** ([0, 2, 4, 7, 9, 12, 14][i] / 12), 0.4 + i * 0.13, 0.5, 0.09, 0.04));
  if (it.kind === "done") it.each.forEach((_, i) => { note("sine", 1047 + 130 * i, 1047 + 130 * i, 0.88 + i * 0.42, 0.5, 0.12, 0.03); });
  if (it.kind === "play") note("sawtooth", 55, 110, 0, 1.4, 0.06, 0.7);
  if (it.kind === "end") [523, 659, 784, 1047].forEach((f, i) => note("triangle", f, f, 0.5 + i * 0.07, 2.6, 0.07, 0.05));
}
function tameScore() {  // under his voice, not over it
  const s = reel.sound, loud = hud.muted.voice || micMode() === "open" ? 0 : talking() ? 0.42 : 1;
  if (s && loud !== s.loud && !reel.ending) { s.loud = loud; s.out.gain.setTargetAtTime(0.26 * loud, s.a.currentTime, 0.12); }
}
function quietScore(over) {
  const s = reel.sound; reel.sound = null;
  if (!s) return;
  s.out.gain.cancelScheduledValues(s.a.currentTime); s.out.gain.setTargetAtTime(0, s.a.currentTime, over);
  setTimeout(() => { s.pad?.forEach((o) => { try { o.stop(); } catch { /* it has */ } }); s.out.disconnect(); }, over * 6000);
}
