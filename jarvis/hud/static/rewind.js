"use strict";
/* The screen as it was (jarvis/rewind.py). The slider stops at each picture that was kept, and he is told which one is up, for "a minute earlier". */

const Rewound = {
  html(c) {
    if (WALL) return `<div class="md">${md(c.text)}</div>`;  // it is for the user's own window only
    return `<div class="rewound"><button type="button" class="rw-shot" title="Fill the screen"><img alt="" draggable="false"><span>That one is gone. He only keeps an hour.</span></button>` +
      `<div class="rw-line"><button class="btn small" type="button" data-step="-1">Earlier</button>` +
      `<label><b class="fig"></b><input type="range" min="0" max="${c.times.length - 1}" step="1" data-hold="rewind" aria-label="The time to look at"></label>` +
      `<button class="btn small" type="button" data-step="1">Later</button></div>` +
      `<div class="rw-ends fig"><span>${esc(c.times[0][1])}</span><small>${esc(c.text)}</small><span>${esc(c.times.at(-1)[1])}</span></div></div>`;
  },
  at(body, c) {
    const box = body.querySelector(".rewound");
    if (!box) return;
    const slide = box.querySelector("input"), img = box.querySelector("img"), order = `${c.show} ${c.at}`;
    const show = (i, tell) => {
      i = Math.min(c.times.length - 1, Math.max(0, i));
      const [id, clock] = c.times[i], was = box.dataset.id;
      box.dataset.id = id; slide.value = i; slide.setAttribute("aria-valuetext", clock);
      box.querySelector("label b").textContent = clock; img.alt = `Your screen at ${clock}`;
      for (const b of box.querySelectorAll("[data-step]")) b.disabled = b.dataset.step < 0 ? !i : i === c.times.length - 1;
      if (was === String(id)) return;
      img.src = DEMO ? demoPicture(i % 3) : `/api/rewind-picture?card=${encodeURIComponent(c.show)}&n=${id}`;
      if (tell && !DEMO) post("/api/rewind", { card: c.show, n: id }).catch(() => linked(false));
    };
    img.onload = () => box.classList.remove("gone"); img.onerror = () => box.classList.add("gone");
    slide.oninput = () => show(+slide.value, true);
    for (const b of box.querySelectorAll("[data-step]")) b.onclick = () => show(+slide.value + +b.dataset.step, true);
    box.querySelector(".rw-shot").onclick = (e) => document.fullscreenElement ? document.exitFullscreen() : e.currentTarget.requestFullscreen?.().catch(() => {});
    if (box.dataset.order === order) return;  // something else about the screen has changed: where the slider was moved to by hand stands
    box.dataset.order = order;
    show(Math.max(0, c.times.findIndex(([id]) => id === c.at)));
  },
};
