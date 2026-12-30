"""A quiet look each morning at what he relies on: "WhatsApp has unlinked, sir. Everything else works." When all is well he says nothing.

Each look is harmless. WhatsApp and email on the web are opened in his own Chrome, with no window, and nothing in them is opened; Toddle is read as
for "what's due?"; Outlook is asked whether it is connected; Spotify, ChatGPT and Claude are asked whether they are signed in, with no question
to a model and nothing played.

- Once a day, at the first good moment from `morning_check: at:`: not in a game, not while he is busy, and not without internet.
- Only what has worked before, or that the user has plainly set up, can be broken. What was never signed in to is left alone.
- What can't be told is looked at again, and brought up only if it failed each time.
- The same trouble is brought up once, and again after a week. "Is everything working?" lists it (recovery.py).
- "Check my sign-ins" looks now, and says how it went either way. "Stop the morning check" ends it.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import online
from .own_chrome import WindowOpen

SETTLE = timedelta(minutes=3)        # after he starts: the computer has enough to do
AGAIN = timedelta(minutes=20)        # before what couldn't be told is looked at again
TRIES = 3
REMIND = timedelta(days=7)
CONNECT_SECONDS = 60                 # an Outlook that was only just started gets this long

_ALL = r"(?:(?:all )?(?:my|your|the) (?:sign ?ins?|log ?ins?|accounts?|connected (?:apps|accounts))|(?:that )?(?:everything|all) (?:you|i) (?:need|rely on|use)(?: (?:works|is working|still works))?|(?:that )?you(?:'re| are) still signed in(?: to everything| everywhere)?)"
_NOW = re.compile(rf"check (?:on )?{_ALL}(?: (?:now|again))?|(?:do|run|start) (?:my |your |the |a )?morning check(?: now| again)?|are you still signed in(?: to)? (?:everything|everywhere|to everything|to all my accounts)")
_OFF = re.compile(r"(?:stop|turn off|switch off|disable|no more|cancel|end) (?:doing |running )?(?:my |your |the )?morning checks?|(?:stop|don't) check(?:ing)? (?:my |your )?(?:sign ?ins?|accounts) (?:every|in the) mornings?")
_ON = re.compile(r"(?:turn on|switch on|turn back on|start doing|enable|resume) (?:my |your |the )?morning checks?(?: again)?|check (?:my |your )?(?:sign ?ins?|accounts) every morning")
_FOUND = re.compile(r"(?:what did|did) (?:the|your|my) morning check (?:find|say|turn up|show)(?: anything)?|how did (?:the|your|my) morning check go")


class Broken(Exception):
    """It doesn't work, and won't by itself. The text goes on from its name: "has unlinked"."""


class Unsure(Exception):
    """There was no telling, which says nothing about whether it works."""


@dataclass(frozen=True)
class Check:
    key: str
    name: str
    look: object                   # look(): raises Broken or Unsure, or anything else that went wrong
    fix: str = ""                  # what the user can do about it
    known: object = lambda: False  # whether it was plainly set up, though he hasn't seen it work himself


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class MorningCheck:
    def __init__(self, checks: list[Check], raw: dict, *, path: Path | None = None, user: str = "sir", now=datetime.now):
        """raw: the running config, read each time, as it can be changed while he runs."""
        self.checks, self.raw, self.path, self.user, self.now = checks, raw, path, user, now
        self.free = lambda: False           # whether he may look now; set by main
        self.good_moment = lambda: False    # and whether he may speak
        self.say = lambda text: None
        self.switch = lambda on: None       # keeps the setting, set by Brain
        self.worked: dict[str, str] = {}    # when each last worked
        self.told: dict[str, str] = {}      # and when its trouble was last brought up
        self.broken: dict[str, str] = {}    # what is wrong, as of the last look
        self.day = ""                       # the last day that was looked at
        self._left: list[Check] | None = None  # still to look at again today
        self._tries, self._next, self._asked = 0, now() + SETTLE, False
        self._news: tuple[str, list[str]] | None = None  # what is still to be said, and which troubles are in it
        self._stop, self._wake, self._lock = threading.Event(), threading.Event(), threading.RLock()
        self._load()

    # ---------- what is remembered ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.worked, self.told, self.broken = ({str(k): str(v) for k, v in (d.get(n) or {}).items()} for n in ("worked", "told", "broken"))
            self.day = str(d.get("day") or "")
            known = {c.key for c in self.checks}
            self.broken = {k: why for k, why in self.broken.items() if k in known}
            left = [k for k in self.broken if self._not_lately(k)]
            if left and self.on and self.day == self.now().date().isoformat():  # found today, and he was closed before he could say so
                self._news = self._words(left), left
        except (OSError, ValueError, AttributeError) as e:
            print(f"[morning check] starting afresh: {e.__class__.__name__}")

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({"day": self.day, "worked": self.worked, "told": self.told, "broken": self.broken}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"[morning check] {e}")

    @property
    def on(self) -> bool:
        return bool((self.raw.get("morning_check") or {}).get("enabled", True))

    def _due(self) -> bool:
        from .headsup import _clock

        now = self.now()
        if self._asked:
            return True
        if not self.on or now < self._next or now.time() < _clock((self.raw.get("morning_check") or {}).get("at", "07:00")):
            return False
        return self._left is not None or self.day != now.date().isoformat()

    # ---------- looking ----------
    def step(self):
        """Look, if it is time to, and speak up if there is something and it is a good moment."""
        if self._due() and self.free():
            self._look()
        if self._news and self.good_moment():
            (news, about), self._news = self._news, None
            with self._lock:
                self.told.update(dict.fromkeys(about, self.now().isoformat(timespec="seconds")))
                self._save()
            self.say(news)

    def _look(self):
        asked, now = self._asked, self.now()
        if not online.reachable():
            self._next = now + AGAIN
            if asked:
                self._asked, self._news = False, (f"I can't check, {self.user}: there's no internet just now.", [])
            return
        today = now.date().isoformat()
        if asked or self._left is None or self.day != today:
            self._left, self._tries = list(self.checks), 0
            self.day = today
        self._tries += 1
        unsure, wrong, unknown = [], {}, set()
        for c in self._left:
            if self._stop.is_set():
                return
            try:
                c.look()
            except Broken as e:
                wrong[c.key] = str(e)
            except Exception as e:
                if isinstance(e, Unsure) or isinstance(e, WindowOpen) or isinstance(e.__cause__, WindowOpen):
                    unknown.add(c.key)
                print(f"[morning check] {c.name}: {e.__class__.__name__}: {e}")
                unsure.append(c)
            else:
                with self._lock:
                    self.worked[c.key] = self.now().isoformat(timespec="seconds")
                    self.told.pop(c.key, None)
                    self.broken.pop(c.key, None)
        last = asked or self._tries >= TRIES
        if last:
            wrong.update({c.key: "won't load" for c in unsure if c.key not in unknown})
        wrong = {k: why for k, why in wrong.items() if k in self.worked or self._by_key(k).known()}
        with self._lock:
            self.broken.update(wrong)
            self._left, self._asked = (unsure if unsure and not last else None), False
            self._next = self.now() + AGAIN
            tell = [k for k in wrong if asked or self._not_lately(k)]
            self._save()
        if tell:
            self._news = self._words(tell, certain=not self._left), tell
        elif asked:
            unknown = [c.name for c in unsure if c.key in self.worked]
            fine = [c.name for c in self.checks if c.key in self.worked and c.key not in self.broken and c.name not in unknown]
            self._news = f"I can't tell about {_and(unknown)} just now, {self.user}." + (f" In order: {_and(fine)}." if fine else "") if unknown else f"All in order, {self.user}: {_and(fine)}." if fine else f"I found nothing to check, {self.user}. Nothing is signed in yet.", []

    def _not_lately(self, key: str) -> bool:
        try:
            return self.now() - datetime.fromisoformat(self.told[key]) >= REMIND
        except (KeyError, ValueError):
            return True

    def _by_key(self, key: str) -> Check:
        return next(c for c in self.checks if c.key == key)

    def _words(self, keys: list[str], certain: bool = True) -> str:
        wrong = [(self._by_key(k), self.broken[k]) for k in keys]
        said = [f"{c.name} {why}" + (f", {self.user}" if not n else "") + "." for n, (c, why) in enumerate(wrong)]
        fine = [c for c in self.checks if c.key in self.worked and c.key not in self.broken]
        if fine and certain:
            said.append("Everything else works.")
        said += [c.fix for c, _ in wrong[:2] if c.fix]
        return " ".join(said)

    def troubles(self) -> list[str]:
        """For "is everything working?"."""
        with self._lock:
            return [f"{c.name} {self.broken[c.key]}" for c in self.checks if c.key in self.broken]

    def run(self, every: float = 30):
        """For ever, on a thread of its own."""
        while not self._stop.is_set():
            self._wake.wait(every if not self._news else 5)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.step()
            except Exception as e:
                print(f"[morning check] {e.__class__.__name__}: {e}")
                self._next, self._asked = self.now() + AGAIN, False

    def close(self):
        self._stop.set()
        self._wake.set()

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about this, else None. text: tidied, in small letters."""
        if _OFF.fullmatch(text):
            self.switch(False)
            return f"No more morning checks, {self.user}. You can still say \"check my sign-ins\"."
        if _ON.fullmatch(text):
            self.switch(True)
            return f"I'll look each morning whether everything still works, {self.user}, and only speak up if something doesn't."
        if _FOUND.fullmatch(text):
            wrong = self.troubles()
            return f"{'. '.join(wrong)}." if wrong else f"Nothing wrong, {self.user}." if self.day else f"There hasn't been one yet, {self.user}."
        if _NOW.fullmatch(text):
            if not self.checks:
                return f"There's nothing for me to check, {self.user}."
            self._asked = True
            self._wake.set()
            return f"I'll look at each of them, {self.user}, and tell you in a minute or so."
        return None


