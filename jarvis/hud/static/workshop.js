"use strict";
/* The workshop (jarvis/workshop.py): what he designs, as a solid thing of dark glass and light on a plate marked in centimetres, with its
   measures along its sides. It is built up from the plate, as a printer would, and grows or shrinks when a size is changed. Drawn by solid.js. */

const Workshop = (() => {
  const TONES = { hot: [[255, 104, 30], [255, 214, 160]], cool: [[84, 176, 246], [220, 242, 255]], pale: [[222, 204, 172], [255, 250, 240]] }, PLATE = [[78, 112, 190], [170, 200, 255]], CORNER = [-0.58, 0.36];
  const NONE = [0, 0, 0], num = (v) => v >= 99.95 || Math.abs(v - Math.round(v)) < 0.15 ? v.toFixed(0) : String(Math.round(v * 10) / 10);
  let card = null, thing = null, old = null, asked = "", yaw = CORNER[0], pitch = CORNER[1], to = null, spin = true, whirl = false, zoom = 1, wantZoom = 1, apart = 0, push = 0, plate = null, plateFor = 0, marks = null, f = null, since = 0, scan = 0;

  const bytes = (s) => { const b = atob(s), out = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) out[i] = b.charCodeAt(i); return out.buffer; };
  const line = (out, a, b, light, width) => out.push(...a, ...b, 0, 0, 0, light, width, Math.random());
  /* What /api/design sends (workshop_solid.drawing), as one mesh for each part of each piece. */
  function load(paint, d) {
    const pieces = d.pieces.map((p) => {
      const s = new Int16Array(bytes(p.lines)), rows = d.parts.map(() => []), k = 1 / 32000;
      for (let i = 0; i < s.length; i += 11) { const light = s[i + 9] * k; rows[s[i + 10]].push(s[i] * k, s[i + 1] * k, s[i + 2] * k, s[i + 3] * k, s[i + 4] * k, s[i + 5] * k, s[i + 6] * k, s[i + 7] * k, s[i + 8] * k, light, light > 0.5 ? 1.5 : 1, Math.random()); }
      const raw = new Int16Array(bytes(p.points)), points = new Float32Array(raw.length), tri = new Uint32Array(bytes(p.faces)), skins = d.parts.map(() => []);
      for (let i = 0; i < raw.length; i++) points[i] = raw[i] * k;
      for (let i = 0; i < tri.length; i += 4) skins[tri[i + 3]].push(tri[i], tri[i + 1], tri[i + 2]);
      return { apart: p.apart, parts: d.parts.map((part, i) => ({ tone: part.tone, fresh: (card.changed || []).includes(part.name) ? 1 : 0, mesh: rows[i].length ? paint.load(new Float32Array(rows[i])) : null, skin: skins[i].length ? paint.surface(points, new Uint32Array(skins[i])) : null })) };
    });
    return { pieces, size: d.size, unit: d.unit, level: -1.2, glow: 1, from: null };
  }
  const drop = (paint, t) => { if (t) for (const p of t.pieces) for (const q of p.parts) { paint.free(q.mesh); paint.free(q.skin); } };

  /* The plate it stands on, a line every centimetre, and the lines its measures are written along. */
  function ground(unit, size) {
    const out = [], y = -size[1] / 2 / unit, cm = 10 / unit, far = 1.75, n = Math.floor(far / cm), fade = (x, z) => Math.max(0, 1 - Math.hypot(x, z) / far) ** 1.4, step = cm < 0.06 ? 5 : 1;
    for (let i = -n; i <= n; i += 1) if (i % step === 0) for (let j = -12; j < 12; j++) {
      const a = i * cm, b = j / 12 * far, c = (j + 1) / 12 * far, bold = i % (step * 5) === 0 ? 0.62 : 0.26;
      for (const [p, q] of [[[a, y, b], [a, y, c]], [[b, y, a], [c, y, a]]]) { const l = fade((p[0] + q[0]) / 2, (p[2] + q[2]) / 2) * bold; if (l > 0.01) line(out, p, q, l, 1); }
    }
    return out;
  }
  function rulers(unit, size) {  // across the front, up the right side and along the right of the plate
    const [w, h, d] = size.map((v) => v / 2 / unit), y = -h, off = 0.13, out = [], dash = (a, b, tick) => {
      line(out, a, b, 0.8, 1.2);
      for (const p of [a, b]) line(out, p.map((v, i) => v - tick[i]), p.map((v, i) => v + tick[i]), 0.8, 1.2);
    };
    dash([-w, y, d + off], [w, y, d + off], [0, 0, 0.035]); dash([w + off, y, -d], [w + off, y, d], [0.035, 0, 0]); dash([-w - off, y, d], [-w - off, h, d], [0.035, 0, 0]);
    return { lines: out, at: [[0, y, d + off * 1.75], [-w - off * 1.8, 0, d], [w + off * 1.8, y, 0]] };
  }
  const project = (p) => { const v = Solid.times(f.view, p.map((q, i) => (q - f.mid[i]) * f.scale)), near = 4.2 / (4.2 - v[2]); return [(f.centre[0] + v[0] * near * f.reach) / f.dpr, (f.centre[1] - v[1] * near * f.reach) / f.dpr]; };

  async function fetched(c) {
    const mark = `${c.page} ${c.v}`;
    if (asked === mark || c.state === "making") return;
    asked = mark;
    let d = hud.demoDesign;
    if (!d) try { const r = await fetch(`/api/design?n=${encodeURIComponent(c.page)}&v=${Number(c.v)}`); if (r.ok) d = await r.json(); } catch { /* the page finds him again by itself */ }
    if (!d) { if (asked === mark) asked = ""; return; }
    if (asked !== mark || !card || !solid.paint) return;
    const paint = solid.paint, next = load(paint, d), was = thing;
    drop(paint, old); old = null;
    if (was && c.how === "size") { next.from = d.size.map((v, i) => was.size[i] / was.unit / (v / d.unit)); next.k = 0; next.level = 9; drop(paint, was); }  // it stretches to what it is now
    else if (was) { old = was; next.level = -1.2; }
    if (still.matches) { next.level = 9; next.from = null; }
    thing = next; since = 0;
    if (plate) { paint.free(plate.grid); paint.free(plate.marks); }
    const r = rulers(d.unit, d.size); plate = { grid: paint.load(new Float32Array(ground(d.unit, d.size))), marks: paint.load(new Float32Array(r.lines)), at: r.at };
    write();
  }
  function write() { if (marks && marks.isConnected && thing) [...marks.children].forEach((el, i) => { el.textContent = `${num(thing.size[i])} mm`; }); }

  return {
    arrive(c) { card = c; thing = old = null; asked = ""; [yaw, pitch] = CORNER; to = null; spin = true; whirl = false; zoom = wantZoom = 1; apart = push = 0; plate = null; },
    show(c) {
      card = c;
      if (!plate) { const size = [80, 60, 80]; plate = { grid: solid.paint.load(new Float32Array(ground(60, size))), marks: null, at: [] }; }
      fetched(c);
    },
    told(what) {
      const turn = { left: [-0.9, 0], right: [0.9, 0], up: [0, 0.35], down: [0, -0.35] }[what], [y, p] = to || [yaw, pitch], near = (a) => a + Math.round((yaw - a) / (Math.PI * 2)) * Math.PI * 2;
      const look = { front: [0, 0.1], back: [Math.PI, 0.1], side: [Math.PI / 2, 0.1], "from left": [Math.PI / 2, 0.1], "from right": [-Math.PI / 2, 0.1], top: [0, 1.5], bottom: [0, -1.35], corner: CORNER }[what];
      if (what === "stop") { spin = whirl = false; to = null; push = 0; }
      else if (what === "spin") { spin = whirl = true; to = null; }
      else if (what === "bigger" || what === "smaller") this.closer(what === "bigger" ? 1.35 : 1 / 1.35);
      else if (turn) { to = [y + turn[0], Math.max(-1.4, Math.min(1.5, p + turn[1]))]; spin = false; }
      else if (look) { to = [near(look[0]), look[1]]; spin = what === "corner"; if (spin) wantZoom = 1; }
    },
    drag(dx, dy) { to = null; yaw += dx * 0.008; pitch = Math.max(-1.4, Math.min(1.5, pitch + dy * 0.008)); },
    closer(k) { wantZoom = Math.min(3.2, Math.max(0.5, wantZoom * k)); },
    frame(s, all, dt, ease, him) {
      const box = s.place3d(); if (!box) return;
      const [x, y, wide, tall] = box, quick = still.matches;
      zoom = ease(zoom, wantZoom, 6); apart = ease(apart, card.apart ? 1 : 0, 2.6); since += dt;
      if (to) { yaw = ease(yaw, to[0], 5); pitch = ease(pitch, to[1], 5); if (Math.abs(yaw - to[0]) + Math.abs(pitch - to[1]) < 0.002) { yaw = to[0]; pitch = to[1]; to = null; } }
      else if (!s.held && spin && !quick && performance.now() - (s.let || 0) > 2500) yaw += (whirl ? 0.5 : 0.16) * dt;
      const t = thing, open = t ? Math.max(0, ...t.pieces.map((p) => Math.max(...p.apart.map(Math.abs)))) : 0, half = t ? Math.hypot(...t.size) / 2 / t.unit : 1, up = t ? t.pieces.reduce((a, p) => a + p.apart[1], 0) / 2 : 0;
      f = { ...all, grown: 1, deep: true, skin: 1, centre: [(x - wide * 0.09) * all.dpr, (y - tall * 0.015) * all.dpr], reach: Math.min(tall * 0.56, wide * 0.36) * all.dpr, view: Solid.view(yaw, pitch), scale: zoom / (half * 1.04 + open * apart * 0.5), mid: [0, up * apart, 0] };
      const each = [], alight = s.going ? s.grown : Math.min(1, s.grown * 1.6), sizing = t && t.from;
      if (t) {
        if (t.level < 1.6) t.level = quick ? 9 : t.level + dt * 1.15; else t.level = 9;
        if (t.from) { t.k = Math.min(1, t.k + dt / 0.7); if (t.k === 1) t.from = null; }
      }
      const eased = t && t.from ? 1 - (1 - t.k) ** 3 : 1, grow = t && t.from ? t.from.map((v) => v + (1 - v) * eased) : [1, 1, 1];
      const put = (o, glow, level, stretch) => { for (const p of o.pieces) for (const q of p.parts) {
        const [body, bright] = TONES[q.tone] || [core.tones[1], core.tones[2]], fresh = q.fresh ? 1.1 * Math.exp(-Math.max(0, since - 1.4) * 0.9) * (0.6 + 0.4 * Math.sin(since * 7)) : 0;
        each.push({ mesh: q.mesh, skin: q.skin, body, bright, glow: glow * (0.62 + 0.08 * him.voice + fresh), gone: p.apart.map((v) => v * apart), turn: [stretch[0], 0, 0, 0, stretch[1], 0, 0, 0, stretch[2]], level, behind: 0.09 });
      } };
      if (old) { old.glow -= dt / 0.9; if (old.glow <= 0 || quick) { drop(s.paint, old); old = null; } else for (const p of old.pieces) for (const q of p.parts) { const [body, bright] = TONES[q.tone] || [core.tones[1], core.tones[2]]; each.push({ mesh: q.mesh, body, bright, glow: old.glow * 0.4 * alight, gone: p.apart.map((v) => v * apart) }); } }
      if (t) put(t, alight * (card.busy ? 0.72 + 0.14 * Math.sin(all.time * 3) : 1), t.level, grow);
      const [pb, pl] = PLATE;
      each.push({ mesh: plate.grid, body: pb, bright: pl, glow: 0.85 * alight, behind: 0.22 });
      if (plate.marks && !apart) each.push({ mesh: plate.marks, body: core.tones[1], bright: core.tones[2], glow: 0.55 * alight * Math.min(1, Math.max(0, since - 1.2)) * (sizing ? 0.4 : 1), behind: 0.5 });
      if (!t || card.busy) {  // he is at it: a ring of light runs over the plate
        scan += dt; const r = 0.25 + 0.75 * (scan * 0.35 % 1), ring = []; const low = t ? -t.size[1] / 2 / t.unit : -0.5;
        for (let i = 0; i < 48; i++) { const a = i * Math.PI / 24, b = (i + 1) * Math.PI / 24; line(ring, [r * Math.cos(a), low, r * Math.sin(a)], [r * Math.cos(b), low, r * Math.sin(b)], 1, 1.4); }
        s.paint.free(this.ring); this.ring = s.paint.load(new Float32Array(ring)); each.push({ mesh: this.ring, body: core.tones[1], bright: core.tones[2], glow: (1 - (scan * 0.35 % 1)) * alight, behind: 0.3 });
      }
      s.paint.draw(f, each);
      if (!marks || !marks.isConnected) { marks = document.querySelector(".design-marks"); write(); }
      if (!marks || !t) return;
      const l = x - wide / 2, top = y - tall / 2, seen = !apart && since > 1.6 && !s.going && !t.from;
      [...marks.children].forEach((el, i) => { const [px, py] = project(plate.at[i] || NONE); el.style.transform = `translate(${(px - l).toFixed(1)}px, ${(py - top).toFixed(1)}px) translate(-50%, -50%)`; el.style.opacity = seen ? 1 : 0; });
    },
    forget(paint) { drop(paint, thing); drop(paint, old); if (plate) { paint.free(plate.grid); paint.free(plate.marks); } paint.free(this.ring); this.ring = null; thing = old = plate = null; asked = ""; marks = null; },

    /* its panel */
    card(c, turn) {
      const b = (say, name, cls = "") => `<button class="btn${cls}" data-say="${say}">${name}</button>`;
      if (c.state === "failed") return { title: c.title, tool: turn, html: '<p class="empty">It didn\'t come out right, so I haven\'t kept it. Ask for it again, perhaps with a little more on what it is for.</p>' };
      const made = c.state !== "making", unit = { mm: " mm", degrees: "°", count: "" }, small = (n) => esc(n.toLowerCase());
      const rows = !made ? "" : c.sizes.map((s) => `<li><span>${esc(s.name)}</span><button type="button" data-say="make the ${small(s.name)} smaller" aria-label="${esc(s.name)} smaller">${svg('<path d="M6 12h12"/>')}</button><b class="fig">${num(s.value)}${unit[s.unit] ?? ""}</b><button type="button" data-say="make the ${small(s.name)} bigger" aria-label="${esc(s.name)} bigger">${svg('<path d="M12 6v12M6 12h12"/>')}</button></li>`).join("");
      return {
        title: c.title, side: made ? c.pieces > 1 ? `${c.pieces} pieces` : "" : "",
        tool: turn + (made ? (c.back ? b("go back to how it was", "Step back") : "") + (c.pieces > 1 ? b(c.apart ? "put it back together" : "take it apart", c.apart ? "Put it together" : "Take it apart") : "") + b("save it for the printer", c.saved ? "Save again" : "Save for printing", " yes") : ""),
        html: `<div class="solid-hold" tabindex="0" role="group" aria-label="In 3D: the arrow keys turn it, plus and minus zoom"></div><div class="design-marks fig" aria-hidden="true"><span></span><span></span><span></span></div>` +
          `<div class="design-side">${rows ? `<ul>${rows}</ul>` : ""}<p role="status"${c.busy || !made ? ' class="busy"' : ""}>${esc(c.busy || c.state_line || "")}</p></div>`,
        after: (body) => solid.after(body),
      };
    },
  };
})();
solid.scenes.design = Workshop;
