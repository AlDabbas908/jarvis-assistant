"""Rewind my screen: "show me what was on my screen 10 minutes ago".

Off until the user turns it on ("keep my screen"), and it stays as they left it. While it is on, a picture of the monitor in use is kept every
ten seconds, for an hour, in memory and nowhere else: no file, no model, not the log, not the phone or the other computer. All of it goes when it
is turned off or Jarvis closes. rewind_eyes.py decides what may be in a picture, and takes none when it isn't sure.

- "Show me what was on my screen 10 minutes ago", "what was on my screen at 3:15?", "rewind my screen".
- Then "earlier", "a minute later", "at 3:10", "save that picture", or the slider under it.
- "Forget the last 10 minutes of my screen", "forget my screen", "stop keeping my screen", "are you keeping my screen?"

While nothing changes on the screen, no new picture is taken up: the last one only counts for longer. There are none in a game, or while nobody is there.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .mac import IS_MAC
from .personality import normalize
from .reckon import number

EVERY = 10              # seconds between looks
KEEP = 3600             # seconds a picture is kept
MOST_BYTES = 120 << 20  # of pictures. Past it every second one of the older half goes
WIDE = 1920             # pixels: small print can still be read
QUALITY = 80
SEEN_AT = (480, 270)    # the size at which two pictures are compared
STIRS, FEW = 14, 60     # a point is different if its grey is by more than this, and the screen if more points are: a few letters are enough, a clock isn't
SLACK = 2.5 * EVERY     # seconds after its last look a picture still stands for
SURE = 60               # seconds for "shall I?"
KEY = "rewind"

# ---------- what is said to him ----------
_LEAD = re.compile(r"^(?:(?:hey|so|and|ok|okay|oh|um|now|please|can you|could you|would you|jarvis) )+|(?: (?:please|jarvis|sir|again|for me))+$")
_MINE = r"(?:my|the|this) (?:pc |computer |laptop )?(?:screen|display|monitor)"
_N = r"(?:[a-z\d.]+(?: [a-z]+)?|a couple(?: of)?|a few)"
_LONG = rf"(?:half an hour|(?:a )?quarter of an hour|an hour|(?:{_N} )?(?:seconds?|secs?|minutes?|mins?|hours?))"
_AGO = rf"(?:(?:about|around|like|maybe|roughly|some) )?(?P<long>{_LONG}) (?:ago|back|earlier|before)"
_CLOCK = r"(?:at|from|to|around|about)(?: (?:about|around))? (?P<h>\d{1,2})(?:[ :](?P<m>\d\d))?(?: ?(?P<ap>[ap]) ?m)?(?: o'?clock)?"
_SOON = r"(?:just now|a (?:moment|second|bit|little while|while) ago|a minute ago|earlier(?: on)?|before|just before)"
_LONG_AGO = r"(?:(?:on )?(?:yesterday|last night|monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?: (?:morning|afternoon|evening|night))?|last week|(?:\w+ )?days? ago|this morning)"
_WHEN = rf"(?:{_AGO}|{_CLOCK}|(?P<soon>{_SOON})|(?P<old>{_LONG_AGO}))"
_SHOW = re.compile(
    rf"(?:(?:show me|let me see|bring back|bring up|pull up|get back|go back to|take me back to|what was|what did i have|see)(?: again)?(?: to)? "
    rf"(?:what (?:was|i had|i saw)(?: (?:up|open|there))? on {_MINE}|on {_MINE}|{_MINE}(?: as it was| the way it was| how it was)?|(?:how|what) {_MINE} (?:looked|was)(?: like)?)|"
    rf"(?:what (?:did|was) {_MINE} (?:look(?:ed)? like|showing|like)|how did {_MINE} look))(?: (?:from |of )?{_WHEN})")
_WAS = re.compile(rf"what was (?:just |up )?on {_MINE}(?: just)?")
_REWIND = re.compile(rf"(?:rewind|scroll back|go back(?: in time)? on|wind back) {_MINE}(?: (?:back )?(?:by |to )?(?:{_WHEN}|(?P<by>{_LONG})))?")
_BACK = re.compile(rf"(?:go|take me) back (?P<by>{_LONG}) on {_MINE}")
_KEEPING = rf"(?:screen rewind|(?:the )?rewind(?:ing)?(?: of| for)? {_MINE})"
_ON = re.compile(rf"(?:turn|switch) on {_KEEPING}|(?:turn|switch) {_KEEPING} on|{_KEEPING} on|(?:start|begin|keep on) (?:keeping|remembering) (?:what's on |the last hour of )?{_MINE}|"
                 rf"(?:keep|remember) (?:what's on |the last hour of |an hour of )?{_MINE}|let me rewind {_MINE}")
_OFF = re.compile(rf"(?:turn|switch) off {_KEEPING}|(?:turn|switch) {_KEEPING} off|{_KEEPING} off|(?:stop|quit|don't|do not) (?:keep(?:ing)?|remember(?:ing)?|rewind(?:ing)?) (?:what's on |the last hour of )?{_MINE}(?: any ?more)?")
_STATUS = re.compile(rf"(?:are you|do you) (?:still )?(?:keep(?:ing)?|remember(?:ing)?) (?:what's on |pictures of )?{_MINE}|is {_KEEPING} (?:still )?on")
_FORGET = re.compile(rf"(?:forget|delete|erase|clear|wipe) (?:everything |all )?(?:(?:the )?(?:last|past) (?P<by>{_LONG}) of (?:what was on )?{_MINE}|what was on {_MINE}(?: (?:in |for )?the (?:last|past) (?P<by2>{_LONG}))?|{_KEEPING}|{_MINE} (?:rewind|history|pictures)|(?:the |all )?pictures of {_MINE})")
# With the picture up
_STEP = re.compile(rf"(?:(?:go |a bit |a little |even |further |show me |and )*)(?:(?P<by>{_LONG}) )?(?P<way>earlier|before(?: that)?|back|further back|back further|later|after(?: that)?|forward|forwards|on|further on)(?: than that)?")
_WAY = re.compile(rf"(?:go |skip |move )(?P<way>back|forward|forwards|on) (?P<by>{_LONG})")
_NEXT = re.compile(r"(?:the )?(?P<way>previous|next)(?: (?:one|picture|screen))?|the (?:one|screen|picture) (?P<way2>before|after)(?: (?:that|it))?")
_AT = re.compile(rf"(?:(?:and|what about|how about|show me|go|go back|now|it was) )*{_WHEN}")
_SAVE = re.compile(r"(?:save|keep) (?:it|that|this|(?:that|this|the) (?:picture|screen|one|screenshot))(?: (?:to|in) (?:my )?pictures)?")
_CLOSE = re.compile(r"(?:close|hide|dismiss) (?:it|that|this|(?:that|the|this) (?:picture|screen|one))")


def seconds_of(said: str) -> float | None:
    """ "a couple of minutes" -> 120, "an hour" -> 3600. None if it isn't a length of time."""
    t = said.strip()
    if t in ("half an hour", "quarter of an hour", "a quarter of an hour"):
        return 1800 if t.startswith("half") else 900
    m = re.fullmatch(r"(?:(?P<n>.+) )?(?P<unit>sec|min|hour)\w*", t)
    if not m:
        return None
    try:
        n = {"a couple": 2, "a couple of": 2, "a few": 3, "a": 1, "an": 1, None: 1}.get(m["n"]) or number(m["n"])
    except ValueError:
        n = None
    return n * {"sec": 1, "min": 60, "hour": 3600}[m["unit"]] if n else None


