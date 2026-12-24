"""The day's weather as a curve, and the one line about it (weather_advice.py)."""
import json
import random
import re
import types
import urllib.request
from datetime import datetime, timedelta

import pytest

from jarvis import weather as wx
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.personality import instant_answer, weather_place
from jarvis.weather_advice import advise

CFG = load_config()
TODAY = "2026-12-23"
RAIN = [0] * 11 + [2, 8, 20, 45, 68, 72, 55, 25, 8, 2, 0, 0, 0, 0]
MILD = [8, 8, 7, 7, 7, 7, 8, 9, 10, 12, 14, 15, 16, 16, 16, 15, 14, 13, 12, 11, 10, 9, 9, 8, 8]


def day(temps=MILD, rain=RAIN, icons=None, date=TODAY):
    icons = icons or ["clear" if h < 13 else "cloud" for h in range(25)]
    return {"date": date, "text": "Rain", "icon": "rain", "max": max(temps), "min": min(temps), "rain": max(r or 0 for r in rain), "sunrise": "06:31", "sunset": "16:38",
            "hours": [{"hour": h, "temp": t, "rain": r, "icon": i, "text": i} for h, (t, r, i) in enumerate(zip(temps, rain, icons))]}


def sky(*days, icon="partly", temp=14.2, units="°C"):
    return {"place": "Amman", "temp": temp, "text": "Partly cloudy", "icon": icon, "units": units, "offset": 10800, "days": list(days or [day()])}


def at(hour, minute=0):
    return datetime(2026, 12, 23, hour, minute)


def tip(hour, *days, **kw):
    w = sky(*days, **kw)
    return advise(w, w["days"][0], at(hour))


def test_the_line_in_the_picture():
    got = tip(10)
    assert (got["line"], got["detail"]) == ("Rain likely around 16:00. Take a rain jacket.", "Sun until about 12:00, dry again by 19:00")
    assert got["said"] == "Rain likely around 4 PM. Take a rain jacket." and (got["rain"], got["rain_at"]) == (72, 16)


@pytest.mark.parametrize("hour,temps,rain,icon,line", [
    (20, MILD, RAIN, "partly", "Dry, down to 8° by 23:00. Wear a proper coat."),              # the rain is behind us
    (15, MILD, RAIN, "rain", "Raining now, dry by about 19:00. Take a rain jacket."),
    (10, MILD, [90] * 25, "rain", "Raining now, with more to come. Take a rain jacket."),
    (8, MILD, [0] * 9 + [70] * 8 + [0] * 8, "cloud", "Rain likely from 09:00 to 16:00. Take a rain jacket."),
    (8, [t + 10 for t in MILD], [0] * 25, "clear", "Dry, up to 26° around 12:00. No jacket needed."),
    (8, [t + 5 for t in MILD], [0] * 25, "clear", "Dry, up to 21° but 14° by 21:00. Take a jacket for later."),
    (8, [t - 8 for t in MILD], [0] * 25, "clear", "Dry, 8° at the most. Wear a proper coat."),
    (8, [t + 20 for t in MILD], [0] * 25, "clear", "Dry, up to 36° around 12:00. Drink plenty of water."),
    (8, MILD, [30] * 25, "cloud", "Probably dry, up to 16° around 12:00. Take a jacket."),
    (8, MILD, [None] * 25, "cloud", "Up to 16° around 12:00. Take a jacket."),
    (8, MILD, [0] * 15 + [45] + [0] * 9, "cloud", "Rain possible around 15:00. Take a rain jacket."),
    (0, MILD, [0, 0, 0, 80, 60] + [0] * 20, "cloud", "Rain overnight, dry by 05:00. Take a jacket."),
])
def test_what_he_advises(hour, temps, rain, icon, line):
    assert tip(hour, day(temps, rain), icon=icon, temp=temps[hour])["line"] == line


def test_snow_storms_and_fahrenheit():
    cold = day([t - 9 for t in MILD], icons=["snow"] * 25)
    assert tip(9, cold)["line"] == "Snow likely around 16:00. Wrap up warm."
    assert tip(9, day(icons=["storm"] * 25))["line"].startswith("Thunderstorms likely around 16:00.")
    assert tip(9, day([t * 1.8 + 32 for t in MILD], [0] * 25), units="°F", temp=50)["line"] == "Dry, up to 61° around 12:00. Take a jacket."


def test_no_hours_or_a_day_that_is_over():
    assert advise(sky(), {**day(), "hours": []}, at(9)) is None
    assert advise(sky(), day(date="2026-12-22"), at(9)) is None
    w = sky(day(), day(date="2026-12-24"))
    assert advise(w, w["days"][1], at(22))["rain_at"] == 16  # tomorrow is told whole, however late it is


def test_whatever_the_figures_the_line_can_be_read_off_them():
    r = random.Random(7)
    for _ in range(3000):
        t, temps, rain = r.uniform(-5, 30), [], []
        chance = r.choice([0, 0, 30, 60])
        for _h in range(25):
            t += r.uniform(-2.5, 2.5)
            chance = min(100, max(0, chance + r.randint(-25, 25)))
            temps.append(round(t, 1)), rain.append(chance)
        hour, d = r.randint(0, 23), day(temps, rain, [r.choice(["clear", "cloud", "rain"]) for _ in range(25)])
        got = tip(hour, d, icon=r.choice(["cloud", "rain"]), temp=temps[hour])
        line, left = got["line"], range(hour + 1, 25)
        for told, when in re.findall(r"(-?\d+)° (?:around|by|at) (\d\d:00|midnight)", f"{line} {got['detail']}"):
            h = 24 if when == "midnight" else int(when[:2])
            assert round(temps[h]) == int(told) and h in left, (line, temps)
        if line.startswith("Dry"):
            assert all(rain[h] < 20 for h in left), (line, rain, hour)
        if got["rain_at"] is not None:
            assert got["rain_at"] in left and rain[got["rain_at"]] == got["rain"] >= 40
        elif "Raining now" not in line:
            assert all(rain[h] < 40 for h in left), (line, rain, hour)
        by = re.search(r"dry (?:again )?by (?:about )?(\d\d):00", f"{line} {got['detail']}")
        if by:
            assert all(rain[h] < 20 for h in range(int(by[1]), 25)), (line, got["detail"], rain)


