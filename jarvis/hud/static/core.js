"use strict";
/* What Jarvis does with his body (holo.js): he breathes, his voice runs out through him, what he hears
   runs in, he turns faster while he thinks, and he reaches towards whatever he is working on.
   Everything on the screen comes out of him and goes back into him. */

const TONES = {  // dim, body, bright
  gold: [[255, 96, 14], [255, 164, 44], [255, 236, 190]], ice: [[16, 104, 196], [84, 190, 246], [226, 246, 255]],
  violet: [[98, 58, 220], [170, 142, 255], [240, 234, 255]], rose: [[214, 44, 92], [255, 134, 160], [255, 232, 238]],
  white: [[120, 132, 142], [206, 216, 222], [255, 255, 255]], work: [[255, 62, 8], [255, 138, 28], [255, 224, 160]], fail: [[190, 20, 20], [255, 84, 70], [255, 206, 196]],
  friday: [[112, 34, 196], [240, 108, 186], [255, 234, 224]], edith: [[12, 120, 70], [92, 232, 150], [232, 255, 240]],
};
/* A colour of the user's own, "#rrggbb": its three lights. */
function tint(colour) {
  if (!/^#[0-9a-f]{6}$/.test(colour)) return;
  TONES[colour] ||= Own.tint(colour);
}
const COOL = [124, 200, 255];
// Where round him each thing he can use lies, clockwise from the top.
const RING = [["speak", "Voice"], ["screen", "Screen"], ["web", "Web"], ["apps", "Apps"], ["mail", "Mail"], ["calendar", "Calendar"],
  ["timers", "Reminders"], ["memory", "Memory"], ["models", "Models"], ["hear", "Hearing"]];
const canvas = $("holo");
const MAC = navigator.platform.startsWith("Mac");  // macOS shows nothing of a canvas whose light has no alpha
const core = {
  x: 0, y: 0, r: 0, turns: Holo.LAYERS.map((l, i) => i * 1.3), pace: 1, chill: 0, rim: 0, focus: 0, focused: 0, reach: 0, restless: 0, dim: 1, near: 1,
  tones: TONES.gold.map((t) => [...t]), hers: TONES.friday.map((t) => [...t]), its: TONES.ice.map((t) => [...t]), ediths: TONES.edith.map((t) => [...t]), heard: [], worked: 0, workedAt: -99999, born: 0, fell: 0, time: 0, last: 0, box: 0,
  host: "jarvis", change: null, exit: 0, settled: 0, anger: 0, stir: 0, flow: 0, alarm: -9999,  // who has the window; the fight for it; when Ultron was shut down with him
  gone: 0,  // 1 when he is on another screen (setAway)
  own: null, ownAt: -9999,  // the character the user made up: { name, look, colour } (own.js), and when it last took this shape
  charge: null,  // being powered on, until he answers (power.js)
  enter: null, held: false, sound: null,  // his entrance; nothing shown until it is known whether there is one
  up: 0, stands: "jarvis", waits: null, does: { talk: 0, think: 0, hear: 0, show: 0, look: 0 },  // on his feet (figure.js): how far he has formed, which of them it is, and what he is doing. waits: his end, until it can be seen
  song: 0, songAt: -9999, bass: 0, treble: 0, played: null, beats: [],
};
let paint = Holo.mount(canvas);
document.body.classList.toggle("no-holo", !paint);
canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); paint = null; });
canvas.addEventListener("webglcontextrestored", () => { paint = Holo.mount(canvas); });

