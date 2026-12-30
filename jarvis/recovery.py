"""What isn't working just now, said plainly: "is everything working?", "is Claude down?", and by himself once the internet is back.

ChatGPT and Claude report failures through services.py. When offline requests are enabled the same watcher also
checks while idle, and waits for three good checks before announcing a return or releasing anything kept locally.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime

from .request_words import after_preface
from . import online
from .services import CHATGPT, CLAUDE

LOOK_SECONDS = 5      # between two looks whether the internet is back
IDLE_SECONDS = 60    # when nothing is waiting and the connection is good
WORTH_SAYING = 1800   # seconds since the user was told that it was gone, after which its return is no news
WAIT_FOR_MOMENT = 600  # seconds he waits to be able to say it

_J = r"(?:(?:so|and|well|ok|okay|hey|please|jarvis|then|wait|tell me) )*"
_NOW = r"(?: (?:now|right now|just now|at the moment|today|currently|again|still|yet|jarvis|sir|please|then|with you|for you|over there))*"
_WORKS = r"(?:working(?: properly| fine| ok| okay| as it should| normally)?|up and running|up|running|functional|operational|online|in order)"
_ASKED = re.compile(rf"{_J}(?:(?:is|are) (?:everything|all(?: of (?:it|your systems))?|all systems|all your systems|your systems|everything of yours) {_WORKS}|"
                    rf"are you (?:working(?: properly| fine| ok| okay| normally)|up and running|fully operational|having (?:any )?(?:problems|trouble|issues))|"
                    rf"(?:is (?:anything|something)|what(?:'s| is)|what (?:things )?(?:are|do you have that's)) (?:not working|down|broken|failing)|what isn't working|"
                    rf"(?:run|do) a (?:self ?check|systems? check)|(?:check yourself|self ?check|systems? check|run your diagnostics|check your (?:systems|connections?))|"
                    rf"(?:is (?:there )?(?:anything|something) )wrong with you|what(?:'s| is) wrong with you){_NOW}")
_ONLINE = re.compile(rf"{_J}(?:are you (?:still )?(?:online|offline|connected)(?: to the internet)?|do you have (?:an )?internet(?: connection)?){_NOW}")
_ONE = re.compile(rf"{_J}(?:(?:is|has) (?P<a>claude|chat ?gpt)(?: (?:still|even|gone))? (?:{_WORKS}|down|offline|broken|not working|not answering|answering|back(?: up)?|available|ok|okay|signed (?:in|out)|out of (?:usage|allowance))|"
                  rf"(?:what(?:'s| is) (?:wrong|up|the matter) with|why (?:isn't|is|can't you (?:use|reach|get through to)|aren't you using)) (?P<b>claude|chat ?gpt)(?: (?:not )?(?:working|answering|down|offline|available|responding))?){_NOW}")
# These may be about anything, so they are only his while his last answer failed, or he has lost something.
_PERHAPS = re.compile(rf"{_J}(?:what(?:'s| is) (?:wrong|the (?:problem|matter|issue|trouble)|going on|happening)|is (?:something|anything) wrong|is there (?:a|any) (?:problem|issue|trouble)|"
                      rf"what (?:happened|went wrong)|why (?:didn't|did) (?:that|it) (?:work|fail|not work)|why (?:can't|couldn't|won't|didn't|aren't) you (?:do (?:that|it)|answer(?:ing)?(?: me)?|help me|working)|is everything (?:ok|okay|alright|all right|fine)|"
                      rf"are you (?:ok|okay|alright|all right|fine)){_NOW}")


def clock(at: float) -> str:
    """ "3:40 PM", or "Friday at 3:40 PM" when it isn't today."""
    when = datetime.fromtimestamp(at)
    said = when.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return said if when.date() == datetime.now().date() else f"{when:%A} at {said}"


def reason(kind: str, service: str, resets_at: float | None = None) -> str:
    """What is wrong with ChatGPT or Claude, as part of a sentence."""
    if kind == "limit":
        return f"your {service} allowance is used up" + (f" until {clock(resets_at)}" if resets_at and resets_at > time.time() else "")
    return {"login": f"I've been signed out of {service}", "missing": f"{service} isn't installed here", "timeout": f"{service} took too long",
            "model": f"your {service} plan doesn't include the model for that"}.get(kind, f"{service} isn't answering")


