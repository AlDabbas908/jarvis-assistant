"""What the user calls him. He may be called anything: `assistant_name: Nova` in settings.yaml, or "call yourself Nova".

Everything inside goes on knowing him as Jarvis: a hundred files look for that word in what was asked. So his chosen name
becomes "Jarvis" where words come in (heard: speech, the HUD, the phone) and "Jarvis" becomes his chosen name where they go out (said: his
voice, the HUD, the prompts of the models). Someone who hasn't renamed him never gets past the first line of either.

The product keeps its name: files, folders, the window's program and the project are Jarvis's whoever he is to the user.
"""
from __future__ import annotations

import re

from .own_name import _ASKS, _GREETING, _HEY, NAME
from .plain_words import WORDS

# Names that mean someone or something else here, or that would call another machine as well.
TAKEN = {"friday": "Friday is the other assistant here", "ultron": "Ultron is the other one here", "edith": "Edith is one of us here", "claude": "Claude is one of those who answer for me",
         "chatgpt": "ChatGPT is one of those who answer for me"}
OTHER_MACHINES = {"alexa": "an Echo", "computer": "an Echo set to that name", "echo": "an Echo set to that name", "siri": "an iPhone or a Mac", "google": "a Google speaker",
                  "cortana": "an older Windows PC", "bixby": "a Samsung phone", "gemini": "a phone with Gemini"}
# "Hey ..." in four made-up voices, for each of these: how many woke him, with ordinary talk beside it waking him never (tests/live_names.py).
TRIED = {"jarvis": 4, "nova": 4, "atlas": 4, "orion": 4, "juno": 4, "jasper": 4, "winston": 4, "oliver": 4, "max": 4, "sage": 4, "edison": 4, "echo": 4, "computer": 4,
         "aurora": 3, "sterling": 2, "athena": 1}
SUGGESTED = ("Jarvis", "Nova", "Atlas", "Orion", "Juno", "Jasper", "Winston", "Edison")
EVERYDAY = {"max", "sage", "echo", "sky", "ace", "will", "mark", "bill", "grace", "hope", "joy", "rose", "ray", "art", "buddy", "chief", "butler", "iris", "ivy", "ruby", "melody",
            "robin", "jack", "pat", "sunny", "star", "sir", "king", "queen", "boss"} | {w for w in WORDS if len(w) > 1}

_THEIRS = r"(?:in|near|for|the|a|an|of|from|at|about|on|play|called|text|message|whatsapp|email|call|ring|tell|ask|with|and|my|your|his|her)"
_AFTER = r"(?:to|back|goodbye|bye|thanks|thank you|night|morning|afternoon|evening|sorry|please|yes|no|okay|ok|hey|hi|hello|yo)"
_AFTER_ANY = r"(?:back to|(?:switch|change|go) to|goodbye|bye|thanks|thank you|night|morning|afternoon|evening|hey|hi|hello|yo)"  # where the name is a word too: "set it to max"
_OUT = re.compile(rf"(?<![\w/\\@#_-])(?<!\w\.){NAME}(?![\w/\\@_-]|\.\w|\s+(?:project|Assistant)\b)")
SHOWN = ("text", "line", "title", "label", "hint", "note", "said", "words", "message", "help", "about", "why", "button")  # what is read by people, in what the HUD is sent

_name = NAME


def name() -> str:
    return _name


def renamed() -> bool:
    return _name != NAME


def use(new: str):
    """What he is called from now on, in this program."""
    global _name
    _name = tidy(new) or NAME


def tidy(text) -> str:
    """A name as it is written: "nova" is Nova, "McCoy" stays."""
    words = re.sub(r"\s+", " ", re.sub(r"[^\w' -]", " ", str(text or "")).replace("_", " ")).strip(" '-").split()
    return " ".join(w if w[1:].lower() != w[1:] and not w.isupper() else w[:1].upper() + w[1:].lower() for w in words)


def trouble(new: str) -> str:
    """Why he can't be called that, or "". """
    got = tidy(new)
    low = got.lower()
    if not got:
        return "I didn't get a name there"
    if low in TAKEN:
        return TAKEN[low]
    if not re.fullmatch(r"[A-Za-z][A-Za-z' -]*", got):
        return "I can only listen for a name in English letters"
    if len(got.split()) > 2 or len(got) > 24:
        return "that's too long to call out"
    if len(re.sub(r"[^a-z]", "", low)) < 3:
        return "that's too short for me to pick out of a conversation"
    if low in ("hey", "you", "yes", "no", "stop", "cancel", "sir", "please", "okay", "the", "and"):
        return "I'd hear that all day long"
    return ""


