"""Every usual way of answering "Shall I send it?" and "Shut down the PC?", as people say it and as it is misheard.
A wrong yes is worse than a missed one: nothing here that isn't a yes may ever send. Nothing real is sent by these tests."""
import threading

import numpy as np
import pytest
import test_voice_loop
from test_misheard_yes import asking, sent
from test_my_voice import loop
from test_voice_loop import talk

from jarvis.actions.runner import confirm_reply
from jarvis.actions.yes_no import ends_with, firmly, half_heard, refuses

YES = [
    "yes", "Yes, send it.", "Send it.", "send", "yeah send it", "yep", "yup send it", "Yes, please.", "please do", "do it", "go ahead", "go for it",
    "sure", "sure thing", "yes sir", "yes, send it, Jarvis", "Yes, send it now.", "Yeah, go ahead and send it.", "Yes, you can send it.",
    "You can send it.", "You can send that.", "yes send that", "send that", "send it off", "Yes, send it off.", "send it over", "fire away",
    "ship it", "yes, that's fine", "that's fine", "that's fine, send it", "it's fine", "that's good", "that's good, send it", "looks good",
    "looks good to me, send it", "all good", "all good, send it", "good to go", "yes, that's good to go", "Yes, I want you to send it.",
    "I want you to send it", "Yes, I'd like you to send it", "Yes, please send it", "please send it", "Can you send it?", "Yes, can you send it",
    "could you send it please", "send the message", "send the email", "yes send the message", "yes send him that", "send it to him",
    "yes, send it to him", "Yes, send it to her.", "Yes, send it to them", "yes, send her the message", "Yes, send that to him", "Yes yes yes",
    "yes yes send it", "Yes, send it, please.", "yes. Send it. Thanks", "yes, it's good", "Yeah it's good, send it", "Yes, that's perfect, send it.",
    "I said yes", "I said send it", "I said yes, send it", "yes I said send it", "Jarvis, yes, send it", "Hey Jarvis, yes, send it", "Jarvis send it",
    "bro send it", "yes bro send it", "yes man", "yes bro", "just send it", "Yes just send it", "okay just send it already", "Yeah, send it already",
    "yes, send it as it is", "send it as is", "yes as it is", "send it like that", "yes, send it like that", "send it like this", "yeah that works",
    "that works", "that'll do", "yes that's right", "that's right", "that's correct", "correct", "yes, it is", "yes, it's correct", "yes do that",
    "do that", "yes, do it now", "yes, let's do it", "let's send it", "of course", "absolutely", "definitely", "certainly", "affirmative", "aye",
    "ya", "yah", "yea", "ye", "yessir", "yep, send it", "Yes, go on", "go on then", "go on, send it", "okay", "okay send it", "ok", "alright send it",
    "alright then, send it", "right, send it", "fine, send it", "perfect", "great, send it", "yes, I'm sure", "I'm sure", "yes I am", "Yes, I do",
    "yes, confirmed", "confirm", "I confirm", "sounds good", "sounds good, send it", "Yes, send it, sir", "Yes, send this", "send this", "send them",
    "yes, send them", "send it now", "Yes, sent.", "Yes. Sent it.", "yes, send it. Yes.", "Yes, send it. Send it.", "send it, send it", "yes, send",
]
# Could be a yes or nothing at all, so he asks again in three words.
PERHAPS = [
    "please", "let's go", "yes, let's go", "why not", "indeed", "uh-huh", "mm-hmm", "mhm", "yes ma'am", "go on", "alright", "fine", "I do",
]
NO = [
    "no", "nope", "nah", "no thanks", "no thank you", "don't", "don't send it", "do not send it", "no don't send it", "no, not yet", "not yet",
    "not now", "wait", "hold on", "hang on", "wait, don't send it", "stop", "cancel", "cancel it", "cancel that", "never mind", "forget it",
    "leave it", "no leave it", "leave it for now", "no, wait", "actually no", "actually, don't", "actually don't send it", "I don't want to send it",
    "I don't want you to send it", "don't send that", "please don't send it", "please don't", "no no no", "yeah no", "yes no wait",
    "yes, actually no", "I said no", "I said don't send it", "no I'll do it myself", "not that one", "hold off", "hold off on that", "discard it",
    "delete it", "scrap it", "scrap that", "bin it", "absolutely not", "definitely not", "of course not", "certainly not", "sure, but not now",
    "later", "maybe later", "not today", "I'll send it myself", "I'll send it later", "yes, but don't send it yet", "you can't send it",
    "don't you dare", "never", "never send it", "okay but not now", "send it? no", "okay cancel",
]
# Neither: a change, a question or a doubt.
NEITHER = [
    "actually wait", "yes actually wait", "send it later", "yes, send it later", "yes, send it tomorrow", "do you think I should send it?",
    "should I send it?", "did you send it?", "I'm not sure", "not sure", "I don't know", "let me think", "let me see it first",
    "yes, let me see it first", "can I see it first", "read it again", "read it to me", "no, send it to Omar", "send it to Sarah",
    "yes send it to my mom", "send it as a WhatsApp", "send it by email instead", "yes send it to him at 5", "yes if it's correct", "you sent it",
    "who is it to", "send it back", "send it to the printer", "send me it", "yes send it without the last line", "sorry what", "what", "was it sent",
    "have you sent it",
]
# From the user's PC on the evening of 2026-12-23, when talking over him, and the real recogniser given computer voices there.
GARBLED = ["Seddat.", "Sandit", "Zendit", "Sendit, ", "Yes, Shandir.", "Yes, Senate, uh"]
MISHEARD = ["Yeah, I send it", "Yes, Senator", "Yes, send in", "Yes, and it.", "Shall I send it? Yes, send it."]
# "Don't send it" with its start lost under his voice. These must not be tidied into a yes.
NEARLY = ["I'll send it.", "We'll send it.", "Join. Send it.", "Shillam, Send It!", "She will send it there.", "You will send it."]
HIMSELF = ["Shall I send it?", "display shall I send it.", "The rest is on your display. Shall I send it?", "So I send it.", "until I send it.", "Can I send it?"]


