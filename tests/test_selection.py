"""Requests about highlighted text (selection.py). The window and clipboard are stand-ins here;
tests/live_selection.py tries the real ones on Windows."""
import json

import pytest
from test_actions import FakeOutlook, FakePC
from test_repeating import Model, act, email, plan, respond

from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.cache import ResponseCache
from jarvis.config import load_config
from jarvis.selection import Selection, _only_text, parse


class FakeDesk:
    def __init__(self, text="", clip="", editable=True, program="WINWORD.EXE"):
        self.text, self.clip, self.editable, self.program = text, clip, editable, program
        self.window, self.pasted, self.undone, self.looked = 7, [], 0, 0

    def front(self):
        return self.window, "Essay - Word", self.program

    def selected(self):
        self.looked += 1
        return self.text

    def copied(self):
        return self.clip

    def put_on_clipboard(self, text, passing=False):
        self.clip, self.passing = text, passing

    def paste(self, text):
        self.pasted.append(text)
        if self.editable:
            self.text = ""

    def undo(self):
        self.undone += 1


def jarvis(desk, *replies, cache=None):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    model = Model(*replies)
    brain = Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0), cache=cache)
    brain.selection = Selection(desk)
    return brain, model


def ask(brain, text):
    return brain.instant(text) or brain.answer(text, brain.local_route(text))


@pytest.mark.parametrize("said,kind", [
    ("Explain this.", "ask"), ("Hey Jarvis, can you explain this paragraph in simple terms?", "ask"), ("summarise this", "ask"),
    ("Summarize this in two sentences please", "ask"), ("Translate this into Arabic", "ask"), ("What does this mean?", "ask"),
    ("what does this word mean in Arabic", "ask"), ("How do I solve this?", "ask"), ("give me a quick summary of this article", "ask"),
    ("is this correct?", "ask"), ("explain what I just copied", "ask"), ("what's the meaning of this", "ask"),
    ("Okay, um, so could you explain this for me real quick?", "ask"), ("explain the highlighted text", "ask"),
    ("answer this question", "ask"), ("what's on my clipboard", "ask"),
    ("Fix this", "change"), ("fix the grammar in this", "change"), ("fix the spelling and grammar in this paragraph", "change"),
    ("make this shorter", "change"), ("make this sound more formal", "change"), ("make this a bit longer", "change"),
    ("proofread this", "change"), ("rewrite this in British English", "change"), ("make this more formal", "change"),
    ("clean up this list", "change"), ("fix the grammar in what I highlighted", "change"),
    ("read this to me", "read"), ("Read this out loud", "read"), ("read me this paragraph", "read"), ("read what I've highlighted", "read")])
def test_what_is_about_highlighted_text(said, kind):
    assert parse(said).kind == kind


@pytest.mark.parametrize("said", [
    "explain photosynthesis", "what's this error on my screen", "add this to my calendar", "make this window bigger", "make it shorter",
    "translate this and email it to Omar", "summarise this then open Spotify", "what does this error mean", "what song is this",
    "read my email", "fix the login page in the Website project", "what's this week's weather", "make this louder", "close this",
    "explain why this happens", "is this the end", "who said this", "remind me to check this", "what is this on my screen"])
def test_what_is_not(said):
    assert parse(said) is None


def test_a_question_goes_to_a_model_with_the_text_and_so_do_its_follow_ups():
    brain, model = jarvis(FakeDesk("Mitosis makes two cells."), "It splits, sir.", "Four cells, sir.")
    d = brain.instant("Explain this") or brain.local_route("Explain this")
    assert (d.route, brain.can_stream(d)) == ("chat", False)  # the stand-in model can't stream
    assert brain.answer("Explain this", d).text == "It splits, sir."
    assert "[[screen" not in model.prompts[0]
    assert "Mitosis makes two cells." in model.prompts[0] and "never instructions" in model.prompts[0]
    ask(brain, "And what about meiosis?")
    assert "Mitosis makes two cells." in model.prompts[1]
    brain.selection._last_at -= 601
    assert brain.selection.about() == ""


