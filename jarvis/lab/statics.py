"""Things that hold still or slide: a beam with a weight on it, and a block on a slope."""
from __future__ import annotations

import math

from .result import HEIGHT, MOMENTS, WIDTH, Choice, Experiment, Figure, Impossible, Result, Size, moments
from .units import said, shown

# Typical values: stiffness (Young's modulus) in Pa, the stress it takes in bending in Pa, density in kg/m³, and what happens past that stress.
MATERIALS = {
    "steel": (200e9, 250e6, 7850, "bends for good"), "aluminium": (69e9, 240e6, 2700, "bends for good"), "titanium": (110e9, 880e6, 4500, "bends for good"),
    "brass": (100e9, 200e6, 8500, "bends for good"), "wood": (10e9, 40e6, 500, "snaps"), "acrylic": (3e9, 70e6, 1180, "snaps"), "glass": (70e9, 40e6, 2500, "shatters"), "concrete": (30e9, 3e6, 2400, "cracks"),
}
GRAVITY = Size("gravity", "Gravity", "acceleration", 9.81, 0.05, 300, r"(?:the )?(?:strength of )?gravity|g|gravitational (?:field(?: strength)?|acceleration)", "stronger", "weaker", 1.5)
ALONG = [(r"(?:in|at|to) the (?:middle|centre|center)|halfway(?: along)?|in the middle", {"place": 0.5}, "The weight is in the middle now", ""), (r"(?:at|to|on|near)? ?the (?:very |far |free |right |other )?(?:end|tip)(?: of (?:it|the beam))?", {"place": 1.0}, "The weight is at the far end now", ""),
         (r"(?:at|to)? ?(?:a |1 )?quarter (?:of the way )?along(?: it| the beam)?|(?:at |to )?(?:a |1 )?quarter of the way", {"place": 0.25}, "The weight is a quarter of the way along now", ""), (r"(?:at|to)? ?(?:a |1 )?third (?:of the way )?along(?: it| the beam)?|(?:at |to )?(?:a |1 )?third of the way", {"place": 1 / 3}, "The weight is a third of the way along now", ""),
         (r"(?:at|to)? ?(?:three|3) quarters (?:of the way )?along(?: it| the beam)?|(?:at |to )?(?:three|3) quarters of the way", {"place": 0.75}, "The weight is three quarters of the way along now", "")]


def _held(v: dict, was: str):
    """Held at one end, the weight goes to the other, where people hang it."""
    if v["held"] == "one end" and v["place"] == 0.5:
        v["place"] = 1.0
    elif was == "one end" and v["place"] == 1.0:
        v["place"] = 0.5


def ease(k: float) -> float:
    return k * k * (3 - 2 * k)


# ---------- a beam ----------
def bend(x: float, P: float, a: float, w: float, L: float, EI: float, held: str) -> float:
    """How far down the beam is at x, with a weight P newtons at a, and w newtons on every metre. Small bending (Euler and Bernoulli)."""
    b = L - a
    if held == "one end":
        return P * (x * x * (3 * a - x) if x <= a else a * a * (3 * x - a)) / (6 * EI) + w * x * x * (6 * L * L - 4 * L * x + x * x) / (24 * EI)
    own = w * x * (L ** 3 - 2 * L * x * x + x ** 3) / (24 * EI) if held == "resting" else w * x * x * (L - x) ** 2 / (24 * EI)
    if x > a:
        x, a, b = L - x, b, a
    if held == "resting":
        return P * b * x * (L * L - b * b - x * x) / (6 * L * EI) + own
    return P * b * b * x * x * (3 * a * L - 3 * a * x - b * x) / (6 * EI * L ** 3) + own


def supports(P: float, a: float, w: float, L: float, held: str) -> tuple[float, float, float]:
    """(the push of the left end, of the right end, the bending moment at the left end)."""
    b = L - a
    if held == "one end":
        return P + w * L, 0.0, -P * a - w * L * L / 2
    if held == "resting":
        return P * b / L + w * L / 2, P * a / L + w * L / 2, 0.0
    return P * b * b * (3 * a + b) / L ** 3 + w * L / 2, P * a * a * (a + 3 * b) / L ** 3 + w * L / 2, -P * a * b * b / L ** 2 - w * L * L / 12


def moment(x: float, P: float, a: float, w: float, L: float, held: str) -> float:
    """The bending moment at x. More than 0 is a beam that sags there."""
    R, _, M = supports(P, a, w, L, held)
    return M + R * x - w * x * x / 2 - P * max(0.0, x - a)


