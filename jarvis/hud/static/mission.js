"use strict";
/* A mission (jarvis/missions.py): "Plan my Aqaba trip". He becomes the map, with the days down one side and the money and his jobs
   down the other, all of it filled in as he finds it. The map is the globe of globe.js, which comes as near as a town. */

const Mission = (() => {
  const JOBS = { todo: "todo", doing: "doing", done: "done", stuck: "waiting", waiting: "waiting", left: "skipped" };
  const SAID = { todo: "To do", doing: "At it now", done: "Done", stuck: "Stopped. Check the steps.", waiting: "Waiting", left: "Not done" };
  const figure = (n) => n.toLocaleString("en", { maximumFractionDigits: 2 });
  let seen = new Set(), of = "", live = new Map(), focus = "";
  const down = {};  // how far each side is scrolled: it stays there when something is added

  /* What the map is to show: the way there, the way round the stops, and every place by name. */
  function map(c) {
    const m = c.mission, marks = m.marks.map((p, i) => [p.name, p.lon, p.lat, p.on ? "on" : "", m.stops.indexOf(i) + 1]), routes = m.stops.slice(1).map((to, i) => [m.stops[i], to]);
    if (m.home && (m.trip || !marks.length)) { marks.push([m.home.name, m.home.lon, m.home.lat, "from"]); if (marks.length > 1) routes.unshift([marks.length - 1, 0]); }
    return { look: m.look, marks, routes, steady: true };
  }
  const row = (key, html, more = "") => `<li data-is="${esc(key)}"${more}>${html}</li>`;
  /* the number its place has on the map */
  const pin = (m, place) => { const n = place ? m.stops.findIndex((i) => m.marks[i].name === place) + 1 : 0; return n ? `<i class="pin" title="On the map">${n}</i>` : ""; };
  function days(m) {
    if (!m.days.length) return m.state === "planning" ? '<div class="to-come" aria-hidden="true"><i></i><i></i><i></i></div>' : '<p class="empty">No days yet.</p>';
    let n = 0;
    return m.days.map((d) => {
      const name = `<b>${esc(d.name)}</b>${d.weather ? `<span class="fig">${svg(wxIcon(d.weather.icon, true), 64)}${d.weather.max}°</span>` : ""}`;
      if (d.day) n += 1;
      return `<section class="leg${m.focus && m.focus === d.day ? " on" : ""}"><h4>${d.day && m.marks.length ? `<button type="button" data-say="show me day ${n}" data-hold="day ${n}">${name}</button>` : name}</h4>` +
        (d.rows.length ? `<ol>${d.rows.map((r) => row(`${d.day} ${r.at} ${r.what}`, `<span class="fig">${esc(r.at)}</span><span>${esc(r.what)}${r.place && !r.what.toLowerCase().includes(r.place.toLowerCase()) ? `<small>${esc(r.place)}${pin(m, r.place)}</small>` : pin(m, r.place)}</span>`, r.sure ? "" : ' class="idea"')).join("")}</ol>`
          : '<p class="empty">Nothing on it yet</p>') + "</section>";
    }).join("");
  }
  function money(m) {
    const b = m.budget, over = b.left != null && b.left < 0;
    if (!b.limit && !b.lines.length) return "";
    return `<section class="money"><h3>Budget</h3><p class="sum"><strong>${figure(b.spent)}</strong><span>${b.limit ? `of ${figure(b.limit)} ` : ""}${esc(b.currency)}</span></p>` +
      (b.limit ? `<span class="span${over ? " high" : ""}"><i style="left:0;right:${100 - pct(b.spent / b.limit * 100)}%"></i></span><p class="left${over ? " over" : ""}">${over ? `${figure(-b.left)} over` : `${figure(b.left)} left`}</p>` : "") +
      `<ul>${b.lines.map((l) => row(`${l.what} ${l.amount}`, `<span>${esc(l.what)}${l.source ? `<small>${esc(l.source)}</small>` : ""}</span><span class="fig">${l.amount == null ? "to find" : figure(l.amount)}</span>`, l.amount == null ? ' class="idea"' : "")).join("")}</ul></section>`;
  }
  function jobs(m) {
    return `<section class="does"><h3>${esc(m.status)}${m.total ? `<span class="fig">${m.done} of ${m.total}</span>` : ""}</h3>` + (m.ask ? `<p class="asks">${esc(m.ask)}</p>` : "") +
      (m.jobs.length ? `<ul>${m.jobs.map((j) => row(`${j.what} ${j.state}`, `${svg(STEP_ICON[JOBS[j.state]] || STEP_ICON.todo)}<span>${esc(j.what)}<i class="unseen">. ${SAID[j.state] || ""}</i>${j.note ? `<small>${esc(j.note)}</small>` : ""}</span>`, ` class="${esc(j.state)}"`)).join("")}</ul>`
        : m.state === "planning" ? '<div class="to-come" aria-hidden="true"><i></i><i></i></div>' : "") +
      (m.files.length ? `<p class="made">${m.files.length > 1 ? "Files" : "File"}: ${m.files.map(esc).join(", ")}</p>` : "") + "</section>";
  }
  return {
    map,
    html(c) { const m = c.mission; return `<div class="errand-board" data-state="${esc(m.state)}"><div class="work">${jobs(m)}${money(m)}</div><div class="plan">${days(m)}</div></div>`; },
    /* What wasn't there a moment ago lights up as it arrives. */
    after(body, c) {
      const rows = [...body.querySelectorAll("[data-is]")], fresh = of !== c.mission.id, t = performance.now();
      if (fresh) { of = c.mission.id; seen = new Set(rows.map((el) => el.dataset.is)); live = new Map(); down.work = down.plan = 0; focus = ""; }
      for (const el of rows) {
        const key = el.dataset.is;
        if (!seen.has(key)) { seen.add(key); live.set(key, t); }
        if (live.has(key) && t - live.get(key) < 2600) { el.style.setProperty("--since", `${live.get(key) - t}ms`); el.classList.add("arrives"); }  // drawn again halfway, it goes on from there
      }
      if (!body.kept) { body.kept = true; body.addEventListener("scroll", (e) => { if (e.target.className in down) down[e.target.className] = e.target.scrollTop; }, true); }
      for (const el of body.firstElementChild?.children || []) if (down[el.className] && el.scrollTop !== down[el.className]) el.scrollTop = down[el.className];
      const day = body.querySelector(".leg.on");
      if (day && focus !== c.mission.focus) day.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
      focus = c.mission.focus;
    },
  };
})();
solid.scenes.mission = Planet(400, Mission.map);