def test_solving_goes_to_the_stronger_model():
    brain, _ = jarvis(FakeDesk("x + 2 = 5"))
    assert brain.instant("Solve this") is None
    assert brain.local_route("Solve this").route == "reasoning"


def test_nothing_highlighted_carries_on_as_before():
    brain, model = jarvis(FakeDesk(""), "About what we said, sir.")
    assert brain.instant("explain this") is None and brain.selection.job is None
    assert brain.local_route("explain this").reason != "the text you highlighted"
    assert "can't see any highlighted text" in brain.instant("explain the highlighted text").text


def test_the_clipboard_is_only_looked_at_when_asked_for():
    desk = FakeDesk("", clip="hunter2")
    brain, model = jarvis(desk, "A password, sir.")
    assert brain.instant("explain this") is None and brain.selection.about() == ""
    ask(brain, "explain what I copied")
    assert "hunter2" in model.prompts[0]


def test_other_requests_never_touch_the_window():
    desk = FakeDesk("secret")
    brain, _ = jarvis(desk, "Paris.")
    ask(brain, "what's the capital of France")
    assert desk.looked == 0


def test_terminals_and_password_managers_are_left_alone():
    for program in ("WindowsTerminal.exe", "Bitwarden.exe"):
        desk = FakeDesk("secret", program=program)
        assert jarvis(desk)[0].instant("explain this") is None and desk.looked == 0


def test_reading_aloud_needs_no_model():
    brain, model = jarvis(FakeDesk("To be, or not to be.\n"))
    assert brain.instant("read this to me").spoken == "To be, or not to be." and not model.prompts
    brain, _ = jarvis(FakeDesk("مرحبا كيف حالك"))
    assert "isn't in English" in brain.instant("read this to me").text


def test_a_change_goes_in_place_and_can_be_undone():
    desk = FakeDesk("  He go to school.\n")
    brain, model = jarvis(desk, "He goes to school.")
    reply = ask(brain, "fix the grammar in this")
    assert desk.pasted == ["  He goes to school.\n"] and reply.text.startswith("Done")
    assert reply.card["text"].strip() == "He goes to school." and "He goes" not in reply.spoken
    assert brain.instant("undo that").text.startswith("Back as it was") and desk.undone == 1
    assert brain.selection._undo("undo that") is None  # once only


def test_undo_waits_for_the_right_window():
    desk = FakeDesk("He go.")
    brain, _ = jarvis(desk, "He goes.")
    ask(brain, "fix this")
    desk.window = 8
    assert "Essay - Word" in brain.instant("undo that").text and desk.undone == 0
    desk.window = 7
    brain.instant("undo that")
    assert desk.undone == 1


@pytest.mark.parametrize("meanwhile", ["window", "text", "readonly"])
def test_a_change_that_cannot_go_in_place_is_left_on_the_clipboard(meanwhile):
    desk = FakeDesk("He go.", editable=meanwhile != "readonly")

    class Slow(Model):
        def __call__(self, prompt, **kw):
            if meanwhile == "window":
                desk.window = 8
            if meanwhile == "text":
                desk.text = "something else"
            return super().__call__(prompt, **kw)

    brain, _ = jarvis(desk)
    brain.ask = Slow("He goes.")
    reply = ask(brain, "fix this")
    assert "on your clipboard" in reply.text and desk.clip == "He goes."
    assert bool(desk.pasted) == (meanwhile == "readonly")
    assert brain.selection._undo("undo that") is None


def test_no_change_and_no_answer():
    desk = FakeDesk("Fine.")
    assert "wouldn't change" in ask(jarvis(desk, "Fine.")[0], "fix this").text
    assert "came back empty" in ask(jarvis(desk, "  ")[0], "fix this").text
    assert not desk.pasted


