"use strict";
/* While he guards the computer (jarvis/guard.py). Everything of the user's leaves the window, and only he is there: quietly while
   nobody comes, and with a question once somebody does. The PIN is checked by him, never here, and isn't kept on the page. */
const Guard = (() => {
  const box = $("guard"), title = $("guard-title"), how = $("guard-how"), form = box.querySelector("form"), pin = $("guard-pin"), said = $("guard-said"), bar = box.querySelector("i");
  const [go, cancel] = form.querySelectorAll("button");
  let now = null, busy = false;

  function told(g) {
    g = WALL ? null : g || null;
    if (JSON.stringify(g) === JSON.stringify(now)) return;
    const was = now && now.state;
    now = g;
    const state = g ? g.state : "", asks = state === "asking" || state === "locked", types = state === "set" || asks && g.pin;
    document.body.classList.toggle("guarded", asks || state === "watching");
    box.hidden = !g; box.dataset.state = state;
    if (!g) { pin.value = said.textContent = ""; return; }
    title.textContent = { leaving: "I'll watch it once you've gone", watching: "On guard", asking: "Who are you?", locked: "This computer is locked", set: "Choose a guard PIN" }[state];
    how.textContent = state === "asking" ? (g.voice && g.pin ? "Say something so I know your voice, or type the PIN." : g.voice ? "Say something so I know your voice." : g.pin ? "Type the PIN." : "I'm about to lock this computer.")
      : state === "watching" ? "This computer is being guarded." : state === "set" ? "Four to eight digits. It calls me off when I can't hear you." : "";
    how.hidden = !how.textContent;
    form.hidden = !types; cancel.hidden = state !== "set"; go.textContent = state === "set" ? "Save" : "Unlock";
    if (state === was) return;
    pin.value = said.textContent = "";
    bar.style.animation = "none"; void bar.offsetWidth;
    bar.style.animation = state === "asking" ? `guard-left ${g.left}s linear forwards` : "";
    if (types) pin.focus({ preventScroll: true });
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy || !now) return;
    busy = true;
    const typed = pin.value; pin.value = "";
    try {
      const got = DEMO ? { ok: false, said: "That's not it. 2 tries left." } : await (await post("/api/guard", { do: now.state === "set" ? "set" : "try", pin: typed })).json();
      said.textContent = got.ok ? "" : got.said || "I couldn't check that. I'll keep watch. Try the number again.";
    } catch { said.textContent = "I can't be reached. Check that Jarvis is running."; }
    busy = false; pin.focus({ preventScroll: true });
  });
  cancel.addEventListener("click", () => { if (DEMO) told(null); else post("/api/guard", { do: "close" }).catch(() => linked(false)); });
  addEventListener("keydown", (e) => {  // before hud.js, which would put it in the box for requests
    if (!document.body.classList.contains("guarded")) return;
    e.stopImmediatePropagation();
    if (!form.hidden && e.target !== pin && /^[0-9]$/.test(e.key)) pin.focus({ preventScroll: true });
    else if (form.contains(e.target)) return;
    else if (e.key !== "Tab") e.preventDefault();
  }, true);
  return { told };
})();
