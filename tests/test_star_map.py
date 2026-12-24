"""The user's notes as stars on the HUD: what the map holds, when it is up, and which notes light up."""
import json
import urllib.request

import pytest

from jarvis.config import load_config
from jarvis.hud import EventBus, Hud
from jarvis.hud.stage import Stage
from jarvis.star_map import MOST_LINKS, StarMap, star_id
from jarvis.vault_index import Library
from tests.test_vaults import jarvis, library, pool, put, say  # noqa: F401

Q = "What do my notes say about ionic bonding?"


def shown(library, *replies, **kw):
    brain, model, pc = jarvis(library, *replies)
    stage = Stage(EventBus(), window=lambda what: False, **kw)
    brain.show_on(stage)
    return brain, stage, model


def names(stage):
    return [n["name"] for n in stage.snapshot()["sky"]["used"]]


def test_a_star_for_each_note_he_can_answer_from(library):
    sky = StarMap(library).picture()["vaults"]
    assert [v["name"] for v in sky] == ["Chemistry", "Economics"]
    ids = {s[0] for v in sky for s in v["stars"]}
    chem = library.folders[0] / "Chemistry" / "Chemistry"
    assert star_id(str(chem / "Topics" / "Structure 2 - Models of Bonding.md")) in ids
    for hidden in ("Work/Ryan - Ionic bonding.md", "Topics/Shared.md", "Past Papers/2019/Paper 1.md", "Course Files/Broken.docx"):
        assert star_id(str(chem / hidden)) not in ids
    assert all(abs(x) <= 1 and abs(y) <= 1 for v in sky for _, x, y, _ in v["stars"])
    assert "Ryan" not in json.dumps(sky) and "Bonding" not in json.dumps(sky)  # places, not names


def test_lines_are_the_links_between_notes(library):
    topics = library.folders[0] / "Chemistry" / "Chemistry" / "Topics"
    put(topics / "Lattice.md", "The lattice is a regular arrangement of ions held together, see [[Topics/Metals#Bonding|metals]] and [[Lattice]].")
    put(topics / "Metals.md", "Metals are held together by a sea of electrons between their ions.")
    library.update()
    chem = StarMap(library).picture()["vaults"][0]
    at = {s[0]: i for i, s in enumerate(chem["stars"])}
    a, b = at[star_id(str(topics / "Lattice.md"))], at[star_id(str(topics / "Metals.md"))]
    assert (min(a, b), max(a, b)) in chem["links"]
    count = [sum(i in link for link in chem["links"]) for i in range(len(at))]
    assert max(count) <= MOST_LINKS and all(i != j for i, j in chem["links"])


def test_an_index_from_before_the_stars_gets_its_links_without_reading_everything_again(library):
    topics = library.folders[0] / "Chemistry" / "Chemistry" / "Topics"
    put(topics / "Lattice.md", "The lattice is a regular arrangement of ions held together, see [[Metals]].")
    put(topics / "Metals.md", "Metals are held together by a sea of electrons between their ions.")
    library.update()
    db = library._open(write=True)
    db.execute("DROP TABLE links")
    db.close()
    assert StarMap(library).picture()["vaults"]  # there meanwhile, without lines
    assert library.update()["read"] == 0
    assert any(v["links"] for v in StarMap(library).picture()["vaults"])


def test_the_map_is_made_again_only_after_a_change(library):
    sky = StarMap(library)
    first = sky.picture()
    assert sky.picture() is first
    put(library.folders[0] / "Economics" / "Economics" / "Units" / "Tariffs.md", "A tariff is a tax on imports, and it raises the domestic price.")
    library.update()
    again = sky.picture()
    assert again is not first and len(again["vaults"][1]["stars"]) == len(first["vaults"][1]["stars"]) + 1


