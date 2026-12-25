"""Voice typing: what is said becomes text at the cursor, until "stop typing"."""
import types

import numpy as np
import pytest

from jarvis import main as jmain
from jarvis import voice_in
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.dictation import Dictation, punctuate, starts
from jarvis.hud import EventBus
from jarvis.voice_in import record_utterance

from test_actions import FakePC, runner
from test_convlog import Ask
from test_voice import FakeMic, frame_at
from test_voice_loop import talk

CFG = load_config()


class Doc(FakePC):
    """A PC whose front window is a text box, so tests can look at the text that ends up in it."""

    def __init__(self):
        super().__init__()
        self.text, self.keys = "", []

    def type_text(self, text):
        self.text += text

    def press(self, combo):
        self.keys.append(combo)
        if combo in ("enter", "shift+enter"):
            self.text += "\n"

    def tap(self, key, times=1):
        assert key == "backspace"
        self.text = self.text[:len(self.text) - times]


class Window:
    """Which window is in front, and whether the user has clicked or typed in it since."""

    def __init__(self, program="notepad.exe"):
        self.where, self.program, self.mine, self.used = 1, program, False, False

    def front(self):
        return self.where, self.program, self.mine

    def settle(self):
        self.used = False

    def touched(self):
        return self.used


def dictation(program="notepad.exe", **options):
    d = Dictation(options, Doc(), Window(program))
    d.can_hear = True
    d.handle("start typing")
    return d


def typed(*said, program="notepad.exe"):
    d = dictation(program)
    for s in said:
        d.hear(s)
    return d.pc.text


# ---------- starting ----------
@pytest.mark.parametrize("said", [
    "Start typing.", "Hey Jarvis, start typing please.", "Can you start typing for me?", "start dictation",
    "Take dictation.", "Type what I say.", "Type as I speak", "Turn on voice typing", "Dictation mode", "start typing here",
])
def test_ways_to_start(said):
    assert starts(said)


@pytest.mark.parametrize("said", [
    "type hello world", "when should I start typing my essay", "start typing faster", "what is dictation",
    "stop typing", "write an email to Omar", "I start typing and it freezes", "start the timer",
])
def test_not_a_start(said):
    assert starts(said) is None


def test_words_in_the_same_breath_are_typed():
    d = Dictation({}, Doc(), Window())
    d.can_hear = True
    d.handle("Start typing. Dear Mr Abbas,")
    assert d.on and d.pc.text == "Dear Mr Abbas,"


