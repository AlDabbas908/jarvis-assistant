"use strict";
/* Only this paired page can edit the list. A tap goes through the ordinary
   text box path, with an id to check that these are still the saved words. */
const phoneButtons = {
  state: null, busy: false, last: new Map(),
  start() {
    $("shortcuts-edit").onclick = () => this.open();
    $("buttons-done").onclick = () => this.close();
    $("buttons-form").onsubmit = async e => {
      e.preventDefault();
      if (await this.edit({ do: "add", text: $("buttons-words").value.trim(), label: $("buttons-label").value.trim() })) {
        $("buttons-form").reset();
      }
    };
  },
  open(words = "") {
    if (!kept.key || !this.state) return;
    if (ears.on) ears.stop(false);
    $("buttons-words").value = words;
    $("buttons-label").value = $("buttons-status").textContent = "";
    steps("buttons");
    this.draw();
  },
  close() {
    steps("");
    look();
  },
  make(label, go, name) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = label; b.onclick = go;
    if (name) b.setAttribute("aria-label", name);
    return b;
  },
  show(state) {
    if (!kept.key || !Array.isArray(state?.items)) {
      this.state = null;
      $("shortcuts").hidden = true;
      $("shortcuts-row").replaceChildren(); $("buttons-list").replaceChildren();
      $("buttons-form").reset();
      return;
    }
    if (this.state?.revision === state.revision) return;
    this.state = state;
    $("shortcuts").hidden = false;
    $("shortcuts-row").replaceChildren(...state.items.map(row => {
      const b = this.make(row.label, () => {
        const time = performance.now();
        if (time - (this.last.get(row.id) ?? -Infinity) < 1200) return;
        this.last.set(row.id, time);
        sendText(row.text, "", { button: row.id });
      });
      b.title = row.text;
      if (row.label !== row.text) b.setAttribute("aria-description", row.text);
      return b;
    }));
    if (!$("buttons").hidden) this.draw();
  },
  draw() {
    const rows = this.state.items;
    $("buttons-form").hidden = rows.length >= 8;
    $("buttons-list").replaceChildren(...rows.map(({ id, label, text }, i) => {
      const card = document.createElement("article"), words = document.createElement("p"), field = document.createElement("input");
      field.value = label; field.maxLength = 32; field.setAttribute("aria-label", "Name for " + text);
      words.textContent = text;
      const move = (by, title, arrow) => {
        const to = i + by;
        const b = this.make(arrow, () => this.edit({ do: "move", id, to }), "Move " + label + " " + title);
        b.disabled = !rows[to];
        return b;
      };
      card.append(words, field, this.make("Rename", () => this.edit({ do: "rename", id, label: field.value.trim() })),
        move(-1, "up", "↑"), move(1, "down", "↓"), this.make("Remove", () => {
          if (this.busy) return;
          this.close();
          sendText("Take that button off", "", { remove: id });
        }, "Remove " + label));
      return card;
    }));
  },
  async edit(change) {
    if (this.busy || !this.state || !kept.key) return false;
    const key = kept.key, wait = patience(LOOKING), note = $("buttons-status");
    this.busy = true; note.textContent = "Saving…";
    try {
      const got = await call("/api/buttons", { ...change, revision: this.state.revision }, { signal: wait.signal });
      if (key !== kept.key) return false;
      if (got.status === 401) return pairing("This device was disconnected.");
      const data = await got.json();
      if (data.items) this.show(data);
      if (!got.ok || !data.items) { note.textContent = data.error || "I couldn't save that change. Check your buttons before trying again."; return false; }
      note.textContent = "Saved. " + data.items.length + " of 8 buttons.";
      return true;
    } catch {
      note.textContent = "Check your connection and reopen Buttons to see what was saved.";
      return false;
    } finally { this.busy = false; wait.over(); }
  },
  suggest(words) {
    const tip = this.make("Make a button for “" + words + "”", () => { tip.remove(); this.open(words); });
    tip.className = "button-tip";
    atEnd(() => place(tip));
  },
};
