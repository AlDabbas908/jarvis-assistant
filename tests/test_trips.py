"""Trips: understanding when and where, the forecast for those days, the packing list, and speaking up the evening before."""
import json
from datetime import date, datetime, timedelta

import pytest
from test_actions import runner

from jarvis import weather as wx
from jarvis.actions import Action
from jarvis.brain import Brain
from jarvis.briefing import Briefing
from jarvis.config import load_config
from jarvis.hud.stage import Stage
from jarvis.reminders import Reminders
from jarvis.trips import Trips, find_dates, make_trips

TUESDAY = datetime(2026, 12, 22, 14, 20)
AMMAN = {"name": "Amman", "country": "Jordan", "code": "JO", "lat": 31.95, "lon": 35.93}
TOWNS = {"aqaba": ("Aqaba", "Jordan", "JO", 29.53, 35.0), "paris": ("Paris", "France", "FR", 48.85, 2.35), "madaba": ("Madaba", "Jordan", "JO", 31.72, 35.79),
         "dubai": ("Dubai", "UAE", "AE", 25.2, 55.3), "carrefour": ("Carrefour", "Haiti", "HT", 18.54, -72.4)}


class Sky:
    """Open-Meteo, without the internet."""

    def __init__(self, monkeypatch):
        self.asked, self.days, self.down = [], {}, False
        monkeypatch.setattr(wx, "_get_json", self.get)

    def get(self, url, params=None, timeout=8):
        self.asked.append((url, params))
        if self.down:
            raise OSError("offline")
        if url == wx.GEOCODE_URL:
            t = TOWNS.get(params["name"].lower())
            return {"results": [dict(zip(("name", "country", "country_code", "latitude", "longitude"), t))]} if t else {}
        if "start_date" not in params:
            return {"current": {"temperature_2m": 11, "weather_code": 1}, "daily": self.daily([TUESDAY.date()])}
        a, b = date.fromisoformat(params["start_date"]), date.fromisoformat(params["end_date"])
        return {"daily": self.daily([a + timedelta(days=n) for n in range((b - a).days + 1)])}

    def daily(self, dates):
        rows = [self.days.get(d.day, (1, 14, 5, 5)) for d in dates]
        return {"time": [d.isoformat() for d in dates], "weather_code": [r[0] for r in rows], "temperature_2m_max": [r[1] for r in rows],
                "temperature_2m_min": [r[2] for r in rows], "precipitation_probability_max": [r[3] for r in rows]}

    def forecasts(self):
        return [p for u, p in self.asked if u == wx.FORECAST_URL and "start_date" in p]


@pytest.fixture
def sky(monkeypatch):
    return Sky(monkeypatch)


class Clock:
    def __init__(self, at=TUESDAY):
        self.at = at

    def __call__(self):
        return self.at


def helper(tmp_path=None, at=TUESDAY, home=AMMAN):
    clock = Clock(at)
    w = wx.WeatherService("Amman")
    w._place = home
    r = Reminders(None, now=clock)
    return Trips(w, r, path=tmp_path / "trips.json" if tmp_path else None, now=clock), r, clock


def left(t):
    return [i["what"] for i in t.trips[0]["items"] if not i["done"]]


# ---------- when ----------
@pytest.mark.parametrize("said, start, end", [
    ("petra on friday", "12-25", "12-25"), ("from friday to sunday", "12-25", "12-27"), ("from the 5th to the 8th of january", "01-05", "01-08"),
    ("the 30th to the 2nd of january", "12-30", "01-02"), ("december 26 to 28", "12-26", "12-28"), ("for two nights on friday", "12-25", "12-27"),
    ("on friday for three days", "12-25", "12-27"), ("next friday for a week", "01-01", "01-08"), ("this weekend", "12-25", "12-26"),
    ("for the weekend", "12-25", "12-26"), ("next weekend", "01-01", "01-02"), ("tomorrow", "12-23", "12-23"), ("friday morning at 7", "12-25", "12-25"),
    ("friday the 25th until sunday", "12-25", "12-27"), ("in two weeks", "01-05", "01-05"), ("on thursday coming back saturday", "12-24", "12-26"),
    ("the day after tomorrow", "12-24", "12-24"), ("on tuesday", "12-29", "12-29"),
])
def test_dates(said, start, end):
    a, b, _ = find_dates(said, TUESDAY.date(), weekend=4)
    assert (a.strftime("%m-%d"), b.strftime("%m-%d")) == (start, end)


