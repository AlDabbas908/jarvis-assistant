"use strict";
/* What makes each part of him light up once he is taken apart (jarvis/hud/static/insides.js), with a stand-in page, clock and graphics card. */
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), assert = require("node:assert/strict");
const read = (n) => fs.readFileSync(path.join(process.argv[2], n), "utf8");

function page(more = {}) {
  const gl = new Proxy({}, { get: (_, k) => k.startsWith("get") ? () => 1 : k === "isContextLost" ? () => false : () => ({}) }), classes = new Set();
  const el = () => { const kids = []; return { style: {}, classList: { toggle() {}, add() {}, remove() {} }, children: kids, get firstChild() { return kids[0]; }, get lastChild() { return kids.at(-1); }, setAttribute() {}, addEventListener() {}, getContext: () => gl, width: 1, height: 1,
    set innerHTML(html) { kids.length = 0; if (html) { const svg = el(); svg.children.push(...Array.from({ length: 8 }, el)); kids.push(svg, ...Array.from({ length: 8 }, () => { const b = el(); b.children.push(el(), el()); return b; })); } } }; };
  const parts = { insides: el(), "insides-names": el() };
  const him = { room: null, page: null };
  const room = vm.createContext({ console, Math, $: (id) => parts[id], innerWidth: 1600, innerHeight: 900, devicePixelRatio: 1, WALL: false, DEMO: false, MAC: false, Solid: { SHAPES: new Proxy({}, { get: () => (_, add) => add([0, 0, 0], [1, 0, 0], [0, 0, 1], 1, 1) }) }, COOL: [1, 2, 3], COLD: [[1, 1, 1], [2, 2, 2], [3, 3, 3]],
    document: { documentElement: { dataset: {} }, body: { classList: { contains: (c) => classes.has(c), toggle: (c, on) => on ? classes.add(c) : classes.delete(c), remove: (c) => classes.delete(c) } }, querySelector: () => ({ getBoundingClientRect: () => ({ width: 1500, top: 700 }) }) },
    hud: { state: "standby", stage: { opened: { part: "", notes: null }, task: null, view: null, card: null }, muted: {}, mic: { mode: "wake" }, name: "Jarvis", thinkingSince: 0, lastLoud: 0 },
    core: { x: 800, y: 400, r: 200, host: "jarvis", turns: Array(12).fill(0), tones: [[1, 1, 1], [2, 2, 2], [3, 3, 3]] }, party: { on: false }, Council: {}, still: { matches: false }, inFilm: () => false, solid: { globe: () => false }, Place: { up: () => false },
    threads() {}, say() {}, here: () => "Jarvis", by: (m) => m, micMode: () => room.hud.mic.mode, ramp: (t, a, b) => { const x = Math.min(1, Math.max(0, (t - a) / (b - a))); return x * x * (3 - 2 * x); }, ...more });
  vm.runInContext(["holo.js", "insides.js"].map(read).join("\n").replace(/^"use strict";/gm, "") + ";globalThis.Insides = Insides;", room);
  const I = room.Insides, voice = { aloud: false }; let now = 1000;
  const run = (seconds) => { for (let i = 0; i < seconds * 60; i++) { now += 1000 / 60; I.frame(now, 1 / 60, { voice: 0.5, ear: 0.5, aloud: voice.aloud, hears: 0, breath: 0, kick: 0, wave: new Float32Array(32), lean: [0, 0], scale: 1 }); } };
  const lit = () => [...I.PARTS].map((p) => p.key).filter((k) => I.energy[k] > 0.4);
  return { room, I, run, lit, voice, classes, tell: (event, d = {}) => { if (event === "state") room.hud.state = d.state; if (event === "stage") Object.assign(room.hud.stage, d); I.told({ event, ...d }); } };
}

const p = page(), { I, room } = p;
p.run(4);
assert.ok(I.open === 1 && p.classes.has("opened"));
p.run(20);
assert.deepEqual(p.lit(), [], "nothing goes on, so nothing lights up");

/* One request, as main.py tells of it. */
room.hud.mic.mode = "open"; p.tell("state", { state: "listening" }); p.run(1);
assert.deepEqual(p.lit(), ["ears"]);
room.hud.mic.mode = "off"; p.tell("state", { state: "transcribing" }); p.run(1);
assert.ok(p.lit().includes("words"));
p.tell("heard", { text: "What do my notes say about enzymes?" }); p.tell("state", { state: "routing" }); p.run(2);
assert.deepEqual(p.lit(), ["judgement"]);
assert.match(I.said.words, /enzymes/);
p.tell("route", { model: "claude-opus-5-6" }); p.tell("state", { state: "thinking" }); p.run(3);
assert.deepEqual(p.lit(), ["mind"]);
assert.match(I.said.judgement, /Claude Opus/);
p.tell("stage", { opened: { part: "", notes: "look" } }); p.run(1);
assert.ok(p.lit().includes("memory"));
p.tell("stage", { opened: { part: "", notes: ["Enzymes"] } }); p.run(3);
assert.ok(!p.lit().includes("memory") && I.said.memory.includes("Enzymes"));
const step = { label: "Remind you at 7 PM", tool: "reminder", state: "doing" };
p.tell("stage", { task: { state: "working", started: 1, steps: [step] } }); p.run(2);
assert.deepEqual(p.lit(), ["hands"]);
assert.equal(I.said.hands, step.label);
p.tell("stage", { task: { state: "working", started: 1, steps: [{ label: "Press Save", tool: "use_screen", state: "doing" }] }, view: { n: 1, window: "Word" } }); p.run(2);
assert.ok(p.lit().includes("eyes") && I.said.eyes === "Looking at Word");
p.tell("stage", { task: null }); p.tell("reply", { model: "Claude Opus", seconds: 4 }); p.tell("state", { state: "speaking" }); p.voice.aloud = true; p.run(2.5);
assert.deepEqual(p.lit(), ["voice"]);
p.voice.aloud = false; p.tell("state", { state: "standby" }); p.run(3);
assert.deepEqual(p.lit(), []);
p.run(60);
assert.deepEqual(Object.keys(I.said), [], "later the parts say what they are for again");

/* Something he knew himself never reaches his mind. */
p.tell("heard", { text: "What time is it?" }); p.tell("reply", { model: "instant" }); p.run(1.2);
assert.ok(p.lit().includes("judgement") && !p.lit().includes("mind"));
p.run(3); p.tell("reply", { model: "cache" }); let seen = false; for (let i = 0; i < 30; i++) { p.run(0.1); seen ||= p.lit().includes("memory"); }
assert.ok(seen);

/* Asked about one part, only that one is lit, whatever else goes on. */
p.tell("stage", { opened: { part: "eyes", notes: null } }); p.run(2);
assert.deepEqual(p.lit(), ["eyes"]);

/* Put back, he gives his memory back. Whatever needs the window has it, and he opens again after it. */
p.tell("stage", { opened: null }); p.run(3);
assert.ok(I.open === 0 && I.became === 0 && I.canvas.width === 1 && !p.classes.has("opened"));
p.tell("stage", { opened: { part: "", notes: null } }); p.run(4); room.hud.game = "a game"; p.run(1);
assert.equal(I.open, 0);
room.hud.game = ""; p.run(4);
assert.equal(I.open, 1);

/* Without movement he is open at once, and nothing turns. */
const calm = page({ still: { matches: true } }); calm.run(0.05);
const angles = [...calm.I.angles]; calm.run(1);
assert.ok(calm.I.open === 1 && calm.I.angles.every((a, i) => a === angles[i]));

console.log(JSON.stringify(I.PARTS.map((x) => x.key)));
