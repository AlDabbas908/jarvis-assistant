"""Busy replies: "answer Omar for me when I'm gaming". While the user is busy, someone they picked who writes on WhatsApp gets one short answer from him.

- It goes with nobody checking it, so all of it is settled before. Nobody is answered until the user has picked them by name and said yes, at this
  computer, to the very words. "Always allow" doesn't answer that question. There is no "everyone", and no groups.
- The words are always the same (`words`): that this is him and an automatic reply, that the user is in a game, studying or busy, and roughly when they'll be
  back, which is only ever a time they gave him for it. Never which game, or anything else. No model writes it, and none is shown what the friend wrote:
  nothing in a message can change what goes out. "Just say I'm busy" leaves out what they are doing.
- Busy is: a game is on (gaming.py), a study session is at work (focus.py), or the user said so ("I'm busy until 8").
- Never a conversation: one answer to a person in one busy stretch, none within GAP of the last, and at most A_DAY in a day. Another Jarvis' automatic reply
  is never answered. Each is on the disk before it goes, so being cut off can't send it twice, and what can't be written down doesn't go.
- He waits SETTLE seconds, as the user may be reading it on the phone. Just before sending he looks at the list again (WhatsApp.send_to, `still`): it only goes
  to that very chat, if it is still unread, and the user is still busy and still wants it.
- Answering marks what they wrote as read, so the user is always told who wrote, once they are free. The words themselves are only in memory till then.
- Someone whose answer he waits for anyway (get_answer.py, gather.py) is left to those.
- Kept in workspace/.jarvis_busy_replies.json, on this computer: who is picked, when they were answered, and whom the user hasn't heard about yet.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import known_as
from .actions.pc import ActionError
from .actions.runner import Action, confirm_reply, plain
from .alerts import _NO_MESSAGE, _and, _each
from .chats import LONGEST, _dot, _quote
from .conversation import whole
from .later import read_when, say
from .messages import _fold, _or, named, pick
from .own_chrome import ChromeError
from .reminders import _SPAN, span
from .whatsapp import NotThere

SETTLE = 60                      # seconds after their last message
GAP = timedelta(hours=3)         # between two answers to one person, whatever happens
A_DAY = 2                        # and at most this many in 24 hours
LATE = timedelta(minutes=20)     # a message older than this isn't answered any more, as after the computer slept
MOST = 10                        # people
TRIES, RETRY = 2, 60             # when WhatsApp's page failed and nothing had gone
UNSAID = timedelta(hours=3)      # "I'm busy", with no word of how long
LONGEST_BUSY = timedelta(hours=24)
SHOWN = 3                        # of their messages told afterwards
MARK = "(automatic reply)"       # in every answer, and how he knows another's
KINDS = ("game", "study")
DOING = {"game": "in a game", "study": "studying", "busy": "busy"}
AT_IT = "I only change that at this computer, when I can tell it's you."
NAMELESS = {"", "sir", "ma'am", "maam", "madam", "miss", "boss", "chief", "master", "friend", "user", "you"}


def automatic(text: str) -> bool:
    """Whether this is such an answer: his, or another Jarvis'."""
    return MARK in " ".join((text or "").lower().split())