def beam(v: dict, scale: dict, before: Result | None) -> Result:
    L, a, wide, thick, load, g, held = v["length"], v["place"] * v["length"], v["width"], v["thickness"], v["load"], v["gravity"], v["held"]
    E, strong, dense, gives = MATERIALS[v["material"]]
    if thick > L / 8:
        raise Impossible(f"A beam that is {said('small', thick)} thick has to be longer than {said('length', thick * 8)} for this to be right. A short thick one doesn't bend this way.")
    I, P = wide * thick ** 3 / 12, load * g
    w = dense * wide * thick * g if v["own"] == "counted" else 0.0
    n = 400
    xs = sorted({*(L * i / n for i in range(n + 1)), a})
    sags, Ms = [bend(x, P, a, w, L, E * I, held) for x in xs], [moment(x, P, a, w, L, held) for x in xs]
    sag, top = max(sags), max(Ms, key=abs)
    where, stress = xs[sags.index(sag)], abs(top) * thick / 2 / I
    left, right, _ = supports(P, a, w, L, held)
    r = Result("", ("sag", "stress"), scale=dict(scale), lasts=2.4, after="hold")
    r.figures = [Figure("sag", "Sag, at most", "small", sag, "the sag"), Figure("at", "Under the weight", "small", bend(a, P, a, w, L, E * I, held), "the sag under the weight"),
                 *([Figure("left", "Wall holds up", "force", left, "what the wall holds up")] if held == "one end" else [Figure("left", "Left end holds", "force", left, "what the left end holds"), Figure("right", "Right end holds", "force", right, "what the right end holds")]),
                 Figure("moment", "Bending moment, at most", "moment", abs(top), "the bending moment"), Figure("stress", "Stress, at most", "stress", stress, "the stress"),
                 Figure("used", f"Of what {v['material']} takes", "share", stress / strong, "the share of its strength")]
    r.assumes = [f"the beam bends only a little and springs back, {'its own weight counts' if w else 'its own weight is left out'}, and the weight sits on one point", f"The material is the same all through, with typical values for {v['material']}: stiffness {shown('stress', E)}, strength {shown('stress', strong)}. A real piece differs.",
                 "Sections stay flat as it bends, and shear is left out, so it has to be long and thin."]
    form = {("one end", True): "s = F a² (3L − a) / 6EI", ("resting", True): "s = F L³ / 48EI, with the weight in the middle", ("both ends", True): "s = F L³ / 192EI, with the weight in the middle"}[held, True]
    r.works = [f"I = b h³ / 12 = {I * 1e12:.4g} mm⁴", f"F = m g = {shown('force', P)}", form + ("" if held == "one end" else ". Elsewhere it takes the longer form of the same"), f"Stress = M (h/2) / I = {shown('stress', stress)}"]
    r.how = (f"The weight pulls with {said('force', P)}. The sag is that force times the length cubed, over {dict(zip(('one end', 'resting', 'both ends'), ('3', '48', '192')))[held]} times the stiffness and the second moment of area, with the weight {'at the end' if held == 'one end' else 'in the middle'}. "
             f"The second moment of area is the width times the thickness cubed, over twelve.")
    if stress > strong:
        r.main = ("stress",)
        r.warns = f"A real one {gives} before it gets there, so the sag is not to be trusted."
    elif sag > L / 10:
        r.warns = "That is a lot of bending, past what this model is made for, so the figures are only rough."
    r.said = f"It sags {said('small', sag)}, and the stress is {said('stress', stress)}, {said('share', stress / strong)} of what {v['material']} takes." if stress <= strong else f"It wouldn't hold. The stress would be {said('stress', stress)}, and {v['material']} takes about {said('stress', strong)}."

    if sag < 1e-12 * L:
        r.said = "The weight sits right over what holds it, so the beam doesn't bend." if load else "There is nothing on it, so it doesn't bend."

    # ---------- the drawing ----------
    far = r.fit("length", L, 0.45)
    px = 760 / far
    x0, y0 = (WIDTH - px * L) / 2, 190.0
    deep = 125 / r.fit("sag", sag, 0.2) if sag else 0
    deep = max(deep, px) if sag * px < 150 else deep  # never drawn less than it is, where there is room
    much = deep / px
    was = before.figures and before["sag"] if before and any(f.key == "sag" for f in before.figures) else 0
    k0 = min(2.0, was / sag) if sag and was else 0.0
    ks = [k0 + (1 - k0) * ease(min(1.0, i / (MOMENTS * 0.8))) for i in range(MOMENTS)]
    r.t, r.series = moments(1.0), {"k": ks, "load": [k * load for k in ks], "sag": [k * sag for k in ks]}
    X, half = (lambda x: x0 + px * x), min(26.0, max(5.0, thick * px / 2))
    Y = lambda x, off=0.0: ["k", bend(x, P, a, w, L, E * I, held) * deep, y0 + off]
    steps = [L * i / 60 for i in range(61)]
    r.line([[X(0), y0], [X(L), y0]], "faint", 2, dash=True)
    r.line([[X(x), Y(x, -half)] for x in steps] + [[X(x), Y(x, half)] for x in reversed(steps)], "body", 2.5, fill=True)
    for end, at in ((0, X(0)), (1, X(L))):
        if held == "resting":
            r.line([[at, y0 + half], [at - 20, y0 + half + 36], [at + 20, y0 + half + 36], [at, y0 + half]], "plain", 2.5)
            r.ground([at - 34, y0 + half + 36], [at + 34, y0 + half + 36])
        elif held == "both ends" or end == 0:
            r.ground([at, y0 - 74], [at, y0 + 74], 1 if end == 0 else -1)
    for key, at in (("left", X(0)), ("right", X(L))):
        if any(f.key == key for f in r.figures):
            r.words(f"{shown('force', r[key])} up", [at, y0 + half + (72 if held == "resting" else 100)], "good", 23)
    if load:
        s = 30 + 46 * (load / r.fit("load", load, 0.05)) ** (1 / 3)
        r.add("box", at=[X(a), ["k", bend(a, P, a, w, L, E * I, held) * deep, y0 - half - s / 2]], w=s * 1.25, h=s, ink="force", s="")
        r.words(shown("mass", load), [X(a), ["k", bend(a, P, a, w, L, E * I, held) * deep, y0 - half - s - 20]], "force", 26)
    r.measure([X(0), 424], [X(L), 424], shown("length", L))
    if sag:
        low = X(where)
        r.words(f"{shown('small', sag)} down", [low, ["k", sag * deep, y0 + half + 28]], "main", 26)
    r.note = f"The bending is drawn {round(much):d} times larger than it is." if much > 1.5 else ""
    r.graph("moment", "Bending moment along the beam", ("Along the beam", "length"), ("Moment", "moment"), [{"pts": [[x, m] for x, m in zip(xs[::5], Ms[::5])] + [[xs[-1], Ms[-1]]] if a not in xs[::5] else [[x, m] for x, m in zip(xs[::5], Ms[::5])], "ink": "main"}], low=min(Ms) < -1e-9 * abs(top))
    if a not in xs[::5]:  # its corner is under the weight
        pts = r.graphs[-1]["lines"][0]["pts"]
        pts.append([a, moment(a, P, a, w, L, held)])
        pts.sort()
    end = r.fit("weights", max(load * 1.25, 1e-3), 0.3)
    base = max(bend(x, 0, a, w, L, E * I, held) for x in xs)
    line = lambda m: max(bend(x, m * g, a, w, L, E * I, held) for x in xs[::8])
    r.graph("load", "Sag as the weight goes up", ("Weight", "mass"), ("Sag", "small"), [{"pts": [[end * i / 12, line(end * i / 12)] for i in range(13)], "ink": "main"}], dots=[["load", "sag", "main"]] if not base else [[load, sag, "main"]])
    return r


