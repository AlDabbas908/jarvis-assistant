"""Spotify and Apple Music on a Mac, through the commands the apps themselves offer (AppleScript).

They can play an exact address, pause, skip, shuffle and set Spotify's own volume, and say what is on. They
have no search, so a song asked for by name goes through Spotify's own search box, as on Windows. Liking a song,
playlists and the queue have no command either: spotify.py presses Spotify's own buttons for those.
"""
from __future__ import annotations

import re
import time

from .. import slow_internet
from ..actions.pc import ActionError
from ..nowplaying import Track
from . import native, osa

PLAYERS = ("Spotify", "Music")
_ADDRESS = re.compile(r"(?:spotify:|https://open\.spotify\.com/(?:intl-\w+/)?)(?P<kind>playlist|album|artist|track)[:/](?P<id>[A-Za-z0-9]{22})\b\S*")


def open_(app: str) -> bool:
    try:
        return any(name == app for _, name, _ in native.running_apps())
    except ActionError:
        return False


def playing(app: str) -> bool:
    try:
        return open_(app) and osa(f'tell application "{app}" to get player state as text') == "playing"
    except ActionError:
        return False


def now(app: str) -> Track | None:
    """What a player has on, playing or paused."""
    if not open_(app):
        return None
    try:
        out = osa(f'tell application "{app}"\nif player state is stopped then return ""\n'
                  "return (name of current track) & linefeed & (artist of current track) & linefeed & (album of current track) "
                  "& linefeed & (player state as text)\nend tell")
    except ActionError:
        return None
    rows = out.split("\n")
    return Track(rows[0], rows[1], rows[2], app, rows[3] == "playing") if len(rows) == 4 and rows[0] else None


def place(app: str) -> tuple[float | None, float]:
    """How far in its song a player is and how long that is, in seconds. (None, 0) if it doesn't say."""
    try:
        out = osa(f'tell application "{app}" to return (player position as text) & linefeed & (duration of current track as text)')
        at, length = (float(n.strip().replace(",", ".")) for n in out.split("\n"))  # a comma in some languages
    except (ActionError, ValueError):  # "missing value" while nothing is on
        return None, 0.0
    length = length / 1000 if app == "Spotify" else length  # Spotify counts in thousandths
    return (min(max(0.0, at), length), length) if length > 0 else (None, 0.0)


def now_playing() -> Track | None:
    """The player that is playing, else one that is paused."""
    found = [t for t in map(now, PLAYERS) if t]
    return next((t for t in found if t.playing), found[0] if found else None)


def media(what: str):
    app = next((a for a in PLAYERS if playing(a)), None)
    if what in ("pause", "play_pause") and app:
        osa(f'tell application "{app}" to pause')
    elif what == "play" and app:
        return
    elif what in ("next", "previous") and app:
        osa(f'tell application "{app}" to {what} track')
    elif what in ("play", "play_pause") and open_("Spotify"):
        osa('tell application "Spotify" to play')
    else:  # a video in the browser, or another player
        from .sound import something_on

        if what == "pause" and not something_on():
            return  # the key does both, so it would start whatever was last on
        native.media_key("play_pause" if what in ("play", "pause") else what)


def _ready():
    """Spotify open and answering."""
    if open_("Spotify"):
        return
    osa('tell application "Spotify" to launch', timeout=30)
    for _ in range(60):
        time.sleep(0.25)
        if open_("Spotify") and any(w["app"] == "Spotify" for w in native.on_screen()):
            time.sleep(3)  # it takes a moment to be ready for keys
            return
    raise ActionError("Spotify didn't open.")


def resume():
    _ready()
    osa('tell application "Spotify" to play')


def _said(t: Track) -> str:
    return f"{t.title} by {t.artist}" if t.artist else t.title


def _wait_for_new(before: Track | None, seconds: float = 5) -> Track | None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(0.25)
        t = now("Spotify")
        if t and t.playing and (not before or not before.playing or (t.title, t.artist) != (before.title, before.artist)):
            return t
    return None


@slow_internet.waiting()
def play(pc, what: str, hint: bool = False) -> str:
    """Play what was asked for. Returns what to say."""
    from ..actions import playlists

    if not any(a["Name"] == "Spotify" for a in pc.apps()):
        raise ActionError("Spotify isn't on this Mac.")
    exact = _ADDRESS.search(what)
    if exact:
        _ready()
        before = now("Spotify")
        osa(f'tell application "Spotify" to play track "spotify:{exact["kind"]}:{exact["id"]}"')
        called = _ADDRESS.sub("", what).strip(" ,.-") or f"that {exact['kind']}"
        t = _wait_for_new(before)
        if t:
            return f"Playing {called}, starting with {_said(t)}."
        if playing("Spotify"):
            return f"Playing {called}."
        raise ActionError(f"I asked Spotify for {called}, but nothing started.")
    native.ax()  # say what is missing before anything opens
    front = next(iter(native.on_screen()), None)
    _ready()
    before = now("Spotify")
    try:
        _search(pc, what)
        t = _wait_for_new(before)
    finally:
        if front and front["app"] != "Spotify":
            try:
                pc.bring(front)  # back to the window the user was in
            except ActionError:
                pass
    if not t:
        if before and before.playing:
            return f"I asked Spotify for {what}, but it's still on {_said(before)}."
        raise ActionError(f"I searched Spotify for {what}, but nothing started playing.")
    if playlists.says_playlist(what) or hint:  # it can't be seen from here which playlist it is
        return f"I put on the first thing Spotify found for {what}. It's starting with {_said(t)}."
    return f"Playing {_said(t)}."


def _search(pc, what: str):
    osa('tell application "Spotify" to activate')

    def keys(do, *args):
        w = next(iter(native.on_screen()), None)
        if not w or w["app"] != "Spotify":  # never type a song name into someone's chat
            raise ActionError("Another window came to the front, so I stopped.")
        do(*args)
    for _ in range(20):
        time.sleep(0.2)
        if (w := next(iter(native.on_screen()), None)) and w["app"] == "Spotify":
            break
    keys(pc.press, "cmd+k")
    time.sleep(0.5)
    keys(pc.press, "cmd+a")
    keys(pc.type_text, what)
    time.sleep(1.5)  # the results come from the internet
    keys(pc.press, "shift+enter")
    time.sleep(0.3)
    keys(pc.press, "esc")


def volume(how: str, amount: int = 0) -> int:
    if how not in ("up", "down", "set"):
        raise ActionError(f"I can't do {how} on just Spotify.")
    _ready()
    at = int(osa('tell application "Spotify" to get sound volume') or 0)
    level = {"up": at + (amount or 10), "down": at - (amount or 10), "set": amount}[how]
    level = max(0, min(100, int(level)))
    osa(f'tell application "Spotify" to set sound volume to {level}')
    return level


@slow_internet.waiting()
def do(pc, what: str, text: str = "", to: str = "") -> str:
    if what != "shuffle":
        from . import spotify

        return spotify.do(pc, what, text, to)
    if not open_("Spotify"):
        raise ActionError("Spotify isn't open.")
    want = text.strip().lower() != "off"
    was = osa('tell application "Spotify" to get shuffling') == "true"
    if was != want:
        osa(f'tell application "Spotify" to set shuffling to {"true" if want else "false"}')
        if (osa('tell application "Spotify" to get shuffling') == "true") != want:
            raise ActionError(f"I tried, but Spotify's shuffle won't turn {'on' if want else 'off'}.")
    return f"Shuffle is {'already ' if was == want else ''}{'on' if want else 'off'}."
