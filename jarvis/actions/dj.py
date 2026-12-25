"""More of Spotify by voice: "add this to tst3", "like this song", "queue Not Like Us", "what's next?",
"shuffle on", "play more like this", "play something for studying".

This part works out what was asked for. The Spotify app is worked in spotify_app.py.
"""
from __future__ import annotations

import re

from . import playlists

WHAT = ("like", "add", "queue", "next", "shuffle", "similar", "mood")

_SONG = r"(?:song|track|tune|one|banger)"
_THIS = rf"(?:this|that|it|(?:this|that|the|the current|the playing) {_SONG})(?: (?:that's |that is )?(?:playing|on))?"
_LIKED = r"(?:my |the )?(?:liked(?: songs?)?|likes|favou?rites?)(?: songs?| playlist| list)?(?: (?:on|in) (?:my )?spotify)?"
_LIKE = re.compile(rf"(?:like|heart|favou?rite) (?:this|that|the|the current) {_SONG}(?: (?:on|in) (?:my )?spotify)?|"
                   rf"(?:add|save|put) {_THIS} (?:to|in|into|on) {_LIKED}|save (?:this|that|the|the current) {_SONG}(?: (?:on|in|to) (?:my )?(?:spotify|library))?")
_ADD = re.compile(rf"(?:add|save|put|stick|chuck|throw) (?P<song>.+?) (?:to|in|into|onto|on) (?P<list>.+?)(?: (?:on|in) (?:my )?spotify)?")
_TO_QUEUE = r"(?:to|in|into|on) (?:the |my )?(?:spotify )?queue"
_QUEUE = re.compile(rf"(?:queue(?: up)?|q up|cue(?: up)?) (?P<a>.+)|(?:add|put|stick|chuck|throw) (?P<b>.+?) {_TO_QUEUE}|play (?P<c>.+?) (?:next|after this(?: {_SONG})?)")
_NEXT = re.compile(rf"what(?:'s| is|s) (?:(?:up |on |coming |playing |coming up )?next|coming up)(?P<sure> (?:on|in) (?:the |my )?(?:spotify(?: queue)?|queue|playlist))?|"
                   rf"(?P<song>(?:what|which) (?:{_SONG}|music)(?:'s| is|s)? (?:(?:up |on |coming |playing |coming up )?next|coming up|after this)"
                   rf"|what(?:'s| is|s) (?:the )?next {_SONG}|what(?:'s| is|s) (?:in|on) (?:the |my )?(?:spotify )?queue|(?:show|read|tell)(?: me)? (?:the |my )?(?:spotify )?queue"
                   rf"|what(?:'s| is|s) (?:playing |on )?after this(?: {_SONG}))")
_SHUFFLE = re.compile(r"(?:(?:turn|switch|put) )?(?:the |my )?(?:spotify )?shuffle (?P<a>on|off)|(?:turn|switch|put) (?P<b>on|off) (?:the |my )?(?:spotify )?shuffle|"
                      r"(?P<stop>stop shuffling|unshuffle|don't shuffle)(?: (?:it|this|the (?:music|songs|playlist)|my (?:music|songs|playlist)))?|"
                      r"shuffle(?: (?:it|this|the (?:music|songs|playlist)|my (?:music|songs|playlist)|this playlist))?")
_SIMILAR = re.compile(rf"(?:play|put on|give me|find)(?: me)? (?:(?:some |something |a few )?(?:more )?(?:songs? |music |stuff |things |tracks )?(?:just )?(?:like|similar to) {_THIS}|(?:some |something )?more of (?:this|that)|"
                      rf"(?:something |some(?:thing)? |(?:some )?music |(?:some )?songs? )similar)|(?:start|play|put on) (?:a |the )?(?:song )?radio (?:for|from|of|based on) {_THIS}|(?:start|play) (?:this |a |the )?song radio|more like this")
_MOOD = re.compile(r"(?:play|put on|give me|find)(?: me)? (?:something|some music|some songs|some tunes|music|songs|a playlist|anything|some)(?: good| nice)? (?:for|to|while i|while i'm|when i'm|that's good for) (?P<a>[a-z' ]+?)(?: to)?|"
                   r"(?:play|put on)(?: me)? (?:my |some |a )?(?P<b>study(?:ing)?|gym|workout|sleep|chill|focus|homework|revision|party|driving|gaming)(?: (?:music|songs|tunes|playlist))|"
                   r"(?:play|put on|give me)(?: me)? (?:something|some) (?P<c>calm|calming|chill|relaxing|sleepy|hype)(?: music| songs| tunes)?")
# Things "add ... to ..." is about that aren't playlists.
_ELSEWHERE = re.compile(r"\b(?:calendar|list|notes?|basket|cart|reminders?|diary|email|draft|document|doc|vault|folder|desktop|screen|speaker|headset|headphones|clipboard|schedule|side|left|right|monitor|"
                        r"favou?rites bar|bookmarks)\b")

