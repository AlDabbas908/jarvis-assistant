"""The rest of the lab: a string that sounds, a lens, a circuit, radioactive decay and a gas."""
from __future__ import annotations

import math
import random

from .result import HEIGHT, MOMENTS, WIDTH, Choice, Experiment, Figure, Impossible, Result, Size, moments
from .statics import ease
from .units import said, shown

R_GAS = 8.314462618


# ---------- a string ----------
NOTES = "C C♯ D E♭ E F F♯ G A♭ A B♭ B".split()


def note(f: float) -> str:
    """The nearest note, with A4 at 440 Hz."""
    n = round(12 * math.log2(f / 440)) + 57
    return f"{NOTES[n % 12]}{n // 12}"


def string(v: dict, scale: dict, before: Result | None) -> Result:
    L, F, mu, n = v["length"], v["tension"], v["heavy"], int(v["harmonic"])
    c = math.sqrt(F / mu)
    f, lam = n * c / (2 * L), 2 * L / n
    heard = 20 <= f <= 20000
    r = Result("", ("frequency", "wavelength") if n > 1 else ("frequency",), scale=dict(scale), t=moments(2.0 / f), lasts=2.4, after="round", clock="")
    r.series = {"s": [math.cos(2 * math.pi * f * t) for t in r.t]}
    r.figures = [Figure("frequency", "Frequency", "frequency", f, "the frequency"), *([Figure("note", "Nearest note", "frequency", f, "", note(f))] if 16 <= f <= 8000 else []), Figure("wavelength", "Wavelength", "length", lam, "the wavelength"), Figure("wave", "Speed of the wave", "speed", c, "the speed of the wave"), Figure("nodes", "Points that stay still", "count", n + 1, "the points that stay still")]
    r.assumes = ["the string is thin and bends freely, both its ends stay still, and it only moves a little", "A real one is slightly stiff, so its higher notes are a touch sharp."]
    r.works = [f"Speed of the wave: v = √(F / μ) = {shown('speed', c)}", f"Wavelength: λ = 2 L / n = {shown('length', lam)}", f"f = v / λ = {shown('frequency', f)}"]
    r.how = f"The wave runs along the string at the square root of the tension over its mass per metre, {said('speed', c)}. With both ends still, {n if n > 1 else 'one'} half wave{'s' if n > 1 else ''} fit{'' if n > 1 else 's'} on it, and the frequency is the speed over the wavelength."
    r.said = f"It sounds at {said('frequency', f)}" + (f", about the note {note(f).replace('♯', ' sharp').replace('♭', ' flat')}" if 16 <= f <= 8000 else "") + (f", with {n - 1} still point{'s' if n > 2 else ''} between the ends." if n > 1 else "." if heard else ", which nobody can hear.")
    px = 800 / r.fit("length", L, 0.35)
    x0, y0, up = 500 - px * L / 2, 230.0, 120 / math.sqrt(n)
    shape = [(i / 120, math.sin(n * math.pi * i / 120)) for i in range(121)]
    for sign in (1, -1):
        r.line([[x0 + px * L * a, y0 - sign * up * b] for a, b in shape], "faint", 1.5, dash=True)
    r.line([[x0 + px * L * a, ["s", -up * b, y0]] for a, b in shape], "main", 4)
    for i in range(n + 1):
        r.add("disc", at=[x0 + px * L * i / n, y0], r=6, ink="good")
    r.ground([x0, y0 - 60], [x0, y0 + 60])
    r.ground([x0 + px * L, y0 - 60], [x0 + px * L, y0 + 60], -1)
    r.measure([x0, 410], [x0 + px * L, 410], shown("length", L))
    r.note = f"Slowed down {float(f'{r.lasts / r.t[-1]:.2g}'):,g} times. How far it swings isn't to scale."
    top = r.fit("tight", F * 1.2, 0.35)
    r.graph("tension", "Frequency as it is tightened", ("Tension", "force"), ("Frequency", "frequency"), [{"pts": [[top * (i / 40) ** 2, n * math.sqrt(top * (i / 40) ** 2 / mu) / 2 / L] for i in range(41)], "ink": "main"}], dots=[[F, f, "main"]])
    r.graph("harmonics", "Its harmonics", ("Number", "count"), ("Frequency", "frequency"), [{"pts": [[i, i * c / 2 / L] for i in range(0, max(6, n) + 1)], "ink": "good"}], dots=[[i, i * c / 2 / L, "main" if i == n else "good"] for i in range(1, max(6, n) + 1)])
    return r


