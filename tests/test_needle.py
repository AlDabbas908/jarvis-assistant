""" "Drop my needle": the user's own playlist (needle.py)."""
import pytest

import together
from jarvis.actions import ActionError
from jarvis.needle import Needle


def test_asked_once_then_remembered(tmp_path):
    n = Needle(file=tmp_path / "n.json", names=lambda: ["Gym", "Late Night Drive"])
    assert "Which of your Spotify playlists" in n.handle("Drop my needle.")[1]
    assert n.handle("It's my late night drive playlist") == ("play", "Late Night Drive", "")
    assert n.playlist == ""  # not until it has played
    n.played("Late Night Drive")
    again = Needle(file=tmp_path / "n.json")
    assert again.handle("drop the needle") == ("play", "Late Night Drive", "")
    assert again.handle("needle drop on my headset") == ("play", "Late Night Drive", " on my headset")
    assert "Late Night Drive" in again.handle("what's my needle?")[1]
    assert again.handle("make Gym my needle") == ("play", "Gym", "")


def test_the_answer_goes_where_the_first_request_did():
    n = Needle()
    n.handle("drop my needle on my headset")
    assert n.handle("Gym") == ("play", "Gym", " on my headset")


@pytest.mark.parametrize("said", ["What's the time?", "open Spotify", "remind me to call Omar at 6", "I think that I would rather go and do something else today", "how are you"])
def test_something_else_is_no_answer(said):
    n = Needle()
    n.handle("drop my needle")
    assert n.handle(said) is None and n.handle("Gym") is None


def test_no_and_too_late():
    now = [0.0]
    n = Needle(clock=lambda: now[0])
    n.handle("drop my needle")
    assert n.handle("never mind")[0] == "say"
    n.handle("drop my needle")
    now[0] = 1000
    assert n.handle("Gym") is None


def test_named_in_the_config():
    assert Needle("Gym").handle("drop my needle") == ("play", "Gym", "")


def test_in_jarvis(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    calls = brain.actions.pc.calls
    assert brain.instant("drop my needle").details["local"] == "needle"
    play = brain.actions.pc.play_music

    def missing(*a, **k):
        raise ActionError("I can't find that playlist.")
    brain.actions.pc.play_music = missing
    assert "can't find" in brain.instant("Jim").text and not brain.needle.playlist
    brain.actions.pc.play_music = play
    brain.instant("Gym")  # he is still waiting for one that is there
    assert brain.needle.playlist == "Gym" and ("play_music", "Gym Mix") in calls
    calls.clear()
    brain.instant("drop my needle")
    assert ("play_music", "Gym Mix") in calls


def test_a_pipeline_of_ones_own_comes_first(tmp_path, monkeypatch):
    from jarvis.actions.runner import Action

    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.pipelines.teach("drop my needle", "play the old iconic playlist", [Action("play_music", "old iconic playlist")])
    reply = brain.instant("drop my needle")
    assert reply.details["local"] == "pipeline" and ("play_music", "old iconic") in brain.actions.pc.calls


def test_the_week_begins_where_they_are():
    from jarvis.welcome.choices import settings

    first = lambda country: settings({"country": country}, True, True)["focus"]["week_starts"]
    assert first("44") == "monday" and first("962") == first("1") == "sunday"