@pytest.mark.parametrize("said", ["from 5 to 8", "at 7", "next week", "the 45th", "february 30"])
def test_not_dates(said):
    assert find_dates(said, TUESDAY.date())[0] is None


def test_the_weekend_is_the_countrys():
    assert find_dates("this weekend", TUESDAY.date(), weekend=5)[:2] == (date(2026, 12, 26), date(2026, 12, 27))
    assert find_dates("next weekend", date(2026, 12, 27), weekend=5)[:2] == (date(2027, 1, 2), date(2027, 1, 3))  # said on a Sunday


# ---------- where ----------
def test_petra_is_the_one_in_jordan_and_near_places_win(monkeypatch):
    hits = [{"name": "Salt", "country": "Spain", "country_code": "ES", "latitude": 1, "longitude": 1, "population": 30000},
            {"name": "Salt", "country": "Jordan", "country_code": "JO", "latitude": 2, "longitude": 2}]
    monkeypatch.setattr(wx, "_get_json", lambda *a, **k: {"results": hits})
    assert wx.locate("petra")["code"] == "JO"
    assert wx.locate("Salt")["code"] == "ES" and wx.locate("Salt", near="JO")["code"] == "JO"
    assert wx.locate("Salt, Jordan")["code"] == "JO"
    hits[0]["population"] = 2_000_000  # Paris is Paris
    assert wx.locate("Salt", near="JO")["code"] == "ES"


@pytest.mark.parametrize("said", [
    "I'm going to the gym on Friday", "I'm going to bed", "I'm going to Omar's on Friday", "I'm going to Madaba tomorrow", "I'm going to Carrefour tomorrow",
    "I'm going to study physics tomorrow", "I'm going to Petra", "I'm going to fail my exam on Sunday", "I'm going to school tomorrow", "I'm going to Starbucks on Friday",
    "make me a packing list for school", "what should I bring to the physics exam", "what's the weather in Paris", "add milk to my shopping list",
    "I've packed the charger", "what's the weather there", "book a trip to Petra", "tell me about Petra", "what should I take for a headache",
    "how long until my physics exam", "when is the match on Friday", "I don't need that", "cancel my meeting on Friday", "remind me to pack tomorrow at 7",
])
def test_left_alone(sky, said):
    t, _, _ = helper()
    assert t.handle(said) is None and t.trips == []


def test_everyday_talk_is_left_alone_with_a_trip_planned_too(sky):
    t, _, _ = helper()
    t.handle("I'm going to Petra from Friday to Sunday")
    for said in ("what's the weather", "what's the weather tomorrow", "will it rain on Friday", "what's the weather in Paris", "I've got a question", "tomorrow",
                 "add milk to my shopping list", "I don't need help", "check the calendar", "cancel the timer", "when is my physics exam", "I'm going to bed",
                 "mark my essay", "what do I have on Friday", "how long until the exam", "is it cold", "yes", "send it", "what's left", "I got a 7 in maths"):
        t.handle("what trips do I have")
        assert t.handle(said) is None, said


@pytest.mark.parametrize("said, place, start, end", [
    ("I'm going to Petra on Friday", "Petra", "12-25", "12-25"), ("Jarvis, we're going to Petra this weekend with my family.", "Petra", "12-25", "12-26"),
    ("I have a trip to Aqaba from the 5th to the 8th of January", "Aqaba", "01-05", "01-08"), ("I'm flying to Paris on Sunday for a week", "Paris", "12-27", "01-03"),
    ("We have a school trip to wadi rum next Thursday", "Wadi Rum", "12-31", "12-31"), ("my trip to Dubai is from December 28th to 30th", "Dubai", "12-28", "12-30"),
    ("plan a trip to Petra for Friday to Sunday and make me a packing list", "Petra", "12-25", "12-27"), ("I'm going to Dubai from Friday to Monday", "Dubai", "12-25", "12-28"),
    ("make me a packing list for Petra this weekend", "Petra", "12-25", "12-26"), ("I'm going to the Dead Sea on Friday", "the Dead Sea", "12-25", "12-25"),
])
def test_told_about_a_trip(sky, said, place, start, end):
    t, _, _ = helper()
    assert place in t.handle(said)
    got = t.trips[0]
    assert (got["place"], got["start"][5:], got["end"][5:]) == (place, start, end)


