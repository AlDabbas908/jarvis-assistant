"""A rough sketch made clean: the ruler, whose turn it is, and the way from the page on the iPad and back. No model or phone is real."""
import base64
import copy
import json
import shutil
import subprocess
import types
from pathlib import Path

import pytest
from test_phone import ask, jarvis, line, lines, words  # noqa: F401  (a fixture too)
from test_photo import picture

from jarvis import sketch as sk
from jarvis.actions import ActionError
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.sketch import CHANGE, DRAW, FORGET, SAVE, SOLID, UNDO, make_sketches, understand
from jarvis.whiteboard import clean
from jarvis.whiteboard.scene import HEIGHT, WIDTH, CantDraw

FLOW = ["box sun at 13 9 size 18 9: Sun", "box leaf at 49 11 size 20 8: Leaf", "box sugar at 86 8.5 size 21 9: Sugar", "sun -> leaf: light", "leaf -> sugar"]


def plan(setup=FLOW, say="A leaf making sugar.", kind="drawing", title="A leaf", also=()):
    return json.dumps({"kind": kind, "title": title, "setup": list(setup), "also": list(also), "say": say})


def chair(shape="box 0 0 0 size 1 .1 1", about="I took it for a chair."):
    parts = [{"name": n, "does": "holds you up", "shapes": [s], "apart": f"0 {y} 0", "move": "", "tone": "gold"} for n, s, y in (("Seat", shape, 0.3), ("Legs", "box -.4 -.5 0 size .1 .9 .1 repeat 2 by .8 0 0", -0.3))]
    return json.dumps({"title": "Chair", "about": about, "parts": parts, "how": []})


def marks(scene, kind):
    return [m for m in scene.marks if m["t"] == kind]


# ---------- the ruler ----------
def test_what_nearly_lines_up_does_and_boxes_of_about_one_size_are_one_size():
    boxes = marks(clean.draw(FLOW), "shape")
    at = [(min(x for x, _ in m["pts"]), max(x for x, _ in m["pts"]), min(y for _, y in m["pts"]), max(y for _, y in m["pts"])) for m in boxes]
    assert len({(round(top), round(bottom)) for _, _, top, bottom in at}) == 1 and len({round(r - l) for l, r, _, _ in at}) == 1
    assert at[0][1] < at[1][0] and at[1][1] < at[2][0]  # still in the order they were drawn


def test_arrows_go_from_edge_to_edge():
    scene = clean.draw(FLOW)
    first, second = marks(scene, "shape")[:2]
    (x1, y1), *_, (x2, y2) = marks(scene, "arrow")[0]["pts"]
    assert max(x for x, _ in first["pts"]) <= x1 < x2 <= min(x for x, _ in second["pts"]) and abs(y1 - y2) < 1


def test_everything_stays_on_the_board():
    scene = clean.draw(["box a at 12 4 size 30 12: A long name for a box at the edge", "circle b at 95 58 radius 9: Far", "a -> b: goes to", "text 98 2: Corner"])
    for m in scene.marks:
        for x, y in m.get("pts", [(m.get("x", 1), m.get("y", 1))]):
            assert 0 <= x <= WIDTH and 0 <= y <= HEIGHT


@pytest.mark.parametrize("setup", [
    ["line 10 10, 40 10, 40 40, 10.5 11", "right angle at 40 10 between 10 10 and 40 40: 90°", "dot 10 10: A"],
    ["cell 10 10 to 10 40", "lamp 60 10 to 60 40: L_1", "line 10 10, 60 10", "line 10 40, 60 40"],
    ["axes 10 55 size 80 45: time | speed", "curve 10 55, 40 30, 80 15 blue: car"],
    ["circle a at 35 30 radius 18: Cats", "circle b at 60 30 radius 18 red: Dogs", "text 47 30: both"],
    ["box a at 50 30 size 20 10: Loop", "a -> a dashed: again"],
])
def test_other_kinds_of_drawing(setup):
    assert clean.draw(setup).marks


