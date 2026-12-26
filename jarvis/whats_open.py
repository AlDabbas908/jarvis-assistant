"""What was open, for "where was I?": the files, notes, folders and web pages that were being used, and bringing them back.

- "Where was I?", "pick up where I left off", "reopen what I had open yesterday": opens them where they were on the screen.
- "What was I working on last night?": only says. "Bring it back" then opens them.
- "Forget what I had open", "stop keeping track of what I open", "start keeping track of what I open".

Every 20 seconds or so the window in front is looked at: which program, which file or which address. Never what is in it, and
nothing at all of a private browsing window, a sign-in or payment page, a password manager, during a game, or while nobody is
at the keyboard. It stays on this computer, in workspace/.jarvis_open.json, for a week: it isn't part of what the user's two
computers share, and no model is asked.

`listeners` hear of each different thing that comes to the front, for whatever else wants to know (habits.py), and None when
it is something that isn't noted. `tally` is told how long each has been in front, for "where did my day go?" (my_day.py), and
`history` what each was, for "what was that site I saw on Tuesday?" (had_open.py).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as Late
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from .actions import apps
from .actions.front_text import local_file
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.screen import OFF_LIMITS
from .actions.windows import BROWSERS, page_title, tab_open, web_address
from .files import OPENABLE, File
from .mac import IS_MAC

LOOK_SECONDS = 20
AWAY_SECONDS = 300       # without touching anything: long enough to read a page
PAUSE = 2 * 3600         # after this long away, it is another sitting
USED = 40                # seconds in front before something counts as worked on: two looks
LATELY = 3600            # of work: what was used in the last hour of it is where he was...
A_LOT = 300              # ...and so is anything still open that was used for this long
JUST_CLOSED = 600        # of work: closing things one by one at the end isn't being done with them
SETTLED = 900            # after this much work, "where was I?" is about this sitting and not the one before
MOST = 8                 # brought back at once
KEPT_THINGS, KEPT_SECONDS = 80, 60  # in one sitting; how often it is written down while nothing new comes up
FOLLOWS = 180            # seconds "bring it back" follows on from being told
DAY_STARTS = 4           # o'clock: work at 1 AM belongs to the evening before

VIDEO = re.compile(r"(?:^|\.)(?:youtube\.com|youtu\.be|netflix\.com|twitch\.tv|spotify\.com|tiktok\.com|disneyplus\.com|primevideo\.com|shahid\.net|vimeo\.com)$")  # these would all start playing
_NOT_KEPT = re.compile(r"\b(?:log-?in|sign-?in|sign-?on|signup|sso|oauth2?|auth|password|passwd|checkout|payments?|billing|2fa|mfa|verify)\b|[?&#](?:[\w-]*token|code|key|sig|signature|password|session\w*|auth\w*)=", re.I)
_NOT_KEPT_HOST = re.compile(r"(?:^|\.)(?:accounts?|login|signin|auth|sso|id|pay|payments?|secure|wallet)\.|(?:^|\.)(?:bitwarden|1password|lastpass|dashlane)\.(?:com|eu)$|bank|paypal|stripe\.com$|localhost$|^127\.|^\[")
_NAMED = re.compile(r"([^\\/:*?\"<>|]+\.[A-Za-z0-9]{2,5})\b(?: *\*)?(?: [-–—(\[]|$)")
_NOTE = re.compile(r"(?P<note>.+) - (?P<vault>[^-]+(?:-[^-\s]+)*) - Obsidian\b[^-]*$")
_OFFICE = {"winword.exe": "Word", "excel.exe": "Excel", "powerpnt.exe": "PowerPoint"}


@dataclass
class Thing:
    kind: str       # page, file, note, folder or app
    key: str        # its address or path, "vault/note", or the program
    name: str       # as he'd say it
    app: str        # the program, as "open ..." would find it: "Word", "Chrome"
    site: str = ""  # of a page: "toddleapp.com"


@dataclass
class Seen:
    """What one look found in front."""
    thing: Thing
    window: object                             # a windows.Window
    title: str = ""                            # by which it is known again
    tabs: tuple = ()
    more: dict = field(default_factory=dict)   # what else is needed to bring it back: profile, place


# ---------- what was said ----------
@dataclass
class Ask:
    do: str        # open, tell, again, forget, off or on
    when: str = ""


_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_WHEN = (rf"(?: (?:on |from )?(?P<when>yesterday(?: (?:morning|afternoon|evening|night))?|last night|this morning|earlier(?: today)?|(?:last )?(?:{_DAYS})|last time|before|"
         r"before (?:i (?:left|stopped|slept|went(?: \w+){0,3})|(?:the|my) (?:restart|break|game)|school|the pc (?:restarted|crashed)|i (?:shut|turned) (?:it|the pc|my pc) (?:down|off))|"
         r"(?:the )?last time(?: i was (?:here|on))?))?")
_HAD = r"(?:was (?:working on|doing|on|using|in the middle of|looking at)|had (?:open|up|on)|left (?:open|off))"
_THEM = r"(?:everything|what(?:ever)?|all(?: of)?(?: (?:the|my))?(?: (?:things|files|pages|tabs|stuff|windows))?|(?:the|my|those) (?:things|files|pages|tabs|stuff|windows|files and pages))"
_BRING = r"(?:(?:re-?)?open(?: up)?|bring(?: back)?(?: up)?|get back|get|restore|put back(?: up)?|pull(?: back)? up|give me back)"
_OPEN = [re.compile(p + _WHEN) for p in (
    r"where (?:was|were) i(?: (?:up to|at))?", r"where did i (?:leave off|get to|stop)", r"(?:take|get|bring|put) me back (?:to )?where i (?:was|left off|stopped)",
    r"(?:let me |help me |let's )?(?:pick(?: things)? up|carry on|continue|resume|start)(?: again)? (?:from )?where i (?:left off|was|stopped)",
    r"(?:take|get|bring|put) me back to what i was (?:doing|working on)", rf"{_BRING} {_THEM}(?: that)? i {_HAD}(?: back)?(?: up)?", rf"{_BRING} {_THEM} from(?= )",
    r"(?:re-?open|bring back|restore|resume) my (?:last |previous )?(?:session|work|tabs|files and pages)(?: back)?")]
_TELL = [re.compile(p + _WHEN) for p in (
    r"what was i (?:working on|in the middle of|up to)", r"what (?:files|pages|tabs|things|documents|sites)(?: and (?:files|pages|tabs))? (?:did i have|were|was i|had i) (?:open|up|on|using)",
    r"what did i have (?:open|up)")]
_DOING = re.compile(r"what was i doing" + _WHEN.removesuffix("?"))  # with no day, it may be about anything
_AGAIN = re.compile(r"(?:yes |yeah |ok |okay |sure )?(?:please )?(?:(?:re-?)?open|bring|put|get|pull) (?:it|them|that|those|everything|all of (?:it|them))(?: all)?(?: (?:back(?: up)?|up|again|for me))*|(?:yes |yeah )?bring (?:it|them) all back")
_LOG = r"(?:what (?:i(?:'ve| have)? (?:had |have )?(?:open|opened|had open|was working on|had up)|was open)|the (?:files|pages|things|(?:web ?)?sites)(?: and pages)? i (?:open|opened|had open|visit|visited|was on|looked at|saw))"
_FORGET = re.compile(rf"(?:forget|delete|erase|clear|wipe) (?:all (?:of )?)?{_LOG}(?: (?:yesterday|today|before))?")
_OFF = re.compile(rf"(?:stop|quit|don't|do not) (?:keep(?:ing)? (?:track|a (?:list|record)|note) of|track(?:ing)?|watch(?:ing)?|remember(?:ing)?|record(?:ing)?|not(?:e|ing)) {_LOG}(?: any ?more)?")
_ON = re.compile(rf"(?:start|resume|go back to|you can)(?: (?:start|again))? (?:keep(?:ing)? (?:track|a (?:list|record)|note) of|track(?:ing)?|watch(?:ing)?|remember(?:ing)?|record(?:ing)?) {_LOG}(?: again)?")


def asked(text: str) -> Ask | None:
    t = re.sub(r"[^\w\s'-]", " ", plain(text).lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t.split()) > 18:
        return None
    for do, patterns in (("open", _OPEN), ("tell", [*_TELL, _DOING])):
        for p in patterns:
            if (m := p.fullmatch(t)):
                return Ask(do, m["when"] or "")
    return next((Ask(do) for do, p in (("again", _AGAIN), ("forget", _FORGET), ("off", _OFF), ("on", _ON)) if p.fullmatch(t)), None)


def span(when: str, now: datetime) -> tuple[datetime, datetime] | None:
    """The time meant by "yesterday" or "on Monday". None for "last time" and the like: simply the sitting before."""
    today = (now - timedelta(hours=DAY_STARTS)).replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    hours = {"morning": (0, 8), "afternoon": (8, 13), "evening": (13, 24), "night": (13, 24)}
    first = when.split(" ")[0] if when else ""
    if first == "yesterday" or when == "last night":
        a, b = hours.get(when.split(" ")[-1], (0, 24))
        return today - timedelta(days=1) + timedelta(hours=a), today - timedelta(days=1) + timedelta(hours=b)
    if when == "this morning":
        return today, today + timedelta(hours=8)
    if first == "earlier":
        return today, now
    day = when.removeprefix("last ")
    if day in _DAYS.split("|"):
        back = (today.weekday() - _DAYS.split("|").index(day)) % 7 or 7
        return today - timedelta(days=back), today - timedelta(days=back - 1)
    return None


# ---------- looking ----------
class Eyes:
    """Says what is in front, from the desktop, the Office programs and the list of files."""

    def __init__(self, desktop, files=None, office=None):
        self.desktop, self.files, self.office = desktop, files, office

    def look(self, windows: list) -> Seen | None:
        """What is in front. None if there is nothing, or it isn't to be noted."""
        front = self.desktop.front()
        w = next((w for w in windows if w.id == front), None)
        return self.window(w) if w else None

    def window(self, w, *, folders=None, document=None, keep_app=False) -> Seen | None:
        """Read one window without activating it. A layout can supply its folder list and per-window document lookup."""
        if not w.title or w.exe.removesuffix(".exe").replace(" ", "") in OFF_LIMITS:
            return None
        from .workspaces import called

        app = "Obsidian" if w.exe == "obsidian.exe" else called(w)
        if w.exe in BROWSERS or w.exe == "safari.exe":
            return self._page(w, app)
        if w.exe == "obsidian.exe" and (m := _NOTE.fullmatch(w.title)):
            return Seen(Thing("note", f"{m['vault']}/{m['note']}", m["note"], app), w, w.title, more={"vault": m["vault"], "note": m["note"]})
        if w.exe in ("explorer.exe", "finder.exe"):
            path = (self.desktop.folders() if folders is None else folders).get(w.id, "")
            if path and os.path.isdir(path):
                return Seen(Thing("folder", path, f"your {File(path, 0, 0, folder=True).said} folder", "File Explorer"), w, w.title)
            if not keep_app:
                return None
        else:
            path, place = (document or self._document)(w)
            if path:
                seen = self._file(path, app, w, {"place": place} if place else {})
                if seen or not keep_app:
                    return seen
        return Seen(Thing("app", w.exe, app, app), w, w.title)

    @staticmethod
    def _file(path: str, app: str, w, more: dict) -> Seen | None:
        f = File(path, 0, 0)
        return Seen(Thing("file", path, f.said, app), w, w.title, more=more) if f.ext in OPENABLE else None

    def _page(self, w, app: str) -> Seen | None:
        page = self.desktop.page(w)
        if page is None:
            return None
        path = local_file(page.address)
        if path or page.address.startswith("file:"):
            path = path or "/" + unquote(page.address.removeprefix("file:").split("#")[0].split("?")[0]).lstrip("/")
            seen = self._file(path, app, w, {}) if os.path.isfile(path) else None
        else:
            url = web_address(page.address)
            try:
                parts = urlsplit(url)
                host = (parts.hostname or "").removeprefix("www.")
            except ValueError:
                return None
            if not url or not host or "@" in parts.netloc or _NOT_KEPT.search(url) or _NOT_KEPT_HOST.search(host) \
                    or re.match(r"(?:sign[ -]?in|log[ -]?in)\b", page.title, re.I):
                return None
            seen = Seen(Thing("page", url, _page_name(page.title) or host, app, host), w)
        if seen:
            seen.title, seen.tabs = page.title, page.tabs
            seen.more.update({"profile": page.profile} if page.profile else {})
        return seen

    def _document(self, w) -> tuple[str, int]:
        """(the file a window shows, how far into it), ("", 0) if that can't be told."""
        program = _OFFICE.get(w.exe)
        if program and self.office:
            path, place = self.office.front(program)
            if path:
                return path, place
        elif IS_MAC:
            from .in_front import InFront

            path = InFront._mac_document(w)
            if path and os.path.isfile(path):
                return path, 0
        named = _NAMED.search(w.title)
        if not named or not self.files:
            return "", 0
        name = named[1].strip().lower()
        fits = [f for f in self.files.index.files() if not f.folder and f.name.lower() == name]
        return (fits[0].path, 0) if len(fits) == 1 else ("", 0)  # two with that name: it could be either


