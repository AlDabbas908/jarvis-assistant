"""The Terminal window Jarvis runs in, put out of sight once he is up. On Windows start.py runs him without one.

He has to run in Terminal, as that is what macOS gave the microphone and the other permissions to. So the window is only hidden, and Terminal
itself stays in the Dock. run_jarvis.command says which window it is, if he was started by his icon, and brings it back if he stops because
of an error.
"""
from __future__ import annotations

import os
import re
import threading

from . import osa

WINDOW = "JARVIS_TERMINAL"  # the number Terminal knows his window by


def hide(run=osa) -> bool:
    number = os.environ.get(WINDOW, "")
    if not re.fullmatch(r"\d+", number):
        return False
    try:  # with another tab in it, it is the user's too
        return run(f'tell application "Terminal"\nif (count of tabs of window id {number}) is not 1 then return "shared"\n'
                   f'set visible of window id {number} to false\nend tell\nreturn "hidden"') == "hidden"
    except Exception as e:  # not allowed to, perhaps: then it stays where it is
        print(f"His Terminal window stays: {e}")
        return False


def hide_soon():
    threading.Thread(target=hide, name="terminal", daemon=True).start()
