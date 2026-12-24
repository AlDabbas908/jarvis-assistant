"""Works the Spotify app on a Mac for dj.py, by pressing its own buttons through macOS's accessibility tools.

The same as spotify_app.py does on Windows, and by the same names, as the app inside is the same. Nothing is typed and
the mouse isn't moved. What is on comes from Spotify's own commands. A change only counts once Spotify shows it.
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from urllib.parse import quote

from ..actions import playlists
from ..actions.pc import ActionError
from ..actions.spotify_app import _alike, _artists, on_now, pick
from . import music, native, osa
from .reach import App, Element, wait

MENU = ("AXMenuItem", "AXMenuItemCheckbox", "AXMenuItemRadio")
MORE = "More options for "
QUEUE_IT, LIKE, UNLIKE = "^Add to queue$", "Add to Liked Songs$", "Remove from Liked Songs$"


class Player:
    def __init__(self, pc, app: App | None = None):
        self.pc, self.app = pc, app or App("Spotify")

    def window(self) -> Element:
        native.ax()  # says what to allow, if it isn't
        if not wait(self.app.find, 6, 0.3):
            raise ActionError("Spotify isn't open.")
        w = self.app.window()
        if w is None or not wait(lambda: self._bar(), 6, 0.3):
            raise ActionError("Spotify isn't showing me its controls just now. Try again in a minute.")
        return self.app.window()

    def _bar(self) -> Element | None:
        w = self.app.window()
        return w.find("^(?:Now playing bar|Player controls)$") if w else None

    def named(self, like: str = "", role="", seconds: float = 0, exact: str | None = None) -> Element | None:
        def look():
            w = self.app.window()
            return w.find(like, role, exact=exact) if w else None
        return wait(look, seconds, 0.2)

    # ---------- the queue's panel, which has the menu of the song that is on ----------
    @contextmanager
    def queue(self):
        """The queue's panel open, and closed again afterwards if it wasn't."""
        self.window()
        button = self.named("^Queue$", ("AXCheckBox", "AXButton"))
        if button is None:
            raise ActionError("I couldn't open Spotify's queue.")
        was = button.on
        if not was:
            button.press()
            time.sleep(0.4)
        try:
            yield
        finally:
            if not was and (b := self.named("^Queue$", ("AXCheckBox", "AXButton"))) and b.on:
                b.press()

    def playing_row(self) -> Element | None:
        def look():
            w = self.app.window()
            grid = w and w.find("^Now playing$", ("AXTable", "AXGrid", "AXOutline", "AXGroup", "AXList"))
            return grid and grid.find("^" + MORE)
        return wait(look, 3, 0.2)

    @contextmanager
    def menu(self, row):
        """A song's own menu, open. row: a function that finds its button. Closed again whatever happens."""
        for _ in range(3):
            b = row()
            if b and b.press() and self.named(QUEUE_IT, MENU, 1.6):
                break
        else:
            raise ActionError("I couldn't open the song's menu in Spotify.")
        try:
            yield b.name.removeprefix(MORE)
        finally:
            for _ in range(3):
                if not self.named(QUEUE_IT, MENU):
                    break
                if (b := row()):
                    b.press()
                time.sleep(0.4)

    def notes(self, text: str) -> int:
        """How many messages at the bottom say this."""
        w = self.app.window()
        return sum(1 for e in w.every(role="AXStaticText") if e.name.rstrip(".") == text) if w else 0

    def find_song(self, asked: str, sure: bool = False) -> str:
        """The name of the button for a song's menu in the search results."""
        query = re.sub(r" by (?=\S)", " ", asked)
        front = next(iter(native.on_screen()), None)
        self.pc._start(f"spotify:search:{quote(query)}")
        time.sleep(1)
        flat = lambda s: re.sub(r"[^\w]|_", "", s).lower()

        def rows():
            w = self.app.window()
            if w is None or not w.find(role="AXWebArea") or flat(query) not in flat(" ".join(e.text + e.name for e in w.every(role=("AXTextField", "AXSearchField", "AXComboBox", "AXWebArea")))):
                return []
            return [e.name for e in w.every("^" + MORE)][:8]
        found = wait(rows, 8, 0.3) or []
        if front and front["app"] != "Spotify":
            try:
                self.pc.bring(front)
            except ActionError:
                pass
        best = pick(asked, [r for r in found if " by " in r] or found)
        if not best:
            raise ActionError(f"I can't find {asked} on Spotify.")
        if sure and _alike(asked, best) < 0.6:
            raise ActionError(f"I can't find {asked} on Spotify, so I haven't added anything. The closest is {on_now(best[len(MORE):])}.")
        return best

    @contextmanager
    def song(self, text: str = "", sure: bool = False):
        """The menu of a song by name, or of the one that is on."""
        if text:
            self.window()
            best = self.find_song(text, sure)
            with self.menu(lambda: self.named(exact=best, seconds=2)) as name:
                yield on_now(name)
            return
        t = music.now("Spotify")
        if not t:
            raise ActionError("There's no song on in Spotify.")
        with self.queue(), self.menu(self.playing_row):
            yield f"{t.title} by {t.artist}" if t.artist else t.title

    # ---------- what dj.py asks for ----------
    def liked(self, want: bool, text: str = "") -> tuple[str, str]:
        """(the song, "done", "already" or "unsure")."""
        do, done = (LIKE, UNLIKE) if want else (UNLIKE, LIKE)
        with self.song(text, sure=True) as song:
            item = self.named(do, MENU)
            if item is None:
                return song, "already" if self.named(done, MENU) else "unsure"
            item.press()
        time.sleep(0.9)
        with self.song(text, sure=True):
            return song, "done" if self.named(done, MENU, 1) else "unsure"

    def add_to_queue(self, text: str) -> str:
        with self.song(text) as song:
            before = self.notes("Added to queue")
            self.named(QUEUE_IT, MENU).press()
            if not wait(lambda: self.notes("Added to queue") > before, 3, 0.2):
                raise ActionError(f"I tried to queue {song}, but Spotify didn't say it worked.")
        return song

    def add_to(self, text: str, called: str) -> tuple[str, str, str]:
        """(the song, the playlist, "added", "already" or "unsure"). called: the playlist's name as it was heard."""
        with self.song(text, sure=True) as song:
            into = self.named(exact="Add to playlist", role=MENU)
            if into is None or not into.press() or not self.named("^New playlist$", MENU, 3):
                raise ActionError("I couldn't open the list of your playlists in Spotify.")
            name = playlists.bare(f"{called} playlist") or called

            def mine() -> tuple[str | None, list[str]]:
                w = self.app.window()
                names = [e.name for e in w.every(role=MENU) if e.name] if w else []
                return playlists.find(name, names[names.index("New playlist") + 1:] if "New playlist" in names else [])
            time.sleep(0.4)
            found, either = mine()
            if not found and not either and (box := self.named("^Find a playlist$", ("AXTextField", "AXSearchField", "AXComboBox"))):
                box.write(name)  # further down than the menu shows
                time.sleep(0.8)
                found, either = mine()
            if not found:
                raise ActionError(f"Which playlist: {' or '.join(either[:3])}?" if either else f"I can't find a playlist called {name} in your Spotify library.")
            before = self.notes(f"Added to {found}")
            self.named(exact=found, role=MENU).press()

            def answer():
                if (no := self.named(exact="Don't add")):
                    no.press()
                    return "already"
                return "added" if self.notes(f"Added to {found}") > before else ""
            return song, found, wait(answer, 3, 0.2) or "unsure"

    def next_up(self) -> list[str]:
        def rows():
            w = self.app.window()
            pane = w and (w.find(id="queue-panel") or w.find("^Queue$", ("AXGroup", "AXLandmarkComplementary")))
            found, passed = [], False
            for e in pane.every("^(?:Play |Now playing$)") if pane else ():
                if e.name == "Now playing":
                    passed = True
                elif " by " in e.name:
                    found.append(e.name.removeprefix("Play "))
            return found[1:] if passed and found and self._is_on(found[0]) else found
        with self.queue():
            return wait(rows, 3, 0.2)[:3]

    @staticmethod
    def _is_on(said: str) -> bool:
        t = music.now("Spotify")
        return bool(t and said.startswith(f"{t.title} by "))

    def radio(self) -> str:
        before = music.now("Spotify")
        with self.song() as song:
            go = self.named("^Go to song radio$", MENU)
            if go is None:
                raise ActionError("Spotify has no radio for this song.")
            go.press()
        play = self.named(rf"^Play {re.escape(before.title)} Radio$", "AXButton", 6)
        if play is None or not play.press():
            raise ActionError("I opened the song's radio in Spotify, but couldn't start it.")
        if not wait(lambda: music.playing("Spotify"), 5, 0.3):
            raise ActionError("I opened the song's radio in Spotify, but nothing started.")
        return song


