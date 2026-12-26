"""The physics lab: "show me a beam with a weight on it", then "now double the weight", "make it wood", "what if it were on the moon?".

It moves on his own display, with real figures and graphs. Python works all of it out from known formulas (statics.py, motion.py, others.py), at once
and with no model, so a figure on the screen is never a guess. words.py reads what is said, result.py holds what is drawn, and the page plays it
(hud/static/lab.js). Every model leaves something out, and he says what.
"""
from __future__ import annotations

import re
import time

from .motion import CRASH, DROP, ORBIT, PENDULUM, SPRING, THROW, along
from .others import CIRCUIT, DECAY, GAS, LENS, STRING
from .result import Experiment, Figure, Impossible, Result
from .statics import BEAM, SLOPE
from .units import plain, said, shown, unit
from .words import Reader, changed, wanted

KEY = "lab"
EXPERIMENTS = [BEAM, SLOPE, THROW, DROP, PENDULUM, SPRING, CRASH, ORBIT, STRING, LENS, CIRCUIT, DECAY, GAS]
BY_KEY = {e.key: e for e in EXPERIMENTS}
ABOUT_IT = 900      # seconds "make it longer" is about the experiment
VERSIONS = 40

_IT = r"(?:it|that|this|(?:the|this|that) (?:experiment|simulation|run|animation|whole thing|{noun}))"
_LIST = re.compile(r"(?:open(?: up)?|show me|start|go to|let's go to|take me to|bring up) (?:the |your |my )?(?:physics|science) lab(?:oratory)?|(?:the )?physics lab|(?:what|which) (?:physics )?(?:experiments|simulations) (?:can you (?:do|show me|run)|do you have|have you got|are there)|what can you (?:do|show me|simulate) in (?:the|your) (?:physics )?lab|(?:show me|list) (?:the |your |all the )?(?:physics )?(?:experiments|simulations)")
_AGAIN = r"(?:play|run|show me|show|do) {it}(?: once)?(?: again| once more| over)|(?:once more|replay(?: {it})?|(?:run|play) again|from the (?:start|beginning|top))"
_SLOW = r"(?:(?:show me |play |run )?(?:{it} )?(?:again )?in slow motion|slow motion|slow {it} down|(?:play|run) {it} slower|slower motion)"
_NORMAL = r"(?:(?:back to |at )?(?:normal|full|real|the normal) speed|(?:show me |play |run )?(?:{it} )?in real time|no slow motion|speed {it} (?:back )?up(?: again)?)"
_PAUSE = r"(?:(?:pause|freeze|hold) {it}(?: there)?|stop {it} there|freeze)"
_PLAY = r"(?:(?:un ?pause|resume|unfreeze|continue) {it}|let {it} (?:go on|run|carry on)|(?:carry|go) on|play {it}|unfreeze)"
_BACK = re.compile(r"(?:(?:go|change|put|take)(?: (?:it|that|this))? back(?: (?:one|a) step)?(?: to (?:how|what|the way) (?:it|that) was(?: before)?| to the (?:last|previous|old|earlier) one)?|undo (?:it|that|this|the (?:last )?change))")
_RESET = re.compile(r"(?:start (?:it )?(?:again|over)|(?:reset|undo) (?:it(?: all)?|everything|all of it|all the changes|the (?:experiment|lab))|reset|(?:put|change|go) (?:it )?back to (?:the (?:start|beginning)|how it (?:started|was at the start)))")
_ASSUMES = re.compile(r"(?:what(?:'s| is| are|'re)? (?:you |we |the |your |its |this |it |this model |the model )*(?:assum(?:e|es|ing|ptions?)(?: (?:here|there|being made|does it make|are there|you're making|are you making))?|leav(?:e|es|ing) out|left out|ignor(?:e|es|ing)|simplif\w+)|what (?:assumptions|simplifications) (?:are|did|do|does) .{2,30}|what (?:are|did|do) (?:you|we) (?:assuming|assume|leave out|leaving out|ignore|ignoring|simplify)(?: here)?|what does (?:it|this|the model|this model) (?:assume|leave out|ignore)|"
                      r"how (?:accurate|realistic|real|right|true|exact) (?:is|are) (?:it|this|that|these|the (?:numbers|figures|model))|(?:is|are) (?:it|this|that|these|the numbers|the figures) (?:accurate|realistic|exact|really right)|can i trust (?:it|this|that|these|the numbers|the figures))")
