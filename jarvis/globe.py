"""Jarvis as a globe: "how far is London?", "where is Kyoto?", "show me my trips on the globe", "show me the news from Japan".

He becomes the globe, turns to the place and draws the way there, with the distance, how long a flight takes and the time there. Then
"and from Dubai?", "what about Paris?", "turn it left", "zoom in", "go back to yourself", or the mouse.

Countries, their capitals and about 6,000 towns are in places.json (from GeoNames and Natural Earth, made by tools/world.py), so none
of this asks a model or the internet, but for the news and for a place that isn't among them. The page draws it (hud/static/globe.js).
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from .actions.pc import ActionError
from .actions.runner import Action
from .personality import normalize
from .turning import away, plain, turned

STAYS = 600
KEY = "globe"
FLIES = 350               # km: nearer than this nobody thinks of flying
KNOWN = 500_000           # people: "where is X" is only taken for a town at least this big, as many names are words too
STORIES = 5

_ALSO = {  # what countries are called besides their name here
    "uk": "GB", "united kingdom": "GB", "britain": "GB", "great britain": "GB", "england": "GB", "usa": "US", "us": "US", "united states": "US", "states": "US", "united states of america": "US", "america": "US", "uae": "AE", "emirates": "AE",
    "holland": "NL", "czech republic": "CZ", "czechia": "CZ", "korea": "KR", "south korea": "KR", "north korea": "KP", "burma": "MM", "ivory coast": "CI", "turkey": "TR", "turkiye": "TR", "saudi": "SA", "ksa": "SA", "palestine": "PS",
    "vatican": "VA", "vatican city": "VA", "congo": "CD", "democratic republic of the congo": "CD", "drc": "CD", "cape verde": "CV", "macedonia": "MK", "swaziland": "SZ", "east timor": "TL", "russia": "RU", "syria": "SY", "iran": "IR",
    "vietnam": "VN", "laos": "LA", "taiwan": "TW", "tanzania": "TZ", "bolivia": "BO", "venezuela": "VE", "moldova": "MD", "brunei": "BN", "gambia": "GM", "bahamas": "BS",
}
_TOWNS_ALSO = {"new york": "New York City", "nyc": "New York City", "la": "Los Angeles", "dc": "Washington", "washington dc": "Washington", "bombay": "Mumbai", "kiev": "Kyiv", "saigon": "Ho Chi Minh City", "mecca": "Mecca", "makkah": "Mecca", "madinah": "Medina"}
_SPELT = {"salt": "As Salt", "jerash": "Jarash", "karak": "Karak City", "kerak": "Karak City", "ramtha": "Ar Ramtha", "tafila": "At Tafilah", "ajloun": "Ajlun", "fuheis": "Al Fuhays"}  # Jordan's, as they are written there
_THE = {"GB", "US", "AE", "NL", "PH", "MV", "BS", "GM", "CZ", "DO", "CF", "CD", "CG", "MH", "SB", "KM", "SC"}  # "the Netherlands"


def _plain(name: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", folded.replace("'", ""))).strip()


@lru_cache(1)
def _world() -> dict:
    """countries by code, and by name; towns by name, the biggest first."""
    d = json.loads((Path(__file__).parent / "places.json").read_text(encoding="utf-8"))
    names, towns = {re.sub(r"^the ", "", _plain(v[0])): k for k, v in d["countries"].items()}, {}
    for t in d["towns"]:
        towns.setdefault(_plain(t[0]), []).append(t)
    return {"zones": d["zones"], "countries": d["countries"], "names": {**names, **{k: v for k, v in _ALSO.items() if v in d["countries"]}}, "towns": towns}


def _town(t: list) -> dict:
    w = _world()
    return {"name": t[0], "code": t[1], "country": w["countries"].get(t[1], [""])[0], "lat": t[2], "lon": t[3], "zone": w["zones"][t[4]], "people": t[5], "kind": "town"}


def find(said: str, home: str = "") -> dict | None:
    """The country or town `said` names: {name, code, country, lat, lon, zone, kind}. A country is where its capital is, which is
    `capital`, and has its middle in `middle` and how wide it is in `span`, in degrees. home: the code of the user's own country."""
    w, (name, _, where) = _world(), [x.strip() for x in said.partition(",")]
    name, where = re.sub(r"^the ", "", _plain(name)), re.sub(r"^the ", "", _plain(where))
    in_country = w["names"].get(where, "") if where else ""
    if where and not in_country:
        return None
    code = w["names"].get(name) if not where else None
    towns = w["towns"].get(_plain(_SPELT.get(name) or _TOWNS_ALSO.get(name, name)), [])
    if in_country:
        towns = [t for t in towns if t[1] == in_country]
    if code and not (towns and towns[0][5] > 2_000_000 and w["countries"][code][0] != towns[0][0]):
        c = w["countries"][code]
        capital = next((_town(t) for t in w["towns"].get(_plain(c[1]), []) if t[1] == code), None)
        if not capital and c[2] is None:
            return None
        middle = (c[2], c[3]) if c[2] is not None else (capital["lat"], capital["lon"])
        return {"name": c[0], "code": code, "country": c[0], "lat": middle[0], "lon": middle[1], "zone": "", "people": 0, **({k: capital[k] for k in ("lat", "lon", "zone")} if capital else {}),
                "kind": "country", "capital": c[1] if capital and _plain(c[1]) != _plain(c[0]) else "", "middle": middle, "span": c[4] or 1}
    if not towns:
        from .weather import SIGHTS

        s = SIGHTS.get(name)
        if s and in_country in ("", s[2]):
            return {"name": s[0], "country": s[1], "code": s[2], "lat": s[3], "lon": s[4], "zone": "Asia/Amman", "people": 0, "kind": "sight"}
        return None
    near = next((t for t in towns if t[1] == home.upper()), towns[0])
    known = towns[0][5] > 20 * near[5] and _plain(w["countries"].get(near[1], ["", ""])[1]) != name  # "London" is England's also in Canada, which has a small one
    t = _town(towns[0] if known else near)
    return {**t, "name": name.title()} if name in _SPELT or re.search(r"[^\x00-\xff]", t["name"]) else t  # "Madaba", as it is said, rather than "Mādabā"


