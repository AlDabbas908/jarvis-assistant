"use strict";
/* Jarvis HUD. Listens to /events from the Python side; ?demo=1 plays a scripted session (demo.js). */

const WALL = new URLSearchParams(location.search).get("wallpaper");  // the number of the screen he is the wallpaper of (wallpaper.js)
const DEMO = new URLSearchParams(location.search).has("demo");
const STATES = {
  booting: ["Starting up", "Bringing everything online"], standby: ["Ready", ""], idle: ["Ready", ""],
  listening: ["Listening", "Go ahead"], transcribing: ["Got it", "Working out what you said"],
  routing: ["Thinking", "Choosing who should answer"], thinking: ["Thinking", ""], speaking: ["Speaking", ""],
  error: ["Stopped", "Check the last reply for what to try"], offline: ["Offline", "Shut down"],
};
const hud = {
  state: "booting", level: 0, name: "Jarvis", user: "sir", thinkingSince: 0, doing: "", stoppable: false, cut: false,  // doing: what a model is at. cut: the line to him is
  lastLoud: 0, fromMemory: 0, route: "",
  mic: { mode: "off" }, voice: false, sounds: true, muted: { voice: false, mic: false }, until: {}, noVoice: false,
  lesson: { on: false }, watching: { on: false },
  stage: { panels: [], focus: null, colour: "gold", form: "sphere", faculty: null, task: null, card: null, view: null, sky: null },
  home: true, canCall: false, toFriend: "", loud: null,  // loud: how loud his voice is now, if the speaker can tell us
};

/* ---------------- state ---------------- */
function setState(state, extra = {}) {
  state = STATES[state] ? state : "idle";
  const works = ["routing", "thinking"].includes(state);
  if (works && !["routing", "thinking"].includes(hud.state)) hud.thinkingSince = Date.now();
  if (!works) hud.doing = "";
  if (!works || "stop" in extra) hud.stoppable = works && !!extra.stop;
  hud.state = state;
  document.body.dataset.state = state;
  if (["standby", "idle"].includes(state)) hud.route = "";
  let [label, hint] = STATES[state];
  if (state === "thinking") { hint = thinkingText(); if (extra.model) $("by").textContent = Insides.named(extra.model); }
  if (state === "listening" && extra.follow_up) hint = "Ask a follow-up, or stay quiet";
  if (state === "listening" && extra.walk) hint = "Listening for step commands";
  if (state === "listening" && extra.typing) { label = "Typing what you say"; hint = "Say “stop typing” to finish"; }
  if (state === "speaking" && hud.muted.voice) label = "Answering";
  if (hud.away && !["offline", "booting"].includes(state)) [label, hint] = [`On your ${hud.away}`, hud.canCall ? `Say “Hey ${hud.name}” and I'm back` : "Type to me and I'm back"];
  if (inLesson() && hud.lesson.talk) [label, hint] = hud.lesson.paused ? ["Paused", `Say “Hey ${hud.name}, carry on”`] : ["Your audience", `Say “Hey ${hud.name}, I'm done” at the end`];
  else if (inLesson() && hud.lesson.map) [label, hint] = hud.lesson.paused ? ["Paused", `Say “Hey ${hud.name}, carry on”`] : ["Mapping what you say", `Say “Hey ${hud.name}, I'm done” when you've finished`];
  else if (inLesson()) [label, hint] = hud.lesson.paused ? ["Paused", `Say “Hey ${hud.name}, carry on”, or “stop”`] : ["Taking notes", `Say “Hey ${hud.name}, stop” when the lesson is over`];
  if (watchingYou()) [label, hint] = ["Watching you", `Say “Hey ${hud.name}, ${hud.watching.listing ? "do the rest" : "done"}” when you've finished`];
  if (interpreting()) [label, hint] = [hud.muted.mic ? "Paused" : "Interpreting", "Say “stop interpreting” when you're done"];
  if (hud.cut) [label, hint] = CUT();
  if (hud.lesson.on && hud.lesson.notice) [label, hint] = [hud.lesson.paused ? "Call notes paused" : "Taking call notes", hud.lesson.notice];
  $("core-state").textContent = label;
  $("core-hint").textContent = hint;
  waiting();
  if (state === "offline") { endWeek(true); endDawn(); }
  if (state !== "offline") revive();  // who is up then comes from him, see catchUp
  else if (extra.goodbye) { setStage({ ...hud.stage, party: false, panels: [], task: null, faculty: null }); die(); }  // shut down, not just off to update himself
  drawPanel("models"); coreButton(); stir();
}
/* While he thinks: what a model is doing, if it says so (jarvis/working_on.py), for how long already, and a way to stop it. */
const secondsIn = () => Math.floor((Date.now() - hud.thinkingSince) / 1000);
const thinkingText = () => hud.doing || (secondsIn() < 20 ? "" : secondsIn() < 60 ? "Still working on it" : "This is a long one. I'm still on it");
function waiting() {
  const on = ["routing", "thinking"].includes(hud.state) && !interpreting() && !hud.cut, s = on ? secondsIn() : 0, time = $("core-time"), b = $("stop-it");
  time.hidden = s < 3;
  time.textContent = s < 3 ? "" : mins(s);
  b.hidden = !(on && s >= 3 && hud.click === "stop");
  document.body.classList.toggle("stoppable", !b.hidden);
}
/* The line to him is cut: he may have crashed, or be starting again. Nothing on the page is true any more, so he doesn't go on as if he thought. */
const CUT = () => [`Lost touch with ${hud.name}`, "Trying again. If this stays, start me again from my icon"];
let cutting = 0;
function cut(on) {
  if (on) {  // told again at every try, about once a second: the time runs from the first
    if (!cutting && !hud.cut && hud.state !== "offline") cutting = setTimeout(() => { cutting = 0; hud.cut = true; document.body.classList.add("cut"); setState(hud.state); }, 2500);  // a moment's break is nothing
    return;
  }
  clearTimeout(cutting); cutting = 0;
  if (!hud.cut) return;
  hud.cut = false; document.body.classList.remove("cut"); setState(hud.state);
}
/* He has gone along to another screen (jarvis/follow.py), or is back. The rest of this one stays as it is. */
function setAway(ev, first) {
  hud.away = ev.to || "";
  document.body.classList.toggle("away", !!hud.away);
  if (first && hud.away) core.gone = 1;
  if (ev.came) core.gone = 1;  // from the user's other computer: he arrives, though he never left
  setState(hud.state, hud.away ? {} : { model: hud.model });
}
/* He runs the screen: the buttons are only there while the mouse is (the typing box always, for one who can only type), and the sides of the screen fade
   into him once nothing has happened for a while. They stay while anything is due within 15 minutes. */
