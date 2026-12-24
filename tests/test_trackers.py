"""Keeping track of anything: uni applications, essays, projects (trackers.py)."""
import json
from datetime import date, datetime

import pytest

import together
from jarvis.actions.runner import Action, planner_prompt
from jarvis.trackers import MOST_ITEMS, Trackers

NOW = datetime(2026, 11, 2, 9, 0)  # a Monday


def made(*said, file=None, now=NOW):
    t = Trackers(file, now=lambda: now)
    for s in said:
        assert t.handle(s), s
    return t


UNIS = ("Track my uni applications: UCL, Manchester and Toronto", "UCL is due on 15 January")


def test_a_list_from_nothing_to_done():
    t = Trackers(now=lambda: NOW)
    assert "UCL, Manchester and Toronto" in t.handle(UNIS[0])
    assert "due on 15 January" in t.handle(UNIS[1]) and t.kept["uni applications|ucl"]["due"] == "2027-01-15"
    said = t.handle("How are my uni applications going?")
    assert "3 to go" in said and "UCL comes first" in said and "Manchester and Toronto have no date yet" in said
    assert "**UCL**, due on 15 January" in t.card["text"]
    assert "ticked off" in t.handle("I've written the personal statement for UCL")
    assert "ticked off" in t.handle("I've asked for the references")  # still UCL
    assert [s["done"] for s in t.kept["uni applications|ucl"]["steps"]] == [False, True, True, False, False, False]
    assert "check what it asks for" in t.handle("what's next for UCL?") and "best done by" in t.handle("what's next for UCL?")
    assert "2 to go" in t.handle("I've submitted my UCL application")
    assert "Congratulations" in t.handle("I got into Toronto") and "offer" in t.handle("how's Toronto going?")
    assert "sorry" in t.handle("Manchester rejected me")
    assert "are done" in t.handle("how are my uni applications going?")


def test_no_date_is_made_up_and_steps_get_days_only_with_one():
    t = made(UNIS[0])
    assert all(not v.get("due") for v in t.kept.values())
    assert "no date yet" in t.handle("when is UCL due?") and "best done by" not in t.handle("what's next for UCL?")


@pytest.mark.parametrize("name, items", [("chess openings", "the Sicilian and the French"), ("job applications", "Acme and Globex"), ("essays", "History and Biology"), ("IAs", "physics and economics")])
def test_any_list(name, items):
    t = made(f"track my {name}", f"add {items}")
    assert len(t.things(name.lower())) == 2 and "2 to go" in t.handle(f"how are my {name} going?")
    assert bool(t.kept[t.things(name.lower())[0]]["steps"]) == (name != "chess openings")


def test_dates_said_with_the_names():
    t = made("track my essays: History due 3 February, English due 10 February and Biology", "add Art to my essays, due on 5 March")
    assert [t.kept[k]["due"] for k in t.things("essays")] == ["2027-02-03", "2027-02-10", "2027-03-05", ""]


def test_more_goes_on_the_list_there_is():
    t = made(*UNIS, "track my applications to Harvard and MIT", "add Edinburgh", "track my university applications")
    assert t.lists() == ["uni applications"] and len(t.things("uni applications")) == 6
    assert "already" in t.handle("add UCL to my uni applications")


def test_steps_and_how_it_stands():
    t = made(*UNIS, "add a step to UCL: book the interview", "mark UCL as waiting for a reply")
    steps = [s["do"] for s in t.kept["uni applications|ucl"]["steps"]]
    assert steps[-2:] == ["Book the interview", "Read all of it through, then send it"]
    assert "waiting for a reply" in t.handle("how's UCL going?")
    assert "don't have that as a step" in t.handle("I've finished the painting for UCL")


def test_taking_off_and_stopping():
    t = made(*UNIS, "take Toronto off my uni applications")
    assert len(t.things("uni applications")) == 2
    assert "no Oxford" in t.handle("remove Oxford from my uni applications")
    t.handle("stop tracking my uni applications")
    assert not t.kept


@pytest.mark.parametrize("said", [
    "track my parcel", "track my sleep", "keep track of my screen time", "open UCL", "what's the weather in Manchester", "what time is it in Toronto", "play Manchester United highlights", "delete UCL",
    "what do I have to do for UCL?", "I need to call Omar for UCL", "add milk to my shopping list", "add a reminder", "I've finished my homework", "how's the weather", "what's on my calendar", "how are you",
    "track my essays and remind me every week", "the match is on Friday", "is UCL a good university?", "send it", "it's done"])
