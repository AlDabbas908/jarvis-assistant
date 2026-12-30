"""What is said to the physics lab: which experiment, and what to change in it ("double the weight", "make it 3 metres long", "on the moon").

Everything that is asked for has to be understood, or nothing is changed and the request is somebody else's. No model is asked.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..request_words import pattern
from .result import Experiment, Impossible, Size
from .units import QUANTITY, heard, plain, said, unit

WORLDS = {"earth": 9.81, "moon": 1.62, "mars": 3.72, "venus": 8.87, "mercury": 3.70, "jupiter": 24.8, "saturn": 10.4, "uranus": 8.87, "neptune": 11.1, "pluto": 0.62}
_ON = re.compile(rf"(?:back )?(?:on|to) (?:the )?(?:surface of (?:the )?)?(?P<w>{'|'.join(WORLDS)})\b")
_NOWHERE = re.compile(r"\b(?:in (?:outer )?space|(?:in |with )?(?:zero|no|0) gravity|without (?:any )?gravity|weightless)\b")
POLITE = re.compile(r"^(?:(?:hey|ok|okay|so|and|now|then|also|please|jarvis|just|alright|right|can you|could you|would you|will you|i want you to|i'd like you to|go ahead and|actually|no,|hmm|perfect|great|nice|good|cool|but|yes|yeah),? )+|(?:,? (?:please|jarvis|sir|thanks|thank you|for me|now|then|instead|again))+$")

_ASK = re.compile(r"(?:(?:show me|simulate|set up|put up|run|try|demonstrate|model|let's (?:see|try|do|have)|let me see|give me|i(?:'d like| want| wanna)(?: to)? (?:see|try|do)|do|start|open|bring up|make|build|animate)(?: me)? ?)?"
                  r"(?:(?:an? |the )?(?:physics )?(?:simulation|experiment|model|animation|demo(?:nstration)?)(?: (?:of|with|on|about|for))? )?(?:(?:what happens|what would happen|how it goes|what it looks like)(?: (?:if|when|with|to))? ?(?:i|you|we)? ?)?")
_IF = re.compile(r"(?:what (?:happens|would happen)|what|show me what happens|simulate what happens)(?: (?:if|when))(?: (?:i|you|we|someone))? ")
_SURELY = re.compile(r"\b(?:simulat\w*|experiment|physics|lab)\b")
_IN_LAB = re.compile(r"(?: |^)(?:in|on|from) (?:the |your |my )?(?:physics )?lab(?:oratory)?\b")
_BEFORE = {"weight", "load", "mass", "force", "long", "short", "thin", "thick", "heavy", "light", "newton", "small", "large", "big", "steep"}

# How much of something is asked for, as "twice as heavy": the comparative that names the same size.
_OF = {"heavy": "heavier", "light": "lighter", "long": "longer", "short": "shorter", "wide": "wider", "narrow": "narrower", "thick": "thicker", "thin": "thinner", "tall": "taller", "high": "higher", "low": "lower", "deep": "deeper", "steep": "steeper", "fast": "faster", "slow": "slower", "hard": "harder", "big": "bigger", "large": "larger",
       "small": "smaller", "stiff": "stiffer", "soft": "softer", "tight": "tighter", "loose": "looser", "hot": "hotter", "cold": "colder", "strong": "stronger", "weak": "weaker", "rough": "rougher", "smooth": "smoother", "far": "further", "close": "closer", "warm": "warmer", "cool": "cooler"}
_TIMES = {"double": 2, "twice": 2, "triple": 3, "treble": 3, "quadruple": 4, "half": 0.5, "halve": 0.5, "halved": 0.5, "doubled": 2, "tripled": 3, "quarter": 0.25, "a quarter": 0.25, "a third": 1 / 3, "a tenth": 0.1, "half again": 1.5}
_K = r"(?P<k>double|twice|triple|treble|quadruple|half|halve|doubled|halved|tripled|quarter|a quarter|a third|a tenth|(?P<kn>\d+(?:\.\d+)?) ?(?:times|x))"
_MUCH = r"(?:(?P<little>a (?:tiny |little )?bit |a little |slightly |a touch )|(?P<lot>much |way |a lot |far |a good deal |loads ))?"
_UP, _DOWN = r"increase|raise|up|boost|turn up|bump up", r"decrease|reduce|lower|cut|drop|turn down|bring down"
_BIG, _LESS = r"bigger|larger|greater|higher|more|stronger|longer|heavier|faster|thicker|stiffer|taller|steeper|wider", r"smaller|less|lower|weaker|shorter|lighter|slower|thinner|softer|narrower|gentler"
_IS = r"(?:(?: (?:is|are|was|were|of|to|at|be|being|should be|set to|equal to|equals|=|by|about|around|exactly|only|just|a|an|the|with))*)"
_Q = f"(?:{QUANTITY.pattern.replace('(?<![' + chr(92) + 'w.])', '')})"
_PAIR = re.compile(r"\b2 (?=(?:identical |equal )?(?:resistors|resistances|balls|blocks|carts|cars|things|masses|objects|lamps|light ?bulbs|magnets))")
_FILL = frozenset("a an the it its it's with and on to at of make made making set let's have having now then but what if were was is are about how for that this there in put give me i you we be been so use using change turn from only just also instead go as try would happens happen want let same one move moved got by which each has goes going add another do keep having like experiment simulation where when they them still say held round around let's "
                  "through wire wired is, into down up off do does i'd i'll please , ? my your".split())


# A figure with no unit is only about the last size when he is told so: "make it 10", "what about 20?", not "at six" or "the second one".
_BARE = re.compile(r"(?:make|set|change|turn|put) (?:it|that|this)(?: to)? -?\d|(?:what|how) about -?\d|(?:let's |now )?try (?:it (?:with|at) )?-?\d|what if it (?:was|were|is) -?\d")
_MADE = "long|wide|high|tall|deep|thick|thin|heavy|fast|steep"


@dataclass
class Change:
    values: dict
    said: list[str] = field(default_factory=list)      # what has changed, where it isn't a size
    changed: list[str] = field(default_factory=list)   # which sizes, in the order they were said
    named: bool = False                                # it was called by its name, so it can hardly be about something else
    same: bool = False                                 # it asks for something that is so already
    left: str = ""                                     # what wasn't understood
    given: list[str] = field(default_factory=list)     # figures that no size was found for


def neat(v: float) -> float:
    return float(f"{v:.3g}")


def _near(size: Size, value: float, now: float | None) -> float:
    now = now or size.value or size.first
    return abs(math.log(abs(value) / abs(now))) if value and now else 9.0


class Reader:
    """Goes through one request and takes out of it what it understands."""

    def __init__(self, exp: Experiment, values: dict, found: dict, last: str = ""):
        self.exp, self.found, self.last = exp, found, last
        self.out = Change(dict(values))
        self.t = ""

    def now(self, size: Size) -> float:
        v = self.out.values[size.key]
        return self.found.get(size.key, size.first) if v is None else v

    def put(self, size: Size, value: float, named: bool = False):
        if size.whole:
            value = float(round(value))
        if not size.lo * (1 - 1e-9) <= value <= size.hi * (1 + 1e-9):
            raise Impossible(f"I can take the {size.name.lower()} from {said(size.kind, size.lo)} to {said(size.kind, size.hi)}, no further.")
        self.out.values[size.key] = value
        self.out.named |= named
        if size.key not in self.out.changed:
            self.out.changed.append(size.key)

    def take(self, m: re.Match):
        """What it says is understood, so it goes. A mark keeps what was on either side of it apart."""
        self.t = f"{self.t[:m.start()]} | {self.t[m.end():]}"

    def each(self, rx: str):
        """Take out every place where `rx` is said, whole words only."""
        while m := re.search(rf"(?<![\w.'-])(?:{rx})(?![\w'-]|\.\d)", self.t):
            self.take(m)
            yield m

    def comparative(self, word: str) -> tuple[Size, int] | None:
        for s in self.exp.sizes:
            for words, way in ((s.more, 1), (s.less, -1)):
                if words and re.fullmatch(words, word):
                    return s, way
        return None

    # ---------- the parts ----------
    def read(self, t: str) -> Change:
        """What `t` changes. Raises Impossible for what can't be, but only if there is nothing else in it: "London is 5,500 km from Dubai" isn't about this."""
        t = re.sub(r"\b(first|1st|second|2nd|other|left|right|this|that|the|which|number|last|next|another) 1\b(?! ?[a-z°%])|\b(first|1st|second|2nd|other|left|right) 1\b", lambda m: f"{m[1] or m[2]} one", t)
        self.bare = bool(_BARE.match(t))
        try:
            return self._read(t)
        except Impossible:
            rest = re.sub(r"\d+(?:[.,]\d+)* ?%?", " ", QUANTITY.sub(" ", self.t))
            for s in self.exp.sizes:
                rest = re.sub(rf"(?<![\w'-])(?:{s.said}|{'|'.join(w for w in (s.more, s.less) if w) or '-'})(?![\w'-])", " ", rest)
            self.out.left = self._over(re.sub(rf"\b(?:{'|'.join(_OF)}|{'|'.join(_OF.values())}|{_UP}|{_DOWN}|{_MADE})\b", " ", rest))
            if self.out.left:
                return self.out
            raise

    def _over(self, t: str) -> str:
        """The words of `t` that mean something, and weren't understood."""
        noun = {w for s in (self.exp.noun, self.exp.title.lower()) for w in s.split()}
        return " ".join(w for w in re.findall(r"[^\s|,]+", t) if w not in _FILL and w not in noun)

    def _read(self, t: str) -> Change:
        self.t = _PAIR.sub("", t)
        v = self.out.values
        gravity = any(s.key == "gravity" for s in self.exp.sizes)
        if gravity and _NOWHERE.search(self.t):
            raise Impossible("With no gravity at all there is nothing to see here: nothing would fall, swing or press on anything.")
        if gravity:
            for m in self.each(_ON.pattern):
                w = m["w"]
                self.put(self.exp.size("gravity"), WORLDS[w], True)
                self.out.changed.remove("gravity")
                self.out.said.append(f"This is {w.capitalize() if w not in ('earth', 'moon') else f'the {w.capitalize()}'} now, where gravity is {WORLDS[w]:g} metres per second squared")
                if v.get("air") == "air" and w != "earth":
                    v["air"] = "none"
                    self.out.said.append("I've taken the air away, as the Earth's is all I know")
        self._places()
        for rx, to, said, _ in self.exp.sets:
            for _m in self.each(rx):
                for k, x in to.items():
                    v[k] = x(v) if callable(x) else x
                self.out.said.append(said)
                self.out.named |= len(to) > 1
        for c in self.exp.choices:
            for key, (_, rx, told) in sorted(c.options.items(), key=lambda o: -len(o[1][1])):
                for _m in self.each(rx):
                    was = v[c.key]
                    v[c.key] = key
                    self.out.same |= was == key
                    if was != key:
                        if c.key in self.exp.follows:
                            self.exp.follows[c.key](v, was)
                        self.out.said.append(told)
        self._by_so_much()
        self._figures()
        if v.get("air") == "air" and not 9.7 <= v.get("gravity", 9.81) <= 10:
            raise Impossible("The Earth's air is the only one I know, so I can only add it with the Earth's gravity.")
        self.out.left = self._over(self.t)
        return self.out

    def _places(self):
        """A weight so far along a beam. The beam's length may be said after it, so it is worked out at the end of the figures."""
        self.place = None
        if not any(s.key == "place" for s in self.exp.sizes):
            return
        for m in self.each(rf"(?:at |to |only )?{_Q} (?:from (?:the )?(?P<side>left|wall|start|right|end|far end|other end|free end|tip|middle|centre|center)(?: (?:end|side|hand side))?|(?P<along>along(?: it| the beam)?))"):
            kind, x = heard(m)
            if kind not in ("length", "percent"):
                self.out.given.append(m[0])
                continue
            self.place = (kind, x, m["side"] or "left")

    def _by_so_much(self):
        names = [(s, rf"(?:the )?{re.escape(s.name.lower())}") for s in sorted(self.exp.sizes, key=lambda s: -len(s.name))] + [(s, s.words) for s in self.exp.sizes]
        q = _Q
        for s, name in names:  # "double the weight", "the weight twice as large", "3 times the length", "increase the angle to 60 degrees", "a longer beam"
            for m in self.each(rf"(?:make |have )?{_K}(?: (?:of|the size of|as much))? (?:the |its |that )?(?:{name})(?: of it)?|(?:make |have )?(?:{name})(?: (?:is|be|was|were|to be))? {_K.replace('?P<k>', '?P<k2>').replace('?P<kn>', '?P<kn2>')}(?: as (?:big|large|much|great|high|long|heavy|fast|strong|thick|steep|{'|'.join(_OF)})| (?:what|as) it (?:is|was)(?: now)?| (?:the size|bigger|larger))?"):
                k, n = m["k"] or m["k2"], m["kn"] or m["kn2"]
                self.put(s, neat(self.now(s) * (float(n) if n else _TIMES[k])) if not s.whole else self.now(s) * (float(n) if n else _TIMES[k]), True)
            for m in self.each(rf"(?:(?P<up>{_UP})|{_DOWN}) (?:{name})(?: (?P<by>by|to) {q})?"):
                way = 1 if m["up"] else -1
                if not m["by"]:
                    self.step(s, way)
                    continue
                kind, x = heard(m)
                self.put(s, self._as(s, kind, x) if m["by"] == "to" else self.now(s) * (1 + way * x) if kind == "percent" else self.now(s) + way * self._as(s, kind, x), True)
            for m in self.each(rf"(?:make |have )?(?:{name})(?: (?:is|be|was|were))? {_MUCH}(?P<w>{_BIG}|{_LESS})(?: by {q})?|(?:an? |some )?{_MUCH.replace('?P<little>', '?P<little2>').replace('?P<lot>', '?P<lot2>')}(?P<w2>{_BIG}|{_LESS}) (?:{name})"):
                way = 1 if re.fullmatch(_BIG, m["w"] or m["w2"]) else -1
                if m["w"] and (m["n"] or m["n2"]):
                    kind, x = heard(m)
                    self.put(s, self.now(s) * (1 + way * x) if kind == "percent" else self.now(s) + way * self._as(s, kind, x), True)
                else:
                    self.step(s, way, "little" if m["little"] or m["little2"] else "lot" if m["lot"] or m["lot2"] else "")
            if s.lo == 0:
                for _m in self.each(rf"(?:no|without(?: any)?|remove|take away|get rid of|switch off|zero) (?:{name})" + ("|(?:perfectly |completely )?(?:frictionless|smooth|icy)" if "friction" in s.name.lower() else "")):
                    self.put(s, 0.0, True)
                for m in self.each(rf"(?:add|with|put in|give it|include|some)(?: (?:some|a bit of|a little))? (?:{name})(?! \|? *(?:of|to|at|by|=)? ?-?\d)") if s.kind in ("ratio", "damping") else ():
                    if not self.now(s):
                        self.put(s, s.first, True)
        for m in self.each(rf"{_K} as (?P<a>{'|'.join(_OF)})|{_K.replace('?P<k>', '?P<k2>').replace('?P<kn>', '?P<kn2>')} (?P<a2>{'|'.join(set(_OF.values()))})"):
            got = self.comparative(_OF.get(m["a"] or "", m["a2"] or ""))
            k, n = m["k"] or m["k2"], m["kn"] or m["kn2"]
            if not got:
                self.t += f" {m[0].replace(' ', '_')}"  # not one of its sizes, so it wasn't understood after all
                break
            by = float(n) if n else _TIMES[k]
            self.put(got[0], neat(self.now(got[0]) * (by if got[1] > 0 else 1 / by)))
        words = sorted({w for s in self.exp.sizes for w in f"{s.more}|{s.less}".split("|") if w}, key=len, reverse=True)
        for m in self.each(rf"(?:by )?(?:{q} )?{_MUCH}(?P<w>{'|'.join(words)})(?: by {q.replace('?P<n>', '?P<m>').replace('?P<u>', '?P<v>').replace('?P<n2>', '?P<m2>')})?") if words else ():
            size, way = self.comparative(m["w"])
            by = heard(m) if m["n"] or m["n2"] else heard({"n2": m["m2"], "n": m["m"], "u": m["v"]}) if m["m"] or m["m2"] else None
            if by:
                self.put(size, self.now(size) * (1 + way * by[1]) if by[0] == "percent" else self.now(size) + way * self._as(size, *by))
            else:
                self.step(size, way, "little" if m["little"] else "lot" if m["lot"] else "")
        for m in self.each(rf"(?P<do>add|take off|take away|remove)(?: (?:another|an extra|more))? {q}(?: more)?"):
            kind, x = heard(m)
            size = self._which(kind, x) if kind != "time" else None
            if size:
                self.put(size, self.now(size) + (1 if m["do"] == "add" else -1) * self._as(size, kind, x))
            else:
                self.out.given.append(m[0])
        for m in self.each(rf"{_K} (?:it|that|this)|(?:it|that) {_K.replace('?P<k>', '?P<k2>').replace('?P<kn>', '?P<kn2>')}|{_K.replace('?P<k>', '?P<k3>').replace('?P<kn>', '?P<kn3>')} (?:that )?again") if self.last else ():
            size, n = self.exp.size(self.last), m["kn"] or m["kn2"] or m["kn3"]
            self.put(size, neat(self.now(size) * (float(n) if n else _TIMES[m["k"] or m["k2"] or m["k3"]])))

    def step(self, size: Size, way: int, much: str = ""):
        now = self.now(size)
        k = 1 + (size.step - 1) * {"little": 0.4, "lot": 3}.get(much, 1)
        if size.key == "place":
            return self.put(size, min(1.0, max(0.0, round(now + way * 0.1, 3))), True)
        if size.whole and size.hi <= 100:
            return self.put(size, now + way, True)
        if not now:
            if way < 0 and size.lo >= 0:
                raise Impossible(f"The {size.name.lower()} is at nothing already.")
            return self.put(size, way * size.first, True)
        new = now * k if (now > 0) == (way > 0) else now / k
        new = float(f"{new:.2g}")
        self.put(size, min(size.hi, max(size.lo, new)) if new != now else now * k, True)

    def _as(self, size: Size, kind: str, x: float) -> float:
        """A figure as said, in this size's own unit. Raises if it is of another kind."""
        if kind == size.kind or {kind, size.kind} == {"length", "small"}:
            return x
        if kind == "force" and size.kind == "mass":
            return x / self.now(self.exp.size("gravity")) if "gravity" in self.out.values else x / 9.81
        if kind == "percent" and size.kind in ("share", "ratio"):
            return x
        if kind == "" and size.kind in ("ratio", "count"):
            return x
        if kind == "":
            return x * unit(size.kind, self.now(size))[1]
        raise Impossible(f"The {size.name.lower()} is measured another way. It is {said(size.kind, self.now(size))} now.")

    def _fits(self, size: Size, kind: str) -> bool:
        return kind == size.kind or {kind, size.kind} == {"length", "small"} or kind == "force" and size.kind == "mass" or kind == "percent" and size.kind in ("share", "ratio")

    def _which(self, kind: str, x: float) -> Size | None:
        """The size a figure is for, when nothing but the figure is said: of those of its kind, the one it is nearest to."""
        fits = [s for s in self.exp.sizes if self._fits(s, kind) and s.key not in self.out.changed]
        fits = [s for s in fits if s.kind == kind] or fits
        return min(fits, key=lambda s: _near(s, x, self.out.values[s.key])) if fits else None

    def _figures(self):
        adjective = {a: got[0] for a, w in _OF.items() if (got := self.comparative(w))}
        for s in self.exp.sizes:
            adjective |= {a: s for a in {"length": ("long",), "thickness": ("thick", "high", "tall", "deep"), "width": ("wide",), "height": ("high", "tall", "up")}.get(s.key, ()) if a not in adjective or s.key == "length"}
        at = 0
        while m := QUANTITY.search(self.t, at):
            kind, x = heard(m)
            front, back = self.t[:m.start()], self.t[m.end():]
            size = named = None
            end, start = 0, len(front)
            for s in self.exp.sizes:  # "the length to 3 metres", and the one that is named nearest
                if (f := re.search(rf"(?<![\w'-])(?:{s.said}){_IS} $", front)) and (self._fits(s, kind) or not kind) and f.start() < start:
                    size, named, start = s, True, f.start()
            if size is None:
                for s in sorted(self.exp.sizes, key=lambda s: -len(s.words)):  # "a 20 kg weight"
                    if (f := re.match(rf" (?:of )?(?:{s.said})(?![\w'-])", back)) and (self._fits(s, kind) or not kind) and f.end() > end:
                        size, named, end = s, True, f.end()
            if size is None and (f := re.match(rf" (?P<a>{'|'.join(adjective) or '-'})(?![\w'-])", back)) and (self._fits(adjective[f["a"]], kind) or not kind):
                size, end = adjective[f["a"]], f.end()
            if size is None and kind and re.search(r"\bfrom(?: (?:about|a height of))? $", front) and "height" in self.out.values:
                size = self.exp.size("height")
            if size is None and kind and (kind != "time" or self.bare):  # "ten minutes" is a timer
                size = self._which(kind, x)
            if size is None and not kind and self.last and self.bare and re.fullmatch(rf"[\s|]*(?:(?:{'|'.join(_FILL - {'?'})}) )*", front.replace(",", "") or " ") and not back.strip(" |"):
                size = self.exp.size(self.last)
            if size is None or size.key in self.out.changed and not named:
                self.out.given.append(m[0].strip())
                self.t = f"{front} | {back}"
                at = len(front) + 3
                continue
            self.put(size, self._as(size, kind, x), bool(named))
            head = front[:start]
            self.t = f"{head} | {back[end:]}"
            at = len(head) + 3
        if self.place:
            kind, x, side = self.place
            L = self.out.values["length"]
            part = x if kind == "percent" else x / L
            part = 1 - part if side in ("right", "end", "far end", "other end", "free end", "tip") else 0.5 + part if side in ("middle", "centre", "center") else part
            if not -1e-9 <= part <= 1 + 1e-9:
                raise Impossible("That is off the end of the beam.")
            self.put(self.exp.size("place"), min(1.0, max(0.0, part)), True)


