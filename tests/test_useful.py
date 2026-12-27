"""What friends ran into on their first evenings: the same question over and over, "you do it" not taken for a yes, and a report nobody agreed to."""
import pytest
from test_abilities import Model, plan, talk
from test_app_manager import brain, say  # noqa: F401  (a fixture)
from test_guide import everything  # noqa: F401  (a fixture)
from test_suggestions import clock, offered  # noqa: F401  (a fixture)

from jarvis.actions import parse_plan
from jarvis.actions.runner import _what
from jarvis.actions.yes_no import confirm_reply
from jarvis.brain import Decision, Reply
from jarvis.conversation import unkept

MOVE = "The sound is going to Speakers. It could go to Headset instead. Shall I move it to Headset?"


@pytest.mark.parametrize("said", ["you do it", "I don't know, you fix it", "okay, fix it", "can you just do it?", "I don't know what that is, can you just do it?", "can you do that for me", "just do it for me please", "move it", "well can you fix it for me"])
def test_leaving_it_to_him_is_a_yes(said):
    assert confirm_reply(said, asked=MOVE, lightly="any") == "yes"


@pytest.mark.parametrize("said,asked", [
    ("install it", MOVE), ("connect it", "Shall I install it?"), ("don't fix it", MOVE), ("fix the other thing", MOVE), ("I don't know", MOVE), ("do it tomorrow", MOVE), ("can you fix my essay", MOVE)])
def test_and_this_is_not(said, asked):
    assert confirm_reply(said, asked=asked, lightly="any") != "yes"


@pytest.mark.parametrize("asked", ["Shut down the PC?", "Close Word? It isn't saved.", "Shall I delete those 4 files?", "There's a new version of me. Shall I update?", "Shall I accept their invitation?", "Close everything that's open? Anything unsaved there may be lost."])
def test_leaving_it_to_him_only_counts_where_the_question_says_so(asked):
    for said in ("fix it", "I don't know, you fix it", "okay, fix it", "can you just handle it for me"):
        assert confirm_reply(said, asked=asked) != "yes"


def test_closing_what_slows_it_down_takes_a_yes_in_front():
    q = "Chrome is using most of it. Shall I close Chrome? Anything unsaved there may be lost."
    assert confirm_reply("okay, fix it", asked=q, lightly="yes") == "yes" and confirm_reply("you fix it", asked=q, lightly="yes") != "yes"


def test_sending_takes_no_new_words():
    for said in ("you fix it", "I don't know, you handle it", "can you sort it"):
        assert confirm_reply(said, sending=True, asked="Shall I send it?", lightly="any") != "yes"


# ---------- the same question over and over ----------
def asks(brain, question, done, **more):  # noqa: F811
    """Whatever is planned leads to this question."""
    brain.actions._do = lambda a: ("ask", brain.actions._ask(question, lambda: done.append(1) or "Moved.", **more))
    return plan({"tool": "sound_output", "target": "Headset"})


@pytest.mark.parametrize("said", ["the one I talk into obviously", "the cheaper one", "in a minute", "what does that do?"])
def test_a_question_is_not_asked_twice_nor_taken_as_agreed(everything, said):  # noqa: F811
    done = []
    p = asks(everything, "Shall I move it to Headset?", done, lightly="any")
    everything.actions.run(parse_plan(p))
    Model(everything, "[[do]]", p)
    said, _ = talk(everything, said)
    assert not done and "say “yes”" in said and "Shall I" not in said and everything.actions.awaiting()
    said, _ = talk(everything, "yes")
    assert done == [1] and "Moved." in said


def again(everything, first, then, **more):  # noqa: F811
    a, done = everything.actions, []
    a.run(parse_plan(asks(everything, first, done, about="one", **more)))
    a.unanswered = _what(a.pending)
    a.pending = None
    a.run(parse_plan(asks(everything, then, done, **{"about": "one", **more})))
    a.unanswered = a.unanswered or _what_of(first, "one")
    return a.once_more("hm the first one"), done