STRING = Experiment(
    "string", "A string that sounds", "the string",
    [Size("tension", "Tension", "force", 70, 1e-3, 1e7, r"(?:the |its )?(?:tension|force|pull)", "tighter", "looser|slacker"),
     Size("length", "Length", "length", 0.65, 1e-3, 1e4, r"(?:the |its )?(?:length|string)", "longer", "shorter"),
     Size("heavy", "Mass per metre", "linear", 0.38e-3, 1e-7, 100, r"(?:the |its )?(?:mass(?: per (?:metre|meter|length))?|linear density|weight|thickness)", "heavier|thicker", "lighter|thinner"),
     Size("harmonic", "Harmonic", "count", 1, 1, 12, r"(?:the )?(?:harmonic|mode|half waves?|loops?|overtone)", "", "", whole=True)],
    string, r"(?:an? |the )?standing waves?(?: on a (?:guitar )?string)?|(?:an? |the )?(?:(?:vibrating|plucked|guitar|violin) )+string(?: vibrating)?|(?:the )?harmonics of a string|waves on a (?:guitar )?string", r"(?:an? |the )?(?:string|harmonics)", about="The note it makes, and its harmonics",
    sets=[(r"(?:the )?(?:fundamental|1st|first) (?:harmonic|mode)|(?:the )?fundamental(?: harmonic| mode)?", {"harmonic": 1.0}, "This is the first harmonic", ""), *[(rf"(?:the )?(?:{a}|{b}) (?:harmonic|mode)", {"harmonic": float(i)}, f"This is the {b} harmonic", "") for i, a, b in ((2, "2nd", "second"), (3, "3rd", "third"), (4, "4th", "fourth"), (5, "5th", "fifth"), (6, "6th", "sixth"))]])


# ---------- a lens ----------
def _until(at: list, slope: float) -> list:
    """Where a ray from `at` leaves the drawing on the right, or at the top or bottom."""
    x = 985.0
    if slope:
        x = min(x, at[0] + ((HEIGHT - 5 if slope > 0 else 5) - at[1]) / slope)
    return [x, at[1] + slope * (x - at[0])]


