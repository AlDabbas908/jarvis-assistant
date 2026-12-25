"use strict";
/* Two people talking through him (jarvis/between.py). Either side of him is the whole conversation in one of the two languages, so that
   each of them can read along in their own: their words as he heard them, and what the other one said, translated. Nothing of it is kept. */

const two = { on: false, languages: [], turns: [] };
const OWN_NAMES = { en: "English", ar: "العربية", es: "Español", fr: "Français", de: "Deutsch", it: "Italiano", pt: "Português" };
const MOST_TURNS = 5;

function setBetween(b) {
  const on = !!b.on && b.where !== "phone", was = two.on;
  two.on = on; two.languages = on ? b.languages || [] : [];
  if (!on || !was) two.turns = [];
  if (on && b.turn) {
    const last = two.turns.at(-1);  // what was said comes first, and again with its translation
    if (last && !last.text && last.from === b.turn.from && last.said === b.turn.said) two.turns.pop();
    two.turns = [...two.turns, b.turn].slice(-MOST_TURNS);
  }
  if (on !== was) { document.body.classList.toggle("interpreting", on); setState(hud.state); renderMic(); }
  drawBetween();
}
function drawBetween() {
  $("between").hidden = !two.on;
  if (!two.on) return $("between").replaceChildren();
  if ($("between").children.length !== two.languages.length) $("between").replaceChildren(...two.languages.map(() => {
    const side = document.createElement("section");
    side.append(document.createElement("h2"), document.createElement("ol"));
    side.lastChild.setAttribute("role", "log");
    return side;
  }));
  two.languages.forEach(({ code, name }, i) => {
    const side = $("between").children[i];
    side.lang = code; side.dir = code === "ar" ? "rtl" : "ltr";
    side.firstChild.textContent = OWN_NAMES[code] || name;
    side.lastChild.replaceChildren(...two.turns.map((t) => {
      const li = document.createElement("li"), own = t.from === code;
      const text = own ? t.said : t.failed ? "" : t.text;
      li.className = own ? "own" : "theirs"; li.textContent = text || (own || t.failed || t.nothing ? "" : "…");
      if (!own && !text && !t.failed && !t.nothing) li.classList.add("coming");
      if (own && t.failed) { const p = document.createElement("p"); p.textContent = t.text; li.append(p); }
      return li;
    }).filter((li) => li.textContent));
  });
}
const interpreting = () => two.on && !["error", "offline", "booting"].includes(hud.state);
