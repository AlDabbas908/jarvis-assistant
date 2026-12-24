"""Opening GTA with the user's own music: "open GTA VI", "open GTA 6 with tst3 on the radio".

The game has no Spotify of its own, so the Spotify app on this PC plays the playlist set in config.yaml (`gta:`),
with Spotify's own volume up and the PC's left alone, and stands in for the car radio.

GTA VI came out on PS5 and Xbox only. So the game is opened if this PC has it, a console is reached through
PS Remote Play if that is installed, and otherwise he says to start it on the console.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .pc import ActionError

NAMES = {"6": "GTA VI", "5": "GTA V"}
REMOTE = ("PS Remote Play", "Remote Play", "chiaki-ng", "Chiaki")

_NUMBER = {"6": "6", "six": "6", "vi": "6", "v i": "6", "5": "5", "five": "5", "v": "5", None: ""}
_GAME = r"(?:the )?(?:g ?t ?a|grand theft auto)(?: ?(?P<number>6|six|vi|v i|5|five|v)(?: (?:enhanced|online))?)?"
_OPEN = re.compile(r"(?:(?:i want to|i wanna|let's|lets|let us) )?(?:open|launch|start|run|load|boot|fire|pull|play|hop on|get on|bring)(?: up)? "
                   rf"{_GAME}(?: up)?(?P<rest> .+)?")
_RADIO = re.compile(r"(?:put|play|turn on|start|have|get|switch on|stick|open|connect) (?P<what>.*?) ?(?:to |on )?(?:the |my )?"
                    r"(?:gta|g t a|grand theft auto)(?: (?:6|six|vi|5|five|v))? radio(?P<rest> .+)?")
_NO_MUSIC = re.compile(r" (?:(?:but |and )?(?:without|with no|no) (?:any |the |my )?(?:music|spotify|songs?|radio))")
_MUSIC = re.compile(r"\b(?:spotify|music|radio|playlist|songs?|tunes)\b")
# All that can be said about the music besides which playlist. Any other word may be a second job.
_PLAIN = set("with and my the a some any song songs music tunes spotify radio on at max maximum full volume play put playing from off of playlist in "
             "to it please have while start loud blasting app game car up turn all way random one through as via using open connected linked".split())
_NAME_AFTER = {"play", "playing", "from", "put", "with", "the", "my", "on", "a"}
_TITLE = re.compile(r"(?:grand theft auto|gta)[ :]*(vi|v|6|5)\b(?: (?:enhanced|legacy|online|premium edition))?", re.I)


def asked(text: str):
    """The action for a request to open GTA or to play music for it, or None.
    target: 6, 5, "" (whichever is here) or radio. text: a playlist, spotify for the usual one, none, or "" if music wasn't mentioned."""
    from .runner import Action, normalize  # it needs this module

    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]+", " ", normalize(text).replace("’", "'"))).strip()
    t = re.sub(r"\bg t a\b", "gta", t)
    if (m := _RADIO.fullmatch(t)):
        what = _playlist(f"{m['what']}{m['rest'] or ''} radio")
        return Action("gta", "radio", what or "spotify") if what is not None else None
    m = _OPEN.fullmatch(t)
    if not m:
        return None
    number, rest = _NUMBER[m["number"]], m["rest"] or ""
    if _NO_MUSIC.fullmatch(rest):
        return Action("gta", number, "none")
    if not rest:
        return Action("gta", number)
    what = _playlist(rest)
    return Action("gta", number, what or "spotify") if what is not None and _MUSIC.search(rest) else None


def _playlist(said: str) -> str | None:
    """The playlist named in " and play my gym playlist": "gym". "" if none is, None if this may be about something else."""
    words = said.split()
    odd = [i for i, w in enumerate(words) if w not in _PLAIN]
    if not odd:
        return ""
    first, last = odd[0], odd[-1]
    if last - first > 3 or (first and words[first - 1] not in _NAME_AFTER):
        return None
    return " ".join(words[first:last + 1])


def which(title: str) -> str | None:
    """The number of the GTA a shortcut or app of this name opens, or None if it isn't one of them."""
    m = _TITLE.fullmatch(title.strip())
    return _NUMBER[m[1].lower()] if m else None


