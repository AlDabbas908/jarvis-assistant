"use strict";
/* A Claude project on the display, and the preview of an idea that isn't built yet (project_room.py). panels.js draws both as cards.
   What only gets older, or changes under a preview that is playing, is filled in by `after`, so the card isn't drawn again for it. */

const Projects = (() => {
  const STATE = { waiting: "Waiting for you", failed: "Went wrong", review: "Ready to look at", working: "Working", done: "Finished" };
  const some = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

  function ago(at) {
    const m = Math.max(0, Math.round((Date.now() / 1000 - at) / 60));
    if (m < 1) return "just now";
    if (m < 60) return `${m} min ago`;
    if (m < 48 * 60) return `${some(Math.round(m / 60), "hour")} ago`;
    return `${some(Math.round(m / 1440), "day")} ago`;
  }
  const when = (at) => `<time data-since="${Number(at)}"></time>`;
  const age = (box) => box.querySelectorAll("[data-since]").forEach((t) => { t.textContent = ago(+t.dataset.since); });
  setInterval(() => document.querySelectorAll('.panel[data-panel="card"] .body').forEach(age), 20000);

  /* one stroke for each thread, the finished ones first */
  function ring(p) {
    const list = ["done", "working", "review", "waiting", "failed"].flatMap((s) => p.threads.filter((t) => t.state === s)).slice(0, 40);
    const n = Math.max(1, list.length), gap = n === 1 ? 0 : Math.min(5, 90 / n), r = 74;
    const at = (deg) => { const a = (deg - 90) * Math.PI / 180; return `${(90 + r * Math.cos(a)).toFixed(1)} ${(90 + r * Math.sin(a)).toFixed(1)}`; };
    const arcs = list.map((t, i) => {
      const from = i * 360 / n + gap / 2, to = (i + 1) * 360 / n - gap / 2 - (n === 1 ? 0.1 : 0);
      return `<path class="${t.state}" pathLength="1" style="--i:${i}" d="M${at(from)}A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${at(to)}"><title>${esc(t.title)}: ${STATE[t.state]}</title></path>`;
    }).join("");
    return `<div class="ring"><svg viewBox="0 0 180 180" role="img" aria-label="${p.done} of ${p.of} threads finished"><circle cx="90" cy="90" r="${r}"/>${arcs}</svg>` +
      `<p><b>${p.done}<i>/${p.of}</i></b>done</p></div>`;
  }

  function threads(p, state) {
    const mine = p.threads.filter((t) => t.state === state);
    if (!mine.length) return "";
    const most = state === "done" ? 8 : mine.length;  // what is finished is mostly history
    const rows = mine.slice(0, most).map((t) => `<li><b>${esc(t.title)}</b>${state === "done" ? "" : `<span>${(state === "waiting" || state === "review") && !t.press ? `<button class="btn small" data-say="give the ${esc(t.title)} thread permission">Say yes</button> ` : ""}<button class="btn small" data-say="open the ${esc(t.title)} thread">Open</button></span>`}` +
      `${t.asks || t.note ? `<p>${esc(t.asks || t.note)}</p>` : ""}</li>`).join("");
    return `<section class="part ${state}"><h3>${STATE[state]} <span class="fig">${mine.length}</span></h3><ul>${rows}</ul>${mine.length > most ? `<p class="soft">And ${mine.length - most} more</p>` : ""}</section>`;
  }

  function card(c, turn) {
    const p = c.project, again = `${turn}<button class="btn" data-say="refresh the project"${c.reading ? " disabled" : ""}>${c.reading ? "Reading" : "Refresh"}</button>`;
    if (!p) {
      return { title: c.title, tool: turn, html: c.trouble ? `<p class="empty">${esc(c.trouble)}</p>` : '<div class="proj-wait"><i></i><p>Reading the project. The first time takes about a minute.</p></div>' };
    }
    const next = p.next.length ? `<section class="part"><h3>Next</h3><ol>${p.next.map((n) => `<li>${esc(n)}</li>`).join("")}</ol></section>` : "";
    const ideas = p.ideas.length ? `<section class="part ideas"><h3>Suggestions</h3><ul>${p.ideas.map((x, i) => `<li><span class="fig">${i + 1}</span><b>${esc(x.title)}</b>` +
      `<button class="btn small" data-say="show me suggestion ${i + 1}">${p.drawn[i] ? "Preview" : "Show me"}</button><p>${esc(x.what)}</p></li>`).join("")}</ul></section>` : "";
    return {
      title: `${c.title}${/project/i.test(c.title) ? "" : " project"}`, tool: again,
      html: `<div class="proj"><div class="proj-top">${ring(p)}<div>${p.about ? `<p class="soft">${esc(p.about)}</p>` : ""}<p class="now">${esc(p.now)}</p>` +
        `<p class="soft">${p.latest ? `Last update ${when(p.latest)}. ` : ""}${c.reading ? "Reading it again now." : `Read ${when(p.read)}.`}${c.trouble ? ` <em>${esc(c.trouble)}</em>` : ""}</p></div></div>` +
        `<div class="proj-parts"><div>${["waiting", "failed", "review", "working", "done"].map((s) => threads(p, s)).join("")}</div><div>${next}${ideas}</div></div></div>`,
      after(body) {
        age(body);
        const box = body.querySelector(".proj");
        if (body.dataset.project !== c.key) { body.dataset.project = c.key; box.classList.add("arriving"); }  // only when it comes up, not each time it is read
      },
    };
  }

  function preview(c, turn) {
    const foot = {
      ready: '<button class="btn yes" data-say="build it">Build it</button><button class="btn" data-say="not this one">Not this one</button><button class="btn" data-say="draw it another way">Draw it another way</button><span>or say what to change</span>',
      sent: "<span>Sent. The project is building it.</span>",
    }[c.state] || "";
    const back = `${turn}<button class="btn" data-say="open project ${esc(c.project_name)}">Project</button>`;
    if (c.state === "stopped") return { title: c.title, side: "Preview", tool: back, html: '<p class="empty">Drawing stopped.</p>' };
    if (c.state === "drawing" || c.state === "failed") {
      return { title: c.title, side: "Preview", tool: back, html: c.state === "failed" ? '<p class="empty">The drawing didn\'t come out. Ask for it again.</p>' : `<div class="drawing"><svg viewBox="0 0 320 180" aria-hidden="true">${
        ["M12 12H308V168H12Z", "M12 36H308", "M30 60H150M30 76H190M30 92H120", "M212 56H290V112H212Z", "M30 132H92V150H30Z", "M108 132H170V150H108Z"].map((d, i) => `<path pathLength="1" style="--i:${i}" d="${d}"/>`).join("")
      }</svg><p>Drawing what it might look like</p></div>` };
    }
    return {
      title: c.title, side: "Preview", tool: back,
      html: `<div class="preview"><div class="sketch"><iframe sandbox src="${DEMO ? "" : `/api/preview?n=${encodeURIComponent(c.page)}`}" title="Preview of ${esc(c.title)}"></iframe></div><p class="tag">A preview. Nothing is built yet.</p><div class="preview-foot"></div></div>`,
      after(body) {
        const f = body.querySelector(".preview-foot"), frame = body.querySelector("iframe");
        if (f.dataset.state !== c.state) { f.dataset.state = c.state; f.innerHTML = foot; }
        body.querySelector(".tag").hidden = c.state === "sent";
        if (frame.style.transform) return;
        const fit = () => { frame.style.transform = `scale(${frame.parentElement.clientWidth / 1280})`; };  // drawn for 1280 by 720
        fit(); new ResizeObserver(fit).observe(frame.parentElement);
        if (DEMO && c.demo && !frame.srcdoc) frame.srcdoc = c.demo;
      },
    };
  }
  return { card, preview };
})();
