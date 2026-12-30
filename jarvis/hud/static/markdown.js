"use strict";
/* Text as he writes it (simple markdown, charts, lists to tick) made into HTML, for his window and the phone page. */

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// In an Arabic paragraph, keep a label like (Lab ٢) together without adding
// direction controls to the text people copy or to the underlying file name.
function isolateLabels(root) {
  if (!/[\u0600-\u06ff]/.test(root.textContent)) return;
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nodes = [];
  while (walk.nextNode()) if (!walk.currentNode.parentElement.closest("bdi, pre, code")) nodes.push(walk.currentNode);
  for (const node of nodes) {
    const parts = node.data.split(/([(\[][A-Za-z][A-Za-z .#_-]*[0-9٠-٩۰-۹]+[)\]])/);
    if (parts.length > 1) node.replaceWith(...parts.map((part, i) => {
      if (!(i % 2)) return part;
      const label = document.createElement("bdi");
      label.dir = "ltr"; label.textContent = part;
      return label;
    }));
  }
}

const STEP_ICON = {
  todo: '<circle cx="12" cy="12" r="7"/>', doing: '<path d="M12 4a8 8 0 1 1-8 8"/>', done: '<path d="M5 13l4.5 4.5L19 7"/>',
  waiting: '<circle cx="12" cy="12" r="8"/><path d="M12 8v5M12 16v.1"/>', failed: '<path d="M6 6l12 12M18 6L6 18"/>', skipped: '<path d="M6 12h12"/>',
};
const svg = (inner, box = 24) => `<svg viewBox="0 0 ${box} ${box}" aria-hidden="true">${inner}</svg>`;

/* Simple markdown, safely: everything is escaped first, and links are shown as text. */
function inline(s) {
  return esc(s).replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/(^|[\s(])[*_]([^*_\s][^*_]*)[*_](?=$|[\s).,;:!?])/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\([^)\s]+\)/g, "$1");
}
/* A chart block: "bar" or "line" and the unit, then "label: number" lines. Null if it isn't one. With "time" as the unit the numbers are minutes. */
const hours = (v) => [[Math.floor(Math.round(v) / 60), "h"], [Math.round(v) % 60, "min"]].filter(([n]) => n).map((p) => p.join(" ")).join(" ") || "0 min";
function chart(lines) {
  const [, kind, unit] = /^\s*(bar|line)?\b\s*(.*)$/i.exec(lines[0] || "") || [], points = [];
  for (const l of lines.slice(kind ? 1 : 0)) {
    const m = /^\s*(.+?)\s*[:|]\s*(-?[\d,]*\.?\d+)\s*\D*$/.exec(l);
    if (m) points.push([m[1], parseFloat(m[2].replace(/,/g, ""))]);
  }
  const u = kind ? unit.trim() : "", money = /^[A-Z]{3}$/.test(u);
  if (points.length < 2 && !(points.length && money && kind === "bar")) return null;
  const num = (v) => v.toLocaleString(undefined, { maximumFractionDigits: money ? 3 : 2 });
  const fig = (v) => esc(u === "time" ? hours(v) : /^[$£€]$/.test(u) ? `${v < 0 ? "-" : ""}${u}${num(Math.abs(v))}` : num(v) + (u && !/^[%°]/.test(u) ? " " : "") + u);
  const all = points.map((p) => p[1]), told = points.map(([l, v]) => `${esc(l)} ${fig(v)}`).join(", ");
  if ((kind || "bar").toLowerCase() === "bar") {
    const lo = Math.min(0, ...all), span = Math.max(u === "%" && Math.max(...all) <= 100 ? 100 : 0, ...all) - lo || 1, at = (v) => (v - lo) / span * 100;
    return `<div class="bars" role="img" aria-label="${told}">${points.map(([l, v]) => `<span>${esc(l)}</span>` +
      `<span class="track"><i class="${v < 0 ? "minus" : ""}" style="left:${at(Math.min(0, v))}%;width:${Math.abs(v) / span * 100}%"></i></span><b>${fig(v)}</b>`).join("")}</div>`;
  }
  const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo || Math.abs(hi) || 1) * 0.12, step = Math.ceil(points.length / 7), end = points.length - 1;
  const X = (i) => i / end * 100, Y = (v) => (hi + pad - v) / (hi - lo + 2 * pad) * 100;
  const path = points.map(([, v], i) => `${i ? "L" : "M"}${X(i).toFixed(2)} ${Y(v).toFixed(2)}`).join("");
  const label = (i) => i === end || (i % step === 0 && end - i >= step);
  return `<div class="trend"><div class="scale"><span style="top:${Y(hi)}%">${fig(hi)}</span>${hi > lo ? `<span style="top:${Y(lo)}%">${fig(lo)}</span>` : ""}</div>` +
    `<div class="plot" role="img" tabindex="0" aria-label="${told}"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path class="grid" d="M0 ${Y(hi)}H100M0 ${Y(lo)}H100"/><path class="area" d="${path}L100 100L0 100Z"/><path class="line" d="${path}"/></svg>` +
    points.map(([l, v], i) => `<span class="hit" style="left:${X(i) - 50 / end}%;width:${100 / end}%"><i style="top:${Y(v)}%"></i><em style="top:${Y(v)}%"${i > end / 2 ? ' class="before"' : ""}>${esc(l)} <b>${fig(v)}</b></em></span>`).join("") +
    `</div><div class="ends">${points.map(([l], i) => label(i) ? `<span style="left:${X(i)}%">${esc(l)}</span>` : "").join("")}</div></div>`;
}
let ticks = 0;  // the number of each "- [ ]" line, as Stage.tick counts them
function item1(t) {
  const m = /^\[([ xX])\]\s+(.*)/.exec(t);
  if (!m) return `<li>${inline(t)}</li>`;
  const on = m[1] !== " ";
  return `<li class="tick"><button type="button" role="checkbox" aria-checked="${on}" data-tick="${ticks++}">${svg(on ? STEP_ICON.done : "")}<span>${inline(m[2])}</span></button></li>`;
}
function md(text) {
  ticks = 0;
  const lines = String(text || "").replace(/\r/g, "").split("\n"), out = [];
  const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (/^\s*```/.test(l)) {
      const code = [], drawn = /^\s*```\s*chart\b/i.test(l);
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
      i++; out.push((drawn && chart(code)) || `<pre><code>${esc(code.join("\n"))}</code></pre>`); continue;
    }
    if (l.includes("|") && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || "") && lines[i + 1].includes("|")) {
      const head = cells(l), rows = [];
      for (i += 2; i < lines.length && lines[i].includes("|"); i++) rows.push(cells(lines[i]));
      out.push(`<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>` +
        rows.map((r) => `<tr>${head.map((_, n) => `<td>${inline(r[n] || "")}</td>`).join("")}</tr>`).join("") + "</tbody></table>");
      continue;
    }
    const item = /^\s*([-*•]|\d+[.)])\s+/;
    if (item.test(l)) {
      const numbered = /^\s*\d/.test(l), items = [], first = parseInt(l, 10);
      for (; i < lines.length && item.test(lines[i]) && /^\s*\d/.test(lines[i]) === numbered; i++) items.push(lines[i].replace(item, ""));
      const tag = numbered ? "ol" : "ul";
      out.push(`<${tag}${numbered && first > 1 ? ` start="${first}"` : ""}>${items.map(item1).join("")}</${tag}>`); continue;
    }
    const h = /^\s*#{1,6}\s+(.*)/.exec(l);
    if (h) { out.push(`<h3>${inline(h[1])}</h3>`); i++; continue; }
    if (/^\s*([-*_])\1{2,}\s*$/.test(l)) { out.push("<hr>"); i++; continue; }
    if (!l.trim()) { i++; continue; }
    const para = [];
    for (; i < lines.length && lines[i].trim() && !item.test(lines[i]) && !/^\s*(```|#{1,6}\s)/.test(lines[i]); i++) para.push(inline(lines[i]));
    out.push(`<p>${para.join("<br>")}</p>`);
  }
  return out.join("");
}
