"""The words of the song that is on, each line lit as it is sung (hud/static/lyrics.js draws them).

They come from LRCLIB (https://lrclib.net), a free, open collection of lyrics with times that people add to by hand. It needs
no key and no account, and sets no limits (checked 2026-12-24). It is asked only while the lyrics are up: once for a song, with
its title, artist and length and nothing about the user. The words are kept in memory while Jarvis runs and never saved.
Which song it is and how far in comes from the Now Playing panel (song_panel.py).
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass, field

from . import slow_internet

SITE = "https://lrclib.net/api/"
WAIT = 6.0          # seconds for each question to the site
ANSWER_IN = 7.0     # how long "show me the lyrics" waits for the words before he answers anyway
CLOSE = 3.0         # seconds a version's length may differ: more, and it is another recording with other times
KEEP = 60           # songs remembered
MOST_LINES, LONGEST = 400, 300
BIGGEST = 3_000_000
GAP = 6.0           # a silence longer than this between two lines is shown as one
SHIFT, MOST_SHIFT = 0.5, 5.0

_PLEASE = r"(?:(?:can|could) (?:you|i) (?:please )?|please |let me )?"
_OF = r"(?: (?:to|of|for|from) (?:this|the|that|the current)(?: (?:song|track|one|music))?| (?:to|of|for) (?:it|what's (?:on|playing)))"
_WORDS = rf"(?:(?:the |its |this song's |the song's |song |some )?lyrics{_OF}?|the words{_OF})"
_WHERE = r"(?: (?:up )?on (?:the |my |your )?(?:screen|hud|display))?"
_END = r"(?: (?:please|now|again))*"
SHOW = re.compile(rf"{_PLEASE}(?:(?:show|give|get)(?: me)?|see|bring (?:up|back)|put(?: up)?|pull up|display|turn on|open) {_WORDS}(?: up| back| on)?{_WHERE}{_END}|"
                  rf"what are {_WORDS}{_END}|lyrics{_END}|karaoke(?: mode)?(?: on)?{_END}")
HIDE = re.compile(rf"{_PLEASE}(?:hide|close|stop(?: showing(?: me)?)?|turn off|take (?:down|away)|remove|dismiss|get rid of|no more|clear) (?:{_WORDS}|(?:the )?karaoke(?: mode)?){_WHERE}{_END}|"
                  rf"(?:lyrics|karaoke(?: mode)?) off{_END}")
_VERY = r"(?:(?:a bit|a little|slightly|too|way too|still|running|coming) )*"
LATE = re.compile(rf"(?:the )?lyrics (?:are|'re|come|run) {_VERY}(?:late|behind|slow|lagging)(?: the (?:song|music))?")
EARLY = re.compile(rf"(?:the )?lyrics (?:are|'re|come|run) {_VERY}(?:early|ahead|fast)(?: of the (?:song|music))?")

_TIME = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
_EXTRA = re.compile(r"\s*[(\[](?:feat|ft|with|prod)\b[^)\]]*[)\]]|\s+(?:feat|ft)\.? .*$|"
                    r"\s*[(\[][^)\]]*\b(?:remaster(?:ed)?|explicit|bonus track|mono|stereo|radio edit|single version|album version)\b[^)\]]*[)\]]|"
                    r"\s+-\s+[^-]*\b(?:remaster(?:ed)?|explicit|bonus track|mono|stereo|radio edit|single version|album version)\b.*$", re.IGNORECASE)


@dataclass(frozen=True)
class Words:
    state: str                                      # timed, untimed, instrumental, none (not on the site) or offline (no answer)
    lines: tuple[tuple[float, str], ...] = ()       # when each is sung, in seconds; "" is a break with no singing
    text: str = field(default="", repr=False)       # all of them, to read


def timed_lines(text: str) -> tuple[tuple[float, str], ...]:
    """The lines of an LRC file in the order they are sung. A line can carry several times, for a chorus."""
    m = re.search(r"\[offset:\s*([+-]?\d+)\s*\]", text, re.IGNORECASE)
    sooner = int(m[1]) / 1000 if m else 0.0
    found = []
    for row in text.splitlines():
        times = _TIME.findall(row)
        said = re.sub(r"\s+", " ", re.sub(r"<\d+:[\d.:]+>", "", _TIME.sub("", row))).strip()[:LONGEST]
        found += [(max(0.0, round(int(m) * 60 + float(s.replace(":", ".")) - sooner, 2)), said) for m, s in times]
    found.sort(key=lambda line: line[0])
    if sum(bool(said) for _, said in found) < 2:
        return ()
    lines = [(0.0, "")] if found[0][1] and found[0][0] > GAP / 2 else []
    for i, (at, said) in enumerate(found):
        until = found[i + 1][0] if i + 1 < len(found) else at + GAP
        if said or (until - at >= GAP and not (lines and not lines[-1][1])):  # a short breath isn't worth taking the line away for
            lines.append((at, said))
    return tuple(lines[:MOST_LINES])


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def bare(title: str) -> str:
    """A title without what the shops add to it: "One Dance (feat. Wizkid)", "Yesterday - Remastered 2009"."""
    return _EXTRA.sub("", title).strip() or title


def _same(a: str, b: str) -> bool:
    a, b = _plain(a), _plain(b)
    return bool(a and b) and (f" {a} " in f" {b} " or f" {b} " in f" {a} ")


def _words(found: dict) -> Words:
    lines, text = timed_lines(str(found.get("syncedLyrics") or "")), str(found.get("plainLyrics") or "").strip()
    if lines:
        return Words("timed", lines, text or "\n".join(said for _, said in lines).strip())
    return Words("untimed", text=text) if text else Words("instrumental" if found.get("instrumental") else "none")


def _ask(what: str, **about):
    """What the site says, or None if it has no such song."""
    url = f"{SITE}{what}?{urllib.parse.urlencode(about)}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "jarvis-voice"})
        body = slow_internet.fetch(req, WAIT, BIGGEST + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if len(body) > BIGGEST:
        raise ValueError("too long an answer")
    return json.loads(body)


def find(song, ask=_ask) -> Words:
    """The words of a song_panel.Song. Timed ones only from a recording as long as this one, or they'd drift."""
    title, length = bare(song.title), song.duration
    best = Words("none")
    try:
        if song.artist and length > 0:
            got = ask("get", track_name=song.title, artist_name=song.artist, duration=round(length))
            if isinstance(got, dict):
                best = _words(got)
        artists = dict.fromkeys([song.artist, re.split(r", | & | x |;", song.artist)[0]])  # "Drake, Wizkid, Kyla" is Drake's there
        for artist in artists:
            if best.state in ("timed", "instrumental"):
                break
            rows = ask("search", track_name=title, **({"artist_name": artist} if artist else {}))
            rows = [r for r in rows or () if isinstance(r, dict) and _plain(bare(str(r.get("trackName") or ""))) == _plain(title)
                    and (not artist or _same(str(r.get("artistName") or ""), artist))]
            off = lambda r: abs(float(r.get("duration") or 0) - length) if length > 0 else 0.0
            near = [w for r in sorted(rows, key=off) if off(r) <= CLOSE and (w := _words(r)).state != "none"]
            text = next((w.text for w in map(_words, rows) if w.text), "")  # words are words, however long that recording is
            timed = next((w for w in near if w.state == "timed"), None)
            best = timed or (best if best.state != "none" else Words("untimed", text=text) if text else near[0] if near else best)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        print(f"[lyrics] {e.__class__.__name__}: {e}")
        return best if best.state != "none" else Words("offline")
    return best


