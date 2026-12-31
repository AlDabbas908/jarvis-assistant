"""What the user adds while he thinks (going_on.py)."""
import threading
import time
import types

import numpy as np
import pytest

from jarvis import main as jmain
from jarvis import voice_in
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.going_on import BRIEF, OVER, GoingOn, WentOn, adds_nothing, called_off, joined, leaves
from jarvis.notes import Notes
from jarvis.personality import CALLED_OFF, UNDERSTOOD
from jarvis.voice_in import BargeIn

from test_actions import runner
from test_convlog import Ask
from test_voice import FakeMic, FakeSpeaker, _run, frame_at


# ---------- the words ----------
@pytest.mark.parametrize("first,more,both", [
    ("Open something calm for studying.", "On my headset, please.", "Open something calm for studying on my headset, please."),
    ("Send an email to...", "Omar about the trip.", "Send an email to Omar about the trip."),
    ("Set a timer for ten minutes.", "No, fifteen.", "Set a timer for ten minutes. No, fifteen."),
    ("What's the capital of France?", "And Spain?", "What's the capital of France and Spain?"),
    ("Play some Drake", "Who are you talking to?", "Play some Drake. Who are you talking to?"), ("Remind me", "when I get home.", "Remind me when I get home."),
    ("Remind me tomorrow", "Buy milk.", "Remind me tomorrow Buy milk.")])
def test_two_goes_are_one_request(first, more, both):
    assert joined(first, more) == both


@pytest.mark.parametrize("text,off", [
    ("Never mind.", True), ("Actually, never mind", True), ("oh wait, forget it", True), ("cancel that please", True), ("leave it, Jarvis", True),
    ("don't bother", True), ("Cancel my dentist appointment", False), ("forget what I said about Omar", False), ("never mind the first one, do the second", False)])
def test_thinking_better_of_it(text, off):
    assert called_off(text) is off


@pytest.mark.parametrize("text,nothing", [("please", True), ("Thank you, sir.", True), ("um, okay", True), ("...", True), ("please hurry", False), ("on my headset", False), ("no, the other one", False)])
def test_manners_add_nothing(text, nothing):
    assert adds_nothing(text) is nothing


# ---------- the sound ----------
class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def listening(says="on my headset", barge=None, noisy=lambda: False):
    mic, speaker, clock, asked = FakeMic(), FakeSpeaker(0.1), Clock(), []

    def judge(audio, over_him):
        asked.append((len(audio), over_him))
        return says(audio) if callable(says) else says

    own = GoingOn(mic, speaker, judge, barge, noisy, clock)

    def play(*levels):
        for i, level in enumerate(levels):
            clock.now += 0.08
            mic.feed(frame_at(level, i))
    return own, play, asked


TALK, QUIET = [0.1] * 10, [0.0005] * (OVER + 1)


def settled(round_):
    """What settle() comes to: None, or what was added."""
    try:
        round_.settle()
    except WentOn as e:
        return e.more


def test_what_is_added_ends_the_first_try():
    own, play, asked = listening()
    r = own.begin()
    play(*TALK, *QUIET)
    assert settled(r) == "on my headset" and r.dropped and not asked[0][1]
    with pytest.raises(WentOn):
        r.check()  # and whoever comes later is told the same
    assert r.end() is None


def test_nothing_said_and_he_gets_on_with_it_at_once():
    own, play, asked = listening()
    r = own.begin()
    play(*[0.0005] * 30)
    start = time.monotonic()
    assert settled(r) is None and time.monotonic() - start < 0.5 and not asked


def test_he_waits_for_the_end_of_a_sentence_before_doing_anything():
    own, play, _ = listening()
    r = own.begin()
    play(*TALK)
    got = []
    t = threading.Thread(target=lambda: got.append(settled(r)))
    t.start()
    time.sleep(0.2)
    assert not got
    play(*QUIET)
    t.join(3)
    assert got == ["on my headset"]


def test_what_isnt_for_him_changes_nothing():
    own, play, asked = listening(says="")
    r = own.begin()
    play(*TALK, *QUIET)
    assert settled(r) is None and len(asked) == 1 and r.end() is None


def test_once_he_has_begun_it_is_the_next_request():
    own, play, asked = listening()
    r = own.begin()
    assert settled(r) is None
    play(*TALK, *QUIET)
    left = r.end()
    assert left is not None and len(left) >= 10 * 1280 and not asked


