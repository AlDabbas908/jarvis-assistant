"use strict";
/* The command centre (jarvis/centre.py): his window as a wall of live panels, with him in the middle and his light on them. Python says which
   panels are where; this draws them and moves them. An ordinary card comes up in the middle, under him. Something that needs the whole window
   (a globe, a party, the lyrics) has it, and the wall is back when that is over. */
const Centre = (() => {
  const COLUMNS = ["left", "middle", "right"], self = document.querySelector(".self");
  const walls = Object.fromEntries(COLUMNS.map((c) => [c, $(`wall-${c}`)]));
  const ALSO = { weather: "weather", system: "system", needs: "needs", talk: "log", plans: "models", reminders: "timers", jobs: "task" };  // the panel of his that shows the same
  const WHOLE = ["globe", "heavens", "planes", "model", "chess", "pictures", "video", "replay", "project", "preview", "board", "mission", "briefing", "walk", "lab", "place"];
  const NAMES = { day: "Today", needs: "Needs you", messages: "Messages", music: "Music", jobs: "Jobs", weather: "Weather", system: "System", plans: "Plan usage", talk: "Conversation", reminders: "Reminders" };
  const APP = { WhatsApp: '<path d="M4.5 19.5l1.2-4A8 8 0 1 1 8.7 18.4z"/>', Email: '<rect x="3.5" y="6" width="17" height="12" rx="1.5"/><path d="M4 7l8 6.5L20 7"/>' };
  let parts = [], drawn = [];
  let plan = null, all = null, up = false, known = null, song = "", held = [], lit = new Map();
  const was = {}, tiles = new Map();  // what is drawn on each, and the tile itself
  const hour = 36e5, home = document.querySelector(".top");
  const songBox = $("song"), songPlace = songBox.nextElementSibling;

  /* ---------------- what each one shows: { html, side, slim, after }. slim: there is nothing on it, so it is one line ---------------- */
  const more = () => data.lists.centre || {};
  const TILE = {
    day() {
      const items = daily(), next = items.find((e) => e.from > Date.now());
      if (!items.length) return { slim: true, side: data.lists.events ? "Nothing on" : "I can't see your calendar. Check your sign-in." };
      return { side: next ? `${next.title} ${inWords(next.from - Date.now())}` : items.some((e) => e.to > Date.now()) ? "" : "Nothing else", html: '<div class="hours"></div>', after: hours, always: true };
    },
    messages() {
      const m = more().messages;
      if (!m || !m.rows.length) return { slim: true, side: !m ? "One moment" : m.seen.length ? "Nothing new" : "I can't see WhatsApp or Outlook. Check they're connected." };
      return { side: `${m.count} waiting`, fills: m.rows.length > 3, html: `<ul class="mails">${m.rows.map((r) => `<li data-id="${esc(`${r.app} ${r.name}`)}"><button type="button" data-say="${esc(readTo(r))}" title="Have it read to you">` +
        `${svg(APP[r.app])}<span class="who"><b dir="auto">${esc(r.name)}</b>${r.n > 1 ? `<em>${r.n} new</em>` : ""}</span><time>${esc(r.at)}</time>` +
        (r.text && plan.words ? `<span class="says" dir="auto">${r.who ? `<i>${esc(r.who)}</i> ` : ""}${esc(r.text)}</span>` : "") + "</button></li>").join("")}</ul>` };
    },
    music() {
      return { slim: !hud.song, side: hud.song ? (hud.song.playing ? "" : "Paused") : "Nothing playing", hold: true };
    },
    jobs() {
      const t = hud.stage.task, rows = [], done = more().done || [];
      parts = [];
      if (t && ["working", "waiting"].includes(t.state)) {
        const n = t.steps.filter((s) => s.state === "done").length, at = t.steps.find((s) => ["doing", "waiting"].includes(s.state));
        rows.push(job(t.title || "Working on it", t.state === "waiting" ? "Waiting for you" : at ? at.label : "Working", t.steps.length ? (n + 0.4) / t.steps.length : null, t.state === "waiting" ? "asking" : "running"));
      }
      for (const j of Helpers.rows()) rows.push(job(j.title, j.detail, j.fraction, j.state));
      if (!rows.length && !done.length) return { slim: true, side: "Nothing in hand" };
      return { side: rows.length ? `${rows.length} in hand` : "Nothing in hand", html: `<div${rows.length && done.length ? ' class="halves"' : ""}>` + (rows.length ? `<ul class="work">${rows.join("")}</ul>` : "") +
        (done.length ? `<section class="did"><h3>Done today</h3><ul>${done.map((d) => `<li><time>${esc(d.at)}</time><span dir="auto">${esc(d.what)}</span></li>`).join("")}</ul></section>` : "") + "</div>", after: (body) => body.querySelectorAll(".bar > i").forEach((b, i) => { const w = `${parts[i].toFixed(1)}%`; if (b.style.width !== w) b.style.width = w; }) };
    },
    weather() {
      const w = data.weather;
      if (!w || w.error) return { slim: true, side: w ? w.error : "Checking the sky" };
      const now = wxNow(w), d = (w.days || []).find((x) => x.date === now.date) || (w.days || [])[0], curve = d && wxCurve(d);
      return { side: w.place || "", html: `<div class="sky-now">${svg(wxIcon(w.icon, w.is_day), 64)}<strong>${Math.round(w.temp)}°</strong><p><b>${esc(w.text)}</b>${d ? `<span>${Math.round(d.min)}° to ${Math.round(d.max)}°</span>` : ""}</p></div>` +
        `${d && d.advice ? `<p class="tip">${esc(d.advice.line)}</p>` : ""}${curve ? curve.html : ""}`, after: curve && ((body) => wxMark(body, curve, now.hour)) };
    },
    system: () => data.system ? { side: data.system.host || "", html: PANEL.system().html } : { slim: true, side: "Reading the computer" },
    needs() {
      const { items, sure } = data.lists.needs;
      return items.length ? { side: `${items.length}`, html: needsRows(items) } : { slim: true, side: sure ? "Nothing just now" : "Nothing that I can see" };
    },
    plans: () => (data.lists.usage || []).length ? { html: usageRows() } : { slim: true, side: "Nothing to show" },
    talk: () => data.log.length ? { html: PANEL.log().html, bottom: true } : { slim: true, side: "Nothing said yet" },
    reminders() {
      const t = data.lists.timers;
      return t.length ? { side: t.length > 1 ? `${t.length} set` : "", html: `<ul class="due">${t.slice(0, 8).map((r) => `<li><span dir="auto">${esc(timerName(r))}</span><b data-due="${esc(r.due)}"></b></li>`).join("")}</ul>`, after: (body) => { for (const b of body.querySelectorAll("[data-due]")) b.textContent = left(b.dataset.due); } } : { slim: true, side: "Nothing set" };
    },
  };
  /* What a click on a message asks. The name was chosen by whoever wrote, so only one that looks like a name goes into it. */
  const readTo = (r) => {
    const name = /^[\p{L}\p{M}][\p{L}\p{M}'’-]*(?: [\p{L}\p{M}][\p{L}\p{M}.'’-]*){0,2}$/u.test(r.name) && r.name.length <= 32 && !/\b(and|then|also|or|please|jarvis)\b/i.test(r.name) ? ` from ${r.name}` : "";
    return r.app === "Email" ? (name ? `Read me the last email${name}` : "Read me my last email") : name ? `Read me the messages${name}` : "Read me my new WhatsApp messages";
  };
  const job = (title, detail, part, state) => (part = state === "waiting" ? 0 : part, parts.push(part == null ? 30 : pct(part * 100)), `<li data-state="${esc(state)}"><b dir="auto">${esc(title)}</b><span>${esc(detail || "")}</span>` +
    `<i class="bar${part == null ? " open" : ""}"><i></i></i></li>`);

  /* ---------------- the day by the hour ---------------- */
  const LEAST = 0.5 * hour;
  /* Lessons, the calendar and what he is to remind of, in one list. Something that is in two of them is there once. */
  function daily() {
    const now = new Date(), from = new Date(now).setHours(0, 0, 0, 0), to = from + 24 * hour, out = [];
    const add = (e) => { if (e.from < to && e.to > from && !out.some((o) => !e.due && o.from === e.from && (o.lesson || e.lesson))) out.push(e); };
    for (const e of data.lists.events || []) if (!e.all_day) add({ from: +new Date(e.start), to: +new Date(e.end), title: e.title, where: e.where || "" });
    for (const e of more().lessons || []) add({ from: +new Date(e.start), to: +new Date(e.end), title: e.title, where: e.where || "", lesson: true });
    for (const t of data.lists.timers) if (new Date(t.due) < to) add({ from: +new Date(t.due), to: +new Date(t.due), title: timerName(t), where: "", due: t.due });
    return out.sort((a, b) => a.from - b.from || b.to - a.to);
  }
  function hours(body) {
    const box = body.querySelector(".hours"), high = box.clientHeight, now = Date.now(), items = daily();
    if (!high || !items.length) return;
    const em = parseFloat(getComputedStyle(box).fontSize), midnight = new Date().setHours(0, 0, 0, 0);
    const first = Math.min(now, ...items.filter((e) => e.to > now).map((e) => e.from)), last = Math.max(now + 3 * hour, ...items.map((e) => e.to));
    const ended = items.filter((e) => e.to <= now).pop();  // the last thing that is over stays, and what was before it is gone
    const a = Math.max(midnight, Math.floor((Math.min(first - 0.25 * hour, ended && now - ended.to < 2 * hour ? ended.from : Infinity) - midnight) / hour) * hour + midnight);
    const b = Math.min(midnight + 24 * hour, Math.max(a + 6 * hour, Math.ceil((last - midnight) / hour) * hour + midnight)), y = (t) => (t - a) / (b - a) * high;
    const least = Math.max(LEAST, 1.9 * em / high * (b - a)), shown = items.filter((e) => (e.to > now || e === ended) && Math.max(e.to, e.from + least) > a).map((e) => ({ ...e, a: Math.max(a, e.from), b: Math.min(b, Math.max(e.to, e.from + least)) }));
    let lanes = [], group = [], end = 0;  // what is on at the same time stands side by side
    const close = () => { for (const e of group) e.of = lanes.length; group = []; lanes = []; };
    for (const e of shown) {
      if (e.a >= end) close();
      let i = lanes.findIndex((t) => t <= e.a + 1000);
      if (i < 0) i = lanes.push(0) - 1;
      lanes[i] = e.b; e.lane = i; group.push(e); end = Math.max(end, e.b);
    }
    close();
    const every = [1, 2, 3, 4, 6].find((n) => n * hour / (b - a) * high > 2.1 * em) || 6;
    let html = "";
    for (let t = a; t <= b; t += every * hour) if (t < b || every === 1) html += `<i class="line${Math.abs(y(t) - y(now)) < 1.4 * em ? " near" : ""}" style="top:${y(t).toFixed(1)}px"><time>${clockTime(new Date(t))}</time></i>`;
    for (const e of shown) {
      const on = e.from <= now && e.to > now, tall = y(e.b) - y(e.a), two = tall > 3.6 * em;
      const note = e.due ? e.from - now < hour ? `<span data-due="${esc(e.due)}">${left(e.due)}</span>` : `<span>${clockTime(new Date(e.from))}</span>` : on ? `<span>until ${clockTime(new Date(e.to))}</span>` : `<span>${clockTime(new Date(e.from))}</span>`;
      html += `<div class="slot${on ? " on" : ""}${e.to <= now && !e.due ? " gone" : ""}${e.due ? " mark" : ""}${two ? " two" : ""}" style="top:${y(e.a).toFixed(1)}px;height:${Math.max(0, tall - 3).toFixed(1)}px;--lane:${e.lane};--of:${e.of}">` +
        `${on ? `<i class="spent" style="height:${((now - e.a) / (e.b - e.a) * 100).toFixed(1)}%"></i>` : ""}<b dir="auto">${esc(e.title)}</b>${note}${e.where && two ? `<p dir="auto">${esc(e.where)}</p>` : ""}</div>`;
    }
    html += `<i class="at" style="top:${y(now).toFixed(1)}px"><time>${clockTime(new Date())}</time></i>`;
    const whole = (data.lists.events || []).filter((e) => e.all_day).map((e) => e.title).join(", ");
    if (box.was !== html) box.innerHTML = box.was = html;
    let top = body.querySelector(".whole-day");
    if (whole && !top) { top = document.createElement("p"); top.className = "whole-day"; box.before(top); }
    if (top) { top.hidden = !whole; if (top.textContent !== whole) top.textContent = whole; }
  }

  /* ---------------- drawing ---------------- */
  function make(name) {
    const el = document.createElement("article");
    el.className = "tile"; el.dataset.tile = name; el.tabIndex = -1; el.setAttribute("role", "region"); el.setAttribute("aria-label", NAMES[name]);
    el.innerHTML = `<header><h2>${NAMES[name]}</h2><small></small><button class="x" type="button" data-away="${name}" aria-label="Take ${NAMES[name]} off the wall" title="Take it off the wall">${svg(STEP_ICON.failed)}</button></header><div class="body"></div>`;
    tiles.set(name, el);
    if (name === "music") el.querySelector(".body").append(songBox);
    return el;
  }
  function draw(name) {
    const el = tiles.get(name);
    if (!el) return;
    const t = TILE[name](), key = JSON.stringify([t.html, t.side, t.slim, plan.big.includes(name)]), body = el.querySelector(".body");
    if (was[name] !== key) {
      was[name] = key;
      el.classList.toggle("slim", !!t.slim); el.classList.toggle("fills", !!t.fills); el.classList.toggle("big", plan.big.includes(name));
      el.querySelector("small").textContent = t.side || "";
      if (!t.hold) Easy.keep(el, () => { if (t.always && body.firstElementChild && !t.slim) return; body.innerHTML = t.html || ""; });
      if (t.bottom) body.scrollTop = body.scrollHeight;
      threadsSoon();
    }
    if (!t.slim) t.after?.(body);
    el.classList.toggle("more", !t.bottom && body.scrollHeight > body.clientHeight + 4);
  }
  let soon = 0;
  const threadsSoon = () => { cancelAnimationFrame(soon); soon = requestAnimationFrame(threads); };

  /* Something came: the tile lights up, and he reaches for it. */
  function light(name) {
    const el = tiles.get(name);
    if (!el || !up) return;
    clearTimeout(lit.get(name)); el.classList.add("live");
    core.to = el; core.reach = Date.now() + 1800; threadsSoon();
    lit.set(name, setTimeout(() => { el.classList.remove("live"); threadsSoon(); }, 5000));
  }
  function news() {
    const m = more().messages, rows = m ? m.rows.map((r) => `${r.app} ${r.name}\n${r.n} ${r.at}`) : null;
    if (rows && known && rows.some((r) => !known.includes(r))) {
      light("messages");
      const fresh = new Set(rows.filter((r) => !known.includes(r)).map((r) => r.split("\n")[0]));
      for (const li of document.querySelectorAll(".mails li")) if (fresh.has(li.dataset.id)) li.classList.add("new");
    }
    if (rows) known = rows;
    const on = hud.song ? `${hud.song.title}\n${hud.song.artist}` : "";
    if (on && song && on !== song) light("music");
    song = on;
  }

  /* ---------------- laying it out ---------------- */
  const shows = (s) => !!(s.centre && !WALL && !s.show && !s.party && !s.sky && !s.opened && !s.paper && !(s.card && s.panels.includes("card") && (WHOLE.includes(s.card.kind) || ["gadget", "design"].includes(s.card.kind) && s.card.page)) &&
    !["settings", "guide", "view"].some((p) => s.panels.includes(p)) && !(lyr.on && lyr.lines.length && hud.song && !s.panels.length));
  /* What of his panels still comes up in the middle: not one that is on the wall already. */
  function only(s) {
    all = s;
    if (!shows(s)) return s;
    const on = COLUMNS.flatMap((c) => s.centre[c]), there = new Set(on.map((n) => ALSO[n]).filter(Boolean));
    if ((s.forecast || {}).place || (s.forecast || {}).day) there.delete("weather");  // asked about somewhere else, or another day
    if (s.task && s.task.state === "waiting" || !["working", "waiting"].includes((s.task || {}).state)) there.delete("task");  // a question is asked in the middle, where it can be answered
    const panels = s.panels.filter((p) => !there.has(p)), now = s.panels.filter((p) => there.has(p));
    for (const n of on) if (now.includes(ALSO[n]) && !held.includes(ALSO[n])) setTimeout(light, 60, n);
    held = now;
    return { ...s, panels, focus: panels.includes(s.focus) ? s.focus : null };
  }
  function lay(quiet) {
    const next = shows(all || hud.stage) ? (all || hud.stage).centre : null, key = JSON.stringify(next);
    if (key === lay.key) return next && !quiet && refresh();
    const before = new Map([...tiles].map(([n, el]) => [n, el.getBoundingClientRect()])), stood = self.getBoundingClientRect(), came = !!next !== up, fresh = [];
    lay.key = key; plan = next || plan; up = !!next;
    document.body.classList.toggle("centre", up);
    $("centre-close").hidden = !up;
    if (!up) {
      for (const el of tiles.values()) absorb(el);
      home.insertBefore(songBox, songPlace);
      for (const el of tiles.values()) el.remove();
      tiles.clear(); for (const n in was) delete was[n];
      known = null; threads(); renderLyrics();
      return;
    }
    const wanted = COLUMNS.flatMap((c) => next[c]);
    for (const [n, el] of [...tiles]) if (!wanted.includes(n)) { if (n === "music") home.insertBefore(songBox, songPlace); absorb(el); el.remove(); tiles.delete(n); delete was[n]; }
    for (const c of COLUMNS) {
      next[c].forEach((n, i) => {
        const el = tiles.get(n) || (fresh.push(n), make(n)), wall = walls[c];
        if (wall.children[i] !== el) wall[el.isConnected && wall.moveBefore ? "moveBefore" : "insertBefore"](el, wall.children[i] || null);
      });
      walls[c].hidden = !next[c].length;
    }
    const wide = (c) => !next[c].length ? 0 : next[c].some((n) => next.big.includes(n)) ? 1.16 : 0.92;
    const s = $("scene").style;
    s.setProperty("--l", `${wide("left") || 0.001}fr`); s.setProperty("--r", `${wide("right") || 0.001}fr`); s.setProperty("--m", `${next.middle.some((n) => next.big.includes(n)) ? 1.5 : 1.12}fr`);
    refresh(); news();
    if (DEMO ? !data.system : next && wanted.includes("system")) loadSystem();
    if (!DEMO) loadLists();  // what a panel that wasn't there shows, or without the words that were just hidden
    if (stood.width) glide(self, { left: stood.left + (stood.width - self.offsetWidth) / 2, top: stood.top });
    for (const [n, el] of tiles) if (before.has(n)) glide(el, before.get(n));
    wanted.filter((n) => fresh.includes(n)).forEach((n, i) => emerge(tiles.get(n), came ? 160 + i * 110 : 0));
    threads();
  }
  function refresh() { for (const n of tiles.keys()) draw(n); }
  new ResizeObserver(() => { if (up) refresh(); }).observe($("scene"));

  /* ---------------- by hand ---------------- */
  const tell = (what) => post("/api/centre", what).catch(() => linked(false));
  function pressed(e) {
    const b = e.target.closest("button");
    if (!b || needsPressed(b)) return;
    if (b.dataset.away) return DEMO ? demoCentre((c) => { for (const k of COLUMNS) c[k] = c[k].filter((n) => n !== b.dataset.away); }) : tell({ do: "hide", panel: b.dataset.away });
    if (b.dataset.say) say(b.dataset.say);
  }
  for (const el of Object.values(walls)) el.addEventListener("click", pressed);
  $("centre-close").addEventListener("click", () => DEMO ? demoCentre(null) : tell({ do: "close" }));

  return {
    only, lay, light,
    has: (n) => up && tiles.has(n),
    get up() { return up; },
    /* Each second. A tile is only drawn again when something it shows has changed, or the minute; the bars of his jobs creep along. */
    tick() {
      lay(true);
      if (!up) return;
      const now = [data.lists, data.weather, data.system, hud.song, hud.stage, data.log.length, Helpers.active, Math.floor(Date.now() / 6e4)];
      if (DEMO || now.some((v, i) => v !== drawn[i])) { drawn = now; refresh(); news(); }
      else if (Helpers.active) draw("jobs");
    },
  };
})();
