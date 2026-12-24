"""Free-body diagrams. The model names the forces; the arrows are drawn to scale here, and the forces have to add up to the
motion it says there is, or the drawing is refused.

Directions are kept in degrees anticlockwise from the right.
"""
from __future__ import annotations

import math
import re

from .scene import HEIGHT, WIDTH, CantDraw, Scene, number

G = 9.8
LONGEST = 185  # the longest arrow
SHORTEST = 34
_N = r"\d+(?:\.\d+)?"
_FORCE = re.compile(rf"force ([a-z][a-z ]*?) ?= ?(.+)", re.I)
RUBS = re.compile(r"friction|drag|resistance")
MOTIONS = ("at rest", "constant velocity")


def _turn(a: float) -> float:
    return (a + 180) % 360 - 180


def draw(setup: list[str]) -> Scene:
    lines = [re.sub(r"\s+", " ", x.strip()).rstrip(".") for x in setup if x.strip()]
    body, label, slope, surface, mass, g, sketch, motion, moving = "block", "", 0.0, "none", None, G, False, "", None
    asked, split = [], []
    given: set[float] = set()
    for line in lines:
        low = line.lower()
        if m := re.fullmatch(r"body: ?(block|ball|car|dot)(?: ?, ?(.+))?", line, re.I):
            body, label = m[1].lower(), m[2] or ""
        elif m := re.fullmatch(rf"surface: ?(none|flat|slope ({_N}))", low):
            surface = m[1].split()[0]
            slope = float(m[2]) if m[2] else 0.0
            if m[2] and not 0 < slope < 80:
                raise CantDraw("a slope is between 0 and 80 degrees")
            given |= {slope} if m[2] else set()
        elif m := re.fullmatch(rf"mass: ?({_N})(?: ?kg)?", low):
            mass = float(m[1])
            given.add(mass)
        elif m := re.fullmatch(rf"g: ?({_N})", low):
            g = float(m[1])
        elif low == "sketch":
            sketch = True
        elif m := re.fullmatch(r"motion: ?(.+)", low):
            motion = m[1]
        elif m := re.fullmatch(r"moving: ?(.+)", low):
            moving = m[1]
        elif m := re.fullmatch(r"components:? ?(.+)", low):
            split.append(m[1].strip())
        elif m := _FORCE.fullmatch(line):
            asked.append((m[1].strip().lower(), m[2].strip().lower()))
        else:
            raise CantDraw(f"can't read the line {line!r}")
    if not asked:
        raise CantDraw("a free-body diagram needs its forces")
    if not motion:
        raise CantDraw('say what it does: "motion: at rest", "motion: constant velocity" or "motion: accelerating right"')
    if mass is None and not sketch:
        raise CantDraw('give the "mass", or write "sketch" for a diagram with no figures')
    m_ = mass or 10.0
    given.add(g)

    WAYS = {"up": 90.0, "down": -90.0, "left": 180.0, "right": 0.0, "up the slope": slope, "down the slope": _turn(slope + 180), "normal": slope + 90}
    if surface != "slope":
        del WAYS["up the slope"], WAYS["down the slope"]
    if surface == "none":
        del WAYS["normal"]

    def way(text: str) -> float:
        t = text.strip()
        if t in WAYS:
            return WAYS[t]
        if m := re.fullmatch(rf"(?:at )?(-?{_N})(?: degrees)?", t):
            given.add(abs(float(m[1])))
            return _turn(float(m[1]))
        raise CantDraw(f"{text!r} isn't a direction here. There are: {', '.join(WAYS)}, or \"at 30\" (degrees anticlockwise from the right)")

    # ---------- how large each one is ----------
    forces: dict[str, tuple[float, float]] = {}
    unknown = []
    for name, text in asked:
        if name in forces or name in [u[0] for u in unknown]:
            raise CantDraw(f"two forces are called {name}")
        if name == "weight":
            m = re.fullmatch(rf"(auto|{_N})(?: ?n)?(?: down)?", text)
            if not m:
                raise CantDraw("the weight is \"auto\" (mass times g) or its size in newtons, and always acts straight down")
            size = m_ * g if m[1] == "auto" else float(m[1])
            if mass is not None and abs(size - m_ * g) > 0.03 * size:
                raise CantDraw(f"a weight of {number(size)} N doesn't go with a mass of {number(m_)} kg, which weighs {number(m_ * g)} N")
            forces[name] = (size, -90.0)
        elif name in ("normal", "normal force", "normal reaction", "reaction", "reaction force"):
            if surface == "none":
                raise CantDraw("there is no normal force without a surface")
            if text in ("weight", "weight up", "weight normal", "auto up") and not slope:
                text = "auto"  # flat ground: working it out comes to the same, or to what is wrong with it
            m = re.fullmatch(rf"(auto|{_N})(?: ?n)?(?: (?:up|normal))?", text)
            if not m or ("up" in text.split() and slope):
                raise CantDraw(f"the {name} is \"auto\" or its size in newtons, and always acts at right angles to the surface")
            (unknown.append((name, slope + 90)) if m[1] == "auto" else forces.update({name: (float(m[1]), slope + 90)}))
        elif m := re.fullmatch(r"auto (.+)", text):
            unknown.append((name, way(m[1])))
        elif m := re.fullmatch(rf"({_N})(?: ?n)? (.+)", text):
            other = re.fullmatch(r"(?:times )?([a-z ]+?) (up the slope|down the slope|up|down|left|right|at -?[\d.]+)", m[2])
            if other and other[1] in forces:
                forces[name] = (float(m[1]) * forces[other[1]][0], way(other[2]))
            else:
                forces[name] = (float(m[1]), way(m[2]))
                given.add(float(m[1]))
        elif (m := re.fullmatch(r"([a-z ]+?) (up the slope|down the slope|up|down|left|right|at -?[\d.]+)", text)) and m[1] in forces:
            forces[name] = (forces[m[1]][0], way(m[2]))
        else:
            raise CantDraw(f"can't read the size and direction of {name}: {text!r}. Write \"12 right\", \"auto\", \"weight up\" or \"0.5 weight up\"")
        for n in (name,):
            if n in forces and forces[n][0] <= 0:
                raise CantDraw(f"{n} has no size")

    # ---------- the motion it is said to have ----------
    heading = None
    if m := re.fullmatch(r"accelerating (.+)", motion):
        heading = way(m[1])
        if surface != "none" and abs(math.sin(math.radians(heading - slope))) > 1e-6 and math.sin(math.radians(heading - slope)) < 0:
            raise CantDraw("it can't accelerate into the surface")
    elif motion not in MOTIONS:
        raise CantDraw(f"the motion is one of: {', '.join(MOTIONS)}, or accelerating and a direction")
    if sketch and heading is not None:  # nobody asked how large they are, only which is larger
        for u in [u for u in unknown if abs(math.cos(math.radians(u[1] - heading))) > 0.98]:
            unknown.remove(u)
            forces[u[0]] = ((0.6 if math.cos(math.radians(u[1] - heading)) > 0 else 0.3) * m_ * g, u[1])
    _settle(forces, unknown, heading, slope if surface != "none" else 0.0, surface != "none")
    for name, _ in asked:
        if RUBS.search(name) and moving is not None and math.cos(math.radians(forces[name][1] - way(moving))) > -0.99:
            raise CantDraw(f"{name} acts against the way it is moving ({moving})")
        if re.search(r"\bfriction\b", name) and surface != "none" and abs(math.sin(math.radians(forces[name][1] - slope))) > 0.02:
            raise CantDraw(f"{name} acts along the surface")
        if re.search(r"\bfriction\b", name) and surface == "none":
            raise CantDraw(f"there is no {name} without a surface")
    fx = sum(f * math.cos(math.radians(a)) for f, a in forces.values())
    fy = sum(f * math.sin(math.radians(a)) for f, a in forces.values())
    net, top = math.hypot(fx, fy), max(f for f, _ in forces.values())
    angle = math.degrees(math.atan2(fy, fx))
    if surface != "none" and "weight" in forces and not any(n.startswith(("normal", "reaction")) for n in forces) and abs(math.sin(math.radians(angle - slope))) * net > 0.02 * top:
        raise CantDraw("it is on a surface, so it needs a normal force")
    if heading is None and net > 0.02 * top:
        raise CantDraw(f"it is said to be {motion}, but the forces don't balance: {number(net)} N is left over, at {number(angle)} degrees")
    if heading is not None and net <= 0.02 * top:
        raise CantDraw(f"it is said to be {motion}, but the forces balance")
    if heading is not None and abs(_turn(angle - heading)) > 4:
        raise CantDraw(f"it is said to be {motion}, but the forces add up to {number(net)} N at {number(angle)} degrees")

    # ---------- the drawing ----------
    s = Scene()
    cx, cy = WIDTH / 2, HEIGHT / 2 + (6 if surface != "none" else 0)
    r = math.radians(slope)
    along, out = (math.cos(r), -math.sin(r)), (-math.sin(r), -math.cos(r))
    place = lambda a, o: (cx + along[0] * a + out[0] * o, cy + along[1] * a + out[1] * o)
    half = {"block": (62, 44), "car": (88, 34), "ball": (46, 46), "dot": (7, 7)}[body]
    if surface != "none":
        if slope:
            reach = min(330 / math.cos(r), 250 / math.sin(r))
            low_, high = place(-reach, -half[1]), place(reach, -half[1])
            foot = (high[0], low_[1])
            s.line("body", [low_, high], "plain", w=4)
            s.line("body", [low_, foot], "guide", w=3)
            mid = math.radians(slope / 2)
            s.line("body", [(low_[0] + 82 * math.cos(r * i / 12), low_[1] - 82 * math.sin(r * i / 12)) for i in range(13)], "guide", w=2.5)
            if not sketch:
                s.write("body", f"{number(slope)}°", low_[0] + 116 * math.cos(mid), low_[1] - 116 * math.sin(mid) + 2, "plain", size=23)
        else:
            s.line("body", [place(-370, -half[1]), place(370, -half[1])], "plain", w=4)
    if body in ("ball", "dot"):
        s.shape("body", [(cx + half[0] * math.cos(i * math.pi / 18), cy + half[0] * math.sin(i * math.pi / 18)) for i in range(36)])
    elif body == "car":
        s.shape("body", [place(a, o) for a, o in ((-88, -22), (88, -22), (88, 6), (52, 8), (30, 34), (-40, 34), (-60, 8), (-88, 6))])
        for a in (-50, 50):
            wheel = place(a, -20)
            s.shape("body", [(wheel[0] + 14 * math.cos(i * math.pi / 9), wheel[1] + 14 * math.sin(i * math.pi / 9)) for i in range(18)])
    else:
        s.shape("body", [place(a, o) for a, o in ((-62, -44), (62, -44), (62, 44), (-62, 44))])
    if label and not sketch:
        label = f"{label}, {number(m_)} kg"
    elif not label and not sketch:
        label = f"{number(m_)} kg"
    if label:
        s.write("body", label, 24, 24, "plain", "start", 24)

    scale = LONGEST / top
    drawn: list[float] = []
    for name, _ in asked:
        size, a = forces[name]
        k = math.radians(a)
        n = sum(abs(_turn(a - b)) < 12 for b in drawn)  # two the same way are drawn side by side
        drawn.append(a)
        side = 16 * n
        x0, y0 = cx + side * math.sin(k), cy + side * math.cos(k)
        start = _edge(half, body, a - slope) if body != "dot" else 0
        x0, y0 = x0 + start * math.cos(k), y0 - start * math.sin(k)
        far = max(SHORTEST, size * scale)
        x1, y1 = x0 + far * math.cos(k), y0 - far * math.sin(k)
        ink = "supply" if name == "weight" else "good" if name.startswith(("normal", "reaction")) else "other" if RUBS.search(name) else "demand"
        s.arrow(name, (x0, y0), (x1, y1), ink, w=5)
        s.label(name, name if sketch else f"{name} {number(size)} N", x1, y1, ink, _sides(a), gap=9)
        s.values[name], s.units[name] = size, "N"
    for name in split:
        if name not in forces:
            raise CantDraw(f"there is no force called {name} to split")
        if surface != "slope":
            raise CantDraw("components are only drawn on a slope, along it and at right angles to it")
        size, a = forces[name]
        k = math.radians(a - slope)
        parts = ((f"{name} along", size * math.cos(k), along), (f"{name} into", size * math.sin(k), out))
        for part, v, d in parts:
            if abs(v) < 0.02 * size:
                raise CantDraw(f"{name} has no {part.split()[-1]} component to show")
            far = abs(v) * scale
            sign = 1 if v > 0 else -1
            edge = _edge(half, body, 0 if d is along else 90) if body != "dot" else 0  # from the side of the body, as the forces are
            tail = (cx + d[0] * edge * sign, cy + d[1] * edge * sign)
            end = (tail[0] + d[0] * far * sign, tail[1] + d[1] * far * sign)
            s.line(part, [tail, end], "supply", True, 3)
            s.arrow(part, (end[0] - d[0] * 20 * sign, end[1] - d[1] * 20 * sign), end, "supply", w=3)
            tag = f"{name} {'along the slope' if part.endswith('along') else 'into the slope' if v < 0 else 'off the slope'}"
            s.label(part, tag if sketch else f"{number(abs(v))} N {'along' if part.endswith('along') else 'into' if v < 0 else 'off'}", *end, "supply",
                    _sides(math.degrees(math.atan2(-d[1] * sign, d[0] * sign))), size=22, gap=8)
            s.values[part], s.units[part] = abs(v), "N"
            s.needs[part] = (name,)
    if heading is not None:
        far = max(60, net * scale)
        x0 = WIDTH - 60 - max(0, far * math.cos(math.radians(angle))) if math.cos(math.radians(angle)) > -0.1 else WIDTH - 60
        y0 = 100 + max(0, far * math.sin(math.radians(angle)))
        x1, y1 = x0 + far * math.cos(math.radians(angle)), y0 - far * math.sin(math.radians(angle))
        s.arrow("resultant", (x0, y0), (x1, y1), "point", w=8)
        s.label("resultant", "resultant" if sketch else f"resultant {number(net)} N", (x0 + x1) / 2, max(y0, y1), "point", "s sw w", gap=12)
        s.values["resultant"], s.units["resultant"] = net, "N"
        s.values["acceleration"], s.units["acceleration"] = net / m_, "m/s²"
        if not sketch:
            s.write("resultant", f"a = {number(net / m_)} m/s²", WIDTH - 24, 24, "point", "end", 24)
    else:
        s.values["resultant"], s.units["resultant"] = 0.0, "N"
        s.values["acceleration"], s.units["acceleration"] = 0.0, "m/s²"
    s.given = given
    return s


