"""Practising a talk (presenting.py) and hearing umms (umms.py): asking for it, listening, what is counted, the questions, and what is kept."""
import json
import time
import types

import numpy as np
import pytest
import test_voice_loop
from test_actions import FakeOutlook, FakePC
from test_lessons import NoSleep, sound, until, with_taps
from test_quiz import Model, say
from test_voice import FakeMic

from jarvis import main as jmain
from jarvis import umms
from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.hud import EventBus
from jarvis.lessons import FRAMES, Lessons
from jarvis.presenting import Coach, Ear, asked, measure, script

TALK = "Bridges hold because every force in them is answered by another one and that is what I want to show you with this small model of a beam "
REVIEW = {"topic": "how bridges stand", "say": "The model was a strong start. Say what a moment is before you use it.", "good": ["The model at the start"], "better": ["Define a moment"],
          "questions": ["Why does the beam bend in the middle?", "What did you leave out?"]}
ANSWERS = {"answers": [{"question": "Why does it bend?", "result": "partly", "better": "Name the bending moment."}], "say": "Good on forces. Learn the word moment."}


class Loud:
    """A microphone that is talked into, and what speech recognition makes of it."""

    def __init__(self):
        self.mic, self.umms = FakeMic(), [1.0, 2.0, 3.0]

    def ears(self, folder, hear=lambda audio: TALK * 3):
        it = Lessons(lambda *a, **k: "{}", path=folder / "lessons.json", words=folder / "words", folder=folder / "Lessons", awake=NoSleep())
        it.listen_to(self.mic, hear)
        return it

    def talk(self, seconds=30.0, level=2000):
        for f in sound(level=level, seconds=seconds):
            self.mic.feed(f)


def coach(tmp_path, *replies, umms_at=(1.0, 2.0, 3.0), hear=lambda audio: TALK * 3, **section):
    """(Jarvis with a microphone, what stands in for the models, the microphone)"""
    cfg = load_config()
    cfg.router["mode"] = "rules"
    model, loud = Model(*replies), Loud()
    brain = Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0))
    brain.lessons = loud.ears(tmp_path, hear)
    brain.coach = Coach(section, ears=lambda: brain.lessons, path=tmp_path / "talks.json", woken=lambda: brain.woken_at, recent=lambda: brain.history, umms=lambda: umms_at if umms_at is None else lambda audio: list(umms_at))
    return brain, model, loud


def practise(brain, loud, said="Help me practise my presentation on bridges, it has to be 1 minute", seconds=30.0):
    answer = say(brain, said)
    brain.lessons.begin()
    loud.talk(seconds)
    return answer


# ---------- asking for it ----------
@pytest.mark.parametrize("said, topic, minutes", [
    ("Help me practise my presentation", "", None), ("Jarvis, can you help me practice my physics presentation? It has to be 5 minutes.", "physics", 5), ("I want to rehearse my talk about bees", "bees", None),
    ("Let me practise my English oral, ten minutes", "english", 10), ("Listen to my speech on why zoos should close, it should be under 3 minutes", "why zoos should close", 3),
    ("Practise my 15 minute economics presentation with me", "economics", 15), ("Time my speech", "", None), ("I need to run through my slides", "", None), ("Coach me for my TOK presentation", "tok", None),
    ("Start presentation practice", "", None), ("Can I practise my presentation with you?", "", None), ("Help me rehearse my toast, two and a half minutes", "", 2.5), ("coach me through my pitch", "", None),
    ("Help me practise presenting", "", None), ("I have to practise a five-minute talk on enzymes", "enzymes", 5),
    ("Help me practise my presentation for tomorrow", "", None), ("Help me practise my presentation, I'm giving it this week", "", None), ("Help me practise my speech on video games", "video games", None), ("Help me practise my talk about email scams, it's tomorrow", "email scams", None),
    ("Help me practise my speech about cats and dogs", "cats and dogs", None), ("Help me practise my talk on when to sell", "when to sell", None)])
def test_asking_to_practise(said, topic, minutes):
    got = asked(said)
    assert got and (got["topic"], got["minutes"], got["questions"]) == (topic, minutes, True)