/* How loud it was `ago` seconds back, so sound can be seen travelling through him. */
function loudness(ago, now) {
  for (let i = core.heard.length - 1; i >= 0; i--) if (core.heard[i][0] <= now - ago) return core.heard[i][1];
  return 0;
}
/* What Spotify plays (jarvis/music_pulse.py): the bass swells him, and each beat is a push that runs out through him. */
function hearMusic(ev) {
  const now = performance.now();
  core.songAt = now; core.played = ev;
  if (ev.beat) core.beats.push([now / 1000, ev.beat]);
  while (core.beats.length > 6) core.beats.shift();
}
function frameGap(quiet) {  // milliseconds between frames: he is never still, but never busy for nothing
  if (hud.game) return 1900;
  if (still.matches) return Place.flying() ? 40 : 250;  // one may still fly by hand
  if (party.on) return party.gap;
  if (core.charge) return 14;
  if (WALL && Wall.plain) return 700;
  if (core.fell && document.body.classList.contains("dead")) return performance.now() - core.fell > 180000 ? 1000 : 60;  // what is left of him hardly moves
  return quiet ? 30 : 14;  // about 60 a second at most, however fast the monitor is
}
let shown = 0;
function draw(now) {
  if (WALL && Wall.unseen) { Wall.resting = true; return; }
  const fixed = party.on && still.matches, aloud = !fixed && talking(), mic = fixed ? "off" : micMode(), st = hud.state, busy = !fixed && !hud.cut && (st === "thinking" || st === "routing" || st === "transcribing");
  const quiet = ["standby", "idle", "offline"].includes(st) && !aloud && !core.moving && !core.fell && !core.change && !core.enter && core.gone === (hud.away ? 1 : 0) && !Council.up && !Council.on && !Insides.up && !Insides.on && !solid.up() && !Place.up() && !changing() && !filming() && !waking() && !Helpers.flying && core.song < 0.01 && now - core.born > 4000;
  const gap = frameGap(quiet), due = now - shown >= gap;
  /* A fast monitor asks for 165 frames a second, and the browser works for each one even if nothing is drawn in it. So sleep until just before the next is due. */
  if (due && gap > 20) setTimeout(() => requestAnimationFrame(draw), Math.min(1000, gap - 3)); else requestAnimationFrame(draw);
  if (document.hidden || !due) return;
  const elapsed = (now - (core.last || now)) / 1000, dt = Math.min(0.06, elapsed);
  const leaves = hud.away && !party.on ? 1 : 0;
  core.gone = still.matches ? leaves : leaves > core.gone ? Math.min(1, core.gone + dt / 1.3) : Math.max(leaves, core.gone - dt / 1.8);
  const room = party.on && party.frame(now, elapsed, aloud ? 0.2 : mic === "open" || busy ? 0.35 : 1);
  const t = room ? room.time : now / 1000; core.last = shown = now;
  if (busy) { if (now - core.workedAt > 20000) core.worked = 0; core.worked += elapsed; core.workedAt = now; }  // a new request starts from nought too (hud.js)
  const effort = busy ? Holo.effort(core.worked) : 0;
  const ease = (from, to, speed) => still.matches ? to : from + (to - from) * (1 - Math.exp(-dt * speed));
  if (!core.born || core.held) core.born = now;

  /* where he is, and how big: he glides there */
  const b = room ? room.spot : wakeSpot() || weekSpot() || $("core-spot").getBoundingClientRect(), size = b.width / 2, bx = b.left + size, by = b.top + size;
  if (!core.r) Object.assign(core, { x: bx, y: by, r: size });
  core.near = ease(core.near, aloud ? 1.07 : 1, 3);
  core.x = ease(core.x, bx, 24); core.y = ease(core.y, by, 24); core.r = ease(core.r, size, 5);
  core.moving = Math.abs(core.x - bx) + Math.abs(core.r - size) > 1;
  // The party always uses the hologram. Other characters' effects (including flicker) wait outside.
  const end = room ? null : core.enter ? entrance(now, mic === "open" || busy || st === "error" || hud.stage.panels.length) : core.charge ? Power.pose(now) : core.fell ? ENDS[core.exit].scene((now - core.fell) / 1000) : core.change ? fight(now) : council(dt, ease) || rested(t);
  const reach = end ? end.reach || 4.2 : Holo.REACH, wide = size * 2 * reach, px = Math.min(1760, Math.round(wide * Math.min(devicePixelRatio || 1, 1.5) * (room ? room.detail : 1) / 20) * 20);
  if (px > 0 && px !== canvas.width && !core.moving) canvas.width = canvas.height = px;
  canvas.style.transform = `translate(${core.x - core.r * (reach + (end ? end.shift : 0))}px, ${core.y - core.r * reach}px) scale(${core.r * 2 * reach / 1000})`;

  /* sound */
  const voice = aloud && !room ? hud.loud != null ? Math.min(1, 0.1 + hud.loud * 5.5) : 0.35 + 0.5 * Math.abs(Math.sin(t * 7.3) * Math.sin(t * 3.2)) : 0;
  const ear = mic === "open" ? Math.min(1, hud.level * 3) : 0;
  core.heard.push([t, Math.max(voice, ear)]);
  while (core.heard.length > 90) core.heard.shift();
  const inward = mic === "open" && !aloud, breath = still.matches ? 0 : Math.sin(t * Math.PI * 2 / 5), bump = (t * 7.2) % 40;
  const wave = room ? room.wave : Float32Array.from({ length: 32 }, (_, i) =>
    0.24 + 0.1 * breath + (still.matches ? 0 : 0.42 * (1 - core.song) * Math.exp(-((i - bump) ** 2) / 14)) + 0.95 * loudness((inward ? 31 - i : i) * 0.02, t));

  /* music: he moves to it, and holds back while he talks, listens or thinks */
  const song = !room && now - core.songAt < 700 && !still.matches && !core.fell && !core.change && !core.enter;
  core.song = room ? 0 : ease(core.song, song ? aloud ? 0.2 : mic === "open" || busy ? 0.35 : 1 : 0, song ? 3 : 1.5);
  core.bass = ease(core.bass, song ? core.played.bass : 0, 16); core.treble = ease(core.treble, song ? core.played.treble : 0, 16);
  let kick = 0;
  if (core.song > 0.01) for (const [at, strong] of core.beats) {
    const ago = t - at, push = strong * Math.exp(-ago * 1.7);
    kick = Math.max(kick, strong * Math.exp(-ago * 5.5) * (1 - Math.exp(-ago * 45)));
    wave.forEach((v, i) => { wave[i] = v + core.song * push * 0.95 * Math.exp(-((i - ago * 46) ** 2) / 9); });
  }
  if (core.song > 0.01) wave.forEach((v, i) => { wave[i] = v + core.song * (0.34 * core.bass * (1 - i / 34) + 0.2 * core.treble * i / 31 - 0.12); });
  kick = room ? 0.85 * room.kick + 0.15 * room.bass : kick * core.song;

  tame(mic === "open" || hud.muted.voice ? 0 : aloud ? 0.35 : 1);

  /* mood */
  const failing = st === "error", off = (st === "offline" || hud.cut) && !core.fell;
  core.pace = ease(core.pace, room ? 0.38 + 0.62 * room.level : busy ? 1.4 + 3.6 * effort : aloud ? 1.7 : off ? 0.3 : 1, 2);
  core.chill = ease(core.chill, mic === "open" ? 1 : 0, 6);
  core.rim = ease(core.rim, mic === "open" ? 1 : mic === "interrupt" && aloud ? 0.28 : 0, 6);
  core.restless = ease(core.restless, busy ? 0.35 + 0.65 * effort : 0, busy ? 2 : 4);
  core.dim = ease(core.dim, off ? 0.3 : 1, 2);
  const want = room ? room.tones : TONES[failing ? "fail" : busy && hud.stage.colour === "gold" ? "work" : hud.stage.colour] || TONES.gold;
  core.tones.forEach((tone, i) => tone.forEach((v, k) => { tone[k] = ease(v, want[i][k] * core.dim, 4); }));
  const herTones = room ? room.tones : TONES[failing ? "fail" : "friday"];
  core.hers.forEach((tone, i) => tone.forEach((v, k) => { tone[k] = ease(v, herTones[i][k] * core.dim, 4); }));
  const edithTones = room ? room.tones : TONES[failing ? "fail" : "edith"];
  core.ediths.forEach((tone, i) => tone.forEach((v, k) => { tone[k] = ease(v, edithTones[i][k] * core.dim, 4); }));
  const itsTones = room ? room.tones : TONES[failing ? "fail" : core.own && core.own.colour] || TONES.ice;
  core.its.forEach((tone, i) => tone.forEach((v, k) => { tone[k] = ease(v, itsTones[i][k] * core.dim, 4); }));
  const at = room ? null : aim();
  core.focused = ease(core.focused, at == null ? 0 : 1, at == null ? 1.6 : 6);
  if (at != null) core.focus = core.focused < 0.1 ? at : core.focus + Math.atan2(Math.sin(at - core.focus), Math.cos(at - core.focus)) * (1 - Math.exp(-dt * 6));
  if (!still.matches) core.turns = core.turns.map((a, i) => a + dt * core.pace * (1 + 0.5 * core.song + 5 * kick) * (end ? 1 - end.seize : 1) * Holo.LAYERS[i].spin);

  if (end && !end.her && !end.own && !end.edith) {
    wave.forEach((v, i) => { wave[i] = v * end.pain; });
    core.focus = -0.1; core.focused = end.fight;  // he throws all he has at it
  }
  core.anger = ease(core.anger, busy ? 0.35 + 0.65 * effort : mic === "open" ? 0.45 : 0, 3); core.stir += still.matches ? 0 : dt * (1 + 1.6 * core.anger);  // Ultron's own time: it runs on when he works
  const foe = end && end.foe && { voice: 0, ...end.foe, time: (core.stir + 40) % 1000 };
  const floor = end && end.floor, says = (who) => !floor || floor === who ? voice : 0;  // in the council only one of them talks at a time
  if (foe && (core.host === "ultron" || floor) && !end.fight) {
    const voice = says("ultron");
    foe.voice = Math.max(voice, 0.6 * ear) + 0.5 * kick; foe.size *= 1 + 0.02 * breath + 0.05 * voice + 0.07 * kick;
    foe.light *= (failing ? 0.55 : 1) * (1 + 0.5 * voice + 0.35 * core.anger + 0.5 * kick) * core.dim;
  }
  core.flow += still.matches ? 0 : dt * (1 + 2.2 * core.restless + 0.6 * voice + 2.5 * kick);  // Friday's: the light runs along her faster as she works
  const hushed = wave.map((v, i) => Math.min(v, 0.3 + 0.1 * Math.sin(t * 1.3 + i * 0.4)));
  /* Friday, the one the user made up and Edith are drawn alike: [who, its scene, its light, its look (own.js)] */
  const [her, own, edith] = [["friday", core.hers], ["own", core.its, core.own ? core.own.look : "sun"], ["edith", core.ediths, "glasses"]].map(([who, tones, look]) => {
    const it = end && end[SLOT[who]], loud = says(who);
    return it && { at: [0, 0, 0], fray: 0, ...it, look, light: 1.15 * (it.light ?? 1) * (1 + 0.35 * loud + 0.4 * kick), size: (it.size ?? HERS) * (1 + 0.018 * breath + 0.05 * loud + 0.06 * kick), wave: loud === voice ? wave : hushed,
      time: t % 1000, flow: core.flow + 20, voice: loud, hear: core.chill, restless: core.restless, focus: [Math.cos(core.focus), Math.sin(core.focus), core.focused],
      tones: { low: tones[0], mid: tones[1], high: tones[2], cool: COOL } };
  });
  const figure = onFeet(t, dt, ease, { end, who: room ? "jarvis" : core.host, failing, wave, voice, aloud, busy, listening: mic === "open", at, kick, glow: room ? room.glow : 0.3 * kick }), held = figure ? figure.held : end && end.place;
  if (figure && held) for (const [it, dimmer] of [[her, 0.55], [own, 0.55], [edith, 0.55], [foe, 0.24]]) if (it) { it.at = [held[0], held[1] - (it.rise || 0), 0]; it.size *= held[2]; it.light *= 1 - (1 - dimmer) * (1 - held[2]); }  // Friday's knot beside her, Ultron's shell under his claws
  const ember = (held ? held[3] : 1) * (end && end.ember != null ? end.ember : 1), lit = (tone) => ember === 1 ? tone : tone.map((v) => v * ember);
  const sway = [0.12 * Math.sin(t * 0.3), 0.16 * Math.cos(t * 0.23)], swayed = end ? end.sway || 0 : 1;
  const became = room ? 0 : Math.max(solid.became, Insides.became);  // a thing in 3D waits outside the party. Taken apart, he is drawn by insides.js
  const seen = (1 - became) * Math.min(1, (1 - core.gone) * 1.6);  // he flies apart into light, and it goes out
  canvas.style.opacity = seen < 1 ? seen : "";
  if (seen > 0) paint?.({
    solid: MAC,
    entry: end && end.entry, reach, torn: end ? end.torn : 0, wreck: end ? end.wreck : 0, after: end ? end.after % 3000 : 0, foe, her, own, edith, figure, held, hidden: end && end.hidden,
    turns: core.turns, lean: still.matches ? [0.08, 0.1] : [0.08, 0.1].map((v, i) => v + (sway[i] - v) * swayed), wave: says("jarvis") === voice ? wave : hushed, scale: (floor ? 1 : core.near) * (1 + 0.02 * breath + 0.075 * kick) * (end && end.scale || 1), only: end && end.only, time: still.matches ? 0 : t,
    grown: (room || still.matches || end ? 1 : Math.min(1, (now - core.born) / 2400)) * (1 - core.gone * 0.85), rim: core.rim, chill: end && end.only === 0 ? 0 : core.chill, restless: core.restless, focus: core.focus, focused: core.focused,
    tones: { low: lit(core.tones[0]), mid: lit(core.tones[1]), high: lit(core.tones[ember !== 1 && end && end.only === 0 ? 1 : 2]), cool: COOL },
  });
  Deep.step(now, dt, { loud: Math.max(voice, ear), inward, effort, kick, moving: core.moving });
  if (Helpers.active) Helpers.frame(now, dt, held);
  if (room) return party.draw(room);
  Place.frame(now, dt); solid.frame(now, dt, { voice: Math.max(voice, 0.5 * ear), hears: core.chill, breath, kick });
  Insides.frame(now, dt, { voice, ear, aloud, hears: core.chill, breath, kick, wave, lean: still.matches ? [0.08, 0.1] : sway, scale: core.near * (1 + 0.02 * breath + 0.075 * kick) });
  weekFrame(dt); drawWave(now, dt);
}

