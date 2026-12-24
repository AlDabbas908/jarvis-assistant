"""A drawing on the whiteboard: named parts made of a few simple marks, on a board WIDTH by HEIGHT with y going down.

The kinds of diagram (economics.py, graphs.py, forces.py, process.py) work out where everything goes and add it here. The
page (hud/static/board.js) only draws what it is given, so what is on the screen is what was worked out and tested here.
Labels are placed last, each where it is clear of the lines and of the other labels.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

WIDTH, HEIGHT = 1000, 640
SIZE = 25  # of a label
# What a mark is, which is what its colour says. board.js has the colours themselves.
INKS = ("axis", "guide", "demand", "supply", "other", "point", "good", "bad", "plain")


class CantDraw(ValueError):
    """The plan doesn't make a right drawing. The message is for the model that wrote it."""


def number(v: float, places: int = 3) -> str:
    """A figure as he would write it: three significant ones, and never "4.0" or "-0"."""
    if not math.isfinite(v):
        raise CantDraw(f"{v} is not a number that can be shown")
    if abs(v) < 1e-9:
        return "0"
    if abs(v) >= 10 ** places:
        return f"{v:,.0f}"
    if abs(v) < 0.001:
        return f"{v:.2e}"
    said = f"{v:.{max(0, places - 1 - math.floor(math.log10(abs(v))))}f}"
    return said.rstrip("0").rstrip(".") if "." in said else said


def wide(text: str, size: float = SIZE) -> float:
    """About how wide `text` is once written ("_" starts a subscript, and isn't written)."""
    total = 0.0
    for i, bit in enumerate(re.split(r"_(\w+)", text)):
        total += sum(0.3 if c in "iljtf.,;:'|()I1 " else 0.86 if c in "mwMW@%" else 0.68 if c.isupper() else 0.55 for c in bit) * size * (0.7 if i % 2 else 1)
    return total


@dataclass
class _Label:
    part: str
    text: str
    x: float
    y: float
    ink: str
    prefer: tuple
    size: float
    gap: float


@dataclass
class Scene:
    title: str = ""
    marks: list[dict] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)       # in the order they were made; the first is there from the start
    values: dict[str, float] = field(default_factory=dict)  # what was worked out, for the claims and the {figures} in what he says
    units: dict[str, str] = field(default_factory=dict)
    given: set = field(default_factory=set)              # figures the plan itself was given, which he may say
    needs: dict[str, tuple] = field(default_factory=dict)  # part -> those that have to be up before it
    extra: set = field(default_factory=set)              # parts that are only drawn if they are talked about
    _labels: list[_Label] = field(default_factory=list)
    _boxes: list[tuple] = field(default_factory=list)    # what labels have to stay clear of, besides the lines

    # ---------- marks ----------
    def _add(self, part: str, **mark):
        if part not in self.parts:
            self.parts.append(part)
        self.marks.append({"part": part, **mark})

    def line(self, part: str, points, ink: str = "plain", dash: bool = False, w: float = 3.5):
        pts = [[round(x, 1), round(y, 1)] for x, y in points]
        if len(pts) > 1:
            self._add(part, t="line", pts=pts, ink=ink, w=w, **({"dash": True} if dash else {}))

    def arrow(self, part: str, start, end, ink: str = "point", both: bool = False, w: float = 3.5):
        self._add(part, t="arrow", pts=[[round(v, 1) for v in start], [round(v, 1) for v in end]], ink=ink, w=w, **({"both": True} if both else {}))

    def area(self, part: str, points, ink: str = "good"):
        self._add(part, t="area", pts=[[round(x, 1), round(y, 1)] for x, y in points], ink=ink)

    def dot(self, part: str, x: float, y: float, ink: str = "point", r: float = 7):
        self._add(part, t="dot", x=round(x, 1), y=round(y, 1), r=r, ink=ink)

    def shape(self, part: str, points, ink: str = "plain"):
        """A closed outline, filled so that what is behind it doesn't show."""
        self._add(part, t="shape", pts=[[round(x, 1), round(y, 1)] for x, y in points], ink=ink)
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self._boxes.append((min(xs), min(ys), max(xs), max(ys), part))

    def write(self, part: str, text: str, x: float, y: float, ink: str = "plain", at: str = "middle", size: float = SIZE, turn: bool = False):
        """Words in a fixed place. y is their middle; at: start, middle or end; turn: up the side of an axis."""
        self._add(part, t="text", x=round(x, 1), y=round(y, 1), s=text, ink=ink, at=at, size=size, **({"turn": True} if turn else {}))
        w, h = wide(text, size), size
        if turn:
            self._boxes.append((x - h / 2, y - w / 2, x + h / 2, y + w / 2, part))
        else:
            left = {"start": x, "middle": x - w / 2, "end": x - w}[at]
            self._boxes.append((left, y - h / 2, left + w, y + h / 2, part))

    def label(self, part: str, text: str, x: float, y: float, ink: str = "plain", prefer: str = "ne e se n s nw w sw", size: float = SIZE, gap: float = 14):
        """Words beside the point (x, y), wherever there is room. prefer: the sides to try, best first."""
        self._labels.append(_Label(part, text, x, y, ink, tuple(prefer.split()), size, gap))
        if part not in self.parts:
            self.parts.append(part)

    # ---------- at the end ----------
    def finish(self, parts=None) -> "Scene":
        """Leave out all but `parts` (None: keep everything), and put the labels where they can be read."""
        if parts is not None:
            self.marks = [m for m in self.marks if m["part"] in parts]
            self._labels = [la for la in self._labels if la.part in parts]
            self._boxes = [b for b in self._boxes if b[4] in parts]
        lines = []
        for m in self.marks:
            if m["t"] in ("line", "arrow"):
                lines += [(a, b, 1.0 if m["ink"] != "guide" else 0.5) for a, b in zip(m["pts"], m["pts"][1:])]
        dots = [(m["x"] - m["r"], m["y"] - m["r"], m["x"] + m["r"], m["y"] + m["r"]) for m in self.marks if m["t"] == "dot"]
        for la in self._labels:
            w, h = wide(la.text, la.size), la.size * 1.04
            best, cost = None, math.inf
            for far, reach in enumerate((1, 1.9, 3, 4.4, 6)):
                for rank, side in enumerate(la.prefer):
                    dx = ("e" in side) - ("w" in side)
                    dy = ("s" in side) - ("n" in side)
                    g = la.gap * reach * (0.75 if dx and dy else 1)
                    cx, cy = la.x + dx * (g + w / 2), la.y + dy * (g + h / 2)
                    box = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                    c = far * 1.6 + rank * 0.35
                    if box[0] < 2 or box[1] < 2 or box[2] > WIDTH - 2 or box[3] > HEIGHT - 2:
                        c += 60
                    c += sum(30 for b in self._boxes if _over(box, b)) + sum(14 for b in dots if _over(box, b))
                    c += sum(5 * k for a, b, k in lines if _crosses(a, b, box))
                    if c < cost:
                        best, cost = (cx, cy, box), c
            cx, cy, box = best
            self.marks.append({"part": la.part, "t": "text", "x": round(cx, 1), "y": round(cy, 1), "s": la.text, "ink": la.ink, "at": "middle", "size": la.size, "free": True})
            self._boxes.append((*box, la.part))
        self._labels = []
        return self

    def as_json(self) -> dict:
        return {"w": WIDTH, "h": HEIGHT, "marks": self.marks}


