"""The stock lines: enough of them, never the same one twice running, and the right ones for shutting down."""
from datetime import datetime

import pytest

from jarvis import personality as p
from jarvis.commands import classify
from jarvis.config import load_config

CFG = load_config()
LISTS = {n: getattr(p, n) for n in ("FILLERS", "STILL_WORKING", "GREETINGS", "WOKEN", "NOT_CAUGHT", "THANKS", "GOODBYES",
                                    "GOOD_NIGHTS", "ENDINGS", "HOW_ARE_YOU")}
LISTS.update({f"{r.name} ack": r.ack for r in CFG.routes.values() if r.ack})
DAY, NIGHT = datetime(2026, 12, 22, 15), datetime(2026, 12, 22, 23, 30)


@pytest.fixture(autouse=True)
def nothing_said_yet():
    p._lately.clear()


@pytest.mark.parametrize("name", LISTS)
def test_every_line_can_be_said(name):
    assert len(set(LISTS[name])) == len(LISTS[name])
    for line in LISTS[name]:
        said = p.pick([line], user="sir", part="Good evening")
        assert said and not set("{}~") & set(said)
        assert classify(said) is None or name in ("GOODBYES", "GOOD_NIGHTS", "ENDINGS"), said


@pytest.mark.parametrize("name", LISTS)
@pytest.mark.parametrize("humour", [0, 0.2, 1])
def test_never_the_same_line_twice_running(name, humour):
    if humour == 1 and sum(l.startswith("~") for l in LISTS[name]) == 1:
        return  # only one joke to tell
    said = [p.pick(LISTS[name], humour, user="sir", part="Good evening") for _ in range(100)]
    assert all(a != b for a, b in zip(said, said[1:]))


def test_working_lines_go_round_before_coming_back():
    said = [p.pick(p.FILLERS, 0, user="sir") for _ in range(100)]
    assert all(len(set(said[i:i + 16])) == 16 for i in range(84))


def test_a_pool_smaller_than_the_memory_takes_turns():
    assert [p.pick(["a", "b"], 0) for _ in range(6)][2:] in (["a", "b"] * 2, ["b", "a"] * 2)


def test_goodbyes_suit_the_hour_and_what_was_said():
    def all_said(text, now):
        return {p.goodbye(text, now, user="sir") for _ in range(400)}
    day, night = all_said("shut down", DAY), all_said("shut down", NIGHT)
    assert "As always, sir, a pleasure watching you work." in day and len(day) >= 15
    assert not any("night" in s.lower() for s in day)
    assert night == all_said("Good night, Jarvis.", DAY) and "Good night, sir." in night
