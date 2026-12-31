"""Telling the user's voice from other people's. The model itself needs a download, so here a voice is a made-up direction;
how it does on real recordings is in the README."""
import time
import json
import math

import numpy as np
import pytest

from jarvis import main as jmain
from jarvis import my_voice as mv, personality
from jarvis.config import load_config
from jarvis.my_voice import MyVoice, features, speech

from test_voice_loop import ANSWER, Q, talk

RNG = np.random.default_rng(1)
ME, FRIEND, TV = np.eye(256, dtype=np.float32)[:3]


def sounds(who, like=0.8):
    """A voiceprint this near to who."""
    n = RNG.standard_normal(256).astype(np.float32)
    n[:3] = 0
    return mv._unit(like * who + math.sqrt(1 - like ** 2) * mv._unit(n))


def said(seconds=2.5):
    t = np.arange(int(seconds * mv.RATE)) / mv.RATE
    return (0.1 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def voice(tmp_path=None, known=True, **kw):
    v = MyVoice(tmp_path / "v.json" if tmp_path else None, now=Clock(), **kw)
    v.who = ME
    v._embed = lambda audio: sounds(v.who)
    if known:
        for _ in range(mv.FIRST):
            v.learn(v.listen(said()), True)
        assert v.known
        v.news = ""
    return v


def by(v, who, seconds=2.5):
    v.who = who
    return v.listen(said(seconds))


# ---------- learning ----------
def test_he_turns_nobody_away_until_he_knows_the_voice():
    v = voice(known=False)
    assert by(v, FRIEND).mine is None and not v.someone_else(by(v, FRIEND)) and not v.checking
    for _ in range(mv.FIRST - 1):
        v.learn(by(v, ME), True)
    assert not v.known and "one more request" in v.handle("do you know my voice?").lower()
    v.learn(by(v, ME), True)
    assert v.checking and "I know your voice now" in v.news
    assert by(v, ME).mine is True and by(v, FRIEND).mine is False


def test_other_people_are_not_learnt_as_him():
    v = voice(known=False)
    for i in range(16):
        v.learn(by(v, FRIEND if i % 5 == 0 else ME), True)
    assert v.known and by(v, ME).mine and by(v, FRIEND).mine is False


def test_two_people_who_use_him_equally_are_not_told_apart():
    v = voice(known=False)
    for i in range(60):
        v.learn(by(v, FRIEND if i % 2 else ME), True)
    assert not v.known and len(v.first) == mv.KEEP


def test_only_requests_with_his_name_teach_him():
    v = voice(known=False)
    for _ in range(20):
        v.learn(by(v, TV), False)
    assert not v.first


def test_he_does_not_learn_from_a_voice_he_is_unsure_of():
    v = voice()
    v._embed = lambda audio: sounds(ME, 0.42)
    before = len(v.prints)
    v.learn(v.listen(said()), True)
    assert len(v.prints) == before


# ---------- telling ----------
def test_what_is_too_short_to_tell_is_let_through():
    v = voice()
    assert by(v, FRIEND, 0.8).mine is None and not v.someone_else(by(v, FRIEND, 0.8))
    assert v.someone_else(by(v, FRIEND, 0.8), doubted=True)


def test_a_short_stop_in_someone_elses_voice_does_not_count():
    v = voice()
    assert v.may_be_theirs(said(0.5))
    v.who = FRIEND
    assert not v.may_be_theirs(said(0.5)) and not v.may_be_theirs(said(2.5))
    assert voice(known=False).may_be_theirs(said(0.5))  # while he doesn't know the voice, anyone's


def test_someone_else_talking_after_him_does_not_hide_him():
    v = voice()
    pieces = iter([FRIEND, FRIEND, ME, FRIEND, FRIEND])
    v._embed = lambda audio: sounds(next(pieces))
    assert v.listen(said(6)).mine is True


def test_a_model_that_fails_turns_nobody_away():
    v = voice()
    v._embed = lambda audio: 1 / 0
    assert v.listen(said()).mine is None
    v._embed = None
    assert not v.checking and v.listen(said()).mine is None


def test_a_download_that_is_not_the_model_is_thrown_away(tmp_path, monkeypatch):
    import io

    monkeypatch.setattr(mv.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"a sign-in page"))
    with pytest.raises(ValueError):
        mv.load_model(tmp_path)
    assert not list(tmp_path.iterdir())


