"""Being woken like in the films: "wake me up like Tony Stark at 7", "... to AC/DC", "... every weekday at 7".

At that time his screen warms up like a sunrise (hud/static/sunrise.js), music fades in over a minute, and he says the time,
the weather and what is first. "Five more minutes" turns it all off and starts it again then. "Good morning" ends it, and the
first one of the day gets the briefing, as always. No model call.

It is an ordinary alarm (reminders.py, repeats.py) whose `what` says FILM, so listing, cancelling, sharing and "snooze" are theirs,
and an older Jarvis on the user's other computer simply sounds it as an alarm.

It has to wake the user even when a part of it fails. Each part is tried by itself, without the screen or the music he still talks,
after two lines nobody answers there is the usual alarm sound too, and if he can't do any of it, it becomes the usual alarm.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import clock as times, own_hand
from .lead_in import without
from .mac import IS_MAC
from .personality import normalize, part_of_day

FILM = "film"             # what such an alarm is about; "film to AC/DC" with music of its own
LIGHT_FIRST = 20.0        # seconds of light and music before he speaks
GAP = 45.0                # between one line and the next
LINES = 8                 # how often he says something, if nobody answers
SOFTLY = 2                # that many lines come without the alarm sound
FADE_IN, FADE_OUT = 60.0, 3.0
UNDER_HIM = 0.35          # how loud the music is while he talks, as a share
GIVE_UP = 30 * 60.0       # music nobody has answered goes off after this
NO_MUSIC = 25.0           # seconds Spotify gets to start
KEEP_AWAKE = timedelta(hours=12)
LOOK_EVERY = 30.0

_FILMS = r"(?:films?|movies?|cinema)"
_HERO = r"(?:tony(?: starks?| stark's)?|iron ?man|jarvis (?:wakes|does) (?:up )?tony(?: stark)?)"
_LIKE = rf"(?:(?:just )?(?:like|as) (?:(?:they do |it's |i'm |i am )?in )?(?:(?:a|an|the|some) )?(?:{_FILMS}(?: star)?|{_HERO})(?: (?:does|do|movies?|films?))?|(?:in )?{_FILMS}[- ]style|(?:tony stark|iron ?man)[- ]style|with (?:a |the )?sunrise(?: and music)?)"
_KIND = rf"(?:{_FILMS}|cinematic|sunrise|{_HERO})(?:[- ]style)? (?=(?:alarm|wake[- ]?up)\b)"
_WAKING = re.compile(r"\b(?:wake me|alarm)\b", re.I)
_CUT = re.compile(rf"(?:\s*,)?\s+{_LIKE}\b(?:,(?=\s))?|(?<=\s){_KIND}", re.I)
_HOUR = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight)"
_DAYS = r"(?:tomorrow|every (?:\w*day|morning)|on (?:mon|tues|wednes|thurs|fri|satur|sun)days?|(?:this|in the) morning)"
_MUSIC = re.compile(rf",?\s+(?<!quarter )(?:to|with|(?:and )?play(?:ing)?)\s+(?P<music>.+?)(?=\s+(?:at (?:\d|half\b|quarter\b|{_HOUR}\b)|{_DAYS}\b)|\s*[.!?]*$)", re.I)
_TIME = re.compile(rf"(?:\d[\d:. ]*|{_HOUR}(?: \w+)?)(?: ?[ap]\.?m\.?)?", re.I)

_UP = re.compile(r"(?:(?:ok|okay|alright|all right|yes|yeah|fine|right) )?(?:i'm|i am|im) (?:up|awake)(?: now| already)?")
_MORNING = re.compile(r"(?:good )?morning\b.*")
_LATER = re.compile(r"(?:snooze\b.*|.*\b(?:more|another)\b.*\b(?:minutes?|mins?|hours?)\b.*|(?:wake|remind) me(?: up)? again in .+)")
_QUIET = re.compile(r"(?:stop|enough|quiet|be quiet|shut up|that's enough|okay stop|(?:stop|cancel|turn off) (?:the |my )?(?:alarm|music|it|that))(?: (?:please|now|it|that))?")


def film(text: str) -> tuple[str, str]:
    """(the request as one for a plain alarm, what to keep with it). ("wake me up at 7", "film to AC/DC") for
    "wake me up like Tony Stark at 7 to AC/DC"; (text, "") for anything else."""
    text = text.replace("’", "'")
    if not _WAKING.search(text) or not _CUT.search(text):
        return text, ""
    plain = _CUT.sub("", text, count=1)
    m = next((m for m in _MUSIC.finditer(plain) if not _TIME.fullmatch(m["music"])), None)
    music = re.sub(r"^some ", "", m["music"].strip(" ,.'\"")) if m else ""
    if m:
        plain = plain[:m.start()] + plain[m.end():]
    generic = re.fullmatch(r"(?:my )?(?:music|songs?|spotify|sunrise|a sunrise)", music, re.I)
    return re.sub(r"\s+", " ", plain).strip(" ,"), f"{FILM} to {music}" if music and not generic else FILM


def is_film(what: str) -> bool:
    return what == FILM or what.startswith(f"{FILM} to ")


def music_of(what: str) -> str:
    return what.removeprefix(f"{FILM} to ") if what.startswith(f"{FILM} to ") else ""


def described(what: str) -> str:
    """After "I'll wake you at 7 AM"."""
    return f", like in the films{f', to {music_of(what)}' if music_of(what) else ''}" if is_film(what) else ""


def _said(at: datetime) -> str:
    return at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


@dataclass
class Morning:
    """What is known of the day as he wakes the user: for him to say, and in short for the screen."""
    said: str = ""
    outside: tuple = ()
    first: tuple = ()
    again: str = ""  # what is first, for the lines after the first one


def morning(got: dict, missing: dict, now: datetime) -> Morning:
    """got, missing: as from Briefing.look. A part that couldn't be read is left out, never taken to be empty."""
    m, said = Morning(), []
    w = got.get("weather")
    if w and w.get("temp") is not None:
        today = next((d for d in w.get("days") or [] if d.get("date") == now.date().isoformat()), None) or {}
        high, temp = today.get("max"), round(w["temp"])
        text = (w.get("text") or "").lower().removesuffix(" sky")
        warmer = high is not None and round(high) >= temp + 2
        like = f" and {text}" if text in ("clear", "mostly clear", "partly cloudy", "overcast") else f" with {text}" if text else ""
        said.append(f"It's {temp} degrees outside{like}{f', going up to {round(high)}' if warmer else ''}.")
        m.outside = tuple(x for x in (f"{temp}°{f', {text}' if text else ''}", f"{round(high)}° later" if warmer else "") if x)
    ahead = [(x["start"], x["subject"]) for x in got.get("lessons") or [] if x.get("start") and x["start"] > now]
    ahead += [(e["start"], e["subject"]) for e in got.get("calendar") or [] if not e.get("all_day") and e["start"] > now and e["start"].date() == now.date()]
    if ahead:
        at, what = min(ahead, key=lambda x: x[0])
        said.append(f"First is {what}, at {_said(at)}.")
        m.first, m.again = (what, _said(at)), f"{what} is at {_said(at)}."
    elif not {"lessons", "calendar"} & set(missing) and {"lessons", "calendar"} <= set(got):
        said.append("There's nothing on your calendar today.")
        m.first = ("Nothing today",)
    m.said = " ".join(said)
    return m


