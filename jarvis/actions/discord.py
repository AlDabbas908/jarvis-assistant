"""Finding someone in the Discord app and typing a message to them, for the user to send.

Discord forbids automating a personal account ("self-bots"), so Jarvis stops one key short: he uses
Discord's own quick switcher (Ctrl+K) to open the chat, types the message in its box, and the user
presses Enter. He reads only the switcher's results and that box, through Windows' accessibility
interface, and types nothing until he has checked which chat is open.
"""
from __future__ import annotations

import re
import time

from .pc import ActionError

EDIT, COMBO, ITEM = 50004, 50003, 50007  # UI Automation control types
START_SECONDS = 25  # for Discord to open from cold
NO_SEARCH = "Discord's search didn't open. Try again once Discord is ready."
_SWITCHER = re.compile(r"quick switcher|selector rápido|cambiador rápido|commutateur rapide|sélecteur rapide|schnellwechsler|schnellwechsel|"
                       r"selettore rapido|cambio rapido|alternador rápido|seletor rápido|ال(?:تبديل|مبدل|محوّل) السريع", re.I)
_USER = r"(?:User|Usuario|Utilisateur|Benutzer|Nutzer|Utente|Usuário|Utilizador|مستخدم|المستخدم)"
_MESSAGE = re.compile(r"(?:message(?: à)?|envoyer un message à|mensaje (?:a|para)|enviar (?:un )?mensaje a|nachricht an|"
                      r"(?:invia (?:un )?)?messaggio a|(?:enviar )?mensagem (?:para|a)|conversar em|"
                      r"(?:إرسال )?رسالة (?:إلى|لـ)|مراسلة)\s*@(.+)", re.I)
_REMOVE = re.compile(r"remove attachment|eliminar (?:el )?(?:archivo )?adjunto|quitar (?:archivo )?adjunto|supprimer (?:la )?pièce jointe|"
                     r"anhang entfernen|rimuovi allegato|remover anexo|إزالة المرفق|حذف المرفق", re.I)


def _recipient(label: str) -> str:
    """Only a direct message box names a person with @. Never match part of a name or a #channel."""
    m = _MESSAGE.fullmatch(label.strip())
    return m[1].lower() if m else ""


def parse_person(label: str) -> tuple[str, str] | None:
    """ "Abbas H, User, abbas_h" -> ("Abbas H", "abbas_h"). None for a server, channel or group."""
    m = re.fullmatch(rf"(?P<shown>.+)[,،]\s*{_USER}[,،]\s*(?P<user>[^\s,،]+)", label or "", re.I)
    return (m["shown"].strip(), m["user"].strip()) if m else None


def same_text(a: str, b: str) -> bool:
    flat = lambda s: re.sub(r"[\s\u200b\ufeff]+", "", s or "")
    return flat(a) == flat(b)


