"use strict";
/* His own window (jarvis/hud/window.py): the buttons to leave full screen and to minimise, as full screen has no title bar, and word to
   Python of how the window is. On a Mac the window is an app of his own, which gets its orders from here (jarvis/mac/app/Jarvis.swift). */

const OwnWindow = {
  can: false, full: false,
  app: window.webkit?.messageHandlers?.jarvis,
  other: new URLSearchParams(location.search).has("wallpaper"),  // this page isn't in his window
  fills: matchMedia("(display-mode: fullscreen)"),

  /* He is there, or there again. */
  here() {
    if (this.other) return;
    this.app ? this.app.postMessage("here") : this.say({ full: this.fills.matches, ...(document.hidden ? {} : { seen: true }) });
  },
  told(ev) {
    if (this.other) return;
    if (ev.do && this.app) this.app.postMessage(ev.do);
    if ("can" in ev) this.can = ev.can;
    if ("full" in ev) this.full = ev.full;
    $("frame").hidden = !this.can;
    $("frame").dataset.full = this.full;
    const does = this.full ? "Leave full screen" : "Full screen";
    $("frame-text").textContent = does; $("frame-full").title = does; $("frame-full").setAttribute("aria-label", does);  // a narrow window shows only the picture
  },
  say(what) { return post("/api/window", what).catch(() => {}); },
  /* Esc leaves full screen once there is nothing else for it to stop. */
  escape() {
    if (!this.can || !this.full || document.querySelector("dialog[open]")) return;
    if (document.activeElement === $("ask-input") && $("ask-input").value) return;
    this.say({ do: "leave" });
  },
};
addEventListener("DOMContentLoaded", () => {
  $("frame-full").addEventListener("click", (e) => { OwnWindow.say({ do: OwnWindow.full ? "leave" : "full" }); e.currentTarget.blur(); });
  $("frame-away").addEventListener("click", (e) => { OwnWindow.say({ do: "minimise" }); e.currentTarget.blur(); });
});
if (!OwnWindow.other && !OwnWindow.app && !new URLSearchParams(location.search).has("demo")) {
  OwnWindow.fills.addEventListener("change", (e) => OwnWindow.say({ full: e.matches }));  // F11 is the browser's own
  document.addEventListener("visibilitychange", () => { if (!document.hidden) OwnWindow.say({ seen: true }); });
}
