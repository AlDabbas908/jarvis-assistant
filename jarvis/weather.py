"""Current weather and a short forecast from Open-Meteo (free, no API key)."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

from .weather_advice import advise

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
IP_LOCATE_URLS = ("https://ipinfo.io/json", "https://ipapi.co/json/")

# WMO weather codes -> (short description, icon key used by the HUD)
WMO = {
    0: ("Clear sky", "clear"), 1: ("Mostly clear", "clear"), 2: ("Partly cloudy", "partly"),
    3: ("Overcast", "cloud"), 45: ("Fog", "fog"), 48: ("Freezing fog", "fog"),
    51: ("Light drizzle", "rain"), 53: ("Drizzle", "rain"), 55: ("Heavy drizzle", "rain"),
    56: ("Freezing drizzle", "rain"), 57: ("Freezing drizzle", "rain"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"), 67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"), 77: ("Snow grains", "snow"),
    80: ("Rain showers", "rain"), 81: ("Rain showers", "rain"), 82: ("Violent showers", "rain"),
    85: ("Snow showers", "snow"), 86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "storm"), 96: ("Thunderstorm with hail", "storm"), 99: ("Thunderstorm with hail", "storm"),
}


# Places people ask about that aren't towns, so a search by name finds nothing or somewhere else (there is a Petra in Mallorca).
SIGHTS = {
    "petra": ("Petra", "Jordan", "JO", 30.3285, 35.4444), "wadi rum": ("Wadi Rum", "Jordan", "JO", 29.5764, 35.4201),
    "dead sea": ("the Dead Sea", "Jordan", "JO", 31.7190, 35.5890),
}


def describe(code) -> tuple[str, str]:
    return WMO.get(int(code or 0), ("Unknown", "cloud"))


def _get_json(url: str, params: dict | None = None, timeout: float = 8) -> dict:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "jarvis-voice"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _best(hits: list[dict], city: str, near: str) -> dict:
    """The first is the best known. A town of that very name in the user's own country beats it unless it's a big city."""
    first = hits[0]
    if near and (first.get("population") or 0) < 500_000:
        return next((h for h in hits if h.get("country_code") == near and h.get("name", "").lower() == city.lower()), first)
    return first


def locate(city: str = "", near: str = "") -> dict:
    """Find coordinates for a city name ("Paris", "Petra, Jordan"), or guess the location from the internet
    connection. near: the code of the user's own country ("JO"), to choose between places of the same name."""
    if city:
        name, _, country = (x.strip() for x in city.partition(","))
        sight = SIGHTS.get(re.sub(r"^the ", "", name.lower()))
        if sight and country.lower() in ("", sight[1].lower()):
            return dict(zip(("name", "country", "code", "lat", "lon"), sight))
        hits = _get_json(GEOCODE_URL, {"name": name, "count": 10, "format": "json"}).get("results") or []
        if country:
            hits = [h for h in hits if country.lower() in (h.get("country", "").lower(), h.get("country_code", "").lower(), h.get("admin1", "").lower())]
        if not hits:
            raise ValueError(f"Couldn't find a place called '{city}'.")
        h = _best(hits, name, near)
        return {"name": h.get("name", name), "country": h.get("country", ""), "code": h.get("country_code", ""),
                "lat": h["latitude"], "lon": h["longitude"]}
    error = None
    for url in IP_LOCATE_URLS:  # ipapi.co refuses some connections, so try more than one
        try:
            data = _get_json(url)
            if "loc" in data:  # ipinfo.io gives "lat,lon"
                lat, lon = (float(x) for x in data["loc"].split(","))
            else:
                lat, lon = data["latitude"], data["longitude"]
            return {"name": data.get("city", ""), "country": data.get("country_name", data.get("country", "")),
                    "code": data.get("country_code") or data.get("country", ""),
                    "lat": lat, "lon": lon}
        except Exception as e:
            error = e
    raise ValueError(f"Couldn't work out your location ({error}). Set hud.city in config.yaml.")


def parse_forecast(data: dict, place: dict) -> dict:
    cur = data.get("current", {})
    daily = data.get("daily", {})
    text, icon = describe(cur.get("weather_code"))
    return {
        "place": place["name"], "country": place.get("country", ""),
        "temp": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
        "humidity": cur.get("relative_humidity_2m"), "wind": cur.get("wind_speed_10m"),
        "is_day": bool(cur.get("is_day", 1)), "text": text, "icon": icon,
        "units": data.get("current_units", {}).get("temperature_2m", "°C"),
        "days": _with_hours(_days(daily)[:5], daily, data.get("hourly") or {}), "fetched": time.time(),
        "offset": data.get("utc_offset_seconds"),  # so "now" is the time there
    }


def _days(daily: dict) -> list[dict]:
    days, times = [], daily.get("time", [])
    for i, day in enumerate(times):
        d_text, d_icon = describe(daily["weather_code"][i])
        days.append({"date": day, "text": d_text, "icon": d_icon,
                     "max": daily["temperature_2m_max"][i], "min": daily["temperature_2m_min"][i],
                     "rain": (daily.get("precipitation_probability_max") or [None] * len(times))[i]})
    return days


