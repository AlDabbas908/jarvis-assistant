"use strict";
/* One storage key per request, so two open tabs can't overwrite each other's queue.
   Only the original pairing can pick it up. No photos, recordings or replies are stored here. */
const outbox = {
  prefix: "", busy: "", review: null, active: new Map(),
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
    for (const job of this.active.values()) job.cancel();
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
    for (const job of this.active.values()) {
      if (!job.saved && (job.status || job.review)) rows.unshift(job.row);
    }
    box.replaceChildren(); box.hidden = !rows.length;
    for (const row of rows) {
      const card = document.createElement("article"), label = document.createElement("div"), state = document.createElement("strong");
      const job = this.active.get(row.id);
      const review = job?.review || (this.review?.id === row.id && this.review);
      state.textContent = review?.ask || review?.repeat || job?.status || (this.busy === row.id ? "Handing over…" : "No connection, I'll send it when it's back");
      label.append(state, document.createTextNode(row.text)); card.append(label);
      function button(name, go) {
        const b = document.createElement("button"); b.type = "button"; b.textContent = name; b.onclick = go; card.append(b);
      }
      if (review?.ticket) button("Yes", () => job ? job.approve() : this.send(row, true, review.ticket));
      button("Cancel", () => job ? job.cancel() : this.remove(row.id));
      box.append(card);
    }
  },
  keep(text, question = "", choice = {}) {
    if (!this.prefix || now.offRecord) return false;
    const id = hex(crypto.getRandomValues(new Uint8Array(16)));
    const row = { id, made: Date.now(), text, ...choice };
    try {
      localStorage.setItem(this.prefix + row.id, JSON.stringify(row));
    } catch { return false; }
    this.show();
    if (now.state !== "lost" && navigator.onLine !== false && !this.busy) this.send(row, false, undefined, question);
    return true;
  },
  next() {
    if (now.offRecord || this.busy || document.hidden || now.state !== "ready" || seeing() || shot.pics.length || now.two.length) return;
    const row = this.list()[0];
    if (row && row.id !== this.review?.id) this.send(row, true);
  },
  async send(row, waiting, yes, question = "") {
    if (now.offRecord || this.busy || !kept.key || !this.list().some(item => item.id === row.id)) return;
    // A review card can stay open while a photo is picked. Don't attach it to an earlier request.
    if (waiting && (seeing() || shot.pics.length || now.two.length)) {
      $("state").textContent = "Finish the photo or conversation first, then tap Yes again.";
      return;
    }
    this.busy = row.id; this.review = null; this.show();
    try { await ask({ ...row, waiting, yes, question }, "typed"); }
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
    return true;
  }
};
window.addEventListener("storage", e => {
  if (e.key === "key" && e.newValue !== e.oldValue) location.reload();
  else if (outbox.prefix && e.key?.startsWith(outbox.prefix)) {
    if (!e.newValue) outbox.active.get(e.key.slice(outbox.prefix.length))?.cancel();
    outbox.show();
  }
});
window.addEventListener("online", () => look());

/* All attempts for one turn share one id, the last complete event number and
   the next upload offset. Media and question numbers never go into storage. */