def lens(v: dict, scale: dict, before: Result | None) -> Result:
    f, u, tall = v["focal"] * (1 if v["shape"] == "converging" else -1), v["distance"], v["object"]
    r = Result("", ("image", "magnification"), scale=dict(scale), t=moments(1.0), lasts=2.6, after="hold")
    r.series = {"k": [min(1.0, i / (MOMENTS * 0.85)) for i in range(MOMENTS)]}
    none = abs(u - f) < 1e-6 * abs(f)
    w = math.inf if none else 1 / (1 / f - 1 / u)       # where the image is: beyond the lens, or below 0 on the same side
    M = math.inf if none else -w / u
    real = not none and w > 0
    if none:
        r.main = ()
    r.figures = [] if none else [Figure("image", "Image is" + (", beyond the lens" if real else ", on the same side"), "length", abs(w), "the distance to the image"), Figure("magnification", "Magnification", "times", abs(M), "the magnification"), Figure("tall", "Image height", "length", abs(M) * tall, "the height of the image"), Figure("kind", "Kind of image", "count", 0, "", f"{'Real' if real else 'Virtual'}, {'upside down' if real else 'upright'}")]
    r.figures.append(Figure("power", "Power of the lens", "count", 1 / f, "the power", f"{1 / f:.3g} dioptres"))
    r.assumes = ["the lens is thin, and the rays stay close to its axis", "One colour of light, so no coloured edges."]
    r.works = ["1/f = 1/u + 1/v", *(["u = f, so 1/v = 0: the rays leave side by side and no image forms"] if none else [f"v = 1 / (1/f − 1/u) = {'' if real else '−'}{shown('length', abs(w))}", f"Magnification = −v / u = {M:.3g}"])]
    r.how = "One over the focal length is one over the distance to the object plus one over the distance to the image." + ("" if none else f" That puts the image {said('length', abs(w))} away, and it is {said('ratio', abs(M))} times as large.")
    size = "" if none else "the same size" if abs(abs(M) - 1) < 1e-6 else f"{said('ratio', abs(M))} times as large"
    r.said = "It stands right at the focus, so the rays leave side by side and no image forms." if none else f"The image is {said('length', abs(w))} {'beyond the lens' if real else 'away on the same side'}, {'real and upside down' if real else 'virtual and upright'}, {size}."
    # the drawing: along and up have scales of their own
    show = min(abs(w), 4 * max(u, abs(f))) if not none else 0
    left, right = max(u, abs(f) * 1.15, show if not real else 0), max(abs(f) * 1.6, show if real else 0, u * 0.6)
    px = 900 / r.fit("along", left + right, 0.45)
    x0, y0 = 500 + px * (left - right) / 2, 250.0
    up = 170 / r.fit("up", max(tall, min(abs(M), 4) * tall if not none else tall), 0.35)
    r.line([[30, y0], [970, y0]], "faint", 2)
    bow = 26 if f > 0 else -16
    side = [[x0 + s * (11 if f < 0 else 0) + s * bow * (1 - (i / 10) ** 2), y0 + 21 * i] for s in (1, -1) for i in (range(-10, 11) if s == 1 else range(10, -11, -1))] if f > 0 else [[x0 + s * (8 + 16 * (i / 10) ** 2), y0 + 21 * i] for s in (1, -1) for i in (range(-10, 11) if s == 1 else range(10, -11, -1))]
    r.line(side, "glass", 2.5, fill=True)
    for s in (1, -1):
        r.add("disc", at=[x0 + s * abs(f) * px, y0], r=5, ink="plain")
        r.words("F", [x0 + s * abs(f) * px, y0 + 24], "soft", 22)
    ox, oy = x0 - px * u, y0 - up * tall
    r.arrow([ox, y0], [0, oy - y0], "force", "object", "n")
    for hit in (oy, y0 + (y0 - oy) * f / (u - f) if not none and abs(u - f) > 0.12 * abs(f) and abs(tall * f / (u - f) * up) < 205 else None, None):
        if hit is None:
            continue
        slope_ = (y0 - oy) / (f * px) if hit == oy else 0.0      # after the lens: through the focus, or level
        r.line([[ox, oy], [x0, hit]], "main", 2.5, grow=[0.0, 0.4])
        r.line([[x0, hit], _until([x0, hit], slope_)], "main", 2.5, grow=[0.4, 1.0])
        if not none and not real:
            r.line([[x0, hit], [x0 + w * px, y0 - up * M * tall]], "faint", 2, dash=True, grow=[0.4, 1.0])
    straight = (y0 - oy) / (x0 - ox)
    r.line([[ox, oy], _until([ox, oy], straight)], "good", 2.5, grow=[0.0, 1.0])
    if not none and not real:
        r.line([[ox, oy], [x0 + w * px, y0 - up * M * tall]], "faint", 2, dash=True, grow=[0.4, 1.0])
    if not none and 10 < x0 + w * px < 990:
        r.arrow([x0 + w * px, y0], [0, -up * M * tall], "other", "image", "s" if real else "n")
    elif not none:
        r.words("The image is off the drawing", [800 if real else 200, 470], "soft", 22)
    r.note = "Heights are drawn larger than lengths along the axis." if up > px * 1.05 else ""
    end = r.fit("u", max(u, abs(f)) * 1.6, 0.4)
    way = lambda d: abs(1 / (1 / f - 1 / d))
    us = [end * i / 120 for i in range(1, 121)]
    cap = max(4 * abs(f), min(way(u), 40 * abs(f)) * 1.2 if not none else 0)
    parts = [[d for d in us if d < f and way(d) <= cap], [d for d in us if d > f and way(d) <= cap]] if f > 0 else [us]
    r.graph("image", "Where the image is", ("Object's distance", "length"), ("Image's distance", "length"), [{"pts": [[d, way(d)] for d in p], "ink": "faint" if f > 0 and i == 0 else "main", "name": ("virtual" if i == 0 else "real") if f > 0 else ""} for i, p in enumerate(parts) if len(p) > 1], dots=[] if none or way(u) > cap else [[u, way(u), "main"]])
    big = lambda d: way(d) / d
    cap2 = max(4.0, 1.2 * min(abs(M), 40) if not none else 0)
    parts = [[d for d in us if d < f and big(d) <= cap2], [d for d in us if d > f and big(d) <= cap2]] if f > 0 else [us]
    r.graph("times", "How many times larger", ("Object's distance", "length"), ("Magnification", "times"), [{"pts": [[d, big(d)] for d in p], "ink": "faint" if f > 0 and i == 0 else "good", "name": ("virtual" if i == 0 else "real") if f > 0 else ""} for i, p in enumerate(parts) if len(p) > 1], dots=[] if none or big(u) > cap2 else [[u, abs(M), "good"]])
    return r


