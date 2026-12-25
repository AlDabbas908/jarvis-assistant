"""Control phrases recognised on the PC, before anything goes to a model.

classify(text) returns one of:
- "quit": close Jarvis ("Jarvis, shut down", "goodbye", "power off", "go to sleep").
- "end":  end this conversation, go back to waiting for "Hey Jarvis" ("that's all").
- "stop": stop talking, nothing else ("stop", "never mind", "quiet").
- None:   a normal request.

Speech recognition adds punctuation, capitals and filler ("Okay, Jarvis, shut down
now, please."), and sometimes mishears a word ("shot down"). So the text is
normalised first, filler words are dropped, and a short utterance may match a
phrase approximately. A phrase must be the whole request: "shut down my laptop"
or "what does goodbye mean in French" are ordinary requests, not commands.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .mac import heard

QUIT = [
    "shut down", "shutdown", "shut yourself down", "shut it down", "power off", "power down",
    "turn off", "turn yourself off", "switch off", "go to sleep", "sleep", "sleep tight", "sleep well", "goodbye", "good bye",
    "bye", "bye bye", "goodnight", "good night", "see you", "see you later", "see ya",
    "see you tomorrow", "see you soon", "see you in the morning", "talk to you later", "talk later",
    "catch you later", "until tomorrow", "speak tomorrow", "night night",
    "exit", "quit", "sign off", "log off", "offline", "go offline", "deactivate",
    "that's all for today", "that's it for today", "that's all for now", "done for today",
    "i'm done for today", "we're done for today", "end program", "stand down", "dismissed",
    "close yourself", "close yourself down", "quit yourself", "shut yourself off", "switch yourself off", "put yourself to sleep",
]
END = [
    "that's all", "that will be all", "that's it", "that's everything", "nothing else",
    "no that's all", "we're done", "i'm done", "no thanks", "no thank you",
    "nope", "that's fine",
]
STOP = [
    "stop", "stop it", "stop talking", "be quiet", "quiet", "shush", "shh", "hush", "silence",
    "enough", "that's enough", "never mind", "nevermind", "forget it", "cancel", "hold on",
    "wait",
]

# Words that carry no meaning in a command: "Okay Jarvis, please shut down now, sir".
FILLER = {
    "hey", "hi", "ok", "okay", "alright", "right", "so", "well", "um", "uh", "erm", "hmm",
    "oh", "please", "now", "then", "jarvis", "sir", "mate", "buddy", "thanks", "thank", "you",
    "cheers", "yeah", "yes", "just", "for", "me", "can", "could", "would", "will", "go", "ahead",
    "sorry", "actually", "anyway", "anyways", "good", "great", "cool", "nice", "perfect",
    "and", "time", "to", "it's", "its", "you're", "free", "lets", "let's",
}
# Words that keep their meaning even though they are in FILLER, when a phrase needs them.
_CONTRACTIONS = {"that is": "that's", "that'll": "that will", "i am": "i'm", "we are": "we're",
                 "it is": "it's", "good bye": "goodbye", "bye-bye": "bye bye", "shut-down": "shut down"}


def normalise(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = re.sub(r"[^a-z' ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" '")
    for a, b in _CONTRACTIONS.items():
        t = re.sub(rf"\b{a}\b", b, t)
    return t


def _is_name(word: str, name: str) -> bool:
    """Whisper often mishears the assistant's name: "Javis", "Java's", "Jervis"."""
    w = word.strip("'")
    if w == name or w.rstrip("s") == name:
        return True
    return (len(w) >= 3 and w[0] == name[0] and SequenceMatcher(None, w, name).ratio() >= 0.6)


def _strip_filler(words: list[str], keep: set[str], name: str = "jarvis") -> list[str]:
    return [w for w in words if (w not in FILLER and not _is_name(w, name)) or w in keep]


