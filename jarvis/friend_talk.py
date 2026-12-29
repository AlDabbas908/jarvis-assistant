"""What is said about friends' Jarvises: "ask Omar's Jarvis when he's free this weekend", "connect me with Omar's Jarvis".
The way there is friends.py.

- Nothing about the user is told to anyone without their yes to those very words, each time: not when they're free, not an answer, not a
  yes to a time. "Always allow" doesn't reach any of it. A no tells the other side nothing, unless the user wants them to know.
- When they're free is worked out here from the calendar, the lessons and trips. Only the free hours go, never what fills the others.
- What another Jarvis sends was written by someone else. It is checked piece by piece: known kinds only, days and hours as numbers, words cut short. It is read to the user as
  theirs, and no model ever gets it, so there is nothing in it that could be taken for an order. It isn't kept in the conversation or the log.
- Someone connected can ask and no more. MOST_OPEN of theirs wait at once, and the rest are let go.
- He speaks up when the user is here and nothing else is going on, once and once more a few hours later. "What did Omar's Jarvis ask?" says it again.

Kept in workspace/.jarvis_friend_asks.json: what was asked, until it is dealt with, for a few days at most.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .request_words import after_preface
from .halfway import changed_mind
from .actions import noted
from .actions.pc import ActionError
from .actions.runner import Action, confirm_reply, plain, quick_actions, revises
from .actions.yes_no import half_heard
from .alerts import _and
from .chats import _dot, _quote
from .codex_backend import CodexError
from .conversation import unkept
from .friends import MARK, NotSent as NotGone, clean_name
from .gather import _FIND, CLOSES_AT, FAR, OPENS_AT, PARTS, USUAL, Gather, When, _called, _numbers, _object, _strip_times, choose, clock, names_in, read_days, slot
from .last_moment import Leaving
from .other_computer import _NEW_REQUEST
from .second_look import Going

MOST_OPEN = 5                       # from one friend, waiting for the user
MOST_ASKS = 20
MOST_DAYS, MOST_WINDOWS, SAID_WINDOWS = 14, 12, 5
MOST_WORDS = 400                    # characters of a question or an answer
AGAIN = timedelta(hours=3)          # before he brings up once more what got no answer
SILENCE = timedelta(hours=24)       # before he says that nobody answered
SOME = timedelta(hours=12)          # and before he says what the others answered
KEPT = timedelta(days=4)
MOST_TITLE = 3                      # words of theirs that may go on the user's calendar
MOST_SAID = 8                       # things one friend may have said to the user in a day, without asking anything
HALF = timedelta(minutes=30)

# ---------- understanding ----------
_J = r"(?:jarvis(?:es|'s|s)?|assistants?)"
_NAME = r"(?P<who>(?!(?:my|your|the|this|that|another|hey|yo|a) )[\w][\w .,'&-]{0,70}?)"
_WHO = rf"{_NAME}(?:'s|s'|')? {_J}"
_INVITE = re.compile(rf"(?:invite|mind inviting) {_NAME} to jarvis(?P<app> (?:on|by|via) whats ?app)?", re.I)
_THEY = r"(?:he|she|they|\w+)"
_FREE = r"(?:free|available|around|not busy)"
_ASK = r"(?:ask|check with|find out from|see with|check|have)"
_WHEN = re.compile(rf"{_ASK} {_WHO} (?:to (?:tell (?:me|us)|say|check|find out) )?(?:when|if|whether|what (?:time|day)s?)(?: {_THEY})?(?:'s|'re| is| are|'ll be| will be)?(?: both| all)? {_FREE}(?: (?P<verb>for|to) (?P<what>[\w][\w '-]{{0,40}}))?", re.I)
_CAN = re.compile(rf"{_ASK} {_WHO} (?:when|what (?:time|day)s?)(?: {_THEY})?(?: both| all)? (?:can|could) (?:(?:both|all) )?(?P<what>(?:play|do|have|get|go|meet|study|hang|eat|watch|work|train|revise|call)\b[\w '-]{{0,40}}?)", re.I)
_TIME = [re.compile(p, re.I) for p in (
    rf"{_FIND} for (?P<what>[\w][\w '-]{{0,40}}?) with {_WHO}",
    rf"{_FIND} (?P<verb>to) (?P<what>[\w][\w '-]{{0,40}}?) with {_WHO}",
    rf"{_FIND} with {_WHO}(?: for (?P<what>[\w][\w '-]{{0,40}}))?")]
_MEET = [re.compile(p, re.I) for p in (rf"(?:suggest|propose|offer) (?P<what>[\w][\w '-]{{0,40}}?) (?:to|with) {_WHO}", rf"(?:suggest|propose|offer)(?: to)? {_WHO} (?P<what>[\w][\w '-]{{0,40}})",
                                       rf"ask {_WHO} (?:for|about) (?P<what>[\w][\w '-]{{0,40}})")]
_QUESTION = re.compile(rf"ask {_WHO},? (?P<text>(?:if|whether|what|when|where|which|who|how|why|for|about|to)\b.+)", re.I)
_TELL = re.compile(rf"(?:tell|say to|reply to|answer|let) {_WHO}(?: know)?(?:,| that)? (?P<text>.+)", re.I)
_NEWS = [re.compile(p, re.I) for p in (rf"(?:has|have|did) {_WHO} (?:answer(?:ed)?|repl(?:y|ied)|say|said|got(?:ten)? back)(?: (?:to )?(?:me|us))?(?: anything)?(?: yet)?",
                                       rf"(?:is there |have you (?:got|had) )?(?:any|an) (?:word|news|answers?|repl(?:y|ies)|questions?) from {_WHO}(?: yet)?",
                                       rf"what (?:did|does|was|is) {_WHO} (?:ask(?:ing)?|say(?:ing)?|want(?:ing)?|send|need)(?: me| for| about)?(?: again)?")]
_STOP = re.compile(rf"(?:stop|cancel|quit|forget(?: about)?|never ?mind)(?: (?:asking|waiting for|bothering))? {_WHO}", re.I)
_CUT = [re.compile(p, re.I) for p in (rf"(?:disconnect|unlink|unpair|remove|block|delete|forget|stop talking to|cut off)(?: (?:me|us|yourself))?(?: from| with)? {_WHO}(?: for good)?",
                                      rf"stop {_WHO} (?:from )?(?:asking|talking to|messaging|bothering) (?:me|you)")]
_LINK = [re.compile(p, re.I) for p in (rf"(?:connect|link|pair|hook up|set up|join)(?: (?:me|us|yourself|up))?(?: (?:to|with))? {_WHO}", rf"(?:invite|add) {_WHO}",
                                       rf"(?:make|send|write)(?: me)? an? (?:jarvis )?invitation (?:for|to) {_WHO}")]
_COPIED = re.compile(rf"(?:connect|link|pair)(?: (?:me|us|yourself))?(?: (?:to|with))? (?:my |a )friend'?s?'? {_J}|(?:use|accept|take|open|read) (?:the|this|that|my) (?:(?:jarvis|friend'?s?'?) invit(?:ation|e)|invit(?:ation|e) (?:(?:that )?i(?:'ve| have)?(?: just)? copied|from my friend))|use (?:the|this|that|my) invit(?:ation|e)", re.I)
_LIST = re.compile(rf"(?:who(?:se)?|which friends|what friends|which)(?:'s| is)?(?: {_J})? (?:are you|am i|are we|is) (?:connected|linked) (?:to|with)|(?:whose|which) {_J} (?:can you|do you) (?:talk to|reach|know|ask)|"
                   rf"(?:list|show me|show) (?:the |my )?(?:connected |friends'? )(?:{_J}|friends)", re.I)
_LAST = re.compile(rf"(?:s|s'|friend|\bto) ({_J})[\s?!.,]*(?:(?:please|now|again)[\s?!.,]*)?$", re.I)
_NOT_WHO = re.compile(r"(?:me|us|you|it|he|she|they|my|our|your|him|her|them|his|their|friday|ultron|google|siri|alexa|claude|chat ?gpt|(?:.* )?(?:mac(?: ?book)?|pc|computer|laptop|phone|ipad|friends?|everyone|everybody)|(?:me|us|it|him|her|them) .+|(?:the )?project\b.*)", re.I)  # "project Jarvis" is a Claude project
_BUSY = re.compile(r"(?:(?:no|yes|just|ok|okay|please|say|tell (?:him|her|them)(?: that)?|that|well),? )*(?:i'?m|i am|i'll be) (?:busy|not free|not available|unavailable|away)(?: (?:then|all (?:week|weekend|day)))?|(?:just )?(?:say|tell (?:him|her|them)) (?:that )?(?:i can'?t|no|i'?m busy)", re.I)
_CANT = re.compile(r"(?:(?:no|sorry|just|please),? )*(?:(?:say|tell (?:him|her|them)(?: that)?) (?:no\b|i can'?t|i'?m busy).*|i can'?t(?: make (?:it|that))?|i'?m busy(?: then)?|decline(?: it)?)", re.I)
_CAN_DO = re.compile(r"(?:(?:say|tell (?:him|her|them)(?: that)?),? )?(?:yes|yeah|sure|ok|okay|i can|i'?m in|i'?ll be there)\b.{0,20}", re.I)
_NOTHING = re.compile(r"(?:(?:no|just|ok|please),? )*(?:nothing(?: at all)?|ignore (?:it|that|him|her|them)|don'?t (?:answer|reply|say anything|tell (?:him|her|them)(?: anything)?)|no (?:answer|reply)|leave it|never ?mind|forget (?:it|that)|cancel)", re.I)
_LATER = re.compile(r"(?:(?:no|just|ok|please),? )*(?:later|not (?:right )?now|remind me(?: (?:later|again))?|i'?ll (?:answer|tell (?:him|her|them)|say)(?: it)? later|ask me (?:later|again)(?: later)?|in a (?:bit|minute|moment|while))", re.I)
_LEAD = re.compile(r"(?:(?:please|ok|okay|um+|uh+|well),? )*(?:(?:tell|let) (?:him|her|them)(?: know)?(?:,| that)?|(?:say|answer|reply)(?: (?:to )?(?:him|her|them))?(?:,| that)?|ask (?:him|her|them)) ", re.I)
_WHAT = re.compile(r"(?:(?:sorry|wait|jarvis),? )*(?:pardon(?: me)?|sorry|what|huh|say (?:that|it) again|what(?: did (?:he|she|they|you) (?:say|ask)| was that)|(?:i )?(?:didn'?t|did not) (?:hear|catch|get) (?:that|it|you)|repeat (?:that|it)|come again|(?:can you )?read (?:that|it) again)", re.I)
_THANKS = re.compile(r"(?:(?:ok|okay|all right|alright|great|cool|right|thanks|thank you|got it|jarvis)[ ,]*)+", re.I)
_TIMES = re.compile(r"\b(?:\d|only|not|except|after|before|until|from|just|but|and|or|say|tell|free|morning|afternoon|evening|night|noon|today|tomorrow|weekend|\w+day)\b", re.I)


def people(said: str) -> list[str]:
    """ "Omar's and Sara" -> Omar, Sara."""
    return [clean_name(re.sub(r"(?:'s|s'|')$", "", n)) for n in names_in(re.sub(r"\bmy (?:friend|cousin|brother|sister|mate|classmate)s? (?=\w)", "", said, flags=re.I))]


def _to_them(heard: str, name: str) -> str:
    """ "tell Omar ..." as "tell them ...", when it is Omar who waits. "Tell Sara ..." stays what it is."""
    names = "|".join(map(re.escape, sorted({name, name.split()[0]}, key=len, reverse=True)))
    return re.sub(rf"\b(tell|let|answer|reply to|say to|ask) (?:{names})\b", r"\1 them", heard, count=1, flags=re.I)


def _missed(heard: str) -> bool:
    """ "Pardon?", "say that again"."""
    return bool(_WHAT.fullmatch(" ".join(re.sub(r"[^\w' ]", " ", heard.replace("’", "'")).split())))


def _another(heard: str) -> bool:
    """Whether this is something else they want of him, and not for the friend."""
    t = plain(heard)
    return not _LEAD.match(t + " ") and bool(quick_actions(heard) or _NEW_REQUEST.match(t.lower()) and confirm_reply(heard) not in ("yes", "no"))


class Want:
    """kind: free, meet, question, tell, news, stop, cut, link, invite, whatsapp, copied, list."""

    def __init__(self, kind: str, who=(), what: str = "", when: str = "", minutes: int = 0, text: str = ""):
        self.kind, self.who, self.what, self.when, self.minutes, self.text = kind, list(who), what, when, minutes, text

    def __repr__(self):
        return f"{self.kind} {self.who} {self.what!r} {self.when!r} {self.minutes} {self.text!r}"


def parse(text: str, now: datetime | None = None) -> Want | None:
    """What `text` wants of a friend's Jarvis, or None if it isn't about one."""
    text = text.replace("’", "'")
    said = re.sub(r"\s+", " ", plain(after_preface(text)))
    if (m := _LAST.search(text)) and not re.search(rf"\b{_J}$", said, re.I):  # "add Omar's Jarvis": here his name isn't who is spoken to
        said = f"{said} {m[1]}"
    if len(said.split()) > 80:
        return None
    if _COPIED.fullmatch(said):
        return Want("copied")
    if not re.search(rf"\b{_J}\b", said, re.I) and not re.search(r"\bconnected friends\b", said, re.I):
        return None
    if _LIST.fullmatch(said):
        return Want("list")

    def who(m) -> list[str]:
        them = people(m["who"])
        return [] if not them or not all(them) or any(_NOT_WHO.fullmatch(n) for n in them) else them
    if m := _INVITE.fullmatch(said):
        if changed_mind(text) or re.search(r"\b(?:or|instead|not)\b", m["who"], re.I):
            return None
        return Want("whatsapp" if m["app"] else "invite", them) if (them := who(m)) else None
    for kind, forms in (("news", _NEWS), ("cut", _CUT), ("stop", [_STOP]), ("link", _LINK)):
        for m in filter(None, (rx.fullmatch(said) for rx in forms)):
            if them := who(m):
                return Want(kind, them)
    core, when, minutes = _strip_times(_numbers(said))
    fits = read_days(when, now or datetime.now()) is not None
    for rx in (_WHEN, _CAN, *_TIME):
        m = rx.fullmatch(core)
        if m and fits and (them := who(m)):
            d = m.groupdict()
            what = d.get("what") or ""
            return Want("free", them, _called(what, rx is _CAN or d.get("verb") == "to") if what else "", when, minutes)
    m = re.fullmatch(rf"((?:suggest|propose|offer) .+?) ((?:to|with) {_WHO})", said, re.I)
    if m:  # "suggest padel on Saturday at 5 to Omar's Jarvis"
        core, when, minutes = _strip_times(_numbers(m[1]))
        core, fits = f"{core} {m[2]}", read_days(when, now or datetime.now()) is not None
    for rx in _MEET:
        m = rx.fullmatch(core)
        if m and fits and when and (them := who(m)):
            w = read_days(when, now or datetime.now())
            if w.exact or w.at:
                return Want("meet", them, _called(m["what"], False), when, minutes)
    for kind, rx in (("question", _QUESTION), ("tell", _TELL)):
        m = rx.fullmatch(said)
        if m and (them := who(m)):
            return Want(kind, them, text=m["text"])
    return None


# ---------- what comes from others ----------
def clean_words(text, most: int = MOST_WORDS) -> str:
    """Someone else's words, as they may be shown and said."""
    if not isinstance(text, str):
        return ""
    text = " ".join("".join(c if c.isprintable() and not "\ue000" <= c <= "\uf8ff" else " " for c in text[:most * 4]).split()).replace("[[", "[")
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "..."


