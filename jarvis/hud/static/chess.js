"use strict";
/* The chess board (jarvis/chess.py): "Ultron, play me at chess". The user's pieces are gold, and the other side has the colour of whoever
   plays it. A click on a piece shows where it can go, and a click there says the move, just as speaking would. Drawn by solid.js. */

const ChessBoard = (() => {
  const S = 0.25, GOLD = [[255, 158, 38], [255, 232, 178]], FLOOR = [[62, 92, 190], [150, 184, 255]], RED = [[255, 70, 50], [255, 190, 170]];
  const THEIRS = { ultron: [[66, 132, 255], [196, 222, 255]], friday: [[255, 86, 140], [255, 214, 228]], edith: [[60, 214, 124], [206, 255, 224]], jarvis: [[150, 178, 206], [236, 246, 255]] };
  const SPEED = 1 / 0.55, REST = 0.86;  // how long a move takes, and how far from above it is seen
  const file = (q) => q.charCodeAt(0) - 97, rank = (q) => +q[1] - 1, spot = (q) => [(file(q) - 3.5) * S, 0, (3.5 - rank(q)) * S], called = (i) => "abcdefgh"[i % 8] + ((i >> 3) + 1);

  /* turned pieces are [height, width] from the foot up */
  const FOOT = [[0, 0.08], [0.018, 0.083], [0.03, 0.068], [0.044, 0.05]], turned = (p) => ({ k: "lathe", a: 1, at: [0, 0, 0], smooth: false, p: [...FOOT, ...p] });
  const SHAPES = {
    P: [turned([[0.08, 0.032], [0.15, 0.023], [0.168, 0.023], [0.175, 0.046], [0.186, 0.024]]), { k: "ball", at: [0, 0.218, 0], size: [0.042, 0.042, 0.042] }],
    R: [turned([[0.09, 0.04], [0.2, 0.036], [0.216, 0.058], [0.27, 0.058]]), { k: "box", at: [0, 0.283, 0.049], size: [0.032, 0.028, 0.018], turn: [0, 0, 0], repeat: { n: 6, around: 1 } }],
    B: [turned([[0.09, 0.034], [0.19, 0.023], [0.2, 0.052], [0.21, 0.03], [0.24, 0.047], [0.275, 0.046], [0.315, 0.024], [0.335, 0.006]]), { k: "ball", at: [0, 0.349, 0], size: [0.013, 0.013, 0.013] }, { k: "line", p: [[0.012, 0.325, 0.03], [0.03, 0.268, 0.04]] }],
    Q: [turned([[0.1, 0.036], [0.25, 0.025], [0.262, 0.056], [0.274, 0.034], [0.345, 0.058]]), { k: "ball", at: [0, 0.36, 0.055], size: [0.012, 0.012, 0.012], repeat: { n: 8, around: 1 } }, { k: "ball", at: [0, 0.37, 0], size: [0.022, 0.026, 0.022] }],
    K: [turned([[0.1, 0.038], [0.27, 0.027], [0.282, 0.058], [0.294, 0.036], [0.37, 0.054], [0.392, 0.012]]), { k: "box", at: [0, 0.432, 0], size: [0.016, 0.076, 0.016], turn: [0, 0, 0] }, { k: "box", at: [0, 0.438, 0], size: [0.056, 0.016, 0.016], turn: [0, 0, 0] }],
    /* a horse's head, looking up the board: across and up */
    N: [turned([[0.07, 0.052], [0.09, 0.05]]), { k: "plate", a: 0, at: [0, 0, 0], thick: 0.05, p: [[0.09, 0.052], [0.15, 0.05], [0.21, 0.036], [0.265, 0.018], [0.3, -0.004], [0.322, -0.002], [0.306, -0.024], [0.29, -0.046], [0.25, -0.082], [0.226, -0.094], [0.206, -0.084], [0.212, -0.058], [0.196, -0.026], [0.15, -0.042], [0.09, -0.052]] },
      { k: "line", p: [[0.026, 0.272, -0.034], [0.026, 0.262, -0.046]] }, { k: "line", p: [[-0.026, 0.272, -0.034], [-0.026, 0.262, -0.046]] }],
  };
  const TALL = { P: 0.26, R: 0.3, B: 0.36, Q: 0.39, K: 0.46, N: 0.32 };
  const line = (out, a, b, light, width) => out.push(...a, ...b, 0, 0, 0, light, width, Math.random());
  function floor() {
    const out = [], y = -0.002;
    for (let i = 0; i <= 8; i++) for (let k = 0; k < 8; k++) { const a = -1 + i * S, b = -1 + k * S, edge = i % 8 ? 0.42 : 1; line(out, [a, y, b], [a, y, b + S], edge, i % 8 ? 1 : 1.7); line(out, [b, y, a], [b + S, y, a], edge, i % 8 ? 1 : 1.7); }
    for (const e of [1.035, 1.05]) for (const [a, b] of [[[-e, -e], [e, -e]], [[e, -e], [e, e]], [[e, e], [-e, e]], [[-e, e], [-e, -e]]]) for (let k = 0; k < 8; k++) { const at = (t) => [a[0] + (b[0] - a[0]) * t, y, a[1] + (b[1] - a[1]) * t]; line(out, at(k / 8), at((k + 1) / 8), 0.45, 1.1); }
    for (let i = 0; i < 64; i++) if ((i % 8 + (i >> 3)) % 2 === 0) { const [x, , z] = spot(called(i)); for (let k = 1; k < 12; k++) { const d = -S / 2 + k * S / 12; line(out, [x - S / 2, y, z + d], [x + S / 2, y, z + d], 0.2, 2.2); } }  // the dark ones
    return out;
  }
  function tile() {  // a square lit up
    const out = [], h = S / 2 - 0.008;
    for (const [a, b] of [[[-h, -h], [h, -h]], [[h, -h], [h, h]], [[h, h], [-h, h]], [[-h, h], [-h, -h]]]) line(out, [a[0], 0, a[1]], [b[0], 0, b[1]], 1, 2);
    for (let k = 1; k < 12; k++) { const d = -h + k * h / 6; line(out, [-h, 0, d], [h, 0, d], 0.3, 2.4); }
    return out;
  }
  function hoop(r) { const out = []; for (let i = 0; i < 28; i++) { const at = (k) => [r * Math.cos(k * Math.PI / 14), 0, r * Math.sin(k * Math.PI / 14)]; line(out, at(i), at(i + 1), 1, 2); } return out; }

  let meshes = {}, pieces = [], card = null, picked = "", over = "", yaw = 0, pitch = REST, to = null, zoom = 1, wantZoom = 1, f = null, scr = null, marks = null, lit = 0;
  const away = () => card && !card.white ? Math.PI : 0;  // the user's side is the near one

  /* What moved: each piece keeps to its own as long as it can, so that taking back, castling and a new game all glide. */
  function arrange(c, fresh) {
    const want = [...c.at].map((p, i) => [p, called(i)]).filter(([p]) => p !== "."), left = fresh ? [] : pieces.filter((p) => !p.gone), taken = new Set();
    const go = (p, sq) => { left.splice(left.indexOf(p), 1); taken.add(sq); if (p.sq !== sq) { p.sq = sq; p.from = [...p.at]; p.k = still.matches ? 1 : 0; } };
    if (fresh) pieces = [];
    for (const [t, sq] of want) { const p = left.find((q) => q.t === t && q.sq === sq); if (p) go(p, sq); }
    for (const [t, sq] of want) if (!taken.has(sq)) {
      const same = left.filter((q) => q.t === t), last = c.last[1] === sq && same.find((q) => q.sq === c.last[0]), near = (q) => Math.hypot(file(q.sq) - file(sq), rank(q.sq) - rank(sq));
      const p = last || same.sort((a, b) => near(a) - near(b))[0];
      if (p) go(p, sq);
      else pieces.push({ t, sq, at: spot(sq), from: spot(sq), k: 1, glow: 0, fall: 0 });
    }
    for (const p of left) p.gone = 1;
  }
  const project = (p) => { const v = Solid.times(f.view, p.map((q, i) => (q - f.mid[i]) * f.scale)), near = 4.2 / (4.2 - v[2]); return [(f.centre[0] + v[0] * near * f.reach) / f.dpr, (f.centre[1] - v[1] * near * f.reach) / f.dpr, v[2]]; };
  function under(x, y) {  // the square there, or ""
    for (let i = 0; i < 64; i++) {
      const [cx, , cz] = spot(called(i)), q = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => project([cx + a * S / 2, 0, cz + b * S / 2]));
      const side = q.map((a, k) => { const b = q[(k + 1) % 4]; return Math.sign((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])); });
      if (side.every((v) => v >= 0) || side.every((v) => v <= 0)) return called(i);
    }
    return "";
  }
  function piece(x, y) {  // the square of the piece there, the nearest first
    let best = "", front = -9;
    for (const p of pieces) if (!p.gone) {
      const a = project(p.at), b = project([p.at[0], TALL[p.t.toUpperCase()], p.at[2]]), [dx, dy] = [b[0] - a[0], b[1] - a[1]], t = Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1)));
      if (Math.hypot(x - a[0] - dx * t, y - a[1] - dy * t) < 0.07 * f.scale * f.reach / f.dpr && a[2] > front) { front = a[2]; best = p.sq; }
    }
    return best;
  }
  function aim(e) {  // the square a click there is about
    if (!f || !card || !card.yours) return "";
    const flat = under(e.clientX, e.clientY), can = picked && card.can[picked] || [];
    if (can.includes(flat)) return flat;
    const on = piece(e.clientX, e.clientY);
    return can.includes(on) || card.can[on] ? on : card.can[flat] ? flat : "";
  }
  return {
    arrive(c) { card = c; zoom = wantZoom = 1; yaw = away(); pitch = REST; to = null; picked = ""; pieces = []; },
    show(c, fresh) {
      const turned = card && card.white !== c.white; card = c;
      if (!meshes.floor) { for (const [k, v] of Object.entries({ floor: floor(), tile: tile(), ring: hoop(0.05), wide: hoop(0.112) })) meshes[k] = solid.paint.load(new Float32Array(v)); for (const k in SHAPES) meshes[k] = solid.paint.load(Solid.strokes(SHAPES[k])); }
      if (turned) to = [away(), REST];
      if (!c.can[picked]) picked = "";
      arrange(c, fresh);
    },
    told(what) {
      const turn = { left: [-0.6, 0], right: [0.6, 0], up: [0, 0.3], down: [0, -0.3] }[what], [y, p] = to || [yaw, pitch];
      if (turn) to = [y + turn[0], Math.max(0.2, Math.min(1.5, p + turn[1]))];
      else if (what === "bigger" || what === "smaller") this.closer(what === "bigger" ? 1.25 : 0.8);
      else if (what === "top") to = [away(), 1.5];
      else if (what === "corner" || what === "front") { to = [away(), REST]; wantZoom = 1; }
    },
    drag(dx, dy) { to = null; yaw += dx * 0.006; pitch = Math.max(0.2, Math.min(1.5, pitch + dy * 0.006)); },
    closer(k) { wantZoom = Math.min(2, Math.max(0.7, wantZoom * k)); },
    frame(s, all, dt, ease, him) {
      const box = s.place3d();
      if (!box) return;
      const [x, y, wide, tall] = box;
      if (to) { yaw = ease(yaw, to[0], 4); pitch = ease(pitch, to[1], 4); if (Math.abs(yaw - to[0]) + Math.abs(pitch - to[1]) < 0.002) to = null; }
      zoom = ease(zoom, wantZoom, 6); lit += dt;
      f = { ...all, centre: [x * all.dpr, (y - tall * 0.065) * all.dpr], reach: Math.min(wide * 0.4, tall * 0.49) * all.dpr, view: Solid.view(yaw, pitch), scale: zoom, mid: [0, 0.07, 0] };
      const c = card, wave = still.matches ? 0.5 : 0.5 + 0.5 * Math.sin(lit * 3.4), theirs = THEIRS[c.who] || THEIRS.jarvis, each = [], put = (mesh, sq, tone, glow) => { if (sq) each.push({ mesh: meshes[mesh], gone: spot(sq), body: tone[0], bright: tone[1], glow }); };
      const [body, bright] = FLOOR; each.push({ mesh: meshes.floor, body, bright, glow: 0.62 + 0.15 * him.voice });
      const moved = c.moves.length && (c.moves.length % 2 === 1) === c.white ? GOLD : theirs;
      for (const q of c.last) put("tile", q, moved, 0.32);
      if (c.check) put("tile", c.check, RED, 0.5 + 0.35 * wave);
      for (const q of c.hint) put("tile", q, GOLD, 0.45 + 0.4 * wave);
      if (c.yours) {
        put("tile", picked, GOLD, 0.6);
        for (const q of c.can[picked] || []) put(pieces.some((p) => !p.gone && p.sq === q) ? "wide" : "ring", q, GOLD, 0.75 + 0.25 * wave + (q === over ? 0.8 : 0));
      }
      for (const p of pieces) {
        const home = spot(p.sq), big = p.t.toUpperCase(), white = p.t === big, mine = white === c.white, fell = c.fallen === p.sq && !p.gone;
        p.k = Math.min(1, p.k + dt * SPEED);
        const t = p.k * p.k * (3 - 2 * p.k), lift = p.sq === picked ? 0.03 : 0, far = Math.hypot(home[0] - p.from[0], home[2] - p.from[2]);
        p.at = [p.from[0] + (home[0] - p.from[0]) * t, Math.sin(t * Math.PI) * (big === "N" ? 0.3 : Math.min(0.06, far * 0.12)), p.from[2] + (home[2] - p.from[2]) * t];
        p.up = ease(p.up || 0, lift, 10); p.fall = ease(p.fall, fell && p.k === 1 ? 1 : 0, 2.6);
        if (p.gone) p.gone -= dt / 0.7;  // taken: it comes apart upwards once the other has got there
        const want = p.gone ? Math.max(0, Math.min(1, p.gone * 1.6)) : p.sq === over || p.sq === picked ? 1.5 : 1;
        p.glow = still.matches ? want : ease(p.glow, want, p.gone ? 14 : 5);
        const a = p.fall * 1.45, turn = white ? [1, 0, 0, 0, 1, 0, 0, 0, 1] : [-1, 0, 0, 0, 1, 0, 0, 0, -1];
        if (big === "N") { const [k, n] = [Math.cos(1.05), Math.sin(1.05)], u = turn[0]; turn[0] = k * u; turn[2] = -n; turn[6] = n; turn[8] = k * u; }  // turned aside, or all that is seen is the back of its head
        if (a) { const [k, n] = [Math.cos(a), Math.sin(a) * (home[2] < 0 ? -1 : 1)]; turn.splice(0, 9, 1, 0, 0, 0, k, n, 0, -n, k); }  // a king falls off the nearer side
        const [b, l] = mine ? GOLD : theirs;
        each.push({ mesh: meshes[big], turn, gone: [p.at[0], p.at[1] + p.up + (p.gone ? (1 - Math.max(0, p.gone)) * 0.22 : 0) + p.fall * 0.05, p.at[2]], swell: p.gone ? 1 + (1 - Math.max(0, p.gone)) * 0.35 : 1, body: b, bright: l, glow: p.glow * (mine ? 0.55 : 0.8 + 0.2 * him.voice) });
      }
      pieces = pieces.filter((p) => p.gone === undefined || p.gone > 0);
      s.paint.draw(f, each);
      /* the letters and numbers, on the two edges nearest the user */
      if (!marks || !marks.isConnected) marks = document.querySelector(".chess-marks");
      if (!marks) return;
      const l = x - wide / 2, top = y - tall / 2, near = Math.cos(yaw) >= 0 ? 1 : -1, side = Math.sin(yaw) > 0.7 ? 1 : Math.sin(yaw) < -0.7 ? -1 : -near;
      [...marks.children].forEach((el, i) => {
        const [px, py] = project(i < 8 ? [(i - 3.5) * S, 0, near * 1.12] : [side * 1.12, 0, (3.5 - (i - 8)) * S]);
        el.style.transform = `translate(${(px - l).toFixed(1)}px, ${(py - top).toFixed(1)}px) translate(-50%, -50%)`; el.style.opacity = s.grown > 0.7 && !s.going ? 1 : 0;
      });
    },
    forget(paint) { for (const m of Object.values(meshes)) paint.free(m); meshes = {}; pieces = []; marks = null; f = null; },
    /* its panel */
    html(c) {
      const rows = [];
      for (let i = 0; i < c.moves.length; i += 2) rows.push(`<li><b class="fig">${i / 2 + 1}</b> ${esc(c.moves[i])} ${esc(c.moves[i + 1] || "")}</li>`);
      return `<div class="solid-hold" tabindex="0" role="group" aria-label="The board: the arrow keys turn it. Type a move to make it"></div><div class="chess-marks" aria-hidden="true">${[..."abcdefgh12345678"].map((m) => `<span>${m}</span>`).join("")}</div>${rows.length ? `<ol class="chess-moves" aria-label="Moves">${rows.slice(-5).join("")}</ol>` : ""}`;
    },
    tools(c) {
      const b = (say, name) => `<button class="btn" data-say="${say}">${name}</button>`;
      return c.over ? b("new game", "New game") : (c.yours ? b("give me a hint", "Hint") : "") + (c.moves.length > 1 ? b("take back my move", "Take back") : "");
    },
    after(body) {
      solid.after(body);
      const el = body.querySelector(".solid-hold");
      if (el.chess) return;
      el.chess = true;
      el.addEventListener("pointermove", (e) => { over = aim(e); el.style.cursor = over ? "pointer" : ""; });
      el.addEventListener("pointerleave", () => { over = ""; });
      el.addEventListener("click", (e) => {
        if (solid.dragged) return;
        const at = aim(e);
        if (at && picked && (card.can[picked] || []).includes(at)) { const from = picked; picked = over = ""; say(`${from} to ${at}`); }
        else picked = at === picked ? "" : at;
      });
    },
  };
})();
solid.scenes.chess = ChessBoard;
