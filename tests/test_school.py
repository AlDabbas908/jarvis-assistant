import pytest

from jarvis.main import _hotwords
from jarvis.school import fix_levels


@pytest.mark.parametrize("heard, meant", [
    # The first two are from real logs.
    ("Just congratulate him on getting a 7 in Chemistry at Shell.", "Just congratulate him on getting a 7 in Chemistry HL."),
    ("congratulating him on getting a 7 in chemistry at CHAD", "congratulating him on getting a 7 in chemistry HL"),
    ("congratulating him on getting a 7 in Chemistry at Jal.", "congratulating him on getting a 7 in Chemistry HL."),
    ("it currently says Hadd, I meant H-L.", "it currently says Hadd, I meant HL."),
    ("my chemistry at jail exam", "my chemistry HL exam"),
    ("a 6 in Physics at cell", "a 6 in Physics HL"),
    # What Whisper made of synthesised speech.
    ("getting a 7 in chemistry 8 shell", "getting a 7 in chemistry HL"),
    ("getting a 7 in Chemistry, 8-shell.", "getting a 7 in Chemistry HL."),
    ("I take Math AASL", "I take Math AA SL"),
    ("When is my Physics Shell exam?", "When is my Physics HL exam?"),
    ("Is Math AA S.L. hard?", "Is Math AA SL hard?"),
    ("My economics H L paper", "My economics HL paper"),
    ("I take H.L. Physics", "I take HL Physics"),
    ("English A at Shell and maths s l", "English A HL and maths SL"),
])
def test_misheard_levels_are_fixed(heard, meant):
    assert fix_levels(heard) == meant


@pytest.mark.parametrize("text", [
    "I meant Chemistry HL as in higher level", "Meet me at Shell", "Open the shell", "Text Chad about chemistry",
    "Explain the chemistry shell model", "What is an electron shell in chemistry?", "He got a job in chemistry at Shell",
    "Biology at cell level", "After chemistry, at Shell, call me", "I have 8 shells",
    "He got a 7 in chemistry at school", "We have physics at Hall B", "I got a 7 in biology at last", "She studies economics at Hull",
    "He got a 7 in physics at UCL", "I did a 7 in chemistry at all my schools", "I have physics at Chad's house", "Physics is hard as hell", "Send Haddad the physics slides",
])
def test_ordinary_sentences_are_left_alone(text):
    assert fix_levels(text) == text


def test_a_real_chad_is_left_alone():
    assert fix_levels("I met him in physics at Chad", ["Chad Haddad"]) == "I met him in physics at Chad"


def test_speech_recognition_listens_for_the_levels():
    assert _hotwords("Jarvis", None)() == "Jarvis, Toddle, padel, IB, HL, SL"


@pytest.mark.parametrize("said", ["Cancelled.", "Muted", "Every day starts with some morning breathing.", "Vol. 2", "He held on to the handset"])
def test_what_is_dictated_is_not_taken_for_a_command(said):
    import types

    from jarvis.main import _put_right

    assert _put_right(said, None, types.SimpleNamespace(heard_names=None, tongues=types.SimpleNamespace(foreign=lambda text: False)), None, dictating=True) == said
