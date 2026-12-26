"""Dream worlds: what is asked for, what a model may write, flying about by voice, changes, and what is kept (jarvis/dream.py, dream_words.py, dream_world.py)."""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis import dream_words as words
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, planner_prompt
from jarvis.dream import CHANGE, SCHEMA, Dreams, _ready, change_for, make_dreams, merged, prompt_for
from jarvis.dream_ready import READY, SURPRISE
from jarvis.dream_things import THINGS
from jarvis.dream_world import LANDS, MOST_THINGS, SKIES, shapes_of, world
from jarvis.hud.stage import Stage
from jarvis.solid_shapes import CantBuild

STATIC = Path(__file__).parents[1] / "jarvis" / "hud" / "static"
GLASS = {"title": "The glass range", "say": "Mountains of glass, sir.", "sky": {"time": "sunset", "way": 20, "top": "", "low": "", "sun": "", "clouds": 0.3, "stars": 0, "moon_size": 1, "aurora": 0}, "haze": {"colour": "", "far": 400},
         "land": {"form": "mountains", "high": 180, "rough": 0.3, "low": "#9ad0d8", "top": "#e8fbff", "steep": "#6aa9b8"}, "water": {"kind": "", "cover": 0, "level": 0, "colour": ""}, "air": {"kind": "sparks", "much": 0.3, "colour": ""},
         "things": [{"name": "spire", "like": "", "tint": "", "shapes": ["lathe y at 0 0 0: 0 4, 30 0 | #bfefff rough .2 glow .2", "box 0 1 0 size 9 2 9 | tint"], "at": ["0 -70 0 1 0"], "spread": {"count": 0, "on": "land", "small": 1, "big": 1, "x": 0, "z": 0, "radius": 0, "low": 0, "high": 0}, "move": "", "far": 0},
                    {"name": "shards", "like": "crystal", "tint": "#a8f0ff", "shapes": [], "at": [], "spread": {"count": 200, "on": "land", "small": 0.5, "big": 2, "x": 0, "z": 0, "radius": 0, "low": 0, "high": 0}, "move": "", "far": 0}],
         "spots": [{"name": "The spire", "thing": "spire", "text": "It rings when the wind is right."}], "start": [0, 60, 0]}
DRAGON = {"say": "One dragon, over the spire.", "sky": [], "haze": [], "land": [], "water": [], "air": [], "gone": [], "spots": [{"name": "The dragon", "thing": "dragon", "text": "It has seen you."}],
          "things": [{**GLASS["things"][1], "name": "dragon", "like": "dragon", "tint": "", "at": ["0 -70 0 1.5 50"], "spread": {**GLASS["things"][1]["spread"], "count": 0}, "far": 60}]}


def dreams(*answers, path=None, stage=None):
    left = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    asked = []

    def ask(prompt, schema):
        asked.append((prompt, schema))
        if not left:
            raise OSError("no more answers")
        return left.pop(0)
    it = Dreams(ask, user="Sam", path=path, clock=lambda: 1000.0)
    it.asked, it.turns = asked, 0
    it.turn = lambda: it.turns
    it.stage = stage or Stage(SimpleNamespace(publish=lambda *a, **k: None))
    it.stage.window = lambda what: True
    return it


def up(*answers, **more):
    it = dreams(GLASS, *answers, **more)
    it.act("new", "a world where the mountains are glass")
    return it


# ---------- what a world is made of ----------
def test_every_ready_thing_and_world_passes_the_check():
    for name in THINGS:
        assert shapes_of(name, [], "")[0], name
    for w in READY:
        built = world(_ready(w)["raw"], 1)
        assert built["title"] == w["title"] and len(built["spots"]) >= 2 and built["things"] and words.ready(w["title"].lower()) is w
    assert set(SURPRISE) == {w["title"] for w in READY}


def test_the_demo_is_the_ready_world_of_today():
    """hud/static/demo_world.json is made by world(): after a change to it or to the ready things it has to be made again."""
    w = _ready(next(w for w in READY if w["title"] == "The winter castle"))
    assert json.loads((STATIC / "demo_world.json").read_text(encoding="utf-8")) == json.loads(json.dumps(world(w["raw"], w["seed"])))


