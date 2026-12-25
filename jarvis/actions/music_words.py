"""What to play, taken from the user's own words, for when the model that plans won't have it.

ChatGPT's models hold on to it that playing music takes a plugin, a file or somebody's leave, whatever the prompt says and however
often they are asked. The rest of such a plan is good, so the music is added to it here.
"""
from __future__ import annotations

import re

from ..halfway import changed_mind
from . import dj
from .music import wanted

_UM = re.compile(r"\b(?:uh+|um+|er+m?|you know|i mean|i think|or something|or whatever|kind of|sort of|like(?= \d| fifteen| twenty))\b,? ?", re.I)
_PARTS = re.compile(r"\s*(?:[,;]|\band then\b|\bthen\b|\band\b|\bwhile\b)\s*", re.I)
_START = r"(?:play|put on|stick on|chuck on|whack on|bung on|throw on|blast)"
_ON = re.compile(r"(?:put|stick|chuck|whack|bung|throw|get) (?P<what>.+?) on(?: (?:spotify|quietly|loud(?:ly)?|low|now|again|in the background))*", re.I)
_JUST_MUSIC = re.compile(rf"(?:{_START} |(?:put|stick|get) )(?:me )?(?:(?:some|a bit of|the|my|a little) )?(?:music|tunes?|songs?|spotify)(?: on)?(?: (?:quietly|low|in the background|please))*", re.I)
_LIST = re.compile(r"(?:.*\b)?my (?P<what>[\w'&-]+(?: [\w'&-]+)? playlist)\b.*", re.I)
_SORT = re.compile(r"(?:my |some |the )?(?P<what>[\w ]+?) (?:stuff|music|songs|tunes|mix|vibes|beats)", re.I)
_MOOD = re.compile(r"(?:.*\b)?something (?:more |a bit )?(?P<what>\w+)(?: instead)?", re.I)
# "That Weeknd song, blinding something": Spotify's search finds it by what is left.
_EMPTY = re.compile(r"\b(?:that|this|the|a|one|song|songs|track|tune|called|something|by|some|from|of|it|goes|just)\b ?", re.I)
_NOT_IT = re.compile(r"\b(?:videos?|movie|film|episode|youtube|netflix|games?|kettle|lights?|heating|tv|telly|mode|timer|alarm|screen|display|desktop|calendar|list|volume|light|coat|shoes|chess|with me|against|again)\b", re.I)


def _of(part: str):
    from .runner import Action, quick_actions, tidy  # it needs this module

    part = tidy(part)
    if _JUST_MUSIC.fullmatch(part):
        return Action("media", "play")
    one = dj.asked(part)
    if one:
        return one
    if (quick := quick_actions(part)) and quick[0].tool == "media" and quick[0].target != "pause":
        return quick[0]
    if (m := _LIST.fullmatch(part)):
        return Action("play_music", m["what"])
    if (m := _MOOD.fullmatch(part)) and (found := dj.occasion(m["what"])):
        return Action("spotify", "mood", text=found)
    if (m := _ON.fullmatch(part)):
        what = m["what"]
    elif (m := re.fullmatch(rf"{_START} (?:me )?(?P<what>.+)", part, re.I)):
        what = m["what"]
    else:
        return None
    if _NOT_IT.search(what):
        return None
    if (m := _SORT.fullmatch(what)) and (found := dj.occasion(m["what"])):
        return Action("spotify", "mood", text=found)
    what = re.sub(r"(?: (?:quiet(?:ly)?|softly|loud(?:ly)?|low|nice and \w+|in the background))+$", "", what, flags=re.I)
    name = wanted(f"play {what}")
    if name and not re.search(r"\b(?:something|that)\b", name, re.I):
        return Action("play_music", name)
    left = " ".join(_EMPTY.sub(" ", what).split())
    return Action("play_music", left) if len(left) > 2 and len(left.split()) <= 8 else None


def music_in(said: str):
    """The one action for the music that is asked for in `said`, or None if that isn't clear."""
    if changed_mind(said):
        return None  # which of the two they meant takes a model
    whole = " ".join(_UM.sub("", said.replace("\u2019", "'")).split())
    found = [a for part in _PARTS.split(whole) if part.strip() for a in [_of(part)] if a]
    return found[0] if len(found) == 1 else None
