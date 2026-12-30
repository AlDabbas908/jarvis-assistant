"""The week's best game clips as one video, cut to the beat: "make my highlight reel", then "make it shorter", "calmer music", "send it to Omar".

He goes through the clips that were saved that week on this computer, with no model: where the sound jumps and the picture moves is where
something happened, and what a breakdown (replays.py) called well played counts for more. The best of them are cut so that each lands on a
beat (reel_video.py). The music is a tune of his own making (reel_music.py), so it can be shared, or a song file the user has.

The clips themselves are only read. The reel is a new file, and nothing sends it but the user asking for that, to someone they name.
While a game is on he doesn't begin, and what he has begun starts again when it is over.
"""
from __future__ import annotations

import json
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import clip_video, file_io
from .actions.pc import ActionError
from .actions.runner import tidy
from .background import Background
from .clips import _APP, _GROUP, _NUMBERS, _WHO, Clip, app_named, send_clip
from .reel_music import STYLES
from .replays import _DATED, VIDEOS, Replays, _Gone, _Later, _of, clip_homes

SONGS = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac"}
MOST = 40              # clips he goes through, the newest first
SHORTEST, LONGEST = 15, 180   # seconds a reel may be asked to last
GOOD = {"good": .5, "turning": .25, "chance": -.2, "mistake": -.4}  # what a breakdown said of a moment, for how high it comes

_NUMBER = r"(?:\d+|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + r")"
_LONG = rf"(?P<n>{_NUMBER}|half a|a|one and a half)[ -]?(?P<unit>sec(?:ond)?|min(?:ute)?)s?(?:[ -]long)?"
_LONG_ONLY = re.sub(r"\?P<\w+>", "?:", _LONG)
_REEL = r"(?:(?:game |gaming |clips? )?highlights? (?:reel|real|video|montage|edit|compilation)s?|(?:game |gaming |clips? |gameplay )?montage|(?:game |gaming |clips? )(?:reel|compilation|edit)|best[- ]of(?: video)?)"
_OF_CLIPS = r"(?:clips|plays|moments|kills|goals|shots|highlights|bits|gameplay|games?|gaming|matches)"
_MAKE = r"(?:make|create|cut|build|do|edit|put together|cook up|get|give|prepare)(?: me| us)?"
_WHEN = {
    r"(?:this|the|my|the past|the last|past) week(?:'s)?|weekly|(?:from |of |in )?the last (?:seven|7) days": "week", r"last week(?:'s)?|the week before": "before",
    r"(?:this|the|my|the past|the last) month(?:'s)?": "month", r"the (?:last|past) (?:two|2|couple of) weeks": "two", r"today(?:'s)?|tonight(?:'s)?": "today", r"yesterday(?:'s)?|last night(?:'s)?": "yesterday"}
_WHEN_RX = "|".join(_WHEN)
_MOODS = {r"fast|quick|upbeat|hype|hyped|energetic|exciting|electronic|dance|edm|techno|house|party|happy": "fast", r"heavy|heavier|hard|harder|dark|darker|aggressive|trap|phonk|epic|intense|rap|hip[- ]hop": "heavy",
          r"calm|calmer|chill|chilled|slow|slower|quiet|soft|softer|relaxed|relaxing|lo-?fi|mellow|gentle": "calm", r"faster|more upbeat|livelier": "fast"}
_MOOD = "|".join(_MOODS)
_HOW = r"(?:some |a |an |much |more |something |really )*"