@pytest.mark.parametrize("said", [
    "Make me a presentation about bees", "Open my presentation", "Remind me to practise my presentation", "Practise my presentation at 6", "Help me practise my speech tomorrow", "Practise chemistry with me", "Quiz me on physics",
    "When is my presentation?", "Read my speech to me", "Listen to the talk on YouTube", "Listen to my lesson", "Email my presentation to Omar", "Is my presentation saved?", "Help me with my presentation", "How long is a TED talk?",
    "Send my speech to Sara", "Let's talk", "I have a presentation tomorrow", "Write a speech on bees", "Give me a talk on bees", "Time me for 5 minutes",
    "Go through my slides and fix the typos", "Can you go through my presentation and make it shorter", "Run through my presentation and add speaker notes", "I want to listen to a TED talk", "Listen to this talk", "Listen to the speech by Obama",
    "Start presentation mode", "Speech mode", "Run through the assembly instructions", "Try the pitch deck", "Help me practise my speech about bees tomorrow", "Practise my speech on Monday"])
def test_other_things_are_not(said):
    assert asked(said) is None


def test_without_questions():
    assert asked("Practise my speech, no questions")["questions"] is False and asked("Listen to my speech and just time me")["questions"] is False


# ---------- a whole talk ----------
def test_from_start_to_finish(tmp_path):
    brain, model, loud = coach(tmp_path, json.dumps(REVIEW), "Right, but you didn't say why. What is a moment?", json.dumps(ANSWERS), questions=2)
    assert "60 seconds" not in (said := practise(brain, loud)) and "time you against 1 minute" in said and "I'm done" in said
    assert brain.lessons.on and brain.lessons.quiet() and not model.prompts
    said = say(brain, "I'm done")
    assert not brain.lessons.on and not brain.lessons.quiet() and brain.lessons.awake.held == 0
    assert said.startswith("That was 30 seconds, 30 seconds short. I counted about 6 umms.") and "strong start" in said and said.endswith("Why does the beam bend in the middle?")  # 3 in each of two pieces
    assert TALK.strip() in model.prompts[0] and brain.debating() and brain.quizzing()
    assert "What is a moment?" in say(brain, "Because the load pushes it down there")
    assert "Because the load" in model.prompts[1] and "What did you leave out?" in model.prompts[1]
    reply = brain.answer("I think it is force times distance", brain.route("I think it is force times distance"))
    assert reply.text == ANSWERS["say"] and "| Partly |" in reply.card["text"] and reply.details == {"local": "presenting"} and not brain.debating()
    assert "force times distance" in model.prompts[2]


def test_the_card_has_what_was_counted(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud)
    card = brain.answer("I'm done", brain.route("I'm done")) if brain.instant("I'm done") is None else None
    assert card.card["title"] == "Your presentation: bridges"
    for part in ("| Time | 0:30 of 1:00 |", "| Umms | About 6, 12.0 a minute |", "words a minute", "**Umms at:** 0:01", "- Define a moment", "3 in 4"):
        assert part in card.card["text"], part


def test_what_he_cannot_count_he_does_not_give_a_number_for(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW), umms_at=None)
    practise(brain, loud)
    said = say(brain, "I'm done")
    assert "couldn't count your umms" in said and "0 umm" not in said and "single" not in said
    assert brain.coach.record[-1]["umms"] is None

    def broken(audio):
        raise ValueError("bad sound")
    ear = Ear(lambda audio: TALK, broken)
    for f in sound(seconds=5):
        ear.tap(f)
    ear.start(); ear.end(); ear.join(5)
    assert measure(ear)["umms"] is None and script(ear)  # the words are there all the same


def test_only_the_talk_is_timed(tmp_path):
    ear = Ear(lambda audio: TALK, lambda audio: [])
    quiet = lambda s: sound(level=3, seconds=s)  # noqa: E731
    for f in [*quiet(4), *sound(seconds=6), *quiet(5), *sound(seconds=6), *quiet(8), *sound(seconds=2)]:  # and "Hey Jarvis, I'm done"
        ear.tap(f)
    ear.start(); ear.end(back=3.0); ear.join(5)
    got = measure(ear)
    assert got["seconds"] == pytest.approx(17, abs=0.3) and [round(s) for _, s in got["pauses"]] == [5] and got["from"] == pytest.approx(4, abs=0.2)


def test_his_name_at_the_end_is_no_part_of_it():
    ear = types.SimpleNamespace(said=[(0.0, "Hey Jarvis helped me with this."), (28.0, "And so bridges stand. Hey Jarvis, I'm done.")])
    assert script(ear) == "[0:00] Hey Jarvis helped me with this.\n[0:28] And so bridges stand"


def test_words_that_are_leaned_on(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW), hear=lambda audio: "It is basically a beam and basically it bends. " * 6)
    practise(brain, loud)
    assert 'you said "basically" 12 times' in say(brain, "I'm done")