const lively = { mouse: Date.now(), any: Date.now() };
function stir(mouse) { lively.any = Date.now(); if (mouse) lively.mouse = lively.any; settle(); }
function settle() {
  const now = Date.now(), idle = ["standby", "idle", "offline"].includes(hud.state) && !hud.lesson.on && !hud.watching.on, typing = !!$("ask-input").value;
  const soon = [...data.lists.timers.map((t) => t.due), ...(data.lists.events || []).filter((e) => !e.all_day).map((e) => e.start), ...data.lists.needs.items.map((i) => i.due).filter(Boolean)].some((d) => { const s = (new Date(d) - now) / 1000; return s > 0 && s < 900; });
  document.body.classList.toggle("bare", now - lively.mouse > 7000 && !typing);
  document.body.classList.toggle("by-hand", hud.mic.mode === "off" && ["no microphone", "typing mode"].includes(hud.mic.why));
  document.body.classList.toggle("resting", idle && !soon && !typing && now - lively.any > 60000 && !document.querySelector(".home :focus-visible"));
}
for (const e of ["pointermove", "pointerdown", "keydown"]) addEventListener(e, (ev) => { stir(true); if (e !== "pointermove" || ev.movementX || ev.movementY) document.body.classList.remove("entering"); }, { passive: true });  // whoever wants the buttons doesn't wait for his entrance
/* What he is using, named beside him, and the minutes left on a timer as an arc round him. */
function around() {
  const i = RING.findIndex(([k]) => k === hud.stage.faculty), a = i / RING.length * Math.PI * 2 - Math.PI / 2, u = $("using");
  u.textContent = i < 0 ? "" : RING[i][1];
  if (i >= 0) { u.style.left = `${50 + Math.cos(a) * 74}%`; u.style.top = `${50 + Math.sin(a) * 68}%`; }
  const timer = data.lists.timers.find((t) => t.kind === "timer" && new Date(t.due) > Date.now()), left = timer ? (new Date(timer.due) - Date.now()) / 36e5 : 0;
  $("timer-arc").toggleAttribute("hidden", !(left > 0 && left <= 1));
  $("timer-arc").style.strokeDasharray = `${left * 100} 100`;
}
/* While a game is on, he is drawn about once every two seconds and nothing else moves. */
function setGame(name) {
  hud.game = name;
  if (name) { whole(true); endWeek(true); endDawn(); }
  document.body.toggleAttribute("data-game", !!name);
  $("gaming").hidden = !name;
  $("gaming").textContent = name ? `Game mode: ${name}` : "";
}
function setRecording(r) {
  $("recording").hidden = !r.on;
  $("recording-time").textContent = r.label || "";
  $("recording-sound").textContent = r.checking ? "Up to 3 seconds" : r.system ? (r.voice ? "Mic + Mac" : "Mac sound") : (r.voice ? "Mic on" : "Without sound");
}
$("recording").addEventListener("click", () => {
  if (!DEMO) post("/api/stop-recording", {}).catch(() => linked(false));
});

