"""Things that went wrong in real conversations, each kept from coming back. Names are made up."""
import os
import re
import signal
import threading
import time
import types

import numpy as np
import pytest

from jarvis import main as jmain
from jarvis.actions.runner import Action, Plan, confirm_reply
from jarvis.actions.sound import move_asked
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.personality import instant_answer
from jarvis.router import local_route
from jarvis.school import fix_levels
from jarvis.voice_in import BargeIn, Transcriber

from test_actions import runner
from test_projects import brain, say  # noqa: F401 (brain is a fixture)
from test_suggestions import ex, make
from test_voice import FakeMic, FakeSpeaker, _run


class StickyWake:
    """Like the real model: once it has heard its name, it goes on hearing it until told to forget."""
    def __init__(self):
        self.name_said = self.score = False

    def heard(self, frame):
        self.score = self.score or self.name_said
        return self.score

    def forget(self):
        self.score = False


def wait_for(what, seconds=2.0):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.01)
    return what()


def test_hey_jarvis_cuts_him_off_once_not_every_answer_after_it():
    mic, spk, wake = FakeMic(), FakeSpeaker(level=0.1), StickyWake()
    barge = BargeIn(mic, spk, wake=wake)
    spk.speaking.set()
    wake.name_said = True
    _run(barge, mic, [0.01] * 3)
    assert barge.triggered.is_set() and barge.cut_in_levels["by_name"]
    wake.name_said = False
    spk.speaking.clear()
    barge.take()
    gain = barge.echo_gain
    barge.false_alarm()
    assert barge.echo_gain == gain  # being called says nothing about the echo
    _run(barge, mic, [0.01] * 2)
    spk.speaking.set()  # his next answer
    _run(barge, mic, [0.01] * 12)
    assert not barge.triggered.is_set()


def test_stopping_one_screen_job_does_not_stop_the_next():
    mic, wake, stops = FakeMic(), StickyWake(), []
    screen = types.SimpleNamespace(running=threading.Event())
    brain = types.SimpleNamespace(actions=types.SimpleNamespace(screen=screen), stop_screen=lambda: stops.append(1) or True)
    jmain._stop_screen_on_wake(mic, brain, wake)
    screen.running.set()
    wake.name_said = True
    mic.feed(np.zeros(1280, np.int16))
    assert wait_for(lambda: stops)
    wake.name_said = False
    screen.running.clear()
    time.sleep(0.05)
    before = len(stops)
    screen.running.set()  # the next job
    for _ in range(5):
        mic.feed(np.zeros(1280, np.int16))
    time.sleep(0.1)
    assert len(stops) == before


def test_unclear_speech_is_tried_once():
    asked = []
    t = Transcriber.__new__(Transcriber)
    t.model = types.SimpleNamespace(transcribe=lambda audio, **kw: (asked.append(kw) or [], None))
    t._hear(np.zeros(10), None)
    assert asked[0]["temperature"] == 0.0 and asked[0]["max_new_tokens"] <= 224


@pytest.mark.parametrize("said,asked,sending,means", [
    ("Yes, I did.", "Shall I send it?", True, "yes"),
    ("Yeah, I signed it.", "Shall I send it?", True, "yes"),
    ("Yes, I'm sure.", "Shut down the PC? Save anything you need first.", False, "yes"),
    ("Yes, delete it.", "Delete the email from Sam?", False, "yes"),
    ("Yes please, delete it", "Delete the email from Sam?", False, "yes"),
    ("Delete it.", "Delete the email from Sam?", False, "yes"),
    ("Yes, get rid of it", "Delete the email from Sam?", False, "yes"),
    ("Yes, cancel it", "Cancel padel, Friday at 6?", False, "yes"),
    ("Sure, go ahead and cancel it", "Cancel padel, Friday at 6?", False, "yes"),
    ("Yes, close Chrome", "Close Chrome? Anything unsaved there may be lost.", False, "yes"),
    ("Yes, restart it", "Restart the PC? Save anything you need first.", False, "yes"),
    # And these still aren't.
    ("Cancel", "Cancel padel, Friday at 6?", False, "no"),
    ("No, don't cancel it", "Cancel padel, Friday at 6?", False, "no"),
    ("Yes, no, don't delete it", "Delete the email from Sam?", False, "no"),
    ("Yes, cancel it", "Shut down the PC?", False, "no"),
    ("Delete it", "The draft is open on screen. Shall I send it?", True, "no"),
    ("Yes, close Spotify", "Close Chrome? Anything unsaved there may be lost.", False, "change"),
    ("Yes, I did, but change the subject", "Shall I send it?", True, "change"),
    ("Yes, save it first", "Shut down the PC? Save anything you need first.", False, "change"),
])
def test_what_a_yes_is(said, asked, sending, means):
    assert (confirm_reply(said, sending, asked) or "no") == means


