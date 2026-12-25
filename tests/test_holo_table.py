"""The iPad as a table of light (jarvis/holo_table.py): who may use it, what stands on it, the flick to the computer and back, and what is said there."""
import json
import math
from urllib.parse import quote

import pytest
from test_phone import ME, ask, jarvis, words  # noqa: F401  (jarvis is a fixture)

from jarvis.hud.stage import Stage

JET, NOTHING = quote("own:Jet engine", safe=""), "-"


@pytest.fixture
def pad(jarvis):  # noqa: F811
    """Jarvis with an iPad's page talking to him, and a real display on the computer."""
    brain = jarvis.brain
    stage = Stage(jarvis.bus)
    stage.window = lambda what: True
    for one in (brain.holo_table, brain.solids, brain.workshop):
        one.stage = stage
    jarvis.stage, jarvis.table = stage, brain.holo_table
    jarvis.at = lambda text, on=NOTHING: jarvis.say(text, X_Table=on)
    jarvis.post = lambda path, body: json.loads(ask(brain.phone, "POST", path, body, **jarvis.key)[1])
    jarvis.get = lambda path: ask(brain.phone, "GET", path, **jarvis.key)
    return jarvis


def cards(got):
    return [e["card"] for e in got if "card" in e]


def told(got):
    return [e["table"] for e in got if "table" in e]


# ---------- who gets in ----------
@pytest.mark.parametrize("method, path", [("GET", "/api/table"), ("GET", "/api/table?n=own:Heart"), ("POST", "/api/table/throw"), ("POST", "/api/table/back")])
def test_only_a_device_that_is_let_in(pad, method, path):
    p = pad.brain.phone
    assert ask(p, method, path, {"id": "own:Heart"})[0] == 401                                                       # his account, no key
    assert ask(p, method, path, {"id": "own:Heart"}, **{**pad.key, "Tailscale_User_Login": "friend@example.com"})[0] in (401, 403, 404)
    if method == "POST":
        assert ask(p, method, path, {"id": "own:Heart"}, **{**pad.key, "Origin": "https://evil.example"})[0] == 403  # another page in the same browser
    assert "card" not in pad.stage.open


def test_what_it_draws_with_is_there(pad):
    for path in ("/table.js", "/table.css", "/solid.js"):
        assert ask(pad.brain.phone, "GET", path)[0] == 200


# ---------- the shelf ----------
def test_what_can_stand_on_it(pad):
    things = json.loads(pad.get("/api/table")[1])["things"]
    assert {"Jet engine", "Heart", "Rocket"} <= {t["title"] for t in things} and all(t["model"]["parts"] for t in things if not t["id"].startswith("design:"))
    one = json.loads(pad.get("/api/table?n=own:Heart")[1])
    assert one["title"] == "Heart" and one["text"] and one["how"] and one["model"]["parts"]


@pytest.mark.parametrize("name", ["own:Nothing", "design:none", "design:../../config", "Heart", "own:"])
def test_what_is_not_there(pad, name):
    assert pad.get("/api/table?n=" + quote(name))[0] == 404
    got = pad.post("/api/table/throw", {"id": name})
    assert not got["ok"] and got["why"] and "card" not in pad.stage.open
    assert pad.post("/api/table/back", {"id": name}) == {"ok": False}


# ---------- the flick ----------
def test_a_flick_puts_it_on_the_computer_as_it_was_held(pad):
    assert pad.post("/api/table/throw", {"id": "own:Heart", "yaw": 1.2, "pitch": 0.4, "apart": True}) == {"ok": True, "why": ""}
    card = pad.stage.card
    assert card["title"] == "Heart" and card["apart"] is True and card["pose"] == {"yaw": 1.2, "pitch": 0.4}
    assert pad.post("/api/table/back", {"id": "own:Jet engine"}) == {"ok": False} and "card" in pad.stage.open  # something else
    assert pad.post("/api/table/back", {"id": "own:Heart"}) == {"ok": True} and "card" not in pad.stage.open
    assert pad.post("/api/table/back", {"id": "own:Heart"}) == {"ok": False}


@pytest.mark.parametrize("yaw, pitch", [("x", None), (True, [1]), (float("nan"), float("inf")), (1e300, -1e300), (-9, 9)])
def test_an_odd_angle_is_still_one(pad, yaw, pitch):
    assert pad.post("/api/table/throw", {"id": "own:Heart", "yaw": yaw, "pitch": pitch})["ok"]
    pose = pad.stage.card["pose"]
    assert 0 <= pose["yaw"] < 2 * math.pi and -1.5 <= pose["pitch"] <= 1.5
    assert pad.stage.card["apart"] is False


def test_what_he_is_asked_next_at_the_computer_is_about_it(pad):
    pad.post("/api/table/throw", {"id": "own:Heart"})
    pad.brain.solids.handle("take it apart")
    assert pad.stage.card["apart"] is True