# ---------- each of them ----------
def _used(chrome):
    """Opening his own Chrome for the first time makes it look as though the user had signed in to something there."""
    if not Path(chrome.folder).is_dir():
        raise Unsure("nothing was ever signed in to there")


def _whatsapp(app):
    from .whatsapp import NotLinked

    def look():
        _used(app.chrome)
        try:
            app.check()
        except NotLinked:
            raise Broken("has unlinked") from None
    return look


def _toddle(toddle):
    from .toddle import NotSignedIn

    def look():
        try:
            toddle.data(again=True, spare=True)
        except NotSignedIn:
            raise Broken("has signed me out") from None
    return look


def _web_mail(mail):
    def look():
        _used(mail.chrome)
        if not mail.check():
            raise Broken("has signed me out")
    return look


def _outlook(outlook, sleep=time.sleep):
    """The classic Outlook. It is started if it is closed, with no window."""
    from .headsup import _new_outlook

    def look():
        if _new_outlook():
            raise Broken("is switched to New Outlook, which I can't read")
        mode, until = outlook.connection(), time.monotonic() + CONNECT_SECONDS
        while mode in (300, 400) and time.monotonic() < until:  # it has only just been started
            sleep(5)
            mode = outlook.connection()
        if mode in (300, 400):
            raise Broken("can't get to your mailbox, and may want your password")
        if mode in (100, 200):
            raise Broken("is set to work offline")
    return look