def _what_of(question, about):
    from types import SimpleNamespace
    return _what(SimpleNamespace(question=question, about=about, detail=""))


def test_the_word_that_will_do(everything):  # noqa: F811
    for q, more, word in (("Shall I send it?", {"sending": True}, "send it"), ("Close Word?", {}, "yes")):
        said, done = again(everything, q, q, **more)
        assert f"say “{word}”" in said and not done


def test_another_question_is_just_asked(everything):  # noqa: F811
    """Two that end in the same words ask for different things."""
    said, done = again(everything, "It would cost 40 dinars. Shall I go ahead?", "It would cost 90 dinars. Shall I go ahead?")
    assert said is None and not done


# ---------- a report ----------
def test_just_do_it_is_no_yes_to_a_report(clock):  # noqa: F811
    """It was said about what they had asked for, and a report can't be taken back."""
    for said in ("just do it", "do it", "can you just do it for me", "you fix it"):
        s = offered()
        s.handle(said)
        assert not s.sent, said


# ---------- a program that something else needs ----------
def test_a_program_he_needs_is_offered_and_what_comes_next_is_said(brain):  # noqa: F811
    asked = brain.apps.offer("OBS", "For that I need OBS.", "Then say connect my phone.")
    assert asked == "For that I need OBS. Shall I install it?" and not brain.apps.installer.did
    opened = []
    brain.actions.pc.open = lambda name: opened.append(name) or name
    said = say(brain, "I don't know what that is, can you just do it?").text
    assert brain.apps.installer.did == [("install", "OBSProject.OBSStudio")] and opened == ["OBS Studio"]
    assert "OBS Studio is installed." in said and said.endswith("Then say connect my phone.")


def test_only_the_one_certainly_called_that(brain):  # noqa: F811
    brain.apps.offer("sketchpad", "For that I need sketchpad.", "Next.")
    assert "Which one shall I install?" in say(brain, "yes").text and not brain.apps.installer.did


def test_it_is_not_offered_from_away_or_with_nothing_to_install_with(brain):  # noqa: F811
    from jarvis.actions.pc import ActionError

    brain.away_speaker = object()
    assert brain.apps.offer("OBS", "", "") is None
    brain.away_speaker = None
    brain.apps.installer.tool = lambda: (_ for _ in ()).throw(ActionError("no winget"))
    assert brain.apps.offer("OBS", "", "") is None and not brain.actions.awaiting()


def test_connect_my_phone_goes_on_to_install_what_it_needs(everything, monkeypatch):  # noqa: F811
    from jarvis.phone import Tailscale
    monkeypatch.setattr(Tailscale, "program", staticmethod(lambda: None))
    everything.phone.net, everything.phone.answer = Tailscale(), lambda *a: None
    everything.apps.offer = lambda name, why, after: everything.actions._ask(f"{why} Shall I install it?", lambda: "On it.")
    everything.phone.install = everything.apps.offer
    said, _ = talk(everything, "connect my phone")
    assert "Tailscale" in said and said.endswith("Shall I install it?") and everything.actions.awaiting()


# ---------- "put it in a Word document" ----------
def test_it_is_the_whole_of_what_he_wrote(everything):  # noqa: F811
    everything.keep("write 200 words on climate", Reply(text="Climate is " + "long " * 200, spoken="It's on your display, sir.", decision=Decision("writing", ""), model="m"))
    assert everything._talk_in_full()[-1] == ("write 200 words on climate", "Climate is " + "long " * 200)
    assert everything.history[-1][1] == "It's on your display, sir."
    everything.history.append(("thanks", "Any time."))
    assert [a for _, a in everything._talk_in_full()][-1] == "Any time."


def test_what_others_wrote_stays_out_of_it(everything):  # noqa: F811
    text = f"He wrote {unkept('meet me at the old mill')} to you."
    everything.keep("what did he say", Reply(text=text, spoken=text, decision=Decision("chat", ""), model="m"))
    assert "old mill" not in str(everything._talk_in_full())
