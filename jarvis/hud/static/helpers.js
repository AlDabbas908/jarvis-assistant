"use strict";
/* Little pieces of the hologram. The core's own clock moves the threads and brings a finished job home. */
const Helpers = (() => {
  const box = $("helpers"), threads = box.querySelector("svg"), buttons = $("helper-buttons"), panel = $("helper-info"), self = document.querySelector(".self");
  const kinds = { research: "Research", document: "Document", edit: "Media edit", skill: "Skill", plugin: "Plugin", lesson: "Lesson", replay: "Clip", reel: "Highlight reel", preview: "Preview", page: "Page", storage: "Storage", vault: "Vault", errand: "Job", legion: "Legion", design: "Design", tool: "Tool", watch: "Watching", hands: "Hands-free" };
  const states = { running: "Running", waiting: "Waiting", paused: "Paused", asking: "Needs you", failed: "Failed", done: "Done" };
  const nodes = new Map(), limit = 6, more = "more", called = (job) => job.mark ? "Mark " + job.mark : kinds[job.kind];
  let jobs = [], selected = "", confirming = false, sending = false, colour = "", light = null, named = 0;

  // A small copy made once per colour. Sample the same discs and glyphs as holo.js, at the size of a button.
  function miniature() {
    const c = document.createElement("canvas"), g = c.getContext("2d");
    c.width = c.height = 144; g.translate(72, 72); g.globalCompositeOperation = "lighter";
    const tones = core.host === "friday" ? TONES.friday : core.host === "own" ? TONES[core.own && core.own.colour] || TONES.ice : core.host === "edith" ? TONES.edith : core.host === "ultron" ? [[13, 51, 217], [77, 158, 255], [230, 247, 255]] : TONES[hud.stage.colour] || TONES.gold;
    const glow = g.createRadialGradient(0, 0, 0, 0, 0, 64);
    for (const [r, tone, a] of [[0, 2, 1], [.18, 1, .67], [.56, 0, .2], [1, 0, 0]]) glow.addColorStop(r, "rgba(" + tones[tone] + "," + a + ")");
    g.fillStyle = glow; g.fillRect(-64, -64, 128, 128);
    const strokes = Holo.build();
    for (let i = 0; i < strokes.length; i += 12 * 9) {
      const r = strokes[i] * 45, a = strokes[i + 1] + strokes[i + 9] * 1.3, heat = strokes[i + 8];
      if (strokes[i + 10] === 3) continue;
      g.beginPath(); g.arc(0, 0, r, a, a + Math.min(1, strokes[i + 4] * 100 / (r || 1)));
      g.strokeStyle = "rgb(" + tones[heat > .75 ? 2 : heat > .32 ? 1 : 0] + ")";
      g.globalAlpha = Math.min(.94, strokes[i + 6] * .87); g.lineWidth = 1 + strokes[i + 5] * 70; g.stroke();
    }
    return c;
  }

  function make(key) {
    const b = document.createElement("button"), line = document.createElementNS("http://www.w3.org/2000/svg", "g");
    b.type = "button"; b.className = key === more ? "orb more" : "orb"; b.setAttribute("aria-controls", panel.id); b.setAttribute("aria-haspopup", "dialog");
    b.innerHTML = (key === more ? "" : '<canvas width="144" height="144" aria-hidden="true"></canvas>') +
      '<svg viewBox="-25 -25 50 50" aria-hidden="true"><circle class="rim" r="22" pathLength="100"/><circle class="arc" r="22" pathLength="100" stroke-dasharray="100"/></svg><b></b><span></span>';
    line.innerHTML = '<path/><path pathLength="100"/>';
    b.onclick = () => selected === key ? close() : choose(key);
    buttons.append(b); threads.append(line);
    const node = { b, line, arc: b.querySelector(".arc"), x: null };
    nodes.set(key, node);
    return node;
  }

  const home = (job) => job.state === "done" && job.kind !== "errand";  // a longer job stays a while, for what it made
  function set(rows) {
    const now = performance.now();
    jobs = rows.map((j) => ({ ...j, received: now, expires: j.left == null ? Infinity : now + 1000 * j.left }));
    update();
  }

  function update() {
    const shown = jobs.slice(0, limit);
    if (jobs.length > limit) shown.push({ id: more, title: (jobs.length - limit) + " more jobs" });
    const lost = selected && !(selected === more ? shown : jobs).some((j) => j.id === selected);
    if (lost) close();
    for (const [key, n] of nodes) if (!shown.some((j) => j.id === key)) {
      n.b.remove(); n.line.remove(); n.glow?.remove(); nodes.delete(key);
    }
    box.hidden = !jobs.length;
    $("core-spot").classList.toggle("with-helpers", !!jobs.length);
    if (!jobs.length) { $("core-spot").style.marginBlock = ""; return; }
    shown.forEach((job, i) => {
      const { id, state, title } = job, fresh = !nodes.has(id), n = nodes.get(id) || make(id);
      if (fresh && job.mark && job.elapsed < 4 && (state === "running" || state === "waiting") && !calm()) n.launch = performance.now() + 170 * (job.mark - 1);  // not again when the page is loaded afresh
      if (n.job?.state !== state && selected === id) confirming = false;
      n.job = job; n.slot = i;
      n.b.dataset.state = n.line.dataset.state = state === "done" && !home(job) ? "ready" : state || "more";
      n.b.classList.toggle("untimed", state === "running" && job.progress == null);
      n.b.setAttribute("aria-label", id === more ? title : called(job) + ", " + title + ", " + states[state]);
      n.b.classList.toggle("hearing", !!job.listening);
      name(n);
      n.b.querySelector("b").textContent = id === more ? "+" + (jobs.length - limit) : state === "asking" ? "?" : state === "failed" ? "×" : state === "done" && !home(job) ? "✓" : "";
      n.b.disabled = home(job);
      if (home(job) && n.done == null) n.done = performance.now();
    });
    drawPanel();
  }

  /* Its name, and under it how it goes, in a few words. */
  function label(job) {
    if (job.id === more) return "";
    if (job.mark) return called(job);
    const minutes = Math.floor((job.elapsed + (performance.now() - job.received) / 1000) / 60);
    const how = job.kind === "hands" ? job.detail : job.listening ? "Listening" + (minutes ? ", " + minutes + " min" : "") : job.state !== "running" ? states[job.state] : job.steps && job.kind === "errand" ? "Step " + (job.detail.match(/Step (\d+ of \d+)/)?.[1] || job.steps + " of " + job.steps) : job.detail;
    return esc(job.title) + "<small>" + esc(how) + "</small>";
  }

  function name(n) {
    const words = label(n.job);
    if (n.words !== words) n.b.querySelector("span").innerHTML = n.words = words;
  }

  /* A longer job has a page of its own. The others have the few lines beside their light. */
  async function choose(key) {
    const job = jobs.find((j) => j.id === key);
    if (job?.kind !== "errand" && job?.kind !== "hands") return open(key);
    if (DEMO) return demoThread(job);
    try { if ((await (await post("/api/thread", { id: key, do: "show" })).json()).ok) { if (selected) close(); return; } } catch { /* then the few lines */ }
    if (job.kind !== "hands" && jobs.some((j) => j.id === key)) open(key);
  }
  function anchor() { return nodes.get(selected) || nodes.get(more); }
  function open(key) {
    selected = key; confirming = sending = false;
    drawPanel(); position();
    (panel.querySelector("textarea") || panel.querySelector("button")).focus({ preventScroll: true });
  }
  function close() {
    const b = anchor()?.b;
    selected = ""; confirming = sending = false;
    panel.hidden = true; panel.replaceChildren(); panel.key = "";
    b?.setAttribute("aria-expanded", "false");
    if (b && b.isConnected) b.focus({ preventScroll: true });
  }
  const chosen = () => jobs.find((j) => j.id === selected);
  function drawPanel() {
    for (const n of nodes.values()) n.b.setAttribute("aria-expanded", String(!!selected && n === anchor()));
    if (!selected) return;
    const job = chosen(), list = selected === more, head = list ? "Helpers" : called(job) + " · " + states[job.state];
    const key = [selected, job?.state, confirming, job?.listening, job?.ask?.id, job?.files?.join("/"), list && jobs.slice(limit).map((j) => j.id + j.state).join()].join();
    if (panel.key !== key) {
      const focus = panel.contains(document.activeElement), was = panel.querySelector("textarea"), typing = was && was === document.activeElement;
      panel.key = key; panel.hidden = false;
      panel.innerHTML = '<header><span></span><button type="button" aria-label="Close job details">×</button></header><h2 id="helper-title"></h2>';
      panel.querySelector("header span").textContent = head;
      panel.querySelector("button").onclick = close;
      if (list) {
        for (const item of jobs.slice(limit)) {
          const b = document.createElement("button");
          b.type = "button"; b.className = "choice"; b.textContent = item.title;
          const state = document.createElement("small"); state.textContent = called(item) + " · " + states[item.state];
          b.append(state); b.onclick = () => choose(item.id); panel.append(b);
        }
      } else {
        panel.insertAdjacentHTML("beforeend", '<time></time><p class="detail"></p><small></small><div class="going"></div><p role="alert" hidden></p>');
        if (job.said || job.files?.length) came(job);
        if (job.ask) question(job, was);
        if (job.state !== "done" && job.state !== "failed") {
          const f = document.createElement("footer");
          if (confirming) {
            const ask = document.createElement("p");
            ask.textContent = job.listening ? "Stop listening and write up the notes?" : job.kind === "lesson" ? "Stop writing? I'll keep the words for another try." : job.mark ? "Call this one back? The others go on without it." : "Stop this job? Work already done will stay.";
            panel.append(ask);
            f.innerHTML = '<button type="button">Keep going</button><button type="button">Stop now</button>';
            f.firstChild.onclick = () => { confirming = false; drawPanel(); };
          } else f.innerHTML = '<button type="button">' + (job.listening ? "Stop listening" : "Stop job") + '</button>';
          f.lastChild.onclick = () => {
            if (!confirming && chosen().state !== "waiting") { confirming = true; drawPanel(); position(); }
            else stop();
          };
          panel.append(f);
        }
      }
      if (focus) (typing && panel.querySelector("textarea") || !typing && panel.querySelector("footer button") || panel.querySelector("button")).focus({ preventScroll: true });
    }
    $("helper-title").textContent = list ? "More jobs" : job.title;
    if (!list) {
      const since = new Date(job.since * 1000), date = since.toDateString() === new Date().toDateString() ? "" : since.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " ";
      panel.querySelector("time").textContent = (job.state === "waiting" ? "Queued " : "Started ") + date + since.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      panel.querySelector(".detail").textContent = job.detail;
      panel.querySelector("small").textContent = job.state === "running" && !job.steps ? (job.duration ? "Ring estimated from past jobs" : "No time estimate yet") : "";
      const going = panel.querySelector(".going"), words = steps(job);
      if (going.words !== words) going.innerHTML = going.words = words;
    }
  }
  /* How it went, and what it made. */
  function came(job) {
    const at = panel.querySelector(".going");
    if (job.said) { const p = document.createElement("p"); p.className = "said"; p.dir = "auto"; p.textContent = job.said; at.before(p); }
    if (!job.files.length) return;
    const all = document.createElement("div");
    all.className = "made"; all.innerHTML = "<h3></h3>";
    all.firstChild.textContent = (job.files.length > 1 ? "Files" : "File") + (job.where ? ", " + job.where : "");
    job.files.forEach((name, i) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "choice"; b.dir = "auto"; b.textContent = "Open " + name;
      b.onclick = async () => {
        const error = panel.querySelector('[role="alert"]');
        let ok = DEMO;
        error.hidden = true;
        try { if (!DEMO) ok = (await (await post("/api/helpers", { id: job.id, open: i })).json()).ok; } catch { ok = false; }
        if (!ok && b.isConnected) { error.hidden = false; error.textContent = "I couldn't open that file. Check it's still there."; }
      };
      all.append(b);
    });
    at.before(all);
  }
  /* What it has to know, and room for the answer. */
  function question(job, was) {
    const form = document.createElement("form");
    form.className = "asks"; form.dataset.ask = job.ask.id;
    form.innerHTML = '<label for="helper-answer" dir="auto"></label><textarea id="helper-answer" rows="3" maxlength="6000" dir="auto" placeholder="Your answer"></textarea><button>Send answer</button>';
    form.firstChild.textContent = job.ask.q;
    form.onsubmit = (e) => { e.preventDefault(); answer(job, form); };
    form.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
    panel.querySelector(".going").before(form);
    if (was?.form.dataset.ask === job.ask.id) form.querySelector("textarea").value = was.value;  // the job went on meanwhile
  }
  async function answer(job, form) {
    const text = form.querySelector("textarea").value.trim(), b = form.querySelector("button"), error = panel.querySelector('[role="alert"]');
    if (!text || b.disabled) return;
    b.disabled = true; error.hidden = true;
    let ok = DEMO;
    try {
      if (DEMO) set(jobs.map((j) => j.id === job.id ? { ...j, ask: null, state: "waiting", detail: "Waiting for a turn" } : j));
      else {
        const result = await (await post("/api/helpers", { id: job.id, question: job.ask.id, text })).json();
        ok = result.ok;
        if (ok && result.jobs) set(result.jobs);
      }
    } catch { ok = false; }
    if (ok || !form.isConnected) return;
    b.disabled = false; error.hidden = false; error.textContent = "That didn't reach the job. Your words are still here: try again.";
  }
  /* What it is doing this moment, and its steps. */
  function steps(job) {
    if (!job.plan) return "";
    const said = { todo: "To do", doing: "At it now", done: "Done", stuck: "Stopped. Check the steps.", waiting: "Waiting", skipped: "Skipped" };
    return (job.now.length ? '<h3>Just now</h3><ol class="lately">' + job.now.map((n) => "<li><time>" + esc(n.at) + '</time><span dir="auto">' + esc(n.what) + "</span></li>").join("") + "</ol>" : "") +
      '<h3>Steps</h3><ol class="parts">' + job.plan.map((p) => '<li class="' + esc(p.state) + '">' + svg(STEP_ICON[p.state === "stuck" ? "failed" : p.state] || STEP_ICON.todo) + '<span dir="auto">' + esc(p.what) + '<i class="unseen">. ' + (said[p.state] || "") + "</i></span></li>").join("") + "</ol>";
  }
  function position() {
    const n = anchor();
    if (!n || n.x == null) return;
    const w = panel.offsetWidth, h = panel.offsetHeight, right = n.x + n.r + 12, left = n.x - n.r - 12 - w;
    const x = (n.x >= core.x && right + w <= innerWidth - 12) || left < 12 ? right : left;
    panel.style.left = Math.max(12, Math.min(innerWidth - w - 12, x)) + "px";
    panel.style.top = Math.max(12, Math.min(innerHeight - h - 12, n.y - h / 2)) + "px";
  }

  async function stop() {
    if (sending) return;
    const key = selected;
    sending = true; panel.querySelector("footer button:last-child").disabled = true;
    if (DEMO) return demoStop(key);
    try {
      const result = await (await post("/api/helpers", { id: key, confirmed: confirming })).json();
      if (result.jobs) set(result.jobs);
      if (result.ok || key !== selected) return;
    } catch { /* leave the job up until the server says it has stopped */ }
    if (key !== selected) return;
    sending = confirming = false; drawPanel();
    const error = panel.querySelector('[role="alert"]');
    error.hidden = false; error.textContent = "I couldn't stop that job. Check its status and try again.";
    const b = panel.querySelector("footer button"); if (b) b.disabled = false;
  }

  // These buttons follow his light on a fixed layer. Tabbing back from a
  // scrolled panel needs to bring the light back into view as well.
  buttons.addEventListener("focusin", (e) => {
    if (e.target.matches(":focus-visible")) $("core-spot").scrollIntoView({ block: "nearest" });
  });
  addEventListener("pointerdown", (e) => { if (selected && !box.contains(e.target)) close(); }, true);
  addEventListener("keydown", (e) => {
    if (selected && e.key === "Escape" && $("leaving").hidden) {
      e.stopImmediatePropagation();
      if (confirming) { confirming = false; drawPanel(); } else close();
    }
  }, true);

  // One of the legion leaves him: up and out past its place, then back into it, with a streak of light behind.
  function launch(n, now, x, y, r) {
    const t = (now - n.launch) / 1000, at = (e) => {
      const k = 1 - (1 - e) ** 3, dx = n.x - x, dy = n.y - y, swing = Math.sin(Math.PI * k) * r * .62;
      return [x + dx * (k + .2 * Math.sin(Math.PI * e)), y + dy * k - swing];
    };
    const e = Math.max(0, Math.min(1, t / 1.5)), [bx, by] = at(e), size = .16 + .84 * ramp(e, .1, .85);
    if (!n.glow) { n.glow = document.createElement("i"); n.glow.className = "return"; box.append(n.glow); }
    const wide = r * (.7 + 1.5 * e);
    n.glow.style.cssText = "width:" + wide + "px;height:" + wide + "px;transform:translate(" + (x - wide / 2) + "px," + (y - wide / 2) + "px);opacity:" + (t < 0 ? 0 : .55 * (1 - ramp(e, 0, .6)));
    n.b.style.opacity = t < 0 ? "0" : String(ramp(e, 0, .1));
    n.b.style.transform = "translate(" + (bx - n.r).toFixed(1) + "px," + (by - n.r).toFixed(1) + "px) scale(" + size.toFixed(3) + ")";
    const from = Math.max(0, e - .3 * (1 - e) - .06), tail = Array.from({ length: 9 }, (_, i) => at(from + (e - from) * i / 8).map((v) => v.toFixed(1)));
    n.line.classList.add("launch"); n.line.style.opacity = t < 0 ? "0" : String(1 - ramp(e, .75, 1));
    n.path = "M" + tail.join("L");
    for (const p of n.line.children) p.setAttribute("d", n.path);
    if (e < 1) return;
    n.launch = null; n.glow.remove(); n.glow = null;
    n.line.classList.remove("launch"); n.b.style.opacity = n.line.style.opacity = "";
  }

  // Arcs either side of his body. Keep the middle clear for his hands, the timer and his words.
  function frame(now, dt, held) {
    if (jobs.some((j) => now >= j.expires)) {
      jobs = jobs.filter((j) => now < j.expires); update();
      if (!jobs.length) return;
    }
    if (now - named > 15000) { named = now; nodes.forEach(name); }  // the minutes go on without news
    box.hidden = !!(WALL || party.on || core.fell || core.change || core.held || core.enter || waking() || filming() || hud.stage.paper);  // his wallpaper is only him, and a film or the sunrise has the whole window
    if (box.hidden) return;
    const { x, y, r } = core, handX = x + (held?.[0] || 0) * r, handY = y + (held?.[1] || 0) * r;
    const theme = core.host + hud.stage.colour + (core.own ? core.own.colour : "");
    if (colour !== theme) { colour = theme; light = miniature(); }
    const count = nodes.size, side = Math.min(self.clientWidth / 2, sky.up ? Math.max(1.36 * r, Math.min(340, innerWidth * .2)) + 14 : Infinity);
    const d = Math.min(66, Math.max(44, .34 * r));
    // On a short screen the buttons stop shrinking before his light does.
    const wide = Math.min(side - d / 2 - 5, Math.max(r * 1.68, r * 1.27 + d / 2 + 4));
    const room = Math.ceil(Math.ceil(count / 2) * (d + 4) / 2 - r);
    $("core-spot").style.marginBlock = room > 0 ? room + "px" : "";
    // Two lines of text also have to fit before the next light and his status.
    const labelHeight = 42 * Easy.now.text_size / 100;
    const compact = side < 165 || r * 1.38 < d + labelHeight || r * 1.9 < (Math.ceil(count / 2) - 1) * (d + labelHeight);
    box.classList.toggle("compact", compact); box.style.setProperty("--diameter", d + "px"); box.style.setProperty("--name", Math.round(Math.max(96, Math.min(172, 2 * (side - wide) - 8))) + "px");
    for (const n of nodes.values()) {
      const { job, slot, b, line } = n, right = slot % 2 === 0, rows = Math.floor((count + Number(right)) / 2);
      const u = rows === 1 ? -.35 : (Math.floor(slot / 2) / (rows - 1) - .5) * 2;
      const h = rows === 2 ? Math.max(.69 * r, d / 2 + 2) : Math.max(.94 * r, (rows - 1) * (d + (compact ? 4 : labelHeight)) / 2);
      const tx = x + (right ? 1 : -1) * (wide - Math.min(.27 * r, wide * .16) * u * u), ty = y + u * h;
      const ease = n.x == null || calm() ? 1 : 1 - Math.exp(-dt * 16);
      n.x = ease === 1 ? tx : n.x + (tx - n.x) * ease; n.y = ease === 1 ? ty : n.y + (ty - n.y) * ease; n.r = d / 2;
      if (n.colour !== colour && job.id !== more) {
        const g = b.querySelector("canvas").getContext("2d"); g.clearRect(0, 0, 144, 144); g.drawImage(light, 0, 0); n.colour = colour;
      }
      const elapsed = job.elapsed + (now - job.received) / 1000;
      const fraction = job.state === "running" && job.duration && !job.steps ? Math.min(.95, elapsed / job.duration) : job.progress;
      n.arc.toggleAttribute("hidden", !fraction);
      if (fraction) n.arc.setAttribute("stroke-dashoffset", (100 - fraction * 100).toFixed(2));

      if (n.launch && !home(job)) { launch(n, now, handX, handY, r); continue; }
      const age = (now - n.done) / 1000, done = home(job), fly = done && !calm() ? ramp(age, .3, 1.6) : 0;
      if (done) {
        b.style.opacity = line.style.opacity = String(1 - ramp(age, .8, 1.55));
        if (!calm() && !n.glow) { n.glow = document.createElement("i"); n.glow.className = "return"; box.append(n.glow); }
        if (n.glow) {
          const size = r * (held ? .8 : 1.65);
          n.glow.style.cssText = "width:" + size + "px;height:" + size + "px;transform:translate(" + (handX - size / 2) + "px," + (handY - size / 2) + "px);opacity:" + (calm() ? 0 : .32 * ramp(age, .8, 1.55) * (1 - ramp(age, 1.55, 2.65)));
        }
      }
      const bx = n.x + (handX - n.x) * fly, by = n.y + (handY - n.y) * fly - r * .65 * fly * (1 - fly);
      b.style.transform = "translate(" + (bx - d / 2).toFixed(1) + "px," + (by - d / 2).toFixed(1) + "px) scale(" + (1 - .72 * fly) + ")";
      const dx = bx - handX, dy = by - handY, len = Math.hypot(dx, dy) || 1;
      const start = Math.min(.84 * r * (held?.[2] || 1), len * .64) / len, end = Math.max(start, 1 - .44 * d / len);
      const path = "M" + [handX + dx * start, handY + dy * start].map(Math.round) + "Q" + [handX + dx * (start + end) / 2, handY + dy * (.33 * start + .67 * end) - r * .08, handX + dx * end, handY + dy * end].map(Math.round);
      if (n.path !== path) { n.path = path; for (const p of line.children) p.setAttribute("d", path); }
    }
    if (selected) position();
  }
  /* The same jobs as a list, for the command centre: how far along each is, or null when that can't be told. */
  const rows = () => jobs.map((j) => ({ title: j.title, detail: j.detail, state: j.state, fraction: j.state === "running" && j.duration && !j.steps ? Math.min(.95, (j.elapsed + (performance.now() - j.received) / 1000) / j.duration) : j.progress }));
  return { set, frame, rows, get active() { return !!jobs.length; }, get flying() { for (const n of nodes.values()) if (n.launch) return true; return false; } };
})();
