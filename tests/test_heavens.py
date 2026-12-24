"""The sky over the house: where things are, what is asked about it, and what goes up (jarvis/heavens.py, jarvis/sky_places.py)."""
import json
import math
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.heavens import KEY, Heavens, _clock, _day, make_heavens
from jarvis.hud.stage import Stage
from jarvis.sky_places import PLANETS, Spot, Track, in_sunlight, moon, moon_lit, passes, planet, sun, toward

STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"
AMMAN = Spot(31.95, 35.93)
EVENING = 1798049292.0  # 23 December 2026, 18:08 UTC: nine in the evening in Amman, with a full Moon
SEEN = {  # which way and how high, worked out with astropy
    1798063692: {"sun": (42.26, -78.83), "moon": (246.01, 79.79), "Mercury": (61.46, -75.88), "Venus": (83.74, -35.55), "Mars": (95.9, 30.44), "Jupiter": (100.92, 41.7), "Saturn": (271.85, -1.24), "Sirius": (178.53, 41.29)},
    1812000000: {"sun": (82.85, 33.35), "moon": (94.62, 53.34), "Mercury": (70.2, 14.83), "Venus": (99.17, 47.77), "Mars": (36.52, -41.0), "Jupiter": (48.42, -26.57), "Saturn": (145.55, 61.17), "Sirius": (102.24, -12.25)},
    1830000000: {"sun": (231.16, 13.39), "moon": (224.35, 17.38), "Mercury": (222.84, 18.96), "Venus": (202.13, 35.61), "Mars": (216.64, 26.19), "Jupiter": (320.32, -48.28), "Saturn": (110.02, 38.46), "Sirius": (84.36, -41.5)},
}
STATION = """02:40 -4964.33 -2047.09 4150.46 -0.41538 -6.65984 -3.77711
02:44 -4881.80 -3551.33 3103.26 1.09914 -5.79864 -4.89606
02:48 -4443.10 -4796.47 1829.03 2.53434 -4.51383 -5.65733
02:52 -3680.13 -5691.55 420.94 3.78475 -2.89951 -6.00466
02:56 -2648.61 -6171.33 -1017.96 4.75848 -1.07451 -5.91255
03:00 -1423.96 -6201.20 -2382.44 5.38437 0.82666 -5.38853
03:04 -95.60 -5779.61 -3573.00 5.61759 2.66465 -4.47229
03:08 1239.74 -4937.96 -4503.16 5.44249 4.30586 -3.23204
03:12 2485.17 -3738.04 -5105.70 4.87312 5.63224 -1.75885
03:16 3550.59 -2267.31 -5337.31 3.95159 6.54920 -0.15972
03:20 4359.05 -632.47 -5181.51 2.74462 6.99170 1.45008
03:24 4852.07 1048.13 -4649.70 1.33887 6.92825 2.95480
03:28 4993.85 2652.84 -3780.33 -0.16484 6.36298 4.24595
03:32 4773.78 4065.32 -2636.29 -1.65820 5.33580 5.22977
03:36 4207.42 5182.87 -1300.48 -3.03294 3.92013 5.83406
03:40 3335.52 5924.03 130.02 -4.18871 2.21824 6.01388
03:44 2221.20 6234.60 1551.03 -5.04076 0.35388 5.75534
03:48 945.34 6091.78 2858.91 -5.52643 -1.53679 5.07693
03:52 -399.26 5505.90 3958.26 -5.61021 -3.31576 4.02824
03:56 -1714.84 4519.56 4768.91 -5.28600 -4.85355 2.68578
04:00 -2905.70 3204.50 5231.72 -4.57725 -6.03841 1.14729
04:04 -3885.19 1656.33 5312.86 -3.53522 -6.78425 -0.47537
04:08 -4581.92 -12.37 5006.24 -2.23521 -7.03661 -2.06431
04:12 -4944.94 -1680.14 4333.98 -0.77124 -6.77646 -3.50374
04:16 -4947.50 -3225.42 3344.90 0.75025 -6.02189 -4.68815
04:20 -4589.13 -4535.37 2111.12 2.21798 -4.82741 -5.53024
04:24 -3895.83 -5514.30 722.83 3.52410 -3.28038 -5.96772
04:28 -2918.22 -6090.81 -718.36 4.57261 -1.49469 -5.96845
04:32 -1727.79 -6223.16 -2107.04 5.28681 0.39810 -5.53297
04:36 -411.50 -5902.28 -3341.86 5.61520 2.25903 -4.69438
04:40 934.74 -5152.26 -4333.04 5.53511 3.95252 -3.51533
04:44 2213.18 -4028.30 -5008.88 5.05379 5.35648 -2.08266
04:48 3331.27 -2612.41 -5320.74 4.20713 6.37065 -0.50064
04:52 4208.24 -1007.41 -5246.36 3.05664 6.92304 1.11657
04:56 4780.72 670.47 -4791.29 1.68502 6.97443 2.65267
05:00 5007.20 2299.82 -3988.46 0.19059 6.52087 3.99703
05:04 4870.98 3762.56 -2895.90 -1.31916 5.59426 5.05222
05:08 4381.53 4952.42 -1592.77 -2.73496 4.26066 5.74101
05:12 3574.01 5782.74 -173.70 -3.95361 2.61616 6.01233
05:16 2506.77 6192.83 1258.01 -4.88582 0.78025 5.84557
05:20 1257.27 6152.64 2597.98 -5.46313 -1.11319 5.25245"""  # NASA's positions and speeds for 28 December 2026, with a pass over Amman at 04:10 UTC
FILE = "COMMENT Source: NASA\n" + "\n".join(f"2026-12-28T{line.replace(' ', ':00.000 ', 1)}" for line in STATION.splitlines())
MONDAY = datetime.fromisoformat("2026-12-28T03:00:00+00:00").timestamp()


