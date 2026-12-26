"""“Who's on my Wi-Fi?”, “number 3 is Omar's phone”, and a word when something new joins.

- Only the user's own home network. He asks once for each network whether it is that, and does nothing on it before a yes from the user, at this
  computer. One that can't be a home (everyone signs in with a name, no password, as big as a school's) he leaves alone whatever is said.
- He looks (wifi_look.py) and nothing else: no device is opened, tried out, slowed down or put off. Asked for that, he says where it is done.
- What a device says of itself is a stranger's words, so it is only ever told as a name, and nothing is done because of it.
- No model is asked, and nothing leaves the home. Which devices there are, and the names the user gives, are kept in workspace/.jarvis_wifi.json.
- Phones nap, so one counts as there for a quarter of an hour after it last answered. What he says of who is there never claims more than that.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import corrections
from .actions.pc import ActionError
from .actions.runner import plain
from .conversation import unkept
from .wifi_look import BIG, LARGEST, UNSURE, Net, Seen, make_look
from .wifi_names import anyones, clean, private

_KEY = "wifi-devices"
WHY = "something new on the home Wi-Fi"
HERE = timedelta(minutes=15)       # since it last answered
FRESH = timedelta(minutes=6)       # a look this recent answers a question
NEW = timedelta(days=7)
FORGET = timedelta(days=90)        # one with no name that hasn't been back. Phones change the address they made up
SHOWN = 900.0                      # seconds in which "number 3" is that of the list he showed
SETTLE = 120.0                     # after he starts
MOST = 500                         # devices kept
_CHIPS = {"Espressif", "Intel", "Tuya"}   # they made what is inside, which says nothing to the user

# ---------- what is asked ----------
_NET = r"(?:(?:my|the|our|this|your) )?(?:home |house )?(?:wi-?fi(?: network)?|wi fi(?: network)?|wireless(?: network)?|home network|network|router)"
_NOW = r"(?: (?:right now|now|at the moment|currently|at home|today))?"
_THINGS = r"(?:devices?|things?|gadgets?|phones?|computers?|people|machines?|stuff)"
_ON = r"(?:connected (?:to|on)|logged (?:in|on) to|hooked up to|signed in to|on|using|sharing|joined to)"
_LIST = re.compile(rf"(?:who|what)(?: else| all)?(?:'s| is| are|'re)?(?: all)?(?: currently| actually)? {_ON} {_NET}{_NOW}|(?:which|what|how many)(?: other)? {_THINGS}(?: are| is| do i have| have i got)?(?: there)?(?: currently)? {_ON} {_NET}{_NOW}|"
                   rf"(?:show|list|see|give me|name)(?: me)?(?: a list of)?(?: all)?(?: of)?(?: the| my)? ?(?:{_THINGS}|everything|everyone|everybody|who(?:'s| is)|what(?:'s| is))(?: that(?:'s| is| are))? {_ON} {_NET}{_NOW}|"
                   rf"(?:show me |list )(?:my |the )?(?:wi-?fi|wi fi|network) devices|(?:check |see )?who(?:'s| is) (?:{_ON} {_NET}|using (?:my|our) internet){_NOW}|whose {_THINGS} (?:are|is) {_ON} {_NET}{_NOW}", re.I)
_SCAN = re.compile(rf"(?:scan|search|look (?:round|around)|have a look (?:round|around)) {_NET}(?: again)?(?: for (?:(?:new |unknown |strange |other )?{_THINGS}|strangers|intruders))?|check {_NET} for (?:(?:new|unknown|strange|other) {_THINGS}|strangers|intruders)", re.I)
_FRESH = re.compile(rf"(?:is there |are there |do i have |has )?(?:anything|anyone|any|something|someone)(?: (?:new|else))?(?: {_THINGS})? (?:new )?(?:{_ON}|(?:just |recently )?joined) {_NET}(?: (?:lately|recently|today|this week))?|"
                    rf"what(?:'s| is) new on {_NET}|(?:did|has) (?:anything|anyone|something|someone)(?: new)? (?:join|joined|got on|get on) {_NET}|(?:who|what)(?: has|'s)?(?: just| recently)? joined {_NET}", re.I)
_STRANGERS = re.compile(rf"(?:is|are) (?:there )?(?:anyone|anybody|someone|somebody|any (?:strangers?|neighbou?rs?)|a (?:stranger|neighbou?r)|(?:my|the|our) neighbou?rs?)(?: else)?(?: (?:stealing|leeching(?: off)?|stealing from|secretly {_ON}|{_ON}))? {_NET}{_NOW}|"
                        rf"(?:(?:any|are there any|do i have any) (?:strangers|strange {_THINGS}|unknown {_THINGS}|{_THINGS} i don't know)) {_ON} {_NET}{_NOW}|(?:who|which {_THINGS}) (?:on|{_ON}) {_NET} (?:do i not know|don't i know|haven't i named)", re.I)
_IS_ON = re.compile(rf"(?:is|are) (?P<x>.+?) (?:{_ON}) {_NET}{_NOW}", re.I)
_PUT_OFF = re.compile(rf"(?:kick|throw|boot|get|take|remove|block|ban|disconnect|drop|cut) (?P<x>.+?) (?:off|from|out of) (?:of )?{_NET}", re.I)
_PEOPLE = re.compile(r"(?:him|her|them|it|that|everyone|everybody|(?:the |my |our )?(?:strangers?|neighbou?rs?|brother|sister)|number \d+|the \w+ one)", re.I)
_HOME = re.compile(r"(?:yes,? )?(?:this|it|that)(?: network| wi-?fi| wi fi)?(?:'s| is) (?P<no>not )?(?:my|our) (?:own )?(?:home|house)(?: (?:network|wi-?fi|wi fi)|'s (?:network|wi-?fi|wi fi))|this (?P<no2>isn't|is not) (?:my|our) (?:home|house) (?:network|wi-?fi|wi fi)|"
                   r"(?:i'm|i am) on (?P<no3>not )?(?:my|our) home (?:network|wi-?fi|wi fi)", re.I)
_SOMEONE = rf"(?:something|anything|someone|anyone|somebody|anybody|a|any|new)(?: new| strange| unknown)?(?: {_THINGS})?(?: new)?"
_TELL = re.compile(rf"(?:always )?(?:tell|warn|alert|notify|let) me(?: know)? (?:when(?:ever)?|if|about) (?:{_SOMEONE} (?:joins|connects to|gets on(?:to)?|goes on|is on|logs (?:in ?to|on to)|uses) {_NET}|new {_THINGS} (?:on|joining) {_NET})", re.I)
_HUSH = re.compile(rf"(?:stop|quit|don't|do not|no more|never) (?:telling|warning|alerting|notifying|tell|warn|alert|notify|alerts?|warnings?)(?: me)? (?:when(?:ever)?|if|about)(?: that)? (?:{_SOMEONE} (?:joins|joining|connects to|gets on|is on|uses) {_NET}|(?:the )?(?:new )?{_THINGS} (?:on|joining) {_NET})", re.I)
_NTHS = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)} | {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split(), 1)} | {"last": -1}
_WHICH = rf"(?:(?:the )?(?:number|no|device|device number|line) (?P<n>\d{{1,3}}|{'|'.join(w for w in _NTHS)})|the (?P<nth>{'|'.join(w for w in _NTHS)}|\d{{1,2}}(?:st|nd|rd|th))(?: (?:one|device))?)"
_NUMBER = re.compile(rf"(?:and |so |oh |ok |okay )*{_WHICH}(?:'s| is| must be)(?: called)? (?P<x>.+)", re.I)
_CALL = re.compile(rf"(?:call|name|label) {_WHICH} (?P<x>.+)", re.I)
_RENAME = re.compile(rf"(?:rename|relabel) (?:{_WHICH}|(?P<was>.+?)) (?:to|as) (?P<x>.+)", re.I)
_THAT = re.compile(r"(?:(?:oh|ah|yes|yeah|no|ok|okay|don't worry|relax|it's fine|that's fine),? )*(?:that's|that is|it's|it is|that must be|that'll be|it must be|call it|name it) (?P<x>.+)", re.I)
_KNOWN = re.compile(r"(?:just )?(?:me|mine|ours|one of (?:mine|ours)|fine|ok|okay|all right|alright|expected|nothing|no problem|(?:a|my|our) (?:guest|visitor|friend)|guests|visitors)", re.I)
_STRANGE = re.compile(r"(?:(?:no|hmm),? )?(?:(?:that's|it's|that is|it is) (?:not (?:mine|ours|one of (?:mine|ours))|a stranger)|i (?:don't|do not) (?:know|recogni[sz]e)(?: (?:it|that|what that is|whose (?:it|that) is|that one))?|that isn't (?:mine|ours)|no idea(?: (?:what|whose) (?:it|that) is)?|not mine)", re.I)
_NOUN = (r"(?:(?:i|smart ?|cell ?|tele)?phones?|iphone|ipad|tablet|laptop|computer|pc|mac|macbook(?: (?:air|pro))?|imac|tv|telly|television|chromecast|fire ?stick|apple tv|roku|printer|scanner|console|ps ?[345]|playstation(?: \d)?|xbox|nintendo|switch|steam deck|"
         r"watch|camera|doorbell|speaker|soundbar|homepod|echo|alexa|sonos|bulb|light|lamp|plug|vacuum|hoover|fridge|freezer|oven|washing machine|washer|dryer|dishwasher|air con(?:ditioner|ditioning)?|ac|heater|thermostat|router|extender|repeater|"
         r"kindle|headset|quest|server|nas|raspberry pi|thing|device|gadget|box|galaxy|pixel)")
_A_THING = re.compile(rf"(?!what|who|that|it\b|the (?:only|same|last) )(?:.+ )?{_NOUN}(?: (?:upstairs|downstairs|in the [\w ]+|\d+))?|(?!what's|who's|that's|it's|let's|here's|there's)[\w-]+(?: \w+)?'s", re.I)
_NOT_ONE = re.compile(r"(?:it|that|this|they|them|he|she|him|her|you|me|i|we|us|everyone|everything|anyone|anybody|anything|someone|somebody|there|jarvis|yourself|(?:my|the|this) (?:pc|computer|mac|laptop)|(?:my|the) (?:internet|wi-?fi)|(?:who|what|which|any|something|anything|more|new|other)\b.*)", re.I)


@dataclass(frozen=True)
class Ask:
    do: str        # list, scan, new, strangers, on, put_off, home, not_home, tell, hush
    x: str = ""


def _tidy(text: str) -> str:
    text = " ".join(re.sub(r"[^\w' &+/-]+", " ", plain(text).replace("’", "'")).split()).strip(" '-")
    return re.sub(r"^(?:(?:hey|please|jarvis|so|and|(?:can|could|would|will) you|do you know|tell me(?! (?:when|if|about))|i want to (?:know|see)) )+|(?: (?:please|jarvis|sir|for me))+$", "", text, flags=re.I)


def understand(text: str) -> Ask | None:
    t = _tidy(text)
    if not t or len(t.split()) > 20:
        return None
    if m := _HOME.fullmatch(t):
        return Ask("not_home" if m["no"] or m["no2"] or m["no3"] else "home")
    for do, asked in (("hush", _HUSH), ("tell", _TELL), ("scan", _SCAN), ("strangers", _STRANGERS), ("new", _FRESH), ("list", _LIST)):
        if asked.fullmatch(t):
            return Ask(do)
    if (m := _PUT_OFF.fullmatch(t)) and (_A_THING.fullmatch(re.sub(r"^(?:that|this) ", "", m["x"], flags=re.I)) or _PEOPLE.fullmatch(m["x"])) and not re.fullmatch(r"(?:this|my) (?:pc|computer|mac|laptop|macbook)", m["x"], re.I):
        return Ask("put_off", m["x"])
    if (m := _IS_ON.fullmatch(t)) and not _NOT_ONE.fullmatch(m["x"]):
        return Ask("on", m["x"])
    return None


def _nth(m) -> int:
    said = (m["n"] or m["nth"] or "").casefold()
    return _NTHS.get(said) or int(re.sub(r"\D", "", said) or 0)


def _name(said: str) -> str:
    """What the user calls it, as he says it: "my TV" is "your TV"."""
    said = re.sub(r"^(?:just|probably|actually|only|called) ", "", said.strip(), flags=re.I)
    said = re.sub(r"^(?:my|our) (?:new |own )?", "your ", said, flags=re.I)
    said = re.sub(r"^(?:a|an) (?:new )?", "the ", said, flags=re.I)
    return said if 2 <= len(said) <= 40 and len(said.split()) <= 6 else ""


# ---------- words ----------
def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def _count(n: int, noun: str = "device") -> str:
    words = "no one two three four five six seven eight nine ten".split()
    return f"{words[n] if n < len(words) else n} {noun}{'s' * (n != 1)}"


def _up(s: str) -> str:
    return s[:1].upper() + s[1:]


def _a(noun: str) -> str:
    said_as_a_vowel = re.match(r"[aeio]|x|hp\b|lg\b|htc\b|msi\b", noun, re.I)
    return f"an {noun}" if said_as_a_vowel else f"a {noun}"


def what(d: dict) -> str:
    """What it is, as far as that can be told: "a printer made by HP", "something made by Apple"."""
    maker = "" if d.get("maker") in _CHIPS else d.get("maker") or ""
    if kind := d.get("kind"):
        return _a(kind) + (f" made by {maker}" if maker and re.match(r"[a-z]|TV", kind) else "")
    return f"something made by {maker}" if maker else ""


def told(d: dict) -> str:
    """The same, to be said. What a device calls itself is a stranger's words, so no model is to read them later as part of the talk."""
    return d["name"] or (unkept(called(d)) if called(d) else "")