def clean_what(text) -> str:
    """ "padel" or "to study", from someone else."""
    return " ".join(re.sub(r"[^\w '&-]", " ", clean_words(text, 40)).replace("_", " ").split()[:7])


def _int(x, low: int, high: int) -> int | None:
    return x if type(x) is int and low <= x <= high else None


def _minute(t: datetime) -> int:
    return int(t.timestamp()) // 60


def _time(minute: int) -> datetime:
    return datetime.fromtimestamp(minute * 60)


def read_free(body: dict, now: datetime) -> dict | None:
    """A question about when the user is free: {"q", "what", "days", "from", "until", "at", "min"}, or None if it isn't one."""
    days = []
    for d in body["days"][:MOST_DAYS] if isinstance(body.get("days"), list) else []:
        try:
            day = date.fromisoformat(d)
        except (ValueError, TypeError):
            return None
        if now.date() <= day <= (now + FAR).date():
            days.append(day)
    low, high, minutes = _int(body.get("from"), 0, 23), _int(body.get("until"), 1, 24), _int(body.get("min"), 15, 600)
    at = body.get("at") or ""
    if not days or low is None or high is None or low >= high or not minutes or not isinstance(at, str) or at and not re.fullmatch(r"[01]\d:[0-5]\d|2[0-3]:[0-5]\d", at):
        return None
    return {"what": clean_what(body.get("what")), "days": [d.isoformat() for d in sorted(set(days))], "from": low, "until": high, "at": at, "min": minutes}


