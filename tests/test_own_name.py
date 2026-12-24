"""Jarvis hearing his own name. In the logs "Jarvis" came out as "Al-Saleh", "Al-Kharivis" and "Shaliz", nearly always
when the user cut in: the recording began in the middle of the name."""
import time
import types

import numpy as np
import pytest
from test_from_the_logs import StickyWake
from test_voice import FakeMic, FakeSpeaker, _run, frame_at

from jarvis.own_name import about_him, calls, calls_last, doubtful, fix_own_name, without_last
from jarvis.voice_in import BargeIn, Transcriber, WakeWord

PEOPLE = ["Mrs Huda Al-Saleh", "Abbas Hourani", "Salma Yaseen"]


@pytest.mark.parametrize("heard, meant", [
    ("Al-Saleh, Morning Briefing.", "Jarvis, Morning Briefing."),
    ("Al-Saleh.", "Jarvis."), ("Al-Saleh", "Jarvis"),
    ("Hey Al-Saleh, stop", "Jarvis, stop"),
    ("Davis, what's the time?", "Jarvis, what's the time?"), ("Java's", "Jarvis"),
    ("about six degrees. Hey Jarvis, stop.", "Jarvis, stop."),  # the end of what he was saying himself
    ("Hey Jarvis, open the Jarvis project", "Jarvis, open the Jarvis project"),
    ("Jarvis, email Mrs Al-Saleh", "Jarvis, email Mrs Al-Saleh"),
    ("Email Mrs Al-Saleh about the trip", "Email Mrs Al-Saleh about the trip"),
    ("Stop.", "Stop."), ("What's the time?", "What's the time?"),
])
def test_when_he_was_called_by_name(heard, meant):
    assert fix_own_name(heard, PEOPLE, called=True) == meant


@pytest.mark.parametrize("heard, meant", [
    ("Al-Kharivis, goodnight!", "Jarvis, goodnight!"), ("Al-Harvis, morning briefing", "Jarvis, morning briefing"),
    ("Hjarvis, Morning Briefing.", "Jarvis, Morning Briefing."), ("Java's.", "Jarvis."), ("K Jarvis, what's the time?", "Jarvis, what's the time?"),
    ("Thanks, Javis.", "Thanks, Jarvis."), ("Alright, Al-Sarvis, open Spotify", "Alright, Jarvis, open Spotify"),
    ("What do you think, JAVIS?", "What do you think, Jarvis?"), ("Marvis, stop", "Jarvis, stop"),
    *((same, same) for same in (
        "Al-Saleh.", "Al-Saleh, the English one", "Abbas, not Berson", "Email Mrs Al-Saleh about the trip", "Is Mrs Al-Saleh in today?",
        "Play Elvis", "Play Travis Scott", "Who is Miles Davis?", "What is Java's type system?", "Open the Jarvis project", "A good harvest",
        "Good service", "Hey Jarvis, what's up?")),
])
def test_any_time(heard, meant):
    assert fix_own_name(heard, PEOPLE) == meant


def test_a_real_person_with_nearly_his_name_is_left_alone():
    assert fix_own_name("Email Harvis", ["Harvis Cole"]) == "Email Harvis"


def test_a_name_that_opens_a_request_is_worth_hearing_again():
    assert doubtful("Al-Saleh, Morning Briefing.", PEOPLE)
    for sure in ("Al-Saleh.", "Email Al-Saleh, please", "Jarvis, stop", "Open Word", "Mrs Al-Saleh, English"):
        assert not doubtful(sure, PEOPLE), sure


def test_the_whole_name_is_kept_when_it_cuts_him_off():
    mic, spk, wake = FakeMic(), FakeSpeaker(level=0.1), StickyWake()
    barge = BargeIn(mic, spk, wake=wake)
    spk.speaking.set()
    _run(barge, mic, [0.01] * 25)
    wake.name_said = True  # the model knows only once all of "Hey Jarvis" has been said, about a second
    _run(barge, mic, [0.01])
    assert barge.called and len(barge.take()) * 0.08 >= 1.4


def test_a_voice_cutting_in_brings_little_of_his_own_with_it():
    mic, spk = FakeMic(), FakeSpeaker(level=0.0)
    barge = BargeIn(mic, spk)
    spk.speaking.set()
    _run(barge, mic, [0.001] * 25 + [0.3] * 3)
    assert not barge.called and len(barge.take()) <= 7


def test_the_name_said_from_standby_is_kept_too():
    wake = WakeWord.__new__(WakeWord)
    scores = iter([0.0] * 30 + [0.9])
    wake.threshold, wake.lead = 0.5, None
    wake.model = types.SimpleNamespace(reset=lambda: None, predict=lambda f: {"x": next(scores)})
    mic = types.SimpleNamespace(flush=lambda: None, frames=lambda: (frame_at(0.1, i) for i in range(40)))
    assert wake.wait(mic) and 1.4 <= len(wake.lead) * 0.08 <= 2


def test_two_words_over_and_over_are_heard_again():
    said = {"Jarvis, Al-Saleh": "Bari, Al-Saleh, Al-Saleh, Al-Saleh, Al-Saleh", None: "Jarvis"}
    t = Transcriber.__new__(Transcriber)
    t.hotwords, t._hear = lambda: "Jarvis, Al-Saleh", lambda audio, hot, before="": said[hot]
    assert t._transcribe(None) == "Jarvis"