def _with_hours(days: list[dict], daily: dict, hourly: dict) -> list[dict]:
    """Each day with its hours, midnight to midnight, and when the sun rises and sets there."""
    by_date: dict[str, list[dict]] = {}
    for time_, temp, rain, code in zip(*(hourly.get(k) or [] for k in ("time", "temperature_2m", "precipitation_probability", "weather_code"))):
        text, icon = describe(code)
        by_date.setdefault(time_[:10], []).append({"hour": int(time_[11:13]), "temp": temp, "rain": rain, "text": text, "icon": icon})
    for i, d in enumerate(days):
        d["hours"] = by_date.get(d["date"], [])
        after = by_date.get(days[i + 1]["date"]) if i + 1 < len(days) else None
        if d["hours"] and after:
            d["hours"] = [*d["hours"], {**after[0], "hour": 24}]
        for key in ("sunrise", "sunset"):
            times = daily.get(key) or []
            d[key] = times[i][11:16] if i < len(times) and times[i] else None
    return days


def for_screen(w: dict) -> dict:
    """The weather with the advice for each of its days, as it stands now."""
    return {**w, "days": [{**d, "advice": advise(w, d)} for d in w.get("days") or []]}


def fetch(place: dict, units: str = "celsius") -> dict:
    data = _get_json(FORECAST_URL, {
        "latitude": place["lat"], "longitude": place["lon"], "timezone": "auto",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
        "hourly": "temperature_2m,precipitation_probability,weather_code",
        "temperature_unit": units, "forecast_days": 5,
    })
    return parse_forecast(data, place)


def fetch_days(place: dict, start: str, end: str, units: str = "celsius") -> list[dict]:
    """The forecast there for those dates (YYYY-MM-DD, at most 15 days from now), a dict a day as in parse_forecast."""
    data = _get_json(FORECAST_URL, {
        "latitude": place["lat"], "longitude": place["lon"], "timezone": "auto", "temperature_unit": units,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "start_date": start, "end_date": end})
    # The last days of the range can come back empty.
    return [d for d in _days(data.get("daily", {})) if d["max"] is not None and d["min"] is not None]


def spoken_summary(w: dict | None) -> str:
    """One line Jarvis can use when someone asks about the weather."""
    if not w:
        return ""
    unit = "degrees"
    s = f"In {w['place']} it is {round(w['temp'])} {unit} and {w['text'].lower()}"
    if w.get("days"):
        t = w["days"][0]
        s += f", today's high {round(t['max'])} and low {round(t['min'])}"
        if t.get("rain") is not None:
            s += f", {t['rain']} percent chance of rain"
        coming = advise(w, t)
        if coming:
            s += f". From now until midnight: {coming['said'].rstrip('.')}"
            if coming["detail"]:
                s += f" ({coming['detail']})"
    return s + "."


def week_ahead(w: dict) -> str:
    """The days after today in a few words each, for a plan that depends on one of them ("if it rains on Sunday, ...")."""
    days = []
    for d in (w.get("days") or [])[1:]:
        try:
            on = datetime.fromisoformat(str(d["date"]))
            days.append(f"{on:%A} {on.day}: {str(d.get('text', '')).lower()}, {round(d['min'])} to {round(d['max'])} degrees" + (f", {d['rain']} percent chance of rain" if d.get("rain") is not None else ""))
        except (KeyError, TypeError, ValueError):
            continue
    return f" After today: {'; '.join(days)}." if days else ""


class WeatherService:
    """Fetches the weather in the background and keeps the latest result for 10 minutes."""

    def __init__(self, city: str = "", units: str = "celsius", refresh_seconds: int = 600):
        self.city, self.units, self.refresh = city, units, refresh_seconds
        self._place: dict | None = None
        self._latest: dict | None = None
        self.error = ""
        self._lock = threading.Lock()
        self._last_try = 0.0
        self._elsewhere: dict[str, dict] = {}

    def latest(self) -> dict | None:
        with self._lock:
            stale = not self._latest or time.time() - self._latest["fetched"] > self.refresh
            # After a failure, wait a minute before trying again so requests aren't slowed down.
            due = time.time() - self._last_try > (60 if self.error else 0)
        if stale and due:
            self.update()
        w = self._latest
        if not w:
            return None
        coming = next(filter(None, (advise(w, d) for d in w.get("days") or [])), None)
        return {**w, "headline": coming["line"]} if coming else w

    def at(self, city: str) -> dict | None:
        """The weather somewhere else ("in London"), kept for as long as the home one."""
        key = city.strip().lower()
        w = self._elsewhere.get(key)
        if not w or time.time() - w["fetched"] > self.refresh:
            try:
                w = self._elsewhere[key] = fetch(locate(city, (self._place or {}).get("code", "")), self.units)
            except Exception:  # offline, or no such place: let ChatGPT deal with it
                return None
        return w

    def home(self) -> dict | None:
        """Where the user is (name, country, code, lat, lon), or None if that isn't known."""
        if not self._place:
            self.latest()
        return self._place

    def update(self):
        self._last_try = time.time()
        try:
            if not self._place:
                self._place = locate(self.city)
            w = fetch(self._place, self.units)
            with self._lock:
                self._latest, self.error = w, ""
        except Exception as e:  # offline, blocked, bad city name
            self.error = str(e)
