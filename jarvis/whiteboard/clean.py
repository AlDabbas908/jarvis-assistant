"""A clean copy of something the user drew by hand (sketch.py). The model says what is on it, in lines of text with about where each
thing is, and this does what a ruler would: what nearly lines up does, ends that nearly meet do, boxes of about one size are one size,
their words fit, and arrows run from edge to edge and round what is in the way.

Places are given across 0 to 100 and down 0 to 64, as on the picture. On the board that is ten times as much.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .scene import HEIGHT, WIDTH, CantDraw, Scene, _crosses, wide

K = 10                         # board units in one of the model's
SIZE, SMALLEST = 25, 18        # of words
MOST_LINES, MOST_POINTS, MOST_WORDS = 80, 40, 90
EDGE = 14                      # nothing is nearer to the edge of the board
INK = {"white": "plain", "black": "plain", "blue": "demand", "red": "supply", "green": "good", "purple": "other", "gold": "point", "yellow": "point", "orange": "point", "grey": "guide", "gray": "guide"}
PARTS = ("resistor", "cell", "battery", "lamp", "switch", "ammeter", "voltmeter", "capacitor", "diode", "spring")

ABOUT = f"""  Lines of setup, each one thing. X runs from 0 at the left to 100 at the right, Y from 0 at the top DOWN to 64 at the bottom. Give each thing about the place it has in the sketch, using the whole board. Never mind small unevenness: what nearly lines up is lined up, and ends that nearly meet are joined, for you.
  - box NAME at X Y size W H: words          X Y is the middle. Also "pill" (round ends), "ellipse" and "diamond". The words may be left out
    At most 8 of them one below another, or 5 beside each other: a longer row goes back the other way next to it
  - circle NAME at X Y radius R: words
  - shape NAME X Y, X Y, X Y: words          any other closed outline, by its corners
  - NAME -> NAME: words                      an arrow from one of those to another, edge to edge. "NAME - NAME" is a plain line and "NAME <-> NAME" points both ways. Always use this to join two of them, never "arrow"
  - line X Y, X Y, ...: words                straight pieces. "arrow X Y, X Y: words" has its point at the last place, "curve X Y, X Y, ..." runs smoothly through 3 or more
  - area X Y, X Y, X Y: words                a shaded part
  - angle at X Y between X Y and X Y: words  marks an angle: its corner, then a place on each arm. "right angle at ..." is the square one
  - dot X Y: words                           a point and its name
  - text X Y: words                          words by themselves, X Y is their middle
  - axes X Y size W H: name across | name up      the two axes of a graph. X Y is where they cross, W and H how far they run
  - PART X Y to X Y: words                   a circuit's {", ".join(PARTS)}, drawn as the standard symbol on the wire between two places. The other wires are lines
  Before the colon any of them can end in a colour ({", ".join(k for k in INK if k not in ("black", "yellow", "gray"))}) and "dashed". NAME is a short word with no spaces. "_" makes a subscript: "F_net"."""

_N = r"(-?\d+(?:\.\d+)?)"
_XY = rf"{_N},? {_N}"
_NAME = r"([A-Za-z]\w*)"
_SHAPE = re.compile(rf"(box|pill|ellipse|diamond) {_NAME} at {_XY} size {_XY}", re.I)
_CIRCLE = re.compile(rf"circle {_NAME} at {_XY} radius {_N}", re.I)
_CLOSED = re.compile(rf"shape {_NAME} (.+)", re.I)
_JOIN = re.compile(rf"{_NAME} ?(<->|->|<-|--?) ?{_NAME}")
_RUN = re.compile(r"(line|arrow|curve|area) (.+)", re.I)
_ANGLE = re.compile(rf"(right )?angle at {_XY} between {_XY} and {_XY}", re.I)
_SPOT = re.compile(rf"(dot|text) (?:at )?{_XY}", re.I)
_AXES = re.compile(rf"axes (?:at )?{_XY} size {_XY}", re.I)
_PART = re.compile(rf"({'|'.join(PARTS)}) {_XY} to {_XY}", re.I)
_STYLE = re.compile(rf"(.+?),? (dashed|dotted|{'|'.join(INK)})", re.I)


@dataclass
class _Thing:
    """Something with a name, an outline and words in it."""
    kind: str
    name: str
    x: float
    y: float
    w: float   # half as wide as it is
    h: float
    words: str
    ink: str
    dash: bool
    corners: list = field(default_factory=list)  # of a "shape", from its middle
    size: float = SIZE
    rows: list = field(default_factory=list)

    @property
    def round(self) -> bool:
        return self.kind in ("circle", "ellipse")

    def box(self) -> tuple:
        return self.x - self.w, self.y - self.h, self.x + self.w, self.y + self.h

    def outline(self) -> list[tuple[float, float]]:
        x, y, w, h = self.x, self.y, self.w, self.h
        if self.round:
            return [(x + w * math.cos(i * math.pi / 32), y + h * math.sin(i * math.pi / 32)) for i in range(64)]
        if self.kind == "diamond":
            return [(x, y - h), (x + w, y), (x, y + h), (x - w, y)]
        if self.kind == "shape":
            return [(x + a, y + b) for a, b in self.corners]
        r = min(w, h) * (1 if self.kind == "pill" else 0) or min(w, h, 26) * 0.38
        out = []
        for cx, cy, start in ((x + w - r, y - h + r, -90), (x + w - r, y + h - r, 0), (x - w + r, y + h - r, 90), (x - w + r, y - h + r, 180)):
            out += [(cx + r * math.cos(math.radians(start + d)), cy + r * math.sin(math.radians(start + d))) for d in range(0, 91, 15)]
        return out

    def room(self, h: float | None = None) -> tuple[float, float]:
        """How wide and how tall its words may be."""
        k = {"circle": 0.74, "ellipse": 0.74, "diamond": 0.56, "shape": 0.7}.get(self.kind, 1)
        return max(30, 2 * self.w * k - 18), 2 * (h or self.h) * k - 8

    def edge(self, towards: tuple[float, float]) -> tuple[float, float]:
        """Where a line from its middle to `towards` leaves it."""
        pts, far = self.outline(), None
        dx, dy = towards[0] - self.x, towards[1] - self.y
        for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
            ex, ey = bx - ax, by - ay
            d = dx * ey - dy * ex
            if abs(d) < 1e-9:
                continue
            t, u = ((ax - self.x) * ey - (ay - self.y) * ex) / d, ((ax - self.x) * dy - (ay - self.y) * dx) / d
            if t > 0 and -1e-6 <= u <= 1 + 1e-6 and (far is None or t > far):
                far = t
        return (self.x + dx * far, self.y + dy * far) if far is not None else (self.x, self.y)


def _wrap(text: str, room: float, size: float) -> list[str]:
    rows = [""]
    for word in text.split():
        if rows[-1] and wide(f"{rows[-1]} {word}", size) > room:
            rows.append(word)
        else:
            rows[-1] = f"{rows[-1]} {word}".strip()
    return rows


def _points(said: str, least: int, line: str) -> list[list[float]]:
    out = []
    for one in re.split(r"\s*[,;]\s*", said.strip(" ,;")):
        m = re.fullmatch(rf"{_N} {_N}", one)
        if not m:
            raise CantDraw(f"{one!r} in {line!r} should be two numbers: across, then down")
        out.append([float(m[1]) * K, float(m[2]) * K])
    if not least <= len(out) <= MOST_POINTS:
        raise CantDraw(f"{line!r} needs {least} to {MOST_POINTS} places")
    return out


def _tiny(pts: list) -> bool:
    """A tick on a line or an arrowhead: too small to be made level without losing its shape."""
    return max(math.dist(a, b) for a in pts for b in pts) < 5 * K


def _together(values: list[float], near: float) -> dict[float, float]:
    """Values that nearly agree, each with the one they all become. A row of them never drifts further than `near`."""
    out, group = {}, []
    for v in sorted(set(values)) + [math.inf]:
        if group and v - group[0] > near:
            middle = sum(group) / len(group)
            out.update({g: middle for g in group})
            group = []
        group.append(v)
    return out


def _even(things: list[_Thing], along: str, across: str):
    """Three or more in a row, about evenly apart, become evenly apart."""
    rows: dict[float, list] = {}
    for t in things:
        rows.setdefault(round(getattr(t, across), 1), []).append(t)
    for row in rows.values():
        row.sort(key=lambda t: getattr(t, along))
        gaps = [getattr(b, along) - getattr(a, along) for a, b in zip(row, row[1:])]
        if len(gaps) > 1 and min(gaps) > 0 and max(gaps) < 1.35 * min(gaps):
            first, step = getattr(row[0], along), sum(gaps) / len(gaps)
            for i, t in enumerate(row):
                setattr(t, along, first + i * step)


def _holds(a: _Thing, b: _Thing) -> bool:
    p, q = a.box(), b.box()
    return a is not b and p[0] <= q[0] and p[1] <= q[1] and p[2] >= q[2] and p[3] >= q[3] and a.w * a.h > b.w * b.h


def _lap(a: _Thing, b: _Thing, by: float = 4) -> bool:
    p, q = a.box(), b.box()
    return p[0] < q[2] - by and q[0] < p[2] - by and p[1] < q[3] - by and q[1] < p[3] - by


class _Copy:
    def __init__(self):
        self.things: dict[str, _Thing] = {}
        self.joins: list = []    # from, how, to, words, ink, dashed
        self.runs: list = []     # line, arrow, curve, area or a circuit's part: kind, points, words, ink, dashed
        self.spots: list = []    # dot or text
        self.angles: list = []
        self.axes: list = []

    # ---------- what is written ----------
    def read(self, line: str):
        head, _, words = line.partition(":")
        head, words = re.sub(r"\s+", " ", head).strip(), re.sub(r"\s+", " ", words).strip()
        if len(words) > MOST_WORDS:
            raise CantDraw(f"the words in {line[:60]!r} are too long: {MOST_WORDS} letters at most")
        ink, dash = "", False
        while not _JOIN.fullmatch(head) and (m := _STYLE.fullmatch(head)):  # and not "red -> white", which are names
            head = m[1]
            if m[2].lower() in INK:
                ink = INK[m[2].lower()]
            else:
                dash = True
        if m := _SHAPE.fullmatch(head):
            self._new(_Thing(m[1].lower(), m[2], *(float(v) * K for v in m.groups()[2:4]), *(float(v) * K / 2 for v in m.groups()[4:]), words, ink, dash), line)
        elif m := _CIRCLE.fullmatch(head):
            self._new(_Thing("circle", m[1], float(m[2]) * K, float(m[3]) * K, float(m[4]) * K, float(m[4]) * K, words, ink, dash), line)
        elif m := _CLOSED.fullmatch(head):
            self._new(_Thing("shape", m[1], 0, 0, 1, 1, words, ink, dash, corners=_points(m[2], 3, line)), line)
        elif m := _ANGLE.fullmatch(head):
            v = [float(x) * K for x in m.groups()[1:]]
            self.angles.append((bool(m[1]), [v[:2], v[2:4], v[4:]], words, ink))
        elif m := _AXES.fullmatch(head):
            x, y, w, h = (float(v) * K for v in m.groups())
            if min(w, h) < 5 * K:
                raise CantDraw(f"the axes in {line!r} are too short to see")
            names = [n.strip() for n in words.split("|")] + [""]
            self.axes.append((x, y, w, h, names[0], names[1]))
        elif m := _SPOT.fullmatch(head):
            if m[1].lower() == "text" and not words:
                raise CantDraw(f"{line!r} has no words")
            self.spots.append([m[1].lower(), float(m[2]) * K, float(m[3]) * K, words, ink])
        elif m := _PART.fullmatch(head):
            v = [float(x) * K for x in m.groups()[1:]]
            self.runs.append([m[1].lower(), [v[:2], v[2:]], words, ink, dash])
        elif m := _RUN.fullmatch(head):
            kind = m[1].lower()
            self.runs.append([kind, _points(m[2], {"curve": 3, "area": 3}.get(kind, 2), line), words, ink, dash])
        elif m := _JOIN.fullmatch(head):
            a, how, b = m.groups()
            self.joins.append((b, "->", a, words, ink, dash) if how == "<-" else (a, how, b, words, ink, dash))
        else:
            raise CantDraw(f"can't read the line {line[:120]!r}")

    def _new(self, t: _Thing, line: str):
        if t.name in self.things:
            raise CantDraw(f"two things are called {t.name}")
        if t.kind != "shape" and not (8 <= t.w <= WIDTH and 8 <= t.h <= HEIGHT):
            raise CantDraw(f"the size in {line!r} can't be right")
        self.things[t.name] = t

    # ---------- the ruler ----------
    def tidy(self):
        self._fill_board()
        ends = [p for kind, pts, *_ in self.runs if not _tiny(pts) for p in (pts if kind not in ("curve",) else (pts[0], pts[-1]))]
        ends += [p for _, pts, *_ in self.angles for p in pts] + [c for t in self.things.values() if t.corners and not _tiny(t.corners) for c in t.corners]
        for i in (0, 1):  # what nearly meets, or is nearly level, is
            known = _together([p[i] for p in ends], 1.5 * K)
            for p in ends:
                p[i] = known[p[i]]
        for t in self.things.values():
            if t.corners:
                x0, y0, x1, y1 = (f(c[i] for c in t.corners) for f, i in ((min, 0), (min, 1), (max, 0), (max, 1)))
                t.x, t.y, t.w, t.h = (x0 + x1) / 2, (y0 + y1) / 2, max(1, (x1 - x0) / 2), max(1, (y1 - y0) / 2)
                t.corners = [(a - t.x, b - t.y) for a, b in t.corners]
        plain = [t for t in self.things.values() if t.kind != "shape"]
        for a, near in (("x", 3 * K), ("y", 3 * K)):
            known = _together([getattr(t, a) for t in plain], near)
            for t in plain:
                setattr(t, a, known[getattr(t, a)])
        for kind in {t.kind for t in plain}:
            same = [t for t in plain if t.kind == kind]
            for a in ("w", "h"):
                values = sorted({getattr(t, a) for t in same})
                group: list = []
                for v in values + [math.inf]:
                    if group and v > group[0] * 1.3:
                        for t in same:
                            if getattr(t, a) in group:
                                setattr(t, a, group[-1])
                        group = []
                    group.append(v)
            if kind == "circle":
                for t in same:
                    t.w = t.h = max(t.w, t.h)
        _even(plain, "x", "y")
        _even(plain, "y", "x")
        self._gaps()
        self._words()
        self._apart()

    def _fill_board(self):
        """A small drawing in a corner is made as large as fits, and put in the middle."""
        xs, ys = [], []
        for t in self.things.values():
            pts = t.corners or [t.box()[:2], t.box()[2:]]
            xs += [p[0] for p in pts]
            ys += [p[1] for p in pts]
        loose = [p for _, pts, *_ in self.runs for p in pts] + [p for _, pts, *_ in self.angles for p in pts]
        for p in loose:
            xs.append(p[0])
            ys.append(p[1])
        for _, x, y, words, _ in self.spots:
            half = min(wide(words, SIZE) / 2, 200)
            xs += [x - half, x + half]
            ys += [y - 16, y + 16]
        for x, y, w, h, *_ in self.axes:
            xs += [x - 45, x + w + 10]
            ys += [y - h - 10, y + 50]
        if not xs:
            raise CantDraw("there is nothing on it")
        if min(xs) < -60 or max(xs) > WIDTH + 60 or min(ys) < -60 or max(ys) > HEIGHT + 60:
            raise CantDraw("something is off the board: X goes from 0 to 100 and Y from 0 to 64")
        wide_, tall = max(max(xs) - min(xs), 1), max(max(ys) - min(ys), 1)
        k = min(1.7, (WIDTH - 90) / wide_, (HEIGHT - 80) / tall)
        k = 1 if 1 <= k < 1.12 else k
        ox, oy = WIDTH / 2 - k * (min(xs) + max(xs)) / 2, HEIGHT / 2 - k * (min(ys) + max(ys)) / 2

        def put(p):
            p[0], p[1] = p[0] * k + ox, p[1] * k + oy
        for p in loose + [c for t in self.things.values() for c in t.corners]:
            put(p)
        for t in self.things.values():
            t.x, t.y, t.w, t.h = t.x * k + ox, t.y * k + oy, t.w * k, t.h * k
        for s in self.spots:
            s[1], s[2] = s[1] * k + ox, s[2] * k + oy
        self.axes = [(x * k + ox, y * k + oy, w * k, h * k, *names) for x, y, w, h, *names in self.axes]

    def _gaps(self):
        """Many boxes one after another get lower, or narrower, so that there is room for the arrows between them."""
        for along, across, half, other in (("y", "x", "h", "w"), ("x", "y", "w", "h")):
            k = 1.0
            for a, _, b, *_ in self.joins:
                p, q = self.things.get(a), self.things.get(b)
                if p is None or q is None or p is q or "shape" in (p.kind, q.kind) or abs(getattr(p, across) - getattr(q, across)) > getattr(p, other) + getattr(q, other):
                    continue
                k = min(k, (abs(getattr(p, along) - getattr(q, along)) - 36) / (getattr(p, half) + getattr(q, half)))
            if 0.25 < k < 1:
                for t in self.things.values():
                    if t.kind in ("box", "pill", "ellipse", "diamond") and not any(_holds(t, o) for o in self.things.values()):
                        setattr(t, half, getattr(t, half) * k)

    def _words(self):
        """Smaller letters first, then a larger outline, until what is written in each fits. What holds others has its name at the top."""
        for t in self.things.values():
            if not t.words or any(_holds(t, o) for o in self.things.values()):
                t.rows = [t.words] if t.words else []
                continue
            for grow in (1, 1.12, 1.25, 1.4, 1.6, 1.85, 2.2):
                w, h = t.w, t.h
                if t.kind != "shape":
                    t.w, t.h = t.w * grow, t.h * grow
                room, tall = t.room()
                size = next((s for s in (SIZE, 22, 20, SMALLEST) for rows in [_wrap(t.words, room, s)] if len(rows) * s * 1.2 <= tall and max(wide(r, s) for r in rows) <= room), None)
                if size or t.kind == "shape":
                    t.size = size or SMALLEST
                    t.rows = _wrap(t.words, room, t.size)
                    break
                t.w, t.h = w, h
            else:
                raise CantDraw(f"the words in {t.name} don't fit it: fewer words, or a larger {t.kind}")
        for t in self.things.values():  # what grew may stick out
            t.x = min(max(t.x, EDGE + t.w), WIDTH - EDGE - t.w) if 2 * t.w < WIDTH - 2 * EDGE else WIDTH / 2
            t.y = min(max(t.y, EDGE + t.h), HEIGHT - EDGE - t.h) if 2 * t.h < HEIGHT - 2 * EDGE else HEIGHT / 2

    def _apart(self):
        """Two that are joined, or have words in them, must not lie over each other. Circles may: that is how sets are drawn."""
        them = [t for t in self.things.values() if t.kind != "shape"]
        for i, a in enumerate(them):
            for b in them[i + 1:]:
                if (a.round and b.round) or _holds(a, b) or _holds(b, a) or not _lap(a, b) or not (a.words and b.words):
                    continue
                raise CantDraw(f"{a.name} and {b.name} lie over each other once their words fit: put them further apart, or use fewer words")

    # ---------- the board ----------
    def scene(self) -> Scene:
        s = Scene()
        s.parts.append("board")
        things = list(self.things.values())
        for i, (x, y, w, h, across, up) in enumerate(self.axes):
            part = f"axes{i + 1}"
            s.arrow(part, (x, y), (x + w, y), "axis", w=3)
            s.arrow(part, (x, y), (x, y - h), "axis", w=3)
            if across:
                s.write(part, across, min(max(x + w / 2, wide(across, 23) / 2 + 6), WIDTH - wide(across, 23) / 2 - 6), min(y + 32, HEIGHT - 14), "axis", size=23)
            if up:
                s.write(part, up, max(x - 32, 16), y - h / 2, "axis", size=23, turn=True)
        for t in sorted(things, key=lambda t: -t.w * t.h):
            pts, ink = t.outline(), t.ink or "plain"
            under = [o for o in things if o is not t and (_holds(t, o) or t.round and o.round and _lap(t, o))]
            if under or t.dash or t.kind == "shape" or not t.words:  # what is behind or inside it is still to be seen
                s.line(t.name, pts + pts[:1], ink, dash=t.dash, w=3)
            else:
                s.shape(t.name, pts, ink)
            if any(_holds(t, o) for o in under):
                s.write(t.name, t.words, t.x, t.y - t.h + 24, ink, size=22) if t.words else None
            elif under and t.words:  # in the part of the circle that is its own
                ox, oy = sum(t.x - o.x for o in under), sum(t.y - o.y for o in under)
                d = math.hypot(ox, oy) or 1
                self._write(s, t, t.x + ox / d * t.w * 0.34, t.y + oy / d * t.h * 0.34, ink)
            else:
                self._write(s, t, t.x, t.y, ink)
        for i, (kind, pts, words, ink, dash) in enumerate(self.runs):
            self._run(s, f"{kind}{i + 1}", kind, [tuple(p) for p in pts], words, ink, dash)
        for i, (right, pts, words, ink) in enumerate(self.angles):
            self._angle(s, f"angle{i + 1}", right, pts, words, ink or "point")
        for i, j in enumerate(self.joins):
            self._join(s, f"join{i + 1}", *j, nth=sum((a, b) == (j[0], j[2]) for a, _, b, *_ in self.joins[:i]))
        for i, (kind, x, y, words, ink) in enumerate(self.spots):
            if kind == "dot":
                s.dot(f"dot{i + 1}", x, y, ink or "point")
                if words:
                    s.label(f"dot{i + 1}", words, x, y, ink or "plain")
            else:
                self._text(s, f"text{i + 1}", x, y, words, ink or "plain")
        s.finish()
        outside = [m["s"] for m in s.marks if m["t"] == "text" and not m.get("turn") and wide(m["s"], m["size"]) > WIDTH - 10]
        if outside:
            raise CantDraw(f"the words {outside[0][:40]!r} are wider than the board: put them on two lines, or use fewer")
        s.parts = list(dict.fromkeys([p for p in s.parts if p != "board" and any(m["part"] == p for m in s.marks)]))
        return s

    @staticmethod
    def _write(s: Scene, t: _Thing, x: float, y: float, ink: str):
        for i, row in enumerate(t.rows):
            s.write(t.name, row, x, y + (i - (len(t.rows) - 1) / 2) * t.size * 1.2, "plain" if ink == "guide" else ink, size=t.size)

    @staticmethod
    def _text(s: Scene, part: str, x: float, y: float, words: str, ink: str):
        rows = _wrap(words, 420, SIZE)
        if len(rows) == 1:  # it moves over a little if something runs through it
            half = wide(words, SIZE) / 2
            return s.label(part, words, min(max(x, half + 6), WIDTH - half - 6), min(max(y, 18), HEIGHT - 18), ink, prefer="c n s e w ne nw se sw", gap=6)
        half = max(wide(r, SIZE) for r in rows) / 2
        for i, row in enumerate(rows):
            s.write(part, row, min(max(x, half + 6), WIDTH - half - 6), y + (i - (len(rows) - 1) / 2) * SIZE * 1.2, ink)

    def _run(self, s: Scene, part: str, kind: str, pts: list, words: str, ink: str, dash: bool):
        if kind in PARTS:
            return _symbol(s, part, kind, pts[0], pts[1], words, ink or "plain")
        if kind == "area":
            s.area(part, pts, ink or "good")
            if words:
                s.label(part, words, sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts), ink or "plain", prefer="c n s e w", gap=6)
            return
        if kind == "curve":
            pts = _smooth(pts)
        if kind == "arrow":
            if math.dist(pts[-1], pts[-2]) < 1:
                raise CantDraw("an arrow has no length")
            _arrow(s, part, pts, ink or "point", dash)
        else:
            s.line(part, pts, ink or "plain", dash=dash)
        if words and (kind == "curve" or self.axes):  # its name is at the end of it, as on a graph
            s.label(part, words, *pts[-1], ink or "plain", prefer="e ne se n s w")
        elif words:
            _beside(s, part, pts, words, ink or "plain")

    @staticmethod
    def _angle(s: Scene, part: str, right: bool, pts: list, words: str, ink: str):
        (x, y), a, b = pts
        one, two = math.atan2(a[1] - y, a[0] - x), math.atan2(b[1] - y, b[0] - x)
        turn = (two - one + math.pi) % (2 * math.pi) - math.pi
        if min(math.dist(pts[0], a), math.dist(pts[0], b)) < 5 or abs(turn) < 0.03:
            raise CantDraw("an angle needs a corner and a place along each arm")
        if right and abs(abs(turn) - math.pi / 2) > 0.21:
            raise CantDraw(f"the right angle at {x / K:.0f} {y / K:.0f} is {abs(math.degrees(turn)):.0f} degrees as you placed its arms: put the corners where it is square")
        r = min(46, 0.4 * min(math.dist(pts[0], a), math.dist(pts[0], b)))
        if right:
            r *= 0.6
            p, q = (math.cos(one) * r, math.sin(one) * r), (math.cos(two) * r, math.sin(two) * r)
            s.line(part, [(x + p[0], y + p[1]), (x + p[0] + q[0], y + p[1] + q[1]), (x + q[0], y + q[1])], ink, w=2.5)
        else:
            s.line(part, [(x + r * math.cos(one + turn * i / 16), y + r * math.sin(one + turn * i / 16)) for i in range(17)], ink, w=2.5)
        if words:
            far = r + 10 + wide(words, 23) / 2 + (6 if abs(turn) < 0.8 else 0)
            s.label(part, words, x + far * math.cos(one + turn / 2), y + far * math.sin(one + turn / 2), ink, prefer="c n s e w", size=23, gap=6)

    def _join(self, s: Scene, part: str, a: str, how: str, b: str, words: str, ink: str, dash: bool, nth: int = 0):
        """nth: how many go the same way already."""
        for n in (a, b):
            if n not in self.things:
                raise CantDraw(f"there is nothing called {n!r} to join")
        p, q = self.things[a], self.things[b]
        if p is q:
            pts = min((_loop(p, i, j) for i in (1, -1) for j in (1, -1)), key=lambda way: 9 * sum(not (4 < x < WIDTH - 4 and 4 < y < HEIGHT - 4) for x, y in way) + sum(
                any(_crosses(u, v, t.box()) for u, v in zip(way, way[1:])) for t in self.things.values() if t is not p and not _holds(t, p)))
        else:
            twin = any({x, y} == {a, b} and (x, y) != (a, b) for x, _, y, *_ in self.joins)
            others = [t for t in self.things.values() if t not in (p, q) and not _holds(t, p) and not _holds(t, q) and not _holds(p, t) and not _holds(q, t)]
            pts, cost = None, math.inf
            for i, bow in enumerate((0.16 + 0.2 * nth, 0.3 + 0.2 * nth, 0.45 + 0.2 * nth) if twin else ((0.22, 0.42), (-0.22, -0.42), (0.6, 0.8))[(nth - 1) % 3] if nth else (0, 0.22, -0.22, 0.42, -0.42, 0.7, -0.7)):
                way = _way(p, q, bow)
                through = sum(any(_crosses(u, v, t.box()) for u, v in zip(way, way[1:])) for t in others)
                off = any(not (4 < x < WIDTH - 4 and 4 < y < HEIGHT - 4) for x, y in way)
                if through * 10 + off * 9 + i * 0.1 < cost:
                    pts, cost = way, through * 10 + off * 9 + i * 0.1
            if cost >= 10:
                raise CantDraw(f"the line from {a} to {b} can't get past what is between them: move them, or join them another way")
        pts = [(min(max(x, 6), WIDTH - 6), min(max(y, 6), HEIGHT - 6)) for x, y in pts]
        if sum(math.dist(u, v) for u, v in zip(pts, pts[1:])) < 22:
            raise CantDraw(f"{a} and {b} are too close together for a line between them")
        ink = ink or ("point" if ">" in how else "plain")
        if ">" in how:
            _arrow(s, part, pts, ink, dash, both=how == "<->")
        else:
            s.line(part, pts, ink, dash=dash)
        if words:
            _beside(s, part, pts, words, ink, size=21, near=8)


def _loop(p: _Thing, i: int, j: int) -> list[tuple[float, float]]:
    """From a thing back to itself, at one of its corners. i, j: which side of it, and above or below."""
    ways = [(p.x + i * a, p.y - j * b) for a, b in ((p.w * 0.7, p.h * 1.5), (p.w * 0.7 + 14, p.h + 42), (p.w + 38, p.h + 34), (p.w + 44, p.h * 0.55), (p.w * 1.5, p.h * 0.2))]
    return _smooth([p.edge(ways[0]), *ways[1:-1], p.edge(ways[-1])])


def _way(p: _Thing, q: _Thing, bow: float) -> list[tuple[float, float]]:
    """From the edge of one to the edge of the other, straight or in a bow, with a little air at both ends."""
    if p.kind in ("box", "pill") and q.kind in ("box", "pill") and not bow:  # side by side though not quite level: straight across
        for i, (a, b, half) in enumerate((((p.y, q.y), (p.x, q.x), (p.h, q.h)), ((p.x, q.x), (p.y, q.y), (p.w, q.w)))):
            lo, hi = max(a[0] - half[0], a[1] - half[1]) + 12, min(a[0] + half[0], a[1] + half[1]) - 12
            if lo < hi and abs(b[1] - b[0]) > (p.w + q.w if i == 0 else p.h + q.h):
                at, sign = (lo + hi) / 2, 1 if b[1] > b[0] else -1
                ends = b[0] + sign * ((p.w, p.h)[i] + 5), b[1] - sign * ((q.w, q.h)[i] + 7)
                return [(e, at) if i == 0 else (at, e) for e in ends]
    dx, dy = q.x - p.x, q.y - p.y
    mid = p.x + dx / 2 - dy * bow, p.y + dy / 2 + dx * bow
    turn = (2 * mid[0] - (p.x + q.x) / 2, 2 * mid[1] - (p.y + q.y) / 2)
    a, b = p.edge(turn), q.edge(turn)

    def off(end, by):
        d = math.dist(end, turn) or 1
        return end[0] + (turn[0] - end[0]) / d * by, end[1] + (turn[1] - end[1]) / d * by
    a, b = off(a, 5), off(b, 7)
    if not bow:
        return [a, b]
    return [((1 - t) ** 2 * a[0] + 2 * t * (1 - t) * turn[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * turn[1] + t * t * b[1]) for t in (i / 20 for i in range(21))]


def _arrow(s: Scene, part: str, pts: list, ink: str, dash: bool, both: bool = False):
    if len(pts) == 2 and not dash:
        return s.arrow(part, pts[0], pts[1], ink, both=both)
    s._add(part, t="arrow", pts=[[round(x, 1), round(y, 1)] for x, y in pts], ink=ink, w=3.5, **({"both": True} if both else {}), **({"dash": True} if dash else {}))


def _beside(s: Scene, part: str, pts: list, words: str, ink: str, size: float = 23, near: float = 9):
    """Words next to the middle of a line."""
    if len(pts) > 8:
        a, b = pts[len(pts) // 2 - 1], pts[len(pts) // 2 + 1]
    else:
        a, b = max(zip(pts, pts[1:]), key=lambda e: math.dist(*e))
    flat = abs(b[0] - a[0]) > abs(b[1] - a[1]) * 1.6
    s.label(part, words, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, ink, "n s ne nw se sw" if flat else "e w ne se nw sw", size=size, gap=near)


def _smooth(pts: list, n: int = 10) -> list[tuple[float, float]]:
    out = []
    for i in range(len(pts) - 1):
        a, b, c, d = pts[max(0, i - 1)], pts[i], pts[i + 1], pts[min(len(pts) - 1, i + 2)]
        for k in range(n):
            t = k / n
            out.append(tuple(b[j] + 0.5 * t * (c[j] - a[j] + t * (2 * a[j] - 5 * b[j] + 4 * c[j] - d[j] + t * (3 * (b[j] - c[j]) + d[j] - a[j]))) for j in (0, 1)))
    return out + [tuple(pts[-1])]


def _symbol(s: Scene, part: str, kind: str, a, b, words: str, ink: str):
    """A circuit's part in the middle of its wire, as in the IB's data booklet."""
    far = math.dist(a, b)
    if far < 50:
        raise CantDraw(f"the {kind} at {a[0] / K:.0f} {a[1] / K:.0f} has no room: put its two ends further apart")
    ux, uy = (b[0] - a[0]) / far, (b[1] - a[1]) / far
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    at = lambda u, v: (mx + ux * u - uy * v, my + uy * u + ux * v)
    draw = lambda *pts, w=3.5: s.line(part, [at(*p) for p in pts], ink, w=w)
    half = {"resistor": 36, "cell": 6, "battery": 24, "capacitor": 7, "switch": 28, "diode": 17, "spring": min(80, far * 0.36)}.get(kind, 25)
    half = min(half, far * 0.42)
    draw((-far / 2, 0), (-half, 0))
    draw((half, 0), (far / 2, 0))
    tall = 24
    if kind == "resistor":
        tall = 13
        draw((-half, -13), (half, -13), (half, 13), (-half, 13), (-half, -13))
    elif kind in ("cell", "battery"):
        for u in ((-half, half - 12) if kind == "battery" else (-half,)):
            draw((u, -22), (u, 22))
            draw((u + 12, -11), (u + 12, 11), w=7)
        if kind == "battery":
            s.line(part, [at(-half + 12, 0), at(half - 12, 0)], ink, dash=True)
    elif kind == "capacitor":
        draw((-half, -22), (-half, 22))
        draw((half, -22), (half, 22))
    elif kind == "switch":
        draw((-half, 0), (half * 0.86, -22))
        for u in (-half, half):
            s.dot(part, *at(u, 0), ink, r=5)
    elif kind == "diode":
        draw((-half, -17), (-half, 17), (half, 0), (-half, -17))
        draw((half, -17), (half, 17))
    elif kind == "spring":
        tall = 15
        draw(*[(-half, 0), *((-half + (i + 0.5) * half / 5, 15 if i % 2 else -15) for i in range(10)), (half, 0)])
    else:
        draw(*[(half * math.cos(i * math.pi / 24), half * math.sin(i * math.pi / 24)) for i in range(49)])
        if kind == "lamp":
            k = half * 0.707
            draw((-k, -k), (k, k))
            draw((-k, k), (k, -k))
        else:
            s.write(part, "A" if kind == "ammeter" else "V", mx, my, ink)
    xs, ys = zip(*(at(u, v) for u in (-half, half) for v in (-tall, tall)))
    s._boxes.append((min(xs), min(ys), max(xs), max(ys), part))
    if words:
        s.label(part, words, mx, my, ink, "n s e w" if abs(ux) > abs(uy) else "e w n s", size=23, gap=tall + 9)


def draw(setup: list[str]) -> Scene:
    lines = [x.strip().lstrip("-• ").strip() for x in setup if x.strip()]
    if not lines or len(lines) > MOST_LINES:
        raise CantDraw(f"between 1 and {MOST_LINES} lines")
    it = _Copy()
    for line in lines:
        it.read(line)
    it.tidy()
    return it.scene()