# ---------- the conversation in the log ----------
def test_packing_list_then_the_dates_then_the_weather(sky, tmp_path):
    sky.days = {26: (61, 12, 3, 80)}
    t, r, _ = helper(tmp_path)
    said = t.handle("Make me a packing list for Petra")
    assert "When are you going to Petra" in said and "Comfortable walking shoes" in t.card["text"] and r.items == []
    said = t.handle("Friday to Sunday")
    assert "Friday the 25th to Sunday the 27th of December" in said and "rain likely on Saturday" in said and "Thursday evening" in said
    assert "Umbrella or raincoat" in left(t) and "Warm coat" in left(t) and "Clothes for 3 days" in left(t)
    assert [(x.kind, x.due) for x in r.items] == [("trip", "2026-12-24T19:00:00")]
    for ask in ("What's the weather going to be like there?", "will it rain on my trip", "what's the weather in Petra", "how cold will it be when I'm there"):
        said = t.handle(ask)
        assert "Highs of 12 to 14 and lows of 3 to 5" in said, ask
    assert sky.forecasts() == [{**sky.forecasts()[0], "start_date": "2026-12-25", "end_date": "2026-12-27", "latitude": 30.3285}]  # asked once, for Jordan
    assert "| Sat 26 | Light rain | 12° | 3° | 80% |" in t.card["text"]


def test_a_correction_right_after(sky):
    t, r, _ = helper()
    t.handle("I'm going to Petra on Friday")
    assert "Saturday the 26th" in t.handle("No, I meant Saturday")
    assert "to Monday the 28th" in t.handle("until Monday")
    assert "to Sunday the 27th" in t.handle("for two days")
    assert r.items[0].due == "2026-12-25T19:00:00"
    assert t.handle("what's the time") is None and t.handle("Friday") is None  # the moment has gone


def test_packing_list_with_no_place(sky):
    t, _, _ = helper()
    assert "Where are you going" in t.handle("I need a packing list")
    assert "Aqaba, Friday" in t.handle("Aqaba on Friday")
    t, _, _ = helper()
    t.handle("I need a packing list")
    assert t.handle("never mind") is None and t.trips == []


@pytest.mark.parametrize("said, answer, start, end", [
    ("actually we're staying until Monday", "to Monday the 28th", "12-25", "12-28"), ("My flight to Petra is on Saturday", "Saturday the 26th to Sunday", "12-26", "12-27"),
    ("my trip is on Tuesday now", "to Thursday the 31st", "12-29", "12-31"), ("do I need an umbrella there", "You shouldn't need one. ", "12-25", "12-27"),
    ("will it rain on the trip", "Probably not. ", "12-25", "12-27"), ("do I need a jacket in Petra", "Yes, a proper coat. ", "12-25", "12-27"),
    ("tell me about my trip to Petra", "things left to pack", "12-25", "12-27"), ("how many days until my trip", "in 3 days", "12-25", "12-27"),
    ("what do I still have to pack for the trip", "for Petra", "12-25", "12-27"), ("can you help me pack for Petra", "for Petra", "12-25", "12-27"),
])
def test_talking_about_it(sky, said, answer, start, end):
    t, _, _ = helper()
    t.handle("We're going to Petra from Friday till Sunday")
    t.handle("what trips do I have")
    assert answer in t.handle(said) and [t.trips[0][k][5:] for k in ("start", "end")] == [start, end]


@pytest.mark.parametrize("said", ["I'm going on a trip to Aqaba next week", "make me a packing list for a weekend in Aqaba", "help me pack for Aqaba"])
def test_no_dates_yet(sky, said):
    t, _, _ = helper()
    assert "When are you going to Aqaba" in t.handle(said)


def test_moving_keeps_the_length_and_the_list(sky):
    t, r, _ = helper()
    t.handle("I'm going to Petra from Friday to Sunday")
    t.handle("I've packed the power bank")
    assert "Thursday the 31st of December to Saturday the 2nd of January" in t.handle("Move my trip to next Thursday")
    assert len(t.trips) == 1 and "Power bank" not in left(t) and r.items[0].due == "2026-12-30T19:00:00"
    assert "I've dropped" in t.handle("cancel my trip to Petra") and t.trips == [] and r.items == []