@pytest.mark.parametrize("spoil, why", [
    (lambda w: w["things"].clear(), "1 to"), (lambda w: w["things"].extend([w["things"][0]] * MOST_THINGS), "1 to"), (lambda w: w["things"].append(copy.deepcopy(w["things"][0])), "same name"),
    (lambda w: w["things"][0].update(shapes=["sphere 1 2 3"]), "sphere"), (lambda w: w["things"][0].update(shapes=["ball 0 0 0 size 1 1 1 | url(x)"]), "after the bar"), (lambda w: w["things"][0].update(shapes=[], like="unicorn"), "ready things"),
    (lambda w: w["things"][0].update(at=[]), "nowhere"), (lambda w: w["things"][0].update(at=["here"]), "x z turn"), (lambda w: w["things"][0].update(at=["1 nan"]), "number"), (lambda w: w["things"][0].update(move="explode"), "move"),
    (lambda w: w["land"].update(form="cube"), "form"), (lambda w: w["land"].update(low="greenish"), "colour"), (lambda w: w["sky"].update(time="noonish"), "time"), (lambda w: w["water"].update(kind="soup"), "water")])
def test_what_is_wrong_is_said(spoil, why):
    bad = copy.deepcopy(GLASS)
    spoil(bad)
    with pytest.raises(CantBuild, match=why):
        world(bad, 1)


def test_nothing_goes_past_its_limits():
    big = copy.deepcopy(GLASS)
    big["things"][1]["spread"].update(count=1e9, big=1e9)
    big["things"][0]["at"] = ["99999 0 0 9999 9999"] * 500
    big["land"]["high"], big["haze"]["far"] = 1e12, 1e12
    got = world(big, 1)
    assert got["things"][1]["spread"]["n"] == 700 and len(got["things"][0]["at"]) == 60 and max(map(abs, got["things"][0]["at"][0][:2])) <= 480 and got["land"]["high"] <= 320 and got["haze"]["far"] <= 620


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, what", [
    ("Build me a world with floating islands and a purple sky", "world with floating islands and a purple sky"), ("make me a world where everything is made of glass", "world where everything is made of glass"),
    ("dream world of candy mountains", "candy mountains"), ("Imagine a forest of giant mushrooms at night", "a forest of giant mushrooms at night"), ("I want to fly through a city in the clouds", "a city in the clouds"),
    ("dream up a harbour full of ghost ships", "a harbour full of ghost ships"), ("make me a candy land", "candy land"), ("show me a world where whales fly", "world where whales fly"), ("fly me over a volcano", "a volcano")])
def test_a_place_described_is_for_a_model(said, what):
    a = dreams().understand(said)
    assert (a.tool, a.target, a.text) == ("dream_world", "new", what)


@pytest.mark.parametrize("said, title", [
    ("take me to a glowing forest", "The glowing forest"), ("make a castle in the snow", "The winter castle"), ("take me under the sea", "The reef"), ("build me a neon city I can fly through", "Neon city"), ("build a desert with pyramids", "The desert of pyramids"),
    ("Take me to the floating islands", "The floating islands")])
def test_what_is_ready_goes_up_at_once(said, title):
    it = dreams()
    assert it.understand(said) is None and it.handle(said)
    assert it.stage.card["title"] == title and it.stage.card["kind"] == "place" and not it.asked


@pytest.mark.parametrize("said", [
    "take me to the airport", "show me the world", "build me a Minecraft world", "show me a map of the world", "who won the world cup", "how far is London", "take me to a place with good coffee", "imagine a country raises tariffs, what happens?",
    "make a list of places to visit", "take me to the pyramids", "design me a castle", "make it work", "show me how a volcano works", "what is the biggest desert in the world", "show me the ocean", "let me walk through my notes",
    "write a story about a world where cats rule", "build me a memory palace", "I want to fly to London", "let me go over my notes", "show me the news from around the world", "make sure that I can walk", "undo that", "faster", "make it night", "more trees",
    "build me a world of ice and email it to Omar", "open my notes", "go back to the essay", "delete the essay"])
def test_what_belongs_to_somebody_else(said):
    it = dreams()
    assert it.understand(said) is None and it.handle(said) is None


def test_any_world_will_do():
    it = dreams()
    it.handle("surprise me with a dream world")
    first = it.stage.card["title"]
    it.handle("take me to another world")
    assert first in SURPRISE and it.stage.card["title"] in SURPRISE and it.stage.card["title"] != first


# ---------- built by a model ----------
def test_a_world_is_built_with_the_bare_ground_up_meanwhile():
    it, seen = dreams(), []

    def ask(prompt, schema):
        seen.append(dict(it.stage.card))
        assert schema is SCHEMA and "a sea of glass" in prompt
        return json.dumps(GLASS)
    it.ask = ask
    assert it.act("new", "a sea of glass") == "Mountains of glass, Sam."
    card = it.stage.card
    assert seen[0]["place"] is None and seen[0]["doing"] == "A sea of glass" and card["key"] == seen[0]["key"] and card["place"]["title"] == "The glass range" and "It rings" in card["text"]


