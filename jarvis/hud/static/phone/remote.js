"use strict";
/* The phone as a trackpad and keyboard for the computer (jarvis/phone_remote.py). Goes with phone.js. Whether it may is decided there, never here. */

const TAP = 250, STILL = 9, AGAIN = 170;  // a touch this short that went no further than this many pixels is a tap. AGAIN: how soon the next has to come down to be a double tap, or a drag
const BEAT = 400, SLOW = 2000, MANY = 50, LETTERS = 400;  // while a button is held, the computer hears from here this often. After SLOW, a click would land on something else by now
const passkeys = () => !!window.PublicKeyCredential && !!navigator.credentials?.create;
const raw = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const web64 = (buffer) => base64(buffer).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const line = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;

document.body.insertAdjacentHTML("beforeend", `<section id="rem" role="dialog" aria-label="Remote" hidden>
  <div id="rem-top"><button id="rem-close" type="button">Back</button><p id="rem-plays"></p><button id="rem-lock" type="button" hidden>Stop</button></div>
  <div id="rem-media" role="group" aria-label="What's playing">
    <button type="button" data-media="previous" aria-label="Previous">${line("M18 6l-9 6 9 6zM6 6v12")}</button>
    <button type="button" data-media="play_pause" aria-label="Play or pause">${line("M4 6l8 6-8 6zM16 6v12M20 6v12")}</button>
    <button type="button" data-media="next" aria-label="Next">${line("M6 6l9 6-9 6zM18 6v12")}</button>
    <button type="button" data-media="mute" aria-label="Mute the computer">${line("M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM16 9.5l5 5M21 9.5l-5 5")}</button>
    <button type="button" data-media="down" aria-label="Volume down">${line("M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM16 12h5")}</button>
    <button type="button" data-media="up" aria-label="Volume up">${line("M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM16 12h5M18.5 9.5v5")}</button>
  </div>
  <p id="rem-note" role="status"></p>
  <div id="rem-shut">
    <h1 id="rem-what"></h1><p id="rem-why"></p>
    <form id="rem-code" hidden><input id="rem-digits" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="000 000" aria-label="Code"><button type="submit">Go on</button></form>
    <button id="rem-go" type="button" hidden></button><button id="rem-other" type="button" hidden></button>
  </div>
  <div id="rem-pad" aria-label="Trackpad. The buttons below click"><p id="rem-hint">Slide to move, tap to click.<br>Two fingers scroll, and tap for a right click.<br>Tap, then hold and slide to drag.</p></div>
  <div id="rem-click"><button type="button" data-click="left">Click</button><button type="button" data-click="right">Right click</button></div>
  <div id="rem-keys" role="group" aria-label="Keys"></div>
  <input id="rem-text" type="text" autocomplete="off" autocapitalize="none" spellcheck="false" enterkeyhint="enter" placeholder="Type on your computer" aria-label="Type on your computer">
</section>`);