def test_so_is_what_comes_long_after():
    own, play, asked = listening()
    r = own.begin()
    play(*[0.0005] * 60, *TALK, *QUIET)
    assert settled(r) is None and not asked and r.end() is not None


@pytest.mark.parametrize("text,yes", [
    ("Stop.", True), ("Jarvis, stop.", True), ("Hey Jarvis, never mind.", True), ("okay stop please", True), ("stop thinking about it", True), ("Cancel that, Jarvis", True), ("forget it", True),
    ("stop the music", False), ("wait", False), ("that's enough", False), ("cancel my alarm", False), ("and then stop at the shop", False), ("we never stop", False), ("", False), ("Jarvis", False)])
def test_what_leaves_a_long_think(text, yes):
    assert leaves(text) is yes


def late(own, play, thinks=True):
    r = own.begin()
    r.thinks = thinks
    play(*[0.0005] * 400)  # half a minute into it
    return r


def test_stop_is_heard_however_long_he_has_been_thinking():
    own, play, asked = listening(says="Jarvis, stop.")
    r = late(own, play)
    play(*TALK, *QUIET)
    assert called_off(settled(r)) and r.dropped and len(asked) == 1 and r.end() is None  # not "Rome. Jarvis, stop", asked again


def test_he_doesnt_wait_long_to_find_out_whether_it_was_stop():
    own, play, _ = listening(says=lambda audio: time.sleep(4) or "stop")
    r = late(own, play)
    play(*TALK, *QUIET)
    start = time.monotonic()
    assert settled(r) is None and 1 < time.monotonic() - start < 3
    assert r.end() is not None  # and it isn't lost


def test_what_is_said_late_keeps_its_order():
    own, play, _ = listening(says=lambda audio: time.sleep(0.3) or "")
    r = late(own, play)
    play(*[0.1] * 10, *QUIET)
    play(*[0.2] * (BRIEF + 5), *QUIET)
    left = r.end()
    assert len(left) > (BRIEF + 20) * 1280
    loud = [float(np.sqrt(np.mean(x ** 2))) for x in (left[2 * 1280:8 * 1280], left[-30 * 1280:-12 * 1280])]
    assert loud[0] < 0.75 * loud[1]  # the quieter one was first


def test_anything_else_said_that_late_is_still_the_next_request():
    for says in ("what's the time", "stop the music", ""):  # "" is a noise, or someone else
        own, play, asked = listening(says=says)
        r = late(own, play)
        play(*TALK, *QUIET)
        assert settled(r) is None and not r.dropped and r.end() is not None and len(asked) == 1


def test_stop_in_someone_elses_voice_doesnt_lose_a_minutes_work():
    own, play, _ = listening(says="stop")
    own.theirs = lambda audio: False
    r = late(own, play)
    play(*TALK, *QUIET)
    assert settled(r) is None and not r.dropped


def test_late_talk_that_is_too_long_for_stop_or_with_nothing_to_stop_is_not_listened_to():
    for thinks, levels in ((True, [0.1] * (BRIEF + 5)), (False, TALK)):
        own, play, asked = listening(says="stop")
        r = late(own, play, thinks)
        play(*levels, *QUIET)
        assert settled(r) is None and not asked and r.end() is not None


def test_stop_said_once_he_has_begun_to_do_it_comes_too_late():
    own, play, _ = listening(says="stop")
    r = late(own, play)
    r.doing()
    play(*TALK, *QUIET)
    assert not r.dropped and r.end() is not None


def test_what_was_cut_off_by_his_answer_is_not_lost():
    own, play, _ = listening()
    r = own.begin()
    assert settled(r) is None
    play(*TALK)
    assert len(r.end()) >= 10 * 1280


def test_his_own_voice_is_not_taken_for_theirs():
    own, play, asked = listening()
    r = own.begin()
    own.speaker.speaking.set()
    play(*TALK)
    own.speaker.speaking.clear()
    play(0.1, 0.1, *QUIET)  # the room still ringing
    assert settled(r) is None and not asked


def test_a_cut_in_on_his_answer_is_only_heard_once():
    """BargeIn has it, and gives it to the loop."""
    barge = types.SimpleNamespace(triggered=threading.Event(), shushed=False)
    own, play, _ = listening(barge=barge)
    r = own.begin()
    assert settled(r) is None
    barge.triggered.set()
    play(*TALK, *QUIET)
    assert r.end() is None