/* On their feet, when asked to stand (figure.js). The hologram draws together and drops into the hand of a figure that forms
   round it from the feet up; asked to go back, it is let go and opens out again. Friday and Ultron do the same with what they are.
   Whatever happens to the hologram itself (Ultron or Friday taking over, his entrance) happens to all of him: the figure lets go of it
   at once, and whoever is there afterwards stands up in turn. Shut down on their feet, each has an end of their own (ENDS). */
const STAND = 3.4, HELD = { jarvis: 0.24, friday: 0.21, ultron: 0.25, own: 0.24, edith: 0.27 };  // seconds it takes, and the size of what they hold
const COLD = [[13, 51, 217], [77, 158, 255], [230, 247, 255]];  // Ultron's own light, as in ultron.js
const lightOf = (who) => who === "ultron" ? COLD : who === "friday" ? core.hers : who === "own" ? core.its : who === "edith" ? core.ediths : core.tones;
const standing = () => !Insides.on && !solid.globe() && !Council.on && !Council.up && hud.stage.form === "figure";
const changing = () => standing() ? core.up < 1 : core.up > 0;
function onFeet(t, dt, ease, now) {
  const last = now.end && now.end.last, busy = core.fell || core.change || core.enter;  // last: how far their own end is
  if (core.fell && !last && ENDS[core.exit].feet) core.up = 0;
  if (!core.up) core.stands = now.who;
  const who = core.stands, go = !!last || standing() && !busy && who === now.who;
  if (!last) core.up = still.matches || hud.game ? +go : Math.min(1, Math.max(0, core.up + (go ? dt / STAND : -dt / (busy || who !== now.who ? 0.4 : 2.2))));
  if (document.body.classList.contains("standing") !== go) { document.body.classList.toggle("standing", go); threads(); }
  if (!core.up) return null;
  const d = core.does, side = now.at == null || last ? 0 : Math.cos(now.at), look = now.listening ? 0 : side;
  for (const [k, to] of [["think", now.busy && !(side > 0.3) ? 1 : 0], ["show", side > 0.3 ? 1 : 0], ["talk", now.aloud && !now.busy && !(side > 0.3) ? 1 : 0], ["hear", now.listening ? 1 : 0], ["look", look]]) d[k] = ease(d[k], to, 2.6);
  const time = still.matches ? 0 : t % 5000, { act = 0, bend = 0, gone = 0, rise = 0, small = 1, free = 0 } = last || {}, { bones, view, orb, at } = Figure.pose({ ...d, who, act, bend, time, kick: now.kick });
  const k = ramp(core.up, 0.04, 0.62), size = Math.exp(Math.log(HELD[who]) * k) * small, arc = Math.sin(Math.PI * k), tones = lightOf(who);
  return { who, bones, view, orb, gone, bend, held: free ? null : [at[0] * k, at[1] * k - 0.22 * arc - rise, size, 1 - 0.3 * k], grow: ramp(core.up, 0.06, 1) * 0.7 + 0.3 * core.up, time, flow: core.flow, wave: now.wave, voice: now.voice, hear: core.chill, restless: core.restless,
    light: (1 + 0.25 * now.voice + now.glow) * (busy && !last ? core.up : 1) * (who === "ultron" ? (now.failing ? 0.5 : 0.85) * core.dim : 1), tones: { low: tones[0], mid: tones[1], high: tones[2], cool: COOL } };
}

/* His end, when he is shut down: something cold grows out of the dark beside him, bigger than he is, stabs him
   and rips him to pieces, then leaves. What is left of him stays: broken, almost out. Seconds in, the scene out. */
