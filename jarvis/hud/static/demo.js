"use strict";
/* ?demo=1 plays a session without Python. ?demo=<scene> freezes one: idle, listening, thinking,
   thinking-long, thinking-listening, fault, cut (the line to him), reading, screen, confirm, table, chart, line, my-day, my-week, ticks, board, board-done, mind-map, mind-map-done, weather, music, song, song-paused, song-table, song-plain, lyrics, lyrics-arabic, lyrics-long, lyrics-none (the words of the song, lyrics.js), between, between-arabic (two people talking through him, between.js), pictures, pictures-one, video, model, model-apart, model-part, lab, lab-double (the physics lab, lab.js), dream, dream-building (a world he built, place.js), palace, palace-test (a memory palace, palace.js), globe, globe-news, heavens, heavens-find, heavens-station, planes, planes-none, chess, chess-hint, chess-mate (you lost), game, leaving, hand, palm, full, needs, calm (nothing needs you), shutdown,
   power, power-on, power-friday, power-on-friday (shut down, and started again with the button, power.js),
   week, week-quiet (the week in 30 seconds), entrance, mend (his entrance, from nothing and from his wreck), ultron (awake), ultron-talking, takeover, comeback, ultron-shutdown,
   sunrise, sunrise-snooze, sunrise-up (woken like in the films), sunrise-late (as it is a while in),
   clean-slate (what it would do), fireworks (how it ends, fireworks.js),
   mission, mission-planning, mission-asking, mission-way, mission-town, mission-over (a mission's board, mission.js),
   stars (his notes as a sky), stars-lit, stars-song (with an answer from three of them),
   project, project-reading, preview, preview-drawing (a Claude project and an idea of it, project_room.py),
   friday (there), friday-talking, handover, handback, friday-pushed-out, friday-back, friday-shutdown,
   edith (there), edith-talking, edith-handover, edith-handback, edith-friday, edith-pushed-out, edith-back, edith-shutdown, edith-figure, edith-figure-shutdown,
   own, own-flame, own-crystal, own-swarm, own-galaxy, own-face (the one the user made up, in each look), own-talking, own-made, own-back, own-new-look, own-shutdown, own-figure, own-figure-shutdown,
   settings-own (its page),
   insides, insides-run, insides-memory, insides-listening, insides-thinking, insides-table, insides-friday, insides-edith, insides-ultron (taken apart, insides.js),
   figure (on his feet), figure-talking, figure-thinking, figure-table, stand, sit,
   settings, settings-style, settings-privacy, settings-waiting (settings.js),
   replay, replay-held, replay-end (a clip he goes through after a match, replay.js),
   centre, centre-quiet, centre-card, centre-asking, centre-moved, centre-news (his window as a wall of panels, centre.js),
   threads (four longer jobs at once), thread, thread-asking, thread-done (the page of one, thread.js),
   helpers, helpers-standing, helpers-stars, helpers-table, job, job-asks, job-done, legion, show (one minute for a visitor). */

const later = (ms) => new Promise((r) => setTimeout(r, ms));
const DEMO_ROUTES = [["chat", "Everyday chat", "Small talk, quick facts and simple questions", "Claude Sonnet", "Answers quickly"], ["pc", "Doing things for you", "Apps, windows, music, messages, email and your calendar", "Claude Opus", "Answers quickly"],
  ["writing", "Writing", "Emails, summaries and longer explanations", "Claude Opus", "Thinks first"], ["coding", "Code", "Scripts, formulas and fixing what doesn't run", "Claude Opus", "Thinks first"],
  ["reasoning", "Hard questions", "Maths, planning and tricky decisions", "GPT-6.3 Astra", "Thinks hard"], ["show_how", "Showing you how", "Circling what to click, one step at a time", "Claude Opus", "Answers quickly"]].map(([name, title, about, by, how]) => ({ name, title, about, by, how }));
/* A wet winter's day. It is always ten in the morning there, so that the line about it (weather_advice.py's own) fits. */
const DEMO_HOURS = ([warm, cool], wet, icon = "partly") => [...Array(25)].map((_, h) => {
  const rain = Math.round(wet * Math.exp(-(((h - 16) / 2.2) ** 2))), sky = rain > 40 ? "rain" : h < 14 ? "clear" : icon;
  return { hour: h, temp: h < 5 ? cool + 0.6 - 0.12 * h : h < 13 ? (warm + cool) / 2 - (warm - cool) / 2 * Math.cos((h - 5) * Math.PI / 8) : warm - (warm - cool) * 0.95 * (1 - Math.cos((h - 13) * Math.PI / 12)) / 2, rain, icon: sky, text: { rain: "Rain", clear: "Clear sky", partly: "Partly cloudy" }[sky] };
});
const DEMO_ADVICE = [
  { line: "Rain likely around 16:00. Take a rain jacket.", detail: "Sun until about 13:00, dry again by 19:00", rain_at: 16 },
  { line: "Dry, up to 15° around 13:00. Take a jacket.", detail: "Sun until about 13:00, 8° at 05:00", rain_at: null },
  { line: "Rain likely around 16:00. Take a rain jacket.", detail: "Sun until about 13:00, dry again by 19:00", rain_at: 16 },
  { line: "Dry, up to 11° around 13:00. Take a jacket.", detail: "Sun until about 13:00, 5° at 05:00", rain_at: null },
  { line: "Dry, up to 15° around 13:00. Take a jacket.", detail: "Sun until about 13:00, 6° at 05:00", rain_at: null },
];
const DEMO_MISSION = {
  id: "mission-demo", title: "Weekend in Aqaba", state: "working", status: "At work", trip: true, when: "14 to 16 January", home: { name: "Amman", lat: 31.95, lon: 35.93 }, focus: "", ask: "", files: [], pack: true, done: 2, total: 5, look: [35.10053, 29.51395, 132.86],
  marks: [["Aqaba", 35.0063, 29.5319], ["Aqaba Fort", 35.0008, 29.5213], ["Japanese Garden reef", 34.9756, 29.4256], ["Wadi Rum village", 35.4197, 29.5765]].map(([name, lon, lat]) => ({ name, lon, lat, note: "", on: false })), stops: [1, 2, 3],
  days: [
    { day: "2027-01-14", name: "Thursday 14 January", weather: { icon: "clear", max: 21 }, rows: [["8:00 AM", "Drive down the Desert Highway", "", true], ["12:30 PM", "Lunch by the port", "Aqaba", false], ["4:00 PM", "Aqaba Fort, then the flagpole at sunset", "Aqaba Fort", true]] },
    { day: "2027-01-15", name: "Friday 15 January", weather: { icon: "partly", max: 22 }, rows: [["9:30 AM", "Snorkelling from the beach", "Japanese Garden reef", true], ["2:00 PM", "Glass-bottom boat", "Aqaba", false]] },
    { day: "2027-01-16", name: "Saturday 16 January", weather: null, rows: [["9:00 AM", "Jeep tour, two hours", "Wadi Rum village", false], ["1:00 PM", "Drive home", "", true]] },
  ].map((d) => ({ ...d, rows: d.rows.map(([at, what, place, sure]) => ({ at, what, place, sure })) })),
  budget: { limit: 300, currency: "JOD", spent: 211, left: 89, lines: [["Hotel, two nights", 118, "example-hotels.com"], ["Petrol", 45, "about 680 km there and back"], ["Snorkelling gear", 48, "example-dive.com, for four"], ["Jeep tour", null, ""], ["Food", null, ""]].map(([what, amount, source]) => ({ what, amount, source })) },
  jobs: [["Compare hotels near the beach", "done", "Three found, the cheapest with parking is 59 a night"], ["Plan the drive and the stops", "done", "Four hours with one stop"], ["Find a jeep tour in Wadi Rum", "doing", ""], ["Check opening times", "todo", ""], ["Put it all in one document", "todo", ""]].map(([what, state, note]) => ({ what, state, note })),
};
const DEMO_OFFSET = 36000 - Math.floor(Date.now() / 1000) % 86400;
const DEMO_WX = {
  offset: DEMO_OFFSET,
  place: "Amman", temp: 14.2, feels: 12.6, humidity: 48, wind: 11, is_day: true, text: "Partly cloudy", icon: "partly",
  days: [["rain", 16, 7, 72], ["partly", 15, 8, 10], ["rain", 12, 6, 85], ["partly", 11, 5, 15], ["clear", 15, 6, 0]].map(([icon, max, min, wet], i) => ({ hours: DEMO_HOURS([max, min], wet), sunrise: "06:31", sunset: "16:38", advice: DEMO_ADVICE[i], date: new Date(Date.now() + DEMO_OFFSET * 1000 + i * 864e5).toISOString().slice(0, 10), icon, max, min, text: icon })),
};
const DEMO_DAY = [["Chemistry HL", "Lab 2", -95, 60], ["Economics HL", "Room 14", -20, 60], ["Maths tutoring", "", 75, 60], ["Padel with Omar", "Court 3", 290, 90]]
  .map(([title, where, from, mins]) => { const at = Math.round(Date.now() / 3e5) * 3e5 + from * 6e4; return { title, where, start: new Date(at).toISOString(), end: new Date(at + mins * 6e4).toISOString(), all_day: false }; });
const DEMO_PLANES = {"title": "Planes over Amman", "text": "Planes within 100 km of Amman, live.", "over": "Amman", "clock": "21:04", "late": false, "from": "adsb.lol", "reach": 100, "on": "a1", "towns": [["Jerusalem", -68.8, -20.7], ["Irbid", -9, 66.8], ["Nablus", -65.2, 29.6], ["Madaba", -14.2, -26.6], ["Mafraq", 24.8, 43.1]], "planes": [{"id": "a1", "name": "Royal Jordanian 164", "kind": "Boeing 787-8 Dreamliner", "from": "Istanbul", "to": "Amman", "where": "high in the north-west", "x": -9, "y": 11, "up": 8800, "speed": 690, "track": 152, "climb": -340, "turns": false, "say": "tell me about Royal Jordanian 164"}, {"id": "a2", "name": "Flydubai", "kind": "Boeing 737 MAX 8", "from": "Amman", "to": "Dubai", "where": "about halfway up in the south-east", "x": 17, "y": -13, "up": 8200, "speed": 640, "track": 128, "climb": 560, "turns": false, "say": "tell me about Flydubai"}, {"id": "a3", "name": "British Airways", "kind": "Airbus A320neo", "from": "London", "to": "Amman", "where": "low in the west", "x": -38, "y": 14, "up": 6700, "speed": 720, "track": 104, "climb": -420, "turns": false, "say": "tell me about British Airways"}, {"id": "a4", "name": "Etihad Airways 587", "kind": "Airbus A321", "from": "Abu Dhabi", "to": "Amman", "where": "42 kilometres away in the south-east", "x": 28, "y": -46, "up": 4300, "speed": 520, "track": 330, "climb": -380, "turns": false, "say": "tell me about Etihad Airways 587"}, {"id": "a5", "name": "Emirates 903", "kind": "Boeing 777-300ER", "from": "Dubai", "to": "Amman", "where": "71 kilometres away in the south-east", "x": 52, "y": -49, "up": 7900, "speed": 760, "track": 312, "climb": -450, "turns": false, "say": "tell me about Emirates 903"}, {"id": "a6", "name": "Qatar Airways 8371", "kind": "Boeing 777F", "from": "", "to": "", "where": "84 kilometres away in the north-east", "x": 61, "y": 58, "up": 11300, "speed": 880, "track": 295, "climb": 0, "turns": false, "say": "tell me about Qatar Airways 8371"}, {"id": "a7", "name": "Helicopter", "kind": "Black Hawk", "from": "", "to": "", "where": "19 kilometres away in the east", "x": 18, "y": 5, "up": 1500, "speed": 210, "track": 20, "climb": 0, "turns": true, "say": "tell me about Helicopter"}, {"id": "a8", "name": "Turkish Airlines 812", "kind": "Airbus A321neo", "from": "Istanbul", "to": "Amman", "where": "78 kilometres away in the north-west", "x": -34, "y": 70, "up": 9400, "speed": 800, "track": 158, "climb": -300, "turns": false, "say": "tell me about Turkish Airlines 812"}], "order": {"n": 0, "do": ""}};
const DEMO_SKY = {"title": "Tonight's sky", "text": "", "lat": 31.9552, "lon": 35.945, "at": 1798052400, "look": {"way": 135.0, "high": null}, "facing": "south-east", "clock": "22:00", "over": "Amman", "bodies": [{"name": "Moon", "kind": "moon", "ra": 87.968, "dec": 27.411, "mag": -11.0, "lit": 0.998}, {"name": "Mercury", "kind": "planet", "ra": 266.183, "dec": -24.444, "mag": -0.9}, {"name": "Venus", "kind": "planet", "ra": 223.697, "dec": -13.293, "mag": -4.5}, {"name": "Mars", "kind": "planet", "ra": 160.984, "dec": 11.274, "mag": 0.0}, {"name": "Jupiter", "kind": "planet", "ra": 149.031, "dec": 13.529, "mag": -2.4}, {"name": "Saturn", "kind": "planet", "ra": 8.124, "dec": 0.796, "mag": 0.6}], "sun": [271.73, -23.43], "find": null, "rows": [{"name": "Moon", "where": "high in the east", "say": "where is the Moon"}, {"name": "Saturn", "where": "about halfway up in the south-west", "say": "where is Saturn"}, {"name": "Sirius", "where": "low in the south-east", "say": "where is the star Sirius"}, {"name": "Capella", "where": "high in the north-east", "say": "where is the star Capella"}, {"name": "Jupiter", "where": "from 22:30, in the east", "say": "where is Jupiter", "later": true}, {"name": "Mars", "where": "from 23:30, in the east", "say": "where is Mars", "later": true}, {"name": "Venus", "where": "from 04:40, in the east", "say": "where is Venus", "later": true}], "path": null, "n": 1};
const DEMO_STATION = {"title": "The space station", "text": "", "lat": 31.9552, "lon": 35.945, "at": 1798603960, "look": {"way": 42.4, "high": 64.8}, "facing": "north-east", "clock": "07:12", "over": "Amman", "bodies": [{"name": "Moon", "kind": "moon", "ra": 179.021, "dec": -3.833, "mag": -11.0, "lit": 0.565}, {"name": "Mercury", "kind": "planet", "ra": 277.287, "dec": -24.862, "mag": -1.1}, {"name": "Venus", "kind": "planet", "ra": 229.79, "dec": -14.831, "mag": -4.5}, {"name": "Mars", "kind": "planet", "ra": 162.069, "dec": 11.071, "mag": -0.1}, {"name": "Jupiter", "kind": "planet", "ra": 148.761, "dec": 13.652, "mag": -2.4}, {"name": "Saturn", "kind": "planet", "ra": 8.283, "dec": 0.893, "mag": 0.6}], "sun": [278.8, -23.19], "find": null, "rows": [{"name": "Wed 30 Dec, 07:09", "where": "from the north-west to the south-east, 65° high"}, {"name": "Thu 31 Dec, 06:22", "where": "from the north to the east, 33° high"}, {"name": "Fri 1 Jan, 05:36", "where": "from the north-east to the east, 19° high"}, {"name": "Fri 1 Jan, 07:09", "where": "from the north-west to the south, 31° high"}, {"name": "Sat 2 Jan, 06:22", "where": "from the north-west to the south-east, 66° high"}], "path": {"line": [[321.03, 10.91], [322.0, 13.33], [323.21, 16.16], [324.76, 19.53], [326.82, 23.65], [329.7, 28.81], [334.01, 35.41], [341.12, 43.86], [354.42, 54.03], [21.83, 63.11], [63.38, 63.44], [91.92, 54.6], [105.77, 44.34], [113.11, 35.74], [117.54, 29.02]], "marks": [[321.03, 10.91, "07:09"], [42.44, 64.81, "07:12"], [117.54, 29.02, "07:14"]]}, "n": 2};
const DEMO_TIME = [
  { title: "Where your day went", kind: "note", text: "**6 h 12 min at the computer.** Websites 3 h 2 min, Apps 1 h 40 min, Games 1 h 30 min\n\n```chart\nbar time\nYouTube: 115\nGTA V: 90\nWord: 65\nToddle: 32\nObsidian: 25\nGoogle Docs: 20\nphysicsandmathstutor.com: 15\nSpotify: 6\nEverything else: 4\n```\n\nPrivate windows and sign-in pages aren't counted." },
  { title: "Where your week went", kind: "note", text: "**31 h 25 min at the computer.** Websites 14 h 10 min, Games 9 h 15 min, Apps 8 h\n\n```chart\nbar time\nFri: 380\nSat: 410\nSun: 190\nMon: 175\nTue: 210\nWed: 148\nThu: 372\n```\n\n```chart\nbar time\nYouTube: 520\nGTA V: 435\nWord: 260\nToddle: 145\nObsidian: 130\nEverything else: 395\n```\n\nPrivate windows and sign-in pages aren't counted." }];