LENS = Experiment(
    "lens", "A lens", "the lens",
    [Size("distance", "Object's distance", "length", 0.3, 1e-4, 1e6, r"(?:the )?(?:object|candle|arrow|thing)?(?:'s)? ?(?:distance|place)|(?:the )?(?:object|candle)", "further away|further", "closer|nearer"),
     Size("focal", "Focal length", "length", 0.1, 1e-4, 1e4, r"(?:the |its )?(?:focal length|focus|lens)", "weaker", "stronger"),
     Size("object", "Object's height", "length", 0.02, 1e-5, 1e3, r"(?:the )?(?:object|candle|arrow)?(?:'s)? ?(?:height|size)", "taller", "shorter")],
    lens, r"(?:an? |the )?(?:(?:converging|convex|diverging|concave|thin|magnifying) )+(?:lens|glass)|(?:an? |the )?(?:lens |ray )?diagram of a lens|(?:an? |the )?lens (?:ray )?diagram|(?:how )?light (?:goes |going |passes |passing )?through a lens", r"(?:an? |the )?lens",
    [Choice("shape", "Shape", "converging", {"converging": ("Converging", r"(?:a )?(?:converging|convex|magnifying)(?: (?:lens|glass|one))?", "The lens is converging now"), "diverging": ("Diverging", r"(?:a )?(?:diverging|concave)(?: (?:lens|one))?", "The lens is diverging now")})], "Where the image is and how large, with the rays")


