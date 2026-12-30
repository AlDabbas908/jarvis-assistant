"""Tonight's sky on Jarvis's own screen: "show me tonight's sky", "what's that bright star in the south-east?", "where is Jupiter?",
"when can I see the space station?". Then "I'm facing north", "look up", "show it at midnight", "close the sky".

It is the real sky where the user is (sky_places.py works it out), drawn by hud/static/heavens.js. No model call. The only thing
looked up is the space station's path, which NASA publishes about two weeks ahead: fetched when it is asked about, at most once a day.
Not to be mixed up with the user's notes as stars (star_map.py), which "show my notes as stars" brings up.
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import slow_internet
from .personality import normalize
from .sky_places import PLANETS, Spot, Track, _between, catalogued, moon, moon_lit, passes, planet, sun, toward

STATIONS = "https://nasa-public-data.s3.amazonaws.com/iss-coords/current/ISS_OEM/ISS.OEM_J2K_EPH.txt"
AMMAN = {"name": "Amman", "lat": 31.9552, "lon": 35.945}  # when where he is can't be found out
KEY = "heavens"
STAYS = 1800          # seconds it is up, unless it is sent away
DARK = -5             # how far below the horizon the Sun is once the bright stars show
CLEAR = 8             # degrees above the horizon to be over the roofs
WAITS = 90            # seconds "which way are you facing?" can be answered with a bare "south"

LOST = "I can't tell where you are just now, so I don't know what's in the sky above you. Ask me again when I'm back online."
WAYS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
FACTS = {
    "Venus": "It's a planet, and the brightest thing up there after the Moon", "Jupiter": "It's the biggest planet, and it shines steadily where stars twinkle",
    "Mars": "It's a planet, a little orange", "Saturn": "It's a planet, with a steady yellowish light", "Mercury": "It's a planet, and hard to catch, as it never strays far from the Sun",
    "Sirius": "It's the brightest star in the night sky", "Betelgeuse": "It's a red supergiant, Orion's shoulder", "Rigel": "It's a blue-white giant, Orion's foot",
    "Aldebaran": "It's an orange giant, the eye of Taurus the bull", "Polaris": "It hardly moves all night, and always shows you north", "Antares": "It's a red supergiant, the heart of the Scorpion",
    "Pleiades": "It's a cluster of young stars, also called the Seven Sisters",
}
ALIASES = {
    "the big dipper": "UMa", "big dipper": "UMa", "the plough": "UMa", "the plow": "UMa", "the great bear": "UMa", "the little dipper": "UMi", "little dipper": "UMi", "orion's belt": "Ori", "the hunter": "Ori",
    "the north star": "Polaris", "north star": "Polaris", "the pole star": "Polaris", "the dog star": "Sirius", "beetlejuice": "Betelgeuse", "beetle juice": "Betelgeuse",
    "the morning star": "Venus", "the evening star": "Venus", "the moon": "Moon", "the pleiades": "Pleiades", "seven sisters": "Pleiades", "the seven sisters": "Pleiades", "bootes": "Boo", "scorpio": "Sco",
}
# Named like people, products or things in a room, so they are only stars when the sky is what is being talked about.
SURE = {"UMa", "UMi", "Ori", "Cas"}
UNSURE = {"Vega", "Castor", "Pollux", "Peacock", "Capella", "Adhara", "Spica", "Algol", "Electra", "Atria"}


# ---------- what is asked for ----------
_WAY = r"(?:north|south)(?: ?(?:east|west))?|east|west"
_FACING = re.compile(rf"(?:^| )(?:(?:and |if |when )?(?:i(?:'m| am) |we(?:'re| are) )?(?:(?:facing|looking|pointing|look|face|over|out|up|down|low|high|just|right|there|towards?|from|to|in|on) )*(?:(?:the|my) )?)?(?P<way>{_WAY})(?:ern|wards?)?(?: (?:side|part|sky|direction)(?: of the sky)?)?(?= |$)")
_HOW_HIGH = re.compile(r"(?:^| )(?P<how>(?:really |very |quite )?low(?: down)?|near the horizon|(?:really |very |quite )?high(?: up)?|(?:straight |right |directly )?(?:overhead|above me|above us))(?= |$)")
_NUMBER = {"an": 1, "a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "half an": 0.5}
_COUNT = r"(?:half an|an|a|\d{1,2}|" + "|".join(k for k in _NUMBER if len(k) > 2 and " " not in k) + ")"
_WHEN = re.compile(rf"(?:^| )(?:(?P<day>tomorrow)(?: (?:night|evening|morning))? ?)?(?:(?:at|around|by|for|to) )?(?:(?P<word>midnight)|(?P<h>\d{{1,2}}|{'|'.join(k for k in _NUMBER if len(k) > 2 and ' ' not in k and _NUMBER[k] <= 12)})(?: (?P<m>[0-5]\d))?(?: ?o'?clock)?(?: ?(?P<ap>[ap]) ?m)?(?: tonight| in the (?P<part>morning|evening))?)$|"
                   rf"(?:^| )(?:in )?(?P<n>{_COUNT}) (?P<unit>hours?|minutes?)(?: (?:from now|later|time))?$|(?:^| )(?P<tomorrow>tomorrow)(?: (?:night|evening))?$")
_POLITE = re.compile(r"^(?:(?:hey|so|and|ok|okay|well|now|please|jarvis|can you|could you|would you|will you|tell me|do you know) )+|(?: (?:please|jarvis|for me|sir|exactly))+$")
_NIGHT = r"(?: (?:tonight|now|right now|at the moment|currently|this evening|outside|in the sky|up there|from here|from amman|(?:over|above) (?:amman|jordan|us|me|here|home|my house|our house)))*"
_SKY = r"(?:(?:the |tonight's |my |our |a )?(?:(?:real|night|whole) )?sky(?: map)?|(?:the )?(?:stars|constellations|planets)(?= (?:tonight|now|right now|outside|in the sky|up there|above|over|from here)))"
_SHOW = re.compile(rf"(?:(?:i (?:want|would like|'d like) to see|let me see|show(?: me| us)?|bring (?:up|back)|open|pull up|put up|display|see) {_SKY}|tonight's sky|(?:the )?night sky|what does (?:the|tonight's) (?:night )?sky look like|"
                   rf"what(?:'s| is)(?: up)? (?:in|above|up in) (?:the|tonight's) (?:night )?sky|what(?:'s| is) up there|what(?:'s| is) (?:above|over) (?:me|us)|what can (?:i|we|you) see (?:in the (?:night )?sky|up there)|"
                   rf"(?:what|which) (?:stars|planets|constellations)(?: and (?:stars|planets|constellations))? (?:can (?:i|we|you) see|are (?:up|out|visible|there|in the sky))|"
                   rf"(?:can (?:i|we) see|are there) any (?:planets|constellations|stars)){_NIGHT}(?: (?:up )?on (?:your |the |my )?(?:screen|display))?")
_BRIGHT = r"(?:(?:really|very|super|so|big|large|bright|brightest|shiny|shining|glowing|white|blue|yellow|little|small|tiny|other|steady|twinkling|flashing|\w*red\w*|orange) )*"
_BY_MOON = r"(?P<moon> (?:right )?(?:next to|near|by|beside|below|under|above|close to|close by) the moon)?"
_THAT = re.compile(rf"(?:what(?:'s| is| are|'re)|which (?:star|planet) is) (?:that|the|this|those) (?P<look>{_BRIGHT})(?P<what>star|planet|stars|planets|light|dot|thing|object|one|constellation){_BY_MOON}(?: (?:i'm looking at|i am looking at|i can see|i see|that i can see|over there|there)|{_NIGHT[3:-2]})*|"
                   rf"(?:what|which) (?P<what2>star|planet|constellation) (?:is|am i|are we)(?: (?:that|this|it|looking at|seeing))(?P<look2>)|is that (?:a )?(?:star or (?:a )?planet|planet or (?:a )?star)")
_PATH = r"(?:the )?(?:(?:international )?space station|iss|i s s)"
_STATION = re.compile(rf"(?:(?:when|where|what time|how) (?:can|could|will|do|does|is|'s|should) (?:i |we |you )?(?:next |be able to |get to )*(?:see |spot |watch |look for |find )?{_PATH}.*|when(?:'s| is) the next (?:pass of {_PATH}|{_PATH} pass|time i can see {_PATH})|"
                      rf"(?:can|could|will) (?:i|we|you)(?: be able to)? (?:see|spot) {_PATH}.*|(?:is|will|does|when does|when will) {_PATH} (?:be )?(?:pass|passing|come|coming|fly|flying|visible|up|go|going|over)\b.*|(?:find|where(?:'s| is)) {_PATH}.*|show(?: me)? {_PATH}(?:'s (?:path|pass)| (?:tonight|passing|pass|path|crossing|flying|in the sky|over)).*)")
_PHASE = re.compile(r"what(?:'s| is) the (?:phase of the moon|moon's phase|moon phase|moon (?:like|doing))|(?:what|which) phase is the moon(?: in)?|what does the moon look like|is (?:it|there) a full moon|how full is the moon|when(?:'s| is| will)(?: be)? the (?:next )?(?P<which>full|new) moon(?: be)?|when(?:'s| is) (?:it|there) (?:a|the next) (?P<which2>full|new) moon")
_WHERE = re.compile(r"(?:where(?:'s| is| are| can (?:i|we) (?:see|find|spot)| (?:do|should|would) (?:i|we) (?:look for|find|look to see|see)| will (?:i|we) (?:see|find))|(?:when|what time) (?:can|will|could) (?:i|we)(?: be able to)? (?:see|spot)|"
                    r"(?:can|will|could) (?:i|we)(?: be able to)? (?:see|spot)|how (?:do|can) (?:i|we) (?:find|see|spot)) (?P<a>.+)|(?:is|are) (?P<b>.+) (?:up|out|visible|in the sky)(?: yet)?|(?:when|what time) (?:does|do|will|is|are) (?P<c>.+) (?:rise|rising|come up|coming up|come out|visible|up|set|setting|go down)|"
                    r"(?:show(?: me)?|find(?: me)?|point (?:out|to|at)|go to|zoom in on|take me to|(?:now|and|what about|how about)|which one is) (?P<d>.+)")
_IN_THE_SKY = re.compile(r"\b(?:sky|tonight|stars?|constellations?|planets?)\b")
_AWAY = re.compile(r"(?:close|hide|dismiss|remove|put away|take down|take away|get rid of|turn off|stop showing(?: me)?) (?:it|that|this|(?:the|tonight's|that) (?:night )?(?:sky|stars|sky map))(?: (?:away|now))?|(?:put|take) (?:it|that|the (?:night )?sky) (?:away|down)")
_MOVES = (("left", r"(?:look|turn|go|move|pan)(?: (?:a bit|more|further))*(?: to)?(?: the| my)? left|(?:more |further )?(?:to the )?left"), ("right", r"(?:look|turn|go|move|pan)(?: (?:a bit|more|further))*(?: to)?(?: the| my)? right|(?:more |further )?(?:to the )?right"),
          ("up", r"(?:look|go|move) (?:higher|up)|higher"), ("down", r"(?:look|go|move) (?:lower|down)|lower"), ("around", r"(?:turn|look) (?:around|round|behind (?:me|you|us))|(?:what(?:'s| is) )?behind me"),
          ("bigger", r"(?:zoom|go) in|closer|(?:make it )?bigger|(?:go |get )closer"), ("smaller", r"zoom (?:back )?out|(?:go )?further (?:out|away)|(?:make it )?smaller|show (?:me )?more"))
_MOVES = tuple((do, re.compile(rx)) for do, rx in _MOVES)
_NOW_AGAIN = re.compile(r"(?:(?:go |show it |bring it )?back to (?:now|the present)|(?:show it |how is it |what about )?(?:right )?now|as it is now)")
_JUST_TIME = re.compile(r"(?:(?:and |now )?(?:show|make|set|move|take)(?: me)?(?: it| that| the (?:night )?sky)?|what(?: about|'s it like| does it look like| will it look like| will it be like)|how(?: about| will it look| does it look)|(?:and )?(?:the )?(?:night )?(?:sky)?|go (?:forward|ahead)|fast forward|skip(?: ahead| forward)?)(?: (?:to|by|like))?")
_NO_IDEA = re.compile(r"(?:i(?:'m| am)? )?(?:don't|do not|not|no) (?:know|sure|idea|clue)(?: .*)?|no idea|not sure")


@dataclass
class Thing:
    """Something in the sky with a name."""
    name: str
    kind: str            # planet, moon, star, shape or cluster
    ra: float = 0.0
    dec: float = 0.0
    mag: float = 9.0
    colour: float = 0.4  # as astronomers count it: below 0 is blue, above 1 orange
    of: str = ""         # a star's constellation
    v: tuple = field(default=(), repr=False)


def _catalogue() -> dict[str, Thing]:
    """What has a name among the stars, by the names people use, from the file the page draws."""
    raw = json.loads((Path(__file__).resolve().parent / "hud" / "static" / "heavens.json").read_text(encoding="utf-8"))
    known, shapes = {}, {}
    for key, name, english, _, ra, dec, _ in raw["shapes"]:
        shapes[key] = Thing(name, "shape", ra, dec, of=key)
        known[key] = known[_plain(name)] = shapes[key]
        if english != name and not re.search(r"dipper", english, re.I):
            known.setdefault(f"the {_plain(english)}", shapes[key])
    for i, name, of in raw["names"]:
        ra, dec, mag, colour = raw["stars"][i * 4:i * 4 + 4]
        known[_plain(name)] = known[name] = Thing(name, "star", ra / 100, dec / 100, mag / 10, colour / 10, shapes[of].name if of in shapes else "")
    known["Pleiades"] = known["pleiades"] = Thing("Pleiades", "cluster", 56.75, 24.12, 1.6, 0.0, "Taurus")
    for said, key in ALIASES.items():
        if key in known:
            known[said] = known[key]
    for thing in known.values():
        thing.v = toward(thing.ra, thing.dec)
    return known


def _fold(name: str) -> str:
    return normalize("".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)))


def _plain(name: str) -> str:
    return " ".join(re.findall(r"[a-z']+", name.lower().replace("ö", "o")))


class Heavens:
    def __init__(self, folder: Path | None = None, *, weather=None, now=time.time, get=None):
        """folder: where the space station's path is kept. weather: a WeatherService, for where the user is and whether it is cloudy."""
        self.folder, self.weather, self.now, self.get = folder, weather, now, get or _fetch
        self.stage = None
        self.far = lambda: False   # asked from the phone or the other computer
        self.game = lambda: False
        self._names: dict[str, Thing] | None = None
        self._way = 180.0          # which way he is looking
        self._at: float | None = None  # the moment that is shown. None: now, as it moves
        self._asked = 0.0          # when he asked which way the user is facing
        self._why = None           # and what about
        self._faced = (0.0, 0.0)   # which way the user said they are facing, and when
        self._orders = 0
        self._track: Track | None = None

    # ---------- where and when ----------
    def _place(self) -> dict:
        p = self.weather.home() if self.weather else None
        return p if p and p.get("lat") is not None else AMMAN

    def _lost(self) -> bool:
        """Where the user is should be known, and can't be found out: another town's sky would be told as theirs."""
        p = self.weather.home() if self.weather else AMMAN
        return not p or p.get("lat") is None

    def _spot(self) -> Spot:
        p = self._place()
        return Spot(float(p["lat"]), float(p["lon"]))

    @property
    def names(self) -> dict[str, Thing]:
        if self._names is None:
            self._names = _catalogue()
        return self._names

    def _wanderers(self, spot: Spot, t: float) -> list[Thing]:
        """The Moon and the planets, which are somewhere else every night."""
        out = []
        for name in ("Moon", *PLANETS):
            v, mag = (spot.near(moon(t), t), -11.0) if name == "Moon" else planet(name, t)
            out.append(Thing(name, "moon" if name == "Moon" else "planet", *catalogued(v), mag, 1.4 if name == "Mars" else 0.8, v=v))
        return out

    def _evening(self, spot: Spot, now: float) -> float | None:
        """None if it is dark now, or doesn't get dark there at all these days, else when it next is."""
        if spot.dark(now) <= DARK:
            return None
        times = range(int(now), int(now) + 86400, 300)
        t = next((t for t in times if spot.dark(t) <= DARK - 5), None) or min(times, key=spot.dark)  # far north in summer: the darkest it gets
        return t if spot.dark(t) <= DARK else None

    def _next_seen(self, thing: Thing, spot: Spot, start: float, hours: float = 24) -> float | None:
        """When it is next above the roofs in the dark."""
        for t in (start, *range(int(start // 600 + 1) * 600, int(start + hours * 3600), 600)):
            v = spot.near(moon(t), t) if thing.kind == "moon" else thing.v
            if spot.look(v, t)[1] >= CLEAR and (thing.kind == "moon" or spot.dark(t) <= DARK):
                return float(t)
        return None

    def _cloudy(self, t: float) -> str:
        """A word on the clouds, if the forecast has them at that hour."""
        w = self.weather.latest() if self.weather else None
        at = datetime.fromtimestamp(t)
        day = next((d for d in (w or {}).get("days") or [] if d["date"] == at.strftime("%Y-%m-%d")), None)
        hour = next((h for h in (day or {}).get("hours") or [] if h["hour"] == at.hour), None)
        return " It looks cloudy, though." if hour and hour["icon"] in ("cloud", "fog", "rain", "snow", "storm") else ""

    # ---------- being asked ----------
    def showing(self) -> bool:
        s = self.stage
        return bool(s and "card" in s.open and s.card and s.card.get("kind") == KEY)

    def handle(self, text: str) -> str | None:
        """Show it, and what to say. None: it is about something else."""
        t = _POLITE.sub("", normalize(text))
        if _IN_THE_SKY.search(t) and (here := _fold(self._place()["name"] or "")):  # "the sky over Leeds", for who lives there
            t = re.sub(rf"\b(?:from|over|above|in) {re.escape(here)}\b", "from here", _fold(t))
        if not t or len(t.split()) > 22 or re.search(r"\b(?:3 ?d|holograms?|models?)\b", t):  # the station as a thing is one of solids.py's
            return None
        waiting, up = self.now() - self._asked < WAITS and self._why is not None, self.showing()
        if _STATION.fullmatch(t):
            return self._station()
        m = _PHASE.fullmatch(re.sub(r"(?: (?:tonight|now|right now|today))+$", "", t))
        if m:
            return self._phase(m["which"] or m["which2"] or "")
        if up and _AWAY.fullmatch(t):
            self.stage.hide("card")
            self._why = None
            return "Gone."
        if waiting and _NO_IDEA.fullmatch(t):
            self._why = None
            return "Then follow the brightest thing you can see, and compare it with my screen. The setting Sun is roughly west."
        rest, way, height = _taken_out(t)
        for ask in dict.fromkeys(((t, None, ""), (rest, way, height))):  # as it was said first, as "north" can be part of a name
            said = self._asked_for(*ask, up)
            if said:
                return said
        if (up or waiting) and way is not None and re.fullmatch(r"(?:(?:i(?:'m| am)|it(?:'s| is)|we(?:'re| are)|now|and|what(?:'s| is)?(?: about)?|how about|turn|look|face|show(?: me)?|go|towards?|to|the|one|over|there|that(?:'s| is)?|probably|about|roughly|i think)(?: |$))*", rest):
            if waiting:
                return self._that(way, *self._why, height=height)
            if re.search(r"\b(?:i|we)\b", t):
                self._faced, self._at = (way, self.now()), None  # they are looking at the real one
            return self._turn(way)
        if up:
            for do, rx in _MOVES:
                if rx.fullmatch(t):
                    return self._move(do)
            if _NOW_AGAIN.fullmatch(t):
                return self._show(self._way, None, said="As it is now.")
            before, when = self._moment(t)
            if when is not None and _JUST_TIME.fullmatch(before):
                return self._show(self._way, when, said=f"The sky at {_clock(when)}.")
        return None

    def _asked_for(self, t: str, way: float | None, height: str, up: bool) -> str | None:
        """The questions that can name a direction: the sky, one light in it, or something by its name."""
        m = _THAT.fullmatch(t.removesuffix(" the sky") if way is not None else t)
        if m:
            what, look = m["what"] or m["what2"] or "star", m["look"] or ""
            about_sky = what in ("star", "planet", "stars", "planets", "constellation") or up or way is not None and look or " sky" in t or "up there" in t or m["moon"]
            if about_sky:
                return self._that(way, look, what, bool(m["moon"]), height=height)
        before, when = self._moment(t)
        for said, at in ((t, None), (before, when)):
            if _SHOW.fullmatch(said):
                return self._open(way, at, "planet" in t)
        m = _WHERE.fullmatch(re.sub(rf"{_NIGHT[:-2]})+$", "", t))
        if m:
            name = next(filter(None, m.groupdict().values())).strip()
            sky = up or bool(_IN_THE_SKY.search(t))
            if m["d"] and not sky:
                return None
            name = re.sub(rf"{_NIGHT[:-2]})+$", "", name)
            thing = self._find(name, sky) or self._find(re.sub(r"^the (?:star|planet|constellation) | (?:constellation|star)$", "", name), sky)
            if thing:
                goes = re.search(r"\b(rise|rising|come up|coming up|set|setting|go down)$", t)
                return self._edge(thing, goes[1] in ("set", "setting", "go down")) if m["c"] and goes else self._where(thing)
        return None

    def _find(self, name: str, sky: bool) -> Thing | None:
        """What is called that. sky: the sky is what is being talked about."""
        name = _plain(name)
        spot, t = self._spot(), self.now()
        for w in self._wanderers(spot, t):
            if w.name.lower() == name or w.name == ALIASES.get(name):
                return w
        thing = self.names.get(name) or self.names.get(f"the {name}") or (self.names.get(name[4:]) if name.startswith("the ") else None)
        if thing and not sky and (thing.name in UNSURE or thing.kind == "shape" and thing.of not in SURE):
            return None
        return thing

    def _moment(self, t: str) -> tuple[str, float | None]:
        """(what is left, the moment that was named) of "show me the sky at 10 pm"."""
        m = _WHEN.search(t)
        if not m:
            return t, None
        now, before = datetime.fromtimestamp(self.now()), t[:m.start()].strip()
        if m["n"]:
            n = float(m["n"]) if m["n"].isdigit() else _NUMBER[m["n"]]
            start = self._at if "later" in m.group() and self._at else self.now()
            return before, start + n * (3600 if m["unit"].startswith("hour") else 60)
        if m["tomorrow"]:
            return before, (now + timedelta(days=1)).replace(hour=21, minute=0, second=0).timestamp()
        h = 0 if m["word"] else int(m["h"]) if m["h"].isdigit() else _NUMBER[m["h"]]
        if h > 23 or not m["word"] and not (m["ap"] or m["m"] or m["part"] or re.search(r"(?:at|around|by|to) (?:\d+|\w+)(?: o'?clock)?(?: tonight)?$", m.group())):
            return t, None
        half = m["ap"] or {"morning": "a", "evening": "p"}.get(m["part"] or "")
        hours = [h] if m["word"] or h > 12 else [h % 12 + (12 if half == "p" else 0)] if half else [h % 12, h % 12 + 12]
        spot, day = self._spot(), now.replace(second=0, microsecond=0) + timedelta(days=1 if m["day"] else 0)
        times = sorted((day.replace(hour=x, minute=int(m["m"] or 0)) + timedelta(days=d)).timestamp() for x in hours for d in (0, 1))
        coming = [x for x in times if x > self.now() - 60]
        return before, next((x for x in coming if spot.dark(x) <= DARK), coming[0])

    # ---------- answering ----------
    def _open(self, way: float | None, at: float | None, planets: bool = False) -> str:
        if self._lost():
            return LOST
        spot, now = self._spot(), self.now()
        evening = None if at else self._evening(spot, now)
        t = at or evening or now
        up = [(w, *spot.look(w.v, t)) for w in self._wanderers(spot, t)]
        up = sorted((x for x in up if x[2] > 5), key=lambda x: x[0].mag)
        if way is None:
            best = next((x for x in up if x[0].kind == "planet"), up[0] if up else None)
            way = best[1] if best else self._brightest(spot, t)[0][1]
        named = [f"{_the(w.name)} is {_where(a, h)}" for w, a, h in up[:3]] or [f"{x.name} is {_where(a, h)}" for x, a, h in self._brightest(spot, t)[:1]]
        head = f"Here's the sky over {self._place()['name'] or 'you'}"
        head += f" at {_clock(t)}, once it's dark" if evening else f" at {_clock(t)}" if at else ", where it doesn't get dark these days" if spot.dark(t) > DARK else ""
        later = ""
        if planets:
            named = [f"{w.name} is {_where(a, h)}" for w, a, h in up if w.kind == "planet"] or ["no planets are up yet"]
            rising = sorted((x, w.name) for w in self._wanderers(spot, t) if w.kind == "planet" and w.name not in " ".join(named) and (x := self._next_seen(w, spot, t, 14)) is not None)
            later = f" Later on come {_list([f'{name} from about {_clock(x)}' for x, name in rising])}." if rising else ""
        if self.stage is None or self.far():
            return f"{_capital(_list(named))}.{later}{self._cloudy(t)}" if not (at or evening) else f"At {_clock(t)} {_list(named)}.{later}{self._cloudy(t)}"
        return self._show(way, at or evening, said=f"{head}, facing {_way(way)}. {_capital(_list(named))}.{later}{self._cloudy(t)}")

    def _brightest(self, spot: Spot, t: float) -> list[tuple[Thing, float, float]]:
        """The stars and planets that are up, brightest as they look from here first. Near the horizon the air dims them."""
        out = []
        for x in [*self._wanderers(spot, t)[1:], *{id(v): v for v in self.names.values() if v.kind == "star"}.values()]:
            way, high = spot.look(x.v, t)
            if high > 3:
                out.append((x.mag + 0.25 / max(0.1, math.sin(math.radians(high))), x, way, high))
        return [(x, way, high) for _, x, way, high in sorted(out, key=lambda o: o[0])]

    def _that(self, way: float | None, look: str = "", what: str = "star", by_moon: bool = False, height: str = "") -> str:
        """ "What's that bright star?" The likeliest one, going by which way they face, how high it is and its colour."""
        if self._lost():
            return LOST
        spot, t = self._spot(), self.now()
        self._why = None
        day = spot.dark(t) > 0
        if way is not None:
            self._faced = (way, t)
        elif t - self._faced[1] < 600 and not by_moon:  # they said so a moment ago
            way = self._faced[0]
        lights = self._brightest(spot, t)
        if spot.dark(t) > DARK:  # still light: only the brightest show
            shown = [x for x in lights if x[0].mag < 0.5 and not day]
            if not shown:
                evening = self._evening(spot, t)
                if evening is None:
                    return "It's too light for stars, so that's probably a plane. It doesn't get dark here these days."
                return self._show(180.0 if way is None else way, evening, said=f"It's too light for stars, so that's probably a plane. This is how the sky will look at {_clock(evening)}.")
            lights = shown
        if by_moon:
            luna = spot.near(moon(t), t)
            lights = [x for x in lights if _between(x[0].v, luna) < 20]
            if not lights:
                return self._show(spot.look(luna, t)[0], None, said="There's no bright star or planet near the Moon now. It may be a plane.")
            x, a, h = lights[0]
            return self._show(a, None, x, f"That's {_the(x.name)}, {_where(a, h)}, close to the Moon.{_fact(x)}")
        if what.startswith("planet"):
            lights = [x for x in lights if x[0].kind == "planet"] or lights
        if re.search(r"red|orange", look):
            lights = [x for x in lights if x[0].colour >= 1.2] or lights
        if way is None:
            x, a, h = lights[0]
            if not height:
                self._asked, self._why = self.now(), (look, what)
                return self._show(a, None, x, f"Probably {_the(x.name)}, if it's {_where(a, h)}. Which way are you facing?")
        else:
            lights = [x for x in lights if abs((x[1] - way + 180) % 360 - 180) <= 50 or x[2] > 78]
        band = (0, 30) if re.search(r"low|horizon", height) else (65, 91) if re.search(r"overhead|above", height) else (40, 91) if height else (0, 91)
        lights = [x for x in lights if band[0] <= x[2] <= band[1]] or lights
        if not lights:
            return self._show(way, None, said=f"There's no bright star in the {_way(way)} now. If it's moving, it's a plane or a satellite.")
        x, a, h = lights[0]
        said = f"That's {_the(x.name)}, {_where(a, h)}." if x.mag < 2 else f"Nothing very bright is there now. The brightest is {_the(x.name)}, {_where(a, h)}."
        said += _fact(x)
        if len(lights) > 1 and lights[1][0].mag < min(1.5, x.mag + 1.6):
            y, b, k = lights[1]
            side = (b - a + 180) % 360 - 180
            said += f" If it's the one {'lower down' if h - k > 12 else 'higher up' if k - h > 12 else 'to the right' if side > 0 else 'to the left'}, that's {_the(y.name)}."
        return self._show(a, None, x, said)

    def _where(self, thing: Thing) -> str:
        """Where to look for it, now or when it next can be seen."""
        if self._lost():
            return LOST
        spot, t = self._spot(), self.now()
        self._why = None
        way, high = spot.look(thing.v, t)
        name = _capital(_the(thing.name))
        be = "are" if thing.name == "Pleiades" else "is"
        if high > 4 and (thing.kind == "moon" or spot.dark(t) <= DARK or thing.name == "Venus" and spot.dark(t) < -1):
            low = " You'll need a clear view that way." if high < CLEAR else ""
            return self._show(way, None, thing, f"{name} {be} {_where(way, high)}.{low}{_fact(thing) if high >= CLEAR else ''}{self._cloudy(t)}")
        when = self._next_seen(thing, spot, t)
        if when is None:
            lowest = 90 - abs(spot.lat - thing.dec)
            why = f"never climbs over the roofs in {self._place()['name']}" if thing.kind != "moon" and lowest < CLEAR else "stays too low to see here just now" if thing.kind == "moon" else "can't be seen these nights, as it's up only in daylight" if be == "is" else "can't be seen these nights, as they're up only in daylight"
            return f"{name} {why}."
        if thing.kind == "moon":
            thing = next(w for w in self._wanderers(spot, when) if w.kind == "moon")
        way, up = spot.look(thing.v, when)
        why = f"{'are' if be == 'are' else 'is'} up, but it's too light to see {'them' if be == 'are' else 'it'}" if high > 4 else f"{be}n't up now"
        return self._show(way, when, thing, f"{name} {why}. Look {_where(way, up)} from about {_clock(when)}{' tomorrow' if _day(when, t) else ''}.{self._cloudy(when)}")

    def _edge(self, thing: Thing, sets: bool) -> str:
        """When it next rises or sets."""
        if self._lost():
            return LOST
        spot, now, before = self._spot(), self.now(), None
        for t in range(int(now), int(now) + 90000, 120):
            way, high = spot.look(spot.near(moon(t), t) if thing.kind == "moon" else thing.v, t)
            if before is not None and (before > 0 >= high if sets else before <= 0 < high):
                return f"{_capital(_the(thing.name))} {'sets' if sets else 'rises'} at {_clock(t)}{' tomorrow' if _day(t, now) else ''}, in the {_way(way)}."
            before = high
        if thing.kind != "star" and abs(spot.lat) > 60:  # close to a pole the Moon and planets stay up, or down, for days or weeks
            return f"{_capital(_the(thing.name))} {'stays up' if before > 0 else 'stays below the horizon'} all day and night in {self._place()['name']} just now."
        return f"{_capital(_the(thing.name))} {'never sets' if before > 0 else 'never rises'} in {self._place()['name']}."

    def _phase(self, which: str) -> str:
        spot, t = self._spot(), self.now()
        if which or moon_lit(t)[0] < 0.985:
            target = which or "full"
            when = _turning(target, t)
            coming = f"The next {target} moon is {_day(when, t, date=True).strip() or 'tonight'}."
            if which:
                return coming
        lit, growing = moon_lit(t)
        shape = "full" if lit > 0.985 else "new, so you can't see it" if lit < 0.02 else \
            ("half lit and " + ("growing" if growing else "shrinking")) if 0.45 < lit < 0.55 else f"{'a crescent' if lit < 0.5 else 'more than half lit'}, {round(lit * 100)} percent, and {'growing' if growing else 'shrinking'}"
        way, high = spot.look(spot.near(moon(t), t), t) if not self._lost() else (0, -90)
        said = f"The Moon is {shape}." + (f" It's {_where(way, high)} now." if high > 3 and lit >= 0.02 else "") + ("" if lit > 0.985 else f" {coming}")
        return self._show(way, None, self._wanderers(spot, t)[0], said) if high > 3 and lit >= 0.02 else said

    # ---------- the space station ----------
    def _path(self) -> Track | None:
        """Where the station will be. NASA's file is kept for a day, or for as long as it lasts when there is no internet."""
        now, file = self.now(), self.folder / ".jarvis_station.txt" if self.folder else None
        if self._track is None and file and file.exists():
            try:
                self._track = Track(file.read_text(encoding="utf-8"))
                self._track.got = file.stat().st_mtime
            except (OSError, ValueError):
                self._track = None
        if self._track is None or now - self._track.got > 86400 or self._track.times[-1] < now + 3 * 86400:
            try:
                raw = self.get(STATIONS)
                fresh = Track(raw)
                fresh.got = now
                self._track = fresh
                if file:
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(raw, encoding="utf-8")
            except (OSError, ValueError) as e:
                print(f"[heavens] the space station's path: {e.__class__.__name__}: {e}")
        return self._track if self._track and self._track.times[0] <= now <= self._track.times[-1] - 3600 else None

    def _station(self) -> str:
        if self._lost():
            return LOST
        self._why = None
        track, spot, now = self._path(), self._spot(), self.now()
        if track is None:
            return "I can't reach NASA for the space station's path just now. Ask me again in a while."
        coming = passes(track, spot, now)
        if not coming:
            days = int((track.times[-1] - now) / 86400)
            return f"It doesn't cross {self._place()['name']} in the dark in the next {days} days, which is as far as NASA has published. Ask me again after that."

        def told(p):
            return max(p, key=lambda x: x[2])
        first = coming[0]
        good = next((p for p in coming if told(p)[2] >= 40), None)
        begins, top, ends = first[0], told(first), first[-1]
        minutes = max(1, round((ends[0] - begins[0]) / 60))
        when = "right now" if begins[0] - now < 60 else f"{_day(begins[0], now, date=True)}at {_clock(begins[0])}"
        said = f"You can next see the space station {when.strip()}, for about {minutes} minute{'s' * (minutes > 1)}. Look {_way(begins[1])}."
        said += f" At its highest it's {_where(top[1], top[2])}" + (f", and it leaves towards the {_way(ends[1])}." if _way(ends[1]) != _way(top[1]) else ".")
        if good and good is not first and told(first)[2] < 30:
            said += f" A better one is {_day(good[0][0], now, date=True)}at {_clock(good[0][0])}, when it goes much higher."
        said += " It looks like a very bright star, moving steadily without blinking." + self._cloudy(begins[0])
        rows = [{"name": f"{datetime.fromtimestamp(p[0][0]):%a} {datetime.fromtimestamp(p[0][0]).day} {datetime.fromtimestamp(p[0][0]):%b}, {_clock24(p[0][0])}",
                 "where": f"from the {_way(p[0][1])} to the {_way(p[-1][1])}, {round(told(p)[2])}° high"} for p in coming[:5]]
        path = {"line": [[round(a, 2), round(h, 2)] for _, a, h in first[::2] + ([first[-1]] if len(first) % 2 == 0 else [])], "marks": [[round(a, 2), round(h, 2), _clock24(x)] for x, a, h in dict.fromkeys((begins, top, ends))]}
        return self._show(top[1], top[0], said=said, rows=rows, path=path, title="The space station", high=top[2])

    # ---------- on the display ----------
    def _turn(self, way: float) -> str:
        spot, t = self._spot(), self._at or self.now()
        lights = [x for x in self._brightest(spot, t) if abs((x[1] - way + 180) % 360 - 180) <= 45][:2]
        named = f" The brightest there {'are' if len(lights) > 1 else 'is'} {_list([_the(x[0].name) for x in lights])}." if lights else ""
        return self._show(way, self._at, said=f"Facing {_way(way)}.{named}")

    def _move(self, do: str) -> str:
        if do in ("left", "right", "around"):
            self._way = (self._way + {"left": -45, "right": 45, "around": 180}[do]) % 360
        self._orders += 1
        self.stage.change_card(KEY, STAYS, order={"n": self._orders, "do": do}, facing=_way(self._way))
        return "There."

    def _rows(self, spot: Spot, t: float) -> list[dict]:
        """What is worth looking for, for the panel beside the sky."""
        rows, later = [], []
        for w in self._wanderers(spot, t):
            way, high = spot.look(w.v, t)
            if high > 3:
                rows.append({"name": w.name, "where": _where(way, high), "say": f"where is {_the(w.name)}"})
            elif (when := self._next_seen(w, spot, t, 14)) is not None:
                later.append((when, {"name": w.name, "where": f"from {_clock24(when)}, in the {_way(spot.look(w.v, when)[0])}", "say": f"where is {_the(w.name)}", "later": True}))
        for x, way, high in [x for x in self._brightest(spot, t) if x[0].kind == "star"][:max(1, 4 - len(rows))]:
            rows.append({"name": x.name, "where": _where(way, high), "say": f"where is the star {x.name}"})
        return rows + [r for _, r in sorted(later, key=lambda x: x[0])]

    def _show(self, way: float, at: float | None, thing: Thing | None = None, said: str = "", rows: list | None = None, path: dict | None = None, title: str = "", high: float | None = None) -> str:
        """Put the sky up, or turn the one that is up. What to say."""
        self._way, self._at = way % 360, at
        if self.stage is None or self.far():  # nobody is in front of it
            return said
        spot, t, place = self._spot(), at or self.now(), self._place()
        if thing and high is None:
            high = spot.look(thing.v, t)[1]
        bodies = [{"name": w.name, "kind": w.kind, "ra": round(w.ra, 3), "dec": round(w.dec, 3), "mag": round(w.mag, 1)} for w in self._wanderers(spot, t)]
        bodies[0]["lit"] = round(moon_lit(t)[0], 3)
        s = catalogued(sun(t))
        rows = rows or self._rows(spot, t)
        clock = datetime.fromtimestamp(t)
        text = f"The night sky over {place['name']} at {clock:%H:%M} on {clock.day} {clock:%B}, facing {_way(way)}.\n" + "\n".join(f"- {r['name']}: {r['where']}" for r in rows)
        find = thing and ({"shape": thing.of, "name": thing.name} if thing.kind == "shape" else {"name": thing.name, "ra": round(thing.ra, 3), "dec": round(thing.dec, 3)})
        card = {"lat": float(place["lat"]), "lon": float(place["lon"]), "at": at and round(at), "look": {"way": round(self._way, 1), "high": high and round(high, 1)}, "facing": _way(way), "clock": _clock24(t),
                "over": place["name"], "bodies": bodies, "sun": [round(s[0], 2), round(s[1], 2)], "find": find or None, "rows": rows, "path": path, "order": {"n": self._orders, "do": ""}, "n": time.time()}
        self.stage.paper_away()
        if self.stage.sky and self.stage.stars:
            self.stage.act("hide stars")  # his notes, which take the whole screen too
        self.stage.put_up(title or ("Tonight's sky" if spot.dark(t) <= 0 else "The sky"), text, kind=KEY, key=KEY, **card)
        self.stage.change_card(KEY, STAYS)
        if not self.game():
            self.stage.window("front")
        return said


# ---------- in words ----------
def _taken_out(t: str) -> tuple[str, float | None, str]:
    """(what is left, which way in degrees, how high) of "what's that bright star low in the south east"."""
    height = ""
    m = _FACING.search(t)
    way, m_sky = None, bool(m and re.search(r"\bsky\b", m.group()))  # "the southern sky" is still the sky
    if m:
        way = WAYS.index(re.sub(r"(north|south) ?(east|west)", r"\1-\2", m["way"])) * 45.0
        height = next(iter(re.findall(r"\b(?:low|high)\b", m.group())), "")
        t = f"{t[:m.start()]} {t[m.end():]}"
    m = _HOW_HIGH.search(t)
    if m:
        height, t = m["how"], f"{t[:m.start()]} {t[m.end():]}"
    t = re.sub(r"(?: (?:in|to|and|facing|looking|up))+$", "", re.sub(r"\s+", " ", t).strip())
    return f"{t} the sky" if m_sky else t, way, height


def _way(degrees: float) -> str:
    return WAYS[round(degrees / 45) % 8]


def _where(way: float, high: float) -> str:
    if high > 78:
        return "almost straight overhead"
    return f"{'just above the horizon' if high < 9 else 'low' if high < 28 else 'about halfway up' if high < 52 else 'high'} in the {_way(way)}"


def _the(name: str) -> str:
    return f"the {name}" if name in ("Moon", "Pleiades") else name


def _fact(x: Thing) -> str:
    said = FACTS.get(x.name) or (f"It's a star in {x.of}" if x.kind == "star" and x.of else "")
    return f" {said}." if said else ""


def _capital(s: str) -> str:
    return s[:1].upper() + s[1:]


def _list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _clock(t: float) -> str:
    if datetime.fromtimestamp(t).strftime("%H%M") == "0000":
        return "midnight"
    return datetime.fromtimestamp(t).strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _clock24(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%H:%M")


def _day(when: float, now: float, date: bool = False) -> str:
    """Which day, before a time: nothing for today unless it is worth saying ("tonight ", "tomorrow ", "on Monday ")."""
    a, b = datetime.fromtimestamp(when), datetime.fromtimestamp(now)
    if _clock(when) == "midnight" and when > now + 60:
        a -= timedelta(minutes=1)  # tonight's midnight, not tomorrow's
    days = (a.date() - b.date()).days
    if days == 0:
        return ("tonight " if a.hour >= 17 else "today ") if date else ""
    if days == 1:
        return "tomorrow "
    return f"on {a:%A} " if days < 7 else f"on {a:%A} {a.day} {a:%B} "


def _turning(which: str, t: float) -> float:
    """When the Moon is next full or new."""
    want, before = which == "full", moon_lit(t)[1]
    for step in range(1, 130):  # growing turns to shrinking when it is full, and back when it is new
        growing = moon_lit(t + step * 21600)[1]
        if growing != before and before == want:
            a, b = t + (step - 1) * 21600, t + step * 21600
            for _ in range(10):
                mid = (a + b) / 2
                a, b = (mid, b) if moon_lit(mid)[1] == before else (a, mid)
            return b
        before = growing
    return t


def _fetch(url: str) -> str:
    ask = urllib.request.Request(url, headers={"User-Agent": "Jarvis-voice/1.0"})
    return slow_internet.fetch(ask, 8, 3_000_000).decode("ascii", "replace")


def make_heavens(cfg, weather=None) -> Heavens | None:
    """From the `heavens:` section of config.yaml. On unless switched off."""
    if not (cfg.raw.get("heavens") or {}).get("enabled", True):
        return None
    return Heavens(cfg.path(cfg.codex.get("workspace", "./workspace")), weather=weather)