def test_when_he_can_wait_no_longer_his_own_voice_is_not_recorded_with_theirs():
    own, play, _ = listening()
    r = own.begin()
    assert settled(r) is None
    play(*TALK)
    own.speaker.speaking.set()
    play(*TALK * 3)
    assert 10 * 1280 <= len(r.end()) <= 17 * 1280


def test_what_is_left_over_is_not_also_waiting_in_the_microphone():
    own, play, _ = listening()
    r = own.begin()
    assert settled(r) is None and r.end() is None and own.mic.flushed == 0
    r = own.begin()
    settled(r)
    play(*TALK, *QUIET)
    assert r.end() is not None and own.mic.flushed == 1


def test_what_was_added_to_something_already_done_is_the_next_request():
    own, play, asked = listening()
    r = own.begin()
    play(*TALK, *QUIET)
    time.sleep(0.2)
    r.doing()
    assert asked and len(r.end()) >= 10 * 1280


def test_a_room_full_of_talk_holds_him_up_for_a_few_seconds_at_most(monkeypatch):
    from jarvis import going_on

    monkeypatch.setattr(going_on, "PATIENCE", 0.3)
    monkeypatch.setattr(going_on, "HOLDS", 0.2)
    own, play, _ = listening()
    r = own.begin()
    play(*TALK)
    start = time.monotonic()
    assert r.talking() and settled(r) is None and settled(r) is None and time.monotonic() - start < 1


def test_one_moment_is_not_said_over_them():
    own, play, _ = listening(says="")
    r = own.begin()
    play(*TALK)
    got = []
    t = threading.Thread(target=lambda: got.append(jmain._unless(r, lambda s: time.sleep(s))(0.1)))
    t.start()
    time.sleep(0.5)
    assert not got
    play(*QUIET)
    t.join(3)
    assert got == [False]


def test_with_music_on_he_does_not_wait():
    own, play, _ = listening(noisy=lambda: True)
    r = own.begin()
    time.sleep(0.05)
    play(*TALK)
    start = time.monotonic()
    assert settled(r) is None and time.monotonic() - start < 1 and not r.talking()


def test_speech_recognition_failing_changes_nothing(capsys):
    own, play, _ = listening(says=lambda audio: 1 / 0)
    r = own.begin()
    play(*TALK, *QUIET)
    assert settled(r) is None and "couldn't make out" in capsys.readouterr().out


def test_he_is_deaf_while_someone_else_listens():
    own, play, asked = listening()
    r = own.begin()
    own.aside(lambda: play(*TALK, *QUIET))()
    assert settled(r) is None and not asked and not own.paused


def test_talking_over_one_moment_sir_is_an_addition_too():
    barge = types.SimpleNamespace(triggered=threading.Event(), shushed=False)
    barge.take = lambda: barge.triggered.clear() or [frame_at(0.1, i) for i in range(6)]
    own, play, asked = listening(barge=barge)
    own.speaker.resume = lambda: None
    r = own.begin()
    r.check()
    barge.triggered.set()
    r.check()
    play(*TALK, *QUIET)
    assert settled(r) == "on my headset" and asked[0][1] and asked[0][0] >= 16 * 1280


# ---------- his first word ----------
def test_the_frame_they_began_in_is_remembered():
    mic, spk = FakeMic(), FakeSpeaker(level=0.0)
    barge = BargeIn(mic, spk)
    spk.speaking.set()
    _run(barge, mic, [0.001] * 10 + [0.1, 0.1])
    spk.speaking.clear()
    first = barge.began()
    assert first is not None and np.array_equal(first, frame_at(0.1, 10))


def test_a_click_while_he_talks_is_nobody_beginning():
    mic, spk = FakeMic(), FakeSpeaker(level=0.0)
    barge = BargeIn(mic, spk)
    spk.speaking.set()
    _run(barge, mic, [0.001] * 10 + [0.1] + [0.001] * 6)
    spk.speaking.clear()
    assert barge.began() is None


