"""Changing your mind in the middle of a request."""
import pytest

from jarvis.halfway import changed_mind


@pytest.mark.parametrize("said", [
    "remind me tomorrow at five, wait no I've got training, make it eight, to do my econ", "play Drake, no actually Fairuz", "play Drake no wait play Fairuz",
    "play Drake I mean Fairuz", "play some Drake, actually never mind", "search YouTube for cats, no, dogs", "search for flights to Rome, I mean Milan",
    "what's the weather in London, no, Paris", "text Sam on WhatsApp that I'm outside, no, inside", "text Sam that padel is at six, no, seven",
    "text Sam saying I'm outside, actually never mind", "tell Sam that I can't come, sorry, that I can come", "remember that my locker code is 4512, no, 4521",
    "start a 45 minute chemistry session, no, physics", "remind me to call mum, no, dad, at nine tomorrow", "set a timer for ten minutes no make it twenty",
    "Set the volume to 30. No, wait. 20.", "open Word, or rather Excel", "put gym in for Sunday at five no wait six", "okay so open Chrome, actually don't"])
def test_a_change_of_mind_is_noticed(said):
    assert changed_mind(said)


@pytest.mark.parametrize("said", [
    "remind me tomorrow at five to do my econ", "play No Role Modelz", "play Sorry by Justin Bieber", "play Never Mind", "play Hold On by Drake", "text Sam that there's no milk",
    "text mum that I'm sorry", "text Sam that I actually like it", "no, make it six", "actually make it two hours", "No, I meant Abbas", "I mean the red one", "sorry, play Drake",
    "wait, what time is it", "you know what I mean", "do you know what I mean by that", "what does it mean", "never mind", "no", "no thanks", "is there no school tomorrow",
    "how do I say sorry in French", "oh, sorry, could you open Chrome for me real quick?", "what do you actually do", "set the volume to twenty", "what did you mean, sir?"])
def test_an_ordinary_request_is_not(said):
    assert not changed_mind(said)


def test_a_correction_that_is_spoken_of_is_no_change_of_mind():
    assert not changed_mind("Forget the correction about the orals")
    assert changed_mind("set a timer for five, correction, six minutes")
