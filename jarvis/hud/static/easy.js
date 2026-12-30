"use strict";
/* Easier to see and use (jarvis/hud/easy.py): captions of what he says, larger text, stronger contrast, less movement, and
   everything within reach of the keyboard. Nothing looks different until it is asked for, or the computer itself is set to it.

   Text size and movement are changed in the stylesheets themselves, so whatever else is on the page follows by itself: any
   `font-size` in px or by the window's size, and any `@media (prefers-reduced-motion: reduce)`. Scripts ask `still.matches`.

   For other pages of his: Easy.set({ text_size: 150 }), and Easy.trap(el) for one that covers the window. */
window.Easy = (() => {
  const root = document.documentElement;
  const calmer = matchMedia("(prefers-reduced-motion: reduce)"), sharper = matchMedia("(prefers-contrast: more)"), forced = matchMedia("(forced-colors: active)");
  const now = { captions: false, text_size: 100, contrast: "auto", movement: "auto" };
  const LARGE = 56;  // px. What is as big as this already is big enough

  /* ---------------- how it looks ---------------- */
  const was = new Map();  // a rule of a stylesheet -> what it said before
  function* rules(list) {
    for (const r of list) {
      if (r.type === CSSRule.KEYFRAMES_RULE) continue;
      yield r;
      if (r.cssRules) yield* rules(r.cssRules);
    }
  }
  function dress() {
    const k = now.text_size / 100;
    if (k === 1 && now.movement === "auto" && !was.size) return;  // as everyone has it: nothing is touched
    for (const sheet of document.styleSheets) {
      let all;
      try { all = sheet.cssRules; } catch { continue; }
      for (const r of rules(all)) {
        if (r.media) {
          const said = was.get(r) || r.media.mediaText;
          if (!said.includes("prefers-reduced-motion")) continue;
          was.set(r, said);
          const calm = !said.includes("no-preference");
          r.media.mediaText = now.movement === "auto" ? said : (now.movement === "less") === calm ? "all" : "not all";
        } else if (r.style) {
          const said = was.get(r) || r.style.fontSize;
          if (!/\d(px|vw|vh|vmin|vmax)/.test(said) || said.includes("--u")) continue;  // --u: a film, which fits its words to the window
          was.set(r, said);
          r.style.setProperty("font-size", k === 1 ? said : `min(calc((${said}) * ${k}), max(${said}, ${LARGE}px))`, r.style.getPropertyPriority("font-size"));
        }
      }
    }
  }
  function wear(ev) {
    for (const key in now) if (key in ev) now[key] = ev[key];
    root.dataset.text = now.text_size;
    root.classList.toggle("contrast", now.contrast === "more" || now.contrast === "auto" && (sharper.matches || forced.matches));
    root.classList.toggle("captioned", now.captions);
    dress(); strip();
    if (typeof threads === "function") threads();  // the panels stand elsewhere now
    if (ev.keys) list();
  }
  for (const m of [sharper, forced]) m.addEventListener("change", () => wear({}));
  function set(more) {
    wear(more);
    if (!DEMO) post("/api/easy", more).then((r) => { if (!r.ok) linked(false); }).catch(() => linked(false));
  }

  /* ---------------- his words, written along the bottom as he says them ---------------- */
  let gone = 0;
  const strip = () => { $("said").hidden = !now.captions || !!WALL || hud.muted.voice; };  // muted, the answer itself is all there is, and it is on the screen in full
  function told(ev) {
    if (ev.event === "caption") {
      clearTimeout(gone);
      $("said-who").textContent = Council.who ? named(Council.who) : core.host === "jarvis" ? "" : here();
      $("said-text").textContent = ev.text;
    }
    if (ev.event === "voice" && !ev.on) { clearTimeout(gone); gone = setTimeout(() => { $("said-who").textContent = $("said-text").textContent = ""; }, 3000); }
    if (ev.event === "mute") strip();
    // For a screen reader: the whole answer, once. Not while he says it himself, or two would talk at the same time.
    if (ev.event === "reply" && hud.muted.voice) $("tell").textContent = ev.text;
    if (ev.event === "error") $("tell").textContent = ev.message;
  }

  /* ---------------- the keyboard ---------------- */
  const REACH = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), iframe, [tabindex="0"]';
  const seen = (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden" && !el.closest("[inert]");
  const reach = (box) => [...box.querySelectorAll(REACH)].filter(seen);
  const typing = (el) => !!el.closest?.("input, textarea, select, [contenteditable], iframe");
  const mark = (el) => el.tagName + (Object.keys(el.dataset).length ? JSON.stringify(el.dataset) : el.getAttribute("aria-label") || el.textContent);
  const byKeys = (el) => el && el !== document.body && el.matches(":focus-visible");

  /* Draw `box` afresh, and leave whoever is there with the keyboard where they were. If that button is gone they get the panel
     around it, never the button that took its place: Enter may still be down. */
  function keep(box, draw) {
    const at = document.activeElement;
    if (!box.contains(at) || !byKeys(at)) return draw();
    const same = mark(at);
    draw();
    if (at.isConnected && box.contains(at) || box.contains(document.activeElement)) return;
    (reach(box).find((el) => mark(el) === same) || box.closest(".panel") || $("ask-input")).focus({ preventScroll: true });
  }

  /* The parts of the screen, in the order F6 goes through them: what he is showing first, as that is what is new. */
  function parts() {
    const all = [$("ask"), $("leaving"), $("party-question"), ...document.querySelectorAll(".stage .panel, .wall .tile"), $("quick"), $("today"), document.querySelector(".self"), $("helpers"), document.querySelector(".top"), $("shelf")];
    return all.filter((el) => el && seen(el) && (el.matches(".panel") || reach(el).length));
  }
  function part(step) {
    const all = parts(), at = all.findIndex((el) => el.contains(document.activeElement));
    const to = all[at < 0 ? (step > 0 ? 0 : all.length - 1) : (at + step + all.length) % all.length];
    if (to) (to.matches(".panel") ? to : reach(to)[0]).focus();
  }
  /* What a panel of his can be scrolled by: the one the keyboard is in, or the main one. */
  const body = () => (document.activeElement.closest?.(".panel") || document.querySelector(".panel.main"))?.querySelector(".body");
  const TURN = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down", "+": "bigger", "=": "bigger", "-": "smaller", Home: "corner" };
  const round = (el) => solid.up() && (el === $("core-spot") ? solid.globe() : el.matches(".solid-hold") || el.matches('.panel[data-panel="card"]'));

  function key(e) {
    const el = document.activeElement || document.body, empty = el === $("ask-input") && !el.value;
    if (e.key === "Tab" || e.key === "F6") root.classList.add("keys");
    if (e.defaultPrevented || e.isComposing || document.querySelector("dialog[open]")) return;
    const done = (does) => { e.preventDefault(); does(); };
    const plain = !e.ctrlKey && !e.metaKey && !e.altKey;
    if (e.key === "F6" && plain) return done(() => part(e.shiftKey ? -1 : 1));
    if (e.key === "F1" && plain || e.key === "?" && plain && (empty || !typing(el))) return done(list);
    if (e.altKey && !e.ctrlKey && !e.metaKey && (e.key === "ArrowLeft" || e.key === "ArrowRight") && (empty || !typing(el)) && hud.stage.card_count > 1) return done(() => card("turn", e.key === "ArrowLeft" ? -1 : 1));
    if (!plain) return;
    if (TURN[e.key] && round(el)) return done(() => solid.told(TURN[e.key]));
    if (el.matches(".plot") && (e.key === "ArrowLeft" || e.key === "ArrowRight")) return done(() => point(el, e.key === "ArrowLeft" ? -1 : 1));
    const pages = { PageUp: -0.85, PageDown: 0.85 }[e.key], lines = el.matches(".panel") ? { ArrowUp: -60, ArrowDown: 60 }[e.key] : 0;
    if ((pages && (empty || !typing(el)) || lines) && body()) return done(() => body().scrollBy({ top: lines || pages * body().clientHeight, behavior: still.matches ? "auto" : "smooth" }));
  }
  function point(plot, step) {  // along a chart, one figure at a time
    const all = [...plot.querySelectorAll(".hit")], at = all.findIndex((h) => h.classList.contains("at"));
    all.forEach((h) => h.classList.remove("at"));
    all[Math.max(0, Math.min(all.length - 1, at < 0 ? (step > 0 ? 0 : all.length - 1) : at + step))].classList.add("at");
  }

  /* What can be done with the keys, opened by "?" and by asking him. */
  const LIST = [["Any letter", "Start typing a request. Enter sends it"], ["Up, Down", "In the request box: what you asked before"], ["Esc", "Stop me, or close what you're in"], ["Tab", "The next button. Enter presses it"],
    ["F6", "The next part of the screen. Shift+F6 goes back"], ["Page Up, Page Down", "Scroll what I'm showing"], [`${MACS() ? "Option" : "Alt"} + Left, Right`, "The card before, or the next"], ["Arrows, + and \u2212", "Turn and zoom something in 3D, once you're on it"], ["?", "This list"]];
  function MACS() { return navigator.platform.startsWith("Mac"); }
  function list() {
    const box = $("keys");
    if (box.open) return;
    box.querySelector("dl").innerHTML = LIST.map(([k, does]) => `<div><dt>${k.split(/(, | \+ )/).map((s, i) => i % 2 || s === "Any letter" ? s : `<kbd>${s}</kbd>`).join("")}</dt><dd>${does}</dd></div>`).join("");
    box.showModal();
  }

  /* A page of his own over all the rest: Tab stays in it, and closing it (what this returns) puts the keyboard back where it was. */
  function trap(el) {
    const from = document.activeElement, shut = [...document.body.children].filter((x) => x !== el && !x.inert && !["SCRIPT", "DIALOG"].includes(x.tagName) && x.id !== "said" && x.id !== "tell");
    for (const x of shut) x.inert = true;
    if (!el.contains(document.activeElement)) (reach(el)[0] || el).focus({ preventScroll: true });
    return () => { for (const x of shut) x.inert = false; if (from?.isConnected && from !== document.body) from.focus({ preventScroll: true }); };
  }
  /* While a film, the sunrise or his end has the window, what is under it can't be reached by Tab either.
     Once he is off, all there is of it is his power button (power.js). */
  function covered() {
    const c = document.body.classList, whole = ["filming", "dying", "dead"].some((x) => c.contains(x)), most = whole || c.contains("waking") || c.contains("reading-paper");
    for (const [el, on] of [[document.querySelector(".top"), most], [$("scene"), most && !c.contains("off")], [document.querySelector(".foot"), whole]]) if (el.wrapped !== on) el.inert = el.wrapped = on;
  }

  /* What the request box suggests. With no microphone it is the only way to answer him, so it says how. */
  function suggest() {
    const s = hud.stage, t = s.task, c = s.panels.includes("card") && s.card;
    const text = document.body.classList.contains("waking") ? "Type “good morning” or “five more minutes”" : t && t.state === "waiting" ? `Type “${t.yes || "yes"}” or “no”`
      : c && c.kind === "chess" && c.yours ? "Type your move, like “knight f3”" : "Type a request";
    if ($("ask-input").placeholder !== text) $("ask-input").placeholder = text;
  }
  /* There is no microphone to talk to: the box stays in sight, ready to be typed in. */
  function typed(on) {
    root.classList.toggle("typed", on && !WALL);
    if (on && !WALL && document.activeElement === document.body) $("ask-input").focus();
  }

  addEventListener("keydown", key);
  addEventListener("pointerdown", () => root.classList.remove("keys"), { passive: true });
  addEventListener("DOMContentLoaded", () => {
    $("keys-open").addEventListener("click", list);
    $("keys").addEventListener("click", (e) => { if (e.target === $("keys") || e.target.closest("button")) $("keys").close(); });
    new MutationObserver(() => { covered(); suggest(); }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
    wear({}); covered();
  });
  return { now, set, wear, told, keep, trap, suggest, typed, byKeys, list,
    onMotionChange(listener) { calmer.addEventListener("change", listener); },
    get still() { return now.movement === "less" || now.movement === "auto" && calmer.matches; } };
})();
/* Whether he, and everything else, keeps still. */
const still = { get matches() { return Easy.still; } };