@pytest.mark.parametrize("said", YES + MISHEARD)
def test_yes_sends(said):
    r = asking()
    assert "Sent" in r.answer_pending(said) and sent(r)


@pytest.mark.parametrize("said", PERHAPS + GARBLED)
def test_perhaps_is_asked_again(said):
    r = asking()
    assert r.answer_pending(said) == "Yes or no, sir?" and not sent(r) and r.awaiting()
    assert "Sent" in r.answer_pending("yeah") and sent(r)


@pytest.mark.parametrize("said", NO)
def test_no_leaves_it(said):
    r = asking()
    assert r.answer_pending(said) and not sent(r) and not r.awaiting()


@pytest.mark.parametrize("said", NEITHER + NEARLY + HIMSELF)
def test_nothing_else_sends(said):
    r = asking()
    r.outlook.show_draft = lambda: False
    r.answer_pending(said)
    assert not sent(r)


@pytest.mark.parametrize("said", NO + ["okay, go away", "okay, about that", "yes, on second thoughts no", "alright, leave it"])
def test_no_answers_other_questions_too(said):
    assert confirm_reply(said, False, "Shut down the PC?") != "yes"


@pytest.mark.parametrize("said", ["wait a second", "Hold on a minute.", "just a moment", "okay, one second", "give me a minute please"])
def test_a_moment_is_a_no_and_no_change(said):
    assert confirm_reply(said, True) == confirm_reply(said, False, "Close Word?") == "no"
    assert confirm_reply("wait a second, change the subject", True) == "change"


@pytest.mark.parametrize("said", ["no, 9", "no, 9 o'clock", "yes, at 5"])
def test_a_number_is_a_change(said):
    assert confirm_reply(said, False, "Move padel to 8?") == "change"


@pytest.mark.parametrize("said", ["send it at 6", "yes, send it at six", "send it tonight", "yes, send it on Monday", "send it in an hour", "Yes, send it tomorrow",
                                  "send it later", "yes, send it at noon"])
def test_a_time_is_never_a_plain_yes(said):
    assert confirm_reply(said, True) == "change"


