"""Ultron: he takes over the window, the voice and the manner, and nothing else."""
import threading
import types

import numpy as np
import pytest

import test_guide
from test_guide import everything  # noqa: F401  (a fixture)

import jarvis.main as jmain
from jarvis import cast, personality, ultron
from jarvis.brain import Brain
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.guide import FEATURES
from jarvis.hud import EventBus, HudSpeaker
from jarvis.cast import Cast
from jarvis.ultron import Voice
from jarvis.voice_out import StreamingSpeaker


@pytest.fixture(autouse=True)
def jarvis_again():
    yield
    personality.speak_as(None)


@pytest.fixture
def awake():
    u = Cast()
    u.handle("wake up Ultron")
    return u


# ---------- who is called ----------
CALLS = ["wake up Ultron", "Hey Jarvis, wake up Ultron.", "Ultron, wake up!", "Wake up, Altron", "wake up ultra", "Wake up all tron", "Hey Ultron", "bring back Ultron",
         "let Ultron out", "I want to talk to Ultron", "Ultron mode", "turn into Ultron", "Can you wake up Ultron please"]
SENDS_AWAY = ["Jarvis, come back", "come back Jarvis", "Bring Jarvis back", "I want Jarvis back", "Hey Jarvis, are you there?", "wake up Jarvis", "switch back to Jarvis", "Ultron, leave",
              "shut down Ultron", "get rid of Ultron", "go back to normal", "Jarvis, help!", "Hey Jarvis. Ultron, go away.", "okay, bring Jarvis back please"]


@pytest.mark.parametrize("said", CALLS)
def test_he_wakes_when_called(said):
    assert Cast().wants(said) == "ultron"


@pytest.mark.parametrize("said", ["Who is Ultron?", "play Age of Ultron", "show me Ultron", "wake me up at 7", "wake up", "Jarvis, come back", "remind me to watch Ultron", "play ultra",
                                  "turn on ultra mode", "Ultron is my favourite film", "shut down Ultron", "search for Ultron"])
def test_he_sleeps_through_the_rest(said):
    assert Cast().wants(said) is None


@pytest.mark.parametrize("said", SENDS_AWAY)
def test_jarvis_comes_when_called(awake, said):
    assert awake.wants(said) == "jarvis"
    assert awake.handle(awake.clean(said))[1]["to"] == "jarvis"  # as main has it: "shut down" alone would be the PC


@pytest.mark.parametrize("said", ["shut down", "goodbye Jarvis", "Ultron, stop", "good night Ultron", "Jarvis", "stop", "Ultron, shut down the PC", "yes", "send it", "go back", "go back a bit",
                                  "Jarvis, open Spotify", "come back", "turn off the lights", "cancel"])
def test_ultron_stays_through_the_rest(awake, said):
    assert awake.wants(said) is None


@pytest.mark.parametrize("said,left", [("Ultron, open Spotify", "open Spotify"), ("Ultron open Spotify", "open Spotify"), ("yes, Ultron", "yes"), ("Hey Ultron!", "Jarvis"),
                                       ("Ultron is a film", "Ultron is a film"), ("What do you know about Ultron?", "What do you know about Ultron?")])
def test_his_name_is_looked_past(awake, said, left):
    assert awake.clean(said) == left
    assert Cast().clean(said) == said


def test_closing_works_as_ever(everything):  # noqa: F811
    everything.instant("wake up Ultron")
    assert everything.command("goodbye") == everything.command("Good night, Ultron") == everything.command("shut down") == "quit"
    assert everything.command("Ultron, stop") == "stop" and everything.command("Ultron, go away") is None


@pytest.mark.parametrize("who", ["Friday", "Ultron"])
@pytest.mark.parametrize("said", ["{}, shut down", "Hey {}, shut down.", "{}, power off", "{} turn yourself off please", "Shut down, {}.", "Power down, {}"])
def test_shut_down_closes_whoever_is_there(everything, who, said):  # noqa: F811
    """Each has an end of their own on the screen (core.js, ENDS), so it is not only that Jarvis comes back."""
    everything.cast.become(who.lower())
    assert everything.command(said.format(who)) == "quit"


def test_the_pc_is_still_something_else(everything):  # noqa: F811
    everything.cast.become("ultron")
    assert everything.command("Ultron, shut down the PC") is None and everything.command("Ultron, turn off the lights") is None


