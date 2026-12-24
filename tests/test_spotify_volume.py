"""Spotify's own volume, apart from the PC's."""
import pytest

from jarvis.actions import spotify_volume
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import ActionRunner
from test_actions import FakePC


class PC(FakePC):
    def spotify_volume(self, how, amount):
        self.calls.append(("spotify_volume", how, amount)); return amount


@pytest.mark.parametrize("said,how,count", [
    ("Spotify to max volume", "set", 100), ("put Spotify on full volume", "set", 100), ("set Spotify's volume to 50", "set", 50),
    ("set the Spotify volume to fifty percent", "set", 50), ("turn Spotify up", "up", 10), ("turn Spotify down a lot", "down", 30),
    ("turn the volume down on Spotify", "down", 10), ("max volume on Spotify", "set", 100), ("Spotify volume 30", "set", 30),
    ("turn Spotify up to max", "set", 100)])
def test_understands_spotifys_volume(said, how, count):
    a = spotify_volume.asked(said)
    assert (a.tool, a.target, a.text, a.count) == ("volume", how, "spotify", count)


@pytest.mark.parametrize("said", ["volume up", "set the volume to 50", "open Spotify", "turn it up", "turn Spotify on", "bring Spotify up", "play Drake on Spotify"])
def test_other_volume_requests_are_the_pcs(said):
    assert spotify_volume.asked(said) is None


def test_spotifys_volume_leaves_the_pcs_alone():
    pc = PC()
    r = ActionRunner(pc, None, settle_seconds=0)
    assert r.quick("Spotify to full volume") == "Spotify's volume is at 100 percent."
    assert pc.calls == [("spotify_volume", "set", 100)]


class Shell:
    def __init__(self, *answers): self.answers, self.scripts = list(answers), []
    def _powershell(self, script, timeout=15): self.scripts.append(script); return self.answers.pop(0)


def test_moves_the_slider(monkeypatch):
    monkeypatch.setattr(spotify_volume, "IS_WINDOWS", True)
    monkeypatch.setattr(spotify_volume, "_window", lambda pc: 7)
    pc = Shell("100\n")
    # Without [double], PowerShell takes the whole-number Min and Max, and 60 percent becomes 100.
    assert spotify_volume.change(pc, "set", 100) == 100 and "[Math]::Min([double]1, [double](1.0))" in pc.scripts[0] and "[IntPtr]7" in pc.scripts[0] and "Change volume" in pc.scripts[0]


def test_uses_spotifys_own_keys_when_its_slider_is_out_of_reach(monkeypatch):
    front, pressed = [7], []
    monkeypatch.setattr(spotify_volume, "IS_WINDOWS", True)
    monkeypatch.setattr(spotify_volume, "_window", lambda pc: 7)
    monkeypatch.setattr(spotify_volume, "_bring_forward", lambda pc: None)
    monkeypatch.setattr(spotify_volume, "_in_front", lambda: front[0])
    monkeypatch.setattr(spotify_volume.time, "sleep", lambda s: None)

    def change(how, amount):
        pc = Shell("")
        pc.press = pressed.append
        pressed.clear()
        return spotify_volume.change(pc, how, amount)
    assert change("set", 100) == 100 and len(pressed) >= 10 and set(pressed) == {"ctrl+up"}
    assert change("set", 30) == 30 and pressed.count("ctrl+down") >= 10 and pressed[-4:] == ["ctrl+down"] + 3 * ["ctrl+up"]
    assert change("down", 30) is None and pressed == 3 * ["ctrl+down"]
    front[0] = 9
    with pytest.raises(ActionError):
        change("set", 100)
    assert not pressed  # never into another app