const FALL = 10.2;
const ramp = (t, a, b) => { const x = Math.min(1, Math.max(0, (t - a) / (b - a))); return x * x * (3 - 2 * x); };
function fall(t) {
  const over = ramp(t, 6, 7.4), leave = ramp(t, 7.7, 9.8), hit = Math.max(0, Math.min(1, (t - 2.2) / 4.2)) * 7, wreck = ramp(t, 6, 8.4);
  const flash = t > 1.9 && t < 6.6 && Math.random() < 0.3 ? 0.35 + Math.random() : 1;  // his light stutters as it gets in
  return {
    torn: 1.02 * (Math.floor(hit) + ramp(hit % 1, 0, 0.5)) / 7, wreck, after: Math.max(0, t - 6), pain: flash * (1 + 0.9 * ramp(t, 1.7, 2.4) * (1 - wreck)) * (1 - 0.3 * wreck),
    fight: ramp(t, 1.2, 2.2) * (1 - ramp(t, 3.6, 5)), seize: ramp(t, 1.9, 2.3), shift: 0.95 * ramp(t, 0.1, 1.9) * (1 - ramp(t, 7.2, 9.8)),
    foe: leave < 1 && { at: [2.15 - 0.55 * over + 1.5 * leave, -0.22 + 0.05 * Math.sin(t * 1.7) - 0.3 * leave, 0.1], size: 1.02 + 0.2 * over - 0.3 * leave,
      grow: ramp(t, 0.1, 2.3), hold: ramp(t, 6.2, 6.8), clock: t, light: 0.85 * (1 + 0.5 * over) * (1 - leave) },
  };
}
/* How each of them goes when shut down, by core.exit: how long it takes, what plays, and whether Jarvis's wreck is left (else nothing is). */
const ENDS = [
  { long: FALL, scene: fall, sound: () => doom(), wreck: true },
  { long: 3.4, scene: depart, wreck: true },                       // Ultron
  { long: 3.4, scene: unwind, sound: () => chimes(false) },        // Friday
  { long: 6, scene: bow, sound: () => parting("jarvis"), feet: true },         // and on their feet: Jarvis,
  { long: 5.4, scene: farewell, sound: () => parting("friday"), feet: true },      // Friday
  { long: 6, scene: shatter, sound: () => parting("ultron"), wreck: true, feet: true },  // and Ultron
  { long: 3.4, scene: (s) => as("own", unwind(s)), sound: () => chimes(false) },  // the one the user made up,
  { long: 6, scene: (s) => leave("own", s), sound: () => parting("jarvis"), feet: true },  // and on their feet
  { long: 3.4, scene: (s) => as("edith", unwind(s)), sound: () => chimes(false) },  // Edith,
  { long: 6, scene: (s) => leave("edith", s), sound: () => parting("jarvis"), feet: true },  // and on her feet
];
const leftNothing = () => !ENDS[core.exit].wreck;
function die() {
  if (core.fell || core.waits) return;
  whole();
  if (!paint) return document.body.classList.add("dead");
  if (document.hidden && !still.matches && !hud.game) {  // nobody is looking: it waits until his window is
    core.waits = () => { if (document.hidden) return; stay(); die(); };
    return document.addEventListener("visibilitychange", core.waits);
  }
  const quick = calm() || still.matches;  // no scene: only what is left of him
  core.exit = { jarvis: 0, ultron: 1, friday: 2, own: 6, edith: 8 }[core.host] + (standing() && core.up > 0.6 && core.stands === core.host && !core.change ? { jarvis: 3, ultron: 4, friday: 2, own: 1, edith: 1 }[core.host] : 0); core.change = null;
  const { long, sound } = ENDS[core.exit];
  if (ENDS[core.exit].feet) core.up = 1;
  core.fell = performance.now() - (quick ? long * 1000 : 0); document.body.classList.add("dying");
  if (quick) document.body.classList.add("dead"); else if (sound) sound();
  core.leaving = setTimeout(() => document.body.classList.add("dead"), quick ? 0 : long * 1000);
}
function stay() { document.removeEventListener("visibilitychange", core.waits); core.waits = null; }

/* Shut down on his feet, Jarvis takes his leave as a butler would: a hand on his heart, a bow, and he gives his light back to the
   hologram, which burns brighter for a moment and goes out. */
function bow(s) {
  if (s >= 6) return { ...alone, hidden: true };
  const back = ramp(s, 2.3, 3.2), out = ramp(s, 5, 5.9);
  return { ...alone, ember: (1 + 0.9 * ramp(s, 3.2, 4.9)) * (1 - out), last: { act: ramp(s, 0.1, 1.1), bend: 0.62 * ramp(s, 0.6, 1.6) * (1 - 0.8 * back), gone: Math.max(0, Math.min(1, (s - 2.8) / 2.3)), rise: 0.16 * ramp(s, 3, 5.2), small: (1 + 0.5 * ramp(s, 3.2, 4.9)) * (1 - 0.9 * out) } };
}
function leave(who, s) { const b = bow(s); return { ...b, hidden: true, [SLOT[who]]: s < 6 && { grow: 1, light: b.ember } }; }
/* Friday waves, and comes undone from the hem up; her knot of light goes last, up and away. */
function farewell(s) {
  if (s >= 5.4) return { ...alone, hidden: true };
  const loose = ramp(s, 3.7, 5.3);
  return { ...alone, hidden: true, her: { grow: 1, fray: loose, light: (1 + 0.5 * ramp(s, 2.6, 3.8)) * (1 - ramp(s, 4.5, 5.4)), rise: 0.5 * ramp(s, 3.2, 5.4), size: HERS * (1 + 1.6 * loose) },
    last: { act: ramp(s, 0.05, 0.7) * (1 - 0.5 * ramp(s, 2.4, 3.4)), gone: Math.max(0, Math.min(1, (s - 2) / 2.8)) } };
}
/* Ultron lifts his shell to look at the ember in it, crushes it, and breaks himself with it. What he had left of Jarvis lies there afterwards. */
function shatter(s) {
  const crush = ramp(s, 1.5, 1.75), last = s < 6 && { act: ramp(s, 0.1, 1.2), gone: Math.max(0, Math.min(1, (s - 1.7) / 2.9)), free: s >= 2.4 };
  if (s >= 2.4) return { ...depart(s + 1), foe: null, ember: ramp(s, 2.9, 5.8), last };
  return { ...lodged(s), ember: 2.4 * ramp(s, 0.3, 1.4) * (1 - crush) * (Math.random() < 0.3 ? 0.4 : 1), last,
    foe: { at: [0, 0, 0], size: HOME * (1 - 0.35 * crush + 1.5 * ramp(s, 1.75, 2.3)), grow: 1.4 * (1 - ramp(s, 1.8, 2.35)), hold: 1, clock: 9 + core.stir * 0.45, light: 0.62 * (1 + 0.7 * crush) * (1 - ramp(s, 1.8, 2.35)) } };
}

/* Ultron awake (jarvis/ultron.py). He comes as he does at the end, but stays: he moves into the middle, with a last
   ember of Jarvis inside him. Called back, that ember flares, pulls the pieces of him together and throws Ultron out. */
const SEIZE = 7.4, RISE = 5.6, HOME = 0.86, EMBER = 1.1;
/* The character the user made up is now this: { name, look, colour }, or null. Seen, it takes a new shape before their eyes. */
function made(own) {
  if (own && core.own && own.look !== core.own.look && core.host === "own" && !core.change) core.ownAt = performance.now();
  core.own = own;
  if (!own) return;
  tint(own.colour); document.body.style.setProperty("--made", `rgb(${(TONES[own.colour] || TONES.ice)[1]})`);
}
function character(who, scene, own) {
  if (own !== undefined) { made(own); if (core.host === "own" && who === "own") { coreButton(); renderMic(); } }
  if (who === core.host && !core.change) return;
  whole();
  const from = core.host;
  document.body.dataset.character = who;
  core.host = who;
  coreButton(); renderMic();
  core.change = scene && paint && !calm() && !core.fell ? { from, to: who, at: performance.now(), hit: 0, last: lasts(from, who) } : null;
  const gentle = (it) => it in SLOT;
  if (core.change) gentle(who) ? chimes(true) : gentle(from) && who === "jarvis" ? chimes(false) : who === "ultron" ? doom(gentle(from) ? 2 : 1.25, gentle(from) ? 6 : 7) : uprising();
}
/* The council: he, she and Ultron at once, each where council.js puts them. On his feet he first lets go of the figure. */
function council(dt, ease) {
  const c = Council.pose(dt, ease, !core.up && !hud.game && !solid.up() && !Insides.up);
  if (!c) return null;
  const { jarvis: j, friday: f, ultron: u } = c.all;
  return { ...alone, reach: Council.REACH, floor: c.who || "nobody", place: [j.x, j.y, j.size, j.light],
    ...(["own", "edith"].includes(core.host) && c.k < 1 && { [core.host]: { grow: 1 - c.k, light: 1 - c.k } }), her: { grow: c.k, at: [f.x, f.y, 0], size: HERS * f.size, light: f.light }, foe: { at: [u.x, u.y, 0], size: HOME * 1.06 * u.size, grow: 1.4 * (core.host === "ultron" ? 1 : c.k), hold: 1, clock: 9 + core.stir * 0.45, light: 0.62 * u.light } };
}
function rested(t) { return core.host === "ultron" ? lodged(t) : core.host === "friday" ? hers() : core.host === "edith" ? as("edith", hers()) : core.host === "own" ? as("own", hers(still.matches ? 1 : ramp((performance.now() - core.ownAt) / 1000, 0, 1.6))) : null; }
function fight(now) {
  const { from, to, at, last } = core.change, s = (now - at) / 1000;
  if (s >= last || hud.game) { core.change = null; core.settled = now; return rested(now / 1000); }
  if (from in SLOT && to in SLOT) {  // the one comes loose, and the other is made of it
    const out = ramp(s, 0, 2.1), come = ramp(s, 0.7, last), going = out < 1 && { grow: 1, fray: 0.75 * out, light: 1 - out }, coming = { grow: come, light: 0.4 + 0.6 * come, size: HERS * (0.85 + 0.15 * come) };
    return { ...alone, hidden: true, [SLOT[from]]: going, [SLOT[to]]: coming };
  }
  if (from in SLOT) return as(from, to === "ultron" ? unravel(s) : handOver(1 - s / last));
  if (to in SLOT) return as(to, from === "ultron" ? outshine(s) : handOver(s / last));
  return to === "ultron" ? seize(s) : rise(s, now);
}
/* Friday (friday.js). She and Jarvis hand over politely: he comes loose into dust, and she is woven out of it, or the other way
   round. Ultron pulls her apart, and she spins him out of the middle. */
