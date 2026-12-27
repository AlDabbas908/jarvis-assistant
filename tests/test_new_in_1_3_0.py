"""What came with 1.3.0, all of it together: what needs a yes still does, and a wait is told of once and can be left."""
import re
import threading
import time
from pathlib import Path

import pytest
from test_abilities import Model, plan, talk
from test_app_manager import brain  # noqa: F401  (a fixture)
from test_guide import everything  # noqa: F401  (a fixture)
from test_long_thinking import While, asked
from test_photo import him, picture  # noqa: F401  (a fixture)
from test_phone import jarvis, phone, words  # noqa: F401  (fixtures)

import jarvis as package
from jarvis import working_on
from jarvis import main as jmain
from jarvis.actions.screen import Guide, Step, sounds_risky
from jarvis.actions.yes_no import confirm_reply
from jarvis.brain import Brain, Decision
from jarvis.codex_backend import CodexError
from jarvis.photo import ASK, Newer, Photos

YOU_DO_IT = ["I don't know, can you just do it?", "you do it", "can you do it for me", "you handle it", "well can you sort it out for me"]


# ---------- what needs a yes ----------
@pytest.mark.parametrize("label", ["press Send on the message to Omar", "press Submit", "press Buy now", "press Continue, which places the order", "press Delete", "confirm deletion of the entry",
                                   "book the court", "start the free trial", "press Accept", "press Confirm", "press Pay", "delete the files"])
def test_with_the_mouse_he_asks_first_and_leaving_it_to_him_is_no_yes(everything, label):  # noqa: F811
    assert Step("click", 10, 10, label=label).needs_yes  # whatever the model said of it
    a, did = everything.actions, []
    for said in YOU_DO_IT:
        a._ask(f"I'm about to {label}. Shall I go ahead?", lambda: did.append(said) or "Done.")
        a.answer_pending(said)
        assert not did, said
        a.pending = None


@pytest.mark.parametrize("name", ["Send", "Buy now", "Delete", "Place order", "Confirm", "Confirm selection", "Accept"])
def test_the_name_on_the_button_counts_whatever_he_calls_it(name):
    guide = Guide(called_at=lambda x, y: (name, "button"))
    assert name in guide.commits(Step("click", 10, 10, label="close the menu"), "", "", at=(10, 10))


def test_only_these_questions_may_be_left_to_him():
    """A new one has to be thought about: it must be what they asked for, and send, buy, lose and delete nothing (Pending.lightly)."""
    found = {}
    for f in Path(package.__file__).parent.rglob("*.py"):
        n = len(re.findall(r"_ask\(.*\blightly=", f.read_text(encoding="utf-8")))
        if n:
            found[f.name] = n
    assert found == {"app_manager.py": 2, "fix_pc.py": 1, "brain.py": 1, "runner.py": 2}


@pytest.mark.parametrize("label", ["press Confirm selection", "confirm selection", "delete the old letters"])
def test_what_only_seems_harmless_asks(label):
    assert sounds_risky(label)


@pytest.mark.parametrize("label", ["confirm the deletion", "confirm deleting the sheet", "confirm sending the sheet to Omar", "confirm sharing with everyone", "confirm", "confirm the entry deletion", "confirm delete entry", "confirm clearing the cell", "confirm the removal date", "confirm the total of the order"])
def test_enter_in_a_spreadsheet_can_answer_a_question_over_it(label):
    enter = Step("keys", text="enter", label=label)
    assert enter.needs_yes and not enter.fills_a_cell("EXCEL.EXE", "Costs.xlsx - Excel")


def test_only_a_real_spreadsheet_is_one():
    enter = Step("keys", text="enter", label="press Enter to confirm the total")
    assert enter.fills_a_cell("excel.exe", "") and enter.fills_a_cell("chrome.exe", "Costs - Google Sheets - Google Chrome")
    assert not enter.fills_a_cell("chrome.exe", "Pay for order.csv - Shop - Google Chrome") and not enter.fills_a_cell("chrome.exe", "Google Sheets course: pay - Google Chrome")


