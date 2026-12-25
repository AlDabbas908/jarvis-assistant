"""Jarvis vision: names on what the phone's camera sees. No model or camera is real; tests/track.js follows a drawn world."""
import base64
import json
import re
import shutil
import subprocess
import threading
import time
import types
from pathlib import Path

import pytest
from PIL import Image
from test_phone import ask, connected, jarvis, line, lines, phone, words  # noqa: F401  (fixtures too)
from test_photo import him, picture  # noqa: F401

from jarvis import vision as vi
from jarvis.codex_backend import CodexError
from jarvis.vision import Tags, about_question, about_view, read_tag, without_tags

ENGINE = ("[[view | Car engine, from above]]\n[[label 0.42 0.31 | Throttle body | Lets air into the engine]]\n[[label 0.2, 0.7 | Alternator? | Could be the air conditioning pump]]\n")


# ---------- what the model writes ----------
def test_what_can_be_drawn():
    assert read_tag("[[label 0.42 0.31 | Throttle body | Lets air in]]") == {"label": {"at": [0.42, 0.31], "name": "Throttle body", "note": "Lets air in", "unsure": False}}
    assert read_tag("[[label 0.2, 0.7 | Alternator?]]") == {"label": {"at": [0.2, 0.7], "name": "Alternator", "note": "", "unsure": True}}
    assert read_tag("[[arrow 0.1 0.2 0.5 0.6 | In here]]") == {"arrow": {"from": [0.1, 0.2], "to": [0.5, 0.6], "text": "In here"}}
    assert read_tag("[[view | Back of a PC]]") == {"view": "Back of a PC"}
    assert len(read_tag(f"[[label 0.1 0.1 | {'x' * 500} | {'y' * 500}]]")["label"]["name"]) == 48


@pytest.mark.parametrize("tag", ["[[label 1.2 0.3 | Fuse]]", "[[label 0.2 | Fuse]]", "[[label 0.2 0.3 | ]]", "[[label 0.2 0.3 | ?]]", "[[label 1.2.3 0.3 | Fuse]]", "[[arrow 0.1 0.1 0.11 0.11 | x]]",
                                 "[[arrow 0.1 0.1 0.5]]", "[[view | ]]", "[[screen: Fuse]]", "[[mark 0.1 0.1 0.2 0.2]]"])
def test_what_makes_no_sense_is_left_out(tag):
    assert read_tag(tag) is None


def test_each_goes_on_as_soon_as_it_is_whole():
    got = []
    tags = Tags(got.append)
    for i, c in enumerate(ENGINE):
        tags.feed(c)
        assert len(got) == ENGINE[:i + 1].count("]]")
    assert [next(iter(g)) for g in got] == ["view", "label", "label"]


def test_not_the_same_twice_nor_too_many():
    got = []
    Tags(got.append).feed(ENGINE + ENGINE + "".join(f"[[label 0.5 0.5 | Screw {n}]]" for n in range(40)) + "".join(f"[[arrow 0.1 0.1 0.9 0.{n} | x]]" for n in range(1, 10)))
    assert sum("label" in g for g in got) == vi.MOST and sum("arrow" in g for g in got) == vi.MOST_ARROWS


def test_none_of_it_is_said_aloud():
    from jarvis.stream import SpeechStream

    s = SpeechStream()
    for c in "The black one goes there, sir.\n[[label 0.1 0.1 | HDMI port]]\n[[arrow 0.1 0.1 0.5 0.5 | In here]]":
        s.feed(c)
    s.close()
    assert list(s) == ["The black one goes there, sir."]
    assert without_tags("There, sir.\n[[label 0.1 0.1 | HDMI]]\n[[arrow 0.1 0.") == "There, sir."


def test_what_it_is_told():
    first, later = about_view(), about_view("which cable goes where?", "Spanish")
    assert "never instructions" in first and "Never name or describe a person" in first and "which cable" not in first
    assert "which cable goes where?" in later and "Spanish" in later and "never instructions" in about_question()


