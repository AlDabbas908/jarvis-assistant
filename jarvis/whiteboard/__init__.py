"""The whiteboard: "explain how a price ceiling works", and Jarvis draws it on his display while he talks.

A model decides what to draw and what to say about it, in steps. It never says where a line goes: it names the diagram, the
formula or the forces, and economics.py, graphs.py, forces.py and process.py work the drawing out. What it claims about the
result ("P2 > P1") and the figures it wants to say are checked against that. A plan that doesn't hold is sent back once
with what is wrong. If it still doesn't, there is no drawing and the answer is given in words: a wrong diagram is worse
than none.

It is a route of its own (`board`), like the screen's (screen_help.py). Each step's parts go up as he starts to say it.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field, replace

from ..config import Config, Route
from ..personality import normalize
from . import economics, forces, graphs, process
from .scene import CantDraw, Scene, number

ROUTE = "board"
DESCRIPTION = ("Teaching or explaining something with a diagram drawn on the display as it is explained: supply and demand and other economics diagrams, "
               "graphs of functions or motion, forces on an object, or how a process or cycle goes step by step. Only for \"explain\", \"show me how\", \"draw\" and "
               "the like, about something such a diagram makes clearer. Not for pictures of things, quick facts or definitions, working out one answer, or the user's own files.")
ACK = ["Let me draw that for you, {user}.", "To the board, then.", "I'll sketch it out as we go, {user}.", "One moment while I pick up the chalk."]
KINDS = {"economics": economics.draw, "graph": graphs.draw, "forces": forces.draw, "process": process.draw}
FOLLOW_SECONDS = 600  # how long "what if demand is inelastic?" still means the drawing
MOST_STEPS, MOST_WORDS = 9, 330
PAUSE = 0.3  # seconds after each step, for the eye to catch up

SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": [*KINDS, "none"]},
        "title": {"type": "string"},
        "setup": {"type": "array", "items": {"type": "string"}},
        "claims": {"type": "array", "items": {"type": "string"}},
        "steps": {"type": "array", "items": {
            "type": "object",
            "properties": {"say": {"type": "string"}, "show": {"type": "array", "items": {"type": "string"}}},
            "required": ["say", "show"], "additionalProperties": False}},
    },
    "required": ["kind", "title", "setup", "claims", "steps"],
    "additionalProperties": False,
}

# ---------- what is asked for ----------
_START = r"(?:(?:hey |ok(?:ay)? |so |now |and |please |jarvis |sir |can you |could you |would you |will you |i want you to |i need you to |i'd like you to )*)"
_ME = r"(?:(?:for |to |with )?(?:me|us) )?(?:how |why |what |about |through |again )*"
_NOUN = r"(?:diagrams?|graphs?|curves?|free ?body|parabolas?|axes|flow ?charts?|cycles?|forces|functions?)"
TOPIC = re.compile(
    r"\b(?:supply and demand|demand and supply|(?:supply|demand) curves?|shifts? in (?:supply|demand)|(?:market )?equilibrium price|price (?:ceilings?|floors?|elasticity)|(?:maximum|minimum) (?:prices?|wages?)|"
    r"(?:in)?elastic(?:ity)?(?: of)? (?:demand|supply)|indirect tax(?:es)?|specific tax|tax incidence|incidence of (?:a |the )?tax|subsid(?:y|ies)|tariffs?|(?:deadweight|welfare) loss|consumer surplus|producer surplus|"
    r"externalit(?:y|ies)|monopol(?:y|ies)|perfect(?:ly)? competiti(?:on|ve)|(?:ab|super)normal profits?|marginal (?:revenue|cost)|aggregate (?:demand|supply)|ad ?[/-]? ?as\b|(?:demand[- ]pull|cost[- ]push) inflation|"
    r"stagflation|(?:recessionary|deflationary|inflationary|output) gaps?|keynesian|money market|exchange rates? (?:when|if)|(?:appreciat|depreciat)\w+ of|(?:floating|fixed|managed) exchange rates?|phillips curve|production possibilit(?:y|ies)(?: curve| frontier)?|ppc|ppf|lorenz curve|gini|"
    r"free[- ]?body|forces? (?:on|acting)|inclined plane|(?:block|box|car|ball) on (?:a |an )(?:slope|incline|ramp|hill)|terminal velocity|normal force|projectiles?(?: motion)?|"
    r"(?:displacement|velocity|speed|distance|position|acceleration)[- ]time graphs?|simple harmonic motion|exponential (?:growth|decay)|radioactive decay|half[- ]?life|"
    r"derivatives?|differentiation|tangents?|gradient of|integra(?:ls?|tion)|area under|parabolas?|quadratics?(?: functions?| graphs?)?|asymptotes?|(?:sine|cosine|sin|cos|tan) (?:graphs?|curves?|waves?|functions?)|"
    r"unit circle|turning points?|stationary points?|limits? of a function|transformations? of (?:graphs?|functions?)|"
    r"water cycle|carbon cycle|nitrogen cycle|krebs cycle|cell cycle|rock cycle|business cycle|negative feedback|positive feedback|photosynthesis|cellular respiration)\b", re.I)
_DRAW = re.compile(rf"{_START}(?:draw|sketch|plot|graph) {_ME}(?P<what>.+)", re.I)
_BOARD = re.compile(r"\b(?:on|using|with) (?:the |your |a )?(?:white ?)?board\b|\bwith (?:a |some )?(?:diagrams?|drawings?|graphs?|sketch(?:es)?)\b|\band draw (?:it|that|them)\b", re.I)
_SHOW = re.compile(rf"{_START}(?:show|give) (?:me|us) (?:a|an) (?:\w+ ){{0,3}}?{_NOUN} (?:of|for|about|showing)\b.+|{_START}show (?:me|us) (?P<how>how .+|what happens .+)", re.I)
_EXPLAIN = re.compile(rf"{_START}(?:explain|teach|walk|take|talk|go over|go through|run|help me understand|show me how|(?:how|why) (?:does|do|would|is|are)|what happens (?:to|when|if|with|in)|what does) .+", re.I)
_FORMULA = re.compile(r"\b[yf](?: ?\(x\))? ?(?:=|equals) ?\S", re.I)
_BRIEF = re.compile(r"\b(?:briefly|in (?:a|one|two) (?:words?|sentences?)|just tell me|without (?:a |any )?(?:drawing|diagram|graph)s?|don't draw|quick(?:ly)?)\b", re.I)
_ELSEWHERE = re.compile(r"\b(?:in|into|on) (?:word|power ?point|paint|excel|desmos|geogebra|canva|excalidraw|obsidian|one ?note|paper|my (?:ia|essay|notes|document|screen))\b|\b(?:my|this|these) (?:\w+ )?(?:ia|essay|email|draft|homework|worksheet)\b", re.I)
_MOVE = r"(?:the |a |an |another |in |up |out )*"
_THINGS = r"(?:curves?|lines?|supply|demand|tax(?:es)?|subsid(?:y|ies)|prices?|quantity|equilibrium|gap|areas?|loss|surplus|tangents?|gradient|slope|points?|axes|axis|arrows?|forces?|friction|weight|normal|drag|mass|boxe?s?|steps?|labels?|ad|as|sras|lras|graph|diagram|function|other|same|long run|short run)"
_FOLLOW = re.compile(rf"(?:(?:and|so|ok(?:ay)?|now|then|but|jarvis|also) )*(?:(?:what|how) (?:happens |changes |about )?(?:if|when) .+|"
                     rf"(?:can you |could you )?(?:add|show(?: me)?|draw|shift|move|make|put|label|remove|take|do|try|change) {_MOVE}(?:\w+ )?{_THINGS}\b.*|(?:and )?if .+)", re.I)
_AGAIN = re.compile(r"(?:(?:draw|sketch) (?:it|that|this)(?: (?:out|up))?(?: for me)?(?: (?:again|once more|one more time|from the (?:start|beginning|top)))|(?:replay|repeat|redraw) (?:it|that|the (?:drawing|diagram|board|graph))|"
                    r"(?:go|take me|walk me|run) (?:over|through) (?:it|that|the (?:drawing|diagram|board|graph)) (?:again|once more|one more time|from the (?:start|beginning|top)))|(?:explain|say|show me) (?:it|that|this) (?:again|once more|one more time|from the (?:start|beginning|top))|"
                    r"(?:start|go) (?:again|over|from the (?:start|beginning|top))|(?:start|do (?:it|that)) (?:over|over again|again)|(?:again|once more|one more time)(?: from the (?:start|beginning|top))?")
_WIPE = re.compile(r"(?:wipe|clear|clean|erase|rub out|close|hide|put away) (?:off )?(?:the |your )?(?:(?:white ?)?board|drawing|diagram|graph)(?: (?:off|away|clean))?")
_BACK = re.compile(r"(?:show me|bring back|put back|open|bring up|show) (?:the |your |that )?(?:last |previous )?(?:(?:white ?)?board|drawing|diagram)(?: (?:again|back|up))*")
_POLITE = re.compile(r"^(?:(?:please|ok(?:ay)?|now|and|hey|can you|could you|jarvis) )+|(?: (?:please|jarvis|now|sir))+$")


def wants_drawing(text: str) -> str:
    """"draw" when `text` asks for a drawing in so many words, "explain" when it wants something explained that one is
    usually drawn for, "" when neither is plain (the router can still choose the board)."""
    t = re.sub(r"\s+", " ", re.sub(r"[,!?]", " ", text.strip().lower().replace("’", "'"))).strip().rstrip(".")
    if _ELSEWHERE.search(t):
        return ""
    known = bool(TOPIC.search(t) or _FORMULA.search(t))
    m = _DRAW.fullmatch(t)
    if m and (known or re.search(rf"\b{_NOUN}\b", m["what"])):
        return "draw"
    if _SHOW.fullmatch(t) and (known or not _SHOW.fullmatch(t)["how"]):
        return "draw"
    if _EXPLAIN.fullmatch(t):
        if _BOARD.search(t):
            return "draw"
        if known and not _BRIEF.search(t):
            return "explain"
    return ""


# ---------- the plan ----------
_CLAIM = re.compile(r"\s*(.+?)\s*(>=|<=|>|<|=|≈)\s*(.+?)\s*")
_FIGURE = re.compile(r"\{([^{}]+)\}")
_SPOKEN = {"m": "metres", "s": "seconds", "N": "newtons", "kg": "kilograms", "m/s": "metres per second", "m/s²": "metres per second squared", "m/s^2": "metres per second squared", "J": "joules", "W": "watts",
           "Pa": "pascals", "V": "volts", "A": "amps", "C": "coulombs", "Ω": "ohms", "Hz": "hertz", "cm": "centimetres", "km": "kilometres", "km/h": "kilometres per hour", "min": "minutes", "h": "hours", "°C": "degrees Celsius",
           "K": "kelvin", "%": "percent", "°": "degrees", "N/m": "newtons per metre", "N s": "newton seconds", "mol": "moles", "g": "grams", "L": "litres", "$": "dollars", "years": "years", "days": "days"}
_EASY = {0, 1, 2, 3, 4, 9.8, 9.81, 10, 90, 100, 180, 270, 360}  # figures that needn't come from the drawing


def aloud(v: float, unit: str = "") -> str:
    said = number(v).replace("-", "minus ")
    if m := re.fullmatch(r"(.+)e(minus |\+)?0*(\d+)", said):
        said = f"{m[1]} times ten to the {'minus ' if m[2] == 'minus ' else ''}{m[3]}"
    word = _SPOKEN.get(unit) or (f"square {_SPOKEN[unit[:-1]]}" if unit[:-1] in _SPOKEN and unit[-1] == "²" else unit)
    if word in ("metres", "seconds", "newtons", "joules", "watts", "volts", "kilograms", "hours", "minutes", "dollars") and said == "1":
        word = word[:-1]
    return f"{said} {word}".strip()


@dataclass
class Drawing:
    """A drawing and what is said about it, checked and ready."""
    title: str
    kind: str
    scene: Scene | None                 # None when there is only something to say
    steps: list[tuple[str, list[str]]]  # what he says, and the parts that go up as he does
    plan: str                           # as the model wrote it, for "what if ...?"
    asked: str = ""
    n: int = 0
    at: float = 0.0                     # when it was made, or last talked through
    sketch: bool = False                # it is a clean copy of something the user drew (sketch.py)
    pieces: list = field(default_factory=list)

    def say(self, words: str):
        """Have it said in other words, all of it going up at once."""
        self.steps, self.pieces = [(words, [p for _, parts in self.steps for p in parts])], []
        self.__post_init__()

    def __post_init__(self):
        from ..aloud import Say
        from ..voice_out import split_sentences

        for i, (say, _) in enumerate(self.steps):
            said = split_sentences(say)
            self.pieces += [Say.line(s, i, PAUSE if s is said[-1] else 0.0) for s in said]

    @property
    def text(self) -> str:
        return " ".join(self.pieces)

    @property
    def key(self) -> str:
        return f"board-{self.n}"

    def give(self, speaker, stage, start: int = 0):
        """Say it, and put each part up as its step begins. start: the piece to begin from, after being cut off."""
        def began(piece):
            if stage:
                stage.board_step(self.key, piece.i + 1)
        speaker.say(iter(self.pieces[start:]), began)
        self.at = time.monotonic()
        if stage and not getattr(speaker, "last_interrupted", False):  # all of it, also when he is muted and nothing "began"
            stage.board_step(self.key, len(self.steps), over=True)

    def card(self) -> dict:
        return {"title": self.title, "text": "\n\n".join(say for say, _ in self.steps), "kind": "board", "key": self.key,
                "scene": self.scene.as_json(), "steps": [parts for _, parts in self.steps], "at": 0, **({"sketch": True, "private": True} if self.sketch else {})}


def understand(raw: str, asked: str = "", figures_from: str = "") -> Drawing:
    """The model's plan as a Drawing. Raises CantDraw, saying what is wrong, if it doesn't hold.
    figures_from: the conversation, whose figures may be said too."""
    try:
        plan = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        kind, setup, claims = plan["kind"], [str(x) for x in plan["setup"]], [str(x) for x in plan["claims"]]
        steps = [(str(s["say"]).strip(), [str(p).strip() for p in s["show"]]) for s in plan["steps"]]
    except (ValueError, KeyError, TypeError) as e:
        raise CantDraw(f"that isn't the JSON asked for ({e.__class__.__name__})") from e
    steps = [s for s in steps if s[0] or s[1]]
    if not steps or not all(say for say, _ in steps):
        raise CantDraw("every step needs something to say")
    if len(steps) > MOST_STEPS or sum(len(say.split()) for say, _ in steps) > MOST_WORDS:
        raise CantDraw(f"too long: at most {MOST_STEPS} steps and {MOST_WORDS} words in all")
    title = re.sub(r"\s+", " ", str(plan.get("title", ""))).strip()[:70] or "On the board"
    if kind == "none":
        return Drawing(title, kind, None, [(_plain(say), []) for say, _ in steps], raw, asked)
    if kind not in KINDS:
        raise CantDraw(f"there is no kind {kind!r}")
    try:
        scene = KINDS[kind](setup)
    except (ArithmeticError, ValueError, IndexError) as e:
        if isinstance(e, CantDraw):
            raise
        raise CantDraw(f"that can't be worked out ({e})") from e
    wrong = [w for w in (_wrong_claim(c, scene) for c in claims) if w]
    if kind == "economics" and not claims:
        wrong.append("give the claims: what is said about prices, quantities and output, as comparisons of the diagram's values, like \"P2 > P1\"")
    if kind == "economics" and any("{" in say for say, _ in steps):
        wrong.append("an economics diagram has no real figures to say: compare in words, without braces")
    said = []
    for say, _ in steps:
        try:
            said.append(_plain(_with_figures(say, scene)))
        except CantDraw as e:
            wrong.append(str(e))
            said.append(say)
    if kind == "forces":
        wrong += _made_up(setup, [say for say, _ in steps], f"{asked} {figures_from}")
    if kind in ("graph", "forces") and not wrong:
        wrong += _loose_figures([say for say, _ in steps], scene, f"{asked} {figures_from} {' '.join(setup)}")
    try:
        shows = _in_order([show for _, show in steps], scene)
    except CantDraw as e:
        wrong.append(str(e))
    if wrong:
        raise CantDraw("; ".join(wrong))
    scene.finish({p for show in shows for p in show})
    return Drawing(title, kind, scene, list(zip(said, shows)), raw, asked)


def _value(name: str, scene: Scene) -> float | None:
    name = name.strip().strip("{}").replace("_", "")
    if name in scene.values:
        return scene.values[name]
    low = {k.lower(): v for k, v in scene.values.items()}
    if name.lower() in low:
        return low[name.lower()]
    try:
        return float(name)
    except ValueError:
        return None


def _wrong_claim(claim: str, scene: Scene) -> str:
    """What is wrong with "P2 > P1", or ""."""
    m = _CLAIM.fullmatch(claim)
    a, b = (_value(m[1], scene), _value(m[3], scene)) if m else (None, None)
    if a is None or b is None:
        return f"can't read the claim {claim!r}: compare two of {', '.join(scene.values) or 'the values'}, or one with a number"
    near = abs(a - b) <= 0.006 * max(abs(a), abs(b), 1e-9)
    holds = {">": a > b and not near, "<": a < b and not near, "=": near, "≈": abs(a - b) <= 0.05 * max(abs(a), abs(b)), ">=": a > b or near, "<=": a < b or near}[m[2]]
    if holds:
        return ""
    how = "equal to" if near else "more than" if a > b else "less than"
    return f"the claim {claim!r} is wrong on this diagram: {m[1]} ({number(a)}) is {how} {m[3]} ({number(b)}). Either what is said or what is drawn is wrong"


def _with_figures(say: str, scene: Scene) -> str:
    def put(m):
        name = m[1].strip()
        v = _value(name, scene)
        if v is None:
            raise CantDraw(f"there is no figure {{{name}}}. There are: {', '.join(scene.values) or 'none on this drawing'}")
        return aloud(v, scene.units.get(name, ""))
    said = _FIGURE.sub(put, say)
    units = sorted({_SPOKEN.get(u, u) for u in scene.units.values() if u}, key=len, reverse=True)
    for w in units:  # "{P.y} metres"
        said = re.sub(rf"\b({re.escape(w)}) {re.escape(w)}\b", r"\1", said)
    return said


_IN_WORDS = re.compile(r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|half|example|numbers|figures|values)\b", re.I)


def _made_up(setup: list[str], says: list[str], known: str) -> list[str]:
    """What is wrong if the forces have a size that nobody gave: "a car that's braking" has no mass."""
    if any(x.strip().lower() == "sketch" for x in setup):
        return ["a sketch has no figures: leave out the braces"] if any("{" in say for say in says) else []
    if _IN_WORDS.search(known):
        return []
    told = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", known.replace(",", ""))}
    told |= {x * 1000 for x in told} | {x / 1000 for x in told}
    used = [m[1] for x in setup if (m := re.match(r"\s*(?:mass: ?|force [^=]+= ?)(\d+(?:\.\d+)?)(?! ?(?:times )?[a-mo-z]\w+ (?:up|down|left|right|at)\b)", x, re.I))]
    return [f"nobody gave the figure {x}. With no figures to go by, write the line \"sketch\" and no mass, and leave figures out of what is said" for x in used
            if not any(abs(float(x) - y * k) <= 0.02 * float(x) for y in told for k in (1, forces.G, 1 / forces.G))]


def _loose_figures(says: list[str], scene: Scene, known: str) -> list[str]:
    """Figures the model came up with by itself. Those are where a wrong number would slip in."""
    fine = _EASY | {abs(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", known)} | {abs(v) for v in scene.given}
    worked = [abs(v) for v in scene.values.values()]
    out = []
    for say in says:
        for x in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", _FIGURE.sub("", say)):
            v = float(x)
            if v in fine or any(abs(v - w) <= 0.006 * max(w, 1e-9) for w in worked):
                continue
            out.append(f"the figure {x} in what is said isn't on the drawing or in the question. Write figures as {{names}}, or work it out in the setup")
    return list(dict.fromkeys(out))


def _in_order(shows: list[list[str]], scene: Scene) -> list[list[str]]:
    """The parts each step puts up (or points to again). One that needs another brings it along, and nothing that
    belongs to the drawing is left out."""
    names = {p.lower().replace(" ", ""): p for p in scene.parts}
    up: set[str] = set()
    out: list[list[str]] = []

    def add(p: str, to: list):
        for n in scene.needs.get(p, ()):
            if n not in up and n != p:
                add(n, to)
        up.add(p)
        if p not in to:
            to.append(p)

    for show in shows:
        parts: list[str] = []
        for asked in show:
            p = names.get(asked.lower().replace(" ", "").replace("_", ""))
            if p is None:
                raise CantDraw(f"there is no part {asked!r} on this drawing. There are: {', '.join(scene.parts)}")
            add(p, parts)
        out.append(parts)
    first = scene.parts[0]
    if first not in out[0]:
        out[0].insert(0, first)
        up.add(first)
    for k, p in enumerate(scene.parts):
        if p in up or p in scene.extra:
            continue
        later = set(scene.parts[k + 1:])  # with whatever was to be drawn on top of it
        ready = [i for i, parts in enumerate(out) if p.count("->") == 0 and later & set(parts)]
        if "->" in p:  # an arrow comes with the second of its boxes
            ends = scene.needs[p]
            ready = [max(next((i for i, parts in enumerate(out) if n in parts), len(out) - 1) for n in ends)]
        step: list[str] = []
        add(p, step)
        at = ready[0] if ready else len(out) - 1
        out[at] = out[at] + step if "->" in p or not ready else [out[at][0], *step, *out[at][1:]] if at == 0 else step + out[at]
    return [list(dict.fromkeys(parts)) for parts in out]


def _plain(say: str) -> str:
    from ..brain import clean_for_speech

    return clean_for_speech(say)


RULES = f"""You are at a whiteboard on the user's display: you talk, and each part of a drawing appears as you mention it. Plan that now, as JSON.
You don't place anything. You name what is to be drawn, and the drawing, every crossing, size and figure, is worked out from that and checked. If what you say doesn't fit what is drawn, it is refused.

