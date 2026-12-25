"""Which words of a sentence say what it is about. It needs no other part of him, so any may use it."""
from __future__ import annotations

import re

# Words that say nothing about what a fact is about.
SMALL = set("i i'm i've i'd i'll me my mine we we're our you your am is are was were be been a an the this that it its it's and or but so to of "
             "in on at for from with by as if do does did don't doesn't not no never have has had got get really very just too also about like "
             "any more anymore now still always usually would will can when what how because know remember said".split())


def stem(word: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            return word[:-len(end)]
    return word


def about(text: str) -> set[str]:
    """What a sentence is about: its meaningful words, less their endings."""
    words = re.findall(r"[^\W_]+(?:'[^\W_]+)?", text.lower().replace("’", "'"))
    return {stem(re.sub(r"'s$", "", w)) for w in words if w not in SMALL} - {""}
