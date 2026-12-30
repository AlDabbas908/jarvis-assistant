"""One Jarvis helping with another person's computer: "help Omar fix his printer", "ask Omar to help fix my Wi-Fi".

Two people are in it, both connected already (friends.py): whoever helps, and whoever's computer it is, the owner.
- The owner's Jarvis does everything on the owner's computer, with his own checks and fixes (repairs.py). The helper's Jarvis can only have the owner
  asked something. It never gets a command, a file, the screen or a password through, as there is no way to send one.
- Every step has the owner's own yes, said on their side: to being helped, to each thing told of the computer, and to each fix, after hearing what it does there.
  "Always allow" doesn't cover any of it. A yes is to that one step, and a no tells the helper nothing.
- What travels is a word from a list of ours (which part, what was found, which fix), never a sentence or a name. What isn't in this copy's own
  lists is let go, and each Jarvis words it himself. So neither side can put words into the other's mouth, or before a model.
- The helper may only pick from fixes the owner's Jarvis offered for what it found just now, and of those only ones marked as fit for a friend to suggest.
- The owner's yes only counts at that computer, not from their phone.
- Either can stop at any time. It is over by itself after LASTS.

Kept in workspace/.jarvis_friend_help.json until then.
"""
from __future__ import annotations

import copy
import json
import re
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from .actions.pc import ActionError
from .actions.runner import confirm_reply, plain
from .actions.yes_no import half_heard
from .alerts import _and
from .friend_talk import _LATER, _NOTHING, _another, _int, _missed, _NOT_WHO, _to_them, parse, people
from .friends import NotSent, clean_name

FRESH = ("worked", "changed")  # after these the same may be suggested again: it is another one, or was never tried
KIND = "pc_help"
LOOKED = timedelta(minutes=1)  # how long a look counts, before a question. After the yes repairs.py looks again
LASTS = timedelta(hours=24)   # from the last thing that happened
MOST_FOUND, MOST_FIXES = 6, 6  # things found in one message, and fixes for each
MOST_OFFERS = 3               # from one friend in a day
MOST_TOLD = 16                # things one friend may have said to the user in a day
MOST_TRIES = 10               # fixes in one go of it
# What a friend may suggest, of what repairs.py marks as fit for it. Not what opens a microphone or a camera that was shut on purpose, as unmuting it or switching the device on would.
FIT = frozenset(("start_printing", "restart_printing", "resume_printer", "clear_queue", "use_printer", "unmute", "turn_up", "move_sound", "restart_sound", "bluetooth_on", "restart_bluetooth", "wifi_on", "enable_network", "restart_network", "flush_names",
                 "restart_device", "find_devices", "extend_screens", "restart_desktop", "restart_app", "open_app", "restart_updates", "set_clock"))
ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth")
HOWS = ("worked", "not", "couldnt", "done", "changed")  # done: it was, but only the person can tell whether that was it. changed: not what it was when they were asked, so nothing was done

# ---------- understanding ----------
_J = r"(?:'s|s'|')? jarvis"
_POLITE = r"(?:(?:please|can you|could you|will you|i want (?:you )?to|i'd like (?:you )?to|let's|let us|we (?:should|need to)|help(?: me)?(?= (?:to )?(?:fix|repair|mend|sort|troubleshoot|check|look))(?: to)?|go and) )*"
_MEND = r"(?:fix|repair|mend|sort out|troubleshoot|diagnose|look at|look into|have a look at|check)"
_FIX = r"(?:fix|repair|mend|sort out|troubleshoot|diagnose)"
_MY = r"(?:my (?:friend|cousin|brother|sister|mate|classmate|buddy),? )?"
_WHO = r"(?P<who>(?!(?:my|your|the|this|that|me|us|you|a|an) ?\b)[\w][\w '-]{0,40}?)"
_BAD = (r"(?:isn'?t|is not|aren'?t|won'?t|doesn'?t|does not|can'?t|cannot|stopped|keeps|has stopped|is (?:broken|slow|stuck|down|dead|frozen|acting up|playing up|not)|'?s (?:broken|slow|stuck|down|dead|frozen|not)|has no|"
        r"has (?:a|some) problems?)(?: [\w']+){0,4}?")
_HELP = [re.compile(p, re.I) for p in (
    rf"{_POLITE}(?:help|give) {_MY}{_WHO}(?:{_J})?(?: a hand)? (?:to )?(?:{_MEND}|with|(?:in )?fixing) (?P<what>.+)",
    rf"{_POLITE}{_FIX} {_MY}{_WHO}(?:'s|s') (?P<what>.+)")]
_BROKEN = re.compile(rf"(?P<who>[\w][\w -]{{0,40}}?)(?:'s|s') (?P<what>[\w][\w' -]{{0,40}}?) {_BAD},? (?:and |so )?(?:{_POLITE})(?:help|fix|{_MEND}) (?:him|her|them|it)(?: (?:fix|with) it)?", re.I)
_ASK = [re.compile(p, re.I) for p in (
    rf"{_POLITE}ask {_MY}{_WHO}(?:{_J})? for (?:some )?(?:help|a hand) (?:with|(?:in )?fixing|to fix) my (?P<what>.+)",
    rf"{_POLITE}(?:ask|get|have|let|allow) {_MY}{_WHO}(?:{_J})? (?:to |if (?:he|she|they) can )?(?:help )?(?:me )?(?:to )?(?:{_MEND}|with|(?:in )?fixing|help with) my (?P<what>.+)",
    rf"(?:can|could) {_WHO}(?:{_J})? help (?:me )?(?:to )?(?:{_MEND}|with|fixing) my (?P<what>.+)")]