# What may follow "make me a highlight reel", in any order. Each is taken off the end until nothing is left.
_TAILS = [(what, re.compile(rf"(?:^|,? ){rx}$", re.I)) for what, rx in (
    ("when", rf"(?:from |of |for |in )?(?P<when>{_WHEN_RX})"),
    ("long", rf"(?:that(?:'s| is| lasts)? |lasting |of |about |around |for |in |under |to )*{_LONG}"),
    ("quiet", r"(?:with(?:out| no)|no|but no) (?:the |any )?(?:game|clips?'?|original)?'?s? ?(?:sounds?|audio|noise)|with (?:only|just) (?:the )?music"),
    ("mute", r"(?:with(?:out| no)|no|but no) (?:the |any )?(?:music|song)|with (?:only|just) (?:the )?(?:game )?sounds?"),
    ("mood", rf"(?:(?:cut |set )?to the beat of|with|to|over|on|using|set to|and) {_HOW}(?P<mood>{_MOOD}) ?(?:music|beats?|songs?|tunes?|one)?"),
    ("picked", r"(?:with|to|over|using|set to|cut to) (?:this|that|the selected|my selected) (?:song|track|music|tune|file)"),
    ("beat", r"(?:(?:cut|set|edited|synced) )?(?:to|on|with) (?:the beat|(?:some )?(?:music|the music|a beat|a song))(?: of (?:the |some )?music)?"),
    ("clips", rf"(?:of|from|with|out of|using) (?:all )?(?:the |my |our )?(?:best |top |greatest |coolest |good |saved )*(?:(?P<game>(?!(?:best|top|week|clips?)\b)[\w:'&. -]{{2,40}}?) )??{_OF_CLIPS}"),
    ("song", r"(?:with|to|over|using|set to|cut to) (?:the song )?(?P<song>[\w].{1,60})"),
    ("game", r"(?:of|from|for) (?:my |our )?(?P<game>[\w:'&. -]{2,40})"),
)]
_NEW = re.compile(rf"(?:i want |i'd like |i need |let's have |{_MAKE} )(?:(?!(?:{_WHEN_RX}|{_LONG_ONLY}) )(?:a|an|the|my|our|this|another|one|new|short|quick|long|little|nice|cool) )*(?:(?P<when>{_WHEN_RX}) )?(?:(?P<long>{_LONG}) )?(?:(?:best|new|short|quick) )*"
                  rf"(?:(?P<game>(?!(?:best|a|the|my)\b)[\w:'&.-]+(?: [\w:'&.-]+){{0,3}}?) )??(?P<thing>{_REEL})(?P<rest>.*)", re.I)
_TOGETHER = re.compile(rf"(?:{_MAKE.replace('(?: me| us)?', '')}|cut|put|edit|stitch|join|turn|mix) (?:(?P<when>{_WHEN_RX}) )?(?:all )?(?:my |the |our )?(?:(?P<when2>{_WHEN_RX}) )?(?:best |top |coolest )?(?:(?P<game>[\w:'&. -]{{2,40}}?) )??(?:clips|plays|kills|goals)(?P<mid>(?: from| of)? .+?)?"
                       rf" (?:together|(?:in)?to (?:a|one|an) (?:{_REEL}|video|reel|edit))(?P<rest>.*)", re.I)
