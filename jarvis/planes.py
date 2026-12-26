"""The planes above, live, as a hologram: "what plane is that?", "show me the planes above me", "what's that helicopter in the west?".
Then "where is it going?", "what about the one in the north?", "tell me about the Emirates one", "zoom in", "close the planes".

Planes broadcast where they are, and people all over the world pass that on. It comes from adsb.lol, which needs no key and lets anyone use
it (ODbL), or from adsb.fi when that doesn't answer (free for personal use, if it is named). Neither is told where the user is: they are asked
for a wide circle round a rounded-off point, and what is near is worked out here. Where a plane comes from and goes to isn't broadcast. It is
looked up by the flight number in a list volunteers keep, and only told if it fits where the plane is and which way it flies: old entries are
common. Else he says he doesn't know. No model call. Drawn by hud/static/planes.js.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from .globe import _plain, _world, distance
from .heavens import _POLITE, _capital, _clock24, _fold, _list, _taken_out, _way, _where
from .personality import normalize

LOL = "https://api.adsb.lol/v2/point/{lat}/{lon}/{miles}"
FI = "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{miles}"
ROUTES = "https://vrs-standing-data.adsb.lol/routes/{two}/{call}.json"
SOURCES = (("adsb.lol", LOL), ("adsb.fi", FI))
KEY = "planes"
STAYS = 600           # seconds they are up, unless they are sent away
EVERY = 15            # seconds between looks while they are up
A_DAY = 400           # looks a day: adsb.lol gives 500 to an address
NEAR = 100            # km round the user that are shown
MILES = 80            # sea miles asked for: NEAR, and as far as the rounding can be off
MOST = 24             # planes on the display
SEEN = 8              # degrees above the horizon to be over the roofs
OLD = 60              # seconds since a plane was last heard, after which it isn't where it was
WAITS = 60            # seconds "where is it going?" is about the plane he has just told of
FOOT, KNOT = 0.3048, 1.852

LOST = "I can't tell where you are just now, so I don't know what's flying above you. Ask me again when I'm back online."
NO_ANSWER = "I can't reach the plane trackers just now. Ask me again in a minute."


# ---------- what is asked for ----------
_P = r"(?:planes?|aeroplanes?|airplanes?|aircraft|jets?|jetliners?|airliners?|flights?|helicopters?|choppers?)"
_LOOK = r"(?:(?:big|small|little|large|huge|loud|noisy|low|high|white|other|flying|private|military|passenger) )*"
_NOW = r"(?: (?:now|right now|just now|at the moment|currently|today|tonight|up there|in the sky|outside|flying|live|sir))*"
_HERE = r"(?:(?:right |directly |straight |flying |passing |going |that are |that's |which are |currently |in the sky |in the air )*(?:above|over|near|around|close to|by|overhead|nearby)(?: (?:me|us|here|my head|our heads|my house|our house|the house|my home|home|my place))?)"
_THAT = re.compile(rf"(?:(?:what|which)(?: (?:kind|type|sort|make|model) of)? {_LOOK}{_P} (?:is|was|are|were) (?:that|this|it|those|these)|(?:what|which)(?:'s| is| was| are| were)? (?:that|this|the|those) {_LOOK}{_P}|(?:identify|name|look up) (?:that|this|the) {_LOOK}{_P}|"
                   rf"whose {_P} is (?:that|this)|what(?:'s| is) (?:that )?flying (?:over|above|past|by))(?: (?:i can (?:see|hear)|i see|i hear|over there|there|{_HERE}))*{_NOW}")
_JUST = re.compile(rf"(?:what|which)(?: {_LOOK}{_P}|'s| was that| was it|)(?: that)?(?: (?:has|have))? just (?:flew|flown|went|gone|passed|came|come)(?: (?:by|past|over|above|overhead|me|us|here|my house|our house|the house|my head))*")
_WHITHER = re.compile(rf"where(?:'s| is| was| did| has| does)? (?:that|this|the) {_LOOK}{_P} (?:go|going|heading|headed|flying|off to|to|come|coming|came|from|flown)(?: (?:to|from))?(?: from)?(?: and (?:going|coming|heading|to|from)(?: (?:to|from))?)?{_NOW}")
_SHOW = re.compile(rf"(?:show(?: me| us)?|let me see|i want to see|pull up|bring up|put up|display|open|see|list|tell me) (?:all )?(?:the |any |every |live )*(?:{_LOOK}{_P} {_HERE}|(?:live )?(?:air ?traffic(?: (?:radar|map))?|(?:plane|flight) (?:radar|tracker|map))(?: {_HERE})?|live {_P}(?: {_HERE})?){_NOW}|"
                   rf"(?:what|which|how many) {_LOOK}{_P}(?: (?:are|is))?(?: there)? {_HERE}{_NOW}|(?:are|is) there (?:any |a |many )?{_LOOK}{_P} {_HERE}{_NOW}|what(?:'s| is) flying (?:over|above|around) (?:me|us|here|my house|our house|the house|home){_NOW}|"
                   rf"(?:the )?{_LOOK}{_P} (?:above|over) (?:me|us|my house|here){_NOW}|(?:what|which) {_LOOK}{_P} can (?:i|we|you) see(?: from here)?(?: {_HERE})?{_NOW}|(?:the )?(?:flight|plane) (?:radar|tracker)|how busy is the (?:sky|airspace)(?: {_HERE})?{_NOW}")
_AWAY = re.compile(rf"(?:close|hide|dismiss|remove|put away|take down|take away|get rid of|turn off|stop showing(?: me)?) (?:it|that|this|them|(?:the|those) (?:{_P}|radar|air traffic|plane radar|flight radar))(?: (?:away|now))?|(?:put|take) (?:it|that|them|the planes) (?:away|down)")
_IT = rf"(?:it|he|she|that|this|that one|this one|(?:that|this|the) {_P})"
_ABOUT = (("route", re.compile(rf"(?:and )?(?:where(?:'s| is| did| does| was| has)?|to where is|from where is) {_IT} (?:go|going|heading|headed|flying|off|come|coming|came|from|to|flown)(?: (?:to|from|off to))?(?: from)?(?: and .+)?|where to|where from")),
          ("high", re.compile(rf"(?:and )?(?:how high(?: up)? is {_IT}(?: flying)?|(?:what's|what is) (?:its|the|that plane's) (?:altitude|height)|how high)")),
          ("fast", re.compile(rf"(?:and )?(?:how fast is {_IT}(?: going| flying)?|(?:what's|what is) (?:its|the|that plane's) speed|how fast)")),
          ("far", re.compile(rf"(?:and )?(?:how far(?: away)? is {_IT}(?: away)?|where is {_IT}(?: now)?)")),
          ("kind", re.compile(rf"(?:and )?(?:what (?:kind|type|sort|make|model)(?: of (?:{_P}|one))? is {_IT}|what (?:airline|company) is {_IT})")))
_NEXT = re.compile(r"(?:and |now )*(?:(?:what|how) about |show me |(?:tell me )?about |go to )?(?:the )?(?:next|other|another)(?: (?:one|plane))?")
_ONE = re.compile(rf"(?:and |now )*(?:(?:what|how) about |what(?:'s| is) |show me |(?:tell me )?(?:more )?about |zoom in on |go to |find |which one is |where(?:'s| is) )?(?:the |that )?(?P<name>.*?)(?: (?:one|{_P}))?")
_MOVES = tuple((do, re.compile(rx)) for do, rx in (
    ("left", r"(?:turn|rotate|spin|go|move|look)(?: (?:it|them))?(?: (?:a bit|more|further))*(?: to)?(?: the)? left"), ("right", r"(?:turn|rotate|spin|go|move|look)(?: (?:it|them))?(?: (?:a bit|more|further))*(?: to)?(?: the)? right"),
    ("up", r"(?:look |show (?:it|them) )?from (?:above|the top)|look down(?: on (?:it|them))?|tilt (?:it )?up"), ("down", r"(?:look |show (?:it|them) )?from the side|tilt (?:it )?down"),
    ("bigger", r"(?:zoom|go) in(?: more)?|closer|(?:make (?:it|them) )?bigger|(?:go |get )closer"), ("smaller", r"zoom (?:back )?out|(?:go )?further (?:out|away)|(?:make (?:it|them) )?smaller")))


@dataclass
class Plane:
    """One aircraft, as it was last heard."""
    hex: str
    lat: float
    lon: float
    at: float              # when it was there
    call: str = ""         # what it calls itself: RJA112
    reg: str = ""
    kind: str = ""         # B788
    up: float = 0.0        # metres
    speed: float = 0.0     # km an hour
    track: float | None = None   # which way it flies, in degrees
    climb: float = 0.0     # metres a minute
    military: bool = False
    shy: bool = False      # its owner has asked not to be named
    turns: bool = False    # a helicopter
    route: tuple | None = field(default=None, repr=False)  # (from, to), each {name, lat, lon}

    def then(self, t: float) -> "Plane":
        """Where it is at another moment close by, if it keeps going the way it goes."""
        km = self.speed * (t - self.at) / 3600
        if self.track is None or not km:
            return replace(self, at=t)
        way = math.radians(self.track)
        return replace(self, at=t, lat=self.lat + km * math.cos(way) / 111.2, lon=self.lon + km * math.sin(way) / (111.2 * max(0.05, math.cos(math.radians(self.lat)))), up=max(0.0, self.up + self.climb * (t - self.at) / 60))


@lru_cache(1)
def _names() -> dict:
    return json.loads((Path(__file__).parent / "planes.json").read_text(encoding="utf-8"))


def _number(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _word(x, most: int = 10) -> str:
    """A short code off the air. Anybody can broadcast one, so only letters, digits and hyphens are kept."""
    return re.sub(r"[^A-Z0-9-]", "", x.upper())[:most] if isinstance(x, str) else ""


def read(raw: dict, now: float) -> list[Plane]:
    """The planes in an answer that are in the air, and really where it says."""
    if not isinstance(raw, dict) or not isinstance(raw.get("ac"), list):
        raise ValueError("no planes in it")
    out = []
    for a in raw["ac"]:
        if not isinstance(a, dict):
            continue
        lat, lon, high = _number(a.get("lat")), _number(a.get("lon")), _number(a.get("alt_geom")) or _number(a.get("alt_baro"))
        age = _number(a.get("seen_pos")) or 0.0
        if lat is None or lon is None or abs(lat) > 89 or abs(lon) > 180 or high is None or a.get("alt_baro") == "ground" or age > OLD or "gpsOkBefore" in a:  # the last: its GPS is being jammed
            continue
        code, flags = _word(a.get("t"), 4), int(_number(a.get("dbFlags")) or 0)
        out.append(Plane(_word(a.get("hex")).lower(), lat, lon, now - age, _word(a.get("flight")), _word(a.get("r")), code, max(0.0, high * FOOT), min(4000.0, max(0.0, (_number(a.get("gs")) or 0) * KNOT)), _number(a.get("track")),
                         (_number(a.get("baro_rate")) or _number(a.get("geom_rate")) or 0) * FOOT, bool(flags & 1), bool(flags & 12), a.get("category") == "A7" or code in _names()["helicopters"]))
    return out


# ---------- where it is from and going ----------
def bearing(a: dict, b: dict) -> float:
    la, lb, d = math.radians(a["lat"]), math.radians(b["lat"]), math.radians(b["lon"] - a["lon"])
    return math.degrees(math.atan2(math.sin(d) * math.cos(lb), math.cos(la) * math.sin(lb) - math.sin(la) * math.cos(lb) * math.cos(d))) % 360


def _off(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def fits(p: Plane, a: dict, b: dict) -> bool:
    """Whether a plane that is there, flying that way, can be on its way from a to b."""
    here = {"lat": p.lat, "lon": p.lon}
    whole, gone, left = distance(a, b), distance(a, here), distance(here, b)
    if whole < 30 or gone + left - whole > max(200, whole * 0.2):
        return False
    if gone < 150 and left > gone and p.climb < -300 or left < 150 and gone > left and p.climb > 300:  # it is landing where it should be starting, not just levelling off
        return False
    return p.track is None or gone < 100 or left < 100 or _off(p.track, bearing(here, b)) < 80


def route(p: Plane, airports: list[dict]) -> tuple | None:
    """Which leg of a flight it is on. None if none fits, or more than one does."""
    legs = [(a, b) for a, b in zip(airports, airports[1:]) if fits(p, a, b)]
    if len(legs) > 1 and p.track is not None:  # there and back again: the one it is heading along
        legs = [x for x in legs if _off(p.track, bearing({"lat": p.lat, "lon": p.lon}, x[1])) < 60]
    return legs[0] if len(legs) == 1 else None


def _airports(raw: dict) -> list[dict]:
    out = []
    for a in (raw.get("_airports") if isinstance(raw, dict) else None) or []:
        lat, lon, name = _number(a.get("lat")), _number(a.get("lon")), str(a.get("location") or a.get("name") or "")
        name = re.sub(r"\s+", " ", re.sub(r"[^\w\s.'’()/,-]", "", name)).strip()[:40]
        if lat is None or lon is None or not name:
            return []
        out.append({"name": name, "lat": lat, "lon": lon})
    return out


# ---------- in words ----------
def airline(p: Plane) -> str:
    return "" if p.shy or not re.match(r"[A-Z]{3}\d", p.call) else _names()["airlines"].get(p.call[:3], "")


def title(p: Plane) -> str:
    """What to call it in a few words: Royal Jordanian 112."""
    line, number = airline(p), re.fullmatch(r"[A-Z]{3}0*(\d+)", p.call)
    if line:
        return f"{line} {number[1]}" if number else line
    if p.shy:
        return "Private flight"
    if p.military:
        return "Military helicopter" if p.turns else "Military plane"
    return p.call or p.reg or ("Helicopter" if p.turns else "Plane")


def kind(p: Plane) -> str:
    return "" if p.shy else _names()["kinds"].get(p.kind, "")


def _a(name: str) -> str:
    return f"an {name}" if re.match(r"[AEIO]|F-|H\d", name) and not re.match(r"Euro", name) else f"a {name}"


def _called(p: Plane) -> str:
    """The same in a sentence, with what kind it is."""
    line, make = airline(p), kind(p)
    what = "helicopter" if p.turns else "plane"
    if line:
        name = title(p) if title(p) != line else f"{_a(line)} flight"
        return f"{name}, {_a(make)}" if make else name
    if p.shy:
        return f"a private {what} whose owner has asked not to be named"
    whose = f"a military {what}" if p.military else _a(what)
    return f"{whose}, {_a(make)}" if make and p.military else f"{_a(make)}{' helicopter' if p.turns else ''}" if make else f"{whose} that doesn't say what it is"


def _metres(p: Plane) -> str:
    return f"{int(round(p.up / 100) * 100):,} metres" if p.up >= 1000 else f"{max(50, int(round(p.up / 50) * 50))} metres"


def _doing(p: Plane) -> str:
    return " and climbing" if p.climb > 120 else " and coming down" if p.climb < -120 else ""


class Planes:
    def __init__(self, *, weather=None, now=time.time, get=None):
        """weather: a WeatherService, for where the user is. get(url): what is there, as JSON; None if there is no such page."""
        self.weather, self.now, self.get = weather, now, get or _fetch
        self.stage = None
        self.far = lambda: False   # asked from the phone or the other computer
        self.game = lambda: False
        self.live = True           # keep looking while they are up. Off in tests
        self._lock = threading.RLock()
        self._routes: dict[str, list] = {}   # airports by flight. Kept in memory only: which planes flew over says where the user lives
        self._planes: list[Plane] = []
        self._read = 0.0           # when they were looked up
        self._from = ""            # by whom
        self._late = False         # the last look failed
        self._looks: list[float] = []
        self._on: str = ""         # the plane that is told of, by its hex
        self._told = 0.0
        self._until = 0.0
        self._orders = 0
        self._watcher: threading.Thread | None = None

    # ---------- where, and what is there ----------
    def _place(self) -> dict | None:
        p = self.weather.home() if self.weather else None
        return p if p and _number(p.get("lat")) is not None and _number(p.get("lon")) is not None else None

    def _look(self, place: dict) -> bool:
        """Ask what is flying round there. False: nobody answered."""
        now = self.now()
        self._looks = [t for t in self._looks if now - t < 86400]
        if len(self._looks) >= A_DAY:
            print("[planes] that's enough looks for a day")
            self._late = True
            return False
        self._looks.append(now)
        spot = {"lat": round(place["lat"] * 2) / 2, "lon": round(place["lon"] * 2) / 2, "miles": MILES}  # the nearest half degree, up to some 40 km off
        for name, url in SOURCES:
            try:
                found = read(self.get(url.format(**spot)), self.now())
            except (OSError, ValueError) as e:
                print(f"[planes] {name}: {e.__class__.__name__}: {e}")
                continue
            with self._lock:
                old = {p.hex: p for p in self._planes}
                for p in found:
                    p.route = old[p.hex].route if p.hex in old and old[p.hex].call == p.call else None
                self._planes, self._read, self._from, self._late = found, self.now(), name, False
            return True
        self._late = True
        return False

    def _find_routes(self, planes: list[Plane]):
        """Where these are from and going, for those whose flight is in the list."""
        def ask(call: str):
            try:
                raw = self.get(ROUTES.format(two=call[:2], call=call))
                self._routes[call] = _airports(raw) if raw else []
            except (OSError, ValueError) as e:  # perhaps next time
                print(f"[planes] a route: {e.__class__.__name__}")
        want = {p.call for p in planes if airline(p) and p.call not in self._routes}
        if want:
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(ask, want))
        for p in planes:
            p.route = p.route or (route(p, self._routes.get(p.call) or []) if airline(p) else None)  # once it has fitted it stays, as planes circle before they land

    def _near(self, place: dict, t: float | None = None) -> list[tuple[Plane, float, float, float]]:
        """(plane, which way, how high in degrees, how far in km) for those in the circle, the highest in the sky first."""
        t, out = t or self.now(), []
        with self._lock:
            planes = list(self._planes)
        for p in planes:
            p = p.then(t)
            km = distance(place, {"lat": p.lat, "lon": p.lon})
            if km <= NEAR:
                out.append((p, bearing(place, {"lat": p.lat, "lon": p.lon}), math.degrees(math.atan2(p.up / 1000 - km * km / 12742, max(0.05, km))), km))
        return sorted(out, key=lambda x: -x[2])[:MOST]

    # ---------- being asked ----------
    def showing(self) -> bool:
        s = self.stage
        return bool(s and "card" in s.open and s.card and s.card.get("kind") == KEY)

    def handle(self, text: str) -> str | None:
        """Show them, and what to say. None: it is about something else."""
        t = _POLITE.sub("", normalize(text))
        if not t or len(t.split()) > 18:
            return None
        if re.search(_P, t) and (here := _fold((self._place() or {}).get("name") or "")):
            t = re.sub(rf"\b(over|above|near|around) {re.escape(here)}\b", r"\1 here", _fold(t))
        up, just = self.showing(), self.now() - self._told < WAITS
        if up and _AWAY.fullmatch(t):
            self.stage.hide("card")
            self._told = 0.0
            return "Gone."
        goes = re.search(r" (?:going|heading|flying|headed)(?: to(?: the)?)?(?= (?:north|south|east|west))", t)  # which way it flies, not where it is
        rest, way, height = _taken_out(t)
        rest = re.sub(r" (?:going|heading|flying|headed)$", "", rest) if goes else rest
        for said, at, how in dict.fromkeys(((t, None, ""), (rest, way, height))):
            whither, passed, that = _WHITHER.fullmatch(said), _JUST.fullmatch(said), _THAT.fullmatch(said)
            if whither or that or passed and re.search(rf"\b(?:{_P}|over|overhead|above)\b", said):
                asked = "helicopter" if re.search(r"\b(?:helicopter|chopper)s?\b", t) else "military" if " military " in t else ""
                if whither and up and self._chosen():
                    return self._about("route")
                return self._that(at, how, asked, bool(passed), bool(goes))
            if _SHOW.fullmatch(said):
                return self._open()
        if (up or just) and self._chosen():
            for what, rx in _ABOUT:
                if rx.fullmatch(t):
                    return self._about(what)
        if up:
            for do, rx in _MOVES:
                if rx.fullmatch(t):
                    self._orders += 1
                    self._until = self.now() + STAYS
                    self.stage.change_card(KEY, STAYS, order={"n": self._orders, "do": do})
                    return "There."
            return self._other(t, rest, way, bool(goes))
        return None

    def _chosen(self) -> Plane | None:
        with self._lock:
            return next((p for p in self._planes if p.hex == self._on), None)

    def _start(self) -> tuple[dict | None, str]:
        """(where the user is, what is wrong). Looks again unless he has only just looked."""
        place = self._place()
        if not place:
            return None, LOST
        if self.now() - self._read > 8 and not self._look(place) and self.now() - self._read > 90:
            return None, NO_ANSWER
        return place, ""

    def _open(self) -> str:
        place, wrong = self._start()
        if not place:
            return wrong
        near = self._near(place)
        name = place.get("name") or "you"
        if not near:
            return self._show(place, "", f"I can't find any planes within {NEAR} kilometres of {name} just now. Some don't broadcast where they are.")
        self._find_routes_of(near)
        near = self._near(place)
        p, way, high, km = near[0]
        n = len(near)
        many = f"There {'is one plane' if n == 1 else f'are {n} planes' if n < MOST else f'are at least {MOST} planes'} within {NEAR} kilometres of {name}. "
        first = "It's" if n == 1 else "The highest in your sky is" if high >= SEEN else "None is high enough for you to see. The nearest to it is"
        return self._show(place, p.hex, f"{many}{first} {_called(p)}{self._going(p)}, {self._there(way, high, km)}.")

    def _find_routes_of(self, near: list):
        with self._lock:
            real = {p.hex: p for p in self._planes}
        self._find_routes([real[x[0].hex] for x in near if x[0].hex in real])

    @staticmethod
    def _there(way: float, high: float, km: float) -> str:
        return _where(way, high) if high >= SEEN else f"{round(km)} kilometres away in the {_way(way)}"

    @staticmethod
    def _going(p: Plane) -> str:
        return f", from {p.route[0]['name']} to {p.route[1]['name']}" if p.route else ""

    def _that(self, way: float | None, height: str, asked: str, passed: bool, goes: bool) -> str:
        """ "What plane is that?" He can't see it, so it is the likeliest: the highest in the sky, or in the part of it they name."""
        place, wrong = self._start()
        if not place:
            return wrong
        near = self._near(place)
        if passed:  # it was at its highest a moment ago
            best: dict[str, float] = {}
            for back in range(0, 181, 15):
                for x in self._near(place, self.now() - back):
                    best[x[0].hex] = max(best.get(x[0].hex, -90), x[2])
            near.sort(key=lambda x: -best.get(x[0].hex, -90))
        fit = [x for x in near if x[2] >= SEEN or passed and best.get(x[0].hex, -90) >= SEEN]
        if asked:
            fit = [x for x in fit if (x[0].turns if asked == "helicopter" else x[0].military)]
        if way is not None:
            fit = [x for x in fit if (x[0].track is not None and _off(x[0].track, way) <= 50 if goes else _off(x[1], way) <= 50 or x[2] > 75)]
        if re.search(r"low|horizon", height):
            fit = [x for x in fit if x[2] < 35] or fit
        what = {"helicopter": "helicopter", "military": "military plane"}.get(asked, "plane")
        if not fit:
            part = "" if way is None else f" flying {_way(way)}" if goes else f" in the {_way(way)}"
            said = f"I can't find a {what}{part} that you could see from {place.get('name') or 'there'}. Some don't broadcast where they are, military ones above all."
            if near and not asked and way is None:
                self._find_routes_of(near)
                p, a, h, km = self._near(place)[0]
                return self._show(place, p.hex, f"{said} The nearest I know of is {_called(p)}{self._going(p)}, {self._there(a, h, km)}.")
            return self._show(place, "", said)
        self._find_routes_of(near)
        fresh = {x[0].hex: x for x in self._near(place)}
        fit = [fresh.get(x[0].hex, x) for x in fit]
        p, a, h, km = fit[0]
        said = f"That's probably {_called(p)}{self._going(p)}. It's {self._there(a, h, km)}, about {_metres(p)} up{_doing(p)}."
        if not p.route:
            said += " I don't know where it's from or where it's going."
        if len(fit) > 1 and fit[1][2] > h * 0.5:
            q, b, k, far = fit[1]
            said += f" If it's the one {self._there(b, k, far)}, that's {_called(q)}{self._going(q)}."
        return self._show(place, p.hex, said)

    def _about(self, what: str) -> str:
        """More of the plane that was told of."""
        p, place = self._chosen(), self._place()
        if not p or not place:
            return NO_ANSWER
        p = p.then(self.now())
        self._told = self.now()
        here = {"lat": p.lat, "lon": p.lon}
        if what == "route":
            if not p.route:
                heading = f" It's flying {_way(p.track)}." if p.track is not None else ""
                return f"I don't know. Planes don't broadcast that, and {'I have no route for its flight number that fits where it is' if airline(p) else 'this one has no flight number to look it up by'}.{heading}"
            a, b = p.route
            left = distance(here, b)
            soon = f" It has about {int(round(left / 50) * 50):,} kilometres to go." if left > 150 else " It's nearly there."
            return f"From {a['name']} to {b['name']}, going by its flight number.{soon}"
        if what == "high":
            return f"About {_metres(p)} up{_doing(p)}."
        if what == "fast":
            return f"About {int(round(p.speed / 10) * 10)} kilometres an hour." if p.speed else "It doesn't say."
        if what == "far":
            km = distance(place, here)
            return f"About {max(1, round(km))} kilometres from you over the ground, in the {_way(bearing(place, here))}."
        return f"It's {_called(p)}."

    def _other(self, t: str, rest: str, way: float | None, goes: bool) -> str | None:
        """Another plane that is up: the next one, the one in the west, the Emirates one."""
        place = self._place()
        near = self._near(place) if place else []
        if not near:
            return None
        if _NEXT.fullmatch(t):
            at = next((i for i, x in enumerate(near) if x[0].hex == self._on), -1)
            return self._tell(place, near[(at + 1) % len(near)])
        if way is not None and re.fullmatch(rf"(?:(?:and|now|what's|what is|what|how|about|show me|tell me|the|that|one|{_P}|over|in|there)(?: |$))*", rest):
            some = [x for x in near if (x[0].track is not None and _off(x[0].track, way) <= 50 if goes else _off(x[1], way) <= 45)]
            some.sort(key=lambda x: 0 if goes else _off(x[1], way))
            return self._tell(place, some[0]) if some else f"I can't find one {'flying ' if goes else 'in the '}{_way(way)}."
        m = _ONE.fullmatch(t)
        name = re.sub(rf"^(?:one|{_P}) (?=\w)", "", _plain(m["name"])) if m else ""
        if len(name) < 3:
            return None
        for x in near:  # by its whole name first, as there may be several of an airline's
            if name in (_plain(title(x[0])), x[0].call.lower(), _plain(x[0].reg)):
                return self._tell(place, x)
        going = re.fullmatch(r"(?:(?:going|flying|heading|bound|on its way) )?(?P<which>to|for|from) (?P<town>.+)", name)
        for x in near:
            if going and x[0].route and _plain(x[0].route[0 if going["which"] == "from" else 1]["name"]) == going["town"]:
                return self._tell(place, x)
            if not going and (name == _plain(airline(x[0])) or name == _plain(airline(x[0])).split(" ")[0] and len(name) > 4 or name == "helicopter" and x[0].turns or name == "military" and x[0].military):
                return self._tell(place, x)
        return None

    def _tell(self, place: dict, x: tuple) -> str:
        p, way, high, km = x
        lost = "" if p.route else " I don't know where it's from or where it's going."
        return self._show(place, p.hex, f"{_capital(_called(p))}{self._going(p)}. It's {self._there(way, high, km)}, about {_metres(p)} up{_doing(p)}.{lost}")

    # ---------- on the display ----------
    def _card(self, place: dict) -> dict:
        now, rows, lines = self.now(), [], []
        near = self._near(place)
        squeeze = 111.2 * math.cos(math.radians(place["lat"]))
        for p, way, high, km in near:
            rows.append({"id": p.hex, "name": title(p), "kind": kind(p), "from": p.route[0]["name"] if p.route else "", "to": p.route[1]["name"] if p.route else "", "where": self._there(way, high, km),
                         "x": round((p.lon - place["lon"]) * squeeze, 2), "y": round((p.lat - place["lat"]) * 111.2, 2), "up": round(p.up), "speed": round(p.speed), "track": p.track, "climb": round(p.climb), "turns": p.turns,
                         "say": f"tell me about {title(p)}" if airline(p) else f"tell me about {p.call or p.reg}" if (p.call or p.reg) and not (p.shy or p.military) else ""})
            lines.append(f"- {title(p)}{f', {kind(p)}' if kind(p) else ''}{self._going(p)}: {self._there(way, high, km)}")
        return {"over": place.get("name") or "you", "at": round(now, 1), "clock": _clock24(self._read or now), "late": self._late, "from": self._from, "planes": rows, "on": self._on, "towns": _towns(place), "reach": NEAR,
                "text": f"Planes within {NEAR} km of {place.get('name') or 'the user'}, live. Routes go by the flight number.\n" + ("\n".join(lines) or "None just now.")}

    def _show(self, place: dict, on: str, said: str) -> str:
        """Put them up, with one of them picked out. What to say."""
        self._on, self._told = on, self.now()
        if self.stage is None or self.far():  # nobody is in front of it
            return said
        self._until = self.now() + STAYS
        card = self._card(place)
        self.stage.paper_away()
        if self.stage.sky and self.stage.stars:
            self.stage.act("hide stars")  # his notes, which take the whole screen too
        self.stage.put_up(f"Planes over {card['over']}", card.pop("text"), kind=KEY, key=KEY, order={"n": self._orders, "do": ""}, **card)
        self.stage.change_card(KEY, STAYS)
        if not self.game():
            self.stage.window("front")
        with self._lock:
            if self.live and not (self._watcher and self._watcher.is_alive()):
                self._watcher = threading.Thread(target=self._watch, name="planes", daemon=True)
                self._watcher.start()
        return said

    def _watch(self):
        """Look again every so often, for as long as they are up."""
        while True:
            time.sleep(EVERY)
            with self._lock:
                if not self.showing() or self.now() > self._until:
                    self._watcher = None
                    return
            if not self.game():
                self.again()

    def again(self):
        """One more look, and what is up is brought up to date."""
        try:
            place = self._place()
            if not place:
                return
            if self._look(place):
                self._find_routes_of(self._near(place))
            if self.showing():
                self.stage.change_card(KEY, max(1.0, self._until - self.now()), **self._card(place))
        except Exception as e:  # the next look may do better
            print(f"[planes] {e.__class__.__name__}: {e}")


