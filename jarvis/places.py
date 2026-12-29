"""The four labels and the exact places they mean in a request."""
import re

WORDS = {"home": "you get home", "school": "you get to school", "left home": "you leave home", "car": "you get in the car"}
PHRASES = {"home": r"i (?:get|arrive|come) home", "school": r"i (?:get to|arrive at) school",
           "left home": r"i leave home", "car": r"i get (?:in|into) (?:the|my) car"}
PLACE = "(?:" + "|".join(PHRASES.values()) + ")"


def place_of(words: str) -> str:
    return next((k for k, phrase in PHRASES.items() if re.fullmatch(phrase, words, re.I)), "")
