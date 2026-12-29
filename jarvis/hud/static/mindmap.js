"use strict";
/* A mind map (jarvis/mind_map.py) that grows while the user talks. The drawing is worked out there, in the whiteboard's marks. Here each part goes
   from where it was to where it belongs now: a new idea grows out of the one it hangs on, and the others make room. */

const MindMap = {
  LASTS: 900,  // milliseconds from one drawing to the next
  up: null,    // the one on the page: { key, svg, marks: Map(id → { g, m, seen, from, to }), size }
  html(c) { return `<div class="map-room" data-map="${esc(c.key)}"></div>`; },
  at(body, c) {
    const room = body.querySelector(".map-room");
    if (!room) return;
    const new_ = !this.up || this.up.key !== c.key;
    if (new_) {
      cancelAnimationFrame(this.up?.frame);
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "board mindmap"); svg.setAttribute("role", "img");
      svg.innerHTML = '<g class="lines"></g><g class="shapes"></g><g class="texts"></g>';
      this.up = { key: c.key, svg, marks: new Map(), size: [c.scene.w, c.scene.h], drawn: "" };
    }
    if (this.up.svg.parentNode !== room) room.replaceChildren(this.up.svg);
    this.up.svg.classList.toggle("live", !!c.live);
    const drawn = JSON.stringify(c.scene);
    if (drawn === this.up.drawn) return;
    this.up.drawn = drawn;
    this.up.svg.setAttribute("aria-label", `${c.title}: ${c.scene.marks.filter((m) => m.t === "text").map((m) => m.s).join(", ")}`);
    this.change(c, new_);
  },
  change(c, new_) {
    const u = this.up, seen = new Set(), rows = {}, parts = new Set([...u.marks.values()].map((k) => k.m.part));
    for (const m of c.scene.marks) {
      const n = `${m.part} ${m.t}`, id = `${n} ${rows[n] = (rows[n] ?? -1) + 1}`;
      seen.add(id);
      const old = u.marks.get(id), start = m.t === "line" ? m.pts[0] : null;
      const same = old && old.m.s === m.s && old.m.at === m.at && old.m.ink === m.ink && old.m.w === m.w && old.m.size === m.size && old.m.pts?.length === m.pts?.length;
      if (same) { old.from = old.now; old.to = { ...m, seen: 1 }; old.m = m; old.wait = 0; continue; }
      old?.g.remove();
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      g.setAttribute("class", `mark ${m.t} ink-${m.ink}`); g.dataset.part = m.part;
      g.innerHTML = Board.mark(m, "map").replace(' pathLength="1"', "");
      if (!parts.has(m.part) && !new_) g.classList.add("fresh");
      u.svg.querySelector(`.${m.t}s`).append(g);
      const middle = m.pts && [m.pts.reduce((a, p) => a + p[0], 0) / m.pts.length, m.pts.reduce((a, p) => a + p[1], 0) / m.pts.length];
      const now = old ? { ...old.now, seen: m.t === "text" ? 0 : old.now.seen } : { ...m, seen: 0 };
      if (m.pts && (!old || old.m.pts?.length !== m.pts.length)) now.pts = m.pts.map((p) => start || [middle[0] + (p[0] - middle[0]) * 0.7, middle[1] + (p[1] - middle[1]) * 0.7]);
      u.marks.set(id, { g, m, now, from: now, to: { ...m, seen: 1 }, wait: old || m.t === "line" ? 0 : 0.45 });
    }
    for (const [id, k] of u.marks) if (!seen.has(id)) { k.from = k.now; k.to = { ...k.now, seen: 0 }; k.wait = 0; k.gone = true; }
    const from = u.size, to = [c.scene.w, c.scene.h], began = performance.now();
    cancelAnimationFrame(u.frame);
    const step = (now) => {
      const at = still.matches ? 1 : Math.min(1, Math.max(0, (now - began) / this.LASTS));
      this.draw(u, at, from, to);
      if (at < 1) u.frame = requestAnimationFrame(step);
    };
    step(began);
  },
  draw(u, at, from, to) {
    const ease = (t) => 1 - (1 - t) ** 3, between = (a, b, t) => a + (b - a) * t, t = ease(at);
    u.size = from.map((a, i) => between(a, to[i], t));
    u.svg.setAttribute("viewBox", `0 0 ${u.size.map((v) => v.toFixed(1)).join(" ")}`);
    for (const [id, k] of u.marks) {
      const own = ease(Math.max(0, (at - k.wait) / (1 - k.wait))), n = { ...k.to, seen: between(k.from.seen, k.to.seen, own) };
      if (n.pts) {
        n.pts = k.to.pts.map((p, i) => [between(k.from.pts[i][0], p[0], t), between(k.from.pts[i][1], p[1], t)]);
        k.g.firstChild.setAttribute("d", `M${n.pts.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L")}${n.t === "shape" ? "Z" : ""}`);
      } else {
        n.x = between(k.from.x, k.to.x, t); n.y = between(k.from.y, k.to.y, t);
        for (const el of k.g.children) { el.setAttribute("x", n.x.toFixed(1)); el.setAttribute("y", n.y.toFixed(1)); }
      }
      k.now = n;
      k.g.style.opacity = n.seen.toFixed(3);
      if (k.gone && at === 1) { k.g.remove(); u.marks.delete(id); }
    }
  },
};