def _matches(words: list[str], phrase: str, name: str = "jarvis") -> bool:
    """True if `words`, minus filler, is `phrase` (exactly, or nearly for short phrases)."""
    pwords = phrase.split()
    core = _strip_filler(words, keep=set(pwords), name=name)
    if not core:
        return False
    said = " ".join(core)
    if said == phrase:
        return True
    # Near miss from speech recognition ("shot down", "power of"): same number of words,
    # short words exact, longer ones nearly the same. Keeps "power on" from meaning "power off".
    # A phrase of one word has nothing else to vouch for it, so it must be all but exact: "next" is
    # as near to "exit" as "shot" is to "shut", and so are "tonight" to "goodnight" and "what" to "wait".
    if len(core) == len(pwords) == 1:
        return len(phrase) > 5 and SequenceMatcher(None, core[0], phrase).ratio() >= 0.9
    if len(core) == len(pwords) <= 4 and phrase != "night night" and not {"file", "files", "something", "anything"} & set(core):  # "night light" is a setting, and "delete that file" isn't "that's fine", nor "something else" "nothing else"
        return all(a == b or (len(b) > 3 and SequenceMatcher(None, a, b).ratio() >= 0.75)
                   for a, b in zip(core, pwords))
    return False


# If any of these is in the utterance, a quit/end phrase at its end is part of a request
# ("how do I say goodbye", "write an email saying goodbye", "don't shut down").
BLOCKERS = {
    "how", "what", "why", "when", "where", "who", "which", "does", "do", "did", "is", "are",
    "say", "says", "saying", "mean", "means", "write", "email", "send", "tell", "text", "message",
    "don't", "dont", "not", "never", "my", "the", "a", "an", "if", "should", "song", "play",
    "translate", "spell", "word", "called", "type",
}
# Small words that also turn up in mumbling ("give me a... no, not... goodbye, shut down").
WEAK_BLOCKERS = {"my", "the", "a", "an", "not", "never", "don't", "dont", "is", "are", "do", "if", "should"}
# Said on its own, between pauses, one of these is a goodbye however long the run-up was.
PARTING = ["shut down", "shutdown", "shut yourself down", "power off", "power down", "goodbye", "bye",
           "bye bye", "goodnight", "good night", "see you later", "see you tomorrow", "sleep tight", "sleep well"]
TRAILING = {"whatever", "man", "bro", "dude", "though", "come", "on", "already", "seriously", "jesus", "god"}
# The computer itself, which is a different thing to shut down.
# "Now play some Drake on this computer", said by someone who has two that he works on. Not of a search, which may be for files.
_HERE = re.compile(r"(?:now |then |and )*((?:open|launch|start|close|quit|play|put on|pause|resume|skip|turn|mute)\b.+?) (?:(?:over )?here )?on this (?:pc|computer|laptop|machine|one)", re.IGNORECASE)


def without_here(text: str) -> str:
    m = _HERE.fullmatch(text.strip(" .!?"))
    return m[1] if m else text


THE_PC = re.compile(r"\b(pc|computer|laptop|machine|windows|desktop|system)\b", re.IGNORECASE)
# "Shut down the PC?" "No, just you."
_JUST_YOU = re.compile(r"\b(just|only|mean|meant|not the (pc|computer|laptop)|no) (you|yourself|jarvis)\b")
# "... and open Spotify", "... then lock the PC": a second step, so a shortcut for one thing would lose it.
ANOTHER_STEP = re.compile(r"\b(then|and (also |please )?(open|launch|start|close|play|pause|mute|unmute|turn|set|lock|email|"
                          r"e-mail|send|reply|draft|write|type|remind|add|put|show|read|check|tell|search|google|switch|go to|"
                          r"take a|restart|shut|quiz me))\b", re.IGNORECASE)
# The same where words are taken as they come (a reminder, a message, a note): there a second thing would end up inside the first.
ONE_MORE = re.compile(ANOTHER_STEP.pattern + r"|\band (?:also |then |please )*(?:text|message|whatsapp|ask|wake|call off|cancel|stop|skip|make me|give me|let|"
                      r"what|what's|when|when's|where|where's|who|who's|how|how's|is there|are there|do i|am i|have i)\b|\b(?:and also|also),? (?:what|when|where|who|how|is|are|do|am|have)\b", re.IGNORECASE)