def test_the_same_yes_twice_does_it_once(brain):  # noqa: F811
    say(brain, "Tell the Jarvis project to add a mute button")
    say(brain, "Yes, send it")
    assert "already done" in say(brain, "Yes, send it.")
    assert len(brain.fake.sent) == 1 and not brain.planned


def test_a_later_yes_is_not_taken_for_a_repeat():
    acts = runner()
    acts._confirmed = (time.time(), "yes")
    assert acts.answer_pending("what time is it") is None and acts.answer_pending("yes") is None
    acts._confirmed = (time.time() - 60, "yes")
    assert acts.answer_pending("yes") is None


def test_a_long_message_is_shown_not_read_out(brain):  # noqa: F811
    shown = []
    brain.actions.display = types.SimpleNamespace(put_up=lambda title, text: shown.append((title, text)))
    text = "Please look at how you handle playlists. " + "One more detail about it. " * 12
    said = brain.actions.run(Plan(actions=[Action("project_send", "Jarvis", text=text)]))
    assert len(said.split()) < 40 and said.endswith("The rest is on your display. Shall I send it?")
    assert shown == [("To the Jarvis project", text)]
    say(brain, "yes")
    assert brain.fake.sent[0][1].startswith(text.strip())  # all of it


@pytest.mark.parametrize("said,more", [
    ("Alright, you don't seem to know what a playlist is. So could you suggest an improvement to the Jarvis project?", "playlist"),
    ("Yeah, can you suggest that to Jarvis? I want you to understand what I'm saying.", "understand"),
])
def test_asking_for_a_suggestion_among_other_words(said, more):
    s = make()
    s.after(ex("play my gym playlist", "Playing a song."))
    assert "Shall I?" in s.handle(said)
    assert more in s.offer.report


@pytest.mark.parametrize("said", ["Suggest an improvement to my physics project", "Suggest that to Sam", "Report this. Open Spotify."])
def test_other_suggestions_are_left_alone(said):
    s = make()
    s.after(ex("hello"))
    assert s.handle(said) is None


def test_what_to_wear_is_not_a_hard_question():
    said = "What's the weather like there though? Should I bring like warm clothes or should I bring cold clothes?"
    got = local_route(said, load_config())
    assert got is None or got.route != "reasoning"


@pytest.mark.parametrize("said", ["Alright, thanks Jarvis", "Okay, thank you", "Great, thanks"])
def test_thanks_needs_no_model(said):
    assert instant_answer(said)


def test_misheard_words():
    assert fix_levels("Arjavas, can you play the gym playlist?") == "Jarvis, can you play the gym playlist?"
    assert fix_levels("A Jarvis can you play it?") == "Jarvis, can you play it?"
    assert fix_levels("Skipp.") == "Skip." and fix_levels("Pose for the picture") == "Pose for the picture"
    assert fix_levels("A java script") == "A java script"
    assert fix_levels("a 7 in Chemistry at Jallu.") == "a 7 in Chemistry HL."
    assert fix_levels("move into my handset") == "move into my headset"
    assert move_asked("move into my headset", lambda name: "headset" in name)


def test_the_planner_acts_instead_of_offering(brain):  # noqa: F811
    brain.answer("I think the Jarvis project needs a mute button")
    assert "Never offer in 'say'" in brain.planned[0]


# ---------- 2026-12-23: what he does every day has to work the first time ----------
@pytest.mark.parametrize("said, means", [
    ("Alright, send it", "yes"), ("Perfect, send it.", "yes"), ("Yeah, that looks good, send it", "yes"), ("That looks good", "yes"),
    ("Yeah, yeah, just subbed it.", "yes"), ("Yeah, I signed it.", "yes"), ("Alright, don't send it", "no")])
def test_a_yes_to_sending_as_he_says_it(said, means):
    assert confirm_reply(said, True, "Shall I send it?") == means


@pytest.mark.parametrize("said", ["Alright, make it longer", "Perfect, but change the subject", "Great, what time is it?", "send it to Omar instead"])
def test_other_words_after_a_warm_up_are_no_yes(said):
    assert confirm_reply(said, True, "Shall I send it?") != "yes"


@pytest.mark.parametrize("heard, meant", [
    ("backs out the volume", "max out the volume"), ("draft for the TOKSA", "draft for the TOK essay"), ("Give me my morning breathing.", "Give me my morning briefing."),
    ("what IaZar he has left", "what IAs he has left"), ("how all my A's are going", "how all my IAs are going"),
    ("he backs out of the plan", "he backs out of the plan"), ("my A's are great", "my A's are great"), ("a morning breathing exercise", "a morning breathing exercise")])
