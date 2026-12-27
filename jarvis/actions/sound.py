"""Where sound comes out: "put it on the speaker", "back to my headset", and music going to the speaker by itself.

The switch is the one in Windows' own sound settings, so everything follows it: Spotify, the browser and Jarvis's own
voice. Calls keep the device they are on. Which devices count as the speaker and the headset is in config.yaml (`sound:`).

With music on a speaker the microphone hears it too. So while the user is talking to Jarvis the other programs are
turned down, and put back afterwards (restore), even if Jarvis was closed in between.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from ..games import running_game
from ..mac import IS_MAC
from .pc import ActionError

IS_WINDOWS = sys.platform == "win32"
HOLD_SECONDS = 2 * 3600  # how long music stays where the user last put the sound
SOUNDS = "Sound's"
QUIET = 0.15             # other programs' volume while the user is talking, as a share of what it was

_SPEAKER = re.compile(r"\b(?:loud ?)?speakers?\b", re.I)
_MACS_OWN = re.compile(r"\b(?:macbook|imac|mac ?mini|mac studio|studio display)\b.*\bspeakers?\b", re.I)  # with headphones plugged in they are called something else
_HEADPHONES = re.compile(r"\b(?:head ?sets?|head ?phones?|ear ?phones?|ear ?buds?|air ?pods?)\b", re.I)
_FILLER = {"the", "my", "a", "device", "output", "bluetooth", "big", "one", "please"}

# Where, at the end of a request, and the ways of asking for just that.
_WHERE = r"(?P<where>(?:(?:the|my) )?[\w'’-]+(?: [\w'’-]+){0,3})"
_MOVE = [re.compile(p, re.I) for p in (
    r"(?:put|switch|change|move|send|swap|set|play|get|stick|throw|have)(?: (?:it|this|that|everything|(?:the |my |this |that )?(?:sound|audio|music|song|spotify|output)))?"
    r"(?: (?:back|over))*(?: from (?:the |my )?[\w'’ -]+?)?(?: (?:back|over))* (?:to|on|onto|on to|into|through|out of) " + _WHERE,
    r"(?:go )?back (?:to|on|onto) " + _WHERE, r"use " + _WHERE, r"(?:on|through|to) " + _WHERE)]
_AT_END = re.compile(r"(?P<what>.+?) (?:on|through|from|out of|over) " + _WHERE, re.I)
_MUSIC = re.compile(r"\b(?:music|songs?|tunes?|playlists?|albums?|tracks?|spotify)\b", re.I)


@dataclass(frozen=True)
class Output:
    id: str
    name: str  # as Windows says it: "Headphones (LE-Skylarks Headset Stereo)"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", ""))


def _called(output: Output, name: str) -> bool:
    """Whether every word of `name` is in the output's, allowing for one misheard slightly."""
    theirs, wanted = _words(output.name), _words(name)
    return bool(wanted) and all(any(w == t or len(w) > 4 and SequenceMatcher(None, w, t).ratio() >= 0.8 for t in theirs) for w in wanted)


def _spoken(output: Output) -> str:
    """ "VG271 S (NVIDIA High Definition Audio)" -> "VG271 S", "Speakers (JBL Clip 5 Stereo)" -> "JBL Clip 5". """
    outer, _, inner = output.name.partition(" (")
    name = inner.rstrip(")") if inner and re.fullmatch(r"speakers?|headphones?|headset", outer, re.I) else outer
    return re.sub(r" Stereo$", "", name)