def _page_name(title: str) -> str:
    """ "Moles and molar mass - Chemistry - Khan Academy" -> "Moles and molar mass"; "Inbox | Outlook" -> "Inbox on Outlook"."""
    parts = [p.strip() for p in re.split(r" [-–—|·•] | \| ", title) if p.strip()]
    if not parts:
        return ""
    words = parts[0].split()
    if len(words) == 1 and len(parts) > 1:
        return f"{parts[0]} on {parts[-1]}"
    return " ".join(words[:9])


class OfficePlace:
    """The document in front in Word, Excel or PowerPoint, and how far into it the user is. Only asks, except go_to, which
    moves the cursor of a document just brought back. One that doesn't answer is left alone for a while."""
    WAIT, REST = 2.0, 600.0

    def __init__(self, clock=time.monotonic):
        self.clock, self._not_before = clock, {}

    def _ask(self, program: str, fn, wait: float):
        def run():
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            try:
                return fn(win32com.client.GetActiveObject(f"{program}.Application"))
            finally:
                pythoncom.CoUninitialize()
        if self.clock() < self._not_before.get(program, 0):
            return None
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="office")
        try:
            return pool.submit(run).result(timeout=wait)
        except Late:
            self._not_before[program] = self.clock() + self.REST  # it is showing a question of its own
        except Exception:  # nothing open, or only something in Protected View
            pass
        finally:
            pool.shutdown(wait=False)
        return None

    def front(self, program: str) -> tuple[str, int]:
        def look(app):
            doc = {"Word": lambda: app.ActiveDocument, "Excel": lambda: app.ActiveWorkbook, "PowerPoint": lambda: app.ActivePresentation}[program]()
            path, place = str(doc.FullName) if doc.Path else "", 0
            try:
                place = int(app.Selection.Start) if program == "Word" else int(app.ActiveWindow.View.Slide.SlideIndex) if program == "PowerPoint" else 0
            except Exception:  # a view with no cursor in it
                pass
            return path, place
        path, place = self._ask(program, look, self.WAIT) or ("", 0)
        return (path, place) if os.path.isfile(path) else ("", 0)  # one on OneDrive goes by its web address

    def go_to(self, path: str, place: int) -> bool:
        """Put the cursor back where it was in a document that is in front now."""
        program = {"docx": "Word", "doc": "Word", "docm": "Word", "rtf": "Word", "pptx": "PowerPoint", "ppt": "PowerPoint", "pptm": "PowerPoint"}.get(File(path, 0, 0).ext)
        if not program or place <= 1:
            return False

        def go(app):
            doc = app.ActiveDocument if program == "Word" else app.ActivePresentation
            if os.path.normcase(str(doc.FullName)) != os.path.normcase(path):
                return False
            if program == "PowerPoint":
                app.ActiveWindow.View.GotoSlide(min(place, int(doc.Slides.Count)))
                return True
            spot = doc.Range(min(place, int(doc.Content.End) - 1), min(place, int(doc.Content.End) - 1))
            spot.Select()
            app.ActiveWindow.ScrollIntoView(spot, True)
            return True
        return bool(self._ask(program, go, 5.0))


