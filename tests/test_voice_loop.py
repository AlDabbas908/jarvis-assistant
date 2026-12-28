"""The voice loop end to end, with a scripted microphone: wake word, one-breath requests,
false interruptions, and not answering itself."""
import threading
import types

import numpy as np
import pytest

from jarvis.personality import NOT_CAUGHT
from jarvis import main as jmain
from jarvis import voice_in
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import EventBus
from jarvis.notes import Notes
from jarvis.voice_in import carried_on, not_noise, record_utterance

from test_actions import runner
from test_convlog import Ask
from test_voice import FakeMic, frame_at

CFG = load_config()
ANSWER = "Rome began as a village. It grew into an empire. Then it fell."


class Voice:
    """A speaker that can be cut off at a chosen sentence."""
    interruptible = True

    def __init__(self):
        self.said, self.speaking, self.now_saying = [], threading.Event(), ""
        self.recent, self.false_alarms = [], 0
        self.last_interrupted, self.cut_at, self.barge = False, None, None

    def say(self, text):
        if self.last_interrupted:
            return
        self.said.append(text)
        if self.cut_at and self.cut_at in text:
            self.now_saying, self.cut_at = self.cut_at, None
            self.recent.append(self.now_saying)
            self.last_interrupted = True
            self.barge.triggered.set()

    def resume(self):
        self.last_interrupted = False

    def hear_too(self, played):
        self.tells = played