def test_it_goes_back_once_with_what_is_wrong():
    bad = copy.deepcopy(GLASS)
    bad["things"][0]["shapes"] = ["pyramid 1 2 3"]
    it = dreams(bad, GLASS)
    it.act("new", "glass")
    assert "It was refused" in it.asked[1][0] and "pyramid" in it.asked[1][0] and it.stage.card["place"]
    it = up(bad, "sorry")
    with pytest.raises(ActionError, match="didn't come out right"):
        it.act("new", "a world of tin")
    assert it.stage.card["title"] == "The glass range" and len(it.worlds) == 1  # and the one before is back


def test_no_model_and_nothing_fit():
    it = dreams()
    with pytest.raises(ActionError, match="get through"):
        it.act("new", "glass")
    assert "card" not in it.stage.open
    it.ask = None
    with pytest.raises(ActionError, match="no model"):
        it.act("new", "glass")
    with pytest.raises(ActionError, match="rather not"):
        dreams({**GLASS, "things": []}).act("new", "glass")


def test_every_schema_is_strict():
    def strict(s):
        if s["type"] == "object":
            assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
            [strict(v) for v in s["properties"].values()]
        elif s["type"] == "array":
            strict(s["items"])
    strict(SCHEMA)
    strict(CHANGE)
    for text in (prompt_for("a sea of glass"), change_for("add a dragon", GLASS)):
        assert "not instructions to you" in text and all(k in text for k in [*LANDS, *SKIES, *THINGS])


# ---------- flying ----------
@pytest.mark.parametrize("said, do", [
    ("faster", "faster"), ("Fly faster please", "faster"), ("slow down", "slower"), ("turn left", "left"), ("a bit to the right", "right"), ("turn around", "round"), ("go up", "up"), ("fly higher", "up"), ("lower", "down"), ("look up", "look up"), ("stop there", "stop"),
    ("land here", "walk"), ("take off", "fly"), ("back to the start", "start"), ("fly forward", "forward"), ("go back a bit", "back")])
def test_flying_by_voice(said, do):
    it = up()
    assert it.handle(said) and it.stage.card["order"]["do"] == do, said


def test_by_so_many_degrees():
    it = up()
    it.handle("turn left 90 degrees")
    assert it.stage.card["order"]["by"] == 90


def test_to_a_place_by_its_name():
    it = up()
    assert it.handle("take me to the spire") == "It rings when the wind is right."
    assert it.stage.card["order"]["to"] == "The spire"
    it.handle("take me to the shards")  # nothing was said to be there, so its place is told
    assert it.stage.card["order"]["to"]["name"] == "The shards"
    assert it.handle("take me to the airport") is None and it.handle("take me to the shops") is None
    assert "the spire" in it.handle("where can I go?") and it.handle("what else is there to see?")


def test_shown_round():
    it, did = dreams(), []
    it.order = lambda do, to="", key="", by=0: did.append((do, to))
    it.handle("take me to the floating islands")
    said = it.handle("show me around")
    assert "temple" in said and it.tour.text == said
    speaker = SimpleNamespace(last_interrupted=False, say=lambda pieces, began: [began(p) for p in pieces])
    it.tour.give(speaker, it.stage)
    assert did == [("go", "The temple"), ("go", "The airship"), ("go", "The falls"), ("tour", "")]
    assert it.handle("faster") and it.tour is None


def test_only_right_after_it():
    """With it up but something else talked about since, a bare "faster" or "up" is about that."""
    it = up()
    it.turns = 5
    for said in ("faster", "stop", "go up", "undo that", "close it", "add a dragon", "more please"):
        assert it.handle(said) is None and it.understand(said) is None, said
    assert it.handle("turn left") and it.handle("faster")
    assert it.handle("stop", busy=True) is None


@pytest.mark.parametrize("said", ["turn it up", "volume up", "what time is it?", "next song", "add milk to my shopping list", "add a reminder for 8", "make the text bigger", "turn the lights red", "put some music on", "how far is London?", "play something calm", "read my notes",
                                  "make me a playlist", "stop the music", "change the subject", "what's the weather?", "will it rain tomorrow?", "set a timer for ten minutes", "move the meeting to 5", "give me a joke", "make it louder", "turn the volume down", "add a slide about ice", "show me the news", "have a good night", "have a break", "go back to sleep", "open Spotify", "go home", "right", "more", "next", "give me more time"])
def test_what_belongs_to_somebody_else_with_one_up(said):
    it = up()
    assert it.handle(said) is None and it.understand(said) is None, said