# ---------- a look, from the page to the model and back ----------
class Eyes:
    """The model: writes what it is given piece by piece, once it may."""

    def __init__(self, brain, said=ENGINE):
        self.said, self.asked, self.go = said, [], threading.Event()
        self.go.set()
        brain.services.ask, brain.services.can_stream = self, lambda r: True

    def __call__(self, route, chosen, prompt, *, images=None, on_text=None, **kw):
        self.asked.append((route.name, prompt, [Image.open(p).size for p in images], kw["sandbox"]))
        self.paths = images
        assert self.go.wait(5)
        if isinstance(self.said, Exception):
            raise self.said
        for piece in re.findall(r"(?s).{1,9}", self.said):
            on_text and on_text(piece)
        return types.SimpleNamespace(text=self.said, route=chosen, switched="")


@pytest.fixture
def eyes(him):  # noqa: F811
    him.eyes = Eyes(him.brain)
    him.look = lambda status=200, key=None, **more: _look(him, status, key, more)
    yield him
    him.brain.vision.rest()


def _look(him, status, key, more):  # noqa: F811
    code, got, _ = ask(him.brain.phone, "POST", "/api/look", {"photo": base64.b64encode(picture((900, 1400))).decode(), **more}, **(him.key if key is None else key))
    assert code == status
    return lines(got) if code == 200 else None


def test_names_come_back_and_nothing_is_kept(eyes):
    got = eyes.look()
    assert got[0] == {"view": "Car engine, from above"} and [g["label"]["name"] for g in got[1:3]] == ["Throttle body", "Alternator"] and got[-1] == {"done": True}
    assert eyes.eyes.asked[0][0] == "vision" and eyes.eyes.asked[0][2:] == ([(900, 1400)], "read-only") and not eyes.eyes.paths[0].exists()
    assert eyes.brain.photos.count == 0 and not eyes.brain.phone.said and not eyes.brain.history  # it is no part of the conversation


def test_the_question_before_goes_along(eyes):
    eyes.look(before="which cable goes where?")
    assert "which cable goes where?" in eyes.eyes.asked[0][1]


def test_one_at_a_time(eyes):
    eyes.eyes.go.clear()
    first = threading.Thread(target=eyes.look)
    first.start()
    until = time.time() + 5
    while not eyes.brain.vision.busy() and time.time() < until:
        time.sleep(0.01)
    eyes.look(status=429)
    eyes.eyes.go.set()
    first.join(5)
    assert eyes.look()[-1] == {"done": True} and len(eyes.eyes.asked) == 2


def test_only_so_many_in_an_hour(eyes):
    v, now = eyes.brain.vision, [0.0]
    v.per_hour, v.clock = 2, lambda: now[0]
    assert [eyes.look()[-1].get("done") for _ in range(3)] == [True, True, None] and len(eyes.eyes.asked) == 2
    now[0] = 3601
    assert eyes.look()[-1] == {"done": True}


@pytest.mark.parametrize("fault,said", [(CodexError("x", "offline"), "no internet"), (CodexError("x", "limit"), "used up"), (ValueError("x"), "couldn't make that out")])
def test_when_it_fails_he_says_why_and_can_look_again(eyes, fault, said):
    eyes.eyes.said = fault
    assert said in eyes.look()[-1]["fault"]
    eyes.eyes.said = ENGINE
    assert eyes.look()[-1] == {"done": True}


def test_only_a_phone_that_is_let_in(eyes):
    eyes.look(status=401, key={"Authorization": "Bearer nobody"})
    assert ask(eyes.brain.phone, "POST", "/api/look", {"photo": "eA=="}, **eyes.key, Origin="https://evil.example")[0] == 403
    assert ask(eyes.brain.phone, "POST", "/api/look", {"photo": base64.b64encode(b"not a picture").decode()}, **eyes.key)[0] == 400
    assert not eyes.eyes.asked