def talk(monkeypatch, heard, one_breath=(), cut_at=None, actions=None, bus=None, notes=None, called=False, plain="", name=None):
    """Run the loop over `heard` (transcripts, in order); None = nobody spoke, an exception = speech recognition
    failed on it, a function = called while he listens, for what was heard. Ends with goodbye. name: "asked" or "greeted" when it was his name alone that woke him, not "Hey Jarvis"."""
    script, breaths = iter([*heard, "goodbye"]), iter(one_breath)
    sp, waits = Voice(), []

    class Barge:
        def __init__(self, *a, **k):
            self.triggered, self.called = threading.Event(), called
            sp.barge = self

        def false_alarm(self):
            sp.false_alarms += 1

        def take(self):
            self.triggered.clear()
            return [frame_at(0.2)]

    class Wake:
        def __init__(self, *a):
            pass

        def twin(self):
            return Wake()

        lead = [frame_at(0.2)]
        named, asked, greeted = bool(name), name in ("asked", "greeted"), name == "greeted"

        def wait(self, mic, stop=None):
            waits.append(1)
            return not stop.is_set()

    now = []

    def record(*a, **k):
        now[:] = [next(script)]
        if callable(now[0]):
            now[0] = now[0](*a, **k)
        return None if now[0] is None else np.zeros(10, dtype=np.float32)

    def transcribe(audio, before=""):
        if isinstance(now[0], Exception):
            raise now[0]
        return now[0]

    transcribe.plain = lambda audio: plain
    monkeypatch.setattr(voice_in, "Microphone", lambda **k: setattr(talk, "mic", k) or types.SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(voice_in, "BargeIn", Barge)
    monkeypatch.setattr(voice_in, "WakeWord", Wake)
    monkeypatch.setattr(voice_in, "Transcriber", lambda *a, **k: transcribe)
    monkeypatch.setattr(voice_in, "record_utterance", record)
    monkeypatch.setattr(voice_in, "carried_on", lambda mic: [frame_at(0.2)] if next(breaths, False) else None)
    jmain._shutdown.clear(); jmain._end_conversation.clear()
    brain = Brain(CFG, ask=Ask(ANSWER), actions=actions, notes=notes)
    sp.cut_at = cut_at
    jmain.run_voice(brain, sp, "wakeword", bus or jmain.NullBus(), notes=notes)
    return sp.said[1:-1], waits, brain  # without "online" and the goodbye


Q = "tell me about rome"


def test_request_in_one_breath_is_not_talked_over(monkeypatch):
    said, _, _ = talk(monkeypatch, [Q], one_breath=[True])
    assert said == [ANSWER]


def test_wake_word_alone_is_answered_first(monkeypatch):
    said, _, _ = talk(monkeypatch, [Q])
    assert len(said) == 2 and said[1] == ANSWER


def test_a_cough_does_not_lose_the_answer(monkeypatch):
    said, _, _ = talk(monkeypatch, [Q, ""], one_breath=[True], cut_at="It grew into an empire.")
    assert said == [ANSWER, "It grew into an empire. Then it fell."]


def test_carry_on_finishes_an_interrupted_answer(monkeypatch):
    said, _, _ = talk(monkeypatch, [Q, "wait", "Carry on, please."], one_breath=[True], cut_at="Then it fell.")
    assert said == [ANSWER, "Then it fell."]


def test_unclear_request_is_asked_for_again_without_the_wake_word(monkeypatch):
    said, waits, _ = talk(monkeypatch, ["", Q], one_breath=[True])
    assert said[0] in [l.format(user="sir") for l in NOT_CAUGHT] and said[1] == ANSWER
    assert len(waits) == 1


def test_shut_it_down_confirms_the_pc_question_instead_of_quitting(monkeypatch):
    acts = runner()
    said, _, _ = talk(monkeypatch, ["shut down my pc", "shut it down"], one_breath=[True], actions=acts)
    assert ("power", "shutdown") in acts.pc.calls


def test_hearing_himself_is_not_a_request(monkeypatch):
    said, _, brain = talk(monkeypatch, [Q, "It grew into"], one_breath=[True], cut_at="It grew into an empire.")
    assert said == [ANSWER, "It grew into an empire. Then it fell."] and len(brain.history) == 1


def test_no_just_you_shuts_down_jarvis_not_the_pc(monkeypatch):
    acts = runner()
    said, _, _ = talk(monkeypatch, ["shut down my pc", "No, just you.", "should never be reached"],
                      one_breath=[True], actions=acts)
    assert ("power", "shutdown") not in acts.pc.calls and len(said) == 1


class ListMic(FakeMic):
    def __init__(self, levels):
        super().__init__()
        self.levels = levels

    def frames(self):
        for i, lvl in enumerate(self.levels):
            self.at = i
            yield frame_at(lvl, i)


def test_carried_on_tells_a_request_from_the_end_of_the_wake_word():
    assert carried_on(ListMic([0.1] * 10)) is not None
    assert carried_on(ListMic([0.1, 0.1] + [0.001] * 10)) is None


def test_nothing_is_recorded_while_jarvis_talks():
    mic = ListMic([0.1] * 20 + [0.001] * 5 + [0.2] * 10 + [0.0005] * 40)
    audio = record_utterance(mic, silence_seconds=0.4, start_timeout=1, hold=lambda: mic.at < 20)
    assert audio is not None and len(audio) < 22 * voice_in.FRAME  # only the user's part


@pytest.mark.parametrize("text,kept", [("Thanks for watching!", False), ("you", False), ("...", False),
                                       ("Thank you.", True), ("What's new with you?", True), ("مرحبا", True)])
def test_made_up_transcripts_are_dropped(text, kept):
    assert bool(not_noise(text)) == kept


def test_a_breath_after_the_name_still_counts_as_carrying_on():
    heard = carried_on(ListMic([0.1] * 2 + [0.001] * 5 + [0.1] * 10))  # "...vis", 0.4 s, "what's..."
    assert heard is not None and len(heard) == 9  # and stops waiting as soon as they talk


def test_muting_the_microphone_ends_the_conversation(monkeypatch):
    """After an answer he would listen for a follow-up; muted, he goes back to standby instead."""
    bus = EventBus()
    monkeypatch.setattr(jmain, "respond", lambda *a, **k: bus.mute("mic", True))
    events, publish = [], bus.publish
    bus.publish = lambda event, **data: (events.append((event, data)), publish(event, **data))
    _, waits, _ = talk(monkeypatch, [Q], one_breath=[True, True], bus=bus)
    assert len(waits) == 2
    assert not any(d.get("follow_up") for e, d in events if e == "state")


def test_the_microphone_button_reaches_the_microphone(monkeypatch):
    bus = EventBus()
    talk(monkeypatch, [], one_breath=[True], bus=bus)
    muted = talk.mic["muted"]
    assert not muted()
    bus.mute("mic", True)
    assert muted()


def test_clicking_the_core_listens_at_once(monkeypatch):
    bus = EventBus()
    bus.call.set()
    said, waits, _ = talk(monkeypatch, [Q], bus=bus)
    assert said == [ANSWER] and not waits and not bus.call.is_set()  # no "Yes?", no wake word


def test_a_click_does_nothing_while_the_mic_is_muted(monkeypatch):
    bus = EventBus()
    bus.call.set()
    bus.mute("mic", True)
    said, waits, _ = talk(monkeypatch, [Q], bus=bus)
    assert len(waits) == 2 and ANSWER in said


def test_clicking_him_again_stops_him_listening(monkeypatch):
    """Whether they had begun to speak or not, and "Hey Jarvis" works after it."""
    bus, cut = EventBus(), []
    bus.call.set()

    def click(*a, cut_off=None, **k):
        assert not cut_off() and bus.stop_listening()
        cut.append(cut_off())
    events, publish = [], bus.publish
    bus.publish = lambda event, **data: (events.append((event, data)), publish(event, **data))
    said, waits, _ = talk(monkeypatch, [click, Q], one_breath=[True, True], bus=bus)
    assert cut == [True] and said == [ANSWER]  # he says nothing about the first
    assert len(waits) == 1 and ("mic", {"mode": "off", "why": "stopped"}) in events


def test_clicking_him_ends_the_wait_for_a_follow_up(monkeypatch):
    bus = EventBus()
    said, waits, _ = talk(monkeypatch, [Q, lambda *a, **k: bus.stop_listening() and None], one_breath=[True, True], bus=bus)
    assert said == [ANSWER] and len(waits) == 2


def test_a_click_while_he_makes_out_what_was_said_still_counts(monkeypatch):
    bus = EventBus()

    real = jmain._put_right
    monkeypatch.setattr(jmain, "_put_right", lambda text, *a, **k: (text == "delete everything" and bus.stop_listening(), real(text, *a, **k))[1])
    said, waits, brain = talk(monkeypatch, ["delete everything", Q], one_breath=[True, True], bus=bus)
    assert said == [ANSWER] and len(waits) == 2 and len(brain.history) == 1


def test_nothing_to_stop_when_he_is_not_listening():
    bus = EventBus()
    for state in ("standby", "thinking", "speaking"):
        bus.publish("state", state=state)
        assert not bus.stop_listening() and not bus.enough.is_set()


def test_a_second_click_too_early_does_not_start_him_again():
    bus = EventBus()
    bus.publish("state", state="listening")
    bus.call.set()  # it came before the page knew he was listening
    assert bus.stop_listening() and not bus.call.is_set()


def test_a_click_cuts_a_sentence_short():
    mic = ListMic([0.1] * 60)
    assert record_utterance(mic, cut_off=lambda: mic.at >= 20) is None and mic.at == 20


def test_his_name_heard_as_someone_elses_when_cut_off_by_it(monkeypatch, tmp_path):
    (tmp_path / "notes.md").write_text("- Mrs Huda Al-Saleh - English\n")
    heard = []
    real = jmain.respond
    monkeypatch.setattr(jmain, "respond", lambda brain, sp, text, bus, misheard=None: (heard.append((text, misheard)), real(brain, sp, text, bus, misheard=misheard)))
    talk(monkeypatch, [Q, "Al-Saleh, muted"], one_breath=[True], cut_at="Then it fell.", notes=Notes(tmp_path / "notes.md"), called=True)
    assert heard[-1] == ("Jarvis, Mute", "Al-Saleh, muted")


def test_his_name_heard_as_someone_elses_is_heard_again_without_the_names(monkeypatch, tmp_path):
    (tmp_path / "notes.md").write_text("- Mrs Huda Al-Saleh - English\n")
    for plain, meant in (("Sarvis, tell me about rome", "Jarvis, tell me about rome"), ("Al Salih, tell me about rome", "Al-Saleh, tell me about rome")):
        heard = []
        monkeypatch.setattr(jmain, "respond", lambda brain, sp, text, bus, misheard=None: heard.append(text))
        talk(monkeypatch, ["Al-Saleh, tell me about rome"], notes=Notes(tmp_path / "notes.md"), plain=plain)
        assert heard == [meant]


def test_the_noise_of_his_entrance_does_not_cut_him_off(monkeypatch):
    """Only while he says that he is online, and only if his window makes an entrance."""
    seen = []
    monkeypatch.setattr(Voice, "say", lambda self, text: seen.append((text, self.scene)))
    for entrance in (True, False):
        bus = EventBus()
        bus.entrance = entrance
        seen.clear()
        talk(monkeypatch, [], bus=bus)
        assert "online" in seen[0][0] and seen[0][1] is entrance
        assert len(seen) > 1 and not any(scene for _, scene in seen[1:])


def test_a_request_after_his_name_is_recorded_not_talked_over(monkeypatch):
    said, _, _ = talk(monkeypatch, [f"Jarvis, {Q}"], name="asked")  # they may have finished by the time his name was made out
    assert said == [ANSWER]


def test_talk_about_him_in_the_room_is_left_alone(monkeypatch):
    said, waits, brain = talk(monkeypatch, ["Jarvis is the best thing I ever made."], name="asked")
    assert said == [] and len(waits) == 2 and not brain.history


def test_a_greeting_with_his_name_is_answered_as_one(monkeypatch):
    said, _, brain = talk(monkeypatch, ["How are you, Jarvis?"], name="greeted")
    assert len(said) == 1 and brain.history[-1][0] != "Jarvis?"


@pytest.mark.parametrize("wanted, game, listens", [(True, False, True), (False, False, False), (True, True, False)])
def test_when_he_listens_for_his_name_alone(monkeypatch, wanted, game, listens):
    from jarvis.main import _hear_name
    ear = types.SimpleNamespace(plain=lambda audio: "Jarvis.", away=game)
    hear = _hear_name({"wake_on_name": wanted}, ear)
    assert bool(hear and hear(None)) is listens


def test_what_is_said_to_someone_else_after_an_answer_is_left_alone(monkeypatch):
    said, waits, brain = talk(monkeypatch, [Q, "Mum, I'm coming.", "Dad, wait for me", Q], one_breath=[True, True])
    assert said == [ANSWER, ANSWER] and len(brain.history) == 2
    assert len(waits) == 2  # two in a row, and he waits for his name again


def test_the_model_can_tell_it_was_not_for_him(monkeypatch):
    real = Ask.__call__
    monkeypatch.setattr(Ask, "__call__", lambda self, prompt, **kw: "[[not me]]" if "User: No the blue one" in prompt and "output_schema" not in kw else real(self, prompt, **kw))
    said, _, brain = talk(monkeypatch, [Q, "No the blue one over there by the bags"], one_breath=[True])
    assert said == [ANSWER] and len(brain.history) == 1


def test_without_a_microphone_he_starts_all_the_same_and_says_how_to_reach_him(monkeypatch):
    class Bus(jmain.NullBus):
        def __init__(self):
            self.mic = []

        def publish(self, event, **data):
            if event == "mic":
                self.mic.append(data)

    bus, spoken = Bus(), []
    monkeypatch.setattr(Voice, "say", lambda self, text, *a, _say=Voice.say, **k: (spoken.append(text), _say(self, text, *a, **k))[1])
    real = types.SimpleNamespace
    monkeypatch.setattr(types, "SimpleNamespace", lambda **k: real(**k, there=False) if "close" in k else real(**k))
    talk(monkeypatch, [], bus=bus)
    assert "can't find a microphone" in spoken[0] and "type to me" in spoken[0] and "All systems ready" not in spoken[0]
    assert {"mode": "off", "why": "no microphone"} in bus.mic and not any(m.get("mode") == "wake" for m in bus.mic)


def test_what_is_said_to_him_on_the_ipad_is_not_taken_up_here_too(monkeypatch):
    """He was sent for, and arrives there while this microphone still waits for a follow-up."""
    brains = []
    real = jmain._elsewhere
    monkeypatch.setattr(jmain, "_elsewhere", lambda brain: brains.append(brain) or real(brain))

    def arrives(*a, stop, **k):
        assert not stop()
        brains[-1].follow.away = {"to": "iPad", "mark": "", "since": 0.0}
        assert stop()
        return "what about Greece"
    said, _, brain = talk(monkeypatch, [Q, arrives], one_breath=[True])
    assert said.count(ANSWER) == 1 and brain.follow.away is None  # called again by his name, for the goodbye


def test_a_voice_without_samples_can_be_interrupted_without_an_echo_canceller(monkeypatch):
    from jarvis import echo

    monkeypatch.delattr(Voice, "hear_too")
    monkeypatch.setattr(echo, "make_canceller", lambda *a: types.SimpleNamespace(played=None, clean=None))
    said, _, _ = talk(monkeypatch, [Q, ""], one_breath=[True], cut_at="It grew into an empire.")
    assert said == [ANSWER, "It grew into an empire. Then it fell."]
