"""Messily spoken requests around the features added in 1.0.3 to 1.1.1, with no model: phrases that worked before them still go where
they did, and ordinary ways of asking for the new ones are caught on this computer. Everybody here is made up."""
import pytest

from jarvis.guide import shown_by
from test_guide import everything, understood  # noqa: F401  (everything: a fixture)


def came_to(brain, said):
    brain.actions.pc._app = lambda name: None  # no program of that name, as on a real computer for "this page"
    return understood(brain, said)


@pytest.mark.parametrize("said,not_to", [
    # "tell me when X messages me" is for the heads-ups, not something to be done when a message says "me"
    ("Tell me whenever Sara and Adam message me", "reactions"),
    ("tell me when Sara messages me on Discord", "reactions"),
    ("Let me know if Adam texts me on WhatsApp too", "reactions"),
    # talk that only sounds like a "when": "the second law says that"
    ("Hey Jarvis. Stop. And so the second law says that", "reactions"),
    # a new time for an alarm or a meeting is no length to trim a video to
    ("make it 6:30", "edit_media"),
    ("make it 90 minutes", "edit_media"),
    ("actually make that 7:15", "edit_media"),
    # "project Jarvis" is a Claude project, and "it ... Jarvis" is no friend
    ("Tell project Jarvis to stop", "friends"),
    ("Alright, well, tell it I updated the Jarvis on the PC and the Mac", "friends"),
    ("tell them to restart Jarvis", "friends"),
    # reopening what was open is where_was_i, not one page out of the list
    ("reopen the files and pages I had open", "had_open"),
])
def test_an_old_phrase_is_left_alone(everything, said, not_to):
    entry = came_to(everything, said)
    assert not_to not in shown_by(entry), entry


@pytest.mark.parametrize("said,feature", [
    ("turn off that second look thing", "second_look"),
    ("stop doing the second look", "second_look"),
    ("turn the second look back on", "second_look"),
    ("open up the holo table", "holo_table"),
    ("open up the physics lab", "physics_lab"),
    # and what has to stay
    ("make it 30 seconds long", "edit_media"),
    ("make this video 30 seconds", "edit_media"),
    ("trim it to 10 seconds", "edit_media"),
    ("Ask Dad's Jarvis when he's free this weekend", "friends"),
    ("Let me know if I get an email from Sara about the lab", "reactions"),
    ("When Mum replies, open my calendar", "reactions"),
])
def test_a_messy_request_is_caught(everything, said, feature):
    entry = came_to(everything, said)
    assert feature in shown_by(entry), entry