@pytest.mark.parametrize("n", [6, 7, 8])
def test_a_long_list_of_steps_fits(n):
    down = [f"box s{i} at 50 {4 + i * 56 / (n - 1):.1f} size 30 8: Step {i + 1}" for i in range(n)] + [f"s{i} -> s{i + 1}" for i in range(n - 1)]
    assert len(marks(clean.draw(down), "arrow")) == n - 1


def test_names_that_are_colours_small_marks_and_two_arrows_the_same_way():
    assert marks(clean.draw(["box red at 20 30 size 20 10: Red", "box white at 80 30 size 20 10: White", "red -> white"]), "arrow")
    tick = marks(clean.draw(["line 10 30, 90 30", "line 50 29, 50 31"]), "line")
    (x1, y1), (x2, y2) = tick[1]["pts"]
    assert x1 == x2 and y1 < tick[0]["pts"][0][1] < y2
    a, b = marks(clean.draw(["box a at 20 30 size 20 10: A", "box b at 80 30 size 20 10: B", "a -> b: one", "a -> b: two"]), "arrow")
    assert a["pts"] != b["pts"]


@pytest.mark.parametrize("setup, wrong", [
    ([], ""), (["boks a at 1 2"], "boks"), (["box a at 10 10 size 10 5: A", "a -> b"], "b"), (["box a at 10 10 size 10 5: A", "box a at 50 10 size 10 5: B"], "a"),
    (["text 10 10: " + "word " * 200], ""), ([f"dot {i} 10" for i in range(99)], ""), (["box a at 900 10 size 10 5: A"], ""),
])
def test_what_cannot_be_drawn_is_refused_with_a_reason(setup, wrong):
    with pytest.raises(CantDraw) as e:
        clean.draw(setup)
    assert str(e.value) and wrong in str(e.value)


# ---------- the model's plan ----------
def test_a_plan_becomes_a_drawing_to_be_put_up():
    kind, drawing, say = understand(plan(), "x")
    card = drawing.card()
    assert kind == "drawing" and say == "A leaf making sugar." and card["sketch"] and card["scene"]["marks"] and card["title"] == "A leaf"


def test_a_diagram_he_knows_is_worked_out():
    assert understand(plan(["x: x, -4, 4", "y: y", "curve f = x^2 - 4"], kind="graph"))[1].scene.marks
    with pytest.raises(CantDraw):
        understand(plan(["x: x, -4, 4", "y: y", "curve f = nonsense("], kind="graph"))


@pytest.mark.parametrize("raw", ["", "sorry", "[1]", "{}", plan(kind="poem"), '{"kind": "drawing", "title": "x", "setup": 3, "also": [], "say": ""}'])
def test_anything_else_is_refused(raw):
    with pytest.raises(CantDraw):
        understand(raw)


# ---------- the whole way ----------
@pytest.fixture
def ipad(jarvis):  # noqa: F811
    """Him with the iPad's page. said: what models were asked. answers: what they give, in turn."""
    b = jarvis.brain
    b.stage.bus = jarvis.bus
    b.phone.stage = b.stage
    said, answers = [], []

    def model(route, chosen, prompt, *, images=None, on_text=None, output_schema=None, **kw):
        said.append(types.SimpleNamespace(route=route.name, prompt=prompt, images=[Path(p).read_bytes() for p in images or []], schema=output_schema))
        got = answers.pop(0) if answers else "Certainly, sir."
        if isinstance(got, Exception):
            raise got
        return types.SimpleNamespace(text=got, route=chosen, switched="")
    b.services.ask = model

    def draw(text="Make this a clean diagram", sketch=True, **body):
        status, got, _ = ask(b.phone, "POST", "/api/say", {"text": text, "photo": base64.b64encode(picture()).decode(), **({"sketch": True} if sketch else {}), **body}, **jarvis.key)
        assert status == 200
        return lines(got)
    return types.SimpleNamespace(brain=b, say=jarvis.say, draw=draw, said=said, answers=answers, key=jarvis.key, sketches=b.sketches)


