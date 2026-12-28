"use strict";
/* One storage key per request, so two open tabs can't overwrite each other's queue.
   Only the original pairing can pick it up. No photos, recordings or replies are stored here. */
const outbox = {
  prefix: "", busy: "", review: null,
  async open(key) {
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
    this.prefix = "";
    try {
      const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key));
      if (key !== kept.key) return;
      this.prefix = "outbox-" + Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("") + "-";
      this.show();
    } catch { /* storage or secure browsing unavailable */ }
  },
  list() {
    if (!this.prefix) return [];
    const items = [];
    try {
      for (const name of Object.keys(localStorage)) {
        if (!name.startsWith(this.prefix)) continue;
        const row = JSON.parse(localStorage.getItem(name));
        if (row && name === this.prefix + row.id && typeof row.text === "string") items.push(row);
      }
    } catch { /* the browser can deny storage */ }
    return items.sort((a, b) => a.made - b.made);
  },
  forget() {
    for (const row of this.list()) this.remove(row.id);
    this.prefix = ""; this.review = null; this.show();
  },
  remove(id) {
    try { localStorage.removeItem(this.prefix + id); } catch { /* the receipt still prevents a repeat */ }
    if (this.review?.id === id) this.review = null;
    this.show();
  },
  show() {
    const box = $("outbox"), rows = this.list();
    box.replaceChildren(); box.hidden = !rows.length;
    for (const row of rows) {
      const card = document.createElement("article"), label = document.createElement("div"), state = document.createElement("strong");
      const review = this.review?.id === row.id && this.review;
      state.textContent = this.busy === row.id ? "Handing over…" : review?.ask || review?.repeat || "Waiting on this phone";
      label.append(state, document.createTextNode(row.text)); card.append(label);
      function button(name, go) {
        const b = document.createElement("button"); b.type = "button"; b.textContent = name; b.onclick = go; card.append(b);
      }
      if (this.busy !== row.id) {
        if (review?.ticket) button("Yes", () => this.send(row, true, review.ticket));
        button("Delete", () => this.remove(row.id));
      }
      box.append(card);
    }
  },
  keep(text) {
    if (!this.prefix) return false;
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");
    const row = { id, made: Date.now(), text };
    try {
      localStorage.setItem(this.prefix + row.id, JSON.stringify(row));
    } catch { return false; }
    this.show();
    if (now.state !== "lost" && navigator.onLine !== false && !this.busy) this.send(row, false);
    return true;
  },
  next() {
    if (this.busy || document.hidden || now.state !== "ready" || seeing() || shot.pics.length || now.two.length) return;
    const row = this.list()[0];
    if (row && row.id !== this.review?.id) this.send(row, true);
  },
  async send(row, waiting, yes) {
    if (this.busy || !kept.key || !this.list().some(item => item.id === row.id)) return;
    // A review card can stay open while a photo is picked. Don't attach it to an earlier request.
    if (waiting && (seeing() || shot.pics.length || now.two.length)) {
      $("state").textContent = "Finish the photo or conversation first, then tap Yes again.";
      return;
    }
    this.busy = row.id; this.review = null; this.show();
    try { await ask({ ...row, waiting, yes }, "typed"); }
    finally { this.busy = ""; this.show(); }
  },
  async received(id, got) {
    if (got.status === 409) {
      this.review = { id, ...await got.json() };
      return false;
    }
    if (got.status === 400) {  // it will never be taken, so don't try it for ever
      this.review = { id, repeat: "I couldn't take this one. It may be too long. Copy what you need, then delete it." };
      return false;
    }
    if (!got.ok) throw new Error(got.status);
    if (got.headers.get("Content-Type")?.startsWith("application/json")) {
      if (!(await got.json()).received) throw new Error("missing receipt");
      this.remove(id);
      return false;
    }
    if (!got.headers.get("Content-Type")?.startsWith("application/x-ndjson")) throw new Error("missing stream");
    this.remove(id);  // he has it, even if the answer gets cut off
    return true;
  }
};
window.addEventListener("storage", e => {
  if (e.key === "key" && e.newValue !== e.oldValue) location.reload();
  else if (outbox.prefix && e.key?.startsWith(outbox.prefix)) outbox.show();
});
window.addEventListener("online", () => look());
