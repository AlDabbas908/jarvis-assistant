"use strict";
/* A visitor's show. Live, the speaker tells us when each line actually starts. Only ?demo=show uses a clock. */

const LEGS = { ready: "Preflight", hello: "Preflight", radio: "Preflight", stand: "Lift-off", board: "Vehicle design", orbit: "Flight path",
  chart: "Payload", friday: "Mission control", audit: "Mission control", stars: "Star map", lit: "Investigation", violet: "Touchdown", joke: "Mission complete" };

/* Closing a panel normally leaves a fading copy of it, and the stars and newspaper fade too. Leave no such frame. */
function clearForShow() {
  showNumber++;
  clearInterval(typer); clearTimeout(sky.gone);
  whole(true); Helpers.set([]);
  if (reel.asked) reel.asked.over = true;
  if (filming()) {
    endWeek(true); reel.box.replaceChildren(); reel.ctx.clearRect(0, 0, reel.ctx.canvas.width, reel.ctx.canvas.height);
    Object.assign(reel, { scenes: null, before: null, ending: 0 });
  }
  setPaper(null); Film.frame = null; if (Replay.video) Replay.leave();
  document.querySelectorAll(".ghost, #paper").forEach((el) => el.remove());
  for (const key of Object.keys(drawn)) delete drawn[key];
  $("stage").replaceChildren(); $("stage").reading = null;
  asked.length = back = 0; $("ask-input").value = "";
  Object.assign(hud, { home: false, user: "", name: "Jarvis", fromMemory: 0, route: "", model: "", lesson: { on: false }, watching: { on: false } });
  Object.assign(data, { log: [], routes: [], guide: null, settings: null, router: null, system: null, weather: null, away: null, wxDay: "",
    lists: { timers: [], pipelines: [], events: null, usage: [], needs: { items: [], sure: false } } });
  document.title = "Jarvis";
  setGame(""); setSong(null); setLeaving({ on: false });
  $("camera-text").textContent = $("camera").classList.contains("live") ? "Camera on" : "Camera off";
  $("mic-text").textContent = $("core-hint").textContent = "";
  $("song-art").removeAttribute("src");
  for (const id of ["song-title", "song-by", "song-album"]) $(id).title = "";
  for (const id of ["glance-wx", "glance-timer", "used"]) $(id).hidden = true;
  for (const id of ["today", "quick", "heard", "answer", "by", "song-title", "song-by", "song-album", "song-at", "song-left",
    "leaving-who", "leaving-words", "gt-left", "gt-what", "gwx-text", "gwx-temp", "used", "sky-names", "sky-lit"]) $(id).textContent = "";
  homeWas.today = homeWas.quick = "";
  $("sky-dust").width = $("sky-dust").height = 1;
  sky.at.clear(); Object.assign(sky, { drawn: "", lit: "", map: null, up: false });
  document.body.classList.remove("starry", "lit");
  core.song = 0; core.beats.length = 0; core.songAt = -Infinity;
}

function showFrame(s) {
  guestFrame(s.show?.guest);
  if (!s.show) {  // a fresh request in the room, never the end of the show itself
    delete document.body.dataset.show;
    $("mission").hidden = $("end-show").hidden = $("sharing").hidden = true;
    if (!DEMO) queueMicrotask(() => { catchUp(true).catch(() => {}); loadWeather(); });
    return s;
  }
  const { cue, line, who } = s.show, sharing = cue === "sharing", end = cue === "end" || sharing;  // both leave the screen to him, with nothing else on it
  document.body.dataset.show = cue;
  if (!hud.stage.show || !!hud.stage.show.guest !== !!s.show.guest || hud.stage.show.guest?.page !== s.show.guest?.page || cue === "ready" || cue === "end") clearForShow();
  $("mission").hidden = $("end-show").hidden = end;
  $("mission-leg").textContent = LEGS[cue] || "";
  $("answer").textContent = line; $("answer").scrollTop = 0;
  character(cue === "friday" ? "friday" : who || "jarvis", false);
  $("sharing").hidden = !sharing || !!s.show.guest;
  if (sharing) $("sharing").querySelector("ul").replaceChildren(...(s.show.still || []).map((what) => Object.assign(document.createElement("li"), { textContent: what })));
  if (cue === "end") { hud.voice = false; setState("idle"); }
  renderMic();
  const frame = { ...s };
  if (cue === "board" || cue === "orbit") frame.card = biscuitBoard(cue === "orbit" ? 2 : 1);
  if (["chart", "friday", "audit"].includes(cue)) frame.card = { kind: "note", title: "Biscuits aboard", text:
    "```chart\nbar\nBakery: 12\nLaunch pad: 8\nOrbit: 1\n```\n" + (cue === "chart" ? "" : "**Missing in transit**   11 biscuits") };
  if (["stars", "lit", "violet"].includes(cue)) {
    const names = ["Hangar", "Observatory", "Galley", "Craters", "Bakery", "Outpost", "Rockets", "Lunar café"];
    if (!["stars", "lit", "violet"].includes(hud.stage.show?.cue) || !sky.map) {
      sky.map = demoSky();  // deterministic, made-up stars; no library, even on a live page
      sky.map.vaults.forEach((v, i) => { v.name = names[i]; });
    }
    const clues = ["Missing key", "Open tin", "Trail of crumbs"].map((name, i) => {
      const v = sky.map.vaults[i * 2];
      return { id: v.stars[32][0], name, vault: v.name };
    });
    frame.sky = { used: cue === "lit" ? clues : [] };
  }
  if (frame.card) { frame.panels = ["card"]; frame.card_count = 1; }
  return frame;
}
$("end-show").addEventListener("click", () => say("stop"));
$("sharing").querySelector("button").addEventListener("click", () => say("I've stopped sharing my screen"));