def test_with_no_model_the_numbers_are_still_told(tmp_path):
    brain, _, loud = coach(tmp_path, CodexError("nothing there", "missing"))
    practise(brain, loud)
    said = say(brain, "I'm done")
    assert "That was 30 seconds" in said and "couldn't go over" in said and not brain.debating()


def test_hardly_a_word(tmp_path):
    brain, model, loud = coach(tmp_path, hear=lambda audio: "Hello")
    practise(brain, loud, seconds=5)
    assert "hardly heard" in say(brain, "I'm done") and not model.prompts and not brain.coach.record


def test_no_questions_if_none_are_wanted(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud, "Practise my speech, no questions")
    assert "teacher" not in say(brain, "that's it") and not brain.debating()


# ---------- while it goes on ----------
def test_nothing_but_a_few_things_is_taken(tmp_path):
    brain, model, loud = coach(tmp_path)
    practise(brain, loud, seconds=2)
    ears = brain.lessons
    for said in ("Hey Jarvis, what's the time?", "and that is why it bends", "Jarvis helped me make this"):
        assert ears.heard(said) is None and brain.coach.on, said
    assert ears.heard("Hey Jarvis, pause") == "" and ears.paused is False and ears.shown()["paused"]
    before = brain.coach.listener.taken
    loud.talk(2)
    assert brain.coach.listener.taken == before
    assert ears.heard("Hey Jarvis, carry on") == "" and not ears.shown()["paused"]
    assert ears.heard("Hey Jarvis, start over") == "" and brain.coach.listener.taken == 0 and brain.coach.on
    assert ears.shown() == {"on": True, "paused": False, "subject": "", "seconds": 0, "kind": "talk", "target": 60}
    brain.woken_at = time.time()
    assert ears.heard("Hey Jarvis, I'm done. How was that?") is None and brain.coach.finished and brain.coach.wants("Hey Jarvis, I'm done. How was that?")
    assert ears.shown()["on"] is False and not model.prompts


@pytest.mark.parametrize("said", ["I'm done", "That's it", "Stop", "that's all", "I'm finished, how did I do?", "done", "how was that?"])
def test_typed_it_ends_too_and_is_no_command(tmp_path, said):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud)
    assert brain.command(said) is None and "That was 30 seconds" in say(brain, said)


def test_never_mind(tmp_path):
    brain, _, loud = coach(tmp_path)
    practise(brain, loud, seconds=2)
    assert "leave it" in say(brain, "Never mind") and not brain.lessons.on and not brain.coach.record and brain.lessons.awake.held == 0


def test_forgotten_he_stops_and_says_so(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    told = []
    brain.coach.tell = told.append
    practise(brain, loud)
    brain.coach.check()
    assert brain.coach.on and not told
    loud.talk(70, level=3)
    brain.coach.listener.loud_at -= 70
    brain.coach.check()
    assert not brain.lessons.on and "how did I do" in told[0]
    assert "That was" in say(brain, "How did I do?")


def test_a_lesson_and_a_talk_not_at_once(tmp_path):
    brain, _, loud = coach(tmp_path)
    brain.lessons.handle("take notes on this lesson")
    assert "already listening" in say(brain, "Help me practise my speech") and not brain.coach.on
    brain.lessons.stop()
    practise(brain, loud, seconds=1)
    assert "already listening" in brain.lessons.handle("take notes on this lesson")
    brain.lessons.close()
    assert not brain.lessons.on and brain.lessons.guest is None


def test_he_needs_a_microphone(tmp_path):
    brain, *_ = coach(tmp_path)
    brain.lessons.muted_mic = lambda: True
    assert "muted" in say(brain, "Help me practise my speech") and not brain.coach.on
    brain.lessons.hear = None
    assert "microphone" in say(brain, "Help me practise my speech")
    brain.away_speaker = types.SimpleNamespace(computer=False)
    assert "at the computer" in say(brain, "Help me practise my speech") and not brain.coach.on


def test_ended_by_himself_stop_is_for_something_else(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud)
    brain.coach.listener.loud_at -= 70
    brain.coach.check()
    for said in ("stop", "that's it", "done", "stop the timer", "how long did it take", "feedback"):
        assert not brain.coach.wants(said) and not brain.coach.not_a_command(said), said
    assert brain.command("stop") == "stop" and brain.coach.wants("How did I do?") and brain.coach.wants("I'm done with my talk")


def test_paused_and_never_back(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud)
    brain.lessons.heard("Hey Jarvis, pause")
    brain.coach.check()
    assert brain.coach.on
    brain.coach._paused_at -= 1000
    brain.coach.check()
    assert not brain.lessons.on and brain.lessons.awake.held == 0 and "That was 30 seconds" in say(brain, "How did I do?")


def test_the_timer_is_not_the_talk(tmp_path):
    brain, _, loud = coach(tmp_path)
    practise(brain, loud, seconds=1)
    assert brain.lessons.heard("Hey Jarvis, cancel the timer") is None and brain.lessons.heard("Hey Jarvis, stop the timer") is None and brain.coach.on


def test_ended_twice_at_once_it_is_not_lost(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud)
    brain.coach.end()
    brain.coach.end(70, told=False)
    assert "That was 30 seconds" in say(brain, "I'm done")


def test_do_it_again_is_about_the_last_thing(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW))
    practise(brain, loud, "Practise my talk on bridges, no questions")
    say(brain, "I'm done")
    assert brain.coach.asks("do it again") and brain.coach.asks("one more time")
    brain.history.append(("send it to Omar", "That didn't work, sir."))
    assert not brain.coach.asks("try that again") and not brain.coach.asks("do it again") and brain.coach.asks("run my talk again")


