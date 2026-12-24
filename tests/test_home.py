"""Friday or Ultron as the one who is there each time: "always be Ultron", and in the settings (`starts_as`)."""
import shutil
import types

import numpy as np
import pytest

from jarvis import main as jmain
from jarvis import personality
from jarvis.brain import Brain
from jarvis.cast import OTHERS, Cast
from jarvis.config import ROOT, load_config, read_settings
from jarvis.voice_in import WakeWord


@pytest.fixture(autouse=True)
def jarvis_again():
    yield
    personality.speak_as(None)


def make(home="jarvis", who="", said="", kept=True, **kw):
    c = Cast(home=home, **kw)
    c.saved = []

    def keep(who):
        c.saved.append(who)
        if kept:
            c.home = who
        return kept
    c.keep = keep
    if who and who != c.who:
        c.become(who)
    c.lately, c.spoke_at = lambda: (said, False), c.now()
    return c


@pytest.mark.parametrize("said, who", [
    ("Always be Ultron", "ultron"), ("Jarvis, always be Ultron from now on", "ultron"), ("Use Friday from now on", "friday"), ("Switch to Ultron forever", "ultron"), ("I want Ultron for good", "ultron"),
    ("Make Friday my default assistant", "friday"), ("Make Ultron the default", "ultron"), ("Set the default assistant to Ultron", "ultron"), ("Set Friday as the default", "friday"), ("Always start as Friday", "friday"),
    ("Start as Ultron by default", "ultron"), ("Can you always use Friday please", "friday"), ("I want you to be Ultron permanently", "ultron"), ("I always want Friday", "friday"), ("Ultron forever", "ultron"),
    ("From now on be Friday", "friday"), ("Friday should be the default", "friday"), ("My default assistant should be Ultron", "ultron"), ("Stay as Ultron from now on", "ultron")])
def test_for_good_by_voice(said, who):
    c = make()
    assert c.wants(said) == who == c.for_good(said)
    line, more = c.handle(said)
    assert more["to"] == who == c.who == c.home and c.saved == [who]
    assert any(line.lower().endswith(l.removeprefix("And ").lower()) for l in OTHERS[who].FOR_GOOD)


@pytest.mark.parametrize("said", ["Switch to Ultron", "Wake up Ultron", "Hey Friday", "Ultron mode", "Bring Friday in", "Switch to Ultron for now"])
def test_an_ordinary_switch_is_not_for_good(said):
    c = make()
    assert c.handle(said)[1]["to"] and c.saved == [] and c.home == "jarvis"


@pytest.mark.parametrize("said", ["I don't want Ultron forever", "I'm always free on Friday", "Is Ultron always this rude?", "Move padel to Friday from now on", "Remind me every Friday from now on", "Ultron is the best film forever",
                                  "Always remind me on Friday", "Make Chrome the default browser", "Always be nice", "Do I always have maths on Friday?", "Stay in dark mode from now on"])
def test_what_is_about_something_else(said):
    for c in (make(), make("ultron"), make("friday", "ultron")):
        assert c.for_good(said) is None


def test_friday_may_be_the_day():
    c = make(said="Padel is on Thursday, sir. Which day suits you?")
    assert c.for_good("Friday from now on") is None and c.for_good("Use Friday from now on") is None
    assert c.for_good("Make Friday my default assistant") == "friday" == c.for_good("Always start as Friday")


def test_the_one_who_is_here_stays():
    c = make(who="ultron")
    line, more = c.handle("Stay like this forever")
    assert c.saved == ["ultron"] and more == {} and line[0].isupper() and not line.startswith("And")
    assert c.for_good("Stay like this forever") is None  # they do already
    c = make("ultron")
    line, more = c.handle("Always be Jarvis")
    assert more["to"] == "jarvis" == c.home and c.saved == ["jarvis"]


def test_it_couldnt_be_kept():
    c = make(kept=False)
    line, more = c.handle("Always be Ultron")
    assert "couldn't be saved" in line and more["to"] == "ultron" and c.home == "jarvis"


