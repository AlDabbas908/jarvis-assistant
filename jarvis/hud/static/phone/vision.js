"use strict";
/* Jarvis vision: what the camera sees, with his names on it (jarvis/vision.py). Held still, the page sends him one picture; track.js keeps
   each name on its thing after that, and he only looks again once something else is in view. After phone.js, whose helpers it uses. */
const vision = (() => {
  const SMALL = 176, WIDE = 1280;                // the picture that is followed, and the longer side of one that is sent by itself
  const STILL = 0.12, FOR = 0.6, GAP = 2.5;      // widths a second that count as held still, for how many seconds, and the least between two looks
  const ALONE = 8, IDLE = 90;                    // looks by himself, and seconds, before somebody has to touch the page again
  const LOOK_OVER = 40, FORGET = 180;            // seconds: the longest a look may take, and how long the last question still counts
  const view = $("vision"), video = $("vision-live"), frozen = $("vision-still"), lines = $("vision-lines"), over = $("vision-arrows"), names = $("vision-names");
  const small = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const it = { on: false, stream: null, opening: false, held: false, marks: [], arrows: [], track: new Track(), calm: 0, at: 0, looked: 0, then: null, gen: 0, alone: 0, touched: 0,
    looking: null, title: "", hint: "", before: "", beforeAt: 0, trouble: "", light: false, turn: 0 };

  /* ---------- the camera ---------- */
  async function open() {
    if (it.on || it.opening) return;
    if (!navigator.mediaDevices?.getUserMedia) return note("This browser doesn't let me use the camera. Try a photo instead");
    it.opening = true;
    if (shot.pics.length) shot.put([]);
    window.Table?.leave();
    day.show(false);
    try { await start(); } catch (e) {
      stop();
      return note(e.name === "NotAllowedError" ? `I need the camera. Allow it for this page in your ${IT}'s settings` : e.name === "NotFoundError" ? "I can't find a camera here. Choose a saved photo" : e.name === "NotReadableError" ? "I can't use the camera. Close other camera apps" : "The camera didn't open. Choose a saved photo");
    } finally { it.opening = false; }
    it.on = true; it.touched = Date.now(); it.alone = 0; it.looked = 0; it.before = ""; it.trouble = ""; clear();
    it.track = new Track(); it.held = false; hold(false);
    view.hidden = false; document.body.classList.add("seeing"); $("text").placeholder = "Or type about it"; caption("");
    if (now.state === "ready") show("ready");
    call("/api/look", { open: true }).catch(() => {});
    if (!it.running) { it.running = true; requestAnimationFrame(frame); }
  }
  async function start() {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
    stop();
    it.stream = stream; video.srcObject = stream;
    const track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => { if (it.stream === stream && it.on && !document.hidden) start().catch(close); });  // the phone took it for something else
    await video.play();
    it.light = false; $("vision-light").hidden = !track.getCapabilities?.().torch; $("vision-light").setAttribute("aria-pressed", false);
  }
  function stop() { it.stream?.getTracks().forEach((t) => t.stop()); it.stream = null; video.srcObject = null; }
  function close() {
    if (!it.on) return;
    it.on = false; it.looking?.abort(); it.looking = null; stop(); clear();
    view.hidden = true; frozen.width = frozen.height = 1; document.body.classList.remove("seeing"); $("text").placeholder = "Or type to Jarvis";
    if (now.state === "ready") show("ready");
    call("/api/look", {}).catch(() => {});
    day.button(); toEnd();
  }
  function note(text) { now.note = text; if (["ready", "lost"].includes(now.state)) show("ready"); }
  document.addEventListener("visibilitychange", () => {
    if (!it.on) return;
    if (document.hidden) { it.looking?.abort(); stop(); } else if (!it.held) start().catch(close);
  });

  /* What can be seen of the picture, as the view cuts it: [x, y, width, height] in the camera's own pixels. */
  function seen() {
    const w = view.clientWidth, h = view.clientHeight, W = video.videoWidth, H = video.videoHeight, k = Math.max(w / W, h / H);
    return [(W - w / k) / 2, (H - h / k) / 2, w / k, h / k];
  }
  function picture(longest) {
    const c = document.createElement("canvas"), [x, y, w, h] = it.held ? [0, 0, frozen.width, frozen.height] : seen(), k = Math.min(1, longest / Math.max(w, h));
    c.width = Math.round(w * k); c.height = Math.round(h * k);
    c.getContext("2d").drawImage(it.held ? frozen : video, x, y, w, h, 0, 0, c.width, c.height);
    return c;
  }
  const jpeg = (longest) => { const url = picture(longest).toDataURL("image/jpeg", 0.84); return url.slice(url.indexOf(",") + 1); };

  /* ---------- following ---------- */
  function follow(secs) {
    const w = SMALL, h = Math.max(40, Math.round(SMALL * view.clientHeight / view.clientWidth)), c = small.canvas;
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    small.drawImage(video, ...seen(), 0, 0, w, h);
    const d = small.getImageData(0, 0, w, h).data, g = new Float32Array(w * h);
    for (let i = 0, k = 0; i < g.length; i++, k += 4) g[i] = d[k] * 0.3 + d[k + 1] * 0.59 + d[k + 2] * 0.11;
    it.track.step(g, w, h, secs);
    it.calm = it.track.speed < STILL ? it.calm + secs : 0;
  }
  const size = () => [it.track.now[0].w, it.track.now[0].h];
  const home = (x, y) => { const [w, h] = size(); return it.track.home([x * w, y * h]); };
  /* A place he gave, on the picture that was sent when the following was at `then`, as one that is followed from now on. */
  const placed = (then, x, y) => { const [w, h] = then.size, [a, b, dx, dy] = then.m, n = a * a + b * b, u = x * w - dx, v = y * h - dy; return [(a * u + b * v) / n, (a * v - b * u) / n]; };
  const moment = () => ({ m: [...it.track.m], size: size(), gen: it.track.gen });

  function frame(ms) {
    if (!it.on) return void (it.running = false);
    requestAnimationFrame(frame);
    const secs = (ms - it.at) / 1000;
    if (secs < 0.03 || document.hidden) return;
    it.at = ms;
    if (!it.held && video.readyState >= 2 && video.videoWidth && view.clientWidth) follow(Math.min(secs, 0.5));
    if (!it.track.now) return;
    if (it.gen !== it.track.gen) {  // something else altogether is in view
      it.gen = it.track.gen; clear();
      if (it.looking) { it.looking.abort(); it.looking = null; }
    }
    if (due(ms)) look();
    draw(); say();
  }
  function due(ms) {
    if (it.looking || it.held || ears.on || now.opening || now.state !== "ready" || it.trouble || asleep() || it.calm < FOR || ms - it.looked < GAP * 1000) return false;
    if (!it.then || it.then.gen !== it.track.gen) return true;
    const { seen: left, larger } = it.track.since(it.then.m);
    return left < 0.5 || larger > 1.8 || larger < 0.55;
  }
  const asleep = () => it.alone >= ALONE || Date.now() - it.touched > IDLE * 1000;

  /* ---------- looking ---------- */
  async function look() {
    const me = it.looking = new AbortController(), then = it.then = moment(), late = setTimeout(() => me.abort(), LOOK_OVER * 1000);
    let first = true, over = false;
    it.looked = it.at; it.alone++; caption("");
    try {
      const got = await call("/api/look", { photo: jpeg(WIDE), ...(it.before && Date.now() - it.beforeAt < FORGET * 1000 ? { before: it.before } : {}) }, { signal: me.signal });
      if (got.status === 401) { close(); return look401(); }
      if (got.status === 429) { it.then = null; return; }  // the one before is still at it
      if (!got.ok) throw new Error(got.status);
      const reader = got.body.getReader(), text = new TextDecoder(); let rest = "";
      while (!over) {
        const { value, done } = await reader.read();
        if (done) throw new Error("cut off");
        rest += text.decode(value, { stream: true });
        const all = rest.split("\n"); rest = all.pop();
        for (const l of all) {
          if (!l.trim() || it.looking !== me) continue;
          const e = JSON.parse(l);
          if (e.done) over = true;
          else if (e.fault) { over = true; it.trouble = e.fault; }
          else if (e.busy) { over = true; it.then = null; }
          else { if (first) clear(); first = false; take(e, then); }
        }
      }
    } catch { if (it.looking === me) it.trouble = me.signal.aborted ? "I ran out of time. Hold the camera still and try again." : LOST; }
    finally { clearTimeout(late); if (it.looking === me) it.looking = null; }
  }
  const look401 = () => pairing(`This ${IT} was disconnected. Say “connect my ${IT}” to Jarvis on your computer to let it back in.`);

  /* One thing to draw: from a look, or with an answer (phone.js, ask). */
  function take(e, then) {
    if (e.view !== undefined) { it.title = e.view; $("vision-title").textContent = e.view; }
    if (!then || then.gen !== it.track.gen) return;
    if (e.label) mark(e.label, placed(then, ...e.label.at));
    if (e.arrow) arrow(e.arrow, placed(then, ...e.arrow.from), placed(then, ...e.arrow.to));
  }
  function clear() {
    it.marks = []; it.arrows = []; names.replaceChildren(); lines.replaceChildren(); over.replaceChildren(); it.title = ""; $("vision-title").textContent = "";
  }

  /* ---------- the names ---------- */
  const svg = (tag, cls, on = lines) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); e.setAttribute("class", cls); on.append(e); return e; };
  function mark(l, at) {
    const b = document.createElement("button"); b.type = "button"; b.className = l.unsure ? "name unsure" : "name"; b.setAttribute("aria-expanded", false);
    const name = document.createElement("b"); name.textContent = l.unsure ? `${l.name}?` : l.name; b.append(name);
    if (l.note) { const p = document.createElement("span"); p.textContent = l.note; b.append(p); }
    b.addEventListener("click", (e) => {
      e.stopPropagation(); touch();
      const open = b.getAttribute("aria-expanded") !== "true";
      names.querySelectorAll(".name").forEach((o) => o.setAttribute("aria-expanded", o === b && open));
    });
    names.append(b);
    it.marks.push({ box: b, at, dot: svg("circle", l.unsure ? "dot unsure" : "dot"), line: svg("path", "lead"), side: 0, y: null });
    sides();
  }
  function arrow(a, from, to) {
    const text = document.createElement("p"); text.className = "goes"; text.textContent = a.text; text.hidden = !a.text; names.append(text);
    const end = svg("path", "head", over), line = svg("path", "arrow", over);
    it.arrows.push({ from, to, line, end, text });
  }
  const inView = (at) => { const [w, h] = size(), [x, y] = it.track.where(at); return { x: x / w * view.clientWidth, y: y / h * view.clientHeight, there: x > 0 && y > 0 && x < w && y < h }; };
  /* Which side each name stands on: that of its thing, as long as neither side has many more. */
  function sides() {
    const all = it.marks.map((m) => ({ m, x: inView(m.at).x })).sort((a, b) => a.x - b.x), mid = view.clientWidth / 2, n = all.length;
    let left = all.filter((o) => o.x < mid).length;
    left = Math.max(Math.floor(n / 2) - (n > 3 ? 1 : 0), Math.min(Math.ceil(n / 2) + (n > 3 ? 1 : 0), left));
    if (n < 3) left = all.filter((o) => o.x < mid).length;
    all.forEach((o, i) => { const side = i < left ? -1 : 1; if (o.m.side !== side) { o.m.side = side; o.m.y = null; } });
  }
  function draw() {
    const W = view.clientWidth, H = view.clientHeight, top = $("vision-top").offsetHeight + 10, foot = H - ($("vision-said").hidden ? 14 : $("vision-said").offsetHeight + 10), GAPS = 8, EDGE = document.body.dataset.character === "edith" ? 28 : 10;
    for (const side of [-1, 1]) {
      const col = it.marks.filter((m) => m.side === side).map((m) => Object.assign(m, { spot: inView(m.at), w: m.box.offsetWidth, h: m.box.offsetHeight }));
      const up = col.filter((m) => m.spot.there).sort((a, b) => a.spot.y - b.spot.y);
      for (const m of col) for (const e of [m.box, m.dot, m.line]) e.classList.toggle("away", !m.spot.there);
      /* Beside its thing, or above it where the name would cover it. Below, if there is no room above. */
      for (const m of up) {
        const covers = side < 0 ? m.spot.x < EDGE + m.w + 14 : m.spot.x > W - EDGE - m.w - 14;
        m.ideal = !covers ? m.spot.y - m.h / 2 : m.spot.y - m.h - 20 > top ? m.spot.y - m.h - 20 : m.spot.y + 20;
      }
      up.sort((a, b) => a.ideal - b.ideal);
      let y = top;
      for (const m of up) { m.want = Math.max(y, m.ideal); y = m.want + m.h + GAPS; }
      let most = foot;
      for (const m of [...up].reverse()) { m.want = Math.max(top, Math.min(m.want, most - m.h)); most = m.want - GAPS; }
      for (const m of up) {
        m.y = m.y === null || still.matches ? m.want : m.y + (m.want - m.y) * 0.22;
        const x = side < 0 ? EDGE : W - EDGE - m.w, edge = side < 0 ? x + m.w : x, my = m.y + Math.min(m.h / 2, 20), { x: X, y: Y } = m.spot;
        m.box.style.transform = `translate(${x.toFixed(1)}px, ${m.y.toFixed(1)}px)`;
        m.dot.setAttribute("cx", X.toFixed(1)); m.dot.setAttribute("cy", Y.toFixed(1)); m.dot.setAttribute("r", 6);
        const under = side < 0 ? X < edge + 14 : X > edge - 14, bend = edge - side * 12, far = Math.hypot(X - bend, Y - my) || 1;
        const from = Math.max(x + 6, Math.min(x + m.w - 6, X)), below = Y > m.y + m.h;  // straight down or up to it
        m.line.setAttribute("d", under ? below || Y < m.y ? `M${from.toFixed(1)} ${(below ? m.y + m.h : m.y).toFixed(1)}L${X.toFixed(1)} ${(Y + (below ? -6 : 6)).toFixed(1)}` : "" : `M${edge} ${my.toFixed(1)}H${bend}L${(X + (bend - X) * 6 / far).toFixed(1)} ${(Y + (my - Y) * 6 / far).toFixed(1)}`);
      }
    }
    for (const a of it.arrows) {
      const p = inView(a.from), q = inView(a.to), there = p.there || q.there;
      for (const e of [a.line, a.end, a.text]) e.classList.toggle("away", !there);
      const dx = q.x - p.x, dy = q.y - p.y, long = Math.hypot(dx, dy) || 1, cx = (p.x + q.x) / 2 - dy * 0.18, cy = (p.y + q.y) / 2 + dx * 0.18 * (dx < 0 ? -1 : 1) - long * 0.06;
      a.line.setAttribute("d", `M${p.x.toFixed(1)} ${p.y.toFixed(1)}Q${cx.toFixed(1)} ${cy.toFixed(1)} ${q.x.toFixed(1)} ${q.y.toFixed(1)}`);
      const t = Math.atan2(q.y - cy, q.x - cx), wing = (d) => `${(q.x - 15 * Math.cos(t + d)).toFixed(1)} ${(q.y - 15 * Math.sin(t + d)).toFixed(1)}`;
      a.end.setAttribute("d", `M${wing(0.5)}L${q.x.toFixed(1)} ${q.y.toFixed(1)}L${wing(-0.5)}`);
      const mx = (p.x + 2 * cx + q.x) / 4, my = (p.y + 2 * cy + q.y) / 4, w = a.text.offsetWidth, h = a.text.offsetHeight, x = mx > W / 2 ? mx - w - 18 : mx + 18;  // towards the middle, as the names are at the sides
      a.text.style.transform = `translate(${Math.max(8, Math.min(W - w - 8, x)).toFixed(1)}px, ${Math.max(top, Math.min(foot - h, my - h / 2)).toFixed(1)}px)`;
    }
  }

  /* ---------- what he says about it ---------- */
  function hint() {
    if (it.trouble) return `${it.trouble} Tap the picture to try again`;
    if (it.held) return "Held. Ask about it, or tap a name";
    if (it.looking) return "Looking";
    if (asleep()) return "Tap the picture and I'll go on looking";
    if (it.calm < FOR && !it.marks.length) return "Hold it still on something";
    return now.hears ? "Tap him to ask about it" : "Ask about it below";
  }
  function say() {
    const to = hint();
    view.dataset.looking = !!it.looking && !it.marks.length; view.dataset.marks = !!it.marks.length;
    const there = it.marks.filter((m) => !m.box.classList.contains("away")).length, count = there ? `${there} in view` : "";
    if ($("vision-lens").lastElementChild.textContent !== count) $("vision-lens").lastElementChild.textContent = count;  // seen in Edith's glasses alone
    if (to !== it.hint) { it.hint = to; if (now.state === "ready") show("ready"); }
  }
  function caption(text, fault = false) { const c = $("vision-said"); c.textContent = text; c.hidden = !text; c.classList.toggle("fault", fault); }
  const touch = () => { it.touched = Date.now(); it.alone = 0; };

  /* ---------- the buttons ---------- */
  function hold(on) {
    if (on && it.on && video.videoWidth) { const c = picture(WIDEST); it.held = true; frozen.width = c.width; frozen.height = c.height; frozen.getContext("2d").drawImage(c, 0, 0); it.looking || (it.calm = 0); }
    else { it.held = false; if (it.on && !it.stream) start().catch(close); }
    frozen.hidden = !it.held; $("vision-hold").setAttribute("aria-pressed", it.held); view.classList.toggle("held", it.held);
  }
  $("eye").addEventListener("click", () => { wakeAudio(); if (ears.on) ears.stop(false); open(); });
  $("vision-close").addEventListener("click", close);
  $("vision-hold").addEventListener("click", () => { touch(); hold(!it.held); });
  $("vision-light").addEventListener("click", async () => {
    const on = !it.light;
    try { await it.stream.getVideoTracks()[0].applyConstraints({ advanced: [{ torch: on }] }); it.light = on; $("vision-light").setAttribute("aria-pressed", on); } catch { $("vision-light").hidden = true; }
  });
  view.addEventListener("click", (e) => {  // the picture itself: look again now
    if (e.target.closest("button")) return;
    touch(); it.trouble = "";
    const open = names.querySelector('[aria-expanded="true"]');
    if (open) return open.setAttribute("aria-expanded", false);
    if (!it.held && !it.looking) { it.then = null; it.looked = 0; }
  });

  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && it.on && !ears.on && !["speaking", "thinking"].includes(now.state)) close(); });

  return {
    get on() { return it.on; },
    get hint() { return it.hint || hint(); },
    open, close, caption,
    offer(may) { $("eye").hidden = !may || !navigator.mediaDevices?.getUserMedia; if (!may && it.on) close(); },
    /* What goes with a question: the picture, and what to do with the names that come back with the answer. */
    asked(body) {
      touch(); it.trouble = ""; it.looking?.abort(); it.looking = null; caption("");
      if (!it.track.now) return null;
      if (body.text) { it.before = body.text; it.beforeAt = Date.now(); }
      const then = it.then = moment(), photo = jpeg(WIDEST); let first = true;
      it.looked = it.at;
      return { photo, take(e) { if (first && (e.label || e.arrow)) { const title = it.title; clear(); take({ view: title }, then); first = false; } take(e, then); } };
    },
    heard(text) { if (it.on) { it.before = text; it.beforeAt = Date.now(); } },
  };
})();
