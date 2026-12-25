"""How the user sounds, and what he makes of it (mood.py)."""
import json
import re
from datetime import datetime

import numpy as np
import pytest

from jarvis import mood, personality
from jarvis.mood import Moods, measure, sign, syllables


class Cfg:
    def __init__(self, **raw):
        self.raw = {"user_name": "sir", **raw}


def moods(path=None, hour=15, **raw):
    m = Moods(Cfg(**raw), path, now=lambda: datetime(2026, 12, 25, hour, 30))
    m.t = 1000.0
    m.clock = lambda: m.t
    return m


SAID = "what have I got on tomorrow after the maths lesson"  # 13 syllables


def sound(pace, loud=0.1, words=SAID):
    n = int(syllables(words) / pace * mood.RATE)
    return (loud * np.sin(np.arange(n) * 0.08)).astype(np.float32)


def talk(m, pace, loud=0.1, gap=20):
    m.t += gap
    m.listen(sound(pace, loud), SAID)


def used_to(m, pace=4.5, times=20):
    for i in range(times):
        talk(m, pace + 0.3 * (-1) ** i)
    m.t += 1000
    return m


# ---------- words ----------
@pytest.mark.parametrize("said, is_", [
    ("Quickly, what's the capital of Peru?", "rushed"), ("I'm late, what's the weather?", "rushed"), ("I'm running so late", "rushed"), ("Hurry up, Jarvis", "rushed"),
    ("When's my next lesson, make it quick", "rushed"), ("I've got to go now, what do I need?", "rushed"), ("Just tell me the answer", "rushed"),
    ("Quickly email Omar that I'm late", "rushed"), ("haha nice one", "relaxed"), ("I'm so bored", "relaxed"), ("No rush, but what's on tomorrow?", "relaxed"), ("I'm not in a hurry", "relaxed"),
    ("Ugh, what now?", "tense"), ("I'm so stressed about this", "tense"), ("This is so annoying", "tense"), ("I'm not stressed", "fine"), ("I’m fine", "fine"),
    # and what says nothing about them
    ("What's the time?", ""), ("How quickly does light travel?", ""), ("Tell Omar I'm late", ""), ("Text Sara haha", ""), ("Play Not Again", ""), ("Remind me tomorrow to hurry up", ""),
    ("I'm not sure what this means", ""), ("Is my homework late?", ""), ("Write an essay about stress", ""), ("Translate I'm so angry into French", ""), ("How are you?", ""),
])
def test_what_the_words_speak_of(said, is_):
    assert sign(said) == is_


def test_words_count_at_once_and_wear_off():
    m = moods()
    m.hear("Quickly, what's on tomorrow?")
    assert m.current == "rushed" and m.short and m.humour(0.2) == 0 and m.manner() == (mood.PACES["rushed"], 1.0) and "hurry" in m.about()
    m.hear("And after that?")
    assert m.current == "rushed"
    m.t += mood.LASTS["words"]
    assert m.current == "" and m.about() == "" and m.manner() == (1.0, 1.0)


def test_saying_that_it_is_not_so_ends_it():
    m = used_to(moods())
    m.hear("I'm so stressed")
    m.hear("I'm fine")
    assert m.current == ""
    talk(m, 9)
    assert m.current == ""  # and how it sounds doesn't bring it back at once


def test_he_jokes_more_when_they_are_at_ease_but_never_when_told_not_to():
    m = moods()
    m.hear("haha")
    assert m.humour(0.2) == 0.5 and m.humour(0.9) == 1.0 and m.humour(0) == 0


# ---------- voice ----------
def test_how_fast_words_were_said():
    assert syllables("what's on tomorrow") == 5 and syllables("table 25") == 5 and syllables("شو عندي") == 0
    pace, level = measure(sound(4), SAID)
    assert pace == pytest.approx(4, abs=0.1) and level == pytest.approx(-23, abs=0.2)
    assert measure(sound(4), "yes please") is None and measure(np.zeros(16000, np.float32), SAID) is None and measure(sound(4)[:0], SAID) is None


def test_the_voice_says_nothing_until_he_knows_it():
    m = moods()
    for _ in range(mood.KNOWN - 2):
        talk(m, 4.5)
    talk(m, 8)
    assert m.current == "" and "still learning" in m.handle("How do I sound?")