const DEMO_NEEDS = [
  { key: "a", kind: "work", title: "Economics IA draft", when: "due 20:00 today", note: "Not handed in yet", hot: true, due: "" },
  { key: "b", kind: "yes", title: "Email to Ms Haddad", when: "since 15:10", note: "Written and waiting for your yes", hot: false, due: "", text: "Dear Ms Haddad,\n\nCould I hand the lab report in on Sunday instead? The second set of readings has to be done again.\n\nThank you,\nMohammed Alsalem" },
  { key: "c", kind: "reply", title: "Padel with Omar", when: "in 2 h", note: "Omar asks if 23:00 still works", hot: false, due: "", ask: "who needs a reply?" },
  { key: "d", kind: "test", title: "Chemistry, Unit 4 test", when: "tomorrow 08:00", note: "A test", hot: false, due: "" },
];
let shot = "";
function demoShot() {  // a made-up music app, to stand in for a screenshot
  if (shot) return shot;
  const c = document.createElement("canvas"); c.width = 1280; c.height = 720;
  const g = c.getContext("2d"), box = (x, y, w, h, f) => { g.fillStyle = f; g.fillRect(x, y, w, h); };
  box(0, 0, 1280, 720, "#f3f1ec"); box(0, 0, 220, 720, "#e3dfd6"); box(250, 28, 560, 44, "#fff");
  g.fillStyle = "#333"; g.font = "20px sans-serif"; g.fillText("rainy evening piano", 270, 57);
  ["Library", "Playlists", "Artists", "Albums"].forEach((t, i) => g.fillText(t, 32, 70 + i * 44));
  for (let i = 0; i < 7; i++) { box(250, 110 + i * 78, 990, 64, i === 1 ? "#dfe9e4" : "#fff"); box(262, 118 + i * 78, 48, 48, ["#7a8f86", "#b08968", "#5f7a9c", "#a35d6a", "#8a7fb0", "#6c9a8b", "#c2a35f"][i]); g.fillStyle = "#333"; g.fillText(["Slow Rain", "Evening Piano", "Window Seat", "Low Tide", "Lamplight", "Grey Morning", "Harbour"][i], 330, 149 + i * 78); }
  return shot = c.toDataURL("image/jpeg", 0.8);
}
function demoCover() {  // a made-up cover
  const c = document.createElement("canvas"); c.width = c.height = 300;
  const g = c.getContext("2d"), sky = g.createLinearGradient(0, 0, 0, 300);
  sky.addColorStop(0, "#1b2a4a"); sky.addColorStop(0.6, "#c4567a"); sky.addColorStop(1, "#f6b26b");
  g.fillStyle = sky; g.fillRect(0, 0, 300, 300); g.fillStyle = "#ffe9c4"; g.beginPath(); g.arc(150, 185, 52, 0, 7); g.fill();
  g.fillStyle = "#1a1530"; g.fillRect(0, 205, 300, 95);
  return c.toDataURL("image/jpeg", 0.85);
}
function demoWave() {
  let t = 0;
  setInterval(() => { t += 0.047; const beat = Math.exp(-(t % 0.536) * 7); hearWave({ wave: Array.from({ length: 32 }, (_, i) => Math.round(99 * Math.min(1, beat * Math.exp(-i / 6) + 0.5 * Math.abs(Math.sin(t * (2 + i * 0.37) + i * 1.7) * Math.sin(t * 1.3 + i * 0.6)) + 0.06))) }); }, 47);
}
const DEMO_CHESS = { title: "Chess against Ultron", kind: "chess", key: "chess", text: "", who: "ultron", white: true, state: "Your move", yours: true, last: ["d7", "c6"], check: "", hint: [], over: "", fallen: "",
  at: "RNBQ.RK.PPPP.PPP.....N......P.......p...p.p......pp.npppr.bqkb.r", moves: ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "O-O", "Nge7", "Bxc6", "dxc6"], can: { f3: ["e5", "d4", "h4", "e1", "g5"], d2: ["d3", "d4"], g1: ["h1"], f1: ["e1"], a2: ["a3", "a4"], b1: ["c3", "a3"], d1: ["e2", "e1"] } };
const DEMO_SONG = () => ({ title: "Evening Piano", artist: "The Window Seats", album: "Slow Rain", app: "Spotify", playing: true, position: 83, duration: 214, art: demoCover() });
/* made-up words */
const DEMO_LYRICS = [[0, ""], [62, "Rain on the window, keys on the floor"], [68, "City lights are fading out behind"], [74.5, "Radio low and the windows wide"], [80.5, "We could drive until the morning"],
  [87, "Nobody waiting on the other side"], [93, "Only the road and the sound of you"], [99, ""], [112, "Hold on, the night is slow"], [118, "Hold on, we're nearly home"]];
const DEMO_LYRICS_AR = [[68, "أضواء المدينة خلفنا"], [74.5, "والنافذة مفتوحة للهواء"], [80.5, "نمشي معا حتى الصباح"], [87, "لا أحد ينتظر هناك"], [93, "إلا الطريق وصوتك"]];
const PALETTES = [["#2b3f73", "#e98a5b", "#a5452b"], ["#7fb0d8", "#f3dcb4", "#c46a3a"], ["#1a1638", "#8b4a7d", "#5a2738"], ["#5b86b8", "#f7c88a", "#9c4a2c"], ["#0d1530", "#33508a", "#3a2430"], ["#c97b5e", "#fbe0b0", "#8a3520"]];
const painted = [];
function demoPicture(n) {  // a made-up desert, to stand in for a photograph
  if (painted[n]) return painted[n];
  const c = document.createElement("canvas"), [top, low, rock] = PALETTES[n]; c.width = 1200; c.height = n === 3 ? 1200 : 800;
  const g = c.getContext("2d"), W = c.width, H = c.height, sky = g.createLinearGradient(0, 0, 0, H * 0.7);
  sky.addColorStop(0, top); sky.addColorStop(1, low); g.fillStyle = sky; g.fillRect(0, 0, W, H);
  g.fillStyle = "#fff3d6"; g.beginPath(); g.arc(W * (0.2 + n * 0.12), H * 0.3, 30 + n * 5, 0, 7); g.fill();
  for (let k = 0; k < 4; k++) {  // cliffs, the nearest darkest
    g.globalAlpha = 0.45 + k * 0.18; g.fillStyle = rock; g.beginPath(); g.moveTo(0, H);
    for (let x = 0; x <= W; x += 12) {
      const cliff = Math.max(-0.35, Math.min(0.55, Math.sin(x / (170 - k * 22) + n * 2.1 + k * 1.7) + 0.35 * Math.sin(x / 47 + n + k)));
      g.lineTo(x, H * (0.46 + k * 0.13) - cliff * H * (0.2 - k * 0.035) + 4 * Math.sin(x / 9 + k));
    }
    g.lineTo(W, H); g.fill();
    g.globalAlpha = 0.22; g.fillStyle = "#12060a"; g.fill();
  }
  return painted[n] = c.toDataURL("image/jpeg", 0.85);
}
const DEMO_PICTURES = { title: "Wadi Rum", kind: "pictures", key: "pictures-demo", web: true, at: null, text: "1. Wadi Rum",
  items: ["The valley at sunrise", "Sandstone cliffs", "Dusk from the camp", "A natural rock arch", "The desert under the stars", "Late afternoon"]
    .map((title, i) => ({ title, by: "Example photographer, CC BY-SA 4.0", site: "Wikimedia Commons", w: 1200, h: i === 3 ? 1200 : 800 })) };
const DEMO_VIDEO = { title: "How volcanoes erupt", kind: "video", key: "video-demo", web: true, at: 0, text: "", order: { n: 1, do: "play", by: 0 },
  items: [{ id: "demo", title: "How do volcanoes erupt?", by: "Example Science" }, { id: "demo2", title: "Inside a volcano", by: "Example Earth" }] };
const DEMO_REPLAY = { title: "Star Rally clip", kind: "replay", key: "replay-demo", web: true, text: "", from: 0, seconds: 30, headline: "You had the lead and the better line, and one corner gave both away.",
  work_on: "Brake before the corner, not in it.", motion: [...Array(160)].map((_, i) => Math.round(38 + 30 * Math.sin(i / 7) * Math.sin(i / 19) + (i % 9) * 3)), sound: [...Array(160)].map((_, i) => Math.round(24 + 60 * Math.exp(-(((i - 82) / 7) ** 2)) + (i % 7) * 4)),
  moments: [{ at: 6.2, kind: "good", title: "Clean start", note: "You took the inside before the others had settled, and came out of the first corner in front.", instead: "", box: [0.4, 0.5, 0.6, 0.8] },
    { at: 15.4, kind: "mistake", title: "Late on the brakes", note: "You were still at full speed when the corner began, so the car ran wide and two of them went past on the inside.", instead: "Lift at the last sign, and let the car turn before you go back on the power.", box: [0.52, 0.42, 0.8, 0.76] },
    { at: 21, kind: "turning", title: "Behind for the first time", note: "From here you were chasing, on the dirty side of the track.", instead: "Settle in behind and wait for the long straight.", box: [] },
    { at: 26.5, kind: "chance", title: "The inside was open", note: "The leader drifted out, and there was room for a car on the left.", instead: "Look at the gap and not at the car.", box: [0.12, 0.45, 0.36, 0.78] }] };
const demoReplay = (order) => demoStage({ panels: ["card"], card: { ...DEMO_REPLAY, order }, card_at: 0, card_count: 1 });
function demoPictures(what, n) { if (what === "pick") demoStage({ panels: hud.stage.panels, card: { ...hud.stage.card, at: n }, card_at: 0, card_count: 1 }); }
const step = (label, tool, state = "todo", more = {}) => ({ label, tool, state, note: "", moves: [], ...more });
const demoStage = (more) => handle({ event: "stage", panels: [], sky: null, focus: null, centre: hud.stage.centre, colour: hud.stage.colour, form: hud.stage.form, opened: hud.stage.opened, faculty: null, task: hud.stage.task, card: hud.stage.card, view: hud.stage.view, ...more });
/* A made-up day, with everything on the wall. */
const DEMO_WALL = () => ({ left: ["day", "weather"], middle: ["jobs"], right: ["messages", "music"], big: ["day", "messages"], words: true });
const DEMO_MAIL = [["WhatsApp", "Omar", "", "Court 3 at six, I've booked it. Bring the other racket if you can find it", 4, 2], ["WhatsApp", "Physics group", "Sara", "Does anyone have the readings from the second run? Mine stop at 40 cm", 11, 6],
  ["Email", "Ms Haddad", "", "Economics: feedback on your commentary", 26, 1], ["WhatsApp", "Lina", "", "Happy birthday to your brother!! What time is the cake", 48, 1], ["Email", "School library", "", "Your reservation is ready to collect", 95, 1]];