# ---------- the list ----------
@pytest.mark.parametrize("said", ["Actually Aqaba's cancelled", "Aqaba is off", "we're not going to Aqaba", "Sorry, we're not going any more"])
def test_called_off_in_passing(sky, said):
    t, r, _ = helper()
    t.handle("I'm going to Aqaba from Friday to Sunday")
    for other in ("the dentist is cancelled", "we're not going to school tomorrow", "Petra's off", "I'm not going to Omar's"):
        assert t.handle(other) is None and t.trips, other
    assert "Aqaba is off" in t.handle(said) and not t.trips and not r.items


def test_the_list_by_voice(sky):
    t, _, _ = helper()
    t.handle("I'm going to Petra from Friday to Sunday")
    before = len(left(t))
    assert t.handle("Add my camera, a book and sun cream to my packing list") == "Added camera, book and sun cream, sir."
    assert t.handle("add a camera to my packing list") == "That's on your list already, sir."
    assert t.handle("Ok, I've packed my charger, and the camera").startswith("Ticked off.") and "isn't" not in t.handle("I've packed the camera")
    assert len(left(t)) == before + 1
    assert "Toothpaste isn't on the list" in t.handle("I've packed the book and toothpaste")
    assert "off the list" in t.handle("take the power bank off my packing list") and "Power bank" not in left(t)
    assert "is off the list" in t.handle("I don't need sleepwear")
    assert "left to pack for Petra" in t.handle("What's left to pack?") and "- [x] Phone charger" in t.card["text"]
    assert "Back on the list" in t.handle("I haven't packed the charger") and "Phone charger" in left(t)
    assert "everything packed" in t.handle("I've packed everything")
    assert "is packed" in t.handle("what do I still need to pack")


def test_what_was_taken_off_stays_off_and_the_forecast_adds_to_it(sky):
    t, _, clock = helper()
    t.handle("I have a trip to Petra from the 10th to the 12th of January")
    assert "Umbrella or raincoat" not in left(t) and sky.forecasts() == []
    assert "Ask me from Sunday the 27th of December" in t.handle("what's the weather for my trip")
    t.handle("take the power bank off my packing list")
    clock.at = datetime(2027, 1, 8, 12)
    sky.days = {11: (63, 9, 4, 90)}
    assert "umbrella or raincoat" in t.handle("what's the weather for my trip")
    assert "Umbrella or raincoat" in left(t) and "Power bank" not in left(t)


def test_abroad_needs_a_passport(sky):
    t, _, _ = helper()
    t.handle("I'm flying to Paris on Sunday for a week")
    assert {"Passport", "Plug adapter", "Boarding pass", "Clothes for 8 days"} <= set(left(t)) and "ID and wallet" not in left(t)


def test_ticking_on_the_display(sky, tmp_path):
    class Bus:
        def publish(self, *a, **k): pass
    t, _, _ = helper(tmp_path)
    stage = Stage(Bus(), window=lambda w: False)
    t.stage, stage.on_tick = stage, t.ticked
    t.handle("I'm going to Petra on Friday")
    stage.put_up(**t.card)
    assert stage.tick(0) and not stage.tick(99)
    assert len(left(t)) == len(t.trips[0]["items"]) - 1
    assert json.loads((tmp_path / "trips.json").read_text(encoding="utf-8"))[0]["items"][0]["done"]
    t.handle("I've packed the snacks")
    stage.put_up(**t.card)
    assert len(stage.cards) == 1 and stage.card["text"].count("[x]") == 2 and stage.card["private"]


# ---------- the evening before ----------
def test_reminder_the_evening_before(sky, tmp_path):
    t, r, clock = helper(tmp_path)
    t.handle("I'm going to Petra from Friday to Sunday")
    clock.at = datetime(2026, 12, 24, 19, 0)
    (due,) = r.take_due()
    said = r.announcement(due)
    assert said.startswith("You're off to Petra tomorrow, sir, with ") and "still to pack" in said and "Highs around 14" in said
    t.handle("everything is packed")
    assert "and you're all packed" in r.speak["trip"](due)