def cards(got):
    return [e["card"] for e in got if "card" in e]


def test_a_sketch_comes_back_as_a_clean_diagram(ipad):
    ipad.answers.append(plan())
    got = ipad.draw()
    (card,) = cards(got)
    assert card["sketch"] and card["title"] == "A leaf" and words(got) == ["A leaf making sugar."]
    (one,) = ipad.said
    assert one.route == "sketch" and one.schema is sk.SCHEMA and one.images[0][:2] == b"\xff\xd8" and "Make this a clean diagram" in one.prompt
    assert ipad.brain.stage.card["kind"] == "board" and ipad.brain.stage.card["private"]  # on the display, never on the lock screen
    assert ipad.brain.phone.picture()["sketches"] is True


def test_changes_then_the_one_before(ipad):
    ipad.answers += [plan(), plan([*FLOW[:3], "sun -> leaf dashed green: light", FLOW[4]], "It's dashed now.")]
    ipad.draw()
    got = ipad.say("make the light arrow dashed and green")
    assert words(got) == ["It's dashed now."] and FLOW[3] in ipad.said[1].prompt and ipad.said[1].images
    assert any(m.get("dash") for m in cards(got)[0]["scene"]["marks"])
    got = ipad.say("undo that")
    assert words(got) == ["As it was."] and not any(m.get("dash") for m in cards(got)[0]["scene"]["marks"]) and len(ipad.said) == 2
    assert "first one" in words(ipad.say("undo that"))[0]
    assert "Tap Save" in words(ipad.say("save it"))[0]


def test_a_plan_that_does_not_hold_goes_back_once(ipad):
    ipad.answers += [plan(["boks a at 1 1"]), plan()]
    assert cards(ipad.draw())
    assert "boks" in ipad.said[1].prompt.split("It was refused:")[1]
    ipad.answers += [plan(["boks a at 1 1"])] * 2
    got = ipad.draw()
    assert not cards(got) and "couldn't get that to come out right" in words(got)[0]
    ipad.answers.append(plan())
    assert cards(ipad.say("It's a flow chart of a leaf"))  # the sketch is still there for that
    assert len(ipad.said) == 5 and ipad.said[4].images


def test_in_3d_from_the_start_and_from_a_diagram(ipad):
    ipad.answers.append(chair())
    got = ipad.draw("Make this a 3D model")
    (card,) = cards(got)
    assert card["model"]["parts"] and card["sketch"] and words(got) == ["I took it for a chair."]
    got = ipad.say("take it apart")
    assert [e["solid"]["apart"] for e in got if "solid" in e][-1] is True and not cards(got) and len(ipad.said) == 1
    ipad.answers.append(chair("box 0 0 0 size 2 .1 1", "The seat is wider."))
    assert cards(ipad.say("make the seat wider"))[0]["model"] and '"Seat"' in ipad.said[1].prompt
    ipad.answers.append(plan())
    assert cards(ipad.say("make it a diagram"))[0]["scene"]
    ipad.answers.append(chair())
    assert cards(ipad.say("make it 3D"))[0]["model"]


def test_a_picture_of_a_thing_is_built_without_being_asked(ipad):
    ipad.answers += [plan([], kind="thing"), chair()]
    assert cards(ipad.draw("here you go"))[0]["model"]


def test_he_asks_when_he_cannot_tell(ipad):
    ipad.answers += [plan([], "Is that a cell or a planet?", "unclear"), plan()]
    got = ipad.draw()
    assert words(got) == ["Is that a cell or a planet?"] and not cards(got)
    assert cards(ipad.say("a cell")) and ipad.said[1].images


def test_a_question_about_the_sketch_is_answered_and_no_new_one_drawn(ipad):
    ipad.answers.append("Your arrow to sugar is right.")
    got = ipad.draw("Is this right?")
    assert ipad.said[0].route == "photo" and ipad.said[0].images and not cards(got)
    ipad.answers += [plan(), "Yes, sir.", plan(say="Red now.")]
    ipad.draw()
    ipad.say("is that right?")
    assert ipad.said[2].route == "photo" and ipad.said[2].images
    assert cards(ipad.say("make the arrow red")) and ipad.said[3].route == "sketch"


