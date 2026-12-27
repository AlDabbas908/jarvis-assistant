"""Which microphone he hears the user with, and which speakers or headset he talks through.

Both are his own and leave the computer's alone, so games and music stay where they are. They are chosen under Sound in his settings or by asking (sound_choice.py),
and kept by name (voice.microphone and voice.speaker in config.yaml). Empty is whatever the computer uses. While a chosen one isn't connected he goes by the
computer's too, and he returns to it once it is back (look()).

PortAudio, which plays and records for him, reads its list of devices only when it starts. Reading it again ends every sound, so that waits for
a quiet moment. Windows numbers its devices in order: once one has come or gone, a number on the old list can be another device's, so none is used until then.
"""
from __future__ import annotations

import re
import sys
import threading
import time
from contextlib import contextmanager

from .mac import IS_MAC

IS_WINDOWS = sys.platform == "win32"
KEYS = {"mic": "microphone", "voice": "speaker"}  # what each is called under voice: in config.yaml
LOOK_EVERY = 3.0
SOON = 0.3          # after the user has chosen another one
LET_BE = 60.0       # seconds before one that couldn't be opened is tried again
CUT = 31            # Windows' oldest way to make a sound, which PortAudio goes by, gives only this much of a name
_NUMBER = re.compile(r"(^|\()\d+- ")  # "Microphone (2- USB Audio)": the same one in another socket


def _winmm() -> tuple:
    """What Windows has connected, in the order PortAudio numbers it."""
    import ctypes

    class Caps(ctypes.Structure):  # WAVEINCAPSW and WAVEOUTCAPSW both begin so
        _pack_ = 1
        _fields_ = [("made_by", ctypes.c_ushort), ("product", ctypes.c_ushort), ("version", ctypes.c_uint), ("name", ctypes.c_wchar * 32), ("more", ctypes.c_byte * 32)]
    winmm, found = ctypes.windll.winmm, []
    for count, ask, size in ((winmm.waveInGetNumDevs, winmm.waveInGetDevCapsW, 80), (winmm.waveOutGetNumDevs, winmm.waveOutGetDevCapsW, 84)):
        for i in range(count()):
            caps = Caps()
            ask(ctypes.c_size_t(i), ctypes.byref(caps), size)
            found.append((size, caps.name))
    return tuple(found)


def _core_audio():
    """What tells the full names of what is connected now: outputs() and inputs(). None where only PortAudio can."""
    if IS_MAC:
        from .mac.sound import MacSound

        return MacSound()
    if IS_WINDOWS:
        from .actions.sound import WindowsSound

        return WindowsSound()
    return None


def _same(name: str) -> str:
    return _NUMBER.sub(r"\1", name).strip().casefold()


def _match(wanted: str, names: list[str]) -> str:
    """The one of `names` that was chosen, or "" while it isn't there."""
    return next((n for n in names if n == wanted), None) or next((n for n in names if _same(n) == _same(wanted)), "")


def _spoken(name: str) -> str:
    """ "Microphone (Razer Seiren V2 X)" -> "Razer Seiren V2 X"."""
    outer, _, inner = _NUMBER.sub(r"\1", name).partition(" (")
    said = inner.rstrip(")") if inner and re.fullmatch(r"microphone|speakers?|headphones?|headset|headset microphone|microphone array", outer, re.I) else outer
    return re.sub(r" Stereo$", "", said) or name


