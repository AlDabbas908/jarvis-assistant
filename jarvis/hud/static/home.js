"use strict";
/* Either side of the core while nothing else is up: the day ahead, and things one click away. */

const clockTime = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
const capital = (s) => s ? s[0].toUpperCase() + s.slice(1) : "";
const inWords = (ms) => {
  const m = Math.max(1, Math.round(ms / 60000));
  return m < 60 ? `in ${m} min` : `in ${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
};
const TRY = [  // when he doesn't say himself (guide.py)
  "what's on my calendar tomorrow", "check my email", "show me the weather", "set a timer for ten minutes"];

function usageRows() {
  const u = data.lists.usage || [];
  return u.length ? `<div class="rows usage">${u.map((m) => {
    const back = m.resets ? new Date(m.resets * 1000) : null;
    const when = back ? `, resets ${back - Date.now() < 864e5 ? clockTime(back) : back.toLocaleDateString(undefined, { weekday: "long" })}` : "";
    return `<div class="row"><span>${esc(m.service)} <span class="soft">${esc(m.period + when)}</span></span><span class="fig">${m.used}% used</span>` +
      `<span class="span${m.used > 80 ? " high" : ""}"><i style="left:0;right:${100 - pct(m.used)}%"></i></span></div>`;
  }).join("")}</div>` : "";
}

/* Events and reminders in one list by time, with where we are now. */
function todayHtml(now) {
  const events = data.lists.events, tonight = new Date(now); tonight.setHours(24, 0, 0, 0);
  const due = data.lists.timers.map((t) => ({ at: new Date(t.due), title: timerName(t), due: t.due })).filter((t) => t.at > now && t.at < tonight);
  if (!events && !due.length) return "";
  const whole = (events || []).filter((e) => e.all_day), timed = (events || []).filter((e) => !e.all_day)
    .map((e) => ({ at: new Date(e.start), end: new Date(e.end), title: e.title, where: e.where }));
  let list = [...timed, ...due].sort((a, b) => a.at - b.at);
  const past = list.filter((e) => (e.end || e.at) <= now);
  list = [...past.slice(-1), ...list.filter((e) => !past.includes(e))].slice(0, 7);  // the last one that finished, then what's left
  const next = list.find((e) => e.at > now);
  const rows = list.map((e) => {
    const on = e.at <= now && e.end > now, gone = past.includes(e);
    const note = on ? `until ${clockTime(e.end)}` : e.due ? "" : e === next ? inWords(e.at - now) : "";
    return `<li class="${on ? "on" : gone ? "gone" : ""}"><time>${clockTime(e.at)}</time><div><b>${esc(e.title)}</b>` +
      `<p>${[esc(e.where || ""), note, e.due ? `<span data-due="${esc(e.due)}">${left(e.due)}</span>` : ""].filter(Boolean).join(", ")}</p></div></li>`;
  }).join("");
  const ahead = list.some((e) => !past.includes(e));
  return `<h2>Today</h2>${whole.length ? `<p class="whole">${whole.map((e) => esc(e.title)).join(", ")}</p>` : ""}<ol class="agenda">${rows}</ol>` +
    (ahead ? "" : `<p class="empty">${list.length ? "Nothing else today." : "Nothing on today."}</p>`);
}
/* The first few things that need the user, above everything else on that side. */
const NEEDS = 3;
function needsHtml() {
  const { items, sure } = data.lists.needs, more = items.length - NEEDS;
  if (!items.length) return sure ? `<section class="needing none"><p>${needsNone(true)}</p></section>` : "";
  return `<section class="needing"><h2>${needsTitle(items.length)}</h2>${needsRows(items.slice(0, NEEDS))}` +
    `${more > 0 ? `<button class="more" type="button" data-panel="needs">${more} more</button>` : ""}</section>`;
}
function quickHtml() {
  const ready = data.lists.pipelines.filter((p) => p.run).slice(0, data.lists.needs.items.length ? 3 : 6);
  const rows = ready.length ? ready.map((p) => [capital(p.name), p.run]) : (data.lists.try || TRY).slice(0, data.lists.needs.items.length ? 2 : 4).map((t) => [capital(t), t]);
  return `${needsHtml()}<h2>${ready.length ? "Routines" : "Try asking"}</h2><ul class="runs">${rows.map(([name, run]) => `<li><button type="button" data-say="${esc(run)}">${esc(name)}</button></li>`).join("")}</ul>${usageRows()}`;
}
const homeWas = {};
function drawHome() {
  const now = new Date(), html = hud.home ? { today: todayHtml(now), quick: quickHtml() } : { today: "", quick: "" };
  for (const id in html) if (homeWas[id] !== html[id]) Easy.keep($(id), () => { $(id).innerHTML = homeWas[id] = html[id]; });
}
