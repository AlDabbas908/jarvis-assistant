"""What is said in a video on the web, with the second each line is said at. For ask_video.py.

The page is opened as anyone could, in the hidden Chrome that page_watch.py looks at pages with, which is signed in to nothing. On YouTube
its own "Show transcript" is pressed and what comes up is read. On other sites the captions the video carries are read. Nothing is
downloaded, no video is listened to, and when a site turns him away he doesn't try to get round that: he says so.
"""
from __future__ import annotations

import html
import json
import re
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

from .own_chrome import ChromeError, PageError
from .page_look import AGENT, Trouble

PATIENCE = 25        # seconds for a page to give its captions
PRESS_AGAIN = 6      # seconds until "Show transcript" is pressed again, as the page may have been too busy to notice
A_PIECE = 15         # seconds of talk that go to the model as one line
MOST = 200_000       # letters of a video that go to the model: about four hours of talk
WATCH = "https://www.youtube.com/watch?v={}&hl=en"
_TUBE = re.compile(r"(?:(?:www|m|music)\.)?(?:youtube\.com|youtube-nocookie\.com)")
_ID = re.compile(r"[\w-]{11}")


def tube_id(url: str) -> str:
    """The YouTube video at an address, or ""."""
    try:
        u = urlsplit(url if "://" in url else f"https://{url}")
        host = (u.hostname or "").lower()
    except ValueError:
        return ""
    parts = [p for p in u.path.split("/") if p]
    if host in ("youtu.be", "www.youtu.be"):
        it = parts[0] if parts else ""
    elif not _TUBE.fullmatch(host):
        return ""
    elif parts[:1] == ["watch"]:
        it = parse_qs(u.query).get("v", [""])[0]
    else:
        it = parts[1] if len(parts) > 1 and parts[0] in ("shorts", "embed", "live", "v") else ""
    return it if _ID.fullmatch(it) else ""


def at_second(url: str, second: float) -> str:
    """The same address, opening at `second`. "" where the site has no way to say so."""
    second, u = max(0, int(second)), urlsplit(url)
    if tube_id(url):
        if "/shorts/" in u.path or "/live/" in u.path:
            return f"https://www.youtube.com/watch?v={tube_id(url)}&t={second}s"
        kept = [(k, v) for k, v in parse_qsl(u.query) if k not in ("t", "start", "time_continue")]  # its playlist stays
        return u._replace(query=urlencode([*kept, ("t", f"{second}s")]), fragment="").geturl()
    if re.fullmatch(r"(?:www\.|player\.)?vimeo\.com", (u.hostname or "").lower()):
        return u._replace(fragment=f"t={second}s").geturl()
    return ""


def stamp(second: float) -> str:
    """4:12, or 1:02:09."""
    h, rest = divmod(max(0, int(second)), 3600)
    return f"{h}:{rest // 60:02}:{rest % 60:02}" if h else f"{rest // 60}:{rest % 60:02}"


def seconds(written: str) -> float | None:
    m = re.fullmatch(r"\s*(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)(?:[.,]\d+)?\s*", str(written))
    return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


_FOLD = str.maketrans("’‘", "''")


