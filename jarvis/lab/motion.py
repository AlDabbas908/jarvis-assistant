"""Things that move: thrown, dropped, swinging, on a spring, hitting each other, or going round a planet."""
from __future__ import annotations

import math

from .result import MOMENTS, WIDTH, Choice, Experiment, Figure, Impossible, Result, Size, moments
from .statics import GRAVITY
from .units import said, shown

AIR = 1.225          # kg/m³, at sea level and 15 °C
DRAG = 0.47          # of a smooth ball


def along(ts: list[float], known: list[float], values: list[float]) -> list[float]:
    """`values`, which are for the moments `known`, at the moments `ts`."""
    out, i = [], 0
    for t in ts:
        while i < len(known) - 2 and known[i + 1] < t:
            i += 1
        a, b = known[i], known[i + 1]
        k = 0.0 if b == a else min(1.0, max(0.0, (t - a) / (b - a)))
        out.append(values[i] + k * (values[i + 1] - values[i]))
    return out


def pace(T: float, least: float = 2.5, most: float = 9.0) -> float:
    """How long it takes on the screen: as in life, unless that would be too quick to see or too long to wait for."""
    return min(most, max(least, T))


def clocked(r: Result, T: float) -> str:
    """ "8 times slower than it is", for under the drawing."""
    k = r.lasts / T
    if 0.98 < k < 1.02:
        return "At the speed it really happens."
    return f"Shown {_much(k)} times slower than it is." if k > 1 else f"Shown {_much(1 / k)} times faster than it is."


def _much(k: float) -> str:
    return f"{float(f'{k:.2g}'):,g}" if k < 1e6 else said("count", k)


AIRS = Choice("air", "Air", "none", {"none": ("No air", r"(?:without|no|remove|turn off|take away|ignore|switch off|ignoring)(?: the)?(?: any)? (?:air(?: resistance)?|drag)|in a vacuum", "There is no air now"), "air": ("Air resistance", r"(?:with|add|include|including|put in|turn on|switch on|count)(?: the| some)? (?:air(?: resistance)?|drag)|(?:in|through) (?:the )?air", "There is air in the way now")})
BALL = [Size("mass", "Mass", "mass", 0.45, 1e-5, 1e5, r"(?:the |its )?(?:mass|weight|ball)", "heavier", "lighter"), Size("size", "Diameter", "small", 0.22, 1e-3, 50, r"(?:the |its )?(?:diameter|size)", "bigger|larger", "smaller")]


KINDS = [(rf"an? (?:{rx})", {"mass": m, "size": d}, f"It is {name} now", "") for name, rx, m, d in (
    ("a bowling ball", r"bowling ball", 7.0, 0.217), ("a tennis ball", r"(?<!table )tennis ball", 0.058, 0.067), ("a football", r"football|soccer ball", 0.43, 0.22), ("a basketball", r"basketball", 0.62, 0.24),
    ("a golf ball", r"golf ball", 0.0459, 0.0427), ("a table tennis ball", r"(?:table tennis|ping ?pong) ball", 0.0027, 0.04), ("a cannonball", r"cannon ?ball", 5.4, 0.112), ("a baseball", r"baseball", 0.145, 0.0737))]


def _drag(v: dict) -> float:
    """Newtons for each (m/s)² of speed."""
    return 0.5 * AIR * DRAG * math.pi * v["size"] ** 2 / 4