/* Two strokes of the whiteboard. The rocket stays where it is when he plots the approach over it. */
function biscuitBoard(at) {
  const marks = [], steps = [["moon", "hull", "engine", "biscuit"], ["orbit", "tea"]];
  const line = (part, ink, pts, w = 4, t = "line") => marks.push({ part, ink, pts, w, t });
  const ring = (x, y, rx, ry = rx, a = 0, b = 2 * Math.PI) => Array.from({ length: 65 }, (_, i) => {
    const u = a + (b - a) * i / 64;
    return [x + rx * Math.cos(u), y + ry * Math.sin(u)];
  });
  const label = (part, x, y, s) => marks.push({ t: "text", ink: "plain", part, x, y, s, at: "middle", size: 27 });
  line("moon", "other", ring(665, 218, 106), 3, "area");
  for (const [x, y, r] of [[619, 194, 28], [685, 154, 12], [697, 253, 36], [631, 268, 10]]) line("moon", "other", ring(x, y, r), 2);
  label("moon", 665, 218, "Moon");
  line("hull", "demand", [[101, 371], [101, 291], [108, 246], [128, 205], [157, 170], [186, 205], [206, 246], [213, 291], [213, 371], [101, 371]]);
  for (const side of [-1, 1]) line("hull", "demand", [[157 + side * 56, 303], [157 + side * 104, 351], [157 + side * 104, 404], [157 + side * 56, 369]]);
  line("engine", "plain", [[132, 371], [120, 400], [194, 400], [182, 371]]);
  line("engine", "supply", [[131, 415], [139, 451], [146, 440], [157, 486], [174, 451], [183, 415]], 3, "area");
  line("biscuit", "point", ring(157, 276, 37), 3, "area");
  for (const [x, y] of [[141, 266], [172, 260], [158, 281], [175, 291], [141, 293]]) marks.push({ part: "biscuit", t: "dot", ink: "point", x, y, r: 5 });
  line("biscuit", "point", [[211, 268], [279, 224], [440, 224]], 2);
  label("biscuit", 358, 201, "1 biscuit");
  line("orbit", "good", [[157, 144], [182, 102], [233, 68], [310, 48], [420, 38], ...ring(579, 219, 306, 181, -Math.PI / 2, 1.46)], 4, "arrow");
  line("tea", "point", ring(620, 422, 71, 11), 3);
  line("tea", "point", [[549, 422], [558, 479], [580, 499], [660, 499], [682, 479], [691, 422]]);
  line("tea", "point", ring(692, 452, 34, 18, -1.58, 1.82));
  line("tea", "point", [[511, 507], [728, 507]]);
  label("tea", 817, 464, "Tea");
  return { title: "Biscuit One · Flight plan", text: "", kind: "board", key: "biscuit", scene: { w: 950, h: 550, marks }, steps, at };
}

function finishDemoShow() {
  demoStage({ show: { cue: "end", line: "" }, colour: "gold", form: "sphere", card: null });
}
async function demoShow() {
  hud.sounds = false;
  const start = performance.now();
  setState("speaking");
  for (const [cue, end, line] of [
    ["hello", 7, "Hello, Omar. I'm Jarvis. Your friend has given me one minute to land a biscuit on the Moon."],
    ["stand", 12, "First, I'll stand up. A mission of this importance calls for trousers."],
    ["board", 18, "On the whiteboard, a rocket. One engine, two fins, and a chocolate biscuit in the nose."],
    ["orbit", 24, "Here's the flight path. Round the Moon once, then straight into a waiting cup of tea."],
    ["chart", 30, "Our figures so far. Twelve biscuits at the bakery, eight on the launch pad, one in orbit."],
    ["friday", 36, "Friday here. I've checked the numbers. Somebody in mission control has crumbs on his shirt."],
    ["stars", 42, "I can turn notes into a sky of stars. Every single one of these is invented."],
    ["lit", 49, "Ask me what went wrong, and the clues light up. A missing key, an open tin, and a trail of crumbs."],
    ["violet", 55, "Violet for the landing. And there we are. The very first café on the Moon."],
    ["joke", 60, "My review? Excellent tea, a spectacular view, and absolutely no atmosphere."],
  ]) {
    demoStage({ show: { cue, line }, form: cue === "hello" ? "sphere" : "figure", colour: end >= 55 ? "violet" : "gold", card: null });
    await later(Math.max(0, start + end * 1000 - performance.now()));
    if (hud.stage.show?.cue !== cue) return;
  }
  finishDemoShow();
}