class Sound:
    """windows: Windows' sound settings (WindowsSound). speakers and headphones: device names from the config, best first.
    game: a function giving the game that is running, if any. file: keeps the volumes to put back."""

    def __init__(self, windows, speakers=(), headphones=(), music_to_speaker: bool = True, game=running_game,
                 file: Path | None = None, clock=time.time):
        self.windows, self.game, self.file, self.clock = windows, game, file, clock
        self.speakers, self.headphones, self.music_to_speaker = list(speakers), list(headphones), music_to_speaker
        self.own_voice = lambda: ""  # what Jarvis's voice alone comes out of, by name, when the user chose that (sound_devices.py)
        self._chosen_at: float | None = None  # when the user last said where sound should go
        self._lock = threading.Lock()
        self._turned_down: dict[str, list[float]] = {}  # program -> [its volume, what it was turned down to]
        self._quiet = False  # turned down now. Without it, what is left there is of programs closed since
        try:
            saved = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self._turned_down = {str(k): [float(v[0]), float(v[1])] for k, v in saved.items()}
        except (OSError, ValueError, TypeError, AttributeError, IndexError):
            pass

    # ---------- which device ----------
    def _pick(self, names: list[str], kind: re.Pattern) -> Output | None:
        """The first of `names` that is connected. With no names set, one that Windows calls that kind of thing."""
        outputs = self._outputs()
        for name in names:
            if (found := next((o for o in outputs if _called(o, name)), None)):
                return found
        return None if names else next((o for o in outputs if kind.search(o.name)), None)

    def _outputs(self) -> list[Output]:
        # A Bluetooth headset also has a "Hands-Free" output, for calls, that sounds like a telephone: last.
        return sorted(self.windows.outputs(), key=lambda o: "hands-free" in o.name.lower())

    def _name(self, o: Output) -> str:
        if any(_called(o, n) for n in self.headphones):
            return "your headset"
        return f"the {next((n for n in self.speakers if _called(o, n)), None) or _spoken(o)}"

    def _find(self, where: str) -> tuple[Output, str]:
        """(the output meant, what to say first)."""
        said = [w for w in _words(where) if w not in _FILLER]
        exact = [w for w in said if not _SPEAKER.fullmatch(w) and not _HEADPHONES.fullmatch(w)]
        if "airpods" in said:
            exact.append("airpods")
        if exact:
            name = " ".join(exact)
            if (found := next((o for o in self._outputs() if _called(o, name)), None)):
                return found, ""
            known = next((n for n in (*self.speakers, *self.headphones) if _called(Output("", n), name)), None)
            raise ActionError(f"The {known} isn't connected." if known else f"I couldn't find a sound device called {name}.")
        if _HEADPHONES.search(where):
            if (found := self._pick(self.headphones, _HEADPHONES)):
                return found, ""
            raise ActionError("Your headset isn't connected.")
        if (found := self._pick(self.speakers, _SPEAKER)):
            first = self.speakers[0] if self.speakers else ""
            return found, f"The {first} isn't connected, so sound's" if first and not _called(found, first) else ""
        if len(self.speakers) > 1:
            raise ActionError(f"Neither {' nor '.join(f'the {n}' for n in self.speakers)} is connected.")
        raise ActionError(f"The {self.speakers[0]} isn't connected." if self.speakers else "There's no speaker connected.")

    def knows(self, where: str) -> bool:
        """Whether this is somewhere sound can go: "the speaker", "my headset", "the JBL"."""
        said = [w for w in _words(where) if w not in _FILLER]
        exact = " ".join(w for w in said if not _SPEAKER.fullmatch(w) and not _HEADPHONES.fullmatch(w))
        if not exact:
            return bool(said)
        if any(_called(Output("", n), exact) for n in (*self.speakers, *self.headphones)):
            return True
        try:
            return bool(_SPEAKER.search(where) or _HEADPHONES.search(where)) and any(_called(o, exact) for o in self.windows.outputs())
        except Exception:
            return False

    # ---------- moving it ----------
    def use(self, where: str) -> str:
        """Send sound where the user said. Returns what to say."""
        output, first = self._find(where)
        self.windows.switch(output.id)
        self._chosen_at = self.clock()
        voice = self.own_voice()
        stays = f" My own voice stays on the {_spoken(Output('', voice))}." if voice and voice != output.name else ""
        return f"{first or SOUNDS} on {self._name(output)}.{stays}"

    def for_music(self) -> str | None:
        """Music is about to play: move to the speaker, unless the user has just said otherwise or is in a game,
        whose sound would go too. Returns what to say about it, if anything. Never raises."""
        if not self.music_to_speaker or not self.speakers:
            return None
        if self._chosen_at is not None and self.clock() - self._chosen_at < HOLD_SECONDS:
            return None
        try:
            before = self.windows.current()
            speaker = self._pick(self.speakers, _SPEAKER)
            if speaker is None:
                on = next((o for o in self.windows.outputs() if o.id == before), None)
                return f"No speaker's connected, so it's on {self._name(on)}." if on else None
            if speaker.id == before or self.game():
                return None
            self.windows.switch(speaker.id)
            return f"It's on {self._name(speaker)}."
        except Exception as e:
            print(f"[sound] couldn't move the music: {e}")
            return None

    def now(self) -> str:
        """The output in use, to go back to with put_back(). Empty if it can't be told."""
        try:
            return self.windows.current()
        except Exception:
            return ""

    def put_back(self, output_id: str):
        try:
            if output_id and self.windows.current() != output_id:
                self.windows.switch(output_id)
        except Exception as e:
            print(f"[sound] couldn't move it back: {e}")

    def about(self) -> str:
        """For the planner."""
        try:
            outputs, current = self._outputs(), self.windows.current()
        except Exception:
            outputs, current = [], ""
        on = next((self._name(o) for o in outputs if o.id == current), "")
        parts = [f"Their speakers, best first: {', '.join(self.speakers)}." if self.speakers else "",
                 f"Their headphones: {', '.join(self.headphones)}." if self.headphones else "",
                 f"Connected now: {', '.join(_spoken(o) for o in outputs)}." if outputs else "",
                 f"Sound is on {on} now." if on else "",
                 f"Your own voice alone is set to the {_spoken(Output('', voice))}." if (voice := self.own_voice()) else ""]
        return " ".join(p for p in parts if p)

    # ---------- hearing the user over the music ----------
    def around(self) -> tuple[str, bool]:
        """(the output in use, whether another program is playing on the speaker)."""
        try:
            current = self.windows.current()
            on = next((o for o in self.windows.outputs() if o.id == current), None)
            loud = on is not None and any(_called(on, n) for n in self.speakers)
            return current, bool(loud and self.windows.others_playing())
        except Exception:
            return "", False

    def on_speaker(self) -> bool:
        """Whether the sound comes out of one of the user's speakers. False when that can't be told: headphones on a cable are "Speakers" to Windows."""
        try:
            current = self.windows.current()
            on = next((o for o in self.windows.outputs() if o.id == current), None)
            return on is not None and (any(_called(on, n) for n in self.speakers) or bool(_MACS_OWN.search(on.name)))
        except Exception:
            return False

    def on_headphones(self) -> bool:
        """Whether it surely comes out of headphones, by their name or the user's settings."""
        try:
            current = self.windows.current()
            on = next((o for o in self.windows.outputs() if o.id == current), None)
            return on is not None and (any(_called(on, n) for n in self.headphones) or bool(_HEADPHONES.search(on.name)))
        except Exception:
            return False

    def noisy(self) -> bool:
        return self.around()[1]

    def quieten(self):
        """Turn the other programs down while the user talks, if they are playing on the speaker."""
        with self._lock:
            if self._quiet or not self.noisy():
                return
            try:
                left = {k: v[1] for k, v in self._turned_down.items()}  # one opened again is still as low as it was left
                self._turned_down.update({k: [v, v * QUIET] for k, v in self.windows.volumes().items() if v > 0 and abs(left.get(k, 2) - v) >= 0.02})
                self._quiet = bool(self._turned_down)
                self._save()  # first, so they come back even if Jarvis is closed now
                self.windows.set_volumes({k: v[1] for k, v in self._turned_down.items()})
            except Exception as e:
                print(f"[sound] couldn't turn the music down: {e}")

    def restore(self):
        """Put them back. One the user has changed since is left alone; one that isn't open waits."""
        with self._lock:
            if not self._turned_down:
                return
            try:
                now = self.windows.volumes()
                self.windows.set_volumes({k: v[0] for k, v in self._turned_down.items() if k in now and abs(now[k] - v[1]) < 0.02})
                self._turned_down = {k: v for k, v in self._turned_down.items() if k not in now}
                self._quiet = False
                self._save()
            except Exception as e:
                print(f"[sound] couldn't turn the music back up: {e}")

    def _save(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps(self._turned_down), encoding="utf-8")
            except OSError:
                pass