def test_words_still_to_come(tmp_path):
    """The time is known all the same, and what isn't known isn't said."""
    ear = Ear(lambda audio: TALK, lambda audio: [1.0])
    for f in sound(seconds=60):
        ear.tap(f)
    got = measure(ear, all_of_it=False)
    assert got["seconds"] == pytest.approx(60, abs=0.2) and got["umms"] is None and got["pace"] == 0


# ---------- the questions ----------
def asking(tmp_path, *replies, **section):
    brain, model, loud = coach(tmp_path, json.dumps(REVIEW), *replies, **section)
    practise(brain, loud)
    say(brain, "I'm done")
    assert brain.debating()
    return brain, model


def test_enough_questions(tmp_path):
    brain, _ = asking(tmp_path, "Good. And why?", json.dumps(ANSWERS))
    say(brain, "Because of the load on it")
    assert brain.command("that's enough questions") is None and say(brain, "That's enough questions") == ANSWERS["say"] and not brain.debating()


def test_none_answered(tmp_path):
    brain, model = asking(tmp_path)
    assert "No questions, then" in say(brain, "No more questions") and len(model.prompts) == 1


def test_something_else_meanwhile(tmp_path):
    brain, model = asking(tmp_path)
    said = say(brain, "Next song")
    assert "Back to my question. Why does the beam bend" in said and brain.debating() and len(model.prompts) == 1


@pytest.mark.parametrize("said", ["Open systems exchange energy with their surroundings", "Close to the nucleus the force is stronger", "Set theory, mostly"])
def test_answers_that_begin_like_a_request(tmp_path, said):
    brain, model = asking(tmp_path, "Good. And why?")
    assert say(brain, said) == "Good. And why?"


def test_without_debates(tmp_path):
    brain, _ = asking(tmp_path)
    brain.debate = None
    brain.coach.questions.aside = True
    assert brain.debating() and brain._bout_on().about()
    brain.coach.questions.aside = False
    brain.coach.questions.pause()
    assert brain.command("carry on") is None and "Where were we?" in say(brain, "Carry on")


def test_put_aside_and_picked_up(tmp_path):
    brain, _ = asking(tmp_path)
    assert "carry on" in brain.coach.questions.pause() and not brain.debating()
    assert say(brain, "Carry on with the questions") == "Where were we? " + brain.coach.questions.turns[-1][1] and brain.debating()


def test_a_debate_afterwards_is_a_debate(tmp_path):
    brain, model = asking(tmp_path, json.dumps(ANSWERS), "Then who would save the oryx?", questions=1)
    say(brain, "The load is in the middle")
    assert say(brain, "Argue with me, I think zoos are cruel") == "Then who would save the oryx?" and brain.debate.on and not brain.coach.questions.on