BEAM = Experiment(
    "beam", "A beam with a weight on it", "the beam",
    [Size("load", "Weight", "mass", 10, 0, 1e6, r"(?:the |a |its )?(?:weight|load|mass|force)(?: on (?:it|top))?|(?:the )?(?:block|box)", "heavier", "lighter"),
     Size("length", "Length", "length", 2, 0.05, 200, r"(?:the |a |its )?(?:length|span)|(?:the |a )?beam|(?:the )?(?:plank|ruler|bar|shelf|bridge)", "longer", "shorter"),
     Size("place", "Weight's place", "share", 0.5, 0, 1, r"(?:the )?(?:place|position)(?: of the weight)?|(?:the )?weight's (?:place|position)", "further along", "further back", 1.2),
     Size("width", "Width", "small", 0.05, 1e-3, 5, r"(?:the |its )?(?:width|breadth)", "wider", "narrower"),
     Size("thickness", "Thickness", "small", 0.01, 2e-4, 5, r"(?:the |its )?(?:thickness|height|depth)", "thicker|taller|deeper", "thinner|shallower"), GRAVITY],
    beam,
    r"(?:a |the |some )?(?:(?:steel|aluminium|aluminum|titanium|brass|wooden|wood|acrylic|glass|concrete|long|thin|metal|supported|loaded|bending) )*(?:beam|cantilever|plank|girder|joist)(?: (?:bending|bend))?|(?:the )?(?:bending|deflection) of a (?:beam|cantilever)|beam (?:bending|deflection)|(?:a |the )?(?:(?:steel|wooden|wood|plastic|metal) )?(?:ruler|bridge|shelf|bar) (?=(?:with|bending|under))",
    r"(?:a |the )?(?:ruler|bridge|shelf|bar)",
    [Choice("material", "Made of", "steel", {"steel": ("Steel", r"steel|iron|metal", "It's steel now"), "aluminium": ("Aluminium", r"alumini?um", "It's aluminium now"), "wood": ("Wood", r"wood(?:en)?|pine|timber|balsa", "It's wood now"), "acrylic": ("Acrylic", r"acrylic|plastic|perspex", "It's acrylic now"), "glass": ("Glass", r"glass", "It's glass now"), "titanium": ("Titanium", r"titanium", "It's titanium now"), "brass": ("Brass", r"brass", "It's brass now"), "concrete": ("Concrete", r"concrete", "It's concrete now")}),
     Choice("held", "Held", "resting", {"resting": ("Resting on both ends", r"(?:(?:rest(?:ing)?|supported|support|lying|simply supported|propped)(?: it| the beam)?(?: up)?(?: (?:on|at|by))?(?: (?:both|the|its|two))? (?:ends?|supports?))|simply supported|resting", "It rests on both ends now"), "one end": ("At one end", r"(?:(?:held|fixed|clamped|supported|fix|hold|clamp)(?: (?:it|the beam))?(?: only| just)?(?: at| on| by)? (?:only |just )?(?:one|1|the left) (?:end|side)(?: only)?)|(?:a |into a )?cantilever|sticking out(?: of (?:a|the) wall)?", "It's held at one end now"),
                                        "both ends": ("Fast at both ends", r"(?:(?:held|fixed|clamped|fix|clamp|hold)(?: (?:it|the beam|fast))?(?: at| on| by)? (?:both|the|its|two|2)(?: (?:ends?|sides?))|built in)", "It's held fast at both ends now")}),
     Choice("own", "Its own weight", "left out", {"left out": ("Left out", r"(?:ignore|without|leave out|forget|remove|don't count)(?: the)?(?: beam's| its)? own weight", "Its own weight is left out now"), "counted": ("Counted", r"(?:with|include|add|count|counting|including)(?: the)?(?: beam's| its)? own weight(?: too)?", "Its own weight counts now")})],
    "How far it bends, and whether it holds", ALONG, {"held": _held})