/* He is listening to a lesson: that is on the page, and in its title, for as long as it lasts. */
const inLesson = () => hud.lesson.on && ["standby", "idle", "listening"].includes(hud.state);
function setLesson(l) {
  hud.lesson = { on: !!l.on, paused: !!l.paused, subject: l.subject || "", since: Date.now() - (l.seconds || 0) * 1000, at: l.seconds || 0, notice: l.notice, micOnly: l.mic_only, talk: l.kind === "talk", map: l.kind === "map", target: l.target || 0 };
  setState(hud.state); renderMic();
}
/* The user is showing him how something is done: the same goes for that. */
const watchingYou = () => hud.watching.on && ["standby", "idle", "listening"].includes(hud.state);
function setWatching(w) { hud.watching = { on: !!w.on, listing: !!w.listing, steps: w.steps || 0 }; setState(hud.state); renderMic(); }
const watchingText = () => `Watching what you do${hud.watching.steps ? `, ${hud.watching.steps} step${hud.watching.steps === 1 ? "" : "s"} so far` : ""}`;
function lessonText() {
  const l = hud.lesson, s = l.paused ? l.at : Math.floor((Date.now() - l.since) / 1000);
  if (l.notice) return `Call notes${l.paused ? " paused" : l.micOnly ? " · microphone only" : ""}, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  if (l.talk) return `${l.paused ? "Paused" : l.target && s > l.target ? "Over time" : "Your talk"}, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}${l.target ? ` of ${Math.floor(l.target / 60)}:${String(l.target % 60).padStart(2, "0")}` : ""}`;
  if (l.map) return `${l.paused ? "Paused" : "Your mind map"}, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  return `${l.paused ? "Paused" : "Listening to your"}${l.paused ? "" : ` ${l.subject ? `${l.subject} ` : ""}lesson`}, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
const named = (who) => ({ friday: "Friday", ultron: "Ultron", edith: "Edith", own: core.own && core.own.name })[who] || hud.name, here = () => named(core.host);  // whoever is called by name now
/* Clicking the core starts listening, stops that again, or stops what he is doing. */
function coreButton() {
  const working = hud.stage.task && hud.stage.task.state === "working" || hud.stoppable && !hud.cut;
  hud.busy = talking() || working;  // which Esc stops
  hud.click = talking() ? "stop" : ["listening", "transcribing"].includes(hud.state) ? "enough" : working ? "stop" : ["standby", "idle"].includes(hud.state) && hud.canCall && !hud.muted.mic && !hud.lesson.on && hud.mic.why !== "no microphone" ? "talk" : "";
  const b = $("core-spot"), text = { stop: `Stop ${here()}`, enough: "Stop listening", talk: `Talk to ${here()}` }[hud.click] || here();
  b.disabled = !hud.click && !solid.globe() && document.activeElement !== b;  // a button that goes dead under the keyboard takes the keys with it
  if (b.title !== text) { b.title = text; b.setAttribute("aria-label", text); }
}

/* ---------------- microphone and voice ---------------- */
const micMode = () => hud.muted.mic ? "off" : hud.toFriend ? "open" : hud.mic.mode;
const talking = () => !hud.muted.voice && (hud.state === "speaking" || hud.voice);
/* What is off, and until when if a time was asked for. */
function mutedText(rest) {
  const till = (what) => hud.until[what] ? ` until ${new Date(hud.until[what] * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : "";
  if (hud.muted.mic && hud.muted.voice) return till("mic") === till("voice") ? `Voice and microphone muted${till("mic")}` : `Microphone muted${till("mic")}, voice too${till("voice")}`;
  if (hud.muted.mic) return `Microphone muted${till("mic")}`;
  return hud.noVoice ? rest : `Voice muted${till("voice")}. ${rest}`;  // without one from the start, that is nothing to point out
}
function renderMic() {
  const m = hud.mic;
  let text = { off: "Microphone off", wake: `Say “Hey ${m.named ? here() : hud.name}”`, interrupt: "Talk to interrupt", after: "Still listening" }[m.mode] || "Microphone off";
  if (m.mode === "off" && m.why === "press Enter") text = "Press Enter to talk";
  if (m.mode === "off" && m.why === "typing mode") text = "Typing only";
  if (m.mode === "off" && m.why === "no microphone") text = "No microphone. Type to me";
  if (m.mode === "open") text = Date.now() - hud.lastLoud < 700 ? "Hearing you" : m.why === "follow-up" ? "Still listening" : "Listening";
  if (m.mode === "open" && m.why === "walk") text = "Listening for step commands";
  if (m.mode === "open" && m.why === "interpreting" && text === "Listening") text = "Listening to you both";
  if (hud.lesson.on) text = lessonText();
  else if (hud.watching.on && m.mode !== "open") text = watchingText();
  if (hud.toFriend) text = hud.toFriend;
  if (hud.muted.mic || hud.muted.voice) text = hud.lesson.notice ? `${text} · ${mutedText("")}` : mutedText(text);
  $("mic").dataset.mode = hud.lesson.on && !hud.lesson.paused && !hud.muted.mic ? "open" : micMode();
  const title = WALL ? Wall.title : hud.lesson.on ? `● ${text}` : "Jarvis";  // whatever he is called, and not while he watches: he knows his own window by its title, and leaves out what is done in it
  if (document.title !== title) document.title = title;
  if ($("mic-text").textContent !== text) $("mic-text").textContent = text;
  coreButton();
  if (hud.state === "thinking" && !hud.lesson.notice && !interpreting() && !hud.away && !hud.cut) { const text = thinkingText(); if ($("core-hint").textContent !== text) $("core-hint").textContent = text; }
  waiting();
  document.body.classList.toggle("speaking", talking());
  Film.duck(); Replay.duck();
  $("mic-fill").style.width = Math.min(100, hud.level * 260) + "%";
}
function setMic(ev) {
  const before = hud.mic.mode, why = ev.why;
  hud.mic = { mode: ev.mode || "off", why, until: ev.until };
  if (!hud.muted.mic) {
    if (before !== "open" && hud.mic.mode === "open") earcon(why === "interrupted" ? "cut" : "open");
    if (before === "open" && hud.mic.mode !== "open") earcon(why === "heard you" ? "got" : "close");
  }
  renderMic();
}
function setMuted(m) {
  hud.muted = { voice: !!m.voice, mic: !!m.mic };
  if (m.until) hud.until = m.until;
  for (const what of ["voice", "mic"]) {
    const b = $(`mute-${what}`), on = hud.muted[what];
    b.classList.toggle("on", on);
    b.querySelector("span").textContent = `${on ? "Unmute" : "Mute"} ${what}`;
    b.title = what === "voice" ? (on ? `Let ${hud.name} speak again` : `Silence ${hud.name}; answers stay on screen`)
      : on ? `Let ${hud.name} hear you again` : `Stop ${hud.name} hearing you; typing still works`;
  }
  if (hud.state === "speaking" && !hud.lesson.notice) $("core-state").textContent = hud.muted.voice ? "Answering" : "Speaking";
  renderMic();
}
/* The webcam, for hand gestures. Never hidden with the other buttons: that it is on has to be plain. */
function setHands(h) {
  const b = $("camera");
  b.hidden = !(h && (h.on || h.live));
  if (b.hidden) return;
  for (const what of ["live", "seen", "done"]) b.classList.toggle(what, !!h[what]);
  $("camera-text").textContent = h.text;
  b.title = "Turn hand gestures off";
}
/* The last minute of what the PC plays is kept, for "what did he just say?" (missed.py). Never hidden either. */
/* He does things without asking first (always_allow.py). Never hidden, and one press ends it. */
function setUnasked(a) { $("unasked").hidden = !(a && a.on); }
/* The user's phone has the mouse and keyboard (phone_remote.py). */
function setRemote(r) { $("remote").hidden = !(r && r.on); $("remote-text").textContent = `${(r && r.name) || "Phone"} remote on`; }
function setMissed(m) { $("hearing").hidden = !(m && m.on); }
/* The last hour of the screen is kept (rewind.py). */
function setRewind(r) { $("rewinding").hidden = !(r && r.on); }
/* What the PC plays is being subtitled (subtitles.py). */
function setSubtitles(s) { $("subtitling").hidden = !(s && s.on); $("subtitling-text").textContent = (s && s.text) || "Subtitles on"; }
/* He listens to the room for the doorbell or the user's name (room_ears.py). */
function setRoom(r) { $("room-ears").hidden = !(r && r.on); $("room-ears-text").textContent = (r && r.text) || "Room ears on"; }
/* The user talks to a friend, or a friend to them (walkie.py). Lit while the microphone, or their voice, is open. */
function setWalkie(w) {
  const b = $("walkie");
  b.hidden = !(w && w.on);
  hud.toFriend = w && w.live && w.mine ? w.text : "";
  if (!b.hidden) { b.classList.toggle("live", !!w.live); b.title = w.mine ? "Shut the microphone" : "Stop hearing them"; $("walkie-text").textContent = w.text; }
  renderMic();
}
/* Short sounds so the state is clear without looking: a rising chime when the mic
   opens, a falling one when Jarvis has heard you, a low note when it stops listening. */
let audioCtx = null;
function audio() {
  audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === "suspended") audioCtx.resume();
  return audioCtx;
}
function earcon(kind) {
  if (!hud.sounds || hud.muted.voice || hud.lesson.on) return;
  try {
    audio();
    const notes = { open: [660, 990], got: [880, 587], close: [392], cut: [1175], ask: [587, 784, 988], alert: [880, 1175, 880, 1175] }[kind] || [];
    notes.forEach((f, i) => {
      const t = audioCtx.currentTime + i * 0.09, o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = "sine"; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.18, t + 0.015);
      g.gain.exponentialRampToValueAtTime(0.0001, t + (kind === "close" ? 0.35 : 0.16));
      o.connect(g).connect(audioCtx.destination);
      o.start(t); o.stop(t + 0.4);
    });
  } catch { /* no audio device: the HUD still shows the state */ }
}
addEventListener("pointerdown", () => { if (audioCtx && audioCtx.state === "suspended") audioCtx.resume(); });

