"use strict";
/* Sound lives only here until acknowledged. Only counters can survive a reload. */
const lesson = (() => {
  const box = $("lesson"), subject = $("lesson-subject"), news = $("lesson-news");
  const start = $("lesson-start"), back = $("lesson-back"), pause = $("lesson-pause"), stop = $("lesson-stop"), mark = $("lesson-mark");
  let id = "", n = 0, at = 0, samples = 0, frames = [], waiting = [], sending = false, stopping = false, busy = false;
  const retry = $("lesson-retry");
  let failedSince = 0, generation = 0;
  const position = () => at + Math.floor(samples * 16000 / (audio.ctx?.sampleRate || 16000));
  function draw() {
    $("lesson-time").textContent = clockOf(position() / 16000);
    start.hidden = back.hidden = subject.disabled = !!id;
    pause.hidden = mark.hidden = stop.hidden = !id;
    start.disabled = back.disabled = busy;
    stop.disabled = pause.disabled = stopping || busy;
    pause.disabled ||= !retry.hidden;
    mark.disabled = pause.disabled || !ears.on;
    pause.textContent = ears.on ? "Pause" : "Resume";
    if (id) {
      try { sessionStorage.setItem("lesson", JSON.stringify({ id, n, at: position() })); } catch {}
    }
  }
  function close(message) {
    generation++; failedSince = 0; retry.hidden = true;
    if (ears.on) ears.stop(false, true);
    id = ""; frames = []; waiting = []; samples = at = n = 0; stopping = false;
    box.close();
    if (message) add({ who: "tip", text: message });
  }
  function offer({ subject: name, notice }) {
    if (box.open) return;
    subject.value = name; news.textContent = "";
    $("lesson-notice").textContent = notice;
    draw(); box.showModal();
  }
  async function request(body, headers) {
    const wait = patience(20000);
    try {
      const r = await call("/api/lesson", body, { signal: wait.signal, headers });
      if (r.status >= 500) throw new Error("offline");
      return await r.json();
    } finally { wait.over(); }
  }
  function queue(action, sound) {
    waiting.push({ action, sound, n, at: position() });
    send();
  }
  async function send() {
    if (sending || !waiting.length || !retry.hidden) return;
    sending = true;
    const item = waiting[0];
    try {
      const reply = item.sound ?
        await request(item.sound, { "X-Lesson": id, "X-Piece": item.n, "X-Start": item.at }) :
        await request({ id, do: item.action, n: item.n, at: item.at });
      if (item !== waiting[0]) return;
      if (reply.error) return close(reply.error + " Any sound still waiting here couldn't be added. Check the notes for gaps.");
      if (!reply.ok) throw new Error("unconfirmed");
      failedSince = 0;
      waiting.shift();
      if (item.action === "stop") return close("Lesson ended. I'll write up the notes on your computer.");
      news.textContent = stopping ? "Finishing uploads…" : item.action === "mark" ? "Marked" : ears.on ? "Listening" : "Paused";
    } catch {
      if (item !== waiting[0]) return;
      failedSince ||= Date.now();
      if (Date.now() - failedSince >= 120000) {
        retry.hidden = false;
        if (ears.on) hold();
        pause.disabled = mark.disabled = true;
        news.textContent = "Uploads paused. Audio is still here. Keep this page open and retry when connected.";
        return;
      }
      news.textContent = "Connection interrupted. Keeping audio here and retrying. Keep this page open.";
      await new Promise(resolve => setTimeout(resolve, 2500));
    } finally { sending = false; send(); }
  }
  function flush() {
    if (!samples) return;
    const sound = at16k(frames, audio.ctx.sampleRate);
    frames = []; samples = 0; n++;
    queue("piece", sound);
    at += sound.byteLength / 2;
    draw();
  }
  async function listenHere() {
    const opening = ++generation;
    const current = () => opening === generation && box.open && !document.hidden;
    busy = true; draw(); player.stop(); episode.el.pause(); episode.held = false;
    try {
      await ears.start((piece, rate) => {
        if (!id || stopping) return;
        frames.push(piece); samples += piece.length;
        if (samples >= 20 * rate) flush();
      }, current);
      if (!current()) throw new Error("interrupted");
      if (id) queue("resume");
      else {
        const reply = await request({ do: "start", subject: subject.value });
        if (!current()) throw new Error("interrupted");
        if (!reply.id) { ears.stop(false, true); news.textContent = reply.error; return; }
        id = reply.id;
      }
      news.textContent = "Listening";
      $("lesson-notice").textContent = "Keep the page open and the screen on.";
      ears.on.stream.getAudioTracks()[0].onended = interrupted;
    } catch {
      ears.stop(false, true);
      news.textContent = "Couldn't start. Check the microphone permission and connection, then try again.";
    } finally { busy = false; draw(); }
  }
  function hold() {
    ears.stop(false, true); flush(); queue("pause"); news.textContent = "Paused"; draw();
  }
  function interrupted() {
    if (busy) {
      generation++;
      if (ears.on) ears.stop(false, true);
    } else if (id && ears.on) {
      hold(); queue("interrupted");
      $("lesson-notice").textContent = "Microphone interrupted. Tap Resume to continue.";
    }
  }
  function recover(saved) {
    if (id || busy) return;
    let local;
    try { local = JSON.parse(sessionStorage.getItem("lesson")); } catch {}
    offer({ subject: saved.subject, notice: "Page reloaded. Unsent audio was lost. Keep the screen on and tap Resume or Stop." });
    id = saved.id; n = saved.n; at = saved.at;
    if (local?.id === id) { n = Math.max(n, local.n); at = Math.max(at, local.at); }
    queue("reload"); draw();
  }
  retry.onclick = () => {
    retry.hidden = true; failedSince = 0; news.textContent = "Retrying uploads…"; send(); draw();
  };
  start.onclick = listenHere;
  back.onclick = () => close();
  box.oncancel = e => { if (busy || id) e.preventDefault(); };
  mark.onclick = () => queue("mark");
  pause.onclick = () => ears.on ? hold() : listenHere();
  stop.onclick = () => {
    stopping = true; ears.stop(false, true); flush(); draw();
    news.textContent = "Finishing uploads. Keep the page open."; queue("stop");
  };
  document.addEventListener("visibilitychange", () => { if (document.hidden) interrupted(); });
  setInterval(() => { if (id) draw(); }, 500);
  return { offer, recover, close };
})();