# ---------- what was asked ----------
def move_asked(text: str, knows) -> str | None:
    """Where to, for a request that is only about where sound goes. knows: Sound.knows."""
    for p in _MOVE:
        m = p.fullmatch(text.strip())
        if m and knows(m["where"]):
            return m["where"]
    said = re.sub(r"[.!?]+$", "", text.strip())  # "My headset.", straight after the music started somewhere else
    if re.fullmatch(r"(?:the|my) (?:\w+ )?\w+", said, re.I) and (_HEADPHONES.search(said) or _SPEAKER.search(said)) and knows(said):
        return said
    return None


def split_where(text: str, knows) -> tuple[str, str] | None:
    """ "play some Drake on the JBL" -> ("play some Drake", "the JBL")."""
    m = _AT_END.fullmatch(text.strip())
    return (m["what"], m["where"]) if m and knows(m["where"]) else None


def is_music(text: str) -> bool:
    return bool(_MUSIC.search(text))


# ---------- Windows ----------
class WindowsSound:
    """Windows' Core Audio, through comtypes. All of it runs on one thread, as COM likes it."""

    def __init__(self):
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="sound")
        self._com = None

    def _do(self, job, *args):
        if not IS_WINDOWS:
            raise ActionError("I can only do that on Windows.")

        def run():
            if self._com is None:
                self._com = _core_audio()  # COM is set up for the thread this runs on
            return job(self._com, *args)
        try:
            return self._thread.submit(run).result(timeout=5)
        except ActionError:
            raise
        except ImportError as e:
            raise ActionError("I'm missing a part I need for that. Run pip install -r requirements.txt, then restart me.") from e
        except Exception as e:
            raise ActionError("Windows wouldn't let me change where sound goes.") from e

    def outputs(self) -> list[Output]:
        return self._do(lambda com: com.outputs())

    def inputs(self) -> list[Output]:
        return self._do(lambda com: com.outputs(1))

    def current(self) -> str:
        return self._do(lambda com: com.current())

    def switch(self, output_id: str):
        self._do(lambda com: com.switch(output_id))
        if self.current() != output_id:
            raise ActionError("Windows wouldn't switch the sound over.")

    def others_playing(self) -> bool:
        """Whether a program other than Jarvis is making a sound, on the output in use."""
        for wait in (0, 0.04, 0.04):  # a beat of silence in a song isn't the end of it
            time.sleep(wait)
            if self._do(lambda com: com.loudest()) > 0.001:
                return True
        return False

    def sounding(self, exe: str) -> bool:
        """Whether one program ("chrome.exe") is making a sound."""
        import psutil

        for wait in (0, 0.3, 0.3):  # nobody talks all the time in a film
            time.sleep(wait)
            for pid in self._do(lambda com: com.heard()):
                try:
                    if psutil.Process(pid).name().lower() == exe:
                        return True
                except psutil.Error:  # gone since
                    pass
        return False

    def volumes(self) -> dict[str, float]:
        return self._do(lambda com: com.volumes())

    def set_volumes(self, levels: dict[str, float]):
        self._do(lambda com: com.set_volumes(levels))

    def mute(self, silent: bool):
        self._do(lambda com: com.mute(silent))

    def level(self) -> tuple[int, bool]:
        """How loud the output in use is, in percent, and whether it is muted."""
        return self._do(lambda com: com.level())

    def mic_level(self) -> tuple[int, bool] | None:
        """The same of the microphone in use. None if there is none."""
        return self._do(lambda com: com.level(mic=True) if com.has_mic() else None)

    def mute_mic(self, silent: bool):
        self._do(lambda com: com.mute(silent, mic=True))


