"use strict";
/* The house party (jarvis/house_party.py), over party mode: what it is called, and which screens are in. It comes up as the party
   begins and when another screen joins, and leaves the light to itself again. */
const House = (() => {
  const box = $("house"), list = box.querySelector("ul"), SAYS = { on: "in", asked: "waking", no: "not in" }, STAYS = 9000;
  let was = "", timer;

  function told(s) {
    const screens = party.on && s.house || null, now = screens ? JSON.stringify(screens) : "";
    if (now === was) return;
    const joined = new Set(was ? JSON.parse(was).filter((x) => x.state === "on").map((x) => x.name) : []);
    was = now; clearTimeout(timer);
    if (!screens) { box.hidden = true; box.classList.remove("up"); return; }
    list.replaceChildren(...screens.map(({ name, state }) => {
      const li = document.createElement("li"), how = document.createElement("span");
      li.dataset.state = state; li.textContent = name; how.textContent = SAYS[state] || ""; li.append(how);
      li.classList.toggle("new", state === "on" && !joined.has(name));
      return li;
    }));
    box.hidden = false; void box.offsetWidth; box.classList.add("up");
    timer = setTimeout(() => box.classList.remove("up"), STAYS);
  }
  return { told };
})();
