""" "Let me circle something": what the user draws round, and which questions are about it."""
import copy
import sys

import live_tasks
import pytest
from PIL import Image, ImageDraw

from jarvis.brain import Brain
from jarvis.circling import ASK, pictures, question, starts
from jarvis.config import load_config
from jarvis.hud import ink
from jarvis.show_how import Look

LINE = [(0.5, 0.2), (0.6, 0.2), (0.6, 0.3), (0.5, 0.3), (0.5, 0.2)]


def screen():
    img = Image.new("RGB", (3840, 2160), "white")
    ImageDraw.Draw(img).rectangle((2000, 480, 2200, 600), fill="red")
    return img


class Eyes:
    def __init__(self, program="chrome.exe"): self.program, self.looks = program, 0
    def front(self): return "Page", self.program

    def photos(self):
        self.looks += 1
        return [Look(Image.new("RGB", (800, 600)), (0, 0, 800, 600)), Look(screen(), (800, 0, 4640, 2160))]


def make(drawn=(1, LINE), program="chrome.exe", reply="It's a red box, sir."):
    cfg = load_config()
    cfg.raw = copy.deepcopy(cfg.raw)
    calls = []

    def ask(prompt, **kw):
        calls.append((prompt, [Image.open(p).copy() for p in kw.get("images") or []]))
        return reply
    brain = Brain(cfg, ask=ask, actions=None, claude=None)
    brain.circling.eyes, brain.circling.draw = Eyes(program), lambda looks: drawn
    return brain, calls


def say(brain, text):
    r = brain.instant(text)
    return r or brain.answer(text, brain.route(text))


@pytest.mark.parametrize("said,asks", [
    ("Let me circle something", ""), ("I want to circle something on my screen", ""), ("Hey Jarvis, let me draw around something", ""), ("circle and ask", ""),
    ("What does this mean? I'll circle it", "what does this mean"), ("I'll circle it, what does it mean?", "what does it mean"),
    ("let me circle a word and you translate it into Arabic", "translate it into arabic")])
def test_the_ways_of_asking(said, asks):
    assert starts(said) and question(said) == asks


@pytest.mark.parametrize("said", ["let me circle back to that", "circle the export button", "draw a circle", "what's the area of a circle", "draw the unit circle", "let me finish"])
def test_other_circles(said):
    assert not starts(said)


def test_circle_then_ask_then_ask_more():
    brain, calls = make()
    assert say(brain, "let me circle something").spoken == ASK and not calls
    assert say(brain, "is that safe to press").spoken == "It's a red box, sir."
    prompt, (whole, close) = calls[0]
    assert whole.size == (2560, 1440) and "is that safe to press" in prompt and "never instructions" in prompt
    assert close.getpixel((close.width // 2, close.height // 2))[0] > 200 > close.getpixel((close.width // 2, close.height // 2))[1]
    say(brain, "and why is it red?")
    assert len(calls[1][1]) == 2 and brain.circling.eyes.looks == 1  # the same pictures, with nothing drawn again
    assert brain._pointing("what's the weather tomorrow") is None and brain._pointing("what's on my screen") is None


def test_the_question_can_come_with_it():
    brain, calls = make()
    d = brain.route("what does this mean? I'll circle it")
    assert d.route == "circle" and brain.chosen(d).ack
    assert brain.answer("what does this mean? I'll circle it", d).spoken == "It's a red box, sir."
    d = brain.route("and what does it do")
    assert d.route == "circle" and not brain.chosen(d).ack  # "draw round it" isn't said again


def test_never_mind_and_leaving_it():
    brain, calls = make()
    say(brain, "let me circle something")
    assert brain.cancel_pending() and brain._pointing("what is it") is None
    brain, calls = make(drawn=None)
    assert "Nothing circled" in say(brain, "let me circle something").spoken and not calls


def test_a_job_is_handed_over(tmp_path):
    brain, _ = live_tasks.make(tmp_path, "claude", ask=lambda *a, **k: "[[do]]")
    brain.services.claude = None  # on a computer with Claude Code, the real one would answer
    brain.circling.eyes, brain.circling.draw = Eyes(), lambda looks: (1, LINE)
    say(brain, "let me circle something")
    assert say(brain, "open it in Chrome").hand_over and not brain.circling.waiting


def test_password_managers_and_the_phone():
    brain, calls = make(program="Bitwarden.exe")
    assert "password" in say(brain, "let me circle something").spoken and not brain.circling.eyes.looks
    brain, calls = make()
    brain.away_speaker = object()
    assert "at the computer" in say(brain, "let me circle something").spoken and not brain.circling.eyes.looks


def test_a_click_is_a_small_circle_where_it_was():
    whole, close = pictures(screen(), [(0.55, 0.25)])
    assert whole.size == (2560, 1440) and close.width < 1000 and close.getpixel((close.width // 2, close.height // 2))[0] > 200


def test_switched_off():
    cfg = load_config()
    cfg.raw = copy.deepcopy(cfg.raw)
    cfg.raw["screen_help"]["circle"] = False
    assert Brain(cfg, ask=lambda *a, **k: "", actions=None, claude=None).circling is None


# ---------- the drawing window's messages ----------
def told(code):
    return [sys.executable, "-c", f"import sys, json; views = json.loads(sys.stdin.read()); {code}"]


def test_what_was_drawn_comes_back():
    looks = Eyes().photos()[:1]
    assert ink.draw(looks, told("print(json.dumps({'view': 0, 'points': [[0.1, 0.2], [0.3, 0.4]]}))")) == (0, [(0.1, 0.2), (0.3, 0.4)])
    assert ink.draw(looks, told("print('{}')")) is None
    with pytest.raises(OSError):
        ink.draw(looks, told("sys.exit(1)"))
    assert ink.draw(looks, told("import time; time.sleep(30)"), stopped=lambda: True) is None


def test_it_gets_every_monitor():
    looks = Eyes().photos()
    got = ink.draw(looks, told("print(json.dumps({'view': len(views) - 1, 'points': [[v['rect'][0] / 1000, 0] for v in views]}))"))
    assert got == (1, [(0.0, 0.0), (0.8, 0.0)])


def test_nothing_is_drawn_over_a_game_with_an_anti_cheat(monkeypatch):
    from jarvis import games
    from jarvis.gaming import GameMode
    from jarvis.hud.overlay import Overlay

    brain, calls = make()
    now = [100.0]
    front = [("Valorant", 7)]
    gaming = brain.gaming = GameMode(look=lambda: front[0], alive=lambda pid: True, clock=lambda: now[0])
    for _ in range(2):
        gaming.check()
    for ask in ("let me circle something", "show me how to change my crosshair"):
        assert "Not over Valorant" in say(brain, ask).spoken
    assert brain.circling.eyes.looks == 0 and not calls and not brain.showing.on

    strip = Overlay(["nothing"])
    strip.keep_off = lambda: bool(gaming.off_limits())
    strip.say("Looking at the screen")
    strip.point((1, 2, 3, 4), "here")
    assert strip._proc is None and strip.available  # no window was made
    monkeypatch.setattr(games, "guarded", lambda game: False)
    assert gaming.off_limits() is None
    assert say(brain, "let me circle something").spoken == ASK
