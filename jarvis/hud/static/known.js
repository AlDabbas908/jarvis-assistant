"use strict";
/* What Jarvis knows about the user, what leaves the computer, and a way to delete any of it. The list and the deleting are in
   jarvis/known.py. Everything shown was said, written or named by somebody, so it only ever goes in as text, never as HTML. */

const Known = (() => {
  let box = null, page = null, before = null, asking = null, busy = false;
  const open = new Set(), said = new Map();  // kinds whose list is unfolded; what came of the last delete, by kind
  const lists = new Map();

  function el(tag, props, ...inside) {
    const { on, ...rest } = props || {}, n = document.createElement(tag);
    for (const [k, v] of Object.entries(rest)) k in n && !k.includes("-") ? (n[k] = v) : n.setAttribute(k, v);
    if (on) n.addEventListener("click", on);
    n.append(...inside.filter((x) => x != null && x !== "" && x !== false));
    return n;
  }
  const many = (n, unit) => `${n.toLocaleString("en")} ${n === 1 ? unit : unit.endsWith("y") && !/[aeiou]y$/.test(unit) ? unit.slice(0, -1) + "ies" : unit === "person" ? "people" : /(s|x|sh|ch)$/.test(unit) ? unit + "es" : unit + "s"}`;
  const ask = (path) => DEMO ? demoKnown(path) : get(path);
  const send = async (what) => DEMO ? demoKnown("", what) : (await post("/api/known", what)).json();

  async function show(about = "") {
    if (hud.stage.show) return;
    window.Settings?.close?.();
    if (!box) {
      before = document.activeElement;
      box = el("div", { id: "known", role: "dialog", "aria-modal": "true", "aria-label": "What I know about you" });
      document.body.append(box);
      if (!DEMO) post("/api/known", { do: "opened" }).catch(() => linked(false));
    }
    open.clear(); said.clear(); lists.clear(); asking = null; page = null;
    draw();
    const mine = box;
    try { const got = await ask("/api/known"); if (box === mine) page = got; } catch { if (box === mine) page = { trouble: true }; }
    if (box !== mine) return;
    draw();
    if (about) go(about); else box.querySelector(".known-close").focus({ preventScroll: true });
  }
  function close(told) {
    if (!box) return;
    box.remove(); box = page = asking = null; lists.clear();
    if (before?.isConnected) before.focus?.({ preventScroll: true });
    if (!told && !DEMO) post("/api/known", { do: "closed" }).catch(() => linked(false));
  }
  function go(group) {
    const to = box.querySelector(`#known-${group}`);
    if (!to) return;
    to.scrollIntoView({ behavior: still.matches ? "auto" : "smooth", block: "start" });
    to.querySelector("h2").focus({ preventScroll: true });
    mark(group);
  }
  const mark = (group) => box.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-current", b.dataset.group === group));

  /* ---------- drawing ---------- */
  function draw() {
    const main = box.querySelector("main"), at = main ? main.scrollTop : 0, whole = box.scrollTop;
    const inner = [...box.querySelectorAll(".known-rows")].map((r) => [r.dataset.kind, r.scrollTop]);
    const kinds = (page && page.kinds) || [], parts = [...((page && page.groups) || []), { key: "leaves", title: "What leaves this computer" }, { key: "all", title: "Delete everything" }];
    box.replaceChildren(
      el("aside", {},
        el("h1", {}, "What I know about you"),
        el("p", {}, page && page.other ? `It is kept on this computer. What says “Shared” is on ${page.other} too, and deleting it here deletes it there.` : "It is kept on this computer, and you can delete any of it."),
        page && !page.trouble && el("nav", { "aria-label": "Parts of this page" }, ...parts.map((g) => { const b = el("button", { type: "button", on: () => go(g.key) }, g.title); b.dataset.group = g.key; return b; })),
        el("button", { type: "button", className: "known-close", on: () => close() }, "Close")),
      el("main", {},
        !page ? el("p", { className: "known-none" }, "Looking…")
        : page.trouble && el("div", { className: "known-ask" }, el("p", {}, "I couldn't look just now."), el("button", { type: "button", on: () => show() }, "Try again"))));
    const now = box.querySelector("main");
    if (page && !page.trouble) now.append(...page.groups.map((g) => group(g, kinds.filter((k) => k.group === g.key))), leaves(), everything());
    now.scrollTop = at; box.scrollTop = whole;
    for (const [kind, top] of inner) { const r = box.querySelector(`.known-rows[data-kind="${kind}"]`); if (r) r.scrollTop = top; }
    now.addEventListener("scroll", follow, { passive: true });
    follow();
  }
  function follow() {
    const now = box && box.querySelector("main");
    if (!now || !page || page.trouble) return;
    const parts = [...now.querySelectorAll("section")], end = now.scrollTop + now.clientHeight >= now.scrollHeight - 4 && now.scrollTop > 0;
    const at = end ? parts.at(-1) : parts.filter((s) => s.getBoundingClientRect().top < innerHeight * .3).at(-1) || parts[0];
    if (at) mark(at.id.slice(6));
  }
  function section(key, title, ...inside) { return el("section", { id: `known-${key}`, "aria-labelledby": `known-${key}-t` }, el("h2", { id: `known-${key}-t`, tabIndex: -1 }, title), ...inside); }
  function group(g, kinds) {
    const some = kinds.filter((k) => k.there || said.has(k.key)), none = kinds.filter((k) => !some.includes(k));
    return section(g.key, g.title, ...some.map(kind), none.length > 0 && el("p", { className: "known-none" }, `Nothing kept: ${none.map((k) => k.title[0].toLowerCase() + k.title.slice(1)).join(", ")}.`));
  }
  function kind(k) {
    const unfolded = open.has(k.key), id = `known-list-${k.key}`, result = said.get(k.key);
    const title = [el("h3", {}, k.title), el("p", {}, k.what)];
    const count = k.trouble ? "Couldn't read it. Open for details." : k.off && k.there ? "Switched off, kept from before" : k.count ? many(k.count, k.unit) : "";
    return el("div", { className: "known-kind" },
      el("div", { className: "known-line" },
        k.list && k.there ? el("button", { type: "button", className: "known-name", "aria-expanded": String(unfolded), "aria-controls": id, on: () => unfold(k) }, ...title) : el("div", {}, ...title),
        el("div", { className: "known-does" }, el("span", {}, [k.shared && "Shared", count].filter(Boolean).join(" · ")),
          k.there && el("button", { type: "button", className: "known-delete", "aria-label": `${k.ask ? k.ask.replace("?", "") : "Delete all"}: ${k.title}`, disabled: busy, on: () => sure(k.key) }, k.ask === "Sign me out?" ? "Sign out" : k.ask ? "Disconnect" : k.list ? "Delete all" : "Delete"))),
      asking && asking.kind === k.key && !asking.id && confirm([k.ask || (k.count > 1 ? `Delete all ${many(k.count, k.unit)}?` : "Delete this?"), k.shared && `It goes from ${page.other} too.`, k.note], { kind: k.key, all: true }, k.ask === "Sign me out?" ? "Sign out" : k.ask ? "Disconnect" : "Delete"),
      result && el("p", { className: `known-said${result.ok ? "" : " bad"}`, role: "status" }, result.said),
      unfolded && k.there && rows(k, id));
  }
  function rows(k, id) {
    const got = lists.get(k.key);
    if (!got) return el("p", { id, className: "known-none" }, "Looking…");
    if (got.trouble) return el("p", { id, className: "known-said bad" }, "I couldn't read this just now. You can still delete all of it.");
    const list = el("ul", { id, className: "known-rows" }, ...got.rows.map((r) => el("li", {},
      el("div", {}, el("span", { dir: "auto" }, r.photo && el("img", { className: "known-photo", src: `/api/guard-photo?id=${r.photo}`, alt: "Whoever sat there", loading: "lazy" }), r.text), el("time", {}, r.when),
        k.each && el("button", { type: "button", "aria-label": `Delete: ${r.text}`, disabled: busy, on: () => sure(k.key, r.id) }, "Delete")),
      asking && asking.kind === k.key && asking.id === r.id && confirm(["Delete this?", k.shared && `It goes from ${page.other} too.`, k.key !== "talk" && k.note], { kind: k.key, ids: [r.id] }, "Delete"))),
      got.more > 0 && el("li", {}, `And ${got.more} older. “Delete all” takes those too.`));
    list.dataset.kind = k.key;
    return list;
  }
  function confirm(words, what, does) {
    return el("div", { className: "known-ask", role: "group", "aria-label": words[0] }, el("p", {}, words.filter(Boolean).join(" ")),
      el("button", { type: "button", className: "known-sure", disabled: busy, on: () => remove(what) }, busy ? "Deleting…" : does), el("button", { type: "button", disabled: busy, on: () => { asking = null; draw(); back(what); } }, does === "Delete" ? "Keep" : "Cancel"));
  }
  function leaves() {
    return section("leaves", "What leaves this computer", el("p", {}, "Each also sees your internet address, as any site you visit does. What they keep, and for how long, is up to them: deleting something here doesn't delete it there."),
      el("dl", {}, ...page.leaves.map((g) => el("div", { className: "known-goes" }, el("dt", {}, g.to), el("dd", {}, g.what, el("small", {}, g.when))))),
      el("h3", { style: "margin: 28px 0 0; font-size: 18px; font-weight: 500" }, "What never leaves"), el("ul", {}, ...page.stays.map((s) => el("li", {}, s))));
  }
  function everything() {
    const result = said.get("everything"), form = el("form", {}, el("label", { htmlFor: "known-word" }, "Type “delete” to go on"), el("input", { id: "known-word", autocomplete: "off", spellcheck: false }), el("button", { type: "submit", className: "known-delete", disabled: true }, busy ? "Deleting…" : "Delete everything"));
    const [, word, button] = form.children, ready = () => word.value.trim().toLowerCase() === "delete";
    word.addEventListener("input", () => { button.disabled = busy || !ready(); button.classList.toggle("known-sure", ready()); });
    form.addEventListener("submit", (e) => { e.preventDefault(); if (ready() && !busy) remove({ everything: "delete" }); });
    return section("all", "Delete everything", el("p", {}, `Everything listed above except your sign-ins and your phone.${page.other ? ` What is shared goes from ${page.other} too.` : ""} Reminders, jobs that repeat and messages waiting to go are called off. It can't be brought back. Your settings, and the documents I made for you, stay.`), form,
      result && el("p", { className: `known-said${result.ok ? "" : " bad"}`, style: "margin-top: 14px", role: "status" }, result.said));
  }

  /* ---------- doing ---------- */
  async function unfold(k) {
    if (open.delete(k.key)) { draw(); return back({ kind: k.key }, true); }
    open.add(k.key); draw(); back({ kind: k.key }, true);
    await fill(k.key);
  }
  async function fill(key) {
    const mine = box;
    let got;
    try { got = await ask(`/api/known?kind=${key}`); } catch { got = { rows: [], more: 0, trouble: true }; }
    if (!box || box !== mine || !open.has(key)) return;
    lists.set(key, got);
    const held = document.activeElement?.closest?.(".known-line")?.parentElement, at = held && [...box.querySelectorAll(".known-kind")].indexOf(held);
    draw();
    if (at >= 0) box.querySelectorAll(".known-kind")[at]?.querySelector("button")?.focus({ preventScroll: true });
  }
  function sure(kind, id) { asking = { kind, id }; said.delete(kind); draw(); box.querySelector(".known-ask button:last-child").focus({ preventScroll: true }); }
  function back(what, name) {  // the button that was pressed has been drawn anew
    const i = page.kinds.filter((k) => box.querySelector(`[aria-controls="known-list-${k.key}"]`)).findIndex((k) => k.key === what.kind);
    const b = i >= 0 ? box.querySelectorAll(".known-name")[i] : null;
    (b || (name ? null : box.querySelector(".known-close")))?.focus({ preventScroll: true });
  }
  async function remove(what) {
    if (busy) return;
    busy = true; draw();
    const mine = box, key = what.kind || "everything";
    let got;
    try { got = await send(what); } catch { got = { ok: false, said: "I couldn't delete that just now. Nothing may have been deleted: open this page again to see." }; }
    busy = false;
    if (!box || box !== mine) return;
    asking = null;
    if (typeof got.said !== "string") got.said = "I couldn't delete that. Check what's still listed.";
    if (what.ids && got.ok) said.delete(key); else said.set(key, got);
    try {  // one thing can take others with it: a fact, the conversation it came from
      page = await ask("/api/known");
      lists.clear();
    } catch { page = { ...page, kinds: page.kinds.map((k) => got.kind && k.key === key ? got.kind : k) }; }
    if (box !== mine) return;
    for (const k of page.kinds) if (!k.there) open.delete(k.key);
    draw(); back(what);
    await Promise.all([...open].map(fill));
  }

  addEventListener("keydown", (e) => {
    if (!box) return;
    if (e.key === "Escape") {
      e.stopImmediatePropagation(); e.preventDefault();
      if (asking) { const was = asking; asking = null; draw(); back(was); } else close();
    } else if (e.key === "Tab") {  // what is under the page isn't to be reached by accident
      const all = [...box.querySelectorAll("button, input")].filter((b) => !b.disabled), i = all.indexOf(document.activeElement);
      if (i < 0 || (e.shiftKey ? i === 0 : i === all.length - 1)) { e.preventDefault(); all.at(e.shiftKey ? -1 : i < 0 ? 0 : 0).focus(); }
    } else if (document.activeElement === document.body) e.stopImmediatePropagation();  // or it would be typed into the box underneath
  }, true);
  return { open: show, close, get up() { return !!box; } };
})();
window.Known = Known;
