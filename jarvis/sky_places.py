"""Where the Sun, Moon, planets, stars and the space station stand, seen from a place on Earth at a moment. Only sums: no
internet and no model.

Directions are (x, y, z) towards the equator and pole of the year 2000, as star catalogues give them. The planets follow
JPL's "Approximate Positions of the Planets", good to a few hundredths of a degree until 2050. The Moon uses the largest terms
of Meeus's "Astronomical Algorithms", good to about a twentieth of a degree (the Moon itself is half a degree wide).
tests/test_heavens.py holds them against the astropy library's answers.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from datetime import datetime, timezone

RAD = math.pi / 180
AU = 149_597_870.7    # kilometres
EARTH = 6378.137      # its radius at the equator, in kilometres
TILT = 23.4392911     # of the Earth's axis, in degrees
SLOW = 69             # seconds the time the planets keep is ahead of our clocks

# At the start of 2000: size of the orbit (AU), how oval, tilt, where in it, its nearest point, where it rises (degrees). Then the change in each in a century.
_ORBITS = {
    "Mercury": ((0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593), (0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081)),
    "Venus": ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255), (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "Earth": ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0), (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "Mars": ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891), (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "Jupiter": ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909), (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "Saturn": ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448), (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
}
PLANETS = ("Mercury", "Venus", "Mars", "Jupiter", "Saturn")  # those that can be seen without a telescope


def _days(t: float) -> float:
    """Days since noon on 1 January 2000. t: seconds since 1970, as time.time() gives."""
    return t / 86400 - 10957.5


def _length(v) -> float:
    return math.sqrt(sum(x * x for x in v))


def _between(a, b) -> float:
    """The angle between two directions, in degrees."""
    return math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)) / (_length(a) * _length(b))))))


def toward(ra: float, dec: float) -> tuple[float, float, float]:
    """The direction of a place in a star catalogue, in degrees."""
    return math.cos(dec * RAD) * math.cos(ra * RAD), math.cos(dec * RAD) * math.sin(ra * RAD), math.sin(dec * RAD)


def catalogued(v) -> tuple[float, float]:
    """And the other way round."""
    return math.degrees(math.atan2(v[1], v[0])) % 360, math.degrees(math.asin(v[2] / _length(v)))


def _upright(x: float, y: float, z: float) -> tuple[float, float, float]:
    """From the plane the planets move in to that of the equator."""
    c, s = math.cos(TILT * RAD), math.sin(TILT * RAD)
    return x, y * c - z * s, y * s + z * c


def _round_the_sun(name: str, t: float) -> tuple[float, float, float]:
    """Where a planet is from the Sun, in AU, in the plane of the planets."""
    now, change = _ORBITS[name]
    a, e, i, place, near, node = (n + c * _days(t + SLOW) / 36525 for n, c in zip(now, change))
    mean = ((place - near + 180) % 360 - 180) * RAD
    turn = mean + e * math.sin(mean)
    for _ in range(6):  # Kepler's equation
        turn -= (turn - e * math.sin(turn) - mean) / (1 - e * math.cos(turn))
    x, y = a * (math.cos(turn) - e), a * math.sqrt(1 - e * e) * math.sin(turn)
    w, node, i = (near - node) * RAD, node * RAD, i * RAD
    cw, sw, cn, sn, ci, si = math.cos(w), math.sin(w), math.cos(node), math.sin(node), math.cos(i), math.sin(i)
    return ((cw * cn - sw * sn * ci) * x + (-sw * cn - cw * sn * ci) * y, (cw * sn + sw * cn * ci) * x + (-sw * sn + cw * cn * ci) * y, sw * si * x + cw * si * y)


def sun(t: float) -> tuple[float, float, float]:
    """Towards the Sun from the Earth, in kilometres."""
    return _upright(*(-v * AU for v in _round_the_sun("Earth", t)))


def planet(name: str, t: float) -> tuple[tuple[float, float, float], float]:
    """(towards the planet from the Earth in kilometres, how bright it is as a magnitude)."""
    earth = _round_the_sun("Earth", t)
    there = _round_the_sun(name, t)
    for _ in range(2):  # it is seen where it was when its light left
        far = math.dist(there, earth)
        there = _round_the_sun(name, t - far * 499.005)
    seen = tuple(a - b for a, b in zip(there, earth))
    away, far = _length(there), _length(seen)
    lit = _between(there, seen)  # 0: we see the whole lit side
    v = _upright(*(x * AU for x in seen))
    plain = {"Mercury": -0.42 + 0.0380 * lit - 0.000273 * lit ** 2 + 0.000002 * lit ** 3, "Venus": -4.40 + 0.0009 * lit + 0.000239 * lit ** 2 - 0.00000065 * lit ** 3,
             "Mars": -1.52 + 0.016 * lit, "Jupiter": -9.40 + 0.005 * lit, "Saturn": -8.88}[name]
    if name == "Saturn":  # its rings shine too, the more they are tipped towards us
        tip = abs(math.cos(_between(toward(40.589, 83.537), v) * RAD))
        plain += -2.60 * tip + 1.25 * tip ** 2
    return v, plain + 5 * math.log10(away * far)


def moon(t: float) -> tuple[float, float, float]:
    """Towards the Moon from the middle of the Earth, in kilometres."""
    c = _days(t + SLOW) / 36525
    d, m, a, f = ((297.8501921 + 445267.1114034 * c) * RAD, (357.5291092 + 35999.0502909 * c) * RAD, (134.9633964 + 477198.8675055 * c) * RAD, (93.2720950 + 483202.0175233 * c) * RAD)
    sin, cos = math.sin, math.cos
    lon = (218.3164477 + 481267.88123421 * c + 6.288774 * sin(a) + 1.274027 * sin(2 * d - a) + 0.658314 * sin(2 * d) + 0.213618 * sin(2 * a) - 0.185116 * sin(m) - 0.114332 * sin(2 * f)
           + 0.058793 * sin(2 * d - 2 * a) + 0.057066 * sin(2 * d - m - a) + 0.053322 * sin(2 * d + a) + 0.045758 * sin(2 * d - m) - 0.040923 * sin(m - a) - 0.034720 * sin(d)
           - 0.030383 * sin(m + a) + 0.015327 * sin(2 * d - 2 * f) - 1.3969713 * c)  # the last: back to where the year 2000 counts from
    lat = (5.128122 * sin(f) + 0.280602 * sin(a + f) + 0.277693 * sin(a - f) + 0.173237 * sin(2 * d - f) + 0.055413 * sin(2 * d - a + f) + 0.046271 * sin(2 * d - a - f)
           + 0.032573 * sin(2 * d + f) + 0.017198 * sin(2 * a + f))
    far = 385000.56 - 20905.355 * cos(a) - 3699.111 * cos(2 * d - a) - 2955.968 * cos(2 * d) - 569.925 * cos(2 * a)
    return _upright(far * cos(lat * RAD) * cos(lon * RAD), far * cos(lat * RAD) * sin(lon * RAD), far * sin(lat * RAD))


def moon_lit(t: float) -> tuple[float, bool]:
    """(how much of the Moon's face is lit, 0 to 1; whether that is growing)."""
    apart, later = (_between(moon(x), sun(x)) for x in (t, t + 3600))
    return (1 - math.cos(apart * RAD)) / 2, later > apart


class Spot:
    """A place on Earth to look up from."""

    def __init__(self, lat: float, lon: float):
        self.lat, self.lon = lat, lon
        flat = 0.00669437999  # the Earth isn't quite a ball
        n = EARTH / math.sqrt(1 - flat * math.sin(lat * RAD) ** 2)
        self._out, self._up = n * math.cos(lat * RAD), n * (1 - flat) * math.sin(lat * RAD)

    def _axes(self, t: float):
        """East, north and up from here at that moment, among the stars."""
        turned = (280.46061838 + 360.98561228785 * _days(t) + self.lon) * RAD  # how far the Earth has turned
        ct, st, cl, sl = math.cos(turned), math.sin(turned), math.cos(self.lat * RAD), math.sin(self.lat * RAD)
        lean = 0.0000971717 * _days(t) / 365.25  # and its axis has moved since 2000
        return [(x + lean * z, y, z - lean * x) for x, y, z in ((-st, ct, 0.0), (-sl * ct, -sl * st, cl), (cl * ct, cl * st, sl))], (ct, st, lean)

    def _here(self, t: float) -> tuple[float, float, float]:
        _, (ct, st, lean) = self._axes(t)
        x, y, z = self._out * ct, self._out * st, self._up
        return x + lean * z, y, z - lean * x

    def look(self, v, t: float) -> tuple[float, float]:
        """(which way, in degrees from north through east; how high above the horizon) that direction is."""
        axes, _ = self._axes(t)
        e, n, u = (sum(a * b for a, b in zip(axis, v)) for axis in axes)
        return math.degrees(math.atan2(e, n)) % 360, math.degrees(math.atan2(u, math.hypot(e, n)))

    def near(self, v, t: float) -> tuple[float, float, float]:
        """The direction from here of something close enough for that to matter: `v` is from the middle of the Earth."""
        return tuple(a - b for a, b in zip(v, self._here(t)))

    def dark(self, t: float) -> float:
        """How high the Sun is: below 0 it has set, and by about -6 the bright stars are out."""
        return self.look(sun(t), t)[1]


# ---------- the space station ----------
class Track:
    """Where the space station will be, from the positions NASA publishes: one every four minutes, about two weeks ahead."""

    def __init__(self, text: str):
        self.times, self._at = [], []
        for line in text.splitlines():
            p = line.split()
            if len(p) == 7 and p[0][:2] == "20":
                self.times.append(datetime.fromisoformat(p[0]).replace(tzinfo=timezone.utc).timestamp())
                self._at.append(tuple(map(float, p[1:])))
        if len(self.times) < 2 or any(b <= a for a, b in zip(self.times, self.times[1:])):
            raise ValueError("no positions in it")

    def at(self, t: float) -> tuple[float, float, float] | None:
        """From the middle of the Earth, in kilometres. None when that moment isn't in it."""
        i = bisect_right(self.times, t) - 1
        if i == len(self.times) - 1 and t == self.times[-1]:
            i -= 1
        if not 0 <= i < len(self.times) - 1:
            return None
        a, b, gap = self._at[i], self._at[i + 1], self.times[i + 1] - self.times[i]
        k = (t - self.times[i]) / gap  # a curve through both places that leaves and arrives at the right speed
        return tuple((1 + 2 * k) * (1 - k) ** 2 * a[j] + k * (1 - k) ** 2 * gap * a[j + 3] + k * k * (3 - 2 * k) * b[j] + k * k * (k - 1) * gap * b[j + 3] for j in range(3))


def in_sunlight(v, t: float) -> bool:
    """Whether something near the Earth is out of its shadow: only then does the station shine."""
    s = sun(t)
    along = sum(a * b for a, b in zip(v, s)) / _length(s)
    return along > 0 or math.sqrt(max(0.0, _length(v) ** 2 - along ** 2)) > EARTH


def passes(track: Track, spot: Spot, start: float, days: float = 14, low: float = 10, dark: float = -5) -> list[list[tuple[float, float, float]]]:
    """Each time it can be seen crossing the sky there: [(when, which way, how high), ...] every ten seconds, from where it
    appears (or comes out of the shadow) to where it is gone."""
    def seen(t: float):
        v = track.at(t)
        if v is None:
            return None
        way, high = spot.look(spot.near(v, t), t)
        return (t, way, high) if high >= low else None

    out, t, end = [], max(start, track.times[0]), min(start + days * 86400, track.times[-1])
    while t < end:
        if spot.dark(t) > dark + 3:  # broad daylight
            t += 600
            continue
        if not seen(t):
            t += 60
            continue
        first = t
        while first - 10 > start and seen(first - 10):
            first -= 10
        shown, at = [], first
        while (p := seen(at)):
            if spot.dark(at) <= dark and in_sunlight(track.at(at), at):
                shown.append(p)
            at += 10
        if len(shown) >= 6:  # a minute at least
            out.append(shown)
        t = at + 60
    return out
