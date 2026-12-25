"""What comes out of an experiment: its figures, its graphs and a drawing that moves. Everything that is seen is worked out in Python, where it is tested;
the page (hud/static/lab.js) only plays it.

`series` holds what changes, one value for each moment of `t`. In a mark, a place is a number, or [name, k, c] for k times that series, plus c.
The drawing is WIDTH by HEIGHT with y going down, like the whiteboard's.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .units import nice, shown, unit

WIDTH, HEIGHT = 1000, 500
MOMENTS = 121


class Impossible(ValueError):
    """What was asked for can't be, or this model can't show it. The message is for the user."""


@dataclass
class Size:
    """One thing that can be changed. value None: it follows from the others, until it is set."""
    key: str
    name: str
    kind: str
    value: float | None
    lo: float
    hi: float
    words: str                 # what it may be called, as a pattern
    more: str = ""             # and its own words for more of it, and for less
    less: str = ""
    step: float = 1.25         # what one press on + does
    whole: bool = False
    first: float = 1.0         # what one press on + makes of 0

    @property
    def said(self) -> str:
        """Every way of naming it, as a pattern: what stands beside it on the card first."""
        return rf"(?:the )?{re.escape(self.name.lower())}|{self.words}"


@dataclass
class Choice:
    """One of a few ways. options: key -> (name, how it may be said, what he says of it)."""
    key: str
    name: str
    value: str
    options: dict[str, tuple[str, str, str]]


@dataclass
class Figure:
    key: str
    name: str
    kind: str
    value: float
    noun: str = ""   # how he calls it: "the sag"
    text: str = ""   # instead of the value, for what isn't one

    def shown(self) -> str:
        return self.text or shown(self.kind, self.value)


def _short(v: float) -> float:
    return float(f"{v:.5g}")


@dataclass
class Result:
    said: str                                              # what it comes to, in a sentence
    main: tuple                                            # the figures to talk about when something is changed, by their keys
    figures: list[Figure] = field(default_factory=list)
    t: list[float] = field(default_factory=lambda: [0.0, 1.0])
    lasts: float = 4.0                                     # seconds on the screen
    after: str = "again"                                   # "again" starts over after a moment, "round" at once, "hold" stays
    clock: str = ""                                        # what the time on the screen is, "" for none
    series: dict[str, list[float]] = field(default_factory=dict)
    marks: list[dict] = field(default_factory=list)
    graphs: list[dict] = field(default_factory=list)
    assumes: list[str] = field(default_factory=list)       # what this model leaves out. The first is said aloud
    works: list[str] = field(default_factory=list)         # the formulas, with the figures in them
    how: str = ""                                          # and the same, to be said
    warns: str = ""                                        # why the figures are not to be trusted, or what would happen really
    note: str = ""                                         # under the drawing: what isn't to scale
    found: dict[str, float] = field(default_factory=dict)  # the sizes that followed from the others
    scale: dict[str, float] = field(default_factory=dict)  # how large what is drawn is, kept from one change to the next

    def __getitem__(self, key: str) -> float:
        return next(f.value for f in self.figures if f.key == key)

    # ---------- the scale ----------
    def fit(self, key: str, needs: float, least: float = 0.3) -> float:
        """The largest value that has to fit. It stays as it was where it can, so that twice as much looks twice as much."""
        was = self.scale.get(key)
        self.scale[key] = was if was and least * was <= needs <= was * 1.0001 else nice(needs)
        return self.scale[key]

    # ---------- the drawing ----------
    def add(self, t: str, **mark):
        self.marks.append({"t": t, **{k: _tidy(v) for k, v in mark.items() if v is not None}})

    def line(self, pts, ink="plain", w=3, dash=False, fill=False, grow=None):
        self.add("line", pts=[list(p) for p in pts], ink=ink, w=w, dash=dash or None, fill=fill or None, grow=grow)

    def arrow(self, at, by, ink="force", name=None, side="e"):
        self.add("arrow", at=list(at), by=list(by), ink=ink, s=name, side=side)

    def words(self, s: str, at, ink="soft", size=24, side="c"):
        self.add("text", s=s, at=list(at), ink=ink, size=size, side=side)

    def measure(self, a, b, s: str, side="s"):
        """A length, between two ticks."""
        self.add("measure", a=list(a), b=list(b), s=s, side=side)

    def ground(self, a, b, side: int = 1):
        """A line with strokes behind it: what doesn't move."""
        self.add("ground", a=list(a), b=list(b), side=side)

    # ---------- the graphs ----------
    def graph(self, key: str, title: str, x: tuple, y: tuple, lines: list[dict], dots: list | None = None, low: bool = False, hold: bool = True):
        """x, y: (name, kind). lines: {"pts": [[x, y]...], "ink", "name"}. dots: [x, y, ink] that move along with the run. low: y goes below 0."""
        xs, ys = [p[0] for li in lines for p in li["pts"]], [p[1] for li in lines for p in li["pts"]]
        most, top = max(map(abs, xs)) or 1, max(map(abs, ys)) or 1
        X = (self.fit(f"{key}.x", most, 0.5) if hold else most)
        Y = self.fit(f"{key}.y", top)
        axes = []
        for (name, kind), hi, lo in ((x, X, 0), (y, Y, -Y if low else 0)):
            _, size, mark, _ = unit(kind, hi)
            axes.append({"name": name, "unit": mark, "size": size, "lo": lo, "hi": _short(hi)})
        self.graphs.append({"key": key, "title": title, "x": axes[0], "y": axes[1], "dots": _tidy(dots or []),
                            "lines": [{"ink": li.get("ink", "plain"), "name": li.get("name", ""), "pts": [[_short(a), _short(b)] for a, b in li["pts"]], **({"dash": True} if li.get("dash") else {})} for li in lines]})

    def drawn(self) -> dict:
        """For the page."""
        return {"w": WIDTH, "h": HEIGHT, "t": [_short(v) for v in self.t], "lasts": self.lasts, "after": self.after, "clock": (lambda u: {"size": u[1], "unit": u[2]})(unit(self.clock, self.t[-1])) if self.clock else None,
                "series": {k: [_short(v) for v in s] for k, s in self.series.items()}, "marks": self.marks, "graphs": self.graphs, "note": self.note}


def _tidy(v):
    if isinstance(v, bool) or v is None or isinstance(v, (str, int)):
        return v
    if isinstance(v, float):
        if not math.isfinite(v):
            raise Impossible("That goes further than I can draw.")
        return _short(v)
    return [_tidy(x) for x in v]


def moments(lasts: float, n: int = MOMENTS) -> list[float]:
    return [lasts * i / (n - 1) for i in range(n)]


@dataclass
class Experiment:
    key: str
    title: str
    noun: str                         # "the beam"
    sizes: list[Size]
    run: object                       # run(values, scale, before) -> Result
    names: str                        # asked for like this, it is meant: a pattern
    loose: str                        # only with "simulate" or "in the lab" in front
    choices: list[Choice] = field(default_factory=list)
    about: str = ""                   # one line in the list
    sets: list[tuple] = field(default_factory=list)  # words that stand for sizes: (pattern, {size: value}, how he says it, the button's name or "")
    follows: dict[str, object] = field(default_factory=dict)  # choice -> what else changes with it: f(values, what it was)

    def size(self, key: str) -> Size:
        return next(s for s in self.sizes if s.key == key)

    def start(self) -> dict:
        return {**{s.key: s.value for s in self.sizes}, **{c.key: c.value for c in self.choices}}