def test_the_microphone_gives_everything_since_then():
    mic = voice_in.Microphone.__new__(voice_in.Microphone)
    mic.lock, mic._recent = threading.Lock(), __import__("collections").deque(maxlen=40)
    mic.flush = lambda: None
    frames = [frame_at(0.1, i) for i in range(20)]
    mic._recent.extend(frames)
    assert [f is g for f, g in zip(mic.since(frames[10]), frames[7:])] == [True] * 13
    assert mic.since(frame_at(0.2)) == [] and len(mic.recent()) == 4


@pytest.mark.parametrize("text,said,left", [
    ("Sir, update yourself", "Yes, sir?", "Update yourself"), ("Update yourself", "Yes, sir?", "Update yourself"), ("sir", "Yes, sir?", "sir"),
    ("Yes sir open Chrome", "Yes, sir?", "Open Chrome")])
def test_his_last_word_is_not_part_of_theirs(text, said, left):
    assert jmain._without_his_end(text, [said]) == left


# ---------- whose, and for whom ----------
def heard_as(text, over=False, said=(), people=("Omar Hijazi",)):
    brain = Brain(load_config(), ask=Ask("x"), actions=runner())
    speaker = types.SimpleNamespace(recent=list(said))
    return jmain._added(np.zeros(10), over, brain, speaker, lambda audio: text, types.SimpleNamespace(names=lambda: list(people)), None, False)


@pytest.mark.parametrize("text", ["on my headset", "no, the other one", "never mind", "with Omar"])
def test_what_counts(text):
    assert heard_as(text) == text


@pytest.mark.parametrize("text", ["", "hm", "thank you", "Omar, come here", "Ziad come here dinner is ready", "that's it, please"])
def test_what_does_not(text):
    assert heard_as(text) == ""


def test_his_own_filler_coming_back():
    assert heard_as("I'm on it.", said=["I'm on it, sir."]) == ""
    assert heard_as("on its earth", over=True, said=["I'm on it, sir."]) == ""
    assert heard_as("on my headset please", over=True, said=["I'm on it, sir."]) == "on my headset please"


# ---------- all of it ----------
class Slow(Ask):
    """A model that takes its time, in which something can be said."""
    streams = True

    def __init__(self, answer, during):
        super().__init__(answer)
        self.during, self.prompts = list(during), []

    def __call__(self, prompt, *a, **k):
        self.prompts.append(prompt)
        if self.during:
            self.during.pop(0)()
        return super().__call__(prompt, *a, **k)


def conversation(monkeypatch, heard, added, answer="Rome began as a village.", more=()):
    """The voice loop over `heard`. While the first is being answered, `added` is said. Returns what he said, and the brain."""
    from test_voice_loop import Voice

    script, sp = iter([*heard, "goodbye"]), Voice()
    sp.speaking = threading.Event()

    class Mic(FakeMic):
        def since(self, frame):
            return []

        def close(self):
            pass

    mic, now = Mic(), []

    class Barge:
        def __init__(self, *a, **k):
            self.triggered, self.called = threading.Event(), False
            sp.barge = self

        def began(self):
            return None

        def take(self):
            self.triggered.clear()
            return []

    class Wake:
        lead, named, asked, greeted = [frame_at(0.2)], False, False, False

        def __init__(self, *a):
            pass

        def twin(self):
            return Wake()

        def wait(self, mic, stop=None):
            return not stop.is_set()

    prefixes = []

    def record(*a, prefix=None, **k):
        prefixes.append(prefix)
        now[:] = [next(script)]
        return np.zeros(10, np.float32)

    def transcribe(audio, before=""):
        return now[0] if len(audio) == 10 else said_meanwhile

    said_meanwhile = added
    transcribe.plain = lambda audio: ""

    def talk():
        for i, level in enumerate([0.1] * 10 + [0.0005] * 12):
            mic.feed(frame_at(level, i))
        time.sleep(0.3)

    monkeypatch.setattr(voice_in, "Microphone", lambda **k: mic)
    monkeypatch.setattr(voice_in, "BargeIn", Barge)
    monkeypatch.setattr(voice_in, "WakeWord", Wake)
    monkeypatch.setattr(voice_in, "Transcriber", lambda *a, **k: transcribe)
    monkeypatch.setattr(voice_in, "record_utterance", record)
    monkeypatch.setattr(voice_in, "carried_on", lambda mic: [frame_at(0.2)])
    jmain._shutdown.clear(); jmain._end_conversation.clear()
    ask = Slow(answer, [talk])
    brain = Brain(load_config(), ask=ask, actions=runner())
    jmain.run_voice(brain, sp, "wakeword", jmain.NullBus())
    return sp.said[1:-1], brain, ask, prefixes


