"""One sentence about the day's weather, worked out from the same hours the curve on the HUD is drawn from.

No model call. Every time and figure in the sentence can be read off the curve (weather.parse_forecast has the hours)."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

LIKELY, POSSIBLE, DRY = 50, 40, 20  # percent chance of rain
MORNING, NIGHT = 6, 22              # the hours people are out and about
LONG = 5                            # hours of likely rain before it's "from 10 to 3" and not "around 1"
WET = {"rain": "Rain", "storm": "Thunderstorms", "snow": "Snow"}
NOW = {"rain": "Raining", "storm": "Stormy", "snow": "Snowing"}


def local_now(w: dict) -> datetime:
    """The time where that weather is."""
    offset = w.get("offset")
    return datetime.now() if offset is None else datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=offset)


def _clock(hour: int, aloud: bool) -> str:
    if hour in (0, 24):
        return "midnight"
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}" if aloud else f"{hour:02d}:00"


def _decimal(clock: str | None, otherwise: float) -> float:
    return int(clock[:2]) + int(clock[3:5]) / 60 if clock else otherwise


def advise(w: dict, day: dict, now: datetime | None = None) -> dict | None:
    """What to know about that day, from now on if it is today. None if there are no hours to go by, or it is over.

    line and detail are for the screen, said is the line for his voice. rain and rain_at are the chance it speaks of
    and its hour (None when it says nothing about rain), high is the warmest still to come while people are about,
    clothes is coat, jacket, later (warm now, cold by the evening) or none, and tells_high says whether line gives high."""
    if not day.get("hours"):
        return None
    now = now or local_now(w)
    today = day["date"] == now.date().isoformat()
    if day["date"] < now.date().isoformat():
        return None
    at = now.hour + now.minute / 60 if today else -1.0
    ahead = [h for h in day["hours"] if h["temp"] is not None and h["hour"] > at]
    if not ahead:
        return None
    out = [h for h in ahead if MORNING <= h["hour"] <= NIGHT] or ahead
    known = [h for h in ahead if h["rain"] is not None]

    top = max(out, key=lambda h: h["temp"])
    low = min(ahead, key=lambda h: h["temp"])
    dusk = min((h for h in out if h["hour"] >= 18), key=lambda h: h["temp"], default=top)
    warm, cool = (_celsius(h["temp"], w) for h in (top, dusk))
    clothes = "coat" if warm <= 10 else "jacket" if warm <= 19 else "later" if cool <= 14 else "none"

    icon = w.get("icon") if today else None
    raining = icon in WET
    by_day = [h for h in known if h in out]
    peak = _peak(by_day)
    overnight = _peak([h for h in known if h["hour"] < MORNING])
    wet = bool(peak and peak["rain"] >= POSSIBLE)
    night_only = not wet and bool(overnight and overnight["rain"] >= POSSIBLE)
    late = _peak([h for h in known if h["hour"] > NIGHT])
    if not wet and not night_only and late and late["rain"] >= POSSIBLE:
        peak, wet = late, True
    spoken_of = peak if wet else overnight if night_only else None
    dry_by = _dry_by(known, spoken_of["hour"] if spoken_of else -1)
    kind = _kind(ahead, spoken_of) if spoken_of else ""

    def write(aloud: bool) -> tuple[str, bool]:
        def t(hour):
            return _clock(hour, aloud)

        def deg(h):
            return f"{round(h['temp'])}{' degrees' if aloud else '°'}"

        if wet or raining or night_only:
            if raining:
                clears = _dry_by(known, -1)
                line = f"{NOW[icon]} now" + (f", dry by about {t(clears['hour'])}" if clears else ", with more to come" if wet else "")
            elif night_only:
                line = f"{kind} overnight" + (f", dry by {t(dry_by['hour'])}" if dry_by else "")
            else:
                word = "likely" if peak["rain"] >= LIKELY else "possible"
                run = _run(known, peak)
                line = f"{kind} {word} " + (f"from {t(run[0])} to {t(run[1])}" if run[1] - run[0] >= LONG else f"around {t(peak['hour'])}")
            if night_only and not raining:
                take = {"coat": "Wear a proper coat", "jacket": "Take a jacket", "later": "Take a jacket for later", "none": "No jacket needed"}[clothes]
            elif "snow" in (icon if raining else "", kind.lower()):
                take = "Wrap up warm"
            else:
                take = {"coat": "Take a warm coat and an umbrella", "none": "Take an umbrella"}.get(clothes, "Take a rain jacket")
            return f"{line}. {take}.", False
        chance = peak["rain"] if peak else None
        lead = "" if chance is None else "Dry, " if max(h["rain"] for h in known) < DRY else "Probably dry, "
        rising = not today or w.get("temp") is None or top["temp"] > w["temp"] + 0.5
        if clothes == "later":
            line, take = f"{lead}up to {deg(top)} but {deg(dusk)} by {t(dusk['hour'])}" if rising else f"{lead}{deg(dusk)} by {t(dusk['hour'])}", "Take a jacket for later"
        elif not rising:
            line = f"{lead}down to {deg(low)} by {t(low['hour'])}"
            take = {"coat": "Wear a proper coat", "jacket": "Take a jacket", "none": "No jacket needed"}[clothes]
        elif clothes == "coat":
            line, take = f"{lead}{deg(top)} at the most", "Wear a proper coat"
        else:
            line = f"{lead}up to {deg(top)} around {t(top['hour'])}"
            take = "Drink plenty of water" if warm >= 33 else "Take a jacket" if clothes == "jacket" else "No jacket needed"
        return f"{line[0].upper()}{line[1:]}. {take}.", True

    line, tells_high = write(False)
    detail = []
    first_wet = next((h["hour"] - 1 for h in known if h["rain"] >= DRY), 25)  # a chance is for the hour before
    if not raining:
        sun = _sun_until(ahead, day, at)
        if sun and sun[0] <= first_wet:
            detail.append("sun until it sets" if sun[1] else f"sun until about {_clock(sun[0], False)}")
        elif wet and first_wet - max(at, MORNING) >= 2:
            detail.append(f"dry until about {_clock(first_wet, False)}")
        if wet and dry_by and dry_by["hour"] < 24:
            detail.append(f"dry again by {_clock(dry_by['hour'], False)}")
    figure = f"{round(low['temp'])}°"
    if not wet and figure not in line and top["temp"] - low["temp"] >= 3:
        detail.append(f"{f'down to {figure} by' if low['hour'] > top['hour'] else f'{figure} at'} {_clock(low['hour'], False)}")
    detail = ", ".join(detail)
    return {"line": line, "said": write(True)[0], "detail": detail[:1].upper() + detail[1:], "clothes": clothes,
            "high": top["temp"], "tells_high": tells_high, "rain": spoken_of["rain"] if spoken_of else None,
            "rain_at": spoken_of["hour"] if spoken_of else None}


def rain_time(hour: int) -> str:
    """An hour as he says it."""
    return _clock(hour, True)


def _celsius(temp: float, w: dict) -> float:
    return (temp - 32) / 1.8 if "F" in str(w.get("units", "")) else temp


def _peak(hours: list[dict]) -> dict | None:
    """The hour rain is likeliest; the middle one when several in a row are alike."""
    if not hours:
        return None
    most = max(h["rain"] for h in hours)
    first = next(i for i, h in enumerate(hours) if h["rain"] == most)
    last = first
    while last + 1 < len(hours) and hours[last + 1]["rain"] == most:
        last += 1
    return hours[(first + last) // 2]


def _run(known: list[dict], peak: dict) -> tuple[int, int]:
    """From when to when it stays as likely as the word used for it."""
    least = LIKELY if peak["rain"] >= LIKELY else POSSIBLE
    first = last = known.index(peak)
    while first and known[first - 1]["rain"] >= least:
        first -= 1
    while last + 1 < len(known) and known[last + 1]["rain"] >= least:
        last += 1
    return known[first]["hour"], known[last]["hour"]


def _dry_by(known: list[dict], after: int) -> dict | None:
    """The first hour after that from which rain stays unlikely until midnight."""
    found = None
    for h in reversed(known):
        if h["rain"] >= DRY or h["hour"] <= after:
            break
        found = h
    return found


def _kind(ahead: list[dict], peak: dict) -> str:
    near = [h["icon"] for h in ahead if abs(h["hour"] - peak["hour"]) <= 1]
    return WET[next((k for k in ("storm", "snow") if k in near), "rain")]


def _sun_until(ahead: list[dict], day: dict, at: float) -> tuple[int, bool] | None:
    """The hour a clear sky lasts to and whether that is sunset. None if it isn't clear for two hours from here (or from sunrise)."""
    rise, sets = _decimal(day.get("sunrise"), 6), _decimal(day.get("sunset"), 18)
    start, until = max(at, rise), None
    for h in ahead:
        if h["hour"] < start:
            continue
        if h["hour"] > sets:
            return (math.ceil(sets), True) if until and sets - start >= 2 else None
        if h["icon"] != "clear":
            break
        until = h["hour"]
    return (until, False) if until and until - start >= 2 else None
