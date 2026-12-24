"""When to leave: "tell me when to leave for padel at 6", "how long will it take to get to school?".

He works out the drive with the traffic, looks again as the time comes nearer, and speaks up ten minutes before it is time to
go and once more when it is. Calendar events at a place he knows get the same by themselves. No model call. Anything put in a way
this doesn't follow goes to the model, which has a `leave` action of its own (see actions/runner.py).

Who sees what:
- Mapbox works out the drive, so it gets the two points (as coordinates), never a name or what is on there. It has live traffic
  for Jordan, which TomTom, Azure and most others don't. The user's own key is needed: free, no card. Without a card it stops at its limit, and never costs anything.
- OpenStreetMap's search finds a place from its name, so it gets the words, once: the place is then kept. A Google Maps
  link the user copied is read here instead (a short one has to be followed to Google first).
- Places, plans and the key are kept in the workspace folder. The models aren't told an address.

He never passes a guess off as the traffic: what he says depends on whether Mapbox had any for those roads (Drive.live), and
on when he last managed to ask.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .conversation import unkept
from .headsup import _event_key, _list
from .reminders import _CLOCK, _DAY, _ONES, read_clock, say_when, tidy, when

DRIVE_URL = "https://api.mapbox.com/directions/v5/mapbox/driving-traffic/"
FIND_URL = "https://nominatim.openstreetmap.org/search"
SIGN_UP = "https://account.mapbox.com/auth/signup/"
MOST_A_DAY = 250                     # requests; a card-free account has 10,000 a month
AHEAD = timedelta(hours=4)           # how long before it starts he first looks
GET_READY = timedelta(minutes=10)
FRESH = timedelta(minutes=9)         # older than this, he says when he looked
AGAIN = timedelta(minutes=3)         # after it couldn't be looked up
GIVE_UP = timedelta(minutes=45)      # with no drive ever worked out, he owns up this long before it starts
ANSWERING = 180                      # seconds
LIVE_FROM = 0.3                      # the share of the road that must have traffic figures for it to count as live
WORTH_SAYING = 4                     # minutes more or less than usual


class TrafficError(Exception):
    """Its text can be said."""


@dataclass
class Drive:
    minutes: int
    usual: int | None     # at that time of day, without what is going on now
    live: bool            # traffic was known for enough of the road
    at: str               # when it was looked up
    leave: str = ""       # when to leave, for a plan


# ---------- the two services ----------
def _get_json(url: str, params: dict, timeout: float = 8) -> dict | list:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "jarvis-voice"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def look_up_drive(key: str, a: dict, b: dict, now: datetime, depart: datetime | None = None) -> Drive:
    """The drive from a to b with the traffic, leaving now or at `depart`."""
    params = {"access_token": key, "overview": "full", "annotations": "congestion_numeric"}
    later = depart is not None and depart - now > timedelta(minutes=5)
    if later:
        params["depart_at"] = depart.strftime("%Y-%m-%dT%H:%M")
    points = ";".join(f"{p['lon']:.5f},{p['lat']:.5f}" for p in (a, b))
    try:
        got = _get_json(DRIVE_URL + points, params)
    except urllib.error.HTTPError as e:  # its text would have the address with the key in it, so that goes no further
        raise TrafficError({401: "Mapbox doesn't accept the key I have. Say set up traffic to give me a new one.",
                            403: "Mapbox doesn't accept the key I have. Say set up traffic to give me a new one.",
                            429: "Mapbox says I've used up what it gives for free, so I can't see the traffic just now."}.get(
                                e.code, "Mapbox couldn't work out the drive just now.")) from None
    except (OSError, ValueError):
        raise TrafficError("I can't reach Mapbox for the traffic just now.") from None
    if not got.get("routes"):
        raise TrafficError("Mapbox can't find a way there by car.")
    route = got["routes"][0]
    levels = [x for leg in route.get("legs") or [] for x in (leg.get("annotation") or {}).get("congestion_numeric") or []]
    known = bool(levels) and sum(x is not None for x in levels) / len(levels) >= LIVE_FROM
    usual = route.get("duration_typical")
    return Drive(max(1, round(route["duration"] / 60)), round(usual / 60) if usual else None,
                 known and not (depart is not None and depart - now > timedelta(minutes=30)), now.isoformat(timespec="seconds"))


def find_place(words: str, town: dict | None = None) -> dict | None:
    """{lat, lon, label} of the place called that, near `town` if there is a choice."""
    params = {"q": words, "format": "jsonv2", "limit": 1, "accept-language": "en"}
    if town:
        params["viewbox"] = f"{town['lon'] - .5:.2f},{town['lat'] + .5:.2f},{town['lon'] + .5:.2f},{town['lat'] - .5:.2f}"
        if len(town.get("code") or "") == 2:
            params["countrycodes"] = town["code"].lower()
    try:
        found = _get_json(FIND_URL, params)
    except (OSError, ValueError):
        raise TrafficError("I can't reach the map to look that up just now.") from None
    if not found:
        return None
    return {"lat": float(found[0]["lat"]), "lon": float(found[0]["lon"]), "label": ", ".join(found[0]["display_name"].split(", ")[:3])}


_LINK = re.compile(r"https?://(?:(?:www\.)?google\.[a-z.]{2,6}/maps|maps\.google\.[a-z.]{2,6}|maps\.app\.goo\.gl|goo\.gl/maps)[^\s<>\"]*", re.I)
_NUM = r"(-?\d{1,3}\.\d{3,})"
_PAIR = re.compile(rf"\s*{_NUM}\s*,\s*{_NUM}\s*")


def _follow(url: str) -> str:
    """Where a short link leads."""
    class Stop(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    for _ in range(3):
        try:
            with urllib.request.build_opener(Stop).open(urllib.request.Request(url, headers={"User-Agent": "jarvis-voice"}), timeout=8):
                return url
        except urllib.error.HTTPError as e:
            to = e.headers.get("Location") if 300 <= e.code < 400 else None
            if not to or not _LINK.match(to):  # nowhere but Google Maps
                return url
            url = to
        except OSError:
            raise TrafficError("I couldn't open that link just now.") from None
    return url


def read_link(text: str) -> dict | None:
    """The point in a Google Maps link, or in "31.95, 35.91"."""
    pair = _PAIR.fullmatch(text)
    if not pair:
        link = _LINK.search(text)
        if not link:
            return None
        url = link[0]
        if "goo.gl" in url:
            url = _follow(url)
        url = urllib.parse.unquote(url)
        pair = re.search(rf"!3d{_NUM}!4d{_NUM}", url) or re.search(rf"[?&](?:q|query|destination|ll)=(?:loc:)?{_NUM},\s*{_NUM}", url) \
            or re.search(rf"/(?:search|place|dir)/{_NUM},[\s+]*{_NUM}", url) or re.search(rf"@{_NUM},{_NUM}", url)
        if not pair:
            return None
    lat, lon = float(pair[1]), float(pair[2])
    return {"lat": lat, "lon": lon, "label": "the point you gave me"} if abs(lat) <= 90 and abs(lon) <= 180 else None


# ---------- what was said ----------
_AT = rf"(?:(?:{_DAY} )?at {_CLOCK}(?: {_DAY})?)"
_X = r"(?P<{}>[^\W\d][\w' ]{{0,60}}?)"
_I = r"(?:i|we)"
_GO = r"(?:leave|leaving|set off|head out|head off|get going|start driving)(?: (?:home|the house|here|from here|from home))?"
_SHOULD = rf"{_I} (?:should|have to|need to|must|ought to|gotta|got to)"
_TO = r"(?:for|to get to|to go to|to be at|to make it to|to reach|to)"
_THERE = (r"(?: (?:if |so |because |and )?(?:(?:i|we) )?(?:(?:have|need|want|got|supposed) )?(?:to )?(?:be|get|arrive|make it)(?: there)?(?: on time)?"
          r"| (?:if |because )?(?:it|that|it's)(?: starts| is)?| (?:starting|which starts|that starts))?")
_REST = rf"(?: {_TO} {_X.format('p')})?(?:{_THERE} (?P<t>{_AT}))?(?:{_THERE})?"
_ASK_WHEN = re.compile(rf"(?:so )?(?:when|what time) (?:should|do|must|shall|would) {_I} (?:have to |need to |want to )?{_GO}{_REST}")
_TELL = re.compile(rf"(?:tell|let|remind|warn|notify|alert) me (?:know )?(?:when|what time) (?:{_SHOULD} {_GO}|to {_GO}|it's time to (?:go|{_GO})){_REST}")
_BE_AT = re.compile(rf"{_I}(?:'ve got| have| have got| need|'ve| must)? (?:to )?be (?:at|in) {_X.format('p')} (?P<t>{_AT})")
_LONG = re.compile(rf"how long (?:(?:will|does|would|is|'s) it (?:going to |gonna )?|it (?:will|would) )?(?:take )?(?:me |us )?to (?:get|drive|go) to {_X.format('p')}(?: from {_X.format('o')})?(?P<now> now| right now| at the moment| with (?:the |this )?traffic| by car)?|"
                   rf"how long(?:'s| is) the drive to {_X.format('p2')}(?: from {_X.format('o2')})?(?: now| right now)?|"
                   rf"(?:how's|how is|how bad is|what's|what is|check) the traffic(?: like)?(?: right now| now)?(?: (?:to|on the way to|going to) {_X.format('p3')})?(?: from {_X.format('o3')})?(?: right now| now| like| today)?")
_LEFT = re.compile(rf"(?:(?:i'm|we're|i am|we are) (?:leaving|heading out|heading off|setting off|on my way|on our way|off)(?: now)?|(?:i've|we've|i have) (?:just )?left(?: now| already)?)(?: (?:for|to) {_X.format('p')})?(?: now)?")
_ALERTS = r"(?:leav(?:e|ing)|departure|traffic) (?:alerts?|reminders?|warnings?|heads ?ups?|times?)"
_STOP = re.compile(rf"(?:stop|don't|do not|no need to|quit) (?:tell(?:ing)?|remind(?:ing)?|warn(?:ing)?|let(?:ting)?) me (?:know )?(?:when|what time) (?:to {_GO}|{_SHOULD} {_GO}|it's time to (?:go|{_GO}))(?: (?:for|to) {_X.format('p')})?(?: any ?more)?|"
                   rf"(?:cancel|stop|forget|delete|turn off) (?:the |my |all |that )*{_ALERTS}(?: (?:for|to) {_X.format('p2')})?")
_START = re.compile(rf"(?:start|resume|go back to) (?:telling|warning) me when to {_GO}(?: again)?|turn (?:the |my )?{_ALERTS} (?:back )?on(?: again)?|turn (?:back )?on (?:the |my )?{_ALERTS}")
_PLACES = re.compile(r"(?:what|which) (?:places|addresses) (?:do you (?:know|have(?: saved)?)|have (?:i|you) saved)|(?:list|show me|what are) (?:my |the )?saved (?:places|addresses)")
_FORGET = re.compile(rf"(?:forget|delete|remove) (?:where )?(?:my |the )?{_X.format('p')} (?:is|address|location)|(?:forget|delete|remove) where i live")
_SET_UP = re.compile(r"(?:set up|setup|connect|turn on|switch on|enable) (?:the |live |my )*(?:traffic|mapbox)(?: key)?")
_COPIED = r"(?:the )?(?:link|place|address|location|one|key|token|it|that|this)?(?: that)? ?i(?:'ve| have)?(?: just)? copied(?: it| that| the link| the key| the token)?"
_KEY = re.compile(rf"(?:ok |okay )?(?:use |save |take |my (?:mapbox|traffic) key is |here's )?(?:the |my )?(?:mapbox |traffic )?(?:{_COPIED})(?: (?:key|token))?|(?:use|save|take) (?:the )?(?:mapbox |traffic )?(?:key|token) (?:from|on) (?:my |the )?clipboard|(?:i've |i )?copied it")
_USUAL = r"home|house|school|work|(?:the )?office|(?:the )?gym|(?:the )?club"
_SAVE_COPIED = re.compile(rf"(?:save|use|set|remember|keep) (?:{_COPIED}|(?:the|this|that) (?:link|map|location)) (?:as|for) (?:my |the )?{_X.format('n')}|"
                          rf"(?:my |the )?{_X.format('n2')}(?: address)? is (?:at )?{_COPIED}|set (?:my |the )?{_X.format('n3')}(?: address)? to {_COPIED}")
_SAVE = re.compile(rf"i live (?:at|near|on) (?P<home>\w.{{2,80}})|(?:my )?(?P<n>{_USUAL})(?: address)? is (?:at|near) (?P<w>\w.{{2,80}})|"
                   rf"(?:my )(?P<n4>{_USUAL}) address is (?P<w4>\w.{{2,80}})|(?:set|change) (?:my )?(?P<n2>{_USUAL})(?: address)? to (?P<w2>\w.{{2,80}})")
_A_TIME = re.compile(rf"(?:{_CLOCK}|\w+ o'clock|{'|'.join(_ONES)}).*")
_NOT_A_PLACE = re.compile(r"(?:it|that|this|there|here|him|her|them|the|a|an|bed|sleep|me|you|now|today|tomorrow|(?:the )?(?:next|last) .*|level .*|rank .*|(?:the )?(?:bottom|end|top|point|moon|mars) .*|moon|mars)")
_COMMAND = re.compile(r"(?:open|play|pause|stop|start|turn|set|show|what|when|who|why|how|tell|send|message|remind|add|close|search|read|quiz|mute|skip|next|volume|can|could|do|did|is|are|will)\b")
_YES = re.compile(r"(?:yes|yeah|yep|yup|ye|sure|correct|right|exactly|that's (?:it|right|the one|correct)|that is (?:it|right)|it is)(?: (?:that's (?:it|right|the one)|it is|correct|right|please|save it))?")
_NO = re.compile(r"(?:no|nope|nah|wrong|not (?:that|that one|it|quite)|that's (?:not it|wrong|not right|not the one))\b(?P<w>.*)")
_NEVER_MIND = re.compile(r"(?:no )?(?:never ?mind|cancel|cancel that|forget it|leave it|stop|don't bother)")
_ALWAYS_EARLY = ("school", "work", "office")
_HOURS = "|".join([*list(_ONES)[1:13], "noon", "midday", "midnight", "half past", "quarter"])


def plainly(text: str) -> str:
    """tidy(), with "by six" read as "at 6"."""
    t = tidy(re.sub(rf"\b(?:by|before) (?=\d|(?:{_HOURS})\b)", "at ", text.replace("’", "'"), flags=re.I))
    return re.sub(r"\bi (?:have|'ve) got to\b", "i have to", t)


def _name(said: str | None) -> str:
    """ "my padel class tomorrow" -> "padel class"."""
    n = re.sub(rf"(?: {_DAY})+$", "", (said or "").strip())
    n = re.sub(r"^(?:(?:my|the|our|a) )+", "", n).strip()
    return "home" if n in ("house", "place", "home address", "house address") else n


class Leaving:
    def __init__(self, *, folder: Path | None = None, user: str = "sir", spare: int = 5, weather=None, headsup=lambda: None,
                 trips=lambda: None, copied=None, opener=None, now=datetime.now, drive=None, find=None):
        """headsup: gives the HeadsUp, whose calendar this goes by. trips: the Trips, which has the places being travelled to.
        copied: what is on the clipboard. opener: opens a web page. drive, find: stand-ins for the services."""
        self.file, self.key_file = (folder / ".jarvis_leaving.json", folder / ".jarvis_mapbox") if folder else (None, None)
        self.user, self.spare, self.weather, self.headsup, self.trips = user, timedelta(minutes=spare), weather, headsup, trips
        self.copied, self.opener, self.now = copied, opener, now
        self._drive, self._find = drive or look_up_drive, find or find_place
        self.places: dict[str, dict] = {}   # name -> {lat, lon, label}
        self.plans: dict[str, dict] = {}    # id -> {what, place, origin, arrive}, set by talking
        self.found: dict[str, dict] = {}    # id of a plan or key of an event -> its Drive, as last looked up
        self.told: dict[str, str] = {}      # "soon <id>", "now <id>" -> when
        self.auto = True                    # calendar events as well
        self.used = ["", 0]                 # requests to Mapbox on that day
        self.heard: str | None = None       # what the conversation keeps instead of the last request, if that had an address in it
        self._next: dict[str, datetime] = {}
        self._waiting: tuple | None = None  # (kind, when, ...), when the next words may be an answer
        self._lock = threading.RLock()
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else {}
            self.places = {str(k): {"lat": float(v["lat"]), "lon": float(v["lon"]), "label": str(v.get("label", ""))} for k, v in d.get("places", {}).items()}
            self.plans = {k: v for k, v in d.get("plans", {}).items() if datetime.fromisoformat(v["arrive"]) and v["place"] and v["what"]}
            self.found, self.told = dict(d.get("found", {})), dict(d.get("told", {}))
            self.auto, self.used = bool(d.get("auto", True)), list(d.get("used", ["", 0]))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"(when to leave: starting afresh, {self.file.name} couldn't be read: {e.__class__.__name__})")
            try:  # the user's own, so it is put aside, not written over
                self.file.replace(self.file.with_suffix(".unreadable"))
            except OSError:
                pass

    def _save(self):
        with self._lock:
            now = self.now()
            old = (now - timedelta(days=2)).isoformat()
            self.told = {k: at for k, at in self.told.items() if at > old}
            self.found = {k: d for k, d in self.found.items() if d["at"] > old}
            self.plans = {k: p for k, p in self.plans.items() if datetime.fromisoformat(p["arrive"]) > now - timedelta(hours=2)}
            if not self.file:
                return
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_suffix(".new")
                new.write_text(json.dumps({k: getattr(self, k) for k in ("places", "plans", "found", "told", "auto", "used")}, ensure_ascii=False), encoding="utf-8")
                new.replace(self.file)
            except OSError as e:
                print(f"(when to leave couldn't be saved: {e.__class__.__name__})")

    @property
    def key(self) -> str:
        try:
            return self.key_file.read_text(encoding="utf-8").strip() if self.key_file else ""
        except OSError:
            return ""

    def take_in(self, changes: dict):
        """Places saved or forgotten on the user's other computer (shared.py)."""
        with self._lock:
            for name, v in changes.items():
                if v:
                    self.places[name] = {"lat": float(v["lat"]), "lon": float(v["lon"]), "label": str(v.get("label", ""))}
                else:
                    self.places.pop(name, None)
            self._save()

    # ---------- working it out ----------
    def _town(self) -> dict | None:
        try:
            return self.weather.home() if self.weather else None
        except Exception:
            return None

    def _ask_drive(self, a: dict, b: dict, depart: datetime | None = None) -> Drive:
        key, today = self.key, f"{self.now():%Y-%m-%d}"
        if not key:
            raise TrafficError("I need a free Mapbox key to see the traffic. Say set up traffic, and I'll open the page.")
        with self._lock:
            if self.used[0] != today:
                self.used = [today, 0]
            if self.used[1] >= MOST_A_DAY:
                raise TrafficError("I've looked at the traffic as often as I may for one day.")
            self.used[1] += 1
            self._save()  # or a restart would start the count again
        return self._drive(key, a, b, self.now(), depart)

    def _for_arriving(self, a: dict, b: dict, arrive: datetime) -> Drive:
        """The drive that gets there at `arrive`, with when to leave for it."""
        now = self.now()
        d = self._ask_drive(a, b)
        leave = arrive - timedelta(minutes=d.minutes) - self.spare
        if leave - now > timedelta(minutes=30):  # then it is that time's traffic that counts, not this one's
            d = self._ask_drive(a, b, leave)
            leave = arrive - timedelta(minutes=d.minutes) - self.spare
        d.leave = leave.isoformat(timespec="seconds")
        return d

    def _how_long(self, d: Drive) -> str:
        """ "25 minutes with the traffic now, 8 more than usual"."""
        length = f"{d.minutes} minute{'' if d.minutes == 1 else 's'}"
        at, leave = datetime.fromisoformat(d.at), datetime.fromisoformat(d.leave) if d.leave else None
        if self.now() - at > FRESH:
            return f"{length} when I last managed to look, {say_when(at, self.now())}"
        if d.live:
            more = d.minutes - d.usual if d.usual else 0
            return f"{length} with the traffic now" + (f", {abs(more)} {'more' if more > 0 else 'less'} than usual" if abs(more) >= WORTH_SAYING else "")
        if leave and leave - at > timedelta(minutes=30):
            return f"about {length} with the usual traffic for that time"
        return f"about {length}, though I have no live traffic for those roads"

    # ---------- what is coming up ----------
    def _place_of(self, e: dict) -> str:
        """The saved place an event is at, or ""."""
        where, subject = (re.sub(r"[^\w' ]+", " ", str(e.get(k) or "").lower()).strip() for k in ("location", "subject"))
        for name in sorted(self.places, key=len, reverse=True):
            if name == "home":
                continue
            if re.search(rf"\b{re.escape(name)}\b", where) or subject == name or (name not in _ALWAYS_EARLY and re.match(rf"{re.escape(name)}\b", subject)):
                return name
        return ""

    def _events(self) -> list[dict]:
        h, now = self.headsup(), self.now()
        if not h or not h.settings.get("events") or not h.events_at or now - h.events_at > timedelta(hours=24):
            return []
        return [e for e in h.events if not e.get("all_day") and e["start"] > now]

    def coming(self) -> list[dict]:
        """{id, what, place, origin, arrive, event}, soonest first: what was asked for, and events at places he knows."""
        now, out = self.now(), []
        for id_, p in list(self.plans.items()):
            arrive = datetime.fromisoformat(p["arrive"])
            if arrive > now and f"now {id_}" not in self.told:
                out.append({"id": id_, **p, "arrive": arrive, "event": None})
        for e in self._events() if self.auto else []:
            id_, place = _event_key(e), self._place_of(e)
            if place and f"now {id_}" not in self.told and not any(p["place"] == place and abs(p["arrive"] - e["start"]) < timedelta(minutes=31) for p in out):
                out.append({"id": id_, "what": (e.get("subject") or place).strip(), "place": place, "origin": "home", "arrive": e["start"], "event": e})
        return sorted(out, key=lambda j: j["arrive"])

    def _look(self, j: dict):
        """Bring what is known of this drive up to date, if it is time to. Quiet when it fails: what was found before stands."""
        now = self.now()
        a, b = self.places.get(j["origin"]), self.places.get(j["place"])
        if not a or not b or now < self._next.get(j["id"], datetime.min) or j["arrive"] - now > AHEAD:
            return
        try:
            d = self._for_arriving(a, b, j["arrive"])
        except TrafficError as e:
            print(f"[leaving] {e}")
            self._next[j["id"]] = now + AGAIN
            return
        left = datetime.fromisoformat(d.leave) - now
        self._next[j["id"]] = now + (timedelta(hours=1) if left > timedelta(hours=2) else timedelta(minutes=20) if left > timedelta(hours=1)
                                     else timedelta(minutes=8) if left > timedelta(minutes=25) else timedelta(minutes=4))
        with self._lock:
            self.found[j["id"]] = asdict(d)
            self._save()

    def _tell(self, *keys: str):
        with self._lock:
            self.told.update(dict.fromkeys(keys, self.now().isoformat()))
            self._save()

    def _mine(self, j: dict, key: str, due: datetime) -> bool:
        """Whether this computer is the one to say it. A plan is only kept where it was set; an event is on both."""
        h = self.headsup()
        if not j["event"] or not h:
            return True
        if key in h.said:
            self._tell(key)
            return False
        return h.turn(key, due) == "now"

    def _done(self, j: dict, key: str):
        self._tell(key)
        h = self.headsup()
        if j["event"] and h:  # nor is "padel starts in 10 minutes" wanted on the way there
            h._mark([key] + [_event_key(j["event"])] * key.startswith("now"))

    def line(self) -> tuple[str, int] | None:
        """What to say now, and for how many seconds it is worth saying, or None. Slow when it asks Mapbox."""
        for j in self.coming():
            self._look(j)
            now, found = self.now(), self.found.get(j["id"])
            to = _called(j["what"])
            if not found:
                key = f"now {j['id']}"
                if not j["event"] and j["arrive"] - now <= GIVE_UP:
                    self._done(j, key)
                    why = "I can't get at the traffic" if self.key else "I have no Mapbox key"
                    return f"{why}, {self.user}, so I can't say when to leave for {to}. You wanted to be there {say_when(j['arrive'], now)}.", 1200
                continue
            d = Drive(**found)
            leave = datetime.fromisoformat(d.leave)
            if now >= leave:
                key = f"now {j['id']}"
                if not self._mine(j, key, leave):
                    continue
                self._done(j, key)
                late = round((now + timedelta(minutes=d.minutes) - j["arrive"]).total_seconds() / 60)
                tail = f" That makes you about {late} minutes late." if late >= 2 else ""
                return f"Time to leave for {to}, {self.user}. It's {self._how_long(d)}.{tail}", 900
            if leave - now <= GET_READY and f"soon {j['id']}" not in self.told:
                key = f"soon {j['id']}"
                if leave - now < timedelta(minutes=3) or not self._mine(j, key, leave - GET_READY):
                    continue
                self._done(j, key)
                minutes = round((leave - now).total_seconds() / 60)
                return f"Leave for {to} in about {minutes} minutes, {self.user}. It's {self._how_long(d)}.", 420
        return None

    def run(self, announce, every: float = 20):
        """Call announce(text, why=..., lasts=...) as each one comes up, for ever, on a thread of its own."""
        def loop():
            while True:
                try:
                    said = self.line()
                    if said:
                        announce(said[0], why="it is nearly time to leave", lasts=said[1])
                except Exception as e:
                    print(f"[leaving] {e.__class__.__name__}: {e}")
                time.sleep(every)
        threading.Thread(target=loop, name="leaving", daemon=True).start()

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about when to leave or a place to keep, else None. May take a few seconds."""
        self.heard = None
        t = plainly(text)
        waiting, self._waiting = self._waiting, None
        if waiting and time.time() - waiting[1] < ANSWERING:
            said = self._answer(waiting, text, t)
            if said:
                return said
        try:
            return self._saving(text, t) or self._asked(t)
        except TrafficError as e:
            return self._sorry(e)

    def _sorry(self, e: Exception) -> str:
        return f"{str(e).rstrip('.')}, {self.user}." if "." not in str(e).rstrip(".") else str(e)

    def _wait(self, kind: str, *what):
        self._waiting = (kind, time.time(), *what)

    def _answer(self, waiting: tuple, text: str, t: str) -> str | None:
        kind, _, *rest = waiting
        if _NEVER_MIND.fullmatch(t):
            return f"Very well, {self.user}."
        try:
            if kind == "key" and _KEY.fullmatch(t):
                return self._take_key()
            if kind == "time":
                m = re.fullmatch(rf"(?:(?:i (?:have|need|want) to be there|it starts|it's|it is|to be there|about|around|well) )*(?P<t>(?:{_DAY} )?(?:at )?{_CLOCK}(?: {_DAY})?)", re.sub(rf"\b({'|'.join(list(_ONES)[1:13])})\b", lambda w: str(_ONES[w[0]]), t))
                if m:
                    place, origin, what = rest
                    said = m["t"] if " at " in f" {m['t']}" else re.sub(rf"^((?:{_DAY} )?)", r"\1at ", m["t"])
                    return self._plan(what, place, origin, self._when(said, place))
            if kind == "place":
                name, then = rest
                point = self._pointed_at(text, t)
                if point:
                    return self._keep(name, point, then)
                words = re.sub(r"^(?:(?:it's|its|it is|that's|at|in|near|on|the address is|um|uh) )+", "", t)
                if not _COMMAND.match(t) and len(words) > 2 and len(t.split()) <= 12:
                    return self._check(name, words, then)
            if kind == "right?":
                name, point, then = rest
                if _YES.fullmatch(t):
                    return self._keep(name, point, then)
                no = _NO.fullmatch(t)
                if no:
                    better = re.sub(r"^ (?:(?:it's|it is|i meant|i mean|try|at|in|near) )+", "", no["w"]).strip()
                    if len(better) > 3:
                        return self._check(name, better, then)
                    self._wait("place", name, then)
                    return (f"Then say it another way, with the area, {self.user}. Or find it in Google Maps, copy the link and tell me you've copied it.")
        except TrafficError as e:
            return self._sorry(e)
        return None

    # places
    def _pointed_at(self, text: str, t: str) -> dict | None:
        """The point in a link that was typed, or in the one on the clipboard if that is what they mean."""
        point = read_link(text)
        if point or not re.search(r"\bcopied\b|\bclipboard\b", t):
            return point
        point = read_link((self.copied() if self.copied else "") or "")
        if not point:
            raise TrafficError("There's no Google Maps link on your clipboard that I can read a place from.")
        return point

    def _saving(self, text: str, t: str) -> str | None:
        """ "I live at ...", "save the link I copied as padel", and the key."""
        if _SET_UP.fullmatch(t):
            if self.opener:
                self.opener(SIGN_UP)
            self._wait("key")
            return (f"I've opened Mapbox, {self.user}. Sign up and choose Start without a credit card, so it can never charge you. "
                    "Then copy the token, the long one starting with p k, and tell me you've copied it.")
        if re.search(r"\b(?:mapbox|traffic) (?:key|token)\b", t) and _KEY.fullmatch(t):
            return self._take_key()
        typed = _LINK.search(text) or re.search(rf"{_NUM}\s*,\s*{_NUM}", text)
        if typed:
            around = tidy(f"{text[:typed.start()]} here {text[typed.end():]}")
            m = re.fullmatch(rf"(?:my |the )?{_X.format('n')}(?: address| location)?(?: is)?(?: at)? here|(?:save|set|use|remember) here (?:as|for) (?:my |the )?{_X.format('n2')}|set (?:my |the )?{_X.format('n3')} to here", around)
            point = read_link(typed[0]) if m else None
            return self._keep(_name(m["n"] or m["n2"] or m["n3"]), point) if point else None
        m = _SAVE_COPIED.fullmatch(t)
        name = _name(m["n"] or m["n2"] or m["n3"]) if m else ""
        if name and not _NOT_A_PLACE.fullmatch(name):
            point = read_link((self.copied() if self.copied else "") or "")
            return self._keep(name, point) if point else None  # they may have copied something else, for someone else
        m = _SAVE.fullmatch(t)
        if m:
            words = m["home"] or m["w"] or m["w4"] or m["w2"]
            if not _A_TIME.fullmatch(words) and not _NOT_A_PLACE.fullmatch(words):
                return self._check(_name(m["n"] or m["n4"] or m["n2"] or "home"), words)
        if _PLACES.fullmatch(t):
            return f"I know where {_list([_called(n) for n in sorted(self.places)])} {'is' if len(self.places) == 1 else 'are'}, {self.user}." if self.places else f"None yet, {self.user}."
        m = _FORGET.fullmatch(t)
        name = _name(m["p"]) if m and m["p"] else "home" if m else ""
        if name in self.places:
            with self._lock:
                del self.places[name]
                self.plans = {k: p for k, p in self.plans.items() if name not in (p["place"], p["origin"])}
                self._save()
            return f"I've forgotten where {_called(name)} is, {self.user}."
        return None

    def _check(self, name: str, words: str, then: str = "") -> str:
        """Look `words` up on the map, and ask before keeping it."""
        self.heard = f"(told you where {name} is)"
        point = self._find(words, self._town())
        if not point:
            self._wait("place", name, then)
            return f"I can't find that on the map, {self.user}. Say it another way, or copy its Google Maps link and tell me you've copied it."
        self._wait("right?", name, point, then)
        return f"For {_called(name)}, I found {unkept(point['label'])}. Is that right?"

    def _keep(self, name: str, point: dict, then: str = "") -> str:
        self.heard = f"(told you where {name} is)"
        with self._lock:
            self.places[name] = point
            self._next.clear()
            self._save()
        done = f"I know where {_called(name)} is now, {self.user}."
        more = self._asked(then) if then else None
        return f"{done} {more}" if more else done

    def _take_key(self) -> str:
        found = re.search(r"\bpk\.[\w-]{20,}\.[\w-]{10,}", (self.copied() if self.copied else "") or "")
        if not found:
            self._wait("key")
            return f"There's no Mapbox token on your clipboard, {self.user}. It starts with p k and a dot. Copy it and tell me again."
        old = self.key
        if not self.key_file:
            return f"I have nowhere to keep it, {self.user}."
        self._write_key(found[0])
        town = self._town()  # tried between two points in town, which say nothing about the user
        if not town:
            return f"I have the key, {self.user}. I couldn't try it just now."
        try:
            d = self._ask_drive({"lat": town["lat"], "lon": town["lon"]}, {"lat": town["lat"] + .04, "lon": town["lon"] - .04})
        except TrafficError as e:
            if "accept" in str(e):
                self._write_key(old)
                self._wait("key")
                return f"Mapbox didn't accept that one, {self.user}. Copy the token again and tell me."
            return f"I have the key, but couldn't try it: {str(e)[0].lower() if not str(e).startswith(('I ', 'Mapbox')) else str(e)[0]}{str(e)[1:]}"
        seen = f"and I can see live traffic in {town.get('name') or 'town'}" if d.live else \
            f"but it shows no live traffic in {town.get('name') or 'town'}, so I'd be going by estimates"
        return f"The key works, {seen}, {self.user}." + ("" if "home" in self.places else " Now tell me where home is.") + self._then_home()

    def _then_home(self) -> str:
        if "home" not in self.places:
            self._wait("place", "home", "")
        return ""

    def _write_key(self, key: str):
        try:
            if not key:
                return self.key_file.unlink(missing_ok=True)
            self.key_file.parent.mkdir(parents=True, exist_ok=True)
            self.key_file.write_text(key, encoding="utf-8")
            os.chmod(self.key_file, 0o600)
        except OSError:
            raise TrafficError("I couldn't save the key.") from None

    # when to leave
    def _when(self, said: str, place: str) -> datetime | None:
        """The time meant. School at 8 is in the morning, whatever the time is now."""
        hour, _, exact = read_clock(re.search(_CLOCK, said.split("at ", 1)[-1])[0])
        return when(said, self.now(), waking=place in _ALWAYS_EARLY and not exact and 5 <= hour <= 10)

    def _event_called(self, name: str) -> dict | None:
        words = name.split()
        return next((e for e in sorted(self._events(), key=lambda e: e["start"])
                     if words and all(re.search(rf"\b{re.escape(w)}", str(e.get("subject") or "").lower()) for w in words)), None)

    def _asked(self, t: str) -> str | None:
        m = _STOP.fullmatch(t)
        if m:
            return self._stop(_name(m["p"] or m["p2"]))
        if _START.fullmatch(t):
            self.auto = True
            self._save()
            return f"I'll tell you when to leave for what's in your calendar, {self.user}."
        m = _LEFT.fullmatch(t)
        if m:
            return self._off(_name(m["p"]))
        m = _LONG.fullmatch(t)
        if m:
            return self._long(t, _name(m["p"] or m["p2"] or m["p3"]), _name(m["o"] or m["o2"] or m["o3"]) or "home", bool(m["now"]))
        m = _TELL.fullmatch(t) or _ASK_WHEN.fullmatch(t)
        sure = bool(m)
        m = m or _BE_AT.fullmatch(t)
        if not m:
            return None
        g = m.groupdict()
        name = _name(g["p"])
        if not name:
            return self._next_one(g["t"]) if sure else None
        if _NOT_A_PLACE.fullmatch(name) or self._a_trip(name):
            return None
        event = self._event_called(name) if name not in self.places or not g["t"] else None
        place = (self._place_of(event) if event else "") or (name if event or name in self.places else name.rpartition(" at ")[2])  # "dinner at Omar's"
        if not sure and place not in self.places:
            return None  # "I have to be in class at 8"
        need = self._needs(place, "home", t)
        if need:
            return need
        arrive = self._when(g["t"], place) if g["t"] else event["start"] if event else None
        if g["t"] and not arrive:
            return None
        if not arrive:
            self._wait("time", place, "home", name)
            return f"What time do you need to be there, {self.user}?"
        return self._plan((event or {}).get("subject") or name, place, "home", arrive, event if self.auto else None)

    def _a_trip(self, name: str) -> bool:
        trips = self.trips()
        return bool(trips and name not in self.places and any(name == str(t["place"]).lower() for t in trips.current()))

    def _needs(self, place: str, origin: str, t: str) -> str | None:
        """What to ask for before the drive can be worked out."""
        if not self.key:
            raise TrafficError("I need a free Mapbox key to see the traffic. Say set up traffic, and I'll open the page.")
        for name in (origin, place):
            if name in self.places:
                continue
            if name in ("home", *_ALWAYS_EARLY):
                self._wait("place", name, t)
                return f"Where is {_called(name)}, {self.user}? Say the place, or copy its Google Maps link and tell me you've copied it."
            event = self._event_called(name)
            where = str((event or {}).get("location") or "").strip()
            if event and (not where or re.search(r"https?:|teams|zoom", where, re.I)):
                self._wait("place", name, t)
                return f"Where is {name}, {self.user}?"
            return self._check(name, where or name, t)
        return None

    def _plan(self, what: str, place: str, origin: str, arrive: datetime | None, event: dict | None = None) -> str | None:
        now = self.now()
        if not arrive or arrive <= now:
            return f"That time has passed, {self.user}."
        try:
            d = self._for_arriving(self.places[origin], self.places[place], arrive)
        except TrafficError as e:
            d, trouble = None, self._sorry(e)
        id_ = _event_key(event) if event else f"{int(time.time() * 1000):x}"
        with self._lock:
            if not event:
                same = [k for k, p in self.plans.items() if p["place"] == place and p["arrive"][:10] == arrive.isoformat()[:10]]
                for k in same:  # another time for it
                    del self.plans[k]
                self.plans[id_] = {"what": what, "place": place, "origin": origin, "arrive": arrive.isoformat()}
            self.told = {k: v for k, v in self.told.items() if not k.endswith(id_)}
            if d:
                self.found[id_] = asdict(d)
            self._next.pop(id_, None)
            self._save()
        to = _called(what)
        if not d:
            return f"{trouble} I'll keep trying, and tell you when to leave for {to}."
        leave = datetime.fromisoformat(d.leave)
        if leave <= now + timedelta(minutes=1):
            self._tell(f"now {id_}", f"soon {id_}")
            late = round((now + timedelta(minutes=d.minutes) - arrive).total_seconds() / 60)
            return f"Now, {self.user}. It's {self._how_long(d)}" + (f", so you'd be about {late} minutes late." if late >= 2 else ".")
        if leave - now <= GET_READY:
            self._tell(f"soon {id_}")
        return f"Leave {_called(origin)} {say_when(leave, now)} to be at {to} {say_when(arrive, now)}, {self.user}. It's {self._how_long(d)}. I'll keep an eye on it and tell you when to go."

    def _long(self, t: str, place: str, origin: str, now_said: bool) -> str | None:
        if not place:
            return f"The traffic to where, {self.user}?" if self.places else None
        if _NOT_A_PLACE.fullmatch(place):
            return None
        if place == "home" and origin == "home":
            origin = ""
        if place not in self.places and not (now_said or "traffic" in t or "drive" in t):
            return None  # "how long does it take to get to the moon?"
        if not origin:
            return f"From where, {self.user}? I only know where home is, not where you are."
        need = self._needs(place, origin, t)
        if need:
            return need
        d = self._ask_drive(self.places[origin], self.places[place])
        return f"From {_called(origin)} to {_called(place)} is {self._how_long(d)}, {self.user}."

    def _next_one(self, clock: str | None) -> str | None:
        coming = self.coming()
        if clock or not coming:
            return f"For where, {self.user}? Say, tell me when to leave for padel at 6."
        j = coming[0]
        if j["origin"] not in self.places:
            return self._needs(j["place"], j["origin"], "when should i leave")
        self._ready(j)
        found = self.found.get(j["id"])
        if not found:
            return f"You're due at {_called(j['what'])} {say_when(j['arrive'], self.now())}, {self.user}. I'll look at the traffic nearer the time."
        d = Drive(**found)
        return f"Leave {_called(j['origin'])} {say_when(max(datetime.fromisoformat(d.leave), self.now()), self.now())} for {_called(j['what'])}, {self.user}. It's {self._how_long(d)}."

    def _ready(self, j: dict):
        self._needs(j["place"], j["origin"], "")
        d = self._for_arriving(self.places[j["origin"]], self.places[j["place"]], j["arrive"])
        with self._lock:
            self.found[j["id"]] = asdict(d)
            self._save()

    def _off(self, name: str) -> str | None:
        """ "I'm leaving now": then he needn't say it."""
        now = self.now()
        for j in self.coming():
            found = self.found.get(j["id"])
            if found and datetime.fromisoformat(found["leave"]) - now < timedelta(minutes=45) and (not name or name in (j["place"], j["what"].lower())):
                self._done(j, f"now {j['id']}")
                d = Drive(**found)
                return f"Safe journey, {self.user}. You should be there {say_when(now + timedelta(minutes=d.minutes), now)}."
        return None

    def _stop(self, name: str) -> str:
        coming = [j for j in self.coming() if not name or name in j["what"].lower() or name == j["place"]]
        if name:
            if not coming:
                return f"I wasn't going to, {self.user}."
            for j in coming:
                self._drop(j)
            return f"I won't tell you when to leave for {_called(coming[0]['what'])}, {self.user}."
        for j in coming:
            if not j["event"]:
                self._drop(j)
        self.auto = False
        self._save()
        return f"No more telling you when to leave, {self.user}, unless you ask."

    def _drop(self, j: dict):
        with self._lock:
            self.plans.pop(j["id"], None)
        if j["event"]:
            self._tell(f"now {j['id']}", f"soon {j['id']}")
            h = self.headsup()
            if h:  # nor on the other computer
                h._mark([f"now {j['id']}", f"soon {j['id']}"])
        self._save()

    # ---------- for the model ----------
    def act(self, target: str, to: str, text: str) -> str:
        """The `leave` action. target: plan, drive or cancel. to: the place. text: when to be there."""
        self.heard = None
        name, what = _name(tidy(to)), (target or "plan").strip().lower()
        try:
            if what == "cancel":
                return self._stop(name)
            if not name:
                return self._next_one(None) or ""
            if what == "drive":
                return self._long("drive", name, "home", True) or f"I don't know where that is, {self.user}."
            event = self._event_called(name)
            place = (self._place_of(event) if event else "") or name
            arrive = datetime.fromisoformat(text.strip()).replace(tzinfo=None) if text.strip() else event["start"] if event else None
            clock = f" at {arrive:%H:%M}" if arrive else ""
            day = "" if not arrive or arrive.date() == self.now().date() else " tomorrow" if (arrive.date() - self.now().date()).days == 1 else f" {arrive:%A}".lower()
            need = self._needs(place, "home", f"tell me when to leave for {name}{day}{clock}")
            if need:
                return need
            if not arrive:
                self._wait("time", place, "home", name)
                return f"What time do you need to be there, {self.user}?"
            return self._plan((event or {}).get("subject") or name, place, "home", arrive) or ""
        except TrafficError as e:
            return self._sorry(e)


def _called(name: str) -> str:
    """How he says it: "Padel with Omar" stays, "office" -> "the office"."""
    return f"the {name}" if name in ("office", "gym", "club", "airport", "dentist", "doctor", "mall") else name


def make_leaving(cfg, *, weather=None, headsup=lambda: None, trips=lambda: None, copied=None, opener=None) -> Leaving | None:
    """From config.yaml's `leaving:` section; on when it's missing, None when switched off."""
    c = cfg.raw.get("leaving") or {}
    if not c.get("enabled", True):
        return None
    return Leaving(folder=cfg.path(cfg.codex.get("workspace", "./workspace")), user=cfg.raw.get("user_name", "sir"),
                   spare=int(c.get("spare_minutes", 5)), weather=weather, headsup=headsup, trips=trips, copied=copied, opener=opener)