def test_a_photo_of_a_drawing_on_paper(ipad):
    ipad.answers.append(plan())
    assert cards(ipad.draw("turn this into a clean diagram", sketch=False))[0]["sketch"]
    ipad.answers.append("A textbook page.")
    assert not cards(ipad.draw("explain this diagram", sketch=False)) and ipad.said[1].route == "photo"


def test_what_is_no_picture_is_refused(ipad):
    got = ipad.draw(photo=base64.b64encode(b"nothing").decode())
    assert words(got, "fault") == ["I couldn't open that sketch. Try again."] and not ipad.said


def test_a_model_that_fails_leaves_the_sketch_for_another_try(ipad):
    ipad.answers += [CodexError("down"), plan()]
    ipad.draw()
    assert cards(ipad.say("make it a clean diagram"))


def test_forgetting_and_disconnecting(ipad):
    ipad.answers.append(plan())
    ipad.draw()
    assert ipad.sketches._jpeg
    assert "gone" in words(ipad.say("Forget my sketch"))[0] and ipad.sketches._jpeg is None and not ipad.sketches.made
    ipad.answers.append(plan())
    ipad.draw()
    ipad.brain.phone.disconnect()
    assert ipad.sketches._jpeg is None and not ipad.sketches.made
    with pytest.raises(ActionError), ipad.sketches.shot():
        pass


def test_it_is_only_on_the_disk_while_a_model_looks(ipad):
    seen = []

    def model(route, chosen, prompt, *, images=None, **kw):
        seen.extend(images)
        assert Path(images[0]).exists()
        return types.SimpleNamespace(text=plan(), route=chosen, switched="")
    ipad.brain.services.ask = model
    ipad.draw()
    assert seen and not Path(seen[0]).exists() and not Path(seen[0]).parent.exists()


# ---------- whose turn it is ----------
@pytest.fixture
def drawn(ipad):
    ipad.answers.append(plan())
    ipad.draw()
    ipad.sketches.there = lambda: True
    return ipad


def why(it, text):
    return it.sketches.wants(text, it.brain.history)


@pytest.mark.parametrize("text, reason", [
    ("make the arrow dashed", CHANGE), ("call the first box Rain", CHANGE), ("swap Sun and Leaf", CHANGE), ("no, that's an ellipse", CHANGE), ("add a box for water", CHANGE), ("make Sugar blue", CHANGE),
    ("make it 3D", SOLID), ("now in 3D", SOLID), ("show me that in 3D", SOLID), ("undo that", UNDO), ("put it back how it was", UNDO), ("save it", SAVE), ("save the diagram", SAVE), ("undo", UNDO), ("great, now make the arrow red", CHANGE), ("no the arrow should point the other way", CHANGE),
    ("that's not what I drew", CHANGE), ("it's wrong", CHANGE), ("there's a mistake", CHANGE), ("make it bigger", CHANGE), ("I'd like the boxes round", CHANGE), ("turn it into a mind map", CHANGE), ("add a box called send email", CHANGE),
    ("add a box for the phone", CHANGE), ("make the arrow solid again", CHANGE), ("make it solid again", CHANGE), ("call it Photosynthesis", CHANGE), ("Sun is spelled wrong", CHANGE), ("you forgot an arrow", CHANGE),
    ("forget my sketch", FORGET), ("delete the diagram", FORGET), ("get rid of that drawing", FORGET), ("forget that photo", FORGET),
])
def test_what_is_about_the_diagram(drawn, text, reason):
    assert why(drawn, text) == reason