@pytest.mark.parametrize("text, how", [
    ("Jarvis", "name"), ("Jarvis?", "name"), ("Yo, Jarvis!", "name"), ("Yo Jarvis", "name"), ("Hey bro, Jarvis.", "name"), ("Sarvis.", "name"),
    ("Ya Jarvis", "name"), ("Jarvis, Jarvis!", "name"), ("Yo, yo, Jarvis", "name"),
    ("Jarvis, what's the", "asked"), ("Yo Jarvis, open Spotify", "asked"), ("Jarvis can you", "asked"), ("Jarvis is it raining", "asked"),
    ("Jarvis, is Omar online", "asked"), ("Jarvis play some music", "asked"), ("Jarvis is", "asked"),
    ("Good morning Jarvis", "greeted"), ("What's up, Jarvis?", "greeted"), ("Thank you Jarvis.", "greeted"), ("Good morning, Jarvis, what's my day", "greeted"),
    ("Yo.", "hello"), ("Good morning.", "hello"),
    ("I was telling Omar about Jarvis", ""), ("So Jarvis can open", ""), ("Jarvis's voice is cool", ""), ("Jarvis is really", ""),
    ("Jarvis can open all", ""), ("This is Jarvis, my", ""), ("Yo Travis, come here", ""), ("Travis", ""), ("The service was", ""), ("", ""),
])
def test_who_is_being_spoken_to(text, how):
    assert calls(text) == how


@pytest.mark.parametrize("text, about", [
    ("Jarvis is the best thing I ever made.", True), ("Jarvis can do that for me.", True), ("Jarvis is really cool.", True), ("Jarvis and I made it.", True),
    ("Jarvis is the door locked?", False), ("Jarvis, is the best one open", False), ("Jarvis can you open Word.", False), ("Jarvis open Word.", False),
    ("Jarvis.", False), ("Open Word.", False),
])
def test_talk_about_him_is_told_from_talk_to_him(text, about):
    assert about_him(text) is about


def room(*loudness):
    """A microphone that hears this, 80 ms at a time."""
    return types.SimpleNamespace(flush=lambda: None, noise_floor=20.0, frames=lambda: (frame_at(x, i) for i, x in enumerate(loudness)))


def ear(*heard, score=0.0):
    wake = WakeWord.__new__(WakeWord)
    wake.model = types.SimpleNamespace(reset=lambda: None, predict=lambda f: {"x": score})
    wake.threshold, wake.lead, wake.asked, wake.greeted, wake.named, wake.ended, wake.last = 0.5, None, False, False, False, False, True
    said, wake.listened = iter(heard), []
    wake.hear = lambda audio: wake.listened.append(len(audio) / 16000) or next(said)
    return wake


Q, S = [0.0] * 12, [0.2]  # quiet, and a frame of speech


def test_his_name_alone_wakes_him():
    wake = ear("Jarvis.")
    assert wake.wait(room(*Q, *S * 7, *Q)) and wake.named and not wake.asked


def test_a_request_in_the_same_breath_is_kept_whole():
    wake = ear("Jarvis, what's the")
    assert wake.wait(room(*Q, *S * 40)) and wake.asked
    assert 1.5 <= len(wake.lead) * 0.08 <= 2.2
    assert np.abs(wake.lead[-1]).max() > 1000  # up to the last frame: recording goes straight on


def test_only_the_start_of_what_is_said_is_listened_to():
    wake = ear("I was telling Omar about", "no")
    wake.last = False  # his name at the end: see below
    assert not wake.wait(room(*Q, *S * 60, *[0.0] * 5, *S * 10, *Q)) and len(wake.listened) == 1


def test_yo_then_a_short_pause_then_his_name():
    wake = ear("Yo.", "Jarvis.")
    assert wake.wait(room(*Q, *S * 4, *[0.0] * 5, *S * 7, *Q))


def test_a_click_is_not_listened_to():
    wake = ear()
    assert not wake.wait(room(*Q, *S, *Q, *S * 2, *Q)) and not wake.listened


def test_he_goes_by_hey_jarvis_alone_when_listening_for_the_name_is_off_or_fails():
    wake = ear()
    wake.hear = None
    assert not wake.wait(room(*Q, *S * 7, *Q))
    wake.hear = lambda audio: 1 / 0
    assert not wake.wait(room(*Q, *S * 7, *Q))


def test_hey_jarvis_still_wakes_him_at_once():
    wake = ear(score=0.9)
    assert wake.wait(room(*S * 3)) and not wake.named and not wake.listened


@pytest.mark.parametrize("text, him", [
    ("What do you think, Jarvis?", True), ("Turn it up, Jarvis, please", True), ("Is it going to rain tomorrow, Jarvis?", True),
    ("This is my friend, Jarvis", False), ("I was telling Omar about Jarvis", False), ("What do you think?", False), ("Come here, Travis", False),
])
def test_his_name_at_the_end(text, him):
    assert calls_last(text) is him


def test_the_name_at_the_end_is_left_out_of_the_request():
    assert without_last("What do you think, Jarvis?") == "What do you think?"


def test_his_name_at_the_end_wakes_him_with_all_of_it():
    wake = ear("What do you think", "What do you think, Jarvis?")
    assert wake.wait(room(*Q, *S * 40, *Q)) and wake.ended and wake.asked
    assert len(wake.lead) >= 40


def test_talk_that_does_not_end_with_him_is_forgotten():
    wake = ear("I was telling Omar", "I was telling Omar about the trip")
    assert not wake.wait(room(*Q, *S * 40, *Q)) and len(wake.listened) == 2


def test_long_talk_is_not_looked_at_and_it_can_be_off():
    wake = ear("I was telling Omar")
    assert not wake.wait(room(*Q, *S * 130, *Q)) and len(wake.listened) == 1
    wake = ear("What do you think")
    wake.last = False
    assert not wake.wait(room(*Q, *S * 40, *Q)) and len(wake.listened) == 1