_AND_SEND = re.compile(rf",? and (?:then )?(?:send|share|post|upload|put) (?:it|that)\b.*$", re.I)
_MINE = rf"(?:(?:the|my|that|this|your|our)(?: (?:last|latest|new|weekly))? {_REEL}|(?:the|my|that) reel)"
_IT = rf"(?:it|that|this|{_MINE})"
_SHOW = re.compile(rf"(?:show me|play(?: me)?|open|watch|let me see|let's see|let's watch|see|bring up|pull up) {_MINE}(?: again)?|where(?:'s| is| did you (?:put|save)) {_MINE}", re.I)
_SHOW_IT = re.compile(r"(?:show me|play(?: me)?|open|watch|let me see|let's see|let's watch|see)(?: it| that)?(?: again)?|where is it|where(?:'s| is) (?:it|that)(?: saved)?", re.I)
_STATUS = re.compile(rf"(?:how(?:'s| is)|is|where(?:'s| is)) {_MINE} (?:coming(?: along| on)?|going|ready|done|finished)(?: yet)?|have you (?:finished|made|done) {_MINE}(?: yet)?", re.I)
_CANCEL = re.compile(rf"(?:cancel|stop|forget|scrap|drop|never ?mind)(?: making| cutting)? {_MINE}", re.I)
_SEND = re.compile(rf"(?:send|share|forward|show) (?P<what>{_IT}) (?:to|with) {_WHO}{_APP}|(?:send|show) (?!me\b|it\b|that\b|the\b|this\b|my\b)(?P<who2>[\w][\w .'-]{{0,40}}?) (?P<what2>{_MINE}){_APP.replace('?P<app>', '?P<app2>')}", re.I)
_SEND_BARE = re.compile(rf"(?:send|share|post|upload) {_MINE}(?: (?:on|to) [\w ]+)?", re.I)
_NTH = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "sixth": 5, "seventh": 6, "eighth": 7, "last": -1}
_CHANGES = [(do, re.compile(rx, re.I)) for do, rx in (
    ("shorter", rf"(?:make|cut) {_IT} (?:a (?:bit|little) |much )?shorter|(?:a bit )?shorter|{_IT}(?:'s| is) too long"),
    ("longer", rf"make {_IT} (?:a (?:bit|little) |much )?longer|(?:a bit )?longer|{_IT}(?:'s| is) too short"),
    ("long", rf"(?:make|cut|get) {_IT}(?: down)?(?: to)? {_LONG}"),
    ("mood", rf"(?:(?:change|switch|set) the music (?:to|on it to|for) |(?:use|try|give (?:it|me)|put(?: on)?|with|make the music|make it|i want) )?{_HOW}(?P<mood>{_MOOD}) ?(?:music|beats?|songs?|tunes?)?(?: (?:on|in|for|under) {_IT})?"),
    ("music", rf"(?:use |try |with |give (?:it|me) |put )?(?:some )?(?:different|other|another|new) (?:music|song|tune|beat)(?: (?:on|in|for|under) {_IT})?|(?:change|switch) the (?:music|song|tune|beat)(?: (?:on|in|of|for) {_IT})?"),
    ("picked", rf"(?:use|with|put) (?:this|that) (?:song|track|tune|file)(?: (?:on|in|for|under) {_IT})?"),
    ("quiet", rf"(?:without|no|take out|remove|mute|turn off|lose) (?:the )?(?:game|clips?'?)'?s? ?(?:sounds?|audio|noise)(?: (?:on|in|from) {_IT})?|(?:only|just) (?:the )?music"),
    ("mute", rf"(?:without|no|take out|remove|mute|turn off|lose) (?:the )?music(?: (?:on|in|from) {_IT})?|(?:only|just) (?:the )?game sounds?"),
    ("aloud", rf"(?:with|keep|put back|bring back|add) (?:the )?(?:game|clips?'?)'?s? ?(?:sounds?|audio|noise)(?: (?:back|on|in)(?: {_IT})?)?"),
    ("without", rf"(?:leave out|take out|remove|drop|lose|skip|cut out|without) (?:the )?(?P<nth>{'|'.join(_NTH)})(?: (?:one|clip|shot|bit|part|moment))?(?: (?:from|of|in) {_IT})?"),
    ("without_game", rf"(?:leave out|take out|remove|drop|lose|skip|without) (?:the |my |all (?:the )?)?(?P<game>[\w:'&. -]{{2,40}}?) (?:one|ones|clips?|bits?|shots?)(?: (?:from|of|in) {_IT})?"),
)]
_ABOUT_IT = re.compile(rf"\b(?:{_MINE})\b", re.I)


@dataclass
class Reel(Clip):
    """A finished reel, for the way clips are sent (clips.py)."""

    @property
    def called(self) -> str:
        return "your highlight reel"


def _seconds(n: str, unit: str) -> int:
    n = n.lower()
    count = .5 if n == "half a" else 1.5 if n == "one and a half" else int(n) if n.isdigit() else _NUMBERS.get(n, 1)
    return int(count * (60 if unit.lower().startswith("m") else 1))


def _mood(said: str) -> str:
    return next(style for rx, style in _MOODS.items() if re.fullmatch(rx, said, re.I))


def _when(said: str) -> str:
    return next(when for rx, when in _WHEN.items() if re.fullmatch(rx, said, re.I))


