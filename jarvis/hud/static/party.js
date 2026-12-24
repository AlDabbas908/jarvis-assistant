"use strict";
/* Party mode lives on the same stage and on the same animation clock. The song, captions,
   reminders and the hologram are the real ones, so there is nothing to put back afterwards. */
const party = (() => {
  const light = $("party-light"), ask = $("party-question"), body = document.body;
  const { Signal, Palette, sample, mix, safe } = PartyMusic;
  let on = false, signal, palette, quality, theme, seen, dyes, fade, hue = 0;
  const own = () => [theme[1], theme[0], theme[2]].map(safe);

  function cover() {
    const art = $("song-art");
    if (!on || !hud.song || seen === hud.song.art || (hud.song.art && !art.complete)) return;
    seen = hud.song.art; dyes = null;
    if (seen && art.naturalWidth) {
      try {
        dyes = sample(art, !MAC && hud.song.app === "Spotify", document.createElement("canvas").getContext("2d"));
      } catch { /* unreadable artwork gets his own colours */ }
    }
    palette.change(dyes || own());
  }

  function sync(s) {
    const next = !!s.party && !WALL && !inFilm();  // the sunrise and the week's film have the window to themselves, then it goes on
    if (!next && !on) return;
    body.classList.toggle("party-no-song", next && !!s.song_hidden);
    if (next !== on) {
      on = next;
      body.classList.toggle("party", on);
      light.hidden = $("party-hint").hidden = !on;
      if (!on) {
        clearTimeout(fade); ask.hidden = true;
        body.classList.remove("party-said");
        body.style.removeProperty("--party-ink"); light.ink = "";
        light.width = light.height = 1;
        if (s.song_hidden) setSong(null);
        return;
      }
      whole(true); core.change = null;
      core.tones = core.tones.map(safe); core.hers = core.hers.map(safe);
      if (document.activeElement !== body) document.activeElement?.blur();
      stir(true);
      theme = TONES[s.colour] || TONES.gold;
      palette = new Palette(own()); signal = new Signal(); quality = new PartyLight.Quality();
      hue = 0; seen = undefined; dyes = null;
      cover();
    }
    if (theme !== TONES[s.colour]) {
      theme = TONES[s.colour] || TONES.gold;
      if (!dyes) palette.change(own());
    }
    const task = s.task;
    ask.hidden = task?.state !== "waiting";
    if (!ask.hidden) {
      const yes = ask.querySelector(".yes");
      ask.querySelector("p").textContent = task.question;
      yes.textContent = task.yes === "send it" ? "Send it" : "Yes";
      for (const b of ask.querySelectorAll("button")) b.disabled = false;
    }
  }
  function caption(ev) {
    if (ev.event === "alert" || ev.event === "error") clearInterval(typer);
    if (ev.event === "alert") $("answer").textContent = ev.text || "";
    clearTimeout(fade); body.classList.add("party-said");
    fade = setTimeout(() => body.classList.remove("party-said"), ev.route === "reminders" ? 16000 : 9000);
  }
  function leave(e) {
    if (!on) return;
    e.preventDefault(); e.stopImmediatePropagation();
    setStage({ ...hud.stage, party: false });
    if (!DEMO) post("/api/stage", { do: "stop_party" }).then((r) => { if (!r.ok) linked(false); }).catch(() => linked(false));
  }
  addEventListener("keydown", (e) => {
    if (e.key === "Escape" && on) {
      if (!$("leaving").hidden) undoLeaving();
      leave(e);
    }
  }, true);
  addEventListener("click", (e) => {
    if (on && !e.target.closest("#party-question button, #leaving-undo, #camera, #recording, #ask")) leave(e);
  }, true);
  $("ask").addEventListener("submit", () => { if (on) document.activeElement?.blur(); });
  ask.addEventListener("click", (e) => {
    const b = e.target.closest("button"), task = hud.stage.task;
    if (!b || task?.state !== "waiting") return;
    for (const a of ask.querySelectorAll("button")) a.disabled = true;
    say(b.classList.contains("yes") ? task.yes || "yes" : "cancel");
  });

  function frame(now, elapsed, attention) {
    const dt = Math.min(0.3, elapsed), moving = !still.matches && !hud.game;
    if (moving && signal.level > 0.01) quality.frame(elapsed);
    const mac = hud.stage.party_mac && hud.song?.playing, live = !mac && now - core.songAt < 600 && hud.song?.playing !== false;
    const sound = live && (DEMO ? { ...core.played, wave: wave.to } : core.played);
    signal.step(now / 1000, dt, sound, core.beats.at(-1), attention, !moving, !!mac);
    palette.step(dt);
    const [a, b, c, d] = palette.current;
    const r = Math.min(innerWidth * 0.327, innerHeight * (standing() ? 0.326 : 0.28));
    signal.spot = { left: innerWidth / 2 - r, top: innerHeight / 2 - r, width: r * 2 };
    hue += dt * (moving ? 0.22 + 0.78 * signal.level : 0.35);
    const shift = 0.5 - 0.5 * Math.cos(hue * 0.13);
    signal.tones = [mix(b, d, shift), mix(a, b, shift), mix(c, [255, 255, 255], 0.55)];
    signal.detail = quality.detail;
    return signal;
  }
  function draw(room) {
    const ink = `rgb(${palette.current[0].map(Math.round).join(",")})`;
    if (light.ink !== ink) body.style.setProperty("--party-ink", light.ink = ink);
    PartyLight.draw(light, room, palette.current, core.up, !paint);
  }
  return { get on() { return on; }, get gap() { return signal.level < 0.01 ? 47 : quality.gap; }, sync, cover, caption, frame, draw };
})();