class Discord:
    def __init__(self, pc, view=None, sleep=time.sleep):
        self.pc, self.sleep = pc, sleep
        self._view = view

    @property
    def view(self):
        if self._view is None:
            from ..mac import IS_MAC

            if IS_MAC:
                from ..mac.discord import MacDiscordWindow

                self._view = MacDiscordWindow()
            else:
                self._view = DiscordWindow()
        return self._view

    def _bring_up(self):
        if self.view.find():
            if self.view.to_front():
                return
            raise ActionError("Windows wouldn't let me bring Discord to the front.")
        self.pc.open("Discord")
        for _ in range(int(START_SECONDS / 0.5)):
            self.sleep(0.5)
            if self.view.find() and self.view.ready():
                if self.view.to_front():
                    return
        raise ActionError("Discord is taking too long to open. Ask me again once it's up.")

    def search(self, name: str) -> list[tuple[str, str]]:
        """(name shown, username) of each person the quick switcher offers. Leaves it open."""
        self._bring_up()
        self.view.wait_ready()
        self.pc.press("ctrl+k")
        self._until(self.view.switcher_open, 3, NO_SEARCH)
        self.sleep(0.2)
        if not self.view.in_front():
            raise ActionError("Another window came to the front, so I've stopped.")
        self.pc.type_text("@" + name)
        self._until(lambda: same_text(self.view.query(), "@" + name), 3, "I couldn't type in Discord's search.")
        seen, same = None, 0
        for _ in range(12):  # the list settles as Discord looks further
            self.sleep(0.25)
            now = self.view.results()
            same = same + 1 if now == seen else 0
            seen = now
            if same >= (2 if now else 5):
                break
        return [p for p in map(parse_person, seen or []) if p]

    def cancel_search(self):
        if self.view.in_front() and self.view.switcher_open():
            self.pc.press("esc")

    def open_chat(self, username: str) -> str:
        """Open the chat with a person the last search() found. Returns the name on its message box."""
        people = [parse_person(l) or ("", "") for l in self.view.results()]
        shown = next((s for s, user in people if user.lower() == username.lower()), None)
        if shown is None:
            self.cancel_search()
            raise ActionError(f"I couldn't find {username} on Discord.")
        if hasattr(self.view, "pick"):  # a Mac says which result is whose, not which one is highlighted
            if not self.view.pick(username):
                self.cancel_search()
                raise ActionError("I couldn't pick them in Discord's search.")
            return self._opened(shown)
        for _ in range(len(people) + 5):
            if (parse_person(self.view.chosen()) or ("", ""))[1].lower() == username.lower():
                break
            self._press("down")
            self.sleep(0.12)
        else:
            self.cancel_search()
            raise ActionError("I couldn't pick them in Discord's search.")
        self._press("enter")
        return self._opened(shown)

    def _opened(self, shown: str) -> str:
        # "Message @Abbas" is the box of a chat with one person; a channel's is "Message #general".
        self._until(lambda: not self.view.switcher_open() and _recipient(self.view.box_name()) == shown.lower(), 6,
                    f"I opened Discord but couldn't be sure it was the chat with {shown}, so I've typed nothing.")
        return shown

    def fill(self, text: str, replacing: str = ""):
        """Type the message in the open chat's box, without sending it. replacing: what Jarvis typed there before."""
        there = self.view.box_text()
        if there.strip() and not (replacing and same_text(there, replacing)):
            raise ActionError("There's something half-written in that chat already, so I've left it alone. Send it or clear it, then ask me again.")
        self.view.focus_box()
        self._until(self.view.box_focused, 2, "I couldn't get into Discord's message box, so I've typed nothing.")
        if there.strip():
            self._press("ctrl+a")
            self._press("backspace")
        for i, line in enumerate(text.lstrip("/").split("\n")):  # a leading slash would be a Discord command
            if i:
                self._press("shift+enter")
            if line:
                if not self.view.in_front():
                    raise ActionError("Another window came to the front while I was typing, so the message in Discord isn't finished.")
                self.pc.type_text(line)
        self._until(lambda: same_text(self.view.box_text(), text.lstrip("/")), 2,
                    "I typed it, but what's in Discord's box doesn't look right. Check it before you send it.")

    def attach(self, file):
        """Paste a file into the open chat, without sending it."""
        if not hasattr(self.view, "shows"):
            raise ActionError("I can only put files in Discord on Windows.")
        if self.view.box_text().strip():
            raise ActionError("There's something half-written in that chat already, so I've left it alone. Send it or clear it, then ask me again.")
        self.view.focus_box()
        self._until(self.view.box_focused, 2, "I couldn't get into Discord's message box, so I've put nothing in it.")
        self.view.paste_file(file, lambda: self._press("ctrl+v"))
        self._until(lambda: self.view.shows(file.stem), 8, "I pasted it, but I can't see it in Discord. Check the chat before you press Enter.")

    def attached(self, shown: str, file) -> bool | None:
        """Whether the file is still waiting there. None: another chat or no window, so can't tell."""
        if not self.view.find() or _recipient(self.view.box_name()) != shown.lower():
            return None
        return self.view.shows(file.stem)

    def waiting(self, shown: str, text: str) -> bool | None:
        """Whether the message is still sitting in the box. None: another chat or no window, so can't tell."""
        if not self.view.find() or _recipient(self.view.box_name()) != shown.lower():
            return None
        return same_text(self.view.box_text(), text.lstrip("/"))

    def _press(self, keys: str):
        if not self.view.in_front():
            raise ActionError("Another window came to the front, so I've stopped.")
        self.pc.press(keys)

    def _until(self, true, seconds: float, otherwise: str):
        for _ in range(max(1, int(seconds / 0.15))):
            if true():
                return
            self.sleep(0.15)
        self.cancel_search()
        raise ActionError(otherwise)