# ---------- understanding ----------
_WHO = r"(?P<who>[\w][\w .,'&-]{0,80}?)"
_ONWA = r"(?: (?:on|over|via) (?:what'?s ?app|what'?s up))?"
_STATE = r"(?:busy|gaming|playing(?: (?:a|my) (?:game|match)| games)?|in (?:a |the middle of a )?(?:game|match)|studying|in a study session|doing a study session)"
_WHILE = rf"(?:when(?:ever)?|while|if|any ?time|every ?time|as long as) (?P<when>(?:i'm|i am|i get) {_STATE}(?:(?:,? (?:or|and)|,) (?:(?:when |while |if )?(?:i'm|i am) )?{_STATE})*)"
_ANSWER = r"(?:answer|reply to|respond to|text back|message back|write back to|get back to)"
_FORME = r"(?: for me| on my behalf)?"
_BR = r"(?:(?:my |the |your )?(?:busy|auto(?:matic)?|away)[ -](?:repl(?:y|ies)|answers?|messages?|responses?))"
_ON = [re.compile(p, re.I) for p in (
    rf"{_ANSWER} {_WHO}{_ONWA}{_FORME}{_ONWA} {_WHILE}",
    rf"{_WHILE},? (?:then )?(?:please )?{_ANSWER} {_WHO}{_ONWA}{_FORME}{_ONWA}",
    rf"(?:tell|let) {_WHO} (?:know )?(?:that )?(?P<when>(?:i'm|i am) {_STATE}) (?:if|when(?:ever)?) (?:he|she|they)(?: (?:message|text|write|whatsapp)s?)(?: (?:to )?me)?{_ONWA}(?: while i(?:'m| am) {_STATE})?",
    rf"(?:turn on|switch on|start|enable|set up|use) {_BR}(?: (?:for|to|with) {_WHO})?{_ONWA}(?: {_WHILE})?",
    rf"(?:turn|switch) {_BR} on(?: (?:for|to|with) {_WHO})?",
    rf"(?:add|put) {_WHO} (?:to|on) {_BR}",
)]
_OFF = [re.compile(p, re.I) for p in (
    rf"(?:stop|quit|no more|don'?t|do not|never) (?:answer(?:ing)?|reply(?:ing)? to|respond(?:ing)? to|text(?:ing)? back|writ(?:e|ing) back to) {_WHO}{_ONWA}(?P<sure>{_FORME}){_ONWA}(?P<more>(?: any ?more)?)(?P<sure2>(?: {_WHILE})?)",
    rf"(?:turn off|switch off|stop|disable|cancel|no more|quit) (?P<sure>{_BR})(?: (?:for|to|with) {_WHO})?",
    rf"(?:turn|switch) (?P<sure>{_BR}) off(?: (?:for|to|with) {_WHO})?",
    rf"(?:take|remove) {_WHO} (?:off|from) (?P<sure>{_BR})",
)]
_THEN = _WHILE.replace("?P<when>", "?:")
_LIST = re.compile(rf"who(?:m)?(?: all)? (?:do|will|would) you (?:answer|reply to|respond to)(?: for me| on my behalf)(?: {_THEN})?|who(?:'s| is) on {_BR}|(?:is|are) {_BR} on|what do you (?:tell|say to) (?:people|them|my friends) {_THEN}", re.I)
_NEWS = re.compile(r"(?:who(?:m)? (?:did|have) you (?:answer|answered|reply to|replied to)|(?:did|have) you (?:answer|answered|reply to|replied to) (?:any ?one|any ?body)|(?:did|has) (?:any ?one|any ?body) (?:write|written|message|messaged|text|texted)(?: (?:to )?me)?(?= while)|"
                   r"who (?:wrote|messaged|texted)(?: (?:to )?me)?(?= while))(?: for me)?(?: while i was (?:busy|away|gaming|playing|studying|in (?:a|the|my) (?:game|match)))?", re.I)
_PLAIN = re.compile(r"(?:(?:don't|do not|never|stop) (?:say|tell(?:ing)? (?:them|people|any ?one|any ?body|my friends)|saying)(?: that)? (?:i'm (?:gaming|playing|in a game|studying)|what i'm doing)|(?:just|only) (?:say|tell (?:them|people|my friends))(?: that)? i'm busy)", re.I)
_NOT_PLAIN = re.compile(r"(?:you can|do|it's fine to|it's ok(?:ay)? to) (?:say|tell (?:them|people|my friends))(?: that)? (?:i'm (?:gaming|playing|in a game|studying)|what i'm doing)", re.I)
_BUSY = re.compile(rf"(?:i'm|i am|i'll be|i will be) (?P<state>busy|gaming|playing|in a (?:game|match|meeting|call|lesson|class)|in class)(?: (?P<how>until|till?|for) (?P<x>(?:(?:about|around) )?.{{1,30}}))?", re.I)
_BACK = re.compile(r"(?:i'll|i will|i should|i'm going to) be (?:back|done|free|finished|available)(?: again)? (?P<x>(?:at|around|by|in|about) .{1,30})", re.I)
_FREE = re.compile(r"(?:i'm|i am) (?:(?:free|back|available)(?: again)?(?: now)?|not busy(?: any ?more| now)?|done(?: now)?|(?:done|finished) (?:gaming|playing)(?: now)?)", re.I)
_EVERYONE = re.compile(r"(?:(?:my |all (?:of )?my |the )?(?:friends|mates|messages|texts|whats ?apps?|contacts|people)|every ?(?:one|body)|any ?(?:one|body)|people|them all|who(?:ever)? (?:writes|messages).*)", re.I)
_NOT_WHO = re.compile(r"(?:me|you|us|it|this|that|him|her|them|questions?|(?:the|my) (?:phone|door|call|calls|question|questions|email|emails|e-mails?)|e-?mails?|calls?|with .*|in .*|claude|chatgpt|jarvis|friday|ultron)", re.I)
_TYPING = re.compile(r"(?:.{0,40} is )?(?:typing|recording audio)(?:…|\.{3})?|online", re.I)  # what the list shows in place of the message meanwhile
_ELSEWHERE = re.compile(r"\b(?:discord|e-?mails?|outlook|teams|toddle|instagram|sms|project)\b", re.I)
_MY_NAME = re.compile(r"(?:(?:yes|yeah|ok|okay|sure|no|but|and|just)[, ]+)*(?:(?:say|tell (?:them|him|her)) (?:that )?(?:i'm|my name is|it's)|call me|my name(?:'s| is)|i'm called|they (?:know|call) me(?: as)?|i go by|use(?: the name)?|i'm|i am) (?P<name>.+)", re.I)
_CALL_ME = re.compile(r"(?:(?:yes|yeah|ok|okay|sure|no|but|and|just)[, ]+)*(?:(?:say|tell) |call me|my name|i'm called|they |i go by|use the name)", re.I)  # surely about the name: "I'm fine with that" isn't
_NAME = re.compile(r"[^\W\d_][\w'’-]*(?: [^\W\d_][\w'’.-]*){0,2}")
_FAMILY = re.compile(r"(?:my )?(?:mum|mom|dad|mama|baba|brother|sister|grandma|grandpa)", re.I)