const HERS = 1.04, SLOT = { friday: "her", own: "own", edith: "edith" };  // those who come politely, and what each is called in a scene and in holo.js
const lasts = (from, to) => to === "ultron" ? from === "jarvis" ? SEIZE : 4.6 : from === "ultron" ? to === "jarvis" ? RISE : 3.8 : 3.2;
const as = (who, { her, ...scene }) => ({ ...scene, [SLOT[who]]: her });  // what Friday does, done by another of them
const alone = { reach: Holo.REACH, shift: 0, torn: 0, wreck: 0, after: 0, pain: 1, fight: 0, seize: 0, sway: 1 };
function hers(grow = 1) { return { ...alone, hidden: true, her: { grow } }; }
function handOver(p) {  // 0: Jarvis, 1: her
  const loose = ramp(p, 0, 0.62), gone = ramp(p, 0.42, 0.85), come = ramp(p, 0.3, 1);
  return { ...alone, entry: [loose, 0.34 * ramp(p, 0, 0.4), 1 - gone, 2 + 2 * p], ember: 1 - gone, hidden: gone >= 1, seize: -5 * loose, her: come > 0 && { grow: come, light: 0.4 + 0.6 * come + 0.8 * come * (1 - come), size: HERS * (0.8 + 0.2 * come) } };
}
function unravel(s) {  // Ultron grows out of her middle, and her threads fly
  const out = ramp(s, 0.7, 3), come = ramp(s, 0.5, 3.4);
  return { ...alone, hidden: true, her: out < 1 && { grow: 1, fray: out, light: 1 - 0.7 * out }, foe: come > 0 && { at: [0, 0, 0], size: HOME * (0.5 + 0.5 * come), grow: 1.4 * come, hold: 1, clock: 9 + core.stir * 0.45, light: 0.62 * come * (1 + 0.8 * (1 - come)) } };
}
function outshine(s) {
  const come = ramp(s, 0.3, 3), out = ramp(s, 1, 3);
  return { ...alone, hidden: true, her: { grow: come, size: HERS * (1 + 0.16 * come * (1 - come)) }, foe: out < 1 && { at: [0, 0, 0], size: HOME * (1 - 0.72 * out), grow: 1.4 * (1 - 0.7 * out), hold: 1, clock: 9 + core.stir * 0.45 + 3 * out, light: 0.62 * (1 - out) } };
}
function unwind(s) {  // shut down while she is there: thread by thread she lets go, and the ring in her middle goes last
  const out = ramp(s, 0.2, 3);
  return { ...alone, hidden: true, her: out < 1 && { grow: 1 - out, light: 1 - 0.3 * out, size: HERS * (1 + 0.12 * out) } };
}
function lodged(t) {  // he has the place to himself
  const cry = Math.max(0, 1 - (performance.now() - core.alarm) / 1800), gasp = still.matches ? 0 : Math.sin(t * 1.7) * Math.sin(t * 0.61);  // Jarvis hears his name
  return { reach: Holo.REACH, shift: 0, torn: 0, wreck: 0, after: 0, pain: 1, fight: 0, seize: 0, only: 0, scale: 0.8, ember: EMBER * (0.6 + 0.3 * gasp + 1.1 * cry) * ramp((performance.now() - core.settled) / 1000, 0, 1.5) * (!still.matches && Math.random() < 0.04 ? 0.3 : 1),
    foe: { at: [0, 0, 0], size: HOME, grow: 1.4, hold: 1, clock: 9 + core.stir * 0.45, light: 0.62 } };
}
function seize(s) {
  const t = s * 1.25, f = fall(Math.min(t, 7.2)), into = ramp(s, 5, SEIZE - 0.3);
  const start = f.foe || { at: [0, 0, 0] };
  return { ...f, shift: 0.95 * ramp(t, 0.1, 1.9) * (1 - into), ember: 1 - into, foe: { ...start, at: start.at.map((v) => v * (1 - into)), size: start.size + (HOME - start.size) * into,
    grow: Math.max(start.grow, 1.4 * into), clock: t, light: start.light + (0.62 - start.light) * into } };
}
function rise(s, now) {
  const flare = ramp(s, 0.2, 1.1), whole = ramp(s, 0.9, 3.5), out = ramp(s, 2.9, 5.2), shove = ramp(s, 1.6, 3.4);
  if (s > 3.3 && !core.change.hit) { core.change.hit = 1; core.beats.push([now / 1000, 1.6]); core.song = 1; }  // the blow that throws him out runs through Jarvis
  return { torn: 1.02 * (1 - whole), wreck: (1 - whole) * (1 - flare * 0.5), after: 2 + s, pain: (1 + 1.6 * flare * (1 - out)) * (Math.random() < 0.25 && s < 3.4 ? 0.4 + Math.random() : 1),
    fight: ramp(s, 1.4, 2.2) * (1 - ramp(s, 4, 5)), seize: 0.9 * (1 - whole), shift: 0.95 * shove * (1 - ramp(s, 3.8, RISE - 0.1)), ember: ramp(s, 0, 1.2) * (1 + 0.7 * flare * (1 - out)),
    foe: out < 1 && { at: [1.75 * shove + 2.2 * out, -0.18 * shove - 0.5 * out + 0.05 * Math.sin(s * 40) * flare, 0.1], size: HOME * (1 - 0.35 * out), grow: 1.4 * (1 - 0.9 * out),
      hold: s < 1.5 ? 1 : ramp(s, 3.1, 3.4), clock: 1.4 + s, light: 0.62 * (1 - out) * (1 + (Math.random() < 0.3 ? 0.9 : 0) * flare) } };
}
function depart(s) {  // shut down while he had the place: he goes, and what he left of Jarvis stays
  const out = ramp(s, 0.4, 3.2);
  return { torn: 1.02, wreck: 1, after: 3 + s, pain: 0.7, fight: 0, seize: 1, shift: 0, ember: ramp(s, 0.6, 3.2),
    foe: out < 1 && { at: [1.6 * out, -0.4 * out, 0], size: HOME * (1 - 0.3 * out), grow: 1.4 * (1 - 0.8 * out), hold: 1, clock: 9 + s, light: 0.62 * (1 - out) } };
}
function revive() {  // started again with this window still open: he forms anew
  if (hud.asking) return;  // Jarvis has only just answered: whether he makes an entrance comes first (catchUp)
  if (core.charge && !calm()) flash("shock");  // powered on with no entrance to follow, as when it is Friday or Ultron who starts
  Power.end(); clearTimeout(core.leaving); document.body.classList.remove("dying", "dead");
  if (core.waits) stay();
  if (core.fell) Object.assign(core, { fell: 0, born: 0, exit: 0 });
}
/* His entrance, when he is started (hud/__init__.py says when there is one). A spark in the dark bursts into dust that fills
   the window, swirls in and falls into place, from his core outwards; then a pulse runs through him and brings up the
   rest of the screen. With his wreck still there he pulls himself together instead: he tries, slips, and tries again.
   It holds nothing up: he hears and answers all the while, and as soon as he is wanted the rest of it takes a second. */