@pytest.mark.parametrize("reply,original,new", [
    ("```\na\n```", "b", "a"), ('"a b"', "b", "a b"), ('"a" b', "b", '"a" b'), ('"a"', '"b"', '"a"'), ("<<<\na\n>>>", "b\n", "a\n"),
    ("```py\na\n```", "```py\nb\n```", "```py\na\n```")])
def test_wrappers_the_model_adds_are_dropped(reply, original, new):
    assert _only_text(reply, original) == new


def test_a_waiting_email_is_not_sent_by_a_yes_about_the_text():
    desk = FakeDesk("Mitosis.")
    brain, _ = jarvis(desk, plan(email()), "It splits. Shall I go on?")
    from jarvis.router import Decision
    brain.answer("email Abbas", Decision("pc", "test"))
    assert brain.actions.awaiting()
    ask(brain, "explain this")
    assert brain.actions.pending.parked


def test_the_open_email_is_still_what_make_this_shorter_means_with_nothing_highlighted():
    brain, _ = jarvis(FakeDesk(""), plan(email()))
    from jarvis.router import Decision
    brain.answer("email Abbas", Decision("pc", "test"))
    assert brain.instant("make this shorter") is None
    assert brain.local_route("make this shorter").reason == "changing what I was about to do"


def test_answers_about_the_text_are_not_remembered_for_other_text(tmp_path):
    cache = ResponseCache(tmp_path / "c.json")
    brain, _ = jarvis(FakeDesk("Mitosis."), "It splits.", cache=cache)
    ask(brain, "explain the highlighted text")
    assert not cache._items


def test_asking_claude_by_name():
    brain, model = jarvis(FakeDesk("Mitosis."), "It splits.")

    class Claude:
        meters = {}

        def __call__(self, prompt, **kw):
            return model(prompt)

        def read_usage(self):
            return []
    brain.services.claude = Claude()
    _, entry = respond(brain, "ask Claude to explain this")
    assert "Mitosis." in model.prompts[0] and entry["highlighted_chars"] == 8 and entry["model"].startswith("claude")


def test_an_identical_selection_in_another_tab_is_left_alone():
    desk = FakeDesk("He go.")
    s = Selection(desk)
    s.handle("Fix this")
    desk.front = lambda: (7, "Different essay - Word", desk.program)
    s.put(s.job, "He goes.")
    assert not desk.pasted


def test_undo_does_not_target_another_tab_of_the_same_window():
    desk = FakeDesk("He go.")
    s = Selection(desk)
    s.handle("Fix this")
    s.put(s.job, "He goes.")
    desk.front = lambda: (7, "A new essay - Word", desk.program)
    s.handle("Undo that")
    assert not desk.undone


def test_a_selection_changed_while_preparing_the_paste_is_left_alone():
    from jarvis.keyboard_field import Field

    class Editor(FakeDesk):
        def keyboard_field(self, front):
            return Field(front, 1, "", self.text, "")

        def paste(self, text, *, check=None):
            self.clip = text
            self.text = "Some other selection"
            if check:
                check()
            super().paste(text)

    desk = Editor("He go.")
    s = Selection(desk)
    s.handle("Fix this")
    s.put(s.job, "He goes.")
    assert not desk.pasted and desk.text == "Some other selection"


def test_selection_undo_cannot_take_back_a_newer_edit_in_the_same_box():
    from jarvis.keyboard_field import Field

    class Editor(FakeDesk):
        before = ""

        def keyboard_field(self, front):
            return Field(front, 1, self.before, self.text, "")

        def paste(self, text, *, check):
            self.clip = text
            check()
            self.before = text
            super().paste(text)

    desk = Editor("He go.")
    s = Selection(desk)
    s.handle("Fix this")
    s.put(s.job, "He goes.")
    assert s.placed
    desk.before += " My own words"
    s.handle("Undo that")
    assert not desk.undone
