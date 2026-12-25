"""The weather for a part of the day or several days, and the sun, from the forecast he already has (forecast.py)."""
from datetime import date, datetime, timedelta

import pytest

from jarvis import forecast

NOW = datetime(2026, 12, 23, 14, 0)  # a Wednesday


def day(n, rain=0, high=16, low=7, wet_at=20):
    d = NOW.date() + timedelta(days=n)
    return {"date": d.isoformat(), "text": "Clear sky", "icon": "clear", "max": high, "min": low, "rain": rain, "sunrise": "06:31", "sunset": "16:38",
            "hours": [{"hour": h, "temp": high if 11 <= h <= 16 else low + 2, "rain": rain if h == wet_at else 0, "text": "Clear sky", "icon": "clear"} for h in range(25)]}


def weather(*days, units="°C"):
    return {"place": "Amman", "temp": 15, "text": "Clear sky", "icon": "clear", "units": units, "offset": 10800, "days": list(days or map(day, range(5)))}


def said(text, w=None, now=NOW, weekend=4):
    found = forecast.answer(text, w or weather(), now=now, weekend=weekend)
    return found and found[0]


@pytest.mark.parametrize("text,reply", [
    ("What's the weather tonight?", "Tonight in Amman: clear sky, 9 degrees. 60 percent chance of rain around 8 PM."),
    ("Will it rain tonight?", "Quite possibly, sir. 60 percent chance of rain in Amman tonight around 8 PM. Take an umbrella."),
    ("will it rain this afternoon", "No, sir. 0 percent chance of rain in Amman this afternoon."),
    ("Will it be cold tonight", "9 degrees in Amman tonight, sir. Wear a proper coat."),
    ("do I need a jacket this evening", "9 degrees in Amman this evening, sir. Wear a proper coat."),
    ("what's the weather like tomorrow morning?", "Tomorrow morning in Amman: clear sky, between 9 and 16 degrees. No rain.")])
def test_part_of_a_day(text, reply):
    assert said(text, weather(day(0, 60), day(1), day(2))) == reply


def test_several_days():
    w = weather(day(0), day(1, 70, 12), day(2, 45), day(3), day(4))
    assert said("What's the weather this week?", w) == \
        "Over the next five days in Amman: highs from 12 to 16, nights down to 7. Rain is likely tomorrow, and possible on Friday."
    assert said("is it going to rain this week", w) == "Yes, sir. In Amman rain is likely tomorrow, and possible on Friday."
    assert said("will it rain this week") == "No, sir. It looks dry in Amman over the next five days."
    assert said("what's the weather this weekend", w) == "This weekend in Amman: highs of 16, nights down to 7. Rain is possible on Friday."
    assert said("what's the weather this weekend", w, weekend=5).startswith("This weekend") and forecast.answer("weather this weekend", w, now=NOW, weekend=5)[1] == "2026-12-26"
    assert said("what's the weather this weekend", weather(day(0), day(1), day(2)), weekend=5) is None  # further off than the forecast
    assert said("will it rain in the next three days", weather(day(0), day(1), day(2), day(3), day(4, 80))).startswith("No")  # not the fifth
    assert said("what's the weather for the rest of the week", w).startswith("Over the next two days")
    assert said("what's the weather tomorrow morning", weather(day(0), day(1, 80, wet_at=12), day(2))).endswith("No rain.")  # that is the afternoon's


@pytest.mark.parametrize("text,hour,reply", [
    ("When is sunset?", 14, "The sun sets at 4:38 PM, sir."), ("what time does the sun set", 18, "The sun set at 4:38 PM today, sir."),
    ("when does it get dark", 14, "The sun sets at 4:38 PM, sir."), ("when's sunrise", 14, "The sun rises at 6:31 AM tomorrow, sir."),
    ("when is sunrise", 5, "The sun rises at 6:31 AM, sir."), ("what time is sunset tomorrow", 18, "The sun sets at 4:38 PM tomorrow, sir.")])
def test_the_sun(text, hour, reply):
    assert said(text, now=NOW.replace(hour=hour)) == reply


@pytest.mark.parametrize("text", ["what's the weather", "will it rain tomorrow", "what's the weather in London tonight", "sunset", "what causes a sunset",
                                  "what's the weather this month", "play sunset", "will it rain", "tonight", "what's on this week", "what's the plan tonight"])
def test_the_rest_is_left_alone(text):
    assert not forecast.asked(text)


def test_what_the_forecast_cant_tell():
    assert said("will it rain this morning") is None  # over
    assert said("what's the weather tonight", {**weather(), "days": [{**day(0), "hours": []}]}) is None
    assert said("what's the weather on Sunday night", weather(day(0), day(1))) is None
    assert forecast.answer("what's the weather tonight", None) is None
    late = NOW.replace(hour=1)
    assert "9 degrees" in said("what's the weather tonight", now=late)  # the night he is in


def test_fahrenheit_is_dressed_for_as_such():
    assert "No jacket needed" in said("will it be cold tonight", weather(day(0, high=85, low=75), units="°F"))