def offline(url):
    raise OSError("no internet")


def nowhere(h: Heavens):
    """For together.py: one evening in Amman, and nothing is looked up."""
    h.now, h.get, h.folder, h.weather = lambda: EVENING, offline, None, None


@pytest.fixture
def sky():
    h = Heavens(now=lambda: EVENING, get=offline)
    h.stage = Stage(SimpleNamespace(publish=lambda *a, **k: None))
    h.stage.window = lambda what: True
    return h


def apart(a, b):
    """Degrees between two places in the sky."""
    (w1, h1), (w2, h2) = [tuple(math.radians(x) for x in p) for p in (a, b)]
    return math.degrees(math.acos(min(1, math.sin(h1) * math.sin(h2) + math.cos(h1) * math.cos(h2) * math.cos(w1 - w2))))


# ---------- where things are ----------
@pytest.mark.parametrize("t", SEEN)
def test_everything_is_where_astronomers_have_it(t):
    for name, there in SEEN[t].items():
        v = sun(t) if name == "sun" else AMMAN.near(moon(t), t) if name == "moon" else toward(101.2872, -16.7161) if name == "Sirius" else planet(name, t)[0]
        assert apart(AMMAN.look(v, t), there) < 0.1, name  # the Moon is half a degree wide
    assert set(PLANETS) <= set(SEEN[t])


def test_the_moon_is_full_when_it_is():
    lit, growing = moon_lit(EVENING)
    assert lit > 0.99 and growing
    assert moon_lit(EVENING + 5 * 86400)[1] is False and moon_lit(EVENING + 15 * 86400)[0] < 0.02


def test_the_station_crosses_once_that_morning():
    track = Track(FILE)
    found = passes(track, AMMAN, MONDAY)
    assert len(found) == 1
    top = max(found[0], key=lambda p: p[2])
    assert datetime.fromtimestamp(found[0][0][0], tz=None).minute == 10 and 20 < top[2] < 22 and 35 < top[1] < 42
    assert all(in_sunlight(track.at(p[0]), p[0]) for p in found[0]) and track.at(MONDAY - 86400) is None
    with pytest.raises(ValueError):
        Track("<html>Not here</html>")


# ---------- what is asked ----------
def test_what_is_that_bright_star(sky):
    assert "which way" in sky.handle("what's that bright star?").lower()
    said = sky.handle("south east")
    assert "Sirius" in said and sky.showing() and sky.stage.card["find"]["name"] == "Sirius"
    assert "Sirius" in sky.handle("I'm facing south-east, what's that bright star?")
    assert "Jupiter" not in said  # it isn't up yet


def test_the_way_you_face_is_remembered(sky):
    sky.handle("show me tonight's sky facing north")
    assert sky.stage.card["look"]["way"] < 1 and "Sirius" in (sky.handle("I'm facing south-east") + sky.handle("what's that bright star?"))


def test_in_daylight_he_says_so(sky):
    sky.now = lambda: EVENING - 9 * 3600
    assert "light" in sky.handle("what's that bright star in the south?")


def test_where_and_when(sky):
    said = sky.handle("where is Jupiter tonight?")
    assert "isn't up now" in said and "east" in said and sky.stage.card["find"]["name"] == "Jupiter"
    assert "rises at" in sky.handle("when does Venus rise?") and "Moon" in sky.handle("what phase is the moon in?")
    assert "south-west" in sky.handle("where is Saturn?") and "never" in sky.handle("where is Acrux in the sky?")
    assert "north" in sky.handle("where's the north star?")


def test_the_view_is_turned(sky):
    sky.handle("show me tonight's sky")
    way, n = sky.stage.card["look"]["way"], sky.stage.card.get("order", {"n": 0})["n"]
    assert sky.handle("look left") and sky.stage.card["order"] == {"n": n + 1, "do": "left"} and sky._way == pytest.approx((way - 45) % 360, abs=0.1)
    assert sky.handle("zoom in") and sky.stage.card["order"]["do"] == "bigger"
    assert "midnight" in sky.handle("what about at midnight?") and sky.stage.card["at"] > EVENING
    assert sky.handle("back to now") and sky.stage.card.get("at") is None
    assert sky.handle("close the sky") == "Gone." and not sky.showing() and sky.handle("look left") is None