const remote = {
  s: "", n: 0, seen: null, busy: false, making: null, asked: false,  // s: this session. making: what the passkey that is to be made has to sign. asked: a code is on the computer's screen
  up() { return !$("rem").hidden; },

  async open() {
    if (this.up() || $("talk").hidden) return;
    if (ears.on) ears.stop(false);
    if (seeing()) vision.close();
    $("text").blur(); this.making = null; this.asked = false; this.say("");
    $("rem").hidden = false; document.body.classList.add("at-remote"); this.fit(); this.draw(); await this.look();
  },
  close() {
    if (!this.up()) return;
    this.lock(); $("rem").hidden = true; document.body.classList.remove("at-remote"); $("rem-text").blur(); $("remote-go").focus({ preventScroll: true });
  },
  /* It is given back, and the phone asks for its owner again next time. */
  lock(why = "") {
    const s = this.s;
    this.s = ""; send.clear(); keys.clear(); touch.clear();
    if (s) this.tell({ do: "close", s }).catch(() => {});
    if (this.up()) { this.say(why); this.draw(); }
  },
  async tell(what, more = {}) {
    const wait = patience(LOOKING);
    try {
      const got = await call("/api/remote", what, { signal: wait.signal, ...more });
      if (got.status === 401) { this.s = ""; this.close(); look(); throw new Error(401); }
      if (!got.ok) throw new Error(got.status);
      return await got.json();
    } finally { wait.over(); }
  },
  say(text) { $("rem-note").textContent = text; clearTimeout(this.quiet); if (text) this.quiet = setTimeout(() => { $("rem-note").textContent = ""; }, 7000); },

  /* Whether it may now, and what the passkey is to sign, so that a tap can ask for it at once: an iPhone wants that. */
  async look() {
    if (!this.up() || document.hidden || this.busy) return;
    try { const seen = await this.tell({ do: "look" }); if (this.busy) return; this.seen = seen; if (this.lost) { this.lost = false; this.say(""); } } catch { this.lost = true; this.say(LOST); }
    if (this.up()) this.draw();
  },
  draw() {
    const it = this.seen, on = !!this.s, pc = it?.computer || "computer", show = (id, text) => { $(id).hidden = !text; $(id).textContent = text || ""; };
    $("rem-plays").textContent = it?.playing || "";
    $("rem").classList.toggle("on", on); $("rem-lock").hidden = !on; $("rem-shut").hidden = on || !it;
    if (on || !it) return;
    if (it.id && !passkeys()) this.asked = true;  // it was set up in another browser
    const code = it.there && !it.why && !this.making && (!it.may || this.asked);
    $("rem-code").hidden = !code;
    let what = "", why = "", go = "", other = "";
    if (!it.there) [what, why] = ["Only the buttons above", `The mouse and keyboard of this ${pc} can't be worked from here. Use the buttons above.`];
    else if (it.why) [what, why] = ["Not just now", it.why];
    else if (this.making) [what, why, go, other] = ["Now lock it to you", `From now on this ${IT} asks for your face, finger or passcode before it can touch your ${pc}.`, "Set it up", `This ${IT} can't do that`];
    else if (!it.may) [what, why] = [`Use this ${IT} as a remote`, `Say “use my ${IT} as a remote” to Jarvis at your ${pc}. Then type the code he shows there.`];
    else if (this.asked) [what, why, other] = ["Type the code", it.id ? `Say “use my ${IT} as a remote” to Jarvis at your ${pc}. Then type the code he shows there.` : `It's on your ${pc}'s screen now.`, it.id ? "" : "Show a new code"];
    else if (it.id && passkeys()) [what, why, go, other] = ["Is it you?", `Your ${IT} asks for your face, finger or passcode. Then you have the mouse and keyboard.`, "Unlock", "That doesn't work"];
    else [what, why, go] = ["Is it you?", `A code comes up on your ${pc}'s screen. Type it here.`, "Show the code"];
    show("rem-what", what); show("rem-why", why); show("rem-go", go); show("rem-other", other);
  },

  /* One thing at a time, and nothing is looked up meanwhile, as that would ask for another signature. */
  async doing(what) {
    if (this.busy) return;
    this.busy = true; for (const id of ["rem-go", "rem-other"]) $(id).disabled = true; this.say("");
    try { await what(); } catch (e) {
      this.say(e?.name === "NotAllowedError" ? "That was stopped. Try again when you're ready." : e?.name === "AbortError" || e?.name === "TypeError" ? LOST : "I don't know why the remote stopped. I'll wait. Check the computer.");
    } finally { this.busy = false; for (const id of ["rem-go", "rem-other"]) $(id).disabled = false; }
    if (this.up() && !this.s && !this.making) await this.look(); else if (this.up()) this.draw();
  },
  took(got) {
    if (got.note) this.say(got.note);
    if (!got.s) return;
    if (!this.up()) return this.tell({ do: "close", s: got.s }).catch(() => {});  // Back was tapped meanwhile
    this.s = got.s; this.n = 0; this.making = null; this.asked = false; $("rem-digits").value = ""; $("rem-digits").blur();
  },
  async code() {
    const code = $("rem-digits").value.replace(/\D/g, "");
    if (code.length !== 6) return this.say("The code has six digits.");
    await this.doing(async () => {
      const got = await this.tell({ do: "allow", code });
      $("rem-digits").value = "";
      if (got.make) { if (passkeys()) { this.making = got; $("rem-digits").blur(); } else this.took(await this.tell({ do: "without" })); } else this.took(got);
    });
  },
  show() { return this.doing(async () => { const got = await this.tell({ do: "code" }); if (got.ok) this.asked = true; else this.say(got.note || ""); }); },
  go() {
    if (this.making) return this.doing(async () => {
      const { make, who } = this.making;
      const made = await navigator.credentials.create({ publicKey: { challenge: raw(make), rp: { id: location.hostname, name: "Jarvis" }, user: { id: raw(who), name: "Jarvis remote", displayName: "Jarvis remote" },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }], attestation: "none", timeout: 120e3, authenticatorSelection: { authenticatorAttachment: "platform", userVerification: "required", residentKey: "preferred" } } });
      const r = made.response;
      const got = await this.tell({ do: "make", id: web64(made.rawId), client: web64(r.clientDataJSON), auth: web64(r.getAuthenticatorData()), key: web64(r.getPublicKey()) });
      if (!got.s) this.making = null;  // what it had to sign counts once
      this.took(got);
    });
    if (!(this.seen?.id && passkeys())) return this.show();
    return this.doing(async () => {
      const got = await navigator.credentials.get({ publicKey: { challenge: raw(this.seen.sign), rpId: location.hostname, allowCredentials: [{ type: "public-key", id: raw(this.seen.id) }], userVerification: "required", timeout: 120e3 } });
      const r = got.response;
      this.took(await this.tell({ do: "open", client: web64(r.clientDataJSON), auth: web64(r.authenticatorData), sig: web64(r.signature) }));
    });
  },
  other() {
    if (this.making) return this.doing(async () => { this.making = null; this.took(await this.tell({ do: "without" })); });
    if (this.seen?.id) { this.asked = true; return this.draw(); }  // set up anew, with a code from the computer
    return this.show();
  },

  async media(what) {
    if (this.turning) { if (what === "up" || what === "down") this.more = what; return; }
    this.turning = true;
    try {
      const got = await this.tell({ do: "media", what });
      if (got.note) this.say(got.note); else if (got.level != null) this.say(got.muted ? "Muted" : `Volume ${got.level}%`);
    } catch { this.say(LOST); } finally { this.turning = false; }
    const more = this.more; this.more = "";
    if (more) return this.media(more);
    if (what === "next" || what === "previous") setTimeout(() => this.look(), 1500);
  },
  /* An iPhone's keyboard covers the page without making it smaller. */
  fit() {
    const v = window.visualViewport; if (!v || !this.up()) return;
    $("rem").style.height = `${v.height}px`; $("rem").style.top = `${v.offsetTop}px`;
    $("rem").classList.toggle("low", v.height < 480);
  },
};

