"use strict";
/* The power button. Once he has been shut down and his end is over (core.js, die), it stands under what is left of him. Pressed, its light runs
   up into him and he is turned over like an engine: each surge pulls his pieces together, and lets them slip, while the rings round him fill.
   That goes on for as long as he takes to start. The moment he answers he takes it from there himself (core.js, enter).
   jarvis/off.py is what hears it, and says when there is a button at all: only after a goodbye. */

const Power = {
  off: false, at: 0, surges: 0, next: 0, hum: null, slow: 0,

  told(ev) {
    if (WALL) return;
    if (ev.on) return this.begin();
    this.end();
    this.off = true;
    if (hud.state !== "offline") {  // the page was loaded while he was off: there was no end to see, only what it left
      setState("offline");
      Object.assign(core, { exit: 0, fell: performance.now() - 2e4 }); document.body.classList.add("dying", "dead");
    }
    this.show();
  },
  /* The button waits for his end to be over. */
  show() {
    clearTimeout(this.waiting);
    if (!this.off || core.charge) return;
    if (!document.body.classList.contains("dead")) { this.waiting = setTimeout(() => this.show(), 150); return; }
    this.aside(true);
    document.body.classList.add("off");
    $("core-hint").textContent = "";
    $("power").disabled = false;
    setTimeout(() => $("power").focus({ preventScroll: true }));  // Easy.covered lets the keyboard in first
  },
  lower(by) { for (const id of ["core-state", "core-hint"]) $(id).style.translate = by ? `0 ${by}px` : ""; },
  aside(on) { for (const el of document.querySelectorAll(".home")) el.inert = on; },  // out of sight, so the keyboard passes them by

  async press() {
    if (!this.off || core.charge) return;
    this.begin();
    if (DEMO) return void setTimeout(() => { enter(!leftNothing()); SCENES.idle(); }, 6000);
    try { if (!(await post("/api/power", {})).ok) throw new Error("not heard"); } catch { this.failed(); }
  },
  failed() {
    this.end(); this.off = true; this.show();
    $("core-hint").textContent = `That didn't reach ${hud.name}. Try his icon instead.`;
  },
  begin() {
    if (core.charge || !core.fell && paint) return;
    const b = $("power").getBoundingClientRect(), now = performance.now(), quiet = calm();
    clearTimeout(core.leaving); document.body.classList.add("dying", "dead", "off", "powering");
    $("power").disabled = true; this.aside(true);
    $("core-state").textContent = "Powering on"; $("core-hint").textContent = "";
    this.slow = setTimeout(() => { $("core-hint").textContent = "This is taking a while. If nothing happens, try his icon."; }, 90000);
    this.lower(Math.max(0, core.y + 1.55 * core.r + 12 - $("core-state").getBoundingClientRect().top));  // clear of the rings
    core.charge = { at: now + (quiet ? 0 : 650), pose: null }; this.surges = 0; this.next = core.charge.at;
    if (quiet) return;
    this.sound();
    const spark = document.createElement("i"), x = b.left + b.width / 2, y = b.top + b.height / 2;
    spark.className = "power-spark"; spark.setAttribute("aria-hidden", "true"); Object.assign(spark.style, { left: `${x}px`, top: `${y}px` });
    document.body.append(spark);
    spark.animate([{ transform: "translate(0, 0) scale(.6)", opacity: 0 }, { transform: "translate(0, 0) scale(1.5)", opacity: 1, offset: 0.3 }, { transform: `translate(${core.x - x}px, ${core.y - y}px) scale(1, 2.4)`, opacity: 1 }],
      { duration: 650, easing: "cubic-bezier(.6, 0, .8, .4)" }).onfinish = () => { spark.remove(); if (core.charge) flash("streak"); };
  },
  /* He is back, or it came to nothing. */
  end() {
    clearTimeout(this.waiting); clearTimeout(this.slow);
    if (this.hum) { hush(); this.hum = null; }
    if (this.off || core.charge) this.aside(false);
    this.off = false; core.charge = null; this.lower(0);
    document.body.classList.remove("off", "powering");
  },

  /* What the hologram does meanwhile, in the terms of core.js (fall, entrance), which it is drawn by. */
  pose(now) {
    const s = Math.max(0, (now - core.charge.at) / 1000), far = 1 - Math.exp(-s / 8), rest = still.matches;
    if (!rest && now >= this.next) {
      this.surges++; this.surged = this.next; this.next = now + 1000 * Math.max(0.75, 1.7 - 0.12 * this.surges);  // closer and closer together
      this.surge();
    }
    const ago = rest || !this.surges ? 9 : (now - this.surged) / 1000, pull = ago < 0.16 ? ramp(ago, 0, 0.16) : Math.exp(-(ago - 0.16) * 3.4);
    this.rings(now, s ? 0.94 * (1 - Math.exp(-(s + 0.6) / 7)) : 0, pull);
    const base = { reach: 4.2, shift: 0, fight: 0, sway: 0 };
    if (leftNothing()) return core.charge.pose = { ...base, torn: 0, wreck: 0, after: 0, pain: 1, seize: 0, entry: [1, 0.012 * pull, (0.1 + 0.4 * far) * ramp(s, 0, 0.3) + 0.5 * pull, 0.95] };
    return core.charge.pose = { ...base, torn: 1.02 - 0.12 * far - (0.16 + 0.24 * far) * pull, wreck: 1 - 0.25 * far - 0.35 * pull, after: Math.max(0, (now - core.fell) / 1000 - 6),
      pain: 0.7 + 0.35 * far + (1.1 + 0.5 * far) * pull, seize: 1 - (2 + 5 * far) * pull, scale: 1 - 0.03 * pull };
  },
  /* The rings round him: sixty marks that light up one by one, and two arcs that close. */
  rings(now, full, pull) {
    const box = $("power-rings");
    if (!box.firstChild) box.innerHTML = Array.from({ length: 60 }, (_, i) => `<path class="tick" d="M0 -${i % 5 ? 95 : 93}V-98" transform="rotate(${i * 6})"/>`).join("") +
      '<circle class="arc" r="89" pathLength="100"/><circle class="arc" r="85.5" pathLength="100"/>';
    const size = core.r * 3.1, t = still.matches ? 0 : now / 1000;
    box.style.transform = `translate(${core.x - size / 2}px, ${core.y - size / 2}px)`; box.style.width = box.style.height = `${size}px`;
    box.style.opacity = 0.75 + 0.25 * pull;
    [...box.children].forEach((el, i) => {
      if (i < 60) return el.classList.toggle("on", i < full * 60);
      el.style.strokeDasharray = `${100 * full * (i === 60 ? 1 : 0.7)} 100`; el.style.transform = `rotate(${(i === 60 ? 26 : -40) * t % 360}deg)`;
    });
  },

  /* Its sound, made here: a switch, then a hum that climbs for as long as it takes, and a push at each surge. */
  sound() {
    if (!hud.sounds || hud.muted.voice) return;
    try {
      const a = audio(), t = a.currentTime, out = a.createGain(); out.gain.value = 0.3; out.connect(a.destination);
      hush(); core.sound = { a, out, loud: 1, until: t + 180 }; this.hum = core.sound;
      this.tone("square", 1900, 700, 0, 0.05, 0.12, 0.1); this.tone("sine", 160, 60, 0.02, 0.25, 0.6, 0.05); this.tone("sine", 240, 1500, 0.1, 0.55, 0.12, 0.8);
      for (const [type, from, to, loud] of [["sine", 41, 82, 0.34], ["triangle", 82, 165, 0.05], ["triangle", 82.6, 247, 0.03]]) {
        const o = a.createOscillator(), g = a.createGain(); o.type = type;
        o.frequency.setValueAtTime(from, t + 0.6); o.frequency.exponentialRampToValueAtTime(to, t + 22);
        g.gain.setValueAtTime(0.0001, t + 0.6); g.gain.linearRampToValueAtTime(loud, t + 5); g.gain.setValueAtTime(loud, t + 30); g.gain.linearRampToValueAtTime(0.0001, t + 60);
        o.connect(g).connect(out); o.start(t + 0.6); o.stop(t + 61);
      }
    } catch { /* no audio device */ }
  },
  surge() {
    if (!this.hum || core.sound !== this.hum || this.surges > 30) return;
    const up = Math.min(1.8, 1 + 0.07 * this.surges);
    this.tone("sine", 60 * up, 150 * up, 0, 0.3, 0.6, 0.5); this.tone("sine", 150 * up, 48, 0.16, 0.6, 0.5, 0.05); this.tone("sawtooth", 700 * up, 90, 0.1, 0.16, 0.05, 0.1);
  },
  tone(type, from, to, start, long, loud, peak) {
    const { a, out } = this.hum, t = a.currentTime + start, o = a.createOscillator(), g = a.createGain(); o.type = type;
    o.frequency.setValueAtTime(from, t); o.frequency.exponentialRampToValueAtTime(to, t + long);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(loud, t + long * peak); g.gain.exponentialRampToValueAtTime(0.0001, t + long);
    o.connect(g).connect(out); o.start(t); o.stop(t + long + 0.05);
  },
};
$("power").addEventListener("click", () => Power.press());