def understand(said: str) -> dict | None:
    """What kind of reel is asked for, or None if none is: "when", "long", "game", "mood", "song", "picked", "quiet", "mute" and "send"."""
    send = _AND_SEND.search(said)
    head = said[:send.start()] if send else said
    m = _NEW.fullmatch(head) or _TOGETHER.fullmatch(head)
    if not m:
        return None
    got = m.groupdict()
    want = {"send": bool(send)}
    if when := got.get("when") or got.get("when2"):
        want["when"] = _when(when)
    if got.get("long"):
        want["long"] = _seconds(got["n"], got["unit"])
    if got.get("game"):
        want["game"] = got["game"]
    rest = f"{got.get('mid') or ''}{got['rest']}".rstrip(" ,")
    while rest:
        for what, rx in _TAILS:
            t = rx.search(rest)
            if not t or what in ("song", "game") and (what in want or t.start() > 0):
                continue  # those two take anything, so they go last
            d = t.groupdict()
            if what == "when":
                want["when"] = _when(d["when"])
            elif what == "long":
                want["long"] = _seconds(d["n"], d["unit"])
            elif what == "mood":
                want["mood"] = _mood(d["mood"])
            elif what == "clips":
                if d["game"]:
                    want["game"] = d["game"]
                want["clips"] = True
            elif what in ("song", "game"):
                want[what] = d[what]
            else:
                want[what] = True
            rest = rest[:t.start()].rstrip(" ,")
            break
        else:
            return None
    # "a montage of my holiday" is about something else, unless it turns out to be a game he has clips of
    want["sure"] = "game" not in want or "clips" in want or bool(re.search(r"gam(?:e|ing)|clip", got.get("thing") or "clips", re.I))
    return want