def do(pc, what: str, text: str = "", to: str = "") -> str:
    """One of dj.WHAT, but shuffle, which Spotify has a command for."""
    if not music.open_("Spotify"):
        raise ActionError("Spotify isn't open.")
    p = Player(pc)
    if what in ("like", "unlike"):
        song, did = p.liked(what == "like", text if what == "unlike" and not _on(text) else "")
        if did == "unsure":
            raise ActionError(f"I tried to {'like ' + song if what == 'like' else f'take {song} out of your Liked Songs'}, but Spotify didn't show that it worked.")
        if what == "like":
            return f"{song} is already in your Liked Songs." if did == "already" else f"Added {song} to your Liked Songs."
        return f"{song} {'was already' if did == 'already' else 'is'} out of your Liked Songs."
    if what == "queue":
        if not text:
            raise ActionError("Which song?")
        return f"Queued {p.add_to_queue(text)}."
    if what == "add":
        song, to, did = p.add_to(text, to)
        if did == "unsure":
            raise ActionError(f"I tried to add {song} to {to}, but Spotify didn't say it worked.")
        return f"{song} is already in {to}." if did == "already" else f"Added {song} to {to}."
    if what == "next":
        rows = [f"{s.rpartition(' by ')[0]} by {_artists(s.rpartition(' by ')[2])}" for s in p.next_up()]
        return f"Next is {rows[0]}." + (f" Then {' and '.join(rows[1:])}." if rows[1:] else "") if rows else "There's nothing next in Spotify."
    if what == "similar":
        return f"Playing more like {p.radio()}."
    raise ActionError("I can't do that in Spotify on a Mac yet.")


def _on(song: str) -> bool:
    """Whether that is the song that is on."""
    t = music.now("Spotify")
    return not song or bool(t and song.lower().startswith(t.title.lower()))
