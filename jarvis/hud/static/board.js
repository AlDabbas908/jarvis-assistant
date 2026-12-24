"use strict";
/* The whiteboard: a drawing worked out by jarvis/whiteboard, put up part by part as he explains it. For his window and the phone page. */

const Board = {
  /* A drawing with nothing on it yet. at() puts the parts up. */
  html(c) {
    const { w, h, marks } = c.scene, id = `tip-${c.key}`;
    const inks = [...new Set(marks.filter((m) => m.t === "arrow").map((m) => m.ink))];
    const tips = inks.map((ink) => `<marker id="${id}-${ink}" viewBox="0 0 10 10" refX="8.5" refY="5" markerUnits="userSpaceOnUse" markerWidth="19" markerHeight="19" orient="auto-start-reverse"><path class="tip ink-${ink}" d="M0 0L10 5L0 10z"/></marker>`).join("");
    // areas lie under the lines, and words over everything
    const layer = (m) => ({ area: 0, line: 1, arrow: 1, shape: 2, dot: 3, text: 4 })[m.t];
    const drawn = [...marks].sort((a, b) => layer(a) - layer(b)).map((m) => `<g class="mark ${m.t} ink-${esc(m.ink)}" data-part="${esc(m.part)}">${this.mark(m, id)}</g>`).join("");
    return `<svg class="board" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(c.title)}"><defs>${tips}</defs>${drawn}</svg>`;
  },
  mark(m, id) {
    if (m.t === "dot") return `<circle cx="${m.x}" cy="${m.y}" r="${m.r}"/>`;
    if (m.t === "text") return `${["under", "over"].map((c) => `<text class="${c}"${c === "under" ? ' aria-hidden="true"' : ""} x="${m.x}" y="${m.y}" font-size="${m.size}" text-anchor="${m.at}"${m.turn ? ` transform="rotate(-90 ${m.x} ${m.y})"` : ""}>${this.words(m.s, m.size)}</text>`).join("")}`;  // the one under it keeps lines from running through the words
    const d = `M${m.pts.map((p) => p.join(" ")).join("L")}${m.t === "area" || m.t === "shape" ? "Z" : ""}`;
    if (m.t === "area" || m.t === "shape") return `<path d="${d}"/>`;
    const tips = m.t === "arrow" ? ` marker-end="url(#${id}-${m.ink})"${m.both ? ` marker-start="url(#${id}-${m.ink})"` : ""}` : "";
    return `<path d="${d}" stroke-width="${m.w}"${m.dash ? ' class="dash"' : ' pathLength="1"'}${tips}/>`;
  },
  /* "P_max" and "AD_1": what follows the line is written small and low. The first dy carries the words down to the middle of their line. */
  words(s, size) {
    let low = 0;
    return s.replace(/-(?=[\d(])/g, "−").split(/(_(?:\{[^}]*\}|[^\s_,.;:=()+\-−/]+))/).filter(Boolean).map((bit) => {
      const sub = bit[0] === "_" && bit.length > 1, at = sub ? size * 0.56 : size * 0.34, dy = at - low;
      low = at;
      return `<tspan dy="${dy.toFixed(1)}"${sub ? ` font-size="${(size * 0.7).toFixed(1)}"` : ""}>${esc(sub ? bit.slice(1).replace(/[{}]/g, "") : bit)}</tspan>`;
    }).join("");
  },
  /* Everything up to step n is up; what step n is about stands out. 0: only what is there before he starts. */
  at(el, c, n, live = true) {
    const up = new Set(n ? c.steps.slice(0, n).flat() : c.steps[0].slice(0, 1)), about = new Set(live && n ? c.steps[n - 1] : []);
    const fresh = [];
    for (const g of el.querySelectorAll(".mark")) {
      const p = g.dataset.part, on = up.has(p), was = g.classList.contains("up");
      if (on && !was) { if (!fresh.includes(p)) fresh.push(p); }
      g.classList.toggle("up", on);
      if (on && !was) g.style.setProperty("--wait", "0s");
      g.classList.toggle("about", about.has(p));
    }
    // several at once go up one after the other, in the order he has them
    const order = c.steps.flat(), late = new Map(fresh.sort((a, b) => order.indexOf(a) - order.indexOf(b)).map((p, i) => [p, i * Math.min(0.55, 3 / fresh.length)]));
    for (const g of el.querySelectorAll(".mark.up")) if (late.has(g.dataset.part)) g.style.setProperty("--wait", `${late.get(g.dataset.part) + (g.matches(".text, .dot") ? 0.35 : 0)}s`);
  },
};
