"use strict";
/* What each panel shows. Jarvis decides which are open (hud/stage.py); this only draws them. */

const $ = (id) => document.getElementById(id);

const PANEL_NAMES = {
  task: "Steps", view: "Live view", card: "Card", weather: "Weather", system: "System",
  models: "Models", log: "Conversation", timers: "Reminders", pipelines: "Routines", guide: "What I can do", needs: "Needs you", settings: "Settings",
};
const data = { weather: null, away: null, wxDay: "", system: null, routes: [], router: null, lists: { timers: [], pipelines: [], events: null, usage: [], needs: { items: [], sure: false } }, log: [], guide: null, settings: null };

const WX = {
  clear: '<circle cx="32" cy="32" r="11"/><path d="M32 8v7M32 49v7M8 32h7M49 32h7M15 15l5 5M44 44l5 5M15 49l5-5M44 20l5-5"/>',
  moon: '<path d="M40 12a20 20 0 1 0 12 30A16 16 0 0 1 40 12z"/>',
  partly: '<circle cx="24" cy="22" r="8"/><path d="M24 6v4M8 22h4M12.7 10.7l2.8 2.8M35.3 10.7l-2.8 2.8"/><path d="M22 50h24a9 9 0 0 0 0-18 13 13 0 0 0-25 3 7.5 7.5 0 0 0 1 15z"/>',
  cloud: '<path d="M18 48h28a11 11 0 0 0 0-22 15 15 0 0 0-29 4 9 9 0 0 0 1 18z"/>',
  fog: '<path d="M18 36h28a10 10 0 0 0 0-20 14 14 0 0 0-27 4 8 8 0 0 0-1 16zM12 44h40M18 52h30"/>',
  rain: '<path d="M18 38h28a10 10 0 0 0 0-20 14 14 0 0 0-27 4 8 8 0 0 0-1 16z"/><path d="M22 44l-3 8M32 44l-3 8M42 44l-3 8"/>',
  snow: '<path d="M18 38h28a10 10 0 0 0 0-20 14 14 0 0 0-27 4 8 8 0 0 0-1 16z"/><path d="M22 46v6M19 49h6M32 46v6M29 49h6M42 46v6M39 49h6"/>',
  storm: '<path d="M18 36h28a10 10 0 0 0 0-20 14 14 0 0 0-27 4 8 8 0 0 0-1 16z"/><path d="M34 38l-6 10h8l-6 10"/>',
};
const wxIcon = (key, day = true) => WX[key === "clear" && !day ? "moon" : key] || WX.cloud;
const pct = (v) => Math.max(0, Math.min(100, v));
function left(due) {
  const s = Math.max(0, Math.round((new Date(due) - Date.now()) / 1000));
  if (s >= 86400) return new Date(due).toLocaleDateString(undefined, { weekday: "short", ...(s >= 6 * 86400 && { day: "numeric", month: "short" }), hour: "2-digit", minute: "2-digit" });
  if (s >= 3600) return new Date(due).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
const timerName = (t) => t.what && t.kind === "alarm" ? "Film alarm" : t.what ? t.what[0].toUpperCase() + t.what.slice(1) : t.kind === "alarm" ? "Alarm" : "Timer";

/* Each returns { title, side, html }. */
const PANEL = {
  task(stage) {
    const t = stage.task;
    if (!t) return { title: "Steps", html: '<p class="empty">Nothing in hand.</p>' };
    const how = { working: (t.source || "").startsWith("Routine") ? t.source : "", waiting: "Waiting for you", done: "Done", failed: "Stopped", cancelled: "Cancelled" }[t.state];
    const steps = t.steps.map((s) => {
      const moves = s.moves.length ? `<ol class="moves">${s.moves.slice(-4).map((m) => `<li>${esc(m)}</li>`).join("")}</ol>` : "";
      return `<li class="step" data-state="${esc(s.state)}">${svg(STEP_ICON[s.state] || STEP_ICON.todo)}<div><b>${esc(s.label)}</b>` +
        `${s.note && (s.state === "failed" || !s.moves.length) ? `<p>${esc(s.note)}${s.state === "failed" && s.next ? " " + esc(s.next) : ""}</p>` : ""}${moves}</div></li>`;
    }).join("");
    const ask = t.state === "waiting" ? `<div class="confirm"><p>${esc(t.question)}</p><div><button class="btn yes" data-say="${esc(t.yes || "yes")}">${t.yes === "send it" ? "Send it" : "Yes"}</button>` +
      `<button class="btn" data-say="cancel">No</button><span>or say it</span></div></div>` : "";
    return { title: t.title || "Steps", side: how, html: `<ol class="steps">${steps}</ol>${ask}` };
  },
  view(stage) {
    const v = stage.view;
    if (!v) return { title: "Live view", html: '<p class="empty">I\'m not using the screen.</p>' };
    const at = v.marks.filter((m) => m.x != null);
    const spots = at.map((m, i) => `<i class="spot${i < at.length - 1 ? " old" : ""}" style="left:${m.x * 100}%;top:${m.y * 100}%"></i>`).join("");
    const last = v.marks[v.marks.length - 1];
    const busy = stage.task && stage.task.state === "working";
    return {
      title: v.window || "Your screen", side: `Look ${v.n}`,
      html: (v.picture ? `<div class="shot"><img src="${DEMO ? demoShot() : `/api/view.jpg?n=${v.n}`}" alt="What ${esc(hud.name)} sees">${spots}</div>` : "") +
        `<div class="under"><p>${esc(last ? last.label : v.say || "Looking")}</p>${busy ? '<button class="btn" data-say="stop">Stop</button>' : ""}</div>`,
    };
  },
  card(stage) {
    const c = stage.card;
    if (!c) return { title: "Card", html: '<p class="empty">Nothing to read yet.</p>' };
    const n = stage.card_count || 1, at = stage.card_at ?? 0;
    const turn = n < 2 ? "" : `<button class="turn" type="button" data-turn="-1" aria-label="Previous card"${at > 0 ? "" : " disabled"}>${svg('<path d="M14.5 6l-6 6 6 6"/>')}</button>` +
      `<span class="fig">${at + 1} of ${n}</span><button class="turn" type="button" data-turn="1" aria-label="Next card"${at < n - 1 ? "" : " disabled"}>${svg('<path d="M9.5 6l6 6-6 6"/>')}</button>`;
    const copy = turn + '<button class="btn" data-copy>Copy</button>';
    if (c.kind === "what_colour") {
      const [name, hex, rgb] = c.text.split("\n");
      const patch = /^#[0-9A-F]{6}$/.test(hex) ? `<span aria-hidden="true" style="background-color:${hex}"></span>` : "";
      return { title: c.title, tool: turn, html: `<div class="md swatch">${patch}<div><b>${esc(name)}</b><br><code>${esc(hex)}</code><br>${esc(rgb)}</div></div>` };
    }
    if (c.kind === "proof") {
      const undo = id => id ? `<button class="btn" type="button" data-say="undo job ${esc(id)}">Undo</button>` : "";
      const proofs = [];
      const rows = c.rows.map((r, i) => {
        const number = i + 1, heading = r.job ? `<h3>${esc(r.job)} ${undo(r.undo)}</h3>` : "";
        if (r.proof) proofs.push(`<p id="proof-${number}" tabindex="-1"><b>${number}.</b> ${esc(r.proof)}</p>`);
        return heading + `<div class="job-step"><b>${number}. ${esc(r.what)}</b><span class="${r.state === "Checked" ? "verified" : ""}">${esc(r.state)}</span>` +
          (r.reason ? `<small>${esc(r.reason)}</small>` : "") +
          (r.proof ? `<a href="#proof-${number}" aria-label="Proof for step ${number}">See proof</a>` : "") + "</div>";
      }).join("");
      const evidence = proofs.length ? "<h3>What I checked</h3>" + proofs.join("") : "";
      return { title: c.title, tool: copy + undo(c.undo), html: `<div class="md job-proof">${rows}${evidence}${md(c.body)}</div>` };
    }
    if (c.kind === "flashcard") {
      const grade = c.back ? '<button class="btn" data-say="mark flashcard wrong">Wrong</button><button class="btn yes" data-say="mark flashcard right">Right</button>' : "";
      return { title: c.title, side: c.position, tool: turn, html: `<div class="confirm flashcard">
        <span>${c.back ? "Answer" : "Question"}</span>
        <p dir="auto" aria-live="polite">${esc(c.face)}</p>
        <span dir="auto">Source · ${esc(c.source)}</span>
        <div><button class="btn${c.back ? "" : " yes"}" data-say="flip the flashcard" data-hold="flip">${c.back ? "Flip back" : "Flip"}</button>
        ${grade}<button class="btn" data-say="skip flashcard">Skip</button></div></div>` };
    }
    if (c.kind === "video-captions") return captionEditor(c, turn);
    if (c.kind === "voice") {
      const notes = c.text.trim().split("\n\n").map(note => {
        const [who, ...lines] = note.split("\n");
        return `<p dir="auto"><strong>${esc(who)}</strong></p>` + lines.map(line => `<p class="letter" dir="auto">${esc(line)}</p>`).join("");
      });
      return { title: c.title, tool: turn, html: `<div class="md">${notes.join("<hr>")}</div>` };
    }
    if (c.kind === "email") {
      return { title: c.title, tool: turn, html: `<dl class="mail"><dt>To</dt><dd dir="auto">${esc(c.to || "")}</dd><dt>Subject</dt><dd dir="auto">${esc(c.title)}</dd></dl><div class="letter">${esc(c.text)}</div>` };
    }
    if (c.kind === "inbox") {
      const part = (name, rows) => rows.length ? `<section><h3>${name}</h3>${rows.join("")}</section>` : "";
      const line = (r) => `<p dir="auto"><b><bdi>${esc(r.who)}</bdi></b> ${esc(r.what)}</p>`;
      return { title: c.title, tool: turn, key: c.key, html: `<div class="inbox">${c.note ? `<p class="done">${esc(c.note)}</p>` : ""}` +
        part(c.replies.length === 1 ? "The reply I'd send" : `The ${c.replies.length} replies I'd send`, c.replies.map((r) => `<div class="reply"><small dir="auto">To ${esc(r.to)}</small><b dir="auto">${esc(r.about)}</b><div class="letter" dir="auto">${esc(r.text)}</div></div>`)) +
        part("Needs you", c.yours.map(line)) + part(`Newsletters I'd put away`, c.away.map(line)) + (c.note || c.replies.length + c.yours.length + c.away.length ? "" : '<p class="empty">Nothing needs you.</p>') + "</div>" };
    }
    if (c.kind === "person") {
      const row = (r) => `<li dir="auto">${esc(r.what)}${r.when ? `<small>${esc(r.when)}</small>` : ""}</li>`;
      return { title: c.title, tool: turn, key: c.key, html: `<div class="person">${c.gist ? `<p class="gist" dir="auto">${esc(c.gist)}</p>` : ""}` +
        c.parts.map((p) => `<section><h3>${esc(p.title)}</h3><ul>${p.rows.map(row).join("")}</ul></section>`).join("") + "</div>" };
    }
    if (c.kind === "phone") {
      const n = c.qr.length, dark = c.qr.map((row, y) => [...row].map((on, x) => on === "1" ? `M${x + 4} ${y + 4}h1v1h-1z` : "").join("")).join("");
      return { title: c.title, tool: turn, html: `<div class="scan"><svg viewBox="0 0 ${n + 8} ${n + 8}" role="img" aria-label="Code for your phone's camera"><path d="${dark}"/></svg><div class="md">${md(c.text)}</div></div>` };
    }
    if (c.kind === "touched") return { title: c.title, side: c.text, tool: turn, key: c.shot, html: `<div class="shot"><img src="${DEMO ? demoShot() : `/api/guard-photo?id=${encodeURIComponent(c.shot)}`}" alt="Whoever sat there"></div>` };
    if (c.kind === "walk") return Walk.card(c, turn);
    if (c.kind === "board") {
      return { title: c.title, tool: `${turn}<button class="btn" data-say="draw it again">Again</button>`, key: c.key, html: Board.html(c), after: (body) => Board.at(body, c, c.at, !c.over) };
    }
    if (c.kind === "mindmap") return { title: c.title, tool: turn, key: c.key, html: MindMap.html(c), after: (body) => MindMap.at(body, c) };
    if (c.kind === "black_out") return blackoutReview(c, turn);
    if (c.kind === "media") {
      const url = "/api/edited?key=" + encodeURIComponent(c.preview);
      const image = c.video ? `<video controls muted playsinline preload="none" poster="${url}" src="${url}&amp;video=1" aria-label="Edited video"></video>`
        : `<img src="${url}" alt="Edited photo">`;
      return { title: c.title, side: c.text, tool: turn, key: c.key, html: `<figure class="media-edit">${image}<figcaption dir="auto">${esc(c.name)}</figcaption></figure>` };
    }
    if (c.kind === "signing") {
      const url = "/api/signing?key=" + encodeURIComponent(c.preview);
      return { title: c.title, tool: turn, key: c.key, html: `<figure class="signing" data-preview="${esc(c.preview)}"><img src="${url}" alt="The page with your signature on it"><div><img src="${url}&amp;near=1" alt="Your signature, close up"><figcaption dir="auto">${esc(c.name)}</figcaption>
        <p>Nothing is saved yet. Say “a bit higher”, “bigger” or “on page 2” to move it.</p><button class="btn" data-say="save the signed copy">Save a signed copy</button> <button class="btn" data-say="no">Leave it</button></div></figure>` };
    }
    if (c.kind === "file-review") {
      return { title: c.title, tool: turn, key: c.review, html: '<div class="file-review">Preparing the list…</div>',
        after: (body) => reviewFiles(body, c.review) };
    }
    if (c.kind === "photo-review") {
      return { title: c.title, tool: turn, key: c.review, html: '<div class="photo-review">Preparing local previews…</div>',
        after: (body) => reviewPhotos(body, c.review) };
    }
    if (c.kind === "pictures") {
      return { title: c.title, tool: turn, key: c.key, html: Pics.html(c), after: (body) => Pics.at(body, c) };
    }
    if (c.kind === "video") {
      const v = c.items[c.at || 0], next = c.items.length > (c.at || 0) + 1 ? '<button class="btn" data-say="next video">Next video</button>' : "";
      return { title: v.title, side: v.by, tool: turn + next, html: Film.html(c), after: (body) => Film.at(body, c) };
    }
    if (c.kind === "rewind") return { title: c.title, tool: turn, key: c.key, html: Rewound.html(c), after: (body) => Rewound.at(body, c) };
    if (c.kind === "replay") return { title: c.title, tool: turn, key: c.key, html: Replay.html(c), after: (body) => Replay.at(body, c) };
    if (c.kind === "model") return { title: c.title, tool: `${turn}<button class="btn" data-say="${c.apart ? "put it back together" : "take it apart"}">${c.apart ? "Put it together" : "Take it apart"}</button>`, html: solid.html(), after: (body) => solid.after(body) };
    if (c.kind === "design") return Workshop.card(c, turn);
    if (c.kind === "lab") return Lab.card(c, turn);
    if (c.kind === "place") return Place.card(c, turn);
    if (c.kind === "globe") return { title: c.title, tool: turn, html: `<div class="whereabouts">${Globe.html(c)}</div>` };
    if (c.kind === "mission") return { title: c.title, side: c.mission.when, tool: turn, html: Mission.html(c), after: (body) => Mission.after(body, c) };
    if (c.kind === "thread") return Thread.card(c, turn);
    if (c.kind === "heavens") return { title: c.title, tool: turn, html: Heavens.html(c) };
    if (c.kind === "planes") return { title: c.title, tool: turn, html: Planes.html(c) };
    if (c.kind === "chess") return { title: c.title, side: c.state, tool: ChessBoard.tools(c), html: ChessBoard.html(c), after: (body) => ChessBoard.after(body) };
    if (c.kind === "missed") {
      return { title: c.title, side: c.when, tool: turn, key: c.key, html: `<div class="missed"><p>${esc(c.text)}</p><button class="btn" data-say="play that line again">Play it again</button></div>` };
    }
    if (c.kind === "project") return Projects.card(c, turn);
    if (c.kind === "gadget") return Gadget.card(c, turn);
    if (c.kind === "preview") return Projects.preview(c, turn);
    if (c.kind === "compare_folders") {
      const { paths, rows, same, page, pages } = JSON.parse(c.text);
      const heading = paths.map((path, i) => `<th scope="col"><b>${i ? "There" : "Here"}</b><br><bdi>${esc(path)}</bdi></th>`).join("");
      const cell = ([label, count, names]) => `<td><small>${esc(label)} · ${count}</small>${names.map(n => `<div><bdi>${esc(n)}</bdi></div>`).join("") || "—"}</td>`;
      const body = rows.map(row => `<tr>${row.map(cell).join("")}</tr>`).join("");
      const more = pages > 1 ? ` · Page ${page} of ${pages} · Say “next folder page” or “previous folder page”` : "";
      const html = `<p>The same · <b>${same}</b>${more}</p><table><thead><tr>${heading}</tr></thead><tbody>${body}</tbody></table>`;
      return { title: c.title, tool: turn, html: `<div class="md comparison">${html}</div>` };
    }
    if (c.kind === "compare_documents") {
      // Quotes and names are literal text. Never run the Markdown or action parsers over them.
      const { names, summary, rows } = JSON.parse(c.text);
      const heading = names.map((name, i) => `<th scope="col"><b>${i ? "Newer" : "Older"}</b><br><bdi>${esc(name)}</bdi></th>`).join("");
      const cell = (label, place, text) => `<td><small>${esc(label)}${place ? " · " + esc(place) : ""}</small><div dir="auto">${esc(text || "—")}</div></td>`;
      const body = rows.map((row, i) => {
        const label = (i + 1) + ". " + row.kind;
        return `<tr${i + 1 === c.at ? ' class="here" aria-current="true"' : ""}>${cell(label, row.old_at, row.old)}${cell(label, row.new_at, row.new)}</tr>`;
      }).join("");
      const table = `<table><thead><tr>${heading}</tr></thead><tbody>${body}</tbody></table>`;
      return { title: c.title, tool: turn, follow: ".here", html: `<div class="md comparison"><p>${esc(summary)}</p>${table}</div>` };
    }
    if (c.kind === "timeline") {
      return { title: c.title, tool: turn, html: `<div class="md"><img style="width:100%" src="${esc(c.figures[0])}" alt="Timeline"></div>` };
    }
    if (c.kind === "lab_results") {
      const graph = c.figures.map((p) => `<img style="width:100%" src="${esc(p)}" alt="Measured points and fitted lines">`).join("");
      return { title: c.title, tool: turn, html: `<div class="md">${graph}${md(c.text)}</div>` };
    }
    if (c.kind === "sources") {
      // Keep the author's spelling and spacing. Even Markdown in a quote is just text.
      return { title: c.title, tool: copy, html: `<div class="md" dir="auto" style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(c.text)}</div>` };
    }
    if (c.kind === "reading") {
      const rows = c.rows.map((r) => `<p${r.head ? ' class="head"' : ""}>${r.who ? `<b class="who">${esc(r.who)}</b>` : ""}${r.lines.map((l) => `<span${l.now ? ' class="here" aria-current="true"' : l.read ? ' class="read"' : ""}>${esc(l.text)}</span>`).join(" ")}</p>`).join("");
      const keys = [["go back a bit", "Back"], c.reading ? ["pause reading", "Pause"] : ["carry on reading", "Carry on"], ["skip ahead", "Skip"]];
      return { title: c.title, side: c.side, tool: turn, follow: ".here", html: `<div class="aloud">${rows}</div><div class="aloud-foot"><span class="span"><i style="left:0;right:${100 - pct(c.progress)}%"></i></span>` +
        `${c.progress < 100 ? keys.map(([say, name]) => `<button class="btn small" data-say="${say}">${name}</button>`).join("") : ""}</div>` };
    }
    return { title: c.title, tool: copy, html: `<div class="md${c.kind === "briefing" ? " briefing" : ""}">${md(c.text)}</div>` };
  },
  system() {
    const s = data.system;
    if (!s) return { title: "System", html: '<p class="empty">Reading the computer.</p>' };
    const row = (name, v) => v == null ? "" : `<div class="row"><b>${name}</b><span class="fig">${Math.round(v)}%</span><span class="span${v > 85 ? " high" : ""}"><i style="left:0;right:${100 - pct(v)}%"></i></span></div>`;
    const up = s.uptime ? `${Math.floor(s.uptime / 3600)} h ${Math.floor((s.uptime % 3600) / 60)} min` : "";
    return {
      title: s.host || "This computer", html: `<div class="rows">${row("Processor", s.cpu)}${row("Memory", s.ram)}${row("Disk", s.disk)}` +
        `${s.battery == null ? "" : row(s.plugged ? "Battery, charging" : "Battery", s.battery)}${up ? `<div class="row"><span class="soft">On for</span><span class="soft fig">${up}</span></div>` : ""}</div>`,
    };
  },
  models() {
    return {
      title: "Which model does what",
      html: `${usageRows()}<div class="rows jobs">${data.routes.map((r) => `<div class="row${hud.route === r.name ? " on" : ""}"><b>${esc(r.title)}</b><span>${esc(r.by)}</span>` +
        `<span class="soft">${esc(r.about)}</span><span class="soft">${esc(r.how)}</span></div>`).join("")}</div>`,
    };
  },
  log() {
    return {
      title: "Conversation",
      html: data.log.length ? `<div class="talk">${data.log.map((e) => `<div class="${e.kind}"><small>${esc(e.who)}${e.meta ? `, ${esc(e.meta)}` : ""}</small><p dir="auto">${esc(e.text)}</p></div>`).join("")}</div>`
        : '<p class="empty">Nothing said yet.</p>', bottom: true,
    };
  },
  needs() {
    const { items, sure } = data.lists.needs;
    return { title: items.length ? needsTitle(items.length) : "Needs you", html: items.length ? needsRows(items) + '<p class="need-rest">Everything else can wait.</p>' : `<p class="empty">${needsNone(sure)}</p>` };
  },
  timers() {
    const t = data.lists.timers;
    return {
      title: "Reminders",
      html: t.length ? `<div class="rows">${t.map((r) => `<div class="row"><b dir="auto">${esc(timerName(r))}</b><span class="fig" data-due="${esc(r.due)}">${left(r.due)}</span></div>`).join("")}</div>`
        : '<p class="empty">Nothing set. Try “set a timer for ten minutes”.</p>',
    };
  },
  pipelines() {
    const p = data.lists.pipelines;
    return {
      title: "Routines",
      html: p.length ? `<div class="rows">${p.map((r) => `<div class="row"><b>${esc(r.name)}</b>${r.run ? `<button class="btn small" data-say="${esc(r.run)}">Run</button>` : `<span class="soft">${r.steps} ${r.steps === 1 ? "step" : "steps"}</span>`}` +
        `<span class="soft">${esc(r.triggers.map((x) => `“${x.replace(/[{}]/g, "")}”`).join(", "))}</span></div>`).join("")}</div>`
        : '<p class="empty">None learned yet. They appear as you repeat things.</p>',
    };
  },
};

/* What he can do (guide.py): every topic with a few things to say, or one topic in full. */
const SAMPLES = 3;
const tryIt = (s) => `<li><button type="button" data-try="${esc(s)}">“${esc(s)}”</button></li>`;
PANEL.guide = (stage) => {
  const topics = data.guide ? data.guide.topics : [], at = (stage.guide || {}).topic || "", one = topics.find((t) => t.key === at);
  if (!topics.length) return { title: PANEL_NAMES.guide, html: '<p class="empty">One moment.</p>' };
  const tab = (key, name) => `<button type="button" data-topic="${esc(key)}" aria-pressed="${(one ? at : "") === key}">${esc(name)}</button>`;
  const tabs = `<nav class="topics" aria-label="Topics">${tab("", "Everything")}${topics.map((t) => tab(t.key, t.title)).join("")}</nav>`;
  if (one) {
    return { title: PANEL_NAMES.guide, html: `${tabs}<div class="guide one">${one.items.map((f) => `<section><h3>${esc(f.can)}${f.new && at !== "untried" ? "<small>Not tried yet</small>" : ""}</h3>` +
      `${f.more ? `<p>${esc(f.more)}</p>` : ""}<ul>${f.say.map(tryIt).join("")}</ul></section>`).join("")}</div>` };
  }
  return { title: PANEL_NAMES.guide, html: `${tabs}<div class="guide">${topics.filter((t) => t.key !== "untried").map((t) => {
    const more = t.items.length - SAMPLES;
    return `<section><h3>${esc(t.title)}</h3><ul>${t.items.slice(0, SAMPLES).map((f) => tryIt(f.say[0])).join("")}</ul>` +
      `${more > 0 ? `<button class="more" type="button" data-topic="${esc(t.key)}">${more} more</button>` : ""}</section>`;
  }).join("")}</div>` };
};

/* ---------------- drawing them ---------------- */
const drawn = {};  // panel -> what is on screen now, so unchanged ones are left alone (scroll, selection)
function renderStage() {
  const byKeys = $("stage").contains(document.activeElement) && Easy.byKeys(document.activeElement);  // whoever is in a panel that goes is put in the next
  const s = hud.stage, box = $("stage"), open = s.panels, self = document.querySelector(".self"), was = self.getBoundingClientRect();
  tint(s.colour); document.body.dataset.colour = s.colour;
  if (s.colour[0] === "#") document.body.style.setProperty("--own", `rgb(${TONES[s.colour][1]})`);
  solid.stage(s); Place.stage(s);
  document.body.classList.toggle("on-mission", open.length === 1 && open[0] === "card" && !!s.card && s.card.kind === "mission");  // alone on the display it has the whole of it
  $("scene").classList.toggle("showing", open.length > 0);
  box.dataset.count = open.length;
  const were = new Map([...box.children].map((el) => [el.dataset.panel, el.getBoundingClientRect()])), fresh = [];
  const reading = s.card && (s.card.key || s.card.title), turned = were.has("card") && open.includes("card") && box.reading !== reading;
  box.reading = reading;
  if (turned) { absorb(box.querySelector('[data-panel="card"]')); fresh.push(box.querySelector('[data-panel="card"]')); }
  const lead = s.focus || (s.guide && s.guide.newest && !open.includes("view") ? "guide" : null) || ["view", "card", "settings", "guide", "task", "log"].find((p) => open.includes(p)) || open[0];
  const order = [...open].sort((a, b) => (b === lead) - (a === lead));
  for (const el of [...box.children]) if (!open.includes(el.dataset.panel)) { absorb(el); delete drawn[el.dataset.panel]; el.remove(); }
  // One big thing stands beside him. Several small ones stand either side, with him between them.
  const big = ["view", "card", "guide", "settings"].includes(lead) || !!s.focus, flanked = order.length > 1 && order.length < 5 && !big && $("match").hidden;
  $("scene").classList.toggle("flanked", flanked);
  order.forEach((name, i) => {
    let el = box.querySelector(`[data-panel="${name}"]`);
    if (!el) {
      el = document.createElement("article");
      el.className = "panel"; el.dataset.panel = name; el.tabIndex = -1; el.setAttribute("role", "region");
      el.innerHTML = `<header><h2></h2><small></small><span class="tool"></span><button class="x" type="button" aria-label="Close">${svg(STEP_ICON.failed)}</button></header><div class="body"></div>`;
      fresh.push(el);
    }
    // moved without starting a video again, where the browser can
    if (box.children[i] !== el) box[el.isConnected && box.moveBefore ? "moveBefore" : "insertBefore"](el, box.children[i] || null);
    el.classList.toggle("main", name === lead);
    el.classList.toggle("wide", order.length < 3 || (name === lead && (big || order.length === 3)) || (order.length === 4 && big && i === 3));
    el.dataset.side = i % 2 ? "left" : "right";
    el.classList.toggle("tall", flanked && i + 2 > order.length - 1 && i < 2);
    el.classList.toggle("live", !!s.task && s.task.state === "working" && (name === "task" || name === "view"));
    drawPanel(name, el);
  });
  threads();
  if (was.width) glide(self, { left: was.left + (was.width - self.offsetWidth) / 2, top: was.top });
  box.classList.toggle("flowing", fresh.length > 0 && !still.matches && box.scrollHeight <= box.clientHeight);  // let large panels scroll even as they open
  clearTimeout(box.flow); box.flow = setTimeout(() => box.classList.remove("flowing"), 900);
  for (const el of box.children) if (!fresh.includes(el) && were.has(el.dataset.panel)) glide(el, were.get(el.dataset.panel));
  fresh.forEach((el, i) => emerge(el, i * 90));
  Easy.keep($("shelf"), () => { $("shelf").innerHTML = Object.entries(PANEL_NAMES).filter(([p]) => p !== "settings" && (!["task", "view", "card", "guide"].includes(p) || s[p]))
    .map(([p, n]) => `<button type="button" data-panel="${p}" aria-pressed="${open.includes(p)}">${n}</button>`).join(""); });
  if (byKeys && !box.contains(document.activeElement)) (box.firstElementChild || $("ask-input")).focus({ preventScroll: true });
}
function drawPanel(name, el = document.querySelector(`.panel[data-panel="${name}"]`)) {
  if (!el) return;
  const p = PANEL[name](hud.stage), key = JSON.stringify(p);
  if (drawn[name] === key) return p.after?.(el.querySelector(".body"));  // the same drawing, further on
  drawn[name] = key;
  el.querySelector("h2").dir = "auto"; el.querySelector("h2").textContent = p.title; el.setAttribute("aria-label", p.title);
  el.querySelector("small").textContent = p.side || "";
  const body = el.querySelector(".body"), held = body.contains(document.activeElement) && document.activeElement.dataset.hold;
  Easy.keep(el, () => {
    el.querySelector(".tool").innerHTML = p.tool || ""; body.innerHTML = p.html;
    if (held) body.querySelector(`[data-hold="${CSS.escape(held)}"]`)?.focus({ preventScroll: true });  // whoever goes by keyboard stays where they were
  });
  p.after?.(body);
  if (p.bottom) body.scrollTop = body.scrollHeight;
  if (el.isConnected) threads();
  const at = p.follow && body.querySelector(p.follow);  // what is being read stays in the middle
  if (at) body.scrollTop += at.getBoundingClientRect().top - body.getBoundingClientRect().top - (body.clientHeight - at.offsetHeight) / 2;
}

/* Never send a line through the command box. Every edit belongs to one revision of one local video. */
function captionEditor(c, turn) {
  const end = c.start + c.lines.length;
  const input = (id, label) => `<input data-name="${id}" aria-label="${label}" placeholder="${label}" dir="auto" maxlength="60" autocomplete="off">`;
  const toggle = (id, label) => `<label><input type="checkbox" data-style="${id}"${c.style[id] ? " checked" : ""}> ${label}</label>`;
  const button = (id, label, disabled = false) => `<button type="button" class="btn${id === "burn" ? " yes" : ""}" data-caption="${id}"${disabled ? " disabled" : ""}>${label}</button>`;
  const rows = c.lines.map(([a, b, words], i) =>
    `<label class="cue"><span><b>${c.start + i + 1}</b> ${esc(a)} – ${esc(b)}</span>
     <textarea data-line="${i}" dir="auto" rows="2" maxlength="180" spellcheck="false" autocomplete="off">${esc(words)}</textarea></label>`).join("");
  const languages = c.languages.map(name => `<option value="${esc(name)}">${esc(name[0].toUpperCase() + name.slice(1))}</option>`).join("");
  const html = `<div class="caption-editor" data-revision="${esc(c.revision)}">
    <div class="caption-control"><div>${button("back", "Previous", !c.start)}
    <span>${c.start + 1}–${end} of ${c.total}</span>${button("next", "Next", end === c.total)}${button("edit", "Apply edits")}</div>
    <div>${input("old", "Find name")}${input("new", "Replace everywhere")}</div>
    <div>${toggle("big", "Larger")}${toggle("yellow", "Yellow")}${toggle("top", "At the top")}<small>Video copy only</small></div>
    <div><select aria-label="Translate captions into"><option value="">Language</option>${languages}</select>
    ${button("translate", "Translate")}${button("srt", "Save SRT")}${button("burn", "Save video copy")}</div>
    <p role="status">All buttons apply your edits. Translation sends only text to your signed-in model.</p></div>
    ${rows}</div>`;
  return { title: c.title, tool: turn, html, after(body) {
    const box = body.querySelector(".caption-editor");
    if (!box || box.dataset.ready) return;
    box.dataset.ready = "true";
    box.onclick = async event => {
      const action = event.target.closest("[data-caption]")?.dataset.caption;
      if (!action || box.inert) return;
      const status = box.querySelector("[role=status]"), language = box.querySelector("select").value;
      if (action === "translate" && !language) {
        status.textContent = "Choose a language first.";
        return;
      }
      const style = Object.fromEntries([...box.querySelectorAll("[data-style]")].map(x => [x.dataset.style, x.checked]));
      const request = { do: action, revision: c.revision, style, language,
        lines: [...box.querySelectorAll("textarea")].map(x => x.value),
        old: box.querySelector('[data-name="old"]').value, new: box.querySelector('[data-name="new"]').value };
      box.inert = true;
      try {
        const result = await (await post("/api/video-captions", request)).json();
        status.textContent = result.message || "Reopen the captions on this computer.";
        if (result.ok) body.scrollTop = 0;
      } catch {
        status.textContent = "I couldn't save those edits. Try again.";
      } finally {
        box.inert = false;
      }
    };
  }};
}

/* The stage and card history only have a token. Paths are display text in this window alone. */
async function reviewFiles(body, key) {
  const box = body.querySelector(".file-review");
  if (!box || box.dataset.key) return;
  box.dataset.key = key;
  if (WALL || DEMO) { box.textContent = "Open the review in Jarvis’s window."; return; }
  const unavailable = () => { box.textContent = "This list has changed. Say “show the file review” here."; };
  try {
    const page = await get("/api/file-review?key=" + encodeURIComponent(key));
    if (!box.isConnected || hud.stage.card?.review !== key) return;
    const button = (action, name, off) => `<button type="button" class="btn" data-review="${action}"${off ? " disabled" : ""}>${name}</button>`;
    const rows = page.items.map((f, i) => {
      const status = f.selected ? "Move to bin" : f.last ? "Keep · last copy" : "Keep";
      const why = f.suggested ? `<strong>Suggested keeper · ${esc(page.why)}</strong>` : "";
      return `<label><input type="checkbox" data-number="${i}"${f.selected ? " checked" : ""}${f.last ? " disabled" : ""}>` +
        `<span>${i + 1} · ${status} · ${esc(page.size)} ${why}<bdi dir="ltr">${esc(f.path)}</bdi></span></label>`;
    }).join("");
    const end = page.offset + page.items.length;
    const more = page.count > page.items.length ? `<nav>${button("back", "Earlier copies", !page.offset)}` +
      `${page.offset + 1}–${end} of ${page.count}${button("more", "More copies", end >= page.count)}</nav>` : "";
    box.innerHTML = `<nav><b>Set ${page.at + 1} of ${page.total} · ${page.count} identical files</b>` +
      button("previous", "Previous", !page.at) + button("next", "Next set", page.at + 1 >= page.total) +
      `</nav>Tick the copies to move. Leave at least one in each set.${rows}${more}` +
      `<nav><b>${page.selected} selected · ${esc(page.amount)}</b><button type="button" class="btn yes" data-say="review selected files"${page.selected ? "" : " disabled"}>Review selected files</button></nav>`;
    async function choose(action, n) {
      box.querySelectorAll("button, input").forEach(el => { el.disabled = true; });
      try {
        const response = await post("/api/file-review", { key, do: action, n });
        if (!(await response.json()).ok) unavailable();
      } catch { unavailable(); }
    }
    box.onchange = ({ target }) => choose(target.checked ? "tick" : "untick", +target.dataset.number);
    box.onclick = ({ target }) => { if (target.dataset.review) choose(target.dataset.review); };
  } catch { unavailable(); }
}

// Only the local window requests pixels. Neither the event stream nor card history contains the document.
function blackoutReview(c, turn) {
  if (WALL || DEMO) return { title: c.title, html: "" };
  return {
    title: c.title, tool: turn, key: c.token,
    html: `<div class="blackout">
      <div class="bo-tools">
        <button class="btn" data-prev aria-label="Previous page">‹</button>
        <label>Page <input type="number" min="1" max="${c.pages}" value="${c.first + 1}"> / ${c.pages}</label>
        <button class="btn" data-next aria-label="Next page">›</button>
        <button class="btn" data-match>Next marked page</button>
        <button class="btn" data-result>Show result</button><button class="btn" data-zoom>Zoom in</button>
      </div>
      <p role="status">Loading preview…</p>
      <div class="bo-paper"><canvas aria-label="Review the areas to black out"></canvas></div>
      <p>Drag to add a box. Click a mark to keep or hide that match everywhere. Check each page, then say yes to save a copy or no to cancel.</p>
      <p>${esc(c.text)}</p>
    </div>`,
    after(body) {
      const box = body.querySelector(".blackout");
      if (!box || box.dataset.ready) return;
      box.dataset.ready = "yes";
      const canvas = box.querySelector("canvas"), ctx = canvas.getContext("2d"), info = box.querySelector('[role="status"]');
      const input = box.querySelector("input"), prev = box.querySelector("[data-prev]"), next = box.querySelector("[data-next]");
      const match = box.querySelector("[data-match]");
      const result = box.querySelector("[data-result]"), zoom = box.querySelector("[data-zoom]");
      let page = c.first, view, img, busy = false, final = false, start;
      const tell = async (action, more) => {
        const response = await post("/api/black-out", { token: c.token, page, do: action, revision: view?.revision, ...more });
        const data = await response.json();
        if (!data.ok) throw Error();
        return data;
      };
      const paint = () => {
        ctx.drawImage(img, 0, 0);
        ctx.lineWidth = Math.max(1, canvas.width / 420);
        for (const [, [x,y,r,b], on] of view.marks) {
          if (final && !on) continue;
          ctx.fillStyle = final ? "black" : on ? "rgba(253,170,34,.4)" : "rgba(15,160,127,.10)";
          ctx.fillRect(x, y, r-x, b-y);
          if (!final) {
            ctx.strokeStyle = on ? "#b24000" : "#007b68";
            ctx.setLineDash(on ? [] : [6, 5]);
            ctx.strokeRect(x, y, r-x, b-y);
          }
        }
      };
      const load = async (action, more) => {
        if (busy) return;
        busy = true;
        for (const b of box.querySelectorAll("button,input")) b.disabled = true;
        info.textContent = "Checking marks…";
        try {
          view = await tell(action, more);
          img = new Image();
          img.src = "data:image/png;base64," + view.image;
          await img.decode();
          if (!box.isConnected) return;
          [canvas.width, canvas.height] = view.size;
          paint();
          await tell("seen", { ticket: view.ticket });
          info.textContent = view.count ? `${view.count} selected in this file · orange will go · dashed green stays` : "Nothing selected. Draw a box to mark an area.";
          input.value = page + 1;
          input.disabled = result.disabled = zoom.disabled = busy = false;
          prev.disabled = page === 0;
          next.disabled = page === c.pages - 1;
          match.disabled = !view.marked.some(n => n !== page);
        } catch {
          canvas.width = 0;
          info.textContent = "Preview unavailable or expired. Ask again to start over.";
        }
      };
      const go = n => {
        if (busy) return;
        page = Math.min(c.pages - 1, Math.max(0, Math.trunc(n) || 0));
        load("page");
      };
      match.onclick = () => go(view.marked.find(n => n > page) ?? view.marked[0]);
      prev.onclick = () => go(page - 1);
      next.onclick = () => go(page + 1);
      input.onchange = () => go(+input.value - 1);
      result.onclick = () => {
        final = !final;
        result.textContent = final ? "Edit marks" : "Show result";
        paint();
      };
      zoom.onclick = () => { zoom.textContent = canvas.classList.toggle("large") ? "Fit page" : "Zoom in"; };
      const point = e => {
        const r = canvas.getBoundingClientRect();
        return [Math.max(0, Math.min(canvas.width, Math.round((e.clientX-r.left)*canvas.width/r.width))),
          Math.max(0, Math.min(canvas.height, Math.round((e.clientY-r.top)*canvas.height/r.height)))];
      };
      canvas.onpointerdown = e => {
        if (busy || final || e.button !== 0 || !e.isPrimary) return;
        canvas.setPointerCapture(e.pointerId);
        start = point(e);
      };
      canvas.onpointermove = e => {
        if (!start || !e.isPrimary) return;
        const [x,y] = point(e);
        paint();
        ctx.fillStyle = "rgba(0,0,0,.7)";
        ctx.fillRect(start[0], start[1], x-start[0], y-start[1]);
      };
      canvas.onpointercancel = () => { start = null; if (!busy) paint(); };
      canvas.onpointerup = e => {
        if (!start || !e.isPrimary) return;
        const [a,b] = start, [x,y] = point(e);
        start = null;
        paint();
        if (Math.abs(a-x) > 2 && Math.abs(b-y) > 2) {
          load("add", { box: [Math.min(x,a), Math.min(y,b), Math.max(x,a), Math.max(y,b)] });
        } else {
          const hit = view.marks.slice().reverse().find(([, [l,t,r,d]]) => x >= l && x <= r && y >= t && y <= d);
          if (hit) load("toggle", { group: hit[0] });
        }
      };
      load("page");
    },
  };
}
