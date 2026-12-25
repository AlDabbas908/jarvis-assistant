"""The open microphone must never be another way to issue general commands or answer someone's pending question."""
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis import main, walk_voice
from jarvis.my_voice import Heard, MyVoice
from jarvis.voice_in import FRAME, Transcriber, record_utterance
from jarvis.walk_voice import Ear
from test_walk import Kitchen, brain_for, ready
import test_voice_loop as loop


@pytest.mark.parametrize("said", [
    "next", "NEXT.", "back", "repeat", "What's next?", "how much butter?", "how long", "start the timer",
    "Stop the timer!", "pause", "carry on", "I'm done", "stop"])
def test_short_words(said):
    w = ready()
    assert not w.accepts("next") and w.accepts("ready")
    w.handle("ready")
    assert w.accepts(said) and not w.accepts("ready")


@pytest.mark.parametrize("said", [
    "", "yes", "no", "next...", "next?!", "back…", "next time", "go on", "next please", "the next step", "you go next", "What's next for you?", "Next. No, wait.",
    "ready or not", "back in a minute", "can you stop the timer", "how much butter is there", "how much soap", "what's next then",
    "for six people", "in grams", "I've burnt it", "undo that", "stop and open my email", "never mind", "stop talking", "shhh", "Jarvis next", "next, Jarvis"])
def test_kitchen_talk_is_ignored_even_if_it_mentions_a_command(said):
    w = ready()
    w.handle("ready")
    assert not w.accepts(said)


def test_open_mic_checks_all_the_words_without_hotwords_or_guessing():
    seen = []
    parts = []

    def hear(audio, **kw):
        seen.append(kw)
        return iter(parts), None

    t = Transcriber.__new__(Transcriber)
    t.model = SimpleNamespace(transcribe=hear)
    parts.append(SimpleNamespace(text="Next.", no_speech_prob=.03, avg_logprob=-.15))
    assert t.careful(None) == "Next."
    assert not seen[0].get("hotwords") and seen[0]["vad_filter"]
    parts.append(SimpleNamespace(text="please", no_speech_prob=.9, avg_logprob=-.03))
    assert t.careful(None) == ""
    parts.pop()
    parts[0].avg_logprob = -.95
    assert t.careful(None) == ""


def test_short_voice_needs_a_positive_match_and_is_not_learned():
    who = MyVoice(None)
    audio = np.full(9000, .02, dtype=np.float32)
    mine, other = np.array([1., 0.]), np.array([0., 1.])
    who._embed = lambda _: mine
    heard = who.listening(audio, step=True)()
    assert heard.print is None and who.listening(audio)().short is None
    assert not who.same_speaker(heard, None)
    assert who.same_speaker(heard, mine)
    assert not who.same_speaker(heard, other)
    assert not who.same_speaker(who.listening(audio[:2000], step=True)(), mine)
    assert not who.prints and not who.first
    who.prints = [mine]
    assert who.same_speaker(heard, None)
    who._embed = lambda _: other
    assert not who.same_speaker(who.listening(audio, step=True)(), None)


def test_step_only_or_called_by_name(tmp_path):
    b = brain_for(tmp_path)
    Kitchen(b.walk).start()
    b.walk.handle("ready")
    ear = Ear(b)
    audio = np.zeros(16000)
    yes = lambda: Heard(mine=True)
    assert ear.heard("next", audio, yes) == "step"
    assert not ear.heard("next", audio, lambda: Heard(mine=False))
    assert not ear.heard("next", audio, lambda: Heard())
    assert not ear.heard("next", audio, yes, True, ["Say next to move on."])
    assert not ear.heard("Who is Jarvis?", audio, yes)
    assert not ear.heard("Open the calendar, Jarvis.", audio, yes)
    assert ear.heard("Hey Jarvis, what's the time?", audio, yes) == "named"
    b.walk.interrupt()
    assert not ear.heard("next", audio, yes)


@pytest.mark.parametrize("reason", ["call", "game", "lesson", "mic", "voice"])
def test_interruptions_close_the_mic_and_keep_the_place(tmp_path, monkeypatch, reason):
    b = brain_for(tmp_path)
    k = Kitchen(b.walk)
    k.start()
    b.walk.handle("ready")
    b.walk.handle("next")
    bus = SimpleNamespace(muted={"mic": reason == "mic", "voice": reason == "voice"})
    b.gaming = SimpleNamespace(playing=reason == "game")
    b.lessons = SimpleNamespace(on=reason == "lesson")
    monkeypatch.setattr("jarvis.welcome_back.on_call", lambda: reason == "call")
    stopped = threading.Event()
    interrupted = threading.Event()
    pause = b.walk.interrupt

    def interrupt():
        pause()
        interrupted.set()

    b.walk.interrupt = interrupt
    try:
        walk_voice.attach(b, bus, lambda *a, **kw: pytest.fail("no interruption announcement"), stopped)
        assert interrupted.wait(3) and not b.walk.on and b.walk.at == 1
        assert not b.walk.accepts("next")
    finally:
        stopped.set()