const ARRIVE = { last: 6.4, hit: 4.7 }, MEND = { last: 5.8, hit: 4.35 };
const gathered = (s) => 0.6 * ramp(s, 1.4, 4.7) + 0.4 * Math.min(1, Math.max(0, (s - 1.4) / 3.3));  // how much of the dust has been called in
function enter(mend) {
  if (leftNothing()) mend = false;  // nothing broken is there to mend
  if (!paint || calm()) return revive();
  if (core.waits) stay();
  const now = performance.now(), from = core.charge && core.charge.pose, s = !from ? 0 : mend ? 2.5 : 0.95;  // powered on, he is past the first of it
  Power.end();
  core.enter = { at: mend ? MEND : ARRIVE, mend, s, from: from && { ...from, s }, rate: 1, now, hit: false, streak: !!from, after: mend ? Math.max(0, (now - core.fell) / 1000 - 6) : 0 };
  Object.assign(core, { fell: 0, exit: 0, change: null, born: now - 1e4, song: 0 });
  clearTimeout(core.leaving); document.body.classList.remove("dying", "dead"); document.body.classList.add("entering");
  herald(mend);
}
function whole(quiet) {  // it is over, or something matters more
  if (quiet) hush();
  if (!core.enter) return;
  core.enter = null; document.body.classList.remove("entering");
}
function entrance(now, wanted) {
  const e = core.enter, dt = Math.min(0.6, (now - e.now) / 1000), { hit, last } = e.at;
  e.now = now; e.rate += ((wanted ? 5 : 1) - e.rate) * (1 - Math.exp(-dt * 8)); e.s += dt * e.rate;
  const s = e.s, blow = s < hit ? 0 : Math.exp(-(s - hit) * 2.6);
  if (wanted) hush();
  if (!e.mend && s > 0.45 && !e.streak) { e.streak = true; flash("streak"); }
  if (s >= hit && !e.hit) { e.hit = true; core.beats.push([now / 1000, 1.7]); core.song = 1; flash("shock"); document.body.classList.remove("entering"); }
  if (s >= last) { whole(); return null; }
  const plain = { torn: 0, wreck: 0, after: 0, fight: 0, shift: 0, sway: ramp(s, hit, last), reach: s < hit + 0.05 ? 4.2 : Holo.REACH };
  if (e.mend) {
    const back = 0.45 * ramp(s, 0.9, 1.7) - 0.33 * ramp(s, 1.8, 2.25) + 0.88 * ramp(s, 2.5, hit), strain = ramp(s, 0.7, 1.4) * (1 - ramp(s, hit, hit + 0.6));
    const on = e.from ? ramp(s, e.from.s, e.from.s + 0.6) : 1, since = (k, v) => on < 1 ? e.from[k] + (v - e.from[k]) * on : v;  // from wherever the last surge had him
    const beat = Math.exp(-((s - 0.35) ** 2) / 0.006) + Math.exp(-((s - 0.62) ** 2) / 0.006);  // a heartbeat in what is left of him
    return { ...plain, torn: since("torn", 1.02 * (1 - back)), wreck: since("wreck", 1 - 0.6 * ramp(s, 0.9, 1.7) + 0.35 * ramp(s, 1.8, 2.25) - 0.75 * ramp(s, 2.5, hit - 0.3)), after: e.after + s,
      pain: since("pain", 0.7 + 0.3 * ramp(s, 2.5, hit) + 2.2 * beat + strain * (Math.random() < 0.25 ? 1.2 * Math.random() : 0.35) + 1.4 * blow), seize: 1 - ramp(s, 2.6, 3.4) - 5 * ramp(s, 2.9, hit) * (1 - ramp(s, hit, last)),
      scale: 1 - 0.05 * ramp(s, hit - 0.5, hit) * (1 - ramp(s, hit, hit + 0.25)) };
  }
  const out = 1 - (1 - Math.min(1, Math.max(0, (s - 0.95) / 0.9))) ** 3, spark = ramp(s, 0.2, 0.45) * (s < 0.95 ? 0.35 + 0.3 * Math.random() : 0.5 + 0.8 * Math.exp(-(s - 0.95) * 4));
  return { ...plain, pain: 1 + 1.4 * blow, seize: -7 * ramp(s, 1.4, 2.4) * (1 - ramp(s, hit - 0.9, hit + 0.7)), entry: [Math.max(0, 1 - gathered(s)), out, spark + (1 - spark) * ramp(s, 3, 4.5), s],
    scale: 1 - 0.05 * ramp(s, hit - 0.5, hit) * (1 - ramp(s, hit, hit + 0.25)) };  // he draws breath, then the pulse
}
/* Light that crosses the whole window: the streak the spark throws out, and the ring that leaves him at the end. */
function flash(kind) {
  const el = document.createElement("i"), ring = kind === "shock", far = 2.4 * Math.max(innerWidth, innerHeight);
  el.className = kind; el.setAttribute("aria-hidden", "true");
  Object.assign(el.style, { left: `${core.x}px`, top: `${core.y}px` }, ring ? { width: `${far}px`, height: `${far}px`, margin: `${-far / 2}px` } : {});
  document.body.prepend(el);
  el.animate(ring ? [{ transform: `scale(${core.r * 1.6 / far})`, opacity: 0.9 }, { transform: "scale(1)", opacity: 0 }]
    : [{ transform: "scale(0, 1)", opacity: 0 }, { transform: "scale(.35, 1)", opacity: 0.9, offset: 0.3 }, { transform: "scale(1, .4)", opacity: 0 }],
  { duration: ring ? 1500 : 1100, easing: "cubic-bezier(.15, .6, .4, 1)", fill: "both" }).onfinish = () => el.remove();
}
/* The sound of it, made here: a low swell, air rushing in, a note as each disc falls into place, then a blow and his own chord. */
function score(a, out, t, mend) {
  const { hit } = mend ? MEND : ARRIVE;
  const tone = (type, from, to, start, long, loud, peak = 0.5) => {
    const o = a.createOscillator(), g = a.createGain(); o.type = type;
    o.frequency.setValueAtTime(from, t + start); o.frequency.exponentialRampToValueAtTime(to, t + start + long);
    g.gain.setValueAtTime(0.0001, t + start); g.gain[long > 1.6 ? "linearRampToValueAtTime" : "exponentialRampToValueAtTime"](loud, t + start + long * peak); g.gain.exponentialRampToValueAtTime(0.0001, t + start + long);
    o.connect(g).connect(out); o.start(t + start); o.stop(t + start + long + 0.05);
  };
  const air = (start, long, from, to, loud, peak) => {  // rushing air: noise through a filter that slides
    const noise = a.createBuffer(1, Math.ceil(a.sampleRate * long), a.sampleRate), d = noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    const src = a.createBufferSource(), band = a.createBiquadFilter(), g = a.createGain(); src.buffer = noise; band.type = "bandpass"; band.Q.value = 1.1;
    band.frequency.setValueAtTime(from, t + start); band.frequency.exponentialRampToValueAtTime(to, t + start + long);
    g.gain.setValueAtTime(0.0001, t + start); g.gain[long > 1.6 ? "linearRampToValueAtTime" : "exponentialRampToValueAtTime"](loud, t + start + long * peak); g.gain.exponentialRampToValueAtTime(0.0001, t + start + long);
    src.connect(band).connect(g).connect(out); src.start(t + start);
  };
  if (mend) {
    for (const at of [0.3, 0.57]) tone("sine", 90, 42, at, 0.3, 0.7, 0.1);  // a heartbeat
    tone("triangle", 98, 196, 0.9, 0.9, 0.1, 0.9); tone("triangle", 196, 73, 1.75, 0.7, 0.12, 0.1); air(1.75, 0.6, 1800, 300, 0.12, 0.1);  // he slips back
    tone("sine", 49, 131, 2.4, hit - 2.4, 0.4, 0.9); tone("triangle", 65, 262, 2.5, hit - 2.5, 0.09, 0.9); air(2.5, hit - 2.5, 250, 3200, 0.14, 0.92);
    [262, 330, 392, 523, 659, 784, 1047, 1319, 1568].forEach((f, i) => tone("triangle", f, f, 2.75 + 1.5 * Math.sqrt(i / 9), 0.6, 0.12, 0.04));
  } else {
    tone("sine", 2093, 1568, 0.25, 0.7, 0.03, 0.2); tone("sine", 37, 55, 0.2, 2.4, 0.4); air(0.9, 1.3, 2600, 260, 0.2, 0.08); tone("sine", 110, 40, 0.93, 0.9, 0.5, 0.05);
    tone("sine", 55, 131, 1.6, hit - 1.6, 0.34, 0.92); air(1.6, hit - 1.6, 220, 3000, 0.15, 0.92);
    let s = 1.5;
    [0, .14, .24, .34, .42, .48, .55, .62, .72, .82, .9, 1].forEach((order, i) => {  // the same order as in holo.js
      while (gathered(s) < order * 0.62 + 0.28 && s < hit) s += 0.01;
      const f = [131, 196, 262, 294, 330, 392, 440, 523, 587, 659, 784, 1047][i]; tone("triangle", f, f, s, 0.9, 0.14, 0.03); tone("sine", f * 4, f * 4, s, 0.16, 0.04, 0.05);
    });
  }
  tone("sine", 140, 31, hit, 1.4, 0.9, 0.03); air(hit, 1.5, 3200, 400, 0.16, 0.04);
  [262, 392, 523, 659, 784, 1047].forEach((f, i) => tone("triangle", f * 0.995, f, hit + 0.04 + i * 0.05, 2.4, 0.06, 0.08));
}
async function herald(mend) {
  const e = core.enter;
  if (!hud.sounds || hud.muted.voice) return;
  try {
    const a = audio(); await a.resume();  // waits for a click where the browser wants one first: far too late then
    if (core.enter !== e || e.s > (e.from ? e.from.s : 0) + 0.4 || hud.muted.voice) return;
    const out = a.createGain(); out.gain.value = 0.3; out.connect(a.destination);
    core.sound = { a, out, loud: 1, until: a.currentTime + e.at.hit + 3 };
    score(a, out, a.currentTime + 0.02 - e.s, mend);
  } catch { /* no audio device */ }
}
function tame(loud) {  // softer while he talks, and gone as soon as the microphone is open
  const s = core.sound;
  if (!s) return;
  if (loud === 0 || s.a.currentTime > s.until) return hush();
  if (loud !== s.loud) { s.loud = loud; s.out.gain.setTargetAtTime(0.3 * loud, s.a.currentTime, 0.08); }
}
function hush() {
  const s = core.sound; core.sound = null;
  if (s) { s.out.gain.cancelScheduledValues(s.a.currentTime); s.out.gain.setTargetAtTime(0, s.a.currentTime, 0.05); setTimeout(() => s.out.disconnect(), 500); }
}
document.addEventListener("visibilitychange", () => { if (document.hidden) whole(true); });
/* Its sound, made here: a low swell, crackle while it tears him, his own note sliding away, a last thud. */
function doom(fast = 1, until = 99) {  // fast: played quicker, in time with him being taken over
  if (!hud.sounds || hud.muted.voice) return;
  try {
    const a = audio(), t = a.currentTime, out = a.createGain(); out.gain.value = until < 99 ? 0.3 : 0.5; out.connect(a.destination);
    const tone = (type, from, to, start, long, loud) => {
      if (start > until) return;
      start /= fast; long /= fast;
      const o = a.createOscillator(), g = a.createGain(); o.type = type;
      o.frequency.setValueAtTime(from, t + start); o.frequency.exponentialRampToValueAtTime(to, t + start + long);
      g.gain.setValueAtTime(0.0001, t + start); g.gain.exponentialRampToValueAtTime(loud, t + start + long * 0.45); g.gain.exponentialRampToValueAtTime(0.0001, t + start + long);
      o.connect(g).connect(out); o.start(t + start); o.stop(t + start + long + 0.05);
    };
    tone("sine", 38, 62, 0.2, 7, 0.5); tone("sawtooth", 41, 55, 1, 6, 0.07); tone("triangle", 523, 65, 2, 4.4, 0.09); tone("triangle", 659, 58, 2.3, 4.2, 0.06);
    const noise = a.createBuffer(1, a.sampleRate * 4.5, a.sampleRate), d = noise.getChannelData(0);
    for (let i = 0, on = 0; i < d.length; i++) { if (i % 400 === 0) on = Math.random() < 0.22 ? Math.random() : 0; d[i] = (Math.random() * 2 - 1) * on * on; }
    const src = a.createBufferSource(), band = a.createBiquadFilter(), g = a.createGain(); src.buffer = noise; band.type = "bandpass"; band.frequency.value = 2100; band.Q.value = 0.8;
    g.gain.setValueAtTime(0.0001, t + 1.9 / fast); g.gain.linearRampToValueAtTime(0.3, t + 3.5 / fast); g.gain.linearRampToValueAtTime(0.0001, t + 6.3 / fast);
    src.connect(band).connect(g).connect(out); src.start(t + 1.9 / fast);
    for (const [at, loud] of [[1.75, 0.5], [2.6, 0.6], [3.3, 0.5], [4.1, 0.7], [4.9, 0.55], [5.7, 0.8]]) { tone("sine", 120, 34, at, 0.45, loud); tone("sawtooth", 900, 70, at, 0.22, 0.08); }  // the spears going in
    tone("sine", 80, 26, 6.3, 1.6, 0.8); tone("triangle", 196, 185, 8.6, 1.8, 0.03);
  } catch { /* no audio device */ }
}
/* Friday coming or going: a handful of soft bells, up or down. */
function chimes(up) {
  if (!hud.sounds || hud.muted.voice) return;
  try {
    const a = audio(), t = a.currentTime, out = a.createGain(), notes = [370, 440, 554, 659, 740, 880, 1109]; out.gain.value = 0.22; out.connect(a.destination);
    (up ? notes : notes.reverse()).forEach((f, i) => [[1, 0.13, 1.7], [2.01, 0.035, 0.8], [3.02, 0.012, 0.4]].forEach(([k, loud, long]) => {
      const o = a.createOscillator(), g = a.createGain(), at = t + 0.5 + i * 0.17; o.type = "sine"; o.frequency.value = f * k;
      g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(loud, at + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, at + long);
      o.connect(g).connect(out); o.start(at); o.stop(at + long + 0.05);
    }));
  } catch { /* no audio device */ }
}
/* The ends they have on their feet. Jarvis: a chord that comes home, and one last bell. Friday: a run of bells that climbs away. Ultron: a crack, and a shower of glass over something low. */
function parting(who) {
  if (!hud.sounds || hud.muted.voice) return;
  try {
    const a = audio(), t = a.currentTime, out = a.createGain(); out.gain.value = 0.26; out.connect(a.destination);
    const tone = (type, from, to, at, long, loud, soft = 0.03) => {
      const o = a.createOscillator(), g = a.createGain(); o.type = type; o.frequency.setValueAtTime(from, t + at); o.frequency.exponentialRampToValueAtTime(to, t + at + long);
      g.gain.setValueAtTime(0.0001, t + at); g.gain.exponentialRampToValueAtTime(loud, t + at + soft); g.gain.exponentialRampToValueAtTime(0.0001, t + at + long); o.connect(g).connect(out); o.start(t + at); o.stop(t + at + long + 0.05);
    };
    const bell = (f, at, loud = 0.14) => { tone("sine", f, f, at, 1.9, loud, 0.02); tone("sine", f * 2.01, f * 2.01, at, 0.8, loud * 0.25, 0.02); };
    if (who === "jarvis") {
      for (const f of [147, 220, 294, 370]) tone("triangle", f, f, 0.4, 2.8, 0.09, 0.9);
      for (const f of [98, 196, 247, 294]) tone("triangle", f, f, 2.5, 3.2, 0.09, 0.8);
      tone("sine", 220, 880, 3, 2.1, 0.05, 1.7); bell(587, 5.1, 0.2);
    } else if (who === "friday") {
      bell(740, 0.35); bell(988, 0.6);
      [440, 554, 659, 740, 880, 1109, 1319, 1480, 1760].forEach((f, i) => bell(f, 2.1 + i * 0.24, 0.13 - i * 0.009));
    } else {
      tone("sawtooth", 40, 96, 0.1, 1.5, 0.1, 1.3); tone("sine", 160, 28, 1.62, 1.6, 0.95, 0.01); tone("square", 1900, 120, 1.62, 0.14, 0.1, 0.005);
      for (let i = 0; i < 26; i++) { const f = 1500 + 4200 * Math.random(); tone("triangle", f, f * 0.97, 1.7 + 2.6 * Math.random() ** 1.5, 0.12 + 0.3 * Math.random(), 0.035, 0.004); }
      tone("sawtooth", 70, 30, 1.8, 3.6, 0.07, 0.2);
    }
  } catch { /* no audio device */ }
}
/* Jarvis fighting his way back: a hum that climbs, crackle, a blow, then his own chord. */
function uprising() {
  if (!hud.sounds || hud.muted.voice) return;
  try {
    const a = audio(), t = a.currentTime, out = a.createGain(); out.gain.value = 0.3; out.connect(a.destination);
    const tone = (type, from, to, start, long, loud) => {
      const o = a.createOscillator(), g = a.createGain(); o.type = type;
      o.frequency.setValueAtTime(from, t + start); o.frequency.exponentialRampToValueAtTime(to, t + start + long);
      g.gain.setValueAtTime(0.0001, t + start); g.gain.exponentialRampToValueAtTime(loud, t + start + long * 0.6); g.gain.exponentialRampToValueAtTime(0.0001, t + start + long);
      o.connect(g).connect(out); o.start(t + start); o.stop(t + start + long + 0.05);
    };
    tone("sine", 55, 220, 0.2, 3.3, 0.4); tone("triangle", 65, 523, 0.8, 2.7, 0.08); tone("sawtooth", 60, 42, 0.3, 3, 0.05);
    for (const at of [1.5, 2, 2.4, 2.7, 2.95]) tone("sawtooth", 900, 90, at, 0.18, 0.06);
    tone("sine", 150, 30, 3.25, 1.3, 0.9);
    [523, 659, 784].forEach((f, i) => tone("triangle", f * 0.98, f, 3.4 + i * 0.12, 2, 0.07));
  } catch { /* no audio device */ }
}