# What each occasion's playlists tend to be called, the likeliest first.
MOODS = {
    "studying": ("study", "studying", "revision", "revise", "homework", "focus", "concentrate", "concentration", "lofi", "lo-fi", "working", "work", "reading", "instrumental"),
    "the gym": ("gym", "workout", "working out", "training", "train", "lifting", "lift", "exercise", "pump", "running", "run", "cardio", "padel"),
    "sleeping": ("sleep", "sleepy", "sleeping", "bed", "bedtime", "falling asleep", "fall asleep", "night"),
    "relaxing": ("chill", "chilling", "relax", "relaxing", "calm", "calming", "calming down", "winding down", "wind down", "unwind"),
    "a party": ("party", "parties", "dance", "dancing", "hype", "getting ready", "pre game"),
    "driving": ("drive", "driving", "car", "road trip", "the road", "cruising"),
    "gaming": ("gaming", "games", "game", "playing games"),
}
SEARCH = {"studying": "lofi study beats", "the gym": "gym workout mix", "sleeping": "sleep music", "relaxing": "chill mix", "a party": "party mix",
          "driving": "driving mix", "gaming": "gaming music"}


def asked(text: str, known=lambda: (), playing=lambda: False):
    """The action for one of these requests, or None.
    known(): the names of the user's own playlists. playing(): whether Spotify is playing, asked only for a bare "what's next?"."""
    from ..commands import ANOTHER_STEP
    from .runner import Action, normalize, tidy  # it needs this module

    said = tidy(text.replace("’", "'"))
    t = normalize(said)
    if not t or len(t.split()) > 16 or ANOTHER_STEP.search(t):
        return None
    if _LIKE.fullmatch(t):
        return Action("spotify", "like")
    if (m := _NEXT.fullmatch(t)):
        return Action("spotify", "next") if m["sure"] or m["song"] or playing() else None
    if (m := _SHUFFLE.fullmatch(t)):
        return Action("spotify", "shuffle", text="off" if m["stop"] or "off" in (m["a"], m["b"]) else "on")
    if _SIMILAR.fullmatch(t):
        return Action("spotify", "similar")
    keep = lambda m, g: said[m.start(g):m.end(g)].strip(" ,.'\"")  # with its capitals: lower() doesn't move anything
    if (m := re.fullmatch(r"(?:(?:nah|no|actually|ok|okay) )*(?:something|some(?:thing)? more) (\w+) instead", t)) and (found := occasion(m[1])) and playing():
        return Action("spotify", "mood", text=found)  # said of the music that is on
    if (m := _QUEUE.fullmatch(t)):
        g = next(g for g in "abc" if m[g])
        song = keep(m, g)
        if g == "c" and re.fullmatch(r"(?:the|it|this|that|something|anything)(?: \w+)?", song, re.I):
            return None  # "play the next song", "play that next"
        song = re.sub(r"^(?:the song|the track|the tune|song) ", "", song, flags=re.I)
        return None if re.fullmatch(_THIS, song.lower()) else Action("spotify", "queue", text=song)
    if (m := _ADD.fullmatch(t)):
        song, where = m["song"], keep(m, "list")
        if re.fullmatch(r"(?:a |the )?(?:repeat|loop|replay|shuffle|pause|hold|blast|full(?: volume| blast)?|max(?: volume)?|here|there|again)", where.lower()):
            return None  # "put this song on repeat" names no playlist
        this = bool(re.fullmatch(_THIS, song))
        named = playlists.says_playlist(where)
        close = playlists.find(playlists.bare(where), list(known()))[0]
        # "Add this song to X" can only be music; "add this to X" is when X is one of the playlists.
        if _ELSEWHERE.search(where.lower()) and not named or not (named or close or (this and re.search(rf"\b{_SONG}\b", song) and not re.search(r"\bone\b", song))):
            return None
        return Action("spotify", "add", text="" if this else keep(m, "song"), to=where) if playlists.bare(where) else None
    if re.match(r"(?:give me|find)(?: me)? (?:something|anything|some) (?:for|to|while|when|that's)\b", t):
        return None  # "give me something to work on", "find me something for the party": no word of music in it
    if (m := _MOOD.fullmatch(t)) and (found := occasion(m["a"] or m["b"] or m["c"])):
        if m["b"] and "playlist" in t:
            return None  # "my gym playlist" is one of theirs, by name
        return Action("spotify", "mood", text=found)
    return None


def occasion(said: str) -> str | None:
    """ "my homework" -> "studying"."""
    said = re.sub(r"^(?:(?:my|the|a|some|doing|do|i'm|i|go to|going to|at|in) )+", "", said.lower().strip())
    for name, words in MOODS.items() if said else ():
        if said in words or said == name or said.split()[0] in [w for w in words if " " not in w]:
            return name
    return None


def for_occasion(name: str, names: list[str]) -> str | None:
    """The user's own playlist for it, going by what it is called."""
    for word in MOODS.get(name, ()):
        for n in names:
            if re.search(rf"\b{re.escape(word)}\b", n, re.I):
                return n
    return None
