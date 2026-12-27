"""Noticing that the microphone is there but gives nothing: switched off on the headset itself, the wrong one chosen, or kept from
him by the system. (One that is unplugged is noticed in voice_in.py.) A real microphone hisses a little even in a quiet room,
so nothing but zeros for a while is not somebody being quiet.

He says so once each time he is started, at a moment when he may speak up, and after that only when his window is clicked to talk.
Noise removal, such as NVIDIA Broadcast's, also gives nothing but zeros between words. A microphone that goes on and off like
that is found out and remembered, and never spoken about.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .mac import IS_MAC

LOOK_EVERY = 5.0
FROM_START = 25.0   # seconds of nothing since he was started
SINCE = 60.0        # or since there was some sound
BACK = 3.0          # sound this recent means that it works again
ON_AND_OFF = 3      # this many silences that ended by themselves, and it does that all the time


def trouble(user: str, chosen: bool = False) -> str:
    """chosen: he hears by one the user chose for him alone."""
    if chosen:
        return (f"I can't hear you, {user}. Nothing at all comes through the microphone you chose for me. "
                "It may be switched off, or you can choose another under Sound in my settings.")
    where = "System Settings, under Sound" if IS_MAC else "Windows' sound settings"
    return (f"I can't hear you, {user}. The microphone is connected, but nothing at all comes through it. "
            f"It may be switched off on the headset itself, or another one may be chosen in {where}.")


class MicWatch:
    def __init__(self, mic, say, may=lambda: True, muted=lambda: False, log=None, user: str = "sir", file: Path | None = None):
        """say: says something by himself. may: whether this is a moment for it. muted: whether the user has switched him deaf themselves."""
        self.mic, self.say, self.may, self.muted, self.log, self.user, self.file = mic, say, may, muted, log, user, file
        self.silent = self.told = self.spoken = False
        self.on = getattr(mic, "on", "")  # the one the user chose for him, if any
        self.on_and_off = self._known()

    def _known(self) -> bool:
        try:
            return bool(json.loads(self.file.read_text(encoding="utf-8")).get("on_and_off"))
        except (OSError, ValueError, AttributeError):
            return False

    def look(self):
        """Call it every few seconds."""
        nothing, on = self.mic.silent_for(), getattr(self.mic, "on", "")
        if on != self.on:  # another one, which may be the wrong one
            self.on, self.silent, self.told, self.spoken = on, False, False, False
        if not self.on_and_off and self.mic.silences >= ON_AND_OFF:
            self.on_and_off = True
            if self.file:
                try:
                    self.file.parent.mkdir(parents=True, exist_ok=True)
                    self.file.write_text(json.dumps({"on_and_off": True}), encoding="utf-8")
                except OSError as e:
                    print(f"(couldn't remember how the microphone behaves: {e})")
        if nothing < BACK:
            if self.silent:
                self._note(False)
                if self.told:
                    self.told = False
                    self.say(f"I can hear you again, {self.user}.")
            return
        if nothing < (SINCE if self.mic.heard_anything else FROM_START):
            return
        if not self.silent:
            self._note(True)
        if not (self.spoken or self.on_and_off or self.muted()) and self.may():
            self.spoken = self.told = True
            self.say(trouble(self.user, bool(self.on)))

    def _note(self, silent: bool):
        self.silent = silent
        if self.log:
            self.log.write("microphone", silent=silent, **({"on_and_off": True} if self.on_and_off else {}))

    def run(self, stop):
        while not stop.wait(LOOK_EVERY):
            try:
                self.look()
            except Exception as e:
                print(f"(couldn't check the microphone: {e.__class__.__name__}: {e})")
                return
