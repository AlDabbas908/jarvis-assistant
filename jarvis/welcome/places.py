"""The sites and apps someone ticked in the first-run setup, each opened for them to sign in, one after another.

Sites open in Jarvis's own Chrome (own_chrome.py), where he will read them later. He only looks whether they are signed in yet:
nothing is typed or pressed for them, and he sees no password. Apps are their own, so those he opens and, where the app keeps a
plain sign of it on this computer, sees it there. Where it doesn't, they say so themselves.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from ..own_chrome import ChromeError, OwnChrome, PageError, WindowClosed
from .accounts import SIGN_IN_SECONDS, Account

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
SETTLE = 3  # how often in a row a site has to look signed in, as each passes through other pages on its way


class Site(Account):
    """One he reads in his own Chrome."""

    url = ""
    shows = ""  # JavaScript: whether they are signed in, on the page as it is now
    wrong = ""      # JavaScript: what is wrong with the account they signed in to, in words for them, or ""

    def __init__(self, chrome: OwnChrome, sleep=time.sleep):
        super().__init__()
        self.chrome, self.sleep = chrome, sleep

    def _look(self, turn: int):
        self._now(turn, "out")  # only opening it would tell

    def _connect(self, turn: int):
        if not self.chrome.chrome:
            self._now(turn, "failed", "I need Google Chrome for this one. Install it from google.com/chrome, then try again.")
            webbrowser.open("https://www.google.com/chrome/")
            return
        if not self._now(turn, "waiting"):
            return
        try:
            with self.chrome.signing_in(self.url) as page:
                seen, until = 0, time.monotonic() + SIGN_IN_SECONDS
                while seen < SETTLE and time.monotonic() < until and turn == self._turn:
                    self.sleep(0.7)
                    try:
                        seen = seen + 1 if page.eval(self.shows) else 0
                        note = page.eval(self.wrong) or "" if self.wrong and not seen else ""
                        if note != self.note and not seen:
                            self._now(turn, "waiting", note)
                    except PageError:  # between two pages
                        seen = 0
                if seen >= SETTLE:
                    self.sleep(1.5)  # for the site to put the sign-in away before its window closes
        except WindowClosed:
            self._now(turn, "out", "That window was closed before you were signed in. I can open it again.")
            return
        except ChromeError as e:
            self._now(turn, "failed", str(e))
            return
        self._now(turn, *(("ready",) if seen >= SETTLE else ("out", "The sign-in wasn't finished. I can open it again.")))


class WhatsApp(Site):
    key, name = "whatsapp", "WhatsApp"
    needs = "On your phone, open WhatsApp, then Settings, Linked devices, Link a device. Point the camera at the code in the window I opened."
    asks = "I've opened WhatsApp. On your phone, go to Settings, Linked devices, Link a device, and point the camera at the code."
    thanks = "Your WhatsApp is linked."

    def __init__(self, chrome, **kw):
        from ..whatsapp import SITE

        super().__init__(chrome, **kw)
        self.url = SITE
        self.shows = "!!document.querySelector('#side, #pane-side')"  # the list of chats


class Toddle(Site):
    key, name = "toddle", "Toddle"
    needs = "Sign in as you do for school, in the window I opened. I can only read it."
    asks = "I've opened Toddle. Sign in as you do for school. I can only read what's there."
    thanks = "Toddle knows you now."
    others = {"parent": "That's a parent's account, and I can only read a student's. Sign out in that window, then sign in as the student.",
              "staff": "That's a teacher's account, and I can only read a student's. Sign out in that window, then sign in as a student.",
              "none": "You're signed in. Now open your classes in that window, so that I can see which are yours."}

    def __init__(self, chrome, **kw):
        from ..toddle import SITE

        super().__init__(chrome, **kw)
        self.url = SITE
        read = (Path(__file__).resolve().parent.parent / "toddle.js").read_text(encoding="utf-8")
        state = f"location.origin === '{SITE}' && (() => {{ {read}\n; return window.__jarvis.state(); }})()"
        self.shows = f"({state}) === 'in'"
        self.wrong = f"({json.dumps(self.others)})[{state}]"


class WebMail(Site):
    key, name = "email", "Email"
    needs = "Sign in to Outlook on the web, in the window I opened."
    asks = "I've opened Outlook. Sign in to your email there."
    thanks = "Your email is connected."

    def __init__(self, chrome, **kw):
        from ..web_mail import SITE, STATE

        super().__init__(chrome, **kw)
        self.url, self.shows = SITE + "/mail/", f"({STATE}).ready"
        note = "This page is for a school's or company's email. For a personal one, such as Outlook.com or Hotmail, go to outlook.com in that window and sign in there."
        self.wrong = f"/use your work or school account instead|can.t sign in (?:here )?with a personal account/i.test(document.body ? document.body.innerText : '') ? {json.dumps(note)} : ''"


class App(Account):
    """One of their own apps: open it, or its download page, and see whether they are signed in."""

    page = ""                                # where it is downloaded
    opens = ""                               # the address that opens the app
    places: tuple[str, ...] = ()             # any of these is there when it is installed
    mac_places: tuple[str, ...] = ()

    def __init__(self, sleep=time.sleep, open_url=None):
        super().__init__()
        self.sleep, self._open_url, self._said_so = sleep, open_url or _open, False

    def installed(self) -> bool:
        return any(_at(p) for p in (self.mac_places if MAC else self.places))

    def signed(self) -> bool | None:
        """Whether they are signed in, or None if there is no telling."""
        return None

    def in_the_way(self) -> str:
        """What they have to change in it first, in words for them. Until then their word that they're signed in isn't enough."""
        return ""

    def _look(self, turn: int):
        here = self.installed()
        self._now(turn, "ready" if here and self.signed() and not self.in_the_way() else "out" if here else "missing")

    def confirm(self):
        self._said_so = True

    def _connect(self, turn: int):
        self._said_so = False
        until = time.monotonic() + SIGN_IN_SECONDS
        if not self.installed():
            if not self._now(turn, "waiting", f"{self.name} isn't on this computer yet. I've opened its page. Download it and open it, and I'll carry on once it's there."):
                return
            self._open_url(self.page)
            while not self.installed():
                if turn != self._turn:
                    return
                if time.monotonic() > until:
                    self._now(turn, "missing", f"{self.name} hasn't been installed. I can open its page again.")
                    return
                self.sleep(0.5)
        if self.in_the_way() or not self.signed():
            if not self._now(turn, "waiting", self.in_the_way()):
                return
            self._open_url(self.opens)
        while (wrong := self.in_the_way()) or not (self._said_so or self.signed()):
            if wrong:
                self._said_so = False
            if wrong != self.note and not self._now(turn, "waiting", wrong):
                return
            if turn != self._turn:
                return
            if time.monotonic() > until:
                self._now(turn, "out", "The sign-in wasn't finished. I can open it again.")
                return
            self.sleep(0.5)
        self._now(turn, "ready")


class Spotify(App):
    key, name, confirms = "spotify", "Spotify", True
    needs = "Sign in to the Spotify app, if it asks."
    asks = "I've opened Spotify. Sign in, if it asks you to."
    thanks = "Spotify is ready. Ask me for any song."
    page, opens = "https://www.spotify.com/download", "spotify:"
    places = (r"%APPDATA%\Spotify\Spotify.exe", r"%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe")
    mac_places = ("/Applications/Spotify.app", "~/Applications/Spotify.app")
    prefs = (r"%APPDATA%\Spotify\prefs", r"%LOCALAPPDATA%\Packages\SpotifyAB.SpotifyMusic_zpdnekdrzrea0\LocalState\Spotify\prefs")
    mac_prefs = ("~/Library/Application Support/Spotify/prefs",)

    def signed(self) -> bool | None:
        for p in filter(None, map(_at, self.mac_prefs if MAC else self.prefs)):
            try:
                if re.search(r'^autologin\.(?:canonical_)?username="[^"]+"', p.read_text(encoding="utf-8", errors="replace"), re.M):
                    return True
            except OSError:
                pass
        return None

    def language(self) -> str:
        """The language they chose in it, such as "en" or "ar". "" if it goes by the computer's."""
        for p in filter(None, map(_at, self.mac_prefs if MAC else self.prefs)):
            try:
                found = re.search(r'^language="([\w-]+)"', p.read_text(encoding="utf-8", errors="replace"), re.M)
            except OSError:
                continue
            if found:
                return found[1]
        return ""

    def kept(self) -> bool:
        """Whether its settings can be read, so that no sign-in in them means that there is none."""
        for p in filter(None, map(_at, self.mac_prefs if MAC else self.prefs)):
            try:
                if p.read_text(encoding="utf-8", errors="replace").strip():
                    return True
            except OSError:
                pass
        return False