@pytest.mark.parametrize("said", ["what's the time?", "play some Drake", "open Spotify", "tell me about Rome", "what", "hello"])
def test_requests_are_not_taken_for_half_an_answer(said):
    assert not half_heard(said)


def test_a_yes_in_words_or_not():
    assert firmly("Yes, send it.") and firmly("Yeah, go ahead") and firmly("Shall I send it? Yeah, send it.")
    assert not any(firmly(t) for t in ("Send it.", "Yes.", "Okay", "Hmm, it looks good.", "Yes, don't send it", "Shall I send it?"))
    assert refuses("Shall I send it? Don't send it.") and refuses("Not yet") and not refuses("Shall I send it? Yes, send it.")


# ---------- in the voice loop ----------
ASKED = "The draft is open on screen. Shall I send it?"


def waiting():
    r = asking()
    r.pending.question = ASKED
    return r


def spoken(monkeypatch, heard, plain="", cut=False, over=None, r=None, **kw):
    """What he says to `heard`, with an email waiting. cut: it is said over the question, which he has just begun."""
    r = r or waiting()
    if cut:
        real = test_voice_loop.Voice.__init__

        def init(self):
            real(self)
            self.recent = [over or ASKED.split(". ")[1]]
        monkeypatch.setattr(test_voice_loop.Voice, "__init__", init)
        kw |= {"cut_at": "online"}
    said, _, brain = talk(monkeypatch, heard, one_breath=() if cut else [True], actions=r, plain=plain, **kw)
    return said, r, brain


def test_a_garbled_yes_is_listened_to_again_and_sent(monkeypatch):
    said, r, _ = spoken(monkeypatch, ["Yaasendit!"], plain="Yes, send it.")
    assert sent(r) and "Sent" in said[-1]


@pytest.mark.parametrize("first, again", [("Zendit.", "Send it."), ("Seddat.", "Seddat."), ("Yes, Sunday.", ""), ("Al-Zahd,", "Yeah."), ("Fendi,", "Send it.")])
def test_what_stays_unclear_is_asked_again(monkeypatch, first, again):
    said, r, _ = spoken(monkeypatch, [first], plain=again)
    assert not sent(r) and said == ["Yes or no, sir?"] and r.awaiting()


def test_and_then_a_yes_sends_it(monkeypatch):
    said, r, _ = spoken(monkeypatch, ["Seddat.", "yes"], plain="Seddat.")
    assert said[0] == "Yes or no, sir?" and "Sent" in said[1] and sent(r)


def test_a_no_heard_the_second_time_counts(monkeypatch):
    said, r, _ = spoken(monkeypatch, ["Dawn Sandit"], plain="Don't send it.")
    assert not sent(r) and not r.awaiting()


def test_another_request_is_still_one(monkeypatch):
    said, r, _ = spoken(monkeypatch, ["tell me about rome"], plain="tell me about rome")
    assert said == [test_voice_loop.ANSWER] and not sent(r)


def test_yes_send_it_over_the_question_is_not_taken_for_his_own_voice(monkeypatch):
    said, r, _ = spoken(monkeypatch, ["Yes, send it."], plain="Yes, send it.", cut=True)
    assert sent(r)


@pytest.mark.parametrize("heard, plain", [("Send it.", "Send it."), ("Yes, send it.", "Shall I send it?"), ("Yes, send it.", "")])
def test_what_may_be_his_own_voice_is_asked_again(monkeypatch, heard, plain):
    said, r, _ = spoken(monkeypatch, [heard], plain=plain, cut=True)
    assert not sent(r) and said == ["Yes or no, sir?"]


@pytest.mark.parametrize("heard, plain, sends", [("Send it.", "I'm late. Don't send it.", False), ("Yes.", "Shall I send it? Not yet.", False),
                                                ("Send it.", "Now send it.", False), ("Yes", "I'm late.", False), ("Send it.", "", False),
                                                ("Send it.", "I'm late. Send it.", True), ("Yes.", "Yes.", True)])
def test_the_start_of_an_answer_over_his_voice_is_checked_for_a_no(monkeypatch, heard, plain, sends):
    said, r, _ = spoken(monkeypatch, [heard], plain=plain, cut=True, over="I'm late.")
    assert sent(r) is sends and ("Yes or no, sir?" in said) is not sends