def distance(a: dict, b: dict) -> float:
    """Kilometres, straight over the ground."""
    la, lb, d = math.radians(a["lat"]), math.radians(b["lat"]), math.radians(b["lon"] - a["lon"])
    h = math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(d / 2) ** 2
    return 2 * 6371 * math.asin(min(1.0, math.sqrt(h)))


def rounded(km: float) -> int:
    """As one says it: 3,650, not 3,647."""
    return int(round(km / 50) * 50) if km >= 1000 else int(round(km / 10) * 10) if km >= 100 else max(1, round(km))


def flight(km: float) -> str:
    """How long a direct flight is in the air, roughly. "" when it is too near for one."""
    if km < FLIES:
        return ""
    half = round((km / 820 + 0.5) * 2)
    hours, words = half // 2, ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
    said = words[hours] if hours < len(words) else str(hours)
    if half % 2:
        return "an hour and a half" if hours == 1 else f"{said} and a half hours"
    return "an hour" if hours == 1 else f"{said} hours"


def clock(at: datetime) -> str:
    return at.strftime("%I:%M %p").lstrip("0")


def time_there(zone: str, home: str = "", now: datetime | None = None) -> tuple[str, str]:
    """("7:52 PM", "two hours behind you"), or ("", "") if it can't be told. home: the zone of where he is, "" for this computer's."""
    try:
        from zoneinfo import ZoneInfo

        now = (now or datetime.now()).astimezone(ZoneInfo(home) if home else None)
        there = now.astimezone(ZoneInfo(zone))
    except (ImportError, LookupError, OSError, ValueError):
        return "", ""
    off = (there.utcoffset() - now.utcoffset()).total_seconds() / 3600
    words = {0.5: "half an hour", 1: "an hour", 1.5: "an hour and a half", 2: "two hours", 3: "three hours", 4: "four hours", 5: "five hours", 6: "six hours", 7: "seven hours", 8: "eight hours", 9: "nine hours", 10: "ten hours"}
    much = words.get(abs(off)) or f"{abs(off):g} hours"
    return clock(there), "the same time as you" if not off else f"{much} {'ahead of' if off > 0 else 'behind'} you"


def between(places: list[dict]) -> list[float]:
    """Where to look, [lon, lat, how near], so that all of them are in sight."""
    v = [sum(f(math.radians(p["lat"]), math.radians(p["lon"])) for p in places) for f in (lambda a, o: math.cos(a) * math.cos(o), lambda a, o: math.cos(a) * math.sin(o), lambda a, o: math.sin(a))]
    lon, lat = math.degrees(math.atan2(v[1], v[0])), math.degrees(math.atan2(v[2], math.hypot(v[0], v[1])))
    far = max(distance({"lat": lat, "lon": lon}, p) for p in places) / 6371
    return [round(lon, 2), round(max(-70.0, min(70.0, lat)), 2), round(min(7.0, max(1.0, 0.6 / max(0.05, math.sin(min(far, math.pi / 2))))), 2)]


