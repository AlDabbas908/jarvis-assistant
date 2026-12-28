/* The first-run setup's page. It asks how things are twice a second, and draws a step again only when something in it has changed. */
"use strict";
const $ = (id) => document.getElementById(id);
const form = $("step");
let now = null, first = null, at = "you", drawn = "", trouble = "";
const answers = { name: "", called: "", level: "", country: "", extras: {}, vaults: [], typed: false, minds: [] };
const passed = new Set();      // the steps they have been through
const checked = { mic: false };
let arrived = false, since = 0; // whether this step was done as it opened, and when it became so

function el(tag, props = {}, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...inside.filter((x) => x !== null && x !== undefined && x !== false));
  return e;
}
const button = (kind, text, onclick, more = {}) => el("button", { type: "button", class: kind, onclick, ...more }, text);
const head = (title, text) => [el("h1", { tabIndex: -1 }, title), text && el("p", { class: "soft" }, text)];

async function call(what, more = {}) {
  try {
    const r = await fetch("/api/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ do: what, ...more }) });
    now = await r.json();
    trouble = now.error || "";
    draw();
  } catch { /* the next look says so */ }
}

/* ---------- the steps ---------- */
/* part: how much of it is done, 0 to 1. alone: it moves on by itself once that is 1. */
const STEPS = [
  { key: "you", title: "You", draw: you, part: () => 0 },
  { key: "minds", title: "ChatGPT and Claude", draw: minds, part: () => anyReady() || !MINDS.every((k) => ["out", "missing"].includes(now.accounts[k].state)) ? share(chosen()) : 0, alone: true },
  { key: "github", title: "GitHub", draw: github, part: () => share(["github"]), alone: true, when: () => "github" in now.accounts },
  { key: "uses", title: "What you use", draw: uses, part: () => 0 },
  { key: "places", title: "Connecting them", draw: connecting, part: () => share(ticked()), alone: true, when: () => ticked().length || !passed.has("uses") },
  { key: "sound", title: "Voice and microphone", draw: sound, part: () => (answers.typed || checked.mic ? 1 : now.sound.mic === "listening" ? .5 : 0), alone: true },
  { key: "permissions", title: "macOS permissions", draw: permissions, part: () => now.permissions.filter((p) => p.state === "yes").length / (now.permissions.length || 1), alone: true, when: () => first.mac },
  { key: "ready", title: "Ready", draw: ready, part: () => (now.finished ? 1 : 0) },
];
const MINDS = ["chatgpt", "claude"];
const steps = () => STEPS.filter((s) => !s.when || s.when());
const here = () => Math.max(0, steps().findIndex((s) => s.key === at));
const mindReady = (k) => now.accounts[k]?.state === "ready";
const anyReady = () => MINDS.some(mindReady);
const chosen = () => MINDS.filter((k) => answers.minds.includes(k) || mindReady(k));
const ticked = () => Object.keys(now.accounts).filter((k) => answers.extras[k]);
const settled = (k) => mindReady(k) || now.skipped.includes(k);
function share(keys) {
  const each = (k) => {
    const a = now.accounts[k];
    if (settled(k)) return 1;
    return { installing: .1 + .3 * (a.progress || 0) / 100, waiting: .5, trying: .85 }[a.state] || 0;
  };
  return keys.length ? keys.reduce((sum, k) => sum + each(k), 0) / keys.length : 0;
}

function go(to) {
  if (to > here()) passed.add(at);
  const all = steps(), i = Math.max(0, Math.min(all.length - 1, to));
  at = all[i].key;
  trouble = "";
  arrived = all[i].part() >= 1;
  since = 0;
  call("at", { step: at, answers, passed: [...passed] });
  draw(true);
  $("main").scrollTop = 0;
  form.querySelector("h1")?.focus({ preventScroll: true });
}
/* On to the next step by himself, once this one is done and he has finished talking. Not from one they went back to. */
function moveOn() {
  const s = steps()[here()], t = performance.now();
  if (!s.alone || arrived || s.part() < 1) { since = 0; return; }
  since = since || t;
  if ((t - since > 1600 && !now.sound.saying) || t - since > 9000) go(here() + 1);
}
const next = (text = "Next", more = {}) => el("div", { class: "end" },
  el("button", { type: "submit", ...more, class: more.lesser ? "plain" : "go" }, text), here() > 0 && button("link", "Back", () => go(here() - 1)));

function text(key, label, more = {}, note) {
  return el("label", { class: "field" }, el("span", {}, label),
    el("input", { type: "text", value: answers[key], autocomplete: "off", spellcheck: false, oninput: (e) => { answers[key] = e.target.value; }, ...more }),
    note && el("small", { class: "soft small" }, note));
}

function you() {
  const own = !["", "sir", "ma'am", "boss"].includes(answers.called);
  const called = el("select", { onchange: (e) => { answers.called = e.target.value; } },
    ...[["sir", "Sir"], ["ma'am", "Ma'am"], ["boss", "Boss"], ["", "My name"]].map(([v, t]) => el("option", { value: v, selected: v === answers.called }, t)),
    own && el("option", { value: answers.called, selected: true }, answers.called));
  return [
    ...head("Who am I working for?", "I open what needs opening and move on by myself. You can close this window at any point and carry on later."),
    text("name", "What's your first name?", { autofocus: true, maxLength: 40 }),
    el("label", { class: "field" }, el("span", {}, "What should I call you?"), called),
    el("p", { class: "soft small" }, "Your answers stay on this computer."),
    next("Next"),
  ];
}

const SAYS = {
  checking: "Checking", missing: "Not connected", installing: "Installing its tool", out: "Not connected",
  waiting: "Waiting for you", trying: "Trying it out", ready: "Connected", failed: "Not working yet",
};
/* One thing to sign in to, whatever it is. more: { skip: what the button that leaves it says, plain: whether its button is the lesser one } */
function account(key, more = {}) {
  const a = now.accounts[key], busy = ["checking", "installing", "waiting", "trying"].includes(a.state);
  const queued = now.queue.includes(key), skipped = now.skipped.includes(key) && a.state !== "ready", off = queued || skipped;
  const parts = [el("div", { class: "head" }, el("h2", {}, a.name),
    el("span", { class: "state" + (a.state === "ready" ? " good" : ""), role: "status" }, skipped ? "Later" : queued ? "Next" : SAYS[a.state]))];
  if (a.state !== "ready" && !off) parts.push(el("p", { class: a.state === "failed" ? "bad" : "soft" }, a.note || a.needs));
  else if (a.note && !off) parts.push(el("p", { class: "soft" }, a.note));
  if (a.state === "installing") parts.push(bar(a.progress));
  if (a.state === "waiting") {
    if (a.show_code) {
      parts.push(el("p", {}, "Type this code on the page I opened:"), el("div", { class: "row" }, el("output", { class: "code" }, a.show_code),
        button("plain", "Copy", (e) => { navigator.clipboard.writeText(a.show_code); e.target.textContent = "Copied"; })));
    }
    if (a.link) parts.push(el("p", {}, "Nothing opened? ", button("link", "Open the sign-in page", () => call("browse", { which: key, page: "link" }))));
    if (a.join) parts.push(el("p", {}, "No account yet? ", button("link", "Make a free one", () => call("browse", { which: key, page: "join" }))));
    if (a.wants_code) {
      const code = el("input", { type: "text", placeholder: "Only if the page shows you a code", "aria-label": `Code from ${a.name}` });
      parts.push(el("div", { class: "row" }, code, button("plain", "Use this code", () => call("code", { which: key, code: code.value }))));
    }
  }
  const row = [
    a.state === "waiting" && a.confirms && !a.note && button("go", "I'm signed in", () => call("confirm", { which: key })),
    !busy && !queued && a.state !== "ready" && button(more.plain || skipped ? "plain" : "go", a.state === "failed" ? "Try again" : `Connect ${a.name}`, () => call("connect", { which: key })),
    more.skip && !off && a.state !== "ready" && a.state !== "checking" && button("link", more.skip, () => call("later", { which: key })),
    !more.skip && ["waiting", "installing"].includes(a.state) && button("link", "Cancel", () => call("cancel", { which: key })),
  ].filter(Boolean);
  if (row.length) parts.push(el("div", { class: "row" }, ...row));
  return el("section", { class: "block" + (now.going === key ? " current" : "") + (off ? " waits" : "") }, ...parts);
}
const bar = (part) => (part === null || part === undefined ? el("progress", { max: 100 }) : el("progress", { max: 100, value: part }));

function minds() {
  const have = chosen(), begun = have.some((k) => !["out", "missing"].includes(now.accounts[k].state) || now.queue.includes(k) || now.skipped.includes(k));
  const why = el("p", { class: "soft small" }, "You sign in on their own pages, so I never see your password. It costs nothing beyond the plan you have.");
  if (!begun) {
    const pick = (value, title, needs) => el("label", { class: "pick" },
      el("input", { type: "radio", name: "minds", checked: value.join() === answers.minds.join(), onchange: () => { answers.minds = value; draw(true); } }), el("b", {}, title), el("span", {}, needs));
    return [...head("Which do you have?", "One is enough."),
      el("fieldset", { class: "picks", "aria-label": "Which do you have?" }, pick(["chatgpt"], "ChatGPT", now.accounts.chatgpt.needs), pick(["claude"], "Claude", now.accounts.claude.needs),
        pick(MINDS, "Both", "I use whichever suits, and carry on with the other when one runs out.")),
      why, next(answers.minds.length ? "Sign me in" : "Choose one to go on", { disabled: !answers.minds.length })];
  }
  const other = MINDS.find((k) => !have.includes(k));
  return [...head("Signing you in", "I open each page. Sign in there, and I'll see when you're done."),
    el("div", {}, ...have.map((k) => account(k, { skip: MINDS.some((o) => o !== k && mindReady(o)) && "Carry on without it" }))),
    other && !now.going && el("div", {}, button("link", `I have ${now.accounts[other].name} too`, () => { answers.minds = [...MINDS]; call("connect", { which: other, answers }); })),
    why, next(anyReady() ? "Next" : "Sign in to go on", { disabled: !anyReady() })];
}

function github() {
  return [...head("Next, GitHub", "This one is up to you."), el("div", {}, account("github")), next(settled("github") ? "Next" : "Do this later", { lesser: !settled("github") })];
}

function connecting() {
  const all = ticked(), done = all.filter(settled).length;
  return [...head("Connecting them", "I open one at a time. Sign in there, and I'll go on to the next."),
    el("div", {}, ...all.map((k) => account(k, { skip: "Do this later", plain: true }))),
    next(done === all.length ? "Next" : "Leave the rest for later", { lesser: done < all.length })];
}

function uses() {
  const picks = (label, some) => el("fieldset", { class: "picks", "aria-label": label }, ...some.map((x) => el("label", { class: "pick" },
    el("input", { type: "checkbox", checked: !!answers.extras[x.key], onchange: (e) => { answers.extras[x.key] = e.target.checked; draw(true); } }),
    el("b", {}, x.title), x.needs && el("span", {}, x.needs))));
  const languages = first.extras.filter((x) => x.language), speaks = languages.some((x) => answers.extras[x.key]);
  const parts = [
    ...head("What do you use?", "Tick only what you want help with. I won't mention the rest."),
    picks("What you use", first.extras.filter((x) => !x.language)),
    el("section", { class: "block" }, el("h2", {}, "Do you speak anything besides English?"),
      el("p", { class: "soft" }, "I'll answer in whichever you use. It downloads up to 400 MB, once. I am still woken in English, by “Hey Jarvis”."), picks("Languages", languages)),
  ];
  if (answers.extras.whatsapp || speaks) {
    parts.push(text("country", "Your phone number's country code", { type: "tel", placeholder: "44", maxLength: 5 },
      `${answers.extras.whatsapp ? "So I understand numbers said without it" : "So I speak the way people do where you live"}. 44 is the UK, 1 is the US.`));
  }
  parts.push(el("label", { class: "field" }, el("span", {}, "Are you studying?"),
    el("select", { onchange: (e) => { answers.level = e.target.value; } }, el("option", { value: "" }, "No, or something else"),
      ...first.levels.map((l) => el("option", { value: l, selected: l === answers.level }, l)))));
  if (first.vaults) parts.push(vaults());
  return [...parts, next(ticked().some((k) => !settled(k)) ? "Connect these" : "Next")];
}
function vaults() {
  const line = (v, i) => el("div", { class: "pair" },
    el("input", { type: "text", value: v.subject, placeholder: "Biology", "aria-label": "Subject", oninput: (e) => { v.subject = e.target.value; } }),
    el("input", { type: "text", value: v.folder, placeholder: first.mac ? "/Users/you/Documents/Biology" : "C:\\Users\\you\\Documents\\Biology", "aria-label": `Folder for subject ${i + 1}`,
      oninput: (e) => { v.folder = e.target.value; } }));
  return el("section", { class: "block" }, el("h2", {}, "Notes I can build for you"),
    el("p", { class: "soft" }, "Name a subject and the folder your files for it are in, and I'll turn them into linked notes. Your files stay as they are. You can also ask me later."),
    ...answers.vaults.map(line),
    el("div", {}, button("plain", answers.vaults.length ? "Another subject" : "Add a subject", () => { answers.vaults.push({ subject: "", folder: "" }); draw(true); })));
}

function sound() {
  const s = now.sound, loading = s.voice === "loading" || s.ears === "loading", right = checked.mic;
  const state = (good, words) => el("span", { class: "state" + (good ? " good" : ""), role: "status" }, words);
  const voice = [el("div", { class: "head" }, el("h2", {}, "My voice"), state(s.voice === "ready", s.voice === "loading" ? "Downloading" : s.voice === "failed" ? "Not working yet" : s.saying ? "Speaking" : "Ready"))];
  if (s.voice === "loading") voice.push(bar(s.voice_progress));
  if (s.voice === "failed") voice.push(el("p", { class: "bad" }, "My voice didn't download. Check your internet, then try again."), el("div", {}, button("plain", "Try again", () => call("again"))));
  if (s.voice === "ready") {
    voice.push(el("div", { class: "row" }, button("plain", "Say it again", () => { call(s.quiet ? "quiet" : "say", { quiet: false }); }, { disabled: s.saying }), button("link", "I hear nothing", () => { sound.lost = true; draw(true); })));
    if (sound.lost) voice.push(el("p", {}, "Check that the volume is up and the right speaker is chosen. After plugging one in, close my window and open me again. We carry on from here."),
      el("div", {}, button("link", "Open sound settings", () => call("settings", { page: "speaker" }))));
    if (s.plain) voice.push(el("p", { class: "soft small" }, "This computer is quicker with my plainer voice, so I picked that one."));
  }
  const mic = [el("div", { class: "head" }, el("h2", {}, "Your microphone"), state(right && !answers.typed, answers.typed ? "Typing instead" : s.ears === "loading" ? "Downloading" : s.ears === "failed" ? "Not working yet" : right ? "Works" : s.mic === "listening" ? "Listening" : ""))];
  if (!answers.typed) {
    if (s.ears === "failed") mic.push(el("p", { class: "bad" }, "My hearing didn't download. Check your internet, then try again."), el("div", {}, button("plain", "Try again", () => call("again"))));
    if (s.ears === "loading") mic.push(bar(s.ears_progress));
    if (s.ears === "ready") mic.push(...listening(s));
  }
  mic.push(el("div", {}, button("link", answers.typed ? "Use the microphone after all" : "I'd rather type", () => { answers.typed = !answers.typed; call("keep", { answers }); draw(true); })));
  return [...head("Can we hear each other?", loading ? "Still downloading. I start by myself once it has finished, or you can go on and try it later by talking to me." : "Turn your speakers on, or put your headset on."),
    el("div", {}, el("section", { class: "block" }, ...voice), el("section", { class: "block" }, ...mic)), next("Next")];
}
function listening(s) {
  const where = first.mac ? "Terminal" : "desktop apps", out = [];
  if (s.mic === "listening") return [el("p", { class: "said" }, "Say “Hey Jarvis, can you hear me?”"), el("p", { class: "soft" }, "I'm listening. The ring moves when I hear something.")];
  if (s.mic === "thinking") return [el("p", { class: "soft" }, "Working out what you said.")];
  if (now.soon) return [el("p", { class: "said" }, "Say “Hey Jarvis, can you hear me?”"), el("p", { class: "soft" }, "I listen as soon as I've finished talking.")];
  if (s.mic === "heard") out.push(el("p", { class: "soft" }, "I heard:"), el("p", { class: "said quote" }, s.heard));
  if (s.mic === "nothing") out.push(el("p", {}, "I didn't catch any words. Come a little closer and try again."));
  if (s.mic === "silent") out.push(el("p", { class: "bad" }, `The microphone gives no sound at all. It may be muted, or turned off for ${where} in the privacy settings.`));
  if (s.mic === "none") out.push(el("p", { class: "bad" }, "I can't find a microphone. Plug one in, or type to me instead."));
  out.push(el("div", { class: "row" },
    s.mic === "heard" && !checked.mic && button("go", "That's right", () => { checked.mic = true; draw(true); }),
    button(s.mic === "heard" ? "plain" : "go", s.mic ? "Try again" : "Test the microphone", () => { checked.mic = false; arrived = false; call("hear"); })));
  if (["silent", "none", "nothing"].includes(s.mic)) {
    out.push(el("div", { class: "row" }, button("link", "Open microphone privacy", () => call("settings", { page: "microphone" })), button("link", "Choose a microphone", () => call("settings", { page: "microphones" }))));
  }
  return out;
}

function permissions() {
  const SAY = { ask: "", asking: "Look for a question from macOS", yes: "Allowed", no: "Not yet" };
  const busy = now.permissions.some((p) => p.state === "asking"), some = now.permissions.some((p) => p.state === "no");
  return [
    ...head("What macOS will ask", "I run inside Terminal, so macOS asks about Terminal. Say Allow to what you want me to do. The rest I leave alone."),
    el("div", {}, ...now.permissions.map((p) => el("div", { class: "block head", style: "display:flex;padding:12px 0" }, el("span", {}, p.what), el("span", { class: "state" + (p.state === "yes" ? " good" : "") }, SAY[p.state])))),
    some && el("p", {}, "Where System Settings opened, switch Terminal on there. It counts from the next time I start."),
    el("div", {}, button(some ? "plain" : "go", some ? "Ask again" : "Ask me now", () => call("allow"), { disabled: busy })),
    next("Next", { lesser: now.permissions.every((p) => p.state === "ask") }),
  ];
}

// Separate from answers, which are saved after every step. Only Start Jarvis can use this.
const invitation = el("textarea", { rows: 1, placeholder: "Optional", maxLength: 2000, autocomplete: "off", spellcheck: false });
const consent = el("input", { type: "checkbox" });
const connectFriend = el("label", { class: "pick", hidden: true }, consent, "Yes, connect us when Jarvis starts.",
  el("span", {}, "This shares no messages, files or calendar entries."));
invitation.addEventListener("input", () => {
  consent.checked = false;
  connectFriend.hidden = !invitation.value;
});

function ready() {
  if (now.finished) return [...head("One moment.", "I'm putting everything in place. My display opens here by itself."), el("p", { class: "soft" }, "The first time can take a minute.")];
  const say = answers.typed ? "Type to me at the bottom of my window. " : now.sound.mic === "none" ? "Type to me at the bottom of my window. Once a microphone is plugged in, you can say “Hey Jarvis” too. " : "Say “Hey Jarvis”, then what you want. ";
  const loading = [now.sound.voice, now.sound.ears].includes("loading"), later = ticked().filter((k) => !mindReady(k)).map((k) => now.accounts[k].name);
  return [
    ...head(answers.name.trim() ? `That's all, ${answers.name.trim()}.` : "That's all.", say + "“What can you do?” shows you around, and “Run your setup” brings you back here."),
    el("ul", { class: "list" },
      el("li", {}, "Teach me a routine: “When I say movie time, open Netflix and turn the volume to 40.”"),
      el("li", {}, "I ask before I send anything, close a program or shut the computer down."),
      el("li", {}, "“Is there an update?” gets you my newest version. I never update by myself."),
      first.reports && el("li", {}, "If something goes wrong, say “Report a problem”. That needs a free GitHub account.")),
    later.length > 0 && el("p", { class: "soft" }, `Still to connect, whenever you like: ${later.join(", ")}.`),
    loading && el("p", { class: "soft" }, "My voice and hearing are still downloading. If you start now, I open once they have finished."),
    el("div", { class: "field" }, el("label", { class: "field" }, el("span", {}, "Did a friend invite you? Paste it here"), invitation), connectFriend),
    trouble && el("p", { class: "bad", role: "alert" }, trouble),
    next("Start Jarvis", { disabled: !anyReady() }),
  ];
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  if (form.querySelector("[type=submit]")?.disabled || now.finished) return;
  if (at === "ready") return call("finish", { answers, ...(consent.checked ? { invitation: invitation.value, connect_friend: true } : {}) });
  if (at === "minds" && !anyReady()) return call("together", { which: answers.minds, answers });
  if (at === "github" && !settled("github")) call("later", { which: "github" });
  if (at === "places") for (const k of ticked().filter((k) => !settled(k))) call("later", { which: k });
  go(here() + 1);
  if (at === "places") call("together", { which: ticked().filter((k) => !settled(k)) });
});
$("quiet").addEventListener("click", () => call("quiet", { quiet: !now.sound.quiet }));