_STATE = [re.compile(p, re.I) for p in (
    rf"(?:how(?:'s| is) it going with|how(?:'s| is| are)|what(?:'s| is) (?:happening|going on) with|any news (?:on|about|from)) {_WHO}(?:'s|s') (?P<what>.+)",
    rf"what (?:else )?(?:did|have) (?:you|{_WHO}(?:{_J})?) f(?:i|ou)nd (?:wrong )?(?:on|with|about) (?:his|her|their|{_WHO.replace('who', 'who2')}(?:'s|s')) (?P<what>.+)")]
_ELSE = re.compile(rf"(?:what else (?:can|could|should) {_WHO} (?:try|do)|suggest (?:something|anything) else (?:to|for) {_WHO.replace('who', 'who2')}(?:{_J})?|(?:try|suggest) (?:something|anything) else (?:on|with|for) {_WHO.replace('who', 'who3')}(?:'s|s') (?P<what>.+))", re.I)
_MINE = r"(?:me|it|this|us)?(?: ?(?:with |fix )?(?:my|the|this) .+)?"
_STOP = [re.compile(p, re.I) for p in (
    rf"(?:stop|quit|finish|i'?m done|we'?re done|cancel) helping {_WHO}(?:{_J})?(?: (?:with|fix) .+)?",
    rf"(?:stop|don'?t) (?:letting|let) {_WHO}(?:{_J})? (?:help|fix|touch|near)(?: {_MINE})?",
    rf"(?:stop|don'?t let) {_WHO}(?:{_J})? (?:from )?(?:helping|fixing|touching)(?: {_MINE})?",
    rf"(?:tell|ask) {_WHO}(?:{_J})? to stop (?:helping|fixing)(?: {_MINE})?")]
_TELL_NO = re.compile(r"(?:(?:no|please|just|ok),? )*(?:tell|say) (?:(?:no|no thanks|no thank you)(?: to (?:him|her|them))?|(?:him|her|them)(?: that)?,? (?:no|i don'?t want).*)", re.I)
_NEXT = re.compile(r"(?:(?:no|nah|ok|well|and|maybe),? )*(?:(?:try |do |suggest |how about |what about )?(?:something|anything|the) (?:else|other(?: one)?|next(?: one)?)|what else(?: (?:is there|could (?:he|she|they|we) (?:try|do)))?|(?:the )?next(?: one)?|(?:another|a different) (?:one|fix)|skip (?:it|that))", re.I)
_APP = re.compile(r"(?:(?:stuck|frozen|crashed|broken) )?(?:app|program)s?(?: (?:that|which)(?:'s| is| keeps| won'?t) .+)?", re.I)
_WHOLE = re.compile(r"(?:(?:his|her|their|my|the|old|new|whole|gaming) )*(?:pc|computer|laptop|mac(?: ?book)?|machine|windows)(?: problems?)?", re.I)
_OWN = re.compile(r"^(?:his|her|their|the|an?|some|my) |(?: (?:problem|issue|trouble)s?| (?:for|on|from) (?:him|her|them|me|(?:his|her|their|my) (?:pc|computer|laptop|mac))| up| out| working(?: again)?| (?:on|through) jarvis| together| please)+$", re.I)


def _bare(what: str) -> str:
    """ "his printer problem" -> "printer"."""
    was = None
    while was != what:
        was, what = what, _OWN.sub("", what).strip()
    return what


class Asked:
    """kind: help, ask, state, else, stop. area: "" when it was only "his PC"."""

    def __init__(self, kind: str, who: str, area: str = "", what: str = ""):
        self.kind, self.who, self.area, self.what = kind, who, area, what

    def __repr__(self):
        return f"{self.kind} {self.who} {self.area}".strip()


def understand(text: str, area_of) -> Asked | None:
    """What `text` wants of two people and one computer, or None. area_of(words) -> (the part of a computer they are about, which one), or None."""
    said = " ".join(plain(text.replace("’", "'")).split())
    if not said or len(said.split()) > 25:
        return None

    def who(name) -> str:
        them = people(name or "")
        return them[0] if len(them) == 1 and them[0] and not _NOT_WHO.fullmatch(them[0]) and not re.search(r" (?:for|to|if|with|and)$", them[0], re.I) else ""

    def part(what) -> tuple[str, str] | None:
        what = _bare(what or "")
        return None if not what or len(what.split()) > 5 else ("", "") if _WHOLE.fullmatch(what) else (got if (got := area_of(what)) and got[0] else None)
    for rx in _STOP:
        if (m := rx.fullmatch(said)) and (name := who(m["who"])):
            return Asked("stop", name)
    if m := _ELSE.fullmatch(said):
        if name := who(m["who"] or m["who2"] or m["who3"]):
            return Asked("else", name)
    for kind, forms in (("ask", _ASK), ("state", _STATE), ("help", [_BROKEN, *_HELP])):
        for rx in forms:
            m = rx.fullmatch(said)
            if m and (area := part(m["what"])) is not None and (name := who(m["who"] or m.groupdict().get("who2"))):
                return Asked(kind, name, *area)
    return None