# ---------- again, and over time ----------
def test_again_and_better(tmp_path):
    brain, _, loud = coach(tmp_path, json.dumps(REVIEW), json.dumps(REVIEW))
    practise(brain, loud, "Practise my talk on bridges, no questions")
    say(brain, "I'm done")
    brain.coach._umms = lambda: lambda audio: [1.0]
    assert "Whenever you're ready" in practise(brain, loud, "Run it again")
    assert "about 2 umms, fewer a minute than last time" in say(brain, "I'm done")
    said = say(brain, "Am I getting better at presenting?")
    assert "down from 12 umms a minute to 4" in said
    kept = (tmp_path / "talks.json").read_text()
    assert "beam" not in kept and len(json.loads(kept)) == 2  # the numbers, and none of the words
    again = Coach(ears=lambda: None, path=tmp_path / "talks.json")
    assert len(again.record) == 2
    again.forget({again.record[0]["at"]})
    assert len(Coach(ears=lambda: None, path=tmp_path / "talks.json").record) == 1


def test_one_never_practised(tmp_path):
    brain, *_ = coach(tmp_path)
    assert "haven't practised" in say(brain, "Am I getting better at presenting?")


# ---------- by voice ----------
def test_in_the_voice_loop(monkeypatch, tmp_path):
    bus, real, loud = EventBus(), jmain.Brain.__init__, Loud()

    def init(self, *a, **k):
        real(self, *a, **k)
        self.lessons = loud.ears(tmp_path)
        self.coach = Coach({"questions": 1}, ears=lambda: self.lessons, path=tmp_path / "talks.json", umms=lambda: lambda audio: [1.0])
        self.coach.review = lambda text, ask: (self.coach.questions.begin("a talk", ["Why does it bend?"]), setattr(self.coach, "_done_at", 0.0), "That was 30 seconds. Why does it bend?")[2]
    monkeypatch.setattr(jmain.Brain, "__init__", init)
    with_taps(monkeypatch)
    said, waits, brain = test_voice_loop.talk(monkeypatch, ["Help me practise my presentation", "Hey Jarvis, what is the capital of France?", "Hey Jarvis, I'm done."], bus=bus, one_breath=[True] * 9)
    assert "Whenever you're ready" in said[0] and not any("France" in s for s in said) and any("Why does it bend?" in s for s in said)
    assert brain.debating() and not brain.lessons.on


# ---------- umms ----------
def test_places():
    sure = np.zeros(200)
    sure[20:35], sure[60:64], sure[100:130], sure[140:160] = 0.9, 0.95, 0.5, 0.45
    sure[110] = 0.7
    got = umms.places(sure, least=0.6, also=0.36, shortest=0.16)
    assert [round(a, 2) for a, _ in got] == [0.4, 2.0]  # one is too short, and one never sure enough


def _voice(seconds, formants, pitch=120.0, moving=False):
    """A plain made-up voice: a buzz through a few resonances."""
    n = int(seconds * 16000)
    t = np.arange(n) / 16000
    f0 = pitch * (1 - 0.05 * t / max(seconds, 0.1))
    phase, out = 2 * np.pi * np.cumsum(f0) / 16000, np.zeros(n)
    for h in range(1, 40):
        f = h * pitch
        shift = 1 + 0.35 * np.sin(2 * np.pi * 4 * t) if moving else 1.0
        out += sum(a / (1 + ((f - c * shift) / 90) ** 2) for c, a in formants) * np.sin(h * phase)
    return (0.1 * out / np.abs(out).max() * np.minimum(1, np.minimum(t, seconds - t) / 0.03)).astype(np.float32)


def test_the_ears_for_umms_are_there_and_quick():
    find = umms.finder()
    assert find(np.zeros(16000 * 5, np.float32)) == [] and find(np.zeros(100, np.float32)) == []
    noise = np.random.default_rng(0).standard_normal(16000 * 28).astype(np.float32) * 0.01
    began = time.time()
    assert len(find(noise)) <= 1 and time.time() - began < 5
    quiet = lambda s: np.random.default_rng(1).standard_normal(int(16000 * s)).astype(np.float32) * 1e-4  # noqa: E731
    um = _voice(0.45, ((620, 1.0), (1200, 0.5), (2500, 0.15)))
    got = find(np.concatenate([quiet(1.5), um, quiet(2.0), um, quiet(1.5)]))
    assert len(got) == 2 and got[0] == pytest.approx(1.5, abs=0.3) and got[1] == pytest.approx(3.95, abs=0.3)


@pytest.mark.parametrize("kept", ["null", "5", "{}", '"talks"', "[1, null]", "[", ""])
def test_a_damaged_file_of_talks_does_not_stop_him_starting(tmp_path, kept):
    (tmp_path / "talks.json").write_text(kept)
    assert Coach(ears=lambda: None, path=tmp_path / "talks.json").record == []
