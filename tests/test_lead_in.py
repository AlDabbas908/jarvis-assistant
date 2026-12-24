"""What is only said before a request, and what isn't. Every request here went to a model, or nowhere, when it began with "Yo," or "All right,"."""
import pytest

from jarvis import lead_in
from jarvis import main as jmain
from together import everything, owner


@pytest.mark.parametrize("said, left", [
    ("All right, mute my mic.", "mute my mic."),
    ("Yeah, go fullscreen.", "go fullscreen."),
    ("Yo, show me my morning briefing.", "show me my morning briefing."),
    ("Hang on, can you go over it again?", "can you go over it again?"),
    ("Hold on a second, what's the time?", "what's the time?"),
    ("Alright, thank you Jarvis, can you move to my other monitor?", "can you move to my other monitor?"),
    ("Alright, well, tell it I updated you", "tell it I updated you"),
    ("Oh, wait, sorry, open Chrome", "open Chrome"),
    ("Stop my music. Stop my music.", "Stop my music."),
    ("go ahead and lock my computer", "lock my computer"),
    ("Alright then, close Chrome", "close Chrome"),
    ("Okay Jarvis pause the music", "pause the music"),
    ("Open YouTube, bro", "Open YouTube"),
    ("Take a screenshot real quick, thanks", "Take a screenshot"),
])
def test_what_is_only_said_before_it(said, left):
    assert lead_in.without(said) == left


@pytest.mark.parametrize("said", [
    "Alright.", "Yo", "Hey Friday, open Spotify", "Yo, Ultron, wake up", "right click on it", "Look up the word entropy", "like this song", "Well done", "So far so good",
    "Cool down the room", "Hold on to that thought", "Nice was where we went", "Great Expectations, who wrote it?", "Thank you for the music, play it", "oh seven nine, four five six",
    "No, no, I don't want music", "No, Abbas", "Tell Omar I'm late, bro", "Message Sara happy birthday, thank you", "Write down real quick", "bye, bye", "Just you", "wait",
    "Yes, please.", "Please do", "please don't", "Well done, sir.", "Yeah, no", "This is my friend, Jarvis",
])
def test_what_is_part_of_it(said):
    assert lead_in.without(said) == said


def test_after_a_question_yeah_may_be_the_answer():
    assert lead_in.without("Yeah, the first one", asked=True) == "Yeah, the first one" and lead_in.without("Okay, play it", asked=True) == "Okay, play it"
    assert lead_in.without("Um, yeah, at six", asked=True) == "yeah, at six"
    assert lead_in.without("Yeah, open YouTube", asked=True) == "open YouTube"


ASKED = ["mute my mic", "go full screen", "how are my IAs going?", "what's the weather?", "show me my morning briefing", "tell the Jarvis project to add a clock", "what needs me?",
         "move yourself to my other monitor", "who needs a reply?", "show me pictures of Petra", "undo that", "explain price ceilings", "note this down, buy milk", "read this page"]
SAID = ["All right, {}", "Yo, {}", "Alright, thank you Jarvis, {}", "Hang on, {}", "{0}. {0}."]


@pytest.mark.parametrize("n", range(len(ASKED)))
def test_it_makes_no_difference_to_who_takes_it(tmp_path, monkeypatch, n):
    """One way of saying it for each request, and each way several times: all of them together take a minute."""
    whose = []
    for i, said in enumerate(("{}", SAID[n % len(SAID)], SAID[(n + 2) % len(SAID)])):
        (tmp_path / str(i)).mkdir()
        brain, _ = everything(tmp_path / str(i), monkeypatch)
        whose.append(owner(brain, brain.plainly(said.format(ASKED[n]))).split(":")[0])
    assert whose[0] == whose[1] == whose[2]


def test_everything_after_it_gets_the_request_alone(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)

    class Speaker:
        last_interrupted, said = False, []

        def say(self, text, *a, **k):
            self.said.append(text)
    entry = jmain.respond(brain, Speaker(), "All right, mute my mic.")
    assert entry["local"] == "own_sound" and entry["text"] == "All right, mute my mic." and entry["plainly"] == "mute my mic."


def test_an_answer_or_his_own_words_are_left_as_they_are(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.my_notes.handle("take a note")
    assert brain.noting() and brain.plainly("Okay, buy milk") == "Okay, buy milk"


@pytest.mark.parametrize("said, alone", [("Alright", True), ("Okay, cool.", True), ("Duh", True), ("Yes.", False), ("Yeah, sure", False), ("Yeah, okay", True), ("Got it, Jarvis", True), ("Alright, so what to do first?", False), ("Nice one of those", False)])
def test_alright_gets_a_word_back_and_no_model(tmp_path, monkeypatch, said, alone):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.history.append(("pause my music", "Pausing your music, sir."))
    reply = brain.instant(said)
    assert (reply is not None and reply.details["local"] == "agreed") == alone
    if alone:
        assert len(reply.text.split()) < 14 and brain.history.last() == "Pausing your music, sir."  # "it" still means the music
        brain.history.append(("play something", "Jazz, or something louder?"))
        assert brain.instant(said) is None  # that may be an answer


@pytest.mark.parametrize("said", ["Jarvis, come back", "Yo Jarvis, come back", "All right Jarvis, take over again"])
def test_his_name_is_kept_while_ultron_is_here(tmp_path, monkeypatch, said):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.instant("wake up Ultron")
    assert brain.cast.on and brain.plainly(said) == said and brain.plainly("Yo, open Chrome") == "open Chrome"
