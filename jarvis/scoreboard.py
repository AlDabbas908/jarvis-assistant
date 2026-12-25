"""The one place that knows how to read ESPN's public football scoreboard. It can change without notice.

Ask for a whole day's fixtures, never a name. Keep the day we found a fixture on, even past midnight.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import unicodedata
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone

BOARD = "https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard?dates="
LIMIT = 6 * 1024 * 1024


@dataclass(frozen=True)
class Team:
    name: str
    short: str
    abbreviation: str
    colour: str
    score: int | None


@dataclass(frozen=True)
class Play:
    kind: str
    side: int | None  # 0 home, 1 away
    minute: str
    player: str
    own: bool
    penalty: bool
    key: str


@dataclass(frozen=True)
class Match:
    key: str
    day: date
    start: float | None
    phase: str
    minute: str
    teams: tuple[Team, Team]
    plays: tuple[Play, ...]

    @property
    def score(self):
        return [t.score for t in self.teams]

    @property
    def local_day(self):
        return datetime.fromtimestamp(self.start).date() if self.start else self.day

    @property
    def missing_score(self):
        return self.phase in ("live", "half", "unknown", "final") and None in self.score


def _key(*parts) -> str:
    """Opaque references for resuming a match. No names in the file."""
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:24]


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value) -> list:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _name(value) -> str:
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return ""
    words = unicodedata.normalize("NFC", str(value)[:256])
    return " ".join("".join(c if c.isalnum() or c in ".-'’& " else " " for c in words).split())[:72].strip()


def _minute(value) -> str:
    m = re.fullmatch(r"\s*(\d{1,3})['’′]?(?:\s*\+\s*(\d{1,2})['’′]?)?\s*", str(value))
    return "+".join(filter(None, m.groups())) + "′" if m else ""


def _start(value) -> float | None:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if 1970 < dt.year < 9999:
            return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OSError, OverflowError):
        pass


def _team(row: dict, fallback: str) -> Team:
    team = _dict(row.get("team"))
    name, short, code = (_name(team.get(k)) for k in ("displayName", "shortDisplayName", "abbreviation"))
    colour, score = str(team.get("color", "")).lstrip("#"), str(row.get("score"))
    return Team(name or short or fallback or code, short or name or fallback or code, code,
                colour if re.fullmatch("[0-9a-fA-F]{6}", colour) else "", int(score) if re.fullmatch("[0-9]{1,2}", score) else None)


def _plays(rows, ids):
    for row in _rows(rows):
        what = _name(_dict(row.get("type")).get("text")).lower()
        own = row.get("ownGoal") is True or "own goal" in what
        if "red card" in what or "second yellow" in what:
            kind = "red"
        elif row.get("scoringPlay") is True or own or what in ("goal", "penalty goal", "penalty kick goal"):
            kind = "goal"
        else:
            continue
        team = _name(_dict(row.get("team")).get("id"))
        side = ids.index(team) if team and team in ids else None
        minute = _minute(_dict(row.get("clock")).get("displayValue"))
        player = next((s for a in _rows(row.get("athletesInvolved")) if (s := _name(a.get("displayName")))), "")
        identity = _name(row.get("id")) or (side, minute, player)
        yield Play(kind, side, minute, player, own, row.get("penaltyKick") is True or "penalty" in what, _key(kind, identity))


def _phase(status, minute):
    kind = _dict(status.get("type"))
    name = str(kind.get("name", "")).upper().removeprefix("STATUS_").replace("_", "")
    if name in ("POSTPONED", "CANCELED", "CANCELLED", "ABANDONED"):
        return "off"
    if kind.get("completed") is True or kind.get("state") == "post" or name.startswith(("FULLTIME", "FINAL")) or name == "AFTEREXTRATIME":
        return "final"
    if name in ("HALFTIME", "BREAK", "ENDOFFIRSTHALF"):
        return "half"
    if name in ("DELAYED", "SUSPENDED", "INTERRUPTED"):
        return "delay"
    if name in ("SCHEDULED", "PREGAME") or kind.get("state") == "pre":
        return "before"
    if kind.get("state") == "in" or minute or name in ("INPROGRESS", "FIRSTHALF", "SECONDHALF", "EXTRATIME", "PENALTIES"):
        return "live"
    return "unknown"


def read(data, day: date) -> list[Match]:
    events = _dict(data).get("events")
    if not isinstance(events, list):
        raise ValueError("no scoreboard")
    found = {}
    for event in _rows(events):
        comp = next(iter(_rows(event.get("competitions"))), {})
        sides = _rows(comp.get("competitors"))[:2]
        sides += [{}] * (2 - len(sides))
        if sides[0].get("homeAway") == "away" or sides[1].get("homeAway") == "home":
            sides.reverse()
        name = _name(str(event.get("name") or "").replace(" @ ", " at "))
        names = re.split(r" (?:vs?\.?|at) ", name, maxsplit=1, flags=re.I)
        if " at " in name.lower():
            names.reverse()
        if len(names) != 2:
            names = ["", ""]
        home, away = (_team(row, name) for row, name in zip(sides, names))
        if not (home.name and away.name):
            continue
        start = _start(event.get("date") or comp.get("date"))
        ids = [_name(_dict(row.get("team")).get("id")) for row in sides]
        key = _key(_name(event.get("id")) or _name(comp.get("id")) or (ids[0] or home.name, ids[1] or away.name, start))
        status = _dict(event.get("status")) or _dict(comp.get("status"))
        minute = _minute(status.get("displayClock"))
        plays = tuple(dict.fromkeys(_plays(comp.get("details"), ids)))
        found[key] = Match(key, day, start, _phase(status, minute), minute, (home, away), plays)
    if events and not found:
        raise ValueError("no readable fixtures")
    return list(found.values())


def _fetch(day: date):
    request = urllib.request.Request(BOARD + day.strftime("%Y%m%d"), headers={"User-Agent": "jarvis-voice", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("scoreboard too big")
    return json.loads(raw)


class Scoreboard:
    """A spoken question and the next check can share one look, even if they come together."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self._lock = threading.Lock()
        self._days = {}

    def __call__(self, day: date) -> list[Match] | None:
        with self._lock:
            now = self.clock()
            self._days = {d: entry for d, entry in self._days.items() if 0 <= now - entry[0] < 20}
            if day not in self._days:
                try:
                    matches = read(_fetch(day), day)
                except Exception:  # a refusal, a timeout or a different shape of reply
                    matches = None
                self._days[day] = now, matches
            return self._days[day][1]