/* ---------- what goes to the computer ---------- */
/* One request at a time, with all that has been done meanwhile in the next. Nothing is ever sent twice: a click that may have landed isn't made again. */
const send = {
  acts: [], on: false, held: false, beat: 0,
  clear() { this.acts = []; this.held = false; clearInterval(this.beat); this.beat = 0; },
  add(...acts) {
    if (!remote.s) return;
    for (const a of acts) {
      const last = this.acts[this.acts.length - 1];
      if ((a.do === "move" || a.do === "scroll") && last?.do === a.do) { last.x += a.x; last.y += a.y; } else if (a.do === "text" && last?.do === "text" && last.text.length + a.text.length <= LETTERS) last.text += a.text; else this.acts.push({ ...a });
      if (a.do === "down") { this.held = true; this.beat ||= setInterval(() => { if (!this.on) this.flush(true); }, BEAT); }
      if (a.do === "up" || a.do === "click") { this.held = false; clearInterval(this.beat); this.beat = 0; }
    }
    this.flush();
  },
  async flush(even = false) {
    if (this.on || !remote.s || !(this.acts.length || even)) return;
    this.on = true;
    const s = remote.s, acts = this.acts.splice(0, MANY), began = Date.now(), wait = patience(5000);
    for (const a of acts) if ("x" in a) { a.x = Math.round(a.x * 10) / 10; a.y = Math.round(a.y * 10) / 10; }
    try {
      const got = await call("/api/remote", { do: "hands", s, n: ++remote.n, acts }, { signal: wait.signal });
      if (got.status === 401) { remote.close(); look(); return; }
      if (!got.ok) throw new Error(got.status);
      const it = await got.json();
      if (s !== remote.s) return;
      if (!it.on) { remote.lock(it.note || "It's over. Unlock it to go on."); remote.look(); return; }
      if (it.note) { remote.say(it.note); keys.fresh(); } else if (this.lost) remote.say("");
      this.lost = false;
      if (Date.now() - began > SLOW) this.acts = this.acts.filter((a) => ["text", "key", "up"].includes(a.do));
    } catch {
      if (s !== remote.s) return;
      this.acts = [...acts, ...this.acts].some((a) => ["up", "click"].includes(a.do)) ? [{ do: "up" }] : []; this.lost = true; keys.fresh(); remote.say(LOST);
    } finally { wait.over(); this.on = false; }
    if (this.lost && !this.held && !this.acts.length) return;
    if (this.acts.length) this.lost ? setTimeout(() => this.flush(), 700) : this.flush();
  },
};