const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
class Delivery {
  constructor(body, question, turn) {
    this.turn = turn;
    this.key = kept.key;
    this.saved = !!body.id;
    this.row = this.saved ? body : { id: hex(crypto.getRandomValues(new Uint8Array(16))), made: Date.now(),
      text: body.text || (body.photo ? "Photo" : "Recording"), waiting: false, question };
    this.data = body instanceof ArrayBuffer ? body : body.photo ? new TextEncoder().encode(JSON.stringify(body)).buffer : null;
    this.format = body instanceof ArrayBuffer ? "audio" : "json";
    this.after = this.offset = 0;
    this.progress();
    outbox.active.set(this.row.id, this);
    this.timer = setInterval(() => this.message(), 500);
  }
  progress() {
    this.last = Date.now();
    this.wait?.heard();
    this.delay = 500;
  }
  message() {
    const elapsed = Date.now() - this.last;
    if (elapsed >= SILENT) this.row.waiting = true;
    const status = elapsed >= SILENT ? (this.after ? "No connection, I'll pick up the answer when it's back" : "No connection, I'll send it when it's back")
      : elapsed >= 2000 ? (this.after ? "Waiting for the rest…" : "Still sending…") : this.data && this.offset ? "Sending… " + Math.floor(100 * this.offset / this.data.byteLength) + "%" : "";
    if (this.status !== status) { this.status = status; outbox.show(); }
  }
  cancel() {
    this.cancelled = true;
    this.wait?.stop.abort();
    this.wake?.();
    if (this.saved) outbox.remove(this.row.id);
    if (this.turn === now.asked) now.note = "Stopped retrying. Check the conversation for anything already received.";
  }
  approve() {
    this.row.yes = this.review.ticket;
    this.review = null;
    this.wake();
    outbox.show();
  }
  async sleep(ms) {
    await new Promise(resolve => {
      const timer = ms && setTimeout(resolve, ms);
      this.wake = () => { clearTimeout(timer); resolve(); };
    });
    this.wake = null;
  }
  async upload() {
    const id = this.row.id;
    this.row.upload ||= hex(new Uint8Array(await crypto.subtle.digest("SHA-256", this.data)));
    this.row.format = this.format;
    while (this.offset < this.data.byteLength && !this.cancelled && this.key === kept.key) {
      const piece = this.data.slice(this.offset, this.offset + 128 * 1024);
      const got = await call("/api/piece", piece, { signal: this.wait.signal, headers: { "X-Request": id, "X-Offset": String(this.offset) } });
      if (!got.ok) return got;
      const ack = await got.json();
      if (ack.id !== id) throw Error("wrong upload");
      if (ack.received) { this.offset = this.data.byteLength; break; }
      if (ack.offset === 0 && this.offset) { this.offset = 0; throw Error("upload expired"); }
      if (ack.offset !== this.offset + piece.byteLength) throw Error("wrong offset");
      this.offset = ack.offset;
      this.progress();
    }
  }
  async read(got, event) {
    if (!got.headers.get("Content-Type")?.startsWith("application/x-ndjson")) throw Error("missing stream");
    const reader = got.body.getReader(), decoder = new TextDecoder();
    let rest = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) throw Error("cut off");
        rest += decoder.decode(value, { stream: true });
        const lines = rest.split("\n"); rest = lines.pop();
        for (const line of lines) {
          if (!line.trim()) { this.progress(); continue; }
          const e = JSON.parse(line);
          if (e.request !== this.row.id || e.part !== this.after + 1) throw Error("wrong answer");
          this.progress();
          this.after++;
          if (e.done === true) return;
          event(e);
        }
      }
    } finally { reader.cancel().catch(() => {}); }
  }
  async deliver(post, event) {
    const row = this.row;
    try {
      while (!this.cancelled && this.key && this.key === kept.key) {
        this.wait = patience(SILENT);
        try {
          const error = this.data && await this.upload();
          if (this.cancelled || this.key !== kept.key) break;
          this.message();
          const got = error || await post({ ...row, after: this.after }, this.wait.signal);
          if (this.cancelled || this.key !== kept.key) break;
          if (got.status === 401) return pairing("This device was disconnected. Connect it again on your computer.");
          if (got.status === 403) {
            now.note = "Access refused. Check your Tailscale account.";
            if (this.saved) outbox.review = { id: row.id, repeat: now.note };
            return false;
          }
          if (got.status === 409 || got.ok && got.headers.get("Content-Type")?.startsWith("application/json")) {
            const result = await got.json();
            if (this.cancelled || this.key !== kept.key) break;
            if (result.id !== row.id) throw Error("wrong receipt");
            if (result.restart) { this.offset = 0; throw Error("upload expired"); }
            if (result.received === true && result.expired) {
              now.note = "Already received. Check the conversation for the answer.";
              if (this.saved) outbox.remove(row.id);
              return false;
            }
            if (!result.repeat && !(result.ask && result.ticket)) throw Error("missing receipt");
            if (this.saved) { outbox.review = result; return false; }
            this.wait.over();
            this.review = result;
            this.status = "Waiting";
            outbox.show();
            await this.sleep();
            continue;
          }
          if (!got.ok) {
            if ([400, 413].includes(got.status)) {
              now.note = "I couldn't read that request. Check its size and try again.";
              if (this.saved) outbox.review = { id: row.id, repeat: now.note };
              return false;
            }
            throw Error(got.status);
          }
          await this.read(got, event);
          if (this.saved) outbox.remove(row.id);
          return true;
        } catch {
          if (this.cancelled || this.key !== kept.key) break;
          this.wait.over();
          await this.sleep(this.delay);
          this.delay = Math.min(this.delay * 2, 8000);
        } finally { this.wait.over(); }
      }
      return false;
    } finally {
      clearInterval(this.timer);
      outbox.active.delete(row.id);
      outbox.show();
    }
  }
}
function resumeDeliveries() {
  for (const job of outbox.active.values()) if (!job.review) job.wake?.();
}
window.addEventListener("online", resumeDeliveries);
window.addEventListener("pageshow", resumeDeliveries);
window.addEventListener("visibilitychange", resumeDeliveries);
