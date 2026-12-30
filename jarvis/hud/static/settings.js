"use strict";
/* His settings (jarvis/settings.py), as a panel beside him, so that what is changed can be seen on him at once.
   window.Settings: open("privacy"), close(). A page that needs more than rows puts { html(page), after(body) } in Settings.pages under its key;
   Settings.row(row) draws an ordinary row there, and Settings.set(key, value) changes one. */

const Settings = {
  pages: {},
  wrong: null,   // { key, why }: what couldn't be changed
  sure: "",      // the page he has been asked to put back, once
  stale: false,  // something changed while the user was typing or sliding
  /* What this page itself goes by. */
  here: {
    "hud.sounds": (v) => { hud.sounds = v && !WALL; },
    "hud.home": (v) => { hud.home = v; drawHome(); },
  },

  open(page = "") { window.Known?.close?.(); if (DEMO) return demoSettings(page); return post("/api/stage", { panel: "settings", do: "show", page }).catch(() => linked(false)); },
  close() { if (this.up()) panel("settings", "hide"); },
  up: () => hud.stage.panels.includes("settings"),
  shown(s) {
    const up = s.panels.includes("settings"), page = (s.settings || {}).page;
    $("gear").setAttribute("aria-pressed", up);
    if (up && (!this.was || page !== this.page)) {
      this.wrong = null; this.sure = "";
      const body = document.querySelector('.panel[data-panel="settings"] .body');
      if (body) body.scrollTop = 0;
      if (!this.was) this.load();
      if (!this.was) setTimeout(() => { const at = document.querySelector('.panel[data-panel="settings"]'); if (at && at.getBoundingClientRect().top > innerHeight - 80) at.scrollIntoView({ behavior: still.matches ? "auto" : "smooth", block: "start" }); }, 60);  // in a small window it comes up below him
    }
    this.was = up; this.page = page;
  },
  async load() {
    if (DEMO || WALL || !this.up()) return;
    if (this.busy()) { this.stale = true; return; }
    try { this.got(await get("/api/settings")); } catch { /* server gone */ }
  },
  got(picture) {
    this.stale = false; data.settings = picture;
    for (const p of picture.pages) for (const r of p.rows) this.here[r.key]?.(r.value);
    drawPanel("settings");
  },
  /* Half a word or half a slide isn't drawn over. */
  busy() {
    const at = document.activeElement;
    return !!at && !!at.closest?.('[data-panel="settings"]') && (at.dataset.sliding === "1" || (at.matches('input[type="text"], input[type="time"], textarea') && at.value !== at.defaultValue));
  },
  async set(key, value) { return this.send({ key, value }); },
  async send(what) {
    this.wrong = null;
    if (DEMO) return demoSet(what);
    try {
      const said = await (await post("/api/settings", what)).json();
      if (!said.ok) this.wrong = { key: what.key || what.reset, why: said.why || "I couldn't save that setting. Reopen Settings to check it." };
      if (said.settings) this.got(said.settings);
      if (said.ok && (what.reset === "you" || /^hud\.(city|units)$/.test(what.key))) loadWeather();
      return said;
    } catch { linked(false); return { ok: false }; }
  },

  /* ---------- drawing ---------- */
  amount(r, v = r.value) {
    if (r.unit === "%") return `${Math.round(v * 100)}%`;
    const n = String(+(+v).toFixed(2));
    return r.unit === "x" ? `${n}×` : `${n} ${v === 1 ? r.unit.replace(/s$/, "") : r.unit}`;
  },
  control(r) {
    const k = `data-set="${esc(r.key)}" data-hold="${esc(r.key)}" aria-labelledby="set-${esc(r.key)}"`;
    if (r.key === "quick.key" || r.key === "quick.windows_key") return `<input type="text" readonly value="${esc(r.value)}" ${k}>`;
    if (r.kind === "switch") return `<button type="button" class="toggle" role="switch" aria-checked="${!!r.value}" ${k}><i></i></button>`;
    if (r.kind === "action") return `<button type="button" class="btn" data-say="${esc(r.say)}">${esc(r.button)}</button>`;
    if (r.kind === "open") return `<button type="button" class="btn" data-opens="${esc(r.say)}">${esc(r.button)}</button>`;
    if (r.kind === "slider") return `<div class="slide"><output>${esc(this.amount(r))}</output><input type="range" min="${r.low}" max="${r.high}" step="${r.step}" value="${r.value}" aria-valuetext="${esc(this.amount(r))}" ${k}></div>`;
    if (r.kind === "choice" && r.options.length < 5 && r.options.reduce((n, o) => n + o[1].length + 3, 0) < 46) {
      return `<div class="pick" role="group" aria-labelledby="set-${esc(r.key)}">${r.options.map(([v, name], i) => `<button type="button" aria-pressed="${v === r.value}" data-set="${esc(r.key)}" data-n="${i}" data-hold="${esc(`${r.key} ${i}`)}">${esc(name)}</button>`).join("")}</div>`;
    }
    if (r.kind === "choice") return `<select ${k}>${r.options.map(([v, name], i) => `<option value="${i}"${v === r.value ? " selected" : ""}>${esc(name)}</option>`).join("")}</select>`;
    if (r.most > 120) return `<textarea rows="4" maxlength="${r.most}" ${k}>${esc(String(r.value))}</textarea>`;
    return `<input type="${r.kind === "time" ? "time" : "text"}" maxlength="${r.most || 60}" spellcheck="false" autocomplete="off" value="${esc(String(r.value))}" ${k}>`;
  },
  row(r) {
    if (r.kind === "open" && !window[r.say]) return "";
    const wrong = this.wrong && this.wrong.key === r.key ? `<p class="wrong" role="alert">${esc(this.wrong.why)}</p>` : "";
    return `<div class="setting${r.most > 120 ? " wide" : ""}" data-kind="${r.kind}"><div><b id="set-${esc(r.key)}">${esc(r.title)}</b>${r.help ? `<p>${esc(r.help)}</p>` : ""}` +
      `${r.waits ? '<p class="waits">From his next start</p>' : ""}${wrong}</div>${this.control(r)}</div>`;
  },
  find(key) { for (const p of (data.settings || { pages: [] }).pages) { const r = p.rows.find((x) => x.key === key); if (r) return r; } return null; },
};
window.Settings = Settings;