def test_misheard_words_from_that_night(heard, meant):
    from jarvis.school import fix_commands
    assert fix_commands(heard) == meant


@pytest.mark.parametrize("said, target, text", [
    ("max out the volume", "set", ""), ("turn the volume all the way up", "set", ""), ("Well, max it out on Spotify the app.", "set", "spotify"), ("max out Spotify", "set", "spotify")])
def test_full_volume_however_said(said, target, text):
    from jarvis.actions import spotify_volume
    from jarvis.actions.runner import quick_actions
    a = spotify_volume.asked(said) or quick_actions(said)[0]
    assert (a.tool, a.target, a.text, a.count) == ("volume", target, text, 100)


def test_pause_my_music():
    from jarvis.actions.runner import quick_actions
    assert quick_actions("pause my music")[0].target == "pause"


def test_no_second_right_away():
    from jarvis.main import _once
    assert _once("Certainly, sir. Chrome is open.", True) == "Chrome is open."
    assert _once("Certainly, sir. Chrome is open.", False) == "Certainly, sir. Chrome is open."
    assert _once("Done.", True) == "Done." and _once("On it.", True) == "On it."


@pytest.mark.parametrize("said", ["Well, yeah, send it.", "Yes, andat."])
def test_two_more_ways_he_said_yes(said):
    assert confirm_reply(said, True, "Shall I send it?") == "yes"


@pytest.mark.parametrize("said, noise", [("Hm.", True), ("Hmm, hmm", True), ("Uh...", True), ("Ah.", True), ("Hmm, maybe later", False), ("Up.", False), ("Home", False)])
def test_a_noise_is_not_a_request(said, noise):
    from jarvis.main import _GRUNT
    assert bool(_GRUNT.fullmatch(said)) == noise


def test_a_sentence_that_trails_off_still_counts():
    from jarvis.actions.runner import planner_prompt
    asked = planner_prompt("I meant Chemistry HL as in higher level but...", user="sir", name="Jarvis")
    assert "higher level but" not in asked and "as in higher level." in asked


# ---------- the PC and the Mac, 22 and 23 December ----------
@pytest.mark.parametrize("said", ["Can you access the Jarvis project?", "Right, can you access it?", "Are you able to reach the Jarvis project from here?",
                                  "Do you have access to the Jarvis project?", "Hey Jarvis, can you talk to the Jarvis project?"])
def test_whether_he_can_reach_a_project_is_looked_up_not_guessed(brain, said):  # noqa: F811
    brain.projects._last = (brain.projects.projects[0], time.time())
    assert "I have its link" in say(brain, said) and not brain.planned and not brain.fake.sent
    brain.projects.projects[0].session = ""
    assert "I don't have a link to the Jarvis project" in say(brain, said)


def test_a_project_only_mentioned_is_what_it_means_next(brain):  # noqa: F811
    assert brain.projects.about("No, no, stop calling it anything, it's the Jarvis project.")
    asked = brain.projects.understand("Alright, can you tell it that the Mac version can't check my email and to get that working?")
    assert (asked.tool, asked.target) == ("project_send", "Jarvis") and asked.text.startswith("The Mac version can't")
    brain.projects._mention = (brain.projects.projects[0], time.time() - 300)
    assert brain.projects.understand("Tell it that I'm late") is None


def test_it_is_still_the_project_when_none_is_linked(brain):  # noqa: F811
    brain.projects = brain.actions.projects = None
    assert brain._unlinked("Can you tell it that I'm late?") is None
    for said in ("Can you access the Jarvis project?", "Right, can you access it?",
                 "Alright, can you tell it that the Mac version can't check my email?"):
        assert "not linked" in say(brain, said) and not brain.planned
    assert brain._unlinked("What's the time?") is None


@pytest.mark.parametrize("said", ["Can you open the Jarvis project?", "Can you see it?", "Can you access my physics project?", "Reach the end"])
def test_other_things_he_is_asked_to_reach(brain, said):  # noqa: F811
    got = brain.projects.understand(said)
    assert got is None or got.text != "Can you reach it?"


def test_the_weather_shown_is_said_too(brain):  # noqa: F811
    from jarvis.hud.stage import Stage
    from jarvis.hud import EventBus

    brain.stage = Stage(EventBus(), window=lambda what: True)
    brain.weather = types.SimpleNamespace(latest=lambda: {"place": "Amman", "temp": 11, "text": "Partly cloudy", "units": "C", "days": []})
    assert "11 degrees in Amman" in brain.instant("Show me the weather").text and "weather" in brain.stage.open
    brain.weather.latest = lambda: None
    assert brain.instant("Show me the weather").text == "Here is the weather."
    assert brain.instant("Show yourselves.").text == "Here I am."


