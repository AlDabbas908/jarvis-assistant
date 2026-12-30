"use strict";
/* The same page as his display, as the desktop's wallpaper (?wallpaper=1, jarvis/hud/wallpaper.py): only him, and what is next today.
   Nothing here makes a sound or can be clicked. He is told when nobody can see him, and draws nothing until they can. */
const Wall = {
  title: `Jarvis wallpaper ${WALL}`, unseen: false, resting: false, gone: 0,
  mac: !!WALL && new URLSearchParams(location.search).has("mac"), timer: 0, frame: 0,

  // Jarvis.app passes data as arguments, never as script. A covered page has no drawing timer or animation frame.
  desktop(picture) {
    if (!this.mac) return;
    this.unseen = !picture;
    const box = $("wall-next");
    box.textContent = picture?.next || "";
    box.hidden = !box.textContent;
    if (picture) {
      hud.state = picture.phase;
      hud.mic.mode = hud.state === "listening" ? "open" : "off";
      hud.stage.colour = picture.colour;
      hud.stage.form = picture.form;
      hud.stage.space = picture.space;
      tint(picture.colour);
      document.body.dataset.colour = picture.colour;
      const movement = picture.still ? "less" : "auto";
      if (Easy.now.movement !== movement) Easy.wear({ movement });
    }
    this.redraw();
  },
  redraw() {
    clearTimeout(this.timer);
    cancelAnimationFrame(this.frame);
    this.timer = this.frame = 0;
    if (!this.unseen && !document.hidden) {
      core.last = 0;  // time asleep isn't time spent thinking
      this.frame = requestAnimationFrame(draw);
    }
  },
  later(gap) {
    this.frame = 0;
    if (still.matches || document.hidden) return;  // one still picture per change
    this.timer = setTimeout(() => {
      this.timer = 0;
      this.frame = requestAnimationFrame(draw);
    }, gap);
  },
  told(ev) {
    if (String(ev.screen) !== WALL) return;
    this.unseen = !ev.draw;
    if (!this.unseen) { if (!DEMO) loadLists(); this.next(); if (this.resting) { this.resting = false; requestAnimationFrame(draw); } }
  },
  get plain() {  // no graphics card to draw him with: then it is the processor's work, and he takes it slowly
    const gl = canvas.getContext("webgl2"), info = gl && gl.getExtension("WEBGL_debug_renderer_info"), plain = !!info && /swiftshader|basic render|llvmpipe|warp/i.test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
    Object.defineProperty(this, "plain", { value: plain });
    return plain;
  },
  only(s) { return { ...s, panels: [], focus: null, card: null, view: null, paper: null, sky: null, guide: null }; },
  state(ev) { if (ev.state === "offline" && ev.goodbye) { ev.goodbye = false; this.leave(); } },  // his end is for his own window
  lost(yes) {  // he may only be restarting, and then he finds this page again
    clearTimeout(this.gone); this.gone = yes ? setTimeout(() => this.leave(), 90000) : 0;
  },
  leave() { document.body.classList.add("leaving-wall"); setTimeout(() => window.close(), 700); },
  next() {
    const now = new Date(), tonight = new Date(now); tonight.setHours(24, 0, 0, 0);
    const [first] = [...(data.lists.events || []).filter((e) => !e.all_day).map((e) => ({ at: new Date(e.start), what: e.title })),
      ...data.lists.timers.map((t) => ({ at: new Date(t.due), what: timerName(t) }))].filter((e) => e.at > now && e.at < tonight).sort((a, b) => a.at - b.at);
    const box = $("wall-next"), html = first ? `<span>Next</span><p><bdi>${esc(first.what)}</bdi>, ${clockTime(first.at)}</p>` : "";
    if (box.shown !== html) { box.innerHTML = box.shown = html; box.hidden = !first; }
  },
};
if (WALL) {
  document.title = Wall.title;
  document.body.classList.add("wallpaper");
  const box = document.createElement("aside");
  box.id = "wall-next"; box.hidden = true; document.body.append(box);
  if (Wall.mac) {
    Wall.unseen = true;
    hud.sounds = false;
    document.body.classList.add("mac-wallpaper");
    const redraw = () => Wall.redraw();
    document.addEventListener("visibilitychange", redraw);
    addEventListener("resize", redraw);
    canvas.addEventListener("webglcontextrestored", redraw);
    Easy.onMotionChange(redraw);
  } else if (new URLSearchParams(location.search).get("next") !== "0") setInterval(() => { if (!Wall.unseen) Wall.next(); }, 2000);
  else Wall.next = () => {};
}