function demoAt(ago) { return clockTime(new Date(Date.now() - ago * 6e4)); }
function demoCentre(change) {  // changed as Python would
  const c = change === null ? null : structuredClone(hud.stage.centre || DEMO_WALL());
  change?.(c); demoStage({ panels: hud.stage.panels, centre: c });
}
function demoWall(jobs = 3) {
  const at = (h, m = 0) => { const d = new Date(); d.setHours(h, m, 0, 0); return d.toISOString(); };
  data.lists.events = [["Physics HL", "Lab 2", 10, 0, 11, 0], ["Economics HL", "Room 14", 11, 15, 12, 15], ["Maths tutoring", "Online", 14, 0, 15, 0], ["Padel with Omar", "Court 3", 18, 0, 19, 30]].map(([title, where, a, b, c, d]) => ({ title, where, start: at(a, b), end: at(c, d), all_day: false }));
  data.lists.timers = [{ due: at(16, 30), kind: "reminder", what: "call grandma" }];
  data.lists.centre = { lessons: [], done: [["12:31", "Sent Omar a message on WhatsApp"], ["11:58", "Moved your dentist to Thursday at 4 PM"], ["11:20", "Handed in your chemistry lab on Toddle"]].map(([at, what]) => ({ at, what })),
    messages: { seen: ["WhatsApp", "Outlook"], count: DEMO_MAIL.length, rows: DEMO_MAIL.map(([app, name, who, text, ago, n]) => ({ app, name, who, text, n, at: demoAt(ago) })) } };
  SCENES.song(); demoHelpers.rows(jobs); demoCentre();
}
function demoPanel(name, what) {
  const p = hud.stage.panels.filter((x) => x !== name);
  demoStage({ panels: what === "hide" ? p : [...p, name].slice(-4), faculty: hud.stage.faculty });
}
function demoCard(what, n) {
  const s = hud.stage, c = s.card;
  if (what === "turn") return demoStage({ panels: s.panels, card: DEMO_CARDS[s.card_at + n], card_at: s.card_at + n, card_count: DEMO_CARDS.length });
  let i = -1;
  c.text = c.text.replace(/^- \[([ x])\]/gm, (m, x) => ++i === n ? `- [${x === " " ? "x" : " "}]` : m);
  demoStage({ panels: s.panels, card: c, card_at: s.card_at, card_count: s.card_count });
}
/* A few pages of them, with made-up answers. What is pressed changes here and nowhere else. */
const DEMO_SETTINGS = () => {
  const row = (key, title, help, kind, value, more = {}) => ({ key, title, help, kind, value, waits: false, ...more }), on = (key, title, help = "", value = true) => row(key, title, help, "switch", value);
  const pick = (key, title, value, options, help = "") => row(key, title, help, "choice", value, { options }), slide = (key, title, help, value, low, high, step, unit) => row(key, title, help, "slider", value, { low, high, step, unit });
  const ask = (key, title, help, say, button) => ({ key, title, help, kind: "action", say, button });
  return { waiting: 0, can_restart: true, pages: [
    { key: "you", title: "You", about: "What he calls you, and where you are.", rows: [row("user_name", "What he calls you", "Sir, boss, or your name.", "text", "sir"), row("user_real_name", "Your name", "For signing emails, and finding your own work among your files.", "text", "Alex Haddad"),
      row("hud.city", "Your town", "For the weather. Empty, he guesses from your internet connection.", "text", "Amman"), pick("hud.units", "Temperatures in", "celsius", [["celsius", "Celsius"], ["fahrenheit", "Fahrenheit"]]),
      pick("quiz.level", "Quizzes set at", "", [["", "Whatever suits"], ["IB Diploma", "IB Diploma"], ["A levels", "A levels"], ["GCSE", "GCSE"], ["University", "University"]]), ask("setup", "Accounts and microphone", "Signing in, and choosing what you use, as on the first day.", "Run your setup", "Run the setup")] },
    { key: "style", title: "Name and style", about: "What he is called, how he sounds, and how he looks.", rows: [
      row("known_as", "His name", "What you call him. One or two words.", "text", "Jarvis", { more: { names: ["Jarvis", "Nova", "Atlas", "Orion", "Juno", "Jasper", "Winston", "Edison"], how: "good", why: "It has a wake word made just for it." } }),
      pick("starts_as", "Who is there", "jarvis", [["jarvis", "Jarvis"], ["friday", "Friday"], ["ultron", "Ultron"], ["edith", "Edith"]], "Each time he starts. Friday, Ultron and Edith bring a voice and a look of their own, and the rest of this page is Jarvis's."),
      row("voice.kokoro_voice", "Voice", "", "choice", "bm_george", { options: [["bm_george", "George"], ["bm_fable", "Fable"], ["bm_daniel", "Daniel"], ["bm_lewis", "Lewis"], ["bf_emma", "Emma"], ["bf_isabella", "Isabella"], ["bf_alice", "Alice"], ["bf_lily", "Lily"], ["am_michael", "Michael"], ["am_fenrir", "Fenrir"], ["af_bella", "Bella"], ["af_nicole", "Nicole"]],
        more: {"bm_george": "British, calm and deep", "bm_fable": "British, lighter", "bm_daniel": "British, clear and even", "bm_lewis": "British, low and slow", "bf_emma": "British, warm", "bf_isabella": "British, bright", "bf_alice": "British, crisp", "bf_lily": "British, soft", "am_michael": "American, steady", "am_fenrir": "American, strong", "af_bella": "American, lively", "af_nicole": "American, close to a whisper"} }),
      slide("voice.speech_speed", "Pace", "How fast he talks.", 1.1, 0.7, 1.6, 0.05, "x"), slide("personality.humour", "Dry remarks", "How often he allows himself one.", 0.35, 0, 1, 0.05, "%"),
      row("hud.colour", "Colour", "What he is made of. “Go violet” changes it until he starts again.", "colour", "gold", { options: [["gold", "Gold"], ["ice", "Ice blue"], ["violet", "Violet"], ["rose", "Rose"], ["white", "White"], ["#4fd67a", "Green"], ["#2fc98b", "Emerald"], ["#36c9b4", "Teal"], ["#3fdccf", "Turquoise"], ["#4fe0f2", "Cyan"], ["#8df0c0", "Mint"], ["#b6e84a", "Lime"], ["#ff7f6b", "Coral"], ["#e08a4f", "Copper"], ["#ee5fd6", "Magenta"], ["#7b7cff", "Indigo"], ["#a9c4e6", "Silver blue"]] }),
      pick("hud.form", "Shape", "sphere", [["sphere", "Sphere"], ["figure", "Standing figure"]])] },
    { key: "voice", title: "Listening", about: "When he listens, and how long he waits for you.", rows: [pick("voice.input_mode", "Talk to him by", "wakeword", [["wakeword", "Saying his name"], ["push_to_talk", "Pressing Enter"], ["text", "Typing only"]]),
      on("voice.wake_on_name", "His name without “hey”", "“Jarvis, what's the time?” The first moment of what is said near him becomes text on this computer, and is forgotten."), slide("voice.silence_seconds", "Waits when you pause", "Longer if he cuts you off, shorter if he is slow to start.", 1.2, 0.6, 3, 0.1, "seconds"),
      on("voice.notice_the_end", "Hears when you have finished", "He answers sooner then, and waits longer while you look for a word."), on("voice.listen_while_thinking", "Listens while he thinks", "What you add before he answers counts, and “never mind” ends it."),
      on("voice.barge_in", "Talk over him to stop him")] },
    { key: "sound", title: "Sound", about: "The microphone and the speakers he uses. Your computer's own settings stay as they are.", rows: [
      row("voice.microphone", "Microphone", "What he hears you with. Other apps keep their own.", "choice", "USB Desk Mic", { options: [["", "Same as computer"], ...["USB Desk Mic", "HD Webcam", "Blue Headset"].map((n) => [n, n])] }),
      row("voice.speaker", "His voice comes out of", "Only his voice. Music, games and the small sounds of his screen stay where your computer has them.", "choice", "", { options: [["", "Same as computer"], ...["Blue Headset", "Desk Speakers"].map((n) => [n, n])] }),
      on("hud.sounds", "Tones when the microphone opens"), on("sound.music_to_speaker", "Music goes to the speaker", "Even when your headset is on.")] },
    { key: "alerts", title: "Speaking up", about: "What he brings up by himself.", rows: [on("headsup.events", "Before calendar events"), slide("headsup.event_minutes", "How long before", "", 10, 1, 60, 1, "minutes"),
      row("headsup.quiet_from", "Quiet from", "Nothing about news or your PC between these.", "time", "23:00"), row("headsup.quiet_until", "Quiet until", "", "time", "07:00"), on("guide.tips", "Tips", "One thing you haven't tried, now and then.", false)] },
    { key: "privacy", title: "Privacy", about: "What he keeps, on this computer. What an answer needs goes to ChatGPT or Claude with your question.", rows: [on("memory.learn", "Learns about you", "From what you say. Never passwords, health, money or religion."), on("my_voice.enabled", "Only listens to you", "Once he knows your voice, he leaves other people and the TV alone.", false),
      on("past_conversations.enabled", "Remembers past conversations", "“What did we talk about yesterday?”"), on("copied.enabled", "Remembers what you copied", "Until the end of the day, in memory only."), on("debug_log.enabled", "Keeps a log", "What you asked and what he answered, for two weeks. Past conversations need it.")] },
    { key: "about", title: "About", about: "", rows: [ask("update", "Updates", "He looks only when you ask, and your settings stay.", "Is there an update?", "Look for one"), ask("restart", "Start him again", "A few seconds. Nothing is lost.", "Restart yourself", "Restart")] },
  ] };
};
function demoSettings(page = "") {
  if (!data.settings) {
    data.settings = DEMO_SETTINGS();
    const at = data.settings.pages.findIndex((p) => p.key === "style"), its = (key) => data.settings.pages[at].rows.find((r) => r.key === key);  // the same voices and colours, for the one the user made up
    const row = (key, title, help, kind, value, more = {}) => ({ key: `own_character.${key}`, title, help, kind, value, waits: false, ...more }), own = core.own || DEMO_OWN.face;
    data.settings.pages.splice(at + 1, 0, { key: "own", kept: true, title: "Your own character", about: "Someone you made up, beside Jarvis, Friday and Ultron. Say “hey” and the name, and they take over.", rows: [
      row("name", "Name", "One or two words that are easy to call out.", "text", own.name, { most: 24 }), row("trait", "Who they are", "In a few words.", "text", "a cheerful robot from an old arcade", { most: 80 }),
      row("manner", "How they talk", "This goes to the model with each question, so it takes effect at once. The ready-made lines stay as they are: say “make them grumpier” to have those written anew.", "text", "Quick and bright. Short sentences, and now and then a word from an old arcade game. Never sarcastic.", { most: 500 }),
      row("calls", "What they call you", "Empty, they call you nothing.", "text", "champ", { most: 24 }),
      row("look", "Look", "", "choice", own.look, { options: [["sun", "Sun"], ["flame", "Flame"], ["crystal", "Crystal"], ["swarm", "Swarm of sparks"], ["galaxy", "Galaxy"], ["face", "Face of light"]] }),
      { ...its("hud.colour"), key: "own_character.colour", help: "What they are made of.", value: own.colour }, { ...its("voice.kokoro_voice"), key: "own_character.voice", value: "bf_lily" },
      row("pitch", "Deeper or higher", "", "slider", 1.12, { low: 0.8, high: 1.3, step: 0.02, unit: "x" }), row("pace", "Pace", "", "slider", 1.15, { low: 0.75, high: 1.3, step: 0.05, unit: "x" }),
      row("effect", "Heard through", "", "choice", "robot", { options: [["none", "Nothing"], ["robot", "A robot"], ["radio", "An old radio"], ["hall", "A great hall"]] }),
      row("delete", "Delete them", "He asks first, and “undo that” brings them back.", "action", "", { say: "Delete my character", button: "Delete" })] });
  }
  demoStage({ panels: ["settings"], settings: { page }, focus: "settings" });
}
function demoSet({ key, value, reset }) {
  if (reset) data.settings = { ...data.settings, pages: data.settings.pages.map((p) => DEMO_SETTINGS().pages.find((x) => x.key === reset && x.key === p.key) || p) };
  else {
    const r = Settings.find(key), late = ["known_as", "voice.input_mode", "voice.barge_in", "past_conversations.enabled", "copied.enabled"].includes(key);
    r.value = value;
    if (key === "known_as") r.more = { ...r.more, how: "good", why: "It was heard well when it was tried." };
    if (late) { r.waits = !r.waits; data.settings.waiting += r.waits ? 1 : -1; }
    if (key === "hud.colour") demoStage({ panels: ["settings"], settings: hud.stage.settings, focus: "settings", colour: value });
    if (key === "hud.form") demoStage({ panels: ["settings"], settings: hud.stage.settings, focus: "settings", form: value });
  }
  drawPanel("settings");
}
const heard = (text) => handle({ event: "heard", text, source: "voice" });
const thinking = (model, route) => { handle({ event: "route", route, model }); handle({ event: "state", state: "thinking", model, stop: true }); };
const TABLE = "| Way | Price | Leaves | Time |\n|---|---|---|---|\n| JETT bus | 10 JD | 07:00 | 4 h |\n| Shared taxi | 15 JD | When full | 3 h 30 |\n| Hire car | 38 JD | Any time | 3 h 30 |\n| Flight | 52 JD | 18:40 | 55 min |\n\n**Cheapest:** the 07:00 bus, booked a day ahead.";