def test_pauses_are_left_out():
    quiet = np.zeros(mv.RATE * 3, np.float32)
    assert 2 <= len(speech(np.concatenate([quiet, said(2), quiet]))) / mv.RATE < 2.3
    assert len(speech(quiet)) == 0 and features(said(1)).shape == (98, 80)


# ---------- being wrong about it ----------
def test_its_me_does_what_was_asked_and_is_remembered_for_two_days():
    v = voice()
    cold = by(v, FRIEND)
    assert "it's me" in v.turn_away("what's the time", cold)
    assert v.its_me("play some music") is None
    assert v.its_me("No, it's me.") == "what's the time"
    assert by(v, FRIEND).mine is True
    v.now.t += mv.FOR_NOW + 1
    assert by(v, FRIEND).mine is False


def test_needed_twice_it_is_how_he_sounds():
    v = voice()
    for _ in range(2):
        v.turn_away("hello", by(v, FRIEND))
        assert v.its_me("Jarvis, it's me") == "hello"
        v.now.t += mv.FOR_NOW + 1
    assert by(v, FRIEND).mine is True


def test_its_me_means_nothing_when_nobody_was_turned_away():
    v = voice()
    assert v.its_me("it's me") is None
    v.turn_away("hello", by(v, FRIEND))
    v.now.t += mv.STILL_WANTED + 1
    assert v.its_me("it's Me!") == ""
    v.turn_away("hello", by(v, FRIEND))
    v.now.t += mv.MISTAKEN + 1
    assert v.its_me("it's me") is None


def test_he_can_say_his_name():
    v = voice(name="Mohammed")
    v.turn_away("hello", by(v, FRIEND))
    assert v.its_me("It's Mohammed.") == "hello"


def test_he_does_not_go_on_about_it():
    v = voice()
    assert v.turn_away("one", by(v, TV)) and not v.turn_away("two", by(v, TV))
    v.now.t += mv.TOLD_EVERY + 1
    assert v.turn_away("three", by(v, TV))


# ---------- by voice, and kept ----------
@pytest.mark.parametrize("text, until", [("Listen to everyone.", math.inf), ("Jarvis, stop checking my voice", math.inf),
                                         ("let my friend talk to you", 1000 + mv.A_WHILE), ("listen to everyone for now", 1000 + mv.A_WHILE)])
def test_listening_to_everyone(tmp_path, text, until):
    v = voice(tmp_path)
    assert v.handle(text) and v.anyone_until == until and not v.someone_else(by(v, FRIEND))
    assert MyVoice(tmp_path / "v.json").anyone_until == until
    assert v.handle("only listen to me") and v.someone_else(by(v, FRIEND))


def test_only_me_takes_back_what_a_friend_got_by_saying_its_me():
    v = voice()
    v.turn_away("hello", by(v, FRIEND)); v.its_me("it's me")
    v.handle("only listen to me")
    assert by(v, FRIEND).mine is False


@pytest.mark.parametrize("text", ["listen to this", "forget it", "forget that I like jazz", "do you know my name", "listen to everyone's opinion on this",
                                  "only play songs I like", "let my friend know I'm late", "it's me", "check my email", "what does my voice sound like"])
def test_other_things_are_left_alone(text):
    assert voice().handle(text) is None


def test_kept_as_numbers_and_forgotten(tmp_path):
    v = voice(tmp_path)
    again = MyVoice(tmp_path / "v.json", now=v.now)
    again._embed = lambda audio: sounds(ME)
    assert again.known and again.listen(said()).mine is True
    assert set(json.loads((tmp_path / "v.json").read_text())) == {"prints", "likes", "also", "first", "anyone_until"}
    v.handle("forget my voice")
    assert not v.known and not json.loads((tmp_path / "v.json").read_text())["prints"]