def _spotify(app):
    def look():
        if not app.installed():
            raise Broken("isn't installed any more")
        if not app.signed():
            if not app.kept():
                raise Unsure("its settings can't be read")
            raise Broken("is signed out")
    return look


def _tool(account, sleep=time.sleep):
    """ChatGPT or Claude, by the maker's own program. It says whether there is a sign-in, and asks no model."""
    def look():
        if not account.signed_in(account.find()):
            sleep(20)  # a program that is just updating itself says no to anything
            if account.signed_in(account.find()):
                return
            raise Broken("has signed me out")
    return look


def make_checks(cfg, brain) -> list[Check]:
    from .recovery import Recovery
    from .services import CHATGPT, CLAUDE
    from .welcome.accounts import ChatGPT, Claude
    from .welcome.places import Spotify

    a, found = brain.actions, []
    messages = getattr(a, "messages", None)
    if getattr(messages, "whatsapp", None):
        alerts = getattr(getattr(messages, "chats", None), "alerts", None)
        found.append(Check("whatsapp", "WhatsApp", _whatsapp(messages.whatsapp), 'Say "any new WhatsApps?" and I\'ll show the code to scan with your phone.', lambda: bool(alerts and alerts.on)))
    if getattr(a, "toddle", None):
        found.append(Check("toddle", "Toddle", _toddle(a.toddle), 'Say "sign in to Toddle" and I\'ll open it.', lambda: a.toddle.connected))
    outlook = getattr(a, "outlook", None)
    if getattr(a, "mailboxes", None) and a.mailboxes.gmail.set_up:
        gmail = a.mailboxes.gmail
        found.append(Check("gmail", "Gmail", _web_mail(gmail), 'Say "sign in to Gmail" to open it in my Chrome.', lambda: gmail.set_up))
    if getattr(outlook, "apple", None):
        def check_mail():
            if not outlook.apple or outlook._uses_outlook():
                _web_mail(outlook.web)()
            elif not outlook.apple.check(launch=False):  # never opens Mail for this: closed, there's nothing to tell
                raise Unsure("Mail isn't open")
        found.append(Check("email", "Your email", check_mail, "Check your Mail accounts and Automation permission, or sign in to Outlook."))
    elif getattr(outlook, "mail", None):
        found.append(Check("email", "Your email", _web_mail(outlook.mail), 'Say "check my email" and I\'ll open it for you to sign in.'))
    elif hasattr(outlook, "connection"):
        found.append(Check("outlook", "Outlook", _outlook(outlook), "Open Outlook to put that right."))
    if a:
        found.append(Check("spotify", "Spotify", _spotify(Spotify()), "Open Spotify to put that right."))
    for on, service, account in ((brain.services.chatgpt, CHATGPT, ChatGPT), (brain.services.claude, CLAUDE, Claude)):
        if on:
            found.append(Check(account.key, service, _tool(account()), Recovery._sign_in(service).strip()))
    return found


def make_morning_check(cfg, brain) -> MorningCheck:
    return MorningCheck(make_checks(cfg, brain), cfg.raw, path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_morning.json", user=str(cfg.raw.get("user_name", "sir")))