_HOW = re.compile(r"(?:how (?:did|do|is|was) (?:you |it |that |this )?(?:work(?:ed)? (?:it|that|this) out|get (?:that|it|this)|calculated?(?: (?:it|that|this))?|worked out)|(?:show me|what's|what is|what are|which|give me|tell me) (?:the |your )?(?:formulas?|equations?|working|maths?|calculations?)(?: (?:for (?:it|that|this)|behind (?:it|that|this)|did you use|is (?:it|that)))?|what (?:formula|equation) (?:is|did) .{2,20}|(?:but )?why(?: is (?:that|it))?)")
_HOLD = re.compile(r"(?:will|would|does|did|can) (?:it|that|this|the (?:beam|plank|ruler|bridge|shelf))(?: (?:hold|break|snap|bend for good|crack|survive|take it|take that|be (?:ok|okay|fine|safe)))|is (?:it|that|this|the beam) (?:safe|strong enough|ok|okay)|will it be (?:ok|okay|safe)")
_ASKS = re.compile(r"(?:and )?(?:what's|what is|what are|what was|tell me|give me|how (?:big|large|much|strong|high) (?:is|are)|and) (?:the |its )?(?P<x>.+?)(?: (?:now|then|this time|be))?")
_HOW_ASK = {r"how far (?:does|did|will|would) (?:it|the ball|the (?:ball|beam|plank|block|box|pendulum|mass|weight|string|spring|satellite|gas|stone)) (?:go|land|get|fly|bend|sag|slide|travel)(?: down)?": ("range", "sag"), r"how much (?:does|did|will|would) (?:it|the (?:ball|beam|plank|block|box|pendulum|mass|weight|string|spring|satellite|gas|stone)) (?:bend|sag)(?: down)?": ("sag",), r"how (?:fast|quickly) (?:does|did|will|would|is|was) (?:it|the (?:ball|beam|plank|block|box|pendulum|mass|weight|string|spring|satellite|gas|stone))(?: (?:go|going|move|moving|land|get|hit the ground|swing|slide|be going))?(?: (?:at the (?:bottom|end)|when it lands|as it lands|at its fastest))?": ("lands", "speed", "fast"),
            r"how high (?:does|did|will|would) (?:it|the (?:ball|beam|plank|block|box|pendulum|mass|weight|string|spring|satellite|gas|stone)) (?:go|get|fly|reach)": ("height", "high"), r"how long (?:does|did|will|would|is) (?:it|the (?:ball|fall|drop|swing|orbit|throw)|one swing|a swing)(?: (?:take|fall|last|in the air|be in the air|stay up|swing))?(?: (?:to (?:fall|land|get down|get to the bottom|go round)|for|once round))?": ("time", "period", "after1")}
_QUERY = re.compile(r"(?:where|when|who|which|is|are|does|do i|did|has|have you|what is|what's|what are|how (?!about))\b")
_VERB = re.compile(r"\b(?:who|remind|email|message|weather|time is|date|news|song|music|calendar)\b")