def test_a_damaged_file_is_learnt_again(tmp_path):
    (tmp_path / "v.json").write_text('{"prints": ["!"]}')
    assert not MyVoice(tmp_path / "v.json").known


def test_it_can_be_switched_off(monkeypatch):
    cfg = load_config()
    assert mv.make_my_voice(cfg, keep=False)
    monkeypatch.setitem(cfg.raw, "my_voice", {"enabled": False})
    assert mv.make_my_voice(cfg) is None


# ---------- in the voice loop ----------
def loop(monkeypatch, heard, who, **kw):
    """talk(), with whose voice each transcript is in: "me", "other" or "short"."""
    v, by_turn = voice(), iter([*who, "me"])
    kinds = {"me": lambda: mv.Heard(2.5, sounds(ME), 0.7, True), "other": lambda: mv.Heard(2.5, sounds(FRIEND), 0.1, False), "short": lambda: mv.Heard(0.5)}
    v.start = lambda: None
    v.listening = lambda audio: (lambda h=kinds[next(by_turn)](): h)
    monkeypatch.setattr(mv, "make_my_voice", lambda cfg, keep=True: v)
    out, waits, brain = talk(monkeypatch, heard, **kw)
    return out, waits, brain, v


def test_a_friend_is_told_and_nothing_is_done(monkeypatch):
    out, _, brain, _ = loop(monkeypatch, [Q, "what?"], ["other", "short"], one_breath=[True])
    assert "didn't sound like you" in out[0] and ANSWER not in out and not brain.history


def test_its_me_answers_the_request_after_all(monkeypatch):
    out, _, brain, _ = loop(monkeypatch, [Q, "it's me"], ["other", "short"], one_breath=[True])
    assert out[1] in [x.format(user="sir") for x in personality.SORRY] and out[2:] == [ANSWER] and brain.history[-1][0] == Q


def test_the_television_is_not_answered_in_a_conversation(monkeypatch):
    out, waits, _, _ = loop(monkeypatch, [Q, "and now the news at nine", "tell me more about rome"], ["me", "other", "me"], one_breath=[True])
    assert out == [ANSWER, ANSWER] and len(waits) == 1


def test_talked_over_by_someone_else_he_carries_on(monkeypatch):
    out, _, _, _ = loop(monkeypatch, [Q, "did you see the match yesterday"], ["me", "other"], one_breath=[True], cut_at="It grew into an empire.")
    assert out == [ANSWER, "It grew into an empire. Then it fell."]


def test_anyone_can_stop_him(monkeypatch):
    out, _, _, _ = loop(monkeypatch, [Q, "stop"], ["me", "other"], one_breath=[True], cut_at="It grew into an empire.")
    assert out == [ANSWER]


def test_a_click_is_never_checked(monkeypatch):
    from jarvis.hud import EventBus

    bus = EventBus()
    bus.call.set()
    out, _, _, _ = loop(monkeypatch, [Q], ["other"], bus=bus)
    assert ANSWER in out


def test_he_says_so_once_when_he_knows_the_voice(monkeypatch):
    v_news = "By the way, I know your voice now, sir."
    real = MyVoice.learn
    monkeypatch.setattr(MyVoice, "learn", lambda self, *a: (real(self, *a), setattr(self, "news", v_news if not getattr(self, "did", 0) else ""), setattr(self, "did", 1)))
    monkeypatch.setattr(f"{__name__}.voice", lambda: MyVoice(None))
    out, _, _, _ = loop(monkeypatch, [Q, Q], ["me", "me"], one_breath=[True])
    assert out == [ANSWER, v_news, ANSWER]


def test_a_voice_that_cannot_be_judged_does_not_hold_him_up(monkeypatch):
    v = voice()
    monkeypatch.setattr(mv, "PATIENCE", 0.1)
    v.listen = lambda audio: time.sleep(0.5)
    assert v.listening(said())() is mv.NOBODY
    v.listen = lambda audio: 1 / 0
    assert v.listening(said())() is mv.NOBODY
