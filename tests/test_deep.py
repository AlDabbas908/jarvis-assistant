"""The space behind him: when it is drawn (tests/deep.js), and turning it off by voice or in config.yaml."""

import shutil
import subprocess
from pathlib import Path

import pytest

from jarvis.hud import EventBus
from jarvis.hud.stage import Stage


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_it_is_drawn_seldom_and_not_at_all_in_a_game():
    r = subprocess.run(["node", str(Path(__file__).with_name("deep.js"))], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("off, on", [("turn off the background stars", "turn on the background stars"), ("hide the space background", "bring back the space background"),
                                     ("Turn the background effects off, please", "turn the background effects back on"), ("get rid of the stars in the background", "show me the starry background")])
def test_off_and_on_again(off, on):
    s = Stage(EventBus())
    assert s.snapshot()["space"]
    assert s.command(off) == "Plain black it is." and not s.snapshot()["space"]
    assert s.command(on) == "The stars are out." and s.snapshot()["space"]


def test_hide_the_stars_means_the_notes_first():
    s = Stage(EventBus())
    s.stars = lambda: {"vaults": [{"name": "Physics", "stars": [[1, 0, 0, 1]], "links": []}]}
    s.show_stars()
    assert s.command("hide the stars") == "Gone." and s.space
    assert s.command("hide the stars") == "Plain black it is." and not s.space
    assert s.command("hide the stars") == "They aren't up."


@pytest.mark.parametrize("said", ["change the background", "turn off the background music", "remove the background from this picture", "stars in the background of a photo"])
def test_other_backgrounds_are_left_alone(said):
    s = Stage(EventBus())
    s.command(said)
    assert s.space
