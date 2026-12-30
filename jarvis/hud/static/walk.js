"use strict";
/* One step, with a little of the last and the next. The clock uses the same due time as the Timers panel. */
const Walk = {
  card(c, turn) {
    const waiting = c.at < 0, step = c.at + 1;
    const credit = c.sources.map(s => {
      if (!/^https?:\/\/[^\s"'<>\\]+$/i.test(s.url)) return "";
      const site = s.url.split("/")[2].replace(/^www\./i, "");
      const label = s.title === site ? site : `${s.title} (${site})`;
      return `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
    }).filter(Boolean).join(" · ");
    const line = (where, text) => text ? `<p class="glimpse"><b>${where}</b><span>${esc(text)}</span></p>` : "";
    const track = Array.from({ length: c.total }, (_, i) => `<i class="${i === c.at ? "now" : i < c.at ? "done" : ""}"></i>`).join("");
    const warning = c.warning ? `<p class="caution" role="alert"><b>Before you start</b> ${esc(c.warning)}</p>` : "";
    const img = c.photo && /^[A-Za-z0-9+/]+=*$/.test(c.photo.jpeg) ?
      `<figure><img src="data:image/jpeg;base64,${c.photo.jpeg}" alt="${esc(c.photo.what)}"><figcaption>${[c.photo.by, c.photo.site].filter(Boolean).map(esc).join(" · ")}</figcaption></figure>` : "";
    const current = c.timers.find(t => t.name === c.timer);
    const clock = t => `<span>${esc(t.name)} <strong data-due="${esc(t.due)}">${left(t.due)}</strong></span>`;
    const offer = c.can_time === false ? "Timers unavailable. Use your phone clock." : "Say “start the timer”";
    const timer = current ? clock(current) : c.wait ? `<span>${esc(c.timer)} · ${esc(c.wait)}</span><span>${offer}</span>` : "";
    const others = c.timers.filter(t => t !== current).map(clock).join("");
    const list = `<p class="instruction">${esc(c.summary)}</p><ul>${c.needed.map(q => `<li>${esc(q)}</li>`).join("")}</ul>`;
    const action = `<div class="action">${img}<div><p class="instruction">${esc(c.say)}</p><p class="detail">${esc(c.show)}</p></div></div>`;
    const status = c.paused ? "Paused · say “carry on”" : waiting ? "Say “ready” to start" : `Step ${step} of ${c.total}`;
    const name = c.named ? '<p class="detail">Say my name before each command.</p>' : "";
    const html = `<section class="walk"><div class="position"><b>${status}</b><div aria-hidden="true">${track}</div></div>` +
      name + line("Before", c.before) + warning + (waiting ? list : action) +
      (timer ? `<div class="wait">${timer}</div>` : "") + (others ? `<div class="also">${others}</div>` : "") +
      line("Next", c.after) + `<footer>${credit}</footer></section>`;
    return { title: c.title, tool: turn, html, after: body => {
      const place = String(c.at);
      if (body.dataset.walk !== place) body.scrollTop = 0;
      body.dataset.walk = place;
    } };
  },
  demo(mode) {
    const timing = mode === "timer", standing = mode === "standing";
    const card = { kind: "walk", key: "walk", title: "Orchard cloud cakes", total: 6, at: timing ? 3 : 2, needed: [],
      sources: [{ title: "The Copper Apron", url: "https://example.com/orchard-cloud-cakes" }],
      before: timing ? "Fold the pear into the batter." : "Whisk the batter until smooth.",
      say: timing ? "Let the batter rest." : "Fold 120 g of grated pear into the batter.",
      show: timing ? "Leave the bowl covered on the counter." : "Lift the batter from the bottom of the bowl so the fruit stays evenly spread.",
      after: timing ? "Spoon the batter into the warm pan." : "Let the batter rest.",
      timer: timing ? "Batter" : "", wait: timing ? "5 minutes" : "",
      timers: timing ? [{ name: "Batter", due: new Date(Date.now() + 208000).toISOString() }] : [] };
    handle({ event: "state", state: "listening", walk: true });
    setMic({ mode: "open", why: "walk" });
    demoStage({ panels: ["card"], form: standing ? "figure" : "sphere", card, card_at: 0, card_count: 1 });
    if (standing) Object.assign(core, { up: 1, stands: core.host });
  },
};