def test_a_shut_down_misheard():
    assert [classify(fix_levels(t)) for t in ("Shoutout!", "Qad,")] == ["quit", "quit"]
    assert classify(fix_levels("Give Omar a shoutout")) is None


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="Windows has no SIGHUP")
def test_a_closed_window_is_in_the_log(monkeypatch):
    before = {s: signal.getsignal(s) for s in (signal.SIGHUP, signal.SIGTERM)}
    wrote, stopped = [], []
    monkeypatch.setattr(jmain, "_stop_main", stopped.append)
    log = types.SimpleNamespace(write=lambda event, **kw: wrote.append((event, kw)))
    bus = types.SimpleNamespace(publish=lambda event, **kw: said.append((event, kw)))
    said = []
    try:
        jmain._told_to_close(log, bus)
        os.kill(os.getpid(), signal.SIGHUP)
        os.kill(os.getpid(), signal.SIGHUP)  # a closing Terminal sends more than one
        assert wait_for(lambda: stopped)
    finally:
        for s, h in before.items():
            signal.signal(s, h)
    assert wrote == [("closing", {"why": "his window was closed"})] and stopped == [log]
    assert said == [("state", {"state": "offline", "goodbye": True})]  # his screen plays his end


@pytest.mark.parametrize("heard, meant", [
    ("Alright, chop down.", "Alright, shut down."), ("Chop down", "shut down"), ("Jarvis, GoFundScreed", "Jarvis, go full screen"), ("My Music.", "Play my music."),
    ("Ultra mode.", "Ultron mode."), ("Alright, go ultra mode", "Alright, go Ultron mode"), ("What's ultra mode on my watch?",) * 2, ("Turn on ultra mode in the game",) * 2,
    ("How do I chop down a tree?",) * 2, ("Chop down the onions",) * 2, ("Go to screen two",) * 2, ("What's in my music?",) * 2,
])
def test_misheard_words_of_the_third_audit(heard, meant):
    assert fix_levels(heard) == meant


def test_a_message_that_names_both_computers_is_for_the_project(brain):  # noqa: F811
    """"Tell it I updated Jarvis on the PC and the Mac" was cut in two, and half of it sent to the Mac."""
    asked = []
    brain.other = types.SimpleNamespace(for_both=lambda text: asked.append(text), asking=lambda: False, confirms=lambda text: False)
    brain.projects.ask("Jarvis", "How is it going?")
    said = brain.plainly("Alright, well, tell it I updated the Jarvis on the PC and the Mac")
    assert brain.for_both(said) is None and not asked
    a = brain.projects.understand(said)
    assert (a.tool, a.target, a.text) == ("project_send", "Jarvis", "I updated the Jarvis on the PC and the Mac")


def test_windows_closing_his_window_is_in_the_log():
    """Windows has no signal for it, and he was simply gone."""
    kept, stopped = [], []
    kernel = types.SimpleNamespace(SetConsoleCtrlHandler=lambda handler, add: kept.append(handler))
    jmain._when_the_window_closes(stopped.append, kernel, hold=0)
    assert kept[0](0) == 0 and not stopped  # Ctrl+C is Python's own
    assert kept[0](2) and kept[0](2) and stopped == ["SIGHUP"]


@pytest.mark.parametrize("said, again", [
    ("Wait Jarvis, can you repeat?", True), ("can you repeat that?", True), ("Hang on, say that again", True), ("Could you please repeat yourself", True), ("Sorry, what was that?", True),
    ("can you repeat this song?", False), ("repeat", False), ("can you repeat it every Friday", False), ("wait", False),
])
def test_what_he_said_is_said_again_without_a_model(said, again):
    from jarvis.brain import REPEAT
    from jarvis.personality import normalize

    assert bool(REPEAT.fullmatch(normalize(said))) is again


@pytest.mark.parametrize("said", ["can you run as my background", "run as my wallpaper", "work as the wallpaper on both screens"])
def test_he_runs_as_the_background(said):
    from jarvis.hud import wallpaper

    assert wallpaper.ON.fullmatch(said) and wallpaper._ASKS.search(said)


@pytest.mark.parametrize("said", ["play some music", "put on some music", "Play me some tunes", "put some music on"])
def test_some_music_needs_no_model(said):
    from jarvis.actions.runner import quick_actions

    assert [(a.tool, a.target) for a in quick_actions(said)] == [("media", "play")]
    assert not quick_actions("play some music for studying")


def test_show_me_how_a_project_is_going_needs_no_model(brain):  # noqa: F811
    for said in ("can you show me how the Jarvis project's going?", "show me how the Jarvis project is going"):
        a = brain.projects.understand(said)
        assert a and a.tool == "project_ask", said
