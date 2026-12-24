"use strict";
/* The weather panel: the day as a curve, midnight to midnight, with one line about it.
   The line comes from weather_advice.py, which reads the same hours the curve is drawn from. */

const CURVE = { warm: 26, cool: 56, rain: 66, ground: 100 };  // where the two curves run, in % of the height
const clockAt = (h) => `${String(h % 24).padStart(2, "0")}:00`;
const hourOf = (t, otherwise) => t ? +t.slice(0, 2) + t.slice(3, 5) / 60 : otherwise;
/* the date and the hour it is there now, whatever this computer's clock says */
function wxNow(w) {
  const d = new Date(Date.now() + (w.offset ?? -new Date().getTimezoneOffset() * 60) * 1000);
  return { date: d.toISOString().slice(0, 10), hour: d.getUTCHours() + d.getUTCMinutes() / 60 };
}
/* A smooth line through points a fixed step apart that never goes above or below them (monotone cubic). */
function through(points) {
  const n = points.length, rise = points.slice(1).map((p, i) => (p[1] - points[i][1]) / (p[0] - points[i][0]));
  const slope = points.map((_, i) => {
    const a = rise[i - 1] ?? rise[i], b = rise[i] ?? rise[i - 1];
    return a * b <= 0 ? 0 : 2 * a * b / (a + b);
  });
  return (x) => {
    let i = 0;
    while (i < n - 2 && x > points[i + 1][0]) i++;
    const [x0, y0] = points[i], [x1, y1] = points[i + 1], h = x1 - x0, t = Math.max(0, Math.min(1, (x - x0) / h)), u = 1 - t;
    return y0 * (1 + 2 * t) * u * u + slope[i] * h * t * u * u + y1 * t * t * (3 - 2 * t) - slope[i + 1] * h * t * t * u;
  };
}
/* The curve for one day, as { html, warm } (warm gives its height at an hour), or null without enough hours. */
function wxCurve(d) {
  const hours = (d.hours || []).filter((h) => h.temp != null), wet = hours.filter((h) => h.rain != null);
  if (hours.length < 6) return null;
  const temps = hours.map((h) => h.temp), hi = Math.max(...temps), lo = Math.min(...temps);
  const span = Math.max(hi - lo, 8), top = hi + (span - (hi - lo)) / 2;  // a day that hardly changes looks like one
  const Y = (t) => CURVE.warm + (top - t) / span * (CURVE.cool - CURVE.warm), R = (r) => CURVE.ground - r / 100 * (CURVE.ground - CURVE.rain), X = (h) => h / 24 * 100;
  const line = (f, from, to) => { let p = ""; for (let h = from; h <= to; h += 0.25) p += `${p ? "L" : "M"}${X(h).toFixed(2)} ${f(h).toFixed(2)}`; return p; };
  const first = hours[0].hour, last = hours[hours.length - 1].hour, warm = through(hours.map((h) => [h.hour, Y(h.temp)]));
  const rain = wet.length > 5 ? through(wet.map((h) => [h.hour, R(h.rain)])) : null;
  const up = hourOf(d.sunrise, null), down = hourOf(d.sunset, null);
  const hot = hours.find((h) => h.temp === hi), cold = hours.find((h) => h.temp === lo);
  const told = d.advice && d.advice.rain_at != null ? wet.find((h) => h.hour === d.advice.rain_at) : null;
  const most = told || wet.reduce((a, h) => !a || h.rain > a.rain ? h : a, null);
  const near = (h) => Math.max(3, Math.min(97, X(h)));
  const mark = (cls, h, y, text) => `<span class="mark ${cls}" style="left:${near(h)}%;top:${y}%" data-hour="${h}">${text}</span>`;
  const html = `<div class="curve" role="img" aria-label="${esc(`${Math.round(lo)}° to ${Math.round(hi)}°, warmest at ${clockAt(hot.hour)}${most && most.rain >= 20 ? `, ${most.rain}% chance of rain at ${clockAt(most.hour)}` : ""}`)}">` +
    `${up != null && down != null ? `<i class="daylight" style="left:${X(up)}%;right:${100 - X(down)}%"></i>` : ""}` +
    `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="curve-rain" x1="0" y1="0" x2="0" y2="1"><stop class="deep"/><stop class="thin" offset="1"/></linearGradient></defs>` +
    `${rain ? `<path class="rain" d="${line(rain, wet[0].hour, wet[wet.length - 1].hour)}L${X(wet[wet.length - 1].hour)} 100L${X(wet[0].hour)} 100Z"/>` : ""}<path class="line" d="${line(warm, first, last)}"/></svg>` +
    `${up != null ? `<span class="mark sun rise" style="left:${X(up)}%">Sunrise ${d.sunrise}</span>` : ""}${down != null ? `<span class="mark sun set" style="left:${X(down)}%">Sunset ${d.sunset}</span>` : ""}` +
    mark("high", hot.hour, Y(hi), `${Math.round(hi)}°`) + (Math.round(hi) > Math.round(lo) ? mark("low", cold.hour, Y(lo), `${Math.round(lo)}°`) : "") +
    (most && most.rain >= 20 ? mark("wet", most.hour, R(most.rain), `${most.rain}% rain`) : "") +
    '<span class="curve-now" hidden><b>Now</b><i></i></span>' +
    hours.map((h) => `<span class="hit" style="left:${X(h.hour - 0.5)}%;width:${X(1)}%"><i style="top:${Y(h.temp)}%"></i><em style="top:${Y(h.temp)}%"${h.hour > 12 ? ' class="before"' : ""}>${clockAt(h.hour)} <b>${Math.round(h.temp)}°</b> ${esc(h.text.toLowerCase())}${h.rain == null ? "" : `, ${h.rain}% chance of rain`}</em></span>`).join("") +
    `</div><div class="curve-hours" aria-hidden="true">${[0, 6, 12, 18, 24].map((h) => `<span style="left:${X(h)}%">${clockAt(h)}</span>`).join("")}</div>`;
  return { html, warm };
}
/* "Now" moves along without the curve being drawn again. */
function wxMark(body, curve, hour) {
  const now = body.querySelector(".curve-now");
  if (!now) return;
  now.hidden = hour == null;
  const box = now.parentElement, beside = (el, from, to) => hour != null && +el.dataset.hour > hour - from && +el.dataset.hour < hour + to;
  for (const el of box.querySelectorAll(".mark[data-hour]")) {  // a figure the line would run through stands beside it
    const by = beside(el, 1.4, 1.4) && !el.matches(".low"), under = beside(el, 1.4, 1.4) && el.matches(".low");
    el.classList.toggle("after", (by || under) && +el.dataset.hour >= hour && +el.dataset.hour < 22);
    el.classList.toggle("ahead", (by || under) && !(+el.dataset.hour >= hour && +el.dataset.hour < 22));
  }
  const at = (el) => parseFloat(el.style.left) / 100 * 24, rise = box.querySelector(".rise"), set = box.querySelector(".set"), wide = box.clientWidth < 560 ? 7 : 4;
  if (rise) rise.classList.toggle("flip", hour != null && hour <= at(rise) && hour > at(rise) - wide);
  if (set) set.classList.toggle("flip", at(set) > 24 - wide || (hour != null && hour >= at(set) && hour < at(set) + wide));
  if (hour == null) return;
  now.style.left = `${hour / 24 * 100}%`;
  now.querySelector("b").style.marginLeft = `${Math.max(0, 1 - hour) * 16 - Math.max(0, hour - 23) * 16}px`;  // not off the edge
  now.querySelector("i").style.top = `${curve.warm(hour)}%`;
}
PANEL.weather = (stage) => {
  const place = (stage.forecast || {}).place || "", w = place ? (data.away && data.away.asked === place ? data.away : null) : data.weather;
  if (!w || w.error) return { title: "Weather", html: `<p class="empty">${esc(w ? w.error : "Checking the sky.")}</p>` };
  const days = w.days || [], now = wxNow(w), today = Math.max(0, days.findIndex((d) => d.date === now.date));
  const wanted = days.findIndex((d) => d.date === (data.wxDay || (stage.forecast || {}).day)), at = wanted < today ? today : wanted;
  const d = days[at], where = w.place || "your area", day = (x, long) => new Date(x.date + "T12:00").toLocaleDateString(undefined, { weekday: long ? "long" : "short" });
  const live = at === today || !d, curve = d ? wxCurve(d) : null, tip = d && d.advice;
  const cells = days.slice(today).map((x, i) => `<button type="button" data-day="${esc(x.date)}" aria-pressed="${x === d}" title="${esc(x.text)}"><span>${i ? esc(day(x)) : "Today"}</span>${svg(wxIcon(x.icon), 64)}` +
    `<span><b>${Math.round(x.max)}°</b> <small>${Math.round(x.min)}°</small></span></button>`).join("");
  const said = tip ? `<p class="tip">${esc(tip.line)}</p><p>${esc(tip.detail)}</p>` : `<p>${esc(live ? w.text : d.text)}</p>`;
  return {
    title: `${live ? "Today" : day(d, true)} in ${where}`,
    side: live ? `${w.text}, feels like ${Math.round(w.feels)}°, wind ${Math.round(w.wind)} km/h` : `${d.text}, ${Math.round(d.min)}° to ${Math.round(d.max)}°`,
    html: `<div class="wx">${curve ? "" : svg(wxIcon(live ? w.icon : d.icon, !live || w.is_day), 64)}<strong>${Math.round(live ? w.temp : d.max)}°</strong><div>${said}</div></div>` +
      `${curve ? curve.html : ""}${days.length > 1 ? `<div class="days">${cells}</div>` : ""}`,
    after: curve && ((body) => wxMark(body, curve, live ? now.hour : null)),
  };
};
