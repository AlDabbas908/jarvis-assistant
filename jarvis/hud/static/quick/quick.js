"use strict";
const el = id => document.getElementById(id), words = el("words"), chat = el("chat");
const token = () => [...crypto.getRandomValues(new Uint8Array(16))].map(x => x.toString(16).padStart(2,"0")).join("");
const box = token(), host = window.webkit?.messageHandlers?.quick;
const native = async (doThis, extra = {}) => host ? host.postMessage({do:doThis, ...extra}) : true;
let front = "", files = [], photo = false, last = "", pinned = false, active = "", asking = "", editing = "";
let holding = null, count, expires, events, online = false, shown = !host, keyboard = Promise.resolve();
const status = text => { el("status").textContent = text; };
const busy = on => document.body.classList.toggle("busy", on);
const aside = text => { el("aside").textContent = text; el("aside").hidden = !text; };
async function post(data) {
  const reply = await fetch("/api/quick", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({box,...data})});
  const result = await reply.json();
  if (!result.ok) throw Error(result.why || "The quick box isn't available just now.");
  return result;
}
function problem(e) { busy(false); status("Paused"); aside(e.message); }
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
  if (front) chip(front, () => front = "");
  files.forEach((path,i) => chip(path.split("/").pop(), () => files.splice(i,1)));
  if (photo) chip("Screenshot", () => photo = false);
}
function attach(paths) {
  files = [...new Set(files.concat(paths))].slice(0,16);
  chips();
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
  if (asking) {
    el("question").textContent = [e.detail,e.question].filter(Boolean).join("\n");
    expires = setTimeout(() => question(), Math.max(0,e.expires*1000 - Date.now()));
  }
}
function leaving(e) {
  clearInterval(count);
  el("undo").hidden = !e.on;
  if (!e.on) { if (e.undone) aside("Undone"); return; }
  el("leaving").textContent = [e.app,e.who,e.words].filter(Boolean).join(" · ");
  const until = performance.now() + e.seconds * 1000;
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
    case "clear": chat.replaceChildren(); last = ""; el("recent").replaceChildren(); break;
    case "blocked": hide(); break;
  }
}
function connect() {
  if (events && events.readyState !== EventSource.CLOSED) return;
  events = new EventSource("/api/quick?box=" + box);
  events.onmessage = e => eventFromJarvis(JSON.parse(e.data));
  events.onerror = () => {
    online = false; question(); editing = ""; leaving({on:false}); status("Reconnecting…");
    // A refusal during a lock or restart closes EventSource permanently.
    if (shown && events.readyState === EventSource.CLOSED) setTimeout(connect,3000);
  };
}
connect();
function keyChanged(key) {
  keyboard = keyboard.catch(() => {}).then(() => post({do:key?"key":"back"}));
  keyboard.catch(problem);
}
async function openBox(pin = false, card = false, notice = "") {
  await keyboard.catch(() => {});
  const context = await post({do:"prepare",key:true});
  connect();
  front = context.chip;
  chips();
  if (pin) setPin(true);
  if (card) el("card").hidden = false;
  if (notice) aside(notice);
  shown = true;
  if (!await native("show")) throw Error("The quick box is paused.");
  words.focus();
}
async function giveBack(hide = false) {
  if (!await native("back",{hide})) throw Error("I couldn't give the keyboard back.");
  keyChanged(false);
  await keyboard;
}
const typeAgain = () => shown && native("resume").then(ok => { if (ok && shown) words.focus(); });
async function ask(text, confirming, voice = false) {
  if (!voice && !text.trim()) return;
  if (!online) throw Error("I'm reconnecting. Try again in a moment.");
  const id = token(), data = {do:voice?"hold":"ask", id, text, use:!!front, files, photo};
  if (confirming) data.answer = confirming;
  await giveBack();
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
  shown = false;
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
  try {
    await giveBack(true);
    await post({do:"capture"});
    photo = true; chips();
  } catch (e) { problem(e); }
  finally { if (shown && await native("show")) { keyChanged(true); words.focus(); } }
};
el("yes").onclick = () => ask("yes",asking).catch(problem);
el("no").onclick = () => ask("no",asking).catch(problem);
el("change").onclick = () => { editing = asking; question(); words.value = "Change it to "; words.focus(); };
el("stopSend").onclick = () => fetch("/api/undo",{method:"POST",body:"{}"});
el("past").onclick = async () => {
  const list = el("recent");
  list.hidden = !list.hidden;
  el("past").setAttribute("aria-expanded",String(!list.hidden));
  if (list.hidden) return;
  try {
    const {rows} = await post({do:"past"});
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
if (host) native("ready");
else openBox().catch(problem);