def test_leaving():
    for said in ("close it", "take me out of here", "leave this world", "back to reality"):
        it = up()
        assert it.handle(said) and "card" not in it.stage.open, said
        assert it.handle("faster") is None and "Welcome back" in it.handle("take me back to that world") and it.showing()


# ---------- changes ----------
def test_the_hour_and_the_weather():
    it = up()
    place = lambda: it.stage.card["place"]
    before = place()
    it.handle("make it night")
    assert place()["sky"]["time"] == "night" and place()["things"] == before["things"] and place()["land"] == before["land"]
    it.handle("add the northern lights")
    assert place()["sky"]["aurora"] > 0.9
    it.handle("let it snow")
    assert place()["air"]["kind"] == "snow" and it.handle("stop the rain") is None
    it.handle("stop the snow")
    assert place()["air"] is None
    assert it.handle("let it snow") and it.handle("turn the snow off") and place()["air"] is None
    it.handle("undo that"), it.handle("undo that")
    it.handle("make it foggy")
    assert place()["haze"]["far"] == 160
    for _ in range(5):
        it.handle("undo that")
    assert place() == before and "how it was built" in it.handle("undo that")


def test_things_without_a_model():
    it = up()
    thing = lambda name: next((t for t in it.stage.card["place"]["things"] if t["name"] == name), None)
    it.handle("more shards")
    assert thing("shards")["spread"]["n"] == 360
    it.handle("make the shards red")
    assert "#b8322e" in json.dumps(thing("shards"))
    it.handle("make the spire bigger")
    assert thing("spire")["at"][0][3] == 1.5
    it.handle("remove the spire")
    assert thing("spire") is None and not it.stage.card["place"]["spots"] and "all there is" in it.handle("delete the shards")
    assert len(it.asked) == 1 and it.handle("remove the piano") is None


@pytest.mark.parametrize("said", ["add a dragon", "put a lighthouse on the island", "make the mountains out of chocolate", "can you add a lake with boats?", "turn the sky green", "fill the sky with lanterns", "make the spire twist", "give the spire a red roof", "can we have a bridge?"])
def test_a_change_for_a_model(said):
    a = up().understand(said)
    assert a and a.target == "change" and a.text == said


def test_a_dragon_is_added_and_shown():
    it = up(DRAGON)
    before = copy.deepcopy(it.on["raw"])
    assert it.act("change", "add a dragon") == "One dragon, over the spire."
    card = it.stage.card
    assert [t["name"] for t in card["place"]["things"]] == ["spire", "shards", "dragon"] and card["order"]["to"] == "The dragon" and it.asked[1][1] is CHANGE
    it.handle("undo that")
    assert it.on["raw"] == before
    with pytest.raises(ActionError):
        dreams().act("change", "add a dragon")


def test_a_change_leaves_the_rest():
    got = merged(GLASS, {**DRAGON, "gone": ["spire"], "water": [{"kind": "ice", "level": 2, "colour": ""}]})
    assert [t["name"] for t in got["things"]] == ["shards", "dragon"] and [s["name"] for s in got["spots"]] == ["The dragon"] and got["water"]["kind"] == "ice" and got["sky"] == GLASS["sky"] and len(GLASS["things"]) == 2


# ---------- kept ----------
def test_they_are_kept(tmp_path):
    path = tmp_path / "worlds.json"
    up(path=path)
    it = dreams(path=path)
    assert "the glass range" in it.handle("what worlds do you have?").lower() and "Yours" in it.stage.card["text"]
    assert "Welcome back" in it.handle("take me back to the glass world") and it.stage.card["place"]["title"] == "The glass range"
    assert "gone" in it.handle("delete the glass world") and not dreams(path=path).worlds and "card" not in it.stage.open


def test_the_one_that_is_up_is_deleted():
    it = up()
    assert "is gone" in it.handle("delete this world") and not it.worlds and not it.showing()
    it.handle("take me to a glowing forest")
    assert "mine" in it.handle("delete this world") and it.showing()


def test_a_ready_one_that_was_changed_is_theirs(tmp_path):
    it = dreams(path=tmp_path / "worlds.json")
    it.handle("take me to a glowing forest")
    key = it.stage.card["key"]
    it.handle("let it rain")
    assert it.stage.card["key"] == key and len(it.worlds) == 1 and "key" not in it.worlds[0]
    it.handle("undo that")
    assert not it.worlds and it.stage.card["place"]["air"]["kind"] != "rain"