# ---------- what comes from the other side ----------
class Checks:
    """What a computer is looked over and put right with (repairs.py), as this needs it. Everything that may travel is an id from its tables."""

    def __init__(self, repairs):
        from .repairs import AREAS, FINDINGS, FIXES, area_of

        self.repairs, self.areas, self._area_of = repairs, AREAS, area_of
        self.founds = {k: f.says for k, f in FINDINGS.items()}  # "The sound is muted.", with nothing of the computer's own in it
        self.by_hand = {k: f.you for k, f in FINDINGS.items() if f.you}
        self.fixes = {k: f.does for k, f in FIXES.items() if f.friend and k in FIT}  # only what a friend may suggest

    def area_of(self, words: str) -> tuple[str, str] | None:
        """(the part of a computer, which printer or app of the user's own). The second never leaves here."""
        words = _bare(words)
        return ("app", "") if _APP.fullmatch(words) else self._area_of(f"fix my {words}") or None

    def look(self, area: str, what: str = "") -> list:
        """What is wrong here, likeliest first. Changes nothing."""
        return self.repairs.look(area, what)[:MOST_FOUND]

    def find(self, area: str, what: str, found: str, fix: str):
        """That one thing as it is now, or None if it isn't so any more."""
        return next((f for f in self.repairs.look(area, what) if f.id == found and fix in f.fixes), None)


def read_found(given, checks) -> list[list] | None:
    """[[found, [fix, ...]], ...] with only what this copy knows, or None if it isn't that."""
    if not isinstance(given, list) or len(given) > MOST_FOUND:
        return None
    out = []
    for x in given:
        if not (isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], list) and len(x[1]) <= MOST_FIXES and all(isinstance(f, str) for f in x[1])):
            return None
        if x[0] in checks.founds and x[0] not in [o[0] for o in out]:
            out.append([x[0], [f for f in dict.fromkeys(x[1]) if f in checks.fixes]])
    return out


