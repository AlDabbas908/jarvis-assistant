"""Jarvis as a globe: places, distances, what is asked for and what goes up (jarvis/globe.py)."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.actions.pc import ActionError
from jarvis.globe import Globe, distance, find, flight, rounded
from jarvis.hud.stage import Stage
from jarvis.news import Story

NOW = datetime(2026, 12, 23, 20, 0)
HOME = {"name": "Amman", "country": "Jordan", "code": "JO", "lat": 31.96, "lon": 35.94}
STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"


def stories(country):
    return [Story(f"Railway opens in {country}", "Example News", "", NOW - timedelta(hours=2)), Story("A festival.", "Example Times", "", NOW - timedelta(minutes=5))]


def nowhere(g: Globe):
    """For together.py: no news is looked up."""
    g.news = stories


@pytest.fixture
def globe():
    g = Globe(user="Mohammed", weather=SimpleNamespace(home=lambda: HOME), news=stories, now=lambda: NOW)
    g.stage = Stage(SimpleNamespace(publish=lambda *a, **k: None))
    g.stage.window = lambda what: True
    return g


def test_places():
    assert find("London")["code"] == "GB" and find("the UK")["capital"] == "London" and find("New York")["name"] == "New York City"
    assert find("Tripoli, Lebanon")["code"] == "LB" and find("Tripoli")["code"] == "LY" and find("Petra")["kind"] == "sight"
    assert find("São Paulo") == find("sao paulo") and find("the Netherlands")["capital"] == "Amsterdam"
    assert find("nowhere at all") is None and find("London, Atlantis") is None
    assert (find("Salt", "JO")["code"], find("Jerash")["name"], find("Madaba")["name"]) == ("JO", "Jerash", "Madaba")  # the one at home comes first


@pytest.mark.parametrize("a, b, km", [("Amman", "London", 3650), ("New York", "London", 5570), ("Sydney", "Auckland", 2150), ("Amman", "Aqaba", 280)])
def test_distances(a, b, km):
    assert abs(distance(find(a, "JO"), find(b, "JO")) - km) < 0.02 * km + 5


def test_words_for_them():
    assert [rounded(x) for x in (3647, 283, 43.4, 0.2)] == [3650, 280, 43, 1]
    assert [flight(x) for x in (200, 400, 820, 3650, 14000)] == ["", "an hour", "an hour and a half", "five hours", "17 and a half hours"]


def test_how_far(globe):
    said = globe.handle("How far is London?")
    assert said.startswith("London is 3,650 kilometres away, about five hours by plane.")
    card = globe.stage.card
    assert (card["kind"], card["title"], card["facts"]["big"], card["routes"]) == ("globe", "Amman to London", "3,650 km", [[0, 1]])
    assert card["marks"][0][0] == "Amman" and 0 < card["look"][0] < 36 and 31 < card["look"][1] < 52
    assert globe.handle("and from Dubai?").startswith("London is 5,500 kilometres from Dubai") and globe.stage.card["title"] == "Dubai to London"
    assert globe.handle("what about Paris?").startswith("Paris is 5,250 kilometres from Dubai")
    assert "measured to Tokyo" in globe.handle("how far is Japan") and globe.stage.card["land"] == "JP"
    assert globe.handle("distance between Cairo and Cape Town").startswith("Cape Town is")
    assert globe.handle("how far is Aqaba") == "Aqaba is about 280 kilometres away in a straight line."
    assert globe.handle("how long is the flight to New York?").startswith("New York City is 9,200")
    assert globe.handle("how far is Amman") == "That's where you are, Mohammed."


@pytest.mark.parametrize("said", ["how far is the moon", "how far is school", "how far is it", "where is my phone", "where is everyone", "where's Nice", "what time is it in London", "how far am I", "how far is the nearest pharmacy", "show me the news",
                                  "what's the news from Japan", "Paris", "how far is padel", "what about dinner", "close it", "turn it left", "show my trips"])
def test_what_is_somebody_elses(globe, said):
    globe.places = lambda: ("padel",)
    assert globe.understand(said) is None and globe.handle(said) is None


def test_while_it_is_up(globe):
    globe.handle("where is Kyoto?")
    n = globe.stage.card["order"]["n"]
    assert globe.handle("turn left") and globe.stage.card["order"] == {"n": n + 1, "do": "left"}
    assert globe.handle("zoom in") and globe.stage.card["order"]["do"] == "bigger"
    assert globe.handle("nice") is None and globe.handle("turn it up") is None
    assert globe.handle("show me Brazil on the globe") and globe.handle("Go back to yourself.") == "There. Myself again." and not globe.up()
    assert globe.handle("show me the globe") and "look" not in globe.stage.card


def test_the_news_of_a_country(globe):
    a = globe.understand("show me the news from Japan")
    assert (a.tool, a.target, a.text) == ("globe", "Japan", "news") and globe.handle("show me the news from Japan") is None
    assert globe.act(a.target, a.text) == "Here's the news from Japan. Railway opens in Japan. A festival."
    card = globe.stage.card
    assert card["web"] and card["land"] == "JP" and [n["at"] for n in card["news"]] == ["2 hours ago", "just now"]
    assert globe.understand("what's the news from Egypt?").target == "Egypt"  # now that he is the globe
    globe.news = lambda c: 1 / 0
    with pytest.raises(ActionError, match="couldn't reach the news"):
        globe.act("Japan", "news")


def test_trips(globe):
    trip = {"place": "Istanbul", "start": "2026-12-28", "end": "2026-12-31", "where": {"lat": 41.01, "lon": 28.95}}
    globe.trips = lambda: SimpleNamespace(current=lambda: [trip, {"place": "Dubai", "start": "", "end": "", "where": None}])
    assert globe.handle("show my trips on the globe").startswith("2 trips: Istanbul, ")
    card = globe.stage.card
    assert card["private"] and card["routes"] == [[0, 1], [0, 2]] and [t["place"] for t in card["trips"]] == ["Istanbul", "Dubai"]
    globe.trips = lambda: None
    assert "no trips" in globe.handle("show my trips on the globe")


def test_without_a_display_a_home_or_a_known_place(globe, monkeypatch):
    globe.stage = None
    assert globe.handle("how far is London?").startswith("London is 3,650")
    globe.weather = None
    assert globe.handle("where is Kyoto?").startswith("Kyoto is in Japan.")
    monkeypatch.setattr("jarvis.weather.locate", lambda city="", near="": {"name": "Jerash", "country": "Jordan", "code": "JO", "lat": 32.27, "lon": 35.89})
    globe.weather = SimpleNamespace(home=lambda: HOME)
    assert globe.act("Jerash by the ruins", "far").startswith("Jerash is about 35 kilometres")

    def gone(city="", near=""):
        raise ValueError
    monkeypatch.setattr("jarvis.weather.locate", gone)
    with pytest.raises(ActionError, match="can't find"):
        globe.act("Atlantis", "far")


def test_the_map_itself():
    w = json.loads((STATIC / "world.json").read_text(encoding="utf-8"))
    assert {x[0] for x in w["lands"]} >= {"JO", "GB", "JP", "US", "AE"}
    assert all(0 <= abs(a) < len(w["arcs"]) for _, arcs in w["lands"] for a in arcs) and len(w["dots"]) % 3 == 0


def test_a_small_town_at_home_is_not_taken_for_the_city_everybody_means():
    assert [find("London", "CA")["code"], find("Madrid", "CO")["code"], find("Sydney", "CA")["code"]] == ["GB", "ES", "AU"]
    assert [find("Birmingham", "US")["code"], find("Hyderabad", "PK")["code"], find("Tripoli", "LB")["code"], find("San Jose", "CR")["code"]] == ["US", "PK", "LB", "CR"]
    assert find("London, Canada", "GB")["code"] == "CA"
