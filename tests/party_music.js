"use strict";
const assert = require("node:assert/strict");
const { Signal, colours, sample, Palette, safe } = require("../jarvis/hud/static/party_music.js");
const { Quality } = require("../jarvis/hud/static/party_light.js");

const loud = { bass: 1, treble: 1, wave: Array(32).fill(99) };
const rest = { bass: 0, treble: 0, wave: Array(32).fill(0) };

// Every frame is a beat, even on a 144 Hz screen. Alternate silence and full-scale
// bass, treble and all 32 bars too, so a beat gate alone could never pass this test.
for (const fps of [10, 24, 60, 144]) {
  const s = new Signal(), hits = [], energy = [];
  let most = 0, total = 0, peak = 0;
  for (let i = 0; i < 20 * fps; i++) {
    const t = i / fps, before = s.glow, last = s.hit;
    s.step(t, 1 / fps, i % 2 ? rest : loud, [t, 1], 1, false, false);
    if (s.hit !== last) { hits.push(i); total++; }
    while (hits[0] <= i - fps) hits.shift();
    most = Math.max(most, hits.length);
    assert.ok(hits.length <= 3);
    energy.push(Math.abs(s.glow - before));
    if (energy.length > fps) energy.shift();
    assert.ok(energy.reduce((sum, v) => sum + v, 0) <= 0.2);  // total light change over every sliding second
    assert.ok(s.glow >= 0 && s.glow < 0.1);
    assert.ok(s.wave.every((v) => v >= 0.25 && v <= 0.44));
    peak = Math.max(peak, s.kick);
  }
  assert.ok(total > 36 && peak > 0.85 && most === 3);  // really dancing, not just switched off
}

// The attack starts at rest, with a rounded top and a fall much longer than its rise.
const s = new Signal();
for (let i = 0; i < 200; i++) s.step(i / 100, 0.01, rest, null, 1, false, false);
const kick = [];
for (let i = 0; i < 120; i++) {
  s.step(2 + i / 100, 0.01, { ...loud, wave: [99, ...Array(31).fill(0)] }, [2, 1], 1, false, false);
  kick.push(s.kick);
}
assert.equal(kick[0], 0);
assert.ok(kick[1] < 0.025 && kick[13] > 0.99 && kick[32] > 0.7 && kick[90] === 0);
assert.ok(s.bars[0] > 0.98 && !s.bars[31] && s.bass > 0.98);
for (let i = 0; i < 200; i++) s.step(4 + i / 60, 1 / 60, loud, null, 0.2, false, false);
assert.ok(s.level <= 0.201 && s.bass <= 0.201);
for (let i = 0; i < 240; i++) s.step(8 + i / 60, 1 / 60, null, null, 1, false, false);
assert.ok(s.bass < 0.001 && s.glow < 0.001 && Math.max(...s.bars) < 0.001);
for (let i = 0; i < 120; i++) s.step(12 + i / 60, 1 / 60, null, null, 1, false, true);
assert.ok(s.kick > 0 && s.kick < 0.35 && Math.max(...s.bars) > 0.3);
const stopped = s.time;
for (let i = 0; i < 60; i++) s.step(14 + i / 60, 1 / 60, loud, [14 + i / 60, 1], 1, true, true);
assert.ok(s.time === stopped && !s.glow && !s.bass && !s.kick && !s.bars.some(Boolean));

// Reject grey, near-black and transparent pixels. Even pure red artwork is softened.
const ignored = [0, 0, 0, 255, 240, 239, 240, 255, 7, 0, 22, 255, 255, 0, 0, 0];
assert.equal(colours(ignored), null);
const opposite = colours([20, 20, 230, 255, 230, 230, 20, 255]);
assert.ok(opposite.every((c) => Math.max(...c) - Math.min(...c) > 35));
const art = { naturalWidth: 300, naturalHeight: 300, classList: { contains: () => false } };
const tile = { canvas: {}, drawImage(...args) { this.rect = args.slice(1); }, getImageData() { return { data: ignored }; } };
assert.equal(sample(art, true, tile), null);
assert.deepEqual(tile.rect, [33, 0, 234, 234, 0, 0, 48, 48]);  // none of the logo below the cover
sample(art, false, tile);
assert.deepEqual(tile.rect, [0, 0, 48, 48]);  // the whole picture when it isn't framed
const red = colours([255, 0, 0, 255]), full = colours([...ignored, 255, 0, 0, 255, 4, 230, 78, 255, 40, 58, 240, 255, 245, 205, 4, 255]);
assert.equal(red.length, 3);
assert.equal(full.length, 4);
const palette = new Palette(red), start = palette.current;
palette.change(full);
const linear = (v) => v < 10.315 ? v / 3294.6 : ((v / 255 + 0.055) / 1.055) ** 2.4;
for (let i = 0; i < 120; i++) {
  const before = palette.current;
  palette.step(1 / 60);
  if (i === 30) assert.notDeepEqual(palette.current, full);
  for (const [j, rgb] of palette.current.entries()) {
    assert.ok(Math.max(...rgb) >= 150);
    const [r, g, b] = rgb.map(linear);
    assert.ok(r / (r + g + b) < 0.8);
    assert.ok(rgb.every((v, k) => Math.abs(v - before[j][k]) < 4));
  }
}
assert.notDeepEqual(start, palette.current);
assert.deepEqual(palette.current, full);
assert.ok(safe([255, 62, 8])[1] > 120);

const quality = new Quality();
for (let i = 0; i < 600; i++) quality.frame(i === 30 ? 0.5 : 1 / 60);
assert.equal(quality.detail, 1);
for (let i = 0; i < 100; i++) quality.frame(1 / 30);
assert.ok(quality.detail < 1 && quality.gap >= 30);
const first = quality.detail;
for (let i = 0; i < 60; i++) quality.frame(0.4);
assert.ok(quality.detail < first && quality.gap > 40);