def _over(a, b, by: float = 1) -> bool:
    return a[0] < b[2] - by and b[0] < a[2] - by and a[1] < b[3] - by and b[1] < a[3] - by


def _crosses(a, b, box) -> bool:
    """Whether the line from a to b goes through the box."""
    (x0, y0), (x1, y1) = a, b
    lo, hi = 0.0, 1.0
    for p, q in ((x0 - x1, x0 - box[0]), (x1 - x0, box[2] - x0), (y0 - y1, y0 - box[1]), (y1 - y0, box[3] - y0)):
        if abs(p) < 1e-9:
            if q < 0:
                return False
        elif p < 0:
            lo = max(lo, q / p)
        else:
            hi = min(hi, q / p)
    return lo <= hi


class Axes:
    """The two axes of a graph, and where a point on it is on the board."""
    LEFT, RIGHT, TOP, BOTTOM = 105, 890, 45, 545

    def __init__(self, scene: Scene, x: tuple[float, float] = (0, 10), y: tuple[float, float] = (0, 10)):
        self.scene, self.x, self.y = scene, x, y

    def X(self, v: float) -> float:
        return self.LEFT + (v - self.x[0]) / (self.x[1] - self.x[0]) * (self.RIGHT - self.LEFT)

    def Y(self, v: float) -> float:
        return self.BOTTOM - (v - self.y[0]) / (self.y[1] - self.y[0]) * (self.BOTTOM - self.TOP)

    def at(self, x: float, y: float) -> tuple[float, float]:
        return self.X(x), self.Y(y)

    def draw(self, x_name: str, y_name: str, part: str = "axes"):
        """Both axes, which cross at 0 where 0 is on them, with their names at the ends."""
        s = self.scene
        across, up = self.Y(min(max(0, self.y[0]), self.y[1])), self.X(min(max(0, self.x[0]), self.x[1]))
        s.arrow(part, (self.LEFT, across), (self.RIGHT + 25, across), "axis", w=3)
        s.arrow(part, (up, self.BOTTOM), (up, self.TOP - 25), "axis", w=3)
        s.write(part, x_name, (self.LEFT + self.RIGHT) / 2, HEIGHT - 22, "axis", size=24)
        s.write(part, y_name, 20, (self.TOP + self.BOTTOM) / 2, "axis", size=24, turn=True)

    def straight(self, a: float, b: float, lo: float | None = None, hi: float | None = None) -> list[tuple[float, float]]:
        """The ends, in values, of y = a + bx, inside the axes."""
        lo, hi = self.x[0] if lo is None else lo, self.x[1] if hi is None else hi
        if b:
            ends = sorted((edge - a) / b for edge in self.y)
            lo, hi = max(lo, ends[0]), min(hi, ends[1])
        return [(lo, a + b * lo), (hi, a + b * hi)]