def test_it_is_answered_once_with_all_of_it(monkeypatch):
    said, brain, ask, _ = conversation(monkeypatch, ["tell me about rome"], "and about Athens too")
    assert [t for t, _ in brain.history if "rome" in t] == ["tell me about rome and about Athens too"]
    assert sum("village" in s for s in said) == 1
    assert "User: tell me about rome and about Athens too" in ask.prompts[-1]
    assert "“and about Athens too”, was heard a moment after" in ask.prompts[-1] and brain.added == ""  # it may have been the television


def test_an_abandoned_try_leaves_nothing_in_the_conversation():
    brain = Brain(load_config(), ask=Ask("x"))
    brain.rounds.now = types.SimpleNamespace(dropped=True)
    brain._remember(("one", "1"))
    assert not brain.history
    brain.rounds.now = None
    brain._remember(("one", "1"))
    assert len(brain.history) == 1


def test_never_mind_ends_it_without_an_answer(monkeypatch):
    said, brain, _, _ = conversation(monkeypatch, ["tell me about rome"], "Actually, never mind.")
    assert not any("village" in s for s in said) and not any("rome" in t for t, _ in brain.history)
    assert any(line.format(user="sir") in s for s in said for line in CALLED_OFF + UNDERSTOOD)  # "Very good, sir." may come out as another of the second


def test_so_does_stop_long_after_he_began_to_think(monkeypatch):
    monkeypatch.setattr("jarvis.going_on.BELONGS", -1.0)  # all of it is late
    said, brain, _, _ = conversation(monkeypatch, ["tell me about rome"], "Jarvis, stop.")
    assert not any("village" in s for s in said) and not any("rome" in t for t, _ in brain.history)
    assert any(line.format(user="sir") in s for s in said for line in CALLED_OFF + UNDERSTOOD)  # "Very good, sir." may come out as another of the second


def test_and_nothing_else_does(monkeypatch):
    monkeypatch.setattr("jarvis.going_on.BELONGS", -1.0)
    said, brain, _, _ = conversation(monkeypatch, ["tell me about rome"], "wait")
    assert any("rome" in t for t, _ in brain.history) and any("village" in s for s in said)


def test_a_remark_to_someone_else_leaves_the_answer_as_it_is(monkeypatch):
    said, brain, _, _ = conversation(monkeypatch, ["tell me about rome"], "Omar come here dinner is ready")
    assert [t for t, _ in brain.history if "rome" in t] == ["tell me about rome"] and sum("village" in s for s in said) == 1


def test_switched_off_he_is_deaf_while_he_thinks(monkeypatch):
    cfg = load_config()
    cfg.voice["listen_while_thinking"] = False
    monkeypatch.setattr("test_going_on.load_config", lambda: cfg)
    _, brain, _, _ = conversation(monkeypatch, ["tell me about rome"], "and about Athens too")
    assert [t for t, _ in brain.history if "rome" in t] == ["tell me about rome"]


def test_nothing_is_done_for_a_first_try_that_was_added_to(monkeypatch):
    """The plan is written, and they go on while it is: it isn't carried out."""
    import json

    plan = json.dumps({"say": "Done, sir.", "sign_as": "", "actions": [dict(tool="open", target="Spotify", text="", to="", subject="", count=0)]})
    brain = Brain(load_config(), ask=lambda prompt, *a, **k: plan, actions=runner())
    own, play, _ = listening(says="and Word as well")
    r = brain.rounds.now = own.begin()
    play(*TALK, *QUIET)
    from jarvis.router import Decision

    with pytest.raises(WentOn):
        brain.answer("get me set up for the thing we spoke about", Decision("pc", "x"))
    assert not brain.actions.pc.calls and r.dropped
    brain.rounds.now = None


def test_what_he_remembered_of_the_first_try_is_forgotten():
    brain = Brain(load_config(), ask=Ask("x"))
    brain.history.append(("one", "1"))
    before = brain.history[-1]
    brain.begin_again(before)
    assert list(brain.history) == [("one", "1")]
    brain.history.append(("two", "2"))
    brain.begin_again(before)
    assert list(brain.history) == [("one", "1")]
