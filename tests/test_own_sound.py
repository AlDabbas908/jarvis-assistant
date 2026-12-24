"""Muting his own voice and microphone by asking (own_sound.py), and the ways back."""
import json
import threading
import time
import types
import urllib.request
from datetime import timedelta

import pytest

pytest.importorskip("PIL")
import together

from jarvis import main as jmain
from jarvis.actions.runner import Action, Plan, planner_prompt
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud
from jarvis.own_sound import OwnSound, parse

TEN = timedelta(minutes=10)


@pytest.mark.parametrize("said, do, what, length", [
    ("mute yourself", "mute", "voice", 0), ("Hey Jarvis, can you mute yourself please?", "mute", "voice", 0), ("Mute Jarvis.", "mute", "voice", 0), ("turn your voice off", "mute", "voice", 0),
    ("silent mode", "mute", "voice", 0), ("be quiet for ten minutes", "mute", "voice", 10), ("Mute your voice for 10 minutes.", "mute", "voice", 10),
    ("mute your mic", "mute", "mic", 0), ("turn off your microphone", "mute", "mic", 0), ("mute the mic for half an hour", "mute", "mic", 30), ("mute my microphone", "mute", "mic", 0),
    ("stop listening to me", "mute", "mic", 0), ("don't listen for the next 10 minutes", "mute", "mic", 10), ("switch your mic off for an hour", "mute", "mic", 60),
    ("mute your voice and your microphone", "mute", "both", 0), ("mute yourself and your mic", "mute", "both", 0), ("mute both", "mute", "both", 0),
    ("unmute yourself", "unmute", "voice", 0), ("Un-mute yourself", "unmute", "voice", 0), ("you can talk again", "unmute", "voice", 0), ("turn your voice back on", "unmute", "voice", 0), ("unmute Jarvis", "unmute", "voice", 0),
    ("unmute your mic", "unmute", "mic", 0), ("turn your microphone on again", "unmute", "mic", 0), ("start listening again", "unmute", "mic", 0), ("unmute both", "unmute", "both", 0)])
def test_what_is_about_his_own_sound(said, do, what, length):
    assert parse(said) == (do, what, timedelta(minutes=length))


@pytest.mark.parametrize("said", ["mute", "Mute, Jarvis.", "unmute", "mute the sound", "mute my PC", "mute it", "mute Spotify", "turn yourself off", "switch yourself off", "turn you off", "turn off the lights", "stop talking",
                                  "be quiet", "stop listening to Drake", "how do I mute your mic", "mute your mic and open Spotify", "mute the group", "turn your volume down", "only listen to me", "stop"])
def test_what_is_not(said):
    assert parse(said) is None


def test_unmute_alone_is_about_him_only_while_he_is_muted():
    assert parse("unmute", {"voice": False, "mic": False}) is None
    assert parse("unmute", {"voice": False, "mic": True})[:2] == ("unmute", "mic")
    assert parse("Unmute.", {"voice": True, "mic": True})[:2] == ("unmute", "both")


def test_with_his_mic_off_he_says_how_to_get_him_back_and_brings_his_screen_up():
    bus, shown = EventBus(), []
    own = OwnSound(bus, show=lambda: shown.append(1))
    said = own.handle("mute your mic")
    assert bus.muted == {"voice": False, "mic": True} and "Unmute mic" in said and "type “unmute”" in said and shown == [1]
    page = bus.subscribe()
    own.handle("mute your mic")
    assert shown == [1]  # a page is open
    assert own.handle("unmute") == "I can hear you again, sir." and not bus.muted["mic"]
    bus.unsubscribe(page)
    own.handle("mute yourself")
    assert shown == [1] and bus.muted["voice"]  # he still hears


def test_a_time_brings_him_back_by_itself_and_a_hand_sooner():
    bus = EventBus()
    bus.mute("mic", True, 0.15)
    assert bus.muted["mic"] and bus.muted_until["mic"] > time.time()
    deadline = time.time() + 5
    while bus.muted["mic"] and time.time() < deadline:
        time.sleep(0.01)
    assert not bus.muted["mic"] and not bus.muted_until
    bus.mute("mic", True, 0.2)
    bus.mute("mic", False)   # by hand
    bus.mute("mic", True)    # and then for good
    time.sleep(0.4)
    assert bus.muted["mic"] and not bus.muted_until


def test_only_what_there_is_can_be_muted():
    bus = EventBus()
    assert "only reading what you type" in OwnSound(bus, can={"voice": True, "mic": False}).handle("mute your mic")
    assert "without a voice" in OwnSound(bus, can={"voice": False, "mic": True}).handle("mute yourself")
    assert bus.muted == {"voice": False, "mic": False}


def test_undoing_it(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    muted = brain.own_sound.bus.muted
    together.owner(brain, "mute your mic")
    assert muted["mic"]
    assert "I can hear you again" in together.owner(brain, "undo that") and not muted["mic"]
    together.owner(brain, "mute yourself")
    assert "muted my voice" in together.owner(brain, "what did you do today?")


def test_in_a_quiz_it_is_not_an_answer(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    monkeypatch.setattr(brain, "quizzing", lambda: True)
    monkeypatch.setattr(brain, "_quiz_turn", lambda text: True)
    assert together.owner(brain, "mute yourself").startswith("own_sound")


def test_as_a_step_of_a_plan(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    bus = brain.own_sound.bus
    said = brain.actions.run(Plan(say="On it.", actions=[Action("own_sound", "mute", text="microphone", count=10)]))
    assert bus.muted["mic"] and "for 10 minutes" in said and bus.muted_until
    brain.actions.own_sound = None
    assert "while my display is on" in brain.actions.run(Plan(actions=[Action("own_sound", "mute", text="voice")]))
    assert "- own_sound:" in planner_prompt("x", user="sir", name="Jarvis", display="") and "- own_sound:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_typed_while_he_is_busy_it_does_not_wait(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    hud = Hud(load_config(), port=0)
    brain.use_own_sound(OwnSound(hud.bus))
    monkeypatch.setattr(jmain, "_answer_typed", lambda *a: None)
    threading.Thread(target=jmain._serve_typed_requests, args=(hud, brain, types.SimpleNamespace()), daemon=True).start()
    with jmain._busy:
        hud.requests.put("mute yourself")
        deadline = time.time() + 5
        while not hud.bus.muted["voice"] and time.time() < deadline:
            time.sleep(0.01)
        assert hud.bus.muted["voice"]


def test_a_page_opened_later_knows_until_when():
    hud = Hud(load_config(), port=0)
    hud.start(open_window=False)
    try:
        hud.bus.mute("mic", True, 600)
        info = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{hud.port}/api/info").read())
        assert info["muted"]["mic"] and info["muted_until"]["mic"] > time.time() + 500
        hud.bus.mute("mic", False)
    finally:
        hud.stop()