def test_with_the_display_off_he_says_so(pad):
    pad.table.stage = None
    assert "off" in pad.post("/api/table/throw", {"id": "own:Heart"})["why"]


def test_a_design_goes_too(pad):
    pytest.importorskip("manifold3d")
    pad.brain.workshop.handle("Design a box with a lid")
    pad.stage.hide("card")
    name = json.loads(pad.get("/api/table")[1])["things"][0]["id"]
    assert name.startswith("design:") and json.loads(pad.get("/api/table?n=" + name)[1])["design"]
    assert pad.post("/api/table/throw", {"id": name, "yaw": 1, "pitch": 0.2}) == {"ok": True, "why": ""}
    assert pad.stage.card["key"] == name and pad.stage.card["pose"] == {"yaw": 1, "pitch": 0.2}
    assert pad.post("/api/table/back", {"id": name}) == {"ok": True} and "card" not in pad.stage.open
    card, = cards(pad.at("Make it wider", quote(name, safe="")))  # changed at the table: drawn again there, and not on the computer
    assert card["id"] == name and card["v"] > 1 and card["design"] and "card" not in pad.stage.open


# ---------- by voice ----------
def test_what_he_is_asked_for_there_goes_on_the_table(pad):
    got = pad.at("Show me a heart in 3D")
    card, = cards(got)
    assert card["id"] == "own:Heart" and card["model"]["parts"] and "card" not in pad.stage.open  # not on the computer
    heart = quote("own:Heart", safe="")
    assert told(pad.at("Take it apart", heart)) == [{"apart": True, "part": ""}]
    assert told(pad.at("Turn it left", heart)) == [{"order": "left"}]
    assert told(pad.at("Put it back together", heart + ";1;0.5;0.3")) == [{"apart": False, "part": ""}]  # fingers did it, he didn't
    assert told(pad.at("Take it apart", heart + ";0;0.5;0.3")) == told(pad.at("Take it apart", heart + ";0;0.5;0.3")) == [{"apart": True, "part": ""}]
    assert "card" not in pad.stage.open


def test_what_was_picked_by_hand_is_what_it_is_about(pad):
    assert told(pad.at("Take it apart", JET)) == [{"apart": True, "part": ""}]


def test_a_phone_is_no_table(pad):
    got = pad.say("Show me a heart in 3D")  # as before: he tells it, and nothing goes up where nobody is looking
    assert words(got) and not cards(got) and "card" not in pad.stage.open
    assert not told(pad.say("Open the holo table"))


def test_putting_it_on_the_computer_and_back(pad):
    got = pad.at("Put it on my screen", JET + ";1;2.5;-0.4")
    assert told(got) == [{"sent": True}] and pad.stage.card["title"] == "Jet engine" and "your screen" in words(got)[0]
    assert pad.stage.card["apart"] is True and pad.stage.card["pose"] == {"yaw": 2.5, "pitch": -0.4}  # as it was held
    assert not cards(pad.at("Put it back", "~" + JET)) and not cards(pad.at("Bring it back"))        # something else, and with the table closed
    card, = cards(pad.at("Bring it back", "~" + JET))
    assert card["title"] == "Jet engine" and "card" not in pad.stage.open


def test_opening_and_closing_it(pad):
    assert told(pad.at("Open the holo table")) == [{"open": True}]
    assert told(pad.at("Close the table", JET)) == told(pad.at("Close the holo table")) == [{"close": True}]


@pytest.mark.parametrize("said", ["Open the holo table", "Turn my iPad into a holo table", "open Tony's table", "Give me the hologram table", "switch on my 3D table"])
def test_asked_at_the_computer_he_says_how(pad, said):
    assert "iPad" in pad.table.handle(said)


@pytest.mark.parametrize("said", ["book a table for two", "open the table in Word", "make a table of my marks", "put it on my calendar", "bring it back to life", "send it to my computer science teacher", "close the document", "turn my iPad off", "make a 3D table", "show me a 3D table", "3D table", "take it back", "put it back"])
def test_what_is_somebody_elses(pad, said):
    pad.table.here = lambda: True
    for on in (JET, "~" + JET, NOTHING):
        pad.table.begin(on, lambda line: None)
        assert pad.table.handle(said) is None
        pad.table.end()


def test_what_is_said_at_the_computer_meanwhile_stays_there(pad):
    """The iPad's request waits for its turn while he deals with one from the room."""
    sent = []
    pad.table.begin(JET, sent.append)
    pad.brain.solids.act("rocket")
    assert pad.stage.card["title"] == "Rocket" and pad.table.handle("close the table") is None and not sent
    pad.table.end()


def test_nothing_is_left_of_a_request_when_it_is_over(pad):
    pad.at("Take it apart", JET)
    assert not pad.table.asked()
    pad.brain.solids.act("rocket")  # at the computer
    assert pad.stage.card["title"] == "Rocket"
