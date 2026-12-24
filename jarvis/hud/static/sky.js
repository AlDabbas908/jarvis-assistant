"use strict";
/* The user's notes as stars round him (jarvis/star_map.py): a cluster for each vault, a star for each note. The notes his
   answer came from light up, each with a thread of light to him. The sky is painted once and then left alone: only the few
   lit ones move, so it costs next to nothing while he talks. */

const sky = { map: null, at: new Map(), drawn: "", up: false, asked: 0, lit: "" };
const starry = () => !!hud.stage.sky && !hud.stage.panels.length && !hud.game && !core.fell && (innerWidth > 1000 || !!hud.stage.show);

function renderSky() {
  const up = starry(), was = sky.up;
  sky.up = up;
  document.body.classList.toggle("starry", up);
  if (up && !was) {
    clearTimeout(sky.gone);
    loadSky();
    if (!calm()) $("sky").animate([{ transform: "scale(.12)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 1100, easing: "cubic-bezier(.16, .84, .24, 1)" });
  }
  if (!up && was) sky.gone = setTimeout(() => { $("sky-dust").width = $("sky-dust").height = 1; $("sky-names").innerHTML = $("sky-lit").innerHTML = ""; sky.drawn = sky.lit = ""; }, 900);  // it has faded: its memory goes back
  if (up) paintSky();
}
async function loadSky() {
  if (hud.stage.show) return;  // the show supplies its own sky, including every position and name
  if (DEMO) sky.map = sky.map || demoSky();
  else {
    sky.asked = Date.now();
    try { const map = await get("/api/stars"); if (JSON.stringify(map) !== JSON.stringify(sky.map)) { sky.map = map; sky.drawn = ""; } } catch { /* server gone */ }
  }
  if (sky.up) paintSky();
}

/* The clusters stand either side of him: half of them left, half right, in as many columns as gives each the most room. */
function placeSky(vaults) {
  const spot = place($("core-spot")), x = spot.left + spot.width / 2, side = Math.min(innerWidth * 0.29, Math.max(spot.width * 0.68, Math.min(340, innerWidth * 0.2)) + 14);
  const top = 84, foot = innerHeight - 74, card = 200, song = !!hud.song;
  const most = Math.max(...vaults.map((v) => v.stars.length)), halves = [[], []];
  vaults.forEach((v, i) => halves[[0, 1, 1, 0][i % 4]].push(v));  // fullest first, so the two sides weigh about the same
  return halves.flatMap((half, right) => {
    if (!half.length) return [];
    const left = right ? x + side : 24, wide = (right ? innerWidth - 24 : x - side) - left, tall = Math.max(160, foot - top - (right ? song ? card : 0 : song ? 150 : card));
    let cols = 1, best = 0;
    for (let c = 1; c <= 4; c++) { const room = Math.min(wide / c, 1.35 * (tall / Math.ceil(half.length / c) - 26)); if (room > best) { best = room; cols = c; } }
    const rows = Math.ceil(half.length / cols), h = tall / rows;
    return half.sort((a, b) => a.name.localeCompare(b.name)).map((v, i) => {
      const row = Math.floor(i / cols), inRow = Math.min(cols, half.length - row * cols), w = wide / inRow, size = 0.6 + 0.4 * Math.sqrt(v.stars.length / most);
      const rx = Math.min(w * 0.49, h * 0.9) * size, ry = Math.min((h - 34) * 0.5, w * 0.58) * size, free = w / 2 - rx, lean = Math.sin(v.name.length * 2.4 + i * 1.9);
      return { v, x: left + w * (i % cols + 0.5) + free * 0.75 * lean, y: top + h * row + 22 + (h - 22) / 2, rx, ry };
    });
  });
}
function paintSky() {
  if (!sky.map) return;
  const css = getComputedStyle(document.body), theme = css.getPropertyValue("--theme").trim(), ink = css.getPropertyValue("--ink").trim(), spot = place($("core-spot"));
  const key = [innerWidth, innerHeight, devicePixelRatio, theme, !!hud.song, Math.round(spot.left), Math.round(spot.top), Math.round(spot.width)].join();
  if (sky.drawn !== key) {
    sky.drawn = key; sky.lit = ""; sky.at.clear();
    const c = $("sky-dust"), dpr = Math.min(devicePixelRatio || 1, 1.5), g = c.getContext("2d");
    c.width = Math.round(innerWidth * dpr); c.height = Math.round(innerHeight * dpr); g.scale(dpr, dpr);
    $("sky").style.transformOrigin = `${spot.left + spot.width / 2}px ${spot.top + spot.width / 2}px`;
    const names = [];
    for (const { v, x, y, rx, ry } of sky.map.vaults.length ? placeSky(sky.map.vaults) : []) {
      const crowd = Math.min(1, Math.sqrt(rx * ry / v.stars.length) / 7), at = v.stars.map(([, sx, sy]) => [x + sx * rx, y + sy * ry]);  // hundreds in little room: smaller ones
      const thread = v.links.reduce((sum, [a, b]) => sum + Math.hypot(at[a][0] - at[b][0], at[a][1] - at[b][1]), 1);
      g.strokeStyle = theme; g.lineWidth = 0.7; g.globalAlpha = Math.max(0.035, Math.min(0.24, 0.5 * rx * ry / thread)); g.beginPath();  // the more there are, the fainter: the stars come first
      for (const [a, b] of v.links) { g.moveTo(...at[a]); g.lineTo(...at[b]); }
      g.stroke();
      v.stars.forEach(([id, , , size], i) => {
        const r = (0.7 + size * 0.17) * (0.55 + 0.45 * crowd);
        g.fillStyle = id % 5 ? theme : ink; g.globalAlpha = 0.45 + (id % 97) / 97 * 0.55;
        g.beginPath(); g.arc(...at[i], r, 0, 7); g.fill();
        sky.at.set(id, at[i]);
      });
      names.push(`<span style="left:${x}px;top:${y - ry - 24}px">${esc(v.name)}</span>`);
    }
    $("sky-names").innerHTML = names.join("");
  }
  lightSky(spot);
}
/* The notes the answer came from. */
function lightSky(spot) {
  const used = hud.stage.sky.used || [], x = spot.left + spot.width / 2, y = spot.top + spot.width / 2, R = spot.width * 0.47, lit = JSON.stringify(used);
  if (lit === sky.lit) return;
  sky.lit = lit;
  if (!DEMO && used.some((n) => !sky.at.has(n.id)) && Date.now() - sky.asked > 5000) loadSky();  // a note newer than this map
  document.body.classList.toggle("lit", used.length > 0);
  $("sky-lit").innerHTML = used.map((n, i) => {
    const at = sky.at.get(n.id);
    if (!at) return "";
    const [sx, sy] = at, a = Math.atan2(sy - y, sx - x), ex = x + Math.cos(a) * R, ey = y + Math.sin(a) * R;
    return `<g style="--wait:${i * 0.18}s"><path pathLength="100" d="M${sx} ${sy}Q${(sx + ex) / 2 + (ex - sx) * 0.2} ${sy} ${ex} ${ey}"/><circle class="glow" cx="${sx}" cy="${sy}" r="24"/><circle class="star" cx="${sx}" cy="${sy}" r="4.5"/></g>`;
  }).join("");
  const shown = used.slice(0, 5), more = used.length - shown.length;
  $("used").hidden = !used.length;
  const heading = hud.stage.show ? "Three imaginary clues" : `Answering from ${used.length === 1 ? "one of your notes" : `${used.length} of your notes`}`;
  $("used").innerHTML = used.length ? `<h2>${heading}</h2><ul>${shown.map((n) => `<li><b title="${esc(n.name)}">${esc(n.name)}</b><small>${esc(n.vault)}</small></li>`).join("")}</ul>${more ? `<p>and ${more} more</p>` : ""}` : "";
}
addEventListener("resize", renderSky);