PANEL.settings = (stage) => {
  const all = data.settings;
  if (!all || !all.pages.length) return { title: PANEL_NAMES.settings, html: '<p class="empty">One moment.</p>' };
  const at = all.pages.find((p) => p.key === (stage.settings || {}).page) || all.pages[0], own = Settings.pages[at.key];
  const nav = `<nav class="set-nav" aria-label="Settings">${all.pages.map((p) => `<button type="button" data-page="${esc(p.key)}" data-hold="page ${esc(p.key)}"${p === at ? ' aria-current="page"' : ""}>${esc(p.title)}</button>`).join("")}</nav>`;
  const waiting = all.waiting ? `<div class="set-wait" role="status"><p>${all.waiting === 1 ? "One change counts" : `${all.waiting} changes count`} from his next start.${all.can_restart ? "" : " Close him and open him again when it suits you."}</p>` +
    `${all.can_restart ? '<button type="button" class="btn" data-say="Restart yourself">Restart him now</button>' : ""}</div>` : "";
  const back = !at.kept && at.rows.some((r) => !["action", "open"].includes(r.kind)) ? `<button type="button" class="set-back" data-back="${esc(at.key)}" data-hold="back">${Settings.sure === at.key ? "Press again to put this page back" : "Put this page back as it came"}</button>` : "";
  const wrong = Settings.wrong && Settings.wrong.key === at.key ? `<p class="wrong" role="alert">${esc(Settings.wrong.why)}</p>` : "";
  return {
    title: PANEL_NAMES.settings, after: own && own.after,
    html: `<div class="set">${nav}<section aria-label="${esc(at.title)}"><h3>${esc(at.title)}</h3>${at.about ? `<p class="set-about">${esc(at.about)}</p>` : ""}` +
      `${own ? own.html(at) : at.rows.map((r) => Settings.row(r)).join("")}${back}${wrong}</section></div>${waiting}`,
  };
};

addEventListener("DOMContentLoaded", () => {
  const box = $("stage"), inside = (e) => e.target.closest?.('.panel[data-panel="settings"]');
  $("gear").addEventListener("click", (e) => { Settings.up() ? Settings.close() : Settings.open(); if (e.detail) e.currentTarget.blur(); });
  box.addEventListener("click", (e) => {
    const b = inside(e) && e.target.closest("button");
    if (!b) return;
    const { page, set, n, back, opens } = b.dataset;
    if (page) Settings.open(page);
    if (opens) window[opens]?.open();
    if (back && Settings.sure === back) { Settings.sure = ""; Settings.send({ reset: back }); }
    else if (back) { Settings.sure = back; drawPanel("settings"); }
    if (set) { const r = Settings.find(set); if (r) Settings.set(set, n === undefined ? !r.value : r.options[+n][0]); }
  });
  box.addEventListener("input", (e) => {
    if (!inside(e) || e.target.type !== "range") return;
    const r = Settings.find(e.target.dataset.set), said = Settings.amount(r, +e.target.value);
    e.target.dataset.sliding = "1"; e.target.setAttribute("aria-valuetext", said);
    e.target.previousElementSibling.textContent = said;
  });
  box.addEventListener("change", (e) => {
    const el = inside(e) && e.target, r = el && el.dataset.set && Settings.find(el.dataset.set);
    if (!r) return;
    delete el.dataset.sliding;
    const value = r.kind === "slider" ? +el.value : r.kind === "choice" ? r.options[+el.value][0] : el.value;
    if (el.defaultValue !== undefined) el.defaultValue = el.value;  // it is on its way, so it may be drawn over
    Settings.set(r.key, value);
  });
  box.addEventListener("focusout", () => { if (Settings.stale) setTimeout(() => Settings.load()); });
  box.addEventListener("keydown", (e) => {
    if (!inside(e)) return;
    const shortcut = e.target.dataset.set, windows = shortcut === "quick.windows_key";
    if ((windows || shortcut === "quick.key") && !["Escape","Tab"].includes(e.key)) {
      e.preventDefault(); e.stopPropagation();
      const key = /^(?:Key[A-Z]|Digit[0-9]|Space|F(?:[1-9]|1[0-2]))$/.test(e.code) && e.code.replace(/^(Key|Digit)/,"").toLowerCase();
      if (key && !e.repeat) Settings.set(shortcut, [e.metaKey && "command",e.shiftKey && "shift",e.altKey && (windows ? "alt" : "option"),e.ctrlKey && "control",key].filter(Boolean).join(" "));
      return;
    }
    if (e.key === "Enter" && e.target.matches("input")) e.target.blur();  // which is what takes it
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key], tabs = [...box.querySelectorAll(".set-nav button")], i = tabs.indexOf(e.target);
    if (step && i >= 0) { e.preventDefault(); tabs[(i + step + tabs.length) % tabs.length].focus(); }
  });
});
/* Esc puts them away, once there is nothing to stop. */
addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !Settings.up() || hud.busy || !$("leaving").hidden || document.querySelector("dialog[open], #paper")) return;
  e.stopImmediatePropagation(); Settings.close(); $("gear").focus();
}, true);