/* ---------------- clock, weather and the next reminder, always in view ---------------- */
function tick() {
  const now = new Date();
  $("clock").textContent = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  $("date").textContent = now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  const next = data.lists.timers.find((t) => new Date(t.due) > now);
  $("glance-timer").hidden = !next;
  if (next) { $("gt-what").textContent = timerName(next); isolateLabels($("gt-what")); $("gt-left").textContent = left(next.due); }
  drawHome(); around(); settle(); songTime(); Centre.tick(); renderSky(); renderLyrics(); dawnClock();
  if (!now.getSeconds()) drawPanel("weather");  // the time on the curve
  for (const el of document.querySelectorAll("[data-due]")) el.textContent = left(el.dataset.due);
}
function gotWeather(w) {
  data.weather = w;
  $("glance-wx").hidden = !w || !!w.error;
  if (w && !w.error) {
    $("gwx-icon").innerHTML = wxIcon(w.icon, w.is_day);
    $("gwx-temp").textContent = `${Math.round(w.temp)}°`;
    $("gwx-text").textContent = w.text;
  }
  drawPanel("weather");
}
/* somewhere else he was asked about ("what's the weather in London?") */
async function loadAway(place) {
  let w;
  try { w = await get("/api/weather?shown=1"); } catch { w = { error: "No weather just now." }; }
  if ((hud.stage.forecast || {}).place === place) { data.away = { ...w, asked: place }; drawPanel("weather"); }
}
let showNumber = 0;
async function get(path) {
  const before = showNumber;
  if (hud.stage.show && path !== "/api/info") throw Error("Off for the show");
  const result = await (await fetch(WALL && path === "/api/info" ? path + "?wallpaper=1" : path)).json();
  if (before !== showNumber) throw Error("The show changed the screen");
  return result;
}
async function loadWeather() { if ((hud.stage.forecast || {}).place) loadAway(hud.stage.forecast.place); try { gotWeather(await get("/api/weather")); } catch { gotWeather({ error: "No weather just now." }); } }
async function loadSystem() { if (hud.stage.panels.includes("system") || Centre.has("system")) try { data.system = await get("/api/system"); drawPanel("system"); } catch { /* server gone */ } }
async function loadLists() { try { data.lists = await get("/api/lists"); drawPanel("needs"); drawPanel("timers"); drawPanel("pipelines"); drawPanel("models"); drawHome(); Centre.tick(); } catch { /* server gone */ } }

async function loadGuide() { try { data.guide = await get("/api/guide"); drawPanel("guide"); } catch { /* server gone */ } }

/* ---------------- the song that is on (jarvis/song_panel.py) ---------------- */
const mins = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function setSong(s) {
  const was = hud.song, up = !!(s && s.title), box = $("song");
  hud.song = up ? { ...s, since: performance.now() } : null;
  document.body.classList.toggle("has-song", up);
  if (!up) { box.hidden = true; return renderLyrics(); }
  if (!was || was.title !== s.title || was.artist !== s.artist) { box.classList.remove("new"); void box.offsetWidth; box.classList.add("new"); }
  box.hidden = false; box.classList.toggle("paused", !s.playing);
  $("song-on").textContent = s.playing ? "Now playing" : "Paused";
  for (const [id, text] of [["song-title", s.title], ["song-by", s.artist], ["song-album", s.album]]) { $(id).textContent = $(id).title = text || ""; $(id).hidden = !text; }
  const art = $("song-art"), from = s.art ? DEMO ? s.art : `/api/cover?n=${s.art}` : "";
  if (!from) { art.hidden = true; art.removeAttribute("src"); } else if (art.getAttribute("src") !== from) { art.hidden = true; art.src = from; }
  if (!from) party.cover();
  songTime(); renderLyrics();
}
$("song-art").addEventListener("load", ({ target: art }) => {  // Spotify hands Windows its covers small, on a clear square with its logo below: only the cover is wanted
  const g = document.createElement("canvas").getContext("2d");
  g.drawImage(art, 0, 0);
  art.classList.toggle("framed", art.naturalWidth === 300 && art.naturalHeight === 300 && !g.getImageData(2, 2, 1, 1).data[3]);
  art.hidden = false;
  party.cover();
});
$("song-art").addEventListener("error", () => party.cover());
/* Its sound as a waveform, for Spotify: the bars come with the music events, and drawWave eases them there on his frames. */
const wave = { to: [], at: [], heard: -9999, ink: "", flat: true };
function hearWave(ev) { if (ev.wave) { if (!wave.to.length) wave.at = ev.wave.map(() => 0); wave.to = ev.wave; wave.heard = performance.now(); if (hud.song && $("song-wave").hidden) songTime(); } }
function drawWave(now, dt) {
  const c = $("song-wave"), on = now - wave.heard < 400;
  if (c.hidden || (!on && wave.flat)) return;
  const dpr = Math.min(2, devicePixelRatio || 1), w = Math.round(c.clientWidth * dpr), h = Math.round(c.clientHeight * dpr), g = c.getContext("2d");
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  wave.at = wave.at.map((v, i) => { const to = on ? wave.to[i] / 99 : 0; return v + (to - v) * (1 - Math.exp(-dt * (to > v ? 26 : 9))); });
  wave.flat = !on && Math.max(...wave.at) < 0.01;
  g.clearRect(0, 0, w, h); g.fillStyle = wave.ink; g.beginPath();
  const n = wave.at.length, step = w / n, thick = Math.max(1, step * 0.55);
  wave.at.forEach((v, i) => { const tall = Math.max(thick, (wave.flat ? 0 : v) * h); g.roundRect(i * step + (step - thick) / 2, (h - tall) / 2, thick, tall, thick / 2); });
  g.fill();
}
function songTime() {
  const c = $("song-wave");
  c.hidden = !(hud.song && hud.song.app === "Spotify" && wave.to.length) || still.matches;
  if (!c.hidden) wave.ink = getComputedStyle(c).color;
  const s = hud.song, known = s && s.position != null && s.duration > 0;
  $("song-time").hidden = !known;
  if (!known) return;
  const at = Math.min(s.duration, s.position + (s.playing ? (performance.now() - s.since) / 1000 : 0));
  $("song-at").textContent = mins(at); $("song-left").textContent = `-${mins(s.duration - at)}`;
  $("song-fill").style.right = `${100 - pct(at / s.duration * 100)}%`;
}

