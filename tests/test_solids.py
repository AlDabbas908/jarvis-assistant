"""Things in 3D: what is asked for, what goes up, the tour, and what a model may build (jarvis/solids.py, solid_shapes.py, solid_library.py)."""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.actions.pc import ActionError
from jarvis.hud.stage import Stage
from jarvis.solid_library import LIBRARY
from jarvis.solid_shapes import CantBuild, build, moves, shape
from jarvis.solids import PAUSE, Solids, prompt_for, read, understand

STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"
CLOCK = {"title": "Clock", "about": "A pendulum clock.", "how": [{"say": "The pendulum keeps the time.", "part": "Pendulum"}, {"say": "The hands show it.", "part": "Hands"}],
         "parts": [{"name": "Pendulum", "does": "keeps the time", "shapes": ["rod .02: 0 0 0, 0 -.8 0", "ball 0 -.8 0 size .1 .1 .03"], "apart": "0 -.4 0", "move": "swing z 12 .5", "tone": "gold"},
                   {"name": "Hands", "does": "show it", "shapes": ["rod .01: 0 0 .1, 0 .4 .1"], "apart": "0 0 .5", "move": "", "tone": "pale"}]}


def nowhere(s: Solids):
    """For together.py: no model is asked."""
    s.ask = lambda prompt, schema: json.dumps(CLOCK)


def solids(ask=None):
    s = Solids(user="Mohammed", ask=ask or (lambda prompt, schema: json.dumps(CLOCK)))
    s.stage = Stage(SimpleNamespace(publish=lambda *a, **k: None))
    s.stage.window = lambda what: True
    return s


@pytest.mark.parametrize("said, what, how", [
    ("Show me how a jet engine works", "Jet engine", "how"), ("how does the ISS work?", "Space station", "how"), ("show me the human heart in 3D", "Heart", "show"), ("take apart a car engine", "Car engine", "apart"),
    ("What's inside the Earth?", "Inside the Earth", "how"), ("show me a hologram of a bicycle", "bicycle", "show"), ("show me a 3D model of the Eiffel Tower", "Eiffel Tower", "show"), ("how does a gearbox work", "gearbox", "how")])
def test_what_is_asked_for(said, what, how):
    a = understand(said)
    assert (a.tool, a.target, a.text) == ("model_3d", what, how)


@pytest.mark.parametrize("said", ["show me how photosynthesis works", "how does inflation work", "show me pictures of a rocket", "show me how a price ceiling works", "how does heart failure work", "show me my calendar", "how do you work",
                                  "show me how to turn on dark mode", "how does the stock market work", "how does my heart work", "show me the weather", "show me a jet engine and then open Word", "show me a motor", "hello"])
def test_what_is_somebody_elses(said):
    assert understand(said) is None


@pytest.mark.parametrize("thing", LIBRARY, ids=lambda x: x["title"])
def test_the_library(thing):
    model = build(thing["parts"])
    names = [p["name"] for p in model["parts"]]
    assert len(set(names)) == len(names) and all(part in names for _, part in thing["how"])
    assert model["loose"]["size"] > model["size"] > 0
    assert 3 <= len(thing["how"]) <= 6 and sum(len(s.split()) for s, _ in thing["how"]) < 130
    assert "Amman" not in json.dumps(thing)  # the listener may live anywhere
    assert len(json.dumps(model)) < 80_000  # it goes to the page each time something on the display changes