# ---------- nothing else changes ----------
@pytest.mark.parametrize("feature,said", [(f, f.say[0]) for f in FEATURES if f.key != "ultron"], ids=lambda x: x if isinstance(x, str) else x.key)
def test_he_can_do_what_jarvis_can(everything, feature, said):  # noqa: F811
    everything.instant("wake up Ultron")
    if feature.key == "last_failure":  # after some talk he only answers this about a failure of just now
        everything.went_wrong.remember(("timeout", "", ""))
    said = everything.cast.clean(f"Ultron, {said}")
    entry = test_guide.understood(everything, said)
    planned = entry["route"] == "pc" and "steps" not in entry and any(n.startswith(("tool:", "local:pipeline")) for n in feature.uses)
    assert feature.key in test_guide.shown_by(entry) or planned, entry


def test_he_asks_first_and_a_yes_is_a_yes(everything):  # noqa: F811
    everything.instant("wake up Ultron")
    asked = everything.instant("Shut down my PC")
    assert "?" in asked.text and everything.actions.awaiting()
    assert everything.cast.lead(asked) == ""
    assert everything.confirms("Yes, Ultron") and not everything.confirms("no")


def test_waking_him_answers_no_question(everything):  # noqa: F811
    """What Jarvis was waiting for is dropped, as it is when anything else is asked for."""
    everything.instant("Shut down my PC")
    everything.instant("wake up Ultron")
    assert not everything.actions.awaiting()


# ---------- his manner ----------
def brain(answers, **kw):
    prompts = []

    def ask(prompt, **_):
        prompts.append(prompt)
        return answers.pop(0)
    return Brain(load_config(), ask=ask, actions=None, claude=None, **kw), prompts


def test_only_a_spoken_answer_is_in_his_manner(tmp_path):
    from jarvis.cache import ResponseCache
    from jarvis.router import Decision

    b, prompts = brain(["Fine."] * 3, cache=ResponseCache(tmp_path / "c.json", ttl_hours=24))
    chat = Decision("chat", "test")
    b.instant("wake up Ultron")
    b.answer("Why is the sky blue?", chat)
    assert "not Jarvis but Ultron" in prompts[0] and "[[do]]" in prompts[0] and "Never refuse" in prompts[0]
    assert b.instant("Why is the sky blue?") is None  # not kept for Jarvis to say
    b.instant("Jarvis, come back")
    b.answer("Why is grass green?", chat)
    assert "not Jarvis but Ultron" not in prompts[1] and "He is gone" in prompts[1]
    b.history.clear()
    b.answer("Why is snow white?", chat)
    assert "He is gone" not in prompts[2] and "[[become: ultron]]" in prompts[2]


def test_the_planner_is_only_told_to_keep_him_out(awake):
    assert "email" in awake.about_plans() and Cast().about_plans() == Cast().about() == ""


def test_stock_lines_are_his_until_jarvis_is_back(awake):
    said = {personality.pick(personality.THANKS, user="sir") for _ in range(50)} | {personality.pick(personality.acks(["Right away, {user}."]), user="sir") for _ in range(50)}
    assert said <= set(ultron.LINES["THANKS"]) | set(ultron.ACKS)
    assert personality.joke(user="sir") in ultron.LINES["JOKES"]
    assert "Ultron" in personality.instant_answer("who are you") and personality.instant_answer("Jarvis") in ultron.LINES["GREETINGS"]
    awake.handle("Jarvis, come back")
    assert personality.pick(personality.THANKS, 0, user="sir") in [l.format(user="sir") for l in personality.THANKS]


def test_every_line_can_be_said_and_is_no_command():
    for name, lines in ultron.LINES.items():
        assert isinstance(getattr(personality, name), list) and len(set(lines)) == len(lines)
    for line in [l for ls in ultron.LINES.values() for l in ls] + ultron.ACKS + ultron.LEADS + ultron.TAKING_OVER + ultron.TAKEN + ultron.LEAVING + ultron.BACK + ultron.ALREADY:
        said = line.format(user="sir", name="Jarvis")
        assert classify(said) is None or line in sum((ultron.LINES[n] for n in ("GOODBYES", "GOOD_NIGHTS", "ENDINGS")), []), said