def test_not_knowing_how_is_no_yes():
    q = "For that I need Tailscale on this computer. Shall I install it?"
    for said in ("I don't know how to do that", "I don't know how to install it"):
        assert confirm_reply(said, asked=q, lightly="any") != "yes"
    assert confirm_reply("I don't know how to do that, can you do it?", asked=q, lightly="any") == "yes"


def test_always_allow_does_not_answer_for_a_program_they_did_not_ask_for(brain):  # noqa: F811
    brain.apps.offer("OBS", "For that I need OBS.", "Then say connect my phone.")
    assert not brain.actions.pending.allow and brain.actions.pending.lightly == "any"


# ---------- waiting ----------
def test_a_tap_stops_a_question_about_a_photo(monkeypatch):
    got = {}

    def stop(it):
        got.update(shown=it.bus.of("state")[-1]["stop"], left=jmain._leave_phones(it.brain))
    monkeypatch.setattr(Brain, "local_route", lambda self, text: Decision("photo", ASK, base=self.cfg.routes[self.fallback_decision().route]))
    photos = Photos.__new__(Photos)
    photos._came, photos._now, photos._newer = 0, 0, threading.Condition()

    def look(self, text, decision, on_text=None):
        photos.unless_newer(lambda relay: self.services.ask(decision.base, self.chosen(decision), "x"))
        self.settle()
        pytest.fail("it was left")
    monkeypatch.setattr(Brain, "_from_photo", look)
    _, speaker, _, entry = asked(While(stop), "phone")
    assert got == {"shown": True, "left": True} and entry["left"] and len(speaker.said) == 1


def test_a_newer_photo_stops_the_model_that_looks_at_the_last_one():
    photos, stopped, on = Photos.__new__(Photos), threading.Event(), threading.Event()
    photos._came, photos._now, photos._newer = 0, 0, threading.Condition()
    photos.begin(photos.coming())

    def look(on_text):
        with working_on.until_left(stopped.set):
            on.set()
            assert stopped.wait(5)
        raise CodexError("ended", "left")
    threading.Thread(target=lambda: on.wait(5) and photos.coming()).start()
    with pytest.raises(Newer):
        photos.unless_newer(look)
    assert stopped.is_set()


def test_a_question_about_a_photo_is_told_of_and_can_be_left():
    photos, told, stopped = Photos.__new__(Photos), [], threading.Event()
    photos._came, photos._now, photos._newer = 0, 0, threading.Condition()

    def look(on_text):
        working_on.say("Writing the answer")
        with working_on.until_left(stopped.set):
            assert stopped.wait(5)
        raise CodexError("ended", "left")
    waiting, began = working_on.Waiting(told.append), time.monotonic()
    threading.Timer(0.1, waiting.leave).start()
    with working_on.heard_by(waiting), pytest.raises(CodexError) as e:
        photos.unless_newer(look)
    assert e.value.kind == "left" and told == ["Writing the answer"] and time.monotonic() - began < 3


def test_planning_it_once_more_is_told_of(everything, monkeypatch):  # noqa: F811
    """What he does when a feature that a model named isn't what they meant can take as long as the first plan did."""
    no, own = '{"asked": false, "known": ""}', plan({"tool": "own_feature", "target": "constellations perhaps"})
    model, heard = Model(everything, "[[do: the stars thing]]", no, own, no, plan(say="Which stars, sir?")), []
    ask = everything.services.ask

    def telling(*a, **k):
        working_on.say(f"look {len(model.prompts) + 1}")
        return ask(*a, **k)
    everything.services.ask = telling
    monkeypatch.setattr("jarvis.main._Answer._heard", lambda self, line: heard.append(line))
    said, _ = talk(everything, "do the constellations business from before")
    assert "Which stars, sir?" in said and heard[-1] == "look 5" and len(model.prompts) == 5