def _towns(place: dict) -> list[list]:
    """A few towns in the circle to tell where things are by: [name, km east, km north]."""
    out = []
    near = [t for ts in _world()["towns"].values() for t in ts if abs(t[2] - place["lat"]) < 1 and abs(t[3] - place["lon"]) < 2]
    for t in sorted(near, key=lambda t: -t[5]):
        x, y = (t[3] - place["lon"]) * 111.2 * math.cos(math.radians(place["lat"])), (t[2] - place["lat"]) * 111.2
        if 22 < math.hypot(x, y) < NEAR * 0.93 and all(math.hypot(x - a, y - b) > 30 for _, a, b in out):
            out.append(["".join(c for c in unicodedata.normalize("NFKD", t[0]) if not unicodedata.combining(c)), round(x, 1), round(y, 1)])
    return out[:6]


def _fetch(url: str):
    """What is there, or None if the list has no such flight."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis-voice/1.0"}), timeout=6) as r:
            return json.loads(r.read(3_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 404 and "/routes/" in url:
            return None
        raise


def make_planes(cfg, weather=None) -> Planes | None:
    """From the `planes:` section of config.yaml. On unless switched off."""
    if not (cfg.raw.get("planes") or {}).get("enabled", True):
        return None
    return Planes(weather=weather)