def test_the_space_station(sky, tmp_path):
    asked = []
    sky.now, sky.folder, sky.get = lambda: MONDAY, tmp_path, lambda url: asked.append(url) or FILE
    said = sky.handle("when can I see the space station?")
    begins = passes(Track(FILE), AMMAN, MONDAY)[0][0][0]
    assert _clock(begins) in said and "north" in said and len(sky.stage.card["path"]["marks"]) == 3
    sky.get = offline
    again = Heavens(tmp_path, now=lambda: MONDAY, get=offline)  # NASA's file was kept
    assert _clock(begins) in again.handle("when can I see the space station?") and asked == [asked[0]] and "nasa" in asked[0]
    again = Heavens(None, now=lambda: MONDAY, get=offline)
    assert "can't reach NASA" in again.handle("when can I see the ISS?")


@pytest.mark.parametrize("said", ["show me the stars", "show my notes as stars", "play some jazz", "where's Omar?", "where is Leo?", "what's on tonight?", "is Omar up?", "look left", "zoom in", "south east", "what's that?",
                                  "show me the space station", "show me a model of the space station", "show me Saturn in 3D", "what's the weather tonight?", "where is my chemistry IA?", "open Orion", "when does my alarm go up?"])
def test_the_rest_is_left_alone(sky, said):
    assert sky.handle(said) is None and not sky.showing()


def test_from_the_phone_he_only_tells(sky):
    sky.far = lambda: True
    assert "Sirius" in sky.handle("what's that bright star in the south-east?") and "Here's" not in sky.handle("show me tonight's sky") and not sky.showing()


def test_the_home_the_weather_is_for(sky):
    sky.weather = SimpleNamespace(home=lambda: {"name": "Sydney", "lat": -33.87, "lon": 151.2}, latest=lambda: None)
    sky.now = lambda: EVENING - 7 * 3600  # evening there
    assert "never" not in sky.handle("where is Acrux in the sky?") and "Sydney" in sky.handle("show me tonight's sky")


def test_far_north_in_summer(sky):
    noon = 1813572000.0  # 21 June 2027
    sky.now = lambda: noon
    sky.weather = SimpleNamespace(home=lambda: {"name": "Stockholm", "lat": 59.33, "lon": 18.07}, latest=lambda: None)
    said = sky.handle("show me tonight's sky")  # the Sun goes only seven degrees down
    assert "once it's dark" in said and sky.stage.card["at"] > noon + 8 * 3600
    sky.weather = SimpleNamespace(home=lambda: {"name": "Tromsø", "lat": 69.65, "lon": 18.96}, latest=lambda: None)
    assert "doesn't get dark" in sky.handle("show me tonight's sky") and "doesn't get dark" in sky.handle("what's that bright star?")
    assert "never" not in sky.handle("when does the moon rise?")  # it does, in a few days
    assert "daylight" not in sky.handle("where is the moon?")


def test_without_knowing_where_the_user_is_nothing_is_told_as_theirs(sky):
    sky.weather = SimpleNamespace(home=lambda: None, latest=lambda: None)
    for said in ("show me tonight's sky", "where is Jupiter?", "when does the moon set?"):
        assert "where you are" in sky.handle(said) and not sky.showing()
    assert sky.handle("where's my bag?") is None and sky.handle("what's the weather at 5 pm?") is None
    assert sky.handle("when is the next full moon?").startswith("The next full moon is")


def test_the_users_own_town_can_be_named(sky):
    sky.weather = SimpleNamespace(home=lambda: {"name": "São Paulo", "lat": -23.55, "lon": -46.63}, latest=lambda: None)
    assert "São Paulo" in sky.handle("show me the sky over São Paulo") and "São Paulo" in sky.handle("What planets can I see from Sao Paulo tonight?")
    assert sky.handle("show me the sky over Paris") is None


def test_days_are_said_as_people_do():
    assert _day(EVENING, EVENING).strip() in ("", "today", "tonight") and "tomorrow" in _day(EVENING + 86400, EVENING)
    noon = datetime(2026, 12, 23, 12).timestamp()
    assert _day(noon + 12 * 3600, noon) == "" and _day(noon + 36 * 3600, noon) == "tomorrow "  # "from about midnight" is tonight's


def test_it_can_be_switched_off(tmp_path):
    cfg = SimpleNamespace(raw={"heavens": {"enabled": False}}, codex={}, path=Path)
    assert make_heavens(cfg) is None


# ---------- the page ----------
def test_the_stars_he_draws():
    w = json.loads((STATIC / "heavens.json").read_text(encoding="utf-8"))
    assert (STATIC / "heavens-LICENSE.txt").read_text(encoding="utf-8").count("Redistribution") >= 1
    assert "Sirius" in json.dumps(w) and "Orion" in json.dumps(w) and len(json.dumps(w)) < 120_000
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert page.index("solid.js") < page.index("heavens.js") and re.search(rf"solid\.scenes\.{KEY} =", (STATIC / "heavens.js").read_text(encoding="utf-8"))
