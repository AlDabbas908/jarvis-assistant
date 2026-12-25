"use strict";
/* Whether a name stays on its thing while the camera moves, with a drawn world and a camera over it (jarvis/hud/static/phone/track.js). */
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), assert = require("node:assert/strict");
let seed = 7;
const chance = () => (seed = (seed * 48271) % 2147483647) / 2147483647, maths = Object.create(Math, { random: { value: chance } });
for (const k of Object.getOwnPropertyNames(Math)) if (k !== "random") Object.defineProperty(maths, k, { value: Math[k] });
const room = vm.createContext({ Math: maths });
vm.runInContext(fs.readFileSync(path.join(__dirname, "../jarvis/hud/static/phone/track.js"), "utf8") + ";globalThis.Track = Track;", room);

const W = 176, H = 280;
function world() {  // boxes of every grey, with soft edges
  const boxes = Array.from({ length: 420 }, () => [chance() * 900 - 300, chance() * 1100 - 300, 8 + chance() * 45, 8 + chance() * 45, chance() * 255]);
  const w = 900, h = 1100, g = new Float32Array(w * h).fill(120);
  for (const [x, y, a, b, c] of boxes) for (let j = Math.max(0, y + 300 | 0); j < Math.min(h, y + 300 + b); j++) for (let i = Math.max(0, x + 300 | 0); i < Math.min(w, x + 300 + a); i++) g[j * w + i] = c;
  return (x, y) => { const X = Math.max(0, Math.min(w - 2, x + 300)), Y = Math.max(0, Math.min(h - 2, y + 300)), i = (Y | 0) * w + (X | 0), a = X % 1, b = Y % 1;
    return (g[i] * (1 - a) + g[i + 1] * a) * (1 - b) + (g[i + w] * (1 - a) + g[i + w + 1] * a) * b; };
}
/* What a camera sees that has moved by (x, y), turned by t and come closer by k. noise: as in a dim room. */
function shot(of, { x = 0, y = 0, t = 0, k = 1, noise = 4, light = 1 }) {
  const g = new Float32Array(W * H), c = Math.cos(t) / k, s = Math.sin(t) / k;
  for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) { const u = i - W / 2, v = j - H / 2; g[j * W + i] = light * of(c * u - s * v + W / 2 + x, s * u + c * v + H / 2 + y) + (chance() - 0.5) * noise; }
  return g;
}
const sees = ({ x = 0, y = 0, t = 0, k = 1 }, [X, Y]) => { const u = X - W / 2 - x, v = Y - H / 2 - y, c = Math.cos(t) * k, s = Math.sin(t) * k; return [c * u + s * v + W / 2, -s * u + c * v + H / 2]; };

const of = world(), spots = [[60, 90], [120, 200], [88, 140]];
function go(way, steps = 60) {
  const track = new room.Track(); let worst = 0;
  track.step(shot(of, way(0)), W, H, 1 / 30);
  const homes = spots.map((p) => track.home(sees(way(0), p))), gen = track.gen;
  for (let n = 1; n <= steps; n++) {
    track.step(shot(of, way(n / steps)), W, H, 1 / 30);
    if (track.gen !== gen) return { lost: n, track };
    spots.forEach((p, i) => { const a = track.where(homes[i]), b = sees(way(n / steps), p); worst = Math.max(worst, Math.hypot(a[0] - b[0], a[1] - b[1])); });
  }
  return { worst, track };
}
const trials = {
  "a slow move": go((n) => ({ x: 40 * n, y: -25 * n })), "a shaking hand": go((n) => ({ x: 3 * Math.sin(n * 40), y: 2 * Math.cos(n * 31) })), "coming closer": go((n) => ({ k: 1 + 0.6 * n })),
  "turning": go((n) => ({ t: 0.6 * n })), "there and back": go((n) => ({ x: 70 * Math.sin(n * Math.PI), t: 0.2 * n }), 90), "the light going down": go((n) => ({ x: 20 * n, light: 1 - 0.3 * n })),
};
for (const [what, { worst, lost }] of Object.entries(trials)) assert.ok(!lost && worst < W * 0.03, `${what}: ${lost ? `lost at ${lost}` : `${worst.toFixed(1)} off`}`);
assert.ok(go((n) => ({ x: n * 5 })).track.speed < 0.12);                       // nearly still
assert.ok(go((n) => ({ x: n * 150 })).track.speed > 0.12);                     // on its way somewhere
{ const { seen, larger } = trials["coming closer"].track.since([1, 0, 0, 0]); assert.ok(seen < 0.6 && larger > 1.5 && larger < 1.7, `${seen} ${larger}`); }

const track = new room.Track(), other = world();
track.step(shot(of, {}), W, H, 0.03);
const gen = track.gen;
track.step(shot(other, {}), W, H, 0.03);
assert.notEqual(track.gen, gen);                                                // something else is there: it begins again

const bare = new room.Track(), wall = () => 90;                                 // a bare wall can be looked at too
for (let n = 0; n < 5; n++) bare.step(shot(wall, {}), W, H, 0.03);
assert.equal(bare.speed, 0); const once = bare.gen;
bare.step(shot(of, {}), W, H, 0.03);
assert.notEqual(bare.gen, once); assert.ok(bare.pts.length > 20);

console.log(Object.entries(trials).map(([k, v]) => `${k} ${v.worst?.toFixed(1)}`).join(", "));