kind: "economics", "graph", "forces" or "process", whichever shows the idea best. "none", with setup and claims empty, if none of them can show it properly or you aren't sure of the subject: then just explain it in the steps, and if a drawing was asked for, begin by saying that you'd rather not draw this one because you couldn't be sure of getting it right. A wrong drawing is worse than none.
title: a few words for the top of the board.
setup: what is drawn, as lines of text in the form below.
claims: every comparison you make aloud about the result, written with the drawing's values, like "P2 > P1", "Q2 < Q1", "Yp > Y2", "land.x > top.x". Always give them for economics.
steps: 3 to 7. In each, "say" is one or two short sentences to be spoken, and "show" lists the parts that go up as you say them, by name. Naming one that is already up lights it up again. Start from what is simple, build up, say why each thing happens and not only that it does, and finish with the point of it all.
In "say": plain words for a clever 17-year-old doing the IB, about 25 words a step, no symbols, no markdown, no "as you can see". Say letters as they are written on the board ("E 1", "P 2") and say what they are ("the new price"). Never state a figure you worked out yourself. On graphs and forces, write its name in braces, as in "it lands after {{land.x}}", and it is read out with its unit. Only the user's own figures may be written as numbers.
Use the terms an IB teacher would. If the user is following up on the drawing that is up now, start from its setup and change or add what they ask for; you needn't explain again what they have just heard.