def _settle(forces: dict, unknown: list, heading: float | None, slope: float, surface: bool):
    """Work out the ones marked auto, at most one along and one across, from the motion."""
    if not unknown:
        return
    if len(unknown) > 2:
        raise CantDraw("at most two forces can be worked out from the motion; give the others a size")
    fx = sum(f * math.cos(math.radians(a - slope)) for f, a in forces.values())
    fy = sum(f * math.sin(math.radians(a - slope)) for f, a in forces.values())
    dirs = [(n, math.cos(math.radians(a - slope)), math.sin(math.radians(a - slope)), a) for n, a in unknown]
    free = None if heading is None else (math.cos(math.radians(heading - slope)), math.sin(math.radians(heading - slope)))
    if len(dirs) == 1:
        n, x, y, a = dirs[0]
        if free is None:
            size = -(fx * x + fy * y)
        else:  # only what is across the acceleration has to balance
            across = x * -free[1] + y * free[0]
            if abs(across) < 1e-6:
                raise CantDraw(f"{n} can't be worked out: it is along the acceleration, so give it a size")
            size = -(fx * -free[1] + fy * free[0]) / across
        found = {n: (size, a)}
    else:
        if free is not None:
            raise CantDraw("with an acceleration, only one force can be worked out; give the others a size")
        (n1, x1, y1, a1), (n2, x2, y2, a2) = dirs
        det = x1 * y2 - x2 * y1
        if abs(det) < 1e-6:
            raise CantDraw(f"{n1} and {n2} act along the same line, so they can't both be worked out")
        found = {n1: ((-fx * y2 + fy * x2) / det, a1), n2: ((-x1 * fy + y1 * fx) / det, a2)}
    for n, (size, a) in found.items():
        if size <= 1e-6:
            raise CantDraw(f"worked out from the motion, {n} would have to act the other way (or be nothing)")
        forces[n] = (size, a)


