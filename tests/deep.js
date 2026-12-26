"use strict";
/* How often the space behind him is drawn, and when it isn't, with a stand-in page, clock and graphics card (jarvis/hud/static/deep.js). */
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), assert = require("node:assert/strict");
const source = fs.readFileSync(path.join(__dirname, "../jarvis/hud/static/deep.js"), "utf8");

function page(more = {}) {
  let drawn = 0;
  const gl = new Proxy({}, { get: (_, k) => k === "drawArraysInstanced" ? () => { drawn++; } : k.startsWith("get") ? () => 1 : k === "isContextLost" ? () => false : () => ({}) });
  const canvas = { width: 1, height: 1, hidden: true, addEventListener() {}, getContext: () => gl };
  const body = { classList: { contains: () => false } }, white = [[1, 1, 1], [2, 2, 2], [3, 3, 3]];
  const room = vm.createContext({ document: { body, getElementById: () => canvas, querySelector: () => null, querySelectorAll: () => [] }, console,
    getComputedStyle: () => ({ getPropertyValue: () => " #04060b" }), innerWidth: 2560, innerHeight: 1440, devicePixelRatio: 2, DEMO: false, Wall: { plain: false },
    hud: { game: "", state: "standby", stage: { colour: "gold", space: true } }, core: { x: 1280, y: 600, host: "jarvis", chill: 0, dim: 1 }, party: { on: false }, still: { matches: false },
    inFilm: () => false, Place: { flying: () => false }, lyricsUp: () => false, TONES: { gold: white, friday: white }, COOL: [1, 2, 3], ...more });
  vm.runInContext(source + ";globalThis.Deep = Deep;", room);
  let now = 1000;
  const run = (seconds, s = {}) => { const from = drawn; for (let i = 0; i < seconds * 60; i++) { now += 1000 / 60; room.Deep.step(now, 1 / 60, { loud: 0, inward: false, busy: false, kick: 0, moving: false, ...s }); } return (drawn - from) / seconds; };
  return { room, canvas, run };
}

{ const flown = page({ Place: { flying: () => true } }); assert.equal(flown.run(4), 0, "not behind a world that is flown through"); }
const him = page();
him.run(8);
const quiet = him.run(20), working = him.run(5, { busy: true });
assert.ok(quiet > 8 && quiet < 18, `quiet: ${quiet} a second`);  // a shooting star may be among them
assert.ok(working > 25 && working < 35, `working: ${working} a second`);
assert.ok(him.canvas.width * him.canvas.height < 2.2e6);  // however large the screen
const pixels = him.canvas.width;
him.room.hud.game = "a game";
assert.equal(him.run(2), 0);
assert.ok(him.canvas.hidden && him.canvas.width === 1);  // and it has given its memory back
him.room.hud.game = "";
assert.ok(him.run(4) > 5 && him.canvas.width === pixels);
him.room.hud.stage.space = false;
him.run(5);
assert.ok(him.canvas.hidden);
for (const more of [{ still: { matches: true } }, { Wall: { plain: true } }]) {  // someone who wants no movement, or no graphics card: one picture
  const one = page(more);
  assert.equal(one.run(10) * 10, 1);
  one.room.core.x = 700;
  assert.equal(one.run(10) * 10, 1);
}
