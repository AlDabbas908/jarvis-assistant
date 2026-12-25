"""Little tools as a model writes them for gadgets.py, for the tests and for looking at them on his display."""

GRADES = {"name": "Grade calculator", "about": "Put in each grade and what it counts for, and it shows your average and what you need on the rest.",
"body": """<div class="cols"><div class="result"><div class="soft" id="avgLabel">Your average</div><div class="big" id="avg">–</div><div class="soft" id="done"></div></div>
<div class="stack"><div class="field"><label for="goal">Grade you want</label><input id="goal" type="number" min="0" max="1000" placeholder="90"></div><p id="need" class="soft"></p></div></div>
<table><thead><tr><th>What</th><th>Grade</th><th>Counts for %</th><th></th></tr></thead><tbody id="rows"></tbody></table>
<div class="row foot"><button id="add" type="button">Add a grade</button><button id="clear" type="button">Clear all</button></div>""",
"css": "td:nth-child(2) input,td:nth-child(3) input{max-width:110px}td:last-child{width:1%}.foot{margin-top:14px}#need{font-size:1.1rem}",
"js": """const $ = (id) => document.getElementById(id);
const num = (v) => { const n = parseFloat(String(v).replace(",", ".")); return Number.isFinite(n) ? n : null; };
let state = { goal: "", rows: [] };
if (jarvis.kept && Array.isArray(jarvis.kept.rows)) state = { goal: String(jarvis.kept.goal ?? ""), rows: jarvis.kept.rows.slice(0, 60).map((r) => ({ what: String(r?.what ?? ""), grade: String(r?.grade ?? ""), weight: String(r?.weight ?? "") })) };
while (state.rows.length < 3) state.rows.push({ what: "", grade: "", weight: "" });
const show = (n) => String(Math.round(n * 10) / 10);
function work() {
  let sum = 0, done = 0, left = 0;
  for (const r of state.rows) {
    const g = num(r.grade), w = num(r.weight);
    if (w === null || w <= 0) continue;
    if (g === null) left += w; else { sum += g * w; done += w; }
  }
  $("avg").textContent = done ? show(sum / done) : "–";
  $("done").textContent = done ? `from ${show(done)}% of the course` : "Put in a grade and what it counts for";
  const goal = num(state.goal), rest = Math.max(left, 100 - done), need = $("need");
  need.className = "soft";
  if (goal === null || !done) need.textContent = "";
  else if (rest <= 0) { need.textContent = sum / done >= goal ? "You have it." : "Nothing is left to raise it with."; }
  else {
    const n = (goal * (done + rest) - sum) / rest;
    need.textContent = n <= 0 ? "You have it, whatever comes." : `You need ${show(n)} on average in the other ${show(rest)}%.`;
    need.className = n > 100 ? "bad" : "good";
  }
}
function save() { jarvis.save(state); }
function draw() {
  $("goal").value = state.goal;
  $("rows").replaceChildren(...state.rows.map((r, i) => {
    const tr = document.createElement("tr");
    for (const [k, label, hint] of [["what", "What", ["Coursework", "Midterm", "Final exam"][i] || ""], ["grade", "Grade", ["88", "92", ""][i] || ""], ["weight", "Counts for, in percent", ["30", "30", "40"][i] || ""]]) {
      const td = document.createElement("td"), box = document.createElement("input");
      box.type = "text"; box.value = r[k]; box.placeholder = hint; box.setAttribute("aria-label", `${label}, line ${i + 1}`);
      if (k !== "what") box.inputMode = "decimal";
      box.addEventListener("input", () => { r[k] = box.value; work(); save(); });
      td.append(box); tr.append(td);
    }
    const td = document.createElement("td"), x = document.createElement("button");
    x.type = "button"; x.textContent = "×"; x.setAttribute("aria-label", `Remove line ${i + 1}`);
    x.addEventListener("click", () => { state.rows.splice(i, 1); if (!state.rows.length) state.rows.push({ what: "", grade: "", weight: "" }); draw(); save(); });
    td.append(x); tr.append(td);
    return tr;
  }));
  work();
}
$("goal").addEventListener("input", () => { state.goal = $("goal").value; work(); save(); });
$("add").addEventListener("click", () => { state.rows.push({ what: "", grade: "", weight: "" }); draw(); save(); $("rows").lastElementChild.querySelector("input").focus(); });
let sure = 0;
$("clear").addEventListener("click", () => {
  if (Date.now() - sure > 3000) { sure = Date.now(); $("clear").textContent = "Press again to clear"; setTimeout(() => { $("clear").textContent = "Clear all"; }, 3000); return; }
  sure = 0; state = { goal: "", rows: [0, 1, 2].map(() => ({ what: "", grade: "", weight: "" })) }; $("clear").textContent = "Clear all"; draw(); save();
});
draw();
function check() {
  state = { goal: "", rows: [] }; draw();
  if ($("avg").textContent !== "–") return "an empty one shows an average";
  state = { goal: "90", rows: [{ what: "a", grade: "80", weight: "30" }, { what: "b", grade: "90", weight: "20" }] }; draw();
  if ($("avg").textContent !== "84") return `80 at 30% and 90 at 20% is 84, not ${$("avg").textContent}`;
  if (!$("need").textContent.includes("You need 96 ")) return `96 is needed in the rest, not: ${$("need").textContent}`;
  state.rows[0].weight = "-5"; draw();
  return $("avg").textContent === "90" ? "" : "a negative weight counts";
}"""}

