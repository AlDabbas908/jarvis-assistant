"use strict";
/* The two silent demo scenes, live event handlers and their actual HTML, with a stand-in DOM and clock. */
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm"), path = require("node:path");
const read = (file) => fs.readFileSync(path.join(__dirname, "../jarvis/hud/static", file), "utf8");
const source = ["panels", "match", "hud", "demo"].map((file) => read(file + ".js")).join("\n");
const noop = () => {};
function element() {
  const classes = new Set(), children = {};
  return { hidden: true, textContent: "", value: "", style: { setProperty(key, value) { this[key] = value; } }, dataset: {},
    classList: { toggle: (key, yes) => yes ? classes.add(key) : classes.delete(key), contains: (key) => classes.has(key), remove: (key) => classes.delete(key) },
    querySelector: (name) => children[name] ||= element(), addEventListener(key, fn) { this[key] = fn; }, setAttribute: noop, toggleAttribute: noop,
    getBoundingClientRect: () => ({}), getContext: () => ({}) };
}

async function demo(scene) {
  const ids = Object.fromEntries([...read("index.html").matchAll(/ id="([^"]+)"/g)].map((m) => [m[1], element()]));
  const timers = [], document = { body: element(), getElementById: (id) => ids[id], querySelector: () => null, querySelectorAll: () => [] };
  const page = vm.createContext({ document, URLSearchParams, location: { search: "?demo=" + scene }, core: { host: "jarvis" }, addEventListener: noop,
    clearInterval: noop, clearTimeout: noop, setTimeout: (fn, ms) => timers.push({ fn, ms }), performance: { now: () => 0 }, still: { matches: false },
    party: { on: false, sync: noop }, House: { told: noop }, Fireworks: { told: noop, begin: noop }, Guard: { told: noop }, Easy: { suggest: noop, told: noop }, Insides: { told: noop }, Settings: { shown: noop }, Centre: { only: (s) => s, lay: noop, tick: noop, has: () => false }, Council: { told: noop }, renderSky: noop, renderLyrics: noop, interpreting: () => false, setBetween: noop, setPaper: noop, revive: noop, RING: [] });
  const run = (code) => vm.runInContext(code, page);
  run(source);
  run("tick = gotWeather = drawPanel = renderStage = renderMic = setMuted = coreButton = () => {}");
  await run("runDemo()");
  assert.equal(run("hud.sounds"), false);
  assert.equal(run("hud.stage.form"), scene === "match" ? "sphere" : "figure");
  const home = ids["match-home"], away = ids["match-away"], clock = ids["match-time"];
  assert.equal(ids.match.hidden, false);
  assert.equal(home.querySelector("strong").textContent, "1");
  assert.equal(away.querySelector("strong").textContent, "1");
  assert.equal(home.classList.contains("goal"), false);
  assert.equal(clock.textContent, "67′");
  assert.equal(timers.length, 1);
  assert.ok(timers[0].ms > 2500 && timers[0].ms < 8000);
  timers[0].fn();
  assert.equal(home.querySelector("strong").textContent, "2");
  assert.match(home.querySelector("p").textContent, /Venn 68′/);
  assert.equal(home.classList.contains("goal"), true);
  assert.equal(away.classList.contains("goal"), false);
  ids.match.animationend({ animationName: "match-warm", target: home });
  assert.equal(home.classList.contains("goal"), false);
  timers[0].fn();
  assert.equal(home.classList.contains("goal"), false);
  for (const quiet of ["party.on = true", "still.matches = true", 'hud.game = "Playing"']) {
    run('setMatch({teams:[{score:1,scorers:[]},{score:1,scorers:[]}]}); ' + quiet);
    timers[0].fn();
    run('party.on = still.matches = false; hud.game = ""');
    assert.equal(home.classList.contains("goal"), false);
  }
  assert.equal(run("matchColour('000011')"), "var(--theme)");
  assert.equal(run("matchColour('ffeeaa')"), "#ffeeaa");
  assert.equal(run("matchColour('url(bad)')"), "var(--theme)");
  run('handle({event:"match", phase:"live", clock:"70′", teams:[{name:"<b>Team</b>", score:2, scorers:["<script>"]},{name:"Next", score:2, scorers:[]}]})');
  assert.equal(home.querySelector("bdi").textContent, "<b>Team</b>");
  assert.equal(home.querySelector("p").textContent, "<script>");
  assert.equal(home.innerHTML, undefined);
  run('handle({event:"match"})');
  assert.ok(ids.match.hidden && !clock.textContent && !home.querySelector("p").textContent && !away.querySelector("bdi").textContent);
  timers[0].fn();
  assert.equal(home.classList.contains("goal"), false);  // a fresh page seeing a score that's already there
}
Promise.all([demo("match"), demo("match-standing")]).catch((e) => { console.error(e); process.exitCode = 1; });
