"""Hold a key to dictate, and what was dictated before."""
import json
import threading
import types
from datetime import datetime, timedelta

import numpy as np
import pytest

from jarvis.dictations import Dictations
from jarvis.hold_key import HoldKey, HoldToType, off

from test_dictation import Doc, Window
from jarvis.dictation import Dictation

LOUD = np.full(1280, 900, dtype=np.int16)


class Key:
    is_down = other = False

    def down(self):
        return self.is_down

    def others(self):
        return self.other


@pytest.fixture
def hold():
    done, now, key = [], [0.0], Key()
    h = HoldKey(key, lambda: done.append("start") or True, lambda: done.append("finish"), lambda: done.append("cancel"), clock=lambda: now[0])

    def pass_(seconds):
        for _ in range(round(seconds / 0.05)):
            now[0] += 0.05
            h.look()
    h.done, h.pass_ = done, pass_
    return h


def test_held_and_let_go(hold):
    hold.key.is_down = True
    hold.pass_(2)
    assert hold.done == ["start"]
    hold.key.is_down = False
    hold.pass_(1)
    assert hold.done == ["start", "finish"]


def test_a_quick_press_is_nothing(hold):
    hold.key.is_down = True
    hold.pass_(0.2)
    hold.key.is_down = False
    hold.pass_(1)
    assert hold.done == []


def test_a_shortcut_is_left_alone(hold):
    hold.key.is_down = hold.key.other = True
    hold.pass_(1)
    hold.key.other = False
    hold.pass_(2)
    assert "start" not in hold.done


def test_a_shortcut_after_a_while_drops_it(hold):
    hold.key.is_down = True
    hold.pass_(1)
    hold.key.other = True
    hold.pass_(1)
    hold.key.is_down = False
    hold.pass_(1)
    assert hold.done == ["start", "cancel"]


def test_not_the_time_for_it_and_forever(hold):
    hold.start = lambda: hold.done.append("no")
    hold.key.is_down = True
    hold.pass_(3)
    assert hold.done == ["no"]
    hold.done.clear()
    hold.start, hold.key.is_down = lambda: True, False
    hold.pass_(0.1)
    hold.key.is_down = True
    hold.pass_(200)
    assert hold.done == ["finish"]


def test_which_key():
    assert off("off") and off(None) and off(False) and not off("auto")


# ---------- what is said ----------
def typing(tmp_path=None):
    d = Dictation({}, Doc(), Window())
    d.past = Dictations(tmp_path and tmp_path / "d.json")
    return d


def said(hold, seconds=1.0):
    assert hold.start()
    for _ in range(int(seconds / 0.08)):
        hold.mic.aside(LOUD)
    hold.finish()
    for t in threading.enumerate():
        if t is not threading.current_thread() and getattr(t, "_target", None) == hold._write:
            t.join(5)
    with hold._writing:
        pass


def test_it_is_typed_and_kept():
    d, words, spoken = typing(), iter(["This is the first part.", "And this is the second"]), []
    h = HoldToType(types.SimpleNamespace(recent=lambda: [LOUD], aside=None), lambda audio: next(words), d.once, say=spoken.append)
    said(h)
    said(h)
    assert d.pc.text.startswith("This is the first part. ") and d.pc.text.lower().endswith("this is the second")
    assert len(d.past.items) == 2 and not spoken and h.mic.aside is None and not d.on


def test_a_moment_or_silence_is_not_turned_into_words():
    h = HoldToType(types.SimpleNamespace(recent=lambda: [], aside=None), lambda audio: pytest.fail("asked"), lambda t: None)
    said(h, 0.2)


def test_in_his_own_window_it_is_kept_and_said():
    d = typing()
    d.window.mine = True
    was, problem = d.once("Dear sir, I am writing to you")
    assert not was and "copy my last dictation" in problem and d.past.items and not d._held


# ---------- the list ----------
@pytest.fixture
def past(tmp_path):
    p, now = Dictations(tmp_path / "d.json"), [datetime(2026, 12, 23, 20, 0)]
    p.now, p.clock, p.copied = (lambda: now[0]), now, []
    p.copy = p.copied.append
    for t in ("The oldest one", "The middle one", "The newest one"):
        p.add(t)
    return p


def test_shown_and_copied(past):
    assert "on my screen" in past.handle("Show me my dictations") and past.card["text"].index("newest") < past.card["text"].index("oldest")
    past.handle("Copy the second one, please")
    past.handle("copy my last dictation")
    past.handle("Copy what I just dictated")
    assert past.copied == ["The middle one", "The newest one", "The newest one"]
    past.clock[0] += timedelta(minutes=10)
    assert past.handle("Copy the second one") is None  # of what?


def test_secrets_and_old_ones_are_not_kept(past, tmp_path):
    past.add("My password is hunter2")
    assert "hunter2" not in (tmp_path / "d.json").read_text()
    past.clock[0] += timedelta(days=15)
    past.add("A new one")
    assert [d["text"] for d in json.loads((tmp_path / "d.json").read_text())] == ["A new one"]


def test_forgotten(past, tmp_path):
    past.drop(lambda t: "middle" in t)
    assert len(past.items) == 2
    past.handle("Forget my dictations")
    assert json.loads((tmp_path / "d.json").read_text()) == [] and "no dictations" in past.handle("Copy my last dictation")


@pytest.mark.parametrize("text", ["Copy that", "Type hello", "Show me my notes", "Copy the first paragraph", "Start dictation", "Forget it"])
def test_other_requests_are_left_alone(past, text):
    assert past.handle(text) is None
