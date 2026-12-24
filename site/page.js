"use strict";
/* The page's own behaviour: him (holo.js, moved the way core.js moves him), the clips of his screen, and the copy button. */
{
  const $ = (q) => document.querySelector(q), all = (q) => [...document.querySelectorAll(q)];
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  /* what people ask: [about, what they say, page of the guide] */
  $(".can dl").innerHTML = [
    ["Email and calendar", ["Email Leo that I’ll be ten minutes late", "Any emails from Sara?", "Move padel to 6"], "computer"],
    ["Messages", ["What did Sam say on WhatsApp?", "Send it at 6", "Find a time for dinner with Leo and Sara"], "messages"],
    ["Your day", ["Good morning", "Remind me to call mum at six", "When should I leave?"], "day"],
    ["Studying", ["Quiz me on chemistry", "What do my notes say about ionic bonding?", "Take notes on this lesson"], "school"],
    ["What’s on your screen", ["What does this error mean?", "Show me how to turn on dark mode"], "screen"],
    ["Your computer", ["Clean up my Downloads", "Turn these into one PDF", "Why is my PC slow?", "Play some jazz"], "computer"],
    ["Teaching him", ["When I say study time, open my notes and play some jazz", "Watch me do this"], "computer"],
  ].map(([about, says, page]) => `<div><dt><a href="https://github.com/AlDabbas908/jarvis-assistant/blob/main/docs/${page}.md">${about}</a></dt><dd>${says.map((s) => `<span>“${s}”</span>`).join(" ")}</dd></div>`).join("");

  /* the clips: [file, request, his answer, what is happening] */
  const CLIPS = [
    ["email", "Email Leo that I’ll be ten minutes late", "It’s written. Shall I send it?", "He writes it and waits for your yes. For five seconds after that, you can still undo it."],
    ["board", "Explain how an indirect tax works", "The tax moves supply up, and buyers and sellers share it.", "He draws while he explains. Ask “what if demand is inelastic?” and the drawing changes."],
    ["engine", "Show me a jet engine. Take it apart", "There you are, sir.", "Turn it with the mouse, or ask about any part."],
    ["globe", "How far is London?", "London is 1,585 kilometres away, about two and a half hours by plane, sir.", "Measured from where you are. In the clip that is Lisbon."],
    ["party", "Party mode", "", "He fills the window with light in the colours of the album cover, and moves to the music."],
  ];
  const video = $("video"), told = $("figcaption"), list = $(".requests");
  list.innerHTML = CLIPS.map(([, ask]) => `<button type="button" aria-pressed="false">“${ask}”</button>`).join("");
  const show = (n, play) => {
    const [file, ask, says, what] = CLIPS[n];
    [...list.children].forEach((b, i) => b.setAttribute("aria-pressed", i === n));
    video.poster = `clips/${file}.jpg`; video.src = `clips/${file}.mp4`; video.setAttribute("aria-label", `His screen after “${ask}”`);
    video.controls = still.matches;
    told.innerHTML = `${says ? `<b>${says}</b>` : ""}<span>${what}</span>`;
    if (play && !still.matches) video.play().catch(() => { video.controls = true; });
  };
  [...list.children].forEach((b, n) => b.addEventListener("click", () => {
    show(n, true);
    if (video.getBoundingClientRect().top < 64) video.scrollIntoView({ block: "center" });
  }));
  show(0);
  const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) { seen.disconnect(); if (!still.matches) video.play().catch(() => { video.controls = true; }); } }, { threshold: 0.6 });
  seen.observe(video);

  /* his voice: a line he says when he starts, and how loud it is, twenty times a second */
  const LOUD = "0595546411665555565420000057652156205764575454215331000000", LINE = "Jarvis online. All systems ready, sir.";
  const voice = new Audio("voice/online.mp3"), says = $(".says"); voice.preload = "none";
  voice.addEventListener("ended", () => setTimeout(() => { if (voice.paused) says.textContent = ""; }, 2500));
  all("[data-speak]").forEach((b) => b.addEventListener("click", () => {
    if (!voice.paused) return;
    voice.currentTime = 0; says.textContent = LINE; voice.play().catch(() => {});
  }));

  /* him */
  const canvas = document.createElement("canvas"), homes = all("[data-home]"), stand = new Image();
  stand.src = "img/him.jpg"; stand.alt = ""; homes[0].append(stand);  // until he is drawn, and where he can't be
  canvas.setAttribute("aria-hidden", "true"); homes[0].append(canvas);
  let draw = window.Holo || typeof Holo !== "undefined" ? Holo.mount(canvas) : null, home = homes[0], near = true, asked = 0;
  if (!draw) canvas.remove();
  else {
    canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); draw = null; });
    canvas.addEventListener("webglcontextrestored", () => { draw = Holo.mount(canvas); go(); });
    const turns = Holo.LAYERS.map((l, i) => i * 1.3), heard = [], sway = [0, 0], want = [0, 0], begun = performance.now();
    const TONES = { low: [255, 96, 14], mid: [255, 164, 44], high: [255, 236, 190], cool: [124, 200, 255] };
    let last = begun, pace = 1, chill = 0, over = false, size = 0;
    const fit = () => { const px = Math.min(1600, Math.round(canvas.clientWidth * Math.min(devicePixelRatio, 2))); if (px && px !== size) canvas.width = canvas.height = size = px; };
    const frame = (now) => {
      asked = 0;
      if (!draw) return;
      const t = (now - begun) / 1000, dt = Math.min(0.05, (now - last) / 1000), ease = (a, b, k) => a + (b - a) * (1 - Math.exp(-dt * k)); last = now;
      const aloud = !voice.paused && !voice.ended, loud = aloud ? (LOUD[Math.floor(voice.currentTime * 20)] || 0) / 9 : 0;
      heard.push([t, loud]); while (heard.length > 90) heard.shift();
      const was = (ago) => { for (let i = heard.length - 1; i >= 0; i--) if (heard[i][0] <= t - ago) return heard[i][1]; return 0; };
      const quiet = still.matches, breath = quiet ? 0 : Math.sin(t * Math.PI * 2 / 5), bump = (t * 7.2) % 40;
      pace = ease(pace, aloud ? 1.7 : 1, 2); chill = ease(chill, over && !aloud ? 1 : 0, 6);
      sway.forEach((v, i) => { sway[i] = ease(v, want[i], 2.5); });
      if (!quiet) turns.forEach((v, i) => { turns[i] = v + Holo.LAYERS[i].spin * pace * dt; });
      fit();
      draw({ turns, lean: quiet ? [0.08, 0.1] : [0.08 + sway[1], 0.1 + sway[0]], time: quiet ? 11 : t + 11, grown: quiet ? 9 : t / 1.6, scale: 1 + 0.02 * breath, rim: chill, chill, restless: 0, focus: 0, focused: 0, solid: true, tones: TONES,
        wave: Float32Array.from({ length: 32 }, (_, i) => 0.24 + 0.1 * breath + (quiet ? 0 : 0.42 * Math.exp(-((i - bump) ** 2) / 14)) + 0.95 * was(i * 0.02)) });
      stand.hidden = true;
      if (!quiet || aloud || Math.abs(chill - (over ? 1 : 0)) > 0.01) go();
    };
    const go = () => { if (!asked && near && !document.hidden) { last = performance.now(); asked = requestAnimationFrame(frame); } };
    /* one of him, in whichever of his places is in sight, and drawn only while one is */
    const about = new Map(), watch = new IntersectionObserver((es) => {
      es.forEach((e) => about.set(e.target, e.isIntersecting));
      const next = homes.find((h) => about.get(h)); near = !!next;
      if (next && next !== home) { home = next; home.append(canvas); fit(); }
      go();
    });
    homes.forEach((h) => watch.observe(h));
    addEventListener("resize", () => { fit(); go(); });
    document.addEventListener("visibilitychange", go); still.addEventListener("change", go); voice.addEventListener("play", go);
    addEventListener("pointermove", (e) => { if (e.pointerType === "mouse") { want[0] = (e.clientX / innerWidth - 0.5) * 0.5; want[1] = (e.clientY / innerHeight - 0.5) * 0.35; } }, { passive: true });
    const touch = $(".touch");
    for (const [name, on] of [["pointerenter", true], ["pointerleave", false], ["focus", true], ["blur", false]]) touch.addEventListener(name, () => { over = on; go(); });
    go();
  }

  const copy = $("#copy");
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("#mac").textContent); copy.textContent = "Copied"; }
    catch { getSelection().selectAllChildren($("#mac")); copy.textContent = "Selected"; }
    setTimeout(() => { copy.textContent = "Copy"; }, 2500);
  });
}