def called(d: dict) -> str:
    """How he names it, or "" when there is nothing to know it by."""
    return d.get("name") or ("" if anyones(d.get("heard") or "") else d.get("heard") or "")


class WifiDevices:
    def __init__(self, brain, look, path: Path | None = None, user: str = "sir", now=datetime.now, clock=time.monotonic):
        self.brain, self.look, self.path, self.user, self.now, self.clock = brain, look, path, user, now, clock
        self.ready = None                         # says something slow that has finished, set by main
        self.say = None                           # says something by himself: (text, short), set by main
        self.free = lambda: False                 # whether he may just now, the same
        self.hold = lambda: False                 # a game is on, so he doesn't even look
        self.turn = lambda key, due: "now"        # else it may be for the user's other computer to say (shared.py)
        self.mark = lambda keys: None
        self._guard, self._one = threading.RLock(), threading.Lock()
        self._stop = threading.Event()
        self.kept = self._load()
        self._looked: dict[str, datetime] = {}    # when each network was last looked round
        self._numbers: list[str] = []             # the list as he showed it
        self._shown_at = -SHOWN
        self._said, self._about = "", []          # what he last said, and which devices it was about
        self._dropped: set[str] = set()           # deleted by the user: no news when they turn up again

    # ---------- what is remembered ----------
    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            homes = {str(k): {"home": bool(v["home"]), "name": str(v.get("name", "")), "at": str(v.get("at", ""))} for k, v in d["homes"].items()}
            devices = {}
            for mac, v in d["devices"].items():
                datetime.fromisoformat(v["first"]), datetime.fromisoformat(v["last"])
                devices[str(mac)] = {**{k: str(v.get(k, "")) for k in ("name", "heard", "kind", "maker", "ip", "home", "first", "last")}, "told": bool(v.get("told", True)), "base": bool(v.get("base", False))}
            return {"homes": homes, "devices": devices}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            if self.path:
                print(f"[wifi] what I knew of the network couldn't be read: {e.__class__.__name__}")
        return {"homes": {}, "devices": {}}

    def _save(self):
        if not self.path:
            return
        try:
            with self._guard:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".tmp")
                new.write_text(json.dumps(self.kept, ensure_ascii=False), encoding="utf-8")
                os.replace(new, self.path)
        except OSError as e:
            print(f"[wifi] {e.__class__.__name__}")

    def rows(self) -> list[tuple[str, str, str]]:
        """(id, text, first seen) for the page of what he keeps (known.py)."""
        with self._guard:
            nets = [(f"net {id}", f"The network {h['name'] or 'this computer was on'}, which you said is {'' if h['home'] else 'not '}your home", h["at"]) for id, h in self.kept["homes"].items()]
            return nets + [(mac, ", ".join(x for x in (called(d), what(d)) if x) or "A device I can't place", d["first"]) for mac, d in self.kept["devices"].items()]

    def forget(self, ids=None):
        with self._guard:
            gone = {id for id, _, _ in self.rows()} if ids is None else set(ids)
            for id in gone:
                if id.startswith("net "):
                    self.kept["homes"].pop(id[4:], None)
                    self._looked.pop(id[4:], None)
                elif self.kept["devices"].pop(id, None):
                    self._dropped.add(id)
            self._numbers, self._about, self._said = [], [], ""
            if ids is None and self.path and self.path.exists():
                self.path.unlink()
            elif ids is not None:
                self._save()

    def undo(self, how: dict):
        with self._guard:
            d = self.kept["devices"].get(how["mac"])
            if not d or d["name"] != how["now"]:
                raise ActionError("That device has another name by now, so I've left it.")
            d["name"] = how["was"]
            self._save()

    # ---------- looking ----------
    def _net(self) -> Net | None:
        try:
            return self.look.network() if self.look else None
        except Exception as e:
            print(f"[wifi] {e.__class__.__name__}: {e}")
            return None

    def _home(self, net: Net | None) -> bool:
        return bool(net and net.prefix >= LARGEST and self.kept["homes"].get(net.id, {}).get("home"))

    def _look(self, net: Net):
        """One look round, and what it found written down."""
        asked = self.now()
        with self._one:
            if self._looked.get(net.id, datetime.min) > asked:
                return  # he was just looking, and that has the answer
            devices = self.kept["devices"]
            seen = self.look.devices(net, named=lambda mac: bool(devices.get(mac, {}).get("name") or devices.get(mac, {}).get("heard")))
            with self._guard:
                if not self._home(net):
                    return  # the user has said meanwhile that it isn't
                self._take_in(net, seen)
        self._save()

    def _take_in(self, net: Net, seen: list[Seen]):
        devices, now, macs = self.kept["devices"], self.now(), {s.mac for s in seen}
        first = not any(d["home"] == net.id for d in devices.values())
        for s in seen:
            d = devices.get(s.mac)
            if not d:
                d = self._moved(s, macs, net) or {"name": "", "heard": "", "kind": "", "maker": s.maker, "ip": "", "home": net.id, "first": now.isoformat(), "last": "", "told": first or s.mac in self._dropped, "base": first}
                devices[s.mac] = d
            heard = clean(s.name)
            if heard and (s.sure or not d["heard"]):
                d["heard"] = heard
            d["kind"] = s.kind or d["kind"]
            d.update(last=now.isoformat(), ip=s.ip, home=net.id)
        old = (now - FORGET).isoformat()
        for mac in [m for m, d in devices.items() if not d["name"] and d["last"] < old]:
            del devices[mac]
        for mac in sorted((m for m in devices if m not in macs), key=lambda m: (bool(devices[m]["name"]), devices[m]["last"]))[:max(0, len(devices) - MOST)]:
            del devices[mac]
        self._looked[net.id] = now

    def _moved(self, s: Seen, here: set[str], net: Net) -> dict | None:
        """A phone that has made up a new address for itself, known by a name that is surely its own. Else it would be news every other week."""
        if not private(s.mac) or not s.sure or not s.name or anyones(s.name):
            return None
        same = [m for m, d in self.kept["devices"].items() if private(m) and m not in here and d["home"] == net.id and d["kind"] == s.kind and d["heard"].casefold() == clean(s.name).casefold()]
        return self.kept["devices"].pop(same[0]) if len(same) == 1 else None

    def _here(self, net: Net) -> list[tuple[str, dict]]:
        """What is on it now: named ones first, then those known by their own name."""
        since = (self.now() - HERE).isoformat()
        with self._guard:
            found = [(m, dict(d)) for m, d in self.kept["devices"].items() if d["home"] == net.id and d["last"] >= since]
        return sorted(found, key=lambda x: (not x[1]["name"], not called(x[1]), not what(x[1]), (called(x[1]) or what(x[1])).casefold()))

    # ---------- what is asked ----------
    def _last(self) -> str:
        return self.brain.history.last() if self.brain.history else ""

    def _himself(self) -> bool:
        """Whether these are the user's own words, said at this computer: only they can say which network is their home."""
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or b.actions.last_moment.source == "computer")

    def _far(self) -> bool:
        far = self.brain.away_speaker
        return bool(far) and not getattr(far, "computer", False)

    def _just_told(self) -> bool:
        return bool(self._about and self._said and self._last().endswith(self._said))

    def answers(self, text: str) -> bool:
        """Whether `text`, heard straight after he spoke of something new, is about that."""
        t = _tidy(text)
        return bool(self._just_told() and (_STRANGE.fullmatch(t) or (m := _THAT.fullmatch(t)) and (_KNOWN.fullmatch(m["x"]) or _A_THING.fullmatch(m["x"]))))

    def handle(self, text: str) -> str | None:
        b = self.brain
        if b.quizzing() or b.noting():
            return None
        if b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        said = self._naming(text)
        if said is None:
            ask = understand(text)
            if not ask:
                return None
            if ask.do == "on" and not self._find(ask.x) and not re.search(r"wi-?fi|wi fi|network", text, re.I):
                return None
            b.actions.moved_on() if not self._mail_waits() else None
            said = self._answer(ask)
        return said

    def _mail_waits(self) -> bool:
        p = self.brain.actions.pending
        return bool(self.brain.actions.awaiting() and p.sending)

    def _answer(self, ask: Ask) -> str:
        if ask.do in ("tell", "hush"):
            return self._tell(ask.do == "tell")
        if self.look is None:
            return f"I can only look round a Wi-Fi from Windows or a Mac, {self.user}."
        net = self._net()
        if net is None:
            return f"I can't see a home network from here, {self.user}. This computer has to be on your Wi-Fi, or on its router by cable."
        if ask.do == "not_home":
            return self._not_home(net) if self._himself() else "I only take that from you at the computer."
        if net.prefix < LARGEST:
            return self._refuse(BIG)
        known = self.kept["homes"].get(net.id)
        if ask.do == "home":
            return "It's your home network already as far as I'm concerned." if known and known["home"] else self._may_be_home(net, said=True)
        if known and not known["home"]:
            return f"You told me this isn't your home network, {self.user}, so I leave it alone. If it is, say “this is my home network”."
        if not known:
            return self._may_be_home(net, ask)
        if ask.do == "put_off":
            return self._put_off(net, ask.x)
        return self._after_a_look(net, lambda: self._told(net, ask), force=ask.do == "scan")

    # ---------- whose network it is ----------
    def _refuse(self, why: str) -> str:
        return f"I only look round your own home network, {self.user}, and this can't be one. {why}."

    def _may_be_home(self, net: Net, ask: Ask = Ask("list"), said: bool = False) -> str:
        """said: they have just said that it is, so there is nothing to ask."""
        if not self._himself():
            return "I only look round your own home network, and I don't know yet whether this is it. Ask me at the computer, and I'll ask you."
        name, why = self.look.about(net)
        if why and why != UNSURE:
            return self._refuse(why)
        name = clean(name)
        if said and not why:
            return self._is_home(net, name, ask)
        if self._mail_waits():
            return "Your message is still waiting to be sent, so settle that first and then ask me again."
        unsure = " I can't tell how this one is protected, so only say yes if it's really yours." if why else ""
        question = f"I only look round your own home network.{unsure} Is {f'“{name}”' if name else 'the one this computer is on'} your home network, {self.user}?"
        self.brain.actions._ask(question, lambda: self._is_home(net, name, ask), about=_KEY, themselves=True)
        self.brain.actions.pending.refused = lambda: self._not_home(net, name)
        self.brain.actions.pending.adjust = lambda text: None if self._himself() else "I only take that from you at the computer."
        return question

    def _is_home(self, net: Net, name: str, ask: Ask) -> str:
        if not self._himself():
            return "I only take that from you at the computer."
        now = self._net()
        if not now or now.id != net.id:
            return "This computer has changed to another network since, so ask me again."
        with self._guard:
            self.kept["homes"][net.id] = {"home": True, "name": name, "at": self.now().isoformat()}
        self._save()
        if ask.do == "put_off":
            ask = Ask("list")
        more = " From now on I'll tell you when something new joins. In the first days that may be a thing of yours that was off just now." if self.telling else ""
        return self._after_a_look(net, lambda: self._told(net, ask) + more, force=True)

    def _not_home(self, net: Net, name: str = "") -> str:
        with self._guard:
            self.kept["homes"][net.id] = {"home": False, "name": name or self.kept["homes"].get(net.id, {}).get("name", ""), "at": self.now().isoformat()}
            for mac in [m for m, d in self.kept["devices"].items() if d["home"] == net.id and not d["name"]]:
                del self.kept["devices"][mac]  # they are other people's
        self._save()
        return "Then I'll leave it alone. If that changes, say “this is my home network”."

    # ---------- telling ----------
    def _after_a_look(self, net: Net, tell, force: bool = False) -> str:
        """What tell() gives, at once if he has just looked, else when he has."""
        at = self._looked.get(net.id)
        if not force and at and timedelta(0) <= self.now() - at < FRESH:
            return self._remembering(tell())

        def job() -> str:
            try:
                self._look(net)
                return self._remembering(tell())
            except Exception as e:
                print(f"[wifi] {e.__class__.__name__}: {e}")
                return "Something went wrong while I was looking round your Wi-Fi. Ask me again in a minute."
        if self.brain.away_speaker or self.brain.on_schedule or not self.ready:
            return job()

        def later():
            said = job()  # the slow part, before he takes the floor
            if not self._stop.is_set():
                self.ready(lambda: said)
        threading.Thread(target=later, name="wifi", daemon=True).start()
        return "One moment, I'm looking round your Wi-Fi."

    def _remembering(self, said: str) -> str:
        self._said = said
        return said

    def _told(self, net: Net, ask: Ask) -> str:
        here = self._here(net)
        self._about = []
        if ask.do == "on":
            return self._is_it_on(here, ask.x)
        if ask.do == "new":
            return self._whats_new(net, here)
        if not here:
            hint = " If that can't be right, look in System Settings, Privacy and Security, Local Network: Terminal has to be allowed there." if self.look.__class__.__name__ == "MacLook" else " Some routers keep devices from seeing each other, and then I can't either."
            return f"Apart from this computer and the router, I see nothing on your Wi-Fi, {self.user}.{hint}"
        self._card(net, here)
        names, blank = [told(d) for _, d in here if called(d)], [(n, d) for n, (_, d) in enumerate(here, 1) if not called(d)]
        nameless = [(n, d) for n, (_, d) in enumerate(here, 1) if not d["name"]]
        if len(here) == 1:
            self._about = [here[0][0]]
        if ask.do == "strangers":
            return self._strangers(here, nameless)
        most = 8 if self._far() else 5
        list_ = names[:most] + ([_count(len(names) - most, "other") + " I know by name"] if len(names) > most else [])
        kinds = list(dict.fromkeys(what(d) for _, d in blank if what(d)))[:2]
        if blank:
            list_.append(f"{_count(len(blank))} with no name{f', such as {_and(kinds)}' if kinds else ''}")
        said = f"{_up(_count(len(here)))} on your Wi-Fi, {self.user}, besides this computer and the router: {_and(list_)}."
        if nameless and not self._far():
            said += f" The list is on your screen. Tell me “number {nameless[-1][0]} is Mum's phone” and I'll know it from then on."
        return said

    def _strangers(self, here, nameless) -> str:
        if not nameless:
            return f"No, {self.user}. All {_count(len(here))} on it are ones you've named." if len(here) > 1 else f"No, {self.user}. There's only {here[0][1]['name']}, which you've named."
        some = [f"number {n}, {told(d) or what(d) or 'which I cannot place'}" for n, d in nameless[:3]]
        more = f", and {_count(len(nameless) - 3, 'other')}" if len(nameless) > 3 else ""
        return (f"I can't tell a stranger's device from one of yours, {self.user}, only which ones you haven't named: {'; '.join(some)}{more}. "
                "If one of them isn't yours, a new Wi-Fi password puts everything off until it's given the new one.")

    def _is_it_on(self, here, x: str) -> str:
        found = self._find(x)
        if not found:
            return f"I don't know a device called {_name(x) or 'that'}, {self.user}. Ask me who's on your Wi-Fi, and tell me which one it is."
        if len(found) > 1:
            return f"Which one do you mean: {_and([told(self.kept['devices'][m]) for m in found[:4]])}?"
        name = told(self.kept["devices"][found[0]])
        return f"Yes, {name} is on your Wi-Fi." if found[0] in {m for m, _ in here} else f"I don't see {name} on it just now, {self.user}. It may be off, away, or asleep."

    def _whats_new(self, net: Net, here) -> str:
        since = (self.now() - NEW).isoformat()
        with self._guard:
            new = sorted(((m, dict(d)) for m, d in self.kept["devices"].items() if d["home"] == net.id and not d["base"] and d["first"] >= since), key=lambda x: x[1]["first"], reverse=True)
            for m, _ in new:
                self.kept["devices"][m]["told"] = True
        self._save()
        if not new:
            began = self.kept["homes"][net.id]["at"]
            return f"Nothing new, {self.user}, {'since I began to look' if began >= since else 'this past week'}."
        self._about = [new[0][0]] if len(new) == 1 else []
        self._card(net, new, title="New on your Wi-Fi")
        told = [f"{self._as_news(d)}, {self._when(d['first'])}" for _, d in new[:3]]
        more = f"; and {_count(len(new) - 3, 'other')}" if len(new) > 3 else ""
        return f"{_up(_count(len(new), 'new device'))} this past week: {'; '.join(told)}{more}."

    def _card(self, net: Net, listed, title: str = "On your Wi-Fi"):
        self._numbers, self._shown_at = [m for m, _ in listed], self.clock()
        stage = self.brain.stage
        if not stage or self._far():
            return
        cell = lambda s: re.sub(r"[|`\n*_#<>\[\]]", " ", s) or "-"
        rows = [["", "Device", "What it is", "First seen", "Address"], ["---"] * 5]
        rows += [[str(n), cell(called(d) or d["heard"] or "No name yet"), cell(_up(what(d) or ("A phone or computer that hides its maker" if private(m) else ""))), cell(_up(self._when(d["first"]))), d["ip"]] for n, (m, d) in enumerate(listed, 1)]
        text = "\n".join("| " + " | ".join(r) + " |" for r in rows)
        text += "\n\n“Number 3 is Mum's phone” gives one a name. I only look, so nothing here is opened or changed. The router is at " + net.router + "."
        stage.put_up(title=title, text=unkept(text), private=True, key=_KEY)

    def _when(self, at: str) -> str:
        then, now = datetime.fromisoformat(at), self.now()
        days = (now.date() - then.date()).days
        clock = f"{then:%I:%M %p}".lstrip("0")
        return f"today at {clock}" if days <= 0 else f"yesterday at {clock}" if days == 1 else f"{then:%A}" if days < 7 else f"{then.day} {then:%B}" + (f" {then.year}" if then.year != now.year else "")

    @staticmethod
    def _as_news(d: dict) -> str:
        """For something they may never have heard of: what it is, and that the name is only what it says."""
        if d["name"]:
            return d["name"]
        is_ = what(d)
        if d["heard"]:
            return f"{is_ or 'something'} that calls itself {unkept(d['heard'])}"
        return is_ or "a device that doesn't say what it is, as phones often don't"

    # ---------- names ----------
    def _find(self, said: str) -> list[str]:
        q = re.sub(r"^(?:your|the|a|an) ", "", _name(said).casefold())
        if not q:
            return []
        with self._guard:
            by = {m: re.sub(r"^(?:your|the) ", "", called(d).casefold()) for m, d in self.kept["devices"].items() if called(d)}
        plain_ = lambda s: re.sub(r"[^\w ]", "", s).strip()
        if not plain_(q):
            return []
        return [m for m, n in by.items() if plain_(n) == plain_(q)] or [m for m, n in by.items() if re.search(rf"\b{re.escape(plain_(q))}\b", plain_(n))]

    def _naming(self, text: str) -> str | None:
        t = _tidy(text)
        if len(t.split()) > 14 or not self._numbers and not self._about and not t.casefold().startswith(("rename", "relabel")):
            return None
        shown = self.clock() - self._shown_at < SHOWN and bool(self._numbers)
        if self._just_told():
            if _STRANGE.fullmatch(t):
                return self._not_theirs()
            m = _THAT.fullmatch(t)
            if m and _KNOWN.fullmatch(m["x"]):
                return f"Good. I won't mention {'it' if len(self._about) == 1 else 'them'} again."
            if m and _A_THING.fullmatch(m["x"]) and len(self._about) == 1:
                return self._give(self._about[0], m["x"])
        m = _NUMBER.fullmatch(t) or _CALL.fullmatch(t) or _RENAME.fullmatch(t)
        if not m:
            return None
        if m["n"] or m["nth"]:
            if not shown or not _A_THING.fullmatch(m["x"]):
                return None
            n = _nth(m)
            if not -1 <= n <= len(self._numbers) or n == 0:
                return f"The list only goes up to {len(self._numbers)}, {self.user}."
            return self._give(self._numbers[n - 1 if n > 0 else -1], m["x"])
        found = self._find(m["was"])
        return self._give(found[0], m["x"]) if len(found) == 1 else None  # a file, more likely

    def _give(self, mac: str, said: str) -> str | None:
        name = _name(said)
        if self.brain.on_schedule:
            return "I only take names for your devices from you."
        with self._guard:
            d = self.kept["devices"].get(mac)
            if not d:
                return "I no longer have that one on my list. Ask me who's on your Wi-Fi again."
            if not name:
                return "That's a long name. Give me a short one, such as “Mum's phone”."
            was = d["name"]
            other = next((x for m, x in self.kept["devices"].items() if m != mac and x["name"].casefold() == name.casefold()), None)
            if other:
                return f"You already have one called {name}, {self.user}. Give this one another name."
            d["name"], d["told"] = name, True
        self._save()
        self.brain.deeds.did(f"gave a device on your Wi-Fi the name {name}", {"do": "wifi_name", "mac": mac, "was": was, "now": name}, back="That device has the name it had before." if was else "That device has no name again.")
        return self._remembering(f"Got it. That one is {name}.")

    def _not_theirs(self) -> str:
        net = self._net()
        where = f" You can do that on the router's own page, at {net.router}." if net else ""
        return f"Then change the Wi-Fi password, {self.user}. Everything drops off, and only what you give the new one gets back on.{where} It could also be a gadget you've forgotten, so go by the list first."

    def _put_off(self, net: Net, x: str) -> str:
        return f"I only look, {self.user}. I don't put devices off. The router does that: its page is at {net.router}, and many have a list of devices with a block button. A new Wi-Fi password puts everything off at once."

    # ---------- speaking up ----------
    @property
    def _settings(self) -> dict:
        return self.brain.cfg.raw.get("wifi_devices") or {}

    @property
    def telling(self) -> bool:
        return bool(self._settings.get("tell", True))

    def _tell(self, on: bool) -> str:
        if self.brain.on_schedule:
            return "I only change that when you ask me yourself."
        if self.brain.settings:
            got = self.brain.settings.change("wifi_devices.tell", on)
            if not got.get("ok"):
                return got.get("why") or "That couldn't be saved."
        if not on:
            return "All right. I won't bring up new devices on your Wi-Fi, and I'll only look when you ask."
        at_home = any(h["home"] for h in self.kept["homes"].values())
        return "I'll tell you when something new joins your Wi-Fi." + ("" if at_home else " Ask me “who's on my Wi-Fi?” first, so that I know which one is yours.")

    def _quiet(self) -> bool:
        from .headsup import _clock

        c, t = self.brain.cfg.raw.get("headsup") or {}, self.now().time()
        a, b = _clock(c.get("quiet_from", "23:00")), _clock(c.get("quiet_until", "07:00"))
        return a <= t or t < b if a > b else a <= t < b

    def _key(self, mac: str) -> str:
        import hashlib

        return "wifi " + hashlib.sha256(mac.encode()).hexdigest()[:16]

    def speak_up(self):
        """Of what has joined since, once, and all in one go."""
        if not self.telling or not self.say or self._quiet() or not self.free() or corrections.quiet("wifi"):
            return
        with self._guard:
            new = [(m, dict(d)) for m, d in self.kept["devices"].items() if not d["told"] and self.kept["homes"].get(d["home"], {}).get("home")]
        turns = {m: self.turn(self._key(m), datetime.fromisoformat(d["first"])) for m, d in new}
        if "wait" in turns.values():
            return
        with self._guard:
            for m, d in new:
                if m in self.kept["devices"]:
                    self.kept["devices"][m]["told"] = True  # before he says it: a crash mustn't have him say it for ever
        self._save()
        new = [(m, d) for m, d in new if turns[m] == "now"]
        if not new:
            return
        self.mark([self._key(m) for m, _ in new])
        ago = self.now() - datetime.fromisoformat(max(d["first"] for _, d in new))
        if len(new) == 1:
            when = f" {self._when(new[0][1]['first'])}" if ago > timedelta(minutes=20) else ""
            text = f"Something new joined your Wi-Fi{when}, {self.user}: {self._as_news(new[0][1])}. If you know it, tell me whose it is."
        else:
            text = f"{_up(_count(len(new), 'new device'))} joined your Wi-Fi, {self.user}: {_and([self._as_news(d) for _, d in new[:3]] + ([_count(len(new) - 3, 'other')] if len(new) > 3 else []))}. Ask me what's new on your Wi-Fi to see them."
        self._said, self._about = text, [m for m, _ in new]
        self.say(text, f"Something new joined your Wi-Fi, {self.user}." if len(new) == 1 else f"{_up(_count(len(new), 'new device'))} joined your Wi-Fi, {self.user}.")

    def step(self):
        """One look by himself: only when he is to tell, and only on a network the user said is home."""
        from .version_fs import saving_power

        if not self.telling or corrections.quiet("wifi") or not any(h["home"] for h in self.kept["homes"].values()) or self.hold() or saving_power():
            return
        net = self._net()
        if self._home(net):
            self._look(net)
        self.speak_up()

    def run(self):
        if self.look:
            threading.Thread(target=self._loop, name="wifi", daemon=True).start()

    def _loop(self):
        wait = SETTLE
        while not self._stop.wait(wait):
            try:
                wait = 60 * min(120.0, max(2.0, float(self._settings.get("every_minutes", 5))))
            except (TypeError, ValueError):
                wait = 300.0
            try:
                self.step()
            except Exception as e:
                print(f"[wifi] {e.__class__.__name__}: {e}")

    def close(self):
        self._stop.set()


def make_wifi_devices(cfg, brain, native: bool = True) -> WifiDevices | None:
    if not brain.actions or not (cfg.raw.get("wifi_devices") or {}).get("enabled", True):
        return None
    path = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_wifi.json"
    return WifiDevices(brain, make_look(brain.actions.pc) if native else None, path if native else None, user=cfg.raw.get("user_name", "sir"))
