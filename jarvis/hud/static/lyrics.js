"use strict";
/* The words of the song that is on, in light over him (jarvis/lyrics.py). The line being sung is large and fills with
   his colour; the ones around it wait. Where the song is comes from the Now Playing panel. Nothing runs between two lines
   but the browser's own animations: the next look is set for when the next line starts. */

const lyr = { on: false, state: "", lines: [], shift: 0, drawn: "", at: -2, up: false, next: 0, fill: null };
const SOON = 0.15;  // a line starts to move up this much early, so that it is there when it is sung
const NO_WORDS = { looking: "Looking for the lyrics", none: "No lyrics found for this one", untimed: "These lyrics have no timing", instrumental: "Instrumental", offline: "Can't reach the lyrics site. Check your connection." };

function setLyrics(l) {
  Object.assign(lyr, { on: !!(l && l.on), state: (l && l.state) || "", lines: (l && l.lines) || [], shift: (l && l.shift) || 0 });
  renderLyrics();
}
const lyricsUp = () => !document.body.classList.contains("centre") && lyr.on && lyr.lines.length > 0 && !!hud.song && hud.song.position != null && !hud.stage.panels.length && !hud.stage.paper && !hud.stage.sky && !hud.game && !core.fell && !inFilm();
const sungAt = () => { const s = hud.song; return s.position + (s.playing ? (performance.now() - s.since) / 1000 : 0) + lyr.shift; };

function renderLyrics() {
  const box = $("lyrics"), up = lyricsUp(), note = lyr.on && hud.song ? NO_WORDS[lyr.state] || "" : "";
  $("song-words").hidden = !note;
  if ($("song-words").textContent !== note) $("song-words").textContent = note;
  clearTimeout(lyr.next);
  if (up !== lyr.up) { lyr.up = up; document.body.classList.toggle("lyrical", up); }
  box.hidden = !up;
  if (!up) { if (lyr.fill) lyr.fill.cancel(); lyr.fill = null; lyr.at = -2; return; }
  const words = JSON.stringify(lyr.lines);
  if (words !== lyr.drawn) {
    lyr.drawn = words; lyr.at = -2;
    $("lyric-lines").replaceChildren(...lyr.lines.map(([, text]) => {
      const li = document.createElement("li"), said = document.createElement("span");
      said.textContent = text || "• • •"; li.dataset.said = said.textContent; li.classList.toggle("rest", !text); li.dir = "auto"; li.append(said);
      return li;
    }));
  }
  const spot = place($("core-spot"));
  box.style.left = `${spot.left + spot.width / 2}px`; box.style.top = `${spot.top + spot.width / 2}px`;
  const now = sungAt(), size = `${innerWidth}x${innerHeight}`;
  let at = -1;
  while (at + 1 < lyr.lines.length && lyr.lines[at + 1][0] <= now + SOON) at++;
  if (at !== lyr.at || size !== lyr.size) { lyr.size = size; standLyrics(at); }
  fillLyric(now);
  if (hud.song.playing && at + 1 < lyr.lines.length) lyr.next = setTimeout(renderLyrics, Math.max(20, (lyr.lines[at + 1][0] - SOON - now) * 1000));
}
/* Each line in its place: line `at` in the middle, the others moved out of the way of its larger letters. */
function standLyrics(at) {
  const all = [...$("lyric-lines").children], jump = Math.abs(at - lyr.at) > 2, li = all[Math.max(0, at)], grown = at < 0 ? 0 : li.offsetHeight * 0.32;
  lyr.at = at;
  if (lyr.fill) lyr.fill.cancel();
  lyr.fill = null;
  const list = $("lyric-lines");
  list.classList.toggle("jump", jump);
  list.style.transform = `translateY(${-(li.offsetTop + li.offsetHeight / 2)}px)`;
  all.forEach((el, i) => {
    el.dataset.far = Math.min(3, Math.abs(i - at));
    el.classList.toggle("sung", i < at);
    el.style.setProperty("--out", `${i === at ? 0 : i < at ? -grown : grown}px`);
    el.toggleAttribute("aria-current", i === at);
  });
}
/* His colour goes through the line about as fast as it is sung: only when a line starts is known, so its end is a guess. */
function fillLyric(now) {
  const li = $("lyric-lines").children[lyr.at];
  if (!li || !lyr.lines[lyr.at][1] || still.matches) return;
  const said = li.firstElementChild, [start, text] = lyr.lines[lyr.at], until = (lyr.lines[lyr.at + 1] || [start + 6])[0];
  if (!lyr.fill) {
    const rtl = getComputedStyle(li).direction === "rtl", long = Math.max(0.3, Math.min((until - start) * 0.92, 0.8 + text.length * 0.095));
    said.style.setProperty("--way", rtl ? "270deg" : "90deg");
    lyr.fill = said.animate([{ backgroundPositionX: rtl ? "0%" : "100%" }, { backgroundPositionX: rtl ? "100%" : "0%" }], { duration: long * 1000, fill: "both" });
  }
  const at = Math.max(0, (now - start) * 1000);
  if (Math.abs((lyr.fill.currentTime || 0) - at) > 120 || !hud.song.playing) lyr.fill.currentTime = at;
  if (!hud.song.playing) lyr.fill.pause(); else if (lyr.fill.playState === "paused") lyr.fill.play();
}
addEventListener("resize", () => renderLyrics());
document.fonts.ready.then(() => { lyr.at = -2; renderLyrics(); });  // lines are other heights in his own letters