/* ---------- drawing ---------- */
function side() {
  const s = now.sound, all = steps(), i = here();
  if ($("line").textContent !== s.line) $("line").textContent = s.line;
  $("quiet").textContent = s.quiet ? "Speak again" : "Mute me";
  $("quiet").hidden = s.voice !== "ready";
  $("steps").replaceChildren(...all.map((x, n) => el("li", {}, button(passed.has(x.key) && n !== i ? "done" : "", x.title, () => go(n),
    { disabled: now.finished || (n > i && !all.slice(i, n).every((b) => passed.has(b.key))) || !(anyReady() || n <= 1), ...(n === i ? { "aria-current": "step" } : {}) }))));
  // One stretch for each step, filled as far as it is done.
  const parts = all.map((x, n) => (now.finished || (passed.has(x.key) && n !== i) ? 1 : n === i || x.key === "ready" ? x.part() : 0));
  const far = Math.round(100 * parts.reduce((a, b) => a + b, 0) / all.length), left = all.length - 1 - i;
  $("where").textContent = `Step ${i + 1} of ${all.length}: ${all[i].title}`;
  $("left").textContent = now.finished ? "All done" : `${far}% done, ${left === 0 ? "last step" : left === 1 ? "1 more step" : `${left} more steps`}`;
  $("track").setAttribute("aria-valuenow", far);
  if ($("track").children.length !== all.length) $("track").replaceChildren(...all.map(() => el("i", {}, el("b"))));
  parts.forEach((p, n) => { $("track").children[n].firstChild.style.width = `${p * 100}%`; $("track").children[n].className = n === i ? "current" : ""; });
  const coming = [s.voice === "loading" && ["My voice", s.voice_progress], s.ears === "loading" && ["My hearing", s.ears_progress],
    ...Object.values(now.accounts).filter((a) => a.state === "installing").map((a) => [`What I need for ${a.name}`, a.progress])].filter(Boolean);
  $("downloads").hidden = !coming.length;
  const names = coming.map((c) => c[0]).join();
  if ($("downloads").dataset.names !== names) {
    $("downloads").dataset.names = names;
    $("downloads").replaceChildren(el("p", {}, "Downloading meanwhile"), ...coming.map(([what, part]) => el("label", {}, el("span", {}, what), el("span", {}), bar(part))));
  }
  coming.forEach(([, part], n) => {
    const row = $("downloads").children[n + 1];
    row.children[1].textContent = part === null ? "" : `${part}%`;
    if (part !== null) row.children[2].value = part;
  });
}
function draw(force = false) {
  const s = now.sound, core = $("core");
  core.classList.toggle("saying", s.saying);
  core.classList.toggle("hearing", s.mic === "listening");
  core.style.setProperty("--level", s.mic === "listening" ? Math.min(1, s.level * 4) : 0);
  if (now.understood && s.mic === "heard" && !checked.mic) checked.mic = true;
  side();
  const { level, line, voice_progress, ears_progress, ...rest } = s;
  if (at !== "sound") delete rest.saying;
  const looks = JSON.stringify([at, now.soon, now.accounts, rest, now.finished, now.permissions, now.going, now.queue, now.skipped, at === "sound" && [voice_progress, ears_progress], trouble]);
  if (!force && looks === drawn) return;
  drawn = looks;
  const was = document.activeElement, i = form.contains(was) ? [...form.querySelectorAll("input,textarea,select,button,a,h1")].indexOf(was) : -1, caret = was?.type === "text" && was.selectionStart;
  // What is typed in a box that isn't kept anywhere, such as a code, would be lost with the box.
  if (i >= 0 && was.type === "text" && was.closest(".row") && was.value && !force) { drawn = ""; return; }
  form.replaceChildren(...steps()[here()].draw().filter(Boolean));
  if (i >= 0) {
    const again = form.querySelectorAll("input,textarea,select,button,a,h1")[i];
    again?.focus({ preventScroll: true });
    if (typeof caret === "number" && again?.type === "text") again.setSelectionRange(caret, caret);
  }
}

