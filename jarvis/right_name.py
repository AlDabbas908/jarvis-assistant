"""Which Omar, when there are two: he asks once, and then remembers whom you mean.

"Message Omar that I'm late." "Which Omar: Omar Haddad or Omar Khalil?" "Haddad." From then on "Omar" on WhatsApp is Omar Haddad.

- It is kept for that name and that way of sending (WhatsApp, Discord, email), in the workspace on this computer, and is never put in a prompt.
- Nothing is sent on the strength of it: "Shall I send it?" still says the whole name, and is asked even where he may otherwise send without asking.
- He asks again when somebody fits the name who wasn't there the last time, or when the one he remembers doesn't fit it any more.
- Somebody called exactly that comes first, without a question: "Faris" is Faris and not Abu Faris (settled).
- "Just Faris, never Abu Faris, remember that" is kept too, with the corrections, for every way of writing (always_means). What the user said in
  so many words like this comes before a name that fits exactly.
- For an email he still asks, unless they have said so: anyone can write under any name, so he says the addresses.
- "The other Omar" goes to the other one instead, which is asked about afresh, and is whom he remembers from then on.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from pathlib import Path

from .conversation import shown

_ANYONE = ("one", "guy", "person", "contact", "man", "girl", "boy", "woman")
JUST_ASKED = 3600  # seconds the names in "Which Faris: Faris or Abu Faris?" are known to be people's
MOST = 200  # names kept, the ones chosen last

_FIRST = r"(?:(?:no|nope|nah|sorry|wait|oh|actually|not (?:him|her|them|that one|that (?P<not>[\w'-]+))|i (?:meant?|said)|make (?:it|that)|(?:send|write) (?:it |that )?(?:to|for)|it's|its|it is|to|for|and|but)\b[\s,.!-]*)*"
_OTHER = re.compile(rf"{_FIRST}(?:to )?the other (?P<who>one|guy|person|contact|[\w'-]+(?: (?!(?:please|instead|sir|jarvis)\b)[\w'-]+)?)(?: (?:please|instead|sir|jarvis))*", re.I)
_LEAD = re.compile(rf"(?P<lead>{_FIRST})(?P<who>.+?)(?: (?:please|instead|sir|jarvis))*", re.I)
_MEANS = re.compile(r"(?:(?:from now on|remember(?: that)?)[, ]+)?(?:when(?:ever)? i (?:say|tell you)|by) (?P<who>[\w'-]+)(?: on (?P<way>whats ?app|discord))?,? i(?: always)? mean (?P<name>[\w'-]+(?: [\w'-]+){1,3})(?: from now on)?", re.I)
_FORGET = re.compile(r"forget (?:which|who|whom) (?P<who>[\w'-]+) (?:i mean(?:t)?|is|it is)", re.I)


def check_names(names):
    """A contact cannot start another line in contacts.md, reverse the display or close an unkept span."""
    from .actions.pc import ActionError

    if any(re.search(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ue000-\ue003]", n) for n in names):
        raise ActionError("I can't safely read one of those names. Check the contact or give me the number or address.")


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[.!?]+$", "", text.replace("’", "'").strip()).split())


def the_other(who: str) -> str:
    """The name in "the other Omar", or ""."""
    m = re.fullmatch(r"(?:the|my) other (?P<who>.+)", who.strip(), re.I)
    return m["who"].strip() if m and m["who"].strip().lower() not in _ANYONE else ""


def other_said(text: str) -> str | None:
    """What follows "no, the other ...": a name, or "" for "the other one". None if that isn't what is said."""
    m = _OTHER.fullmatch(_plain(text))
    return None if not m else "" if m["who"].lower() in _ANYONE else m["who"]


