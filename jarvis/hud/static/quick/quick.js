"use strict";
const el = id => document.getElementById(id), words = el("words"), chat = el("chat");
const token = () => [...crypto.getRandomValues(new Uint8Array(16))].map(x => x.toString(16).padStart(2,"0")).join("");
// WebView2 replies asynchronously. A missing or late reply must never release a request.
const windows = window.chrome?.webview;
function windowsHost() {
  let seq = 0;
  const waiting = new Map();
  windows.addEventListener("message", ({data}) => {
    if (data.seq) { waiting.get(data.seq)?.(data.ok === true); return; }
    switch (data.action) {
      case "down": down(data.pin, data.card, data.notice); break;
      case "hold": hold(); break;
      case "up": up(); break;
      case "hide": hide(); break;
      case "key": keyChanged(data.on); break;
    }
  });
  return { postMessage(data) {
    return new Promise(resolve => {
      const id = ++seq;
      const timeout = setTimeout(() => { waiting.delete(id); resolve(false); }, 2500);
      waiting.set(id, ok => { clearTimeout(timeout); waiting.delete(id); resolve(ok); });
      windows.postMessage({...data, seq:id});
    });
  }};
}
const box = token(), host = windows ? windowsHost() : window.webkit?.messageHandlers?.quick;
const native = async (doThis, extra = {}) => host ? host.postMessage({do:doThis, ...extra}) : true;
let front = "", files = [], photo = false, last = "", pinned = false, active = "", asking = "", editing = "";
let holding = null, count, expires, events, online = false, shown = !host, keyboard = Promise.resolve();
const status = text => { el("status").textContent = text; };
const busy = on => document.body.classList.toggle("busy", on);
const aside = text => { el("aside").textContent = text; el("aside").hidden = !text; };
class BoxProblem extends Error {}
const disconnected = "The box lost touch with Jarvis. Open the box again.";
const uncertain = "I'm not sure what finished. Check before asking again.";
async function post(data) {
  let result;
  try {
    const reply = await fetch("/api/quick", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({box,...data})});
    result = await reply.json();
  } catch (e) {
    if (!["ask","hold","release"].includes(data.do)) throw new BoxProblem(disconnected);
    words.value = last = front = ""; files = []; photo = false; chips();
    if (data.do === "hold") await post({do:"cancel"}).catch(() => {});
    throw new BoxProblem(uncertain);
  }
  if (!result.ok) throw new BoxProblem(result.why || "The quick box isn't available. Open Jarvis and try again.");
  return result;
}
function problem(e) { busy(false); status("Paused"); aside(e instanceof BoxProblem ? e.message : uncertain); }
let generation = 0;
function removeChip(data) {
  attaching = attaching.then(() => post({do:"remove", ...data})).catch(problem);
}
function chips() {
  const row = el("chips");
  row.replaceChildren();
  function chip(text, remove) {
    const b = document.createElement("button");
    b.textContent = text;
    b.setAttribute("aria-label", "Remove " + text);
    b.onclick = () => { remove(); chips(); words.focus(); };
    row.append(b);
  }
  if (front) chip(front, () => { front = ""; removeChip({front:true}); });
  files.forEach((path,i) => chip(path.split("/").pop(), () => { files.splice(i,1); removeChip({file:path}); }));
  if (photo) chip("Screenshot", () => { photo = false; removeChip({photo:true}); });
}
let attaching = Promise.resolve(), dropFailed = false;
function attach(paths) {
  const before = generation;
  attaching = attaching.then(async () => {
    const fresh = [...new Set(paths)].filter(p => !files.includes(p));
    if (!fresh.length || !shown || before !== generation) return;
    await post({do:"attach", files:fresh});
    if (shown && before === generation) { dropFailed = false; files = files.concat(fresh); chips(); }
  }).catch(e => {
    if (shown && before === generation) { dropFailed = true; problem(e); }
  });
  return attaching;
}
function row(id) {
  let part = [...chat.children].find(r => r.dataset.id === id);
  if (part) return part;
  part = document.createElement("article");
  part.dataset.id = id;
  part.append(document.createElement("small"),document.createElement("div"));
  chat.append(part);
  while (chat.children.length > 30) chat.firstChild.remove();
  return part;
}
function answer(e) {
  const r = row(e.quick);
  if (e.event === "heard") r.firstChild.textContent = last = e.text;
  else r.lastChild.innerHTML = md(e.text || e.message || "");
  chat.scrollTop = chat.scrollHeight;
}
function question(e) {
  clearTimeout(expires);
  asking = e?.question ? e.quick : "";
  el("confirm").hidden = !asking;
  el("question").textContent = "";
  if (asking) {
    el("question").textContent = [e.detail,e.question].filter(Boolean).join("\n");
    expires = setTimeout(() => question(), Math.max(0,e.expires*1000 - Date.now()));
  }
}
let leavingNotice;
function leaving(e) {
  leavingNotice = e.notice;
  clearInterval(count);
  el("undo").hidden = !e.on;
  el("leaving").textContent = "";
  if (!e.on) { if (e.undone) aside("Undone"); return; }
  el("leaving").textContent = [e.app,e.who,e.words].filter(Boolean).join(" · ");
  let until = performance.now() + e.seconds * 1000;
  if (e.notice) requestAnimationFrame(() => requestAnimationFrame(() => {
    if (e.notice !== leavingNotice || document.hidden || !shown || !el("stopSend").getClientRects().length) return;
    until = performance.now() + e.seconds * 1000;
    fetch("/api/leaving", {method:"POST", body:JSON.stringify({notice:e.notice})}).catch(() => {});
  }));
  const tick = () => {
    const left = Math.ceil((until - performance.now()) / 1000);
    if (left <= 0) return leaving({on:false});
    el("stopSend").textContent = "Undo (" + left + ")";
  };
  count = setInterval(tick,200); tick();
}
function easy(cfg) {
  document.documentElement.style.fontSize = (15 * cfg.text_size / 100) + "px";
  document.body.classList.toggle("less",cfg.movement === "less");
  document.body.classList.toggle("more",cfg.contrast === "more");
}
function eventFromJarvis(e) {
  switch (e.event) {
    case "ready":
      online = true; status("Ready"); easy(e.easy);
      document.documentElement.style.setProperty("--theme", /^#[0-9a-f]{6}$/i.test(e.colour) ? e.colour : "rgb(" + (TONES[e.colour] || TONES.gold)[1] + ")");
      e.log.forEach(answer);
      if (e.pending?.question) { active = e.pending.quick; question(e.pending); status("Waiting for you"); }
      break;
    case "easy": easy(e); break;
    case "level": el("orb").style.setProperty("--level",e.value); break;
    case "reminder": aside("Reminder · " + e.text); break;
    case "leaving": leaving(e); break;
    case "card": el("card").hidden = false; break;
    case "state": if (e.state === "thinking") status("Thinking…"); break;
    case "error": case "partial": case "reply": case "heard":
      answer(e);
      if (e.event === "reply" || e.event === "error") { busy(false); status("Ready"); }
      if (e.event === "error" && e.quick === active && e.focus) typeAgain();
      break;
    case "quick_done":
      if (e.quick === active) {
        busy(false); question(e); status(asking ? "Waiting for you" : "Ready");
        if (e.focus) typeAgain();
      }
      break;
    case "clear": clearPrivate(); break;
    case "blocked": conceal(); break;
  }
}
function clearPrivate() {
  chat.replaceChildren(); el("recent").replaceChildren();
  el("recent").hidden = true; el("past").setAttribute("aria-expanded","false");
  words.value = last = active = editing = "";
  question(); leaving({on:false}); aside(""); busy(false);
  el("card").hidden = true;
}
function conceal() {
  clearPrivate();
  hide();
}
function connect() {
  if (events && events.readyState !== EventSource.CLOSED) return;
  events = new EventSource("/api/quick?box=" + box);
  events.onmessage = e => eventFromJarvis(JSON.parse(e.data));
  events.onerror = () => {
    const waiting = document.body.classList.contains("busy") || !el("undo").hidden;
    clearPrivate(); generation++; front = ""; files = []; photo = false; chips();
    online = false; question(); editing = ""; leaving({on:false}); status("Reconnecting… Wait a moment.");
    if (waiting) aside(uncertain);
    // A refusal during a lock or restart closes EventSource permanently.
    if (shown && events.readyState === EventSource.CLOSED) setTimeout(connect,3000);
  };
}
if (!windows) connect();
function keyChanged(key) {
  keyboard = keyboard.catch(() => {}).then(() => post({do:key?"key":"back"}));
  keyboard.catch(problem);
}
async function openBox(pin = false, card = false, notice = "", refused = false) {
  await keyboard.catch(() => {});
  const context = await post({do:"prepare",key:!!host,refused});
  connect();
  front = context.chip;
  chips();
  if (pin) setPin(true);
  if (card) el("card").hidden = false;
  if (notice || context.notice) aside(notice || context.notice);
  if (context.pending?.question) { active = context.pending.quick; question(context.pending); status("Waiting for you"); }
  shown = true;
  if (!await native("show")) throw new BoxProblem("The quick box is paused. Open Jarvis to continue.");
  words.focus();
}
// From the right-click menu of another app. What was given is attached, and only "Read" and "Save" say by themselves what to do with it.
async function given(what, text, paths, from) {
  try {
    if (what !== "read") await openBox();
    if (text && !paths.length) {
      const got = await post({do:"give",text:text.slice(0,100001),from});
      front = got.chip;
      if (got.cut) aside("That was long: I took the first " + got.cut.toLocaleString("en") + " letters.");
    } else { front = ""; await attach(paths); }
    chips();
    if (what === "save") await ask("Save this for later");
    if (what === "read") {
      active = token();
      await post({do:"ask",id:active,text:"Read this to me",use:true});
      front = ""; chips();
      if (!shown) native("given");  // there is no box to close, so the keyboard goes back now
    }
  } catch (e) {
    front = ""; chips();
    if (!shown) await openBox(false,false,"",true).catch(() => {});
    problem(e);
  }
}
async function giveBack(hide = false) {
  if (!await native("back",{hide})) throw new BoxProblem("I couldn't give the keyboard back. Click the window you want.");
  keyChanged(false);
  await keyboard;
}
const typeAgain = () => shown && native("resume").then(ok => { if (ok && shown) words.focus(); });
let submitting = false;
async function ask(text, confirming, voice = false) {
  if (submitting || !shown) return;
  submitting = true;
  try { await submitTurn(text, confirming, voice); }
  finally { submitting = false; }
}
async function submitTurn(text, confirming, voice) {
  const before = generation;
  if (!voice && !text.trim()) return;
  if (voice && confirming) return aside("Use the buttons or type your answer. I can't tell who spoke.");
  if (!online) throw new BoxProblem("I'm reconnecting. Try again in a moment.");
  await attaching;
  if (dropFailed) throw new BoxProblem("The file didn't attach. Drop it again.");
  const id = token(), data = {do:voice?"hold":"ask", id, text, use:!!front, files, photo};
  if (confirming) data.answer = confirming;
  await giveBack();
  if (!shown || before !== generation || !online) return;
  if ((confirming || "") !== (editing || asking)) {
    typeAgain();
    throw new BoxProblem("That question has changed. Check the new question first.");
  }
  if (!pinned) chat.replaceChildren();
  question(); editing = ""; active = id;
  aside(""); busy(true); status(voice ? "Listening…" : "Working…");
  if (!shown) return;
  try { await post(data); }
  catch (e) { typeAgain(); throw e; }
  if (text) last = text;
  words.value = ""; files = []; photo = false; front = ""; chips();
}
function down(pin,card,notice) {
  holding = openBox(pin,card,notice).then(() => true).catch(problem);
}
function hold() {
  holding = Promise.resolve(holding).then(open => open && shown && ask("",editing || asking,true)).catch(problem);
}
async function up() {
  await holding;
  el("orb").style.setProperty("--level",0);
  await post({do:"release"}).catch(problem);
}
function setPin(value) {
  pinned = value;
  document.body.classList.toggle("pinned",value);
  el("pin").setAttribute("aria-pressed",String(value));
  native("pin",{on:value});
}
function hide() {
  shown = false; generation++; dropFailed = false;
  front = ""; files = []; photo = false; chips(); aside("");
  keyboard = keyboard.catch(() => {}).then(() => post({do:"close"})).catch(() => {});
  native("close");
}
el("pin").onclick = () => setPin(!pinned);
el("close").onclick = hide;
el("full").onclick = el("show").onclick = async () => {
  const stage = await fetch("/api/stage", {method:"POST",body:JSON.stringify({panel:el("card").hidden?"log":"card",do:"focus"})});
  if (!stage.ok) return;
  const response = await fetch("/api/window",{method:"POST",body:JSON.stringify({do:"open",full:true})});
  if (response.ok && (await response.json()).ok) { el("card").hidden = true; hide(); }
};
el("camera").onclick = async () => {
  const before = generation;
  photo = false; chips();
  try {
    await giveBack(true);
    if (!shown || generation !== before) return;
    await post({do:"capture"});
    if (shown && generation === before) { photo = true; chips(); }
  } catch (e) { problem(e); }
  finally { if (shown && generation === before && await native("show")) { keyChanged(true); words.focus(); } }
};
for (const choice of ["yes","no","change"]) {
  const button = el(choice);
  let pressed;
  button.onpointerdown = () => { pressed = asking; };
  button.onkeydown = e => { if (!e.repeat && ["Enter"," "].includes(e.key)) pressed = asking; };
  button.onclick = () => {
    const original = pressed ?? asking;
    pressed = undefined;
    if (!original || original !== asking) return;
    if (choice !== "change") return ask(choice, original).catch(problem);
    editing = original; question(); words.value = "Change it to "; words.focus();
  };
}
el("stopSend").onclick = () => fetch("/api/undo",{method:"POST",body:"{}"});
el("past").onclick = async () => {
  const before = generation, list = el("recent");
  list.hidden = !list.hidden;
  el("past").setAttribute("aria-expanded",String(!list.hidden));
  if (list.hidden) return;
  try {
    const {rows} = await post({do:"past"});
    if (!shown || list.hidden || before !== generation) return;
    list.replaceChildren();
    if (!rows.length) list.textContent = "No conversations kept yet.";
    rows.forEach(item => {
      const b = document.createElement("button");
      b.textContent = item.text;
      b.onclick = () => {
        const r = row(token());
        r.firstChild.textContent = item.text; r.lastChild.innerHTML = md(item.reply);
        list.hidden = true; el("past").setAttribute("aria-expanded","false");
        words.focus();
      };
      list.append(b);
    });
  } catch (e) { problem(e); }
};
document.querySelector("form").onsubmit = e => { e.preventDefault(); ask(words.value,editing || asking).catch(problem); };
words.onkeydown = e => { if (e.key === "ArrowUp" && !e.metaKey && last) { e.preventDefault(); words.value = last; } };
addEventListener("keydown",e => {
  if (e.key === "Escape") { e.preventDefault(); hide(); }
  if (pinned && e.metaKey && e.key.startsWith("Arrow")) {
    e.preventDefault(); native("nudge",{direction:e.key});
  }
});
document.querySelector("header").onmousedown = e => { if (!e.target.closest("button")) native("move"); };
new ResizeObserver(() => { if (!pinned) native("size",{height:Math.ceil(document.querySelector("main").getBoundingClientRect().height)}); }).observe(document.querySelector("main"));
if (windows) {
  el("camera").title = "Drag to select part of the screen";
  native("ready", {box}).then(ok => { if (ok) connect(); });
} else if (host) native("ready");
else openBox().catch(problem);