def read_windows(body: dict, now: datetime) -> list[list[int]] | None:
    """When someone says they are free, as [[first minute, last minute]]."""
    given = body.get("free")
    low, high = _minute(now) - 24 * 60, _minute(now + FAR + timedelta(days=2))
    if not isinstance(given, list) or len(given) > MOST_WINDOWS or not all(isinstance(w, list) and len(w) == 2 and all(_int(x, low, high) for x in w) and 0 < w[1] - w[0] <= 24 * 60 for w in given):
        return None
    return sorted(given)


# ---------- times ----------
def windows(w: When, busy, minutes: int, now: datetime, hours: tuple[int, int] | None = None) -> list[tuple[datetime, datetime]]:
    """When nothing is on, in stretches of at least `minutes`. busy: as Gather._busy gives it."""
    length, out = timedelta(minutes=minutes), []
    low, high = hours or PARTS.get(w.part, (OPENS_AT, CLOSES_AT))[:2]
    for day in w.days[:MOST_DAYS]:
        taken, midnight = busy(day), datetime.combine(day, datetime.min.time())
        if taken is None:
            continue
        if w.at:
            start = midnight.replace(hour=w.at[0], minute=w.at[1])
            stretches = [(start, start + length)]
        else:
            stretches = [(midnight + timedelta(hours=max(low, w.after)), midnight + timedelta(hours=high))]
        soonest = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        for a, b in [(datetime.min.replace(year=2000), now if w.at else soonest), *sorted(taken)]:
            stretches = [s for x, y in stretches for s in ((x, min(y, a)), (max(x, b), y)) if s[1] > s[0]] if not w.at else [s for s in stretches if s[1] <= a or s[0] >= b]
        out += [s for s in dict.fromkeys(stretches) if s[1] - s[0] >= length]
    return out


def few(found: list, weekend: int) -> list:
    """What is worth telling of a long list: the longest stretch of each day, at most SAID_WINDOWS, days off first."""
    if len(found) <= SAID_WINDOWS:
        return found
    by_day = {}
    for s in found:
        day = s[0].date()
        if day not in by_day or s[1] - s[0] > by_day[day][1] - by_day[day][0]:
            by_day[day] = s
    return sorted(sorted(by_day.values(), key=lambda s: (s[0].weekday() not in (weekend, (weekend + 1) % 7), s[0]))[:SAID_WINDOWS])


def day_name(d: date, now: datetime) -> str:
    days = (d - now.date()).days
    return {0: "today", 1: "tomorrow"}.get(days) or (f"{d:%A}" if 0 < days < 7 else f"{d:%A} {d.day} {d:%B}")


def said_windows(found, now: datetime) -> str:
    """ "Saturday from 2 PM to 6 PM, and any time on Sunday"."""
    out = []
    for a, b in found:
        day, first, last = day_name(a.date(), now), a.hour * 60 + a.minute <= OPENS_AT * 60, b.date() > a.date() or b.hour >= CLOSES_AT
        on = day if day in ("today", "tomorrow") else f"on {day}"
        out.append(f"any time {on}" if first and last else f"{day} from {clock(a)} on" if last else f"{day} until {clock(b)}" if first else f"{day} from {clock(a)} to {clock(b)}")
    return _and(out) if out else ""


def on_slot(at: datetime, now: datetime) -> str:
    """ "on Friday at 5 PM", "today at 5 PM"."""
    said = slot(at, now)
    return said if said.startswith("today") else f"on {said}"


def said_days(days: list[date], now: datetime) -> str:
    """ "on Saturday", "between today and Tuesday"."""
    if len(days) > 2 and (days[-1] - days[0]).days == len(days) - 1:
        return f"between {day_name(days[0], now)} and {day_name(days[-1], now)}"
    names = [day_name(d, now) for d in days[:4]]
    return ("" if names[0] in ("today", "tomorrow") else "on ") + _and(names) + (" or later" if len(days) > 4 else "")


def for_(what: str) -> str:
    return f" {what}" if what.startswith("to ") else f" for {what}" if what else ""


FREE = _object(understood={"type": "boolean"}, free={"type": "array", "items": _object(start={"type": "string"}, end={"type": "string"})})
WORDS = _object(text={"type": "string"})


def free_prompt(days: list[date], found, heard: str, now: datetime) -> str:
    return "\n".join([
        f"Now is {now:%A %d %B %Y, %H:%M}. The user was asked when they are free on these days: {', '.join(f'{d:%A %d %B %Y}' for d in days)}.",
        "What would be answered so far:", *([f"- from {a:%Y-%m-%dT%H:%M} to {b:%Y-%m-%dT%H:%M}" for a, b in found] or ["- not free at all"]),
        "Now the user says when they are really free, or how to change that. Give the new list, whole, with start and end as YYYY-MM-DDTHH:MM on one day each.",
        f"- With no end given, it is {CLOSES_AT}:00. With no start, {OPENS_AT}:00. Only those days. Keep what the user says nothing about.",
        "- understood: false if what they said isn't about when they are free.",
        "", f"What the user said (heard by speech recognition): {heard}", "", 'Reply with JSON only: {"understood": true, "free": [{"start": "...", "end": "..."}]}'])


def words_prompt(user: str, who: str, request: str) -> str:
    return "\n".join([
        f"Write one question from the user to {who}, in the user's own words, from what the user asked for (heard by speech recognition).",
        f"- Short and friendly, speaking to {who} as \"you\": \"ask Omar's Jarvis if he has the notes\" is \"Do you have the notes?\".",
        "- Never add a fact, a reason or a promise the user didn't give, and never mention an assistant.",
        "", f"What the user said: {request}", "", 'Reply with JSON only: {"text": "Do you have the notes?"}'])


