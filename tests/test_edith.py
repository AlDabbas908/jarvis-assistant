"""Edith and her glasses (edith.py): who is meant, who has the voice, what she sees, and what she won't be. No model or camera is real."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_phone import ask, connected, jarvis, line, lines, phone, words  # noqa: F401  (fixtures too)
from test_photo import him, picture  # noqa: F401
from test_vision import _ask, eyes  # noqa: F401  (a fixture)

from jarvis import cast as cast_module
from jarvis import edith, own_character, personality
from jarvis.arabic import quick
from jarvis.cast import OTHERS, SCENES, Cast

STATIC = Path(cast_module.__file__).parent / "hud" / "static"
FOUR = ("jarvis", *OTHERS)


@pytest.fixture(autouse=True)
def jarvis_again():
    yield
    personality.speak_as(None)


def make(who="jarvis"):
    c = Cast()
    c.become(who)
    return c


# ---------- who is meant ----------
@pytest.mark.parametrize("said", ["Hey Edith", "hey edit", "E.D.I.T.H.", "wake up Edith", "switch to Edith", "switch to edit", "bring in Edith", "I want Edith", "activate Edith",
                                  "talk to Edith", "Edith mode", "let Edith take over"])
def test_she_is_called(said):
    turn = make().handle(said)
    assert turn and turn[1].get("to") == "edith" or make().called(said), said


def test_she_is_called_in_arabic():
    assert [make().wants(quick(said) or "") for said in ("يا إيديث", "يا ايديث")] == ["edith", "edith"]


@pytest.mark.parametrize("said", ["edit mode", "edit this photo", "hey edit this paragraph", "switch to edit mode", "tell Edith to hurry up", "message Edith", "call Edith", "text Edith I'm late",
                                  "ask Edith if she's coming", "give this to Edith", "email Edith the slides", "when is Edith's birthday", "meet Edith at 5", "open the editor", "credit card", "eat it"])
def test_somebody_called_edith_and_the_word_edit_are_not_her(said):
    c = make()
    assert not c.handle(said) and c.who == "jarvis", said


def test_she_is_sent_away():
    for said in ("switch back to Jarvis", "Jarvis, come back", "Edith, leave", "switch back"):
        c = make("edith")
        assert c.handle(said) and c.who == "jarvis", said


def test_every_way_from_one_to_another_has_its_lines():
    for a in FOUR:
        for b in FOUR:
            if a != b:
                assert SCENES[(a, b)], (a, b)


# ---------- a name that is taken ----------
def test_the_users_own_edith_keeps_her_name():
    it = {"name": "Edith", "who": "a gardener", "manner": "Slow and kind.", "look": "sun", "colour": "#7ee05a", "voice": "bf_emma"}
    assert own_character.tidy(it, "Edith") and not edith.there("Edith") and edith.there("Nova") and edith.there()


# ---------- how she is ----------
def test_her_lines_are_hers():
    lines_ = [x for group in edith.LINES.values() for x in group] + edith.HERE + edith.ACKS + edith.HERE_AFTER_ULTRON + edith.HERE_AFTER_FRIDAY + edith.ALREADY
    assert not [x for x in lines_ if re.search(r"\bsir\b|\{user\}|—", x)]
    assert all(hasattr(personality, group) for group in edith.LINES)


def test_she_is_no_weapon_and_identifies_nobody():
    told = " ".join(edith.PERSONA.split())
    assert "no weapons" in told and "don't watch, find or identify people" in told and "never lines from a film" in told
    from jarvis import vision
    assert re.search(r"never .{0,80}(?:person|people|who)", " ".join(Path(vision.__file__).read_text(encoding="utf-8").split()), re.I)


# ---------- the glasses ----------
@pytest.mark.parametrize("said,want", [("put the glasses on", "on"), ("glasses on", "on"), ("Edith, put your glasses on", "on"), ("take the glasses off", "off"), ("glasses off", "off"),
                                       ("where are my glasses", ""), ("I need new glasses", ""), ("order sunglasses", ""), ("remind me to put my glasses on", ""), ("put two glasses on the table", "")])
def test_what_is_about_the_glasses(said, want):
    assert edith.glasses(personality.normalize(edith.spelt(said))) == want


def test_on_the_phone_they_open_its_camera_and_bring_her(eyes):  # noqa: F811
    b = eyes.brain
    code, got, _ = ask(b.phone, "POST", "/api/say", {"text": "put the glasses on"}, **eyes.key)
    assert {"vision": "open"} in lines(got) and b.cast.who == "edith" and words(lines(got))
    assert {"vision": "close"} in _ask(eyes, "glasses off") and b.cast.who == "edith" and not eyes.eyes.asked  # she stays, and no picture went anywhere


def test_at_the_computer_she_says_where_they_are(eyes):  # noqa: F811
    b = eyes.brain
    said = b.instant("Put the glasses on")
    assert b.cast.who == "edith" and "phone" in said.text.lower() and said.details["local"] == "glasses" and b.vision.tell is None


# ---------- her look ----------
def test_her_look_is_hers_alone():
    js = (STATIC / "own.js").read_text(encoding="utf-8")
    assert "glasses" not in own_character.LOOKS and 'ALL = [...LOOKS, "glasses"]' in js
    for page in ("hud.css", "phone/phone.css"):
        assert 'body[data-character="edith"]' in (STATIC / page).read_text(encoding="utf-8")
    assert "vision-lens" in (STATIC / "phone/index.html").read_text(encoding="utf-8")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_her_glasses_are_drawn_whole():
    code = (STATIC / "own.js").read_text(encoding="utf-8").replace('"use strict";', "") + """
      const p = Own.build("glasses"); let left = 0, right = 0, far = 0;
      for (let i = 0; i < p.length; i += 12) { if (p[i + 3] !== 0) continue; p[i] < 0 ? left++ : right++; far = Math.max(far, Math.hypot(p[i], p[i + 1])); }
      console.log(JSON.stringify([p.length % 12, p.length / 12, p.every(Number.isFinite), left / right, far]));"""
    rest, pieces, whole, even, far = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert rest == 0 and whole and 3000 < pieces < 20000 and 0.8 < even < 1.25 and far < 1.12