class DiscordWindow:
    """Discord's window, read through UI Automation (Windows only)."""

    def __init__(self):
        self._uia = self._mod = self.window = None

    def _start(self):
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitialize()  # requests may come from any thread
        except OSError:
            pass  # that thread is set up another way already
        if self._uia is None:
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient

            self._mod = UIAutomationClient
            self._uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}",
                                                     interface=UIAutomationClient.IUIAutomation)

    def find(self) -> bool:
        from .pc import _open_windows

        self._start()
        self.window = next((w for w, _, program in _open_windows() if program.lower() in ("discord.exe", "discordptb.exe", "discordcanary.exe")), None)
        return self.window is not None

    def to_front(self) -> bool:
        from .pc import _to_front

        return _to_front(self.window)

    def in_front(self) -> bool:
        import win32gui

        return win32gui.GetForegroundWindow() == self.window

    def _all(self, *kinds) -> list:
        """Every element of these kinds, now."""
        import comtypes

        u, m = self._uia, self._mod
        want = None
        for k in kinds:
            one = u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, k)
            want = one if want is None else u.CreateOrCondition(want, one)
        try:
            found = u.ElementFromHandle(self.window).FindAll(m.TreeScope_Descendants, want)
            return [found.GetElement(i) for i in range(found.Length)]
        except comtypes.COMError:  # the page changed under it
            return []

    @staticmethod
    def _of(e, what: str, default=""):
        import comtypes

        try:
            return getattr(e, what) or default
        except comtypes.COMError:
            return default

    def ready(self) -> bool:
        """Past the loading screen: Discord's server and channel lists are there."""
        return len(self._all(ITEM)) > 3

    def wait_ready(self):
        for _ in range(40):  # Chromium builds this only once it is asked for
            if self.ready():
                return
            time.sleep(0.15)
        raise ActionError("Discord isn't showing me its window. Is it signed in?")

    def _switcher(self):
        fields = self._all(COMBO, EDIT)
        for e in fields:
            if self._of(e, "CurrentAutomationId").startswith("quick-switcher"):
                return e
        return next((e for e in fields if _SWITCHER.search(self._of(e, "CurrentName"))), None)

    def switcher_open(self) -> bool:
        return self._switcher() is not None

    def query(self) -> str:
        """What is typed in the quick switcher."""
        return self._text(self._switcher())

    def _items(self) -> list:
        return [e for e in self._all(ITEM) if self._of(e, "CurrentAutomationId").startswith("quick-switcher")]

    def results(self) -> list[str]:
        return [self._of(e, "CurrentName") for e in self._items()]

    def chosen(self) -> str:
        return next((self._of(e, "CurrentName") for e in self._items() if self._of(e, "CurrentHasKeyboardFocus", 0)), "")

    def _box(self):
        fields = self._all(EDIT, COMBO)
        for e in fields:
            if self._of(e, "CurrentAutomationId") in ("message-input", "chat-messages-input", "channel-textarea"):
                return e
        return next((e for e in fields if _recipient(self._of(e, "CurrentName"))), None)

    def box_name(self) -> str:
        e = self._box()
        return self._of(e, "CurrentName") if e else ""

    def box_focused(self) -> bool:
        e = self._box()
        return bool(e and self._of(e, "CurrentHasKeyboardFocus", 0)) and self.in_front()

    def focus_box(self):
        import comtypes

        e = self._box()
        try:
            if e and not e.CurrentHasKeyboardFocus:
                e.SetFocus()
        except comtypes.COMError:
            pass  # box_focused says how it went

    def box_text(self) -> str:
        return self._text(self._box())

    def paste_file(self, file, press):
        """Paste a file as if it had been copied in a folder, then put the clipboard back."""
        from .clipboard import Desk

        Desk(None).paste_file(file, press)

    def shows(self, name: str) -> bool:
        """Whether a file by that name is waiting above the message box: there it comes with a button to take it out again."""
        texts = [self._of(e, "CurrentName") for e in self._all(50000, 50020, 50026, 50005, ITEM)]  # button, text, group, link
        return any(name.lower() in t.lower() for t in texts) and any(_REMOVE.search(t) for t in texts)

    def _text(self, e) -> str:
        m = self._mod
        if not e:
            return ""
        import comtypes

        try:
            p = e.GetCurrentPattern(m.UIA_TextPatternId)
            if p:
                return p.QueryInterface(m.IUIAutomationTextPattern).DocumentRange.GetText(-1)
            p = e.GetCurrentPattern(m.UIA_ValuePatternId)
            return p.QueryInterface(m.IUIAutomationValuePattern).CurrentValue or "" if p else ""
        except comtypes.COMError:
            return ""