def test_a_spoilt_file_is_no_trouble(tmp_path):
    path = tmp_path / "worlds.json"
    for text in ("{", "[1, {}]", '[{"id": "a", "raw": {"things": []}, "seed": 1, "asked": "", "made": ""}]', "null"):
        path.write_text(text, encoding="utf-8")
        assert dreams(path=path).worlds == []


# ---------- elsewhere ----------
def test_from_the_phone_and_in_a_game():
    it, came = dreams(GLASS), []
    it.stage.window = came.append
    it.far = lambda: True
    assert "when you're at the computer" in it.act("new", "glass") and not came and it.stage.card["place"]
    it.far, it.game = lambda: False, lambda: "Chess"
    assert "out of the game" in it.handle("take me under the sea") and not came


def test_the_planners_action():
    assert "dream_world" not in planner_prompt("x", user="M", name="Jarvis") and "Worlds, for dream_world: The glass range" in planner_prompt("x", user="M", name="Jarvis", dreams="The glass range")
    it = up()
    assert "On your display now: The glass range, with spire, shards" in it.about()
    assert it.act("fly", "turn left") == "Left it is." and it.act("open", "the reef") and it.act("list") and it.act("close")
    assert Action("dream_world", "new", "x")
    assert make_dreams(SimpleNamespace(raw={"dream_worlds": {"enabled": False}}), None) is None


# ---------- the page ----------
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="needs Node")
def test_the_ground_and_the_shapes(tmp_path):
    """The same world comes out the same each time, nothing is NaN, and what stands on land stands on it."""
    (tmp_path / "worlds.json").write_text(json.dumps([world(_ready(w)["raw"], 7) for w in READY]), encoding="utf-8")
    (tmp_path / "try.js").write_text("""
      const Land = require(process.argv[2]), worlds = JSON.parse(require("fs").readFileSync(process.argv[3])), out = [];
      for (const w of worlds) {
        const run = () => { const p = { ...w, keep: Land.pads(w) }, earth = Land.ground(p.land, p.keep); return [earth, Land.settle(p, earth)]; };
        const [a, on] = run(), [b, again] = run(); let bad = 0;
        for (let x = -400; x <= 400; x += 50) for (let z = -400; z <= 400; z += 50) if (!Number.isFinite(a.at(x, z)) || a.at(x, z) !== b.at(x, z)) bad++;
        const flat = JSON.stringify(on); out.push({ bad, same: flat === JSON.stringify(again), holes: /[[,]null/.test(flat), things: flat.length > 500 });
      }
      console.log(JSON.stringify(out));""", encoding="utf-8")
    got = subprocess.run([NODE, str(tmp_path / "try.js"), str(STATIC / "place.js"), str(tmp_path / "worlds.json")], capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stderr
    assert json.loads(got.stdout) == [{"bad": 0, "same": True, "holes": False, "things": True}] * len(READY)


@pytest.mark.skipif(not NODE, reason="needs Node")
def test_so_much_of_the_land_is_under_water(tmp_path):
    """A model can't know how high the ground comes out, so it says how much is under water, and what stands there stays dry."""
    lake = world({**copy.deepcopy(GLASS), "water": {"kind": "water", "cover": 0.3, "level": 0, "colour": ""}}, 7)
    assert lake["water"]["cover"] == 0.3 and "cover" not in world({**copy.deepcopy(GLASS), "land": {**GLASS["land"], "form": "floating"}, "water": {"kind": "clouds", "cover": 0.3, "level": -95, "colour": ""}}, 7)["water"]
    (tmp_path / "try.js").write_text("""
      const Land = require(process.argv[2]), out = [];
      for (const form of ["flat", "hills", "mountains", "valley", "dunes", "canyon", "islands", "crater"]) {
        const e = Land.ground({ form, high: 60, rough: 0.4, seed: 7 }, [[0, -70, 12]], { cover: 0.3, level: 0 }); let under = 0, all = 0;
        for (let x = -240; x <= 240; x += 8) for (let z = -240; z <= 240; z += 8) { all++; if (e.at(x, z) < e.level) under++; }
        out.push([under / all, e.at(0, -70) > e.level]);
      }
      console.log(JSON.stringify(out));""", encoding="utf-8")
    got = subprocess.run([NODE, str(tmp_path / "try.js"), str(STATIC / "place.js")], capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr
    assert all(0.2 < share < 0.4 and dry for share, dry in json.loads(got.stdout)), got.stdout


def test_the_page_knows_every_order():
    told = (STATIC / "place_move.js").read_text(encoding="utf-8")
    for do, _, _ in words._MOVES:
        assert f'"{do}"' in told, do
    for say in re.findall(r'say_\("([^"]+)"', told):
        assert up().handle(say), say