class Reels(Background):
    NAME, NOUN = "reel", "your highlight reel"
    START = {"step": 0, "seen": 0}
    PROGRAM = "jarvis.reel_video"

    # As in replays.py: which files are a game's, and nothing runs while a game is on.
    _a_games, _program, _end, _end_all, _due, _go_on = Replays._a_games, Replays._program, staticmethod(Replays._end), Replays._end_all, Replays._due, Replays._go_on

    def __init__(self, *, folder: Path, small: Path, homes=lambda: [], own: Path | None = None, songs: Path | None = None, seconds: int = 45, style: str = "fast", send_mb: float = 15, path: Path | None = None, user: str = "sir",
                 quiet_from="23:00", quiet_until="07:00", now=datetime.now, work=None, video=clip_video):
        """folder: where reels go. small: his own, for the copy that is sent. homes(), own: where clips are, as in Replays. songs: a folder of
        the user's music. work(args) -> dict: the video program, for tests."""
        super().__init__(path=path, user=user, quiet_from=quiet_from, quiet_until=quiet_until, now=now)
        self.folder, self.small_folder, self.homes, self.own, self.songs = Path(folder), Path(small), homes, own, songs
        self.seconds, self.style, self.send_mb, self.video = seconds, style if style in STYLES else "fast", send_mb, video
        self.work = work or self._program
        self.replays = None               # a Replays, for what a breakdown said. Set by Brain, as are the next five
        self.game = lambda: ""            # the game that is on
        self.picked = lambda: []          # files the user has selected
        self.opener = None
        self.runner = None                # for sending
        self.far = lambda: False          # asked from elsewhere: nobody is in front of the computer
        self.said, self.said_at = "", -1e9  # his last reply here, and when that was
        self.told_at = -1e9               # when he said that one was ready
        self._programs: set = set()
        self._copying = threading.Lock()

    # ---------- by voice ----------
    def handle(self, text: str, fresh: bool = False) -> str | None:
        """The reply to something about a reel, or None if it isn't. fresh: a reel is what was just talked about, so "make it shorter" means that."""
        said = tidy(text.replace("’", "'"))
        try:
            return self._handle(said, fresh)
        except ActionError as e:
            return str(e)

    def _handle(self, said: str, fresh: bool) -> str | None:
        want = understand(said)
        if want:
            return self._new(want)
        if _STATUS.fullmatch(said):
            return self._how_far()
        if _CANCEL.fullmatch(said):
            return self._cancel()
        if _SHOW.fullmatch(said) or fresh and _SHOW_IT.fullmatch(said):
            return self._show(said)
        m = _SEND.fullmatch(said)
        if m and (fresh or _ABOUT_IT.search(m["what"] or m["what2"])):
            return self._send((m["who"] or m["who2"]).strip(), app_named(m["app"] or m["app2"] or ""))
        if _SEND_BARE.fullmatch(said):
            return f"Who to, {self.user}? Say it like: send my highlight reel to Omar on Discord. To post it yourself, it's in your {self.folder.name} folder." if self._last() else self._none()
        if self.jobs and (fresh or _ABOUT_IT.search(said)):
            for do, rx in _CHANGES:
                if m := rx.fullmatch(said):
                    return self._change(do, m.groupdict())
        return None

    def _none(self) -> str:
        return f"I haven't made you a highlight reel yet, {self.user}. Say \"make my highlight reel\"."

    def _last(self) -> dict | None:
        return next((j for j in reversed(self.jobs) if j["state"] == "done"), None)

    def _under_way(self) -> dict | None:
        return next((j for j in self.jobs if j["state"] in ("running", "waiting")), None)

    def _new(self, want: dict) -> str | None:
        since, until, called = self._span(want.get("when", "week"))
        game = re.sub(r"\bgames?$", "", want.get("game", ""), flags=re.I).strip()
        if not want["sure"] and not self.clips(datetime.min, datetime.max, game):
            return None
        clips = self.clips(since, until, game)
        of = f" of {game}" if game else ""
        if not clips:
            return f"I can't find any clips{of} from {called}, {self.user}. Say \"clip that\" while you play, and I'll have something to work with."
        music = self._music(want)
        with self._lock:
            if self._under_way():
                return "I'm already cutting one. Say \"cancel the highlight reel\" first if you'd like another instead."
            long = min(LONGEST, max(SHORTEST, want.get("long") or self.seconds))
            self.jobs.append({"state": "waiting", "asked": self.now().isoformat(timespec="seconds"), "tries": 0, "told": False, "title": f"Highlights of {called}" + (f", {game}" if game else ""),
                              "clips": [str(p) for p in clips], "moments": None, "long": long, "music": music, "game": not want.get("quiet") or bool(want.get("mute")), "file": "", "seconds": 0, "shots": []})
            self._save()
            later = " I won't send it by myself. Have a look at it first, then tell me who gets it." if want["send"] else ""
            if self.game():
                return f"I'll cut it once you're out of the game, {self.user}.{later}"
            self._go()
        n = len(clips)
        return f"I'll cut the best of {'your one clip' if n == 1 else f'your {n} clips'}{of} from {called} to the beat. Give me a few minutes, and I'll tell you when it's ready.{later}"

    def _span(self, when: str) -> tuple[datetime, datetime, str]:
        """(from, until, what to call it)."""
        now = self.now()
        day = (now - timedelta(hours=5)).replace(hour=5, minute=0, second=0, microsecond=0)  # a night's games belong to the day before
        if when == "before":
            monday = day - timedelta(days=day.weekday())
            return monday - timedelta(days=7), monday, "last week"
        if when == "yesterday":
            return day - timedelta(days=1), day, "yesterday"
        back, called = {"today": (0, "today"), "two": (13, "the last two weeks"), "month": (29, "the last month")}.get(when, (6, "this week"))
        return day - timedelta(days=back), datetime.max, called

    def clips(self, since: datetime, until: datetime, game: str = "") -> list[Path]:
        """The game clips saved in that time, the oldest first, and only the newest MOST of them. Only what is surely a game's (see Replays.newest)."""
        found: dict[Path, datetime] = {}
        for home in self.homes():
            for pattern in ("*", "*/*"):
                try:
                    for p in Path(home).glob(pattern):
                        m = _DATED.match(p.stem) if p.suffix.lower() in VIDEOS and ".part" not in p.name else None
                        if not m or not _of(p, game) or not (self._a_games(p, m["name"]) or self._his(p)):
                            continue
                        made = datetime.fromtimestamp(p.stat().st_mtime)
                        if since <= made < until:
                            found[p.resolve()] = made
                except OSError:
                    pass
        return sorted(found, key=found.get)[-MOST:]

    def _his(self, path: Path) -> bool:
        """Whether "clip that" made it."""
        last = self.replays and self.replays.clips and self.replays.clips.last
        return bool(last and last.path == path)

    # ---------- the music ----------
    def _music(self, want: dict, now: dict | None = None) -> dict:
        """What reel_video.make() is told of the music."""
        if want.get("picked"):
            song = next((Path(p) for p in self.picked() or () if Path(p).suffix.lower() in SONGS), None)
            if not song:
                raise ActionError("Select the song's file first, then say it again.")
            return {"file": str(song)}
        if want.get("song"):
            return {"file": str(self._song(want["song"]))}
        style = want.get("mood") or (now or {}).get("style") or self.style
        return {"style": style, "seed": int(self.now().timestamp()) % 1_000_000, **({"none": True} if want.get("mute") else {})}

    def _song(self, name: str) -> Path:
        words = re.findall(r"\w+", re.sub(r"\b(?:by|the|song|my)\b", " ", name.lower()))
        for p in sorted(self.songs.rglob("*")) if self.songs and self.songs.is_dir() else ():
            if p.suffix.lower() in SONGS and words and all(w in p.stem.lower() for w in words):
                return p
        raise ActionError(f"I don't have a file of {name}, and Spotify's songs can't go into a video. Select the song's file and say \"make my highlight reel with this song\", or leave the music to me.")

    # ---------- a change to the last one ----------
    def _change(self, do: str, got: dict) -> str | None:
        if self._under_way():
            return f"I'm still cutting it, {self.user}. Tell me once you've seen it."
        old = self._last()
        if not old:
            return None
        new = {k: old[k] for k in ("title", "clips", "moments", "long", "music", "game")}
        moments = new["moments"]
        if do in ("shorter", "longer"):
            new["long"] = round((old["seconds"] or old["long"]) * (.65 if do == "shorter" else 1.5))
            if do == "longer" and old["seconds"] < old["long"] * .85:
                return "That's all your clips have to give, so it can't get longer without being dull."
        elif do == "long":
            new["long"] = _seconds(got["n"], got["unit"])
        elif do in ("mood", "music", "picked"):
            styles = list(STYLES)
            style = _mood(got["mood"]) if do == "mood" else styles[(styles.index(old["music"].get("style", styles[-1])) + 1) % len(styles)]
            new["music"] = self._music({"picked": do == "picked", "mood": style})
        elif do == "mute":
            new["music"], new["game"] = {**old["music"], "none": True}, True
        elif do in ("quiet", "aloud"):
            if (do == "aloud") == new["game"]:
                return "It is in there already." if new["game"] else "It's out already."
            new["game"] = do == "aloud"
        else:
            shots = old["shots"]
            if do == "without":
                n = _NTH[got["nth"].lower()]
                out = [shots[n]] if -len(shots) <= n < len(shots) else []
            else:
                out = [s for s in shots if _of(Path(s["path"]), got["game"])]
            if not out:
                return "It isn't in there." if do == "without_game" else f"There are only {len(shots)} shots in it."
            gone = {(s["path"], s["at"]) for s in out}
            new["moments"] = [m for m in moments if (m["path"], m["at"]) not in gone and not (do == "without_game" and _of(Path(m["path"]), got["game"]))]
            if not new["moments"]:
                return "Then there'd be nothing left."
        new["long"] = min(LONGEST, max(SHORTEST, new["long"]))
        with self._lock:
            self.jobs.append({"state": "waiting", "asked": self.now().isoformat(timespec="seconds"), "tries": 0, "told": False, **new, "file": "", "seconds": 0, "shots": []})
            self._save()
            if self.game():
                return f"I'll change it once you're out of the game, {self.user}."
            self._go()
        return "I'll cut it again. It won't take long, and the one you have stays."

    def _how_far(self) -> str:
        job = self._under_way()
        if job:
            if job["state"] == "waiting" and self.game():
                return f"It waits until you're out of the game, {self.user}."
            n = len(job["clips"])
            return f"I'm putting it together now, {self.user}." if job.get("step") else f"I'm going through your clips, {self.user}: {job.get('seen', 0)} of {n} so far."
        if not self.jobs:
            return self._none()
        return "It's ready. Say \"show me my highlight reel\"." if self.jobs[-1]["state"] == "done" else self._why(self.jobs[-1])

    def _cancel(self) -> str:
        with self._lock:
            job = self._under_way()
            stop = self.stop_job(job) if job else None
        if stop:
            stop()
        return f"I've dropped it, {self.user}. Your clips are as they were." if job else "I'm not cutting one just now."

    # ---------- a finished one ----------
    def _there(self) -> dict:
        job = self._last()
        if not job:
            raise ActionError(self._how_far() if self._under_way() else self._none())
        if not Path(job["file"]).is_file():
            raise ActionError("That highlight reel isn't there any more. I can make another.")
        return job

    def _show(self, said: str) -> str:
        path = Path(self._there()["file"])
        if said.lower().startswith("where") or not self.opener:
            return f"It's in your {path.parent.name} folder, called {path.stem}."
        if self.game():
            return f"It's ready, {self.user}, but it would come up over your game. Ask me again afterwards."
        self.opener(str(path))
        return "Here's your highlight reel" + (", on your computer." if self.far() else ".")

    def _send(self, who: str, app: str) -> str:
        job = self._there()
        if not getattr(self.runner, "messages", None):
            raise ActionError("Messages are switched off in my settings, so I can't send it.")
        if _GROUP.fullmatch(who):
            raise ActionError("I can only send it to one person at a time, not to a group. Who should get it?")
        path = Path(job["file"])
        threading.Thread(target=self._ahead, args=(path,), daemon=True).start()  # made while he decides
        return send_clip(self.runner, Reel(path, "", round(job["seconds"]), time.time()), who, app, lambda: self._small(path), self.game)

    def _ahead(self, path: Path):
        try:
            self._small(path)
        except ActionError:
            pass  # said when it is needed

    def _small(self, path: Path) -> Path:
        """The copy that is small enough to send. Only ever the last one is kept."""
        with self._copying:
            to = self.small_folder / f"{path.stem}.mp4"
            if to.is_file() and to.stat().st_mtime >= path.stat().st_mtime:
                return to
            for old in self.small_folder.glob("*.mp4"):
                try:
                    old.unlink()
                except OSError:
                    pass  # still being sent
            try:
                to.parent.mkdir(parents=True, exist_ok=True)
                with file_io.staged(to) as part:
                    self.video.shrink_quietly(file_io.ready(path), part, self.send_mb)
            except (ValueError, OSError) as e:
                raise ActionError(file_io.message(e, f"I couldn't make your highlight reel small enough to send. The reel itself is fine, in your {path.parent.name} folder.")) from e
            return to

    # ---------- the work ----------
    def _ready(self, job: dict) -> bool:
        return super()._ready(job) and not self.game()

    def on_game(self, name: str | None):
        """A game started (its name) or ended (None)."""
        if name:
            self._end_all()

    def close(self):
        super().close()
        self._end_all()

    def _do(self, job: dict):
        self._stopper(job)(self._end_all)
        if job["moments"] is None:
            job["moments"] = self._look(job)
        there = [m for m in job["moments"] if Path(m["path"]).is_file()]
        if not there:
            raise _Nothing()
        self._go_on(job, 1)
        self.folder.mkdir(parents=True, exist_ok=True)
        out = self._free(self.folder / f"{re.sub(r'[^\w ,-]+', '', job['title'])} {self.now():%Y-%m-%d}.mp4")
        with tempfile.TemporaryDirectory(prefix="jarvis-reel-") as told:
            sheet = Path(told) / "job.json"
            sheet.write_text(json.dumps({"moments": there, "target": job["long"], "music": job["music"], "game": job["game"]}), encoding="utf-8")
            with file_io.staged(out) as part:
                made = self.work(["make", str(sheet), str(part)])
                self._go_on(job, 1)
        with self._lock:
            job.update(state="done", ended=self.now().isoformat(timespec="seconds"), file=str(out), seconds=made["seconds"], shots=made["shots"])
            self._save()
        self.did("made your highlight reel", [out])

    def _look(self, job: dict) -> list[dict]:
        """The moments in his clips, each with how much it is worth."""
        out, unread = [], 0
        for i, name in enumerate(job["clips"]):
            self._go_on(job, 0)
            job["seen"] = i
            path = Path(name)
            if not path.is_file():
                continue
            try:
                seen = self.work(["look", name])
            except ValueError as e:  # one that can't be read doesn't cost him the others
                print(f"[reel] {path.name}: {e}")
                unread += 1
                continue
            said = self._breakdown(name)
            for m in seen["moments"]:
                near = min(said, key=lambda s: abs(s["at"] - m["at"]), default=None)
                worth = GOOD.get(near["kind"], 0) if near and abs(near["at"] - m["at"]) < 3 else 0
                out.append({"path": name, "from": seen["from"], "seconds": seen["seconds"], "made": path.stat().st_mtime, "at": m["at"], "score": round(m["score"] + worth, 3)})
        if not out:
            raise ValueError("no clip could be read") if unread else _Nothing()
        return out

    def _breakdown(self, name: str) -> list[dict]:
        """The moments of a breakdown of this clip, if he made one."""
        jobs = self.replays.jobs if self.replays else ()
        return next((j["moments"] for j in reversed(jobs) if j["state"] == "done" and j["name"] == name), [])

    @staticmethod
    def _free(path: Path) -> Path:
        n, out = 2, path
        while out.exists():
            out = path.with_name(f"{path.stem} ({n}){path.suffix}")
            n += 1
        return out

    # ---------- how it went ----------
    def _failed(self, job: dict, e: Exception):
        with self._lock:
            if isinstance(e, _Gone) or self._closing or not any(j is job for j in self.jobs):
                return
            if isinstance(e, _Later):
                job.update(state="waiting", tries=max(0, job["tries"] - 1))
                self._save()
                return
            print(f"[reel] {e.__class__.__name__}: {e}")
            why = "nothing" if isinstance(e, _Nothing) else file_io.reason(e) or getattr(e, "kind", "") or ("full" if getattr(e, "errno", 0) == 28 or "No space left" in str(e) else "song" if "that song" in str(e) else failures.kind(e))
            job.update(state="failed", ended=self.now().isoformat(timespec="seconds"), why=why)
            self._save()

    def _why(self, job: dict) -> str:
        if job.get("why") in file_io.MESSAGES:
            return file_io.MESSAGES[job["why"]]
        why = {"nothing": "nothing in those clips stood out enough", "timeout": "it took too long", "full": "the disk is full", "song": "I can't find a steady beat in that song, or it's too short"}.get(job.get("why"), failures.reason(job.get("why")))
        return f"I couldn't make your highlight reel, {self.user}: {why}. Your clips are as they were."

    def _subject(self, job: dict) -> str:
        return "your highlight reel"

    def _tell(self, job: dict) -> str:
        job["told"], self.told_at = True, time.monotonic()
        self._save()
        if job["state"] == "failed":
            return self._why(job)
        n = len(job["shots"])
        return f"Your highlight reel is ready, {self.user}: {_aloud(job['seconds'])}, with {'one moment' if n == 1 else f'{n} moments'}. Say \"show me my highlight reel\"."

    def tell(self):
        if not self.game():
            super().tell()

    def resume(self):
        """After a restart: what was cut off begins again, once."""
        with self._lock:
            for job in self.jobs:
                if job["state"] == "running":
                    if job["tries"] > 1:
                        job.update(state="failed", ended=self.now().isoformat(timespec="seconds"), why="other")
                    else:
                        job["state"] = "waiting"
            self._save()
        for left in self.folder.glob("*.part.mp4") if self.folder.is_dir() else ():
            left.unlink(missing_ok=True)
        self._due()