def test_voice_loop_discards_room_talk_before_logging_or_routing(monkeypatch, tmp_path):
    b = brain_for(tmp_path)
    k = Kitchen(b.walk)
    k.start()
    b.walk.stage = b.stage
    monkeypatch.setattr(loop, "Brain", lambda *args, **kw: b)
    events, logged = [], []
    monkeypatch.setattr(b.log, "write", lambda *a, **kw: logged.append((a, kw)))
    listener = iter([True, True, False, None, True, True, True, True, True, True, True])
    b.my_voice.listening = lambda _, **kw: lambda: Heard(mine=next(listener, True))
    bus = main.NullBus()
    bus.publish = lambda event, **kw: events.append((event, kw))
    said, waits, _ = loop.talk(monkeypatch, ["ready", "a secret about a birthday", "next", "next", "next",
                                              "start the timer", "Jarvis, for six people", "stop"], bus=bus, one_breath=[True])
    assert len(waits) == 1  # only the final goodbye, after stop
    assert sum("Melt" in s for s in said) == 1
    assert not any("Pour the batter" in s for s in said)
    assert any("75 g" in s for s in said)
    assert len(b.reminders.items) == 1 and not b.walk.on
    assert any(e == "mic" and d.get("mode") == "open" and d.get("why") == "walk" for e, d in events)
    assert any(e == "state" and d.get("walk") and not d.get("follow_up") for e, d in events)
    assert "birthday" not in str((logged, events, list(b.history)))
    assert "Melt" not in str(logged)


def test_no_voice_match_explains_the_fallback_and_never_accepts_a_stray_next(tmp_path):
    b = brain_for(tmp_path)
    b.my_voice = None
    ear = Ear(b)
    assert "say my name" in Kitchen(b.walk).start()
    b.walk.handle("ready")
    assert not ear.heard("next", np.zeros(16000), None)
    assert ear.heard("Jarvis, next", np.zeros(16000), None) == "named"


def test_interruption_discards_an_utterance_even_after_speech_started():
    w = ready()
    turn = w.turn
    frame = np.full(FRAME, 1700, dtype=np.int16)

    def room():
        yield frame
        w.interrupt()
        yield frame
        pytest.fail("still recording after the interruption")

    mic = SimpleNamespace(noise_floor=80, flush=lambda: None, frames=room)
    assert record_utterance(mic, discard=lambda: w.turn != turn) is None


def test_a_typed_step_during_transcription_does_not_turn_twice(monkeypatch, tmp_path):
    b = brain_for(tmp_path)
    Kitchen(b.walk).start()
    b.walk.handle("ready")
    monkeypatch.setattr(loop, "Brain", lambda *args, **kw: b)
    calls = []

    def listening(audio, **kw):
        if not calls:
            b.walk.handle("next")
        calls.append(1)
        return lambda: Heard(mine=True)

    b.my_voice.listening = listening
    said, _, _ = loop.talk(monkeypatch, ["next", "repeat", "stop"], one_breath=[True])
    assert any("Melt" in s for s in said) and all("Pour" not in s for s in said)


def test_a_click_while_he_listens_pauses_it_and_forgets_what_was_said(monkeypatch, tmp_path):
    b = brain_for(tmp_path)
    Kitchen(b.walk).start()
    b.walk.handle("ready")
    at = b.walk.at
    monkeypatch.setattr(loop, "Brain", lambda *args, **kw: b)
    bus = main.NullBus()
    monkeypatch.setattr(bus, "enough", threading.Event(), raising=False)

    def listening(audio, **kw):
        if b.walk.on:
            bus.enough.set()  # clicked while he makes out "next"
        return lambda: Heard(mine=True)

    b.my_voice.listening = listening
    said, waits, _ = loop.talk(monkeypatch, ["next"], bus=bus, one_breath=[True])
    assert not b.walk.on and b.walk.at == at and not any("Melt" in s for s in said) and waits  # standing by for his name again


def test_a_clatter_does_not_cost_them_the_rest_of_a_step(monkeypatch, tmp_path):
    b = brain_for(tmp_path)
    Kitchen(b.walk).start()
    monkeypatch.setattr(loop, "Brain", lambda *args, **kw: b)
    b.my_voice.listening = lambda _, **kw: lambda: Heard(mine=True)
    said, _, _ = loop.talk(monkeypatch, ["ready", "mind that pan", "stop"], one_breath=[True], cut_at="Whisk")
    assert sum("Whisk" in s for s in said) == 2, said