def _plain(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?", text.lower().translate(_FOLD))


@dataclass
class Video:
    url: str
    id: str = ""                                    # on YouTube
    title: str = ""
    by: str = ""
    lines: list[tuple[float, str]] = field(default_factory=list)  # (second, what is said from there on)
    by_machine: bool = False                        # YouTube's own captions, which mishear
    length: float = 0.0

    def for_model(self) -> tuple[str, float | None]:
        """What is said, a time in front of every few lines, and the second it stops at if it is too long to go whole."""
        out, size, i = [], 0, 0
        while i < len(self.lines):
            at, said = self.lines[i][0], []
            while i < len(self.lines) and (not said or self.lines[i][0] - at < A_PIECE):
                said.append(self.lines[i][1])
                i += 1
            line = f"[{stamp(at)}] {' '.join(said)}"
            size += len(line) + 1
            if size > MOST and out:
                return "\n".join(out), at
            out.append(line)
        return "\n".join(out), None

    def find(self, quote: str, near: float | None = None) -> float | None:
        """The second at which these words are said, the time closest to `near` if they are said more than once. None: they aren't."""
        words, begins = [], []   # every word, and at which word each line begins
        for _, text in self.lines:
            begins.append(len(words))
            words += _plain(text)
        said, wanted = " " + " ".join(words) + " ", _plain(quote)
        for many in range(len(wanted), min(len(wanted), 4) - 1, -1):  # its beginning will do, if the rest was tidied up
            if not many:
                break
            look, places, i = " " + " ".join(wanted[:many]) + " ", [], -1
            while (i := said.find(look, i + 1)) >= 0:
                places.append(self.lines[bisect_right(begins, said.count(" ", 0, i + 1) - 1) - 1][0])
            if places:
                return min(places, key=lambda p: abs(p - near)) if near is not None else places[0]
        return None


# ---------- reading the page ----------
# The two ways YouTube lays its transcript out, which are both about (2026), are told by their tags. Which part of a line is the time and
# which is what is said is told by looking, as the names of those change more often.
_YOUTUBE = r"""(press => {
  document.querySelectorAll('video').forEach(v => { v.muted = true; v.pause(); });
  const p = window.ytInitialPlayerResponse || {}, d = p.videoDetails || {}, s = p.playabilityStatus || {};
  const tracks = ((p.captions || {}).playerCaptionsTracklistRenderer || {}).captionTracks || [];
  const first = document.querySelector('transcript-segment-view-model, ytd-transcript-segment-renderer');
  const panel = first && (first.closest('ytd-engagement-panel-section-list-renderer') || document);  // it can be in two panels at once
  const time = /^(?:\d{1,2}:)?\d{1,3}:\d\d$/, lines = [];
  for (const row of panel ? panel.querySelectorAll('transcript-segment-view-model, ytd-transcript-segment-renderer') : []) {
    const walk = document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
    let at = '', said = [];
    for (let n; (n = walk.nextNode());) {
      const t = n.data.replace(/\s+/g, ' ').trim();
      if (!t || /a11y|accessib/i.test(n.parentElement.className) || n.parentElement.closest('button, script, style')) continue;
      if (!at && time.test(t)) at = t; else said.push(t);
    }
    if (at && said.length) lines.push([at, said.join(' ')]);
  }
  let pressed = false;
  if (press && !lines.length && tracks.length) {
    const it = [...document.querySelectorAll('ytd-video-description-transcript-section-renderer button, button[aria-label="Show transcript"], button[aria-label="Transcript"]')][0];
    if (it) { it.click(); pressed = true; }
    else document.querySelector('#description-inline-expander #expand, #description #expand')?.click();  // it is further down in the description
  }
  return JSON.stringify({host: location.hostname, path: location.pathname, id: d.videoId || '', title: d.title || '', by: d.author || '', length: +d.lengthSeconds || 0, live: !!(d.isLive || d.isUpcoming),
    status: s.status || '', tracks: tracks.map(t => t.kind || ''), pressed, lines});
})"""

# Any other page: the captions of its longest video, else the one YouTube video that is set in it.
_ANY = r"""(() => {
  let best = null, some = 0;
  for (const v of document.querySelectorAll('video')) {
    v.muted = true; v.pause(); some++;
    const all = [...v.textTracks].filter(t => t.kind === 'captions' || t.kind === 'subtitles');
    const t = all.find(t => /^en/i.test(t.language)) || all.find(t => t.mode === 'showing') || all[0];
    if (!t) continue;
    if (t.mode === 'disabled') t.mode = 'hidden';  // so that it is loaded
    if (!best || (v.duration || 0) > best.length) best = {length: v.duration || 0, lines: [...(t.cues || [])].map(c => [c.startTime, c.text || ''])};
  }
  const tubes = [...new Set([...document.querySelectorAll('iframe')].map(f => f.src || f.dataset.src || '').filter(s => /^(?:https?:)?\/\/(?:www\.)?youtube(?:-nocookie)?\.com\/embed\//.test(s)))];
  return JSON.stringify({host: location.hostname, title: document.title, videos: some, captions: !!best, length: best ? best.length || 0 : 0, lines: best ? best.lines : [], tubes});
})()"""


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]{0,200}>", "", text))).strip()


