"""The command centre: "open my command centre". One monitor becomes a wall of live panels, with him in the middle: the day by the hour,
messages, music, his jobs, the weather and more, each moved, made bigger, swapped or taken away by voice.

It is his own window laid out another way (static/centre.js), not a second one: his window goes to the other monitor and fills it, and
goes back to where it was when the command centre is closed. With one monitor it is on that one. On a computer where his window can't be
moved it is laid out where it is.

What is where is kept in workspace/.jarvis_centre.json, as are whether it is up and on which monitor: it is there again after a restart.
Never what is on it: the messages are read from WhatsApp and Outlook as they are, held in memory while they are shown, and none is
marked as read or opened for it.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import corrections
from .actions.pc import ActionError
from .actions.windows import fills, screen_of
from .workspaces import _BRANDS, _SCREEN, _TV, _place

COLUMNS = ("left", "middle", "right")  # he is in the middle, above what is there
USUAL = {"left": ["day", "weather"], "middle": ["jobs"], "right": ["messages", "music"]}
USUAL_BIG = ("day", "messages")
# Each panel: what it is called when he speaks of it, and what the user may call it.
PANELS = {
    "day": ("your day", r"(?:day|today|schedule|calendar|timetable|agenda|lessons)"),
    "needs": ("what needs you", r"(?:what needs (?:me|you|my attention)|things? that needs? me|needs(?: me| you)?|to do(?: list)?|to dos)"),
    "messages": ("messages", r"(?:(?:whatsapp |unread |new )?(?:messages?|texts|chats?)|whats ?apps?|inbox|e ?mails?|mail)"),
    "music": ("the music", r"(?:music(?: player)?|songs?|now playing|what's playing|track)"),
    "jobs": ("my jobs", r"(?:(?:background )?jobs|tasks|work|steps|what (?:you're|you are) (?:doing|working on))"),
    "weather": ("the weather", r"(?:weather(?: forecast)?|forecast)"),
    "system": ("the system", r"(?:system(?: stats| vitals| status)?|vitals|(?:pc|computer) (?:stats|vitals|status)|performance)"),
    "plans": ("your plan usage", r"(?:(?:plan )?usage|plans|limits|(?:usage|plan) limits)"),
    "talk": ("our conversation", r"(?:conversation|transcript|log|chat log|what (?:we|i) said)"),
    "reminders": ("your reminders", r"(?:reminders?|timers?|alarms?)"),
}
# A name for each that its own pattern takes.
NAMED = {"day": "day", "needs": "what needs me", "messages": "messages", "music": "music", "jobs": "jobs", "weather": "weather", "system": "system", "plans": "usage", "talk": "conversation", "reminders": "reminders"}
MAIL_SECONDS = 120       # how often Outlook is asked for what is unread
MAIL_BACK = timedelta(days=2)
MOST_MESSAGES = 12
OPEN_SECONDS = 25.0      # how long his window gets to open
SETTLE_SECONDS = 8.0     # and to fill the monitor it opened on, before it is moved to another
FREE_SECONDS = 5.0       # how often he looks whether a game or a film has left the monitor
JUST_NOW = 45.0          # how long "make it bigger" is still about the panel just moved
# These are also the names of apps, or are said of other things, so they are only a panel when that is said: "my mail panel", "put WhatsApp on the wall".
_LOOSE = re.compile(r"(?:whats ?apps?|e ?mails?|mail|inbox|calendar|chats?|texts|work|today|tasks|track|log|songs?|plans|limits|steps|performance)")
_LEAD = re.compile(r"^(?:(?:please|now|and|ok|okay|so|can you|could you|would you|will you|go ahead and|i want you to|i'd like you to) )+")
# His own panels (stage.py) that show the same as one on the wall.
ALSO = {"weather": "weather", "system": "system", "needs": "needs", "talk": "log", "plans": "models", "reminders": "timers"}

_CENTRE = r"(?:command (?:cent(?:er|re)|wall|board)|control room|war room|wall of (?:live )?panels|panel wall)"
_IT = rf"(?:(?:the|my|your|our|a) )?{_CENTRE}(?: (?:mode|view|screen|wall))?"
_MON = rf"(?:{_SCREEN.format('s')}|(?:the |my )?(?P<tv>{_TV}|{_BRANDS}))"
_MON2 = _MON.replace("?P<s>", "?P<s2>").replace("?P<tv>", "?P<tv2>")
_POLITE = r"(?: (?:please|now|again|for me|jarvis))*"
OPEN = re.compile(rf"(?:(?:(?:open(?: up)?|start|launch|activate|show(?: me)?|bring up|bring back|put up|pull up|turn on|switch on|switch to|go to|go into|enter|give me|set up|build|make|i want|i need|let's have|let me see|put|move|send|bring) {_IT}"
                  rf"|{_IT}(?: on)?|(?:turn|switch) {_IT} on|(?:be|become) {_IT})(?: (?:up )?(?:on|to|onto|over to) {_MON})?"
                  rf"|(?:turn|make|change|use) {_MON2} (?:into |as |to )?{_IT}){_POLITE}")
CLOSE = re.compile(rf"(?:(?:close|hide|leave|exit|stop|turn off|switch off|shut(?: down)?|put away|take down|take away|end|quit|get rid of|no more) {_IT}|{_IT} off|(?:turn|switch) {_IT} off){_POLITE}")

_THE = r"(?:(?:the|my|your|our|that|this) )?"
_NAME = "|".join(p for _, p in PANELS.values())
_KIND = r"(?: (?:panel|tile|card|bit|one))?"
_ON = rf"(?: (?:up )?(?:on|to|onto|in|from|off|of) (?:the |my |your )?(?:wall|{_CENTRE}))"
_SOME = rf"{_THE}(?:{_NAME}){_KIND}(?:(?: and|,) {_THE}(?:{_NAME}){_KIND})*"
_SIDE = r"(?P<side>left|right|middle|cent(?:er|re))(?: hand)?"
_END = r"(?P<end>top|upper|bottom|lower)"
_SPOT = (rf"(?:the )?(?:far |very )?(?:{_END}(?: (?:of|on) (?:the )?)? ?(?:{_SIDE})?|{_SIDE.replace('side', 'side2')}(?: {_END.replace('end', 'end2')})?)"
         r"(?: (?:side|column|corner|half))?")
_MOVES = r"(?:move|put|shift|slide|send|bring|stick|place|have|get|push|pull)"
MOVE = re.compile(rf"(?P<verb>{_MOVES} )?(?P<what>{_SOME}) (?:(?:over |up |down |back )?(?:to|on|in|into|onto|at) )?{_SPOT}{_ON}?{_POLITE}")
SHIFT = re.compile(rf"(?P<verb>{_MOVES}) (?P<what>{_SOME}) (?P<way>up|down|left|right|higher|lower){_POLITE}")
BESIDE = re.compile(rf"(?P<verb>{_MOVES} )?(?P<what>{_SOME}) (?P<how>under|underneath|below|beneath|above|over|on top of|next to|beside|with) (?P<by>{_THE}(?:{_NAME}){_KIND}){_ON}?{_POLITE}")
SIZE = re.compile(rf"make (?P<what>{_SOME})(?: a (?:bit|little|lot)| much)? (?P<how>bigger|larger|big|large|huge|taller|smaller|small|little|shorter|normal)(?: again)?{_ON}?{_POLITE}"
                  rf"|(?P<verb>enlarge|grow|expand|shrink) (?P<what2>{_SOME}){_ON}?{_POLITE}")
SWAP = re.compile(rf"(?:swap|switch|exchange|trade)(?: (?:the|both|my|two) (?P<sides>sides|columns)(?: (?:round|around|over))?"
                  rf"| (?:the |my )?(?P<ends>left (?:and|with) (?:the )?right(?: sides?)?)(?: (?:round|around|over))?"
                  rf"| (?P<a>{_THE}(?:{_NAME}){_KIND}) (?:and|with|for) (?P<b>{_THE}(?:{_NAME}){_KIND})(?: (?:round|around|over))?){_ON}?{_POLITE}")
HIDE = re.compile(rf"(?P<verb>hide|take away|take down|take|remove|get rid of|lose|drop|close|put away|clear) (?P<what>{_SOME})(?: (?:off|away|down))?(?P<on>{_ON})?{_POLITE}")
ADD = re.compile(rf"(?:show(?: me)?|add|put(?: up)?|bring(?: back| up)?|open|include|have|i want|give me|pin) (?P<what>{_SOME})(?: (?:up|back))?(?P<on>{_ON})?{_POLITE}")
_HOW = r"(?:to (?:normal|usual|the (?:usual|normal|default)(?: layout)?|how (?:it|they) (?:was|were)(?: before)?)|(?:how|where|the way|as) (?:it|they) (?:was|were)(?: before)?)"
RESET = re.compile(rf"(?:reset|restore) (?:the |my )?(?:wall|{_CENTRE}|panels|layout(?: of the wall)?)(?: layout)?{_POLITE}"
                   rf"|(?:put|set|change|arrange) (?:the wall|(?:all )?the panels|{_IT}) (?:back )?{_HOW}{_POLITE}")
BACK = re.compile(rf"(?:put|set|change|move) (?:it|that|them|everything) back(?: (?:again|{_HOW}))?{_POLITE}|(?:undo|reverse) (?:that|it)(?: move)?{_POLITE}")
_SAY = r"(?:(?:my|the) messages say|(?:the )?(?:words|text) (?:of|in) (?:my|the) messages|(?:(?:my|the) )?message (?:text|words|previews?)|(?:my|the) messages'? (?:text|words|previews?))"
WORDS = re.compile(rf"(?:(?P<off>hide|cover(?: up)?|blur|don'?t show|do not show|stop showing)|(?P<on>show(?: me)?|bring back|uncover)) (?:what )?{_SAY}{_ON}?{_POLITE}"
                   rf"|(?P<who>only show|just show|show only) who(?:'s| has| is)? (?:wrote|written|writing|messaged|it's from|they're from){_POLITE}")
# Said with nothing about the wall, these can be of the thing itself: "remove my reminders", "open my mail", "put the music back".
_PLAIN_HIDE = {"hide", "take away", "take down"}
_ONLY_THERE = {"weather", "system"}  # there is nothing else these could be taken from: "get rid of the weather"


def panel_named(said: str) -> str:
    """ "my whatsapp messages panel" -> "messages". "" if it is none of them."""
    said = re.sub(rf"^{_THE}", "", said.strip())
    return next((k for k, (_, names) in PANELS.items() if re.fullmatch(rf"{names}{_KIND}", said)), "")


_KIND_SAID = re.compile(r" (?:panel|tile|card)$")


def _named(said: str, sure=True) -> list[str]:
    """Each panel in "the music and my day". sure: it was said to be about the wall, so "WhatsApp" is the panel and not the app."""
    parts = re.split(r"(?:,| and) (?=\S)", said)
    out = [panel_named(x) for x in parts]
    if not all(out) or not sure and any(_LOOSE.fullmatch(re.sub(rf"^{_THE}", "", x)) for x in parts):
        return []
    return list(dict.fromkeys(out))


def _them(t: str, names: list[str]) -> str:
    """ "make it bigger" with the panels it is about."""
    if not names:
        return t
    said = " and ".join(NAMED[n] for n in names)
    return re.sub(r"^((?:\w+ ){0,3}?)(?:it|that|them|those|both)\b", lambda m: m[1] + said, t, count=1)


def _and(names: list[str]) -> str:
    names = [PANELS[n][0] for n in names]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _start(s: str) -> str:
    return s[:1].upper() + s[1:]


def _tidied(kept) -> dict:
    """A layout from the file, with only panels there are, each once."""
    seen, out = set(), {c: [] for c in COLUMNS}
    for c in COLUMNS:
        for p in (kept.get(c) if isinstance(kept, dict) else None) or ():
            if p in PANELS and p not in seen:
                seen.add(p)
                out[c].append(p)
    return out


class Centre:
    def __init__(self, stage, file: Path | None = None, clock=time.time):
        self.stage, self.file, self.clock = stage, file, clock
        self.window = None        # his AppWindow (window.py)
        self.reopen = lambda: None  # opens it, when it was closed
        self.workspaces = None    # moves windows (workspaces.py)
        self.own_monitor = None   # an OwnMonitor (own_monitor.py): the one he works on, if he has one
        self.brain = None
        self.user = "sir"
        self.on, self.words = False, True
        self.places, self.big = {c: list(USUAL[c]) for c in COLUMNS}, set(USUAL_BIG)
        self.at: dict = {}        # the monitor it is on: {"name", "label"}
        self.was: dict | None = None  # where his window was before: {"screen", "full", "part"}
        self._lock = threading.RLock()
        self._moving = threading.Lock()  # one move of the window at a time
        self._chats: list[dict] | None = None  # what is unread on WhatsApp; None until it has been seen
        self._mail: list[dict] | None = None   # and in Outlook; None while it is closed
        self._mail_at = 0.0
        self._mailing = threading.Lock()
        self._last: tuple[float, list[str]] = (0.0, [])  # when panels were last moved by voice, and which
        self._before = None       # the places as they were before that, for "put it back"
        self._opening = 0         # counts the times it was opened, so that what waited for an earlier one stops
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else {}
            if not d:
                return
            self.on, self.words = bool(d.get("on")), bool(d.get("words", True))
            self.places, self.big = _tidied(d.get("places")), {p for p in d.get("big") or () if p in PANELS}
            self.at = {k: str(v) for k, v in (d.get("at") or {}).items()}
            self.was = d["was"] if isinstance(d.get("was"), dict) else None
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"(the command centre: starting afresh, its file couldn't be read: {e.__class__.__name__})")

    def _save(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_name(self.file.name + ".new")
            new.write_text(json.dumps({"on": self.on, "words": self.words, "places": self.places, "big": sorted(self.big), "at": self.at, "was": self.was}), encoding="utf-8")
            new.replace(self.file)
        except OSError as e:
            print(f"(the command centre couldn't be saved: {e})")

    def _changed(self):
        self._save()
        self.stage._changed()

    # ---------- what the page is given ----------
    def shown(self) -> dict | None:
        """The part of the stage's picture that is about it: which panels are where. None while it is closed."""
        with self._lock:
            return {**{c: list(self.places[c]) for c in COLUMNS}, "big": sorted(self.big), "words": self.words} if self.on else None

    def has(self, panel: str) -> bool:
        with self._lock:
            return self.on and any(panel in self.places[c] for c in COLUMNS)

    def data(self) -> dict | None:
        """What the panels show that the page doesn't have already."""
        if not self.on:
            return None
        return {"messages": self.messages() if self.has("messages") else None,
                "lessons": self.lessons() if self.has("day") else [],
                "done": self.done() if self.has("jobs") else []}

    def about(self) -> str:
        """For the model's prompt."""
        with self._lock:
            if not self.on:
                return ""
            where = "; ".join(f"{c}: {', '.join(self.places[c])}" for c in COLUMNS if self.places[c])
            return f"Your command centre is up, a wall of panels the user can rearrange ({where or 'nothing on it'})."

    # ---------- opening and closing ----------
    def command(self, t: str) -> str | None:
        """Do what `t` (normalised) asks of it. None if it is about something else."""
        if not t or len(t.split()) > 24:
            return None
        t = _LEAD.sub("", t)
        whole = re.sub(r"\b(monitor|screen|display) (?:2|two)$", r"second \1", re.sub(r"\b(monitor|screen|display) (?:1|one)$", r"main \1", t))
        if self.on:  # it is "the wall" while it is up
            whole = re.sub(r"\b(?:the|my|your|this) wall\b", "the command centre", whole)
        if CLOSE.fullmatch(whole):
            return self.close()
        if m := OPEN.fullmatch(whole):
            found = m.groupdict()
            tv = found["tv"] or found["tv2"]
            return self.open("tv" if tv and re.fullmatch(_TV, tv) else tv or found["s"] or found["s2"] or "")
        return self._arrange(t) if self.on else None

    def open(self, where: str = "") -> str:
        with self._lock:
            there = self.on
            self.on = True
            self._mail_at = 0.0
            self._opening += 1
        try:
            said = self._go(where)
        except ActionError as e:
            if not there:
                with self._lock:
                    self.on = False
            return str(e)
        except Exception as e:  # his window can't be moved just now: it is laid out where that is
            print(f"[command centre] {e.__class__.__name__}: {e}")
            said = None
        self._changed()
        self._watch()
        if said is None:
            return "It's up already." if there else f"Your command centre's up, {self.user}."
        return said

    def close(self) -> str:
        with self._lock:
            if not self.on:
                return "It isn't up."
            self.on = False
            was, at, self.was, self.at = self.was, self.at, None, {}
            self._chats = self._mail = None
        self._changed()
        if was:
            threading.Thread(target=self._go_back, args=(was, at), name="command centre", daemon=True).start()
        return "Back to normal."

    def _watch(self):
        """WhatsApp's list is only watched while something waits for it (alerts.py). When something did already, it is there."""
        chats = getattr(getattr(getattr(self.brain, "actions", None), "messages", None), "chats", None)
        alerts = getattr(chats, "alerts", None)
        if alerts and self.waiting():
            if self._chats is None and alerts.rows is not None:
                self.saw(alerts.rows)
            alerts._wake.set()

    # ---------- his window ----------
    def _screens(self):
        """(the desktop, its monitors, his window), or None where he can't move it. Raises ActionError."""
        desktop = getattr(self.workspaces, "desktop", None)
        if desktop is None or self.window is None or not self.window.mine():
            return None
        w = desktop.own()
        return (desktop, desktop.screens(), w) if w else None

    def _which(self, said: str, now, screens):
        """The monitor meant. With none named: his own (own_monitor.py), or else the one that isn't the main one."""
        if said:
            return self.workspaces._pick(said, now, screens)
        own = self.own_monitor.screen(screens) if self.own_monitor else None
        if own or len(screens) == 1:
            return own or screens[0]
        spare = [s for s in screens if not s.main]
        return now if now in spare else spare[0]

    def _go(self, said) -> str | None:
        """Take his window there. What to say of it, or None if there is nothing special to say. Raises ActionError for a monitor that isn't there."""
        with self._moving:
            if not self.on:
                return None  # it was closed while his window opened
            try:
                found = self._screens()
            except ActionError:
                found = None
            if not found:
                if self.window is not None and getattr(self.window, "url", "") and not self._there() and not self.stage.bus.watched():  # it is closed, not a tab
                    self.reopen()
                    threading.Thread(target=self._follow, args=(said,), name="command centre", daemon=True).start()
                    return "I'm opening it."
                if said:
                    return "It's up, but I can't move my window from here. Drag it to the monitor you want."
                return None
            desktop, screens, w = found
            now = screen_of(w, screens)
            to = self._which(said, now, screens) if isinstance(said, str) else self._kept(screens, {"name": said.name, "label": said.label}) or now
            if self._in_the_way(desktop, screens, to):
                self.at = {"name": to.name, "label": to.label}
                threading.Thread(target=self._when_free, args=(self._opening,), name="command centre", daemon=True).start()
                return "Something has that whole monitor, so I'll leave it alone. The wall goes up there when it's free."
            full = bool(self.window.full or fills(w, now))
            if self.was is None and (to is not now or not full):
                self.was = {"screen": now.name, "label": now.label, "full": full, "part": _part(now.work, w.rect)}
            self.at = {"name": to.name, "label": to.label}
            if to is now and full and not w.minimised:
                return f"It's up on {_place(said)}." if said and isinstance(said, str) else None
            if to is not now or w.minimised:
                was = self.window.unfill()
                try:
                    desktop.place(w.id, to.full)
                except ActionError:
                    self.at, self.was = {}, None
                    if was:
                        self.window.fill(True)
                    raise
            self.window.fill(True)
            if len(screens) > 1:
                return f"Your command centre's up on {_place(said) if said and isinstance(said, str) else 'your main screen' if to.main else 'your other screen'}, {self.user}."
            return None

    def _there(self) -> bool:
        try:
            return self.window.mine()
        except Exception:
            return False

    @staticmethod
    def _in_the_way(desktop, screens, to) -> bool:
        """Whether a game, a film or a presentation fills the monitor it would go to, in front or not."""
        return any(fills(w, to) and screen_of(w, screens) is to for w in desktop.windows())

    def _when_free(self, opening: int):
        """Go to the monitor it is meant for once nothing fills that any more."""
        while True:
            time.sleep(FREE_SECONDS)
            if not self.on or self._opening != opening:
                return
            try:
                found = self._screens()
                to = found and self._kept(found[1], self.at)
                if not to:
                    return
                if not self._in_the_way(found[0], found[1], to):
                    self._go(to)
                    self._save()
                    return
            except Exception as e:
                print(f"[command centre] {e.__class__.__name__}: {e}")
                return

    def _settled(self) -> bool:
        """Wait for his window to be open and to have filled the monitor it opened on. Moved before that, it would fill the wrong one."""
        end, found = time.monotonic() + OPEN_SECONDS, 0.0
        while time.monotonic() < end and self.on:
            if self._there():
                found = found or time.monotonic()
                if self.window.full or not self.window.fullscreen or time.monotonic() - found > SETTLE_SECONDS:
                    time.sleep(0.5)
                    return True
            time.sleep(0.3)
        return False

    def _follow(self, said: str = ""):
        try:
            if self._settled():
                self._go(said)
                self._changed()
        except Exception as e:  # it is laid out all the same, where his window is
            print(f"[command centre] {e.__class__.__name__}: {e}")

    def begin(self):
        """He has started, and it was up: put his window back on its monitor."""
        if self.on and self.at:
            threading.Thread(target=self._resume, name="command centre", daemon=True).start()

    def _resume(self):
        try:
            if not self._settled():
                return
            found = self._screens()
            screen = found and self._kept(found[1], self.at)
            if not screen:
                return  # that monitor is off: it is laid out where his window is
            desktop, screens, w = found
            if screen_of(w, screens) is screen:
                return
            if self._in_the_way(desktop, screens, screen):
                return self._when_free(self._opening)
            with self._moving:
                if self.on:
                    self.window.unfill()
                    desktop.place(w.id, screen.full)
                    self.window.fill(True)
        except Exception as e:
            print(f"[command centre] {e.__class__.__name__}: {e}")

    @staticmethod
    def _kept(screens, at: dict):
        """A monitor that was written down, by its own name first: Windows may number them another way after one was unplugged."""
        same = [s for s in screens if at.get("label") and s.label == at["label"]]
        return same[0] if len(same) == 1 else next((s for s in screens if s.name == at.get("name") or s.name == at.get("screen")), None)

    def _go_back(self, was: dict, at: dict):
        """His window as it was before, unless the user has put it somewhere else since."""
        try:
            with self._moving:
                found = self._screens()
                if self.on or not found:
                    return
                desktop, screens, w = found
                now, home = screen_of(w, screens), self._kept(screens, was) or next((s for s in screens if s.main), screens[0])
                if at and self._kept(screens, at) not in (None, now):
                    return
                if home is now and was["full"] or w.minimised or self._in_the_way(desktop, screens, home):
                    return  # never over a game or a film: it stays where it is, as his ordinary window
                self.window.unfill()
                x, y, x2, y2 = was["part"]
                wide, high = home.work[2] - home.work[0], home.work[3] - home.work[1]
                rect = tuple(home.full) if was["full"] else (round(home.work[0] + x * wide), round(home.work[1] + y * high), round(home.work[0] + x2 * wide), round(home.work[1] + y2 * high))
                desktop.place(w.id, rect)
                if was["full"]:
                    self.window.fill(True)
        except Exception as e:
            print(f"[command centre] {e.__class__.__name__}: {e}")

    # ---------- moving the panels ----------
    def _arrange(self, t: str, publish: bool = True) -> str | None:
        with self._lock:
            before, names = self._as_it_is(), self._last[1] if self.clock() - self._last[0] < JUST_NOW else []
            gone = set(self._up())
            if names and self._before and BACK.fullmatch(t):
                self._restore(self._before)
                said = "As it was.", True
                self._before = None
            else:
                said = self._one(_them(t, names)) or self._several(t, names)
                if said and said[1]:
                    self._before = before
            if said:
                self._last = self.clock(), self._said_of(t) or names
            gone -= set(self._up())
        if said and said[1] and publish:
            self._took(gone)
            self._changed()
            self._watch()
        return said[0] if said else None

    def _as_it_is(self):
        return {c: list(v) for c, v in self.places.items()}, set(self.big), self.words

    def _restore(self, kept):
        self.places, self.big, self.words = {c: list(v) for c, v in kept[0].items()}, set(kept[1]), kept[2]

    def _up(self) -> list[str]:
        return [p for c in COLUMNS for p in self.places[c]]

    def _took(self, gone):
        """Off the wall: his own panel of the same, which was hidden behind it, doesn't come up instead."""
        if up := [ALSO[p] for p in gone if ALSO.get(p) in self.stage.open]:
            self.stage.hide(*up)

    @staticmethod
    def _said_of(t: str) -> list[str]:
        """The panels `t` names last, for "make it bigger" after it."""
        found = [m[0] for m in re.finditer(rf"\b(?:{_NAME})\b", re.split(r" (?:under|underneath|below|beneath|above|over|on top of|next to|beside|and make|and put|and move) ", t)[0])]
        return list(dict.fromkeys(filter(None, map(panel_named, found))))

    def _several(self, t: str, names: list[str]):
        """ "Move the music to the left and make the weather bigger". All of it or none: half of a request isn't what was asked."""
        parts = re.split(r" (?:and then|and|then) ", t)
        kept = self._as_it_is()
        for cut in range(1, len(parts)):  # "swap the music and the weather and make ..." has one that isn't a new part
            first, rest = " and ".join(parts[:cut]), " and ".join(parts[cut:])
            one = self._one(_them(first, names))
            of = self._said_of(first) or names
            size = "make " if first.startswith("make ") else "move "  # "and the weather to the right"
            two = one and (self._one(_them(rest, of)) or self._one(size + _them(rest, of)) or self._several(rest, of))
            if two:
                return " ".join(dict.fromkeys((one[0], two[0]))), one[1] or two[1]
            self._restore(kept)
        return None

    def _one(self, t: str):
        """(what to say, whether anything changed) for one change, or None if it isn't one."""
        if RESET.fullmatch(t):
            self.places, self.big = {c: list(USUAL[c]) for c in COLUMNS}, set(USUAL_BIG)
            return "As it was.", True
        if m := WORDS.fullmatch(t):
            self.words = bool(m["on"])
            return "There they are." if self.words else "Only who wrote, not what.", True
        on = re.search(rf"{_ON}{_POLITE}$", t)  # it was said that it is about the wall
        if m := SWAP.fullmatch(t):
            return self._swap(m)
        if m := SIZE.fullmatch(t):
            names = _named(m["what"] or m["what2"], on)
            return self._size(names, m["verb"] in ("enlarge", "grow", "expand") if m["verb"] else m["how"] in ("bigger", "larger", "big", "large", "huge", "taller")) if names else None
        if m := SHIFT.fullmatch(t):
            names = _named(m["what"], on)
            if m["way"] in ("up", "down") and m["verb"] not in ("move", "shift", "slide", "push", "send"):
                return None  # "put the music up" is louder
            return self._shift(names, {"higher": "up", "lower": "down"}.get(m["way"], m["way"])) if names else None
        if m := BESIDE.fullmatch(t):
            names, by = _named(m["what"], on), panel_named(m["by"])
            return self._beside(names, m["how"], by) if names and by and by not in names and (m["verb"] or on) else None
        if m := MOVE.fullmatch(t):
            names, side, end = _named(m["what"], on), m["side"] or m["side2"], m["end"] or m["end2"]
            side = "middle" if side in ("center", "centre") else side
            if names and (side or end) and (m["verb"] or on or _KIND_SAID.search(m["what"])):
                return self._move(names, side, {"upper": "top", "lower": "bottom"}.get(end, end))
        if m := HIDE.fullmatch(t):
            names = _named(m["what"], m["on"])
            if names and (m["on"] or _KIND_SAID.search(m["what"]) or m["verb"] in _PLAIN_HIDE or _ONLY_THERE.issuperset(names) and m["verb"] in ("remove", "get rid of", "lose", "take")):
                there = [n for n in names if self._column(n)]
                if not there:
                    return (f"{_start(_and(names))} {'isn' if len(names) == 1 and names[0] in _ONE else 'aren'}'t on the wall.", False) if m["on"] else None
                for n in there:
                    self.places[self._column(n)].remove(n)
                return "Gone.", True
        if m := ADD.fullmatch(t):
            names = _named(m["what"], m["on"])
            if names and (m["on"] or _KIND_SAID.search(m["what"]) or t.startswith("add ") and "music" not in names):
                new = [n for n in names if not self._column(n)]
                for n in new:
                    self._sides(n)
                return (f"{_start(_and(new))} {_is(new)} on the wall." if new else f"{'It is' if len(names) == 1 else 'They are'} there already."), bool(new)
        return None

    def take(self, panel) -> bool:
        """Its cross was clicked."""
        with self._lock:
            c = self._column(panel) if self.on and isinstance(panel, str) else ""
            if c:
                self.places[c].remove(panel)
        if c:
            self._took([panel])
            self._changed()
        return bool(c)

    def _column(self, panel: str) -> str:
        return next((c for c in COLUMNS if panel in self.places[c]), "")

    def _sides(self, panel: str):
        """Put a new one on the side with more room."""
        room = {c: len(self.places[c]) + sum(p in self.big for p in self.places[c]) for c in ("left", "right")}
        self.places[min(room, key=room.get)].append(panel)

    def _move(self, names: list[str], side: str | None, end: str | None):
        for n in reversed(names) if end == "top" else names:
            c, to = self._column(n), side or self._column(n) or "right"
            if c:
                self.places[c].remove(n)
            self.places[to].insert(0, n) if end == "top" else self.places[to].append(n)
        where = f"{'at' if end else 'on' if side != 'middle' else 'in'} the {' '.join(filter(None, (end, side)))}"
        return f"{_start(_and(names))} {_is(names)} {where}.", True

    def _shift(self, names: list[str], way: str):
        """One step from where it is."""
        moved = False
        for n in names if way in ("up", "left", "right") else reversed(names):
            c = self._column(n)
            if not c:
                self._sides(n)
                c, moved = self._column(n), True
            if way in ("left", "right"):
                to = COLUMNS[max(0, min(2, COLUMNS.index(c) + (1 if way == "right" else -1)))]
                if to != c:
                    self.places[c].remove(n)
                    self.places[to].append(n)
                    moved = True
            else:
                here, i = self.places[c], self.places[c].index(n)
                j = max(0, min(len(here) - 1, i + (-1 if way == "up" else 1)))
                if i != j:
                    here[i], here[j] = here[j], here[i]
                    moved = True
        return ("Done.", True) if moved else ("That's as far as it goes.", False)

    def _beside(self, names: list[str], how: str, by: str):
        if not self._column(by):
            self._sides(by)
        for n in names:
            if self._column(n):
                self.places[self._column(n)].remove(n)
        c = self._column(by)
        i = self.places[c].index(by) + (0 if how in ("above", "over", "on top of") else 1)
        self.places[c][i:i] = names
        return "Done.", True

    def _size(self, names: list[str], big: bool):
        new = [n for n in names if not self._column(n)]
        for n in new:
            self._sides(n)
        if all((n in self.big) == big for n in names):
            return (f"{_start(_and(new))} {_is(new)} on the wall.", True) if new else (f"{'That is' if len(names) == 1 else 'Those are'} as {'big' if big else 'small'} as {'it goes' if len(names) == 1 else 'they go'}.", False)
        self.big = self.big | set(names) if big else self.big - set(names)
        return "Bigger." if big else "Smaller.", True

    def _swap(self, m):
        if m["sides"] or m["ends"]:
            self.places["left"], self.places["right"] = self.places["right"], self.places["left"]
            return "Swapped.", True
        a, b = panel_named(m["a"]), panel_named(m["b"])
        if not a or not b or a == b or not (self._column(a) or self._column(b)):
            return None
        turn = {a: b, b: a}
        self.places = {c: [turn.get(p, p) for p in v] for c, v in self.places.items()}  # one that isn't up takes the other's place
        if (a in self.big) != (b in self.big):  # what is swapped is the place, with its size
            self.big ^= {a, b}
        return "Swapped.", True

    def act(self, what: str) -> str:
        """The model's `display` action: "centre on", "centre on tv", "centre off", or "centre" and a change such as "move the music to the left".
        Raises ValueError if it is none of these."""
        t = re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", what.lower())).strip()
        if t in ("off", "close"):
            return self.close()
        if m := re.fullmatch(rf"(?:on|open)(?: (?:on )?(?:the |my )?(?P<s>other|second|main|left|right|top|bottom|big|small|{_TV}|{_BRANDS})(?: (?:screen|monitor|display))?)?", t):
            return self.open("tv" if m["s"] and re.fullmatch(_TV, m["s"]) else m["s"] or "")
        up = self.on
        said = self._arrange(t, up) or self._arrange(f"{t} on the wall", up)
        if said is None:
            raise ValueError(what)
        return said if up else f"{self.open()} {said}"

    # ---------- what is on it ----------
    def lessons(self) -> list[dict]:
        """Today's lessons as Toddle was last read, for the day by the hour."""
        needs = getattr(self.brain, "needs", None)
        try:
            toddle, today = needs._toddle() if needs else None, datetime.now().date()
            found = toddle.lessons(today, wait=False) if toddle else []
            return corrections.without([{"start": x["start"].replace(tzinfo=None).isoformat(), "end": x["end"].replace(tzinfo=None).isoformat(), "title": x["subject"], "where": x["room"] or ""}
                                        for x in found if x.get("start") and x.get("end")])
        except Exception as e:  # not connected, or never read
            print(f"[command centre] lessons: {e.__class__.__name__}")
            return []

    def done(self) -> list[dict]:
        """The last few things he did today (deeds.py), newest first."""
        deeds = getattr(self.brain, "deeds", None)
        if not deeds:
            return []
        with deeds._lock:
            today = [d for d in deeds.items if not getattr(d, "private", False) and not d.small and not d.undone and d.when.date() == datetime.now().date()]
        return [{"at": f"{d.when:%H:%M}", "what": _start(d.did)} for d in reversed(today[-8:]) if not corrections.leaves_out(d.did)][:5]

    def messages(self) -> dict:
        """What is unread on WhatsApp and in Outlook, newest first. "seen": which of them could be looked at."""
        self._read_mail()
        with self._lock:
            rows = [*(self._chats or ()), *(self._mail or ())]
            seen = [name for name, got in (("WhatsApp", self._chats), ("Outlook", self._mail)) if got is not None]
            words = self.words
        rows = sorted((r for r in rows if not corrections.leaves_out(f"{r['name']} {r['who']}")), key=lambda r: r["order"], reverse=True)
        out = [{k: v for k, v in r.items() if k != "order" and (words or k != "text")} for r in rows[:MOST_MESSAGES]]
        return {"rows": out, "count": len(rows), "seen": seen}

    # WhatsApp's list comes from the heads-ups (alerts.py), which watch it while anything waits for it. These three are what they ask for.
    def waiting(self) -> bool:
        return self.has("messages")

    def saw(self, rows: list[dict]):
        now = [{"app": "WhatsApp", "name": r["name"], "who": r["who"] if r["group"] else "", "text": r["last"], "at": r["at"], "n": r["unread"], "order": _minutes(r["at"])}
               for r in rows if r["unread"] and not r["mine"] and not r["muted"]]
        with self._lock:
            if not self.on or now == self._chats:
                return
            self._chats = now
        self.stage.bus.publish("centre")

    def due(self, _quiet) -> None:
        return None

    def _read_mail(self):
        """Outlook can be slow, so it is read in the background, and never started for this."""
        outlook = getattr(getattr(self.brain, "actions", None), "outlook", None)
        if not hasattr(outlook, "unread_since") or self.clock() - self._mail_at < MAIL_SECONDS or not self._mailing.acquire(blocking=False):
            return
        self._mail_at = self.clock()

        def read():
            try:
                found = outlook.unread_since(datetime.now() - MAIL_BACK, MOST_MESSAGES * 2, launch=False)
                today = datetime.now().date()
                now = None if found is None else [
                    {"app": "Email", "name": m["sender"], "who": "", "text": m["subject"], "at": f"{m['at']:%H:%M}" if m["at"].date() == today else f"{m['at']:%A}",
                     "n": 1, "order": _minutes(f"{m['at']:%H:%M}") if m["at"].date() == today else -1} for m in found if not m.get("bulk")]
                with self._lock:
                    if not self.on or now == self._mail:
                        return
                    self._mail = now
                self.stage.bus.publish("centre")
            except Exception as e:  # Outlook is busy, or isn't here
                print(f"[command centre] email: {e.__class__.__name__}")
            finally:
                self._mailing.release()
        threading.Thread(target=read, name="command centre mail", daemon=True).start()


_ONE = {"music", "weather", "day", "system", "talk", "needs", "plans"}  # spoken of as one thing


def _is(names: list[str]) -> str:
    return "is" if len(names) == 1 and names[0] in _ONE else "are"


def _minutes(at: str) -> int:
    """When today, in minutes, from "14:05" or "2:05 PM". -1 for "yesterday"."""
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d\d)\s*([ap])?\.?m?\.?\s*", at or "", re.I)
    if not m:
        return -1
    h = int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0) if m[3] else int(m[1])
    return h * 60 + int(m[2])


def _part(work, rect) -> list[float]:
    """A window's place as shares of the monitor."""
    wide, high = max(1, work[2] - work[0]), max(1, work[3] - work[1])
    return [round(max(0.0, min(1.0, v)), 4) for v in ((rect[0] - work[0]) / wide, (rect[1] - work[1]) / high, (rect[2] - work[0]) / wide, (rect[3] - work[1]) / high)]


def make_centre(cfg, stage, folder: Path) -> Centre:
    centre = Centre(stage, folder / ".jarvis_centre.json")
    centre.user = str(cfg.raw.get("user_name", "sir"))
    return centre