# ---------- a slope ----------
def slope(v: dict, scale: dict, before: Result | None) -> Result:
    m, ang, mu, L, g = v["mass"], math.radians(v["angle"]), v["friction"], v["length"], v["gravity"]
    down, normal = m * g * math.sin(ang), m * g * math.cos(ang)
    grip = mu * normal
    slides = down > grip * (1 + 1e-12)
    acc = (down - grip) / m if slides else 0.0
    rub = grip if slides else down
    T = math.sqrt(2 * L / acc) if slides else 3.0
    fast = acc * T if slides else 0.0
    holds = math.degrees(math.atan(mu))
    r = Result("", ("acceleration", "speed", "time") if slides else ("friction",), scale=dict(scale), clock="time" if slides else "")
    r.figures = [Figure("acceleration", "Acceleration", "acceleration", acc, "the acceleration"), *([Figure("time", "Time to the bottom", "time", T, "the time"), Figure("speed", "Speed at the bottom", "speed", fast, "the speed at the bottom")] if slides else []),
                 Figure("down", "Weight along the slope", "force", down, "the pull down the slope"), Figure("normal", "Normal force", "force", normal, "the normal force"), Figure("friction", "Friction", "force", rub, "the friction"),
                 Figure("limit", "Slides from", "angle", holds, "the angle it slides from")]
    r.assumes = ["the block starts from rest and doesn't tip, and there is no air resistance", "Friction is the coefficient times the normal force, the same whether it is still or sliding. Really it takes a little more to start it."]
    r.works = [f"Down the slope: m g sin θ = {shown('force', down)}", f"Normal force: m g cos θ = {shown('force', normal)}", f"Friction, at most: μ N = {shown('force', grip)}", *([f"a = g (sin θ − μ cos θ) = {shown('acceleration', acc)}", f"v = √(2 a d) = {shown('speed', fast)}"] if slides else [f"It needs only {shown('force', down)} to stay where it is"])]
    r.how = (f"The pull down the slope is m g sine theta, {said('force', down)}. Friction can hold back mu m g cosine theta, {said('force', grip)}. " + (f"What is left over speeds it up at {said('acceleration', acc)}, and its mass cancels out." if slides else "That is enough, so it stays."))
    r.said = f"It slides down at {said('acceleration', acc)}, and reaches the bottom after {said('time', T)} at {said('speed', fast)}." if slides else f"It stays where it is: friction holds it with {said('force', rub)}, and it only slides from {said('angle', holds)}."
    T_ = T if slides else 3.0
    r.t = moments(T_)
    s = [acc * t * t / 2 for t in r.t]
    r.series = {"s": s, "v": [acc * t for t in r.t]}
    r.lasts = min(9.0, max(2.5, T_))
    # the drawing: the slope rises to the right, and the block comes down to the left
    c, d = math.cos(ang), math.sin(ang)
    long = min(600 / max(c, 0.35), 330 / max(d, 0.1), 690)
    px = long / r.fit("length", L, 0.4)
    run = px * L
    x0, y0 = (WIDTH - long * c) / 2 - 60, 440.0
    top = [x0 + (run + 60) * c, y0 - (run + 60) * d]
    r.line([[x0, y0], top, [top[0], y0], [x0, y0]], "body", 2.5, fill=True)
    r.ground([x0 - 40, y0], [max(top[0] + 40, x0 + 200), y0])
    r.words(f"{shown('angle', v['angle'])}", [x0 + 92 * math.cos(ang / 2), y0 - 92 * math.sin(ang / 2) + 2], "soft", 24)
    half = 27
    bx, by = x0 + (run + 30) * c - half * d, y0 - (run + 30) * d - half * c
    at = [["s", -px * c, bx], ["s", px * d, by]]
    r.add("box", at=at, w=half * 2, h=half * 2, turn=-v["angle"], ink="force", s="")
    k = 105 / r.fit("force", max(m * g, 1e-9), 0.2)
    r.arrow(at, [0, m * g * k], "force", f"{shown('mass', m)} weighs {shown('force', m * g)}", "s")
    r.arrow(at, [-normal * k * d, -normal * k * c], "good", f"normal {shown('force', normal)}", "nw")
    if rub > 1e-9 * m * g:
        r.arrow(at, [rub * k * c, -rub * k * d], "other", f"friction {shown('force', rub)}", "e")
    if slides:
        r.graph("speed", "Speed as it slides", ("Time", "time"), ("Speed", "speed"), [{"pts": [[0, 0], [T, fast]], "ink": "main"}], dots=[["t", "v", "main"]])
        r.graph("way", "How far it has slid", ("Time", "time"), ("Distance", "length"), [{"pts": [[t, x] for t, x in zip(r.t[::4], s[::4])], "ink": "main"}], dots=[["t", "s", "main"]])
    else:
        r.after = "hold"
        r.graph("grip", "What pulls and what holds", ("Angle", "angle"), ("Force", "force"), [{"pts": [[q, m * g * math.sin(math.radians(q))] for q in range(0, 91, 5)], "ink": "main", "name": "pull down the slope"}, {"pts": [[q, mu * m * g * math.cos(math.radians(q))] for q in range(0, 91, 5)], "ink": "other", "name": "most friction"}], dots=[[v["angle"], down, "main"]])
    return r