def _and(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _capital(s: str) -> str:
    return s[:1].upper() + s[1:]


_UPS = {2: "doubles to", 3: "goes up three times, to", 4: "goes up four times, to", 5: "goes up five times, to", 8: "goes up eight times, to", 9: "goes up nine times, to", 10: "goes up ten times, to", 16: "goes up sixteen times, to", 27: "goes up twenty-seven times, to",
        1 / 2: "halves to", 1 / 3: "drops to a third,", 1 / 4: "drops to a quarter,", 1 / 8: "drops to an eighth,", 1 / 9: "drops to a ninth,", 1 / 16: "drops to a sixteenth,"}


def compared(was: Figure, now: Figure) -> str:
    """ "the sag doubles to 39.2 millimetres"."""
    a, b = was.value, now.value
    if shown(now.kind, b) == shown(now.kind, a):
        return f"{now.noun} stays at {said(now.kind, b)}"
    if a and a * b > 0:
        for k, words in _UPS.items():
            if abs(b / a / k - 1) < 0.004:
                return f"{now.noun} {words} {said(now.kind, b)}"
    to = said(now.kind, b, like=b or a)
    first = said(now.kind, a, like=b if a and b and 0.02 < abs(a / b) < 50 else a or b)
    if first.split(" ")[1:] == to.split(" ")[1:]:
        first = first.split(" ")[0]
    return f"{now.noun} goes from {first} to {to}"


class Lab:
    def __init__(self, user: str = "sir", clock=time.time):
        self.user, self.clock = user, clock
        self.stage = None
        self.far = lambda: False         # asked from the phone or the other computer
        self.game = lambda: False
        self.turn = lambda: 0            # how many requests there have been (deeds.py)
        self.exp: Experiment | None = None
        self.values: dict = {}
        self.result: Result | None = None
        self.before: tuple | None = None  # (values, result) that it is compared with
        self.past: list[tuple] = []
        self.last = ""                    # the size "20 kilos" is about, when nothing else is said
        self._it = (0.0, 0)               # when it was last talked about, and at which request
        self._n = 0
        self.card = None

    # ---------- what is up ----------
    def showing(self) -> bool:
        s = self.stage
        return bool(s and "card" in s.open and s.card and s.card.get("kind") == KEY)

    def _just(self) -> bool:
        """Nothing else has been asked since."""
        at, turn = self._it
        return self.clock() - at < ABOUT_IT and self.turn() - turn <= 1

    def about(self) -> str:
        """For the planner: what is there."""
        names = ", ".join(e.key for e in EXPERIMENTS)
        return names if not self.exp else f"{names}. Now {'on your display' if self.showing() else 'last shown'}: {self._line()}"

    def _line(self) -> str:
        return f"{self.exp.title} ({', '.join(f'{s.name.lower()} {shown(s.kind, self._value(s.key))}' for s in self.exp.sizes)}). {self.result.said}"

    def _value(self, key: str) -> float:
        v = self.values[key]
        return self.result.found.get(key, 0.0) if v is None else v

    # ---------- by voice ----------
    def handle(self, text: str, busy: bool = False) -> str | None:
        """What to say if `text` is about the lab, else None. busy: something else is waiting for an answer, which is what a bare "it" is about."""
        t = changed(text)
        if not t or len(t.split()) > 45:
            return None
        try:
            said_ = self._handle(t, text, busy)
        except Impossible as e:
            self._about()
            return str(e)
        if said_:
            self._about()
        return said_

    def _about(self):
        self._it = (self.clock(), self.turn())

    def _handle(self, t: str, text: str, busy: bool) -> str | None:
        if _LIST.fullmatch(t):
            return self.listed()
        just = self._just() and not busy
        up = self.showing()
        if self.exp and (just or up) and (said_ := self._with_it(t, just, up)):
            return said_
        got = wanted(text, EXPERIMENTS, just)
        if got:
            exp, rest, name = got
            values = exp.start()
            made = Reader(exp, values, {}).read(rest)
            left = [w for w in made.left.split() if w not in name.split()]
            if not left:
                return self.open(exp, made.values, made.given)
        return None

    def _with_it(self, t: str, just: bool, up: bool) -> str | None:
        from ..turning import away

        it = _IT.format(noun=re.escape(self.exp.noun.removeprefix("the ")))
        gone, unsure = away(t, rf"(?:{it}|(?:the |your )?(?:physics )?lab)")
        if up and gone and (just or not unsure) and not re.match(r"(?:remove|get rid of|lose)", t):
            self.stage.hide("card")
            return "Gone."
        named = bool(re.search(r"\b(?:experiment|simulation|animation)\b", t))
        if up and (just or named or "slow motion" in t):
            for do, rx, words in (("again", _AGAIN, "Once more."), ("slow", _SLOW, "Four times slower."), ("normal", _NORMAL, "Back to its own speed."), ("pause", _PAUSE, "Holding it there."), ("play", _PLAY, "Going on.")):
                if re.fullmatch(rx.format(it=it), t):
                    self._n += 1
                    self.stage.change_card(KEY, ABOUT_IT, order={"n": self._n, "do": do})
                    return words
        if just:
            if _RESET.fullmatch(t):
                return self.back(all_=True)
            if _BACK.fullmatch(t) and (self.past or t.startswith("undo")):
                return self.back()
            if said_ := self._question(t):
                return said_
        if _VERB.search(t) or _QUERY.match(t):
            return None
        return self.change(t, just)

    def _question(self, t: str) -> str | None:
        r = self.result
        if _ASSUMES.fullmatch(t):
            return " ".join(_capital(a) + ("" if a.endswith(".") else ".") for a in r.assumes) + (f" {r.warns}" if r.warns else "")
        if _HOW.fullmatch(t):
            return r.how
        if self.exp.key == "beam" and _HOLD.fullmatch(t):
            used, of = r["used"], self.values["material"]
            return f"{r.said} {r.warns}" if used > 1 else f"By these figures it holds: the stress is {said('share', used)} of what {of} takes. For anything real, leave a good margin and don't go by me alone."
        for rx, keys in _HOW_ASK.items():
            if re.fullmatch(rx, t):
                for k in keys:
                    if f := next((f for f in r.figures if f.key == k), None):
                        return self._told(f)
                return None
        m = _ASKS.fullmatch(t)
        if not m:
            return None
        x = _bare(m["x"])
        if x == "time":
            return None  # what time it is
        for f in r.figures:
            if x and x in (_bare(f.noun), _bare(f.name.split(",")[0])):
                return self._told(f)
        for s in self.exp.sizes:
            if re.fullmatch(s.words, m["x"]) or x == _bare(s.name):
                return f"{_capital(s.name)}: {said(s.kind, self._value(s.key))}."
        return None

    @staticmethod
    def _told(f: Figure) -> str:
        return f"{f.name.split(',')[0]}: {f.text}." if f.text or not f.noun else f"{_capital(f.noun)} is {said(f.kind, f.value)}."

    # ---------- doing it ----------
    def open(self, exp: Experiment, values: dict, given=(), asked: bool = True) -> str:
        result = exp.run(values, {}, None)
        self.exp, self.values, self.result, self.before, self.past, self.last = exp, values, result, None, [], exp.sizes[0].key
        self._put_up()
        first = result.assumes[0]
        lost = f" I didn't know what to do with {_and(list(given))}." if given else ""
        return f"{result.said}{f' {result.warns}' if result.warns else ''} I'm assuming {first}.{lost}"

    def change(self, t: str, just: bool = True, sure: bool = False) -> str | None:
        """ "Double the weight". None if that isn't what it says, and nothing is changed. sure: the planner knows that it is about this."""
        r = Reader(self.exp, self.values, self.result.found, self.last)
        if re.search(r"\bvolume\b", t) and not re.search(r"\blit(?:re|er)s?\b|\bcubic\b|\b(?:doubl|halv|half|twice|tripl|times|bigger|smaller)", t):
            return None  # that is how loud he is
        made = r.read(t)
        did = bool(made.changed or made.said or made.same)
        if not did and not (sure and made.given) or made.left and not sure or not just and not (made.named and re.search(r"\bthe\b", t)):
            return None
        if made.given and not sure:
            return None
        lost = f" I didn't know what to do with {_and(made.given)}." if made.given else ""
        if made.values == self.values:
            return f"It's that already.{lost}" if did else lost.strip() or None
        result = self.exp.run(made.values, self.result.scale, self.result)
        self.past = [*self.past, (self.values, self.result)][-VERSIONS:]
        was, self.before = self.result, (self.values, self.result)
        self.values, self.result = made.values, result
        if made.changed:
            self.last = made.changed[-1]
        self._put_up()
        sizes = [f"the weight is {said('length', self.values['place'] * self.values['length'])} along" if k == "place" else f"the {self.exp.size(k).name.lower()} is {said(self.exp.size(k).kind, self.values[k])}" for k in made.changed]
        head = ". ".join([*([f"{_capital(_and(sizes))} now"] if sizes else []), *made.said])
        return f"{head}. {self._difference(was, made.changed)}{lost}"

    def _difference(self, was: Result, changed_: list[str]) -> str:
        now = self.result
        warns = f" {now.warns}" if now.warns and now.warns != was.warns else ""
        mine = {f.key: f for f in was.figures}
        if not now.main or now.main != was.main:
            return f"{now.said}{warns}"
        pairs = [(mine[k], f) for k in now.main for f in now.figures if f.key == k and k in mine and not (k in changed_ and f.value == self.values[k])]
        if all(shown(b.kind, b.value) == shown(a.kind, a.value) for a, b in pairs):
            if self.exp.key == "beam" and now["used"] != was["used"]:
                return f"The bending stays the same, but it now has {said('share', now['used'])} of the stress it can take.{warns}"
            return f"That changes nothing here: {_and([f'{b.noun} is still {said(b.kind, b.value)}' for _, b in pairs[:2]])}.{warns}"
        moved = sorted(pairs, key=lambda p: shown(p[1].kind, p[1].value) == shown(p[0].kind, p[0].value))[:2] if len(pairs) > 2 else pairs
        return f"{_capital(_and([compared(a, b) for a, b in moved]))}.{warns}"

    def back(self, all_: bool = False) -> str:
        if not self.past:
            return f"This is how it started, {self.user}."
        self.values, self.result = self.past[0] if all_ else self.past[-1]
        self.past = [] if all_ else self.past[:-1]
        self.before = None
        self._put_up()
        return f"{'Back to the start' if all_ else 'Back to how it was'}. {self.result.said}"

    def listed(self) -> str:
        self.card = {"title": "The physics lab", "text": "\n".join(f"- **{e.title}**: {e.about[:1].lower()}{e.about[1:]}" for e in EXPERIMENTS) + "\n\nThen change it: “double the weight”, “make it 3 metres long”, “what if it were on the moon?”, “what are you assuming?”"}
        if self.stage and not self.far():
            self.stage.put_up(self.card["title"], self.card["text"], by="user")
        self.card = None
        return f"The lab is open, {self.user}. Try a beam with a weight on it, a thrown ball, a pendulum, an orbit or a circuit."

    def act(self, target: str = "", text: str = "") -> str:
        """The planner's `physics_lab` action: target is an experiment, change, or list. What it doesn't understand of the words, he says."""
        do, said_ = target.strip().lower(), plain(text)
        self.card = None
        try:
            if do in ("", "list"):
                out = self.listed()
            elif do == "change" or self.exp and do == self.exp.key and re.match(r"(?:now |and |make |change |double |halve )", said_):
                if not self.exp:
                    return f"There's nothing in the lab just now, {self.user}."
                out = self._with_it(changed(text), True, self.showing()) or self.change(changed(text), sure=True)
                out = out or f"I didn't catch what to change, {self.user}. You can change {_and([s.name.lower() for s in self.exp.sizes])}."
            elif do in BY_KEY:
                exp = BY_KEY[do]
                made = Reader(exp, exp.start(), {}).read(changed(text))
                out = self.open(exp, made.values, made.given)
            else:
                return f"That isn't one of the experiments in my lab, {self.user}. I have {_and([e.title.lower() for e in EXPERIMENTS])}."
        except Impossible as e:
            out = str(e)
        self._about()
        return out

    # ---------- the card ----------
    def _put_up(self):
        if self.stage is None or self.far():
            return
        r, e = self.result, self.exp
        was = {f.key: f for f in self.before[1].figures} if self.before else {}
        old = {g["key"]: g for g in self.before[1].graphs} if self.before else {}
        drawn = r.drawn()
        for g in drawn["graphs"]:
            line = next((li for li in reversed(old.get(g["key"], {}).get("lines", [])) if li["ink"] != "faint"), None)
            now = next((li for li in reversed(g["lines"]) if li["ink"] != "faint"), None)
            if line and now and not _same_line(line["pts"], now["pts"]):
                g["lines"] = [{"ink": "was", "name": f"{now['name']} before".strip(), "pts": line["pts"]}, *g["lines"]]
        self._n += 1
        self.stage.paper_away()
        self.stage.put_up(e.title, self._line(), kind=KEY, by="user", key=KEY, v=self._n, drawn=drawn, order={"n": self._n, "do": ""},
                          sizes=[{"name": s.name, "value": shown(s.kind, self._value(s.key))} for s in e.sizes],
                          choices=[{"name": c.name, "now": self.values[c.key], "options": [{"key": k, "name": n} for k, (n, *_) in c.options.items()], "say": {k: _saying(c.key, k, n) for k, (n, *_) in c.options.items()}} for c in e.choices] +
                                  [{"name": "", "now": "", "options": [{"key": s[3], "name": s[3]} for s in e.sets if s[3]], "say": {s[3]: s[3].lower() for s in e.sets if s[3]}}] * any(s[3] for s in e.sets),
                          figures=[{"name": f.name, "value": f.shown(), "was": was[f.key].shown() if f.key in was and was[f.key].shown() != f.shown() else "", "main": f.key in r.main} for f in r.figures],
                          assumes=[_capital(a).rstrip(".") + "." for a in r.assumes], works=r.works, warns=r.warns, back=bool(self.past))
        if not self.game():
            self.stage.window("front")


def _same_line(was: list, now: list) -> bool:
    """One of them lies on the other, so there is nothing to compare."""
    short, long = sorted((was, now), key=lambda pts: pts[-1][0])
    high = max(abs(y) for _, y in long) or 1
    return all(abs(y - z) < high * 2e-3 for (_, y), z in zip(short, along([x for x, _ in short], [x for x, _ in long], [y for _, y in long])))


def _saying(choice: str, key: str, name: str) -> str:
    """What the button for one of the choices says."""
    return {"none": "without air", "air": "add air resistance", "left out": "leave out its own weight", "counted": "count its own weight", "resting": "rest it on both ends", "one end": "hold it at one end", "both ends": "fix it at both ends"}.get(key) or \
        (f"make it go round {name[:1].lower() + name[1:] if name.startswith('The') else name}" if choice == "around" else f"wire it {name.lower()}" if choice == "wired" else f"make it {name.lower()}")


def _bare(x: str) -> str:
    return re.sub(r"\b(?:the|its|a|an|at most|maximum|max|biggest|largest|total|of)\b", "", x.lower().replace("-", " ")).replace("  ", " ").strip()


def make_lab(cfg) -> Lab | None:
    """From the `physics_lab:` section of config.yaml. On unless switched off."""
    if not (cfg.raw.get("physics_lab") or {}).get("enabled", True):
        return None
    return Lab(user=str(cfg.raw.get("user_name", "sir")))
