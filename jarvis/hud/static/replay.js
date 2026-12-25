"use strict";
/* A clip he goes through after a match (jarvis/replays.py). The card says which moment is up and what the clip is to do: it runs up to the
   moment, stops there, and brackets close in on what he is talking about. Under it, the whole clip with its moments. */

const Replay = {
  video: null, card: null, i: null, stop: null, order: null, done: 0, low: null, tick: 0,
  kinds: { good: ["Well played", '<circle cx="12" cy="12" r="6.5"/>'], mistake: ["Mistake", '<path d="M6 6l12 12M18 6L6 18"/>'], turning: ["Turning point", '<path d="M12 4v16"/>'],
    chance: ["Missed chance", '<path d="M12 4.5l7.5 7.5-7.5 7.5L4.5 12z"/>'] },
  clock: (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`,
  left(c, at) { return 100 * Math.min(1, Math.max(0, (at - c.from) / Math.max(0.1, c.seconds - c.from))); },
  tell(what, n) { if (!DEMO) post("/api/replay", { key: this.card.key, do: what, n }).catch(() => linked(false)); },

  html(c) {
    if (WALL) return `<div class="md">${md(c.text)}</div>`;  // the clip runs in one place only
    const n = c.motion.length, bar = (v, i, down) => { const h = 1 + v * 0.19; return `M${i + 0.5} ${down ? 21 : 20 - h}v${h}`; };
    return `<div class="replay" data-key="${esc(c.key)}"><div class="rp-shot"><video playsinline preload="auto" aria-label="${esc(c.title)}"></video>` +
      `<div class="rp-spot"><i></i><i></i><i></i><i></i></div></div>` +
      `<div class="rp-reel"><svg viewBox="0 0 ${n} 41" preserveAspectRatio="none" aria-hidden="true"><path d="${c.motion.map((v, i) => bar(v, i)).join("")}"/><path class="heard" d="${c.sound.map((v, i) => bar(v, i, true)).join("")}"/></svg>` +
      `<i class="rp-head"></i>${c.moments.map((m, i) => `<button type="button" class="rp-mark ${m.kind}" data-moment="${i}" style="left:${this.left(c, m.at).toFixed(2)}%" aria-label="${esc(`${this.clock(m.at)}, ${this.kinds[m.kind][0]}: ${m.title}`)}" title="${esc(m.title)}">${svg(this.kinds[m.kind][1])}</button>`).join("")}</div>` +
      `<div class="rp-reel-ends fig"><span>${this.clock(c.from)}</span><span>${this.clock(c.seconds)}</span></div>` +
      `<div class="rp-verdict"></div><div class="replay-keys"><button class="btn small" data-replay="back">Back</button><button class="btn small" data-replay="play">Play</button>` +
      `<button class="btn small" data-replay="next">Next</button><button class="btn small" data-replay="slow" aria-pressed="false">Slow</button></div></div>`;
  },

  /* What the card asks for now. Called again whenever something about it is different. */
  at(body, c) {
    const box = body.querySelector(".replay");
    if (!box) return;
    const order = c.order || { n: 0, do: "none" }, fresh = !box.dataset.on;
    this.card = c;
    if (fresh) {
      box.dataset.on = "1";
      this.begin(box, c);
      if (order.do === "moment") { this.done = order.n; this.go(order.at, order); }
      else { this.done = order.n; this.verdict(order.at); }
      return;
    }
    if (order.n === this.done) return;
    this.done = order.n;
    if (order.do === "moment") return this.go(order.at, order);
    if (order.do === "reload") return this.load();
    if (order.do === "pause") { this.stop = null; return this.video.pause(); }
    if (order.do === "normal") { this.slow(false); return; }
    if (order.do === "play") return this.run();
    if (order.do === "end") { this.i = null; this.free(); this.verdict(null, true); }
  },
  begin(box, c) {
    this.box = box; this.i = this.stop = this.order = null; this.low = null; this.failed = false;
    if (this.video) this.leave();
    const v = this.video = box.querySelector("video"), mine = (does) => () => { if (this.video === v) does(); };
    v.onloadedmetadata = () => box.style.setProperty("--shape", (v.videoWidth / v.videoHeight || 16 / 9).toFixed(4));
    v.onerror = () => { if (this.video !== v || this.failed || !v.getAttribute("src")) return; this.failed = true; this.stop = null; this.verdict(this.i); this.tell("failed", null); };
    v.onplay = mine(() => { this.keys(); this.tell("on", null); this.follow(); });
    v.onpause = mine(() => { this.keys(); this.tell("off", null); });
    v.ontimeupdate = mine(() => this.look());  // the window may be behind another, where nothing is drawn
    box.onclick = (e) => {
      const mark = e.target.closest("[data-moment]"), key = e.target.closest("[data-replay]")?.dataset.replay, last = c.moments.length - 1;
      if (mark) return this.pick(+mark.dataset.moment);
      if (key === "back" || key === "next") return this.pick(Math.min(last, Math.max(0, this.i == null ? 0 : this.i + (key === "next" ? 1 : -1))));
      if (key === "slow") return this.slow(v.playbackRate === 1);
      if (key === "play" || e.target.closest(".rp-shot")) return v.paused ? this.run() : (this.stop = null, v.pause());
      const reel = e.target.closest(".rp-reel");
      if (reel) { const r = reel.getBoundingClientRect(); this.stop = null; this.free(); v.currentTime = c.from + (c.seconds - c.from) * (e.clientX - r.left) / r.width; this.look(); }
    };
    this.load();
    this.duck();
  },
  load() {
    this.failed = false;
    if (DEMO) this.video.poster = demoPicture(2); else this.video.src = `/api/replay-video?key=${encodeURIComponent(this.card.key)}&n=${this.done}#t=${this.card.from}`;
    this.verdict(this.i);
  },

  pick(i) { this.tell("pick", i); this.go(i, { lead: 1.5, slow: this.video.playbackRate !== 1 }); },
  go(i, order) {  // run up to a moment, and stop there
    const m = this.card.moments[i];
    if (!m) return;
    this.i = i; this.order = order.n ?? null; this.stop = m.at;
    this.free(); this.verdict(i); this.slow(!!order.slow);
    if (DEMO) { this.stop = null; this.box.querySelector(".rp-head").style.left = `${this.left(this.card, m.at)}%`; return this.freeze(); }
    this.video.currentTime = Math.max(this.card.from, m.at - order.lead);
    this.play();
  },
  run() {
    this.stop = null; this.free();
    if (this.video.ended || this.video.currentTime >= this.card.seconds - 0.1) this.video.currentTime = this.card.from;
    this.play();
  },
  play() {
    this.video.play()?.catch((e) => { if (e.name === "NotAllowedError") { this.video.muted = true; this.video.play().catch(() => {}); } });
  },
  slow(on) { this.video.playbackRate = on ? 0.35 : 1; this.box.querySelector('[data-replay="slow"]').setAttribute("aria-pressed", on); },
  follow() {
    cancelAnimationFrame(this.tick);
    const v = this.video, step = () => { if (v !== this.video) return; if (!v.isConnected) return this.leave(); this.look(); if (!v.paused) this.tick = requestAnimationFrame(step); };
    this.tick = requestAnimationFrame(step);
  },
  leave() {  // the card has gone, and what isn't on the page would go on playing
    const v = this.video;
    this.video = null;
    v.pause(); v.removeAttribute("src"); v.load();
  },
  look() {
    const v = this.video;
    if (!v) return;
    if (!v.isConnected) return this.leave();
    if (this.stop != null && !v.seeking && v.currentTime >= this.stop - 0.012) {
      const at = this.stop;
      this.stop = null;
      v.pause(); v.currentTime = at;
      this.freeze();
      if (this.order != null) this.tell("arrived", this.order);
      this.order = null;
    }
    this.box.querySelector(".rp-head").style.left = `${this.left(this.card, v.currentTime)}%`;
  },

  freeze() {
    const m = this.card.moments[this.i], spot = this.box.querySelector(".rp-spot"), [l, t, r, b] = m.box.length ? m.box : [0.02, 0.035, 0.98, 0.965];
    const pad = m.box.length ? 0.012 : 0;
    Object.assign(spot.style, { left: `${100 * Math.max(0.004, l - pad)}%`, top: `${100 * Math.max(0.006, t - pad)}%`, right: `${100 * Math.max(0.004, 1 - r - pad)}%`, bottom: `${100 * Math.max(0.006, 1 - b - pad)}%` });
    this.box.classList.add("held"); this.box.classList.toggle("wide", !m.box.length); this.box.dataset.kind = m.kind;
    if (!calm()) spot.animate([{ inset: "0%", opacity: 0 }, { opacity: 1, offset: 0.3 }, {}], { duration: 520, easing: "cubic-bezier(.2, .8, .2, 1)" });
  },
  free() { this.box.classList.remove("held", "wide"); },
  verdict(i, over = false) {
    const c = this.card, m = i == null ? null : c.moments[i], el = this.box.querySelector(".rp-verdict");
    const html = (this.failed ? '<p class="soft">This window can\'t play that file as it is.</p>' : "") + (m ? `<h3 class="${m.kind}">${svg(this.kinds[m.kind][1])}<span>${this.kinds[m.kind][0]}</span><b>${esc(m.title)}</b><small class="fig">${this.clock(m.at)}</small></h3><p>${esc(m.note)}</p>${m.instead ? `<p class="rp-instead"><b>Instead</b> ${esc(m.instead)}</p>` : ""}`
      : `<p>${esc(over && c.work_on ? "" : c.headline)}</p>${over && c.work_on ? `<p class="rp-instead"><b>Work on</b> ${esc(c.work_on)}</p>` : ""}`);
    if (el.innerHTML !== html) el.innerHTML = html;
    this.box.querySelectorAll(".rp-mark").forEach((b, n) => { b.classList.toggle("up-now", n === i); b.setAttribute("aria-pressed", n === i); });
  },
  keys() { this.box.querySelector('[data-replay="play"]').textContent = this.video?.paused === false ? "Pause" : "Play"; },

  /* Quiet while he talks or listens, and silent while he is muted. */
  duck() {
    const v = this.video;
    if (!v) return;
    if (!v.isConnected) return this.leave();
    const low = hud.muted.voice ? "none" : talking() || hud.mic.mode === "open";
    if (low === this.low) return;
    v.muted = low === "none"; v.volume = low === true ? 0.15 : 1;
    this.low = low;
  },
};