def test_left_to_others(said):
    t = made(*UNIS)
    t.clock = lambda: 1e12  # long after they were on about it
    before = t.shareable()
    assert t.handle(said) is None and t.shareable() == before


def test_with_nothing_tracked_only_starting_is_his():
    t = Trackers(now=lambda: NOW)
    for said in ("what are you tracking?", "how are my uni applications going?", "UCL is due on 15 January", "add UCL"):
        assert t.handle(said) is None


def test_the_ia_helper_keeps_the_ias():
    t = Trackers(now=lambda: NOW)
    t.ias = type("Ias", (), {"overview": lambda self: "Physics: a draft.", "card": {"title": "Your IAs", "text": "x"}})()
    assert "Physics: a draft." in t.handle("track my IAs") and not t.kept and t.card["title"] == "Your IAs"


def test_kept_and_a_broken_file(tmp_path):
    file = tmp_path / "t.json"
    t = made(*UNIS, file=file)
    assert Trackers(file).kept == t.kept
    file.write_text(json.dumps({"kept": {"a": {"name": "A"}, "a|b": {"list": "A"}, "a|c": {"list": "A", "name": "C", "due": "soon"}, "a|d": {"list": "A", "name": "D"}}}))
    assert set(Trackers(file).kept) == {"a", "a|d"}
    file.write_text("{")
    assert Trackers(file).kept == {}
    assert file.with_suffix(".unreadable").read_text() == "{"  # not written over


def test_a_list_has_an_end():
    t = made("track my books", "add " + ", ".join(f"Book {i}" for i in range(MOST_ITEMS + 5)))
    assert len(t.things("books")) == MOST_ITEMS and "full" in t.handle("add Dune")


def test_what_the_planner_does():
    t = Trackers(now=lambda: NOW)
    assert "UCL" in t.act("new", "uni applications", "UCL, Leeds")
    t.act("due", "UCL", when="2027-01-15")
    t.act("tick", "UCL", "the personal statement")
    t.act("add", "uni applications", "MIT", "2027-01-05")
    t.act("done", "Leeds")
    assert t.kept["uni applications|mit"]["due"] == "2027-01-05" and t.kept["uni applications|leeds"]["done"]
    assert "MIT comes first" in t.act("show", "uni applications") and "Uni applications" in t.act("show")
    assert "not tracking Oxford" in t.act("next", "Oxford") and "UCL" in t.about()
    for bad in (("due", "UCL"), ("due", "UCL", "", "soon"), ("dance", "UCL"), ("tick", "UCL", "")):
        with pytest.raises(ValueError):
            t.act(*bad)


def test_the_planner_is_told_only_when_it_is_on():
    assert "- track:" not in planner_prompt("x", user="Sam", name="Jarvis") and "UCL" in planner_prompt("x", user="Sam", name="Jarvis", trackers="uni applications: UCL")


def test_soon_due_in_the_briefing_and_what_needs_me(tmp_path, monkeypatch):
    import test_briefing

    t = made("track my essays: History", "History is due tomorrow")
    assert t.brief() == "History is due tomorrow."
    assert [x["name"] for x in t.due_by(date(2026, 11, 3))] == ["History"] and t.due_by(date(2026, 11, 2)) == []
    morning = test_briefing.briefing()
    morning.trackers = t
    assert "History is due tomorrow" in morning.give()[0]
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.needs.now = brain.trackers.now
    brain.instant("track my essays: History due tomorrow and Biology due in 3 weeks")
    assert [i["title"] for i in brain.needs._tracked()] == ["History"] and "History is due tomorrow" in brain.instant("what needs me?").text


def test_undo_and_the_other_computer(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    say = lambda s: brain.instant(s).text
    say(UNIS[0])
    say("stop tracking my uni applications")
    assert "tracking your uni applications again" in say("undo that") and len(brain.trackers.kept) == 4
    say(UNIS[1])
    say("I got into UCL")
    assert "as it was" in say("undo that") and not brain.trackers.kept["uni applications|ucl"]["done"]
    assert "uni applications" in say("what did you do today?")
    other = Trackers()
    other.take_in(brain.trackers.shareable())
    assert other.kept == brain.trackers.kept
    say("add Leeds to my uni applications")
    assert "off your uni applications" in say("undo that")


def test_the_tool(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    hands = brain.actions
    assert "UCL" in hands._do(Action("track", "new", "UCL", "uni applications"))[1]
    from jarvis.actions import ActionError

    with pytest.raises(ActionError):
        hands._do(Action("track", "due", to="UCL", subject="soon"))
    hands.trackers = None
    with pytest.raises(ActionError):
        hands._do(Action("track", "show"))