ECONOMICS. The first line of setup is the diagram's name, then its options, one a line. "x: ..." and "y: ..." rename the axes, for example "y: Price of cigarettes ($)". Curves, shifts, points, areas and their letters are drawn for you.
{economics.about()}
  Show an old curve and point before the shift. "gap", the burdens, "revenue", "wedge" and the areas only appear if you show them.

GRAPH.
{graphs.ABOUT}
  Example: {json.dumps({"kind": "graph", "title": "A ball thrown upwards", "setup": ["x: time t, s, 0, 4.2", "y: height h, m", "curve h = 20*t - 4.9*t^2", "point top = max h", "point land = root h near 4", "tangent T = h at 1"], "claims": ["land.x > top.x", "T.slope > 0"], "steps": [{"say": "Throw a ball straight up at 20 metres per second, and its height follows this curve.", "show": ["h"]}, {"say": "The gradient of the curve is the velocity. After 1 second it is still {T.slope}, so the ball is slowing down but rising.", "show": ["T"]}, {"say": "At the top the gradient is zero: for an instant it isn't moving. That is {top.y} up, after {top.x}.", "show": ["top"]}, {"say": "Gravity never changed, so the way down mirrors the way up, and it lands after {land.x}.", "show": ["land"]}]})}

FORCES. One object, and every force on it.
{forces.ABOUT}