/* ---------- keeping up ---------- */
async function look() {
  try {
    const r = await fetch("/api/setup");
    if (!r.ok) throw new Error();
    now = await r.json();
    draw();
    moveOn();
  } catch {
    if (now?.finished) return waitForHim();
    lost();
  }
  setTimeout(look, now?.sound.mic === "listening" ? 120 : 600);
}
function lost() {
  $("line").textContent = "";
  form.replaceChildren(...head("I've closed.", "Open Jarvis again, and we carry on where you stopped.").filter(Boolean));
  drawn = "";
}
let gone = 0;  // since when nothing has answered here
async function waitForHim() {
  try {
    const info = await (await fetch("/api/info")).json();
    if (!info.setup) return location.replace("/");
    gone = 0;
  } catch {  // still loading, or he stopped
    gone = gone || Date.now();
    if (Date.now() - gone > 120000 && !form.querySelector(".bad")) {
      form.replaceChildren(...head("I should have been here by now."), el("p", { class: "bad" }, `Something stopped me. ${first.mac ? "The Terminal window" : "The black window called Jarvis in your taskbar"} says what it was.`),
        el("p", {}, "Close it and open Jarvis again. What you told me here is kept."));
    }
  }
  setTimeout(waitForHim, 700);
}
(async () => {
  for (;;) {
    try { first = now = await (await fetch("/api/setup/first")).json(); break; } catch { await new Promise((r) => setTimeout(r, 500)); }
  }
  Object.assign(answers, first.answers, { extras: { ...first.answers.extras }, vaults: first.answers.vaults || [] });
  first.passed.forEach((k) => passed.add(k));
  if (steps().some((s) => s.key === first.at)) at = first.at;
  go(here());
  form.querySelector("input")?.focus();
  look();
})();