/* ---------- the trackpad ---------- */
const touch = {
  at: new Map(), most: 0, far: 0, began: 0, drag: false, tapped: 0,  // tapped: the timer of a tap that may still become a double tap or a drag
  clear() { this.at.clear(); this.most = 0; this.drag = false; clearTimeout(this.tapped); this.tapped = 0; this.second = false; },
  down(e) {
    if (e.button > 0) return;
    e.preventDefault(); if (document.activeElement === $("rem-text")) keys.fresh();  // the next word goes somewhere else
    try { $("rem-pad").setPointerCapture(e.pointerId); } catch { /* it has gone already */ }
    if (!this.at.size) {
      this.most = this.far = 0; this.began = e.timeStamp;
      this.second = !!this.tapped; clearTimeout(this.tapped); this.tapped = 0;
    }
    this.at.set(e.pointerId, { x: e.clientX, y: e.clientY, t: e.timeStamp }); this.most = Math.max(this.most, this.at.size);
    $("rem-hint").hidden = true;
  },
  move(e) {
    const was = this.at.get(e.pointerId); if (!was) return;
    const x = e.clientX - was.x, y = e.clientY - was.y, ms = Math.max(4, e.timeStamp - was.t);
    if (!x && !y) return;
    this.at.set(e.pointerId, { x: e.clientX, y: e.clientY, t: e.timeStamp }); this.far += Math.hypot(x, y);
    if (this.far < STILL && e.timeStamp - this.began < TAP) return;  // it may be a tap
    if (this.at.size === 1 && this.most === 1) {
      if (this.second && !this.drag) { this.drag = true; send.add({ do: "down", which: "left" }); }
      const k = 1.3 + Math.min(2.7, Math.hypot(x, y) / ms * 1.7);  // the faster, the further
      send.add({ do: "move", x: x * k, y: y * k });
    } else if (this.at.size > 1) send.add({ do: "scroll", x: x * 1.4 / this.at.size, y: y * 1.4 / this.at.size });
  },
  end(e) {
    if (!this.at.delete(e.pointerId) || this.at.size) return;
    const tap = e.type === "pointerup" && this.far < STILL && e.timeStamp - this.began < TAP, second = this.second;
    this.second = false;
    if (this.drag) { this.drag = false; return send.add({ do: "up" }); }
    const click = { do: "click", which: "left" };
    if (second) return send.add(click, ...(tap && this.most === 1 ? [click] : []));  // the first one waited for this
    if (!tap) return;
    if (this.most === 2) return send.add({ do: "click", which: "right" });
    if (this.most === 1) this.tapped = setTimeout(() => { this.tapped = 0; send.add(click); }, AGAIN);
  },
};