class FriendTalk:
    def __init__(self, runner, friends, ask=None, path: Path | None = None, user: str = "sir", now=datetime.now, weekend=lambda: 4):
        """runner: the ActionRunner. friends: friends.Friends. ask(prompt, schema) -> str: a model with no tools, which only ever sees the user's own words."""
        self.runner, self.friends, self.ask, self.path, self.user, self.now, self.weekend = runner, friends, ask, path, user, now, weekend
        self.asks: list[dict] = []      # ours: {q, kind, what, days, min, at, text, sent, people: {id: {name, msg, got}}, told, quiet}
        self.came: list[dict] = []      # theirs: {q, from, kind, body, at, told, last, left}
        self.news: list[str] = []       # what else there is to say, in his own words
        self.time = Gather(runner, user=user, now=now, weekend=weekend)  # for when the user is free
        self.copied, self.copy = lambda: "", None    # the clipboard, set by brain
        self.here = lambda: True                     # whether the user is at this computer
        self.free = lambda: False                    # whether he may speak up now
        self.say = lambda text, ask=None: False      # says it, and then asks. Whether it was heard
        self.more: list = []                         # due() of other things that friends' Jarvises send, each giving what `due` here does, or None
        self.forgotten: list = []                    # called with a friend's id once they're gone, or with "" for everyone
        self.card: dict | None = None
        self._asked_here = None                      # the question that waits, if it is one from here
        self._said: dict[str, list] = {}             # when each friend had something said
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._load()
        for kind, handler in (("free", self._asked), ("question", self._asked), ("meet", self._asked), ("free_is", self._answered), ("answer", self._answered), ("meet_is", self._answered)):
            friends.on(kind, handler)
        friends.connected = lambda f: self._note(f"{f['name']}'s Jarvis is connected with me now, {user}. Try: ask {f['name']}'s Jarvis when they're free.")
        friends.ended = self._ended
        friends.unknown = lambda f, kind: self._note(f"{f['name']}'s Jarvis doesn't know how to do that yet, {user}. It needs the newest version.")

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.asks, self.came, self.news = list(d.get("asks") or []), list(d.get("came") or []), list(d.get("news") or [])
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"(friends: starting afresh, what was asked couldn't be read: {e.__class__.__name__})")

    def _save(self):
        if not self.path:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps({"asks": self.asks, "came": self.came, "news": self.news}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)

    def _keep(self):
        try:
            self._save()
        except OSError as e:
            print(f"(friends: what was asked couldn't be saved: {e})")

    def _note(self, text: str):
        with self._lock:
            self.news = [*self.news[-9:], text]
            self._keep()

    def _ended(self, friend: dict, why: str):
        name = friend["name"]
        with self._lock:
            self._clear(friend["id"])
        self._note(f"{name} has disconnected their Jarvis from me, {self.user}." if why == "bye" else
                   f"{name}'s Jarvis never answered the invitation, {self.user}, so I've let it go. Ask {name} for a new one.")

    def _clear(self, id: str):
        self.came = [c for c in self.came if c["from"] != id]
        for a in self.asks:
            a["people"].pop(id, None)
        self.asks = [a for a in self.asks if a["people"]]
        self._keep()
        for forget in self.forgotten:
            forget(id)

    # ---------- what the user says ----------
    def answers(self, text: str) -> bool:
        """Whether this is more than a yes or no to what was asked here last: words for a friend, other times."""
        p = self.runner.pending if self.runner.awaiting() else None
        return bool(p and not p.parked and p is self._asked_here and p.answer and p.answer(text))

    def wants(self, text: str) -> bool:
        return parse(text, self.now()) is not None

    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about a friend's Jarvis. It may be a question, which then waits for its answer."""
        self.card = None
        w = parse(text, self.now())
        if w is None:
            return None
        self.runner.moved_on()
        try:
            return self._do(w)
        except (NotGone, ActionError) as e:
            return f"{str(e).rstrip('.')}, {self.user}." if isinstance(e, NotGone) else str(e)

    def _do(self, w: Want) -> str:
        if w.kind == "list":
            return self._list()
        if w.kind == "copied":
            return self._take("")
        if w.kind in ("link", "invite", "whatsapp"):
            return self._link(w.who, w.kind)
        them = [self._friend(n) for n in w.who]
        if w.kind == "cut":
            f = them[0]
            return self._question(f"Shall I disconnect {f['name']}'s Jarvis? Neither of you can ask the other anything then.", lambda: self._cut(f), f"Disconnecting {f['name']}'s Jarvis.")
        if w.kind == "news":
            return self._news(them[0])
        if w.kind == "stop":
            return self._give_up(them)
        if w.kind == "tell":
            return self._tell(them, w.text)
        if sum(any(p["got"] is None for p in a["people"].values()) for a in self.asks) >= MOST_ASKS:
            raise ActionError(f"I'm waiting for {MOST_ASKS} answers from other Jarvises already, {self.user}. Tell me to forget about one first.")
        if w.kind == "question":
            return self._put_question(them, w.text)
        when = read_days(w.when, self.now(), self.weekend())
        if when is None or not (when.days or when.exact):
            raise ActionError(f"I didn't catch which days you mean, {self.user}.")
        minutes = w.minutes or next((m for k, m in USUAL.items() if k in w.what.lower()), 60)
        if w.kind == "meet":
            at = when.exact[0] if when.exact else datetime.combine(when.days[0], datetime.min.time()).replace(hour=when.at[0], minute=when.at[1])
            return self._offer_time(them, w.what, at, minutes)
        return self._ask_free(them, w, when, minutes)

    def _friend(self, name: str) -> dict:
        f = self.friends.find(name)
        if not f:
            raise ActionError(f"I'm not connected with {name}'s Jarvis, {self.user}. Say, connect me with {name}'s Jarvis, and I'll make an invitation.")
        return f

    def _question(self, question: str, run, about: str, answer=None, refused=None, to: str = "", words: str = "", needs: bool = False, files: tuple = (), asked: str = "") -> str:
        """Ask it. to: whose Jarvis a yes sends something to. files: the paths of what goes there. Never with `allow`: only the user's own yes will do."""
        question = self.runner._ask(question, run, about=about, sending=bool(to), going=Going("Jarvis", (to,), words, files=files, asked=asked) if to and run else None, **({"leaving": lambda: Leaving(to, words, "Jarvis")} if to and run else {}))
        p = self.runner.pending
        p.answer, p.refused, p.needs = answer, refused, needs
        self._asked_here = p
        return question

    def _whose(self, them: list[dict]) -> str:
        return f"{them[0]['name']}'s Jarvis" if len(them) == 1 else f"the Jarvises of {_and([f['name'] for f in them])}"

    def _list(self) -> str:
        them = self.friends.all()
        if not them:
            return f"I'm not connected with anyone's Jarvis yet, {self.user}. Say, connect me with, and a friend's name, and I'll make an invitation for them."
        sure, not_yet = [f["name"] for f in them if f["sure"]], [f["name"] for f in them if not f["sure"]]
        said = [f"I'm connected with {_and([n + chr(39) + 's' for n in sure])} Jarvis{'es' if len(sure) > 1 else ''}, {self.user}."] if sure else []
        if not_yet:
            said.append(f"{_and([n + chr(39) + 's' for n in not_yet])} hasn't answered yet.")
        return " ".join(said)

    # ---------- connecting ----------
    def _link(self, names: list[str], kind: str) -> str:
        if len(names) > 1:
            raise ActionError(f"One at a time, {self.user}: each invitation is for one person. Whose first?")
        if kind in ("invite", "whatsapp") and (not self.here() or self.runner._locked()):
            raise ActionError("Ask me on this computer after unlocking it.")
        if kind == "whatsapp":
            return self._invite_on_whatsapp(names[0])
        given = self.friends.read(self.copied()) if kind == "link" and self.here() else None
        if given and not given["mine"]:  # they have copied what that friend sent them
            return self._take(names[0])
        text = self._invitation(names[0])
        self.card = {"title": f"An invitation for {names[0]}", "text": f"Only for {names[0]}: whoever uses it first is connected with you. It works once, for three days.\n\n{unkept(text)}", "private": True}
        if self.copy is None or not self.here():
            return f"The invitation for {names[0]} is on my display, {self.user}. Send it to them. They copy it, and tell their Jarvis: use the invitation I copied."
        self.copy(text)
        return f"I've made an invitation for {names[0]} and copied it, {self.user}. Paste it to them on WhatsApp, or wherever you talk. It's for them only, works once, and lasts three days. I'll tell you when they've used it."

    def _invitation(self, name: str) -> str:
        from .updates import REPOSITORY

        # Even a development copy invites people to the public downloads.
        download = REPOSITORY.rsplit("/", 1)[0] + "/jarvis-assistant/releases/latest"
        code = self.friends.invite(name)
        return ("Jarvis is a voice assistant for Windows and Mac. We can ask our Jarvises to find a time to meet.\n"
                f"Download Jarvis from {download}\n\n"
                "Copy this whole message and paste this when he asks during setup. Already set up? Say “Use the invitation I copied.” "
                "Keep it private. It works once, for three days.\n\n" + code)

    def _invite_on_whatsapp(self, name: str) -> str:
        from .messages import _GOT

        messages = self.runner.messages
        if not messages or not messages.whatsapp:
            raise ActionError("WhatsApp is off. Leave out “on WhatsApp” and I'll copy the invitation for you.")
        person = messages.whose(name)
        to = person["whatsapp"] or person["name"]
        about = f"The Jarvis download link and a one-use invitation for {to}"

        approved = False
        app = messages.whatsapp

        def send():
            nonlocal approved
            if not approved or not self.here() or self.runner._locked() or self.runner.messages is not messages or messages.whatsapp is not app:
                return "Ask again on this computer. Nothing sent."
            approved = False
            if messages.whose(name) != person:
                return "That contact changed. Nothing sent."
            # Making a new invitation replaces the previous one. Even that waits for the yes.
            try:
                text = self._invitation(name)
            except NotGone as e:
                raise ActionError(str(e)) from e
            got = messages.send_kept(person, text, private=True)
            if got in ("sent", "read", "delivered", "waiting"):
                self._did(f"invited {to} to Jarvis on WhatsApp")
            return _GOT[got].format(to)

        question = self.runner._ask(f"Shall I send {to} the Jarvis download link and a private invitation on WhatsApp? Whoever uses it first connects with you.",
                                    send, about=about, sending=True, themselves=True, leaving=lambda: Leaving(to, about, "WhatsApp"),
                                    going=Going("WhatsApp", (to,), about))

        def adjust(reply):
            nonlocal approved
            if confirm_reply(reply, True, question) == "yes":
                if plain(reply).casefold() not in ("yes", "yes please"):
                    return "Please say yes or no to the invitation."
                approved = self.runner.pending is pending

        pending = self.runner.pending
        pending.adjust = adjust
        return question

    def _take(self, name: str) -> str:
        """Use the invitation the user has copied."""
        if not self.here():
            raise ActionError(f"I can only use an invitation you've copied on this computer, {self.user}. Ask me there.")
        given = self.friends.read(self.copied())
        if not given:
            raise ActionError(f"There's no invitation among what you copied last, {self.user}. Copy the whole message your friend sent, the part with {MARK.rstrip(':')} too, and ask me again.")
        if given["mine"]:
            raise ActionError(f"That's the invitation you made yourself, {self.user}. It's for your friend: they copy it and tell their own Jarvis.")
        name = name or given["name"]
        if not name:
            def named(heard: str):
                n = clean_name(re.sub(r"^(?:it'?s |that'?s |from |my friend |call (?:him|her|them|it) )+|'s$|(?:'s)? jarvis$", "", plain(heard), flags=re.I))
                return (lambda: self._offer_link(given, n)) if n and len(n.split()) <= 3 and not _NEW_REQUEST.match(n.lower()) else None
            return self._question(f"Who is it from, {self.user}?", None, "Connecting with a friend's Jarvis. You asked for that friend's name.", named, needs=True)
        return self._offer_link(given, name)

    def _offer_link(self, given: dict, name: str) -> str:
        theirs = given["name"]
        whose = f"You've copied an invitation from {theirs}. " if theirs and not {*theirs.casefold().split()} & {*name.casefold().split()} else ""
        return self._question(f"{whose}Shall I connect you with {theirs if whose else name}'s Jarvis{f', as {name}' if whose else ''}? Then each of you can have me ask the other things. Nothing is told without a yes from whoever it's about.",
                              lambda: self._linked(given, name), f"Connecting with {name}'s Jarvis.")

    def _linked(self, given: dict, name: str) -> str:
        try:
            self.friends.accept(given, name)
        except NotGone as e:
            raise ActionError(f"{str(e).rstrip('.')}, {self.user}.") from e
        return f"Done, {self.user}. I'll tell you when {name}'s Jarvis answers."

    def _cut(self, f: dict) -> str:
        self.friends.drop(f["id"])
        with self._lock:
            self._clear(f["id"])
        return f"Disconnected, {self.user}. {f['name']}'s Jarvis can't reach me any more."

    # ---------- asking ----------
    def _start(self, them: list[dict], kind: str, body: dict, about: str, **more) -> str:
        """Send it to each of them, after the yes."""
        a = {"q": secrets.token_hex(8), "kind": kind, "sent": self.now().isoformat(timespec="minutes"), "people": {}, "told": False, "quiet": False, **more}
        for f in them:
            a["people"][f["id"]] = {"name": f["name"], "msg": "", "got": None}
        with self._lock:
            self.asks.append(a)  # before it goes, so that no answer can come too early
            try:
                self._save()
            except OSError as e:
                self.asks.remove(a)
                raise ActionError(f"I couldn't write that down, {self.user}, so nothing was sent.") from e
        failed = []
        for f in them:
            try:
                a["people"][f["id"]]["msg"] = self.friends.send(f, kind, {**body, "q": a["q"]})
            except NotGone as e:
                failed.append((f, str(e)))
                a["people"].pop(f["id"])
        with self._lock:
            if not a["people"]:
                self.asks.remove(a)
            self._keep()
        if failed and not a["people"]:
            raise ActionError(f"{failed[0][1].rstrip('.')}, {self.user}.")
        went = [f for f in them if f["id"] in a["people"]]
        self._did(f"{about} {self._whose(went)}")
        return f"Asked, {self.user}. I'll tell you what {'they say' if len(went) > 1 else went[0]['name'] + ' says'}." + (f" It couldn't go to {_and([f['name'] for f, _ in failed])}." if failed else "")

    def _did(self, what: str):
        self.runner.deeds.did(what, why="their Jarvis may have it already", alone=True)

    def _ask_free(self, them: list[dict], w: Want, when: When, minutes: int) -> str:
        days = when.days or sorted({t.date() for t in when.exact})
        low, high = PARTS.get(when.part, (OPENS_AT, CLOSES_AT))[:2]
        body = {"what": w.what, "days": [d.isoformat() for d in days[:MOST_DAYS]], "from": min(max(low, when.after), high - 1), "until": high, "at": f"{when.at[0]:02}:{when.at[1]:02}" if when.at else "", "min": minutes}
        hours = f", {'in the ' + when.part if when.part else ''}{f'after {when.after % 12 or 12} {chr(80) if when.after >= 12 else chr(65)}M' if when.after else ''}" if when.part or when.after else ""
        words = f"when they're free {said_days(days, self.now())}{f' at {clock(datetime(2000, 1, 1, *when.at))}' if when.at else ''}{hours}{for_(w.what)}"
        return self._question(f"I'd ask {self._whose(them)} {words}. Shall I?", lambda: self._start(them, "free", body, "asked when they're free:", what=w.what, days=body["days"], hours=[body["from"], high], min=minutes),
                              f"Asking {self._whose(them)} {words}.", to=self._whose(them), words=f"When are you free{for_(w.what)}?")

    def _put_question(self, them: list[dict], said: str, how: str = "") -> str:
        got = self._json(words_prompt(self.user, _and([f["name"] for f in them]), f"ask {_and([f['name'] for f in them])} {said}" + (f"\nThen, about how to put it: {how}" if how else "")), WORDS) or {}
        text = clean_words(got.get("text")) or f"{said[0].upper()}{said[1:]}"  # with no model, as it was said
        return self._offer_question(them, said, text)

    def _offer_question(self, them: list[dict], said: str, text: str) -> str:
        def answer(heard: str):
            if confirm_reply(heard, sending=True) == "change" or revises(heard):
                return lambda: self._put_question(them, said, heard)
            return None
        return self._question(f'To {self._whose(them)}: "{text}" Shall I send it?', lambda: self._start(them, "question", {"text": text, "want": True}, "put a question to", text=text),
                              f"A question to {self._whose(them)}, not sent yet: {text}", answer, to=self._whose(them), words=text)

    def _offer_time(self, them: list[dict], what: str, at: datetime, minutes: int, lead: str = "") -> str:
        now = self.now()
        if at <= now:
            raise ActionError(f"That's in the past, {self.user}.")
        busy = "" if self._is_free(at, minutes) is not False else "You have something on then. "

        def answer(heard: str):
            other = self._time_in(heard, at)
            return (lambda: self._offer_time(them, what, other, minutes)) if other else None
        question = f"Shall I suggest {self._called(what)} {on_slot(at, now)} to {self._whose(them)}?"
        self._question(question, lambda: self._start(them, "meet", {"what": what, "at": _minute(at), "min": minutes}, "suggested a time to", what=what, at=_minute(at), min=minutes),
                       f"Suggesting {self._called(what)} {on_slot(at, now)} to {self._whose(them)}.", answer, to=self._whose(them), words=f"{self._called(what)} {on_slot(at, now)}?")
        return f"{lead}{busy}{question}"

    @staticmethod
    def _called(what: str) -> str:
        return f"meeting {what}" if what.startswith("to ") else what or "meeting"

    def _time_in(self, heard: str, at: datetime) -> datetime | None:
        """Another time than `at` in what the user said: "Sunday at 6 instead"."""
        t = re.sub(r"\b(?:no|yes|but|instead|make it|suggest|say|what about|how about|rather|better|please|let'?s say|let'?s do)\b|[,.!?]", " ", plain(heard).lower())
        w = read_days(_numbers(" ".join(t.split())), self.now(), self.weekend()) if t.strip() else None
        if not w or w.part or w.after:
            return None
        if w.exact:
            return w.exact[0]
        named = len(w.days) == 1
        if not named and not w.at or not named and len(w.days) < 7:
            return None
        new = datetime.combine(w.days[0] if named else at.date(), datetime.min.time()).replace(hour=w.at[0] if w.at else at.hour, minute=w.at[1] if w.at else at.minute)
        return new if new != at else None

    def _json(self, prompt: str, schema: dict) -> dict | None:
        try:
            got = self.ask(prompt, schema)
            got = json.loads(got[got.index("{"):got.rindex("}") + 1])
            return got if isinstance(got, dict) else None
        except (CodexError, ActionError, ValueError, TypeError) as e:
            print(f"[friends] no answer from a model: {e.__class__.__name__}")
            return None

    # ---------- the user's own time ----------
    def _busy(self):
        """As Gather._busy, or None when there is no calendar to look at."""
        if self.runner.outlook is None:
            return None
        busy, _ = self.time._busy()
        return busy

    def _is_free(self, at: datetime, minutes: int) -> bool | None:
        try:
            busy = self._busy()
            taken = busy(at.date()) if busy else ()
        except Exception as e:
            print(f"[friends] the calendar couldn't be read: {e.__class__.__name__}")
            return None
        return None if busy is None else taken is not None and all(at + timedelta(minutes=minutes) <= a or at >= b for a, b in taken)

    def _windows(self, b: dict):
        """When the user is free, for what another Jarvis asked. None if that can't be told from here."""
        w = When([date.fromisoformat(d) for d in b["days"]], at=tuple(map(int, b["at"].split(":"))) if b["at"] else None)
        w.days = [d for d in w.days if d >= self.now().date()]
        try:
            busy = self._busy()
            return None if busy is None else few(windows(w, busy, b["min"], self.now(), (b["from"], b["until"])), self.weekend())
        except Exception as e:  # Outlook is closed, or won't answer
            print(f"[friends] the calendar couldn't be read: {e.__class__.__name__}")
            return None

    # ---------- what other Jarvises ask ----------
    def _asked(self, friend: dict, body: dict):
        """From the letterbox: only put down. Raises OSError if that fails, and it comes again."""
        now, q = self.now(), body.get("q")
        if not isinstance(q, str) or not re.fullmatch(r"[0-9a-f]{16}", q):
            return
        if "days" in body:
            kind, b = "free", read_free(body, now)
        elif "at" in body:
            at = _int(body.get("at"), _minute(now) + 5, _minute(now + FAR))
            minutes = _int(body.get("min"), 15, 600)
            kind, b = "meet", {"what": clean_what(body.get("what")), "at": at, "min": minutes} if at and minutes else None
        else:
            text = clean_words(body.get("text"))
            kind, b = "question", {"text": text, "want": body.get("want") is not False} if text else None
        if not b:
            return
        with self._lock:
            if any(c["q"] == q and c["from"] == friend["id"] for c in self.came) or sum(c["from"] == friend["id"] and not c.get("left") for c in self.came) >= MOST_OPEN:
                return
            if kind == "question" and not b["want"]:
                said = self._said[friend["id"]] = [t for t in self._said.get(friend["id"], []) if now - t < timedelta(days=1)]
                if len(said) >= MOST_SAID:
                    return
                said.append(now)
            c = {"q": q, "from": friend["id"], "kind": kind, "body": b, "at": now.isoformat(timespec="minutes"), "told": 0, "last": "", "left": False}
            self.came.append(c)
            try:
                self._save()
            except OSError:
                self.came.remove(c)
                raise

    def _bring_up(self, c: dict) -> tuple[str, object]:
        """(what to say, what then asks for the answer or None) for something a friend's Jarvis asked."""
        name, b, now = (self.friends.get(c["from"]) or {"name": "Someone"})["name"], c["body"], self.now()
        if c["kind"] == "question":
            if not b["want"]:
                return f"{name} says, through their Jarvis: {_dot(_quote(b['text'], MOST_WORDS))}", None
            return f"{name} asks, through their Jarvis: {_dot(_quote(b['text'], MOST_WORDS))} What shall I tell them?", lambda: self._ask_reply(c, name)
        what = unkept(for_(b["what"])) if b["what"] else ""
        if c["kind"] == "meet":
            at, on = _time(b["at"]), self.runner.outlook is not None
            free = self._is_free(at, b["min"])
            question = f"Shall I say yes{', and put it on your calendar' if on else ''}?"
            thing = unkept(self._called(b["what"]))
            return f"{name}'s Jarvis suggests {thing} {on_slot(at, now)}. {'' if free is None else 'You are free then. ' if free else 'You have something on then. '}{question}", lambda: self._ask_meet(c, name, question)
        days = [date.fromisoformat(d) for d in b["days"]]
        found = self._windows(b)
        lead = f"{name}'s Jarvis asks when you're free {said_days(days, now)}{' at ' + clock(datetime(2000, 1, 1, *map(int, b['at'].split(':')))) if b['at'] else ''}{what}."
        if found is None:
            return f"{lead} When shall I say?", lambda: self._ask_when(c, name)
        return f"{lead} {self._would_say(found)} {self._tell_that(name)}", lambda: self._ask_free_answer(c, name, found)

    def _would_say(self, found) -> str:
        return f"I'd say you're free {said_windows(found, self.now())}." if found else "I'd say you aren't free then."

    @staticmethod
    def _tell_that(name: str) -> str:
        return f"Shall I tell {name} that?"

    def _done(self, c: dict):
        with self._lock:
            self.came = [x for x in self.came if x is not c]
            self._keep()

    def _leave(self, c: dict, name: str, how: str = "") -> str:
        """The user said no: the other side hears nothing. It stays a while, in case they want to say something after all."""
        with self._lock:
            c["left"] = True
            self._keep()
        return f"Then I've told {name} nothing." + how

    def _back(self, c: dict, kind: str, body: dict, words: str) -> str:
        """The answer, after the yes."""
        f = self.friends.get(c["from"])
        if not f:
            raise ActionError(f"You aren't connected with that Jarvis any more, {self.user}.")
        try:
            self.friends.send(f, kind, {**body, "q": c["q"]})
        except NotGone as e:
            raise ActionError(f"{str(e).rstrip('.')}, {self.user}.") from e
        self._done(c)
        self._did(f"told {f['name']}'s Jarvis {words}")
        return f"Told {f['name']}'s Jarvis, {self.user}."

    def _ask_free_answer(self, c: dict, name: str, found, lead: str = "") -> str:
        now = self.now()

        def changed(heard: str):
            if _missed(heard):
                return lambda: self._ask_free_answer(c, name, found)
            if _BUSY.fullmatch(plain(heard)):
                return lambda: self._ask_free_answer(c, name, [], "All right. ")
            if confirm_reply(heard, sending=True) in ("yes", "no") or half_heard(heard) or _another(heard) or not _TIMES.search(heard) or len(heard.split()) > 40:
                return None
            return lambda: self._other_windows(c, name, found, heard)
        question = self._tell_that(name)
        self._question(question, lambda: self._back(c, "free_is", {"free": [[_minute(a), _minute(b)] for a, b in found]}, "when you're free"),
                       f"Telling {name}'s Jarvis when the user is free: {said_windows(found, now) or 'not then'}. Nothing has gone yet.", changed, lambda: self._leave(c, name), to=f"{name}'s Jarvis",
                       words=f"Free {said_windows(found, now)}" if found else "Not free then")
        return f"{lead}{self._would_say(found)} {question}"

    def _ask_when(self, c: dict, name: str, lead: str = "") -> str:
        """There is no calendar to tell from."""
        def answer(heard: str):
            t = plain(heard)
            if _BUSY.fullmatch(t):
                return lambda: self._ask_free_answer(c, name, [], "All right. ")
            if _NOTHING.fullmatch(t) or confirm_reply(heard) == "no":
                return lambda: self._leave(c, name)
            return (lambda: self._other_windows(c, name, [], heard)) if _TIMES.search(t) and not _another(heard) and len(t.split()) <= 40 else None
        return lead + self._question("When shall I say?", None, f"{name}'s Jarvis asks when the user is free. You asked what to answer.", answer, needs=True)

    def _other_windows(self, c: dict, name: str, found, heard: str) -> str:
        now, days = self.now(), [date.fromisoformat(d) for d in c["body"]["days"]]
        got = self._json(free_prompt(days, found, heard, now), FREE)
        new = []
        try:
            for x in got["free"][:MOST_WINDOWS]:
                a, b = (datetime.fromisoformat(x[k]).replace(tzinfo=None) for k in ("start", "end"))
                if a.date() in days and b > a and b - a <= timedelta(days=1) and b > now:
                    new.append((max(a, now.replace(second=0, microsecond=0)), b))
        except (TypeError, KeyError, ValueError):
            got = None
        if not got or got.get("understood") is not True:
            return self._ask_free_answer(c, name, found, "I couldn't make that out. ") if found else self._ask_when(c, name, "I couldn't make that out. ")
        return self._ask_free_answer(c, name, sorted(new))

    def _ask_reply(self, c: dict, name: str) -> str:
        def answer(heard: str):
            t, heard = plain(heard), _to_them(heard, name)
            if _missed(heard):
                return lambda: self._again(c)
            if _THANKS.fullmatch(t):
                return lambda: f"All right. I haven't told {name} anything yet."
            if _NOTHING.fullmatch(t):
                return lambda: self._leave(c, name)
            if _LATER.fullmatch(t):
                return lambda: f"All right. Ask me what {name}'s Jarvis asked when you're ready."
            if _another(heard):
                return None
            return lambda: self._offer_reply(c, name, heard)
        return self._question(f"What shall I tell {name}?", None, f"{name} asked the user something through their Jarvis, which you read out. You asked what to answer.", answer, needs=True)

    def _again(self, c: dict) -> str:
        text, ask = self._bring_up(c)
        if ask:
            ask()
        return text

    def _offer_reply(self, c: dict, name: str, heard: str) -> str:
        words = clean_words(_LEAD.sub("", " ".join(heard.split()), count=1)).strip(" ,")
        if not words:
            return self._ask_reply(c, name)
        words = f"{words[0].upper()}{words[1:]}" + ("" if words[-1] in ".!?" else ".")

        def changed(again: str):
            if _missed(again):
                return lambda: self._offer_reply(c, name, heard)
            again = _to_them(again, name)
            if _LEAD.match(plain(again) + " ") and confirm_reply(again, sending=True) not in ("yes", "no"):
                return lambda: self._offer_reply(c, name, again)
            return None
        return self._question(f'To {name}: "{words}" Shall I send it?', lambda: self._back(c, "answer", {"text": words}, "your answer"), f"The user's answer to {name}, not sent yet: {words}", changed,
                              lambda: self._leave(c, name), to=f"{name}'s Jarvis", words=words)

    def _ask_meet(self, c: dict, name: str, question: str) -> str:
        def answer(heard: str):
            return (lambda: self._offer_no(c, name)) if _CANT.fullmatch(plain(heard)) else (lambda: self._again(c)) if _missed(heard) else None
        return self._question(question, lambda: self._yes_meet(c, name), f"{name}'s Jarvis suggested a time. Saying yes to it.", answer,
                              lambda: self._leave(c, name, f" To let them know, say, tell {name}'s Jarvis no."), to=f"{name}'s Jarvis", words="Yes")

    def _yes_meet(self, c: dict, name: str) -> str:
        said = self._back(c, "meet_is", {"yes": True}, "yes to a time")
        b = c["body"]
        if self.runner.outlook is None:
            return said
        try:
            # Their word for it goes on the calendar, which models do read later: a few words, or none of them.
            what = b["what"] if len(b["what"].removeprefix("to ").split()) <= MOST_TITLE else ""
            return f"{said} {unkept(self._calendar(what, [name], _time(b['at']), b['min']))}"
        except ActionError as e:
            return f"{said} But it isn't on your calendar: {e}"

    def _offer_no(self, c: dict, name: str) -> str:
        return self._question(f"I'd tell {name}'s Jarvis that you can't. Shall I?", lambda: self._no_meet(c), f"Telling {name}'s Jarvis no.", None, lambda: self._leave(c, name), to=f"{name}'s Jarvis", words="No")

    def _no_meet(self, c: dict) -> str:
        return self._back(c, "meet_is", {"yes": False}, "that you can't")

    def _calendar(self, what: str, names: list[str], at: datetime, minutes: int) -> str:
        name = what.removeprefix("to ") or "meeting"
        a = Action("calendar_add", at.isoformat(timespec="minutes"), subject=f"{name[:1].upper()}{name[1:]} with {_and(names)}", count=minutes)
        said = self.runner.outlook.add_event(a.subject, a.target, a.count)
        noted.write_down(self.runner, a, "done", said, {})
        return said

    def _tell(self, them: list[dict], said: str) -> str:
        """ "Tell Omar's Jarvis yes": the answer to what it asked last, or else something for Omar to hear."""
        if len(them) == 1:
            f = them[0]
            with self._lock:
                c = next((c for c in reversed(self.came) if c["from"] == f["id"] and (c["kind"] != "question" or c["body"]["want"])), None)
            if c and c["kind"] == "question":
                return self._offer_reply(c, f["name"], f"tell them {said}")
            t = f"tell them {said}"
            if c and c["kind"] == "meet" and _CANT.fullmatch(plain(t)):
                return self._offer_no(c, f["name"])
            if c and c["kind"] == "meet" and _CAN_DO.fullmatch(plain(t)):
                text, ask = self._bring_up(c)
                ask()
                return text
            if c and c["kind"] == "free" and (_BUSY.fullmatch(plain(t)) or re.search(r"\bfree\b|\bwhen i\b", said, re.I)):
                if _BUSY.fullmatch(plain(t)):
                    return self._ask_free_answer(c, f["name"], [])
                text, ask = self._bring_up(c)
                ask()
                return text
        text = clean_words(said)
        text = f"{text[0].upper()}{text[1:]}" + ("" if text[-1] in ".!?" else ".")

        def go():
            for f in them:
                self.friends.send(f, "question", {"q": secrets.token_hex(8), "text": text, "want": False})
            self._did(f"told {self._whose(them)} something")
            return f"Told {self._whose(them)}, {self.user}."

        def run():
            try:
                return go()
            except NotGone as e:
                raise ActionError(f"{str(e).rstrip('.')}, {self.user}.") from e
        return self._question(f'To {self._whose(them)}: "{text}" Shall I send it?', run, f"Words for {self._whose(them)}, not sent yet: {text}",
                              lambda heard: (lambda: self._tell(them, _LEAD.sub("", plain(heard)))) if _LEAD.match(plain(heard) + " ") and confirm_reply(heard, sending=True) not in ("yes", "no") else None,
                              to=self._whose(them), words=text)

    # ---------- what they answer ----------
    def _answered(self, friend: dict, body: dict):
        """From the letterbox. Only the first answer to something the user really asked that friend counts."""
        now = self.now()
        with self._lock:
            a = next((a for a in self.asks if a["q"] == body.get("q") and friend["id"] in a["people"]), None)
            p = a and a["people"][friend["id"]]
            if not p or p["got"] is not None:
                return
            if a["kind"] == "free":
                got = read_windows(body, now)
            elif a["kind"] == "question":
                got = clean_words(body.get("text")) or None
            else:
                got = body.get("yes") if isinstance(body.get("yes"), bool) else None
            if got is None:
                return
            p["got"], a["told"] = got, False
            try:
                self._save()
            except OSError:
                p["got"] = None
                raise

    def _report(self, a: dict) -> tuple[str, object]:
        """(what to say about their answers, what asks the question at its end or None)."""
        now, here = self.now(), [p for p in a["people"].values() if p["got"] is not None]
        silent = [p["name"] for p in a["people"].values() if p["got"] is None]
        said = []
        if a["kind"] == "question":
            said = [f"{p['name']} answers: {_dot(_quote(p['got'], MOST_WORDS))}" for p in here if not p.get("heard")] or [f"{p['name']} answered: {_dot(_quote(p['got'], MOST_WORDS))}" for p in here]
        elif a["kind"] == "meet":
            at = _time(a["at"])
            yes, no = [p["name"] for p in here if p["got"]], [p["name"] for p in here if not p["got"]]
            what = self._called(a["what"])
            said += [f"{_and(yes)} can do {what} {on_slot(at, now)}."] if yes else []
            said += [f"{_and(no)} can't do {what} {on_slot(at, now)}."] if no else []
            if yes and not a.get("added") and self.runner.outlook is not None and at > now:
                question = "Shall I put it on your calendar?"

                def add():
                    done = self._calendar(a["what"], yes, at, a["min"])
                    a["added"] = True
                    self._keep()
                    return done
                return f"{' '.join(said)} {self._waiting_for(silent)}{question}", lambda: self._question(question, add, f"Putting {what} with {_and(yes)} on the calendar, {on_slot(at, now)}.")
        else:
            for p in here:
                them = [(_time(x), _time(y)) for x, y in p["got"] if _time(y) > now]
                said.append(f"{p['name']} is free {said_windows(few(them, self.weekend()), now)}." if them else f"{p['name']} isn't free then.")
            at = self._suits(a, here) if a["what"] and not silent and all(p["got"] for p in here) else None
            if at:
                them = [f for f in (self.friends.get(k) for k in a["people"]) if f]
                asks: dict = {}
                text = self._suggesting(a, at, them, asks)
                return f"{' '.join(said)} {text}", asks["go"]
            if at is False:
                said.append("None of that suits you.")
        return f"{' '.join(said)} {self._waiting_for(silent)}".strip(), None

    @staticmethod
    def _waiting_for(silent: list[str]) -> str:
        return f"{_and(silent)} {'has' if len(silent) == 1 else 'have'}n't answered yet. " if silent else ""

    def _suggesting(self, a: dict, at: datetime, them: list[dict], asks: dict) -> str:
        """ "You're free too on Saturday at 5 PM. Shall I suggest that?" The question itself is only asked once this has been said."""
        now = self.now()
        lead = f"You could {'all' if len(them) > 1 else 'both'} do {slot(at, now)}. "
        question = f"Shall I suggest {self._called(a['what'])} {on_slot(at, now)} to {self._whose(them)}?"
        asks["go"] = lambda: self._offer_time(them, a["what"], at, a["min"])
        return lead + question

    def _suits(self, a: dict, here: list[dict]) -> datetime | None | bool:
        """A time when they and the user are free. None if the user's own calendar can't be read, False if there is none."""
        w = When([date.fromisoformat(d) for d in a["days"]], after=a["hours"][0])

        def both(day: date):
            taken = busy(day)
            if taken is None:
                return None
            start = datetime.combine(day, datetime.min.time())
            for p in here:
                at = start
                for x, y in p["got"]:
                    x, y = _time(x), _time(y)
                    if y > at and x < start + timedelta(days=1):
                        taken = [*taken, *([(at, x)] if x > at else [])]
                        at = max(at, y)
                if at < start + timedelta(days=1):
                    taken = [*taken, (at, start + timedelta(days=1))]
            return taken
        try:
            busy = self._busy()
            if busy is None:
                return None
            found = choose(w, both, a["min"], self.now(), self.weekend())
        except Exception as e:
            print(f"[friends] the calendar couldn't be read: {e.__class__.__name__}")
            return None
        return found[0] if found else False

    def _news(self, f: dict) -> str:
        """What there is from that friend's Jarvis, said again if need be."""
        with self._lock:
            c = next((c for c in self.came if c["from"] == f["id"] and not c["left"]), None)
            ours = [a for a in self.asks if f["id"] in a["people"]]
        if c:
            text, ask = self._bring_up(c)
            self._heard_one(c, ask is None)
            if ask:
                ask()
            return text
        a = next((a for a in reversed(ours) if a["people"][f["id"]]["got"] is not None), None)
        if a:
            text, ask = self._report(a)
            self._heard_all(a)
            if ask:
                ask()
            return text
        if ours:
            return self._where(ours[-1], f["id"])
        return f"Nothing from {f['name']}'s Jarvis, {self.user}."

    def _where(self, a: dict, id: str) -> str:
        p = a["people"][id]
        return {"waiting": f"It hasn't left yet, {self.user}: I can't reach the internet, or what carries it.",
                "left": f"{p['name']}'s Jarvis hasn't fetched it yet, {self.user}. Their computer is probably off."}.get(self.friends.on_its_way(p["msg"]), f"{p['name']}'s Jarvis has it, {self.user}, but {p['name']} hasn't answered.")

    def _give_up(self, them: list[dict]) -> str:
        with self._lock:
            n = 0
            for a in list(self.asks):
                for f in them:
                    p = a["people"].pop(f["id"], None)
                    if p:
                        n += 1
                        self.friends.take_back(p["msg"])
                if not a["people"]:
                    self.asks.remove(a)
            self._keep()
        return f"I've stopped waiting for {_and([f['name'] for f in them])}, {self.user}. Their Jarvis may have been asked already." if n else f"I'm not waiting for anything from {self._whose(them)}, {self.user}."

    # ---------- by himself ----------
    def _heard_one(self, c: dict, over: bool):
        with self._lock:
            c["told"], c["last"] = c["told"] + 1, self.now().isoformat(timespec="minutes")
        if over:
            self._done(c)
        else:
            self._keep()

    def _heard_all(self, a: dict):
        with self._lock:
            a["told"] = True
            for p in a["people"].values():
                p["heard"] = p["got"] is not None
            if a["kind"] == "question" and all(p["got"] is not None for p in a["people"].values()):
                self.asks = [x for x in self.asks if x is not a]  # their words aren't kept once they've been heard
            self._keep()

    def _tidy(self):
        now = self.now()
        with self._lock:
            old = lambda s: now - datetime.fromisoformat(s) > KEPT  # noqa: E731
            came = [c for c in self.came if not old(c["at"]) and not (c["kind"] == "meet" and _time(c["body"]["at"]) < now) and not (c["kind"] == "free" and c["body"]["days"][-1] < now.date().isoformat())]
            asks = [a for a in self.asks if not old(a["sent"])]
            if len(came) != len(self.came) or len(asks) != len(self.asks):
                self.came, self.asks = came, asks
                self._keep()

    def due(self) -> tuple | None:
        """The next thing to tell the user by himself: (what to say, what then asks or None, what to do once it was heard)."""
        self._tidy()
        now = self.now()
        with self._lock:
            if self.news:
                text = self.news[0]
                return text, None, lambda: self._said_news(text)
            came = [c for c in self.came if not c["left"] and (not c["told"] or c["told"] == 1 and now - datetime.fromisoformat(c["last"]) > AGAIN)]
            asks = list(self.asks)
        for a in asks:
            sent, got = datetime.fromisoformat(a["sent"]), [p["got"] is not None for p in a["people"].values()]
            fresh = any(p["got"] is not None and not p.get("heard") for p in a["people"].values())
            if not a["told"] and fresh and (all(got) or a["kind"] == "question" or now - sent > SOME):
                text, ask = self._report(a)
                return text, ask, lambda a=a: self._heard_all(a)
            if not any(got) and not a["quiet"] and now - sent > SILENCE:
                id = next(iter(a["people"]))
                return f"No answer yet to what you had me ask {_and([p['name'] for p in a['people'].values()])}. {self._where(a, id)}", None, lambda a=a: self._be_quiet(a)
        for c in came:
            text, ask = self._bring_up(c)
            return text, ask, lambda c=c, over=ask is None: self._heard_one(c, over)
        return next(filter(None, (due() for due in self.more)), None)

    def _said_news(self, text: str):
        with self._lock:
            if text in self.news:
                self.news.remove(text)
            self._keep()

    def _be_quiet(self, a: dict):
        with self._lock:
            a["quiet"] = True
            self._keep()

    def look(self):
        """Say one thing, if there is one and this is a good moment."""
        if not (self.news or self.came or self.asks or self.more) or not self.free():
            return
        found = self.due()
        if found and self.free():  # reading the calendar takes a while
            text, ask, heard = found
            if self.say(text, ask):
                heard()

    def run(self):
        while not self._stop.wait(2):
            try:
                self.look()
            except Exception as e:
                print(f"[friends] {e.__class__.__name__}: {e}")

    # ---------- for the page of what he keeps (known.py) ----------
    def rows(self) -> list[tuple[str, str, float]]:
        return [(f["id"], f"{f['name']}'s Jarvis", self.friends.friends[f["id"]]["since"]) for f in self.friends.all()]

    def forget(self, ids):
        for id in ids:
            self.friends.drop(id)
            with self._lock:
                self._clear(id)

    def forget_all(self):
        self.friends.forget_all()
        with self._lock:
            self.asks, self.came, self.news = [], [], []
            self._save()
        for forget in self.forgotten:
            forget("")

    def start(self):
        self.friends.start()
        threading.Thread(target=self.run, name="friends' questions", daemon=True).start()

    def close(self):
        self._stop.set()
        self.friends.close()


def make_friend_talk(cfg, runner, ask, weekend=lambda: 4, keep: bool = True) -> FriendTalk | None:
    from .friends import make_friends

    friends = make_friends(cfg, keep) if runner else None
    if friends is None:
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return FriendTalk(runner, friends, ask, folder / ".jarvis_friend_asks.json" if keep else None, str(cfg.raw.get("user_name", "sir")), weekend=weekend)