const DEMO_CARDS = [
  { title: "Amman to Aqaba", kind: "note", text: TABLE },
  { title: "Mock results", kind: "note", text: "```chart\nbar %\nEconomics: 84\nEnglish: 78\nMaths: 71\nPhysics: 66\nArabic: 91\n```\nPhysics has the most room to move. Two past papers a week would do it." },
  { title: "Amman this week", kind: "note", text: "```chart\nline °C\nMon: 14\nTue: 16\nWed: 15\nThu: 12\nFri: 11\nSat: 15\nSun: 17\n```\nColdest on Friday, with rain likely." },
  { title: "Petra weekend", kind: "note", text: "- [x] Walking boots\n- [x] Passport\n- [ ] Head torch, for the night walk\n- [ ] Two warm layers\n- [ ] Sun cream\n- [ ] Cash for the gate" },
];
// what mind_map.layout() gave for eleven ideas
const DEMO_MAP = {"w":1148,"h":640,"marks":[{"part":"root","t":"shape","ink":"plain","pts":[[660,320],[658,333],[653,345],[645,355],[635,363],[623,368],[610,370],[541,370],[528,368],[516,363],[505,355],[497,345],[492,333],[491,320],[491,320],[492,307],[497,295],[505,285],[516,277],[528,272],[541,270],[610,270],[623,272],[635,277],[645,285],[653,295],[658,307],[660,320]]},{"part":"root","t":"text","x":575.3,"y":302.6,"s":"The water","ink":"plain","at":"middle","size":30},{"part":"root","t":"text","x":575.3,"y":337.4,"s":"cycle","ink":"plain","at":"middle","size":30},{"part":"n1","t":"line","ink":"point","w":5,"pts":[[660,320],[664,319],[669,317],[673,313],[678,308],[682,303],[686,297],[691,290],[695,284],[700,278],[704,272],[708,268],[713,264],[717,261],[722,260]]},{"part":"n1","t":"shape","ink":"point","pts":[[875,268],[874,272],[873,276],[870,279],[867,282],[863,283],[858,284],[738,284],[734,283],[730,282],[727,279],[724,276],[722,272],[722,268],[722,253],[722,249],[724,245],[727,242],[730,239],[734,238],[738,237],[858,237],[863,238],[867,239],[870,242],[873,245],[874,249],[875,253]]},{"part":"n1","t":"text","x":798.4,"y":260.5,"s":"Evaporation","ink":"point","at":"middle","size":25},{"part":"n2","t":"line","ink":"demand","w":5,"pts":[[491,320],[486,319],[482,316],[478,311],[473,304],[469,297],[464,289],[460,280],[455,272],[451,264],[446,257],[442,250],[438,245],[433,242],[429,241]]},{"part":"n2","t":"shape","ink":"demand","pts":[[429,248],[428,252],[427,256],[424,260],[420,262],[417,264],[412,264],[275,264],[271,264],[267,262],[264,260],[261,256],[259,252],[259,248],[259,234],[259,230],[261,226],[264,222],[267,220],[271,218],[275,217],[412,217],[417,218],[420,220],[424,222],[427,226],[428,230],[429,234]]},{"part":"n2","t":"text","x":343.7,"y":240.9,"s":"Condensation","ink":"demand","at":"middle","size":25},{"part":"n3","t":"line","ink":"good","w":5,"pts":[[660,320],[664,321],[669,324],[673,329],[678,336],[682,343],[686,351],[691,360],[695,368],[700,376],[704,383],[708,390],[713,395],[717,398],[722,399]]},{"part":"n3","t":"shape","ink":"good","pts":[[882,406],[881,410],[880,414],[877,418],[874,420],[870,422],[865,423],[738,423],[734,422],[730,420],[727,418],[724,414],[722,410],[722,406],[722,392],[722,388],[724,384],[727,380],[730,378],[734,376],[738,376],[865,376],[870,376],[874,378],[877,380],[880,384],[881,388],[882,392]]},{"part":"n3","t":"text","x":801.8,"y":399.1,"s":"Precipitation","ink":"good","at":"middle","size":25},{"part":"n4","t":"line","ink":"other","w":5,"pts":[[491,320],[486,321],[482,324],[478,329],[473,336],[469,343],[464,351],[460,360],[455,368],[451,376],[446,383],[442,390],[438,395],[433,398],[429,399]]},{"part":"n4","t":"shape","ink":"other","pts":[[429,406],[428,410],[427,414],[424,418],[420,420],[417,422],[412,423],[316,423],[312,422],[308,420],[304,418],[302,414],[300,410],[300,406],[300,392],[300,388],[302,384],[304,380],[308,378],[312,376],[316,376],[412,376],[417,376],[420,378],[424,380],[427,384],[428,388],[429,392]]},{"part":"n4","t":"text","x":364.2,"y":399.1,"s":"Collection","ink":"other","at":"middle","size":25},{"part":"n5","t":"line","ink":"point","w":3.4,"pts":[[875,260],[879,260],[884,259],[888,257],[893,255],[897,252],[902,249],[906,246],[910,243],[915,240],[919,237],[924,235],[928,233],[932,232],[937,231]]},{"part":"n5","t":"text","x":938.9,"y":231.1,"s":"Heat from the sun","ink":"plain","at":"start","size":22},{"part":"n6","t":"line","ink":"point","w":3.4,"pts":[[875,260],[879,261],[884,262],[888,264],[893,266],[897,269],[902,272],[906,275],[910,278],[915,281],[919,284],[924,286],[928,288],[932,289],[937,290]]},{"part":"n6","t":"text","x":938.9,"y":289.9,"s":"Mostly from the sea","ink":"plain","at":"start","size":22},{"part":"n7","t":"line","ink":"demand","w":3.4,"pts":[[259,241],[254,240],[250,239],[245,237],[241,235],[237,232],[232,229],[228,226],[223,223],[219,220],[214,217],[210,215],[206,213],[201,212],[197,212]]},{"part":"n7","t":"text","x":194.7,"y":211.5,"s":"Clouds form","ink":"plain","at":"end","size":22},{"part":"n8","t":"line","ink":"demand","w":3.4,"pts":[[259,241],[254,241],[250,242],[245,244],[241,247],[237,249],[232,252],[228,256],[223,259],[219,262],[214,264],[210,267],[206,269],[201,270],[197,270]]},{"part":"n8","t":"text","x":194.7,"y":270.2,"s":"Air cools as it rises","ink":"plain","at":"end","size":22},{"part":"n9","t":"line","ink":"good","w":3.4,"pts":[[882,399],[886,399],[891,399],[895,399],[899,399],[904,399],[908,399],[913,399],[917,399],[922,399],[926,399],[930,399],[935,399],[939,399],[944,399]]},{"part":"n9","t":"text","x":945.7,"y":399.1,"s":"Rain and snow","ink":"plain","at":"start","size":22},{"part":"n10","t":"line","ink":"other","w":3.4,"pts":[[300,399],[295,399],[291,398],[286,396],[282,393],[277,391],[273,388],[269,384],[264,381],[260,378],[255,376],[251,373],[246,371],[242,370],[238,370]]},{"part":"n10","t":"text","x":235.6,"y":369.8,"s":"Rivers","ink":"plain","at":"end","size":22},{"part":"n11","t":"line","ink":"other","w":3.4,"pts":[[300,399],[295,400],[291,401],[286,403],[282,405],[277,408],[273,411],[269,414],[264,417],[260,420],[255,423],[251,425],[246,427],[242,428],[238,428]]},{"part":"n11","t":"text","x":235.6,"y":428.5,"s":"Groundwater","ink":"plain","at":"end","size":22}]};
// what whiteboard.Drawing.card() gave for an indirect tax
const DEMO_BOARD = {"title":"An indirect tax","text":"Here's the market for sugary drinks, sir. Demand slopes down, supply slopes up, and they meet at E1.\n\nNow the government puts an indirect tax on each litre. It costs firms more to supply, so supply shifts up by the size of the tax.\n\nThe market moves to a new equilibrium. Consumers pay more, and less is sold.\n\nFirms keep only what is left once the tax is paid, down here.\n\nSo the burden is shared. The top part falls on consumers, and the lower part on producers. Together that is the government's revenue.\n\nAnd this triangle is the welfare loss, from the litres nobody buys any more.","kind":"board","key":"board-1","scene":{"w":1000,"h":640,"marks":[{"part":"axes","t":"arrow","pts":[[105,545.0],[915,545.0]],"ink":"axis","w":3},{"part":"axes","t":"arrow","pts":[[105.0,545],[105.0,20]],"ink":"axis","w":3},{"part":"axes","t":"text","x":497.5,"y":618,"s":"Quantity (Q)","ink":"axis","at":"middle","size":24},{"part":"axes","t":"text","x":20,"y":295.0,"s":"Price (P)","ink":"axis","at":"middle","size":24,"turn":true},{"part":"D","t":"line","pts":[[105.0,70.0],[858.6,502.0]],"ink":"demand","w":3.5},{"part":"S1","t":"line","pts":[[105.0,520.0],[858.6,88.0]],"ink":"supply","w":3.5},{"part":"E1","t":"line","pts":[[497.5,295.0],[105,295.0]],"ink":"guide","w":2,"dash":true},{"part":"E1","t":"line","pts":[[497.5,295.0],[497.5,545]],"ink":"guide","w":2,"dash":true},{"part":"E1","t":"dot","x":497.5,"y":295.0,"r":7,"ink":"point"},{"part":"S2","t":"line","pts":[[105.0,420.0],[759.2,45.0]],"ink":"supply","w":3.5},{"part":"E2","t":"arrow","pts":[[483.5,287.0],[424.2,253.0]],"ink":"point","w":5},{"part":"E2","t":"line","pts":[[410.3,245.0],[105,245.0]],"ink":"guide","w":2,"dash":true},{"part":"E2","t":"line","pts":[[410.3,245.0],[410.3,545]],"ink":"guide","w":2,"dash":true},{"part":"E2","t":"dot","x":410.3,"y":245.0,"r":7,"ink":"point"},{"part":"Pp","t":"line","pts":[[410.3,345.0],[105,345.0]],"ink":"guide","w":2,"dash":true},{"part":"Pp","t":"dot","x":410.3,"y":345.0,"r":7,"ink":"point"},{"part":"wedge","t":"arrow","pts":[[410.3,345.0],[410.3,245.0]],"ink":"point","w":3.5,"both":true},{"part":"consumer burden","t":"area","pts":[[105.0,295.0],[105.0,245.0],[410.3,245.0],[410.3,295.0]],"ink":"demand"},{"part":"producer burden","t":"area","pts":[[105.0,345.0],[105.0,295.0],[410.3,295.0],[410.3,345.0]],"ink":"supply"},{"part":"welfare loss","t":"area","pts":[[410.3,245.0],[497.5,295.0],[410.3,345.0]],"ink":"bad"},{"part":"E2","t":"text","x":410.3,"y":569,"s":"Q_2","ink":"plain","at":"middle","size":23},{"part":"E1","t":"text","x":497.5,"y":569,"s":"Q_1","ink":"plain","at":"middle","size":23},{"part":"E2","t":"text","x":93,"y":245.0,"s":"P_c","ink":"plain","at":"end","size":23},{"part":"E1","t":"text","x":93,"y":295.0,"s":"P_1","ink":"plain","at":"end","size":23},{"part":"Pp","t":"text","x":93,"y":345.0,"s":"P_p","ink":"plain","at":"end","size":23},{"part":"D","t":"text","x":876.1,"y":502.0,"s":"D","ink":"demand","at":"middle","size":25,"free":true},{"part":"S1","t":"text","x":878.7,"y":88.0,"s":"S_1","ink":"supply","at":"middle","size":25,"free":true},{"part":"E1","t":"text","x":497.5,"y":271.0,"s":"E_1","ink":"point","at":"middle","size":25,"free":true},{"part":"S2","t":"text","x":759.2,"y":23.0,"s":"S_1 + tax","ink":"supply","at":"middle","size":25,"free":true},{"part":"E2","t":"text","x":410.3,"y":221.0,"s":"E_2","ink":"point","at":"middle","size":25,"free":true},{"part":"wedge","t":"text","x":386.9,"y":295.0,"s":"tax","ink":"point","at":"middle","size":22,"free":true},{"part":"consumer burden","t":"text","x":257.6,"y":248.6,"s":"paid by consumers","ink":"demand","at":"middle","size":22,"free":true},{"part":"producer burden","t":"text","x":257.6,"y":320.0,"s":"paid by producers","ink":"supply","at":"middle","size":22,"free":true},{"part":"welfare loss","t":"text","x":526.9,"y":328.9,"s":"welfare loss","ink":"bad","at":"middle","size":22,"free":true}]},"steps":[["axes","D","S1","E1"],["S2","E2","Pp","wedge"],["E2"],["Pp"],["consumer burden","producer burden"],["welfare loss"]],"at":0};
let DEMO_USED = [];
function demoSky() {  // made-up notes, spread as star_map.py spreads real ones
  let s = 7; const r = () => (s = s * 16807 % 2147483647) / 2147483647;
  const vaults = [["Economics", 640], ["Physics", 520], ["Biology", 430], ["Chemistry", 390], ["English", 260], ["Maths", 240], ["Politics", 180], ["Arabic", 90]].map(([name, n]) => {
    const folders = Array.from({ length: 7 }, () => [r() * 1.3 - 0.65, r() * 1.3 - 0.65]);
    const stars = Array.from({ length: n }, () => { const [x, y] = folders[Math.floor(r() * 7)], a = r() * 6.28, d = 0.5 * Math.sqrt(r()); return [Math.floor(r() * 4e9), x * 0.75 + d * Math.cos(a), y * 0.75 + d * Math.sin(a), Math.floor(r() * 10)]; });
    return { name, stars, links: stars.slice(1).map((_, i) => [i + 1, Math.floor(r() * (i + 1))]).filter(([a, b]) => Math.hypot(stars[a][1] - stars[b][1], stars[a][2] - stars[b][2]) < 0.45) };
  });
  DEMO_USED = [["Price elasticity", 0, 31], ["Tax on demerit goods", 0, 77], ["Case study: sugar tax", 0, 140]].map(([name, v, i]) => ({ id: vaults[v].stars[i][0], name, vault: vaults[v].name }));
  return { vaults };
}
const DEMO_PROJECT = () => {
  const now = Date.now() / 1000, t = (title, state, note = "", asks = "") => ({ title, state, note, asks, id: "", press: true, at: now - 4000 });
  return {
    about: "An app that finds a padel partner near you", now: "Four threads are working. One waits for you: the sign-up screen needs your pick between two layouts.", latest: now - 1500, read: now - 120, done: 5, of: 11, drawn: [false, true, false],
    threads: [t("Sign-up screen", "waiting", "", "Pick layout A or B for the sign-up screen"), t("Club search by distance", "review", "Tested, ready to merge"), t("Match chat", "working", "Writing the message list"), t("Court booking", "working", "Reading two clubs' booking pages"),
      t("Skill levels", "working", "Choosing how a level is worked out"), t("App icon", "working", "Drawing three versions"), t("Player profiles", "done"), t("Map of courts", "done"), t("Dark colours", "done"), t("Faster start", "done"), t("Privacy page", "done")],
    next: ["Try the app with four friends", "Reminders before a match", "Put it on TestFlight"],
    ideas: [{ title: "Rain check", what: "An hour before an outdoor match it looks at the forecast and offers an indoor court." }, { title: "Partner of the month", what: "A card each month with who you won most with, to share." }, { title: "Quick rematch", what: "One button after a match asks the same four for next week." }],
  };
};
const demoProject = (more) => demoStage({ panels: ["card"], card: { title: "Padel", kind: "project", key: "project:Padel", project: DEMO_PROJECT(), reading: false, trouble: "", text: "", ...more } });
const DEMO_PREVIEW = `<!doctype html><style>*{box-sizing:border-box;margin:0}body{height:100vh;display:grid;place-items:center;background:radial-gradient(circle at 50% 30%,#1d3b34,#07110f);font:500 2.2vw system-ui;color:#eefaf5;overflow:hidden}
.c{width:52vw;padding:3vw;border-radius:2vw;background:#f3f7ee;color:#12231d;animation:up 1s cubic-bezier(.2,.9,.3,1) both}.c h1{font-size:4vw;margin:.6vw 0 2vw}.r{display:flex;align-items:center;gap:1.4vw;padding:1vw 0;border-top:1px solid #cdd8c8;animation:in .5s calc(var(--i)*.35s + 1s) both}
.r i{width:4vw;height:4vw;border-radius:50%;background:var(--c)}.r b{margin-left:auto}@keyframes up{from{transform:translateY(60vh)}}@keyframes in{from{opacity:0;transform:translateX(3vw)}}</style>
<div class="c">June<h1>Partner of the month</h1><div class="r" style="--i:0;--c:#e0803a"><i></i>Omar<b>7 wins</b></div><div class="r" style="--i:1;--c:#3a8f7a"><i></i>Lina<b>4 wins</b></div><div class="r" style="--i:2;--c:#5a6fd0"><i></i>Sami<b>3 wins</b></div></div>`;
const demoPreview = (state) => demoStage({ panels: ["card"], card: { title: "Partner of the month", kind: "preview", key: "preview:1", page: "1", state, project_name: "Padel", text: "", demo: DEMO_PREVIEW } });
const showCard = (n) => demoStage({ panels: ["card"], card: DEMO_CARDS[n], card_at: n, card_count: DEMO_CARDS.length });
const DEMO_WEEK = [
  { kind: "open", from: "Saturday 19 December", to: "Friday 25 December", say: "Your week, sir. In thirty seconds." },
  { kind: "study", seconds: 24000, days: [["Sat", 2700], ["Sun", 4500], ["Mon", 3000], ["Tue", 7500], ["Wed", 3600], ["Thu", 2700], ["Fri", 0]], best: 3, note: "1 hour and 10 minutes more than the week before", say: "You studied for 6 hours and 40 minutes. Tuesday was the big one." },
  { kind: "subjects", each: [["Physics", 10800], ["Economics", 6900], ["Maths", 4200], ["TOK", 2100]], say: "Physics came first, then Economics and Maths." },
  { kind: "play", seconds: 14400, each: [["Rocket League", 11400], ["Stardew Valley", 3000]], note: "", say: "Then you played: 3 hours and 10 minutes of Rocket League, and 50 minutes of Stardew Valley." },
  { kind: "done", count: 5, each: [["Economics commentary 2", "Handed in, Economics"], ["Plot the deflection against the load", "Step done, Physics IA"], ["Write the method", "Step done, Physics IA"], ["Eight quiz topics", "Chemistry, Physics"], ["Four notes", "In your own words"]], more: 0, say: "And you got things done: one piece of work handed in for Economics and two steps of your Physics IA." },
  { kind: "jarvis", count: 147, song: ["Not Like Us", 6], say: "As for me, I did 147 things for you, and played Not Like Us six times." },
  { kind: "end", title: "Study wins", from: "Saturday 19 December", to: "Friday 25 December", say: "Study wins, by 2 hours and 40 minutes. I'm almost proud." },
];
const DEMO_QUIET = [DEMO_WEEK[0], { kind: "quiet", say: "No study sessions with me and no games. Either you rested, or you studied in secret." }, { ...DEMO_WEEK[5], count: 12, song: null, say: "As for me, I did 12 things for you." },
  { ...DEMO_WEEK[6], title: "To be continued", say: "The next one is a blank page." }];
async function demoWeek(scenes) {
  handle({ event: "state", state: "speaking" }); beginWeek(scenes);
  for (let n = 0; n < scenes.length; n++) { weekEvent({ do: "scene", n }); await later(1000 * Math.max(n && scenes[n].kind !== "end" ? 4 : 3.2, scenes[n].say.split(" ").length / 3 + 0.6)); if (!filming()) return SCENES.idle(); }
  weekEvent({ do: "end" }); SCENES.idle();
}
let demoJobs = [];
function demoStop(id) {
  demoJobs = demoJobs.filter((j) => j.id !== id);
  handle({ event: "helpers", jobs: demoJobs });
}
demoHelpers.rows = (n) => handle({ event: "helpers", jobs: [["research", "running", "Trains from Milan to Florence", "4 searches, 7 pages read", 97, 145], ["document", "running", "Physics IA", "Grading it, step 3 of 3", 218, null, 3, 2 / 3], ["research", "waiting", "A telescope for the balcony", "Waiting for a turn", 29]].slice(0, n)
  .map(([kind, state, title, detail, elapsed, duration, steps = 0, progress], i) => ({ id: "demo" + i, kind, state, title, detail, since: Date.now() / 1000 - elapsed, elapsed, duration, steps, progress: progress ?? (duration ? elapsed / duration : null) })) });
/* Four longer jobs at once, and the page of one of them as thread_page.py gives it. */
const DEMO_THREAD = { id: "threadia", state: "running", status: "Working", now: "Mark the second draft against the criteria", question: null, files: ["Economics IA, draft 2.docx", "Sources.docx"], where: "in your Downloads", said: "",
  lately: [["18:46", "Reading Economics IA, draft 2.docx"], ["18:45", "Opening worldbank.org"]].map(([at, what]) => ({ at, what })),
  waiting: [], steps: [["Find an article", "done", "You chose the sugar tax one"], ["Look up the figures", "done", "Nine sources"], ["Plan it and draw the diagrams", "done", ""], ["Write the first draft", "done", "Marked 10 of 14"], ["Mark the second draft against the criteria", "doing", ""], ["Fix what the marker found", "todo", ""]].map(([what, state, note]) => ({ what, state, note })),
  log: [["18:41", "The evaluation was thin, so I added who loses from the tax"], ["18:33", "use the newer figures", true], ["18:29", "First mark: 10 of 14"], ["18:12", "the sugar tax one", true], ["18:10", "Which article: the sugar tax or the fuel subsidy?"]].map(([at, what, yours = false]) => ({ at, what, yours })) };