def line(n: int, user: str, now: datetime, m: Morning) -> str:
    """The nth thing he says, from 0. It is polite at first."""
    t = _said(now)
    if n == 0:
        return f"{part_of_day(now)}, {user}. It's {t}. {m.said}".strip()
    return [f"It's {t}, {user}. {m.again or 'Time to get up.'}", f"It's {t}, {user}. I'm told the hard part is sitting up.",
            f"It is now {t}, {user}. This is your alarm, and I shall keep at it."][(n - 1) % 3]


class Music:
    """The user's own music, brought up from nothing and put away again. Only Spotify's volume is touched, not the PC's, and
    where it was is kept in a file, so that a Jarvis closed half-way through leaves it no quieter."""

    def __init__(self, pc, sound=None, file: Path | None = None, clock=time.monotonic, tick: float = 0.3):
        self.pc, self.sound, self.file, self.clock, self.tick = pc, sound, file, clock, tick
        self.mine = False     # it was started here, and is on
        self.under = False    # he is talking
        self._full: dict[str, float] = {}
        self._over = threading.Event()   # to fade out
        self._stay = threading.Event()   # to stay on, at its full volume
        self._thread: threading.Thread | None = None

    def begin(self, what: str = "", then=lambda: None):
        """what: what to play, else whatever Spotify had on. then: called once it is on, as it may have come to the front for that."""
        self.end()  # whatever is left of the last time
        self._over, self._stay = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, args=(what, then, self._over, self._stay), daemon=True, name="wake-up music")
        self._thread.start()

    def end(self):
        """Fade it out and pause it."""
        self._over.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(FADE_OUT + 6)

    def leave_on(self):
        self._stay.set()

    def mend(self):
        """At the start: put Spotify's volume back if the last run ended in the middle of this."""
        if not self.file or not self.file.exists():
            return
        try:
            self._full = {str(k): float(v) for k, v in json.loads(self.file.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            self._full = {}
        if not self._full or set(self._full) & set(self._now()):  # else Spotify isn't open: it is tried again later
            self._put_back()

    # ----------
    def _now(self) -> dict[str, float]:
        if not self.sound:
            return {}
        try:
            return {k: v for k, v in self.sound.windows.volumes().items() if "spotify" in k.lower()}
        except Exception as e:
            print(f"[wake-up] couldn't see Spotify's volume: {e}")
            return {}

    def _set(self, share: float):
        """Spotify's volume, as a share of what it was. Not while the user talks: then it is turned down for them already (Sound.quieten)."""
        if not self.sound or getattr(self.sound, "_turned_down", None):
            return
        now = self._now()
        new = {k: v if v > 0.05 else 1.0 for k, v in now.items() if k not in self._full}
        if new:
            self._full.update(new)
            self._keep()
        to = {k: self._full[k] * share for k in now}
        if to:
            try:
                self.sound.windows.set_volumes(to)
            except Exception as e:
                print(f"[wake-up] couldn't change Spotify's volume: {e}")

    def _keep(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps(self._full), encoding="utf-8")
            except OSError:
                pass

    def _put_back(self):
        if self.sound and self._full:
            try:
                self.sound.windows.set_volumes(self._full)
            except Exception as e:
                print(f"[wake-up] couldn't put Spotify's volume back: {e}")
                return
        self._full = {}
        if self.file:
            self.file.unlink(missing_ok=True)

    def _playing(self) -> bool:
        try:
            return bool(self.pc.spotify_playing())
        except Exception:
            return False

    def _run(self, what: str, then, over: threading.Event, stay: threading.Event):
        if self._playing():
            return  # it is on already, and not by him
        failed = threading.Event()

        def play():
            try:
                self.pc.play_music(what) if what else self.pc.spotify_resume()
            except Exception as e:
                print(f"[wake-up] the music didn't start: {e}")
                try:
                    if not what:
                        raise
                    self.pc.spotify_resume()  # something is better than nothing
                except Exception:
                    failed.set()
        self._set(0)
        starting = threading.Thread(target=play, daemon=True)
        starting.start()
        try:
            since = self.clock()
            while not self._playing():
                self._set(0)
                if over.is_set() and not starting.is_alive() or failed.is_set() or self.clock() - since > NO_MUSIC:
                    if self._playing():
                        break
                    return
                time.sleep(self.tick)
            self.mine, began, under = True, self.clock(), 1.0
            starting.join(5)
            then()
            while not over.is_set():
                t = 1.0 if stay.is_set() else min(1.0, (self.clock() - began) / FADE_IN)
                under += ((UNDER_HIM if self.under and not stay.is_set() else 1.0) - under) * 0.5
                level = (0.04 + 0.96 * t ** 1.7) * under
                self._set(level)
                if stay.is_set() and level > 0.97 and not getattr(self.sound, "_turned_down", None):
                    return
                if not self._playing() or self.clock() - began > GIVE_UP:  # paused by hand, or nobody is there
                    break
                over.wait(self.tick)
            else:
                t = min(1.0, (self.clock() - began) / FADE_IN)
                level, left = (0.04 + 0.96 * t ** 1.7) * under, 1.0
                gone = self.clock()
                while left > 0:
                    left = max(0.0, 1 - (self.clock() - gone) / FADE_OUT)
                    self._set(level * left)
                    time.sleep(min(self.tick, 0.1))
            if self._playing():
                self.pc.media("pause")
                time.sleep(min(self.tick, 0.3))  # or the end of the song is heard at its full volume
        except Exception as e:
            print(f"[wake-up] {e.__class__.__name__}: {e}")
        finally:
            self.mine = False
            self._put_back()


class WakeUp:
    def __init__(self, brain, music: Music | None = None, *, user: str = "sir", always: bool = False, what: str = "", loud: int = 40,
                 now=times.now, awake=None):
        """always: every alarm in the morning is one of these. what: the music, when none was named. loud: the PC's volume is turned up to this if it is lower."""
        self.brain, self.music, self.user, self.always, self.what, self.loud, self.now = brain, music, user, always, what, loud, now
        self.awake = awake
        self.on = False
        self._hushed = 0.0                         # when they last told it to stop, in words that are for this alone
        self.say = lambda text, sound: None        # set in main.py
        self.show = lambda **data: None            # tells the page
        self.wake_screen = lambda: None            # the monitor on, and his window in front
        self.to_phone = lambda due: None
        self.usual = lambda text: None             # the usual alarm
        self.not_now = lambda: ""                  # why it should be a usual alarm this time
        self.last_request = lambda: 0.0
        self.closing = threading.Event()
        self._stop = threading.Event()
        self._on_page: dict = {"do": "end"}
        self._lock = threading.Lock()

    # ---------- when it is time ----------
    def takes(self, what: str, due: datetime) -> bool:
        """Whether this alarm is one of these. If so it has begun."""
        if not is_film(what) and not (self.always and 4 <= due.hour < 12) or self.not_now():
            return False
        with self._lock:
            if self.on:
                return True  # another alarm in the middle of this one
            self.on = True
            self._stop = threading.Event()
        threading.Thread(target=self._run, args=(what if is_film(what) else FILM, due, self._stop), daemon=True, name="wake-up").start()
        return True

    def _try(self, part, *args, **named):
        try:
            return part(*args, **named)
        except Exception as e:  # the rest of it must still wake them
            print(f"[wake-up] {e.__class__.__name__}: {e}")

    def _run(self, what: str, due: datetime, stop: threading.Event):
        started, spoken = time.time(), 0
        found: dict = {}
        try:
            self._rang(due, what)
            self._try(self.to_phone, due)  # first: once the screen is woken, it looks as if somebody had come back to it
            self._try(self.wake_screen)
            self._page(do="begin", greeting=f"{part_of_day(due)}, {self.user}.", rise=LIGHT_FIRST * 2)
            self._try(self._loud_enough)
            if self.music:
                self._try(self.music.begin, music_of(what) or self.what, self.wake_screen)
            looking = threading.Thread(target=lambda: found.update(m=self._try(self._look)), daemon=True)
            looking.start()
            stop.wait(max(0.0, LIGHT_FIRST / 2))
            looking.join(max(0.0, LIGHT_FIRST / 2))
            m = found.get("m") or Morning()
            if m.outside or m.first:
                self._page(do="facts", outside=m.outside, first=m.first)
            stop.wait(max(0.0, started + LIGHT_FIRST - time.time()))
            while spoken < LINES and not self._answered(started, stop):
                now = self.now()
                self._rang(due, what)
                if self.music:
                    self.music.under = True
                try:
                    self.say(line(spoken, self.user, now, m), spoken >= SOFTLY)
                finally:
                    if self.music:
                        self.music.under = False
                spoken += 1
                until = time.time() + GAP
                while time.time() < until and not self._answered(started, stop):
                    stop.wait(0.2)
            if not stop.is_set() and self._answered(started, stop):
                stop.wait(5)  # what they said is on its way to heard()
        except Exception as e:
            print(f"[wake-up] {e.__class__.__name__}: {e}")
            if not spoken and not stop.is_set():
                self._try(self.usual, f"It's {due.strftime('%I:%M %p').lstrip('0')}, {self.user}. This is your alarm.")
        finally:
            if not stop.is_set():
                answered = self._answered(started, stop)
                self.end(music="stay" if answered else "")
            self._try(self.brain.log.write, "wake_up", lines=spoken, answered=bool(stop.is_set() and spoken < LINES), music=music_of(what) or self.what or "what was on")

    def _answered(self, started: float, stop: threading.Event) -> bool:
        return stop.is_set() or self.closing.is_set() or self.last_request() > started

    def _rang(self, due: datetime, what: str):
        """So that "five more minutes" is about this."""
        if self.brain.reminders:
            self.brain.reminders.rang_now("alarm", due, what)

    def _page(self, **data):
        with self._lock:
            self._on_page = {**(self._on_page if data["do"] == "facts" else {}), **data, "do": "begin"} if data["do"] != "end" else dict(data)
        self._try(lambda: self.show(**data))

    def shown(self) -> dict:
        """For a page that is opened in the middle of it."""
        with self._lock:
            return dict(self._on_page)

    def _loud_enough(self):
        pc, sound = self.brain.actions.pc, getattr(self.brain.actions, "sound", None)
        if sound:
            sound.for_music()  # not into the headset on the desk
        now = pc.volume_now()
        if now and now[1]:
            pc.volume("unmute")
        if now and now[0] < self.loud:
            pc.volume("set", self.loud)

    def _look(self) -> Morning:
        b, now = self.brain.briefing, self.now()
        if b is None:
            return Morning()
        got, missing = b.look([p for p in ("weather", "calendar", "lessons") if p in b.include or p == "lessons" and "school" in b.include], now.date(), LIGHT_FIRST * 0.8)
        return morning(got, missing, now)

    # ---------- when they answer ----------
    def heard(self, text: str) -> str:
        """Told of everything the user says or types. Returns what to answer: "I'm up" is a good morning."""
        if not self.on:
            return text
        t = re.sub(r"^(?:hey )?jarvis |(?: jarvis| please)+$", "", normalize(without(text)))  # "All right, I'm up"
        up = bool(_UP.fullmatch(t))
        later = bool(_LATER.fullmatch(t))
        self._hushed = time.time() if _QUIET.fullmatch(t) else 0.0
        self.end("" if up or later or _MORNING.fullmatch(t) or _QUIET.fullmatch(t) else "stay", back_to_sleep=later)
        return "Good morning" if up else text

    def answer(self) -> str:
        """What to say to "stop the alarm", which was heard() just now: that is all it was about."""
        hushed, self._hushed = self._hushed, 0.0
        return f"Very good, {self.user}." if time.time() - hushed < 5 else ""

    def end(self, music: str = "", back_to_sleep: bool = False):
        """It is over. music: "stay" leaves it on, as they are up and asking for other things."""
        with self._lock:
            if not self.on:
                return
            self.on = False
            self._stop.set()
        self._page(do="end", how="sleep" if back_to_sleep else "up")
        if self.music:
            self.music.leave_on() if music == "stay" else threading.Thread(target=self.music.end, daemon=True).start()

    # ---------- until then ----------
    def next(self) -> datetime | None:
        found = [r.at for r in (self.brain.reminders.coming() if self.brain.reminders else []) if r.kind == "alarm" and (is_film(r.what) or self.always and 4 <= r.at.hour < 12)]
        return min(found, key=datetime.timestamp, default=None)

    def look_ahead(self, holding: bool) -> bool:
        """Whether the computer is to be kept from going to sleep by itself: tonight there is one of these, and it is plugged in."""
        due = self.next()
        want = bool(self.on or due and times.elapsed(due, self.now()) < KEEP_AWAKE and plugged_in())
        if self.awake and want != holding:
            self.awake.on() if want else self.awake.off()
        return want

    def run(self):
        """For ever, on its own thread (Windows ties staying awake to the thread that asked)."""
        holding = False
        if self.music:
            self._try(self.music.mend)
        while not self.closing.is_set():
            got = self._try(self.look_ahead, holding)
            holding = holding if got is None else got
            if self.music and self.music.file and self.music.file.exists() and not (self.music._thread and self.music._thread.is_alive()):
                self._try(self.music.mend)
            self.closing.wait(LOOK_EVERY)
        if holding and self.awake:
            self._try(self.awake.off)

    def close(self):
        self.closing.set()
        if self.on:
            self.end()
        if self.music and self.music._thread:
            self.music._thread.join(FADE_OUT + 3)


def plugged_in() -> bool:
    """A computer without a battery is."""
    try:
        import psutil

        battery = psutil.sensors_battery()
    except Exception:
        return False
    return battery is None or bool(battery.power_plugged)


def monitor_on():
    """Turn the monitor on if it has gone off by itself. Neither system does that for a program that only draws something."""
    own_hand.moved()
    if IS_MAC:
        import subprocess

        subprocess.Popen(["caffeinate", "-u", "-t", str(round(LIGHT_FIRST + GAP * LINES))], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif sys.platform == "win32":
        import ctypes

        for by in (1, -1):  # as if the mouse had been touched
            ctypes.windll.user32.mouse_event(1, by, 0, 0, 0)


def make_wake_up(cfg, brain, keep: bool = True) -> WakeUp | None:
    """From the `wake_up:` section of config.yaml. On when there is no such section."""
    c = cfg.raw.get("wake_up") or {}
    if not c.get("enabled", True) or not brain.actions:
        return None
    from .lessons import Awake

    file = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_wake_volume.json" if keep else None
    music = Music(brain.actions.pc, getattr(brain.actions, "sound", None), file) if c.get("music", True) is not False else None
    return WakeUp(brain, music, user=cfg.raw.get("user_name", "sir"), always=bool(c.get("always", False)), what=str(c.get("play") or "").strip(),
                  loud=max(0, min(100, int(c.get("volume", 40)))), awake=Awake())
