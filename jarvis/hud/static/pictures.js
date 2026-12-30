"use strict";
/* Pictures and videos that were asked for (jarvis/pictures.py finds them). The card says which one is up large and what the player is to do. */

const TUBE = "https://www.youtube-nocookie.com";
const tellPictures = (key, what, n) => DEMO ? demoPictures(what, n) : post("/api/pictures", { key, do: what, n }).catch(() => linked(false));

const Pics = {
  html(c) {
    return `<div class="pics" data-key="${esc(c.key)}" data-n="${c.items.length}">${c.items.map((p, i) => `<button type="button" class="pic" data-pic="${i}" style="--r:${(p.w / p.h || 1.5).toFixed(3)};--wait:${(i * 0.11).toFixed(2)}s">` +
      `<span class="shine"><img src="${DEMO ? demoPicture(i) : `/api/picture?key=${encodeURIComponent(c.key)}&n=${i}`}" alt="${esc(p.title || c.title)}" draggable="false"></span>` +
      `<span class="credit"><b>${esc(p.title || c.title)}</b><small>${esc([p.by, p.site].filter(Boolean).join(", "))}</small></span></button>`).join("")}</div>`;
  },
  /* Number `at` large with the rest in a row under it, or all of them alike. */
  at(body, c) {
    const box = body.querySelector(".pics"), all = [...box.children], one = c.at != null, now = String(c.at ?? "");
    for (const el of all) {
      const img = el.querySelector("img");
      if (img.complete) el.classList.add("in"); else img.onload = img.onerror = () => el.classList.add("in");
    }
    if (box.dataset.at === now) return;
    const first = box.dataset.at === undefined, were = all.map((el) => el.querySelector(".shine").getBoundingClientRect());
    box.dataset.at = now;
    box.classList.toggle("one", one);
    all.forEach((el, i) => { el.classList.toggle("large", i === c.at); el.setAttribute("aria-pressed", i === c.at); });
    if (first || calm()) return;
    all.forEach((el, i) => {  // each grows or shrinks into its new place
      const shine = el.querySelector(".shine"), a = were[i], b = shine.getBoundingClientRect();
      if (a.width && b.width) shine.animate([{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width}, ${a.height / b.height})` }, { transform: "none" }], FLOW);
    });
  },
};

/* The player is YouTube's own, in a frame that keeps no cookies until it plays. It is spoken to with the messages its own script uses. */
const Film = {
  frame: null, volume: 100, low: null, ready: false, done: 0, step: false, was: 0,
  html(c) {
    const v = c.items[c.at || 0];
    return `<div class="film" data-id="${esc(v.id)}" data-key="${esc(c.key)}"><div class="screen"></div></div><p class="with" role="status"></p>`;
  },
  at(body, c) {
    const box = body.querySelector(".film"), order = c.order || { n: 0, do: "" };
    body.querySelector(".with").textContent = c.label || "";
    this.step = !!c.step;  // it is watched with a friend (watch_together.py), so he has to know where it is all along
    if (!box.querySelector(".screen").firstChild) {
      this.key = c.key; this.n = c.at || 0; this.done = order.n; this.ready = false; this.state = this.time = undefined; this.speed = 1; this.low = null; this.volume = 100;
      box.classList.remove("over");
      if (DEMO) { box.querySelector(".screen").innerHTML = `<img src="${demoPicture(2)}" alt=""><i class="bar"></i>`; return; }
      const f = document.createElement("iframe");
      f.title = c.items[this.n].title; f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen"; f.referrerPolicy = "strict-origin-when-cross-origin";
      f.src = `${TUBE}/embed/${encodeURIComponent(c.items[this.n].id)}?autoplay=${order.do === "pause" || order.do === "place" ? 0 : 1}&enablejsapi=1&rel=0&playsinline=1${order.do === "seek" || order.do === "place" ? `&start=${order.by | 0}` : ""}&origin=${encodeURIComponent(location.origin)}`;
      f.onload = () => this.hello();
      box.querySelector(".screen").append(f);
      this.frame = f;
      return;
    }
    if (order.n === this.done) return;
    this.done = order.n;
    if (order.do === "rate") return this.ask("setPlaybackRate", order.by);
    if (order.do !== "pause") box.classList.remove("over");
    if (order.do === "pause") return this.ask("pauseVideo");
    if (order.do === "place") { this.ask("seekTo", order.by, true); return this.ask("pauseVideo"); }
    if (order.do === "again") this.ask("seekTo", 0, true);
    if (order.do === "seek") this.ask("seekTo", order.by, true);
    if (order.do === "ahead" || order.do === "rewind") this.ask("seekTo", Math.max(0, (this.time || 0) + order.by), true);
    this.ask("playVideo");
  },
  send(what) { this.frame?.contentWindow?.postMessage(JSON.stringify({ id: "film", channel: "widget", ...what }), TUBE); },
  ask(func, ...args) { this.send({ event: "command", func, args }); },
  hello(tries = 0) {  // until it answers
    if (this.ready || !this.frame?.isConnected || tries > 40) return;
    this.send({ event: "listening" });
    setTimeout(() => this.hello(tries + 1), 250);
  },
  hear(e) {
    if (e.origin !== TUBE || !this.frame?.isConnected || e.source !== this.frame.contentWindow) return;
    let m;
    try { m = typeof e.data === "string" ? JSON.parse(e.data) : e.data; } catch { return; }
    if (!m || typeof m !== "object") return;
    if (!this.ready) { this.ready = true; for (const ev of ["onStateChange", "onError"]) this.ask("addEventListener", ev); this.duck(); }
    const info = m.info && typeof m.info === "object" ? m.info : {};
    if (typeof info.currentTime === "number") { this.time = info.currentTime; this.at_ = performance.now(); }
    if (typeof info.playbackRate === "number") this.speed = info.playbackRate;
    if (typeof info.volume === "number" && this.low === false) this.volume = info.volume;  // moved by hand
    const state = m.event === "onStateChange" ? m.info : info.playerState;
    if (typeof state === "number" && state !== this.state) {
      this.state = state;
      if (state === 1) this.frame.closest(".film").classList.remove("over");
      if (state === 0) this.frame.closest(".film").classList.add("over");  // over the suggestions YouTube ends with
      const say = { 0: "over", 1: "on", 2: "off" }[state];
      if (say) tellPictures(this.key, say, this.n);
      this.tell();
    }
    if (m.event === "onError") tellPictures(this.key, "failed", this.n);
  },
  /* Where it is now, for the friend's to be kept in step with. */
  tell() {
    if (!this.step || DEMO || !this.ready || !this.frame?.isConnected || typeof this.state !== "number") return;
    const how = { 0: "over", 1: "on", 2: "off", 3: "loading" }[this.state] || "ready";
    const at = (this.time || 0) + (how === "on" ? Math.min(2, (performance.now() - (this.at_ || performance.now())) / 1000) * (this.speed || 1) : 0);
    post("/api/pictures", { key: this.key, do: how, n: this.n, at: Math.round(at * 1000) / 1000 }).catch(() => {});
  },
  /* Quiet while he talks or listens, and silent while he is muted. */
  duck() {
    if (!this.frame?.isConnected || !this.ready) return;
    const low = hud.muted.voice ? "none" : talking() || hud.mic.mode === "open";
    if (low === this.low) return;
    if (low === "none") this.ask("mute");
    else { if (this.low === "none" || this.low === null) this.ask("unMute"); this.ask("setVolume", low ? Math.min(this.volume, 12) : this.volume); }
    this.low = low;
  },
};
addEventListener("message", (e) => Film.hear(e));
setInterval(() => Film.tell(), 500);

/* Only this window gets previews. A click can select a photo, never agree to moving it. */
async function reviewPhotos(body, key) {
  const box = body.querySelector(".photo-review");
  if (!box || box.dataset.key) return;
  box.dataset.key = key;
  if (WALL || DEMO) { box.textContent = "Open the review in Jarvis’s window."; return; }
  const unavailable = () => { box.textContent = "This review is unavailable. Try “show the photo review” here."; };
  try {
    const page = await get("/api/photo-review?key=" + encodeURIComponent(key));
    if (!box.isConnected || hud.stage.card?.review !== key) return;
    const button = (action, name, off) => `<button type="button" class="btn" data-review="${action}"${off ? " disabled" : ""}>${name}</button>`;
    const photos = page.items.map((p, i) => {
      const status = p.best ? "Best · Kept" : p.kept ? "Kept" : "Move to bin";
      const image = p.data ? `<img alt="Photo ${i + 1}" src="data:image/jpeg;base64,${p.data}">` : "<strong>Preview unavailable. Open the original.</strong>";
      const tick = p.kept ? "" : `<input type="checkbox" data-number="${i}"${p.selected ? " checked" : ""}${p.data ? "" : " disabled"}>`;
      return `<label class="${p.kept ? "kept" : ""}">${image}<b>${i + 1} · ${tick}${status}</b>` +
        `<span>${esc([p.day, p.size, p.dimensions, p.problem].filter(Boolean).join(" · "))}</span>` +
        `<span dir="auto">${esc(p.name)}</span>${p.place ? `<span>GPS ${esc(p.place)}</span>` : ""}</label>`;
    }).join("");
    const more = page.count > page.items.length ? `<nav>${button("back", "Earlier photos", !page.offset)}` +
      `${page.offset + 1}–${page.offset + page.items.length} of ${page.count}${button("more", "More photos", page.offset + page.items.length >= page.count)}</nav>` : "";
    box.innerHTML = `<nav><b>${esc(page.label)} · ${page.at + 1} of ${page.total}</b>` +
      button("previous", "Previous", !page.at) + button("leave", "Leave these") + button("next", "Next set", page.at + 1 >= page.total) +
      `</nav><div class="photo-pair">${photos}</div>${more}<nav><button type="button" class="btn" data-say="all of the doubles but not the blurry ones">Doubles only, skip blur</button>` +
      `<button type="button" class="btn yes" data-say="review selected photos"${page.selected ? "" : " disabled"}>Review selected (${page.selected})</button></nav>`;
    async function choose(action, n) {
      box.querySelectorAll("button, input").forEach((el) => { el.disabled = true; });
      try {
        const response = await post("/api/photo-review", { key, do: action, n });
        if (!(await response.json()).ok) unavailable();
      } catch { unavailable(); }
    }
    box.onchange = ({ target }) => choose(target.checked ? "tick" : "untick", +target.dataset.number);
    box.onclick = ({ target }) => { if (target.dataset.review) choose(target.dataset.review); };
  } catch { unavailable(); }
}