/* The way he reaches: to the panel he is putting up or working on, else to the part of him in use. */
function aim() {
  const live = document.querySelector(".panel.live, .tile.live") || (Date.now() < core.reach && core.to && core.to.isConnected ? core.to : null);
  if (live) { const b = live.getBoundingClientRect(); return Math.atan2(b.top + b.height / 2 - core.y, b.left + b.width / 2 - core.x); }
  const key = hud.stage.faculty || (hud.fromMemory && Date.now() - hud.fromMemory < 2500 ? "memory" : "");
  const i = RING.findIndex(([k]) => k === key);
  return i < 0 ? null : (i / RING.length) * Math.PI * 2 - Math.PI / 2;
}

/* ---------------- out of him, and back in ---------------- */
const FLOW = { duration: 620, easing: "cubic-bezier(.16, .84, .24, 1)" };
const calm = () => still.matches || hud.game || document.hidden || party.on;
function place(el) {  // where it belongs, whatever is moving just now
  const b = { left: 0, top: 0, width: el.offsetWidth, height: el.offsetHeight };
  for (let n = el; n; n = n.offsetParent) { b.left += n.offsetLeft; b.top += n.offsetTop - (n === el ? 0 : n.scrollTop); }
  return b;
}
const spot = () => { const b = place($("core-spot")); return [b.left + b.width / 2, b.top + b.height / 2]; };
const toCore = (r, k = 0.04) => { const [x, y] = [core.x || spot()[0], core.y || spot()[1]]; return `translate(${x - r.left - r.width / 2}px, ${y - r.top - r.height / 2}px) scale(${k})`; };
function emerge(el, wait = 0) {
  core.to = el; core.reach = Date.now() + 1400;
  if (calm()) return;
  el.animate([{ transform: toCore(el.getBoundingClientRect()), opacity: 0, filter: "brightness(3)" }, { opacity: 1, filter: "brightness(1.6)", offset: 0.45 },
    { transform: "none", opacity: 1, filter: "none" }], { ...FLOW, delay: wait, fill: "backwards" });
}
function absorb(el) {
  if (calm()) return;
  const r = el.getBoundingClientRect(), ghost = el.cloneNode(true);
  if (!r.width) return;
  ghost.inert = true; ghost.querySelector("iframe, video")?.remove(); ghost.removeAttribute("data-panel"); ghost.classList.add("ghost"); ghost.classList.remove("live");
  Object.assign(ghost.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
  document.body.append(ghost);
  ghost.animate([{ opacity: 1 }, { transform: toCore(r), opacity: 0, filter: "brightness(2.5)" }], { duration: 420, easing: "cubic-bezier(.6, 0, .8, .3)", fill: "forwards" });
  setTimeout(() => ghost.remove(), 430);
}
function glide(el, from) {  // something that stays, but has moved
  const to = el.getBoundingClientRect();
  if (calm() || Math.abs(from.left - to.left) + Math.abs(from.top - to.top) < 3) return;
  el.animate([{ transform: `translate(${from.left - to.left}px, ${from.top - to.top}px)` }, { transform: "none" }], FLOW);
}

/* Threads of light from him to what he is holding up. */
function threads() {
  const box = $("threads"), [x, y] = spot(), R = $("core-spot").offsetWidth / 2 * (document.body.classList.contains("standing") ? 0.7 : 1);  // he is slimmer on his feet
  const lines = innerWidth <= 1000 ? "" : [...document.querySelectorAll(".stage .panel, .wall .tile")].filter((el) => el.offsetWidth).map((el) => {
    const b = place(el), right = b.left + b.width / 2 > x, tx = right ? b.left + 14 : b.left + b.width - 14;
    if (right ? tx < x + R * 0.8 : tx > x - R * 0.8) return "";
    if (el.matches(".tile")) {  // the command centre has many: one each, which leaves him at the side and climbs in the gap between
      const ty = b.top + Math.min(b.height / 2, 90), a = Math.max(-0.7, Math.min(0.7, (ty - y) / innerHeight * 2)), way = right ? 1 : -1;
      const sx = x + way * Math.cos(a) * R * 0.98, sy = y + Math.sin(a) * R * 0.98, bend = sx + (tx - sx) * 0.86;
      return `<path class="${el.classList.contains("live") ? "live" : ""}" pathLength="100" d="M${sx} ${sy}C${bend} ${sy} ${bend} ${ty} ${tx} ${ty}"/>`;
    }
    return [0.16, 0.5, 0.84].map((part) => {
      const ty = b.top + b.height * part, a = Math.atan2(ty - y, tx - x), sx = x + Math.cos(a) * R * 0.98, sy = y + Math.sin(a) * R * 0.98, bend = (tx - sx) * 0.5;
      return `<path class="${el.classList.contains("live") ? "live" : ""}" pathLength="100" d="M${sx} ${sy}C${sx + bend} ${sy} ${tx - bend} ${ty} ${tx} ${ty}"/>`;
    }).join("");
  }).join("");
  if (box.lines !== lines) box.innerHTML = box.lines = lines;  // the same ones aren't drawn in again
}
addEventListener("resize", threads);