/* ---------------- conversation ---------------- */
const by = (m) => ({ instant: "on this computer", cache: "from memory" }[m] || m || "");
function addLog(e) {
  const kind = { heard: "you", reply: "him", error: "fault" }[e.event];
  if (!kind) return;
  data.log.push({ kind, number: e.reply_number, who: kind === "you" ? "You" : kind === "him" ? e.who || hud.name : "Fault", text: e.text || e.message || "",
    meta: kind === "him" ? Insides.named(e.model) : e.source === "typed" ? "typed" : e.source === "schedule" ? "your repeating job" : "" });
  data.log = data.log.slice(-60);
  drawPanel("log");
}
let typer = null;
function typeAnswer(text) {
  clearInterval(typer);
  const box = $("answer"), shown = box.textContent;
  let i = shown && text.startsWith(shown) ? shown.length : 0;  // a streamed answer is already there
  const step = still.matches ? text.length : Math.max(1, Math.round(text.length / 120));
  typer = setInterval(() => {
    i += step;
    box.textContent = text.slice(0, i); box.scrollTop = box.scrollHeight;
    if (i >= text.length) { clearInterval(typer); isolateLabels(box); }
  }, 18);
}

/* ---------------- events ---------------- */
function setStage(s) {
  if (WALL && s.show?.guest && !hud.stage.show?.guest) {
    showNumber++;
    data.log = []; data.lists.events = []; data.lists.timers = [];
    $("wall-next").replaceChildren(); $("wall-next").shown = "";
  }
  if (WALL) { s = Wall.only(s); document.body.classList.toggle("visited", !!s.show); }  // what is next today is nobody else's business
  else if (s.show || hud.stage.show) s = showFrame(s);
  const asked = s.task && s.task.state === "waiting" && !(hud.stage.task && hud.stage.task.state === "waiting");
  const opened = s.panels.includes("system") && !hud.stage.panels.includes("system");
  const guide = s.panels.includes("guide") && !(hud.stage.panels.includes("guide") && hud.stage.guide.topic === s.guide.topic);
  const at = s.forecast || {}, was = hud.stage.forecast || {};
  if (at.place !== was.place || at.day !== was.day || !s.panels.includes("weather")) data.wxDay = "";
  s = Centre.only(s);  // what is on the wall already isn't put up again in the middle
  hud.stage = s;
  if (s.show && !$("match").hidden) setMatch(null);
  party.sync(s); House.told(s); Guard.told(s.guard);
  if (at.place && at.place !== was.place && !DEMO) loadAway(at.place);
  renderStage(); Centre.lay(); renderSky(); renderLyrics(); around(); stir(); setPaper(s.paper); Easy.suggest();
  if (guide && !DEMO) {
    loadGuide();
    document.querySelector('.panel[data-panel="guide"] .body').scrollTop = 0;
  }
  Settings.shown(s);
  if (asked) earcon("ask");
  if (opened && !DEMO) loadSystem();
  if (!DEMO && (s.panels.includes("timers") || s.panels.includes("pipelines") || s.panels.includes("needs"))) loadLists();
}
function setRecord(on) {
  $("off-record").hidden = !on;
  $("ask-input").spellcheck = !on;
  clearInterval(typer);
  $("heard").textContent = $("answer").textContent = "";
  asked.length = back = 0;
}
function handle(ev) {
  if (ev.event === "off_record") return setRecord(ev.on);
  if (ev.event === "private_reply") {
    if (!WALL && !hud.stage.show) {
      clearInterval(typer);
      $("heard").textContent = $("by").textContent = "";
      $("answer").textContent = ev.text;
    }
    return;
  }
  if (hud.stage.show && !(ev.event === "stage" && "show" in ev) &&
      !["state", "mic", "level", "voice", "voice_level", "mute", "alert", "hands", "recording", "window", "wallpaper", "easy", "power"].includes(ev.event)) return;
  if (party.on && ["partial", "reply", "alert", "error"].includes(ev.event)) party.caption(ev);
  switch (ev.event) {
    case "wallpaper": if (WALL) Wall.told(ev); break;
    case "state": if (WALL) Wall.state(ev); setState(ev.state, ev); renderMic(); break;
    case "power": Power.told(ev); break;
    case "window": OwnWindow.told(ev); break;
    case "level": hud.level = ev.value; if (ev.value > 0.06) hud.lastLoud = Date.now(); break;
    case "mic": setMic(ev); break;
    case "lesson": setLesson(ev); break;
    case "between": if (!WALL) setBetween(ev); break;
    case "recording": setRecording(ev); break;
    case "watching": setWatching(ev); break;
    case "missed": setMissed(ev); break;
    case "subtitles": setSubtitles(ev); break;
    case "room": setRoom(ev); break;
    case "walkie": setWalkie(ev); break;
    case "rewind": setRewind(ev); break;
    case "always_allow": setUnasked(ev); break;
    case "remote": setRemote(ev); break;
    case "leaving": setLeaving(ev); break;
    case "game": setGame(ev.on ? ev.name || "a game" : ""); break;
    case "alert": earcon("alert"); break;
    case "stage": setStage(ev); Fireworks.told(ev); break;
    case "settings": Settings.load(); break;
    case "helpers": Helpers.set(ev.jobs); break;
    case "centre": if (Centre.up) loadLists(); break;
    case "mute": setMuted(ev); break;
    case "hands": setHands(ev); break;
    case "voice": hud.voice = !!ev.on; hud.loud = null; renderMic(); break;
    case "music": hearWave(ev); if (!ev.still) hearMusic(ev); break;
    case "song": setSong(ev); break;
    case "match": if (!WALL) setMatch(ev); break;
    case "lyrics": setLyrics(ev); break;
    case "week": weekEvent(ev); break;
    case "known": if (!WALL) { if (ev.do === "forget") { setRecord(!$("off-record").hidden); data.log = []; drawPanel("log"); } else if (ev.do === "close") Known.close(true); else Known.open(ev.about); } break;
    case "wake": wakeEvent(ev); break;
    case "fireworks": Fireworks.begin(ev.at); break;
    case "character": character(ev.who, true, ev.own); break;
    case "away": setAway(ev); break;
    case "council": Council.told(ev); $("by").textContent = !ev.who ? "" : ev.verdict ? "The verdict" : named(ev.who); break;
    case "voice_level": hud.loud = ev.value; break;
    case "doing": hud.doing = ev.text; renderMic(); break;
    case "heard": core.worked = 0; fault(null); if (/jarvis/i.test(ev.text)) core.alarm = performance.now(); $("heard").textContent = ev.text; isolateLabels($("heard")); document.body.classList.remove("by-himself"); $("answer").textContent = ""; $("by").textContent = ""; clearInterval(typer); addLog(ev); break;
    case "route": {
      hud.route = ev.route; hud.model = ev.model;
      const row = data.routes.find((r) => r.name === ev.route);  // ChatGPT or Claude: show the one in use
      if (row && ev.by) Object.assign(row, { by: ev.by, how: ev.how });
      drawPanel("models"); break;
    }
    case "partial":
      fault(null); clearInterval(typer); $("answer").textContent = ev.text; isolateLabels($("answer")); $("answer").scrollTop = $("answer").scrollHeight;
      if (ev.private) setTimeout(() => { if ($("answer").textContent === ev.text) $("answer").textContent = ""; }, 20000);
      break;
    case "reply":
      if (WALL && ev.route === "match") break;
      if (hud.away && ev.route === "reminders") { $("heard").textContent = ""; document.body.classList.add("by-himself"); }  // for whoever is at this screen all the same
      fault(null); typeAnswer(ev.text); if (ev.route !== "match") addLog(ev); dawnSaid(ev.text);
      $("by").textContent = ev.model === "instant" ? "" : `${Insides.named(ev.model)}, ${ev.seconds} s`;
      if (ev.model === "cache") hud.fromMemory = Date.now();
      if (!DEMO) loadLists();
      Settings.load();
      break;
    case "error": addLog(ev); clearInterval(typer); $("answer").textContent = ev.said || ev.message; fault(ev); setState("error"); break;
    case "easy": Easy.wear(ev); Settings.load(); break;
  }
  Easy.told(ev); Insides.told(ev);
}
/* It went wrong: what to do about it stays there until the next request. */
function fault(ev) {
  document.body.classList.toggle("fault", !!ev);
  $("again").hidden = !(ev && ev.next);
  if (ev && ev.next) { $("again").textContent = ev.next === "run your setup" ? "Sign in again" : "Try again"; $("again").dataset.next = ev.next; }
  if (ev) $("by").textContent = ev.said && ev.message !== ev.said ? ev.message.split("\n")[0].slice(0, 160) : "";
}
$("again").addEventListener("click", () => say($("again").dataset.next));
$("stop-it").addEventListener("click", () => say("stop"));
function linked(ok) {
  ok = ok || hud.state === "offline";  // he said goodbye: nothing is lost
  $("lost").hidden = ok;
  $("lost").textContent = ok ? "" : `Lost touch with ${hud.name}. I'm trying again. If this stays, start me again from my icon.`;
}
async function catchUp(first) {
  const before = showNumber, info = await get("/api/info");
  if (before !== showNumber) return;
  setRecord(info.off_record);
  if (info.off) return;  // that is off.py, which knows nothing of him
  if (hud.page && info.page && hud.page !== info.page) return location.reload();  // he came back from an update with a new page
  hud.page = info.page;
  hud.name = info.name; hud.user = info.user; document.title = WALL ? Wall.title : "Jarvis";  // whatever he is called: it is how his own window is found
  data.routes = info.routes; data.router = info.router;
  hud.home = info.home !== false; hud.canCall = !!info.can_call;
  OwnWindow.told(info.window || {});
  Easy.wear(info.easy || {});
  setGame(info.game || ""); if (!WALL) { setSong(info.song); setMatch(info.match); setLyrics(info.lyrics); setBetween(info.between || {}); }
  hud.sounds = info.sounds !== false && !WALL; hud.voice = !!info.voice; hud.mic = info.mic || { mode: "off" };
  data.log = []; (info.log || []).forEach(addLog);
  hud.until = info.muted_until || {}; hud.noVoice = info.can_mute.voice === false;
  hud.muted = { voice: !!info.muted.voice || info.can_mute.voice === false, mic: !!info.muted.mic };
  if (info.entrance && !WALL && (await (await post("/api/entrance", {})).json()).ok && (first || core.fell)) enter(!!core.fell);  // he has just been started
  if (before !== showNumber) return;
  if (info.known != null && !WALL && !Known.up) Known.open(info.known);  // asked for while his window was closed
  hud.asking = core.held = false;
  for (const what of ["voice", "mic"]) $(`mute-${what}`).hidden = info.can_mute[what] === false;
  setLesson(info.lesson || {}); setWatching(info.watching || {}); if (!WALL) setRecording(info.recording || {});
  setAway({ to: info.away }, first); setState(info.state); character(info.character || "jarvis", false, info.own); Council.told(info.council || {}); setMuted(info.muted); setHands(info.hands); setMissed(info.missed); setRewind(info.rewind); setSubtitles(info.subtitles); setRoom(info.room); setWalkie(info.walkie); setUnasked(info.always_allow); setRemote(info.remote);
  if (info.stage) setStage(info.stage);
  Easy.typed(info.can_mute.mic === false);
  if (!WALL) Helpers.set(info.helpers || []);
  wakeEvent(info.wake || { do: "end" }, true);
  if (info.fireworks != null) Fireworks.begin(info.fireworks);
  if (first) { loadLists(); setTimeout(loadLists, 4000); }  // by then Outlook has answered
}
async function connect() {
  core.held = true;
  let opened = false;
  try { await catchUp(true); } catch { opened = true; /* onopen tries again */ }
  core.held = false;
  const es = new EventSource(`/events${location.search}`);
  es.onopen = async () => {
    if (opened) {  // Jarvis was restarted
      hud.asking = true;
      try { await catchUp(false); } catch { /* the next event will update it */ }
      hud.asking = false; if (hud.state !== "offline") revive();
    }
    opened = true; linked(true); cut(false); if (WALL) Wall.lost(false); else OwnWindow.here();  // only now does the page hear the answer
  };
  es.onerror = () => { linked(false); cut(true); if (WALL) Wall.lost(true); };
  es.onmessage = (m) => handle(JSON.parse(m.data));
}

