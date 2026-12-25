"use strict";
/* The map a mission shows once it is near enough to be one: land and sea, borders, roads and towns, all from atlas.json on this computer
   (tools/atlas.py). It lies under the light of solid.js, in the same place and turned the same way, and is only drawn again when that moves. */

const Atlas = (() => {
  const RAD = Math.PI / 180, CELL = 10, opened = new Map();
  let all = null, asked = false, drawn = "";

  /* the lines of a cell, as lon and lat in turn (Google's encoded polylines, in thousandths of a degree) */
  function read(text) {
    const out = []; let at = 0, x = 0, y = 0;
    const step = () => { let v = 0, shift = 0, c; do { c = text.charCodeAt(at++) - 63; v |= (c & 31) << shift; shift += 5; } while (c >= 32); return v & 1 ? ~(v >> 1) : v >> 1; };
    while (at < text.length) { x += step(); y += step(); out.push(x / 1000, y / 1000); }
    return out;
  }
  /* The side of a cell is a curve on the globe: in short steps, or the land of two cells would not meet. */
  function shut(l) {
    const out = [];
    for (let i = 0; i < l.length; i += 2) {
      const k = (i + 2) % l.length, [x, y, u, v] = [l[i], l[i + 1], l[k], l[k + 1]], n = x === u && x % CELL === 0 || y === v && y % CELL === 0 ? Math.ceil(Math.hypot(u - x, v - y) * 4) : 1;
      for (let s = 0; s < n; s++) out.push(x + (u - x) * s / n, y + (v - y) * s / n);
    }
    return out;
  }
  function cell(i, j) {
    const key = `${((i + 18) % 36 + 36) % 36 - 18},${j}`;
    if (!opened.has(key)) {
      const c = all.cells[key] || {};
      if (opened.size > 60) opened.clear();
      opened.set(key, { ...Object.fromEntries(["land", "lakes", "borders", "roads", "main"].map((k) => [k, (c[k] || []).map(read).map((l) => k === "land" || k === "lakes" ? shut(l) : l)])), towns: c.towns || [] });
    }
    return opened.get(key);
  }
  /* where a place is on the page of radius R, seen from right above lon, lat: the same as the globe's */
  function flat(lon, lat, scale) {
    const s = Math.sin(lat * RAD), c = Math.cos(lat * RAD);
    return (x, y) => { const a = (x - lon) * RAD, p = y * RAD, cp = Math.cos(p); return [scale * cp * Math.sin(a), -scale * (c * Math.sin(p) - s * cp * Math.cos(a)), s * Math.sin(p) + c * cp * Math.cos(a)]; };
  }
  const nice = (km) => { const ten = 10 ** Math.floor(Math.log10(km)); return ten * [5, 2, 1].find((k) => k * ten <= km); };

  return {
    get ready() { return !!all; },
    async load(then) {
      if (all || asked) return;
      asked = true;
      try { all = await (await fetch("atlas.json")).json(); drawn = ""; then(); } catch { asked = false; }
    },
    forget() { opened.clear(); drawn = ""; const c = $("atlas"); c.style.opacity = 0; c.width = c.height = 1; },
    /* shown: 0 to 1. taken: boxes [left, top, right, bottom] about the middle that its names leave free. but: names that are there already. */
    draw({ lon, lat, zoom, x, y, r, swell, shown, taken, but }) {
      const c = $("atlas"), dpr = Math.min(devicePixelRatio || 1, 2);
      if (!all || shown <= 0) { c.style.opacity = 0; return; }
      c.style.opacity = shown; c.style.transform = `translate(${x - r}px, ${y - r}px) scale(${swell})`;
      const tone = core.tones[1].map(Math.round), key = [lon.toFixed(5), lat.toFixed(5), zoom.toFixed(3), r.toFixed(1), dpr, tone, JSON.stringify(taken)].join(" ");
      if (key === drawn) return;
      drawn = key;
      const px = Math.round(r * 2 * dpr), g = c.getContext("2d");
      if (c.width !== px) { c.width = c.height = px; c.style.width = c.style.height = `${r * 2}px`; }
      const at = flat(lon, lat, r * zoom), far = Math.asin(Math.min(1, 1 / zoom)) / RAD, wide = Math.min(180, far / Math.max(0.1, Math.cos(Math.min(89, Math.abs(lat) + far) * RAD)));
      const cells = [], theme = (a, k = 1) => `rgba(${tone.map((v) => Math.round(v * k + 255 * (1 - k)))},${a})`;
      for (let i = Math.floor((lon - wide) / CELL); i <= Math.floor((lon + wide) / CELL); i++) for (let j = Math.floor((lat - far) / CELL); j <= Math.floor((lat + far) / CELL); j++) cells.push(cell(i, j));
      const path = (line, close) => { for (let i = 0; i < line.length; i += 2) { const p = at(line[i], line[i + 1]); if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); } if (close) g.closePath(); };
      const lines = (kind, colour, width, dash = []) => { g.beginPath(); for (const q of cells) for (const l of q[kind]) path(l); g.strokeStyle = colour; g.lineWidth = width; g.setLineDash(dash); g.stroke(); g.setLineDash([]); };
      g.setTransform(dpr, 0, 0, dpr, r * dpr, r * dpr); g.clearRect(-r, -r, 2 * r, 2 * r); g.lineJoin = g.lineCap = "round";
      g.save(); g.beginPath(); g.arc(0, 0, r, 0, 7); g.clip();
      g.fillStyle = "#0c2f49"; g.fillRect(-r, -r, 2 * r, 2 * r);  // the sea
      /* the shore: only the edges that are real, not where a cell ends */
      const shore = (kind) => { g.beginPath(); for (const q of cells) for (const l of q[kind]) for (let i = 0; i < l.length; i += 2) {
        const k = (i + 2) % l.length, edge = (n) => l[i + n] === l[k + n] && l[i + n] % CELL === 0; if (edge(0) || edge(1)) continue;
        const p = at(l[i], l[i + 1]), n = at(l[k], l[k + 1]); g.moveTo(p[0], p[1]); g.lineTo(n[0], n[1]); } };
      shore("land"); g.strokeStyle = "rgba(90,180,235,.16)"; g.lineWidth = 16; g.stroke(); g.strokeStyle = "rgba(120,200,245,.2)"; g.lineWidth = 7; g.stroke();  // shallow water
      g.beginPath(); for (const q of cells) for (const l of q.land) path(l, true); g.fillStyle = g.strokeStyle = "#352d23"; g.fill("evenodd"); g.lineWidth = 1.2; g.stroke();
      g.beginPath(); for (const q of cells) for (const l of q.lakes) path(l, true); g.fillStyle = "#0c2f49"; g.fill();
      for (const kind of ["lakes", "land"]) { shore(kind); g.strokeStyle = kind === "land" ? "#8fd0f2" : "rgba(143,208,242,.6)"; g.lineWidth = kind === "land" ? 1.8 : 1; g.stroke(); }
      lines("borders", "rgba(255,255,255,.55)", 1.4, [8, 5, 1.5, 5]);
      if (zoom > 14) lines("roads", theme(Math.min(0.5, 0.14 + zoom / 260)), zoom > 60 ? 1.6 : 1);
      if (zoom > 7) { lines("main", "rgba(20,14,8,.8)", zoom > 40 ? 5 : 3); lines("main", theme(0.9, 0.85), zoom > 40 ? 2.6 : 1.5); }
      /* names, the biggest first, and none over another */
      const full = taken.map((b) => [...b]), size = (k) => k * (parseFloat(getComputedStyle(document.querySelector(".errand-board") || document.body).fontSize) || 17) / 17;
      const say = (text, px2, py, font, colour, dot) => {
        g.font = `${font} "Saira", "Segoe UI", sans-serif`;
        const w = g.measureText(text).width, h = parseFloat(font.match(/([\d.]+)px/)[1]);
        for (const [left, up] of dot ? [[px2 + 8, py], [px2 - 8 - w, py], [px2 - w / 2, py - h], [px2 - w / 2, py + h]] : [[px2 - w / 2, py]]) {
          const b = [left - 4, up - h * 0.7, left + w + 4, up + h * 0.7];
          if ([[b[0], b[1]], [b[2], b[1]], [b[0], b[3]], [b[2], b[3]]].some((p) => Math.hypot(...p) > r * 0.97) || full.some((q) => b[0] < q[2] && b[2] > q[0] && b[1] < q[3] && b[3] > q[1])) continue;
          full.push(b); if (dot) { g.beginPath(); g.arc(px2, py, 2.6, 0, 7); g.fillStyle = "#fff"; g.fill(); }
          g.textBaseline = "middle"; g.lineWidth = 4; g.strokeStyle = "rgba(10,12,16,.85)"; g.strokeText(text, left, up); g.fillStyle = colour; g.fillText(text, left, up);
          return true;
        }
        return false;
      };
      g.letterSpacing = "3px";
      for (const [name, nx, ny, sea] of all.names) { const p = at(nx, ny); if (p[2] > 0 && Math.hypot(p[0], p[1]) < r) say(sea ? name : name.toUpperCase(), p[0], p[1], sea ? `italic 400 ${size(14)}px` : `600 ${size(15)}px`, sea ? "#8fd0f2" : "rgba(255,255,255,.62)"); }
      g.letterSpacing = "0px";
      const small = zoom > 150 ? 10 : zoom > 70 ? 9 : zoom > 35 ? 8 : zoom > 16 ? 6 : 4, most = 14; let n = 0;
      const towns = cells.flatMap((q) => q.towns).filter((t) => (t[3] <= small || zoom > 60) && !but.includes(t[0])).map((t) => [t, at(t[1], t[2])]).filter(([, p]) => p[2] > 0 && Math.hypot(p[0], p[1]) < r * 0.95).sort((a, b) => a[0][3] - b[0][3]);
      for (const [t, p] of towns) { if (n >= most) break; if (say(t[0], p[0], p[1], `${t[3] < 7 ? 500 : 400} ${size(t[3] < 7 ? 15 : 14)}px`, "#e9e2d6", true)) n += 1; }
      g.restore();
      /* how far things are */
      const km = nice(6371 / zoom * 0.55), long = km / 6371 * zoom * r, foot = r * 0.86;
      g.lineWidth = 5; for (const [colour, width] of [["rgba(10,12,16,.8)", 5], ["#fff", 2]]) { g.strokeStyle = colour; g.lineWidth = width; g.beginPath(); g.moveTo(-long / 2, foot - 5); g.lineTo(-long / 2, foot); g.lineTo(long / 2, foot); g.lineTo(long / 2, foot - 5); g.stroke(); }
      say(`${km.toLocaleString("en")} km`, 0, foot - 13, `500 ${size(14)}px`, "#fff");
    },
  };
})();
