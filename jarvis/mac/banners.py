"""What he says by himself, and the longer answers, as Mac notifications with his icon that can be answered.

Jarvis.app shows them (mac/app/Jarvis.swift): it reads them with the rest of the top bar (hud/bar.py) and posts what was pressed to /api/banner.
- The same things are worth one as for the phone (main.announcer), and each goes to one place: what went to the phone isn't shown here.
- Not while his own window is in front, nor for a short answer that was just heard.
- Anyone may be looking. What others wrote, names, marks and codes stay off it, unless the user asked for "the words".
- A yes is never given on a notification. A question only says that there is one, and Show opens the quick box with all of it.
- macOS asks the user whether he may, the first time there is one. If it won't have him ask, they come without buttons (display notification).
"""
from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from .. import clock, known_as
from ..conversation import hidden, shown
from ..secrets_out import without_secrets
from . import IS_MAC, osa

LONG = 300              # letters of an answer that is worth one though it was heard
SLOW = 45.0             # seconds an answer took, after which they may have gone on with something else
FRESH = 3600            # seconds one waits for a game, a lock or a shared screen to be over
UNANSWERED = 10         # seconds a reminder waits for the user to answer macOS, before it comes without buttons
TWICE = 300             # seconds in which the same words are the same news
MOST_WORDS = 220
WITHOUT = "I have something for you. Open me to see it."
ANSWER = "I have your answer. Press Show to see it."
LOST = "macOS keeps the buttons off these. Turn Jarvis on in System Settings, under Notifications, to have them."
QUESTION = "I need an answer from you first. Press Show to see what I'm asking."

_MAC = r"(?:on|to) (?:my|this|the) (?:mac|computer|laptop|macbook)"
_MINE = r"(?:your|(?:your |my |the )?mac)"
_NOTES = r"(?:your |jarvis )?notifications?"
_ON = re.compile(rf"(?:start )?(?:send|sending|show|showing|give|giving)(?: me)? (?:all )?{_NOTES} {_MAC}(?: again)?|(?:turn|switch) {_MINE} notifications (?:back )?on(?: {_MAC})?|(?:turn|switch) (?:back )?on {_MINE} notifications(?: {_MAC})?")
_OFF = re.compile(rf"(?:stop|don't|no more|quit)(?: sending| send| showing| show| giving| give)?(?: me)? {_NOTES} {_MAC}(?: any ?more)?|(?:turn|switch) {_MINE} notifications off(?: {_MAC})?|(?:turn|switch) off {_MINE} notifications(?: {_MAC})?|"
                  rf"stop notifying me {_MAC}")
_REMINDERS = re.compile(rf"only (?:send|show|give)(?: me)? {_NOTES} {_MAC} for reminders|(?:send|show|give)(?: me)? {_NOTES} {_MAC} only for reminders|only notify me {_MAC} (?:for|about) reminders|only {_MINE} notifications for reminders|"
                        rf"{_MINE} notifications only for reminders")
_ONLY = re.compile(r"(?:(?:no|just|and|but) )?(?:only|just) (?:for |the )?reminders")  # just after one of the others
_WORDS = re.compile(rf"(?P<off>don't |stop |leave |keep )?(?:put|putting|show|showing)?(?: ?the )words (?:in|on|out of|off) {_MINE} notifications(?: {_MAC})?")


class Choice:
    """ "Stop sending me notifications on my Mac", "only for reminders", by voice (settings.py)."""
    def __init__(self, clock=time.time):
        self.clock, self._asked_at = clock, float("-inf")

    def handle(self, t: str, change, may: str = "") -> str | None:
        """change(key, value) sets it and gives what to say. may: what macOS says."""
        again = self.clock() - self._asked_at < 120
        self._asked_at = float("-inf")
        words = _WORDS.fullmatch(t)
        mode = "off" if _OFF.fullmatch(t) else "reminders" if _REMINDERS.fullmatch(t) or again and _ONLY.fullmatch(t) else "all" if _ON.fullmatch(t) else ""
        if not (words or mode):
            return None
        self._asked_at = self.clock()
        if words:
            return change("mac_notifications.words", not (words["off"] or " out of " in t or " off " in t))
        said = change("mac_notifications.show", mode)
        return said if mode == "off" or may != "no" else "macOS keeps mine back. Turn Jarvis on in System Settings, under Notifications."


