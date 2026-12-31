"""Where the features that decide who he listens to meet: whose voice it is, Arabic, a lesson, and who has the voice."""
import re

import pytest
import test_lessons
from test_arabic import Bus, Model
from test_my_voice import loop
from test_voice_loop import ANSWER

from jarvis import friday, main as jmain, personality
from jarvis.brain import Brain

ASKED = {"احكيلي عن روما": "Tell me about rome"}


def talk(monkeypatch, heard, who, first=None, **kw):
    """The voice loop with everything on. first(brain): what is so before anything is said. Returns also the model that puts Arabic into English."""
    model, real = Model(**ASKED), Brain.__init__

    def made(self, *a, **k):
        real(self, *a, **k)
        self.tongues.by("ar").ask = model
        if first:
            first(self)
    monkeypatch.setattr(Brain, "__init__", made)
    kw.setdefault("one_breath", [True] * 6)
    said, _, brain, _ = loop(monkeypatch, heard, who, bus=Bus(), **kw)
    return said, brain, model


def test_what_someone_else_says_in_arabic_goes_to_no_model(monkeypatch):
    said, brain, model = talk(monkeypatch, ["احكيلي عن روما"], ["other"])
    assert len(said) == 1 and "didn't sound like you" in said[0]
    assert not model.prompts and not brain.history


@pytest.mark.parametrize("me", ["it's me", "أنا", "هذا أنا"])
def test_it_was_me_in_arabic(monkeypatch, me):
    said, brain, model = talk(monkeypatch, ["احكيلي عن روما", me], ["other", "short"])
    assert said[1].startswith(tuple(x.split(",")[0] for x in personality.SORRY)) and brain.history[0][0] == "Tell me about rome"
    assert any("احكيلي عن روما" in p for p in model.prompts)


def test_stop_in_arabic_is_anyones(monkeypatch):
    said, _, model = talk(monkeypatch, ["وقف"], ["other"])
    assert said == [] and not model.prompts


def in_a_lesson(folder):
    def first(brain):
        brain.lessons = test_lessons.make(folder)[0]
        brain.lessons.handle("take notes on this lesson")
        brain.lessons.begin()
    return first


def test_nobody_is_told_off_aloud_in_a_lesson(monkeypatch, tmp_path):
    test_lessons.with_taps(monkeypatch)
    said, brain, model = talk(monkeypatch, ["Hey Jarvis, what is the capital of France?", "احكيلي عن روما", "Hey Jarvis, stop."], ["other", "other", "me"], in_a_lesson(tmp_path))
    assert len(said) == 1 and "stopped listening" in said[0] and not model.prompts


def test_a_lesson_is_ended_in_arabic(monkeypatch, tmp_path):
    test_lessons.with_taps(monkeypatch)
    said, brain, _ = talk(monkeypatch, ["وقف"], ["me"], in_a_lesson(tmp_path))
    assert "stopped listening" in said[0] and not brain.lessons.on


def test_friday_turns_strangers_away_without_a_sir(monkeypatch):
    said, brain, _ = talk(monkeypatch, ["Hey Friday", "what's the time?", "it's me"], ["me", "other", "short"])
    assert brain.cast.who == "friday"
    assert set(said) & set(friday.LINES["SORRY"]) and said[-1].startswith("It's ")  # nobody called him, so he said nothing, and "it's me" was enough
    assert not any(re.search(r"\bsir\b", s) for s in said[1:])  # the first is Jarvis, handing over


def test_a_stranger_does_not_bring_friday(monkeypatch):
    said, brain, _ = talk(monkeypatch, ["Hey Friday, open Spotify"], ["other"])
    assert brain.cast.who == "jarvis" and len(said) == 1


def test_friday_in_arabic_needs_no_model_for_her_own_lines_and_says_no_sir(monkeypatch):
    brain = Brain(jmain.load_config(), ask=lambda *a, **k: ANSWER)
    arabic = brain.tongues.by("ar")
    model = arabic.ask = Model()
    brain.cast.friend = "Omar"
    arabic.join(brain.cast)
    from jarvis import friday, personality, ultron

    was = arabic.line("On it.")
    for who, them in (("friday", friday), ("ultron", ultron)):
        brain.cast._change(who)
        for name in ("FILLERS", "STILL_WORKING", "NOT_CAUGHT", "ENDINGS"):
            for _ in range(20):
                line = arabic.line(personality.pick(getattr(personality, name), user="sir"))
                assert re.search("[\u0621-\u064a]", line)
                assert who != "friday" or "سيدي" not in line
        assert ("Omar" if who == "friday" else "سيدي") in arabic.how
    assert not model.prompts and was
    brain.cast._change("jarvis")
    assert "composed butler" in arabic.how


def test_friday_has_a_voice_of_her_own_in_arabic():
    import types

    import numpy as np

    from jarvis import friday, ultron
    from jarvis.voice_out import StreamingSpeaker

    sp, used = StreamingSpeaker(), []
    sp.arabic = types.SimpleNamespace(ready=True, make=lambda text, rate, pace, voice="": used.append(voice) or np.zeros(4, np.float32))
    for guise in (None, friday.VOICE, friday.VOICE.stand_in, ultron.VOICE):
        sp.guise = guise
        sp._made("مرحبا", 1.0)
    assert used == ["", "lv_female", "lv_female", ""]