TAIL_WORDS = 7  # only short utterances count, so a real request isn't mistaken for a command


def _ends_with(words: list[str], phrase: str, name: str) -> bool:
    """True if a short utterance ends with `phrase`, after whatever chatter came first.

    Real speech has a run-up and mishearings before the command: "Oh, sorry, Jarvis.
    Goodbye." or "Well, good boy, shut down." (Jarvis heard as "good boy").
    """
    pwords = phrase.split()
    if len(words) > TAIL_WORDS or len(words) <= len(pwords):
        return False
    head, tail = words[:-len(pwords)], words[-len(pwords):]
    if any(w in BLOCKERS or w in ("cancel", "abort", "schedule", "stop", "light", "lights") for w in head):  # "cancel shutdown"
        return False
    return _matches(tail, phrase, name)


def _parting(text: str, name: str) -> bool:
    """A longer, rambling goodbye: "One man? No, just you shut down, goodbye."

    The text is cut at its punctuation, and the last piece must be a goodbye by itself. One is
    enough after ordinary chatter; with small words like "a" or "not" before it, it takes two."""
    if THE_PC.search(text):
        return False
    clauses = [normalise(c).split() for c in re.split(r"[.,!?;:\u2026\u2014-]+", text)]
    clauses = [c for c in clauses if c and not all(w in TRAILING for w in c)]
    said = [w for c in clauses for w in c]
    if not clauses or len(said) > 20 or any(w in BLOCKERS - WEAK_BLOCKERS for w in said):
        return False
    partings = 0
    while clauses and any(_matches(clauses[-1], p, name) for p in PARTING):
        partings += 1
        clauses.pop()
    return partings > 1 or (partings == 1 and not any(w in BLOCKERS for c in clauses for w in c))


def means_jarvis(text: str) -> bool:
    """Answering "Shut down the PC?" with "no, just you"."""
    said = normalise(text)
    return len(said.split()) <= 10 and bool(_JUST_YOU.search(said) or said in ("you", "yourself", "you jarvis"))


def _close_him(words: list[str], name: str) -> bool:
    """"Close Jarvis". The name has to be clear: "close Java" is about another program."""
    said = [w for w in words if w not in FILLER or w == name]
    return len(said) == 2 and said[0] in ("close", "quit", "exit") and SequenceMatcher(None, said[1], name).ratio() >= 0.75


_SHUSH = re.compile(r"\W*(?:s+h{2,}|s{3,}h*)(?:\W+(?:s+h+|s{3,}h*))*\W*(?:jarvis\W*)?", re.I)  # however long it is written


def classify(text: str, name: str = "Jarvis") -> str | None:
    """name: the assistant's name, ignored as filler along with its common mishearings."""
    if _SHUSH.fullmatch(text):
        return "stop"
    text = heard(text)
    name = normalise(name or "jarvis").replace(" ", "") or "jarvis"
    words = normalise(text).split()
    if not words:
        return None
    if _parting(text, name) or _close_him(words, name):
        return "quit"
    if len(words) > 10:
        return None
    # "Bye Jarvis" is often written "by Jarvis": with nothing else said, "by" is "bye".
    if words[0] == "by" and not _strip_filler(words[1:], keep=set(), name=name):
        words = ["bye"] + words[1:]
    for kind, phrases in (("quit", QUIT), ("end", END), ("stop", STOP)):
        if any(_matches(words, p, name) for p in phrases):
            return kind
    # A quit or end phrase at the end of a short utterance, after some chatter.
    # The longest phrase wins, so "...that's all for today" quits rather than ends.
    for kind, phrases in (("quit", QUIT), ("end", END)):
        if any(_ends_with(words, p, name) for p in sorted(phrases, key=len, reverse=True)):
            return kind
    return None