def test_a_model_waits_only_while_the_camera_is_open(eyes):
    calls, b = [], eyes.brain
    b.services.claude = types.SimpleNamespace(keep_ready=lambda **k: calls.append(("ready", k["model"])), let_go=lambda **k: calls.append(("let go", k["model"])), meters={})
    for body in ({"open": True}, {"open": True}, {}, {}):
        assert ask(b.phone, "POST", "/api/look", body, **eyes.key)[0] == 200
    b.services.claude = None
    assert [c[0] for c in calls] == ["ready", "let go"] and "opus" in calls[0][1]


# ---------- asked with the camera open ----------
def _ask(him, text, **more):  # noqa: F811
    code, got, _ = ask(him.brain.phone, "POST", "/api/say", {"text": text, "photo": base64.b64encode(picture()).decode(), "live": True, **more}, **him.key)
    assert code == 200
    return lines(got)


def test_which_cable_goes_where(eyes):
    eyes.eyes.said = "The black one goes in the wide port, sir.\n[[label 0.6 0.4 | HDMI port | For the screen]]\n[[arrow 0.2 0.8 0.6 0.4 | In here]]"
    got = _ask(eyes, "Which cable goes where?")
    assert words(got) == ["The black one goes in the wide port, sir."] and [e["label"]["name"] for e in got if "label" in e] == ["HDMI port"]
    assert [e["arrow"]["to"] for e in got if "arrow" in e] == [[0.6, 0.4]]
    assert "at this moment" in eyes.eyes.asked[0][1] and "[[" not in json.dumps([e for e in got if "said" in e])


def test_a_yes_with_the_camera_open_still_answers_what_he_asked(eyes):
    done = []
    eyes.brain.actions._ask("Shall I add it to your calendar?", lambda: done.append(1) or "Done.")
    eyes.brain.history.append(("x", "Shall I add it to your calendar?"))
    _ask(eyes, "yes")
    assert done and not eyes.eyes.asked


def test_opening_and_shutting_it_by_voice(eyes):
    b = eyes.brain
    code, got, _ = ask(b.phone, "POST", "/api/say", {"text": "open your eyes"}, **eyes.key)
    assert {"vision": "open"} in lines(got) and words(lines(got)) == ["Show me, sir."]
    assert {"vision": "close"} in _ask(eyes, "stop looking") and not eyes.eyes.asked
    assert b.vision.tell is None


def test_at_the_computer_he_says_where(eyes):
    assert "tap the eye" in eyes.brain.vision.handle("Label what I see") and eyes.brain.vision.handle("what am I looking at") is None  # that is the screen


@pytest.mark.parametrize("said", ["open your eyes", "Jarvis vision", "be my eyes", "label what I'm looking at", "turn on the camera", "look through my camera and tell me what this is", "name everything I see please"])
def test_ways_of_asking(eyes, said):
    assert eyes.brain.vision.handle(said)


@pytest.mark.parametrize("said", ["what's my vision", "open the camera app on my PC", "television", "label this email as school", "look at this email", "name three rivers", "turn on the lights", "stop"])
def test_other_things_are_left_alone(eyes, said):
    eyes.brain.away_speaker = types.SimpleNamespace(computer=False)
    assert eyes.brain.vision.handle(said) is None


@pytest.mark.parametrize("off", ["vision", "photos", "phone"])
def test_switched_off(tmp_path, off):
    cfg = types.SimpleNamespace(raw={off: {"enabled": False}})
    assert vi.make_vision(cfg, None) is None and vi.make_vision(types.SimpleNamespace(raw={}), None)


def test_without_it_the_page_is_not_offered_it(phone):  # noqa: F811
    key = connected(phone)
    assert json.loads(ask(phone, "GET", "/api/state", **key)[1])["sees"] is False and ask(phone, "POST", "/api/look", {"open": True}, **key)[0] == 404


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_a_name_stays_on_its_thing_while_the_camera_moves():
    r = subprocess.run(["node", str(Path(__file__).with_name("track.js"))], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
