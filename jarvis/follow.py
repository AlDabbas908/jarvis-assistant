"""He follows the user from one screen to another: "come to my iPad", "come to my Mac", "come back".

One Jarvis is talked to from the computer and from the page on a phone or iPad (phone.py), so the conversation is the same
there already, an open question included. What this adds is that he goes: his page there shows him arriving with what was
said and what is on display, he leaves this screen, and what he says by himself goes there too.
- He never leaves for a place he can't be seen in. He goes once that page has said that it shows him, and until then he
  stays. If it is shut, the phone or iPad is sent an alert that opens it, and he waits for WAITS seconds.
- He is never out of reach here. "Hey Jarvis", a click on him or a typed request has him back at once. So does using this
  computer once that page is out of sight, leaving it alone for LEFT_ALONE seconds, and disconnecting the phone.
- A web page may only use the microphone after a tap, so talking there begins with one.

The user's other computer has a Jarvis of its own (other_computer.py), so what was said lately is sent to him, along the same
sealed way as any request there. What other people wrote is left out. A question that waits for a yes can't go along."""
from __future__ import annotations

import re
import threading
import time

from .conversation import cut, hidden, shown
from .hud.stage import MAX_CARD
from .other_computer import _MAC, _OWN_MAC, _OWN_PC, _PC, CantDo
from .personality import normalize
from .syncthing import NoSyncthing

WAITS = 600.0          # seconds he may still arrive on a page that was shut
KNOCK_AFTER = 3.0      # and before a page that seemed open is sent an alert after all
LEFT_ALONE = 3600.0    # seconds without that page before he is back by himself
PUT_AWAY = 60.0        # and once it is out of sight, before the mouse or keyboard here being used says that they are back
WITH_THEM = 300.0      # how long after that he still counts as being where they are, for his alerts
MOST_TALK, MOST_WORDS = 6, 1500   # exchanges that go to the other computer, and characters of each side
NOT_ALONG = ("phone", "reading", "spending", "replay", "video", "pictures")  # cards that mean nothing on another screen, or stay on this one

_POLITE = r"(?:(?:please|now|ok|okay|alright|then|and|can you|could you|will you|would you) )*"
_AFTER = r"(?: (?:please|now|then|with me|instead|for me|and (?:carry|keep) on|and continue))*"
_DEVICE = r"(?:my |the )?(?P<device>i ?phone|phone|mobile(?: phone)?|cell ?phone|i ?pad|tablet)"
_GO = r"(?:(?:come|hop|jump|move|go|switch|transfer|fly|beam|head|walk)(?: yourself)?(?: over| across| along| back)?|(?:send|beam|bring|take|move) yourself(?: over)?|follow me|come with me|(?:meet|join) me|appear|show up|(?:let's |let us )?(?:move|switch)(?: over)?|(?:let's |let us )?(?:continue|carry on|keep going|go on)(?: (?:this|it|talking|our (?:talk|chat|conversation)|(?:this|the) (?:talk|chat|conversation)))?(?: over)?)"
_TO = r"(?:to|onto|on|over to|over on)"
_TO_DEVICE = re.compile(rf"{_POLITE}{_GO} {_TO} {_DEVICE}{_AFTER}")
_PUT = re.compile(rf"{_POLITE}(?:put|get) yourself {_TO} {_DEVICE}{_AFTER}")  # with none connected yet, that asks to connect one (phone.py)
_WITH_ME = re.compile(rf"{_POLITE}(?:follow me|come (?:along )?with me|come along){_AFTER}")
_HERE = re.compile(rf"{_POLITE}(?:come|get|move|hop|jump)(?: on)?(?: over| back)* (?:here|to (?:me|this (?:phone|i ?phone|i ?pad|tablet|screen|one))){_AFTER}")
_BACK = re.compile(rf"{_POLITE}(?:come (?:on )?(?:back|home|back home)|(?:come|go) back to (?:the|your) (?:big |main )?(?:screen|desk|display))(?: jarvis)?{_AFTER}")
_STAY = re.compile(rf"{_POLITE}(?:stay (?:here|there|put|where you are)|(?:don't|do not) (?:come|go|follow me)(?: (?:there|over))?|stay on (?:the|my|this) (?:pc|computer|mac|laptop)){_AFTER}")
_WHERE = re.compile(r"(?:where are you|which (?:screen|device|computer) are you on|are you (?:still )?(?:there|on (?:my|the) (?:i ?pad|i ?phone|phone|tablet|mac|pc|computer)))(?: now| right now| at the moment)?")