# ---------- a circuit ----------
def circuit(v: dict, scale: dict, before: Result | None) -> Result:
    V, A, B, row = v["voltage"], v["first"], v["second"], v["wired"] == "series"
    whole = A + B if row else A * B / (A + B)
    I = V / whole
    ia, ib = (I, I) if row else (V / A, V / B)
    r = Result("", ("current", "power"), scale=dict(scale), t=moments(1.0, 2), lasts=4.0, after="round")
    r.figures = [Figure("current", "Current from the battery", "current", I, "the current"), Figure("whole", "Resistance together", "resistance", whole, "the resistance together"), Figure("power", "Power together", "power", V * I, "the power"),
                 *([Figure("va", "Voltage over the first", "voltage", I * A, "the voltage over the first"), Figure("vb", "Voltage over the second", "voltage", I * B, "the voltage over the second")] if row else [Figure("ia", "Current in the first", "current", ia, "the current in the first"), Figure("ib", "Current in the second", "current", ib, "the current in the second")])]
    r.assumes = ["the battery holds its voltage whatever is taken from it, and the wires have no resistance", "The resistors keep their value as they warm up."]
    r.works = [f"Together: R = {'R₁ + R₂' if row else 'R₁R₂ / (R₁ + R₂)'} = {shown('resistance', whole)}", f"I = V / R = {shown('current', I)}", f"P = V I = {shown('power', V * I)}"]
    r.how = f"{'One after the other they add up' if row else 'Side by side, one over each adds up'} to {said('resistance', whole)}, and the current is the voltage over that."
    r.said = f"The battery gives {said('current', I)}, which is {said('power', V * I)}."
    x0, x1, y0, y1 = 200.0, 800.0, 90.0, 410.0
    fast = r.fit("flow", max(I, ia, ib), 0.1)
    speed = lambda i: 70 + 330 * (i / fast)

    def resistor(x, y, name, ohms, flat=True):
        r.add("box", at=[x, y], w=130 if flat else 48, h=48 if flat else 130, ink="other", s="")
        r.words(shown("resistance", ohms), [x, y] if flat else [x + 36, y], "other", 24, "c" if flat else "e")
        r.words(name, [x, y - 42] if flat else [x + 36, y - 30], "soft", 20, "c" if flat else "e")
    if row:
        loop = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
        r.line(loop, "plain", 3)
        r.add("flow", pts=loop, speed=speed(I), ink="main")
        resistor(500, y0, "first", A)
        resistor(500, y1, "second", B)
        r.words(shown("voltage", I * A), [500, y0 + 48], "good", 24)
        r.words(shown("voltage", I * B), [500, y1 + 48], "good", 24)
        r.words(shown("current", I), [x1 + 16, 250], "main", 26, "e")
    else:
        m = 520.0
        r.line([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]], "plain", 3)
        r.line([[m, y0], [m, y1]], "plain", 3)
        back = lambda x, i: [[x, y0], [x, y1]]
        r.add("flow", pts=[[m, y1], [x0, y1], [x0, y0], [m, y0]], speed=speed(I), ink="main")
        r.add("flow", pts=back(m, ia), speed=speed(ia), ink="main")
        r.add("flow", pts=[[m, y0], [x1, y0], [x1, y1], [m, y1]], speed=speed(ib), ink="main")
        resistor(m, 250, "first", A, False)
        resistor(x1, 250, "second", B, False)
        r.words(shown("current", I), [360, y0 - 28], "main", 26)
        r.words(shown("current", ia), [m + 36, 282], "main", 24, "e")
        r.words(shown("current", ib), [x1 + 36, 282], "main", 24, "e")
    r.add("battery", at=[x0, 250], ink="force")
    r.words(shown("voltage", V), [x0 - 50, 250], "force", 26, "w")
    r.note = "The dots go faster where more current flows, from plus to minus."
    end = r.fit("volts", V * 1.3, 0.3)
    r.graph("current", "Current as the voltage goes up", ("Voltage", "voltage"), ("Current", "current"), [{"pts": [[0, 0], [end, end / whole]], "ink": "main"}], dots=[[V, I, "main"]])
    r.graph("power", "Power as the voltage goes up", ("Voltage", "voltage"), ("Power", "power"), [{"pts": [[end * i / 24, (end * i / 24) ** 2 / whole] for i in range(25)], "ink": "good"}], dots=[[V, V * I, "good"]])
    return r