PICKER = {"name": "Name picker", "about": "Type the names, one on a line, and press Spin.",
"body": """<div class="cols"><div class="stack"><div class="field"><label for="names">Names, one on a line</label><textarea id="names" rows="9" placeholder="Name one&#10;Name two"></textarea></div>
<label class="row"><input type="checkbox" id="out"> Take out whoever is picked</label></div>
<div class="stack mid"><canvas id="wheel" width="720" height="720" role="img" aria-label="The wheel"></canvas><div class="row"><button class="main" id="spin" type="button">Spin</button></div><div class="big" id="who" aria-live="polite"></div></div></div>""",
"css": ".mid{justify-items:center;text-align:center}#wheel{width:min(100%,340px)}#who{min-height:1.1em;font-size:2.4rem}",
"js": """const $ = (id) => document.getElementById(id), pen = $("wheel").getContext("2d");
let turn = 0, going = false;
const names = () => $("names").value.split("\\n").map((s) => s.trim()).filter(Boolean).slice(0, 200);
$("names").value = typeof jarvis.kept.names === "string" ? jarvis.kept.names : "";
$("out").checked = jarvis.kept.out === true;
const save = () => jarvis.save({ names: $("names").value.slice(0, 8000), out: $("out").checked });
function draw() {
  const all = names(), n = Math.max(1, all.length), look = getComputedStyle(document.documentElement), c = (k) => look.getPropertyValue(k).trim(), R = 340;
  pen.clearRect(0, 0, 720, 720); pen.save(); pen.translate(360, 360);
  for (let i = 0; i < n; i++) {
    const a = turn + i * 2 * Math.PI / n, b = a + 2 * Math.PI / n;
    pen.beginPath(); pen.moveTo(0, 0); pen.arc(0, 0, R, a, b); pen.closePath();
    pen.fillStyle = i % 2 ? c("--wash") : "transparent"; pen.fill(); pen.strokeStyle = c("--theme"); pen.lineWidth = 2; pen.stroke();
    if (all[i] && n <= 40) { pen.save(); pen.rotate((a + b) / 2); pen.textAlign = "right"; pen.textBaseline = "middle"; pen.fillStyle = c("--ink"); pen.font = `${Math.min(34, 760 / n + 10)}px sans-serif`; pen.fillText(all[i].slice(0, 16), R - 18, 0); pen.restore(); }
  }
  pen.restore(); pen.fillStyle = c("--theme"); pen.beginPath(); pen.moveTo(720, 340); pen.lineTo(720, 380); pen.lineTo(682, 360); pen.fill();
}
const picked = (all, at) => all[Math.floor((((-at % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)) / (2 * Math.PI) * all.length) % all.length];
function end() { const all = names(), who = picked(all, turn); $("who").textContent = who; going = false; if ($("out").checked) { const i = all.indexOf(who); all.splice(i, 1); $("names").value = all.join("\\n"); save(); } }
function spin() {
  if (going) return;
  if (!names().length) { $("who").textContent = "Add some names"; return; }
  going = true; $("who").textContent = "";
  const from = turn, to = turn + 10 + Math.random() * 2 * Math.PI, still = matchMedia("(prefers-reduced-motion: reduce)").matches, began = performance.now();
  if (still) { turn = to; draw(); return end(); }
  const step = (t) => { const p = Math.min(1, (t - began) / 2600); turn = from + (to - from) * (1 - (1 - p) ** 3); draw(); if (p < 1) requestAnimationFrame(step); else end(); };
  requestAnimationFrame(step);
}
$("spin").addEventListener("click", spin); $("names").addEventListener("input", () => { draw(); save(); }); $("out").addEventListener("change", save);
draw();
function check() {
  $("names").value = ""; spin(); if ($("who").textContent !== "Add some names") return "spinning with no names does something";
  const all = ["a", "b", "c", "d"];
  if (picked(all, 0) !== "a" || picked(all, -Math.PI / 2 - 0.1) !== "b") return "the pointer and the name don't agree";
  $("names").value = "a\\n\\nb"; draw(); return names().length === 2 ? "" : "empty lines count as names";
}"""}