def _capital(s: str) -> str:
    return s[:1].upper() + s[1:]


class Recovery:
    def __init__(self, services, user: str = "sir"):
        self.services, self.user = services, user
        self.mic_lost = False       # set by the voice loop
        self.speaker = None         # the one he speaks with, for its `lost`
        self.outlook = None         # for its `stuck`
        self.found = lambda: []     # what the morning check found wrong (morning_check.py), a sentence each
        self.waiting_for = lambda: None  # what "try again" would ask again
        self._told_at = 0.0         # when the user was told that there is no internet
        self._mentioned: set[tuple[str, str, float]] = set()  # what has been said of ChatGPT and Claude after an answer
        self._offline = threading.Event()
        self.later = None  # offline_later.OfflineLater, when enabled
        self._good = 0
        self._last_check = 0.0
        self._notice = threading.Lock()
        services.on_offline = self.lost

    def lost(self):
        self._good = 0
        self._offline.set()

    def notice(self) -> str:
        """Either the request that failed or the watcher says it, once per outage."""
        with self._notice:
            if self._told_at:
                return ""
            self.told()
            return f"The internet seems to be down, {self.user}. I'll tell you when it's back. "

    # ---------- asked ----------
    def _of(self, service: str) -> str:
        """What is wrong with one of the two as far as he knows, or ""."""
        s = self.services
        if service == CLAUDE and not s.claude or service == CHATGPT and not s.chatgpt:
            return f"{service} isn't set up on this computer"
        known = s.trouble.get(service)
        if not known:
            return ""
        if s._resting.get((service, ""), 0) <= time.time() and known[0] != "login":  # long enough ago to be over
            return ""
        return reason(known[0], service, s.resets_at(service))

    def _troubles(self) -> list[str]:
        """Everything that is wrong now, a sentence each. Looks again whether the internet is back if it was gone."""
        found, s = [], self.services
        if s.still_offline():
            works = self.later.works().rstrip(".") if self.later else "I can still do what happens on this computer itself"
            found.append(f"The internet has been down since {clock(s.offline_since)}. {works}")
        else:
            wrong = {name: said for name, on in ((CHATGPT, s.chatgpt), (CLAUDE, s.claude)) if on and (said := self._of(name))}
            if len(wrong) == 1 and s.claude and s.chatgpt:
                (name, said), = wrong.items()
                found.append(f"{_capital(said)}, so {CLAUDE if name == CHATGPT else CHATGPT} is answering everything")
            else:
                found += [_capital(w) for w in wrong.values()]
        if self.mic_lost:
            found.append("I can't find a microphone")
        if getattr(self.speaker, "lost", False):
            found.append("I can't find a speaker, so my answers are only on screen")
        if getattr(self.outlook, "is_stuck", False):
            found.append("Outlook isn't answering. It may be showing a window or a question")
        said = " ".join(found).lower()
        found += [f for f in self.found() if f.split()[0].lower() not in said]
        return found

    def handle(self, text: str) -> str | None:
        """What to say, or None if it isn't about this."""
        t = re.sub(r"[^\w' ]+", " ", after_preface(text).lower().replace("’", "'"))
        t = " ".join(t.split())
        if (m := _ONE.fullmatch(t)):
            return self._about_one(CLAUDE if (m["a"] or m["b"]) == "claude" else CHATGPT)
        if _ONLINE.fullmatch(t):
            return f"Yes, {self.user}, the internet is there." if self._there() else self._list()
        if _ASKED.fullmatch(t):
            self._there()
            whats_wrong = re.search(r"\b(?:not working|isn't|down|broken|failing|wrong|problems|trouble|issues)\b", t)
            fine = "Nothing that I know of, {}. The internet is up." if whats_wrong else "Yes, {}. The internet is up, and I know of nothing that isn't working."
            return self._list() or fine.format(self.user)
        lately = self.services.offline_since or self.mic_lost or getattr(self.speaker, "lost", False) or self.waiting_for()
        return self._list() or None if lately and _PERHAPS.fullmatch(t) else None

    def _there(self) -> bool:
        """Look whether there is internet, and remember it if not."""
        s = self.services
        if s.watching and s.offline_since:
            self.told()
            return False
        if s.check_connection():
            s.offline_since = 0.0
            return True
        if not s.offline_since:
            s.offline_since = time.time()
        self.told()
        return False

    def _about_one(self, service: str) -> str:
        if not self._there():
            return self._list()
        wrong = self._of(service)
        if not wrong:
            return f"I've had no trouble with {service}, {self.user}."
        known = self.services.trouble.get(service)
        todo = self._sign_in(service) if known and known[0] == "login" else ""
        return f"{_capital(wrong)}, {self.user}.{todo}"

    def _list(self) -> str:
        found = self._troubles()
        if any("signed out of" in f for f in found):
            found += [self._sign_in(n).strip(" .") for n, (kind, _) in self.services.trouble.items() if kind == "login"]
        return ". ".join(found) + "." if found else ""

    @staticmethod
    def _sign_in(service: str) -> str:
        from . import release

        if release.installed():
            return " Say \"run your setup\" to sign in again."
        return " Open Claude Code to sign in again." if service == CLAUDE else " Sign in to ChatGPT again on this computer."

    # ---------- by himself ----------
    def mention(self) -> str:
        """After an answer from the other one: that ChatGPT or Claude is signed out or used up, said once each time that happens."""
        s = self.services
        for service, (kind, since) in list(s.trouble.items()):
            this = (service, kind, since)
            if kind not in ("login", "limit") or this in self._mentioned or s.answered == service or not (s.claude and s.chatgpt):
                continue
            self._mentioned.add(this)
            return f"By the way, {reason(kind, service, s.resets_at(service))}, so {s.answered or 'the other one'} is answering for now.{self._sign_in(service) if kind == 'login' else ''}"
        return ""

    def told(self):
        """The user has just heard that there is no internet."""
        if not self._told_at:
            self._told_at = time.time()
            self.lost()

    def poll(self, say, bad_moment, stop, look=LOOK_SECONDS):
        """One observation. A sleep/wake gap or a bad check starts the settling period over."""
        s = self.services
        if not s.check_connection():
            self._good = 0
            if not s.offline_since and online.reachable():
                return  # only the check's own page is out of reach, or it was for a moment: a request finds out for itself
            s.offline_since = s.offline_since or time.time()
            if self.later and not self._told_at and not bad_moment() and (line := self.notice()):
                say(line + "Say “what still works” for what I can do here.")
            return
        now = time.monotonic()
        if now - self._last_check > 3 * look:
            self._good = 0
        if not self._good or now - self._last_check >= look:
            self._good += 1
            self._last_check = now
        if self._good < 3:
            return
        s.offline_since = 0.0
        if self._told_at and not bad_moment():
            self._back(say, bad_moment, stop)
        if self.later and self.later.waiting and not s.offline_since and not stop.is_set():
            self.later.step()

    def run(self, say, bad_moment=lambda: False, stop: threading.Event | None = None, look: float = LOOK_SECONDS):
        """The only connection watcher. The first check includes work kept before a restart."""
        stop = stop or threading.Event()
        if self.later:
            self.services.watching = True
            self.services.check_connection = online.verified
            self._offline.set()
        while not stop.is_set():
            if not self._offline.wait(1):
                continue
            self._offline.clear()
            try:
                self.poll(say, bad_moment, stop, look)
            except Exception as e:
                self._good = 0
                print(f"[internet] {e.__class__.__name__}")
            active = self.services.offline_since or self._told_at or self.later and self.later.waiting
            if active or self.later:
                until = time.monotonic() + (look if active else IDLE_SECONDS)
                while not stop.is_set() and (left := until - time.monotonic()) > 0:
                    if self._offline.wait(min(left, 1)):
                        break
                self._offline.set()

    def _back(self, say, bad_moment, stop):
        told, self._told_at = self._told_at, 0.0
        if not told or time.time() - told > WORTH_SAYING:
            return
        until = time.time() + WAIT_FOR_MOMENT
        while bad_moment():
            if time.time() > until or stop.wait(2):
                return
        if self.services.offline_since:  # gone again meanwhile
            self._told_at = told
            self._offline.set()
            return
        more = " Say try again and I'll see to what you last asked." if self.waiting_for() else ""
        say(f"The internet is back, {self.user}.{more}")
