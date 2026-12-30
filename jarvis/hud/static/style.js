"use strict";
/* "Name and style" in his settings: his name with some he hears well, his voices to listen to, and his colour. What each row holds
   comes from jarvis/settings.py and jarvis/style.py; the rows that need no more than a row are drawn by settings.js. */

const TONES = {  // dim, body, bright
  gold: [[255, 96, 14], [255, 164, 44], [255, 236, 190]], ice: [[16, 104, 196], [84, 190, 246], [226, 246, 255]],
  violet: [[98, 58, 220], [170, 142, 255], [240, 234, 255]], rose: [[214, 44, 92], [255, 134, 160], [255, 232, 238]],
  white: [[120, 132, 142], [206, 216, 222], [255, 255, 255]], work: [[255, 62, 8], [255, 138, 28], [255, 224, 160]], fail: [[190, 20, 20], [255, 84, 70], [255, 206, 196]],
  friday: [[112, 34, 196], [240, 108, 186], [255, 234, 224]], edith: [[12, 120, 70], [92, 232, 150], [232, 255, 240]],
};

const Style = {
  wrong: "",     // why a voice couldn't be played
  playing: "",   // the one being played

  name(r) {
    const names = r.more.names.filter((n) => n.toLowerCase() !== String(r.value).toLowerCase());
    return `${Settings.row(r)}<div class="names"><p class="${r.more.how}">Say “Hey ${esc(r.value)}”. ${esc(r.more.why)}</p>` +
      `<p>He hears these well too:</p><div>${names.map((n) => `<button type="button" data-name="${esc(n)}" data-hold="name ${esc(n)}">${esc(n)}</button>`).join("")}</div></div>`;
  },
  /* Chosen, they come at once, with the scene and in their own voice, by being asked for. */
  who(r) {
    const jarvis = (Settings.find("known_as") || {}).value || "Jarvis";
    return Settings.row({ ...r, options: r.options.map(([v, name]) => [v, v === "jarvis" ? jarvis : name]) });
  },
  voices(r) {
    const wrong = this.wrong || (Settings.wrong && Settings.wrong.key === r.key ? Settings.wrong.why : "");
    return `<div class="setting wide"><b id="set-${esc(r.key)}">${esc(r.title)}</b><div class="voices" role="group" aria-labelledby="set-${esc(r.key)}">` +
      r.options.map(([v, name], i) => `<div${v === r.value ? ' class="on"' : ""}><button type="button" class="voice-take" aria-pressed="${v === r.value}" data-set="${esc(r.key)}" data-n="${i}" data-hold="voice ${esc(v)}">` +
        `<b>${esc(name)}</b><span>${esc(r.more[v] || "Set by hand")}</span></button>` +
        `${r.more[v] ? `<button type="button" class="voice-play" data-hear="${esc(v)}" data-hold="hear ${esc(v)}" aria-label="Hear ${esc(name)}"${this.playing === v ? ' data-on="1"' : ""}><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.2 12.4 8 5 12.8Z"/></svg></button>` : ""}</div>`).join("") +
      `</div>${wrong ? `<p class="wrong" role="alert">${esc(wrong)}</p>` : ""}</div>`;
  },
  colours(r) {
    const own = !r.options.some(([v]) => v === r.value), look = (v) => { tint(v); return `rgb(${(TONES[v] || TONES.gold)[1]})`; };
    return `<div class="setting wide"><div><b id="set-${esc(r.key)}">${esc(r.title)}</b><p>${esc(r.help)}</p></div><div class="colours" role="group" aria-labelledby="set-${esc(r.key)}">` +
      r.options.map(([v, name], i) => `<button type="button" aria-pressed="${v === r.value}" title="${esc(name)}" aria-label="${esc(name)}" style="--c: ${look(v)}" data-set="${esc(r.key)}" data-n="${i}" data-hold="colour ${esc(v)}"></button>`).join("") +
      `<label${own ? ' class="on"' : ""} title="Your own colour"><input type="color" value="${own ? esc(r.value) : "#f7b548"}" data-set="${esc(r.key)}" data-hold="colour own" aria-label="Your own colour"><span>Your own</span></label></div>` +
      `${Settings.wrong && Settings.wrong.key === r.key ? `<p class="wrong" role="alert">${esc(Settings.wrong.why)}</p>` : ""}</div>`;
  },
  html(page) {
    const its = { known_as: "name", starts_as: "who", "voice.kokoro_voice": "voices", "hud.colour": "colours" };
    return page.rows.map((r) => (its[r.key] ? this[its[r.key]](r) : Settings.row(r))).join("");
  },
  fetch(who) {
    if (DEMO || who === core.host) return;
    const jarvis = (Settings.find("known_as") || {}).value || "Jarvis";
    say({ friday: "Hey Friday", ultron: "Wake up Ultron", edith: "Hey Edith", own: `Hey ${named("own")}` }[who] || `Switch back to ${jarvis}`);
  },
  async hear(voice) {
    if (this.playing) return;
    this.playing = voice; this.wrong = ""; drawPanel("settings");
    try {
      const said = DEMO ? { ok: true } : await (await post("/api/settings", { hear: voice })).json();
      if (!said.ok) { this.wrong = said.why || "That voice can't be played here. Choose another one."; this.playing = ""; }
    } catch { this.playing = ""; linked(false); }
    if (this.playing) setTimeout(() => { this.playing = ""; drawPanel("settings"); }, 4500);  // about as long as the line
    else drawPanel("settings");
  },
};
/* The character the user made up: the same voices and colours, which are its own. */
if (typeof Settings !== "undefined") {
Settings.pages.own = { html: (page) => page.rows.map((r) => (r.key === "own_character.voice" ? Style.voices(r) : r.key === "own_character.colour" ? Style.colours(r) : Settings.row(r))).join("") };
Settings.pages.style = { html: (page) => Style.html(page) };

addEventListener("DOMContentLoaded", () => $("stage").addEventListener("click", (e) => {
  const b = e.target.closest?.('.panel[data-panel="settings"] button');
  if (!b) return;
  if (b.dataset.set === "starts_as") Style.fetch(Settings.find("starts_as").options[+b.dataset.n][0]);
  if (b.dataset.name) Settings.set("known_as", b.dataset.name);
  if (b.dataset.hear) Style.hear(b.dataset.hear);
}));
}