def taught(text: str) -> tuple[str, str] | None:
    """(Omar, Omar Haddad) in "when I say Omar, I mean Omar Haddad", (Omar, "") in "forget which Omar I mean", or None."""
    t = _plain(text)
    if m := _FORGET.fullmatch(t):
        return m["who"], ""
    m = _MEANS.fullmatch(t)
    return (m["who"], m["name"]) if m and _key(m["who"]) in _key(m["name"]).split() else None


# "Stop asking me which Faris, just always go for Faris." "Whenever I ask you to do something for Faris, always go for Faris, not Abu Faris."
_SWEARING = re.compile(r"\b(?:for (?:fuck|god|christ|heaven)'?s sake|fuck'?s sake|(?:mother)?fuck(?:ing|in)?|fuckin'|bloody|damn(?:ed|it)?|god ?damn(?:ed|it)?|freaking|frigging|bro|bruh|man|dude|mate|jarvis|sir|please|okay|ok)\b", re.I)
_NAME = r"(?P<{}>[^\W\d_][\w'-]*(?: [^\W\d_][\w'-]*){{0,3}}?)"
_FOR_GOOD = r"(?:from now on|from here on(?: out)?|every (?:single )?time|each time|always|for ?ever|in future|in the future|going forward|again|any ?more|ever)"
_GO = r"(?:(?:go|going) (?:for|with|to)|pick|choose|use|take|mean|assume(?: i mean)?|(?:it's|it is|it means|that's|that is|that means)|i (?:always |only |just )*(?:mean|meant|want))"
_NOT = r"(?:and |but )?(?:never(?: ever)?|not|instead of|rather than|(?:and )?(?:i )?(?:don't|do not|never) (?:ever )?(?:pick|choose|use|take|mean|ask about|go (?:for|with|to)))"
_WHETHER = r"(?:which|what|who|whether (?:it's|i mean|i meant))"
_PARTS = tuple(re.compile(p, re.I) for p in (
    rf"(?:(?:and|so|but) )?(?:you (?:have to |need to |should |must )?)?(?:(?:remember|keep|note|learn)(?: (?:that|this|it))?(?: in mind)?|got it|understood|{_FOR_GOOD})(?: {_FOR_GOOD})*",
    rf"(?:(?:and|so|but|just|now) )*(?:stop|quit|don't|do not|never|no more|you don't (?:have|need) to)(?: ever)? ask(?:ing)?(?: me)? {_WHETHER} {_NAME.format('who')}(?: (?:it is|i mean|i meant|is meant|one))?(?: {_FOR_GOOD})*",
    rf"(?:(?:and|so|but|then|because) )*you (?:always |keep |kept |just )*ask(?:ing|ed)?(?: me)? {_WHETHER} {_NAME.format('who')}(?: (?:it is|i mean|i meant))?(?: {_FOR_GOOD})*",
    rf"(?:(?:and|so|but) )*(?:when(?:ever)?|every time(?: that)?|each time|any ?time|if)(?: i|'s| there's)? (?:.{{0,60}} )?(?:for|to|about|with|from|say|mention|name|tell|message|text|call|is) {_NAME.format('who')}",
    rf"(?:(?:and|so|but|just|only|then|always|you) )*{_NAME.format('who')} (?:always |only |just )*(?:means|is|refers to|stands for) (?:always |only |just )*(?:the (?:contact|person|one|chat|guy) (?:called |named )?)?{_NAME.format('is')}(?: {_FOR_GOOD})*",
    rf"{_NOT} {_NAME.format('no')}(?: {_FOR_GOOD})*",
    rf"(?:(?:and|so|but|just|only|then|yes|no|you|should|must|to|{_FOR_GOOD}) )*(?:{_GO} )?(?:(?:just|only|always|plain) )?(?:the (?:contact|person|one|chat|guy) (?:called |named )?)?{_NAME.format('is')}(?: {_FOR_GOOD})*",
))
_NOT_A_NAME = set("""the a an i me my you your it its that this them him her he she they we us one ones what which who when whenever if then so do does did done don't stop ask asking asked never always not no yes
only just remember now on in at of for with to from and or but is are was be mean means time every again anymore more please thing something anything everything someone anyone music song volume app message text send write call tell email play open answer invite""".split())
# "Again" isn't for good, and a bare "never" is so only as nothing is asked for beside it: "message Faris, never Abu Faris" is one message.
_LASTS = re.compile(r"\b(?:from (?:now|here) on|every (?:single )?time|each time|always|for ?ever|in (?:the )?future|going forward|never|remember|whenever|(?:stop|quit|don't|do not|no more|you keep|you always) ask(?:ing)?)\b", re.I)