class _Nothing(Exception):
    """There is nothing in the clips to show."""


def _aloud(seconds: float) -> str:
    n = round(seconds)
    minutes, rest = divmod(n, 60)
    if not minutes:
        return f"{n} seconds"
    first = "a minute" if minutes == 1 else f"{minutes} minutes"
    return f"{first} and {rest} seconds" if rest else first


def make_reels(cfg) -> Reels | None:
    """From `reels:` in config.yaml; on when it's missing, None when switched off. Clips are looked for where `replays:` says."""
    c = cfg.raw.get("reels") or {}
    if not c.get("enabled", True):
        return None
    workspace, quiet, clips = cfg.path(cfg.codex.get("workspace", "./workspace")), cfg.raw.get("headsup") or {}, cfg.raw.get("replays") or {}
    from .mac import IS_MAC

    folder = Path(str(c["folder"])).expanduser() if c.get("folder") else Path.home() / ("Movies" if IS_MAC else "Videos") / "Highlight reels"
    return Reels(folder=folder, small=workspace / "reels", homes=lambda: clip_homes(clips), own=Path(str(clips["folder"])).expanduser() if clips.get("folder") else None,
                 songs=Path(str(c.get("songs") or Path.home() / "Music")).expanduser(), seconds=int(c.get("seconds", 45)), style=str(c.get("music", "fast")), send_mb=float((cfg.raw.get("clips") or {}).get("send_mb", 15)),
                 path=workspace / ".jarvis_reels.json", user=str(cfg.raw.get("user_name", "sir")), quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"))