# ---------- what is asked for ----------
_FROM = r"(?: from (?P<from>.+?))?"
_AWAY = r"(?: away)?(?: is it)?"
_FAR = tuple(re.compile(p) for p in (
    rf"(?:(?:so )?(?:can you )?(?:tell|show) me )?how far(?: away)? (?:is|are|is it to|away is|to|would) (?:it )?(?:to )?(?P<to>.+?){_AWAY}{_FROM}(?: from here)?",
    r"(?:how far is it|(?:what's |what is |show me )?(?:the )?distance) (?:between|from) (?P<from>.+?) (?:and|to) (?P<to>.+)",
    r"how far (?:is it )?from (?P<from>.+?) to (?P<to>.+)", r"how far apart are (?P<from>.+?) and (?P<to>.+)",
    rf"how (?:long|many hours) (?:is|does|would|will) (?:the |a |it )?(?:flight|take to fly|to fly) (?:to )?(?P<to>.+?){_FROM}",
    r"how (?:long|many hours) (?:is|does|would|will) (?:the |a |it )?(?:flight|take to fly) from (?P<from>.+?) to (?P<to>.+)"))
_MAP = r"(?:on|with|using) (?:the |your |a )?(?:globe|map|world map|earth)"
_WHERE = re.compile(rf"(?:show me )?where(?:'s| is| are)? (?P<to>.+?)(?: (?:is|are))?(?: (?:in the world|{_MAP}|exactly))?")
_PLACE = re.compile(rf"(?:show(?: me)?|find|put|point (?:at|to)|take me to|go to|turn to) (?P<to>.+?) {_MAP}")
_GLOBE = re.compile(r"(?:(?:show|give) me|bring up|open|pull up|put up|let me see) (?:the |a |your )?(?:globe|world map|map of the world|world|earth)|(?:become|turn into|be|change into) (?:the |a )?(?:globe|earth|world)|(?:the )?globe(?: mode)?")
_TRIPS = re.compile(rf"(?:show(?: me)?|put|see|where are) (?:all )?(?:my|our) (?:trips?|travels?|travel plans)(?: {_MAP})?")
_NEWS = re.compile(rf"(?P<show>show(?: me)? |put (?:up )?)?(?:what's |what is )?(?:the )?(?:latest |newest )?(?:news|headlines|happening) (?:from|in|about|out of) (?P<to>.+?)(?: (?P<on>{_MAP}))?")
_NEXT = re.compile(r"(?:(?:and|so|ok) )*(?:(?:what|how) about |and )?(?:(?P<f>from) |(?:show me |go to |take me to |turn to |fly to |to |in )?)(?P<to>.+)")
_IT = r"(?:it|that|this|(?:the|that|this|your) (?:globe|world|earth|map)|yourself)"
_BACK = re.compile(r"(?:(?:go|turn|change|switch) back(?: to (?:yourself|normal|the sphere|jarvis|your(?: usual| normal)? (?:self|form)))?|(?:be|become) (?:yourself|jarvis|normal)(?: again)?|stop being (?:a|the) globe|(?:close|hide|put away|leave|lose) (?:the |your )?(?:globe|map|world map))")
_NOT = re.compile(r"\b(?:i|me|my|mine|our|we|us|you|your|it|this|that|these|those|he|she|they|his|her|their|here|there|home|school|work|nearest|closest|file|email|meeting|event)\b")