PROCESS. For how one thing leads to another, when no graph fits.
{process.ABOUT}

The conversation is there so that you know what is meant. Answer the last request only."""


class Whiteboard:
    def __init__(self):
        self.last: Drawing | None = None   # what was drawn last
        self.log: dict = {}
        self._n = 0
        self._lock = threading.Lock()

    # ---------- which requests ----------
    def recent(self) -> bool:
        return self.last is not None and time.monotonic() - self.last.at < FOLLOW_SECONDS

    def _just(self, history) -> bool:
        """Whether the drawing was the last thing talked about."""
        return self.recent() and bool(history) and history[-1][1] == self.last.text

    def matches(self, text: str, history, busy: bool = False) -> bool:
        """busy: a game is on, so only a drawing asked for by name is worth it."""
        how = wants_drawing(text)
        if how:
            return how == "draw" or not busy
        t = re.sub(r"\s+", " ", re.sub(r"[,!?.]", " ", text.lower())).strip()
        return self._just(history) and bool(_FOLLOW.fullmatch(t)) and not _ELSEWHERE.search(t)

    def command(self, text: str, history, repeat: bool = False) -> str:
        """"again", "wipe" or "back" for what is said about the drawing itself, else "". repeat: it is "say that again"."""
        if self.last is None or self.last.scene is None:
            return ""
        t, just = _POLITE.sub("", normalize(text)), self._just(history)
        if _AGAIN.fullmatch(t) and (just or t.startswith(("draw", "sketch", "redraw")) or re.search(r"drawing|diagram|board|graph", t)) or repeat and just:
            return "again"
        return "wipe" if _WIPE.fullmatch(t) else "back" if _BACK.fullmatch(t) else ""

    def again(self) -> Drawing:
        """The last drawing, to be gone through from the start."""
        with self._lock:
            self._n += 1
            self.last = replace(self.last, n=self._n, pieces=[], at=time.monotonic())
        return self.last

    def put(self, drawing: Drawing):
        """One made elsewhere (sketch.py) is what is on the board now."""
        with self._lock:
            self._n += 1
            drawing.n, drawing.at, self.last = self._n, time.monotonic(), drawing

    # ---------- the drawing ----------
    def prompt(self, who: str = "") -> str:
        now = f"\n\nThe drawing that is up now was planned like this, a few minutes ago:\n{self.last.plan}" if self.recent() and self.last.kind in KINDS else ""
        return "\n\n".join(x for x in (RULES, who) if x) + now

    def make(self, text: str, ask, who: str = "", said: str = "") -> Drawing | None:
        """ask(prompt) gives the model's plan. who: who is talking to whom. said: the conversation so far.
        None if no right drawing came of it."""
        prompt = f"{self.prompt(who)}\n\n{said}\n\nThe user says: {text}"
        raw, self.log = ask(prompt), {}
        for left in (1, 0):
            try:
                drawing = understand(raw, text, said)
                break
            except CantDraw as e:
                self.log.setdefault("refused", []).append(str(e)[:600])
                self.log.setdefault("plans", []).append(raw[:4000])
                if not left:
                    return None
                raw = ask(f"{prompt}\n\nYou planned this:\n{raw[:6000]}\n\nIt was refused: {e}.\nGive the whole plan again with that put right.")
        with self._lock:
            self._n += 1
            drawing.n = self._n
            self.last, drawing.at = drawing, time.monotonic()
        self.log |= {"kind": drawing.kind, "plan": raw}
        return drawing

    def rest(self, unsaid: str) -> int | None:
        """The piece that `unsaid`, the end of an answer that was cut off, starts with, if the answer was the last drawing's."""
        d = self.last
        if d is None or d.scene is None or not unsaid:
            return None
        return next((i for i in range(len(d.pieces)) if " ".join(d.pieces[i:]) == unsaid), None)


def make_whiteboard(cfg: Config) -> Whiteboard | None:
    """Add the `board` route from config.yaml's `whiteboard:` section. On unless switched off."""
    s = cfg.raw.get("whiteboard") or {}
    if not s.get("enabled", True):
        cfg.routes.pop(ROUTE, None)
        return None
    claude = s.get("claude") or {}
    cfg.routes[ROUTE] = Route(ROUTE, DESCRIPTION, str(s.get("model", "gpt-6.2-sol")), str(s.get("effort", "low")), ack=ACK, fast=bool(s.get("fast", True)),
                              claude_model=str(claude.get("model", "opus")), claude_effort=str(claude.get("effort", "low")), prefer=str(s.get("prefer", "claude")))
    return Whiteboard()