function demoThreads() {
  const now = Date.now() / 1000;
  demoJobs = [["ia", "errand", "running", "Economics IA", "Mark the second draft · Step 5 of 6", 2040, 6, 4 / 6], ["class", "lesson", "running", "Economics class", "Listening", 1380], ["rackets", "errand", "running", "Padel rackets", "Compare eight of them · Step 2 of 3", 300, 3, 1 / 3], ["mail", "errand", "asking", "Email to Ms Haddad", "Waiting for your answer", 60]]
    .map(([id, kind, state, title, detail, elapsed, steps = 0, progress = null]) => ({ id: "thread" + id, kind, state, title, detail, since: now - elapsed, elapsed, duration: null, steps, progress, listening: kind === "lesson" }));
  handle({ event: "helpers", jobs: demoJobs });
}
function demoThread(job, sent = {}) {
  const up = hud.stage.card && hud.stage.card.thread, t = { ...DEMO_THREAD, ...(up && up.id === job.id ? up : job.id === DEMO_THREAD.id ? {} : { id: job.id, steps: [{ what: job.title, state: "doing", note: "" }], log: [], files: [], now: "" }) };
  if (sent.do === "stop") { demoStop(job.id); return demoStage({ panels: [] }); }
  if (sent.do === "say") Object.assign(t, { log: [{ at: "18:46", what: sent.text, yours: true }, ...t.log], question: null });
  if (sent.do === "pause") Object.assign(t, { state: "paused", status: "Paused" });
  if (sent.do === "resume") Object.assign(t, { state: "running", status: "Working" });
  if (sent.do === "ask") Object.assign(t, { state: "asking", status: "Needs you", now: "", lately: [], question: { id: "q", q: "Which article: the sugar tax or the fuel subsidy?" }, waiting: [{ how: "Email", to: "Ms Haddad", about: "The new version" }] });
  if (sent.do === "done") Object.assign(t, { state: "done", status: "Finished", now: "", lately: [], said: "The last mark was 13 of 14. The one lost is for the diagram's labels.", steps: t.steps.map((s) => ({ ...s, state: "done" })), log: [{ at: "19:20", what: "Finished", yours: false }, ...t.log] });
  const title = job.id === DEMO_THREAD.id ? "Economics IA" : job.title || hud.stage.card.title;
  demoStage({ panels: ["card"], card: { title, kind: "thread", key: "thread", text: "", thread: t }, card_at: 0, card_count: 1 });
}
/* A friend who may talk to him on WhatsApp, beside a job of the user's: up is what he is at there. */
function demoHands(state = "running", detail = "Working for them") {
  SCENES.idle();
  const row = (id, kind, state, title, detail, elapsed, steps = 0, progress = null) => ({ id, kind, state, title, detail, since: Date.now() / 1000 - elapsed, elapsed, duration: null, steps, progress, listening: false });
  demoJobs = [row("threadrackets", "errand", "running", "Padel rackets", "Compare eight of them · Step 2 of 3", 300, 3, 1 / 3), row("hands-demo", "hands", state, "Omar", detail, 5400)];
  handle({ event: "helpers", jobs: demoJobs });
}
/* Two longer jobs, with what the first is doing beside its light. */
function demoJob(asks) {
  SCENES.idle();
  const now = Date.now() / 1000, at = (s) => new Date(Date.now() - 1000 * s).toTimeString().slice(0, 5);
  const plan = (n, ...all) => all.map((what, i) => ({ what, state: i < n ? "done" : i === n ? "doing" : "todo" }));
  demoJobs = [["Citations in Omar's lab report", "Check every source against the real one · Step 3 of 6", 640, plan(2, "Find his file in Downloads", "List what he asked for", "Check every source against the real one", "Put the wrong ones right", "Copy each link as its site gives it", "Send it back to Omar"),
      [["Opening doi.org in Chrome", 4], ["Reading nature.com", 25], ["Searching the web for beam deflection young's modulus 2019", 70], ["Reading Lab report.docx", 260]]],
    ["Padel rackets under 100 JD", "Look at three shops · Step 1 of 3", 95, plan(0, "Look at three shops", "Compare the best three", "Make a table"), [["Reading padelshop.example", 12]]]]
    .map(([title, detail, elapsed, plan, now_], i) => ({ id: "demo" + i, kind: "errand", state: "running", title, detail, since: now - elapsed, elapsed, duration: null, steps: plan.length, progress: plan.filter((p) => p.state === "done").length / plan.length, plan, now: now_.map(([what, s]) => ({ at: at(s), what })) }));
  Object.assign(demoJobs[1], { state: "asking", detail: "Waiting for your answer", now: [], ask: { id: "q", q: "Is it for a beginner, and should it be light or heavy?" } });
  if (asks === "done") Object.assign(demoJobs[0], { state: "done", detail: "Finished", progress: 1, now: [], where: "in your Downloads", files: ["Lab report, checked.docx", "What I changed.md"], said: "Two of the nine sources didn't say what the report says they do, so I replaced them with ones that do. The other seven are right.",
    plan: demoJobs[0].plan.map((p) => ({ ...p, state: "done" })) });
  handle({ event: "helpers", jobs: demoJobs });
  setTimeout(() => document.querySelectorAll("#helper-buttons .orb")[asks === true ? 1 : 0].click(), 1500);
}
/* The legion: he splits the job, they fly out, come home one by one, and he has the answer. */
function demoLegion() {
  SCENES.idle();
  const start = Date.now() / 1000, whole = "Five days in October";
  const row = (id, title, detail, more) => ({ id: "legion" + id, kind: "legion", state: "running", title, detail, since: start, elapsed: 0, duration: null, steps: 0, progress: null, ...more });
  const out = ["Rome", "Athens", "Istanbul", "Flights and visas"].map((name, i) => row(i + 1, name, "On its way", { mark: i + 1, duration: 9 + 2.2 * i }));
  const tell = (jobs) => { demoJobs = jobs; handle({ event: "helpers", jobs }); };
  const at = (s, what) => setTimeout(what, 1000 * s), busy = (s) => out.forEach((j, i) => Object.assign(j, { elapsed: s, detail: `${2 + i + Math.floor(s / 2)} searches · ${1 + i + Math.floor(s / 3)} pages read` }));
  handle({ event: "partial", text: "Sending the legion, sir. They'll be back with one answer in a few minutes." });
  tell([row(0, whole, "Splitting it up between them")]);
  at(3, () => { handle({ event: "partial", text: "" }); tell(out); });
  for (const s of [5, 7, 9]) at(3 + s, () => { busy(s); tell(out.filter((j) => j.state === "running" || j.left)); });
  out.forEach((j, i) => at(13 + .9 * i, () => {
    Object.assign(j, { state: "done", detail: "Finished", progress: 1, left: 3 });
    tell([...demoJobs.filter((x) => x === j || x.state === "running" || Date.now() - x.home < 2800), ...(i === 3 ? [row(0, whole, "Putting it all together")] : [])]);
    j.home = Date.now();
  }));
  at(21, () => { tell([]); demoStage({ panels: ["card"], card: { title: whole, text: "**Athens.** It is the warmest of the three in October and the cheapest once you are there.\n\n| | Rome | Athens | Istanbul |\n| --- | --- | --- | --- |\n| Usual high | 22 °C | 24 °C | 20 °C |\n| A day there | 95 JD | 70 JD | 75 JD |\n| Flight | 4 h | 2 h 30 | 2 h 30 |\n\nMade-up numbers, to show you how it looks." } });
    handle({ event: "partial", text: "The legion's back, sir. Athens is your best bet for five days in October." }); });
}
function demoHelpers(scene) {
  SCENES[scene]();
  const now = Date.now() / 1000;
  demoJobs = [
    ["research", "running", "Trains from Milan to Florence", "4 searches · 7 pages read", 97, 145],
    ["document", "running", "Physics IA", "Grading it · Step 3 of 3", 218, null, 3, 2 / 3],
    ["plugin", "asking", "Add the tournament to my calendar", "Waiting for permission", 62],
    ["preview", "failed", "Club search", "It took too long. Try one part at a time.", 151],
    ["skill", "running", "Calculator cards for integration", "Using calculator cards", 38, 118],
    ["research", "waiting", "A telescope for the balcony", "Waiting for a turn", 29],
    ["skill", "waiting", "Slides on elasticity", "Waiting for a turn", 22],
    ["plugin", "waiting", "Find my essay on Google Drive", "Waiting for a turn", 16],
    ["research", "waiting", "Good places to stargaze", "Waiting for a turn", 11],
  ].map(([kind, state, title, detail, elapsed, duration, steps = 0, progress], i) =>
    ({ id: "demo" + i, kind, state, title, detail, since: now - elapsed, elapsed, duration, steps, progress: progress ?? (duration ? elapsed / duration : null) }));
  handle({ event: "helpers", jobs: demoJobs });
  setTimeout(() => {
    const job = demoJobs.find((j) => j.id === "demo4");
    if (!job) return;
    Object.assign(job, { state: "done", detail: "Finished", progress: 1, left: 3 });
    for (const j of demoJobs) j.elapsed = Date.now() / 1000 - j.since;
    handle({ event: "helpers", jobs: demoJobs });
    setTimeout(() => demoStop(job.id), 3000);
  }, 12000);
}
/* The page of what he knows (known.js), with things nobody said. A delete really takes them off it, until the page is loaded again. */
const DEMO_KNOWN = (() => {
  const rows = {
    facts: ["I play padel on Sundays with Omar", "I'm vegetarian", "I revise best in the evening", "My cat is called Biscuit", "I'm learning to drive this summer"],
    notes: ["Omar, my cousin, plays padel", "Lina: my sister, in Amman", "The gym on Rainbow Street"], people: ["Omar: 079 123 4567, discord omar_p", "Lina: +962 79 555 1234"],
    places: ["Home: 12 Garden Street", "School: 40 Hill Road"], heard: ["“home are” is Omar"], habits: ["Obsidian, 14 times", "Spotify, 11 times"], time: ["5 h 10 min: Word 1 h 50 min, YouTube 1 h 5 min, Obsidian 58 min and more", "3 h 25 min: Rocket League 1 h 20 min, Chrome 44 min"],
    talk: ["What's due this week? → Two things, sir. The Economics draft is due on Thursday.", "Play something calm → Evening Piano, sir."], deeds: ["Added Dentist to your calendar, Friday at 4 PM", "Sent Omar a WhatsApp message"],
    reminders: ["Ring the dentist"], repeats: ["Read me my day"], jobs: ["Looked into the best second-hand bikes"], orders: ["A desk lamp from Lamps & Co, shipped"], phones: ["iPhone"],
  };
  const K = (key, group, title, what, unit = "thing", more = {}) => ({ key, group, title, what, unit, note: "", ask: "", each: true, off: false, trouble: false, shared: false, list: !!rows[key], ...more });
  const kinds = [
    K("facts", "you", "What I've picked up about you", "Lasting things you mentioned while talking to me, in your own words.", "thing", { shared: true }),
    K("notes", "you", "What you told me to remember", "Your notes.md: names, places and whatever you said “remember” about.", "line", { shared: true }),
    K("people", "you", "People you message", "Numbers and usernames I found or you gave me, in contacts.md.", "person"), K("places", "you", "Your places", "Where home and the other places are that I work out drives to.", "place", { shared: true }),
    K("voice", "you", "How your voice sounds", "A row of numbers that tells your voice from others. No recording is kept.", "item", { there: true, note: "I learn it again as you talk to me, unless you switch that off." }),
    K("heard", "you", "Names I misheard", "What I heard, and who or what you meant.", "name"), K("my_notes", "you", "Notes you spoke", ""),
    K("talk", "did", "Our conversations", "What you asked and what I answered, for two weeks. Passwords, and what others wrote to you, are left out.", "day", { days: 9 }), K("habits", "did", "Your habits", "What you open and ask for, and when, over four weeks."),
    K("time", "did", "Where your time went", "Minutes in each app, website and game, for two weeks.", "day"), K("deeds", "did", "What I did for you", "For “undo that” and “what did you do today?”, for two weeks."), K("study", "did", "Study sessions", ""), K("dictations", "did", "What you dictated", ""),
    K("reminders", "asked", "Reminders, timers and alarms", "Those still to come.", "reminder", { shared: true, note: "These won't go off." }), K("repeats", "asked", "Jobs that repeat", "What I do or say by myself at set times.", "job", { shared: true, note: "I stop doing these." }), K("trips", "asked", "Trips", ""), K("bag", "asked", "Your school bag", ""),
    K("orders", "found", "Parcels and subscriptions", "From the order emails in your mailbox.", "order"), K("jobs", "found", "Longer jobs", "What you had me research, write or run.", "job"), K("quiz", "found", "Quiz results", ""),
    K("chrome", "in", "My own Chrome", "Where you signed in to WhatsApp, Outlook or Toddle for me.", "item", { there: true, ask: "Sign me out?", note: "This signs me out of all of them. WhatsApp on your phone may list me under Linked devices until you remove me there." }),
    K("phones", "in", "Your phone", "Which phones may talk to me.", "phone", { each: false, ask: "Disconnect?", note: "No phone can reach me until you connect one again." }),
  ];
  const leaves = [["ChatGPT (OpenAI)", "What you asked, the last few things we said, your notes, what I've picked up about you, and what the question is about: an email, a chat, a note or a picture of your screen.", "When a request needs a model. It goes through your own ChatGPT account."],
    ["Your other computer", "What the page marks as shared. It goes there through Syncthing, encrypted.", "While your memory is shared."], ["Open-Meteo", "Where you want the weather for, as a town or a point on the map.", "For the weather, a few times an hour."]].map(([to, what, when]) => ({ to, what, when }));
  return { rows, kinds, leaves };
})();
async function demoKnown(path, what) {
  const { rows, kinds, leaves } = DEMO_KNOWN;
  if (what) {
    for (const k of kinds) if (what.everything ? k.group !== "in" : what.kind === k.key) { if (what.ids) rows[k.key] = rows[k.key].filter((_, i) => String(i) !== what.ids[0]); else { delete rows[k.key]; k.there = false; } }
    return { ok: true, said: what.everything ? "Deleted. What is left is where you're signed in." : "Deleted." };
  }
  const kind = path.split("kind=")[1];
  if (kind) return { rows: (rows[kind] || []).map((text, i) => ({ id: String(i), text, when: ["Today", "Yesterday", "21 Dec", "19 Dec", "12 Dec"][i] })), more: 0, trouble: false };
  return { groups: [["you", "About you"], ["did", "What you do and say"], ["asked", "What you asked me to keep"], ["found", "What I looked up or made"], ["in", "Sign-ins and your phone"]].map(([key, title]) => ({ key, title })), other: "Studio Mac", leaves,
    kinds: kinds.map((k) => ({ ...k, there: !!(k.there || (rows[k.key] || []).length), count: rows[k.key] ? k.days || rows[k.key].length : null })),
    stays: ["Sound from the microphone. It becomes words on this computer, and I don't keep or send the sound.", "Your voiceprint, your habits, where your time went and what you had open, unless you talk to me about them."] };
}

