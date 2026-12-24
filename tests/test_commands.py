import pytest

from jarvis.commands import classify


@pytest.mark.parametrize("said", [
    "Goodbye.", "Goodbye, Jarvis.", "goodbye jarvis", "Bye Jarvis!", "Bye-bye.", "Good night, Jarvis.",
    "Jarvis, shut down.", "Jarvis shutdown", "Shut down.", "Okay Jarvis, please shut down now.",
    "Shot down.", "Power off.", "Jarvis, power down", "Turn yourself off", "Go to sleep.",
    "Jarvis go to sleep", "That's all for today.", "Thanks Jarvis, that's all for today.",
    "Thank you, goodbye.", "See you later, Jarvis.", "Exit", "Quit.", "Stand down, Jarvis.",
    "You can shut down now.", "Time to go to sleep, Jarvis.",
    # Mishearings of the name, from real Whisper runs
    "Goodbye, Javis.", "Java's shutdown.", "JAVIS SHUT DOWN", "by JAVAS.", "by Javis", "by Jarvis.",
    "Jervis, power off.",
    # Real transcripts from the user's PC: chatter first, and "Jarvis" heard as "good boy"
    "Oh, sorry, Jarvis. Goodbye.", "Well, good boy, shut down.", "Right, okay, that's me, goodbye.",
    "Alright Jarvis, I'm off, shut down.", "Cool, thanks Jarvis, bye.",
    "Goodbye Jarvis, see you tomorrow.", "Thanks, talk to you later.",
    "Give me a- Alright nice, no not, goodbye, shut down, whatever",
    "One man? No, just you shut down, goodbye.", "No no no, I said shut down. Goodbye!",
])
def test_quit_phrases(said):
    assert classify(said) == "quit"


@pytest.mark.parametrize("said", [
    "That's all.", "That is all, thanks.", "Thanks Jarvis, that's all.", "That'll be all.",
    "No, that's all.", "Nothing else.", "No thank you.", "That's it.",
])
def test_end_conversation_phrases(said):
    assert classify(said) == "end"


@pytest.mark.parametrize("said", ["Stop.", "Stop it, Jarvis.", "Never mind.", "Be quiet.", "Okay, enough."])
def test_stop_phrases(said):
    assert classify(said) == "stop"


@pytest.mark.parametrize("said", [
    "Shut down my laptop at midnight.", "Turn off the lights.", "What does goodbye mean in French?",
    "How do I power off a Raspberry Pi?", "Thank you.", "Thanks Jarvis.", "Hey Jarvis.",
    "Power on.", "Stop the timer", "What's up?", "Write a goodbye email to my teacher",
    "I'm good, how are you?", "Buy milk", "", "Later.", "By the way, what's the time?",
    "Javascript or Python?", "By Monday please", "Close Java",
    "How do I say goodbye?", "Write an email saying goodbye", "Don't shut down",
    "Play the song goodbye", "Goodbye, shut down the computer.", "Shut down the PC, goodbye.",
    "Email Omar and tell him I can't make it tonight, sorry, goodbye.", "Translate this to French: hello, goodbye.",
    "Give me a word that means farewell, not goodbye, and use it in a sentence", "Close Word, not the browser, bye",
"What if my laptop won't shut down", "Is it rude to say bye",
])
def test_ordinary_requests_are_not_commands(said):
    assert classify(said) is None


def test_a_renamed_assistant_still_works():
    assert classify("Goodbye, Friday.", name="Friday") == "quit"
    assert classify("Fryday shut down", name="Friday") == "quit"