def _core_audio():
    """The few parts of Core Audio used here (https://learn.microsoft.com/windows/win32/coreaudio/).
    Only the last interface, which sets the default device, isn't documented; every volume switcher uses it."""
    import os
    from ctypes import POINTER, Structure, Union, byref, c_float, c_int, c_ubyte, c_uint, c_void_p, c_wchar_p, cast, windll
    from ctypes.wintypes import BOOL, DWORD, LPCWSTR, LPWSTR, WORD

    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    comtypes.CoInitializeEx()  # importing comtypes only does this for the first thread to import it

    free = windll.ole32.CoTaskMemFree
    free.argtypes, free.restype = [c_void_p], None

    def skip(n, after=0):
        """Methods that aren't used, to keep the others in their places."""
        return [COMMETHOD([], HRESULT, f"_unused{after + i}") for i in range(n)]

    def text(pointer) -> str:
        try:
            return cast(pointer, c_wchar_p).value or ""
        finally:
            free(pointer)

    class Key(Structure):
        _fields_ = [("fmtid", GUID), ("pid", DWORD)]

    class _Value(Union):
        _fields_ = [("text", c_void_p), ("raw", c_ubyte * 16)]

    class Variant(Structure):
        _fields_ = [("vt", WORD), ("r1", WORD), ("r2", WORD), ("r3", WORD), ("value", _Value)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886d8eeb-8cf2-4446-8d02-cdba1dbdcf99}")
        _methods_ = [*skip(2), COMMETHOD([], HRESULT, "GetValue", (["in"], POINTER(Key)), (["in"], POINTER(Variant)))]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], DWORD), (["in"], c_void_p), (["out"], POINTER(POINTER(IUnknown)))),
            COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD), (["out"], POINTER(POINTER(IPropertyStore)))),
            COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_void_p)))]

    class IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = [COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint))),
                     COMMETHOD([], HRESULT, "Item", (["in"], c_uint), (["out"], POINTER(POINTER(IMMDevice))))]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int), (["in"], DWORD), (["out"], POINTER(POINTER(IMMDeviceCollection)))),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_int), (["in"], c_int), (["out"], POINTER(POINTER(IMMDevice))))]

    class IAudioSessionControl2(IUnknown):
        _iid_ = GUID("{bfb7ff88-7239-4fc9-8fa2-07c950be9c6d}")
        _methods_ = [*skip(9), COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], POINTER(c_void_p))), *skip(1),
                     COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(DWORD)))]

    class ISimpleAudioVolume(IUnknown):
        _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
        _methods_ = [COMMETHOD([], HRESULT, "SetMasterVolume", (["in"], c_float), (["in"], c_void_p)),
                     COMMETHOD([], HRESULT, "GetMasterVolume", (["out"], POINTER(c_float)))]

    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [*skip(6), COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float))),
                     *skip(4, after=6), COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL), (["in"], c_void_p)),
                     COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL)))]

    class IAudioMeterInformation(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = [COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float)))]

    class IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
        _methods_ = [COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int))),
                     COMMETHOD([], HRESULT, "GetSession", (["in"], c_int), (["out"], POINTER(POINTER(IUnknown))))]

    class IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = [*skip(2), COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(IAudioSessionEnumerator))))]

    class IPolicyConfig(IUnknown):
        _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
        _methods_ = [*skip(10), COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], LPCWSTR), (["in"], c_int))]

    name_key = Key(GUID("{a45c254e-df1c-4efd-8020-67d146a850e0}"), 14)  # PKEY_Device_FriendlyName
    devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator, comtypes.CLSCTX_ALL)

    class CoreAudio:
        def outputs(self, way=0):
            active, out = devices.EnumAudioEndpoints(way, 1), []  # 0: outputs (1: microphones), 1: connected
            for i in range(active.GetCount()):
                device, value = active.Item(i), Variant()
                device.OpenPropertyStore(0).GetValue(byref(name_key), byref(value))
                out.append(Output(text(device.GetId()), text(value.value.text) if value.vt == 31 and value.value.text else ""))
            return out

        def current(self):
            return text(devices.GetDefaultAudioEndpoint(0, 1).GetId())  # 1: music and everything else but calls

        def switch(self, output_id):
            policy = comtypes.CoCreateInstance(GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}"), IPolicyConfig, comtypes.CLSCTX_ALL)
            for role in (0, 1):  # not 2, calls: they stay where they are
                policy.SetDefaultEndpoint(output_id, role)

        def has_mic(self):
            return devices.EnumAudioEndpoints(1, 1).GetCount() > 0

        def _master(self, mic=False):
            device = devices.GetDefaultAudioEndpoint(int(mic), 1)
            return device.Activate(byref(IAudioEndpointVolume._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)

        def level(self, mic=False):
            volume = self._master(mic)
            return round(volume.GetMasterVolumeLevelScalar() * 100), bool(volume.GetMute())

        def mute(self, silent, mic=False):
            volume = self._master(mic)
            volume.SetMute(silent, None)
            if bool(volume.GetMute()) != silent:
                raise ActionError("Windows wouldn't change the sound.")

        def _sessions(self):
            """Every other program's sound on the output in use."""
            device = devices.GetDefaultAudioEndpoint(0, 1)
            manager = device.Activate(byref(IAudioSessionManager2._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(IAudioSessionManager2)
            found = manager.GetSessionEnumerator()
            for i in range(found.GetCount()):
                control = found.GetSession(i).QueryInterface(IAudioSessionControl2)
                if control.GetProcessId() not in (0, os.getpid()):  # 0: Windows' own beeps
                    yield control

        def loudest(self):
            return max((c.QueryInterface(IAudioMeterInformation).GetPeakValue() for c in self._sessions()), default=0.0)

        def heard(self):
            """The process ids of the programs making a sound."""
            return [c.GetProcessId() for c in self._sessions() if c.QueryInterface(IAudioMeterInformation).GetPeakValue() > 0.001]

        def volumes(self):
            return {text(c.GetSessionIdentifier()): c.QueryInterface(ISimpleAudioVolume).GetMasterVolume() for c in self._sessions()}

        def set_volumes(self, levels):
            for c in self._sessions():
                if (level := levels.get(text(c.GetSessionIdentifier()))) is not None:
                    c.QueryInterface(ISimpleAudioVolume).SetMasterVolume(level, None)
    return CoreAudio()


def make_sound(cfg, windows=None) -> Sound | None:
    """From config.yaml's `sound:` section (None when it is missing or switched off)."""
    s = cfg.raw.get("sound") or {}
    if not s or not s.get("enabled", True) or not (windows or IS_WINDOWS or IS_MAC):
        return None

    def names(key):
        got = s.get(key) or []
        return [str(n).strip() for n in ([got] if isinstance(got, str) else got) if str(n).strip()]
    if IS_MAC and windows is None:
        from ..mac.sound import MacSound

        windows = MacSound()
    return Sound(windows or WindowsSound(), names("speakers"), names("headphones"), bool(s.get("music_to_speaker", True)),
                 file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_volumes.json")
