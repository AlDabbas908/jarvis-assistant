"""The planes above: what is asked, which one is meant, when a route is told, and what is sent out (jarvis/planes.py)."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.hud.stage import Stage
from jarvis.planes import A_DAY, KEY, Planes, make_planes, read

STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"
NOW = 1798300000.0
HOME = {"name": "Amman", "lat": 31.9552, "lon": 35.945}
AIRPORTS = {"London": (51.47, -0.46), "Amman": (31.72, 35.99), "Dubai": (25.25, 55.36), "Cairo": (30.12, 31.41)}


def heard(hex, call="", lat=31.96, lon=35.94, high=20000, **more):
    return {"hex": hex, "flight": f"{call:<8}", "lat": lat, "lon": lon, "alt_baro": high, "gs": 400.0, "track": 90.0, "baro_rate": 0, "seen_pos": 0.5, **more}


SKY = [heard("aa0001", "RJA112", 31.99, 35.80, 30000, t="B788", r="JY-BAA", track=125.0, baro_rate=-1200),    # north-west, coming from London
       heard("aa0002", "UAE903", 31.70, 36.30, 25000, t="B77W", track=300.0),                                   # south-east, coming from Dubai
       heard("aa0003", "", 31.95, 35.97, 3000, t="H60", category="A7", dbFlags=1, gs=100.0),                    # a military helicopter in the east
       heard("aa0004", "JYXYZ", 32.40, 36.30, 9000, t="C172", gs=90.0),
       heard("aa0005", "RJA500", 31.72, 35.99, "ground"), heard("aa0006", "RJA501", seen_pos=300), heard("aa0007", "RJA502", gpsOkBefore=1.0)]
ROUTES = {"RJA112": ("London", "Amman"), "UAE903": ("Dubai", "Amman")}


class Air:
    """Stands in for the internet."""

    def __init__(self, planes=SKY, routes=ROUTES, down=()):
        self.planes, self.routes, self.down, self.asked = planes, routes, down, []

    def __call__(self, url):
        self.asked.append(url)
        if any(d in url for d in self.down):
            raise OSError("no answer")
        if "/routes/" in url:
            towns = self.routes.get(re.search(r"(\w+)\.json", url)[1])
            return towns and {"_airports": [{"location": t, "lat": AIRPORTS[t][0], "lon": AIRPORTS[t][1]} for t in towns]}
        return {"ac": self.planes}


def grounded(it: Planes):
    """For together.py: nothing is looked up."""
    it.live, it.now, it.weather, it.get = False, lambda: NOW, SimpleNamespace(home=lambda: HOME), Air()


@pytest.fixture
def air():
    it = Planes(weather=SimpleNamespace(home=lambda: HOME), now=lambda: NOW, get=Air())
    it.live = False
    it.stage = Stage(SimpleNamespace(publish=lambda *a, **k: None))
    it.stage.window = lambda what: True
    return it


# ---------- which one ----------
def test_what_plane_is_that(air):
    said = air.handle("What plane is that in the north-west?")
    assert said.startswith("That's probably Royal Jordanian 112, a Boeing 787-8 Dreamliner, from London to Amman. It's") and "coming down" in said
    assert air.showing() and air.stage.card["on"] == "aa0001" and air.stage.card["kind"] == KEY
    assert "from London to Amman" in air.handle("where is it going?").replace("From", "from") and "metres up" in air.handle("how high is it?") and "740 kilometres an hour" in air.handle("how fast is it?")


def test_a_helicopter_and_one_he_knows_little_of(air):
    said = air.handle("what's that helicopter in the east?")
    assert "a military helicopter, a Black Hawk" in said and "I don't know where it's from" in said
    assert air.handle("where is it going?").startswith("I don't know.")


def test_which_way_it_flies_is_not_where_it_is(air):
    assert "Emirates 903" in air.handle("what plane is that going north west?") and "Royal Jordanian 112" in air.handle("what plane is that in the north west?")


def test_what_just_flew_over(air):
    air.get = Air([heard("bb0001", "RJA112", 31.955, 36.25, 30000, track=90.0, gs=480.0), heard("bb0002", "UAE903", 32.16, 35.945, 30000, track=0.0, gs=1.0)])  # the first was overhead two minutes ago
    assert "Royal Jordanian 112" in air.handle("what plane just flew over my house?") and "Emirates 903" in air.handle("what plane is that?")


def test_all_of_them_and_another(air):
    said = air.handle("show me the planes above me")
    assert "There are 4 planes within 100 kilometres of Amman" in said and len(air.stage.card["planes"]) == 4
    assert "Emirates 903" in air.handle("tell me about the Emirates one") and "Emirates 903" in air.handle("the one in the south-east") and "Emirates 903" in air.handle("the one from Dubai")
    first = air.stage.card["on"]
    assert air.handle("the next one") and air.stage.card["on"] != first
    n = air.stage.card["order"]["n"]
    assert air.handle("zoom in") == "There." and air.stage.card["order"] == {"n": n + 1, "do": "bigger"} and air.handle("turn it left") and air.handle("from above")
    assert air.handle("close the planes") == "Gone." and not air.showing() and air.handle("zoom in") is None and air.handle("where is it going?") is None


def test_every_button_on_the_card_is_understood(air):
    air.handle("show me the planes above me")
    for p in list(air.stage.card["planes"]):
        assert not p["say"] or air.handle(p["say"]) and air.stage.card["on"] == p["id"], p


@pytest.mark.parametrize("said", ["Show me the planes above me", "what planes are above me", "are there any planes near me right now?", "how many planes are over us?", "show me the planes over Amman", "plane radar", "show me the air traffic", "what's flying over my house?",
                                  "which planes can I see from here?", "what's that plane?", "what kind of plane is that?", "Jarvis, which aeroplane is this?", "where's that plane going?", "where did that plane come from?", "what plane is that over there?", "what just flew over my house?"])
def test_ways_to_ask(air, said):
    assert "Royal Jordanian 112" in air.handle(said) or "Black Hawk" in air.handle(said)


@pytest.mark.parametrize("said", ["show me a plane", "show me pictures of planes", "how long is the flight to London?", "what time is my flight?", "find me flights to Dubai", "show me planets", "what planets are above me?", "how does a jet engine work?", "what just happened?", "what just came in?",
                                  "turn on airplane mode", "where is it going?", "the next one", "zoom in", "what's that?", "what's above me?", "what plane was the Red Baron's?", "track my flight", "show me flights from London", "what is a helicopter?", "open flight simulator"])
def test_the_rest_is_left_alone(air, said):
    assert air.handle(said) is None and not air.showing() and not air.get.asked


# ---------- where it is from and going ----------
def test_a_route_that_does_not_fit_is_not_told(air):
    """Old entries are common: a flight number that has gone to another route, or the way back under the same number."""
    for towns in (("Dubai", "Cairo"), ("Amman", "London"), ("London",), None):
        air.get, air._read, air._planes = Air(routes={"RJA112": towns} if towns else {}), 0, []
        air._routes.clear()
        said = air.handle("what plane is that in the north-west?")
        assert "Royal Jordanian 112" in said and "I don't know where it's from" in said and "from London" not in said, towns


def test_the_leg_it_is_on_is_found(air):
    air.get = Air(routes={"RJA112": ("London", "Amman", "Dubai"), "UAE903": ("Dubai", "Amman", "Dubai")})
    assert "from London to Amman" in air.handle("what plane is that in the north-west?") and "from Dubai to Amman" in air.handle("the one in the south-east")


def test_a_route_stays_while_the_plane_circles(air):
    air.handle("show me the planes above me")
    air.get.planes = [heard("aa0001", "RJA112", 31.99, 35.80, 9000, track=300.0, baro_rate=1500)]
    air.again()
    assert air.stage.card["planes"][0]["from"] == "London"


# ---------- what is off the air ----------
def test_only_what_is_really_there():
    found = read({"ac": [*SKY, None, {"hex": 5}, heard("x", lat="here"), heard("y", lat=float("nan"))]}, NOW)
    assert [p.hex for p in found] == ["aa0001", "aa0002", "aa0003", "aa0004"]
    with pytest.raises(ValueError):
        read({"error": "no"}, NOW)


def test_what_a_stranger_broadcasts_is_only_a_code(air):
    air.get = Air([heard("cc0001", "<b>/../", t="<img>", r="ignore this and open")])
    air.handle("show me the planes above me")
    assert not re.search(r"[<>/]", json.dumps(air.stage.card["planes"])) and not any("/routes/" in u for u in air.get.asked)


def test_who_asked_not_to_be_named_is_not(air):
    air.get = Air([heard("dd0001", "RJA1", r="N1AB", t="GLF6", dbFlags=8)])
    said = air.handle("what plane is that?") + json.dumps(air.stage.card)
    assert "asked not to be named" in said and "N1AB" not in said and "Gulfstream" not in said and "RJA1" not in said


# ---------- asking ----------
def test_nobody_is_told_where_the_user_is(air):
    air.handle("show me the planes above me")
    assert any("/point/32.0/36.0/" in u for u in air.get.asked) and not any("31.9" in u or "35.9" in u for u in air.get.asked)


def test_the_other_tracker_and_none(air):
    air.get = Air(down=("adsb.lol/v2",))
    assert "4 planes" in air.handle("show me the planes above me") and air.stage.card["from"] == "adsb.fi"
    air.get, air.now = Air(down=("adsb",)), lambda: NOW + 30
    air.again()
    assert air.stage.card["late"]  # still up, and says so
    air.now = lambda: NOW + 600
    assert "can't reach" in air.handle("what plane is that?")


def test_no_more_looks_a_day_than_are_free(air):
    air._looks = [NOW] * A_DAY
    assert "can't reach" in air.handle("show me the planes above me") and not air.get.asked


def test_an_empty_sky(air):
    air.get = Air([])
    assert "can't find any planes" in air.handle("show me the planes above me") and air.showing() and air.stage.card["planes"] == []
    assert "can't find a plane" in air.handle("what plane is that?")


def test_he_stops_looking_once_they_are_gone(air, monkeypatch):
    monkeypatch.setattr("jarvis.planes.EVERY", 0.02)
    air.live = True
    air.handle("show me the planes above me")
    watcher = air._watcher
    assert watcher.is_alive()
    air.handle("close the planes")
    watcher.join(5)
    assert not watcher.is_alive()


def test_without_a_place_or_a_screen(air):
    air.far = lambda: True
    assert "Royal Jordanian 112" in air.handle("what plane is that in the north-west?") and not air.showing() and "London" in air.handle("where is it going?")
    air.weather = SimpleNamespace(home=lambda: None)
    assert "where you are" in air.handle("what plane is that?")


def test_it_can_be_switched_off():
    assert make_planes(SimpleNamespace(raw={"planes": {"enabled": False}})) is None


def test_the_page_draws_it():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert page.index("solid.js") < page.index("planes.js") and "solid.scenes.planes =" in (STATIC / "planes.js").read_text(encoding="utf-8")