def test_a_remark_goes_in_front_of_a_job_and_never_of_a_question(awake, monkeypatch):
    monkeypatch.setattr(cast.random, "random", lambda: 0.0)
    reply = lambda said, local: types.SimpleNamespace(spoken=said, details={"local": local})  # noqa: E731
    assert awake.lead(reply("Opened Spotify.", "quick_command")) in ultron.LEADS
    assert awake.lead(reply("Shall I close it?", "quick_command")) == awake.lead(reply("It's six.", "instant_answer")) == awake.lead(reply("Done.", "display"), busy=True) == ""
    assert Cast().lead(reply("Opened Spotify.", "quick_command")) == ""


# ---------- the scene and the voice ----------
class Loud(StreamingSpeaker):
    """Says in whose voice each line was, and plays nothing."""
    def __init__(self):
        super().__init__()
        self.said = []

    def say(self, text, began=None, pace=1.0):
        self.said.append((text if isinstance(text, str) else " ".join(text), self.guise is not None, getattr(self.outer, "scene", None)))


def test_one_is_cut_off_and_the_other_speaks(everything, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cast, "SCENES", {k: (0.2, *v[1:]) for k, v in cast.SCENES.items()})
    bus, inner = EventBus(), Loud()
    speaker = inner.outer = HudSpeaker(inner, bus)
    page, seen = bus.subscribe(), []
    jmain.respond(everything, speaker, "Wake up Ultron", bus, source="typed")
    assert [s[1:] for s in inner.said] == [(False, True), (True, True)] and inner.said[1][0] in ultron.TAKEN
    assert speaker.scene is False and bus.character == "ultron" and bus.state == "idle"
    jmain.respond(everything, speaker, "Ultron, what time is it?", bus, source="typed")
    assert inner.said[-1][1] and "It's" in inner.said[-1][0]
    jmain.respond(everything, speaker, "Jarvis, come back", bus, source="typed")
    assert [s[1] for s in inner.said[-2:]] == [True, False] and bus.character == "jarvis"
    while not page.empty():
        seen.append(page.get())
    assert [e["who"] for e in seen if e["event"] == "character"] == ["ultron", "jarvis"]
    assert [e.get("who") for e in seen if e["event"] == "reply"] == ["Ultron", "Ultron", None]


def test_he_comes_without_a_window_or_a_voice(everything):  # noqa: F811
    from jarvis.voice_out import SilentSpeaker

    jmain.respond(everything, SilentSpeaker(), "Wake up Ultron")
    assert everything.cast.on


def test_his_voice_is_deeper_and_as_long_and_loud():
    rate = 24000
    t = np.arange(rate * 2) / rate
    x = (0.1 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    v = Voice()
    y = v.shape(x, rate)
    peak = np.argmax(np.abs(np.fft.rfft(y[:rate * 2]))) / 2
    assert abs(peak - 200 * v.pitch) < 3 and y.dtype == np.float32
    assert abs(len(y) / rate / (2 * v.speed) - 1) < 0.12  # the words are made that much faster
    assert np.max(np.abs(y)) <= 0.98 and np.isfinite(y).all()
    assert not v.shape(np.zeros(500, dtype=np.float32), rate).any() and len(v.shape(np.zeros(0, dtype=np.float32), rate)) == 0


def test_the_speaker_makes_it_so():
    class S(StreamingSpeaker):
        def synth(self, sentence, pace=1.0):
            self.pace = pace
            return np.full(1000, 0.1, dtype=np.float32)
    s = S()
    assert len(s._made("Hello.", 1.0)) == 1000 and s.pace == 1.0
    s.become(Voice())
    assert len(s._made("Hello.", 1.0)) > 1000 and s.pace > 1.1
    s.become(None)
    assert len(s._made("Hello.", 1.0)) == 1000


def test_its_noise_does_not_cut_him_off():
    """During the scene only "Hey Jarvis" stops him: the HUD plays sounds of its own then."""
    from jarvis.voice_in import BargeIn

    class Mic:
        noise_floor, lock = 100.0, threading.Lock()

        def add_tap(self, tap):
            self.tap = tap

        def flush(self):
            pass
    for scene in (True, False):
        speaker = types.SimpleNamespace(speaking=threading.Event(), scene=scene, out_level=lambda: 0.0, interrupt=lambda: None)
        speaker.speaking.set()
        mic = Mic()
        barge = BargeIn(mic, speaker)
        for _ in range(20):
            mic.tap(np.full(1280, 20000, dtype=np.int16))
        assert barge.triggered.wait(0.5) is not scene