CIRCUIT = Experiment(
    "circuit", "A circuit", "the circuit",
    [Size("voltage", "Battery", "voltage", 9, 1e-3, 1e6, r"(?:the |its )?(?:voltage|battery|volts|supply)", "stronger", "weaker"),
     Size("first", "First resistor", "resistance", 100, 1e-3, 1e12, r"(?:the )?(?:first|1st|left|top)(?: (?:resistor|resistance|one))|(?:the )?(?:resistor|resistance)(?: (?:one|1))?|r1", "", ""),
     Size("second", "Second resistor", "resistance", 200, 1e-3, 1e12, r"(?:the )?(?:second|2nd|other|right|bottom)(?: (?:resistor|resistance|one))|(?:the )?(?:resistor|resistance) (?:two|2)|r2", "", "")],
    circuit, r"(?:an? |the )?(?:(?:simple|electric|electrical|series|parallel|battery) )*circuit(?: with (?:two|2) resistors)?|(?:two|2) (?:resistors|resistances|light ?bulbs|lamps) (?=in )|ohm'?s law|ohms law", r"(?:an? |the )?(?:battery|resistors?)",
    [Choice("wired", "Wired", "series", {"series": ("In series", r"(?:(?:wired |connected )?in )?series(?: circuit)?|one after (?:the other|another)", "They are in series now"), "parallel": ("In parallel", r"(?:(?:wired |connected )?in )?parallel(?: circuit)?|side by side", "They are in parallel now")})], "Two resistors, one after the other or side by side")


# ---------- radioactive decay ----------
DAY, YEAR = 86400.0, 31557600.0
ISOTOPES = [("carbon 14", r"carbon ?-?14", 5700 * YEAR), ("iodine 131", r"iodine ?-?131|radioactive iodine", 8.02 * DAY), ("radon 222", r"radon(?: ?-?222)?", 3.82 * DAY), ("cobalt 60", r"cobalt ?-?60", 5.27 * YEAR), ("caesium 137", r"c(?:a)?esium ?-?137", 30.05 * YEAR),
            ("uranium 238", r"uranium ?-?238|uranium", 4.468e9 * YEAR), ("uranium 235", r"uranium ?-?235", 7.04e8 * YEAR), ("technetium 99m", r"technetium(?: ?-?99 ?m?)?", 6.007 * 3600), ("tritium", r"tritium", 12.32 * YEAR), ("americium 241", r"americium(?: ?-?241)?", 432.6 * YEAR), ("polonium 210", r"polonium(?: ?-?210)?", 138.38 * DAY)]


def _power(v: float) -> str:
    """1e-06 as it is written in a book: 1 × 10⁻⁶."""
    if 1e-3 <= abs(v) < 1e5:
        return f"{v:.3g}"
    a, b = f"{v:.2e}".split("e")
    return f"{float(a):g} × 10{str(int(b)).translate(str.maketrans('-0123456789', '⁻⁰¹²³⁴⁵⁶⁷⁸⁹'))}"


