"""Explain it to me later: saving what confused the user, and the one lesson on it. No model, screen or clipboard is real."""
import json
from contextlib import contextmanager

import pytest

from test_guide import everything  # noqa: F401  (a fixture)

from jarvis.actions.pc import ActionError
from jarvis.explain_later import AT_ONCE, ExplainLater


class Desk:
    def __init__(self, text="", program="chrome.exe"):
        self.text, self.program = text, program

    def front(self):
        return 1, "Zara's chemistry page", self.program

    def selected(self):
        return self.text


@pytest.fixture
def later(tmp_path):
    return ExplainLater(tmp_path, user="Sam")


@pytest.fixture
def look(tmp_path):
    shot = tmp_path / "shot.jpg"
    shot.write_bytes(b"picture")

    @contextmanager
    def looking():
        yield shot, "about"
    return looking


@pytest.mark.parametrize("said", [
    "Save this for later", "Hey Jarvis, save that for later please.", "Explain this to me later", "Explain that later",
    "Save this to explain later", "I don't get this, save it for later", "I'm confused, save this for later",
    "This makes no sense, explain it to me later", "Add this to my lesson", "Keep this one for later"])
def test_ways_of_saving(later, said):
    assert later.save(said, desk=Desk("Moles and molar mass")).startswith("Saved for later, Sam.")


@pytest.mark.parametrize("said", [
    "Save this", "Save it", "Save this as a PDF", "Save this layout as homework", "Save it for the printer", "Remember that for later",
    "Send this later", "Explain this", "Save that clip", "Note this down", "Save this link for later and email it to Omar"])
def test_what_saves_something_else_is_left_alone(later, look, said):
    assert later.save(said, desk=Desk("some words"), look=look, exchange=("a", "b")) is None and not later.items


def test_what_the_user_said_about_themselves_stays_with_memory(later):
    assert later.save("Save that for later", desk=Desk("x"), mine=True) is None
    assert later.save("Explain that later", desk=Desk("x"), mine=True)  # this can only mean one thing
    assert later.save("Save this for later", desk=Desk("x"), mine=True)


def test_highlight_first_then_the_answer_or_the_screen(later, look):
    later.save("save this for later", desk=Desk("highlighted words"), look=look, exchange=("why?", "because"))
    later.save("save that for later", desk=Desk(), look=look, exchange=("why is ice less dense?", "Hydrogen bonds."))
    later.save("save this for later", desk=Desk(), look=look, exchange=("why?", "because"))
    first, second, third = later.items
    assert first["text"] == "highlighted words" and not first["picture"]
    assert second["asked"] == "why is ice less dense?" and not second["picture"]
    assert not third["text"] and (later.pictures / third["picture"]).read_bytes() == b"picture"


def test_a_terminal_is_not_copied_and_a_password_manager_is_not_looked_at(later):
    @contextmanager
    def refused():
        raise ActionError("Your password manager is open.")
        yield

    assert later.save("save this for later", desk=Desk("secret", "1password.exe"), look=refused) == "Your password manager is open."
    assert not later.items


def test_nothing_to_save(later):
    assert "Highlight it" in later.save("save this for later", desk=Desk())


def test_the_lesson_takes_a_few_and_then_deletes_them(later, look):
    later.save("save this for later", desk=Desk(), look=look)
    picture = later.pictures / later.items[0]["picture"]
    for n in range(AT_ONCE):
        later.save("save this for later", desk=Desk(f"thing {n}"))
    asked = []

    def ask(prompt, pictures):
        asked.append((prompt, [p.read_bytes() for p in pictures]))
        return json.dumps({"spoken": "Here is the idea.", "card": "## Moles"})

    assert later.wants_lesson("I've got ten minutes, explain what I saved")
    said = later.teach(ask)
    assert said.startswith("Here is the idea.") and "There is 1 more waiting" in said
    assert asked[0][1] == [b"picture"] and "thing 0" in asked[0][0] and f"thing {AT_ONCE - 1}" not in asked[0][0]
    assert len(later.items) == 1 and not picture.exists() and later.card["text"] == "## Moles"
    assert later.handle("give me that lesson again") == "Here is the idea."


def test_nothing_is_lost_when_the_lesson_fails(later):
    later.save("save this for later", desk=Desk("words"))
    with pytest.raises(RuntimeError):
        later.teach(lambda *a: (_ for _ in ()).throw(RuntimeError("no model")))
    assert later.teach(lambda *a: '{"spoken": "", "card": ""}').endswith("It's all still saved.")
    assert len(later.items) == 1


def test_listing_forgetting_and_being_kept(later, tmp_path, look):
    assert "nothing waiting" in later.handle("explain what I saved")
    later.save("save this for later", desk=Desk("first thing"))
    later.save("save this for later", desk=Desk(), look=look)
    again = ExplainLater(tmp_path, user="Sam")
    assert len(again.items) == 2 and "2 things" in again.handle("what did I save for later?") and "first thing" in again.card["text"]
    assert again.handle("forget that one") is None  # not just after one was saved, so it isn't about these
    assert again.handle("forget that one", fresh=True) and len(again.items) == 1
    assert "one thing forgotten" in again.handle("forget everything I saved") and not again.pictures.exists()


def test_through_the_brain(everything):
    brain = everything
    assert brain.instant("Save this for later").details["local"] == "explain_later"
    assert brain.instant("What did I save for later?").card["title"] == "To explain later"
    assert brain.instant("Explain what I saved") is None
    decision = brain.local_route("Explain what I saved")
    assert decision.route == "explain_later"
    asked = {}

    def answered(route, *a, **k):
        asked.update(k)
        return type("Got", (), {"text": '{"spoken": "Right then.", "card": ""}', "route": type("R", (), {"model": "sonnet", "service": "Claude"})})

    brain.services.ask = answered
    reply = brain.answer("Explain what I saved", decision)
    assert reply.spoken == "Right then." and reply.details["local"] == "explain_later"
    assert asked["no_tools"] and asked["sandbox"] == "read-only" and not brain.explain_later.items