def _shortcuts() -> list[str]:
    """The desktop's shortcuts: Epic and Steam put games there that the Start menu doesn't list."""
    found = []
    for home in (os.environ.get("USERPROFILE"), os.environ.get("OneDrive"), os.environ.get("PUBLIC")):
        if home:
            try:
                found += [str(p) for p in sorted((Path(home) / "Desktop").iterdir()) if p.suffix.lower() in (".url", ".lnk")]
            except OSError:
                pass
    return found


class Gta:
    def __init__(self, playlist: str = "", volume: int = 100, music: bool = True, open_with: str = ""):
        """music: play it when GTA VI is opened, even if it isn't mentioned. open_with: an app or address, if he can't find the game."""
        self.playlist, self.volume, self.music, self.open_with = playlist, max(0, min(100, volume)), music, open_with
        self._tipped = False
        self._played = False  # the music asked for last came on

    def _way_in(self, pc, number: str):
        """(open it, what it is called) or None."""
        if number == "6" and self.open_with:
            if "://" in self.open_with:
                return (lambda: pc._start(self.open_with)), NAMES["6"]
            return (lambda: pc.open(self.open_with)), self.open_with
        listed = [a.get("Name") or "" for a in pc.apps()]
        for name in listed:
            if which(name) == number:
                return (lambda: pc.open(name)), NAMES[number]
        for path in _shortcuts():
            if which(re.split(r"[\\/]", path)[-1].rsplit(".", 1)[0]) == number:
                return (lambda: pc._start(path)), NAMES[number]
        if number == "6":
            for name in REMOTE:
                if name in listed:
                    return (lambda: pc.open(name)), name
        return None

    def act(self, pc, target: str, text: str, to_speaker=lambda: "") -> str:
        """Do it and return what to say. to_speaker: moves the sound to the speaker, for music that isn't under a game on this PC."""
        target = target.strip().lower()
        number = "radio" if target == "radio" else "5" if target in ("5", "v", "gta 5", "gta v") else "" if target == "gta" else target and "6"
        way = None
        if number == "":  # just "GTA": the new one if it can be opened, or else the one that is here
            number = next((n for n in ("6", "5") if self._way_in(pc, n)), "6")
        if number != "radio":
            way = self._way_in(pc, number)
        if number == "5" and not way:
            raise ActionError("I can't find GTA V on this PC.")
        what = text.strip()
        play = what.lower() != "none" and bool(what or number == "radio" or (number == "6" and self.music))
        what = "" if what.lower() in ("spotify", "radio", "music") else what
        song = self._play(pc, what, to_speaker if number == "radio" or not way or way[1] in REMOTE else lambda: "") if play else ""
        said = []
        if way:  # last, so the game ends up in front of Spotify
            try:
                way[0]()
                said.append(f"Opening {way[1]}." if way[1] in NAMES.values() else f"Opening {way[1]}, so pick GTA VI there.")
            except ActionError as e:
                said.append(str(e))
        elif number == "6":
            said.append("GTA VI isn't on this PC. It's only out on PS5 and Xbox so far, so start it on your console.")
        said.append(song)
        if song and self._played and not self._tipped:
            self._tipped = True
            said.append("Turn the car radio off in the game, so the two don't clash.")
        return " ".join(s for s in said if s)

    def _play(self, pc, what: str, to_speaker) -> str:
        name = what or self.playlist
        self._played = False
        try:
            where = to_speaker()
            if name:
                song = pc.play_music(name if re.search(r"\bplaylist\b", name, re.I) else f"{name} playlist")
            else:
                pc.spotify_resume()
                song = "Your Spotify's playing."
            self._played = True
        except ActionError as e:
            return str(e)
        try:
            pc.spotify_volume("set", self.volume)
            loud = "at full volume" if self.volume == 100 else f"at {self.volume} percent"
            song = f"{song.rstrip('.')}, {loud}."
        except ActionError as e:
            song = f"{song} {e}"
        return f"{song} {where}".strip()


def make_gta(cfg) -> Gta | None:
    """From config.yaml's `gta:` section. On when there is no such section."""
    c = cfg.raw.get("gta") or {}
    if not c.get("enabled", True):
        return None
    return Gta(str(c.get("playlist") or "").strip(), int(c.get("spotify_volume", 100)), bool(c.get("music", True)),
               str(c.get("open_with") or "").strip())