def decay(v: dict, scale: dict, before: Result | None) -> Result:
    T, N, seen = v["half"], int(v["atoms"]), 5
    lam = math.log(2) / T
    dice = random.Random(20261226)
    ends = sorted(-math.log(1 - dice.random()) / lam for _ in range(N))   # when each one goes, by chance
    r = Result("", ("after1", "constant"), scale=dict(scale), t=moments(seen * T, 201), clock="time", lasts=10.0, after="again")
    left = []
    i = 0
    for t in r.t:
        while i < N and ends[i] <= t:
            i += 1
        left.append(N - i)
    r.series = {"n": left}
    r.figures = [Figure("after1", "One half-life", "time", T, "the half-life"), Figure("expected", f"To be expected after {seen} of them", "count", N / 2 ** seen, "", f"{shown('count', N / 2 ** seen)} of {N}"), Figure("counted", "Left here, by chance", "count", left[-1], "", f"{left[-1]} of {N}"), Figure("constant", "Chance to go each second", "count", lam, "", f"{_power(lam)}"), Figure("tenth", "A tenth is left after", "time", math.log(10) / lam, "the time until a tenth is left")]
    r.main = ("after1", "tenth")
    r.assumes = ["every atom has the same chance to go in each second, whatever its age and whatever the others do", f"With only {N} atoms chance shows: the dots stray from the curve. What they turn into is taken as stable."]
    r.works = ["N = N₀ · 2^(−t / T)", f"Decay constant: λ = ln 2 / T = {_power(lam)} per second", f"A tenth is left after 3.32 half-lives, {shown('time', math.log(10) / lam)}"]
    r.how = "After every half-life half of what was left is gone, so a half, then a quarter, then an eighth. Which atom goes when is pure chance."
    r.said = f"Half of them are gone after {said('time', T)}, three quarters after {said('time', 2 * T)}, and after five half-lives about 3 percent are left."
    cols = max(1, math.ceil(math.sqrt(N * 2.05)))
    rows = math.ceil(N / cols)
    gap = min(900 / cols, 430 / rows)
    places = [(500 + gap * (i % cols - (cols - 1) / 2), 240 + gap * (i // cols - (rows - 1) / 2)) for i in range(N)]
    dice.shuffle(places)
    r.add("atoms", dots=[[round(x, 1), round(y, 1), min(1e30, e)] for (x, y), e in zip(places, ends)], r=max(2.0, gap * 0.33), ink="main")
    r.note = clocked_time(T, seen)
    r.graph("left", "How many are left", ("Time", "time"), ("Atoms", "count"), [{"pts": [[seen * T * i / 60, N * 2 ** (-seen * i / 60)] for i in range(61)], "ink": "good", "name": "to be expected"}, {"pts": [[t, n] for t, n in zip(r.t[::2], left[::2])], "ink": "main", "name": "these atoms"}], dots=[["t", "n", "main"]])
    r.graph("gone", "Half-lives", ("Number of half-lives", "count"), ("Share that is left", "share"), [{"pts": [[seen * i / 60, 2 ** (-seen * i / 60)] for i in range(61)], "ink": "good"}], dots=[[i, 2.0 ** -i, "good"] for i in range(seen + 1)])
    return r


def clocked_time(T: float, seen: int) -> str:
    return f"{seen} half-lives, {shown('time', seen * T)}, in 10 seconds."


DECAY = Experiment(
    "decay", "Radioactive decay", "it",
    [Size("half", "Half-life", "time", 8.02 * DAY, 1e-6, 1e19, r"(?:the |its |a )?(?:half ?-?life|half ?-?lives)", "longer|slower", "shorter|faster"),
     Size("atoms", "Number of atoms", "count", 400, 10, 1000, r"(?:the )?(?:atoms|nuclei|number of (?:atoms|nuclei))", "more atoms", "fewer atoms|less atoms", whole=True)],
    decay, r"(?:the )?(?:radioactive |nuclear )decay|(?:an? |the )?half ?-?li(?:fe|ves)(?: of)?|(?:the )?decay of (?:carbon|iodine|radon|cobalt|c(?:a)?esium|uranium|technetium|tritium|americium|polonium)[\w -]*|radioactivity", r"(?:the )?decay", about="Atoms going one by one, and the curve they follow",
    sets=[*[(rf"(?:(?:for|of|with) )?(?:{rx})", {"half": T}, f"This is {name}", "") for name, rx, T in sorted(ISOTOPES, key=lambda x: -len(x[1]))]])


# ---------- a gas ----------
def gas(v: dict, scale: dict, before: Result | None) -> Result:
    n, T, V = v["amount"], v["temperature"], v["volume"]
    P = n * R_GAS * T / V
    M = 0.0280134                       # nitrogen, which most of the air is
    fast = math.sqrt(3 * R_GAS * T / M)
    r = Result("", ("pressure", "fast"), scale=dict(scale), t=moments(1.0, 2), lasts=6.0, after="round")
    r.figures = [Figure("pressure", "Pressure", "stress", P, "the pressure"), Figure("air", "Next to the air outside", "times", P / 101325, "the pressure next to the air outside"), Figure("fast", "How fast the molecules go", "speed", fast, "the speed of the molecules"), Figure("energy", "Energy of their motion", "energy", 1.5 * n * R_GAS * T, "the energy of their motion")]
    r.assumes = ["it is an ideal gas: the molecules take no room and don't pull on each other", "The speed is for nitrogen, and the energy counts only their motion along, not their spin. Near freezing into a liquid, or squeezed hard, a real gas strays from this."]
    r.works = [f"p V = n R T, so p = {n:.3g} · 8.314 · {T:.4g} / {V:.4g} = {shown('stress', P)}", f"Speed = √(3 R T / M) = {shown('speed', fast)}"]
    r.how = f"Pressure times volume is the amount times the gas constant times the temperature in kelvin, which gives {said('stress', P)}."
    r.said = f"The pressure is {said('stress', P)}, {said('ratio', P / 101325)} times the air outside, and the molecules go at about {said('speed', fast)}."
    if P > 5e6:
        r.warns = "Squeezed that hard a real gas no longer behaves like this, so the figure is only rough."
    elif T < 80:
        r.warns = "That cold, nitrogen would be a liquid."
    tall = 330 * V / r.fit("volume", V, 0.12)
    x0, x1, y1 = 330.0, 670.0, 440.0
    top = y1 - tall
    r.line([[x0, 60], [x0, y1], [x1, y1], [x1, 60]], "plain", 4)
    r.add("box", at=[500, top - 13], w=x1 - x0 - 6, h=26, ink="force", s="")
    r.line([[500, top - 26], [500, 24]], "force", 9)
    r.add("gas", box=[x0 + 8, top + 8, x1 - 8, y1 - 8], n=int(min(160, max(6, 60 * n / r.fit("moles", n, 0.1)))), speed=60 + 240 * math.sqrt(T / r.fit("hot", T, 0.05)), ink="main")
    r.measure([x1 + 40, y1], [x1 + 40, top], shown("volume", V), "e")
    r.words(shown("stress", P), [x0 - 40, (y1 + top) / 2], "main", 30, "w")
    r.words(shown("temperature", T), [x0 - 40, (y1 + top) / 2 + 36], "soft", 24, "w")
    r.note = "The dots only show that they move and how much room they have. There are far more of them, and they are far smaller and quicker."
    end = r.fit("vol", V * 1.8, 0.3)
    r.graph("volume", "Squeezing it, at this temperature", ("Volume", "volume"), ("Pressure", "stress"), [{"pts": [[x, n * R_GAS * T / x] for x in (V * 0.35 * (end / (V * 0.35)) ** (i / 50) for i in range(51))], "ink": "main"}], dots=[[V, P, "main"]])
    hot = r.fit("kelvin", T * 1.5, 0.35)
    r.graph("temperature", "Heating it, in this space", ("Temperature", "temperature"), ("Pressure", "stress"), [{"pts": [[0, 0], [hot, n * R_GAS * hot / V]], "ink": "good"}], dots=[[T, P, "good"]])
    return r


GAS = Experiment(
    "gas", "A gas under a piston", "the gas",
    [Size("volume", "Volume", "volume", 0.0249, 1e-9, 1e6, r"(?:the |its )?(?:volume|space|piston|cylinder)", "bigger|larger", "smaller"),
     Size("temperature", "Temperature", "temperature", 300, 1, 1e5, r"(?:the |its )?(?:temperature|heat)", "hotter|warmer", "colder|cooler", 1.2),
     Size("amount", "Amount", "amount", 1, 1e-9, 1e6, r"(?:the )?(?:amount|gas|moles|molecules)", "more gas", "less gas")],
    gas, r"(?:an? |the )?(?:ideal )?gas (?:in|under|with) an? (?:piston|box|cylinder|container)|(?:an? |the )?ideal gas(?: law)?|(?:the )?gas laws?|boyle'?s law|charles'?s? law|(?:an? |the )?(?:gas )?piston(?: with gas)?", r"(?:an? |the )?gas", about="Pressure, volume and temperature")
