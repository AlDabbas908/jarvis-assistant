"""Where a Mac's sound comes out, through Core Audio: the same methods as sound.py's WindowsSound.

macOS has no volume for each program, so of the other programs only Spotify is turned down while the
user talks to Jarvis, with Spotify's own volume.
"""
from __future__ import annotations

import ctypes
import functools
import time
from ctypes import byref, c_uint32, c_void_p, sizeof

from ..actions.pc import ActionError
from ..actions.sound import Output
from . import music, osa


class _Address(ctypes.Structure):
    _fields_ = [("selector", c_uint32), ("scope", c_uint32), ("element", c_uint32)]


def _code(four: str) -> int:
    return int.from_bytes(four.encode("ascii"), "big")


SYSTEM = 1  # kAudioObjectSystemObject


@functools.lru_cache(1)
def _core():
    try:
        audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        text = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    except OSError as e:
        raise ActionError("I can only do that on a Mac.") from e
    audio.AudioObjectGetPropertyDataSize.argtypes = [c_uint32, c_void_p, c_uint32, c_void_p, c_void_p]
    audio.AudioObjectGetPropertyData.argtypes = [c_uint32, c_void_p, c_uint32, c_void_p, c_void_p, c_void_p]
    audio.AudioObjectSetPropertyData.argtypes = [c_uint32, c_void_p, c_uint32, c_void_p, c_uint32, c_void_p]
    text.CFStringGetCString.argtypes = [c_void_p, ctypes.c_char_p, ctypes.c_long, c_uint32]
    text.CFRelease.argtypes = [c_void_p]
    return audio, text


def _size(thing: int, selector: str, scope: str = "glob") -> int:
    n = c_uint32()
    wrong = _core()[0].AudioObjectGetPropertyDataSize(thing, byref(_Address(_code(selector), _code(scope), 0)), 0, None, byref(n))
    return 0 if wrong else n.value


def _read(thing: int, selector: str, into, scope: str = "glob"):
    n = c_uint32(sizeof(into))
    if _core()[0].AudioObjectGetPropertyData(thing, byref(_Address(_code(selector), _code(scope), 0)), 0, None, byref(n), byref(into)):
        raise ActionError("macOS wouldn't tell me about the sound.")
    return into


def _text(thing: int, selector: str) -> str:
    cf = _core()[1]
    s = _read(thing, selector, c_void_p())
    if not s.value:
        return ""
    buf = ctypes.create_string_buffer(512)
    cf.CFStringGetCString(s, buf, 512, 0x08000100)  # UTF-8
    cf.CFRelease(s)
    return buf.value.decode("utf-8", "replace")


def _devices() -> list[int]:
    n = _size(SYSTEM, "dev#") // 4
    return list(_read(SYSTEM, "dev#", (c_uint32 * n)())) if n else []


def _default() -> int:
    return _read(SYSTEM, "dOut", c_uint32()).value


def something_on() -> bool:
    """Whether any program has sound going out just now."""
    try:
        return bool(_read(_default(), "gone", c_uint32()).value)
    except ActionError:
        return True


def on_a_call() -> bool:
    """On recent Macs Core Audio knows which apps are taking input. Jarvis's own mic doesn't count."""
    from ..calls import _CALLS

    try:
        n = _size(SYSTEM, "prs#") // 4  # kAudioHardwarePropertyProcessObjectList
        processes = _read(SYSTEM, "prs#", (c_uint32 * n)()) if n else ()
    except ActionError:
        return True  # if the list changed while reading it, stay quiet
    for process in processes:
        try:
            if _read(process, "piri", c_uint32()).value:
                app = _text(process, "pbid")
                if _CALLS.search(app) or "safari" in app.lower():
                    return True
        except ActionError:  # an app may have closed
            continue
    return False


class MacSound:
    def outputs(self) -> list[Output]:
        return [Output(_text(d, "uid "), _text(d, "lnam")) for d in _devices() if _size(d, "stm#", "outp")]

    def inputs(self) -> list[Output]:
        return [Output(_text(d, "uid "), _text(d, "lnam")) for d in _devices() if _size(d, "stm#", "inpt")]

    def current(self) -> str:
        return _text(_default(), "uid ")

    def switch(self, output_id: str):
        device = next((d for d in _devices() if _text(d, "uid ") == output_id), None)
        if device is None:
            raise ActionError("That isn't connected any more.")
        for which in ("dOut", "sOut"):  # what plays, and the alerts
            wrong = _core()[0].AudioObjectSetPropertyData(SYSTEM, byref(_Address(_code(which), _code("glob"), 0)), 0, None, 4, byref(c_uint32(device)))
            if wrong and which == "dOut":
                raise ActionError("macOS wouldn't switch the sound over.")
        for _ in range(20):  # it takes a moment to show
            if self.current() == output_id:
                return
            time.sleep(0.05)
        raise ActionError("macOS wouldn't switch the sound over.")

    def others_playing(self) -> bool:
        return any(music.playing(app) for app in music.PLAYERS)

    def volumes(self) -> dict[str, float]:
        try:
            return {"Spotify": int(osa('tell application "Spotify" to get sound volume')) / 100} if music.open_("Spotify") else {}
        except (ActionError, ValueError):
            return {}

    def set_volumes(self, levels: dict[str, float]):
        if "Spotify" in levels and music.open_("Spotify"):
            osa(f'tell application "Spotify" to set sound volume to {round(100 * levels["Spotify"])}')

    def mute(self, silent: bool):
        osa(f"set volume output muted {'true' if silent else 'false'}")


def output_named(sd) -> int | None:
    """sounddevice's number for the output macOS is set to now, so Jarvis's voice follows a switch. None: the usual one."""
    try:
        name = _text(_default(), "lnam")
        return next((i for i, d in enumerate(sd.query_devices()) if d["name"] == name and d["max_output_channels"] > 0), None)
    except Exception:
        return None