def _beats(word: str) -> int:
    """About how many syllables."""
    return max(1, len(re.findall(r"[aeiouy]+", re.sub(r"(?<=[^aeiouyl])e$", "", word.lower()))))


def wakes(new: str) -> tuple[str, str]:
    """How well a name should wake him, and why: ("good" | "fair" | "poor", a few words)."""
    low = tidy(new).lower()
    if low in OTHER_MACHINES:
        return "fair", f"It would wake {OTHER_MACHINES[low]} as well."
    tried = TRIED.get(low)
    if tried is not None and tried < 3:
        return "poor", "It was often missed when it was tried."
    if low in EVERYDAY:
        return "fair", "It's also an everyday word, so say “hey” first."
    if tried is not None:
        return "good", "It was heard well when it was tried." if low != "jarvis" else "It has a wake word made just for it."
    if sum(map(_beats, low.split())) < 2:
        return "fair", "It's short, so it may be missed, or heard in other words. Two syllables or more work best."
    return "fair", "It hasn't been tried. Say “hey” first, and pick another if it's missed."


# ---------- the way in ----------
def _written(who: str) -> str:
    return r"[\s-]+".join(map(re.escape, who.split()))


def _nearly(heard: str) -> bool:
    from .notes import _similar

    return heard.lower() not in WORDS and _similar(heard, _name) >= 0.65


def heard(text: str, called: bool = False) -> str:
    """What someone said or typed, with "Jarvis" wherever they mean him. called: it is known to begin with his name."""
    if _name == NAME or not text:
        return text
    text = re.sub(rf"\b{NAME}\b", NAME.upper(), text, flags=re.I)  # the one from the films, so that said() leaves him alone
    own = _written(_name)
    hey = rf"(?:(?:{_HEY}|{_GREETING})\W+)*"
    first = re.match(rf"(?P<front>\W*(?P<hey>{hey})){own}(?P<of>['’]s)?\b(?P<after>\W*)(?P<rest>.*)", text, re.I | re.S)
    if first and not first["of"] and (called or _name.lower() not in EVERYDAY or first["hey"] or not first["rest"] or re.search(r"[,.!?:;]", first["after"])
                                      or _ASKS.match(first["rest"].lower())):
        text = first["front"] + NAME + first["after"] + first["rest"]
    elif called:
        n = len(_name.split())
        near = re.match(rf"(?P<front>\W*{hey})(?P<name>[\w'’-]+(?:\s+[\w'’-]+){{{n - 1}}})(?P<rest>.*)", text, re.I | re.S)
        if near and _nearly(near["name"]):
            text = near["front"] + NAME + near["rest"]
    after = _AFTER_ANY if _name.lower() in EVERYDAY else _AFTER
    text = re.sub(rf"(?P<before>\w\s*[,;]\s*|\b{after}\s+){own}(?=\W*$|\s*[,.!?])", lambda m: m["before"] + NAME, text, flags=re.I)
    if _name.lower() in EVERYDAY:
        return text

    def him(m: re.Match) -> str:
        before, after = text[:m.start()], text[m.end():]
        if re.search(rf"\b{_THEIRS}\s+$", before, re.I) and not re.match(r"['’]s\b", after) or re.search(r"\w\s+$", before) and re.search(r"\b[A-Z]\w+\s+$", before) and before.strip().count(" "):
            return m[0]  # "in Nova Scotia", "text Nova", "Villa Nova"
        return m[0] if re.match(r"\s+[A-Z][a-z]", after) else NAME
    return re.sub(rf"\b{own}\b", him, text, flags=re.I)


# ---------- the way out ----------
def said(text: str) -> str:
    """Something of his own, or a prompt, with the name the user knows him by."""
    return text if _name == NAME or not text else _OUT.sub(_name, text)


def shown(data):
    """The same for what is sent to be drawn: every piece of it that people read."""
    if _name == NAME:
        return data
    if isinstance(data, dict):
        return {k: said(v) if k in SHOWN and isinstance(v, str) else shown(v) if isinstance(v, (dict, list)) else v for k, v in data.items()}
    return [shown(v) for v in data] if isinstance(data, list) else data