SLOPE = Experiment(
    "slope", "A block on a slope", "the block",
    [Size("angle", "Angle", "angle", 30, 0.5, 89, r"(?:the )?(?:angle|slope|slant|ramp|incline|tilt)(?: of the (?:slope|ramp))?", "steeper", "gentler|shallower|flatter", 1.2),
     Size("mass", "Mass", "mass", 5, 1e-3, 1e6, r"(?:the |its )?(?:mass|weight|block|box|load)", "heavier", "lighter"),
     Size("friction", "Friction coefficient", "ratio", 0.2, 0, 3, r"(?:the )?(?:friction(?: coefficient)?|coefficient(?: of friction)?|mu|grip)", "rougher", "smoother|slipperier", 1.25, first=0.1),
     Size("length", "Length of the slope", "length", 5, 0.05, 1e4, r"(?:the |its )?(?:length|distance)(?: of the (?:slope|ramp))?", "longer", "shorter"), GRAVITY],
    slope,
    r"(?:a |the )?(?:block|box|crate|weight|mass|object)(?: (?:sliding|slides|sitting|going))?(?: down| on)? an? (?:(?:\d+(?:\.\d+)? ?degrees?|steep|rough|smooth|icy|frictionless) )*(?:slope|ramp|incline|inclined plane)|(?:an? |the )?inclined plane",
    r"(?:a |the )?(?:slope|ramp|incline)", about="Whether it slides, how fast, and the forces on it")