class Lyrics:
    """Publishes `lyrics`: whether they are up, and the words of the song that is on. Up until the user puts them away."""

    def __init__(self, bus, panel, find=find, game=lambda: False):
        self.bus, self.panel, self.game = bus, panel, game
        self._find = find
        self.on = False
        self.shift = 0.0  # seconds the lines come sooner, as the user asked
        self._lock = threading.Lock()
        self._known: OrderedDict[tuple, Words] = OrderedDict()
        self._looking: dict[tuple, threading.Event] = {}
        self._last: tuple = ()  # the song they were last put up for
        panel.tell = self._new_song

    def shown(self) -> dict:
        """What the page draws."""
        song = self.panel.song
        if not self.on or song is None:
            return {"on": self.on, "state": "", "lines": [], "shift": self.shift}
        words = self._known.get(self._key(song))
        state = words.state if words else "looking"
        if state == "timed" and song.position is None:
            state = "untimed"  # it can't be told where in it the player is
        return {"on": True, "state": state, "lines": [list(line) for line in words.lines] if state == "timed" else [], "shift": self.shift}

    def _tell(self):
        self.bus.publish("lyrics", **self.shown())

    @staticmethod
    def _key(song) -> tuple:
        return song.title, song.artist, round(song.duration)

    def _new_song(self, song):
        """From the panel: another song, or none, or the same one paused or moved."""
        if self.on:
            if song:
                if self._key(song) != self._last:
                    self._try_again(song)
                self._last = self._key(song)
                self._look(song)
            self._tell()

    def _try_again(self, song):
        """Forget that the site didn't answer for it."""
        with self._lock:
            old = self._known.get(self._key(song))
            if old and old.state == "offline":
                del self._known[self._key(song)]

    def _look(self, song) -> threading.Event:
        """Find its words, in the background. The event is set once that is over."""
        key = self._key(song)
        with self._lock:
            if key in self._looking:
                return self._looking[key]
            done = threading.Event()
            if key in self._known:
                done.set()
                return done
            self._looking[key] = done

        def go():
            words = Words("offline")
            try:
                words = self._find(song)
            finally:
                with self._lock:
                    self._known[key] = words
                    while len(self._known) > KEEP:
                        self._known.popitem(last=False)
                    del self._looking[key]
                done.set()
                now = self.panel.song
                if self.on and now and self._key(now) == key:
                    self._tell()
        threading.Thread(target=go, name="lyrics", daemon=True).start()
        return done

    # ---------- what the user asks ----------
    def show(self, card=None) -> str:
        """Put them up, and say how that went. card(title, text) puts words that have no times up to read."""
        if self.game():
            return "My screen rests while you play. Ask me after the game."
        song = self.panel.song
        if song is None:
            return "Nothing is playing that I can see. Put a song on and ask me again."
        self.on = self.panel.following = True
        self._last = self._key(song)
        self._try_again(song)
        end = time.monotonic() + ANSWER_IN
        done = self._look(song)
        self._tell()
        with slow_internet.waiting():
            if not done.wait(ANSWER_IN):
                return "The lyrics site is taking its time. They'll come up when it answers."
        words = self._known.get(self._key(song)) or Words("offline")
        if words.state == "timed":
            while (now := self.panel.song) and now.key == song.key and now.position is None and time.monotonic() < end - ANSWER_IN + 3:
                time.sleep(0.1)  # on a Mac the place in the song is only asked for from now on
            if now is None or now.key != song.key or now.position is not None:
                return "Here are the words."
        named = f"{song.title} by {song.artist}" if song.artist else song.title
        if words.text:
            if card:
                card(song.title, words.text, named)
            return "I can't tell how far in the song is, so here are the words to read." if words.state == "timed" else \
                "I only found the words without their timing, so here they are to read."
        if words.state == "instrumental":
            return f"{song.title} has no words. It's instrumental."
        if words.state == "offline":
            return "I can't reach the lyrics site just now."
        return f"I couldn't find the lyrics for {named}. I'll show them for the next song that has some."

    def hide(self) -> bool:
        """Whether they were up."""
        was, self.on, self.panel.following = self.on, False, False
        if was:
            self._tell()
        return was

    def move(self, by: float) -> str:
        """The lines come sooner (more than 0) or later from now on."""
        self.shift = max(-MOST_SHIFT, min(MOST_SHIFT, self.shift + by))
        self._tell()
        return "Half a second sooner." if by > 0 else "Half a second later."