def test_the_demo_shows_the_real_one():
    assert json.loads((STATIC / "demo_model.json").read_text(encoding="utf-8")) == json.loads(json.dumps(build(LIBRARY[0]["parts"])))


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_the_page_can_draw_all_of_them(tmp_path):
    (tmp_path / "m.json").write_text(json.dumps([build(x["parts"]) for x in LIBRARY] + [build(CLOCK["parts"])]), encoding="utf-8")
    js = ("const S=require(process.argv[1]),fs=require('fs');for(const m of JSON.parse(fs.readFileSync(process.argv[2])))for(const p of m.parts){const s=S.strokes(p.shapes);"
          "if(!s.length||s.length%S.SIZE||!s.every(Number.isFinite))throw Error(p.name);const q=S.posed(p,1.5);if(!q.gone.every(Number.isFinite))throw Error(p.name)}console.log('ok')")
    out = subprocess.run(["node", "-e", js, str(STATIC / "solid.js"), str(tmp_path / "m.json")], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "ok", out.stderr


def test_it_is_told_part_by_part():
    s = solids()
    said = s.act("Jet engine", "how")
    assert said.startswith("A turbofan") and s.tour and s.stage.card["kind"] == "model" and not s.stage.card["apart"]
    seen = []

    class Speaker:
        last_interrupted = False

        def say(self, pieces, began):
            for p in pieces:
                began(p)
                seen.append((s.stage.card["part"], s.stage.card["apart"], p.pause))
    s.tour.give(Speaker(), s.stage)
    assert seen[0][:2] == ("", False) and [part for part in dict.fromkeys(x[0] for x in seen)] == ["", "Fan", "Compressor", "Combustion chamber", "Turbine", "Nozzle"]
    assert any(x[2] == PAUSE for x in seen) and (s.stage.card["part"], s.stage.card["apart"]) == ("", True)


def test_what_is_said_while_it_is_up():
    s = solids()
    assert s.handle("take it apart") is None  # nothing is up
    s.act("Jet engine")
    card = lambda: s.stage.card  # noqa: E731
    assert s.handle("Take it apart.") == "There." and card()["apart"]
    assert s.handle("what does the turbine do?").startswith("On its way out") and card()["part"] == "Turbine"
    assert s.handle("and the shaft?") == "The shaft joins turbine and fan." and card()["part"] == "Shaft"
    assert s.handle("put it back together") == "There." and not card()["apart"] and card()["part"] == ""
    for n, (said, do) in enumerate([("turn it left", "left"), ("turn the engine to the right a bit", "right"), ("from the top", "top"), ("show me the back", "back"), ("stop turning", "stop"), ("make it bigger", "bigger"), ("tilt it down", "down")], 1):
        assert s.handle(said) and card()["order"] == {"n": n, "do": do}, said
    assert s.handle("how does it work?") and s.tour
    assert s.handle("turn it up") is None and s.handle("what does inflation do") is None and s.handle("close it") is None  # not about it, after something else
    assert s.handle("close the model") == "Gone." and "card" not in s.stage.open
    assert s.handle("bring back the model") == "Here you are." and "card" in s.stage.open


def test_one_a_model_builds():
    asked = []

    def ask(prompt, schema):
        asked.append(prompt)
        return json.dumps(CLOCK) if len(asked) > 1 else json.dumps({**CLOCK, "how": [{"say": "It ticks.", "part": "Escapement"}]})
    s = solids(ask)
    assert s.act("grandfather clock", "how") == "A pendulum clock. The pendulum keeps the time. The hands show it."
    assert len(asked) == 2 and "Escapement" in asked[1] and s.stage.card["title"] == "Clock"
    s.act("a grandfather clock")
    assert len(asked) == 2  # kept
    assert s.ready(understand("show me a hologram of a grandfather clock"))


def test_one_that_does_not_come_out():
    s = solids(lambda prompt, schema: "sorry")
    with pytest.raises(ActionError, match="didn't come out right"):
        s.act("bicycle")
    s = solids(lambda prompt, schema: json.dumps({**CLOCK, "parts": [], "how": []}))
    with pytest.raises(ActionError, match="isn't something I can build"):
        s.act("happiness")
    with pytest.raises(ActionError, match="rather not"):
        s.act("naked woman")
    assert s.stage.card is None


def test_away_from_the_display_and_in_a_game():
    s = solids()
    s.far = lambda: True
    assert s.act("Heart", "how").startswith("A human heart") and s.stage.card is None and s.tour is None
    s.far, s.game = lambda: False, lambda: "GTA V"
    s.stage.window = lambda what: pytest.fail("the window came over the game")
    assert "out of the game" in s.act("Heart")


@pytest.mark.parametrize("line", ["", "cube 0 0 0", "box 1 2 size 1 1 1", "lathe x at 0 0 0: 1", "ball 0 0 0 size 1 1 nan", "ball 0 0 0 size 1 1 1 repeat 9999 around y"])
def test_shapes_that_cant_be(line):
    with pytest.raises(CantBuild):
        build([{"name": "A", "does": "", "shapes": [line], "apart": "", "move": "", "tone": "gold"}] * 2)


def test_moves():
    assert [m["kind"] if "kind" in m else m for m in moves("")] == [] and len(moves("spin x .5; beat .05 1")) == 2
    with pytest.raises(CantBuild):
        moves("wobble")
    assert shape("ball 0 0 0 size 1 1 1")


def test_the_prompt_example_is_a_good_answer():
    p = prompt_for("a clock")
    assert read(p[p.rindex('{"title"'):])["title"] == "Wind turbine"