@pytest.mark.parametrize("text", [
    "what's the weather?", "turn it up", "add milk to my shopping list", "remind me at 6 to draw the graph", "call Omar", "turn the lights blue", "make me a grade calculator", "write an email to Sara", "that's all, thanks",
    "open Spotify", "move the window to the left", "draw the forces on a block on a slope", "thanks", "yes", "what time is it", "save this email", "make the text on my screen bigger", "put on some music", "show me a jet engine in 3D", "make me a new drawing of a cell",
    "thanks, that's a good drawing", "that's a nice diagram", "that's much neater, thank you", "it's neater than mine", "that's a good point", "point taken", "the sun is out today", "I want some sugar in my tea", "the red one", "call it a day",
    "draw a diagram of osmosis", "draw me the forces on a block", "turn it off", "put it on", "it should rain later", "that's not bad", "that should be all", "draw it again", "write that down",
])
def test_what_is_not(drawn, text):
    assert why(drawn, text) == ""


def test_not_once_something_else_was_talked_about_or_much_later(drawn):
    drawn.say("What's 15 percent of 240?")
    assert why(drawn, "make the arrow dashed") == "" == why(drawn, "undo that")


def test_not_much_later(drawn):
    drawn.sketches._at -= sk.FOLLOW_SECONDS + 1
    assert why(drawn, "make the arrow dashed") == ""


def test_nothing_is_a_sketch_before_there_is_one(ipad):
    for text in ("make the arrow dashed", "make it 3D", "undo that", "save it"):
        assert why(ipad, text) == ""


def test_he_says_how(ipad):
    for text in ("Can I draw you something?", "Turn my sketch into a diagram", "Turn my sketch into a 3D model"):
        assert "ap the pencil" in ipad.sketches.handle(text)
    assert ipad.sketches.handle("draw me a diagram of a cell") is None


@pytest.mark.parametrize("text", ["how a kettle switches off", "where the forces act on a bridge", "which way the current flows", "when water boils", "what happens in photosynthesis", "read my handwriting and make a flow chart",
                                  "mark the right angle and tidy it", "the particles in a solid, a liquid and a gas", "it's the forces on a solid object", "a mind map about Petra"])
def test_saying_what_it_is_is_no_question(ipad, text):
    ipad.sketches.there = lambda: True
    ipad.sketches.take(picture())
    assert why(ipad, text) == DRAW == why(ipad, text)  # it is asked more than once in a request


@pytest.mark.parametrize("text", ["is this right?", "is this diagram right?", "did I draw this right?", "what's wrong with it?", "what does this mean?", "how does this work?", "why does the arrow go there?", "explain this", "check my working",
                                  "does this make sense?", "what did I forget?"])
def test_a_question_about_it(ipad, text):
    ipad.sketches.there = ipad.brain.photos.there = lambda: True
    ipad.sketches.take(picture())
    assert why(ipad, text) == "" == why(ipad, text) and ipad.brain.photos.new


@pytest.mark.parametrize("text, reason", [
    ("turn this into a clean diagram", DRAW), ("clean this up", DRAW), ("redraw this please", DRAW), ("can you make this a flow chart", DRAW), ("make this a 3D model", SOLID), ("a clean copy of this", DRAW),
    ("what should I use to clean this?", ""), ("how do I clean up this stain", ""), ("help me clean up this essay", ""), ("can you tidy this up into bullet points", ""), ("what would a clean version of this code look like", ""),
    ("make this a more solid argument", ""), ("turn this into a 3D printable file", ""), ("change this to solid lines", ""), ("explain this diagram", ""), ("add these to my calendar", ""),
])
def test_a_photo_is_only_redrawn_when_that_is_wanted(ipad, text, reason):
    ipad.sketches.there = ipad.brain.photos.there = lambda: True
    ipad.brain.photos.take(picture())
    assert why(ipad, text) == reason and ipad.brain.photos.new is (not reason)


def test_a_question_first_and_then_the_diagram(ipad):
    for sketch in (True, False):  # drawn on the page, and a photo of paper
        ipad.said.clear()
        ipad.answers[:] = ["Nearly, sir.", plan()]
        ipad.draw("Is this right?", sketch=sketch)
        assert cards(ipad.say("ok now make it a clean diagram")) and ipad.said[1].route == "sketch" and ipad.said[1].images


