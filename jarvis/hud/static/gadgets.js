"use strict";
/* The little tools he builds (gadgets.py). Each runs in a sealed frame: what is in it was written by a model, so nothing it sends is taken for more
   than a height, what to keep, or that it went wrong. */

const Gadget = (() => {
  const LOOK = ["--ink", "--soft", "--rule", "--wash", "--theme", "--good", "--bad", "--bg"], TALL = 4000;
  const wait = { page: "", v: 0, text: null, since: 0, timer: 0, sent: Promise.resolve() };  // what was typed and isn't saved yet
  let frame = null, shown = null;

  const tell = (what, more = {}) => fetch("/api/gadget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(what), ...more }).catch(() => {});
  function flush(more) {
    clearTimeout(wait.timer);
    if (wait.text === null) return wait.sent;
    const { page, v, text } = wait;
    wait.text = null;
    return wait.sent = tell({ do: "save", key: page, v, text }, more);
  }
  function dress() {
    if (!frame?.contentWindow) return;
    const style = getComputedStyle(document.body), size = parseFloat(getComputedStyle(frame.parentElement).fontSize);
    frame.contentWindow.postMessage({ look: Object.fromEntries(LOOK.map((k) => [k, style.getPropertyValue(k).trim()]).filter(([, v]) => v)), size }, "*");  // it has no address to name
  }
  new MutationObserver(dress).observe(document.documentElement, { attributes: true, subtree: false });
  new MutationObserver(dress).observe(document.body, { attributes: true, attributeFilter: ["data-colour", "data-character", "style"] });
  addEventListener("pagehide", () => flush({ keepalive: true }));

  addEventListener("message", (e) => {
    if (!frame || e.source !== frame.contentWindow || !shown || typeof e.data !== "object" || !e.data) return;
    const { save, broke, tall, esc: away } = e.data;
    if (typeof tall === "number" && tall >= 0) frame.style.height = `${Math.min(TALL, Math.max(60, Math.ceil(tall)))}px`;
    if (typeof save === "string" && save.length <= 20000) {
      if (wait.text !== null && (wait.page !== shown.page || wait.v !== shown.v)) flush();
      if (wait.text === null) wait.since = Date.now();
      Object.assign(wait, { page: shown.page, v: shown.v, text: save });
      clearTimeout(wait.timer); wait.timer = setTimeout(flush, Date.now() - wait.since > 2000 ? 0 : 400);
    }
    if (typeof broke === "string" && !shown.told) { shown.told = true; tell({ do: "broke", key: shown.page, v: shown.v, text: broke.slice(0, 300) }); }
    if (away === true) panel("card", "hide");
  });

  function card(c, turn) {
    if (c.state === "making") {
      return { title: c.title, side: "Being built", tool: turn, html: `<div class="drawing"><svg viewBox="0 0 320 180" aria-hidden="true">${
        ["M12 12H308V168H12Z", "M30 40H150", "M30 66H190V84H30Z", "M30 98H190V116H30Z", "M30 134H100V152H30Z", "M214 40H290V96H214Z", "M214 116H290M214 134H270"].map((d, i) => `<path pathLength="1" style="--i:${i}" d="${d}"/>`).join("")
      }</svg><p>I build it, then try it out before you see it</p></div>` };
    }
    if (c.state === "failed") return { title: c.title, tool: turn, html: '<p class="empty">It didn\'t come out right, so I haven\'t kept it. Ask for it again, perhaps with a little more on what it should do.</p>' };
    const name = c.title.toLowerCase();
    return {
      title: c.title, tool: turn,
      html: `<div class="gadget" data-at="${esc(c.page)}-${Number(c.v)}"><iframe sandbox="allow-scripts" referrerpolicy="no-referrer" title="${esc(c.title)}"></iframe><p class="tag" role="status"></p></div>`,
      after(body) {
        const now = body.querySelector("iframe"), tag = body.querySelector(".tag"), state = c.busy ? "busy" : c.broke ? "broke" : c.app === false ? "tool" : "";
        if (tag.dataset.state !== state) {
          tag.dataset.state = state;
          tag.innerHTML = state === "busy" ? "I'm changing it. Go on using it meanwhile." :
            state === "broke" ? `Something in it went wrong. <button class="btn yes" data-say="fix my ${esc(name)}">Mend it</button>` : "It keeps what you type, on this computer. It can't open your files or anything on the internet." +
              (c.app === false ? ` <button class="btn" data-say="make my ${esc(name)} an app">Make it an app</button>` : "");
        }
        if (now === frame) return;
        frame = now; shown = { page: c.page, v: c.v, told: false };
        now.addEventListener("load", dress);
        flush().then(() => { if (now.isConnected) now.src = `/api/gadget?n=${encodeURIComponent(c.page)}&v=${Number(c.v)}`; });  // with what was typed a moment ago in it
      },
    };
  }
  return { card };
})();