def always_means(text: str) -> tuple[str, str, tuple[str, ...]] | None:
    """(Faris, Faris, (Abu Faris,)): the name said, whom it always means, and whom never. None if that isn't all that is said, and for good."""
    if shown(text) != text or len(text) > 300 or len(text.split()) > 45 or "?" in text or not _LASTS.search(text):
        return None
    t = " ".join(_SWEARING.sub(" ", text.replace("\u2019", "'")).split())
    # A comma before "not", "never", "always" and so on may be missing in speech.
    t = re.sub(r" (?=(?:and |but )?(?:not|never|instead of|rather than) (?!ask\b|ever\b|mean\b|go\b|pick\b|choose\b|use\b|message\b)[^\W\d_])", ", ", t, flags=re.I)
    got: dict[str, list[str]] = {"who": [], "is": [], "no": []}
    t = re.sub(r" (?=(?:and |but |so |then )?(?:i (?:always |only |just )*mean|you (?:always |keep |just )*ask|(?:just )?always (?:go|pick|choose|use|take)|just (?:go|pick|choose|use|take)|(?:stop|quit|don't|do not|never) ask))", ", ", t, flags=re.I)
    for part in re.split(r"\s*[.,;:!\u2026]+\s*|\s+-+\s+", t):
        part = re.sub(r"^(?:(?:and|so|but|now) )*(?:remember|keep in mind|note) (?:that )?(?=\S+ (?:\S+ )?(?:always |only |just )*(?:means|is) )", "", part.strip(" \"'\u201c\u201d-"), flags=re.I)
        if not part or re.fullmatch(r"yes|yeah|no|nope|and|but|so|then|just|listen|look|again", part, re.I):
            continue
        for rx in _PARTS:
            m = rx.fullmatch(part)
            if m and all(not set(v.lower().split()) & _NOT_A_NAME for v in m.groupdict().values()):
                break
        else:
            return None
        for k, v in m.groupdict().items():
            got[k].append(v)
    unique = lambda k: list({_key(v): v for v in got[k]}.values())
    who, means, never = unique("who"), unique("is"), unique("no")
    if len(who) > 1 or len(means) != 1:
        return None
    is_, words = means[0], set(_key(means[0]).split())
    if not who:  # what the two names share is what is said: "just Faris, never Abu Faris"
        shared = [w for w in _key(is_).split() if never and all(w in _key(n).split() for n in never)]
        if not shared:
            return None
        who = [next(w for w in is_.split() if _key(w) == shared[0])] if len(shared) == 1 else [is_] if len(shared) == len(words) else []
    if not who or not set(_key(who[0]).split()) <= words or any(_key(n) == _key(is_) for n in never):
        return None
    return who[0], is_, tuple(never)


def exactly(who: str, names: list[str]) -> int | None:
    """The one of `names` that is `who` and nothing more, or None. An accent or a sign in it is no other name, a "Mr" is."""
    from .messages import _words

    want = _key(who)
    same = [i for i, n in enumerate(names) if want and _key(n) == want]
    same = same or [i for i, n in enumerate(names) if _words(who) and _words(n) == _words(who) and len(_key(n).split()) == len(want.split())]
    return same[0] if len(same) == 1 else None