class SoundDevices:
    def __init__(self, system=None, snapshot=None, clock=time.monotonic):
        """system: tells what is connected (_core_audio). snapshot: something that changes whenever a device comes or goes."""
        self._voice: dict = {}      # the running config's `voice:`, so that what is set in it holds at once
        self._sound: dict = {}      # and its `sound:`, where the user names their own speakers and headphones
        self._system, self._snapshot, self.clock = system, snapshot or self._now, clock
        self._made = system is not None
        self._read_at = None        # the snapshot when PortAudio last read its list
        self._let_be: dict[str, float] = {}
        self._vain: set[str] = set()  # chosen and connected, but not on PortAudio's list, even read anew
        self._soon = threading.Event()
        self._playing, self._lock = 0, threading.Lock()
        self.using = {"mic": "", "voice": ""}  # what each was last opened on. "" is the computer's own
        self.mic = None             # the Microphone, once there is one
        self.hears = False          # whether there will be one. Until it is there it may be opening this moment
        self.busy = lambda: False   # whether somebody is being listened to, or he is at something

    def follow(self, cfg):
        self._voice, self._sound = cfg.voice, cfg.raw.get("sound") or {}
        if self._read_at is None:  # his first-run setup may have had PortAudio read it already
            self._remember()

    # ---------- what there is ----------
    def _core(self):
        if not self._made:
            self._system, self._made = _core_audio(), True
        return self._system

    @staticmethod
    def _now():
        if IS_WINDOWS:
            return _winmm()
        if IS_MAC:
            from .mac.sound import _devices

            return tuple(_devices())
        return ()

    def _look(self):
        try:
            return self._snapshot()
        except Exception:
            return ()

    def _remember(self):
        self._read_at = self._look()

    @property
    def behind(self) -> bool:
        """Whether a device has come or gone since PortAudio read its list."""
        return self._look() != self._read_at

    def connected(self, kind: str) -> list[str]:
        """The full names of the microphones ("mic") or of what he can talk through ("voice"), as the computer itself calls them."""
        try:
            core = self._core()
            if core:
                names = [o.name for o in (core.inputs() if kind == "mic" else core.outputs())]
            else:
                import sounddevice as sd

                names = [name for _, name in self._listed(sd, kind)]
        except Exception as e:
            print(f"[sound] couldn't tell what is connected ({e.__class__.__name__}: {e}).")
            return []
        return sorted(dict.fromkeys(n for n in names if n), key=lambda n: "hands-free" in n.lower())  # a headset's twin for calls sounds like a telephone: last

    @staticmethod
    def _listed(sd, kind: str) -> list[tuple[int, str]]:
        """PortAudio's (number, name) of each. On Windows by MME, the only one of its ways there that both changes the rate and waits while playing."""
        way, channels = "input" if kind == "mic" else "output", "max_input_channels" if kind == "mic" else "max_output_channels"
        apis = list(sd.query_hostapis())
        api = next((a for a in apis if a["name"] == "MME"), None) if IS_WINDOWS else apis[sd.default.hostapi] if apis else None
        if not api:
            return []
        numbers = [i for i in api["devices"] if sd.query_devices(i)[channels] > 0]
        if IS_WINDOWS:
            numbers = numbers[1:]  # the first is the Sound Mapper, for whatever Windows is set to
        return [(i, sd.query_devices(i)["name"]) for i in numbers]

    # ---------- which one ----------
    def wanted(self, kind: str) -> str:
        return str(self._voice.get(KEYS[kind]) or "").strip()

    def target(self, kind: str) -> str:
        """The chosen one, by the name it has now. "" for the computer's own: none was chosen, it isn't there, or it wouldn't open."""
        wanted = self.wanted(kind)
        if not wanted or kind in self._vain or self.clock() < self._let_be.get(kind, float("-inf")):
            return ""
        name = _match(wanted, self.connected(kind))
        return "" if self.alike(kind, name) else name

    def alike(self, kind: str, name: str) -> bool:
        """Whether another one has the same name as far as Windows gives it here, so that either could be opened for it."""
        return IS_WINDOWS and bool(name) and any(n != name and n[:CUT].strip() == name[:CUT].strip() for n in self.connected(kind))

    def number(self, sd, kind: str) -> int | None:
        """PortAudio's number for the chosen one, to open it by. None: the computer's own."""
        self.using[kind] = ""
        name = self.target(kind)
        if not name or IS_WINDOWS and self.behind:
            return None
        try:
            found = next((i for i, listed in self._listed(sd, kind) if listed == name or IS_WINDOWS and listed.strip() == name[:CUT].strip()), None)
        except Exception as e:
            print(f"[sound] couldn't find {name} ({e.__class__.__name__}: {e}).")
            return None
        if found is not None:
            self.using[kind] = name
        return found

    def failed(self, kind: str, error):
        """The chosen one wouldn't open: another program may have it to itself."""
        if self.using[kind]:
            print(f"[sound] {self.using[kind]} wouldn't open ({error}). On with the one the computer uses.")
            self.using[kind], self._let_be[kind] = "", self.clock() + LET_BE

    def chosen(self):
        """The user has just chosen another one."""
        self._let_be.clear()
        self._vain.clear()
        self._soon.set()

    # ---------- PortAudio's list ----------
    @contextmanager
    def playing(self):
        """Around a sound of his that doesn't hold voice_out.PLAYING: PortAudio may not be started again under it."""
        with self._lock:
            self._playing += 1
        try:
            yield
        finally:
            with self._lock:
                self._playing -= 1

    @property
    def may_read(self) -> bool:
        return not self._playing

    def read_again(self, sd):
        """Have PortAudio read its list again. Nothing may be recording, and PLAYING must be held. With another sound of his on (playing()) it stays as it is."""
        with self._lock:  # so that none begins meanwhile
            if self._playing:
                return
            now = self._look()
            sd._terminate()
            sd._initialize()
            self._read_at = now
            self._vain.clear()

    # ---------- keeping to it ----------
    def look(self) -> bool:
        """Go over to what is chosen, if he isn't on it. False if that has to wait."""
        asked, mic = self._soon.is_set(), self.mic
        on = getattr(mic, "on", "") if mic else ""
        if not (on or self.wanted("mic") or self.wanted("voice")):
            self._soon.clear()
            return True
        if self.behind:
            self._vain.clear()
        target = {kind: self.target(kind) for kind in KEYS}
        there = bool(mic and getattr(mic, "there", False))  # while there is none, it looks for one itself
        lost = there and bool(on) and not target["mic"]
        read = self.behind and (any(target.values()) or lost)
        if not read and not (there and on != target["mic"]):
            self._soon.clear()
            return True
        if self.busy() and not asked and not (lost and self.wanted("mic")):
            return False
        if read:
            if not self._read():
                return False
        else:
            mic.look_again(read=False)
        if there and target["mic"] and mic.on != target["mic"] and target["mic"] == self.target("mic") and not self.behind:  # PortAudio doesn't have it: not again until its list changes
            self._vain.add("mic")
        self._soon.clear()
        return True

    def _read(self) -> bool:
        from .voice_out import PLAYING

        if not self.may_read or self.hears and not self.mic or not PLAYING.acquire(blocking=False):
            return False
        try:
            if self.mic:
                self.mic.look_again()
            else:
                import sounddevice as sd

                self.read_again(sd)
            return True
        finally:
            PLAYING.release()

    def run(self, stop):
        while not stop.is_set():
            try:
                done = self.look()
            except Exception as e:
                print(f"[sound] couldn't look after the microphone and the speaker ({e.__class__.__name__}: {e}).")
                self._soon.clear()
                done = True
            if done or not self._soon.is_set():
                self._soon.wait(LOOK_EVERY)
            else:
                stop.wait(SOON)

    # ---------- for his settings ----------
    def options(self, kind: str) -> tuple:
        names = self.connected(kind)
        short = [_spoken(n) for n in names]
        return (("", "Same as computer"), *((n, s if short.count(s) == 1 else n) for n, s in zip(names, short)))

    def about(self, kind: str) -> str:
        """The line under it."""
        wanted = self.wanted(kind)
        now = _match(wanted, self.connected(kind)) if wanted else ""
        if self.alike(kind, now):
            return "Windows gives two of yours the same name here, so he can't tell them apart and uses your computer's own."
        if wanted and not now:
            return "That one isn't connected now, so he uses your computer's own until it's back."
        return "What he hears you with. Other apps keep their own." if kind == "mic" else \
            "Only his voice. Music, games and the small sounds of his screen stay where your computer has them."


HIS = SoundDevices()  # one for all that plays and records