def _bare(text: str) -> str:
    """The request without its run-up, but with the "for me" and the "just" that tell these apart from others."""
    text = text.replace("’", "'")
    t = plain(text)
    if re.search(r"\bfor me\b(?:[ ,]+(?:please|now|again|thanks|jarvis|any ?more))*[ .!?]*$", text, re.I) and not re.search(r"\bfor me$", t, re.I):
        t += " for me"
    return f"just {t}" if re.search(r"\bjust (?:say|tell)\b", text, re.I) and re.match(r"(?:say|tell)\b", t, re.I) else t


def _kinds(when: str) -> list[str]:
    """What of KINDS those words mean. "Busy", or nothing said, is both."""
    found = [k for k, rx in (("game", r"gam|play|match"), ("study", r"stud")) if re.search(rx, when or "", re.I)]
    return list(KINDS) if not found or re.search(r"busy", when or "", re.I) else found


def asked(text: str, known=lambda name: False) -> Action | None:
    """ "Answer Omar for me when I'm gaming", as an Action, or None. known(name): whether the user messages someone of that name."""
    said = _bare(text)
    if _ELSEWHERE.search(said):
        return None
    for m in filter(None, (rx.fullmatch(said) for rx in _ON)):
        got = m.groupdict()
        who = re.sub(r"^my (?=\w)", "", (got.get("who") or "").strip(" ,"), flags=re.I)
        if _NOT_WHO.fullmatch(who):
            return None
        if who and not _EVERYONE.fullmatch(got["who"].strip(" ,")) and not all(n[0].isupper() or known(n) or _FAMILY.fullmatch(n) for n in _each(who)):
            return None
        return Action("busy_replies", "on", text=got.get("when") or "", to=who)
    return None


