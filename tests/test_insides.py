"""\"Take yourself apart\" (jarvis/insides.py): what is said about it, what the display is told, and what makes each part light up on the page."""

import json
import subprocess
from pathlib import Path

import pytest

from jarvis import insides
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import EventBus
from jarvis.hud.stage import Stage

STATIC = Path(__file__).parent.parent / "jarvis/hud/static"
PAGE = Path(__file__).parent / "insides.js"


class Passage:
    def __init__(self, name):
        self.path, self.title, self.vault = f"{name}.md", name, "Biology"


class Speaker:
    last_interrupted = False

    def __init__(self, stage):
        self.stage, self.lit = stage, []

    def say(self, pieces, began):
        for p in pieces:
            began(p)
            self.lit.append(self.stage.opened["part"])


def stage():
    return Stage(EventBus())


@pytest.mark.parametrize("said", ["Take yourself apart", "Jarvis, take yourself apart please", "Open yourself up", "Show me your insides", "What's inside you?", "Show me what you're made of"])
def test_he_comes_apart(said):
    s = stage()
    got = insides.handle(s, said)
    assert got == ("Mind the small pieces.", None) and s.snapshot()["opened"] == {"part": "", "notes": None} and "taken yourself apart" in s.about()
    assert insides.handle(s, "take yourself apart")[0] == "I'm in pieces already."


@pytest.mark.parametrize("said", ["Put yourself back together", "Pull yourself together", "Close up", "Put it back together", "Go back to normal", "Reassemble yourself"])
def test_one_phrase_puts_him_back(said):
    s = stage()
    s.stand(True)
    s.open_up(True)
    assert insides.handle(s, said)[0] == "All back in place." and s.snapshot()["opened"] is None
    assert s.form == "figure"  # in the shape he had


@pytest.mark.parametrize("said", ["Take it apart", "Take apart a car engine", "Close up", "Go back to normal", "What does your memory do?", "How do you work?", "Take yourself apart and open Spotify", "Pull the report together",
                                  "Put it back together", "What do my notes say about enzymes?", "Open yourself a beer"])
def test_other_things_are_not_about_that(said):
    assert insides.handle(stage(), said) is None


def test_with_a_thing_in_3d_up_what_is_said_is_about_that():
    s = stage()
    s.open_up(True)
    s.put_up("A jet engine", "", kind="model", key="model-1")
    assert insides.handle(s, "put it back together") is None and insides.handle(s, "how does it work") is None
    assert insides.handle(s, "put yourself back together")[0] == "All back in place."


def test_the_tour_lights_each_part_as_he_comes_to_it():
    s = stage()
    said, tour = insides.handle(s, "Show me how you work")
    speaker = Speaker(s)
    tour.give(speaker, s)
    assert list(dict.fromkeys(speaker.lit)) == ["", *insides.PARTS] and speaker.lit[-1] == ""
    assert s.opened["part"] == "" and said.startswith(insides.INTRO)
    # put back together while he is still telling, he stays whole
    _, tour = insides.handle(s, "Show me how you work")
    s.open_up(False)
    tour.place.change_card("insides", 1, part="mind")
    assert s.opened is None


@pytest.mark.parametrize("said, part", [("What does your memory do?", "memory"), ("What do your ears do?", "ears"), ("And your voice?", "voice"), ("How does your judgement work?", "judgement"), ("What is your brain?", "mind")])
def test_asked_about_one_part_he_lights_it(said, part):
    s = stage()
    s.open_up(True)
    text, tour = insides.handle(s, said)
    assert [p for _, p in tour.steps] == [part] and text[0].isupper()


def test_what_the_labels_ask_is_understood():
    """A click on a name asks this, worded in insides.js."""
    s = stage()
    s.open_up(True)
    for key in insides.PARTS:
        assert insides.handle(s, f"what {'do' if key in ('ears', 'words', 'eyes', 'hands') else 'does'} your {key} do")[1].steps[0][1] == key


def test_his_notes_light_his_memory_and_the_stars_stay_down():
    s = stage()
    s.stars = lambda: {"vaults": []}
    s.open_up(True)
    s.watch_notes("look")
    assert s.opened["notes"] == "look" and s.sky is None
    s.watch_notes("used", [Passage("Enzymes"), Passage("Enzymes"), Passage("Diffusion")])
    assert s.opened["notes"] == ["Enzymes", "Diffusion"] and s.sky is None
    s.open_up(False)
    s.watch_notes("look")
    assert s.sky  # as ever


def test_each_of_them_has_their_own_words_and_the_model_can_do_it():
    said = set()
    for who in ("jarvis", "friday", "ultron"):
        s = stage()
        s.bus.publish("character", who=who)
        said |= {s.act("form apart"), s.act("form apart"), s.act("form whole"), s.act("form whole")}
    assert len(said) == 12


def test_in_a_conversation():
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("asked a model"))
    s = stage()
    b.stage = s
    r = b.instant("take yourself apart")
    assert r.text == "Mind the small pieces." and r.board is None and r.model == "instant" and s.opened
    r = b.instant("what does your mind do?")
    assert r.board.steps[0][1] == "mind" and "Claude" in r.text
    assert b.instant("put yourself back together").text == "All back in place." and not s.opened


def test_the_users_own_character_has_no_parts_and_says_so():
    s = stage()
    s.bus.publish("character", who="own", own={"name": "Nova"})
    assert insides.handle(s, "take yourself apart") == (insides.NOT_MINE, None) and not s.opened


def test_what_he_knows_lights_his_memory_only_while_he_is_open():
    s, seen = stage(), []
    s.bus.publish = lambda event, **d: seen.append(event)
    s.recalled()
    assert "recalled" not in seen
    s.open_up(True)
    s.recalled()
    assert "recalled" in seen


def test_the_parts_are_the_same_on_the_page_and_it_follows_what_he_does():
    got = subprocess.run(["node", str(PAGE), str(STATIC)], capture_output=True, text=True, timeout=60, check=False)
    assert got.returncode == 0, got.stderr
    assert json.loads(got.stdout.splitlines()[-1]) == list(insides.PARTS)