class Words:
    """Reads what is said in a video. Raises Trouble: none (no captions), live, unread (there are, but they didn't come up), no_video,
    no_chrome, and what page_look.py has."""

    def __init__(self, looker, clock=time.monotonic, sleep=time.sleep):
        """looker: a page_look.Looker, whose Chrome this uses and which knows what each site allows."""
        self.looker, self.clock, self.sleep = looker, clock, sleep

    def read(self, url: str) -> Video:
        it = tube_id(url)
        return self._tube(it) if it else self._any(url)

    def _open(self, page, url: str):
        own = page.call("Browser.getVersion").get("userAgent", "")
        page.call("Network.setUserAgentOverride", userAgent=f"{own} {AGENT}/1.0".strip())
        page.call("Page.setDownloadBehavior", behavior="deny")
        page.call("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
        page.go(url)

    def _looking(self, url: str, look):
        """What look(page, seconds gone by) finds, asked until it isn't None or the patience ends."""
        if not self.looker.chrome:
            raise Trouble("no_chrome")
        self.looker._may(url)
        try:
            with self.looker.chrome.page() as page:
                self._open(page, url)
                begun = self.clock()
                while (gone := self.clock() - begun) < PATIENCE:
                    self.sleep(0.5)
                    try:
                        got = look(page, gone)
                    except PageError as e:  # it was still changing
                        print(f"[videos] {e}")
                        continue
                    if got is not None:
                        return got
        except ChromeError as e:
            print(f"[videos] {e}")
            raise Trouble("offline" if "reach that site" in str(e) else "busy") from None
        return None

    def _tube(self, it: str) -> Video:
        state = {"pressed": -99.0, "many": -1, "seen": {}}

        def look(page, gone):
            press = gone - state["pressed"] >= PRESS_AGAIN
            got = json.loads(page.eval(f"{_YOUTUBE}({json.dumps(press)})"))
            if got["pressed"]:
                state["pressed"] = gone
            state["seen"] = got
            if not _TUBE.fullmatch(got["host"]):
                raise Trouble("blocked")  # asked to prove he is a person, to agree to something or to sign in
            if got["id"] != it:
                if got["status"] in ("ERROR", "UNPLAYABLE"):
                    raise Trouble("gone")
                if got["status"] == "LOGIN_REQUIRED":
                    raise Trouble("sign_in")
                return None
            if got["live"]:
                raise Trouble("live")
            if not got["tracks"]:
                raise Trouble("none" if got["status"] in ("OK", "") else "sign_in" if got["status"] == "LOGIN_REQUIRED" else "gone")
            many, state["many"] = state["many"], len(got["lines"])
            return got if got["lines"] and many == len(got["lines"]) else None  # all of it is there
        got = self._looking(WATCH.format(it), look)
        if got is None:
            raise Trouble("unread" if state["seen"].get("tracks") else "busy")
        lines = [(float(at), said) for t, x in got["lines"] if (at := seconds(t)) is not None and (said := _tidy(x))]
        if not lines:
            raise Trouble("unread")
        return Video(f"https://www.youtube.com/watch?v={it}", it, _tidy(got["title"])[:200], _tidy(got["by"])[:80], lines, all(k == "asr" for k in got["tracks"]), got["length"])

    def _any(self, url: str) -> Video:
        state = {"many": -1, "seen": {}}

        def look(page, gone):
            got = state["seen"] = json.loads(page.eval(_ANY))
            many, state["many"] = state["many"], len(got["lines"])
            if got["lines"]:
                return got if many == len(got["lines"]) else None
            return got if gone > 4 and (len(got["tubes"]) == 1 or not got["captions"] and gone > 8) else None
        got = self._looking(url, look) or state["seen"]
        if got and got["host"] != urlsplit(url).hostname:
            self.looker._may(f"https://{got['host']}/")  # it was sent on to one of this network's own, say
        if got and not got["lines"] and len(got["tubes"]) == 1 and (it := tube_id("https:" + got["tubes"][0].removeprefix("https:").removeprefix("http:"))):
            return self._tube(it)
        lines = [(float(at), said) for at, x in (got or {}).get("lines", []) if (said := _tidy(x))]
        if not lines:
            raise Trouble("busy" if not got else "unread" if got["captions"] else "none" if got["videos"] else "no_video")
        if got["length"] > 120 and lines[-1][0] < got["length"] / 2:
            raise Trouble("unread")  # some players fetch them only as they play, and he'd say that something isn't in it when it is
        return Video(url, "", _tidy(got["title"])[:200], "", lines, False, got["length"])