/* ---------------- what the user does here ---------------- */
const post = (path, body) => {
  const headers = { "Content-Type": "application/json" };
  if (hud.stage.show?.guest?.page) headers["X-Jarvis-Visit"] = hud.stage.show.guest.page;
  return fetch(path, { method: "POST", headers, body: JSON.stringify(body) });
};
async function say(text, preview) {
  if (DEMO && hud.stage.show) return finishDemoShow();
  if (DEMO) return demoSay(text);
  try { await post("/api/ask", { text, preview }); } catch { linked(false); }
}
function panel(name, what) {
  if (DEMO) return demoPanel(name, what);
  post("/api/stage", { panel: name, do: what }).catch(() => linked(false));
}
function card(what, n) {
  if (DEMO) return demoCard(what, n);
  post("/api/card", { do: what, n }).catch(() => linked(false));
}
function mute(what) {
  const on = !hud.muted[what];
  if (DEMO) return handle({ event: "mute", ...hud.muted, [what]: on });
  post("/api/mute", { what, on }).catch(() => linked(false));
}
$("camera").addEventListener("click", () => DEMO ? setHands(null) : post("/api/hands", {}).catch(() => linked(false)));
$("remote").addEventListener("click", () => DEMO ? setRemote(null) : post("/api/remote", {}).catch(() => linked(false)));
$("unasked").addEventListener("click", () => DEMO ? setUnasked(null) : post("/api/always-allow", {}).catch(() => linked(false)));
$("hearing").addEventListener("click", () => DEMO ? setMissed(null) : post("/api/missed", {}).catch(() => linked(false)));
$("rewinding").addEventListener("click", () => DEMO ? setRewind(null) : post("/api/rewind", { off: true }).catch(() => linked(false)));
$("room-ears").addEventListener("click", () => DEMO ? setRoom(null) : post("/api/room", {}).catch(() => linked(false)));
$("walkie").addEventListener("click", () => DEMO ? setWalkie(null) : post("/api/walkie", {}).catch(() => linked(false)));
$("subtitling").addEventListener("click", () => DEMO ? setSubtitles(null) : post("/api/subtitles", {}).catch(() => linked(false)));
const asked = []; let back = 0;
for (const b of document.querySelectorAll("[data-mute]")) b.addEventListener("click", () => mute(b.dataset.mute));
$("ask").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("ask-input").value.trim();
  if (!text) return;
  $("ask-input").value = ""; if (!hud.stage.show?.guest && $("off-record").hidden) asked.push(text);
  if (asked.length > 60) asked.shift();  // the same short history as the conversation panel
  back = asked.length; say(text);
});
$("ask-input").addEventListener("keydown", (e) => {  // up and down go through what was typed before
  const to = { ArrowUp: back - 1, ArrowDown: back + 1 }[e.key];
  if (to === undefined || to < 0 || to > asked.length) return;
  e.preventDefault(); back = to; $("ask-input").value = asked[to] || "";
});
for (const [e, f] of [["pointerdown", "hold"], ["wheel", "wheel"]]) $("core-spot").addEventListener(e, (ev) => solid.globe() && solid[f](ev), { passive: false });  // he is the globe: it is turned where he is
$("core-spot").addEventListener("click", () => {
  if (solid.dragged) return;
  if (hud.click === "stop") say("stop");
  if (hud.click === "enough") return DEMO ? SCENES.idle() : post("/api/talk", { on: false }).catch(() => linked(false));  // what was said so far is forgotten
  if (hud.click === "talk") DEMO ? SCENES.listening() : post("/api/talk", {}).catch(() => linked(false));
});
/* A message is about to go (jarvis/last_moment.py), and there is no strip over the other windows to say so (ev.page). */
let leavingTimer, leavingNotice;
function setLeaving(ev) {
  clearTimeout(leavingTimer);
  leavingNotice = ev.notice;
  const box = $("leaving");
  box.hidden = !(ev.on && ev.page);
  if (box.hidden) {
    $("leaving-who").textContent = $("leaving-words").textContent = "";
    return;
  }
  $("leaving-who").textContent = ev.app === "Toddle" ? `Handing in ${ev.who || "your work"}` : ev.who ? `Sending to ${ev.who}` : `Sending your ${ev.app === "email" ? "email" : "message"}`;
  $("leaving-words").textContent = ev.words ? `“${ev.words}”` : ev.app;
  $("leaving-undo").disabled = false;
  $("leaving-left").getAnimations().forEach((a) => a.cancel());
  function start() {
    // A paused animation or a disconnected server must not leave private text behind.
    clearTimeout(leavingTimer);
    leavingTimer = setTimeout(() => setLeaving({ on: false }), ev.seconds * 1000);
    $("leaving-left").animate([{ transform: "scaleX(1)" }, { transform: "scaleX(0)" }], { duration: ev.seconds * 1000, fill: "forwards" });
  }
  if (!ev.notice) return start();
  leavingTimer = setTimeout(() => setLeaving({ on: false }), (ev.seconds + 3) * 1000);
  // Give the browser a paint between laying out Undo and acknowledging it.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (ev.notice !== leavingNotice || document.hidden || WALL || DEMO || !$("leaving-undo").getClientRects().length) return;
    start();
    post("/api/leaving", { notice: ev.notice }).catch(() => linked(false));
  }));
}
function undoLeaving() {
  $("leaving-undo").disabled = true;
  if (DEMO) return setLeaving({ on: false });
  post("/api/undo", {}).catch(() => linked(false));
}
$("leaving-undo").addEventListener("click", undoLeaving);
$("quick").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || needsPressed(b)) return;
  if (b.dataset.say) say(b.dataset.say);
  if (b.dataset.panel) panel(b.dataset.panel, "show");
});
/* On the list of what needs the user: leave one out, or read a draft. */
function needsPressed(b) {
  if (b.dataset.read) needsRead(b);
  else if (b.dataset.skip) {
    const n = data.lists.needs;
    data.lists.needs = { ...n, items: n.items.filter((i) => i.key !== b.dataset.skip) };
    drawHome(); drawPanel("needs");
    if (!DEMO) post("/api/needs", { skip: b.dataset.skip }).then(loadLists).catch(() => linked(false));
  } else return false;
  return true;
}
$("shelf").addEventListener("click", (e) => {
  const b = e.target.closest("[data-panel]");
  if (b) panel(b.dataset.panel, b.getAttribute("aria-pressed") === "true" ? "hide" : "show");
});
$("glance-wx").addEventListener("click", () => panel("weather", "show"));
$("glance-timer").addEventListener("click", () => panel("timers", "show"));
$("stage").addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (needsPressed(b)) return;
  if (b.classList.contains("x")) panel(b.closest(".panel").dataset.panel, "hide");
  const signing = b.closest(".signing");
  if (signing && b.dataset.say) {
    const page = signing.querySelector("img");
    if (page.complete && page.naturalWidth && !document.hidden) say(b.dataset.say, signing.dataset.preview);
    return;
  }
  if (b.dataset.say) { b.closest(".confirm")?.querySelectorAll("button").forEach((x) => { x.disabled = true; }); say(b.dataset.say); }
  if ("topic" in b.dataset) post("/api/stage", { panel: "guide", do: "show", topic: b.dataset.topic }).catch(() => linked(false));
  if (b.dataset.try) { $("ask-input").value = b.dataset.try; $("ask-input").focus(); }  // to change first, or just send
  if (b.dataset.day) { data.wxDay = b.dataset.day; drawPanel("weather"); document.querySelector(`[data-day="${b.dataset.day}"]`)?.focus(); }
  if (b.dataset.turn) card("turn", +b.dataset.turn);
  if (b.dataset.tick) card("tick", +b.dataset.tick);
  if (b.dataset.pic) tellPictures(b.closest(".pics").dataset.key, "pick", hud.stage.card.at === +b.dataset.pic ? null : +b.dataset.pic);  // the large one goes back among the rest
  if ("copy" in b.dataset && hud.stage.card) {
    try { await navigator.clipboard.writeText(hud.stage.card.text); b.textContent = "Copied"; } catch { b.textContent = "Couldn't copy. Select the text to copy it."; }
  }
});
addEventListener("keydown", (e) => {  // Esc stops him; anything else starts typing
  if (e.defaultPrevented || document.querySelector("dialog[open]")) return;
  const at = document.activeElement || document.body, idle = !at.closest("input, textarea, select, [contenteditable], [role=dialog], iframe");
  if (e.key === "Escape" && hud.stage.show && !["end", "sharing"].includes(hud.stage.show.cue)) return say("stop");
  if (e.key === "Escape" && !$("leaving").hidden) return undoLeaving();
  if (e.key === "Escape" && hud.busy) say("stop");
  else if (e.key === "Escape" && at.closest(".stage .panel") && Easy.byKeys(at)) panel(at.closest(".panel").dataset.panel, "hide");
  else if (e.key === "Escape") OwnWindow.escape();
  if (e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey && idle) $("ask-input").focus();
});

/* ---------------- start ---------------- */
function start() {
  if (WALL && Wall.mac) return;  // Jarvis.app gives this page a small picture only. No HUD events, log, lists or polling.
  tick(); renderStage(); renderMic(); requestAnimationFrame(draw);
  const often = (what, ms) => setInterval(() => { if (!WALL || !Wall.unseen) what(); }, ms);  // nothing at all for a wallpaper nobody can see
  often(tick, 1000); often(renderMic, 250);
  if (DEMO) return runDemo();
  connect();
  loadWeather(); often(loadWeather, 10 * 60 * 1000);
  often(loadSystem, 3000); often(loadLists, 15000);
}
addEventListener("DOMContentLoaded", start);

// Jarvis.app has opened the conversation on one of the last three answers.
function jumpToReply(n, tries = 30) {
  requestAnimationFrame(() => {
    const row = document.querySelectorAll(".talk > div")[data.log.findIndex(e => e.number === n)];
    if (!row && tries) return jumpToReply(n, tries - 1);
    if (row) {
      row.tabIndex = -1;
      row.focus();
      row.scrollIntoView({block: "center"});
    }
  });
}
