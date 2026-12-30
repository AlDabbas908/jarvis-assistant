"use strict";
/* Scan it (jarvis/scan.py): the steps for filming a thing from all sides, the pictures taken out of that film, how far he is with it, and the
   hologram that comes of it, to be turned with a finger. The film itself stays on this phone: only some fifty pictures go to the computer. */

const scan = (() => {
  const PICTURES = 48, WIDE = 1280, MOST = 32e6, SHORTEST = 6, LONGEST = 180;  // MOST: letters of all the pictures together (phone.py, MOST_PHOTO)
  document.body.insertAdjacentHTML("beforeend", `<section id="scan" role="dialog" aria-label="Scan something in 3D" hidden>
    <div id="scan-top"><h1 id="scan-title" tabindex="-1">Scan it</h1><button id="scan-close" type="button">Back</button></div>
    <canvas id="scan-light" role="img" hidden></canvas>
    <div id="scan-how">
      <ol>
        <li>Stand it on something with a pattern, such as a rug or a newspaper, in even light. Nothing else close to it.</li>
        <li>Film it while you walk slowly all the way round, with all of it in view. Once with the phone low, once looking down on it. 20 to 40 seconds.</li>
        <li>It has to keep still. Plain, shiny and see-through things come out badly.</li>
      </ol>
      <label for="scan-name">What is it?</label><input id="scan-name" type="text" maxlength="40" autocomplete="off" placeholder="Mug">
      <label for="scan-tall">How tall is it, in centimetres? A film doesn't show that.</label><input id="scan-tall" type="text" inputmode="decimal" maxlength="6" autocomplete="off" placeholder="If you know">
    </div>
    <p id="scan-note" role="status"></p>
    <div id="scan-bar" role="progressbar" aria-label="How far it is" aria-valuemin="0" aria-valuemax="100" hidden><i></i></div>
    <div id="scan-go">
      <button id="scan-yes" type="button" hidden></button>
      <button id="scan-film" type="button">Film it</button><button id="scan-pick" type="button">Use a film I have</button>
      <button id="scan-lay" type="button" hidden>Put it on the table</button><button id="scan-again" type="button" hidden>Scan something else</button>
    </div>
    <input id="scan-camera" type="file" accept="video/*" capture="environment" tabindex="-1" hidden><input id="scan-file" type="file" accept="video/*" tabindex="-1" hidden>
  </section>`);
  const sheet = $("scan"), note = $("scan-note"), bar = $("scan-bar"), quick = matchMedia("(prefers-reduced-motion: reduce)");
  const it = { on: false, turn: 0, job: "", mb: 0, allowed: false, solid: null };
  let back = null;

  function say(text, bad = false) { note.textContent = text; note.classList.toggle("bad", bad); }
  function far(part) { bar.hidden = part == null; if (part != null) { const n = Math.round(part * 100); bar.firstElementChild.style.width = `${n}%`; bar.setAttribute("aria-valuenow", n); } }
  /* Which part of the sheet shows: "how", "busy" or "done". */
  function face(what) {
    sheet.dataset.face = what; $("scan-how").hidden = what !== "how"; $("scan-light").hidden = what !== "done";
    const ask = what === "how" && it.mb > 0 && !it.allowed;
    $("scan-yes").hidden = !ask; $("scan-yes").textContent = `Yes, download ${it.mb} MB`;
    for (const b of ["scan-film", "scan-pick"]) $(b).hidden = what !== "how" || ask || it.cant;
    $("scan-again").hidden = what !== "done"; $("scan-lay").hidden = what !== "done" || !window.Table?.can?.();
    if (what !== "busy") far(null);
    $("scan-close").textContent = what === "done" ? "Close" : "Back";
  }

  it.open = async (name = "") => {
    const turn = ++it.turn;
    if (sheet.hidden) back = document.activeElement;
    if (seeing()) vision.close();
    sheet.hidden = false; it.on = true; document.body.classList.add("scanning"); drop();
    $("scan-title").textContent = "Scan it"; $("scan-name").value = name; $("scan-tall").value = ""; it.cant = true; it.mb = 0; face("how"); say(""); $("scan-title").focus();
    try {
      const got = await call("/api/scan"); if (turn !== it.turn) return;
      if (got.status === 401) { it.close(); return look(); }
      if (!got.ok) throw new Error(got.status);
      const s = await got.json(); if (turn !== it.turn) return;
      const busy = s.jobs.find((j) => ["waiting", "running"].includes(j.state));
      if (busy && !name) return follow_(busy.id);
      it.cant = !!s.why; it.mb = s.mb; face("how");
      say(s.why || (s.mb && !it.allowed ? "The first time, I have to download the parts of me that scan. They run on your computer, and your film goes nowhere else." : ""), !!s.why);
    } catch { if (turn === it.turn) say(LOST, true); }
  };
  it.close = () => { if (!it.on) return; it.turn++; it.on = false; sheet.hidden = true; document.body.classList.remove("scanning"); drop(); if (back?.isConnected) back.focus(); };

  /* ---------- the pictures out of the film ---------- */
  const once = (el, what, wait) => new Promise((go, no) => { const over = () => { clearTimeout(late); el.removeEventListener(what, yes); el.removeEventListener("error", bad); }, yes = () => { over(); go(); }, bad = () => { over(); no(new Error("film")); }, late = setTimeout(bad, wait); el.addEventListener(what, yes); el.addEventListener("error", bad); });
  /* How sharp the middle of a picture is: a phone that moves blurs every second one. */
  function sharp(small) {
    const g = small.getContext("2d", { willReadFrequently: true }), { width: w, height: h } = small, d = g.getImageData(0, 0, w, h).data; let sum = 0;
    const at = (x, y) => { const i = (y * w + x) * 4; return d[i] + 2 * d[i + 1] + d[i + 2]; };
    for (let y = Math.round(h * 0.2); y < h * 0.8; y++) for (let x = Math.round(w * 0.2); x < w * 0.8; x++) sum += Math.abs(4 * at(x, y) - at(x - 1, y) - at(x + 1, y) - at(x, y - 1) - at(x, y + 1));
    return sum;
  }
  it.pictures = async (file, told = () => {}, still = () => true) => {
    const film = document.createElement("video"), url = URL.createObjectURL(file);
    film.muted = true; film.playsInline = true; film.preload = "auto";
    try {
      const ready = once(film, "loadedmetadata", 30000); film.src = url; film.load(); await ready;
      try { await film.play(); film.pause(); } catch { /* it can be looked through all the same */ }  // an iPhone has no picture of it before it has played
      const long = film.duration;
      if (!Number.isFinite(long) || !film.videoWidth) throw new Error("film");
      if (long < SHORTEST) throw new Error("short");
      if (long > LONGEST) throw new Error("long");
      const n = Math.min(PICTURES, Math.round(long * 4)), k = Math.min(1, WIDE / Math.max(film.videoWidth, film.videoHeight)), out = [];
      const full = document.createElement("canvas"), best = document.createElement("canvas"), small = document.createElement("canvas");
      for (const c of [full, best]) { c.width = Math.round(film.videoWidth * k); c.height = Math.round(film.videoHeight * k); }
      small.width = 240; small.height = Math.round(240 * full.height / full.width);
      const began = performance.now(); let fine = 0.86;
      for (let i = 0; i < n; i++) {
        let top = -1;
        for (const off of i > 3 && (performance.now() - began) / i > 700 ? [0.5] : [0.32, 0.68]) {  // a slow phone only looks once
          if (!still()) return null;
          const moved = once(film, "seeked", 8000); film.currentTime = Math.min(long - 0.05, (i + off) * long / n); await moved;
          if (film.requestVideoFrameCallback) await Promise.race([new Promise((go) => film.requestVideoFrameCallback(go)), new Promise((go) => setTimeout(go, 60))]);
          full.getContext("2d").drawImage(film, 0, 0, full.width, full.height); small.getContext("2d", { willReadFrequently: true }).drawImage(full, 0, 0, small.width, small.height);
          const now_ = sharp(small);
          if (now_ > top) { top = now_; best.getContext("2d").drawImage(full, 0, 0); }
        }
        if (!top) throw new Error("film");  // all black: this film can't be drawn here
        let one = best.toDataURL("image/jpeg", fine);
        while (one.length * n > MOST && fine > 0.4) { fine -= 0.12; one = best.toDataURL("image/jpeg", fine); }
        out.push(one.slice(one.indexOf(",") + 1)); told((i + 1) / n);
      }
      return out;
    } finally { film.removeAttribute("src"); film.load(); URL.revokeObjectURL(url); }
  };

  async function take(file) {
    if (!file) return;
    const turn = ++it.turn, still = () => turn === it.turn;
    face("busy"); say("Taking pictures out of your film."); far(0);
    let pictures;
    try { pictures = await it.pictures(file, (part) => { if (still()) far(part); }, still); }
    catch (e) {
      if (!still()) return;
      face("how"); return say({ short: "That film is too short. Take 20 seconds or more to walk round it.", long: "That film is too long. Keep it under a minute." }[e.message] || "I can't read that film here. Try it once more.", true);
    }
    if (!pictures || !still()) return;
    far(null); say("Sending them to your computer.");
    try {
      const got = await call("/api/scan", { name: $("scan-name").value.trim(), tall: $("scan-tall").value.replace(",", ".").trim(), download: it.allowed, pictures });
      if (got.status === 401) { it.close(); return look(); }
      const s = await got.json();
      if (!still()) return;
      if (!s.ok) { face("how"); return say(s.why || "The scan didn't start. Check your connection.", true); }
      follow_(s.id);
    } catch { if (still()) { face("how"); say(LOST, true); } }
  }

  /* ---------- how far he is ---------- */
  async function follow_(id) {
    const turn = ++it.turn; it.job = id; face("busy"); far(0);
    for (;;) {
      try {
        const got = await call("/api/scan"); if (turn !== it.turn) return;
        const s = await got.json(), j = s.jobs?.find((x) => x.id === id);
        if (turn !== it.turn) return;
        if (!j) { face("how"); return say("That scan was stopped. Start a new scan."); }
        if (j.state === "done") return await show_(j, turn);
        if (j.state === "failed") { it.mb = s.mb; it.cant = false; face("how"); return say(j.said, true); }
        say(`${j.state === "waiting" ? "It's next in line." : `I'm ${j.at || "getting started"}.`} It takes a few minutes. You can close this, and I'll tell you when it's done.`); far(j.part);
      } catch { if (turn !== it.turn) return; say(LOST, true); }
      await new Promise((go) => setTimeout(go, 1500)); if (turn !== it.turn) return;
    }
  }

  /* ---------- the hologram ---------- */
  function drop() { if (!it.solid) return; const s = it.solid; it.solid = null; s.over = true; for (const m of s.each) { s.paint.free(m.mesh); s.paint.free(m.skin); } }
  async function show_(j, turn) {
    const got = await call(`/api/scan?n=${encodeURIComponent(j.design)}`); if (turn !== it.turn) return;
    if (!got.ok) { it.cant = false; face("how"); return say("It's done, and on my screen at the computer."); }
    const d = await got.json(); if (turn !== it.turn) return;
    $("scan-title").textContent = j.name; face("done"); say(j.said); it.design = d; it.id = j.design;
    stand(d, j.name);
  }
  function stand(d, name) {
    const el = $("scan-light"); drop(); it.paint ||= Solid.mount(el);
    if (!it.paint) { el.hidden = true; return; }
    const paint = it.paint, each = Solid.design(d).flatMap((p) => p.parts.map((q) => ({ body: [255, 164, 44], bright: [255, 236, 190], mesh: q.lines.length ? paint.load(q.lines) : null, skin: q.faces.length ? paint.surface(p.points, q.faces, p.paint) : null })));
    const s = it.solid = { paint, each, yaw: -0.5, pitch: 0.3, zoom: 1, spin: true, level: quick.matches ? 9 : -1.2, was: 0, held: new Map(), size: Math.hypot(...d.size) / 2 / d.unit };
    el.setAttribute("aria-label", `${name} in 3D. Drag to turn it`);
    s.draw = (ms) => {
      const dt = Math.min(0.05, (ms - s.was) / 1000); s.was = ms;
      const b = el.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1), w = Math.round(b.width * dpr), h = Math.round(b.height * dpr);
      if (!w || !h || document.hidden) return;
      if (el.width !== w || el.height !== h) { el.width = w; el.height = h; }
      if (s.level < 1.6) s.level += dt * 0.9; else s.level = 9;
      if (s.spin && !quick.matches && !s.held.size) s.yaw += 0.35 * dt;
      paint.draw({ dpr, solid: true, deep: true, skin: 1, time: ms / 1000, grown: 1, from: [w / 2, h / 2], centre: [w / 2, h / 2], reach: Math.min(h * 0.6, w * 0.62), view: Solid.view(s.yaw, s.pitch), scale: s.zoom / s.size, mid: [0, 0, 0] }, each.map((m) => ({ ...m, glow: 0.7, level: s.level, behind: 0.05 })));
    };
    const frame = (ms) => { if (!s.over) { s.draw(ms); requestAnimationFrame(frame); } };
    requestAnimationFrame(frame);
  }
  const el = $("scan-light");
  el.addEventListener("pointerdown", (e) => { if (!it.solid) return; try { el.setPointerCapture(e.pointerId); } catch { /* it was let go at once */ } it.solid.held.set(e.pointerId, [e.clientX, e.clientY]); });
  el.addEventListener("pointermove", (e) => {
    const s = it.solid, was = s?.held.get(e.pointerId); if (!was) return;
    const other = [...s.held].find(([id]) => id !== e.pointerId)?.[1];
    if (other) s.zoom = Math.min(3, Math.max(0.6, s.zoom * Math.hypot(e.clientX - other[0], e.clientY - other[1]) / Math.max(20, Math.hypot(was[0] - other[0], was[1] - other[1]))));
    else { s.yaw += (e.clientX - was[0]) * 0.009; s.pitch = Math.max(-1.4, Math.min(1.5, s.pitch + (e.clientY - was[1]) * 0.009)); s.spin = false; }
    s.held.set(e.pointerId, [e.clientX, e.clientY]);
  });
  for (const over of ["pointerup", "pointercancel"]) el.addEventListener(over, (e) => it.solid?.held.delete(e.pointerId));

  $("scan-close").addEventListener("click", () => it.close());
  $("scan-yes").addEventListener("click", () => { it.allowed = true; face("how"); say(`I'll fetch the ${it.mb} MB while I work on your first scan.`); $("scan-film").focus(); });
  $("scan-film").addEventListener("click", () => $("scan-camera").click());
  $("scan-pick").addEventListener("click", () => $("scan-file").click());
  for (const from of ["scan-camera", "scan-file"]) $(from).addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; take(f); });
  $("scan-again").addEventListener("click", () => it.open());
  $("scan-lay").addEventListener("click", () => { const d = it.design, name = $("scan-title").textContent; it.close(); window.Table.put({ id: `design:${it.id}`, title: name, text: "", design: d }); });
  $("bar").insertAdjacentHTML("beforeend", '<button id="scan-open" type="button" hidden>Scan something</button>');
  $("scan-open").addEventListener("click", () => it.open());
  it.offer = (there) => { $("scan-open").hidden = !there; };
  /* Before the page's own keys, which would type or stop him. */
  document.addEventListener("keydown", (e) => { if (!it.on) return; if (e.key === "Escape") it.close(); if (e.key !== "Tab") e.stopImmediatePropagation(); }, true);
  return it;
})();