def clock_time(m: re.Match, now: datetime) -> float | None:
    """The last time it was that o'clock."""
    h, minute = int(m["h"]), int(m["m"] or 0)
    if h > 23 or minute > 59:
        return None
    hours = [h % 12 + (12 if m["ap"] == "p" else 0)] if m["ap"] else [h] if h > 12 or not h else [h % 12, h % 12 + 12]
    at = [now.replace(hour=x, minute=minute, second=30, microsecond=0) for x in hours]
    at = [a if a <= now + timedelta(seconds=30) else a - timedelta(days=1) for a in at]
    return min(max(at).timestamp(), now.timestamp())


# ---------- the pictures ----------
@dataclass
class Frame:
    id: int
    at: float       # first seen, and last
    until: float
    data: bytes     # a JPEG
    title: str      # of the window in front
    stretch: int    # the same for all of one stay in one window


class Hour:
    """The pictures of the last hour, oldest first."""

    def __init__(self, keep: float = KEEP, most: int = MOST_BYTES):
        self.keep, self.most, self.frames = keep, most, []
        self._next, self._stretch, self._last = 0, 0, None
        self._lock = threading.RLock()

    def add(self, picture, title: str, now: float):
        import numpy as np

        small = np.asarray(picture.convert("L").resize(SEEN_AT, 2), dtype=np.int16)
        with self._lock:
            newest = self.frames[-1] if self.frames else None
            if newest and self._last is not None and newest.title == title and 0 <= now - newest.until <= SLACK and int((np.abs(small - self._last) > STIRS).sum()) <= FEW:
                newest.until = now
                return
        if picture.width > WIDE:
            picture = picture.resize((WIDE, round(picture.height * WIDE / picture.width)))
        out = io.BytesIO()
        picture.convert("RGB").save(out, "JPEG", quality=QUALITY)
        with self._lock:
            if not newest or newest.title != title or now - newest.until > SLACK:
                self._stretch += 1
            self._next += 1
            self._last = small  # of the picture that is kept, or a page that changes little by little would never be new
            self.frames.append(Frame(self._next, now, now, out.getvalue(), title, self._stretch))
            self.sweep(now)

    def sweep(self, now: float) -> bool:
        """Let go of what is over an hour old. Whether anything was."""
        with self._lock:
            had = len(self.frames)
            self.frames = [f for f in self.frames if 0 <= now - f.until <= self.keep]
            while len(self.frames) > 3 and sum(len(f.data) for f in self.frames) > self.most:
                old = self.frames[:len(self.frames) // 2]
                self.frames = old[::2] + self.frames[len(old):]
            return len(self.frames) < had

    def drop(self, which) -> int:
        with self._lock:
            had = len(self.frames)
            self.frames = [f for f in self.frames if not which(f)]
            self._last = None  # what is on the screen now is new again
            return had - len(self.frames)

    def now(self) -> list[Frame]:
        with self._lock:
            return list(self.frames)

    def at(self, when: float) -> tuple[Frame, bool] | None:
        """(what was up then, or nearest to then; whether it really was then)."""
        frames = self.now()
        if not frames:
            return None
        for f, after in zip(frames, [*frames[1:], None]):
            if f.at <= when <= f.until + SLACK and (after is None or when < after.at):
                return f, True
        return min(frames, key=lambda f: max(f.at - when, when - f.until, 0)), False


def _clock(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%I:%M %p").lstrip("0")


def _long(seconds: float) -> str:
    n = max(0, round(seconds / 60))
    return "just now" if n == 0 else "a minute ago" if n == 1 else f"{n} minutes ago"


class Rewind:
    def __init__(self, eyes, *, user: str = "sir", file: Path | None = None, folder=None, clock=time.time, windows: bool = True):
        """eyes.see() -> (picture, title) or None. folder(): where a picture that is to be saved goes."""
        self.eyes, self.user, self.file, self.clock, self.here = eyes, user, file, clock, windows
        self.folder = folder
        self.stage = None                   # shows the picture; set by Brain
        self.busy = lambda: False           # a game is on, nobody is there, his lock screen is up; set by main
        self.changed = lambda **what: None  # for the display
        self.did = lambda what: None
        self.hour = Hour()
        self.asked = ""                     # the last request about this, set by Brain
        self.shown: int | None = None       # the picture that is up
        self._card = ""                     # by which the page asks for its pictures: a new one each time
        self._sure = 0.0
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self.on = False
        try:
            self.on = windows and bool(file and file.exists() and json.loads(file.read_text(encoding="utf-8")).get("on") is True)
        except (OSError, ValueError, AttributeError):
            pass

    # ---------- looking ----------
    def begin(self):
        """Go on as the user left it."""
        with self._lock:
            if self.on:
                self._stop.set()
                self._stop = threading.Event()
                threading.Thread(target=self._run, args=(self._stop,), name="rewind", daemon=True).start()
        self.changed(**self.state())

    def _run(self, stop: threading.Event):
        told = False
        while not stop.is_set():
            try:
                self.look(stop)
            except Exception as e:
                if not told:
                    told = True
                    print(f"[rewind] couldn't look ({e.__class__.__name__})")  # never the title
            stop.wait(EVERY)

    def look(self, stop: threading.Event | None = None):
        self.sweep()
        if self.busy():
            return
        seen = self.eyes.see()
        with self._lock:  # turned off, or something forgotten, while it looked
            if seen and self.on and not (stop and stop.is_set()):
                self.hour.add(*seen, self.clock())

    def sweep(self):
        if self.hour.sweep(self.clock()) and self._card and not any(f.id == self.shown for f in self.hour.now()):
            self._down()

    # ---------- on and off ----------
    def state(self) -> dict:
        return {"on": self.on}

    def turn(self, on: bool):
        with self._lock:
            if on == self.on:
                return
            self.on = on
            if on:
                self.begin()
            else:
                self._stop.set()
                self.wipe()
            self._save()
        self.changed(**self.state())

    def turn_off(self):
        self.turn(False)

    def _save(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps({"on": self.on}), encoding="utf-8")
            except OSError as e:
                print(f"[rewind] couldn't note whether it is on: {e.__class__.__name__}")

    def close(self):
        with self._lock:
            self._stop.set()
            self.hour.drop(lambda f: True)

    # ---------- forgetting ----------
    def forget(self, which) -> int:
        """Drop the pictures for which which(frame), from the display too."""
        with self._lock:
            n = self.hour.drop(which)
            if n and self._card:
                self._down()  # the page may have any of them
            return n

    def wipe(self):
        self.forget(lambda f: True)

    def drop(self, concerns):
        """The user wants something forgotten. What a picture shows can't be read, so it goes by the window's title."""
        self.forget(lambda f: concerns(f.title))

    def _down(self):
        self._card, self.shown = "", None
        if self.stage:
            self.stage.take_down(KEY)

    # ---------- by voice ----------
    def _up(self) -> bool:
        s = self.stage
        return bool(self._card and s and "card" in s.open and (s.card or {}).get("key") == KEY)

    def handle(self, text: str, fresh: bool = False, away: bool = False) -> str | None:
        """What to say if this is about the screen as it was, or None. fresh: the last thing talked about was this. away: asked from the
        phone or the other computer."""
        t, was = normalize(re.sub(r"(?<=\d)[.:](?=\d\d\b)", " ", re.sub(r"\b([ap])\.m\b\.?", r"\1m", text.replace("’", "'"), flags=re.I))), None
        while t != was:
            was, t = t, _LEAD.sub("", t).strip()
        sure, self._sure = self._sure, 0.0
        if fresh and sure > self.clock() and not away:
            from .actions.runner import confirm_reply

            answer = confirm_reply(text)
            if answer:
                return self._start() if answer == "yes" else f"Very good, {self.user}. I'm not keeping your screen."
        do = next((d for d, rx in (("off", _OFF), ("status", _STATUS), ("on", _ON), ("forget", _FORGET)) if rx.fullmatch(t)), "")
        m = None if do else _SHOW.fullmatch(t) or _REWIND.fullmatch(t) or _BACK.fullmatch(t) or _WAS.fullmatch(t)
        if do or m:
            if not self.here:
                return f"I can only do that on a Windows PC, {self.user}."
            if do == "off":
                was_on = self.on
                self.turn(False)
                return f"I've stopped keeping your screen, {self.user}, and what I had is gone." if was_on else f"I wasn't keeping your screen, {self.user}."
            if do == "status":
                return f"I'm keeping the last hour of your screen, {self.user}, in memory on this PC only." if self.on else f"I'm not keeping your screen, {self.user}. Say keep my screen, and I will."
            if do == "forget":
                return self._forget(t)
            if away:
                return f"I only do that for someone who is at the PC itself, {self.user}."
            return self._start() if do == "on" else self._ask(m)
        return self._after(t) if fresh and not away and self._up() else None

    def _start(self) -> str:
        if self.on:
            return f"I already am, {self.user}. Ask me what was on your screen ten minutes ago."
        self.turn(True)
        return (f"I'll keep the last hour of your screen from now on, {self.user}, in memory on this PC only. "
                "I leave out private windows, sign-in pages and passwords. Say stop keeping my screen to end it.")

    def _forget(self, t: str) -> str:
        m = _FORGET.fullmatch(t)
        by = m["by"] or m["by2"]
        seconds = seconds_of(by) if by else None
        if by and not seconds:
            return f"How far back should I forget, {self.user}? Say it in minutes."
        since = self.clock() - seconds if seconds else 0
        self.forget(lambda f: f.until >= since)
        on = " I'm still keeping it from now on." if self.on else ""
        return f"Forgotten, {self.user}: {f'the last {by}' if by else 'all I had'} of your screen.{on}"

    def _when(self, m: re.Match) -> float | None:
        """The time that is meant. None if it is more than an hour ago, or can't be told."""
        d, now = m.groupdict(), self.clock()
        if d.get("old"):
            return None
        if d.get("h"):
            when = clock_time(m, datetime.fromtimestamp(now))
        elif long := d.get("long") or d.get("by"):
            seconds = seconds_of(long)
            when = now - seconds if seconds else None
        else:
            when = now - 60
        return when if when is not None and now - when <= KEEP + 90 else None

    def _ask(self, m: re.Match) -> str:
        if not self.on:
            self._sure = self.clock() + SURE
            return f"I haven't been keeping your screen, {self.user}, so I can't go back. Shall I keep the last hour of it from now on, on this PC only?"
        when = self._when(m)
        if when is None:
            return f"I only keep the last hour of your screen, {self.user}."
        return self._show(when)

    def _show(self, when: float) -> str:
        self.sweep()
        found = self.hour.at(when)
        if not found:
            return f"I have nothing of your screen yet, {self.user}. I leave out private windows, games, my own window and anything with a password."
        if not self.stage:
            return f"I have it, {self.user}, but my display is off, so I can't show you."
        f, then = found
        if not self._put(f):
            return f"I can't show it just now, {self.user}."
        now = self.clock()
        if then:
            return f"Your screen at {_clock(when)}, {_long(now - when)}."
        return f"I kept nothing at {_clock(when)}, {self.user}. This is the nearest, from {_clock(f.at if f.at > when else f.until)}."

    def _put(self, f: Frame) -> bool:
        frames = self.hour.now()
        self.shown = f.id
        if not self._up():
            self._card = uuid.uuid4().hex
        self.stage.put_up("Your screen", "Only on this PC, for an hour.", kind="rewind", key=KEY, private=True, show=self._card, at=f.id,
                          times=[[x.id, _clock(x.at), round(x.at)] for x in frames])
        return self._up()

    def _after(self, t: str) -> str | None:
        """With the picture up."""
        if _CLOSE.fullmatch(t):
            self._down()
            return "Closed."
        if _SAVE.fullmatch(t):
            return self._save_picture()
        frames = self.hour.now()
        i = next((i for i, f in enumerate(frames) if f.id == self.shown), None)
        if i is None:
            return None
        if m := _STEP.fullmatch(t) or _WAY.fullmatch(t) or _NEXT.fullmatch(t):
            d = m.groupdict()
            back = (d.get("way") or d.get("way2")).split()[0] in ("earlier", "before", "back", "further", "previous") and not (d.get("way") or "").endswith("on")
            if d.get("by"):
                seconds = seconds_of(d["by"])
                if not seconds:
                    return None
                when = (frames[i].at if back else frames[i].until) + (-seconds if back else seconds)
                if frames[0].at - SLACK <= when <= frames[-1].until + SLACK:
                    return self._show(when)
                i = -1 if back else len(frames)
            else:
                i += -1 if back else 1
            if not 0 <= i < len(frames):
                self._put(frames[0 if back else -1])
                return f"That's the {'furthest back' if back else 'latest'} I have, {self.user}."
            self._put(frames[i])
            return f"{_clock(frames[i].at)}."
        if m := _AT.fullmatch(t):
            when = self._when(m)
            return self._show(when) if when is not None else f"I only keep the last hour of your screen, {self.user}."
        return None

    def _save_picture(self) -> str:
        f = next((f for f in self.hour.now() if f.id == self.shown), None)
        if not f:
            return f"That one is gone, {self.user}. I only keep an hour."
        try:
            folder = Path(self.folder()) / "Screen rewind"
            folder.mkdir(parents=True, exist_ok=True)
            name = f"Screen {datetime.fromtimestamp(f.at):%Y-%m-%d %H.%M.%S}"
            path = next(p for n in range(1, 1000) if not (p := folder / f"{name}{f' ({n})' if n > 1 else ''}.jpg").exists())
            with path.open("xb") as out:
                out.write(f.data)
        except (OSError, StopIteration):
            return f"I couldn't save it, {self.user}. Check that there's room in your Pictures."
        self.did("saved a picture of your screen from earlier")
        return f"Saved in your Pictures, {self.user}, in Screen rewind. That one stays until you delete it."

    # ---------- the page ----------
    def picture(self, card: str, n: int) -> bytes:
        """The bytes of one picture, for the card that is up and no other."""
        if not card or card != self._card or not self._up():
            return b""
        self.sweep()
        return next((f.data for f in self.hour.now() if f.id == n), b"")

    def from_page(self, card: str, n: int) -> bool:
        """The slider was moved to one."""
        if card != self._card or not any(f.id == n for f in self.hour.now()):
            return False
        self.shown = n
        return True

    # ---------- the page of all he keeps (known.py) ----------
    def rows(self) -> list[tuple[int, str, float]]:
        """(which stay in one window, what to call it, when it began), the newest first."""
        by: dict[int, list[Frame]] = {}
        for f in self.hour.now():
            by.setdefault(f.stretch, []).append(f)
        return [(s, f"{_clock(fs[0].at)} to {_clock(fs[-1].until)}: {fs[-1].title or 'your screen'}", fs[0].at) for s, fs in sorted(by.items(), reverse=True)]


def make_rewind(cfg, brain, desktop=None) -> Rewind | None:
    """From `rewind:` in config.yaml. None when it is switched off there."""
    import sys

    c = cfg.raw.get("rewind") or {}
    if not c.get("enabled", True):
        return None
    windows, eyes = sys.platform == "win32" and not IS_MAC, None
    if windows:
        from .actions.windows import Desktop
        from .rewind_eyes import RewindEyes

        eyes = RewindEyes(desktop or Desktop(brain.actions.pc), leave_out=c.get("leave_out") or ()) if getattr(brain.actions, "pc", None) else None
    from .rewind_eyes import pictures_folder

    return Rewind(eyes, user=str(cfg.raw.get("user_name", "sir")), file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_rewind.json", folder=pictures_folder, windows=windows and eyes is not None)