def test_only_the_notes_the_answer_used_light_up(library):
    brain, stage, model = shown(library, "The textbook says it, and your note agrees. [[source: 2, 1]]")
    seen = []
    ask = brain.vault.watch
    brain.vault.watch = lambda what, passages=(): (ask(what, passages), seen.append(stage.snapshot()["sky"]))
    r = say(brain, Q)
    assert r.text == "The textbook says it, and your note agrees."
    assert seen[0] == {"used": None}  # the sky is there while he thinks, with nothing lit
    first, second = brain.vault.sources[:2]
    assert [n["id"] for n in seen[1]["used"]] == list(dict.fromkeys([star_id(first.path), star_id(second.path)]))
    stage.begin("what's the time")
    assert stage.snapshot()["sky"] is None


@pytest.mark.parametrize("end", ["[[source: 0]]", "", "[[source: 40]]"])
def test_nothing_lights_up_when_no_note_was_used_or_he_did_not_say(library, end):
    brain, stage, _ = shown(library, f"Your notes don't cover that. {end}")
    say(brain, Q)
    assert names(stage) == []


def test_which_note_lights_it_up(library):
    brain, stage, model = shown(library)
    say(brain, "Which note covers elasticity of demand?")
    assert names(stage) == ["Elasticities"] and not model.prompts


def test_asked_for_and_sent_away(library):
    brain, stage, _ = shown(library, "It says so. [[source: 1]]")
    stage.show("weather")
    r = say(brain, "Show my notes as stars")
    assert r.details["local"] == "display" and stage.snapshot()["sky"] == {"used": None} and not stage.open
    stage.begin(Q)
    say(brain, Q)
    assert len(names(stage)) == 1
    stage.begin("thanks")
    assert stage.snapshot()["sky"] == {"used": None}  # asked for, so it stays, with nothing lit
    assert say(brain, "Hide the stars").text == "Gone." and stage.snapshot()["sky"] is None
    stage.show_stars()
    stage.command("clear the screen")
    assert stage.snapshot()["sky"] is None
    assert stage.act("show stars") and stage.sky["by"] == "user"


@pytest.mark.parametrize("text", ["show me my star map", "bring up the star map", "show my vaults as constellations", "Jarvis, show me my notes as a star map", "show me the stars"])
def test_ways_to_ask(library, text):
    _, stage, _ = shown(library)
    assert stage.command(text) and stage.sky


@pytest.mark.parametrize("text", ["show me my notes", "show my notes on stars", "what do my notes say about stars", "show me star wars", "open my vault"])
def test_not_the_star_map(library, text):
    _, stage, _ = shown(library)
    stage.command(text)
    assert stage.sky is None


def test_it_stays_out_of_the_way(library):
    brain, stage, _ = shown(library, *["It says so. [[source: 1]]"] * 4)
    stage.show("weather")  # opened by the user
    say(brain, Q)
    assert stage.sky is None and "weather" in stage.open
    stage.hide()
    stage.put_up("Old list", "- one")  # his own, from before
    say(brain, Q)
    assert stage.sky and not stage.open
    stage.put_up("New list", "- two")
    assert stage.sky is None
    stage.hide()
    stage.star_answers = False
    say(brain, Q)
    assert stage.sky is None


def test_sent_away_while_he_thinks_it_does_not_come_back(library):
    _, stage, _ = shown(library)
    stage.watch_notes("look")
    stage.hide()
    stage.watch_notes("used", library.search("ionic bonding"))
    assert stage.sky is None


def test_no_notes_yet(tmp_path):
    lib = Library(tmp_path / "none.db", [tmp_path])
    stage = Stage(EventBus(), window=lambda what: False)
    assert stage.command("show my notes as stars") is None  # no folder of notes at all
    stage.stars = StarMap(lib).picture
    assert "haven't read your notes yet" in stage.command("show my notes as stars") and stage.sky is None


def test_the_page_gets_the_map(library):
    cfg = load_config()
    cfg.raw["hud"] = {**(cfg.raw.get("hud") or {}), "stars": False}
    hud = Hud(cfg, port=0)
    url = hud.start(open_window=False)
    try:
        assert json.loads(urllib.request.urlopen(url + "api/stars").read()) == {"vaults": []} and hud.stage.star_answers is False
        hud.stage.stars = StarMap(library).picture
        assert len(json.loads(urllib.request.urlopen(url + "api/stars").read())["vaults"]) == 2
        assert b"sky.js" in urllib.request.urlopen(url).read()
    finally:
        hud.stop()
