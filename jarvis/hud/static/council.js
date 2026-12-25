"use strict";
/* The council (jarvis/council.py): Jarvis, Friday and Ultron around a ring, and whoever speaks comes to the front, larger and
   brighter, in the colour of the page. For the verdict the ring draws in and the other two light up as well. core.js draws them. */
const Council = (() => {
  const SEATS = ["jarvis", "friday", "ultron"], THIRD = Math.PI * 2 / 3, REACH = 2.9;
  const now = { who: null, verdict: false, up: 0, turn: 0, near: 0, warm: { jarvis: 0, friday: 0, ultron: 0 } };
  const seat = (who) => SEATS.indexOf(who) * THIRD;
  const mix = (a, b, k) => a + (b - a) * k;

  /* ev: {who, verdict}, who is null once it is over */
  function told(ev) {
    const who = SEATS.includes(ev.who) ? ev.who : null, fresh = who && !now.who && !now.up;
    now.who = who; now.verdict = !!(who && ev.verdict);
    if (fresh) now.turn = -seat(who);  // whoever opens is in front already
    document.body.dataset.character = who || core.host;
    document.body.classList.toggle("council", !!who);
  }
  /* Where each of them is, or null while there is no council. ready: whether there is room for one. ease: as in core.js */
  function pose(dt, ease, ready) {
    const go = now.who && ready, speed = still.matches ? 1 : dt / (go ? 1.3 : 0.9);
    now.up = Math.min(1, Math.max(0, now.up + (go ? speed : -speed)));
    if (!now.up) return null;
    if (now.who) {
      const to = -seat(now.who), far = Math.atan2(Math.sin(to - now.turn), Math.cos(to - now.turn));
      now.turn = ease(now.turn, now.turn + far, 3.2);
    }
    now.near = ease(now.near, now.verdict ? 1 : 0, 2.4);
    for (const who of SEATS) now.warm[who] = ease(now.warm[who], now.who === who ? 1 : now.verdict ? 0.55 : 0, 4);
    const k = now.up * now.up * (3 - 2 * now.up), all = {};
    for (const who of SEATS) {
      const a = seat(who) + now.turn, front = (Math.cos(a) + 0.5) / 1.5, home = who === core.host;  // front: 1 for whoever has the floor, 0 for the two behind
      const x = mix(1.62, 1.3, now.near) * Math.sin(a), y = mix(mix(0.62, 0.42, now.near), -0.2, front), size = mix(mix(0.44, 0.52, now.near), 0.9, front), light = mix(0.4, 1, Math.max(front, now.warm[who]));
      all[who] = home ? { x: x * k, y: y * k, size: mix(1, size, k), light: mix(1, light, k) } : { x: x * mix(0.35, 1, k), y: y * k, size: size * mix(0.5, 1, k), light: light * k };
    }
    return { all, k, who: now.who };
  }
  return { told, pose, REACH, get up() { return now.up > 0; }, get who() { return now.who; }, get on() { return !!now.who; } };
})();