class Globe:
    def __init__(self, *, user: str = "sir", weather=None, news=None, now=datetime.now):
        """weather: the WeatherService, which knows where he is. news(country's name): its stories (news.py)."""
        self.user, self.weather, self.news, self.now = user, weather, news, now
        self.stage = None
        self.trips = lambda: None
        self.places = lambda: ()       # what the user calls places of their own ("padel"), which leaving.py answers about
        self.far = lambda: False
        self.game = lambda: ""
        self._just = False
        self._last: tuple = (None, None)  # from where to where
        self._order = 0

    # ---------- which requests ----------
    def _home(self) -> dict | None:
        try:
            h = (self.weather.home() if self.weather else None) or None
        except Exception:
            h = None
        if not h or not isinstance(h.get("lat"), (int, float)):
            return None
        near = find(f"{h.get('name', '')}", h.get("code", ""))  # for its zone and its name
        near = near if near and near["kind"] == "town" and distance(near, h) < 60 else {}
        return {"name": h.get("name") or "you", "country": h.get("country", ""), "code": h.get("code", ""), "lat": h["lat"], "lon": h["lon"], "zone": near.get("zone", ""), "kind": "home"}

    def _find(self, said: str | None) -> dict | None:
        said = (said or "").strip()
        if not said or said in {p.lower() for p in self.places()}:
            return None
        return find(re.sub(r" (?:in|at) (?=\w+(?: \w+)?$)", ", ", said) if " in " in said else said, self._code())

    def _code(self) -> str:
        h = getattr(self, "_h", None)
        if h is None:
            h = self._h = self._home()
        return (h or {}).get("code", "")

    def wanted(self, text: str) -> tuple[str, dict | None, dict | None] | None:
        """(what: far, where, globe, trips or news; the place; from where), or None if `text` is about something else."""
        t = re.sub(r"^(?:so|and|also|then|well) ", "", plain(text))
        if len(t.split()) > 16:
            return None
        self._h = None
        if _GLOBE.fullmatch(t):
            return "globe", None, None
        if _TRIPS.fullmatch(t) and re.search(_MAP, t):
            return "trips", None, None
        for rx in _FAR:
            m = rx.fullmatch(t)
            if m:
                to, start = self._find(m["to"]), self._find(m["from"])
                if to and (start or not m["from"] or re.fullmatch(r"(?:here|me|us|home|where (?:i am|we are))", m["from"])):
                    return "far", to, start
        m = _PLACE.fullmatch(t)
        if m and (to := self._find(m["to"])):
            return "where", to, None
        m = _WHERE.fullmatch(t)
        if m and not _NOT.search(m["to"]) and (to := self._find(m["to"])) and (to["kind"] != "town" or to["people"] >= KNOWN or self._capital(to)):
            return "where", to, None
        m = _NEWS.fullmatch(t)
        if m and self.news and (m["show"] or m["on"] or self.up()) and (to := self._find(m["to"])) and to["kind"] == "country":
            return "news", to, None
        return None

    @staticmethod
    def _capital(p: dict) -> bool:
        return _plain(_world()["countries"].get(p["code"], ["", ""])[1]) == _plain(p["name"])

    def understand(self, text: str) -> Action | None:
        """The `globe` action, for what takes a while: the news. The rest is answered at once (see handle)."""
        got = self.wanted(text) if self.stage else None
        return Action("globe", got[1]["name"], text="news") if got and got[0] == "news" else None

    # ---------- doing it ----------
    def act(self, what: str, how: str = "where", start: str = "") -> str:
        """The `globe` action: how is far, where, news, trips or globe. What to say. Raises ActionError."""
        self._h, how = None, how.strip().lower() or "where"
        if how in ("globe", "trips"):
            return self._show_trips() if how == "trips" else self._show_world()
        to = self._anywhere(what)
        if how == "news":
            return self._show_news(to)
        return self._show_way(to, self._anywhere(start) if start.strip() and not re.fullmatch(r"(?:here|home|me)", start.strip().lower()) else None, far=how == "far")

    def _anywhere(self, said: str) -> dict:
        """A place by any name, looked up on the internet if it isn't among those here."""
        got = self._find(normalize(said) if "," not in said else said.lower())
        if got:
            return got
        from .weather import locate

        try:
            p = locate(said, near=self._code())
        except (ValueError, KeyError):
            raise ActionError(f"I can't find {said or 'that'} on the map, {self.user}.") from None
        except OSError:
            raise ActionError(f"I don't know {said} by heart, and I can't look it up just now.") from None
        near = min((_town(t) for ts in _world()["towns"].values() for t in ts if t[1] == p.get("code")), key=lambda t: distance(t, p), default={})
        return {**p, "zone": near.get("zone", ""), "people": 0, "kind": "place"}

    def _show_way(self, to: dict, start: dict | None, far: bool = True) -> str:
        home = self._home()
        a = start or home
        self._last = (start, to)
        name, country = _said(to), to["kind"] == "country"
        km = distance(a, to) if a else 0
        there, off = time_there(to["zone"], (home or {}).get("zone", ""), self.now()) if to["zone"] else ("", "")
        lines, marks = [], [[_label(to), to["lon"], to["lat"]]]
        if a and km >= 1:
            marks.insert(0, [_label(a), a["lon"], a["lat"]])
        fly, big = flight(km), f"{rounded(km):,} km"
        if to.get("capital"):
            lines.append(f"Measured to {to['capital']}, the capital")
        if fly:
            lines.append(f"About {fly} by plane")
        elif km:
            lines.append("In a straight line")
        if there and not (home and home["code"] == to["code"]):
            lines.append(f"It is {there} there, {off}")
        where = "" if country or not to["country"] or far else f" is in {_the(to['country'], to['code'])}"
        if a and km < 1:
            said = f"That's where you are, {self.user}."
        elif a:
            away_ = f"{rounded(km):,} kilometres {'from ' + _said(start) if start else 'away'}"
            to_it = f", measured to {to['capital']}" if to.get("capital") else ""
            said = f"{_up(name)}{where}{', ' if where else ' is '}{'about ' if km < 1000 or start is None and not fly else ''}{away_}{to_it}{f', about {fly} by plane' if fly else ' in a straight line'}."
        else:
            said = f"{_up(name)}{where or ' is here'}."
        if there and not (a and km < 1 or home and home["code"] == to["code"]):
            said += f" It's {there} there, {off}." if off != "the same time as you" else " It's the same time there as here."
        if self._showing_is_worth_it():
            places = [p for p in (a, to) if p] if a and km >= 1 else [to]
            look = between(places) if len(places) > 1 and (far or km > 0) else _at(to)
            title = f"{_label(a)} to {_label(to)}" if a and km >= 1 else _label(to)
            self._put_up(title, said, look=look, marks=marks, routes=[[0, 1]] if len(marks) > 1 else [], land=to["code"] if country else "", facts={"big": big if a and km >= 1 else _label(to), "lines": lines})
        return said

    def _show_world(self) -> str:
        self._last = (None, None)
        if self.stage is None:
            raise ActionError("My display is switched off, so I have nowhere to show it.")
        home = self._home()
        self._put_up("The world", "Ask how far a place is, or for the news from a country.", marks=[[_label(home), home["lon"], home["lat"]]] if home else [], facts={"lines": ["Ask how far a place is, or for the news from a country.", "Turn me with the mouse, or say turn left."]})
        return "The world, at your service."

    def _show_trips(self) -> str:
        trips = self.trips()
        coming = trips.current() if trips else []
        if not coming:
            return f"You have no trips planned, {self.user}."
        home, rows, marks, routes, said = self._home(), [], [], [], []
        if home:
            marks.append([_label(home), home["lon"], home["lat"]])
        from .trips import _date, say_days

        for t in coming[:6]:
            p = t.get("where") if t.get("where") and isinstance(t["where"].get("lat"), (int, float)) else find(t["place"], self._code())
            if not p:
                continue
            when = say_days(_date(t["start"]), _date(t["end"])) if t["start"] else "no dates yet"
            km = distance(home, p) if home else 0
            rows.append({"place": t["place"], "far": f"{rounded(km):,} km" if km else "", "when": when[:1].upper() + when[1:]})
            marks.append([t["place"], p["lon"], p["lat"]])
            if home:
                routes.append([0, len(marks) - 1])
            said.append(f"{t['place']}, {when}")
        if not rows:
            return f"I don't know where on the map your trip to {coming[0]['place']} goes, {self.user}."
        self._last = (None, None)
        text = "\n".join(f"- {r['place']}: {r['when']}{', ' + r['far'] if r['far'] else ''}" for r in rows)
        if self._showing_is_worth_it():
            self._put_up("Your trips", text, look=between([{"lat": m[2], "lon": m[1]} for m in marks]), marks=marks, routes=routes, trips=rows, private=True)  # being away is nobody else's business
        return f"{'One trip' if len(said) == 1 else f'{len(said)} trips'}: {'; '.join(said)}."

    def _show_news(self, to: dict) -> str:
        if self.news is None:
            raise ActionError("Looking up the news is switched off in my settings.")
        name = _the(to["country"] or to["name"], to["code"])
        try:
            stories = self.news(to["country"] or to["name"])[:STORIES]
        except Exception as e:
            print(f"[globe] news: {e.__class__.__name__}: {e}")
            raise ActionError(f"I couldn't reach the news just now, {self.user}.") from e
        if not stories:
            raise ActionError(f"I found nothing new about {name} today.")
        self._last = (None, to)
        country = find(to["country"] or to["name"]) or to
        now = self.now()
        rows = [{"title": s.title[:160], "source": s.source[:40], "at": _ago(s.at, now)} for s in stories]
        text = "\n".join(f"- {r['title']} ({r['source']}, {r['at']})" for r in rows)
        if self._showing_is_worth_it():
            self._put_up(f"News from {name}", text, look=_at(country), land=to["code"], marks=[], news=rows, web=True)
        elif self.stage:  # on the phone: just what there is to read
            self.stage.put_up(f"News from {name}", text, web=True)
        return f"Here's the news from {name}. " + " ".join(f"{s.title.rstrip('.')}." for s in stories[:2])

    def _showing_is_worth_it(self) -> bool:
        return self.stage is not None and not self.far()

    def _put_up(self, title: str, text: str, **card):
        self._order += 1
        self._just = True
        self.stage.paper_away()
        self.stage.put_up(title, text, kind="globe", key=KEY, order={"n": self._order, "do": ""}, **card)
        self.stage.change_card(KEY, STAYS)
        if not self.game():
            self.stage.window("front")

    def up(self) -> bool:
        s = self.stage
        return bool(s and "card" in s.open and s.card and s.card.get("kind") == "globe")

    # ---------- what is said ----------
    def handle(self, text: str) -> str | None:
        """Answer at once, or do what is said about the globe while it is up. None: it is about something else, or takes a while."""
        got, just = self.wanted(text), self._just
        self._just = False
        if got and got[0] != "news":
            what, to, start = got
            if what == "globe":
                return self._show_world() if self._showing_is_worth_it() else None
            self._just = True
            return self._show_trips() if what == "trips" else self._show_way(to, start, far=what == "far")
        if got or not (self.up() or just):
            return None
        said = self._about_it(plain(text), just)
        self._just = said is not None and self.up() or bool(said and not self.up() and self._last[1])
        return said

    def _about_it(self, t: str, just: bool) -> str | None:
        if self.up():
            gone, unsure = away(t, _IT)
            if gone and (just or not unsure) or _BACK.fullmatch(t):
                self.stage.hide("card")
                self._last = (None, None)
                return "There. Myself again."
            do, unsure = turned(t, _IT)
            if do and do in ("left", "right", "up", "down", "spin", "stop", "bigger", "smaller") and (just or not unsure):
                self._order += 1
                self.stage.change_card(KEY, STAYS, order={"n": self._order, "do": do})
                return "There." if do != "stop" else "Holding it there."
        m = _NEXT.fullmatch(t)
        if not m or _NOT.search(m["to"]):
            return None
        place = self._find(m["to"])
        if not place or t == m["to"] and not (just and (place["kind"] == "country" or place["people"] >= KNOWN)):  # "Nice." is praise
            return None
        start, to = self._last
        if m["f"]:
            return self._show_way(to, place) if to else None
        return self._show_way(place, start)