# ---------- thrown ----------
def flight(u: float, angle: float, h: float, g: float, k: float = 0.0) -> tuple[list, list, list, list, list]:
    """(t, x, y, vx, vy) until it lands, from the height h. k: drag over mass, for each (m/s)²."""
    vx, vy, x, y, t = u * math.cos(angle) if abs(angle) < math.pi / 2 else 0.0, u * math.sin(angle), 0.0, h, 0.0
    T = (vy + math.sqrt(vy * vy + 2 * g * h)) / g
    if not k:
        ts = moments(T, 241)
        return ts, [vx * t for t in ts], [max(0.0, h + vy * t - g * t * t / 2) for t in ts], [vx] * 241, [vy - g * t for t in ts]
    dt, out = max(T, 1e-6) / 4000, [(t, x, y, vx, vy)]
    slow = math.sqrt(g / k)
    dt = min(dt, 0.02 / (k * max(u, slow)))

    def change(vx, vy):
        s = k * math.hypot(vx, vy)
        return -s * vx, -g - s * vy
    while y >= 0 and len(out) < 400_000:
        a1 = change(vx, vy)
        a2 = change(vx + a1[0] * dt / 2, vy + a1[1] * dt / 2)
        a3 = change(vx + a2[0] * dt / 2, vy + a2[1] * dt / 2)
        a4 = change(vx + a3[0] * dt, vy + a3[1] * dt)
        ax, ay = ((a1[i] + 2 * a2[i] + 2 * a3[i] + a4[i]) / 6 for i in (0, 1))
        x, y = x + vx * dt + (a1[0] + a2[0] + a3[0]) * dt * dt / 6, y + vy * dt + (a1[1] + a2[1] + a3[1]) * dt * dt / 6
        vx, vy, t = vx + ax * dt, vy + ay * dt, t + dt
        out.append((t, x, y, vx, vy))
    if y >= 0:
        raise Impossible("With that much air for its weight it takes too long to come down for me to work out.")
    a, b = out[-2], out[-1]
    f = a[2] / (a[2] - b[2]) if a[2] != b[2] else 1.0
    out[-1] = tuple(p + f * (q - p) for p, q in zip(a, b))
    every = max(1, len(out) // 2000)
    out = out[:-1:every] + [out[-1]]
    return tuple(map(list, zip(*out)))


def throw(v: dict, scale: dict, before: Result | None) -> Result:
    u, deg, h, g, m = v["speed"], v["angle"], v["height"], v["gravity"], v["mass"]
    airy = v["air"] == "air"
    if h <= 0 and deg <= 0:
        raise Impossible("From the ground it has to be thrown upwards. Give it an angle above zero, or a height to start from.")
    known = flight(u, math.radians(deg), h, g, _drag(v) / m if airy else 0.0)
    T, far, high = known[0][-1], known[1][-1], max(known[2])
    if T <= 0:
        raise Impossible("It would land the moment it is thrown.")
    if not airy and deg > 0:
        high = h + (u * math.sin(math.radians(deg))) ** 2 / (2 * g)
    lands = math.hypot(known[3][-1], known[4][-1])
    r = Result("", ("range", "height", "time"), scale=dict(scale), t=moments(T), clock="time", lasts=pace(T))
    r.series = {k: along(r.t, known[0], known[i]) for i, k in ((1, "x"), (2, "y"), (3, "vx"), (4, "vy"))}
    r.figures = [Figure("range", "Lands after", "length", far, "the distance"), Figure("height", "Highest point", "length", high, "the highest point"), Figure("time", "In the air for", "time", T, "the time in the air"), Figure("lands", "Speed as it lands", "speed", lands, "the speed as it lands")]
    r.assumes = [f"{'the drag is that of a smooth ball at sea level, and it has no spin or wind' if airy else 'there is no air resistance'}, and the ground is flat", f"Gravity is the same all the way, {shown('acceleration', g)}."]
    if airy:
        r.assumes += [f"Drag = ½ ρ C A v², with ρ = {AIR} kg/m³ and C = {DRAG}. Real balls are between about 0.2 and 0.5, depending on their speed and surface."]
        r.works = ["Worked out step by step, as no formula gives it (Runge-Kutta).", f"m a = m g − ½ ρ C A v², where ½ ρ C A = {_drag(v):.3g} kg/m"]
        r.how = "With air there is no formula for it. I work out the forces and move it on by a small step, thousands of times until it lands."
    else:
        r.works = [f"Along: x = u cos θ · t, with u cos θ = {shown('speed', known[3][0])}", f"Up: y = h + u sin θ · t − ½ g t², with u sin θ = {shown('speed', known[4][0])}", f"It lands when y = 0: t = {shown('time', T)}"]
        r.how = f"It goes along at a steady {said('speed', known[3][0])}, and up at {said('speed', known[4][0])} which gravity takes away. It lands when its height is back to zero, after {said('time', T)}."
    r.said = f"It lands {said('length', far)} away after {said('time', T)}, and gets {said('length', high)} high." if far else f"It goes {said('length', high)} high, and is down again after {said('time', T)}."
    if max(far, high) > 5e4:
        r.warns = "At that size the ground is no longer flat, so the figures are only rough."
    elif airy and u > 250:
        r.warns = "That close to the speed of sound the air holds it back much more than this, so the figures are only rough."
    # the drawing, with both ways to the same scale
    vac = flight(u, math.radians(deg), h, g) if airy else None
    wide, tall = max(far, vac[1][-1] if vac else 0), max(high, max(vac[2]) if vac else 0)
    px = min(820 / r.fit("x", max(wide, 1e-9), 0.3), 380 / r.fit("y", max(tall, 1e-9), 0.2)) if max(wide, tall) > 0 else 1
    x0, y0 = max(70.0, (WIDTH - px * wide) / 2 - 40) if px * wide < 500 else 70.0, 450.0
    r.ground([20, y0], [WIDTH - 20, y0])
    if h:
        r.line([[x0 - 26, y0], [x0 - 26, y0 - px * h], [x0, y0 - px * h], [x0, y0]], "body", 2.5, fill=True)
        r.words(shown("length", h), [x0 - 34, y0 - px * h / 2], "soft", 22, "w") if x0 > 110 else None
    if vac:
        r.line([[x0 + px * a, y0 - px * b] for a, b in zip(vac[1][::6], vac[2][::6])], "faint", 2, dash=True)
        r.words("without air", [min(WIDTH - 90, x0 + px * vac[1][-1]), y0 - 24], "soft", 20, "c")
    at = [["x", px, x0], ["y", -px, y0]]
    r.add("trail", at=at, ink="main")
    reach = 95 / max(u, lands)
    r.arrow(at, [["vx", reach, 0], ["vy", -reach, 0]], "good")
    r.add("disc", at=at, r=11, ink="force")
    if deg > 0 and high * px > 40:
        i = max(range(len(known[2])), key=known[2].__getitem__)
        r.words(shown("length", high), [x0 + px * known[1][i], max(18, y0 - px * high - 24)], "main", 24)
    r.words(shown("length", far), [min(WIDTH - 70, max(70, x0 + px * far)), y0 + 32], "main", 24)
    r.note = clocked(r, T)
    r.graph("height", "Height", ("Time", "time"), ("Height", "length"), [{"pts": [[a, b] for a, b in zip(r.t[::3], r.series["y"][::3])], "ink": "main"}], dots=[["t", "y", "main"]])
    r.graph("speeds", "Speed along, and up", ("Time", "time"), ("Speed", "speed"), [{"pts": [[a, b] for a, b in zip(r.t[::3], r.series["vx"][::3])], "ink": "good", "name": "along"}, {"pts": [[a, b] for a, b in zip(r.t[::3], r.series["vy"][::3])], "ink": "other", "name": "up"}], dots=[["t", "vx", "good"], ["t", "vy", "other"]], low=True)
    return r


THROW = Experiment(
    "throw", "A thrown ball", "the ball",
    [Size("speed", "Speed", "speed", 20, 0.01, 1e4, r"(?:the |its |throwing |launch )*(?:speed|velocity)|(?:the )?throw", "faster|harder", "slower|softer"),
     Size("angle", "Angle", "angle", 45, -89, 90, r"(?:the |its |throwing |launch )*(?:angle|direction)", "steeper|higher", "flatter|lower|shallower", 1.2, first=5.0),
     Size("height", "Starting height", "length", 0, 0, 1e5, r"(?:the |its |starting |launch )*(?:height|cliff|tower|building)", "higher up", "lower down", first=2.0), *BALL, GRAVITY],
    throw,
    r"(?:an? |the )?(?:projectile(?: motion)?|(?:thrown|kicked|launched) (?:ball|stone|rock)|(?:ball|stone|rock|football|cannon ?ball|basketball|tennis ball|arrow|projectile)(?: (?:being|that is|that's|is))? (?:thrown|kicked|launched|fired|shot|hit))|(?:me )?(?:throw(?:ing)?|kick(?:ing)?|launch(?:ing)?|fir(?:e|ing)) an? (?:ball|stone|rock|football|cannon ?ball|basketball|tennis ball|projectile)",
    r"(?:an? |the )?(?:cannon|throw|ball)", [AIRS], "How far and how high it goes, with air or without",
    [(r"(?:straight |directly |vertically )up(?:wards)?", {"angle": 90.0}, "It goes straight up now", ""), (r"(?:horizontally|straight out|sideways|level|flat)", {"angle": 0.0}, "It goes out level now", ""), *KINDS])


# ---------- dropped ----------
def drop(v: dict, scale: dict, before: Result | None) -> Result:
    h, g, m = v["height"], v["gravity"], v["mass"]
    airy = v["air"] == "air"
    k = _drag(v) / m if airy else 0.0
    vac = math.sqrt(2 * h / g)
    end = math.sqrt(g / k) if airy else 0.0       # its terminal speed
    if airy:
        T = end / g * math.acosh(math.exp(min(700, g * h / end ** 2))) if g * h / end ** 2 < 600 else (g * h / end ** 2 + math.log(2)) * end / g
        speed = lambda t: end * math.tanh(g * t / end)
        fell = lambda t: end * end / g * _lncosh(g * t / end)
    else:
        T, speed, fell = vac, lambda t: g * t, lambda t: g * t * t / 2
    lands = speed(T)
    r = Result("", ("time", "speed"), scale=dict(scale), t=moments(T), clock="time", lasts=pace(T, 1.6))
    r.series = {"y": [max(0.0, h - fell(t)) for t in r.t], "v": [speed(t) for t in r.t]}
    r.figures = [Figure("time", "Falls for", "time", T, "the time"), Figure("speed", "Speed as it lands", "speed", lands, "the speed as it lands"), *([Figure("end", "Fastest it can fall", "speed", end, "its fastest speed"), Figure("vacuum", "Without air it takes", "time", vac, "the time without air")] if airy else []),
                 Figure("energy", "Energy as it lands", "energy", m * lands ** 2 / 2, "the energy")]
    r.assumes = [f"{'the drag is that of a smooth ball at sea level' if airy else 'there is no air resistance'}, and it starts from rest", f"Gravity is the same all the way, {shown('acceleration', g)}."]
    if airy:
        r.assumes += [f"Drag = ½ ρ C A v², with ρ = {AIR} kg/m³ and C = {DRAG}. Real balls are between about 0.2 and 0.5."]
        r.works = [f"Fastest: v = √(m g / ½ ρ C A) = {shown('speed', end)}", f"v = {shown('speed', end)} · tanh(g t / {shown('speed', end)})"]
        r.how = f"It gets faster until the drag is as strong as its weight, which is at {said('speed', end)}."
    else:
        r.works = [f"t = √(2 h / g) = {shown('time', T)}", f"v = g t = √(2 g h) = {shown('speed', lands)}"]
        r.how = "The time is the square root of twice the height over gravity, and the speed is gravity times that time. Its mass doesn't matter."
    r.said = f"It falls for {said('time', T)} and lands at {said('speed', lands)}" + (f", {'as fast as it can fall' if lands > 0.99 * end else said('share', lands / end) + ' of the fastest it can fall'}." if airy else ".")
    if h > 5e4:
        r.warns = "From that high gravity isn't the same all the way" + (", nor is the air" if airy else "") + ", so the figures are only rough."
    px, y0, x = 390 / r.fit("height", h, 0.3), 455.0, 500.0
    r.ground([180, y0], [820, y0])
    r.line([[x - 150, y0 - px * h], [x - 60, y0 - px * h]], "plain", 3)
    r.measure([x - 180, y0], [x - 180, y0 - px * h], shown("length", h), "w")
    at = [x, ["y", -px, y0 - 13]]
    r.line([[x, y0 - px * h], [x, ["y", -px, y0 - 13]]], "faint", 2, dash=True)
    r.arrow(at, [0, ["v", 90 / max(lands, 1e-9), 0]], "good")
    r.add("disc", at=at, r=13, ink="force")
    r.words(shown("speed", lands), [x + 90, y0 - 26], "main", 26, "e")
    r.note = clocked(r, T)
    r.graph("speed", "Speed", ("Time", "time"), ("Speed", "speed"), [*([{"pts": [[0, end], [T, end]], "ink": "faint", "name": "fastest it can fall", "dash": True}] if airy and end < 3 * lands else []), {"pts": [[a, b] for a, b in zip(r.t[::3], r.series["v"][::3])], "ink": "main"}], dots=[["t", "v", "main"]])
    r.graph("height", "Height", ("Time", "time"), ("Height", "length"), [{"pts": [[a, b] for a, b in zip(r.t[::3], r.series["y"][::3])], "ink": "main"}], dots=[["t", "y", "main"]])
    return r


def _lncosh(x: float) -> float:
    return abs(x) + math.log1p(math.exp(-2 * abs(x))) - math.log(2)


DROP = Experiment(
    "drop", "A falling ball", "the ball",
    [Size("height", "Height", "length", 20, 1e-3, 1e5, r"(?:the |its )?(?:height|cliff|tower|building|drop)", "higher", "lower"), *BALL, GRAVITY],
    drop,
    r"(?:an? |the )?(?:free ?fall|(?:falling|dropped) (?:ball|stone|rock|object|weight)|(?:ball|stone|rock|apple|object|bowling ball|cannon ?ball|tennis ball)(?: (?:being|that is|that's|is))? (?:falling|dropped))|(?:me )?drop(?:ping)? an? (?:ball|stone|rock|apple|bowling ball|cannon ?ball|tennis ball|football|golf ball|weight)",
    r"(?:an? |the )?(?:drop|fall)", [AIRS], "How long it falls and how fast it lands", KINDS)


# ---------- a pendulum ----------
def period(L: float, g: float, start: float) -> float:
    """Of a pendulum let go at `start` radians, exactly: 2 pi sqrt(L/g) over the arithmetic-geometric mean of 1 and cos(start/2)."""
    a, b = 1.0, math.cos(start / 2)
    while abs(a - b) > 1e-15:
        a, b = (a + b) / 2, math.sqrt(a * b)
    return 2 * math.pi * math.sqrt(L / g) / a


def swing(L: float, g: float, start: float, T: float, n: int, steps: int = 40) -> tuple[list[float], list[float]]:
    """(the angles, how fast they change) at n moments up to T."""
    q, w, dt = start, 0.0, T / (n - 1) / steps
    qs, ws = [q], [w]
    f = lambda q: -g / L * math.sin(q)
    for i in range((n - 1) * steps):
        k1, k2 = f(q), f(q + w * dt / 2)
        k3 = f(q + w * dt / 2 + k1 * dt * dt / 4)
        k4 = f(q + w * dt + k2 * dt * dt / 2)
        q, w = q + w * dt + (k1 + k2 + k3) * dt * dt / 6, w + (k1 + 2 * k2 + 2 * k3 + k4) * dt / 6
        if (i + 1) % steps == 0:
            qs.append(q)
            ws.append(w)
    return qs, ws


def pendulum(v: dict, scale: dict, before: Result | None) -> Result:
    L, deg, m, g = v["length"], v["angle"], v["mass"], v["gravity"]
    start, simple = math.radians(deg), 2 * math.pi * math.sqrt(L / g)
    T = period(L, g, start)
    fast = 2 * math.sqrt(g * L) * math.sin(start / 2)
    pull = m * g * (3 - 2 * math.cos(start))
    n = 2 * MOMENTS - 1
    r = Result("", ("period", "speed", "pull"), scale=dict(scale), t=moments(2 * T, n), clock="time", after="round", lasts=min(12.0, max(2.4, 2 * T)))
    qs, ws = swing(L, g, start, 2 * T, n)
    kin = [m * (L * w) ** 2 / 2 for w in ws]
    pot = [m * g * L * (1 - math.cos(q)) for q in qs]
    r.series = {"deg": [math.degrees(q) for q in qs], "sin": [math.sin(q) for q in qs], "cos": [math.cos(q) for q in qs], "vx": [w * math.cos(q) for q, w in zip(qs, ws)], "vy": [w * math.sin(q) for q, w in zip(qs, ws)], "kin": kin, "pot": pot}
    r.figures = [Figure("period", "One swing, there and back", "time", T, "one swing"), Figure("small", "By the simple formula", "time", simple, "the time by the simple formula"), Figure("speed", "Fastest, at the bottom", "speed", fast, "the speed at the bottom"), Figure("pull", "Pull in the string, at most", "force", pull, "the pull in the string")]
    r.assumes = ["all its mass is at the end of a string with no weight, and nothing slows it down", "The string stays straight." + (" From more than 90 degrees that takes a rod, not a string." if deg > 90 else "")]
    off = T / simple - 1
    r.works = [f"For small swings: T = 2π √(L / g) = {shown('time', simple)}", f"From {shown('angle', deg)} it takes {shown('share', off)} longer: T = {shown('time', T)}", f"v = √(2 g L (1 − cos θ)) = {shown('speed', fast)}", f"Pull = m g (3 − 2 cos θ) = {shown('force', pull)}"]
    r.how = f"For small swings the time is two pi times the square root of the length over gravity, {said('time', simple)}. From {said('angle', deg)} it is {said('share', off)} longer. The mass cancels out."
    r.said = f"One swing there and back takes {said('time', T)}, and it goes through the bottom at {said('speed', fast)}."
    wide = deg > 90
    long = r.fit("length", L, 0.25)
    px = (190 if wide else 370) / long
    x0, y0 = 500.0, 240.0 if wide else 50.0
    r.ground([x0 - 120, y0], [x0 + 120, y0], -1) if not wide else r.add("disc", at=[x0, y0], r=5, ink="plain")
    bob = [["sin", px * L, x0], ["cos", px * L, y0]]
    arc = [[x0 + px * L * math.sin(start * i / 20), y0 + px * L * math.cos(start * i / 20)] for i in range(-20, 21)]
    r.line(arc, "faint", 2, dash=True)
    r.line([[x0, y0], [x0, y0 + px * L]], "faint", 2, dash=True)
    r.line([[x0, y0], bob], "plain", 2.5)
    k = 90 / max(fast / L, 1e-9)
    r.arrow(bob, [["vx", k, 0], ["vy", -k, 0]], "good")
    r.add("disc", at=bob, r=20, ink="force")
    r.words(shown("length", L), [x0 + px * L * math.sin(-start) * 0.5 - 22, y0 + px * L * math.cos(start) * 0.5 - 6], "soft", 24, "w")
    r.words(shown("angle", deg), [x0 + (74 if not wide else 40) * math.sin(-start / 2), y0 + (110 if not wide else 62) * math.cos(start / 2)], "soft", 22)
    r.note = clocked(r, 2 * T)
    r.graph("angle", "Angle", ("Time", "time"), ("Angle", "angle"), [{"pts": [[a, b] for a, b in zip(r.t[::4], r.series["deg"][::4])], "ink": "main"}], dots=[["t", "deg", "main"]], low=True)
    r.graph("energy", "Energy", ("Time", "time"), ("Energy", "energy"), [{"pts": [[a, b] for a, b in zip(r.t[::4], kin[::4])], "ink": "good", "name": "of moving"}, {"pts": [[a, b] for a, b in zip(r.t[::4], pot[::4])], "ink": "other", "name": "of height"}], dots=[["t", "kin", "good"], ["t", "pot", "other"]])
    return r


PENDULUM = Experiment(
    "pendulum", "A pendulum", "the pendulum",
    [Size("length", "Length", "length", 1, 1e-3, 1e4, r"(?:the |its )?(?:length|string|rope|rod|pendulum)", "longer", "shorter"),
     Size("angle", "Starting angle", "angle", 20, 0.1, 175, r"(?:the |its |starting )*(?:angle|swing)", "wider|higher|further", "narrower|smaller|lower"),
     Size("mass", "Mass", "mass", 1, 1e-4, 1e6, r"(?:the |its )?(?:mass|weight|bob|ball)", "heavier", "lighter"), GRAVITY],
    pendulum, r"(?:an? |the )?(?:(?:simple|swinging) )*pendulum(?: (?:swinging|swing))?|(?:an? |the )?(?:ball|weight|mass|bob) (?:swinging )?on a (?:string|rope)", r"(?:an? |the )?swing", about="How long a swing takes, large ones too")


# ---------- a mass on a spring ----------
def spring(v: dict, scale: dict, before: Result | None) -> Result:
    m, k, A, c = v["mass"], v["stiffness"], v["pull"], v["damping"]
    w0, b = math.sqrt(k / m), c / (2 * m)
    z = b / w0
    if z < 1 - 1e-9:
        w = math.sqrt(w0 * w0 - b * b)
        T = 2 * math.pi / w
        where = lambda t: A * math.exp(-b * t) * (math.cos(w * t) + b / w * math.sin(w * t))
        speed = lambda t: -A * math.exp(-b * t) * w0 * w0 / w * math.sin(w * t)
    elif z > 1 + 1e-9:
        s = math.sqrt(b * b - w0 * w0)
        p, q = -b + s, -b - s
        if z > 100:
            p = -w0 * w0 / (b + s)
        T = 0.0
        where = lambda t: A * (p * math.exp(q * t) - q * math.exp(p * t)) / (p - q)
        speed = lambda t: A * p * q * (math.exp(q * t) - math.exp(p * t)) / (p - q)
    else:
        T = 0.0
        where, speed = lambda t: A * math.exp(-b * t) * (1 + b * t), lambda t: -A * b * b * t * math.exp(-b * t)
    long = 3 * T if T and z < 0.02 else min(5 * T, max(T, 5 / b)) if T else 7 / abs(p if z > 1 + 1e-9 else b)
    n = 2 * MOMENTS - 1
    r = Result("", ("period", "speed") if T else ("still",), scale=dict(scale), t=moments(long, n), clock="time", after="round" if not c else "again", lasts=min(10.0, max(3.0, long)))
    xs, vs = [where(t) for t in r.t], [speed(t) for t in r.t]
    kin, pot = [m * s * s / 2 for s in vs], [k * x * x / 2 for x in xs]
    r.series = {"x": xs, "v": vs, "kin": kin, "pot": pot}
    fast = A * w0 if not c else max(abs(speed(long * i / 4000)) for i in range(4001))
    still = 0.0
    if c:  # when it stays within 2 percent
        still = next((long * i / 4000 for i in range(4000, -1, -1) if abs(where(long * i / 4000)) > 0.02 * A), long)
        if still >= long * 0.999:
            still = math.log(50) / b if T else still
    r.figures = [*([Figure("period", "One swing", "time", T, "one swing"), Figure("frequency", "Frequency", "frequency", 1 / T, "the frequency")] if T else []), Figure("speed", "Fastest", "speed", fast, "the fastest speed"), Figure("force", "Pull of the spring, at most", "force", k * A, "the pull of the spring"), Figure("energy", "Energy put in", "energy", k * A * A / 2, "the energy"),
                 *([Figure("still", "Nearly still after", "time", still, "the time to come to rest"), Figure("ratio", "Damping ratio", "ratio", z, "the damping ratio")] if c else [])]
    r.assumes = [f"the spring has no weight and pulls in step with its stretch, and {'what slows it grows with its speed' if c else 'nothing slows it down'}", "It moves along a smooth table, so gravity plays no part. Hanging, it would swing the same about a lower point."]
    r.works = [f"T = 2π √(m / k) = {shown('time', 2 * math.pi / w0)}" + (", without damping" if c else ""), f"Fastest = A √(k / m) = {shown('speed', A * w0)}" + (", without damping" if c else ""), f"Energy = ½ k A² = {shown('energy', k * A * A / 2)}", *([f"Damping ratio = c / 2√(m k) = {shown('ratio', z)}" + (", so it swings" if T else ", so it creeps back without swinging")] if c else [])]
    r.how = f"The time is two pi times the square root of the mass over the stiffness, {said('time', 2 * math.pi / w0)}{' if nothing slows it' if c else ''}. How far you pull it doesn't matter."
    r.said = (f"One swing takes {said('time', T)}, and it goes at {said('speed', fast)} at its fastest" + (f". It is nearly still after {said('time', still)}." if c else ".")) if T else f"There is so much damping that it doesn't swing. It creeps back, and is nearly there after {said('time', still)}."
    px = 190 / r.fit("pull", A, 0.25)
    y, wall, rest = 250.0, 130.0, 560.0
    s = 62 + 44 * (m / r.fit("mass", m, 0.05)) ** (1 / 3)
    r.ground([wall, y - 90], [wall, y + s / 2], 1)
    r.ground([wall, y + s / 2], [900, y + s / 2])
    r.add("spring", a=[wall, y], b=[["x", px, rest - s / 2], y], ink="other")
    at = [["x", px, rest], y]
    r.add("box", at=at, w=s, h=s, ink="force", s="")
    r.words(shown("mass", m), [["x", px, rest], y], "force", 24)
    r.line([[rest, y - 100], [rest, y + s / 2 + 34]], "faint", 2, dash=True)
    r.arrow([["x", px, rest], y - s / 2 - 22], [["v", 100 / max(fast, 1e-9), 0], 0], "good")
    r.measure([rest, y + s / 2 + 54], [rest + px * A, y + s / 2 + 54], shown("small", A))
    r.note = clocked(r, long)
    r.graph("place", "How far it is from the middle", ("Time", "time"), ("Distance", "small"), [{"pts": [[a, b] for a, b in zip(r.t[::2], xs[::2])], "ink": "main"}], dots=[["t", "x", "main"]], low=min(xs) < -0.001 * A)
    r.graph("energy", "Energy", ("Time", "time"), ("Energy", "energy"), [{"pts": [[a, b] for a, b in zip(r.t[::2], kin[::2])], "ink": "good", "name": "of moving"}, {"pts": [[a, b] for a, b in zip(r.t[::2], pot[::2])], "ink": "other", "name": "in the spring"}], dots=[["t", "kin", "good"], ["t", "pot", "other"]])
    return r


SPRING = Experiment(
    "spring", "A mass on a spring", "the mass",
    [Size("mass", "Mass", "mass", 0.5, 1e-5, 1e6, r"(?:the |its )?(?:mass|weight|block|load)", "heavier", "lighter"),
     Size("stiffness", "Stiffness of the spring", "stiffness", 50, 1e-3, 1e9, r"(?:the |its )?(?:stiffness|spring(?: constant)?|k)", "stiffer|stronger", "softer|weaker"),
     Size("pull", "Distance it is pulled", "small", 0.1, 1e-5, 10, r"(?:the |its )?(?:pull|stretch|amplitude|distance|swing|displacement)", "further|wider|bigger", "less far|smaller|narrower"),
     Size("damping", "Damping", "damping", 0, 0, 1e7, r"(?:the )?(?:damping|friction|drag|resistance)", "", "", first=0.5)],
    spring, r"(?:an? |the )?(?:damped )?(?:mass|weight|block|ball|box) (?:bouncing |oscillating |bobbing )?(?:on|and) an? spring|(?:an? |the )?(?:(?:damped|simple) )*(?:harmonic (?:motion|oscillator|oscillation)|mass spring(?: system)?|oscillating spring)", r"(?:an? |the )?(?:spring|oscillator|oscillation)", about="How it swings, with or without damping",
    sets=[(r"damped", {"damping": 0.5}, "It is damped now", "")])


# ---------- a collision ----------
def crash(v: dict, scale: dict, before: Result | None) -> Result:
    m1, m2, u1, u2, e = v["mass"], v["mass2"], v["speed"], v["speed2"], v["bounce"]
    if u1 <= u2:
        raise Impossible("Then they never meet: the one on the left has to go to the right faster than the other.")
    total = m1 * u1 + m2 * u2
    V = total / (m1 + m2)
    v1, v2 = V - e * m2 * (u1 - u2) / (m1 + m2), V + e * m1 * (u1 - u2) / (m1 + m2)
    e0, e1 = (m1 * u1 ** 2 + m2 * u2 ** 2) / 2, (m1 * v1 ** 2 + m2 * v2 ** 2) / 2
    top = max(map(abs, (u1, u2, v1, v2)))
    tc = 1.0
    r = Result("", ("v1", "v2", "lost"), scale=dict(scale), t=moments(2.4), lasts=4.8, after="again")
    side = lambda m: 46 + 60 * (m / r.fit("mass", max(m1, m2), 0.05)) ** (1 / 3)
    a, b = side(m1), side(m2)
    px = 330 / r.fit("speed", top, 0.35)
    r.series = {"x1": [(u1 if t < tc else v1) * (t - tc) for t in r.t], "x2": [(u2 if t < tc else v2) * (t - tc) for t in r.t], "v1": [u1 if t < tc else v1 for t in r.t], "v2": [u2 if t < tc else v2 for t in r.t],
                "p1": [m1 * (u1 if t < tc else v1) for t in r.t], "p2": [m2 * (u2 if t < tc else v2) for t in r.t], "p": [total for _ in r.t]}
    r.figures = [Figure("v1", "First one, after", "speed", v1, "the first one's speed"), Figure("v2", "Second one, after", "speed", v2, "the second one's speed"), Figure("momentum", "Momentum, before and after", "momentum", total, "the momentum"), Figure("before", "Energy before", "energy", e0, "the energy before"), Figure("lost", "Energy lost", "energy", max(0.0, e0 - e1) if e < 1 else 0.0, "the energy lost")]
    r.assumes = ["nothing pushes them from outside, such as friction, and they move along one line", "They don't turn. The bounce is how much of the speed between them is left after: 1 is perfectly elastic, 0 is sticking together."]
    r.works = [f"Momentum stays: m₁u₁ + m₂u₂ = {shown('momentum', total)}", f"v₁ = {shown('speed', v1)}, v₂ = {shown('speed', v2)}", f"Energy: {shown('energy', e0)} before, {shown('energy', e1)} after"]
    r.how = f"The momentum is the same before and after, {said('momentum', total)}, and the speed between them afterwards is {said('ratio', e)} times what it was. Those two give both speeds."
    way = lambda v: "stops" if abs(v) < 1e-9 * top else f"goes {'on ' if v > 0 else 'back '}at {said('speed', abs(v))}"
    lost = "No energy of motion is lost" if e > 1 - 1e-9 else f"{said('energy', e0 - e1)} of energy is lost"
    r.said = f"They stick together and go {'on' if V >= 0 else 'back'} at {said('speed', abs(V))}. {lost}." if e == 0 and abs(V) > 1e-9 * top else f"They stick together and stop dead. {lost}." if e == 0 else f"The first one {way(v1)}, and the second {'moves off' if v2 > 0 else 'goes back'} at {said('speed', abs(v2))}. {lost}."
    y = 300.0
    mid = 500 - px * (total / (m1 + m2)) * 0.25
    r.ground([20, y], [980, y])
    for key, vs, m, s, c in (("x1", "v1", m1, a, mid - a / 2), ("x2", "v2", m2, b, mid + b / 2)):
        at = [[key, px, c], y - s / 2]
        r.add("box", at=at, w=s, h=s, ink="force" if key == "x1" else "good", s="")
        r.words(shown("mass", m), at, "force" if key == "x1" else "good", 23)
        r.arrow([[key, px, c], y - s - 26], [[vs, 110 / top, 0], 0], "plain")
    r.words(f"before: {shown('speed', u1)} and {shown('speed', u2)}", [WIDTH / 2, 372], "soft", 24)
    r.words(f"after: {shown('speed', v1)} and {shown('speed', v2)}", [WIDTH / 2, 412], "main", 26)
    r.note = "To the right counts as plus."
    step = lambda u, v: [[0, u], [tc, u], [tc, v], [2.4, v]]
    r.graph("speeds", "Speeds", ("Time", "time"), ("Speed", "speed"), [{"pts": step(u1, v1), "ink": "force", "name": "first"}, {"pts": step(u2, v2), "ink": "good", "name": "second"}], dots=[["t", "v1", "force"], ["t", "v2", "good"]], low=min(u1, u2, v1, v2) < 0)
    r.graph("momentum", "Momentum", ("Time", "time"), ("Momentum", "momentum"), [{"pts": step(m1 * u1, m1 * v1), "ink": "force", "name": "first"}, {"pts": step(m2 * u2, m2 * v2), "ink": "good", "name": "second"}, {"pts": [[0, total], [2.4, total]], "ink": "main", "name": "together"}], dots=[["t", "p", "main"]], low=min(m1 * u1, m1 * v1, m2 * u2, m2 * v2, total) < 0)
    return r


CRASH = Experiment(
    "collision", "Two things colliding", "the first one",
    [Size("mass", "First mass", "mass", 2, 1e-4, 1e9, r"(?:the )?(?:first|1st|left)(?: one| (?:block|ball|cart|car))(?:'s)?(?: (?:mass|weight))?|(?:the )?(?:first|1st|left) (?:mass|weight)|(?:the )?(?:mass|weight)(?: of the first(?: one| ball)?)?", "heavier", "lighter"),
     Size("speed", "First speed", "speed", 3, -1e5, 1e5, r"(?:the )?(?:first|1st|left)(?: one| (?:block|ball|cart|car))?(?:'s)? (?:speed|velocity)|(?:the )?(?:speed|velocity)(?: of the first(?: one| ball)?)?", "faster", "slower"),
     Size("mass2", "Second mass", "mass", 1, 1e-4, 1e9, r"(?:the )?(?:second|2nd|other|right)(?: one| (?:block|ball|cart|car))(?:'s)?(?: (?:mass|weight))?|(?:the )?(?:second|2nd|other|right) (?:mass|weight)|(?:the )?(?:mass|weight) of the second(?: one| ball)?", "", ""),
     Size("speed2", "Second speed", "speed", 0, -1e5, 1e5, r"(?:the )?(?:second|2nd|other|right)(?: one| (?:block|ball|cart|car))?(?:'s)? (?:speed|velocity)|(?:the )?(?:speed|velocity) of the second(?: one| ball)?", "", "", first=1.0),
     Size("bounce", "Bounce", "ratio", 1, 0, 1, r"(?:the )?(?:bounce|bounciness|elasticity|restitution|coefficient of restitution)", "bouncier", "less bouncy", first=0.2)],
    crash, r"(?:an? |the )?(?:(?:perfectly )?(?:elastic|inelastic|head on) )*collision(?: (?:between|of) (?:two|2) (?:balls|blocks|carts|cars|masses|things|objects))?|(?:the )?(?:two|2) (?:balls|blocks|carts|masses|things|objects) (?:colliding|crashing|hitting each other|bumping into each other)", r"(?:momentum|conservation of momentum)",
    about="The speeds after, and what stays the same",
    sets=[(r"(?:(?:perfectly |completely |fully )?elastic|(?:they |have them |make them |let them )?(?<!the )bounce(?: off(?: each other)?| apart)?)(?: collision)?", {"bounce": 1.0}, "They bounce apart now", "Elastic"),
          (r"(?:(?:perfectly |completely )?inelastic|(?:they |have them |make them |let them )?stick(?:ing|s)?(?: together)?)(?: collision)?", {"bounce": 0.0}, "They stick together now", "They stick")])


# ---------- round a planet ----------
WORLDS = {  # what its pull is worth (G times its mass), its radius, and how high to start
    "earth": ("the Earth", 3.986004e14, 6.371e6, 4e5), "moon": ("the Moon", 4.9048695e12, 1.7374e6, 1e5), "mars": ("Mars", 4.282837e13, 3.3895e6, 3e5), "jupiter": ("Jupiter", 1.2668653e17, 6.9911e7, 1e7), "sun": ("the Sun", 1.32712440e20, 6.957e8, 1.495978707e11 - 6.957e8),
}


def _moved(v: dict, was: str):
    v["height"], v["speed"] = WORLDS[v["around"]][3], None


def around(rr: float, u: float, mu: float) -> tuple[float, float]:
    """(half the long axis, how far from round) of the path that starts sideways at rr with speed u. The second is below 0 if it starts at the far end."""
    return 1 / (2 / rr - u * u / mu), rr * u * u / mu - 1


def orbit(v: dict, scale: dict, before: Result | None) -> Result:
    name, mu, R, _ = WORLDS[v["around"]]
    h = v["height"]
    rr = R + h
    round_ = math.sqrt(mu / rr)
    u = v["speed"] if v["speed"] is not None else round_
    away = math.sqrt(2) * round_
    n = 2 * MOMENTS - 1
    r = Result("", ("period", "speed"), scale=dict(scale), clock="time", found={"speed": u})
    out = u >= away * (1 - 1e-12)
    a, e = (math.inf, 1.0) if out else around(rr, u, mu)
    low = rr if out else a * (1 - abs(e))
    hits = not out and low < R * (1 - 1e-12)
    T = math.inf if out else 2 * math.pi * math.sqrt(a ** 3 / mu)
    if out:
        long = 12 * rr / u
        xs, ys, vs = _coast(rr, u, mu, long, n)
        r.t = moments(long, n)
    else:
        def at(t):  # Kepler: from the moment it is lowest, or highest if it started there
            M = 2 * math.pi * t / T + (math.pi if e < 0 else 0)
            E = M
            for _ in range(60):
                step = (E - abs(e) * math.sin(E) - M) / (1 - abs(e) * math.cos(E))
                E -= step
                if abs(step) < 1e-13:
                    break
            x, y = a * (math.cos(E) - abs(e)), a * math.sqrt(1 - e * e) * math.sin(E)
            return (-x, -y) if e < 0 else (x, y)
        long = T
        if hits:  # until it reaches the ground
            lo, hi = 0.0, T / 2
            for _ in range(80):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if math.hypot(*at(mid)) > R else (lo, mid)
            long = lo
        r.t = moments(long, n)
        pts = [at(t) for t in r.t]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        vs = [math.sqrt(mu * (2 / math.hypot(x, y) - 1 / a)) for x, y in pts]
    hs = [max(0.0, math.hypot(x, y) - R) for x, y in zip(xs, ys)]
    r.series = {"x": xs, "y": ys, "h": hs, "v": vs}
    r.lasts, r.after = 8.0 if not hits else 5.0, "round" if not (hits or out) else "again"
    far = math.inf if out else a * (1 + abs(e))
    ring = abs(e) < 1e-6
    r.figures = [Figure("speed", "Speed at the start", "speed", u, "the speed"), Figure("round", "For a circle it takes", "speed", round_, "the speed for a circle"), Figure("away", "To get away it takes", "speed", away, "the speed to get away"),
                 *([] if out or hits else [Figure("period", "Once round", "time", T, "once round"), Figure("low", "Lowest", "length", low - R, "the lowest point"), Figure("high", "Highest", "length", far - R, "the highest point")])]
    if out or hits:
        r.main = ("speed",)
    r.assumes = [f"{name} pulls as if all its mass were in its middle, and nothing else pulls or slows it", "There is no air, and it starts off sideways. What goes round is far lighter than what it goes round."]
    r.works = [f"For a circle: v = √(G M / r) = {shown('speed', round_)}", *([] if out else [f"T = 2π √(a³ / G M) = {shown('time', T)}" + (", if it could go on" if hits else "")]), f"To get away: v = √2 times that = {shown('speed', away)}"]
    r.how = f"To stay in a circle, the pull has to bend its path just enough: that takes the square root of G M over r, {said('speed', round_)}. Its own mass doesn't matter."
    if out:
        r.said = f"At {said('speed', u)} it gets away from {name} and never comes back."
    elif hits:
        r.said = f"At {said('speed', u)} that is too slow: it comes down on {name} after {said('time', long)}."
    else:
        r.said = f"It goes round in {said('time', T)} at {said('speed', u)}." if ring else f"It goes round in {said('time', T)}, between {said('length', low - R)} and {said('length', far - R)} high."
    if h < 1.2e5 and v["around"] == "earth" and not hits or v["around"] == "earth" and not hits and not out and low - R < 1.2e5:
        r.warns = "That low the real air would slow it, and it would soon come down."
    x_lo, x_hi, y_hi = min(min(xs), -R), max(max(xs), R), max(max(map(abs, ys)), R)
    reach = r.fit("size", max((x_hi - x_lo) / 2, y_hi * 2), 0.4)
    px = 440 / reach
    if out:
        px = min(860 / (x_hi - x_lo), 440 / (max(ys) + R))
    cx, cy = 500 - px * (x_hi + x_lo) / 2, 250.0
    if out:
        cy = 470 - px * R
    r.add("disc", at=[cx, cy], r=max(4.0, px * R), ink="world" if v["around"] != "sun" else "main", fill=True)
    at = [["x", px, cx], ["y", -px, cy]]
    r.line([[cx + px * x, cy - px * y] for x, y in zip(xs[::2], ys[::2])], "faint", 2, dash=True)
    r.add("trail", at=at, ink="main")
    r.add("disc", at=at, r=8, ink="force")
    r.words(name.removeprefix("the "), [cx, cy], "plain", 22) if px * R > 44 else r.words(name.removeprefix("the "), [cx, cy + max(4, px * R) + 20], "soft", 22)
    r.note = clocked(r, long)
    r.graph("height", f"Height above {name}", ("Time", "time"), ("Height", "length"), [{"pts": [[t, y] for t, y in zip(r.t[::4], hs[::4])], "ink": "main"}], dots=[["t", "h", "main"]])
    r.graph("speed", "Speed", ("Time", "time"), ("Speed", "speed"), [{"pts": [[t, y] for t, y in zip(r.t[::4], vs[::4])], "ink": "good"}], dots=[["t", "v", "good"]])
    return r


def _coast(rr: float, u: float, mu: float, long: float, n: int, steps: int = 60) -> tuple[list, list, list]:
    """Its path by small steps, for one that never comes back."""
    x, y, vx, vy, dt = rr, 0.0, 0.0, u, long / (n - 1) / steps
    out = [(x, y, u)]
    pull = lambda x, y: (lambda d: (-mu * x / d, -mu * y / d))(math.hypot(x, y) ** 3)
    ax, ay = pull(x, y)
    for i in range((n - 1) * steps):
        vx, vy = vx + ax * dt / 2, vy + ay * dt / 2
        x, y = x + vx * dt, y + vy * dt
        ax, ay = pull(x, y)
        vx, vy = vx + ax * dt / 2, vy + ay * dt / 2
        if (i + 1) % steps == 0:
            out.append((x, y, math.hypot(vx, vy)))
    return tuple(map(list, zip(*out)))


ORBIT = Experiment(
    "orbit", "An orbit", "it",
    [Size("height", "Height", "length", 4e5, 0, 1e14, r"(?:the |its )?(?:height|altitude|orbit|distance)", "higher|further away|further out", "lower|closer"),
     Size("speed", "Speed", "speed", None, 1, 3e7, r"(?:the |its |starting )*(?:speed|velocity)", "faster", "slower", 1.1)],
    orbit, r"(?:an? |the )?(?:satellite|planet|moon|space ?ship|rocket|space station)(?: (?:in|going|orbiting|that is|in an))*? (?:orbit(?:ing)?|a?round)(?: (?:the )?(?:earth|moon|mars|jupiter|sun|a planet))?|(?:an? |the )?(?:(?:circular|elliptical) )?orbits?(?: (?:of a satellite|(?:a?round|of) (?:the )?(?:earth|moon|mars|jupiter|sun|a planet)))?|(?:me )?put(?:ting)? (?:a satellite|something) (?:in|into) orbit", r"(?:an? |the )?satellite",
    [Choice("around", "Round", "earth", {"earth": ("The Earth", r"(?:the )?earth", "It goes round the Earth now"), "moon": ("The Moon", r"(?:the )?moon", "It goes round the Moon now"), "mars": ("Mars", r"mars", "It goes round Mars now"), "jupiter": ("Jupiter", r"jupiter", "It goes round Jupiter now"), "sun": ("The Sun", r"(?:the )?sun", "It goes round the Sun now")})], "The speed for a circle, and what other speeds do",
    [(r"(?:in )?(?:an? )?(?:elliptical(?: orbit)?|ellipse|oval)", {"speed": lambda v: 1.15 * math.sqrt(WORLDS[v["around"]][1] / (WORLDS[v["around"]][2] + v["height"]))}, "It goes round in an ellipse now", "Ellipse"),
     (r"(?:in )?(?:an? )?(?:circular(?: orbit)?|(?:perfect )?circle)", {"speed": None}, "It goes round in a circle now", "Circle"), (r"(?:let it |make it )?(?:escape|get away)", {"speed": lambda v: 1.05 * math.sqrt(2 * WORLDS[v["around"]][1] / (WORLDS[v["around"]][2] + v["height"]))}, "It has enough speed to get away now", "")],
    {"around": _moved})
