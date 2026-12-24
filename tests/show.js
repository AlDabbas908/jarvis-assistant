"use strict";
/* Run the actual HUD event handlers and silent demo with a stand-in page, clock and canvas. No browser or sound. */
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), assert = require("node:assert/strict");
const read = (file) => fs.readFileSync(path.join(__dirname, "../jarvis/hud/static", file), "utf8");
const source = ["markdown", "board", "panels", "home", "sky", "hud", "demo", "show"].map((s) => read(s + ".js")).join("\n");
const secret = "Secret-Papaya";
function page(demo) {
  let now = 0;
  const keys = [], requests = [], timers = [], noop = () => {};
  const elements = {}, ctx = new Proxy({}, { get: () => noop });
  for (const [, id] of read("index.html").matchAll(/ id="([^"]+)"/g)) {
    elements[id] = { hidden: true, textContent: "", value: "", style: {}, dataset: {}, title: "",
      addEventListener: noop, setAttribute: noop, removeAttribute: noop, toggleAttribute: noop, replaceChildren: noop, getContext: () => ctx,
      classList: { toggle: noop, remove: noop, contains: () => false }, closest: () => null, querySelector: () => ({}), getBoundingClientRect: () => ({}) };
  }
  const document = { body: elements.scene, getElementById: (id) => elements[id], querySelector: () => null, querySelectorAll: () => [] };
  const room = vm.createContext({ document, URLSearchParams, location: { search: demo ? "?demo=show" : "" }, innerHeight: 900, innerWidth: 1440, devicePixelRatio: 1,
    getComputedStyle: () => ({ getPropertyValue: () => "#ccc" }), place: () => ({ left: 520, top: 240, width: 400 }),
    addEventListener(name, fn) { if (name === "keydown") keys.push(fn); },
    performance: { now: () => now }, clearInterval: noop, clearTimeout: noop, setTimeout(fn, ms) { if (ms > 1000) timers.push(() => { now += ms; fn(); }); },
    fetch(url) { requests.push(url); return Promise.reject(Error(url)); },
    core: { beats: [] }, RING: [], still: { matches: true }, calm: () => true, Film: { duck: noop }, reel: {}, filming: () => false,
    Easy: { told: noop, wear: noop, typed: noop, suggest: noop, byKeys: () => false, keep: (box, draw) => draw() }, solid: { globe: () => false },
    setPaper: noop, renderLyrics: noop, wakeEvent: noop, Helpers: { set: noop }, Settings: { shown: noop, load: noop }, party: { on: false, sync: noop, cover: noop, caption: noop }, whole: noop, revive: noop, character(who) { room.who = who; } });
  const run = (code) => vm.runInContext(code, room);
  run(source);
  run('renderStage = () => { $("stage").innerHTML = hud.stage.card ? PANEL.card(hud.stage).html : ""; }');
  run('data.log = [{text:"Secret-Papaya"}]; data.lists.events = [{title:"Secret-Papaya"}]; hud.song = {title:"Secret-Papaya"}; sky.map = {vaults:[{name:"Secret-Papaya"}]}; asked.push("Secret-Papaya")');
  for (const id of ["answer", "heard", "today", "quick", "song-title", "leaving-words", "gt-what", "gwx-text", "sky-names", "used"]) elements[id].textContent = secret;
  function clean() {
    assert.ok(!JSON.stringify(elements).includes(secret));
    assert.ok(!run("JSON.stringify([hud,data,sky.map,asked])").includes(secret));
    assert.equal(requests.length, 0);
  }
  return { run, clean, elements, timers, keys, requests, time: () => now, who: () => room.who };
}

async function test() {
  const demo = page(true), { run, elements, timers } = demo;
  const playing = run("runDemo()");
  for (const cue of ["hello", "stand", "board", "orbit", "chart", "friday", "stars", "lit", "violet", "joke"]) {
    assert.equal(run("hud.stage.show.cue"), cue);
    assert.equal(run("hud.sounds"), false);
    assert.ok(elements.answer.textContent);
    if (cue === "stand") assert.equal(run("hud.stage.form"), "figure");
    if (cue === "board" || cue === "orbit") {
      assert.equal(run("hud.stage.card.at"), cue === "board" ? 1 : 2);
      assert.match(elements.stage.innerHTML, /1 biscuit/);
      assert.doesNotMatch(elements.stage.innerHTML, /NaN|undefined/);
    }
    if (cue === "chart") assert.match(elements.stage.innerHTML, /Bakery 12, Launch pad 8, Orbit 1/);
    if (cue === "friday") assert.equal(demo.who(), "friday");
    if (cue === "lit") { assert.match(elements.used.innerHTML, /Open tin/); assert.equal(run("sky.at.size > 2000"), true); }
    if (cue === "violet") assert.equal(run("hud.stage.colour"), "violet");
    demo.clean();
    timers.shift()();
    await Promise.resolve();
  }
  await playing;
  assert.equal(demo.time(), 60000);
  assert.equal(run("hud.stage.show.cue"), "end");
  assert.equal(elements.answer.textContent, "");
  demo.clean();

  const cut = page(true), stopped = cut.run("runDemo()");
  cut.keys.forEach((fn) => fn({ key: "Escape" }));
  cut.timers.shift()();
  await stopped;
  assert.equal(cut.run("hud.stage.show.cue"), "end");
  assert.equal(cut.timers.length, 0);

  const live = page(false);
  // A real map and today's list, both requested before the show, finish after it starts.
  const stale = live.run(`const late = [], normalFetch = fetch;
    fetch = () => new Promise((resolve) => late.push((data) => resolve({json: () => data})));
    Promise.all([loadLists(),loadSky()])`);
  live.run('demoStage({show:{cue:"ready",line:""}})');
  live.run('late[0]({events:[{title:"Secret-Papaya"}]}); late[1]({vaults:[{name:"Secret-Papaya"}]})');
  await stale;
  live.run('fetch = normalFetch');
  live.clean();
  for (const cue of ["ready", "stars", "lit", "end"]) {
    live.run('demoStage({show:{cue:"' + cue + '",line:""}})');
    for (const event of ["song", "heard", "reply", "leaving", "partial"]) live.run('handle({event:"' + event + '", text:"Secret-Papaya", title:"Secret-Papaya", on:true, page:true})');
    await live.run("Promise.all([loadLists(),loadWeather(),loadSky()])");
    live.clean();
  }
}
test().catch((e) => { console.error(e); process.exitCode = 1; });