DATA = {"utc_offset_seconds": 10800, "current": {"temperature_2m": 14, "weather_code": 2, "is_day": 1},
        "daily": {"time": [TODAY, "2026-12-24"], "weather_code": [61, 0], "temperature_2m_max": [16, 15], "temperature_2m_min": [7, 6],
                  "sunrise": [f"{TODAY}T06:31", "2026-12-24T06:32"], "sunset": [f"{TODAY}T16:38", "2026-12-24T16:39"]},
        "hourly": {"time": [f"{d}T{h:02d}:00" for d in (TODAY, "2026-12-24") for h in range(24)], "temperature_2m": MILD[:24] * 2,
                   "precipitation_probability": RAIN[:24] * 2, "weather_code": [0] * 48}}


def test_the_hours_as_open_meteo_sends_them(monkeypatch):
    asked = []
    monkeypatch.setattr(wx, "_get_json", lambda url, params=None, timeout=8: asked.append(params) or DATA)
    w = wx.fetch({"name": "Amman", "lat": 0, "lon": 0})
    assert "precipitation_probability" in asked[0]["hourly"] and "sunrise" in asked[0]["daily"]
    first, second = w["days"]
    assert [h["hour"] for h in first["hours"]] == list(range(25)) and len(second["hours"]) == 24  # to midnight, where the next day begins
    assert first["hours"][16] == {"hour": 16, "temp": 14, "rain": 72, "text": "Clear sky", "icon": "clear"}
    assert (first["sunrise"], second["sunset"], w["offset"]) == ("06:31", "16:39", 10800)


@pytest.fixture
def now_there(monkeypatch):
    for where in ("jarvis.weather_advice.local_now", "jarvis.personality.local_now"):
        monkeypatch.setattr(where, lambda w: at(10))


def test_he_says_what_the_screen_shows(now_there):
    w = sky(day(), day(date="2026-12-24"))
    said = instant_answer("what's the weather", weather=w)
    assert said == "It's 14 degrees in Amman and partly cloudy, heading for 16 today. Rain likely around 4 PM. Take a rain jacket."
    assert "72 percent chance of rain in Amman today around 4 PM" in instant_answer("will it rain today", weather=w)
    assert "Yes, take a jacket" in instant_answer("do I need a jacket", weather=w)
    assert "72 percent chance of rain around 4 PM" in instant_answer("what's the weather tomorrow", weather=w)
    assert "Rain likely around 4 PM" in wx.spoken_summary(w)
    assert "jacket" not in instant_answer("how cold is it", weather=sky(day(rain=[0] * 25)))


def test_rain_that_is_over_is_not_promised(monkeypatch):
    for where in ("jarvis.weather_advice.local_now", "jarvis.personality.local_now"):
        monkeypatch.setattr(where, lambda w: at(20))
    assert instant_answer("will it rain today", weather=sky()).startswith("No, sir. 0 percent")
    assert "umbrella" not in instant_answer("what's the weather", weather=sky(temp=10))


@pytest.mark.parametrize("said", ["Show me the weather hour by hour", "Show me the hourly forecast", "What's today's weather hour by hour?"])
def test_hour_by_hour_needs_no_model(said):
    assert weather_place(said) == ""


def test_the_curve_is_of_the_place_and_day_asked_about(now_there):
    home, away = sky(day(), day(date="2026-12-24")), {**sky(day()), "place": "London"}
    service = types.SimpleNamespace(latest=lambda: home, at=lambda city: away if city == "london" else None, error="")
    hud, brain = Hud(CFG, service, 0), Brain(CFG, ask=lambda *a, **k: "", actions=None, weather=service)
    url = hud.start(open_window=False)

    def ask(text):
        hud.stage.answered(text, brain.instant(text))
        return hud.stage.snapshot()["forecast"]

    def shown(query="?shown=1"):
        return json.loads(urllib.request.urlopen(f"{url}api/weather{query}").read())
    try:
        assert ask("do I need a jacket") == {"place": "", "day": TODAY} and "weather" in hud.stage.open
        assert ask("will it rain tomorrow")["day"] == "2026-12-24"
        assert ask("what's the weather in Amman")["place"] == ""
        assert ask("what's the weather in London")["place"] == "london"
        assert shown()["place"] == "London" and shown("")["place"] == "Amman"  # the corner of the screen stays with home
        assert shown()["days"][0]["advice"]["line"].startswith("Rain likely around 16:00")
        hud.stage.show("weather")
        assert hud.stage.forecast == {"place": "", "day": ""} and shown()["place"] == "Amman"
    finally:
        hud.stop()


def test_the_headline_for_other_screens(monkeypatch):
    monkeypatch.setattr("jarvis.weather_advice.local_now", lambda w: at(10))
    s = wx.WeatherService("Amman")
    s._latest = {**sky(day(date="2026-12-22"), day()), "fetched": (datetime.now() + timedelta(minutes=1)).timestamp()}
    assert s.latest()["headline"] == "Rain likely around 16:00. Take a rain jacket."
    s._latest = {**s._latest, "days": []}
    assert "headline" not in s.latest()