def wanted(text: str, experiments: list[Experiment], open_: bool = False) -> tuple[Experiment, str, str] | None:
    """(which experiment, what was said about it, what it was called) if `text` asks for one. open_: the lab is what is being talked about."""
    t = plain(text)
    t = POLITE.sub("", POLITE.sub("", t))
    lab = bool(_IN_LAB.search(t) or _SURELY.search(t)) or open_
    t = _IN_LAB.sub(" ", t).strip()
    t = re.sub(r"\b(dropped|threw|launched|fired|kicked|let go of)\b", lambda m: {"dropped": "drop", "threw": "throw", "launched": "launch", "fired": "fire", "kicked": "kick", "let go of": "drop"}[m[1]], t)
    t = re.sub(r"\b(thrown|throw(?:ing)? an? (?:[a-z]+ )?(?:ball|stone|rock)|shot) up(wards)?\b(?! (?:a|the) )", r"\1 straight up", t)
    asked = _IF.match(t) or _ASK.match(t)
    rest = t[asked.end():]
    told = bool(_IN_LAB.search(plain(text)) or _SURELY.search(plain(text)) or asked.end())
    for loose in (False, True) if lab and told else (False,):
        best = None
        for e in experiments:
            for m in pattern(rf"(?<![\w'-])(?:{e.loose if loose else e.names})(?![\w'-])").finditer(rest):
                before = QUANTITY.sub(" ", rest[:m.start()])
                if all(w in _FILL or w in _BEFORE for w in before.split()) and (best is None or (m.start(), -m.end()) < (best[1].start(), -best[1].end())):
                    best = (e, m)
                    break
        if best:
            e, m = best
            if not asked.end() and not re.match(r"(?:throw|drop|kick|launch|fire) ", m[0]) and not QUANTITY.search(t) and not lab:
                return None  # "the pendulum" by itself isn't a request
            return e, f"{rest[:m.start()]} | {m[0]} | {rest[m.end():]}", m[0]
    return None


_DO = {"tighten": "tighter", "loosen": "looser", "slacken": "looser", "lengthen": "longer", "extend": "longer", "shorten": "shorter", "thicken": "thicker", "heat": "hotter", "warm": "hotter", "cool": "colder", "squeeze": "smaller", "compress": "smaller", "expand": "bigger", "widen": "wider"}
_DOES = re.compile(rf"^(?P<do>{'|'.join(_DO)}) (?P<x>it|that|this|the (?:gas|string|beam|plank|spring|block|slope|ball|pendulum|piston))(?: up| down)?(?P<rest> (?:more|again|a (?:little |tiny )?bit|a little|a lot|by .+)|)$")


def changed(text: str) -> str:
    """`text` as the reader takes it, for a change to what is up."""
    t = POLITE.sub("", POLITE.sub("", plain(text)))
    if m := _DOES.match(t):
        rest = m["rest"].strip()
        return f"make it {rest + ' ' if rest.startswith('a ') else ''}{_DO[m['do']]}{f' {rest}' if rest.startswith('by') else ''}"
    return t