def test_start_in_an_app_brings_it_up_first():
    d = Dictation({}, Doc(), Window())
    d.can_hear = True
    d.handle("start typing in Word")
    assert d.on and d.pc.calls == [("switch_to", "word")]
    d.stop()
    d.handle("Open Spotify and start typing.")
    assert d.on and d.pc.calls[1:] == [("open", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify")]


def test_an_app_that_is_not_there_does_not_start_it():
    d = Dictation({}, Doc(), Window())
    d.can_hear = True
    assert "couldn't find" in d.handle("open flurble and start typing") and not d.on


def test_needs_a_microphone():
    d = Dictation({}, Doc(), Window())
    assert "microphone" in d.handle("start typing") and not d.on


# ---------- the text ----------
@pytest.mark.parametrize("said,want", [
    ("Hello there.", "Hello there."),
    ("Dear Mr Abbas comma new line thank you for the notes full stop", "Dear Mr Abbas,\nThank you for the notes."),
    ("Dear Mr Abbas, new line, thank you.", "Dear Mr Abbas,\nThank you."),
    ("First item, new line, second item.", "First item\nSecond item."),
    ("Are you coming question mark", "Are you coming?"),
    ("Are you coming? Question mark.", "Are you coming?"),
    ("That's great, exclamation mark.", "That's great!"),
    ("One. New paragraph. Two.", "One.\n\nTwo."),
    ("He said, open quote, no, close quote, and left.", 'He said "no" and left.'),
    ("The house open brackets the red one close brackets is mine.", "The house (the red one) is mine."),
    ("Hello. Period.", "Hello."),
    ("I like that one comma but not this full stop", "I like that one, but not this."),
    # As speech recognition really wrote them
    ("Dear Mr. Abbas, new line, thank you.", "Dear Mr. Abbas,\nThank you."),
    ("That is brilliant exclamation, Mark.", "That is brilliant!"),
    ("Are you coming tonight question mock?", "Are you coming tonight?"),
    ("Are you coming tonight?mock.", "Are you coming tonight?"),
    ("Milk. New lines", "Milk.\n"),
    ("One. New Paragross", "One.\n\n"),
    # The words themselves, not the marks
    ("It raises a question. Mark agreed.", "It raises a question. Mark agreed."),
    ("The Victorian period was long.", "The Victorian period was long."),
    ("It came to a full stop.", "It came to a full stop."),
    ("Put a comma there.", "Put a comma there."),
    ("Draw a new line here.", "Draw a new line here."),
    ("A comma separated list.", "A comma separated list."),
])
def test_spoken_punctuation(said, want):
    assert punctuate(said) == want


def test_pieces_are_joined_with_spaces():
    assert typed("Hello there.", "How are you?") == "Hello there. How are you?"


def test_no_space_after_a_new_line():
    assert typed("Hello.", "New line.", "How are you?") == "Hello.\nHow are you?"


def test_punctuation_said_after_a_pause_replaces_the_full_stop_that_was_guessed():
    assert typed("Are you coming.", "Question mark.") == "Are you coming?"
    assert typed("Hello.", "Comma.", "how are you?") == "Hello, how are you?"


def test_speech_recognition_is_told_what_came_before():
    d = dictation()
    assert "." in d.context()  # an example of written text, so it punctuates
    d.hear("I went to the library.")
    assert d.context() == "I went to the library."
    d.window.used = True
    d.hear("Next.")
    assert d.context() == "Next."


def test_a_pause_in_the_middle_of_a_sentence_does_not_end_it():
    assert typed("I was going to the.", "Shop yesterday.") == "I was going to the Shop yesterday."
    assert typed("I went there and.", "Then I left.") == "I went there and then I left."
    assert typed("I was thinking...", "The plan is fine.") == "I was thinking the plan is fine."
    assert typed("I bought bread.", "and some milk.") == "I bought bread and some milk."


# ---------- corrections ----------
def test_scratch_that_takes_back_the_last_piece_each_time():
    d = dictation()
    for s in ("One.", "Two.", "Three."):
        d.hear(s)
    d.hear("Scratch that.")
    assert d.pc.text == "One. Two."
    d.hear("Delete that.")
    assert d.pc.text == "One."
    d.hear("Four.")
    assert d.pc.text == "One. Four."


def test_scratch_that_in_the_same_breath():
    assert typed("See you Monday. Scratch that. See you Tuesday.") == "See you Tuesday."
    assert typed("Hi.", "Scratch that. Hello.") == "Hello."
    assert typed("Hi. See you Monday, scratch that.") == "Hi."
    assert typed("See you on Monday scratch that see you on Tuesday") == "see you on Tuesday"
    assert typed("I want to scratch that itch.") == "I want to scratch that itch."


def test_scratch_that_keeps_the_lines_before_it():
    assert typed("Milk new line eggs new line bread scratch that") == "Milk\nEggs\n"


def test_stop_typed_on_the_hud_ends_it():
    b = brain_with_doc()
    b.dictation.can_hear = True
    b.instant("start typing")
    assert b.cancel_pending() and not b.dictation.on


def test_scratch_puts_back_what_the_piece_replaced():
    assert typed("Are you coming.", "Question mark.", "scratch that") == "Are you coming."


def test_delete_the_last_word():
    assert typed("See you on Monday", "Delete the last word.", "Tuesday.") == "See you on Tuesday."


def test_scratch_with_nothing_to_take_back_says_so():
    d = dictation()
    assert d.hear("Scratch that.").say and d.pc.text == ""


@pytest.mark.parametrize("change", [{"used": True}, {"where": 2}])
def test_scratch_never_deletes_once_the_cursor_may_have_moved(change):
    d = dictation()
    d.hear("Hello.")
    vars(d.window).update(change)
    assert d.hear("Scratch that.").say and d.pc.text == "Hello."


def test_after_a_click_elsewhere_text_starts_afresh():
    d = dictation()
    d.hear("Hello.")
    d.window.used = True
    d.hear("Next.")
    assert d.pc.text == "Hello.Next."


# ---------- which window ----------
def test_new_line_does_not_send_a_chat_message():
    d = dictation("whatsapp.exe")
    d.hear("Hi new line bye.")
    assert d.pc.keys == ["shift+enter"]
    d = dictation("winword.exe")
    d.hear("Hi new line bye.")
    assert d.pc.keys == ["enter"]


def test_no_enter_in_a_terminal():
    d = dictation("WindowsTerminal.exe")
    d.hear("List my files new line now.")
    assert d.pc.keys == [] and "\n" not in d.pc.text and d.pc.text.startswith("List my files")


def test_password_managers_are_left_alone():
    d = dictation("1Password.exe")
    assert d.hear("Hello.").say and d.pc.text == ""


def test_words_said_with_jarvis_in_front_wait_for_a_click_elsewhere():
    d = dictation()
    d.window.mine = True
    assert "Click" in d.hear("Hello.").say and d.pc.text == ""
    assert not d.hear("How are you?").say  # said once is enough
    d.tick()
    assert d.pc.text == ""
    d.window.mine, d.window.where = False, 2
    d.tick()
    assert d.pc.text == "Hello. How are you?"


# ---------- stopping ----------
@pytest.mark.parametrize("said", ["Stop typing.", "Okay, stop typing please.", "Stop.", "Stop dictation", "Hey Jarvis, stop typing.",
                                  "End dictation.", "I'm done typing."])
def test_ways_to_stop(said):
    d = dictation()
    got = d.hear(said)
    assert not d.on and got.say and d.pc.text == ""


def test_stop_at_the_end_of_a_sentence_types_the_sentence():
    for said in ("See you tomorrow. Stop typing.", "See you tomorrow, stop typing."):
        d = dictation()
        d.hear(said)
        assert not d.on and d.pc.text.rstrip(".,") == "See you tomorrow"


@pytest.mark.parametrize("said", ["I told him to stop typing.", "Goodbye.", "That's all.", "The bus will stop.",
                                  "Please don't stop typing.", "Thanks."])
def test_ordinary_words_are_typed_not_obeyed(said):
    d = dictation()
    d.hear(said)
    assert d.on and d.pc.text == said


def test_hey_jarvis_ends_it_and_passes_the_request_on():
    d = dictation()
    assert d.hear("Hey Jarvis, what's the time?").request == "what's the time?"
    assert not d.on and d.pc.text == ""


def test_stops_by_itself_after_a_silence():
    now = [0.0]
    d = Dictation({"idle_seconds": 60}, Doc(), Window(), clock=lambda: now[0])
    d.can_hear = True
    d.handle("start typing")
    now[0] = 50; d.hear("Hello.")
    now[0] = 100
    assert d.tick() is None and d.on
    now[0] = 111
    assert d.tick() and not d.on


# ---------- in Jarvis ----------
def brain_with_doc():
    acts = runner()
    acts.pc = Doc()
    b = Brain(CFG, ask=Ask("no"), actions=acts)
    b.dictation.window = Window()
    return b


def test_on_without_a_config_section_and_off_when_disabled():
    raw = {k: v for k, v in CFG.raw.items() if k != "dictation"}
    assert Brain(types.SimpleNamespace(**{**vars(CFG), "raw": raw, "codex": CFG.codex, "claude": CFG.claude, "path": CFG.path}),
                 ask=Ask("x"), actions=runner()).dictation
    raw["dictation"] = {"enabled": False}
    assert not Brain(types.SimpleNamespace(**{**vars(CFG), "raw": raw, "codex": CFG.codex, "claude": CFG.claude, "path": CFG.path}),
                     ask=Ask("x"), actions=runner()).dictation


def test_start_is_instant():
    b = brain_with_doc()
    b.dictation.can_hear = True
    assert b.instant("start typing").details["local"] == "dictation" and b.dictation.on


def test_clicking_him_stops_the_typing(monkeypatch):
    acts, bus = runner(), EventBus()
    acts.pc = Doc()
    monkeypatch.setattr("jarvis.dictation._window", Window)
    said, waits, brain = talk(monkeypatch, ["start typing", "Dear Omar comma", lambda *a, **k: bus.stop_listening() and None], one_breath=[True, True], actions=acts, bus=bus)
    assert acts.pc.text.startswith("Dear Omar") and not brain.dictation.on
    assert "Done typing" in said[-1] and len(waits) == 2


def test_voice_loop_types_until_told_to_stop(monkeypatch):
    acts = runner()
    acts.pc = Doc()
    monkeypatch.setattr("jarvis.dictation._window", Window)
    said, waits, brain = talk(monkeypatch, ["start typing", "Dear Omar comma", "goodbye for now.", None, "stop typing",
                                            "what's the time"], one_breath=[True], actions=acts)
    assert acts.pc.text == "Dear Omar, goodbye for now."
    assert not brain.dictation.on
    assert len(waits) == 1  # one "Hey Jarvis" for all of it, and a follow-up after
    assert len(said) == 3   # go ahead, stopped, the time


def test_words_said_while_the_last_ones_are_typed_are_not_lost():
    loud, quiet = frame_at(0.2), frame_at(0.0)
    mic = FakeMic()
    mic.frames = lambda: iter([loud] * 5 + [quiet] * 20)
    got = record_utterance(mic, 1.2, 20, keep=True)
    assert mic.flushed == 0 and np.abs(got[:1280]).max() > 0.1


def test_words_with_nowhere_to_go_are_kept_when_he_is_told_to_stop_in_the_same_breath():
    d = dictation()
    kept = []
    d.past = types.SimpleNamespace(add=kept.append, keep=50)
    d.hear("The first part.")
    d.window.mine = True
    got = d.hear("See you tomorrow, stop typing.")
    assert not d.on and "nowhere to go" in got.say and kept == ["The first part.\nSee you tomorrow"]


def test_he_says_once_that_he_leaves_a_window_alone():
    now = [0.0]
    d = Dictation({"idle_seconds": 60}, Doc(), Window(), clock=lambda: now[0])
    d.can_hear = True
    d.handle("start typing")
    d.window.mine = True
    d.hear("Dear Mr Haddad.")
    d.window.mine, d.window.program = False, "keepass.exe"
    said = [d.tick() for _ in range(5)]
    assert [s for s in said if s] == ["I don't type into that one, sir."]
    now[0] = 100.0
    assert "nowhere to go" in d.tick() and not d.on
