"use strict";
/* The house party (jarvis/house_party.py) on this page: slow light in four colours behind him, and the screen stays on. It neither
   blinks nor follows the music, which a phone can't hear. With less movement it stands still. phone.js asks for news
   all the time (follow), and hears of it that way. */
const House = {
  id: 0, on: false,
  told(p) {
    if (!p || p.id === this.id) return;
    const was = this.on;
    Object.assign(this, { id: p.id, on: p.on });
    if (was === p.on) return;
    document.body.classList.toggle("house", p.on);
    document.getElementById("house").hidden = document.getElementById("house-end").hidden = !p.on;
    awake.party = p.on; awake.keep();
    if (p.on) day.show(false);
    if (now.state === "ready") show("ready");
  },
};
document.getElementById("house-end").addEventListener("click", () => { wakeAudio(); if (ears.on) ears.stop(false); ask({ text: "End the house party" }, "typed"); });