def _edge(half, body: str, a: float) -> float:
    """From the middle of the body to its edge, that way."""
    if body == "ball":
        return half[0]
    c, s = abs(math.cos(math.radians(a))), abs(math.sin(math.radians(a)))
    return min(half[0] / c if c > 1e-6 else 1e9, half[1] / s if s > 1e-6 else 1e9)


def _sides(a: float) -> str:
    """Which sides of an arrow's tip to write its name on."""
    return ("e ne se n s", "ne e n nw", "n ne nw e w", "nw w n ne", "w nw sw n s", "sw w s se", "s se sw e w", "se e s sw")[round((a % 360) / 45) % 8]


ABOUT = f"""  Lines of setup:
  - body: block, ball, car or dot, then its name    e.g. "body: block, crate"
  - surface: none, flat, or slope 30                 the slope rises to the right
  - mass: 5                                          in kg. g is {G} unless there is a line "g: 9.81"
  - sketch                                           when the user gave no figures (never make them up); then no mass is needed
  - force weight = auto                              mass times g, always straight down
  - force normal = auto                              worked out from the motion, at right angles to the surface
  - force friction = 12 up the slope                 any other: its size in newtons and a direction: up, down, left, right, up the slope, down the slope, at 30
  - force friction = auto up the slope               worked out from the motion. At rest or steady: up to two can be auto. Accelerating: only one, across the acceleration
  - force drag = weight up, or 0.5 weight up         as large as another force, or a part of it
  - components weight                                on a slope: adds the parts "weight along" and "weight into"
  - motion: at rest, constant velocity, or accelerating and a direction. The forces must add up to it
  - moving: left                                     which way it is moving, if that matters: friction and drag have to act against it
  The parts are the forces' names, "body" (there from the start), "resultant" (only when accelerating) and the components. Figures for speech and claims: {{weight}}, {{normal}}, {{weight along}}, {{resultant}}, {{acceleration}}."""