current: "Banners | None" = None  # the one of the running Jarvis, for what has no other way to it


@dataclass
class Banner:
    kind: str                 # reminder, repeat, answer, question or news: which buttons it has
    title: str
    body: str
    at: float
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    shown: bool = False
    reminder: object = None   # what Snooze puts off
    question: object = None   # what he was asking, and its wording then
    wording: tuple = ()
    answer: int = 0           # which row of the conversation Show goes to


def tell(title: str, text: str):
    """A line of his own that belongs on this Mac's screen now."""
    if current and current.ready():
        current.add("news", title, text)
    elif not current or current.may != "no" and current.mode() == "all":
        osa("display notification (item 2 of argv) with title (item 1 of argv)", title, text)


class Banners:
    def __init__(self, hud, brain, clock=time.time, plain=None):
        self.hud, self.brain, self.clock = hud, brain, clock
        self.may = ""                  # what macOS says, as his app last told: "yes", "asking" (its question is still up), "no" (the user said no) or "never" (it won't have him ask)
        self.box = uuid.uuid4().hex    # what is typed in Reply is a request from this one (quick_ask.py)
        self.touched = lambda: None    # the user is here. Set by main
        self.plain = plain or (lambda title, body: osa("display notification (item 2 of argv) with title (item 1 of argv)", title, body))
        self.available = IS_MAC
        self.up: list[Banner] = []
        self.gone: list[str] = []
        self._number = 0
        self._answered: set[str] = set()
        self._lock = threading.RLock()
        hud.bus.taps.append(self._hear)

    # ---------- the user's choices ----------
    def _config(self) -> dict:
        return self.hud.cfg.raw.get("mac_notifications") or {}

    def mode(self) -> str:
        said = self._config().get("show", "all")
        return "off" if said is False else said if said in ("reminders", "off") else "all"

    def words(self) -> bool:
        return self._config().get("words") is True

    def ready(self) -> bool:
        return bool(self.available and self.hud.bar.listening and self.may not in ("no", "asking") and self.mode() == "all")

    # ---------- what is worth one ----------
    def _worth(self, kind: str) -> bool:
        return bool(self.available and self.hud.bar.listening and (self.mode() == "all" or self.mode() == "reminders" and kind in ("reminder", "repeat"))
                    and not self.hud.window.in_front())

    def _body(self, text: str, short: str = "") -> str:
        """The part of something he says by himself that anyone may see."""
        if self.words():
            return without_secrets(shown(text))
        if short:
            return without_secrets(shown(short))
        parts = [p for p in re.split(r"(?<=[.!?:])\s+", hidden(text, "\0")) if p.strip()]
        theirs = [i for i, p in enumerate(parts) if "\0" in p]
        if theirs:  # "Mum wrote: ..." says enough without the rest
            parts = parts[:theirs[0]]
        return without_secrets(re.sub(r":$", ".", " ".join(parts))).strip() or WITHOUT

    def add(self, kind: str, title: str, body: str, **more) -> Banner | None:
        now, title, body = self.clock(), known_as.shown(title), known_as.shown(body)
        if len(body) > MOST_WORDS:
            body = body[:MOST_WORDS].rsplit(" ", 1)[0] + "…"
        with self._lock:
            if kind not in ("answer", "question") and any(b.kind == kind and b.body == body and now - b.at < TWICE for b in self.up):
                return None
            if kind in ("answer", "question"):  # only the last one is still of use
                self._drop([b for b in self.up if b.kind in ("answer", "question")])
            made = Banner(kind, title, body, now, **more)
            self.up = [*self.up, made][-20:]
        if self.may == "never":
            self._plainly()
        return made

    def said(self, text: str, short: str = "", alarm: bool = False, timer: bool = False, reminder: bool = False):
        """He says this by himself now (main.announcer)."""
        kind = "alarm" if alarm else "timer" if timer else "reminder" if reminder else ""
        if not self._worth("reminder" if kind else "news"):
            return
        r = self._rang(kind, text) if kind else None
        self.add("reminder" if r else "repeat" if kind else "news", kind.capitalize() or "Jarvis", self._body(text, short), reminder=r)

    def _rang(self, kind: str, text: str):
        """The reminder these words are about. One that repeats has none that could be put off."""
        reminders = getattr(self.brain, "reminders", None)
        r, at = getattr(reminders, "_rang", None) or (None, None)
        return r if r and r.kind == kind and clock.elapsed(reminders.now(), at) < timedelta(seconds=30) and r.what.removeprefix("about ") in shown(text) else None

    def answered(self, entry: dict, source: str, whole: str = ""):
        """An answer has been given. entry: its line for the log, which has what may be kept of it."""
        from ..quick_ask import current as asking

        req = asking.get()
        mine = bool(req and req.box == self.box)
        if mine:
            self._answered.add(req.id)
        text = entry.get("reply") or ""
        if not text or not mine and (source not in ("voice", "typed") or not self._worth("news")):
            return
        unheard = self.hud.bus.muted["voice"] or not self.hud.can_mute.get("voice", True)
        if not (mine or unheard or len(text) > LONG or (entry.get("total_s") or entry.get("reply_s") or 0) > SLOW):
            return
        if self._asking():
            return self._question()
        if mine and "(left out of the log)" in text:  # it went to no window, so there is nothing for Show to bring up
            self.add("news", "Jarvis", "That answer is private. Press Show and ask me there to see it.")
            return
        self.add("answer", "Your answer", self._public(text, entry), answer=self._number)

    def _public(self, text: str, entry: dict) -> str:
        if self.words():
            return without_secrets(shown(text))
        share = getattr(self.brain, "screen_share", None)  # it knows which answers may be seen by anyone
        try:
            return shown(text) if share and share._is_open(text, entry.get("text", ""), entry, False) else ANSWER
        except (AttributeError, KeyError, TypeError, IndexError):
            return ANSWER

    def finished(self, text: str):
        """Something slow is done, and he has just said so."""
        if self._worth("news"):
            self._question() if self._asking() else self.add("news", "Jarvis", self._body(text))

    def _asking(self):
        from ..hud.bar import waiting

        return waiting(self.brain)

    def _question(self):
        if p := self._asking():
            self.add("question", "A question for you", QUESTION, question=p, wording=self.hud.quick._wording(p))

    def _hear(self, event: str, data: dict):
        if event == "reply":
            self._number = data.get("reply_number", 0)
        turn = data.get("quick")
        if event in ("quick_done", "error") and turn and self.hud.quick.turns.get(turn) == self.box and turn not in self._answered:
            self._answered = {turn}  # a command, or something that went wrong: nothing here says what it was about
            self._question() if self._asking() else self.add("answer", "Your answer", "I couldn't finish. Press Show for the reason." if event == "error" else "Done.", answer=self._number)

    # ---------- his app ----------
    def scene(self) -> dict:
        """For the app, while nothing is to be kept private (hud/bar.py)."""
        now = self.clock()
        if self.may == "asking":
            self._plainly([b for b in self.up if b.kind in ("reminder", "repeat") and now - b.at >= UNANSWERED])
        with self._lock:
            there = self._asking() if any(b.question for b in self.up) else None
            front = any(b.kind == "answer" and b.shown for b in self.up) and self.hud.window.in_front()
            self._drop([b for b in self.up if b.question and b.question is not there or front and b.kind == "answer" and b.shown])
            self.up = [b for b in self.up if b.shown or now - b.at < FRESH]
            new = [{"id": b.id, "kind": b.kind, "title": b.title, "body": b.body} for b in self.up if not b.shown] if self.mode() != "off" else []
            return {**({"banners": new} if new else {}), **({"gone": list(self.gone)} if self.gone else {})}

    def _drop(self, them: list[Banner]):
        with self._lock:
            self.up = [b for b in self.up if not any(b is t for t in them)]
            self.gone = [*self.gone, *(b.id for b in them)][-20:]

    def put_off(self, r):
        """That reminder has been snoozed, wherever that was said."""
        self._drop([b for b in self.up if b.reminder is r])

    def _plainly(self, them: list[Banner] | None = None):
        with self._lock:
            now, new = self.clock(), [b for b in (self.up if them is None else them) if not b.shown]
            for b in new:
                b.shown = True
        for b in new:
            if now - b.at < FRESH and not self.hud.bar.blocked():
                threading.Thread(target=self._plain, args=(b,), daemon=True).start()

    def _plain(self, b: Banner):
        if getattr(getattr(self.brain, "guest", None), "on", False):
            return
        try:
            self.plain(b.title, b.body.replace("Press Show", "Open me"))
        except Exception as e:  # never in the way of what it is about
            print(f"[notification] {e.__class__.__name__}: {e}")

    def post(self, sent: dict) -> tuple[dict, int]:
        """From the app: what macOS says, what it has put up, and what the user pressed there."""
        do, no = sent.get("do"), ({"ok": False}, 409)
        if getattr(getattr(self.brain, "guest", None), "on", False):
            return no
        if do == "may":
            if sent.get("is") not in ("asking", "yes", "no", "never", "lost"):
                return no
            self.may = "never" if sent["is"] == "lost" else sent["is"]
            if sent["is"] == "lost" and self.mode() != "off":  # its question was closed with the app. The app says so once
                self.add("news", "Jarvis", LOST)
            if self.may == "never":
                self._plainly()
            return {"ok": True}, 200
        with self._lock:
            b = next((b for b in self.up if b.id == sent.get("id")), None)
            if not b:
                return no
            if do == "shown":
                b.shown = True
                return {"ok": True}, 200
        if do not in ("done", "snooze", "show", "reply") or do in ("show", "reply") and self.hud.quick.blocked():
            return no
        if do == "snooze" and (not b.reminder or not self.brain.reminders.snooze(b.reminder)):
            return no
        if do == "reply":
            text = sent.get("text")
            if b.kind == "question" or not isinstance(text, str) or not text.strip():
                return no  # a yes is given where the whole question can be read
            if self._asking() and text.strip().lower() not in ("stop", "undo"):  # as the quick box has it
                return self._open(self._asking(), "This comes first. Then tell me again.")
            got = self.hud.quick.post({"do": "ask", "box": self.box, "id": uuid.uuid4().hex, "text": text[:20_000]})
            if not got[0]["ok"]:
                return got
        self.touched()
        self._drop([b])
        if do != "show":
            return {"ok": True}, 200
        if b.answer:
            self.hud.stage.show("log", focus=True)
            return {"ok": True, "answer": b.answer}, 200
        p = self._asking()
        if b.question and (p is not b.question or self.hud.quick._wording(p) != b.wording):
            return self._open(None, "That question has gone.")
        return self._open(p if b.question else None)

    def _open(self, question=None, notice: str = "") -> tuple[dict, int]:
        self.hud.quick.bring = (question, self.hud.quick._wording(question) if question else (), notice)
        ok = self.hud.quick.show()
        return {"ok": ok}, 200 if ok else 409


def make_banners(hud, brain) -> Banners:
    global current
    current = Banners(hud, brain)
    return current