def test_talking_much_faster_than_usual_is_a_hurry():
    m = used_to(moods())
    talk(m, 4.7)
    assert m.current == ""
    talk(m, 7)
    assert m.current == "rushed" and "faster than you usually" in m.handle("how do I sound?")
    talk(m, 4.3)
    assert m.current == ""


def test_a_little_faster_takes_a_few_and_a_little_slower_is_at_ease():
    m = used_to(moods())
    talk(m, 5.3), talk(m, 5.3)
    assert m.current == ""
    talk(m, 5.3)
    assert m.current == "rushed"
    m.t += 1000
    for _ in range(3):
        talk(m, 3.6)
    assert m.current == "relaxed"


def test_one_odd_sentence_barely_moves_what_is_usual():
    m = used_to(moods())
    was = m.pace.mean
    talk(m, 10)
    assert abs(m.pace.mean - was) < 0.1


def test_words_count_for_more_than_the_voice():
    m = used_to(moods())
    m.hear("I'm so stressed")
    talk(m, 9)
    assert m.current == "tense"


# ---------- late ----------
@pytest.mark.parametrize("hour, quiet", [(22, False), (23, True), (3, True), (6, True), (7, False), (15, False)])
def test_he_keeps_his_voice_down_in_the_quiet_hours(hour, quiet):
    m = moods(hour=hour)
    assert m.quiet is quiet and m.manner()[1] == (mood.SOFTER if quiet else 1.0) and ("late at night" in m.about()) is quiet
    assert moods(hour=hour, headsup={"quiet_from": "14:00", "quiet_until": "16:00"}).quiet is (hour == 15)


def test_not_when_they_talk_up_themselves_or_for_what_has_to_be_heard():
    m = used_to(moods(hour=1))
    talk(m, 4.5, loud=0.1)
    assert m.quiet
    talk(m, 4.5, loud=0.4)
    assert not m.quiet
    m.t += 1000
    m.hear("hurry up")
    with m.as_usual():
        assert m.manner() == (1.0, 1.0) and m.about() == "" and not m.short
    assert m.manner() == (mood.PACES["rushed"], mood.SOFTER)


# ---------- by voice ----------
def test_switching_it():
    m = moods(hour=1)
    m.hear("hurry up")
    assert "whatever your mood" in m.handle("Jarvis, stop reading my mood please")
    m.hear("hurry up")
    assert not m.on and m.manner() == (1.0, 1.0) and m.about() == "" and m.humour(0.2) == 0.2 and "not reading" in m.handle("how do I sound")
    assert m.handle("Read my mood again") and m.on and m.quiet
    assert m.handle("don't be so quiet at night") and not m.quiet and m.on
    assert m.handle("be quiet at night") and m.quiet and m.handle("Why are you being so quiet?").count("late") == 1


@pytest.mark.parametrize("said", ["be quiet", "talk normally", "what's the mood of this poem", "play some mood music", "how do I sound smarter in my essay", "turn off the lights", "stop checking my email", "why are you here"])
def test_what_is_about_something_else(said):
    assert moods().handle(said) is None


# ---------- keeping it ----------
def test_only_averages_are_kept_and_can_be_forgotten(tmp_path):
    f = tmp_path / ".jarvis_mood.json"
    m = used_to(moods(f))
    kept = json.loads(f.read_text())
    assert set(kept) == {"pace", "level"} and all(isinstance(x, (int, float)) for v in kept.values() for x in v)
    again = moods(f)
    assert again.pace.n == m.pace.n and again.pace.mean == pytest.approx(m.pace.mean, abs=0.01)
    again.forget()
    assert not f.exists() and moods(f).pace.n == 0
    f.write_text('{"pace": "what"}')
    assert moods(f).pace.n == 0


# ---------- in the rest of him ----------
@pytest.fixture
def brain():
    from jarvis.brain import Brain
    from jarvis.config import load_config

    b = Brain(load_config(), ask=lambda *a, **k: "{}")
    b.moods.now = lambda: datetime(2026, 12, 25, 15, 0)
    yield b
    personality.mood = None


def test_it_is_in_the_prompt_of_an_answer_and_not_in_that_of_a_plan(brain, monkeypatch):
    monkeypatch.setattr("jarvis.brain.random.random", lambda: 0.3)  # over 0.2 and under 0.5
    usual, plan = brain.build_prompt("what's a quasar"), brain._plan_prompt("open Spotify")
    assert "sounds" not in usual and "you may add one brief, dry" not in usual
    brain.moods.hear("I'm so bored haha")
    assert "sounds relaxed" in brain.build_prompt("what's a quasar") and "you may add one brief, dry" in brain.build_prompt("what's a quasar")
    brain.moods.hear("hurry up")
    hurried = brain.build_prompt("what's a quasar")
    assert "in a hurry" in hurried and "changes nothing about what you do" in hurried and "you may add one brief, dry" not in hurried
    without_clock = lambda p: re.sub(r"\d\d?:\d\d(?::\d\d)?", "", p)
    assert without_clock(brain._plan_prompt("open Spotify")) == without_clock(plan)