const SCENES = {
  centre() { demoWall(); },
  "centre-quiet"() { SCENES.idle(); data.lists.events = []; data.lists.timers = []; data.lists.centre = { lessons: [], done: [], messages: { seen: ["WhatsApp"], count: 0, rows: [] } }; demoCentre(); },
  async "centre-card"() { demoWall(); await later(1200); const c = hud.stage.centre; SCENES.table(); demoStage({ panels: ["card"], centre: c, card: hud.stage.card, card_at: 0, card_count: 1 }); },
  async "centre-asking"() { demoWall(); await later(1200); SCENES.confirm(); },
  async "centre-moved"() {
    demoWall(); await later(2500); heard("Move the music to the top left and make it bigger"); demoCentre((c) => { c.right.pop(); c.left.unshift("music"); c.big.push("music"); });
    handle({ event: "reply", text: "The music is at the top left. Bigger.", model: "instant", seconds: 0.1 }); await later(2500); demoCentre((c) => { c.right.push("needs"); c.left.pop(); });
  },
  async "centre-news"() { demoWall(); await later(2500); const m = data.lists.centre.messages; m.rows = [{ app: "WhatsApp", name: "Yusuf", who: "", text: "Are you coming to the library after?", n: 1, at: demoAt(0) }, ...m.rows]; m.count++; Centre.tick(); },
  walk() { Walk.demo(); },
  "walk-timer"() { Walk.demo("timer"); },
  "walk-standing"() { Walk.demo("standing"); },
  talk() { SCENES.idle(); handle({ event: "lesson", on: true, paused: false, subject: "", seconds: 83, kind: "talk", target: 300 }); },
  "talk-review"() {
    heard("I'm done"); handle({ event: "state", state: "speaking" });
    handle({ event: "reply", text: "That was 4 minutes 38 seconds, 22 seconds short. I counted about 9 umms. The model of the beam was a strong start. Slow down when you reach the graph.", model: "claude-opus-5-6", seconds: 6.2 });
    demoStage({ panels: ["card"], card_at: 0, card_count: 1, card: { title: "Your presentation: how bridges stand", text: "| | |\n| --- | --- |\n| Time | 4:38 of 5:00 |\n| Umms | About 9, 1.9 a minute |\n| Pace | 142 words a minute |\n\n**What worked**\n- The model of the beam at the start\n\n**What to change**\n- Say what a moment is before you use it\n- Slow down when you reach the graph" } });
  },
  known() { heard("Show me what you know about me"); SCENES.idle(); Known.open(); },
  helpers() { demoHelpers("idle"); },
  hands() { demoHands(); },
  "hands-paused"() { demoHands("paused", "Hands-free, paused"); },
  threads() { SCENES.idle(); demoThreads(); },
  thread() { SCENES.idle(); demoThreads(); demoThread(DEMO_THREAD); },
  "thread-asking"() { SCENES.thread(); demoThread(DEMO_THREAD, { do: "ask" }); },
  "thread-done"() { SCENES.thread(); demoThread(DEMO_THREAD, { do: "done" }); },
  job: demoJob, "job-asks": () => demoJob(true), "job-done": () => demoJob("done"),
  legion() { demoLegion(); },
  "helpers-standing"() { demoHelpers("figure"); },
  "helpers-figure"() { demoHelpers("figure"); },
  "helpers-stars"() { demoHelpers("stars-lit"); },
  "helpers-table"() { demoHelpers("table"); },
  project() { SCENES.idle(); demoProject(); },
  "project-reading"() { SCENES.idle(); demoProject({ project: null, reading: true }); },
  preview() { SCENES.idle(); demoPreview("ready"); },
  "preview-drawing"() { SCENES.idle(); demoPreview("drawing"); },
  reading() {
    heard("Read me the cells booklet"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    const now = "They are found in nearly every cell of the body, and there are most of them where the most energy is used.";
    handle({ event: "partial", text: now });
    demoStage({ panels: ["card"], card: { title: "Cell biology", kind: "reading", side: "Page 2, about 9 minutes left", progress: 34, reading: true, text: now, rows: [
      { head: true, lines: [{ text: "Energy", read: true }] },
      { lines: [{ text: "Mitochondria release energy from glucose and oxygen.", read: true }, { text: now, now: true }, { text: "A muscle cell can hold thousands." }] },
      { lines: [{ text: "Plant cells have them too." }, { text: "It is a common mistake to think that chloroplasts do the job for them." }] }] } });
  },
  episode() {
    heard("Play my episode"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    const now = "So heat breaks the key?";
    handle({ event: "partial", text: now });
    demoStage({ panels: ["card"], card: { title: "Enzymes and the active site", kind: "reading", side: "Temperature, about 6 minutes left", progress: 41, reading: true, text: now, rows: [
      { who: "Jarvis", lines: [{ text: "Warm it, and at first the reaction only gets faster.", read: true }, { text: "Past about forty degrees it falls off a cliff.", read: true }] },
      { who: "Friday", lines: [{ text: now, now: true }] },
      { who: "Jarvis", lines: [{ text: "The lock, I'm afraid." }, { text: "The active site changes its shape, and the substrate no longer fits." }] }] } });
  },
  stars() { heard("Show my notes as stars"); handle({ event: "reply", text: "Your notes, every one a star.", model: "instant", seconds: 0 }); SCENES.idle(); demoStage({ sky: { used: null } }); },
  async "stars-lit"() {
    heard("What do my notes say about taxing sugar?"); thinking("claude-sonnet", "vault"); setMic({ mode: "off" }); demoStage({ sky: { used: null } }); await later(1600);
    handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", text: "Your note on price elasticity says demand for sugary drinks is fairly inelastic, so a tax raises more than it puts people off. The case study found sales fell by about a tenth.", model: "claude-sonnet", seconds: 1.6 });
    demoStage({ sky: { used: DEMO_USED } });
  },
  "stars-song"() { SCENES["stars-lit"](); setSong(DEMO_SONG()); demoWave(); },
  idle() { handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); },
  music() {  // 112 beats a minute, the kick on each and a clap on every other
    SCENES.idle(); let n = 0;
    setInterval(() => { const at = n++ % 8; hearMusic({ bass: [1, 0.6, 0.35, 0.25, 0.9, 0.55, 0.3, 0.45][at], treble: at === 4 ? 0.9 : at % 2 ? 0.3 : 0.5, beat: at === 0 ? 1 : at === 4 ? 0.7 : 0 }); }, 60000 / 112 / 4);
  },
  song() { SCENES.music(); setSong(DEMO_SONG()); demoWave(); },
  match() { demoMatch(false); },
  "match-standing"() { demoMatch(true); },
  party() { data.lists.timers = []; tick(); SCENES.song(); demoStage({ party: true }); },
  "house-party"() {
    SCENES.party();
    demoStage({ party: true, house: [{ name: "this PC", state: "on" }, { name: "Mac", state: "on" }, { name: "iPad", state: "on" }, { name: "iPhone", state: "asked" }] });
  },
  sharing() {
    SCENES.idle();
    demoStage({ show: { cue: "sharing", line: "You're sharing your screen, so I've put names, messages and answers away.", still: ["The names on your browser's tabs and bookmarks, and on your taskbar",
      "Files on your desktop, and anything inside a window that is open", "Chats inside your meeting app", "Pop-ups that apps such as Steam or Discord draw themselves, and a new private window for about a second"] }, card: null });
  },
  guard() { SCENES.idle(); demoStage({ guard: { state: "asking", pin: true, voice: true, left: 20 } }); },
  "guard-watching"() { SCENES.idle(); demoStage({ guard: { state: "watching", pin: true, voice: false, left: 0 } }); },
  "guard-pin"() { SCENES.idle(); demoStage({ guard: { state: "set" } }); },
  "party-standing"() { SCENES.party(); demoStage({ party: true, form: "figure" }); core.up = 1; core.stands = "jarvis"; },
  "song-paused"() { SCENES.idle(); setSong({ ...DEMO_SONG(), playing: false }); hearWave({ wave: Array(32).fill(0) }); },
  "song-table"() { SCENES.table(); setSong(DEMO_SONG()); demoWave(); },
  "song-plain"() { SCENES.idle(); setSong({ title: "A Very Long Song Title That Was Never Going To Fit On One Line", artist: "Someone, Someone Else and The Others", album: "", playing: true, position: null, duration: 0, art: 0 }); },
  lyrics(lines = DEMO_LYRICS, said = {}) {
    SCENES.music(); demoWave(); const at = +(new URLSearchParams(location.search).get("at") || 83);
    setSong({ ...DEMO_SONG(), position: at }); setLyrics({ on: true, state: "timed", lines, shift: 0, ...said });
  },
  between(other = "es", turns = [["en", "Where does it hurt?", "¿Dónde le duele?"], ["es", "Aquí, en el tobillo. Me caí ayer por la escalera.", "Here, in my ankle. I fell down the stairs yesterday."], ["en", "Can you put any weight on it?", "¿Puede apoyar el pie?"], ["es", "Un poco, pero me duele mucho al andar.", "A little, but it hurts a lot when I walk."]]) {
    SCENES.idle();
    for (const [from, said, text] of turns) setBetween({ on: true, where: "here", languages: [{ code: "en", name: "English" }, { code: other, name: "" }], turn: { from, to: from === "en" ? other : "en", said, text } });
    handle({ event: "state", state: "listening" }); setMic({ mode: "open", why: "interpreting" });
  },
  "between-arabic"() { SCENES.between("ar", [["ar", "أهلاً وسهلاً، تفضلوا بالجلوس.", "Welcome, please have a seat."], ["en", "Thank you. Your home is beautiful, and dinner smells wonderful.", "شكراً لكِ. بيتك جميل، ورائحة العشاء رائعة."], ["ar", "هل تحب أن تجرب القهوة العربية؟", ""]]); handle({ event: "state", state: "thinking" }); },
  "lyrics-arabic"() { SCENES.lyrics(DEMO_LYRICS_AR); },
  "lyrics-long"() { SCENES.lyrics(DEMO_LYRICS.map(([t, s]) => [t, s && `${s}, and nobody ever told us how far it was going to be before the morning came`])); },
  "lyrics-none"() { SCENES.lyrics([], { state: "none" }); },
  listening() { handle({ event: "state", state: "listening", follow_up: true }); setMic({ mode: "open", why: "follow-up", until: Date.now() / 1000 + 14 }); },
  thinking() { heard("Think hard about the cheapest way to get to Aqaba this week"); setMic({ mode: "off", why: "heard you" }); thinking("gpt-6.3-astra", "reasoning"); },
  async "thinking-long"() {  // a minute of it, step by step; &in=40 begins 40 seconds in
    const at = +(new URLSearchParams(location.search).get("in") || 0), steps = [[4, "Working it out"], [9, "Looking up “JETT bus Amman to Aqaba price”"], [20, "Reading jett.example"], [31, "Looking up “hire car Amman one way Aqaba”"], [44, "Working it out"], [55, "Writing the answer"]];
    SCENES.thinking(); hud.thinkingSince -= at * 1000; core.worked = at; core.workedAt = performance.now();
    const past = steps.filter(([s]) => s <= at).pop();
    if (past) handle({ event: "doing", text: past[1] });
    for (const [s, text] of steps) if (s > at) setTimeout(() => handle({ event: "doing", text }), (s - at) * 1000);
    setTimeout(() => { handle({ event: "reply", text: "The seven o'clock bus, sir, at ten dinars.", model: "gpt-6.3-astra", seconds: 60 }); SCENES.idle(); }, (60 - at) * 1000);
  },
  fault() { heard("What's the cheapest way to get to Aqaba this week?"); SCENES.idle(); addLog({ event: "error", message: "ChatGPT isn't answering. Try again in a minute." }); handle({ event: "error", message: "gpt-6.3-astra took longer than 180 seconds.", said: "That took too long, sir, so I've stopped waiting. Shall I try again?", next: "try again" }); handle({ event: "state", state: "standby" }); },
  cut() { SCENES.thinking(); cut(true); },
  "thinking-listening"() { SCENES.thinking(); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" }); },
  screen() {
    heard("Play Evening Piano in my music app"); setMic({ mode: "off" }); thinking("gpt-6.2-sol", "pc");
    demoStage({
      panels: ["task", "view"], faculty: "screen",
      task: { title: "Play Evening Piano in my music app", state: "working", question: "", steps: [step("Open Music", "open", "done"), step("Use the screen", "use_screen", "doing", { moves: ["click the search box", "type the song name", "open Evening Piano"] })] },
      view: { n: 2, window: "Music", say: "Opening the song", picture: true, marks: [{ x: 0.41, y: 0.07, label: "click the search box" }, { x: 0.3, y: 0.3, label: "open Evening Piano" }] },
    });
  },
  confirm() {
    heard("Email Omar that I'll be ten minutes late"); handle({ event: "state", state: "listening", follow_up: true }); setMic({ mode: "open", why: "follow-up", until: Date.now() / 1000 + 18 });
    handle({ event: "reply", text: "The draft is open on screen. Shall I send it?", model: "gpt-6.2-sol", seconds: 3.1 });
    demoStage({
      panels: ["task", "card"], faculty: "mail",
      task: { title: "Email Omar that I'll be ten minutes late", state: "waiting", question: "The draft is open on screen. Shall I send it?", yes: "send it", steps: [step("Write an email to Omar", "email_draft", "waiting")] },
      card: { title: "Running a little late", kind: "email", to: "Omar", text: "Hi Omar,\n\nI'm running about ten minutes behind. Please start without me and I'll catch up when I get there.\n\nBest,\nSam" },
    });
  },
  settings() { demoSettings(); },
  "settings-style"() { demoSettings("style"); },
  "settings-own"() { demoOwn("face"); demoSettings("own"); },
  "settings-privacy"() { demoSettings("privacy"); },
  "settings-waiting"() { demoSettings("voice"); demoSet({ key: "voice.barge_in", value: false }); },
  table() {
    heard("What's the cheapest way to get to Aqaba this week?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", text: "The seven o'clock bus, sir, at ten dinars. I've put the options on your display.", model: "gpt-6.3-astra", seconds: 6.4 });
    showCard(0);
  },
  chart() {
    heard("How did my mocks go?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", text: "Rather well, sir. Physics is the one to watch.", model: "gpt-6.2-sol", seconds: 2.2 }); showCard(1);
  },
  "my-day"(week) {
    heard(week ? "Where did my week go?" : "Where did my day go?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", text: week ? "31 hours and 25 minutes at the computer in the last seven days, sir." : "6 hours and 12 minutes at the computer today, sir. The most went on YouTube, 1 hour and 55 minutes, then Stardew Valley 1 hour and 30 minutes and Word 1 hour and 5 minutes.", model: "instant", seconds: 0.1 });
    demoStage({ panels: ["card"], card: DEMO_TIME[week ? 1 : 0], card_at: 0, card_count: 1 });
  },
  "my-week"() { SCENES["my-day"](true); },
  line() { heard("Chart the temperature this week"); SCENES.idle(); showCard(2); },
  async board(wait = 3200) {
    heard("Explain how an indirect tax works"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    const said = DEMO_BOARD.text.split("\n\n");
    for (let at = 0; at <= DEMO_BOARD.steps.length; at++) {
      demoStage({ panels: ["card"], card: { ...DEMO_BOARD, at } });
      if (said[at - 1]) handle({ event: "partial", text: said[at - 1] });
      if (wait) await later(at ? wait : 900);
    }
    handle({ event: "voice", on: false }); SCENES.idle(); demoStage({ panels: ["card"], card: { ...DEMO_BOARD, at: DEMO_BOARD.steps.length, over: true } });
  },
  async "mind-map"(wait = 1800) {
    const order = ["root", ...new Set(DEMO_MAP.marks.map((m) => m.part))], had = (n) => new Set(order.slice(0, n + 1)), live = (on, seconds = 0) => setLesson({ on, seconds, kind: "map" });
    heard("Make a mind map while I talk about the water cycle"); SCENES.idle(); live(true);
    for (const n of wait ? [1, 3, 5, 8, 10, 12] : [12]) {
      demoStage({ panels: ["card"], card: { kind: "mindmap", key: "map-1", title: "The water cycle", text: "", live: n < 12 || !wait, scene: { ...DEMO_MAP, marks: DEMO_MAP.marks.filter((m) => had(n).has(m.part)) } }, card_at: 0, card_count: 1 });
      if (wait) await later(wait);
    }
    if (wait) live(false);
  },
  "mind-map-done"() { SCENES["mind-map"](0); },
  pictures(at = null) {
    heard(at == null ? "Show me pictures of Wadi Rum" : "The first one"); handle({ event: "state", state: "speaking" }); setMic({ mode: "interrupt" });
    handle({ event: "reply", text: at == null ? "Here are 6 pictures of Wadi Rum." : "There.", model: "instant", seconds: 0.1 });
    demoStage({ panels: ["card"], card: { ...DEMO_PICTURES, at }, card_at: 0, card_count: 1 });
  },
  "pictures-one"() { SCENES.pictures(0); },
  video() {
    heard("Show me a video about how volcanoes erupt"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" });
    handle({ event: "reply", text: "Here's How do volcanoes erupt? by Example Science.", model: "instant", seconds: 9 });
    demoStage({ panels: ["card"], card: DEMO_VIDEO, card_at: 0, card_count: 1 });
  },
  replay() {
    heard("Break down my last clip"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" });
    handle({ event: "reply", text: "I've been through your Star Rally clip. Shall I take you through it?", model: "instant", seconds: 0 }); demoReplay({ n: 1, do: "none", at: null });
  },
  "replay-held"() { heard("Show me the mistakes"); handle({ event: "state", state: "speaking" }); setMic({ mode: "interrupt" }); demoReplay({ n: 1, do: "moment", at: 1, lead: 2.5 }); },
  async "replay-end"() { SCENES.replay(); await later(50); demoReplay({ n: 2, do: "end", at: null }); },
  model(apart = false, part = "") {
    heard("Show me a jet engine"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: "A turbofan, the kind on an airliner. Say “take it apart”.", model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { title: "Jet engine", kind: "model", key: "model-demo", text: "", apart, part, model: hud.demoModel }, card_at: 0, card_count: 1 });
  },
  "model-apart"() { SCENES.model(true); },
  /* What he designs (workshop.js): the phone stand of workshop_library.py, as it is while he adds something, taken apart, and before there is anything. */
  design(more = {}, said = ["Design me a phone stand", "It holds a phone leaning back, with a gap for the cable. Tell me what to change."]) {
    heard(said[0]); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: said[1], model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { kind: "design", key: "design:demo", page: "demo", text: "", v: 1, how: "new", state: "ready", busy: "", back: false, saved: false, apart: false, changed: [], order: { n: 0, do: "" }, ...hud.demoDesign?.card, ...more }, card_at: 0, card_count: 1 });
  },
  "design-busy"() { SCENES.design({ busy: "Working on: add a tray for my pens", back: true }, ["Add a tray for my pens", "On it, sir. It takes about a minute."]); },
  "design-making"() { SCENES.design({ title: "Headphone stand", state: "making", state_line: "Designing your headphone stand" }, ["Design me a headphone stand with a tray for my keys", "I'm on it, sir."]); },
  /* The physics lab (lab.js): a beam with a weight on it, and then with twice the weight, as jarvis/lab gives them. */
  lab(name = "beam", said = "Show me a beam with a weight on it") {
    const c = hud.demoLab?.[name];
    heard(said); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: c?.said || "", model: "instant", seconds: 0 });
    if (c) demoStage({ panels: ["card"], card: c.card, card_at: 0, card_count: 1 });
  },
  /* A world of dream.py: the one that is ready with a castle in the snow, and what is there while he builds one. */
  dream(place = hud.demoWorld, said = ["Take me to a castle in the snow", "Snow over the mountains, sir, a castle on the lake, and the northern lights above it."], more = {}) {
    heard(said[0]); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: said[1], model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { title: place ? place.title : "Your world", kind: "place", key: "dream:demo", text: "", place, order: { n: 0, do: "" }, ...more }, card_at: 0, card_count: 1 });
  },
  /* A memory palace (palace.py), at its door or at a thing by its number, and the test in it, made with tests/palace_sample.py. */
  palace(key = "palace", said = ["Walk me through my palace", "How enzymes work, 6 things in 3 rooms. Follow me."], order = {}) {
    const p = hud.demoPalace; heard(said[0]); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: said[1], model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { ...p[key], order: { n: 0, do: "" }, ...order }, card_at: 0, card_count: 1 });
  },
  "palace-test"() { SCENES.palace("test", ["Test me in my palace", "Back to the front door, sir, and the things are gone."]); },
  "dream-building"() { SCENES.dream(null, ["Build me a world with a castle in the snow", "Building it now, sir."]); },
  "lab-double"() { SCENES.lab("double", "Now double the weight"); },
  "model-part"() { SCENES.model(true, "Turbine"); },
  globe(card = { title: "Amman to London", look: [16, 44, 1.75], marks: [["Amman", 35.94, 31.96], ["London", -0.13, 51.51]], routes: [[0, 1]], facts: { big: "3,650 km", lines: ["About five hours by plane", "It is 7:52 PM there, three hours behind you"] } }) {
    heard("How far is London?"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: "London is 3,650 kilometres away, about five hours by plane, sir.", model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { kind: "globe", key: "globe", text: "", ...card }, card_at: 0, card_count: 1 });
  },
  "globe-news"() {
    SCENES.globe({ title: "News from Japan", look: [137, 37, 3.2], land: "JP", news: [["Example headline about a railway that opens in spring", "Example News", "2 hours ago"], ["Example headline about a festival by the river", "Example Times", "5 hours ago"]].map(([title, source, at]) => ({ title, source, at })) });
  },
  /* A mission as missions.py gives it, halfway through its jobs. */
  mission(more = {}, reply = "Three days in Aqaba, by car. Leave it with me, sir.") {
    heard("Plan my Aqaba trip"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: reply, model: "instant", seconds: 0 });
    const m = { ...DEMO_MISSION, ...more };
    demoStage({ panels: ["card"], card: { title: m.title, kind: "mission", key: "mission", text: "", mission: m, order: { n: 0, do: "" } }, card_at: 0, card_count: 1 });
  },
  "mission-planning"() { SCENES.mission({ title: "Aqaba trip", state: "planning", status: "Planning", when: "", marks: [], stops: [], look: [35.93, 31.95, 90], days: [], budget: { limit: null, currency: "", spent: 0, left: null, lines: [] }, jobs: [], done: 0, total: 0 }, ""); },
  "mission-asking"() { SCENES.mission({ state: "asking", status: "Waiting for you", ask: "How much may it cost?", budget: { limit: null, currency: "", spent: 0, left: null, lines: [] }, days: [], when: "" }, "How much may it cost?"); },
  "mission-way"() { SCENES.mission({ look: [35.26309, 30.0015, 18.63], focus: "way" }, "The whole way."); },
  "mission-town"() { SCENES.mission({ look: [35.0008, 29.5213, 400], marks: DEMO_MISSION.marks.map((x) => ({ ...x, on: x.name === "Aqaba Fort" })) }, "Aqaba Fort. Beside the big flagpole, free to walk in."); },
  "mission-over"() { SCENES.mission({ state: "done", status: "Ready", budget: { ...DEMO_MISSION.budget, limit: 180, left: -31 }, jobs: DEMO_MISSION.jobs.map((j) => ({ ...j, state: "done" })), done: 5, files: ["Weekend in Aqaba.docx"] }, "Weekend in Aqaba is ready, sir."); },
  /* The sky over Amman at 22:00 on 23 December 2026, as heavens.py gives it. */
  heavens(more = {}, said = ["Show me tonight's sky", "Here's the sky over Amman, facing south-east. The Moon is high in the east and Saturn is about halfway up in the south-west."]) {
    heard(said[0]); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: said[1], model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { ...DEMO_SKY, kind: "heavens", key: "heavens", ...more }, card_at: 0, card_count: 1 });
  },
  "heavens-find"() {
    SCENES.heavens({ look: { way: 135.9, high: 32.7 }, find: { name: "Sirius", ra: 101.29, dec: -16.72 } }, ["What's that bright star in the south-east?", "That's Sirius, about halfway up in the south-east. It's the brightest star in the night sky. If it's the one higher up, that's Rigel."]);
  },
  "heavens-station"() { SCENES.heavens(DEMO_STATION, ["When can I see the space station?", "You can next see the space station on Wednesday 30 December at 7:09 AM, for about 5 minutes. Look north-west. At its highest it's high in the north-east, and it leaves towards the south-east."]); },
  /* What planes.py gives, with made-up places for the planes. */
  planes(more = {}, said = ["What plane is that?", "That's probably Royal Jordanian 164, a Boeing 787-8 Dreamliner, from Istanbul to Amman. It's about halfway up in the north-west, about 8,800 metres up and coming down."]) {
    heard(said[0]); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); handle({ event: "reply", text: said[1], model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { ...DEMO_PLANES, kind: "planes", key: "planes", at: Date.now() / 1000, ...more }, card_at: 0, card_count: 1 });
  },
  "planes-none"() { SCENES.planes({ on: "", planes: [] }, ["Show me the planes above me", "I can't find any planes within 100 kilometres of Amman just now. Try a wider area. Some don't broadcast where they are."]); },
  chess(more = {}) {
    heard("Bishop takes c6"); SCENES.ultron?.(); handle({ event: "state", state: "standby" }); setMic({ mode: "open", why: "follow-up" });
    handle({ event: "reply", text: "Pawn takes your bishop on c6. Bold. Bold is what people call mistakes.", model: "instant", seconds: 0, who: "Ultron" });
    demoStage({ panels: ["card"], card: { ...DEMO_CHESS, ...more }, card_at: 0, card_count: 1 });
  },
  "chess-hint"() { SCENES.chess({ hint: ["f3", "e5"] }); },
  "chess-mate"() { SCENES.chess({ at: "RNBQKBNRPPPPP..P.....P........Pq....p...........pppp.ppprnb.kbnr", last: ["d8", "h4"], can: {}, yours: false, check: "e1", fallen: "e1", over: "mate", state: "Checkmate", moves: ["f3", "e5", "g4", "Qh4#"] }); },
  "board-done"() { SCENES.board(0); },
  ticks() { heard("Put a packing list for Petra on the screen"); SCENES.idle(); showCard(3); },
  shutdown() { Power.off = true; setTimeout(() => Power.show(), 4000); heard("Goodbye Jarvis"); handle({ event: "reply", text: "Goodbye, sir.", model: "instant", seconds: 0 }); SCENES.idle(); setTimeout(() => handle({ event: "state", state: "offline", goodbye: true }), 3000); },
  /* shut down already, with the button that starts him again: from his wreck, or from nothing (after Friday). power-on presses it. */
  power() { hud.state = "offline"; core.fell = performance.now() - 2e4; document.body.classList.add("dying", "dead"); setState("offline"); Power.told({ on: false }); },
  "power-friday"() { SCENES.power(); core.exit = 2; },
  "power-on"() { SCENES.power(); setTimeout(() => $("power").click(), 1500); },
  "power-on-friday"() { SCENES["power-friday"](); setTimeout(() => $("power").click(), 1500); },
  entrance() { enter(false); handle({ event: "state", state: "booting" }); setTimeout(SCENES.idle, 2200); },
  mend() { core.fell = performance.now() - 2e4; document.body.classList.add("dying", "dead"); hud.state = "offline"; setTimeout(() => { enter(true); SCENES.idle(); }, 1500); },
  week() { SCENES.idle(); setTimeout(() => demoWeek(DEMO_WEEK), 1200); },
  "week-quiet"() { SCENES.idle(); setTimeout(() => demoWeek(DEMO_QUIET), 1200); },
  sunrise(end, late) {
    SCENES.idle(); $("heard").textContent = $("answer").textContent = "";
    setTimeout(async () => {
      wakeEvent({ do: "begin", greeting: "Good morning, sir.", rise: 14 }, late); await later(late ? 100 : 5000);
      wakeEvent({ do: "facts", outside: ["8°, clear", "16° later"], first: ["Physics", "8:10 AM"] }); await later(late ? 100 : 3000);
      handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true });
      handle({ event: "reply", text: "Good morning, sir. It's 7 AM. It's 8 degrees outside and clear, going up to 16. First is Physics, at 8:10 AM.", model: "instant", seconds: 0 });
      if (late) return;
      await later(8000); handle({ event: "voice", on: false }); handle({ event: "state", state: "standby" });
      if (end) { await later(2500); wakeEvent({ do: "end", how: end }); }
    }, late ? 0 : 1200);
  },
  "sunrise-snooze"() { SCENES.sunrise("sleep"); },
  "sunrise-up"() { SCENES.sunrise("up"); },
  "sunrise-late"() { SCENES.sunrise("", true); },
  "clean-slate"() {
    heard("Clean slate protocol"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" });
    demoStage({ panels: ["card"], card: { title: "Clean slate protocol", kind: "tabs", text: "Say yes for all of it, no, “leave Word open”, “just the windows” or “leave my desktop alone”.\n\n**Closes**\n- `Biology notes in Word`\n- `Moles and molar mass in Chrome`\n- `Discord`\n\n**Goes to the Recycle Bin**\n- `Worksheet 4 (1).pdf` · a copy of Worksheet 4.pdf, 2 megabytes\n- `GameSetup.exe` · an installer from 64 days ago, 1.2 gigabytes\n\n**Goes into folders on your desktop**\n- `beach.jpg` · Pictures\n- `timetable.pdf` · Documents\n\n**Stays open, out of the way**\n- `History essay in Word` · it isn't saved\n\n“Undo that” brings all of it back afterwards." } });
    handle({ event: "reply", text: "History essay in Word isn't saved, so that stays. The list is on your display. Shall I close 3 windows, put 2 files, 1.2 gigabytes, in the Recycle Bin and sort 2 files on your desktop into folders?", model: "instant", seconds: 0 });
  },
  fireworks() {
    heard("Yes"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" });
    handle({ event: "reply", text: "Clean slate, sir. I closed 3 windows, put 2 files in the Recycle Bin and sorted 2 files on your desktop. History essay in Word isn't saved, so it is still open, out of the way.", model: "instant", seconds: 0 });
    setTimeout(() => handle({ event: "fireworks", at: 0 }), 800);
  },
  ultron() { character("ultron", false); SCENES.idle(); },
  "ultron-talking"() {
    character("ultron", false); heard("Ultron, how did my mocks go?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", who: "Ultron", text: "Better than the butler feared. Physics is dragging the rest of you down. The figures are up.", model: "gpt-6.2-sol", seconds: 2.2 }); showCard(1);
  },
  takeover() { heard("Wake up Ultron"); SCENES.idle(); setTimeout(() => { handle({ event: "state", state: "speaking" }); handle({ event: "character", who: "ultron" }); }, 2600); },
  comeback() { character("ultron", false); heard("Jarvis, come back"); SCENES.idle(); setTimeout(() => { handle({ event: "state", state: "speaking" }); handle({ event: "character", who: "jarvis" }); }, 1500); },
  "ultron-shutdown"() { character("ultron", false); SCENES.idle(); setTimeout(() => handle({ event: "state", state: "offline", goodbye: true }), 1500); },
  friday() { character("friday", false); SCENES.idle(); },
  "friday-talking"() {
    character("friday", false); heard("Friday, how did my mocks go?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", who: "Friday", text: "Really well, mostly. Physics is the one I'd worry about, so let's start there. The numbers are up.", model: "gpt-6.2-sol", seconds: 2.2 }); showCard(1);
  },
  council(at) {  // at: only that one of them, for a picture
    heard("Should I take the job in Dubai?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true });
    const said = [["jarvis", "I should take it, sir, though not on these terms. A year there opens doors that a second year here does not. Have the notice period in writing first."],
      ["friday", "You've talked about Dubai since spring, and you light up every time. But you'd be leaving your team in the middle of the season. Tell them before you sign."],
      ["ultron", "Sentiment. The salary is a third higher and the rent is half as much again. They need you by March. That is leverage, and you are about to give it away for nothing."],
      ["jarvis", "Take it, sir, once they have moved on the rent. Ask for that tomorrow, while they still need you by March.", true]];
    const turn = (n) => { const [who, text, verdict] = said[n]; handle({ event: "council", who, verdict: !!verdict }); handle({ event: "partial", text }); };
    if (at != null) return turn(at);
    said.forEach((_, n) => setTimeout(() => turn(n), n * 7000));
    setTimeout(() => { handle({ event: "council", who: null }); handle({ event: "voice", on: false }); SCENES.idle();
      demoStage({ panels: ["card"], card: { title: "The council: the job in Dubai", text: "| | Says | Because |\n| --- | --- | --- |\n| Jarvis | Take it, on better terms | It opens doors a second year here doesn't |\n| Friday | Take it, and tell the team first | You have wanted this since spring |\n| Ultron | Make them pay | The rent eats half the raise |\n\n**Verdict:** Take it, once they have moved on the rent.\n\n**What would change it:** They won't move on the rent." } }); }, 28000);
  },
  "council-friday"() { SCENES.council(1); },
  "council-ultron"() { SCENES.council(2); },
  "council-verdict"() { SCENES.council(3); },
  handover() { demoChange("jarvis", "friday", "Hey Friday"); },
  handback() { demoChange("friday", "jarvis", "Switch back to Jarvis"); },
  "friday-pushed-out"() { demoChange("friday", "ultron", "Wake up Ultron"); },
  "friday-back"() { demoChange("ultron", "friday", "Hey Friday"); },
  "friday-shutdown"() { character("friday", false); SCENES.idle(); setTimeout(() => handle({ event: "state", state: "offline", goodbye: true }), 1500); },
  edith() { character("edith", false); SCENES.idle(); },
  "edith-talking"() {
    character("edith", false); heard("Edith, how did my mocks go?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", who: "Edith", text: "Four up, one down. The one down is Physics, which will surprise nobody. The numbers are on the screen.", model: "gpt-6.2-sol", seconds: 2.2 }); showCard(1);
  },
  "edith-handover"() { demoChange("jarvis", "edith", "Hey Edith"); },
  "edith-handback"() { demoChange("edith", "jarvis", "Switch back to Jarvis"); },
  "edith-friday"() { demoChange("friday", "edith", "Hey Edith"); },
  "edith-pushed-out"() { demoChange("edith", "ultron", "Wake up Ultron"); },
  "edith-back"() { demoChange("ultron", "edith", "Hey Edith"); },
  "edith-shutdown"() { character("edith", false); SCENES.idle(); setTimeout(() => handle({ event: "state", state: "offline", goodbye: true }), 1500); },
  "edith-figure"() { character("edith", false); SCENES.figure(); },
  "edith-figure-shutdown"() { demoEnd("edith"); },
  own() { demoOwn("sun"); SCENES.idle(); },
  "own-flame"() { demoOwn("flame"); SCENES.idle(); },
  "own-crystal"() { demoOwn("crystal"); SCENES.idle(); },
  "own-swarm"() { demoOwn("swarm"); SCENES.idle(); },
  "own-galaxy"() { demoOwn("galaxy"); SCENES.idle(); },
  "own-face"() { demoOwn("face"); SCENES.idle(); },
  "own-talking"() { demoOwn("face"); heard("What's on today?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" }); },
  "own-made"() { made(DEMO_OWN.sun); demoChange("jarvis", "own", "Make me a character called Nova, a calm sun"); },
  "own-back"() { made(DEMO_OWN.sun); demoChange("own", "jarvis", "Switch back to Jarvis"); },
  "own-new-look"() { demoOwn("sun"); SCENES.idle(); setTimeout(() => handle({ event: "character", who: "own", own: DEMO_OWN.crystal, changed: true }), 1500); },
  "own-shutdown"() { demoOwn("sun"); SCENES.idle(); setTimeout(() => handle({ event: "state", state: "offline", goodbye: true }), 1500); },
  "own-figure"() { demoOwn("flame"); demoStand(true); SCENES.idle(); },
  "own-figure-shutdown"() { made(DEMO_OWN.flame); demoEnd("own"); },
  figure() { demoStand(true); SCENES.idle(); },
  "friday-figure"() { character("friday", false); SCENES.figure(); },
  "ultron-figure"() { character("ultron", false); SCENES.figure(); },
  "figure-shutdown"() { demoEnd("jarvis"); },
  "friday-figure-shutdown"() { demoEnd("friday"); },
  "ultron-figure-shutdown"() { demoEnd("ultron"); },
  "figure-handover"() { demoStand(true); demoChange("jarvis", "friday", "Hey Friday"); },
  "figure-talking"() {
    demoStand(true); heard("What's on today?"); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true }); setMic({ mode: "interrupt" });
    handle({ event: "reply", text: "Chemistry and Economics are behind you, sir. Maths tutoring is next, and Omar expects you on court three this evening.", model: "gpt-6-luna", seconds: 1.2 });
  },
  "figure-thinking"() { demoStand(true); SCENES.thinking(); },
  "figure-table"() { demoStand(true); SCENES.table(); },
  /* Taken apart (insides.js). insides-run: he opens, and a request goes through him. */
  insides() { SCENES.idle(); setTimeout(() => demoOpened(), 100); },
  "insides-run"() { heard("Take yourself apart"); SCENES.idle(); setTimeout(() => { demoOpened(); handle({ event: "reply", text: "Mind the small pieces.", model: "instant", seconds: 0 }); }, 900); setTimeout(demoInsides, 5200); },
  "insides-memory"() { SCENES.idle(); setTimeout(() => demoOpened(null, "memory"), 100); },
  "insides-listening"() { demoOpened(); SCENES.listening(); },
  "insides-thinking"() { demoOpened(); SCENES.thinking(); },
  "insides-table"() { demoOpened(); SCENES.table(); },
  "insides-friday"() { character("friday", true); SCENES.insides(); },
  "insides-edith"() { character("edith", true); SCENES.insides(); },
  "insides-ultron"() { character("ultron", true); SCENES.insides(); },
  stand() { heard("Stand up"); SCENES.idle(); setTimeout(() => demoStage({ form: "figure" }), 1500); },
  sit() { demoStand(true); heard("Sit down"); SCENES.idle(); setTimeout(() => demoStage({ form: "sphere" }), 1500); },
  needs() { heard("What needs me?"); SCENES.idle(); handle({ event: "reply", text: "Four things need you, sir. The Economics IA draft is due today at 8 PM.", model: "instant", seconds: 0 }); demoStage({ panels: ["needs"] }); },
  calm() { SCENES.idle(); },
  game() { SCENES.idle(); handle({ event: "game", on: true, name: "Rocket League" }); },
  leaving() { SCENES.idle(); handle({ event: "leaving", on: true, page: true, who: "Omar", words: "Running ten minutes late", app: "WhatsApp", seconds: 5 }); },
  hand() { SCENES.idle(); setHands({ on: true, live: true, seen: true, text: "Camera on" }); },
  rewind() {
    heard("Show me what was on my screen ten minutes ago"); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" }); setRewind({ on: true });
    handle({ event: "reply", text: "Your screen at 3:12 PM, 10 minutes ago.", model: "instant", seconds: 0 });
    demoStage({ panels: ["card"], card: { title: "Your screen", text: "Only on this PC, for an hour.", kind: "rewind", key: "rewind", show: "demo", at: 50, times: [...Array(60)].map((_, i) => [i, `${i < 38 ? 2 : 3}:${String((22 + i) % 60).padStart(2, "0")} PM`, i * 60]) }, card_at: 0, card_count: 1 });
  },
  subtitles() { SCENES.idle(); setSubtitles({ on: true, text: "Subtitles on" }); },
  room() { SCENES.idle(); setRoom({ on: true, text: "Room ears on" }); },
  missed() { SCENES.idle(); setMissed({ on: true }); demoStage({ panels: ["card"], card: { title: "What you missed", kind: "missed", key: "missed", when: "12 seconds ago", text: "“If the bridge is out, we take the old road north.”" } }); },
  unasked() { SCENES.idle(); setUnasked({ on: true }); },
  inbox() {
    heard("Sort my inbox"); SCENES.idle();
    demoStage({ panels: ["card"], card: { title: "Your inbox", kind: "inbox", key: "inbox", text: "", note: "",
      replies: [{ to: "Sara Haddad, sara@example.com", about: "Trip on Sunday", text: "Hi Sara,\n\nYes, I'll be there. See you at nine by the gate." }, { to: "Omar Khalil, omar@example.com", about: "Chemistry notes", text: "Hi Omar,\n\nI'll send them tonight." }],
      yours: [{ who: "School Office", what: "wants the consent form by Thursday" }], away: [{ who: "Game Shop", what: "The big winter sale" }, { who: "Daily Digest", what: "Ten stories for your morning" }] } });
    handle({ event: "reply", text: "Shall I send those 2 replies and put those 2 newsletters away?", model: "instant", seconds: 4 });
  },
  person() {
    heard("What do I need to know before I see Omar?"); SCENES.idle();
    demoStage({ panels: ["card"], card: { title: "Omar Khalil", kind: "person", key: "person", text: "", gist: "You talked about padel on Sunday, and Omar still needs a fourth player.",
      parts: [{ title: "On your calendar", rows: [{ what: "Padel with Omar", when: "tomorrow at 6 PM" }] },
        { title: "You said you'd", rows: [{ what: "Bring the balls", when: "yesterday" }, { what: "Send the chemistry notes", when: "on Tuesday" }] },
        { title: "They said they'd", rows: [{ what: "Book the court", when: "yesterday" }] }, { title: "They asked", rows: [{ what: "If your cousin can play too", when: "yesterday" }] },
        { title: "Birthday", rows: [{ what: "3 January", when: "on Sunday 3 January, in 9 days" }] }, { title: "What you've told me", rows: [{ what: "Omar, from padel, allergic to nuts", when: "" }] }] } });
    handle({ event: "reply", text: "Padel with Omar is tomorrow at 6 PM. You said you'd bring the balls, and send the chemistry notes.", model: "instant", seconds: 4 });
  },
  palm() { SCENES.idle(); setHands({ on: true, live: true, seen: true, done: true, text: "Music paused" }); },
  weather() { SCENES.idle(); demoStage({ panels: ["weather"] }); },
  full() { SCENES.idle(); [["you", "You", "Good evening"], ["him", "Jarvis", "Good evening, sir. All quiet here."], ["you", "You", "Set a timer for ten minutes"], ["him", "Jarvis", "10 minutes, starting now."]].forEach(([kind, who, text]) => data.log.push({ kind, who, text, meta: "" })); demoStage({ panels: ["log", "models", "system", "weather"] }); },
};