# ---------- keeping ----------
def _booted() -> float:
    try:
        import psutil

        return round(psutil.boot_time())
    except Exception:
        return 0.0


class WhatsOpen:
    def __init__(self, eyes, *, file: Path | None = None, user: str = "sir", days: float = 7, clock=time.time, booted=_booted):
        self.eyes, self.file, self.user, self.days, self.clock, self.booted = eyes, file, user, days, clock, booted
        self.listeners: list = []       # called as fn(thing, when), a Thing or None and a datetime, on the watcher's thread
        self.tally = None               # a MyDay, which adds up the time; set by Brain
        self.history = None             # a HadOpen, which keeps it for longer; set by Brain
        self.away = lambda: False       # set by main
        self.playing = lambda: False    # a game is on
        self.off = False                # by voice; config.yaml can turn all of this off
        self.sessions: list[dict] = []  # oldest first: {"start", "end", "boot", "worked", "things"}
        self._told: tuple = ()          # (when, the things) last named, for "bring it back"
        self._last, self._front, self._written = 0.0, None, 0.0
        self._tabs: dict[int, int] = {}  # how many tabs a browser window had when last looked at
        self._lock = threading.RLock()
        self._closed = threading.Event()
        try:
            d = json.loads(file.read_text(encoding="utf-8")) if file and file.exists() else {}
            self.off = bool(d.get("off"))
            self.sessions = [s for s in d.get("sessions", []) if {"start", "end", "boot", "worked", "things"} <= set(s)]
        except (OSError, ValueError, AttributeError, TypeError) as e:
            print(f"(what was open couldn't be read: {e})")

    def run(self):
        """Look now and then, for as long as he runs."""
        said = False
        while not self._closed.wait(LOOK_SECONDS):
            try:
                self.look()
            except Exception as e:
                if not said:
                    said = True
                    print(f"(couldn't see what is open: {e.__class__.__name__}: {e})")

    def close(self):
        self._closed.set()
        if self.tally:
            self.tally.save()
        if self.history:
            self.history.close()
        with self._lock:
            if self.sessions and not self.off:
                self._write()

    def look(self):
        """One look at what is in front."""
        if self.off or self.playing() or self.away():
            self._last = 0.0
            self._tell(None, self.clock())
            if self.tally and not self.off:
                self.tally.saw(None, None, 0) if self.playing() else self.tally.left_alone()
            return
        windows = self.eyes.desktop.windows()
        seen = self.eyes.look(windows)
        with self._lock:
            if self.off:  # said while it looked
                return
            now, last = self.clock(), self._last
            self._last = now
            passed = min(max(now - last, 0), 2 * LOOK_SECONDS) if last else LOOK_SECONDS
            if self.tally:
                self.tally.saw(seen and seen.thing, seen and seen.window, passed)
            if seen is None:
                self._tell(None, now)
                return
            new = False
            dropped = self.history and self.history.just_dropped(seen.thing)
            if dropped:
                return
            if seen.thing.kind != "app":
                new = self._note(seen, windows, now, passed)
                if self.history:
                    self.history.saw(seen, now, passed)
            elif self.sessions and self._going_on(self.sessions[-1], now):
                self._gone(self.sessions[-1], windows, None)
            if self.file and self.sessions and (new or now - self._written >= KEPT_SECONDS):
                self._written = now
                self._write()
        self._tell(seen.thing, now)

    def _tell(self, thing: Thing | None, now: float):
        """Let the listeners know what is in front, if it is something else than before. None: something that isn't noted."""
        which = (thing.kind, thing.key) if thing else None
        if which == self._front:
            return
        self._front = which
        for fn in list(self.listeners):
            try:
                fn(thing, datetime.fromtimestamp(now))
            except Exception as e:
                print(f"(a listener to what is open failed: {e.__class__.__name__}: {e})")

    def _going_on(self, s: dict, now: float) -> bool:
        """Whether this sitting is still the one going on."""
        return 0 <= now - s["end"] < PAUSE and abs(s["boot"] - self.booted()) < 120

    def _note(self, seen: Seen, windows: list, now: float, passed: float) -> bool:
        """Whether it is something new."""
        if not self.sessions or not self._going_on(self.sessions[-1], now):
            self.sessions = [s for s in self.sessions if now - s["end"] < self.days * 86400]
            self.sessions.append({"start": now, "end": now, "boot": self.booted(), "worked": 0.0, "things": []})
        s, t = self.sessions[-1], seen.thing
        s["end"], s["worked"] = now, s["worked"] + passed
        e = next((e for e in s["things"] if e["kind"] == t.kind and e["key"] == t.key), None)
        new = e is None
        if new:
            e = {"secs": 0.0}
            s["things"].append(e)
        e.update(asdict(t), title=seen.title, secs=e["secs"] + passed, at=s["worked"], when=now, win=seen.window.id, exe=seen.window.exe, **seen.more)
        e.pop("gone", None)
        try:
            e["spot"] = self._spot(seen.window)
        except ActionError:
            pass
        self._gone(s, windows, seen)
        if len(s["things"]) > KEPT_THINGS:
            s["things"].remove(min(s["things"][:-1], key=lambda e: ("gone" not in e, e["at"])))
        return new

    def _spot(self, w) -> dict:
        from .actions.windows import screen_of
        from .workspaces import share_of

        screens = self.eyes.desktop.screens()
        s = screen_of(w, screens)
        return {"path": w.path, "screen": s.name, "main": s.main, "maximised": w.maximised, "part": list(share_of(s.work, w.rect))}

    def _gone(self, s: dict, windows: list, seen: Seen | None):
        """Mark what has been closed since: its window isn't there, or the tab isn't."""
        there, fewer = {w.id: w.exe for w in windows}, False
        if seen and seen.tabs:
            fewer = len(seen.tabs) < self._tabs.get(seen.window.id, 0)
            self._tabs[seen.window.id] = len(seen.tabs)
        for e in s["things"]:
            if there.get(e["win"]) != e["exe"]:
                e.setdefault("gone", s["worked"])
            elif seen and seen.tabs and e["win"] == seen.window.id and e["when"] != s["end"]:
                if tab_open(_steady(e["title"]), map(_steady, seen.tabs)):
                    e.pop("gone", None)
                else:  # closed, or if there are as many tabs as before, left for another page in the same one: done with
                    e.setdefault("gone", s["worked"] if fewer else s["worked"] - JUST_CLOSED - 1)

    def _write(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_name(self.file.name + ".new")
            new.write_text(json.dumps({"off": self.off, "sessions": self.sessions}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.file)
        except OSError as e:
            print(f"(what is open couldn't be saved: {e})")

    # ---------- where he was ----------
    def asked(self, text: str) -> Ask | None:
        ask = asked(text)
        if ask is None or ask.do != "again":
            self.moved_on()  # on to something else, so "open it" is no longer about these
        elif not (self._told and self.clock() - self._told[0] < FOLLOWS):
            return None
        return ask

    def moved_on(self):
        self._told = ()

    @staticmethod
    def left(s: dict) -> list[dict]:
        """What was being worked on when a sitting ended, the last first."""
        worked = s["worked"]
        last = max((e["when"] for e in s["things"]), default=0)
        used = [e for e in s["things"] if (e["secs"] >= USED or e["when"] == last)
                and ("gone" not in e or worked - e["gone"] <= JUST_CLOSED) and (worked - e["at"] <= LATELY or e["secs"] >= A_LOT)]
        out, had = [], set()
        for e in sorted(used, key=lambda e: -e["when"]):
            # One window of folders or notes shows one after another, and only the last is where he was.
            one = (e["kind"], e["win"]) if e["kind"] == "folder" else ("note", e.get("vault")) if e["kind"] == "note" else (e["win"], e["title"])
            if one not in had:
                had.add(one)
                out.append(e)
        top = set(map(id, sorted(out[1:], key=lambda e: -e["secs"])[:MOST - 1]))
        return [e for i, e in enumerate(out) if not i or id(e) in top]

    def _before(self, when: str) -> list[dict]:
        """What was left in the sitting that is meant."""
        now = datetime.fromtimestamp(self.clock())
        between = span(when, now)
        sessions = self.sessions
        if between:
            a, b = between[0].timestamp(), between[1].timestamp()
            sessions = [s for s in sessions if s["start"] < b and s["end"] >= a]
        elif sessions and self._going_on(sessions[-1], self.clock()):
            sessions = sessions[:-1]
        return next((left for s in reversed(sessions) if (left := self.left(s))), [])

    def do(self, ask: Ask, ws) -> str:
        """Carry it out and return what to say. ws: the Workspaces, which puts windows in their places."""
        if ask.do in ("forget", "off", "on"):
            return self._settings(ask.do)
        if self.off:
            return f"I'm not keeping track of what you open, {self.user}. Say start keeping track of what I open, and I will."
        with self._lock:
            sessions = json.loads(json.dumps(self.sessions))
            going = bool(sessions) and self._going_on(sessions[-1], self.clock())
            told = self._told[1] if ask.do == "again" and self._told else None
            self._told = ()
            before = told or (self._before(ask.when) if ask.do == "tell" or ask.when or not going or sessions[-1]["worked"] < SETTLED else [])
        if ask.do == "tell" and not before and not ask.when and going:
            before = self.left(sessions[-1])
        if ask.do == "tell" and before:
            self._told = (self.clock(), before)
            return f"{self._when(before[0]['when'], True)} you had {_names(before)} up. Say bring it back and I'll open {'it' if len(before) == 1 else 'them'}."
        if not before and going and not ask.when and ask.do == "open":
            return self._here(self.left(sessions[-1]), ws)
        if not before:
            return f"I don't have anything from {_said_when(ask.when)}, {self.user}."
        return f"You left off in {before[0]['name']}, {self._when(before[0]['when'])}. {self._bring_back(before, ws)}"

    def _here(self, now: list[dict], ws) -> str:
        """Asked in the middle of things: bring back what has been closed, or the last thing to the front."""
        if not now:
            return f"I haven't seen you work on anything yet, {self.user}."
        windows, pages = ws.desktop.windows(), {}
        w = self._open_already(now[0], windows, pages)
        closed = [e for e in now if not self._open_already(e, windows, pages)]
        if closed:
            return f"You were in {now[0]['name']}. {self._bring_back(closed, ws)}"
        ws._remember()
        ws.desktop.use(w.id)
        return f"You were in {now[0]['name']}. It's in front of you."

    def _settings(self, do: str) -> str:
        with self._lock:
            if do != "on":
                self.sessions, self._told, self._last = [], (), 0.0
                if self.tally:
                    self.tally.forget()  # apps and websites; the games are the week's (week.py)
                if self.history:
                    self.history.forget()
            self.off = {"off": True, "on": False}.get(do, self.off)
            self._write()
        return {"forget": f"Forgotten, {self.user}. I've cleared what you had open.", "off": "I've stopped, and cleared what I had.",
                "on": f"I'll keep track from now on, {self.user}, on this computer only."}[do]

    def drop_things(self, which: set):
        """Forget these, (kind, address or path) each, in every sitting."""
        with self._lock:
            for s in self.sessions:
                s["things"] = [e for e in s["things"] if (e.get("kind"), e.get("key")) not in which]
            self.sessions, self._told = [s for s in self.sessions if s["things"]], ()
            self._write()

    # ---------- bringing it back ----------
    def open_one(self, e: dict, ws) -> bool:
        """Open one thing that was open some time (had_open.py). Whether it still was. Raises ActionError."""
        ws._remember()
        w = self._open_already(e, ws.desktop.windows(), {})
        if w and e["kind"] == "page" and (p := self.eyes.desktop.page(w)) and p.title != e["title"]:
            w = None  # in a tab behind another, which can't be brought forward
        still = w is not None
        w = w or self._reopen([{**e, "spot": {"path": e.get("path", "")}}], ws)
        ws.desktop.use(w.id)
        return still

    def _open_already(self, e: dict, windows: list, pages: dict):
        """The window `e` is in now, or None. pages: what each browser window was seen to show, so each is looked at once."""
        if e["kind"] == "page":
            for w in windows:
                if w.exe != e["exe"]:
                    continue
                if w.id not in pages:
                    pages[w.id] = self.eyes.desktop.page(w)
                p = pages[w.id]
                if p and (p.title == e["title"] or tab_open(e["title"], p.tabs)):
                    return w
            return None
        return next((w for w in windows if _shows(e, w)), None)

    def _bring_back(self, things: list[dict], ws) -> str:
        desktop, pages = ws.desktop, {}
        ws._remember()
        groups, videos = [], [e for e in things if e["kind"] == "page" and VIDEO.search(e["site"])]
        for e in things:
            if e in videos:
                continue
            same = next((g for g in groups if e["kind"] == g[0]["kind"] == "page" and e["win"] == g[0]["win"] and e["exe"] == g[0]["exe"]), None)
            same.append(e) if same else groups.append([e])
        back, there, trouble, place = [], [], [], False
        for g in reversed(groups):  # the last one used ends up in front
            windows = desktop.windows()
            closed = [e for e in g if not (w := self._open_already(e, windows, pages))]
            there += [e for e in g if e not in closed]
            try:
                w = self._reopen(closed, ws) if closed else w
                if closed:
                    ws.put_at(w, closed[0].get("spot") or {})
                    back += closed
                desktop.use(w.id)
                if closed and closed[0].get("place") and self.eyes.office:
                    place = self.eyes.office.go_to(closed[0]["key"], closed[0]["place"]) and closed[0] is things[0]
            except ActionError:
                trouble += closed
        back, there = [e for e in things if e in back], [e for e in things if e in there]
        said = []
        if back and not there and len(back) == 1:
            said.append(f"{'It' if back[0] is things[0] else back[0]['name']} is back up{', at the place you were' if place else ''}.")
        elif back:
            rest = back[1:] if back[0] is things[0] else back
            said.append(f"I've put {'it' if back[0] is things[0] else _names(back)} back up" + (f", with {_names(rest)}" if rest and rest is not back else "") + ".")
            if there:
                said.append(f"{_names(there)} {'was' if len(there) == 1 else 'were'} still open.")
        elif there:
            said.append("It's still open." if len(there) == 1 and there[0] is things[0] else "It's all still open.")
        if trouble:
            said.append(f"I couldn't open {_names(trouble)}.")
        if videos:
            said.append(f"I've left the video off: {videos[0]['name']}." if len(videos) == 1 else f"I've left {len(videos)} videos off.")
        return " ".join(s[0].upper() + s[1:] for s in said)

    @staticmethod
    def _reopen(group: list[dict], ws):
        """Open these, which share a window, and return it."""
        desktop, e = ws.desktop, group[0]
        before = desktop.windows()
        if e["kind"] == "page":
            urls = [x["key"] for x in group if re.match(r"https?://", x["key"])]
            if not urls:
                raise ActionError("There's no address for that.")
            desktop.open_sites(urls, e.get("profile", ""), (e.get("spot") or {}).get("path", ""))
            return ws._wait(before, lambda w: w.exe in BROWSERS or w.exe == "safari.exe", e["name"])
        if e["kind"] == "note":
            found = apps.find_vault(f"{e['vault']} vault")
            if not found or found[0] != e["vault"]:
                raise ActionError(f"I can't find your {e['vault']} vault.")
            desktop.open_target(f"{found[1]}&file={quote(e['note'], safe='')}")
        elif e["kind"] == "folder" and os.path.isdir(e["key"]) or e["kind"] == "file" and os.path.isfile(e["key"]) and File(e["key"], 0, 0).ext in OPENABLE:
            desktop.open_target(e["key"])
        else:
            raise ActionError(f"{e['name']} isn't there any more.")
        return ws._wait(before, lambda w: _shows(e, w), e["name"])

    # ---------- in words ----------
    def _when(self, stamp: float, start: bool = False) -> str:
        """ "yesterday at 10:40 PM"; at the start of a sentence, "Yesterday evening"."""
        at, now = datetime.fromtimestamp(stamp), datetime.fromtimestamp(self.clock())
        days = ((now - timedelta(hours=DAY_STARTS)).date() - (at - timedelta(hours=DAY_STARTS)).date()).days
        clock = at.strftime("%I:%M %p").lstrip("0")
        if days <= 0 and (now - at).total_seconds() < 600:
            return "Just now" if start else "a few minutes ago"
        said = f"at {clock}" if days <= 0 else f"yesterday at {clock}" if days == 1 and at.hour >= DAY_STARTS else f"last night at {clock}" if days == 1 else f"on {at:%A} at {clock}"
        return said[0].upper() + said[1:] + "," if start else said


def _said_when(when: str) -> str:
    return "before now" if span(when, datetime.now()) is None else re.sub(r"^(?:last )?(?=(?:mon|tues|wednes|thurs|fri|satur|sun)day)", "", when).title() if re.search(_DAYS, when) else when


def _steady(title: str) -> str:
    """A title without what changes by itself: "Inbox (4)" and "Inbox (5)" are one page."""
    return re.sub(r"[\d()]+", "", title)


def _shows(e: dict, w) -> bool:
    """Whether a window shows this file, note or folder."""
    title = w.title.lower()
    if e["kind"] == "file" and w.exe in BROWSERS and w.exe == e["exe"] and e["title"] and page_title(w.title).startswith(e["title"]):
        return True  # a PDF there may go by a title of its own
    if e["kind"] == "note":
        return w.exe == "obsidian.exe" and bool(m := _NOTE.fullmatch(w.title)) and (m["note"], m["vault"]) == (e["note"], e["vault"])
    if e["kind"] == "folder":
        return w.exe == e["exe"] and (w.title == e["title"] or File(e["key"], 0, 0, folder=True).name.lower() in title)
    f = File(e["key"], 0, 0)
    return bool(re.match(rf"\W*{re.escape(f.stem.lower())}(?:\.{f.ext})?(?: |\*|$)", title))


def _names(things: list[dict]) -> str:
    """ "Physics IA draft, Elasticity and 2 more"."""
    names = [e["name"] for e in things]
    if len(names) > 4:
        names = [*names[:3], f"{len(names) - 3} more"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def make_whats_open(cfg, workspaces, files=None) -> WhatsOpen | None:
    """From the config's `whats_open:` section; on when it's missing. It needs the windows, so not without workspaces."""
    c = cfg.raw.get("whats_open") or {}
    if workspaces is None or not c.get("enabled", True):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    eyes = Eyes(workspaces.desktop, files, None if IS_MAC else OfficePlace())
    return WhatsOpen(eyes, file=folder / ".jarvis_open.json", user=cfg.raw.get("user_name", "sir"), days=float(c.get("days", 7)))