class FriendHelp:
    def __init__(self, talk, checks: Checks, path: Path | None = None, here=lambda: False):
        """talk: the FriendTalk, which has the way to the friends, the questions and the moments to speak up.
        here(): whether what is being answered was said by the user themselves, at this computer."""
        self.talk, self.checks, self.path, self.here = talk, checks, path, here
        # {id, mine (the user helps), who, area, what, state, found, tried, wants, told_of (what the owner let the helper hear), sent (what was suggested
        # since the owner's Jarvis last spoke), refused, tell, told, at, n, m}. One with each friend each way round.
        # state, for the helper: asked, found, suggested. For the owner: offered, asking (the user's own request, not answered yet), open, fixing.
        self.going: list[dict] = []
        self._told: dict[str, list] = {}    # when each friend had something said
        self._offers: dict[str, list] = {}  # and when each offered help, or asked for it
        self._quiet: dict[str, datetime] = {}  # since when the user wants none of it from them
        self._seen: tuple = (None, None, None)  # the last look at what a suggestion is about: (which, when, the finding)
        self._lock = threading.RLock()
        self._load()
        talk.friends.on(KIND, self._came)
        talk.more.append(self.due)
        talk.forgotten.append(self.forget)

    @property
    def runner(self):
        return self.talk.runner

    @property
    def user(self) -> str:
        return self.talk.user

    # ---------- what is kept ----------
    def _load(self):
        try:
            got = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            going = got.get("going", [])
            for s in going:
                datetime.fromisoformat(s["at"]), s["id"], s["mine"], s["who"], s["what"], s["tell"], s["told"], s["n"], s["m"], s["told_of"], s["sent"], s["refused"], s["tried"]
                if s["state"] == "fixing":  # he was closed during it. It isn't tried again by itself
                    s["state"] = "open"
                last = [[None, s["last"][0]]] if s.get("last") else []
                if s["area"] not in self.checks.areas or any(f not in self.checks.founds for f, _ in s["found"]) or any(x not in self.checks.fixes for _, x in [*last, *([s["wants"]] if s["wants"] else [])]):
                    raise KeyError("of another version")
            self._told, self._offers = ({k: [datetime.fromisoformat(x) for x in v] for k, v in got.get(key, {}).items()} for key in ("said", "offers"))
            self._quiet = {k: datetime.fromisoformat(v) for k, v in got.get("quiet", {}).items()}
            self.going = going
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"(helping friends: starting afresh, it couldn't be read: {e.__class__.__name__})")

    def _save(self):
        """Raises OSError if it can't."""
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        times = {key: {k: [x.isoformat() for x in v] for k, v in had.items() if v} for key, had in (("said", self._told), ("offers", self._offers))}
        new.write_text(json.dumps({"going": self.going, **times, "quiet": {k: v.isoformat() for k, v in self._quiet.items()}}, ensure_ascii=False), encoding="utf-8")
        new.replace(self.path)

    def _keep(self):
        try:
            self._save()
        except OSError as e:
            print(f"(helping friends: couldn't write it down: {e.__class__.__name__})")

    def forget(self, id: str = ""):
        """That friend is gone, or everyone."""
        with self._lock:
            self.going = [s for s in self.going if id and s["who"] != id]
            for had in (self._told, self._offers, self._quiet):
                for k in [k for k in had if not id or k == id]:
                    had.pop(k)
            self._keep()

    def _drop(self, s: dict):
        with self._lock:
            self.going = [x for x in self.going if x is not s]
            self._keep()

    def _tidy(self):
        now = self.talk.now()
        with self._lock:
            fresh = [s for s in self.going if now - datetime.fromisoformat(s["at"]) < LASTS and self.talk.friends.get(s["who"])]
            if len(fresh) < len(self.going):
                self.going = fresh
                self._keep()

    def _new(self, id: str, mine: bool, who: str, area: str, state: str, **more) -> dict:
        """In place of any other of this kind with this friend: whatever was asked about that one can't be said yes to any more."""
        s = {"id": id, "mine": mine, "who": who, "area": area, "state": state, "what": "", "found": [], "tried": [], "wants": None, "told_of": [], "sent": [], "refused": [], "tell": "", "told": False, "at": self.talk.now().isoformat(timespec="seconds"), "n": 0, "m": 0, **more}
        with self._lock:
            self.going = [x for x in self.going if (x["mine"], x["who"]) != (mine, who)] + [s]
        return s

    def _with(self, who: str, mine: bool | None = None) -> dict | None:
        self._tidy()
        return next((s for s in reversed(self.going) if s["who"] == who and mine in (None, s["mine"])), None)

    def _on(self, s: dict) -> bool:
        return any(x is s for x in self.going)

    # ---------- saying it ----------
    def _name(self, s: dict) -> str:
        return (self.talk.friends.get(s["who"]) or {"name": "Someone"})["name"]

    def _part(self, area: str, whose: str = "your") -> str:
        """ "your printer", "their sound", "Bluetooth"."""
        part = self.checks.areas[area]
        return f"{whose} {part[4:]}" if part.startswith("the ") else part

    def _is_found(self, found) -> str:
        """ "A document is stuck. The printer is paused."."""
        return " ".join(f"{self.checks.founds[f].rstrip('.')}." for f, _ in found)

    def _options(self, s: dict) -> list[tuple[str, str]]:
        """What can still be suggested, best first."""
        tried = [tuple(t) for t in [*s["tried"], *s["sent"], *s["refused"]]]
        return [(f, x) for f, fixes in s["found"] for x in fixes if (f, x) not in tried] if len(tried) < MOST_TRIES else []

    # ---------- sending ----------
    def _send(self, s: dict, body: dict):
        f = self.talk.friends.get(s["who"])
        if not f or not self._on(s):
            raise ActionError(f"That's over already, {self.user}, so I've sent nothing.")
        with self._lock:
            s["n"] += 1  # which of ours is the later one, as they may arrive in any order
            s["at"] = self.talk.now().isoformat(timespec="seconds")
        try:
            self.talk.friends.send(f, KIND, {**body, "id": s["id"], "n": s["n"]})
        except NotSent as e:
            s["n"] -= 1
            raise ActionError(f"{str(e).rstrip('.')}, {self.user}.") from e

    def _still(self, s: dict, wants=None):
        """Whether what was asked about still is as it was when they heard it. Raises ActionError if not."""
        self._tidy()
        if not self._on(s) or s["wants"] != wants:
            raise ActionError(f"That has moved on since I asked, {self.user}, so I've done nothing.")

    # ---------- what the user says ----------
    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about helping someone with a computer."""
        w = understand(text, self.checks.area_of)
        news = None if w else self._news(text)
        if news:
            return news
        if w is None:
            return None
        f = self.talk.friends.find(w.who)
        if not f:
            if w.kind not in ("help", "ask") or not re.search(r"\b(?:help|ask|let)\b", text, re.I) or w.kind == "help" and not re.search(r"\b(?:his|her|their)\b", text, re.I):
                return None
            self.runner.moved_on()
            name = clean_name(w.who)
            return f"I'm not connected with {name}'s Jarvis, {self.user}, and that's how I'd do it. Say, connect me with {name}'s Jarvis, and I'll make an invitation."
        s = self._with(f["id"])
        if not s and w.kind in ("state", "else"):
            return None
        self.runner.moved_on()
        if not s and w.kind == "stop":
            return f"{f['name']} and I aren't at anyone's computer just now, {self.user}."
        try:
            if w.kind == "stop":
                return self._stop(s)
            if w.kind == "else" and s["mine"] and s["state"] == "suggested":
                return self._put(self._found(s)) if self._options(s) else f"That's everything I know for it, {self.user}, and {f['name']} hasn't answered yet."
            if w.kind in ("state", "else"):
                return self._stands(s)
            return self._which(f, w.kind) if not w.area else self._offer(f, w.area) if w.kind == "help" else self._request(f, w.area, w.what)
        except (ActionError, NotSent) as e:
            return str(e) if isinstance(e, ActionError) else f"{str(e).rstrip('.')}, {self.user}."

    def _news(self, text: str) -> str | None:
        """ "What did Omar's Jarvis say?", when the last thing was about this."""
        if not self.going or not (w := parse(text, self.talk.now())) or w.kind != "news" or len(w.who) != 1:
            return None
        f = self.talk.friends.find(w.who[0])
        s = f and self._with(f["id"])
        if not s or not (s["tell"] or s["wants"] or s["state"] == "offered" or s["found"]) or any(c["from"] == f["id"] and not c["left"] for c in self.talk.came) or \
                any((p := a["people"].get(f["id"])) and p["got"] is not None and not p.get("heard") for a in self.talk.asks):
            return None
        self.runner.moved_on()
        return self._stands(s)

    def _which(self, f: dict, kind: str) -> str:
        """Only "his PC": which part of it."""
        whose = f"{f['name']}'s PC" if kind == "help" else "your PC"

        def answer(heard: str):
            found = self.checks.area_of(plain(heard))
            return found and found[0] and (lambda: self._offer(f, found[0]) if kind == "help" else self._request(f, *found))
        some = [*self.checks.areas.values()]
        return self.talk._question(f"What's wrong with {whose}, {self.user}? I know about {_and(some)}.", None, f"Helping with {whose}. You asked which part of it is wrong.", answer, needs=True)

    # ---------- helping ----------
    def _offer(self, f: dict, area: str) -> str:
        name = f["name"]

        def go() -> str:
            s = self._new(secrets.token_hex(8), True, f["id"], area, "asked")
            try:
                self._send(s, {"do": "offer", "area": area})
            except ActionError:
                self._drop(s)
                raise
            self._keep()
            self.talk._did(f"offered {name} help with {self._part(area, 'their')}")
            return f"Asked, {self.user}. {name} has to say yes to each step at their computer, and I'll tell you what their Jarvis finds."
        return self.talk._question(f"I'd offer {name} your help with {self._part(area, 'their')}. Their Jarvis looks at it if {name} says yes, and you hear what it finds. Shall I?", go,
                                   f"Offering {name} help with {self._part(area, 'their')}.", to=f"{name}'s Jarvis", words=f"help with {self._part(area)}")

    def _found(self, s: dict) -> tuple[str, object]:
        """For the helper: what is wrong there, and the next thing to suggest."""
        name, part = self._name(s), self._part(s["area"], "their")
        last, how = s["last"] if s.get("last") else (None, "")
        lead = ""
        if last:
            lead = f"{name} said yes. Their Jarvis tried this: {self.checks.fixes[last]}. " + {"worked": "It worked. ", "not": "It didn't help. ", "couldnt": "It couldn't be done there. ", "done": f"It was done, but only {name} can tell whether that was it. ", "changed": "But it had changed there meanwhile, so nothing was done. "}[how]
        elif s.get("please"):
            lead = f"{name} asks for your help with {part}. "
        if s.get("cannot"):
            return f"{lead}{name}'s Jarvis can't look into {part} on that computer, {self.user}.", None
        if s.get("strange"):
            lead += "Their Jarvis found something I don't know, so one of us needs the newest version. "
        if not s["found"]:
            return f"{lead}{name}'s Jarvis finds nothing{' else' if last else ''} wrong with {part}, {self.user}." if not s.get("strange") else lead.strip(), None
        said = f"{lead}{'Now' if last else 'There'} it finds this. {self._is_found(s['found'])}"
        if not self._options(s):
            by_hand = " ".join(f"{self.checks.by_hand[f].rstrip('.')}." for f, _ in s["found"] if f in self.checks.by_hand)
            return f"{said} There's nothing{' more' if s['tried'] else ''} I can suggest for it from here, {self.user}." + (f" What {name} can do by hand: {by_hand}" if by_hand else ""), None
        return self._suggesting(s, said, 0)

    def _suggesting(self, s: dict, said: str, at: int) -> tuple[str, object]:
        found, fix = self._options(s)[at]
        name = self._name(s)
        question = f"Shall I suggest it to {name}?"
        about = [f for f, _ in s["found"]]
        which = f" for the {ORDINALS[about.index(found)]} of those" if len(about) > 1 else ""
        return f"{said} {'I could suggest this' if not at else 'Or this'}{which}: {self.checks.fixes[fix]}. {question}".strip(), lambda: self._ask_suggest(s, found, fix, question)

    def _ask_suggest(self, s: dict, found: str, fix: str, question: str) -> str:
        name = self._name(s)

        def go() -> str:
            self._still(s, s["wants"])
            if (found, fix) not in self._options(s):
                raise ActionError(f"That has moved on since I asked, {self.user}, so I've sent nothing.")
            self._send(s, {"do": "fix", "found": found, "fix": fix, "of": s["m"]})
            with self._lock:
                s["state"], s["wants"] = "suggested", [found, fix]
                s["sent"].append([found, fix])
                self._keep()
            self.talk._did(f"suggested to {name}: {self.checks.fixes[fix]}")
            return f"Suggested, {self.user}. It's done only if {name} says yes there, and then I'll tell you how it went."

        def other(at: int) -> str:
            self._still(s, s["wants"])
            left = self._options(s)
            if at >= len(left):
                return f"That's everything I know for it, {self.user}."
            said, ask = self._suggesting(s, "", at)
            ask()
            return said

        def answer(heard: str):
            left, t = self._options(s), plain(heard)
            here = left.index((found, fix)) if (found, fix) in left else 0
            if _missed(heard):
                return lambda: other(here)
            if _NEXT.fullmatch(t):
                return lambda: other(here + 1)
            if half_heard(heard) or confirm_reply(heard, sending=True) == "yes":
                return None
            named = [i for i, (_, x) in enumerate(left) if self._names(t, x)]
            return (lambda: other(named[0])) if len(named) == 1 and named[0] != here else None
        return self.talk._question(question, go, f"Suggesting to {name}'s Jarvis: {self.checks.fixes[fix]}. Nothing has gone yet.", answer,
                                   lambda: f"Then I've suggested nothing. Ask me what else {name} can try when you like.", to=f"{name}'s Jarvis", words=self.checks.fixes[fix])

    def _names(self, heard: str, fix: str) -> bool:
        """Whether they said it by its own words: "restart the print service"."""
        words = lambda t: set(re.findall(r"[a-z]{3,}", t.lower())) - {"the", "and", "its", "again", "his", "her", "their", "just", "try", "suggest", "for", "with", "off"}  # noqa: E731
        want, got = words(self.checks.fixes[fix]), words(heard)
        return len(want & got) >= min(2, len(want)) and len(want & got) * 2 >= len(want)

    # ---------- being helped ----------
    def _request(self, f: dict, area: str, what: str = "") -> str:
        """ "Ask Omar to help fix my printer": looked at here first, so that Omar hears what is wrong with it."""
        self._at_it()

        def look(what: str) -> str:
            found, said = self._look(area, what)
            return f"{said} {self._ask_tell(f, area, found, None, what)}"
        return self._which_app(look) if area == "app" and not what else look(what)

    def _which_app(self, then) -> str:
        """Asked here, as an app's name never goes to the other side. then(name): what to do with it."""
        def answer(heard: str):
            name = re.sub(r"^(?:it'?s |it is |my |the )+", "", plain(heard), flags=re.I)
            if not name or len(name.split()) > 5 or confirm_reply(heard) or half_heard(heard) or _missed(heard) or _LATER.fullmatch(name) or _NOTHING.fullmatch(name) or _another(heard) or heard.strip().endswith("?") or \
                    re.match(r"(?:what|how|when|where|why|who|which|can|could|do|does|is|are|tell|show|play|turn|open|close|set|stop)\b", name, re.I):
                return None

            def look() -> str:
                self._at_it()
                if not self.checks.look("app", name):
                    return f"I know no app called {name} here, {self.user}, so I've left it. Ask me again to try another name."
                return then(name)
            return look
        return self.talk._question(f"Which app is it, {self.user}?", None, "Looking at an app that is in trouble. You asked which.", answer, needs=True)

    def _at_it(self):
        """Only someone at the computer lets anything be looked at, told or done on it."""
        if not self.here():
            raise ActionError(f"I do that only with you at the computer, {self.user}. Ask me again there.")

    def _look(self, area: str, what: str = "", surely: bool = False) -> tuple[list | None, str]:
        """(as it would go, what to say here). None: it can't be looked into on this computer. surely: without what only might help."""
        try:
            got = self.checks.look(area, what)
        except ActionError as e:
            return None, str(e)
        found: list[list] = []
        for f in got:
            fixes = [x for x in f.fixes if x in self.checks.fixes]
            same = next((x for x in found if x[0] == f.id), None)
            if same:  # two devices with the same fault: which, stays here
                same[1] = [*dict.fromkeys([*same[1], *fixes])][:MOST_FIXES]
            elif f.id in self.checks.founds and (f.sure or not surely):
                found.append([f.id, fixes[:MOST_FIXES]])
        said = " ".join(f"{f.words.rstrip('.')}." for f in got if f.words)
        return found, said or f"I find nothing wrong with {self._part(area)}, {self.user}."

    def _would(self, area: str, found: list | None) -> str:
        """All that would go, in words."""
        return f"I can't look into {self._part(area)} here." if found is None else self._is_found(found) if found else f"I find nothing wrong with {self._part(area)}."

    def _ask_tell(self, f: dict, area: str, found: list | None, s: dict | None, what: str = "") -> str:
        """Whether to tell the helper what was found. s: None when the user is the one who asks for help."""
        name, would = f["name"], self._would(area, found)
        question = f"Shall I {'tell' if s else 'ask'} {name}{'' if s else ' for help, and say'} this: {would.rstrip('.')}?"

        def go() -> str:
            self._at_it()
            it = s
            if it:
                self._still(it)
            else:
                it = self._new(secrets.token_hex(8), False, f["id"], area, "asking", what=what)
                self._quiet.pop(f["id"], None)
            try:
                self._send(it, {"do": "found" if s else "please", "area": area, "found": found or [], **({"can": False} if found is None else {})})
            except ActionError:
                if not s:
                    self._drop(it)
                raise
            with self._lock:
                it.update(state="open" if s else "asking", found=found or [], told_of=[f for f, _ in found or []], tell="")
                if found is None:
                    self.going = [x for x in self.going if x is not it]
                self._keep()
            self.talk._did(f"told {name} what is wrong with {self._part(area)}")
            return f"Told {name}'s Jarvis, {self.user}. I'll ask you before I change anything." if found else f"Told {name}'s Jarvis, {self.user}."
        self.talk._question(question, go, f"Telling {name}'s Jarvis what is wrong with this computer. Nothing has gone yet.", self._again(lambda: self._ask_tell(f, area, found, s, what)), lambda: f"Then I've told {name} nothing.", to=f"{name}'s Jarvis", words=would)
        return question

    def _again(self, question, s: dict | None = None):
        """What else than a yes or no may be said to it. question(): asks it once more."""
        def answer(heard: str):
            t = plain(heard)
            if _missed(heard):
                return question
            if s and _TELL_NO.fullmatch(t):
                return lambda: self._say_no(s)
            if s and _LATER.fullmatch(t):
                return lambda: f"All right. Ask me what {self._name(s)}'s Jarvis said when you're ready."
            if s and _NOTHING.fullmatch(t):
                p = self.runner.pending
                return p.refused if p and p.refused else lambda: self._leave(s)
            return None
        return answer

    def _leave(self, s: dict, wants=None) -> str:
        """No: nothing is done, and the other side hears nothing. wants: the suggestion that this is the no to."""
        with self._lock:
            if wants and s["wants"] != wants:  # another has come since, and is still to be asked about
                s["refused"].append(wants)
                self._keep()
                return f"Then I've left that, and told {self._name(s)} nothing."
            if s["wants"]:
                s["refused"].append(s["wants"])  # it can't be asked again
            s["tell"], s["wants"] = "", None
            if s["state"] == "offered":
                self.going = [x for x in self.going if x is not s]
            self._keep()
        name = self._name(s)
        return f"Then I've done nothing, and told {name} nothing." + ("" if not self._on(s) else f" To end it, say, stop letting {name} help.")

    def _say_no(self, s: dict) -> str:
        self._send(s, {"do": "no"})
        name = self._name(s)
        self._leave(s)
        return f"I've told {name}'s Jarvis no, {self.user}, and done nothing."

    def _offered(self, s: dict) -> tuple[str, object]:
        """For the owner: a friend would like to help."""
        name, part = self._name(s), self._part(s["area"])
        question = "Shall I look into it?"
        text = f"{name} offers to help with {part}, {self.user}. I'd look myself, without changing anything, and ask you before {name} hears what I find. {question}"

        def ask():
            def go() -> str:
                self._at_it()
                self._still(s)

                def look(what: str) -> str:
                    found, said = self._look(s["area"], what)
                    self._still(s)  # looking takes a while
                    with self._lock:
                        s["what"] = what
                    return f"{said} {self._ask_tell(self.talk.friends.get(s['who']), s['area'], found, s)}"
                return self._which_app(look) if s["area"] == "app" else look("")
            self.talk._question(question, go, f"{name} offered help with the user's {part}. Looking at it first.", self._again(lambda: self._put(self._offered(s)), s), lambda: self._leave(s))
        return text, ask

    @staticmethod
    def _put(asked: tuple[str, object]) -> str:
        text, ask = asked
        if ask:
            ask()
        return text

    def _suggested(self, s: dict) -> tuple[str, object]:
        """For the owner: a friend suggests one fix."""
        name, wants, now = self._name(s), s["wants"], self.talk.now()
        if not wants:
            return f"{name} hasn't suggested anything new, {self.user}.", None
        found, fix = wants
        which, when, it = self._seen
        if which != (s["id"], *wants) or now - when > LOOKED:  # it waits for a good moment to be said, and that is looked for every two seconds
            try:
                it = self.checks.find(s["area"], s["what"], found, fix)
            except ActionError:
                it = None
            self._seen = (s["id"], *wants), now, it
        if it is None:
            return f"{name} suggested something for {self._part(s['area'])}, {self.user}, but I don't find that wrong any more, so I've left it.", None
        # His own question, with what is lost by it and the names of things here. A yes to it also tells the friend.
        question = f"{self.checks.repairs.question(it, fix).rstrip('?')}, and tell {name} how it went and what of it is still wrong?"
        return f"{name} suggests something for {self._part(s['area'])}, {self.user}. {it.words.rstrip('.')}. {question}", lambda: self.talk._question(
            question, lambda: self._do(s, wants, it), f"{name} suggested a fix for this computer: {self.checks.fixes[fix]}. Nothing has been done yet.", self._again(lambda: self._put(self._suggested(s)), s), lambda: self._leave(s, wants))

    def _do(self, s: dict, wants: list, it) -> str:
        """The one fix they've just said yes to. it: the finding as it was when they were asked."""
        self._at_it()
        self._still(s, wants)
        found, fix = wants
        name = self._name(s)
        with self._lock:  # written down first: it isn't done twice, whatever happens during it
            s["wants"], s["tell"], s["state"], s["at"] = None, "", "fixing", self.talk.now().isoformat(timespec="seconds")
            s["tried"].append([found, fix])
            self._keep()
        try:
            out = self.checks.repairs.run(it, fix)
            how, said = "changed" if out.changed else "done" if out.going else out.result if out.result in HOWS else "couldnt", out.words
            self.checks.repairs.note(self.runner.deeds, out)
        except ActionError as e:
            how, said = "couldnt", str(e)
        except Exception as e:  # it mustn't leave this half done
            print(f"(helping friends: {fix}: {e.__class__.__name__}: {e})")
            how, said = "couldnt", failures.caught(e)
        if how == "worked" and not it.sure:
            how = "done"
        left, _ = self._look(s["area"], s["what"], surely=how in ("worked", "done"))
        left, said = left or [], f"{said.rstrip('.')}."
        if not self._on(s):  # stopped meanwhile
            return said
        known = [x for x in left if x[0] in s["told_of"]]  # what is new isn't told unasked
        with self._lock:
            s["found"], s["state"] = known, "open"
            if how in FRESH:
                s["tried"].remove([found, fix])
        try:
            self._send(s, {"do": "went", "found": known, "fix": fix, "how": how, "of": found})
        except ActionError as e:
            self._keep()
            return f"{said} But {name} hasn't heard: {e}"
        self._keep()
        still = f" I still find this. {self._is_found(known)}" if known else ""
        said = f"{said}{still} I've told {name}'s Jarvis."
        if len(known) < len(left):
            return f"{said} There's something new too. {self._ask_tell(self.talk.friends.get(s['who']), s['area'], left, s)}"
        if not known and how in ("worked", "done"):
            self._drop(s)
        return said

    # ---------- how it stands, and stopping ----------
    def _stands(self, s: dict) -> str:
        name, part = self._name(s), self._part(s["area"], "their" if s["mine"] else "your")
        if not s["mine"]:
            self._at_it()
        with self._lock:
            s["tell"], s["told"] = "", True
            self._keep()
        if not s["mine"]:
            if s["state"] == "offered":
                return self._put(self._offered(s))
            if s["wants"]:
                text, ask = self._suggested(s)
                if ask:
                    ask()
                else:
                    self._gone(s, s["wants"])
                return text
            return f"{name} knows what I found on {part}, {self.user}, and hasn't suggested anything new."
        if s["state"] == "asked":
            return f"{name} hasn't let their Jarvis look at {part} yet, {self.user}."
        if s["state"] == "suggested":
            return f"I've suggested this to {name}: {self.checks.fixes[s['wants'][1]]}. There's no answer yet, {self.user}."
        return self._put(self._found(s))

    def _stop(self, s: dict) -> str:
        """Over here at once, whether or not the other side can be told."""
        name = self._name(s)
        try:
            self._send(s, {"do": "end"})
            told = f" I've told {name}'s Jarvis."
        except ActionError:
            told = ""
        if not s["mine"]:
            self._quiet[s["who"]] = self.talk.now()
        self._drop(s)
        return f"That's over, {self.user}." + told + ("" if s["mine"] else f" I won't bring up another offer of theirs for a day, unless you ask {name} for help.")

    # ---------- what comes ----------
    def _came(self, friend: dict, body: dict):
        """From the letterbox: only put down. Raises OSError if that fails, and it comes again."""
        id, do, n, who = body.get("id"), body.get("do"), _int(body.get("n"), 1, 1_000_000), friend["id"]
        if not isinstance(id, str) or not re.fullmatch(r"[0-9a-f]{16}", id) or not isinstance(do, str) or not n:
            return
        self._tidy()
        with self._lock:
            before, was, offers = list(self.going), copy.deepcopy(self.going), copy.deepcopy(self._offers)
            s = next((s for s in self.going if s["id"] == id and s["who"] == who), None)
            if s and n <= s["m"]:  # an earlier one that comes after a later one
                return
            if do in ("offer", "please"):
                s = None if s else self._begins(friend, id, do, body)
            elif s:
                s = (self._from_owner if s["mine"] else self._from_helper)(s, do, body)
            if not s:
                return
            s["m"], s["told"] = n, False
            if s["mine"]:  # the owner's side only stays open for what the owner does
                s["at"] = self.talk.now().isoformat(timespec="seconds")
            try:
                self._save()
            except OSError:
                self.going, self._offers = before, offers
                for x, old in zip(before, was):  # the same ones, as a question that waits may be about one
                    x.clear()
                    x.update(old)
                raise

    def _begins(self, friend: dict, id: str, do: str, body: dict) -> dict | None:
        now, area = self.talk.now(), body.get("area")
        begun = self._offers[friend["id"]] = [t for t in self._offers.get(friend["id"], []) if now - t < timedelta(days=1)]
        if not isinstance(area, str) or area not in self.checks.areas or len(begun) >= MOST_OFFERS:
            return None
        if do == "offer":
            if (since := self._quiet.get(friend["id"])) and now - since < LASTS:
                return None
            begun.append(now)
            return self._new(id, False, friend["id"], area, "offered", tell="offer")
        found = read_found(body.get("found"), self.checks)
        if found is None:
            return None
        begun.append(now)
        return self._new(id, True, friend["id"], area, "found", tell="found", found=found, please=True, **self._not_all(body, found))

    @staticmethod
    def _not_all(body: dict, found: list) -> dict:
        return {"cannot": body.get("can") is False, "strange": len(found) < len(body["found"])}

    def _from_owner(self, s: dict, do: str, body: dict) -> dict | None:
        """What comes to whoever helps."""
        if do in ("found", "went"):
            found = read_found(body.get("found"), self.checks)
            if found is None or do == "found" and s["state"] not in ("asked", "found"):
                return None
            if do == "went":
                fix, how, of = body.get("fix"), body.get("how"), body.get("of")
                if [of, fix] not in s["sent"] or how not in HOWS:
                    return None
                s["last"] = [fix, how]
                if how not in FRESH:
                    s["tried"].append([of, fix])
            s.update(state="found", found=found, wants=None, sent=[], tell="found", **self._not_all(body, found))
        elif do == "no":
            s["refused"] += s["sent"]
            s.update(state="found" if s["found"] else "asked", wants=None, sent=[], tell="no")
        elif do == "end":
            s.update(tell="end", wants=None)
        else:
            return None
        return s

    def _from_helper(self, s: dict, do: str, body: dict) -> dict | None:
        """What comes to whoever's computer it is. The most that this can do is to have them asked about one fix that was offered for what was found."""
        if do == "end":
            s.update(tell="end", wants=None)
            return s
        pair = [body.get("found"), body.get("fix")]
        if do != "fix" or s["state"] not in ("open", "asking") or not all(isinstance(x, str) for x in pair) or pair == s["wants"] or tuple(pair) not in self._options(s) or body.get("of") != s["n"]:
            return None
        s.update(state="open", wants=pair, tell="fix")
        return s

    # ---------- by himself ----------
    def _may_tell(self, who: str, spend: bool = False) -> bool:
        now = self.talk.now()
        with self._lock:
            told = self._told[who] = [t for t in self._told.get(who, []) if now - t < timedelta(days=1)]
            if spend:
                told.append(now)
            return len(told) < MOST_TOLD

    def due(self) -> tuple | None:
        """As FriendTalk.due: the next thing to tell the user about it."""
        self._tidy()
        for s in list(self.going):
            if not s["tell"] or s["told"] or not self._may_tell(s["who"]):
                continue
            tell, wants = s["tell"], s["wants"]
            text, ask = self._bring_up(s)
            return text, ask, lambda s=s, over=ask is None: self._heard(s, tell, wants, over)
        return None

    def _gone(self, s: dict, wants):
        """What was suggested doesn't fit any more, and they know."""
        with self._lock:
            if s["wants"] == wants:
                s["wants"], s["tell"] = None, ""
            self._keep()

    def _bring_up(self, s: dict) -> tuple[str, object]:
        name, part = self._name(s), self._part(s["area"], "their" if s["mine"] else "your")
        if s["tell"] == "end":
            return (f"{name} doesn't need more help with {part}, {self.user}." if s["mine"] else f"{name} has stopped helping with {part}, {self.user}."), None
        if s["tell"] == "no":
            return f"{name} says no to that, {self.user}. Nothing was done on their computer.", None
        if s["mine"]:
            return self._found(s)
        return self._offered(s) if s["tell"] == "offer" else self._suggested(s)

    def _heard(self, s: dict, tell: str, wants, over: bool):
        self._may_tell(s["who"], True)
        with self._lock:
            if s["tell"] == tell and (s["mine"] or s["wants"] in (wants, None)):  # not something newer, which came while this was being said
                s["tell"], s["told"] = "", True
                if tell == "end":
                    self.going = [x for x in self.going if x is not s]
            self._keep()
        if over and tell == "fix":
            self._gone(s, wants)


def make_friend_help(talk, repairs, here=lambda: False) -> FriendHelp | None:
    """None without a way to friends or without repairs, as when either is switched off."""
    return FriendHelp(talk, Checks(repairs), talk.path and talk.path.with_name(".jarvis_friend_help.json"), here) if talk and repairs else None
