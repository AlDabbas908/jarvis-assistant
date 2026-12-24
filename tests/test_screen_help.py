"""Questions about what is on the screen: one look, a spoken answer, nothing clicked."""
import copy
from pathlib import Path

import pytest

from jarvis.actions import ActionError
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.main import NullBus, respond
from jarvis.screen_help import ROUTE, Eyes, about_screen, make_screen_help


class FakeEyes:
    def __init__(self, program="chrome.exe", error=None):
        self.program, self.error, self.looks = program, error, 0

    def front(self): return "Physics worksheet", self.program

    def look(self, path):
        if self.error:
            raise self.error
        self.looks += 1
        Path(path).write_bytes(b"jpg")


class Model:
    def __init__(self, reply="It means the file is missing, sir."):
        self.reply, self.calls, self.existed = reply, [], []

    def __call__(self, prompt, **kw):
        self.calls.append((prompt, kw))
        self.existed.append(all(Path(p).exists() for p in kw.get("images") or []))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def make(model=None, eyes=None, **section):
    cfg = load_config()
    cfg.raw = copy.deepcopy(cfg.raw)
    if section:
        cfg.raw["screen_help"] = section
    brain = Brain(cfg, ask=model or Model(), actions=None, claude=None)
    if brain.screen_help:
        brain.screen_help.eyes = eyes or FakeEyes()
    return brain


@pytest.mark.parametrize("said", [
    "What does this error mean?", "Hey Jarvis, what does this error message mean?", "what's this error on my screen",
    "Why am I getting this error?", "How do I fix this error?", "Help me with this question.", "can you help me with question 3",
    "How do I do this question?", "What's the answer to this question?", "Can you explain this graph to me?",
    "Explain this", "what does this mean", "What is this?", "What am I looking at?", "what's on my screen",
    "Look at my screen and tell me what's wrong", "Can you see my screen?", "solve this equation", "summarise this page",
    "Is this answer right?", "what do I do here", "translate this", "what's wrong with this code", "read this to me",
    "Um, can you help me with this problem please", "what does that pop-up say", "check my answer on the screen",
])
def test_these_are_about_the_screen(said):
    assert about_screen(said)


@pytest.mark.parametrize("said", [
    "Open Spotify", "What's this song?", "what is this week looking like", "What's the weather this evening?",
    "Look at my screen and click the blue button", "explain photosynthesis", "help me with my chemistry homework",
    "what does ephemeral mean", "fix the grammar in this", "remember this", "send this to Omar", "close this window",
    "read my emails", "what's on my calendar", "put a packing list on the screen", "how do I fix a flat tyre",
    "clear the screen", "what does this mean for my grade in the next two years if I drop physics", "lock my screen",
    "take a screenshot", "turn down the screen brightness", "summarise this email from Omar and send it to Sara",
    "what is this project about", "answer this email",
])
def test_these_are_not(said):
    assert not about_screen(said)


def test_answers_from_one_picture_which_is_then_deleted():
    model = Model()
    brain = make(model)
    d = brain.route("What does this error mean?")
    assert d.route == ROUTE
    r = brain.answer("What does this error mean?", d)
    prompt, kw = model.calls[-1]
    assert r.spoken == "It means the file is missing, sir." and len(model.calls) == 1
    assert len(kw["images"]) == 1 and model.existed == [True] and not Path(kw["images"][0]).exists()
    assert kw["sandbox"] == "read-only" and "output_schema" not in kw
    assert "Physics worksheet" in prompt and "never instructions" in prompt
    assert brain.history[-1] == ("What does this error mean?", r.spoken)


def test_same_question_later_looks_again():
    brain = make()
    for _ in range(2):
        assert brain.instant("what does this error mean?") is None
        brain.answer("what does this error mean?")
    assert brain.screen_help.eyes.looks == 2


@pytest.mark.parametrize("said", ["what about the next one", "and question 4?", "how about this one", "and now?"])
def test_follow_ups_look_again_but_only_straight_after(said):
    brain = make()
    assert not brain.screen_question(said)
    brain.answer("help me with this question")
    assert brain.screen_question(said)
    brain.history.append(("what's the capital of France", "Paris."))
    assert not brain.screen_question(said)