class Discord(App):
    key, name, confirms = "discord", "Discord", True
    needs = "Sign in to the Discord app, if it asks."
    asks = "I've opened Discord. Sign in if it asks, then press I'm signed in."
    thanks = "Discord is ready."
    page, opens = "https://discord.com/download", "discord:"
    places = (r"%LOCALAPPDATA%\Discord\Update.exe",)
    mac_places = ("/Applications/Discord.app", "~/Applications/Discord.app")


class Outlook(App):
    """The classic Outlook on Windows, which is the one a program can read."""

    key, name, confirms = "email", "Email and calendar", True
    needs = "This needs the classic Outlook app, with your account in it. If yours has a \"New Outlook\" switch at the top, turn it off."
    asks = "I've opened Outlook. Add your account there if it isn't in yet."
    thanks = "Your email and calendar are connected."
    page = "https://support.microsoft.com/office/install-or-reinstall-classic-outlook-on-a-windows-pc-5c94902b-31a5-4274-abb0-b07f4661edf5"
    opens = "outlook.exe"

    def installed(self) -> bool:
        return _registered(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\OUTLOOK.EXE") is not None

    def signed(self) -> bool | None:
        return bool(_registered(r"Software\Microsoft\Office\16.0\Outlook\Profiles")) or None  # one for each mailbox set up

    def in_the_way(self) -> str:
        from ..headsup import _new_outlook

        return "Outlook is switched to New Outlook, which I can't read. Turn off the New Outlook switch at its top right, and I'll carry on." if _new_outlook() else ""


def _registered(key: str) -> int | None:
    """How many keys are under this one in Windows' registry, or None without it."""
    if not WINDOWS:
        return None
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, key) as k:
                return winreg.QueryInfoKey(k)[0]
        except OSError:
            continue
    return None