def _at(p: dict) -> list[float]:
    """Where to look for one place: a country fills most of the globe's face."""
    if p.get("kind") == "country":
        return [round(p["middle"][1], 2), round(p["middle"][0], 2), round(min(7.0, max(1.0, 0.55 / math.sin(math.radians(min(90.0, max(3.0, p["span"] / 2)))))), 2)]
    return [round(p["lon"], 2), round(p["lat"], 2), 3.0]


def _the(name: str, code: str) -> str:
    return f"the {name}" if code in _THE and not name.lower().startswith("the ") and name not in ("Czechia",) else name


def _said(p: dict) -> str:
    return _the(p["name"], p["code"]) if p["kind"] == "country" else p["name"]


def _label(p: dict) -> str:
    return _up(re.sub(r"^the ", "", p["name"]))


def _up(s: str) -> str:
    return s[:1].upper() + s[1:]


def _ago(at: datetime, now: datetime) -> str:
    hours = int((now - at).total_seconds() // 3600)
    return "just now" if hours < 1 else "an hour ago" if hours == 1 else f"{hours} hours ago" if hours < 24 else "yesterday"


def make_globe(cfg, weather=None) -> Globe | None:
    """From the `globe:` section of config.yaml. On unless switched off."""
    c = cfg.raw.get("globe") or {}
    if not c.get("enabled", True):
        return None

    def news(country: str) -> list:
        from .news import gather

        found, failed = gather(sections=(), topics=[country])
        if failed and not found:
            raise OSError("no answer")
        return [s for _, stories in found for s in stories]
    return Globe(user=cfg.raw.get("user_name", "sir"), weather=weather, news=news if c.get("news", True) else None)
