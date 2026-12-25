"use strict";
/* The physics lab (jarvis/lab): plays what Python has worked out. Nothing is calculated here but where things are between two moments.
   A mark's place is a number, the name of a series, or [name, k, c] for k times that series plus c (result.py says what each mark holds). */

const Lab = (() => {
  const REST = 1.3, LONG = 240;  // seconds it stays at its end, and after how long it stops going round by itself
  const run = { svg: null, v: 0, c: null, u: 0, speed: 1, held: false, asked: false, rest: 0, since: 0, last: 0, order: 0, moving: [], dots: [], frame: 0 };
  const text = (s) => esc(String(s)).replace(/(^|[\s(=,])-(?=\d)/g, "$1−");  // a real minus
  const px = (v) => +v.toFixed(1), at = (x, y) => `${px(x)} ${px(y)}`;

  /* ---------------- what each mark looks like at one moment ---------------- */
  /* value(name) is a series now; d is the whole drawing; u how far on it is, 0 to 1; s the seconds it has been going. */
  function place(p, now) { return typeof p === "number" ? p : typeof p === "string" ? now.value(p) : now.value(p[0]) * p[1] + p[2]; }
  const spot = (p, now) => [place(p[0], now), place(p[1], now)];
  const words = (s, x, y, size, side = "c") => {
    const anchor = { w: "end", e: "start" }[side] || "middle", big = px(size * grow());
    return ["under", "over"].map((c) => `<text class="${c}"${c === "under" ? ' aria-hidden="true"' : ""} x="${px(x)}" y="${px(y + big * 0.34)}" font-size="${big}" text-anchor="${anchor}">${esc(String(s).replace(/-(?=\d)/g, "−"))}</text>`).join("");
  };
  const grow = () => 1 + Math.min(100, Easy.now.text_size - 100) / 250;
  const wander = (n, k) => { const x = Math.sin(n * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); };  // the same for the same atom, every time
  const fold = (x, w) => { const r = ((x % (2 * w)) + 2 * w) % (2 * w); return r > w ? 2 * w - r : r; };         // to and fro between two walls
  const PAINT = {
    line(m, now) {
      const pts = m.pts.map((p) => spot(p, now)), d = `M${pts.map((p) => at(...p)).join("L")}${m.fill ? "Z" : ""}`;
      const k = m.grow ? Math.min(1, Math.max(0, (now.u - m.grow[0]) / (m.grow[1] - m.grow[0]))) : 1;
      const how = m.dash ? ` stroke-dasharray="7 7"${k < 1 ? ` opacity="${px(k)}"` : ""}` : m.grow ? ` pathLength="1" stroke-dasharray="${k} 2"` : "";
      return k ? `<path d="${d}" stroke-width="${m.w}"${m.fill ? ' class="full"' : ""}${how}/>` : "";
    },
    arrow(m, now) {
      const [x, y] = spot(m.at, now), [dx, dy] = spot(m.by, now), long = Math.hypot(dx, dy);
      if (long < 5) return "";
      const a = dx / long, b = dy / long, tip = Math.min(17, long * 0.6), X = x + dx, Y = y + dy, base = [X - a * tip, Y - b * tip];
      const [ox, oy] = { e: [14, 0], w: [-14, 0], n: [0, -20], s: [0, 24] }[m.side] || [0, 0];
      return `<path d="M${at(x, y)}L${at(...base)}" stroke-width="4"/><path class="tip" d="M${at(X, Y)}L${at(base[0] - b * tip * 0.42, base[1] + a * tip * 0.42)}L${at(base[0] + b * tip * 0.42, base[1] - a * tip * 0.42)}Z"/>${m.s ? words(m.s, X + ox, Y + oy, 22, m.side || "e") : ""}`;
    },
    text(m, now) { const [x, y] = spot(m.at, now); return words(m.s, x, y, m.size, m.side); },
    measure(m, now) {
      const [x, y] = spot(m.a, now), [X, Y] = spot(m.b, now), long = Math.hypot(X - x, Y - y) || 1, a = (X - x) / long * 9, b = (Y - y) / long * 9;
      const [ox, oy] = { s: [0, 22], n: [0, -18], e: [16, 0], w: [-16, 0] }[m.side] || [0, 22];
      return `<path d="M${at(x, y)}L${at(X, Y)}M${at(x - b, y + a)}L${at(x + b, y - a)}M${at(X - b, Y + a)}L${at(X + b, Y - a)}" stroke-width="2"/>${words(m.s, (x + X) / 2 + ox, (y + Y) / 2 + oy, 23, { e: "e", w: "w" }[m.side])}`;
    },
    ground(m, now) {
      const [x, y] = spot(m.a, now), [X, Y] = spot(m.b, now), long = Math.hypot(X - x, Y - y) || 1, a = (X - x) / long, b = (Y - y) / long, n = Math.max(1, Math.round(long / 16));
      let d = `M${at(x, y)}L${at(X, Y)}`;
      for (let i = 0; i < n; i++) { const k = (i + 0.7) * long / n, p = x + a * k, q = y + b * k; d += `M${at(p, q)}L${at(p - (b * m.side + a) * 11, q + (a * m.side - b) * 11)}`; }
      return `<path d="${d}" stroke-width="2.5"/>`;
    },
    box(m, now) {
      const [x, y] = spot(m.at, now);
      return `<rect class="full" x="${px(-m.w / 2)}" y="${px(-m.h / 2)}" width="${px(m.w)}" height="${px(m.h)}" rx="5" stroke-width="3" transform="translate(${at(x, y)})${m.turn ? ` rotate(${m.turn})` : ""}"/>${m.s ? words(m.s, x, y, 24) : ""}`;
    },
    disc(m, now) { const [x, y] = spot(m.at, now); return `<circle class="${m.fill ? "full" : "solid"}" cx="${px(x)}" cy="${px(y)}" r="${px(m.r)}" stroke-width="3"/>`; },
    trail(m, now) {
      const pts = [];
      for (let i = 0; i <= Math.floor(now.at); i++) pts.push(at(...spot(m.at, now.when(i))));
      pts.push(at(...spot(m.at, now)));
      return `<path d="M${pts.join("L")}" stroke-width="3.5"/>`;
    },
    spring(m, now) {
      const [x, y] = spot(m.a, now), [X, Y] = spot(m.b, now), turns = 12, lead = 18, long = Math.hypot(X - x, Y - y) || 1, a = (X - x) / long, b = (Y - y) / long, wide = 21;
      let d = `M${at(x, y)}L${at(x + a * lead, y + b * lead)}`;
      for (let i = 0; i < turns; i++) { const k = lead + (long - 2 * lead) * (i + 0.5) / turns, side = i % 2 ? wide : -wide; d += `L${at(x + a * k - b * side, y + b * k + a * side)}`; }
      return `<path d="${d}L${at(X - a * lead, Y - b * lead)}L${at(X, Y)}" stroke-width="3.5"/>`;
    },
    battery(m, now) {
      const [x, y] = spot(m.at, now);
      return `<rect class="gap" x="${x - 34}" y="${y - 9}" width="68" height="18"/><path d="M${at(x - 32, y - 9)}h64" stroke-width="4"/><path d="M${at(x - 17, y + 9)}h34" stroke-width="8"/>${words("+", x + 46, y - 20, 24)}${words("−", x + 46, y + 20, 24)}`;
    },
    /* Many at once are one path: a line with no length and a round end is a dot. */
    flow(m, now) {
      const legs = m.pts.slice(1).map((p, i) => [m.pts[i], p, Math.hypot(p[0] - m.pts[i][0], p[1] - m.pts[i][1])]), all = legs.reduce((a, l) => a + l[2], 0), n = Math.max(2, Math.round(all / 46));
      let d = "";
      for (let i = 0; i < n; i++) {
        let k = (i * all / n + m.speed * now.s) % all;
        const leg = legs.find((l) => k <= l[2] || (k -= l[2], false)) || legs[legs.length - 1];
        d += `M${at(leg[0][0] + (leg[1][0] - leg[0][0]) * k / leg[2], leg[0][1] + (leg[1][1] - leg[0][1]) * k / leg[2])}h0`;
      }
      return `<path class="dots" d="${d}" stroke-width="13"/>`;
    },
    atoms(m, now) {
      let on = "", off = "";
      for (const [x, y, end] of m.dots) if (now.t < end) on += `M${at(x, y)}h0`; else off += `M${at(x, y)}h0`;
      return `${off ? `<path class="dots gone" d="${off}" stroke-width="${px(m.r * 2)}"/>` : ""}${on ? `<path class="dots" d="${on}" stroke-width="${px(m.r * 2)}"/>` : ""}`;
    },
    gas(m, now) {
      const [x, y, X, Y] = m.box, w = X - x, h = Math.max(1, Y - y);
      let d = "";
      for (let i = 0; i < m.n; i++) { const turn = wander(i, 1) * Math.PI * 2, pace = m.speed * (0.45 + 1.1 * wander(i, 4)) * now.s; d += `M${at(x + fold(wander(i, 2) * w + Math.cos(turn) * pace, w), y + fold(wander(i, 3) * h + Math.sin(turn) * pace, h))}h0`; }
      return `<path class="dots" d="${d}" stroke-width="11"/>`;
    },
  };
  const ALIVE = ["trail", "flow", "atoms", "gas"];
  const moves = (m) => ALIVE.includes(m.t) || !!m.grow || [m.at, m.by, m.a, m.b, ...(m.pts || [])].some((p) => p && p.some((v) => typeof v !== "number"));

  /* Everything as it is u of the way through, s seconds after it was put up. */
  function moment(d, u, s) {
    const n = d.t.length, k = Math.min(1, Math.max(0, u)) * (n - 1), i = Math.min(n - 2, Math.floor(k)), f = k - i;
    const mix = (list) => list[i] + (list[i + 1] - list[i]) * f;
    return { u, s, at: k, t: mix(d.t), value: (name) => name === "t" ? mix(d.t) : mix(d.series[name]), when: (j) => ({ value: (name) => (name === "t" ? d.t : d.series[name])[j] }) };
  }

  /* ---------------- the graphs ---------------- */
  const G = { w: 420, h: 226, l: 58, r: 14, t: 12, b: 42 };
  function ticks(lo, hi, size) {
    const span = (hi - lo) / size, rough = span / 4, ten = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 2.5, 5, 10].map((k) => k * ten).find((s) => s >= rough * 0.999), out = [];
    for (let i = Math.ceil(lo / size / step - 1e-9); i * step <= hi / size * (1 + 1e-9); i++) out.push(i * step);
    return out;
  }
  const figure = (v) => Math.abs(v) < 1e-12 ? "0" : Math.abs(v) >= 1e5 || Math.abs(v) < 1e-3 ? v.toExponential(0).replace("e+", "e") : String(+v.toPrecision(4)).replace("-", "−");
  const over = (g) => [(x) => G.l + (x - g.x.lo) / (g.x.hi - g.x.lo) * (G.w - G.l - G.r), (y) => G.h - G.b - (y - g.y.lo) / (g.y.hi - g.y.lo) * (G.h - G.t - G.b)];
  function graph(g) {
    const [X, Y] = over(g), name = (a) => esc(a.name + (a.unit ? `, ${a.unit}` : "")), named = g.lines.filter((l) => l.name), size = px(15 * grow());
    const rows = ticks(g.y.lo, g.y.hi, g.y.size).map((v) => `<path class="grid${Math.abs(v) < 1e-12 ? " zero" : ""}" d="M${G.l} ${px(Y(v * g.y.size))}H${G.w - G.r}"/><text x="${G.l - 8}" y="${px(Y(v * g.y.size) + 5)}" text-anchor="end" font-size="${size}">${figure(v)}</text>`).join("");
    const along = ticks(g.x.lo, g.x.hi, g.x.size).map((v) => `<text x="${px(X(v * g.x.size))}" y="${G.h - G.b + 19}" text-anchor="middle" font-size="${size}">${figure(v)}</text>`).join("");
    const lines = g.lines.map((l) => `<path class="ink-${esc(l.ink)}${l.dash || l.ink === "was" ? " dashed" : ""}" d="M${l.pts.map(([x, y]) => at(X(x), Y(y))).join("L")}"/>`).join("");
    const keys = named.length ? `<span class="lab-key">${named.map((l) => `<i class="ink-${esc(l.ink)}${l.ink === "was" ? " dashed" : ""}"></i>${esc(l.name)}`).join(" ")}</span>` : "";
    return `<figure class="lab-graph" data-graph="${esc(g.key)}"><figcaption><b>${esc(g.title)}</b><span class="lab-unit">${esc(g.y.unit)}</span>${keys}<output></output></figcaption>` +
      `<svg viewBox="0 0 ${G.w} ${G.h}" role="img" aria-label="${esc(`${g.title}: ${g.y.name} against ${g.x.name}`)}">${rows}${along}<text x="${G.w - G.r}" y="${G.h - 5}" text-anchor="end" font-size="${size}">${name(g.x)}</text>${lines}<path class="hair" hidden/><g class="now"></g></svg></figure>`;
  }
  function dots(g, now) {
    const [X, Y] = over(g);
    return g.dots.map(([x, y, ink]) => {
      const a = place(x, now), b = place(y, now);
      return a > g.x.hi * 1.001 || b > g.y.hi * 1.001 || b < g.y.lo * 1.001 ? "" : `<circle class="ink-${esc(ink)}" cx="${px(X(a))}" cy="${px(Y(b))}" r="6"/>`;
    }).join("");
  }
  /* What the lines say where the pointer is. */
  function read(e) {
    const fig = e.target.closest?.(".lab-graph");
    for (const o of document.querySelectorAll(".lab-graph")) if (o !== fig && o.querySelector("output").textContent) { o.querySelector("output").textContent = ""; o.querySelector(".hair").setAttribute("hidden", ""); }
    if (!fig || !run.c) return;
    const g = run.c.drawn.graphs.find((x) => x.key === fig.dataset.graph), svg = fig.querySelector("svg"), box = svg.getBoundingClientRect();
    if (!g || !box.width) return;
    const [X] = over(g), x = g.x.lo + ((e.clientX - box.left) / box.width * G.w - G.l) / (G.w - G.l - G.r) * (g.x.hi - g.x.lo);
    const said = g.lines.map((l) => {
      const i = l.pts.findIndex((p) => p[0] >= x), a = l.pts[i - 1], b = l.pts[i];
      return i < 1 || x < l.pts[0][0] ? null : { l, y: b[0] === a[0] ? b[1] : a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]) };
    }).filter(Boolean), short = (v, a) => `${figure(+(v / a.size).toPrecision(3))}${a.unit ? ` ${a.unit}` : ""}`;
    fig.querySelector("output").textContent = said.length ? `${short(x, g.x)}: ${said.map(({ l, y }) => `${l.name && said.length > 1 ? `${l.name} ` : ""}${short(y, g.y)}`).join(", ")}` : "";
    const hair = fig.querySelector(".hair");
    hair.toggleAttribute("hidden", !said.length); hair.setAttribute("d", `M${px(X(x))} ${G.t}V${G.h - G.b}`);
  }

  /* ---------------- playing it ---------------- */
  function paint() {
    const d = run.c.drawn, now = moment(d, run.u, run.since);
    for (const [g, m] of run.moving) g.innerHTML = PAINT[m.t](m, now);
    for (const [g, one] of run.dots) g.innerHTML = dots(one, now);
    if (run.time) run.time.textContent = `${(now.t / d.clock.size).toFixed(d.t[d.t.length - 1] / d.clock.size < 9.95 ? 2 : 1)} ${d.clock.unit}`;
  }
  function buttons() {
    const hold = run.svg?.closest(".lab")?.querySelector('[data-lab="hold"]'), slow = run.svg?.closest(".lab")?.querySelector('[data-lab="slow"]');
    if (hold) { const word = playing() ? "Pause" : "Play"; if (hold.textContent !== word) hold.textContent = word; }
    if (slow) slow.setAttribute("aria-pressed", run.speed < 1);
  }
  const playing = () => !run.held && (!still.matches || run.asked) && !(run.c.drawn.after === "hold" && run.u >= 1);
  function step(now) {
    run.frame = 0;
    if (!run.svg?.isConnected) return;
    const dt = Math.min(0.1, (now - run.last) / 1000), d = run.c.drawn;
    run.last = now;
    if (!document.hidden && !hud.game) {
      run.since += dt * run.speed;
      if (run.u < 1) run.u = Math.min(1, run.u + dt * run.speed / d.lasts);
      else if (d.after === "round") run.u = 0;
      else if ((run.rest += dt) > REST) { run.u = run.rest = 0; }
      if (run.u >= 1 && still.matches) run.held = true;  // once, because it was asked for
      if (run.since > LONG) { run.held = true; run.since = 0; }
      paint();
    }
    buttons(); go();
  }
  function go() { if (!run.frame && run.svg?.isConnected && playing()) { run.last = performance.now(); run.frame = requestAnimationFrame(step); } }
  function order(what) {
    if (what === "again") { run.u = run.rest = 0; run.held = false; run.asked = true; }
    if (what === "slow") { run.speed = 0.25; run.held = false; run.asked = true; if (run.u >= 1) run.u = 0; }
    if (what === "normal") run.speed = 1;
    if (what === "pause") run.held = true;
    if (what === "play") { run.held = false; run.asked = true; if (run.u >= 1) run.u = run.rest = 0; }
    paint(); buttons(); go();
  }
  function put(body, c) {
    const svg = body.querySelector(".lab-drawing");
    if (!svg) return;
    if (run.svg !== svg || run.v !== c.v) {
      const d = c.drawn, was = run.c, first = still.matches ? 1 : 0;
      Object.assign(run, { svg, c, v: c.v, u: first, held: false, asked: false, rest: 0, since: 0, speed: was && was.title === c.title ? run.speed : 1, order: c.order.n, time: body.querySelector(".lab-time") });
      svg.innerHTML = d.marks.map((m) => `<g class="mark-${m.t} ink-${esc(m.ink || (m.t === "measure" ? "soft" : "plain"))}"></g>`).join("");
      run.moving = [];
      const start = moment(d, first, 0);
      [...svg.children].forEach((g, i) => { const m = d.marks[i]; if (moves(m)) run.moving.push([g, m]); else g.innerHTML = PAINT[m.t](m, start); });
      run.dots = d.graphs.map((g) => [body.querySelector(`[data-graph="${CSS.escape(g.key)}"] .now`), g]);
      paint(); buttons(); go();
    } else if (c.order.n !== run.order) { run.order = c.order.n; order(c.order.do); }
  }

  /* ---------------- the card ---------------- */
  function html(c) {
    const { drawn: d } = c, plays = d.after !== "hold" || Object.keys(d.series).length;
    const main = c.figures.filter((f) => f.main), rest = c.figures.filter((f) => !f.main), was = (f) => f.was ? `<small>was ${text(f.was)}</small>` : "";
    const size = (s) => `<li><span>${esc(s.name)}</span><button type="button" data-hold="less ${esc(s.name)}" data-say="make the ${esc(s.name.toLowerCase())} smaller" aria-label="Less: ${esc(s.name)}">−</button><b>${text(s.value)}</b><button type="button" data-hold="more ${esc(s.name)}" data-say="make the ${esc(s.name.toLowerCase())} bigger" aria-label="More: ${esc(s.name)}">+</button></li>`;
    const choice = (o) => `<li class="lab-choice">${o.name ? `<span>${esc(o.name)}</span>` : ""}<div role="group"${o.name ? ` aria-label="${esc(o.name)}"` : ""}>${o.options.map((x) => `<button type="button" data-hold="${esc(o.name)} ${esc(x.key)}" data-say="${esc(o.say[x.key])}"${o.name ? ` aria-pressed="${x.key === o.now}"` : ""}>${esc(x.name)}</button>`).join("")}</div></li>`;
    return `<div class="lab" data-v="${c.v}"><div class="lab-main"><svg class="lab-drawing" viewBox="0 0 ${d.w} ${d.h}" role="img" aria-label="${esc(c.title)}"></svg>` +
      `<div class="lab-run">${plays ? '<button type="button" class="btn small" data-lab="again" data-hold="again">Again</button><button type="button" class="btn small" data-lab="hold" data-hold="hold">Pause</button><button type="button" class="btn small" data-lab="slow" data-hold="slow" aria-pressed="false">Slow motion</button>' : ""}${d.clock ? '<span class="lab-time"></span>' : ""}<span class="lab-note">${esc(d.note)}</span></div>` +
      `${c.warns ? `<p class="lab-warns" role="status">${esc(c.warns)}</p>` : ""}</div>` +
      `<div class="lab-graphs">${d.graphs.map(graph).join("")}</div>` +
      `<dl class="lab-figures">${main.map((f) => `<div class="big"><dt>${esc(f.name)}</dt><dd>${text(f.value)}${was(f)}</dd></div>`).join("")}${rest.map((f) => `<div><dt>${esc(f.name)}</dt><dd>${text(f.value)}${was(f)}</dd></div>`).join("")}</dl>` +
      `<ul class="lab-sizes">${c.sizes.map(size).join("")}</ul>${c.choices.length ? `<ul class="lab-choices">${c.choices.map(choice).join("")}</ul>` : ""}` +
      `<div class="lab-words"><section><h3>What this assumes</h3><ul>${c.assumes.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></section><section><h3>How it is worked out</h3><ul>${c.works.map((a) => `<li>${text(a)}</li>`).join("")}</ul></section></div></div>`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("[data-lab]");
    if (b && run.c) order(b.dataset.lab === "hold" ? (playing() ? "pause" : "play") : b.dataset.lab === "slow" ? (run.speed < 1 ? "normal" : "slow") : b.dataset.lab);
  });
  document.addEventListener("pointermove", read);

  return {
    card(c, turn) { return { title: c.title, tool: `${turn}${c.back ? '<button class="btn" data-say="undo that">Undo</button>' : ""}`, key: `lab ${c.v}`, html: html(c), after: (body) => put(body, c) }; },
    PAINT, moment, order, at: (u, s = u * (run.c ? run.c.drawn.lasts : 1)) => { run.held = true; run.u = u; run.since = s; paint(); buttons(); },  // for filming: one moment of it
  };
})();