def test_there_from_the_start():
    c = make("friday", user="sir", friend="Sam Hill")
    assert c.on and c.who == "friday" and c.voice is OTHERS["friday"].VOICE
    assert personality.in_character("All systems ready, sir.") == "All systems ready." and personality.pick(personality.WOKEN) in [l.replace("{friend}", "Sam") for l in OTHERS["friday"].LINES["WOKEN"]]
    assert "Friday" in c.about() and Cast(home="nobody").who == "jarvis" and not Cast().on


@pytest.mark.parametrize("home, who, said, to", [
    ("ultron", "friday", "Friday, you can go", "ultron"), ("ultron", "friday", "Go back to normal", "ultron"), ("ultron", "friday", "Switch back", "ultron"), ("ultron", "jarvis", "Switch back", "ultron"),
    ("friday", "jarvis", "Back to normal", "friday"), ("ultron", "friday", "Switch back to Jarvis", "jarvis"), ("ultron", "friday", "Jarvis, come back", "jarvis"),
    ("ultron", "ultron", "Ultron, go away", "jarvis"), ("ultron", "ultron", "Switch to Jarvis", "jarvis"), ("jarvis", "ultron", "Switch back", "jarvis"), ("ultron", "jarvis", "Open Spotify", None)])
def test_who_comes_back(home, who, said, to):
    assert make(home, who).wants(said) == to


def test_it_is_kept_and_on_the_settings_screen(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path)
    brain = Brain(load_config(tmp_path / "config.yaml"), ask=lambda *a, **k: None)
    row = next(r for p in brain.settings.picture()["pages"] for r in p["rows"] if r["key"] == "starts_as")
    assert row["value"] == "jarvis" == brain.cast.who
    reply = brain.instant("Always be Ultron")
    assert reply.details["to"] == "ultron" and read_settings(tmp_path) == {"starts_as": "ultron"} and brain.cast.home == "ultron"
    again = Brain(load_config(tmp_path / "config.yaml"), ask=lambda *a, **k: None)
    assert again.cast.who == "ultron"
    assert again.settings.change("starts_as", "friday") == {"ok": True, "waits": False} and again.cast.home == "friday" and again.cast.who == "ultron"
    assert not again.settings.change("starts_as", "nobody")["ok"]


def test_waking_to_either():
    class Hears:
        def __init__(self, at, score):
            self.at, self.score, self.resets = at, score, 0

        def predict(self, frame):
            return {"x": self.score if frame[0] == self.at else 0.0}

        def reset(self):
            self.resets += 1
    w = WakeWord.__new__(WakeWord)
    w.threshold, w.model, w.second = 0.5, Hears(1, 0.9), None
    frames = [np.full(1280, n, np.int16) for n in (0, 1, 2)]
    assert [w.heard(f) for f in frames] == [False, True, False]
    w.second = Hears(2, 0.2)
    assert [w.heard(f) for f in frames] == [False, True, True]
    w.forget()
    assert w.second.resets == 1


@pytest.mark.parametrize("home, too", [("jarvis", None), ("ultron", "hey ultron"), ("friday", "hey friday")])
def test_the_wake_word_follows_the_choice(monkeypatch, tmp_path, home, too):
    asked = []

    class Wake:
        def __init__(self, *a):
            pass

        def twin(self):
            return self

        def listen_too(self, phrases, folder):
            asked.extend(phrases)
            raise OSError("no internet")  # "Hey Jarvis" goes on working
    monkeypatch.setattr("jarvis.voice_in.WakeWord", Wake)
    monkeypatch.setattr("jarvis.voice_in.Transcriber", lambda *a, **k: "ears")
    monkeypatch.setattr(jmain, "_other_ears", lambda brain: None)
    monkeypatch.setattr(jmain, "_hotwords", lambda *a: "")
    brain = types.SimpleNamespace(cfg=types.SimpleNamespace(voice={}, path=lambda p: tmp_path), services=types.SimpleNamespace(claude=None), at_chess=None, actions=None,
                                  cast=Cast(home=home), log=types.SimpleNamespace(error=lambda *a: None))
    ears, wakes = jmain._load_ears(brain, "wakeword", None)
    assert ears == "ears" and len(wakes) == 2 and asked[:1] == ([too] if too else [])