def test_stock_lines_are_short_and_plain_in_a_hurry(brain):
    brain.moods.hear("hurry up")
    lines = {personality.pick(personality.FILLERS, user="sir") for _ in range(60)}
    assert lines <= {l.format(user="sir") for l in personality.FILLERS if not l.startswith("~") and len(l.replace("{user}", "sir")) <= personality.SHORT_LINE}
    assert personality.pick(personality.GOODBYES, user="sir")


def test_switching_it_by_voice_is_kept_and_needs_no_model(brain, monkeypatch):
    kept = []
    monkeypatch.setattr("jarvis.settings.save_settings", lambda more, folder: kept.append(more))
    reply = brain.instant("stop reading my mood")
    assert reply.details["local"] == "mood" and not brain.moods.on and kept == [{"mood": {"enabled": False}}]
    assert brain.instant("read my mood").details["local"] == "mood" and brain.moods.on


def test_the_speaker_goes_by_it():
    from jarvis.voice_out import Sample, StreamingSpeaker

    class Voice(StreamingSpeaker):
        def __init__(self):
            super().__init__()
            self.made, self.played = [], []

        def synth(self, sentence, pace=1.0):
            self.made.append(pace)
            return np.ones(100, np.float32)

        def _play(self, q, left, began=None):
            while (item := q.get()) is not None:
                self.played.append(float(item[1].max()))

    v = Voice()
    v.say("As ever.")
    v.manner = lambda: (1.08, 0.5)
    v.say("Quietly now.")
    v.say([Sample("One of my voices.", "bm_george", 1.0)])
    assert v.made == [1.0, 1.08, 1.0] and v.played == [1.0, 0.5, 1.0]


def test_requests_by_voice_are_listened_to(monkeypatch):
    from test_voice_loop import Q, talk as loop

    heard = []
    monkeypatch.setattr(Moods, "listen", lambda self, audio, words: heard.append((len(audio), words)))
    _, _, b = loop(monkeypatch, [Q, "hurry up, who was Caesar?"], one_breath=[True])
    assert heard == [(10, Q)] and b.moods.current == "rushed"  # the second may have been said to someone else, so nothing is learned from the sound


def test_what_he_brings_up_by_himself_sounds_as_ever(brain):
    from jarvis import main

    brain.moods.now = lambda: datetime(2026, 12, 25, 2, 0)
    ways = []

    class Out:
        def say(self, text, *a, **k):
            ways.append(brain.moods.manner())

    main.announcer(brain, Out())("Time to get up, sir.", alarm=False, reminder=True)
    main.respond(brain, Out(), "how do I sound?", source="typed")
    main.respond(brain, Out(), "how do I sound?", source="schedule")
    assert ways == [(1.0, 1.0), (1.0, mood.SOFTER), (1.0, 1.0)]


def test_what_was_said_to_someone_else_is_taken_back():
    m = moods()
    m.hear("haha")
    was = m.hear("hurry up!")
    m.take_back(was)
    assert m.current == "relaxed"


def test_a_hurried_answer_is_not_kept_for_another_day(tmp_path):
    from test_gaming import make_brain

    brain, _ = make_brain(tmp_path)
    chat = brain.fallback_decision
    brain.answer("what's a pulsar", chat())
    brain.moods.hear("hurry up")
    brain.answer("what's a quasar", chat())
    assert brain.cache.get("what's a pulsar") and not brain.cache.get("what's a quasar")


def test_it_is_on_the_page_of_what_he_keeps(tmp_path, monkeypatch):
    from test_known import full, kinds

    b = full(tmp_path, monkeypatch)
    assert not kinds(b)["mood"]["there"]
    b.moods.listen(sound(4.5), SAID)
    file = tmp_path / "workspace" / ".jarvis_mood.json"
    assert kinds(b)["mood"]["there"] and file.exists()
    assert b.known.delete("mood")["ok"] and not file.exists() and not kinds(b)["mood"]["there"]
    personality.mood = None