def _computer(which: str) -> re.Pattern:
    return re.compile(rf"{_POLITE}{_GO} {_TO} {which}{_AFTER}")


class Follow:
    def __init__(self, phone=None, user: str = "sir", clock=time.time):
        """phone: the Phone (phone.py), if there is one."""
        self.phone, self.user, self.clock = phone, user, clock
        self.other = None                   # the OtherComputer (other_computer.py), once it is there
        self.bus = None
        self.log = lambda **what: None
        self.mac = False                    # whether this computer is one
        self.talk = lambda: ()              # what was said lately, as (said, answered). Set by brain
        self.question = lambda: ""          # what waits for an answer here
        self.card = lambda: None            # what is on display here
        self.idle = lambda: float("inf")    # seconds since the mouse or keyboard here was used. Set by main
        self.greet = lambda: None           # says that he is here, and listens. Set by main
        self.take_up = lambda talk, card: None  # go on with a conversation from the other computer. Set by brain
        self.away: dict | None = None       # where he is, when that isn't here: {"to": "iPad", "mark": which phone, or "" for a computer, "since"}
        self.going: dict | None = None      # where he is about to be: {"to", "kind": "pad" or "phone", "mark" or "", "since"}
        self.n = int(clock())               # goes up with each change, so a page knows that there is one
        self._back_at = float("-inf")       # when he came back to this screen last
        self._was = ""                      # the phone he left last, whose page shows it
        self._lock = threading.RLock()

    # ---------- what the user says ----------
    def handle(self, text: str, on_phone: bool = False, from_computer: bool = False) -> str | None:
        """What to say if `text` is about which screen he is on, else None. on_phone: it was asked from the phone or iPad used last."""
        t = normalize(text.replace("’", "'"))
        if from_computer:  # asked of the Jarvis there, for this one: he would be sent on and on
            return None
        self.look()
        if m := _TO_DEVICE.fullmatch(t):
            return self._to_device(m["device"], on_phone)
        if (m := _PUT.fullmatch(t)) and self._theirs(self._kind(m["device"])):
            return self._to_device(m["device"], on_phone)
        them, own = (_PC, _OWN_MAC) if self.mac else (_MAC, _OWN_PC)
        if _computer(them).fullmatch(t):
            return self._to_computer(on_phone)
        if _computer(own).fullmatch(t):
            return self._home(on_phone)
        if _WITH_ME.fullmatch(t):
            return self._with_me(on_phone)
        if on_phone and _HERE.fullmatch(t):
            return self._to_this()
        if (_BACK.fullmatch(t) or _HERE.fullmatch(t)) and (self.away or self.going or self.clock() - self._back_at < 10):
            return self._home(on_phone)  # else he hasn't been away, and it is about something else, such as Ultron giving way
        if self.going and _STAY.fullmatch(t):
            self._set(self.away, None)
            return f"I'll stay on your {self.away['to']}, {self.user}." if self.away else f"I'll stay on your computer, {self.user}." if on_phone else f"I'll stay here, {self.user}."
        if (self.away or self.going) and _WHERE.fullmatch(t):
            return f"On your {self.away['to']}, {self.user}." if self.away else f"Still here, {self.user}. Open me on your {self.going['to']}, and I'm there."
        return None

    @staticmethod
    def _kind(device: str) -> str:
        return "pad" if re.match(r"i ?pad|tablet", device) else "phone"

    def _theirs(self, kind: str) -> list[dict]:
        """The pages of that kind that are let in, the one used last in front. A button or a car has no screen."""
        from .phone import is_pad

        if not self.phone or self.phone.answer is None:
            return []
        with self.phone._lock:
            return [p for p in reversed(self.phone.phones) if not p.get("button") and p.get("name") != "browser" and is_pad(p) == (kind == "pad")]

    def _this(self) -> dict | None:
        """The page this was asked from. phone.in_use puts it last."""
        with self.phone._lock:
            return next((p for p in reversed(self.phone.phones) if not p.get("button")), None) if self.phone else None

    @staticmethod
    def _called(p: dict) -> str:
        return p["name"] if p["name"] in ("iPad", "tablet") else "phone"

    def _to_device(self, said: str, on_phone: bool) -> str:
        kind = self._kind(said)
        there = self._theirs(kind)
        called = self._called(there[0]) if there else "tablet" if said == "tablet" else "iPad" if kind == "pad" else "phone"
        if not there:
            return f"No {called} is connected yet, {self.user}. Say connect my {called} first."
        if self.phone.server is None:
            return f"Your {called} can't reach me just now, {self.user}. Say connect my {called} to set it up again."
        if self.away and any(p["key"] == self.away["mark"] for p in there):
            return f"I'm already on your {called}, {self.user}."
        if on_phone and (this := self._this()) in there:
            return self._to_this()
        self._set(self.away, {"to": called, "kind": kind, "mark": "", "since": self.clock()})
        if any(self.phone.is_open(p["key"]) for p in there):
            threading.Thread(target=self._knock, args=(self.n, KNOCK_AFTER), name="follow", daemon=True).start()
            return f"On my way to your {called}, {self.user}."
        if self._alerted(kind):
            threading.Thread(target=self._knock, args=(self.n, 0), name="follow", daemon=True).start()
            return f"I've sent word to your {called}, {self.user}. Tap it, and I'm there."
        return f"Open me on your {called}, {self.user}, and I'm there."

    def _knock(self, n: int, after: float):
        """An alert that opens his page there, unless he has arrived by then."""
        time.sleep(after)
        going = self.going
        if going and self.n == n:
            if to := self._alerted(going["kind"]):
                self.phone.alerts.send("", short=f"I'm here, {self.user}. Tap to carry on.", lasts=int(WAITS), to=to, counts=False)

    def _alerted(self, kind: str) -> list[dict]:
        """The ones of that kind that take alerts, unless the user has switched them off."""
        alerts, theirs = self.phone.alerts, [p["key"] for p in self._theirs(kind)]
        return [p for p in alerts._phones() if p["key"] in theirs] if alerts.on else []

    def _to_this(self) -> str:
        this = self._this()
        if this is None:
            return f"I'm with you, {self.user}."
        if self.away and self.away["mark"] == this["key"]:
            return f"I'm right here, {self.user}."
        self._set(self.away, {"to": self._called(this), "kind": "", "mark": this["key"], "since": self.clock()})
        return f"Here, {self.user}."

    def _with_me(self, on_phone: bool) -> str:
        """No place was named: the page that is open now, or else the one that was used last."""
        if on_phone:
            return self._to_this()
        there = [*self._theirs("pad"), *self._theirs("phone")]
        if not there:
            return f"Gladly, {self.user}, once I have somewhere to go. Say connect my phone, or connect my iPad."
        with self.phone._lock:
            order = {p["key"]: i for i, p in enumerate(self.phone.phones)}
        to = max(there, key=lambda p: (self.phone.is_open(p["key"]), order.get(p["key"], -1)))
        return self._to_device(self._called(to).lower(), False)

    def _home(self, on_phone: bool) -> str:
        was_away = self.away or self.going
        self.back()
        if not on_phone:
            return f"I'm right here, {self.user}."
        if was_away:
            threading.Thread(target=self.greet, name="follow", daemon=True).start()
        return f"On my way back to your computer, {self.user}." if was_away else f"I'm on your computer, {self.user}."

    def _to_computer(self, on_phone: bool) -> str:
        if self.other is None:
            return f"I can't reach another computer the way I was set up, {self.user}."
        if q := self.question():
            return f"I can't take an open question along, {self.user}, so settle this one first. {q}"
        try:
            self.other.ready()
            talk = [[hidden(a, "(left out)")[:MOST_WORDS], hidden(b, "(left out)")[:MOST_WORDS]] for a, b in list(self.talk())[-MOST_TALK:]]
            card = self.card()
            if card and (card.get("private") or card.get("kind") in NOT_ALONG or card.get("key") == "phone" or hidden(card["text"]) != card["text"]):
                card = None
            return self.other.come(talk, {"title": card["title"], "text": cut(card["text"], MAX_CARD)} if card else None, self._over_there)
        except (CantDo, NoSyncthing) as e:
            return str(e)

    def _over_there(self):
        """The other computer has him, which may take it a while to say."""
        self._set({"to": self.other.them.removeprefix("your "), "mark": "", "since": self.clock()}, None)

    # ---------- where he is ----------
    def _set(self, away: dict | None, going: dict | None):
        with self._lock:
            was, self.away, self.going = self.away, away, going
            if was and was["mark"] and was != away:
                self._was = was["mark"]
            self.n += 1
            if was and not away:
                self._back_at = self.clock()
        if was != away:
            self.log(to=away["to"] if away else "here", was=was["to"] if was else "here")
            if self.bus:
                self.bus.publish("away", to=away["to"] if away else "")
        if self.phone:
            self.phone.stir()

    def back(self) -> bool:
        """He is wanted here, or can't be there any more."""
        if not self.away and not self.going:
            return False
        self._set(None, None)
        return True

    def look(self):
        """Put right what has changed by itself."""
        with self._lock:
            if self.going and self.clock() - self.going["since"] > WAITS:
                self._set(self.away, None)
            a = self.away
            if not a:
                return
            if a["mark"]:
                with self.phone._lock:
                    there = any(p["key"] == a["mark"] for p in self.phone.phones)
                seen = max(a["since"], self.phone.seen.get(a["mark"], 0.0), self.phone.used_at)
            else:
                there, seen = True, a["since"]
            alone = 0.0 if a["mark"] and self.phone.is_open(a["mark"]) else self.clock() - seen
            if not there or alone > LEFT_ALONE or a["mark"] and alone > PUT_AWAY and self.idle() < alone - PUT_AWAY:
                self.back()

    def with_them(self) -> bool:
        """Whether the phone or iPad he is on is in the user's hands, or was until a moment ago."""
        if not self.kind():
            return False
        a = self.away
        return bool(a) and (self.phone.is_open(a["mark"]) or self.clock() - max(a["since"], self.phone.seen.get(a["mark"], 0.0), self.phone.used_at) < WITH_THEM)

    def kind(self) -> str:
        """Which kind of phone he is on, "phone" or "pad", for the alerts. "" when he is on none."""
        from .phone import is_pad

        self.look()
        a = self.away
        if not a or not a["mark"]:
            return ""
        with self.phone._lock:
            p = next((p for p in self.phone.phones if p["key"] == a["mark"]), None)
        return "" if p is None else "pad" if is_pad(p) else "phone"

    # ---------- the pages there ----------
    def seen_from(self, mark: str) -> dict:
        """What the page of the phone with this fingerprint is told: whether he is "coming" to it, "here", has just "left", or none of it ("")."""
        self.look()
        with self._lock:
            going, away = self.going, self.away
            where = "coming" if going and self._meant(going, mark) else "here" if away and away["mark"] == mark else "left" if self._was == mark and not going else ""
            return {"n": self.n, "where": where}

    def _meant(self, going: dict, mark: str) -> bool:
        return going["mark"] == mark if going["mark"] else any(p["key"] == mark for p in self._theirs(going["kind"]))

    def arrived(self, mark: str, n) -> bool:
        """That page shows him: only now does he leave the screen he was on. The first page to say so has him."""
        self.look()
        with self._lock:
            if not self.going or n != self.n or not self._meant(self.going, mark):
                return False
            self._set({"to": self.going["to"], "mark": mark, "since": self.clock()}, None)
        return True

    # ---------- from the other computer ----------
    def came(self, talk, card):
        """The user's other computer has sent him here, with what was said there."""
        if not isinstance(talk, list) or len(talk) > MOST_TALK or not all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) for y in x) for x in talk):
            raise CantDo("that made no sense there")
        card = {"title": str(card.get("title") or "")[:80], "text": shown(str(card["text"]))[:MAX_CARD + 100]} if isinstance(card, dict) and card.get("text") else None
        self.take_up([(shown(a)[:MOST_WORDS], shown(b)[:MOST_WORDS]) for a, b in talk], card)
        if not self.back() and self.bus:
            self.bus.publish("away", to="", came=True)  # he was here all along, and arrives all the same
        threading.Thread(target=self.greet, name="follow", daemon=True).start()
