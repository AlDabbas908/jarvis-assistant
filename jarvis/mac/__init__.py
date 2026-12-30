"""Jarvis on a Mac. Everything that touches macOS is in this package; the rest of Jarvis asks for it by name.

The Windows code stays where it was, in jarvis/actions. Where one of its classes does something to the
computer, the class here with the same methods is used instead when `IS_MAC` is true.
"""
from __future__ import annotations

import re
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
TERMINAL = "Terminal"  # the app Jarvis runs in, which is the one macOS asks about


class NotAllowed(RuntimeError):
    """macOS wants the user to allow something first."""


def ask_to_allow(what: str, pane: str) -> str:
    """What to say when a macOS permission is missing. pane: its name in Privacy and Security."""
    return (f"macOS won't let me {what} yet. Open System Settings, Privacy and Security, {pane}, "
            f"switch on {TERMINAL}, then restart me.")


def osa(script: str, *args: str, timeout: float = 15, own_handler: bool = False, input_text: str | None = None, private: bool = False) -> str:
    """Run a line or more of AppleScript. args reach it as `item 1 of argv` and so on, so nothing said by the
    user is ever part of the script itself. Set own_handler for a script that declares its own run handler.
    Large private arguments can go through stdin instead of the process list.
    private: an error from the app may quote private text. Never print or repeat it."""
    from ..actions.pc import ActionError

    if args and not own_handler:
        script = f"on run argv\n{script}\nend run"
    try:
        extra = {"input": input_text} if input_text is not None else {}
        p = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=timeout, **extra)
    except subprocess.TimeoutExpired as e:
        if private:  # TimeoutExpired includes argv, which can contain an entire email.
            raise ActionError("Mail didn't answer in time. Check whether macOS is asking for permission.") from None
        raise ActionError("macOS didn't answer. It may be waiting for you to allow something.") from e
    except OSError as e:
        raise ActionError("I can only do that on a Mac.") from e
    if p.returncode == 0:
        return p.stdout.rstrip("\n")
    wrong = p.stderr.strip()
    if private:
        if "-1743" in wrong:
            raise ActionError(f"macOS denied access to Mail. Open System Settings, Privacy and Security, Automation, "
                              f"then allow {TERMINAL} to control Mail and try again.")
        raise ActionError("Mail didn't answer. It may be offline or still loading.")
    if input_text is not None:
        if "-1743" in wrong:
            raise ActionError(ask_to_allow("control that app", "Automation"))
        raise ActionError("macOS wouldn't do that.")
    if "-1743" in wrong:
        app = re.search(r"Not authorized to send Apple events to (.+?)\.", wrong)
        raise ActionError(ask_to_allow(f"control {app[1] if app else 'that app'}", "Automation"))
    if "-25211" in wrong or "-1719" in wrong or "assistive" in wrong:
        raise ActionError(ask_to_allow("use the keyboard and other apps' windows", "Accessibility"))
    if input_text is None:  # errors can repeat private cell contents
        print(f"[mac] {wrong}")
    raise ActionError("macOS wouldn't do that.")


# ---------- words ----------
_MAC = re.compile(r"\b(the|my|this|your|a) mac(?: ?book)?(?: (?:air|pro))?\b(?! (?:and cheese|version|app|apps|store|mini|studio|address))", re.I)
_BARE = re.compile(r"\b(shut down|shutdown|restart|reboot|lock|sleep|wake) mac(?: ?book)?\b", re.I)


def heard(text: str) -> str:
    """ "restart my Mac" as "restart my computer", which is what every phrase he knows is written for."""
    return _BARE.sub(r"\1 the computer", _MAC.sub(r"\1 computer", text)) if IS_MAC else text


_SAID = [(re.compile(p), w) for p, w in (
    (r"\bI can only do that on Windows\b", "I can't do that on a Mac yet"),
    (r"\bI can only use the screen on Windows\b", "I can't use the screen on this Mac"),
    (r"\bOutlook only works on Windows\b", "I can't read Outlook on a Mac yet"),
    (r"\bEmail only works on Windows\b", "I can't do that with email on a Mac yet"),
    (r"\bWindows (wouldn't|won't|says|didn't|doesn't)\b", r"macOS \1"),
    (r"\b([Tt])he [Rr]ecycle [Bb]in\b", r"\1he Bin"), (r"\b[Rr]ecycle [Bb]in\b", "Bin"),
    (r"\bFile Explorer\b", "Finder"), (r"\bCtrl\+", "Command "),
    (r"\b([Tt]he|[Tt]his|[Yy]our|[Mm]y) PC\b", r"\1 Mac"),
)]


def said(text: str) -> str:
    """What he is about to say about the computer, in a Mac's words. Not for an answer from a model, which may be about anything."""
    if IS_MAC:
        for find, word in _SAID:
            text = find.sub(word, text)
    return text
