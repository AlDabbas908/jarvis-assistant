"""The stock lines: enough of them, never the same one twice running, and the right ones for shutting down."""
from datetime import datetime

import pytest

from jarvis import personality as p
from jarvis.commands import classify
from jarvis.config import load_config

CFG = load_config()
LISTS = {n: getattr(p, n) for n in ("FILLERS", "STILL_WORKING", "GREETINGS", "WOKEN", "NOT_CAUGHT", "THANKS", "GOODBYES",
                                    "GOOD_NIGHTS", "ENDINGS", "HOW_ARE_YOU", "JOKES", "LEFT_WITH_ME", "UNDERSTOOD", "ALL_DONE", "NOTED", "HERE_IT_IS", "HAS_STOPPED", "SORRY")}
LISTS.update({f"{r.name} ack": r.ack for r in CFG.routes.values() if r.ack})
DAY, NIGHT = datetime(2026, 12, 22, 15), datetime(2026, 12, 22, 23, 30)


@pytest.fixture(autouse=True)
def nothing_said_yet(monkeypatch):
    monkeypatch.setattr(p, "_kept", None)
    monkeypatch.setattr(p, "_begun", ("", "", 0.0))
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


def test_a_joke_rests_until_much_else_was_said():
    said = [p.pick(p.FILLERS, 0.5, user="sir") for _ in range(300)]
    jokes = {l[1:].format(user="sir") for l in p.FILLERS if l.startswith("~")}
    for i, line in enumerate(said):
        assert line not in jokes or line not in said[max(0, i - 50):i]


def test_he_remembers_what_he_said_after_a_restart(tmp_path):
    p.remember(tmp_path / "lines.json")
    before = [p.pick(p.ENDINGS, 0, user="sir") for _ in range(4)]
    p._lately.clear()
    p.remember(tmp_path / "lines.json")
    assert not set(before) & {p.pick(p.ENDINGS, 0, user="sir")}
    (tmp_path / "lines.json").write_text("{broken", encoding="utf-8")
    p.remember(tmp_path / "lines.json")
    assert p.pick(p.ENDINGS, 0, user="sir")


def test_two_lines_running_do_not_begin_alike():
    said = [p._opening(p.pick(p.FILLERS, 0, user="{user}")) for _ in range(200)]
    assert sum(a == b for a, b in zip(said, said[1:])) == 0


def later(monkeypatch):
    monkeypatch.setattr(p, "_begun", ("", "", 0.0))


def test_the_beginnings_he_always_uses_are_put_in_other_words(monkeypatch):
    said = []
    for _ in range(12):
        later(monkeypatch)
        said.append(p.in_character("Very good, sir. Another time."))
    assert len(set(said)) >= 6 and all(s.endswith(", sir. Another time.") for s in said) and all(a != b for a, b in zip(said, said[1:]))
    later(monkeypatch)
    assert "sir" not in p.in_character("Done. It's on your desktop.")


@pytest.mark.parametrize("text", ["Of course, sir. It is 5.", "Done with it, sir.", "Very good, Omar. He wrote that.", "It's done. Very good, sir.", "Donee.", "", "Noted: milk."])
def test_and_nothing_else_is(text):
    assert p.in_character(text) == text


def test_what_is_shown_and_what_is_said_begin_the_same():
    shown, spoken = p.in_character("Done, sir. It's report_2.docx."), p.in_character("Done, sir. It's report 2.")
    assert shown.split(", sir")[0] == spoken.split(", sir")[0] and p.in_character(spoken) == spoken


def test_in_another_language_they_stay_as_they_are(monkeypatch):
    monkeypatch.setattr(p, "translated", lambda: True)
    assert p.in_character("Very good, sir.") == "Very good, sir."


def test_ultron_has_his_own():
    from jarvis.cast import Cast
    from jarvis import ultron

    c = Cast()
    try:
        c.handle("wake up Ultron")
        p.in_character("Very good, sir.")
        c.handle("switch to Jarvis")
        p.in_character("Very good, sir.")
        c.handle("wake up Ultron")  # what Jarvis just said is not carried over
        assert p.in_character("Very good, sir. Another time.").removesuffix(" Another time.") in ultron.LINES["UNDERSTOOD"]
    finally:
        p.speak_as(None)


def test_no_two_lists_begin_alike():
    """Friday's lines take the place of a list by its first line, so two that begin alike would get each other's."""
    from jarvis import friday

    first = [getattr(p, name)[0] for name in friday.LINES]
    assert len(set(first)) == len(first)