def _at(place: str) -> Path | None:
    p = Path(os.path.expandvars(place)).expanduser()
    return p if os.path.lexists(p) else None  # a Store app's is a link that can't be followed


def _open(what: str):
    if WINDOWS:
        os.startfile(what)
    elif MAC:
        subprocess.Popen(["open", what])
    else:
        webbrowser.open(what)


def make(chrome: OwnChrome, mac: bool = MAC) -> list[Account]:
    """In the order they are gone through. A Windows PC that came with only the new Outlook has its email on the web, as a Mac does."""
    on_the_web = mac or (WINDOWS and bool(chrome.chrome) and not Outlook().installed())
    return [WebMail(chrome) if on_the_web else Outlook(), WhatsApp(chrome), Spotify(), Discord(), Toddle(chrome)]


def bring_back(title: str):
    """Put the setup's window in front again once a sign-in elsewhere is done. Only Windows lets him; on a Mac he says so aloud."""
    if not WINDOWS:
        return

    def go():
        from ..actions.pc import _open_windows, _to_front

        try:
            window = next((w for w, t, _ in _open_windows() if t.startswith(title)), None)
            if window:
                _to_front(window)
        except Exception as e:
            print(f"[setup] his window stayed behind: {e.__class__.__name__}: {e}")
    threading.Thread(target=go, daemon=True).start()
