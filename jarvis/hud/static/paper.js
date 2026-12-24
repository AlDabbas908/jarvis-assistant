"use strict";
/* The user's newspaper (jarvis/paper.py). It spins in the way they do in old films, and lies open over everything until it is
   folded away. The page comes whole from Python and is shown in a frame that can't reach this one. */

const paper = { id: null, box: null, folded: null };  // folded: the one just closed by hand, which Python may not know yet
function setPaper(id) {
  id = id && id !== paper.folded ? id : null;
  if (id === paper.id) return;
  paper.id = id;
  document.body.classList.toggle("reading-paper", !!id);
  const old = paper.box; paper.box = null;
  if (old) { old.classList.add("out"); setTimeout(() => old.remove(), id || still.matches ? 0 : 320); }
  if (!id) return;
  const box = document.createElement("section"), page = document.createElement("iframe"), nav = document.createElement("nav");
  box.id = "paper"; box.setAttribute("aria-label", "Your newspaper");
  page.title = "Your newspaper"; page.setAttribute("sandbox", "allow-scripts allow-popups allow-popups-to-escape-sandbox");
  for (const [name, does] of [["Print it", () => say("Print my paper")], ["Fold it away", foldPaper]]) {
    const b = document.createElement("button"); b.type = "button"; b.textContent = name; b.addEventListener("click", does); nav.append(b);
  }
  page.addEventListener("load", () => box.classList.add("in"), { once: true });
  page.src = `/paper?${id}`;
  box.append(page, nav); document.body.append(box); paper.box = box;
}
function foldPaper() {
  if (!paper.id) return;
  paper.folded = paper.id; setPaper(null);
  post("/api/paper", {}).catch(() => linked(false));
}
addEventListener("keydown", (e) => { if (e.key === "Escape" && paper.id) { e.stopImmediatePropagation(); foldPaper(); } }, true);
addEventListener("message", (e) => { if (e.data === "fold" && e.source === paper.box?.querySelector("iframe").contentWindow) foldPaper(); });  // Esc, with the page in use