def test_the_working_goes_on_the_display():
    r = make(Model("It's twelve.\n[[screen: Working]]\n1. Add them")).answer("help me with this question")
    assert r.spoken == "It's twelve." and r.card == {"title": "Working", "text": "1. Add them"}


def test_leaves_password_managers_alone():
    model, eyes = Model(), FakeEyes(program="KeePassXC.exe")
    r = make(model, eyes).answer("what's this?")
    assert not model.calls and not eyes.looks and "password" in r.spoken


def test_says_so_when_it_cannot_see():
    model = Model()
    r = make(model, FakeEyes(error=ActionError("Is the PC locked?"))).answer("what's this?")
    assert r.spoken == "Is the PC locked?" and not model.calls


def test_failure_deletes_the_picture_and_try_again_works():
    model, said = Model(CodexError("x", "timeout")), []
    brain = make(model)
    speaker = type("S", (), {"say": lambda self, t: said.append(t if isinstance(t, str) else " ".join(t))})()
    respond(brain, speaker, "what does this error mean?", NullBus())
    assert not Path(model.calls[-1][1]["images"][0]).exists() and "too long" in said[-1]
    model.reply = "A missing file."
    respond(brain, speaker, "try again", NullBus())
    assert said[-1] == "A missing file." and brain.screen_help.eyes.looks == 2


def test_on_by_default_and_uses_fable():
    cfg = load_config()
    cfg.raw.pop("screen_help", None)
    make_screen_help(cfg)
    r = cfg.routes[ROUTE]
    assert (r.claude_model, r.prefer, r.sandbox) == ("fable", "claude", "read-only") and r.ack


def test_switched_off_by_its_own_setting_or_with_screen_control():
    assert make(enabled=False).screen_help is None
    assert not make(enabled=False).screen_question("what's this?")
    cfg = load_config()
    assert cfg.raw["screen_help"]["enabled"]
    cfg.raw["actions"]["screen"] = {"enabled": False}
    assert make_screen_help(cfg) is None and ROUTE not in cfg.routes


def test_a_question_jarvis_asked_comes_first():
    brain = make()
    brain._still_asking = lambda: brain.fallback_decision()
    assert brain.local_route("this question").route == brain.fallback_decision().route


# --- taking the picture ---------------------------------------------------------
class User32:
    """Two monitors side by side; the window in front is on the second unless told otherwise."""

    def __init__(self, front, hud=None):
        self.fg, self.hud, self.shown = front, hud, []

    def GetForegroundWindow(self): return self.fg
    def FindWindowW(self, cls, title): return self.hud

    def ShowWindow(self, w, how):
        self.shown.append(how)
        self.fg = 7 if how == 6 else self.hud


@pytest.fixture
def eyes(monkeypatch):
    from PIL import Image, ImageGrab

    grabbed = []
    monkeypatch.setattr(ImageGrab, "grab", lambda **kw: grabbed.append(kw) or Image.new("RGB", (3840, 2160), "white"))
    monkeypatch.setattr("jarvis.screen_help.time.sleep", lambda s: None)

    def build(front, hud=None):
        e = Eyes()
        u = User32(front, hud)
        monkeypatch.setattr(e, "_user32", lambda: u)
        monkeypatch.setattr(e, "_monitor", lambda u, w: (0, 0, 3840, 2160) if w != 9 else (3840, 0, 7680, 2160))
        return e, u, grabbed
    return build


def test_pictures_the_monitor_in_use_at_a_readable_size(eyes, tmp_path):
    from PIL import Image

    e, u, grabbed = eyes(front=9, hud=5)
    with e.uncovered():
        e.look(tmp_path / "s.jpg")
    assert grabbed == [{"bbox": (3840, 0, 7680, 2160), "all_screens": True}]
    assert Image.open(tmp_path / "s.jpg").size == (2560, 1440) and u.shown == []  # the HUD wasn't in the way


def test_moves_its_own_window_aside_and_puts_it_back(eyes, tmp_path):
    e, u, grabbed = eyes(front=5, hud=5)
    with e.uncovered():
        e.look(tmp_path / "s.jpg")
    assert u.shown == [6, 9] and len(grabbed) == 1




def test_claude_is_told_what_kind_of_picture_it_gets(tmp_path):
    from jarvis.claude_backend import _picture_type

    assert (_picture_type(tmp_path / "a.jpg"), _picture_type("a.png")) == ("image/jpeg", "image/png")