/* ---------- the keyboard ---------- */
const ROW = [["esc", "Esc"], ["left", "←", "Left"], ["right", "→", "Right"], ["up", "↑", "Up"], ["down", "↓", "Down"], ["tab", "Tab"], ["win", "Start"], ["ctrl", "Ctrl"], ["alt", "Alt"], ["shift", "Shift"], ["backspace", "⌫", "Backspace"], ["delete", "Del", "Delete"], ["enter", "Enter"], ["f11", "F11"]];
const HELD = ["ctrl", "alt", "shift"], OVER = ["left", "right", "up", "down", "backspace", "delete"];  // OVER: again and again while held
const NAMES = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down", Escape: "esc", Tab: "tab", Enter: "enter", Backspace: "backspace", Delete: "delete", Home: "home", End: "end", PageUp: "pageup", PageDown: "pagedown" };
const letters = (s) => [...s];
const keys = {
  was: "", mods: new Set(), joining: false,
  clear() { this.mods.clear(); this.fresh(); this.draw(); },
  fresh() { this.was = $("rem-text").value = ""; },  // what is before the cursor there isn't known any more
  draw() {
    const mac = !!remote.seen?.mac;
    for (const b of $("rem-keys").children) { b.setAttribute("aria-pressed", this.mods.has(b.dataset.key)); if (!HELD.includes(b.dataset.key)) b.removeAttribute("aria-pressed"); }
    if (mac !== this.mac) { this.mac = mac; for (const [key, name] of mac ? [["ctrl", "Cmd"], ["alt", "Option"], ["win", "Spotlight"]] : [["ctrl", "Ctrl"], ["alt", "Alt"], ["win", "Start"]]) $("rem-keys").querySelector(`[data-key="${key}"]`).textContent = name; }
  },
  press(key, mods = [...this.mods]) {
    if (HELD.includes(key)) { this.mods.delete(key) || this.mods.add(key); return this.draw(); }
    if (key === "backspace" && !mods.length && this.was) { const left = letters(this.was).slice(0, -1).join(""); this.was = $("rem-text").value = left; } else this.fresh();
    send.add({ do: "key", key, mods }); if (this.mods.size) { this.mods.clear(); this.draw(); }
  },
  /* What the field says now against what was sent: the phone's own corrections and what it takes down by ear change words that have gone already. */
  typed() {
    if (this.joining) return;
    const field = $("rem-text"), a = letters(this.was), b = letters(field.value); let same = 0;
    while (same < a.length && same < b.length && a[same] === b[same]) same++;
    const more = b.slice(same).join(""), one = b.length === a.length + 1 && same === a.length ? more.toLowerCase() : "";
    if (this.mods.size && /^[a-z0-9]$/.test(one)) return this.press(one);
    if (this.mods.size) { this.mods.clear(); this.draw(); }
    this.was = field.value;
    send.add(...Array(a.length - same).fill({ do: "key", key: "backspace", mods: [] }), ...(more.match(new RegExp(`[^]{1,${LETTERS}}`, "gu")) || []).map((text) => ({ do: "text", text })));
    if (b.length > 300 && /\s$/.test(field.value)) this.fresh();
  },
  key(e) {
    if (e.isComposing || this.joining) return;
    const mods = [...new Set([...this.mods, ...(e.ctrlKey || e.metaKey ? ["ctrl"] : []), ...(e.altKey ? ["alt"] : []), ...(e.shiftKey ? ["shift"] : [])])], key = NAMES[e.key], letter = e.key.length === 1 && /^[a-z0-9]$/i.test(e.key);
    const field = document.activeElement === $("rem-text");
    if (key === "backspace" && !mods.length && field && $("rem-text").value) return;  // the field takes it, and typed() sees that
    if (key) { e.preventDefault(); return this.press(key, mods); }
    if (letter && (e.ctrlKey || e.metaKey)) { e.preventDefault(); return this.press(e.key.toLowerCase(), mods); }
    if (e.key.length === 1 && !field) $("rem-text").focus();
  },
};
$("rem-keys").innerHTML = ROW.map(([key, name, said]) => `<button type="button" data-key="${key}"${said ? ` aria-label="${said}"` : ""}>${name}</button>`).join("");