def taught_way(text: str) -> str:
    m = _MEANS.fullmatch(_plain(text))
    return m["way"].lower().replace(" ", "") if m and m["way"] else ""


def named_instead(text: str, names: list[str], now: int) -> int | None:
    """Which of `names` "no, Omar Khalil" or "I meant Khalil" gives in place of the one at `now`, or None. Nothing else may be said."""
    if shown(text) != text:
        return None
    m = _LEAD.fullmatch(_plain(text))
    said = set(_key(m["who"]).split()) if m else set()
    fits = [i for i, n in enumerate(names) if said and said <= set(_key(n).split())]
    return fits[0] if len(fits) == 1 and fits[0] != now else None


def _key(name: str) -> str:
    from .messages import _fold

    return _fold(name)


class RightNames:
    """The people a name fits are given as lists of all that tells one of them from the others: names, a number, an address."""

    def __init__(self, path: Path | None = None):
        self.path, self._lock = path, threading.RLock()
        self.rules = lambda: []        # [Faris, Faris, Abu Faris]: what is said, whom it always means and whom never. The corrections keep these (corrections.py)
        self.unrule = lambda who: False  # takes such a one back
        self._heard: tuple[list[str], float] = ([], 0.0)
        self.kept: dict[str, dict] = {}  # "whatsapp omar" -> {"way", "said", "name", "ids", "among"}
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path else {}
            for key, v in saved.items() if isinstance(saved, dict) else ():
                if not isinstance(v, dict) or not all(isinstance(v.get(x), str) for x in ("way", "said", "name")):
                    continue
                if v["way"] not in ("whatsapp", "discord", "email") or key != f"{v['way']} {_key(v['said'])}":
                    continue
                ids, among = v.get("ids"), v.get("among")
                if isinstance(ids, list) and all(isinstance(x, str) for x in ids) and isinstance(among, list) and (
                    among == ["*"] or all(isinstance(p, list) and all(isinstance(x, str) for x in p) for p in among)
                ):
                    self.kept[key] = v
        except (OSError, ValueError):
            pass

    def spoken(self, way: str, name: str) -> str:
        """Use the user's own short name in the diary, never the chosen display name."""
        with self._lock:
            return next((v["said"] for v in self.kept.values() if v["way"] == way and v["name"] == name), name)

    def mail_to(self, to: str) -> str:
        """A draft or diary entry may reach a model. Keep resolved addresses in the mail program."""
        with self._lock:
            for v in self.kept.values():
                if v["way"] == "email" and v["among"] != ["*"]:
                    for part in v["ids"]:
                        if part:
                            to = re.sub(rf"(?<![\w@.-]){re.escape(part)}(?![\w@.-])", lambda _: v["said"], to, flags=re.I)
        return to

    def has(self, way: str, who: str) -> bool:
        with self._lock:
            rule = self.rule(who)
            return _key(rule[0]) != _key(who) if rule else f"{way} {_key(who)}" in self.kept

    def best(self, way: str, who: str, people: list[list[str]]) -> int | None:
        """Which of these is meant by `who`, if the user has said so when he could choose from all of them."""
        with self._lock:
            if self.rule(who):  # for good, whoever else turns up
                return self.told(who, [p[-1] if way == "email" else p[0] for p in people], way == "email") if all(people) else None
            k = self.kept.get(f"{way} {_key(who)}")
            if not k:
                return None
            if k["among"] == ["*"]:  # explicitly taught by full name
                said = set(k["ids"][0].split())
                fits = [i for i, p in enumerate(people) if p and (said <= set(re.findall(r"[\w'-]+", _key(p[-1]))) if way == "email" else k["ids"] == [_key(p[0])])]
                if len(fits) == 1:
                    self.learn(way, who, people, fits[0], k["name"])
            else:
                # Keep each name together with its destination. A matching display name alone
                # must never carry a choice to a new number, username or email address.
                if not Counter(map(tuple, people)) <= Counter(map(tuple, k["among"])):
                    return None
                fits = [i for i, p in enumerate(people) if p == k["ids"]]
            return fits[0] if len(fits) == 1 else None

    def rule(self, who: str) -> tuple[str, list[str]] | None:
        """(whom, whom never) for a name they have said for good whom it means."""
        return next(((p[1], p[2:]) for p in reversed(self.rules()) if _key(p[0]) == _key(who)), None)

    def told(self, who: str, names: list[str], email=False) -> int | None:
        """Which of `names` the user has said that `who` always means. email: anyone can write under any name there, so only the very name counts."""
        if not (rule := self.rule(who)):
            return None
        i, never = exactly(rule[0], names), {_key(n) for n in rule[1]}
        left = [i for i, n in enumerate(names) if _key(n) not in never]  # "Faris H" is left when Abu Faris is never meant
        return i if i is not None or email else left[0] if never and len(left) == 1 < len(names) else None

    def settled(self, way: str, who: str, names: list[str]) -> int | None:
        """Which of `names` is meant with no need to ask: whom they said it means, or else the one called exactly that."""
        if self.rule(who):
            return self.told(who, names)  # never the one called exactly that in its place: he asks
        i = None
        if (k := self.kept.get(f"{way} {_key(who)}")):
            i = exactly(k["name"], names)
        return exactly(who, names) if i is None else i

    def asked(self, question: str):
        """He asks which of several is meant, so those are names of people. Kept in memory only."""
        if m := re.fullmatch(r"(?:.*[.!?,] )?Which [^:?]{1,60}(?: do you mean)?[:,] (?P<names>[^?]+)\?(?: Say.*)?", " ".join(shown(question).split())):
            self._heard = ([re.sub(r", (?:whose number|username|at) .*", "", n) for n in re.split(r", (?!whose|username|at )|;? or ", m["names"])], time.time())

    def someone(self, name: str) -> bool:
        """Whether that is one of those he has just asked about, or part of the name."""
        words = set(_key(name).split())
        return bool(words) and time.time() - self._heard[1] < JUST_ASKED and any(words <= set(_key(n).split()) for n in self._heard[0])

    def answer(self, who: str, means: str) -> str:
        """What to answer his last "Which Faris?" with, now that they have said whom `who` always means."""
        names = [n for n in self._heard[0] if n != "someone else"] if time.time() - self._heard[1] < JUST_ASKED else []
        i = self.told(who, names)
        return means if i is None else names[i]

    def learn(self, way: str, who: str, people: list[list[str]], i: int, name: str):
        if self.rule(who):  # what they said for good isn't changed by one message to somebody else
            return
        with self._lock:
            key = f"{way} {_key(who)}"
            self.kept.pop(key, None)
            self.kept[key] = {"way": way, "said": who, "name": name, "ids": people[i][:], "among": [p[:] for p in people]}
            self._save()

    def mean(self, who: str, name: str, app: str = ""):
        """ "When I say Omar, I mean Omar Haddad": all ways unless they specified one."""
        self.unrule(who)
        with self._lock:
            for way in (app,) if app else ("whatsapp", "discord", "email"):
                self.kept.pop(f"{way} {_key(who)}", None)
                self.kept[f"{way} {_key(who)}"] = {"way": way, "said": who, "name": name, "ids": [_key(name)], "among": ["*"]}
            self._save()

    def forget(self, who: str) -> bool:
        with self._lock:
            gone = [k for k in self.kept if k.split(" ", 1)[1] == _key(who)]
            self.drop(gone)
        return bool(self.unrule(who)) or bool(gone)

    def drop(self, keys):
        with self._lock:
            self.kept = {k: v for k, v in self.kept.items() if k not in set(keys)}
            self._save()

    def _save(self):
        self.kept = dict(list(self.kept.items())[-MOST:])
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps(self.kept, indent=1, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError:
            pass  # still remembered until he's closed