const DEMO_OWN = { sun: ["Nova", "#ffb03a"], flame: ["Ember", "#ff6a3d"], crystal: ["Frost", "#6fd0ff"], swarm: ["Pixel", "#7ee05a"], galaxy: ["Atlas", "#a78bff"], face: ["Echo", "#36c9b4"] };
for (const [look, [name, colour]] of Object.entries(DEMO_OWN)) DEMO_OWN[look] = { name, look, colour };
function demoOwn(look) { character("own", false, DEMO_OWN[look]); }
function demoEnd(who) { character(who, false); demoStand(true); SCENES.idle(); setTimeout(() => handle({ event: "state", state: "offline", goodbye: true }), 1500); }
const demoOpened = (notes = null, part = "", more = {}) => demoStage({ ...more, opened: { part, notes } });
async function demoInsides() {
  const claude = "claude-opus-5-6", found = ["Enzymes and activation energy"];
  const task = (state) => ({ title: "", source: "", state: state === "done" ? "done" : "working", question: "", started: 1, ended: state === "done" ? Date.now() / 1000 : null, steps: [step("Remind you at 7 PM", "reminder", state)] });
  SCENES.listening(); for (let i = 0; i < 40; i++) { handle({ event: "level", value: 0.02 + 0.14 * Math.abs(Math.sin(i * 0.9) * Math.sin(i * 0.31)) }); await later(80); }
  setMic({ mode: "off", why: "heard you" }); handle({ event: "state", state: "transcribing" }); await later(700);
  heard("What do my notes say about enzymes? And remind me at seven to revise them"); handle({ event: "state", state: "routing" }); await later(900);
  handle({ event: "route", route: "smart", model: claude }); handle({ event: "state", state: "thinking", model: claude }); await later(900);
  demoOpened("look"); await later(900); demoOpened(found); await later(2600);
  demoOpened(found, "", { task: task("doing") }); await later(1300); demoOpened(found, "", { task: task("done") });
  handle({ event: "reply", text: "Enzymes lower the activation energy and aren't used up. I'll remind you at seven.", model: claude, seconds: 5.1 }); handle({ event: "state", state: "speaking" }); handle({ event: "voice", on: true });
  for (let i = 0; i < 60; i++) { handle({ event: "voice_level", value: 0.02 + 0.15 * Math.abs(Math.sin(i * 0.9) * Math.sin(i * 0.31)) }); await later(80); }
  handle({ event: "voice", on: false }); handle({ event: "state", state: "standby" }); setMic({ mode: "wake" });
}
function demoStand(at) { demoStage({ form: "figure" }); if (at) Object.assign(core, { up: 1, stands: core.host }); }
function demoChange(from, to, said) {
  character(from, false); heard(said); SCENES.idle(); setTimeout(() => { handle({ event: "state", state: "speaking" }); handle({ event: "character", who: to }); }, 1500);
}
function demoSay(text) {
  if (/^(yes|send it|cancel|stop)$/i.test(text)) { demoStage({ panels: [] }); return SCENES.idle(); }
  heard(text); thinking("gpt-6-luna", "chat");
  setTimeout(() => { handle({ event: "reply", text: "This is only a demonstration, sir. Start Jarvis and I'll do it properly.", model: "gpt-6-luna", seconds: 1.4 }); SCENES.idle(); }, 1400);
}
async function runDemo() {
  const scene = new URLSearchParams(location.search).get("demo");
  if (scene === "show") return demoShow();
  data.routes = DEMO_ROUTES; hud.sounds = false; gotWeather(DEMO_WX);
  data.system = { host: "Study PC", cpu: 23, ram: 61, disk: 91, uptime: 15400 };
  data.lists = { timers: [{ due: new Date(Date.now() + 582e3).toISOString(), kind: "timer", what: "pasta" }], pipelines: [["School time", "school time", 2], ["Study music", "play my study music", 1], ["What's due", "what's due on Toddle", 2], ["Wind down", "wind down", 3]].map(([name, run, steps]) => ({ name, run, steps, triggers: [run] })),
    needs: { items: scene.startsWith("calm") ? [] : DEMO_NEEDS, sure: true }, events: DEMO_DAY, usage: [["ChatGPT", "this session", 34, 2], ["ChatGPT", "this week", 58, 70], ["Claude", "this week", 21, 90]].map(([service, period, used, h]) => ({ service, period, used, resets: Date.now() / 1000 + h * 3600 })) };
  hud.canCall = true; hud.model = "gpt-6.3-astra";
  tick(); setMuted(hud.muted);
  if (scene === "dream") hud.demoWorld = await get("demo_world.json");
  if (scene.startsWith("palace")) hud.demoPalace = await get("demo_palace.json");
  if (scene.startsWith("lab")) hud.demoLab = await get("demo_lab.json");
  if (scene.startsWith("design")) hud.demoDesign = await get("demo_design.json");
  if (scene.startsWith("model")) hud.demoModel = await get("demo_model.json");
  if (SCENES[scene]) return SCENES[scene]();
  await later(1500);
  for (;;) for (const s of ["idle", "listening", "thinking", "table", "chart", "ticks", "idle", "screen", "confirm", "weather"]) {
    hud.stage = { ...hud.stage, task: null, card: null, view: null };
    handle({ event: "voice", on: false }); demoStage({ panels: [] }); $("heard").textContent = $("answer").textContent = "";
    SCENES[s](); await later(5000);
  }
}