/* ---------- its buttons ---------- */
$("remote-go").addEventListener("click", () => remote.open());
$("rem-close").addEventListener("click", () => remote.close());
$("rem-lock").addEventListener("click", () => { remote.lock(); remote.look(); });
$("rem-go").addEventListener("click", () => remote.go());
$("rem-other").addEventListener("click", () => remote.other());
$("rem-code").addEventListener("submit", (e) => { e.preventDefault(); remote.code(); });
{
  const pad = $("rem-pad");
  pad.addEventListener("pointerdown", (e) => touch.down(e)); pad.addEventListener("pointermove", (e) => touch.move(e));
  for (const over of ["pointerup", "pointercancel"]) pad.addEventListener(over, (e) => touch.end(e));
  for (const t of ["touchstart", "touchmove"]) pad.addEventListener(t, (e) => e.preventDefault(), { passive: false });
  pad.addEventListener("contextmenu", (e) => e.preventDefault());

  /* A press, and again while it is held. A key from a keyboard, or VoiceOver, comes as a click with nothing pressed. */
  const pressed = (box, name, down, up = () => {}) => {
    for (const b of box.querySelectorAll("button")) {
      b.addEventListener("pointerdown", (e) => { if (e.button > 0) return; e.preventDefault(); b.setPointerCapture(e.pointerId); b.classList.add("down"); down(b.dataset[name]); });
      for (const over of ["pointerup", "pointercancel"]) b.addEventListener(over, () => { if (b.classList.contains("down")) { b.classList.remove("down"); up(b.dataset[name], over === "pointerup"); } });
      b.addEventListener("click", (e) => { if (!e.detail && !e.pointerType) { down(b.dataset[name]); up(b.dataset[name], true); } });
      b.addEventListener("contextmenu", (e) => e.preventDefault());
    }
  };
  let again = 0; const over = () => { clearTimeout(again); again = 0; }, repeat = (what, first = 420, next = 90) => { over(); again = setTimeout(function go() { what(); again = setTimeout(go, next); }, first); };
  pressed($("rem-media"), "media", (what) => { remote.media(what); if (what === "up" || what === "down") repeat(() => remote.media(what), 420, 160); }, over);
  let many = false;  // the row can be slid sideways, so a key counts when it is let go of, or is held
  pressed($("rem-keys"), "key", (key) => { many = false; if (OVER.includes(key)) repeat(() => { many = true; if (remote.s) keys.press(key); }); }, (key, done) => { over(); if (done && !many) keys.press(key); });
  pressed($("rem-click"), "click", (which) => { keys.fresh(); send.add({ do: "down", which }); }, () => send.add({ do: "up" }));
  document.addEventListener("visibilitychange", () => { over(); if (document.hidden) { touch.clear(); send.clear(); if (remote.s) remote.tell({ do: "away", s: remote.s }, { keepalive: true }).catch(() => {}); } else remote.look(); });
}
$("rem-text").addEventListener("input", () => keys.typed());
$("rem-text").addEventListener("compositionstart", () => { keys.joining = true; });
$("rem-text").addEventListener("compositionend", () => { keys.joining = false; keys.typed(); });
$("rem-text").addEventListener("focus", () => $("rem").classList.add("types")); $("rem-text").addEventListener("blur", () => $("rem").classList.remove("types"));
for (const what of ["resize", "scroll"]) window.visualViewport?.addEventListener(what, () => remote.fit());
setInterval(() => { if (remote.up() && !remote.making) remote.look(); }, 8000);
/* Before the page's own keys, which would type to him. */
document.addEventListener("keydown", (e) => {
  if (!remote.up()) return;
  e.stopImmediatePropagation();
  if (remote.s) { if (!(["Enter", " "].includes(e.key) && document.activeElement?.matches("#rem button"))) keys.key(e); } else if (e.key === "Escape") remote.close();
}, true);