def test_forgetting_leaves_nothing(ipad):
    ipad.answers += [plan([], "Is that a cell or a planet?", "unclear")]
    ipad.draw()
    assert "gone" in words(ipad.say("forget my sketch"))[0] and len(ipad.said) == 1  # and isn't taken for what it is
    ipad.answers.append(plan())
    ipad.draw()
    ipad.say("forget my sketch")
    b = ipad.brain
    assert b.photos.last is None and b.whiteboard.last is None and not any(c.get("sketch") for c in [b.stage.card or {}, *b.stage.cards])
    ipad.answers.append(chair())
    ipad.draw("Make this a 3D model")
    ipad.say("forget my sketch")
    assert b.solids.on is None and not any(c.get("sketch") for c in [b.stage.card or {}, *b.stage.cards])


def test_it_stays_private_when_drawn_again_and_out_of_the_log(ipad):
    ipad.answers += [plan(["boks secret at 1 1"]), plan()]
    ipad.draw()
    assert "secret" not in str(ipad.sketches.log) and "Sun" not in str(ipad.sketches.log) and ipad.sketches.log["refused"]
    ipad.say("draw it again")
    assert ipad.brain.stage.card["sketch"] and ipad.brain.stage.card["private"]


def test_another_model_changes_the_same_version(drawn):
    drawn.answers += [plan(say="Dashed."), plan(say="Dashed too.")]
    drawn.say("make the arrow dashed")
    drawn.sketches.make("make the arrow dashed", CHANGE, lambda *a: drawn.answers.pop(0), instead=True)
    assert len(drawn.sketches.made) == 2 and drawn.sketches.made[-1].say == "Dashed too."


def test_an_answer_to_his_own_question_is_not_about_the_sketch(drawn, monkeypatch):
    monkeypatch.setattr(drawn.brain.actions, "awaiting", lambda: True)
    assert drawn.brain._sketch_decision("make the arrow red") is None


# ---------- switched off ----------
def test_off_means_off(tmp_path):
    cfg = copy.deepcopy(load_config())
    assert make_sketches(cfg).route.claude_model == "opus"
    for off in ({"sketches": {"enabled": False}}, {"phone": {"enabled": False}}):
        cfg2 = copy.deepcopy(cfg)
        cfg2.raw.update(off)
        assert make_sketches(cfg2) is None
    assert line(tmp_path).picture()["sketches"] is False


def test_with_it_off_a_sketch_is_a_photo(ipad):
    ipad.brain.sketches = ipad.brain.phone.sketches = None
    ipad.answers.append("A leaf, sir.")
    assert words(ipad.draw()) == ["A leaf, sir."] and ipad.said[0].route == "photo"


# ---------- the page ----------
def test_the_page_has_the_pad(ipad):
    page = ask(ipad.brain.phone, "GET", "/")[1].decode()
    for name in ("sketch.js", "sketch.css", "solid.js"):
        assert name in page and ask(ipad.brain.phone, "GET", "/" + name)[0] == 200


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_script_can_be_read():
    subprocess.run(["node", "--check", str(Path(sk.__file__).parent / "hud/static/phone/sketch.js")], check=True, timeout=30)


def test_a_sketch_is_no_page_of_the_photos_before_it():
    from jarvis.photo import Photos
    photos = Photos(None)
    photos.there = lambda: True
    photos.take(picture(), picture())
    photos.have(b"a sketch")
    assert photos.count == photos.held == 1 and photos.last == b"a sketch"
    photos.take(picture(), picture())
    last = photos.last
    assert photos.hand_over() is last and not photos.count


def test_forgetting_a_sketch_takes_it_off_the_table_too():
    from jarvis.solids import LIBRARY, Solids, Up
    solids, mine = Solids(), dict(LIBRARY[0])
    name = solids.keep("my kite", mine)
    solids._on["table"] = Up(mine, key=name)
    assert solids.let_go([mine]) == [name] and name not in solids.ones() and not solids._on