def test_reminder_missed_while_closed(sky, tmp_path):
    t, r, clock = helper(tmp_path)
    t.handle("I'm going to Petra from Friday to Sunday")
    later = Reminders(None, now=lambda: datetime(2026, 12, 24, 22, 0))
    later.items = list(r.items)
    again = Trips(t.weather, later, path=tmp_path / "trips.json", now=later.now)
    assert "off to Petra tomorrow" in later.announcement(later.take_due()[0]) and again.trips[0]["place"] == "Petra"
    over = Reminders(None, now=lambda: datetime(2026, 12, 26, 9, 0))  # already there
    over.items = list(r.items)
    Trips(t.weather, over, path=tmp_path / "trips.json", now=over.now)
    assert [over.announcement(x) for x in over.take_due()] in ([], [""])


def test_leaving_tomorrow_said_late(sky):
    t, r, _ = helper(at=datetime(2026, 12, 22, 21, 0))
    assert "That's tomorrow, so it's time to pack" in t.handle("I'm going to Petra tomorrow") and r.items == []


def test_offline(sky):
    sky.down = True
    t, r, _ = helper()
    assert t.handle("I'm going to Aqaba on Friday") is None  # can't tell a town from a shop
    said = t.handle("I have a trip to Aqaba on Friday")
    assert "Aqaba, Friday the 25th of December" in said and r.items
    sky.down = False
    assert "high of 14" in t.handle("what's the weather for my trip")


def test_over_and_gone(sky):
    t, _, clock = helper()
    t.handle("I'm going to Petra on Friday")
    clock.at = datetime(2026, 12, 25, 9)
    assert t.handle("what's the weather in Petra") is None  # there now: the usual answer is the right one
    clock.at = datetime(2026, 12, 26, 9)
    assert t.current() == [] and t.about() == "" and "any trips" in t.handle("what trips do I have")


def test_a_broken_file_starts_afresh(tmp_path):
    (tmp_path / "trips.json").write_text("{nonsense", encoding="utf-8")
    assert helper(tmp_path)[0].trips == []
    assert (tmp_path / "trips.unreadable").read_text(encoding="utf-8") == "{nonsense"  # not written over


# ---------- the rest of Jarvis ----------
def test_the_briefing_mentions_it(sky):
    t, r, clock = helper(at=datetime(2026, 12, 24, 20, 0))
    t.plan("Petra", date(2026, 12, 25), date(2026, 12, 27))
    b = Briefing(include=("reminders",), reminders=r, now=clock)
    b.trips = t
    assert "You leave for Petra tomorrow, with " in b.give("tomorrow")[0]
    assert "Petra" not in b.give("today")[0]


def test_the_models_action(sky):
    t, r, _ = helper()
    run = runner()
    run.trips = t
    from jarvis.actions import Plan
    said = run.run(Plan(actions=[Action("trip", "save", to="Petra, Jordan", text="2026-12-25 to 2026-12-27")]))
    assert "Petra, Friday the 25th to Sunday the 27th" in said and r.items
    assert "Added" in run.run(Plan(actions=[Action("trip", "add", text="tripod, head torch")]))
    assert "didn't catch" in run.run(Plan(actions=[Action("trip", "save", to="Petra", text="2026-12-27 to 2026-12-25")]))
    assert "Still to pack" in t.about() and "tripod" in t.about().lower() and "Forecast: 2026-12-25" in t.about()


def test_in_a_conversation(sky, tmp_path):
    prompts = []
    clock = Clock()
    w = wx.WeatherService("Amman")
    w._place = AMMAN
    r = Reminders(None, now=clock)
    brain = Brain(load_config(), ask=lambda model, effort, prompt, **k: prompts.append(prompt) or "Bring layers, sir.", weather=w, actions=runner(), reminders=r)
    brain.trips = brain.actions.trips = Trips(w, r, path=tmp_path / "t.json", now=clock)
    reply = brain.instant("I'm going to Petra from Friday to Sunday")
    assert reply.card["title"] == "Trip to Petra" and reply.details == {"local": "trip"} and "**" not in reply.spoken
    assert "Highs around 14" in brain.instant("what's the weather going to be like there").text
    assert "- Petra, Friday 25 December 2026" in brain.build_prompt("is it a long walk?")
    assert brain.instant("what's the weather").text.startswith("It's 11 degrees")


def test_on_by_default_and_off():
    cfg = load_config()
    cfg.raw.pop("trips")
    assert make_trips(cfg).remind_at.hour == 19
    cfg.raw["trips"] = {"enabled": False}
    assert make_trips(cfg) is None
    cfg.raw["trips"] = {"remind_at": 1200}  # YAML's reading of 20:00
    assert make_trips(cfg).remind_at.hour == 20