def test_the_same_yes_with_his_voice_before_it():
    assert ends_with("about the trip go ahead", "Go ahead!") and ends_with("about the trip. Shall I send it? Yes.", "Yeah.") and ends_with("the trip. Yes, send it.", "Send it.")
    assert not any(ends_with(w, "Send it.") for w in ("about the trip. Shall I send it?", "Now send it.", "Don't send it.", "the trip yes", ""))
    assert not ends_with("the trip. Not yet.", "Yes.") and not ends_with("about the trip.", "Yes.")


@pytest.mark.parametrize("whole, sends", [("the trip. Yes, send it.", True), ("the trip. Don't send it.", False), ("Shall I say? Yeah.", False)])
def test_an_unclear_answer_is_looked_for_a_second_earlier(whole, sends):
    from test_voice_loop import CFG, Ask

    from jarvis.brain import Brain
    from jarvis.main import _heard_again

    brain = Brain(CFG, ask=Ask("no"), actions=waiting())

    class Ears:
        def plain(self, audio):
            return whole if len(audio) > 100 else "Al-Yed,"
    got = _heard_again("Al-Yed,", np.zeros(100, np.float32), brain, Ears(), [np.zeros(1280, np.int16)])
    assert got == ("Yes, send it." if sends else None)


def test_what_came_before_a_cut_in_is_kept():
    from test_voice import FakeMic, frame_at

    from jarvis.voice_in import BargeIn

    class Quiet:
        def add_tap(self, tap): pass
        def interrupt(self): pass
    mic = FakeMic()
    mic.add_tap = lambda tap: None
    mic.lock = threading.Lock()
    b = BargeIn(mic, Quiet())
    frames = [frame_at(i / 100) for i in range(12)]
    b._lead.extend(frames)
    b._fire()
    assert len(b.before) == 6 and len(b.take()) == 6 and b.before[0] is frames[0]


def test_hearing_only_himself_does_nothing(monkeypatch):
    said, r, _ = spoken(monkeypatch, ["Shall I send it?"], plain="Shall I send it?", cut=True)
    assert not sent(r) and r.awaiting() and "Yes or no, sir?" not in said


def test_an_answer_in_a_voice_he_doubts_is_never_dropped_in_silence(monkeypatch):
    r = waiting()
    out, _, _, v = loop(monkeypatch, ["Yes, Sunday.", "yes, please send it now"], ["me", "other"], one_breath=[True], actions=r)
    assert not sent(r) and "didn't sound like you" in out[-1]


def test_and_its_me_sends_it(monkeypatch):
    r = waiting()
    out, _, _, v = loop(monkeypatch, ["yes, please send it now", "it's me"], ["other", "short"], one_breath=[True], actions=r)
    assert sent(r)


def test_a_yes_to_a_question_about_a_message_from_before_says_which(monkeypatch):
    from test_voice_loop import CFG, Ask

    from jarvis.brain import Brain

    r = waiting()
    brain = Brain(CFG, ask=Ask("I could write to Sarah as well. Shall I send it?"), actions=r)
    r.pending.parked = True
    brain.history.append(("write to Sarah", "I could write to Sarah as well. Shall I send it?"))
    assert brain.instant("yes").text == ASKED and not sent(r)
    assert "Sent" in brain.instant("yes").text and sent(r)


@pytest.mark.parametrize("said, sends", [("Friday, yes, send it", True), ("Jarvis, yes, send it", True), ("yeah Jarvis, go ahead", True), ("Jarvis, no", False),
                                         ("Friday, don't send it", False), ("أرسله", True), ("نعم", True), ("أيوه ابعثها", True), ("لا", False), ("لا ترسلها", False), ("لا تبعثها", False)])
def test_by_name_and_in_arabic(said, sends):
    from test_voice_loop import CFG, Ask

    from jarvis.brain import Brain

    r = waiting()
    brain = Brain(CFG, ask=Ask("I can't help with that."), actions=r)
    if said.startswith("Friday"):
        brain.cast.handle("Hey Friday")
    assert brain.instant(brain.tongues.quickly(said))
    assert sent(r) is sends and not r.awaiting()