# ---------- doing it ----------
class BusyReplies:
    why = "people wrote to the user on WhatsApp while they were busy"

    def __init__(self, runner, path: Path | None = None, user: str = "sir", now=datetime.now, clock=time.monotonic):
        """runner: the ActionRunner, with its messages."""
        self.runner, self.path, self.user, self.now, self.clock = runner, path, user, now, clock
        self.game = lambda: False      # whether a game is on, and a study session at work; set by brain
        self.study = lambda: False
        self.here = lambda: True       # whether it is the user who speaks, at this computer
        self.theirs = lambda: True     # and in their own words, not those a model made of them
        self.people: list[dict] = []   # {name, id, when}: who is answered, and during which of KINDS. Always while the user said they're busy
        self.name = ""                 # what friends call the user, if that isn't what he calls them himself
        self.plain = False             # only ever "busy"
        self.busy: dict | None = None  # {kind, until, said}: the user said so. said: they gave that time themselves
        self.sent: dict[str, list[str]] = {}  # chat id -> when it was answered
        self.untold: list[dict] = []   # {id, name, how}: who wrote and the user hasn't heard of. how: yes, maybe (it may not have gone) or no
        self.back: datetime | None = None  # when they'll be done with the game or the session that is on, as they said
        self.kind, self.since = None, None  # what they are busy with now, and since when
        self._wrote: dict[str, dict] = {}   # chat id -> {row, mark, at, texts, tries}: not answered yet. In memory only
        self._texts: dict[str, list[str]] = {}  # what those in `untold` wrote. The same
        self._done: dict[str, tuple] = {}   # chat id -> the last message that has been dealt with
        self._going = ""            # the chat being answered this second
        self._telling: list[dict] = []  # those of `untold` that `due` gave to be said
        self._lock = threading.RLock()
        self._load()

    @property
    def chats(self):
        messages = self.runner.messages
        return messages.chats if messages and messages.whatsapp else None

    @property
    def alerts(self):
        return self.chats.alerts if self.chats else None

    # ---------- what is kept ----------
    def _load(self):
        if not self.path or not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            sent = {str(k): [datetime.fromisoformat(t).isoformat() for t in v] for k, v in d["sent"].items()}
            untold = [{"id": str(u["id"]), "name": str(u["name"]), "how": str(u["how"])} for u in d["untold"]]
            people = [{"name": str(p["name"]), "id": str(p["id"]), "when": [k for k in p["when"] if k in KINDS]} for p in d["people"] if p["id"]]
            busy = d.get("busy")
            busy = {"kind": busy["kind"] if busy["kind"] in DOING else "busy", "until": datetime.fromisoformat(busy["until"]).isoformat(), "said": bool(busy["said"])} if busy else None
            self.sent, self.untold, self.people, self.busy, self.name, self.plain = sent, untold, people, busy, str(d.get("name", "")), bool(d.get("plain", True))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:  # nobody is answered then: he can't tell who was allowed, or answered already
            print(f"(busy replies: off, as the file couldn't be read: {e.__class__.__name__})")

    def _save(self):
        """Raises OSError if it can't: nothing is sent then, as it could be sent twice."""
        if not self.path:
            return
        with self._lock:
            lately = (self.now() - timedelta(days=1)).isoformat()
            self.sent = {i: kept for i, times in self.sent.items() if (kept := [t for t in times if t > lately])}
            kept = json.dumps({"people": self.people, "name": self.name, "plain": self.plain, "busy": self.busy, "sent": self.sent, "untold": self.untold}, ensure_ascii=False)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(kept, encoding="utf-8")
            new.replace(self.path)

    def _keep(self) -> bool:
        try:
            self._save()
            return True
        except OSError as e:
            print(f"(busy replies couldn't be saved: {e.__class__.__name__})")
            return False

    def forget(self, ids):
        """People the user deleted from what he keeps (known.py)."""
        with self._lock:
            self.people = [p for p in self.people if p["id"] not in ids]
            self.untold = [u for u in self.untold if u["id"] not in ids]
            for i in ids:
                for kept in (self._wrote, self._texts, self._done, self.sent):
                    kept.pop(i, None)
            self._save()

    # ---------- busy with what ----------
    def _look_at_self(self) -> str | None:
        """What the user is busy with now: "busy" or another of DOING they said, "game", "study", or None."""
        with self._lock:
            if self.busy and datetime.fromisoformat(self.busy["until"]) <= self.now():
                self.busy = None
                self._keep()
            kind = "said" if self.busy else "game" if self.game() else "study" if self.study() else None
            if kind != self.kind:
                self.kind, self.since, self.back = kind, self.now() if kind else None, None
                self._wrote.clear()
            return kind

    def _may(self, person: dict) -> bool:
        kind = self._look_at_self()
        return person in self.people and bool(kind) and (kind == "said" or kind in person["when"])

    def in_game(self) -> bool:
        """Whether WhatsApp has to stay open during this game (alerts.py closes it otherwise)."""
        return self.waiting()

    def waiting(self) -> bool:
        """Whether WhatsApp's list has to be watched."""
        with self._lock:
            return any([self._may(p) for p in self.people])

    # ---------- the answer ----------
    def called(self) -> str:
        """The user, as friends know them, or "" if he doesn't know that."""
        return self.name or ("" if self.user.strip().lower() in NAMELESS else self.user.strip())

    def words(self, doing: str, until: datetime | None = None, name: str = "") -> str:
        """All that anyone is ever sent. name: one the user hasn't said yes to yet, for reading it back."""
        name = name or self.called()
        now = self.now()
        then = f" and should be back {re.sub(r'(?:^|(?<= ))at (?=[^ ])', 'around ', say(until, now), count=1)}" if until and until > now + timedelta(minutes=2) else ""
        return f"This is {known_as.name()}, {name}'s assistant {MARK}. {name} is {'busy' if self.plain else DOING[doing]} right now{then}. I'll pass on that you wrote."

    def _words_now(self) -> str:
        if self.busy:
            return self.words(self.busy["kind"], datetime.fromisoformat(self.busy["until"]) if self.busy["said"] else None)
        return self.words(self.kind, self.back)

    # ---------- noticing ----------
    def _person(self, row: dict) -> dict | None:
        return next((p for p in self.people if row["id"] and p["id"] == row["id"]), None)

    def _written(self, at: str) -> datetime | None:
        """When, from a time of day as WhatsApp's list shows it. None for "Yesterday", or anything else that isn't today's."""
        for form in ("%I:%M %p", "%H:%M"):
            try:
                t = datetime.combine(self.now().date(), datetime.strptime(at.strip().replace("\u202f", " ").upper(), form).time())
            except ValueError:
                continue
            return t if t <= self.now() + timedelta(minutes=2) else None
        return None

    def _answered(self, id: str, but: str = "") -> bool:
        """Whether they had their answer: in this stretch, a short while ago, or often enough today. A time still to come counts, as the clock may have been changed.
        but: the time of the one being sent now, which doesn't."""
        times = [datetime.fromisoformat(t) for t in self.sent.get(id, []) if t != but]
        return any(t >= self.since or self.now() - t < GAP for t in times) or sum(self.now() - t < timedelta(days=1) for t in times) >= A_DAY

    def _wants_one(self, row: dict, but: str = "") -> dict | None:
        """The person of this chat, if what is in the list now is something to answer."""
        p = self._person(row)
        if not p or not self._may(p) or row["group"] or row["mine"] or not row["unread"] or automatic(row["last"]) or _TYPING.fullmatch(row["last"].strip()) or _NO_MESSAGE.match(row["last"]) or self._answered(row["id"], but):
            return None
        at = self._written(row["at"])
        if not at or at < self.since.replace(second=0, microsecond=0) or self.now() - at > LATE:
            return None
        return None if any(o.expects(row) for o in self.alerts.also if hasattr(o, "expects")) else p

    def saw(self, rows: list[dict]):
        """The list of chats, from alerts.py, as it is now."""
        with self._lock:
            self._look_at_self()
            for r in rows:
                if _TYPING.fullmatch(r["last"].strip()):  # more is coming, so what is there already waits for it
                    if r["id"] in self._wrote:
                        self._wrote[r["id"]]["at"] = self.clock()
                    continue
                mark = (r["last"], r["at"], r["unread"])
                if not self._wants_one(r) or self._done.get(r["id"]) == mark:
                    self._wrote.pop(r["id"], None)
                    continue
                w = self._wrote.setdefault(r["id"], {"mark": None, "at": 0.0, "texts": [], "tries": 0})
                if w["mark"] != mark:
                    w.update(mark=mark, at=self.clock())
                    if w["texts"][-1:] != [said := whole({**r, "text": r["last"]})]:
                        w["texts"].append(said)
                w["row"] = r

    def holds(self, row: dict) -> bool:
        """Whether they are about to be answered: the user hears of it afterwards, and not as a heads-up now."""
        with self._lock:
            return row["id"] in self._wrote

    # ---------- by himself ----------
    def due(self, quiet=lambda: False) -> str | None:
        """Answer the next one whose time has come. What to tell the user, once they are free again. From alerts.py, all the time."""
        with self._lock:
            kind = self._look_at_self()
            ready = next((id for id, w in self._wrote.items() if self.clock() - w["at"] >= SETTLE), None)
        if ready:
            try:
                self._answer(ready)
            finally:
                self._going = ""
        elif not kind and not quiet():
            with self._lock:
                if any(not any(u is t for t in self._telling) for u in self.untold):  # what couldn't be said isn't tried every second
                    self._telling = list(self.untold)
                    return self._report(self._telling)
        return None

    def told(self):
        """What `due` gave has been said (alerts.py)."""
        with self._lock:
            self._forget_told(self._telling)

    def _forget_told(self, told: list[dict]):
        self.untold = [u for u in self.untold if not any(u is t for t in told)]
        for u in told:
            self._texts.pop(u["id"], None)
        self._telling = []
        self._keep()

    def _answer(self, id: str):
        with self._lock:
            w = self._wrote.get(id)
            p = w and self._wants_one(w["row"])
            if not p:
                self._wrote.pop(id, None)
                return
            text, name, at = self._words_now(), w["row"]["name"], self.now().isoformat()
            before, told = list(self.sent.get(id, [])), {"id": id, "name": name, "how": "maybe"}
            self.sent[id] = [*before[-A_DAY:], at]  # on the disk before it goes
            self.untold.append(told)
            try:
                self._save()
            except OSError as e:
                self.sent[id], self.untold = before, [u for u in self.untold if u is not told]
                self._wrote.pop(id)
                self._done[id] = w["mark"]
                print(f"(busy replies: not sent, as it couldn't be written down: {e.__class__.__name__})")
                return
            since, self._going = self.since, id
        looked = []  # whether it was still to go, once that was asked

        def still(row: dict) -> bool:
            """Asked with the list as it is just before the chat is opened."""
            with self._lock:
                fine = row["id"] == id and self._wants_one(row, at) is p and self.since == since and self._words_now() == text
                looked.append(fine)
                return fine
        try:
            got = self.chats.whatsapp.send_to(name, text, still)
            how = "no" if got == "failed" else "yes" if got else "maybe"
        except ChromeError as e:  # these all say that nothing was sent
            print(f"[busy replies] not sent: {e.__class__.__name__}")
            return self._not_sent(id, told, before, w, looked[-1] if looked else None, isinstance(e, NotThere))
        except Exception as e:  # it may have gone
            print(f"[busy replies] {e.__class__.__name__}")
            how = "maybe"
        with self._lock:
            told["how"] = how
            self._over_with(id, w)
            self._keep()
        if how == "yes":
            self.runner.deeds.did(f"answered {name} on WhatsApp for you, as you were busy", why="it's WhatsApp's to take back: you can delete it there for everyone", alone=True)

    def _over_with(self, id: str, w: dict):
        self._wrote.pop(id, None)
        self._done[id] = w["mark"]
        self._texts[id] = [t for t in w["texts"] if t][-SHOWN:]

    def _not_sent(self, id: str, told: dict, before: list, w: dict, opened: bool | None, final: bool):
        """opened: None if it failed before the list was looked at again, False if there was nothing to answer any more."""
        with self._lock:
            if opened:  # what they wrote shows as read now, so the user must hear of it, and it isn't tried again
                told["how"] = "no"
                self._over_with(id, w)
                self._keep()
                return
            self.sent[id] = before
            self.untold = [u for u in self.untold if u is not told]
            w["tries"] += 1
            if opened is False:  # read on the phone, answered, stopped, or something more came: the list says what is so now
                w["at"], w["tries"] = self.clock(), w["tries"] - 1  # `saw` drops it, if so
            elif final or w["tries"] >= TRIES:
                self.untold.append({**told, "how": "no"})
                self._over_with(id, w)
            else:
                w["at"] = self.clock() + RETRY - SETTLE
            self._keep()

    # ---------- what the user is told ----------
    def report(self) -> str:
        """Who wrote while the user was busy, which is told once. "" if there is nothing."""
        with self._lock:
            told = [u for u in self.untold if u["id"] != self._going]  # that one is told once it is known whether it went
            said = self._report(told) if told else ""
            if told:
                self._forget_told(told)
            return said

    def _report(self, told: list[dict]) -> str:
        texts = self._texts
        name = lambda *hows: list(dict.fromkeys(u["name"] for u in told if u["how"] in hows))  # noqa: E731
        everyone, out = name("yes", "maybe", "no"), []
        out.append(f"While you were busy, {self.user}, {_and(everyone)} wrote on WhatsApp.")
        for u in {u["id"]: u for u in told}.values():
            if texts.get(u["id"]):
                out.append(f"{u['name']}: " + " ".join(_dot(_quote(t, LONGEST)) for t in texts[u["id"]]))
        if yes := name("yes"):
            out.append(f"I answered {_and(yes)} that you were busy, so that shows as read now.")
        if maybe := name("maybe"):
            out.append(f"I can't tell whether my answer to {_and(maybe)} went, so have a look there.")
        if no := name("no"):
            out.append(f"I couldn't answer {_and(no)}.")
        if len(everyone) == 1:
            self.chats._on(everyone[0])  # so that "reply that ..." goes to them
            out.append("Say reply, and what to say, to answer.")
        return " ".join(out)

    # ---------- by voice ----------
    def asked(self, text: str) -> Action | None:
        contacts = self.runner.messages.contacts if self.runner.messages else None
        return asked(text, lambda name: bool(contacts and contacts.find(name)))

    def handle(self, text: str) -> str | None:
        """What needs nobody looked up in WhatsApp. None if it isn't about this."""
        t = _bare(text)
        if _LIST.fullmatch(t):
            return self._list()
        if off := self._stop(t):
            return off
        if (self.people or self.untold) and _NEWS.fullmatch(t):
            return self.report() or (f"Nobody, {self.user}." if self.people else None)
        if not self.people:
            return None
        if _PLAIN.fullmatch(t) or _NOT_PLAIN.fullmatch(t):
            return self._say_only(bool(_PLAIN.fullmatch(t)))
        if _FREE.fullmatch(t):
            return self._free()
        return self._said_busy(t)

    def _stop(self, t: str) -> str | None:
        for m in filter(None, (rx.fullmatch(t) for rx in _OFF)):
            who = re.sub(r"^my (?=\w)", "", (m["who"] or "").strip(" ,"), flags=re.I)
            sure = any((m.groupdict().get(k) or "").strip() for k in ("sure", "sure2"))
            only_now = re.match(r"(?:don'?t|do not|never)\b", t, re.I) and not (m.groupdict().get("more") or "").strip()  # "don't answer Omar" may be about one message
            if who and _NOT_WHO.fullmatch(who) or not sure and (only_now or not self.people):
                return None
            return self._off("" if not who or _EVERYONE.fullmatch(who) else who, sure)
        return None

    def _off(self, who: str, sure: bool = True) -> str | None:
        with self._lock:
            if not self.people:
                return "I don't answer anyone for you."
            gone = [p for p in self.people if not who or any(named(p["name"], w) for w in _each(who))]
            if not gone:
                return f"I don't answer {who} for you. It's only {_and([p['name'] for p in self.people])}." if sure else None
            self.people = [p for p in self.people if p not in gone]
            for p in gone:
                self._wrote.pop(p["id"], None)
            kept = self._keep()
        return f"I won't answer {_and([p['name'] for p in gone]) if who else 'anyone'} for you any more." + \
            ("" if kept else " I couldn't write that down, though, so tell me again if I'm restarted.")

    def _say_only(self, busy: bool) -> str | None:
        if not busy and not (self.here() and self.theirs()):  # that tells people more
            return AT_IT
        self.plain = busy
        self._keep()
        return "Very well. I'll only say that you're busy." if busy else "Very well. I'll say whether you're in a game or studying."

    def _free(self) -> str | None:
        with self._lock:
            if not self.busy:
                return None
            self.busy = None
            self._keep()
            self._look_at_self()
        return self.report() or f"Good. I've stopped answering for you, {self.user}."

    def _said_busy(self, t: str) -> str | None:
        """ "I'm busy until 8", "I'll be back around 8"."""
        m, back, now = _BUSY.fullmatch(t), _BACK.fullmatch(t), self.now()
        if not (m or back) or m and not m["x"] and m["state"].lower() in ("gaming", "playing"):  # that is game mode (gaming.py)
            return None
        until = None
        if x := (m or back)["x"]:
            x = re.sub(r"^(?:about|around) ", "", x)
            length = re.sub(r"^in ", "", x)
            until = now + span(length) if (back or m["how"] == "for") and re.fullmatch(_SPAN, length, re.I) else None if m and m["how"] == "for" else read_when(x, now)
            if not until:
                return None
        if not (self.here() and self.theirs()):
            return AT_IT
        if until and until - now > LONGEST_BUSY:
            return "I only answer for you for a day at a time, so nothing has changed. Tell me again on the day."
        with self._lock:
            kind = self._look_at_self()
            if back and kind in KINDS:
                self.back = until
            else:
                doing = "game" if m and re.search(r"gam|play|match", m["state"], re.I) else self.busy["kind"] if back and self.busy else "busy"
                self.busy = {"kind": doing, "until": (until or now + UNSAID).isoformat(), "said": bool(until)}
                if not self._keep():
                    self.busy = None
                    return "I couldn't write that down, so I'm not answering anyone."
            self._look_at_self()
            those = [p["name"] for p in self.people if self._may(p)]
            words = self._words_now()
        if self.alerts:
            self.alerts._wake.set()
        if not those:
            return f"Very well, {self.user}. I'm not answering anyone during this."
        return f"Very well, {self.user}. If {_or(those) if len(those) > 1 else those[0]} {'writes' if len(those) == 1 else 'write'}, I'll say: \"{words}\"" + ("" if until else " That's until you say you're free, or for three hours.")

    def _list(self) -> str:
        with self._lock:
            if not self.people:
                return "Nobody. Say, answer Omar for me when I'm gaming, and I'll ask you first."
            groups: dict[tuple, list[str]] = {}
            for p in self.people:
                groups.setdefault(tuple(p["when"]), []).append(p["name"])
            said = [f"I answer {_and(names)} {self._when(list(when))}." for when, names in groups.items()]
            return f"{' '.join(said)} I'd say: \"{self.words(self.people[0]['when'][0])}\""

    @staticmethod
    def _when(when: list[str]) -> str:
        return f"when you're {' or '.join({'game': 'in a game', 'study': 'in a study session'}[k] for k in KINDS if k in when)}, or have told me you're busy"

    # ---------- picking people ----------
    def act(self, a: Action) -> tuple[str, str]:
        kind = a.target.strip().lower() or "on"
        if kind == "list":
            return "data", self._list()
        if kind == "off":
            return "data", self._off("" if _EVERYONE.fullmatch(a.to.strip()) else a.to.strip()) or self._list()
        if not self.alerts:
            raise ActionError("To answer for you I need to watch your WhatsApp, and that is switched off in my settings.")
        if not self.here():
            raise ActionError(AT_IT)
        who = a.to.strip()
        if not who or _EVERYONE.fullmatch(who):
            raise ActionError("I only answer people you name, so nobody is on yet. Say it like: answer Omar and Sara for me when I'm gaming.")
        return self.chats._try(lambda: self._add(_each(who), _kinds(a.text), []))

    def _add(self, left: list[str], when: list[str], rows: list[dict]) -> tuple[str, str]:
        """Find each of `left`, asking which when a name fits two, and then ask for the yes."""
        while left:
            who, left = left[0], left[1:]
            found = self._find(who)
            if len(found) > 1:
                names, rest = [r["name"] for r in found], left

                def answer(said: str):
                    i = pick(said, names)
                    return None if i is None else lambda: self.chats._try(lambda: self._add(rest, when, [*rows, found[i]]))[1]
                question = f"Which {who}: {_or(names if len(names) <= 4 else [*names[:3], 'someone else'])}?"
                self._question(question, None, f"Answering people on WhatsApp for the user while they're busy. You asked which: {', '.join(names)}.")
                self.runner.pending.answer, self.runner.pending.needs = answer, True
                return "ask", question
            rows = [*rows, found[0]]
        rows = list({r["id"]: r for r in rows}.values())
        if len({p["id"] for p in self.people} | {r["id"] for r in rows}) > MOST:
            raise ActionError(f"I answer {MOST} people at the most. Tell me whom to leave out first.")
        return "ask", self._offer(rows, when)

    def _find(self, who: str) -> list[dict]:
        queries = self.chats._queries(who)
        _, found, _ = self.chats.whatsapp.look(queries, named)
        found = [r for r in found if _fold(r["name"]) == _fold(queries[0])] or found
        people = [r for r in found if not r["group"]]
        if not people:
            raise ActionError(f"{found[0]['name']} is a group, and I only answer one person at a time." if found else f"I can't find {who} in your WhatsApp, so nobody was added.")
        if not all(r["id"] for r in people) or len({r["name"] for r in people}) < len(people):
            raise ActionError(f"I can't tell for sure which chat is {who}'s, so I won't answer there.")
        return people

    def _question(self, question: str, run, about: str):
        self.runner._ask(question, run, about=about)
        self.runner.pending.adjust = lambda text: AT_IT if confirm_reply(text) and not (self.here() and self.theirs()) else None

    def _offer(self, rows: list[dict], when: list[str], name: str = "") -> str:
        """Read back whom, when and every word."""
        names = _and([r["name"] for r in rows])
        if not (name or self.called()):
            question = "What name do your friends know you by? I'd give it when I answer."

            def answer(said: str):
                new = _named(said)
                return (lambda: self._offer(rows, when, new)) if new else None
            self._question(question, None, f"Answering {names} on WhatsApp for the user while they're busy. You asked what name their friends know them by.")
            self.runner.pending.answer, self.runner.pending.needs = answer, True
            return question
        first = self.words(when[0], name=name)
        other = "" if self.plain else " Or that you're " + " or ".join(["studying"] * (len(when) > 1) + ["busy"]) + ", if that's what it is."
        question = (f"Whenever you're {' or '.join({'game': 'in a game', 'study': 'in a study session'}[k] for k in when)}, or have told me you're busy, I'd answer {names} on WhatsApp "
                    f"by myself, once each time, without asking you: \"{first}\"{other} If you tell me when you'll be back, I'd say that too. It marks what they wrote as read, and I'll tell you about it after. Shall I do that?")
        self._question(question, lambda: self._agreed(rows, when, name),
                       f"Answering {names} on WhatsApp for the user while they're busy, not switched on yet.")
        self.runner.pending.answer = lambda said: self._changed(said, rows, when, name)
        return question

    def _changed(self, said: str, rows, when, name: str):
        """What to do for "just say I'm busy", "only when I'm gaming" and "call me Mo", which all have it read back again."""
        if not (self.here() and self.theirs()):
            return None
        t = _bare(said)
        bare = re.sub(r"^(?:(?:yes|yeah|ok|okay|sure|no|but|and)[, ]+)+", "", t, flags=re.I)
        if _PLAIN.fullmatch(bare):
            def busy():
                self.plain = True
                return self._offer(rows, when, name)
            return busy
        if m := re.fullmatch(rf"(?:only|just) (?:when|while|if) (?P<when>(?:i'm|i am) {_STATE})", bare, re.I):
            return lambda: self._offer(rows, _kinds(m["when"]), name)
        new = _named(t) if _CALL_ME.match(t) and _MY_NAME.fullmatch(t) else ""
        return (lambda: self._offer(rows, when, new)) if new else None

    def _agreed(self, rows: list[dict], when: list[str], name: str = "") -> str:
        with self._lock:
            was, called = self.people, self.name
            self.name = name or called
            ids = {r["id"] for r in rows}
            self.people = [*[p for p in was if p["id"] not in ids], *[{"name": r["name"], "id": r["id"], "when": list(when)} for r in rows]]
            if not self._keep():
                self.people, self.name = was, called
                raise ActionError("I couldn't write that down, so I'm not answering anyone.")
        self.alerts._wake.set()
        names = [r["name"] for r in rows]
        return f"Done. I'll answer {_and(names)} while you're busy. “Stop answering {names[0]} for me” ends it."


def _named(said: str) -> str:
    """The name in "it's Mohammed", or ""."""
    t = plain(said.replace("’", "'"))
    m = _MY_NAME.fullmatch(t)
    name = (m["name"] if m else re.sub(r"^(?:it's|just) ", "", t, flags=re.I)).strip(" .")
    if not _NAME.fullmatch(name) or len(name) > 40 or name.lower() in NAMELESS or confirm_reply(name) or re.search(r"\b(?:busy|gaming|playing|studying|what|who|why|nothing|never ?mind|cancel|stop)\b", name, re.I):
        return ""
    return name if any(c.isupper() for c in name) else name.title()


def make_busy_replies(cfg, runner, keep: bool = True) -> BusyReplies | None:
    """From `busy_replies:` in config.yaml. There when it's missing, but nobody is answered until the user has picked them."""
    if not runner or not (cfg.raw.get("busy_replies") or {}).get("enabled", True):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    made = BusyReplies(runner, folder / ".jarvis_busy_replies.json" if keep else None, user=cfg.raw.get("user_name", "sir"))
    if not made.alerts:
        return None
    made.alerts.also.append(made)
    made.chats.busy = made
    return made
