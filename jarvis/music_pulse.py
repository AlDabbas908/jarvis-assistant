"""The hologram moves to the music: what Spotify is playing, as a bass line and its beats, and as a waveform for the Now Playing panel.

Windows can hand over the sound of one program only (Windows 10 2004 and later), so this hears Spotify and nothing else:
not Jarvis's own voice, a video or a game. Nothing is recorded: each moment of sound becomes a few numbers and is dropped.
It listens only while the HUD is open, Spotify is running and no game is on.
"""
from __future__ import annotations

import sys
import threading
import time
from collections import deque

import numpy as np

IS_WINDOWS = sys.platform == "win32"
RATE = 44100
HOP = 1024             # 43 looks a second
REST = 0.3             # seconds between beats at the least, so he never flickers
BARS = 32              # in the waveform on the Now Playing panel, from the bass to the treble
BLUETOOTH_LAG = 0.16   # a Bluetooth speaker plays this much later than Windows hands the sound over


class Beats:
    """Sound in, one moment at a time: how strong the bass and the treble are (0 to 1), and whether a beat just fell (0 if not)."""

    def __init__(self, rate: int = RATE):
        self._window, self._look = np.zeros(2 * HOP, np.float32), np.hanning(2 * HOP).astype(np.float32)
        hz = np.fft.rfftfreq(2 * HOP, 1 / rate)
        self._bands = [(hz >= low) & (hz < high) for low, high in ((30, 160), (1800, 7000))]
        self._second = rate / HOP
        edges = [0]
        for f in np.geomspace(40, 12000, BARS + 1):  # each bar has at least one step of the sound to itself
            edges.append(max(edges[-1] + 1, int(round(f * 2 * HOP / rate))))
        self._edges = np.array(edges[1:])
        self._tall = np.full(BARS, 1e-3)
        self._power = np.zeros(HOP + 1)
        self._rises: deque[float] = deque(maxlen=int(1.6 * self._second))
        self._before, self._loudest = np.zeros(2), np.full(2, 1e-3)
        self._since = 9.0
        self.silent = 0.0  # seconds since anything was heard

    def hear(self, block: np.ndarray) -> tuple[float, float, float]:
        self._window = np.concatenate((self._window[HOP:], block))
        self._since += 1 / self._second
        if np.abs(block).max() < 1e-4:
            self.silent += 1 / self._second
            self._before[:] = 0
            self._power = np.zeros(HOP + 1)
            return 0.0, 0.0, 0.0
        self.silent = 0.0
        power = np.abs(np.fft.rfft(self._window * self._look)) / HOP
        self._power = power
        now = np.array([np.sqrt((power[b] ** 2).sum()) for b in self._bands])
        # Against the loudest of the last ten seconds or so: a quiet song moves him as much as a loud one.
        self._loudest = np.maximum(np.maximum(now, self._loudest * 0.5 ** (1 / (8 * self._second))), 1e-3)
        level = now / self._loudest
        rise = np.maximum(0, level - self._before) @ (1.0, 0.15)  # the drum, mostly; a clap or a snare a little
        usual, spread = (np.mean(self._rises), np.std(self._rises)) if len(self._rises) > 8 else (0.1, 0.05)
        self._rises.append(float(rise))
        self._before = level
        beat = 0.0
        if rise > max(0.12, usual + 1.6 * spread) and self._since >= REST:
            self._since, beat = 0.0, min(1.0, 0.45 + float(rise))
        return float(level[0]), float(level[1]), beat

    def wave(self) -> list[int]:
        """The same moment as bars, 0 to 99. Each goes by its own loudest of late, so the treble moves as much as the bass."""
        now = np.sqrt(np.add.reduceat(self._power ** 2, self._edges)[:BARS])
        self._tall = np.maximum(np.maximum(now, self._tall * 0.5 ** (2 / (6 * self._second))), max(1e-4, 0.01 * self._tall.max()))
        return [int(v) for v in 99 * (now / self._tall) ** 0.8]


class MusicPulse:
    """Publishes `music` (bass, treble, beat) about 20 times a second, and at once on a beat, while there is music."""

    def __init__(self, bus, busy=lambda: False, listen=None, find=None, lag=None, still=lambda: False):
        self.bus, self.busy = bus, busy  # busy(): a game is on
        self.still = still  # still(): only the waveform is wanted, he isn't to move
        self._listen, self._find, self._lag = listen or spotify_sound, find or spotify, lag or output_lag
        self.stop = threading.Event()

    def wanted(self) -> bool:
        return self.bus.wants("music") and not self.busy()

    def run(self):
        if not IS_WINDOWS and self._listen is spotify_sound:
            return
        failed = 0
        while not self.stop.is_set() and failed < 3:
            pid = self._find() if self.wanted() else None
            if pid is None:
                self.stop.wait(3)
                continue
            try:
                self._follow(pid)
                failed = 0
            except Exception as e:  # an older Windows, or the sound service restarting
                failed += 1
                if failed == 3:
                    print(f"[music] can't hear Spotify, so the hologram won't move to it: {e}")
                self.stop.wait(5)

    def _follow(self, pid: int):
        beats, rest, checked, odd = Beats(), np.zeros(0, np.float32), time.monotonic(), False
        lag, waiting = self._lag(), deque()
        with self._listen(pid) as sound:
            while not self.stop.is_set():
                now = time.monotonic()
                if now - checked > 4:
                    checked = now
                    if not self.wanted() or not sound.alive():
                        return
                    lag = self._lag()
                new = sound.read()
                if len(rest) + len(new) > 8 * HOP:  # the PC was held up: carry on from now
                    rest, new = rest[:0], new[-HOP:]
                rest = np.concatenate((rest, new))
                while len(rest) >= HOP:
                    bass, treble, beat = beats.hear(rest[:HOP])
                    rest, odd = rest[HOP:], not odd
                    if beats.silent == 0 and (beat or odd):
                        waiting.append((now + lag, {"bass": round(bass, 2), "treble": round(treble, 2), "beat": round(beat, 2),
                                                     "wave": beats.wave(), "still": self.still()}))
                while waiting and waiting[0][0] <= now:
                    self.bus.publish("music", **waiting.popleft()[1])
                self.stop.wait(0.25 if beats.silent > 3 else 0.012)


# ---------- Windows ----------
def spotify() -> int | None:
    """Spotify's process: the first one, which started the rest."""
    import psutil

    found = {p.pid: p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
    for pid, p in found.items():
        try:
            if p.ppid() not in found:
                return pid
        except psutil.Error:
            pass
    return None


def output_lag() -> float:
    """How far behind the output in use plays."""
    try:
        import winreg

        from .actions.sound import WindowsSound

        global _windows
        _windows = _windows or WindowsSound()
        path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{_windows.current().rsplit('.', 1)[-1]}\Properties"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            kind = winreg.QueryValueEx(key, "{a45c254e-df1c-4efd-8020-67d146a850e0},24")[0]
        return BLUETOOTH_LAG if str(kind).upper().startswith("BTH") else 0.0
    except Exception:
        return 0.0


_windows = None


class spotify_sound:
    """The sound of one program and the ones it started, in mono."""
    all_but = False  # True: of everything else instead (missed.py)

    def __init__(self, pid: int):
        self.pid = pid
        self._client = self._capture = None

    def alive(self) -> bool:
        import psutil

        return psutil.pid_exists(self.pid)

    def __enter__(self):
        import comtypes

        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        try:
            self._client, self._capture = _open(self.pid, self.all_but)
        except BaseException:
            comtypes.CoUninitialize()
            raise
        return self

    def __exit__(self, *_):
        import comtypes

        try:
            self._client.Stop()
        except Exception:  # the output went away
            pass
        self._client = self._capture = None  # let go before COM does
        comtypes.CoUninitialize()

    def read(self) -> np.ndarray:
        """What was played since the last read."""
        import ctypes

        got = []
        while frames := self._capture.GetNextPacketSize():
            data, frames, flags, _, _ = self._capture.GetBuffer()
            if flags & 2:  # silence
                got.append(np.zeros(frames, np.float32))
            else:
                raw = np.frombuffer(ctypes.string_at(data, frames * 4), np.int16)
                got.append(raw.reshape(-1, 2).mean(axis=1, dtype=np.float32) / 32768)
            self._capture.ReleaseBuffer(frames)
        return np.concatenate(got) if got else np.zeros(0, np.float32)


def _open(pid: int, all_but: bool = False):
    """Windows' process loopback (ActivateAudioInterfaceAsync), as Microsoft's ApplicationLoopback sample does it."""
    import ctypes
    from ctypes import HRESULT, POINTER, Structure, byref, c_int, c_longlong, c_uint, c_uint64, c_void_p, sizeof
    from ctypes.wintypes import DWORD, LPCWSTR, WORD

    from comtypes import COMMETHOD, GUID, COMObject, IUnknown

    def skip(n):
        return [COMMETHOD([], HRESULT, f"_unused{i}") for i in range(n)]

    class IAudioClient(IUnknown):
        _iid_ = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Initialize", (["in"], c_int), (["in"], DWORD), (["in"], c_longlong), (["in"], c_longlong), (["in"], c_void_p), (["in"], c_void_p)),
            *skip(6), COMMETHOD([], HRESULT, "Start"), COMMETHOD([], HRESULT, "Stop"), COMMETHOD([], HRESULT, "Reset"),
            COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p)),
            COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID)), (["out"], POINTER(POINTER(IUnknown))))]

    class IAudioCaptureClient(IUnknown):
        _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(c_void_p)), (["out"], POINTER(c_uint)), (["out"], POINTER(DWORD)),
                      (["out"], POINTER(c_uint64)), (["out"], POINTER(c_uint64))),
            COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint)),
            COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint)))]

    class IOperation(IUnknown):  # IActivateAudioInterfaceAsyncOperation
        _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
        _methods_ = [COMMETHOD([], HRESULT, "GetActivateResult", (["out"], POINTER(HRESULT)), (["out"], POINTER(POINTER(IUnknown))))]

    class IDone(IUnknown):  # IActivateAudioInterfaceCompletionHandler
        _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
        _methods_ = [COMMETHOD([], HRESULT, "ActivateCompleted", (["in"], POINTER(IOperation)))]

    class IAgileObject(IUnknown):  # may be called from any thread, which Windows insists on
        _iid_ = GUID("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")
        _methods_ = []

    class Done(COMObject):
        _com_interfaces_ = [IDone, IAgileObject]

        def __init__(self):
            super().__init__()
            self.ready = threading.Event()

        def ActivateCompleted(self, *_):
            self.ready.set()
            return 0

    class Params(Structure):  # AUDIOCLIENT_ACTIVATION_PARAMS: 1 = by program; mode 0 = its sound and that of those it started, 1 = all but that
        _fields_ = [("kind", c_int), ("pid", DWORD), ("mode", c_int)]

    class Blob(Structure):  # a PROPVARIANT holding a blob
        _fields_ = [("vt", WORD), ("r1", WORD), ("r2", WORD), ("r3", WORD), ("size", DWORD), ("data", c_void_p)]

    class Format(Structure):
        _pack_ = 1
        _fields_ = [("tag", WORD), ("channels", WORD), ("rate", DWORD), ("bytes", DWORD), ("align", WORD), ("bits", WORD), ("extra", WORD)]

    params, done, operation = Params(1, pid, int(all_but)), Done(), POINTER(IOperation)()
    blob = Blob(65, 0, 0, 0, sizeof(params), ctypes.addressof(params))
    activate = ctypes.windll.mmdevapi.ActivateAudioInterfaceAsync
    activate.argtypes, activate.restype = [LPCWSTR, POINTER(GUID), c_void_p, POINTER(IDone), POINTER(POINTER(IOperation))], HRESULT
    activate("VAD\\Process_Loopback", byref(IAudioClient._iid_), byref(blob), done.QueryInterface(IDone), byref(operation))
    if not done.ready.wait(5):
        raise TimeoutError("Windows didn't answer")
    result, unknown = operation.GetActivateResult()
    if result:
        raise ctypes.WinError(result)
    client = unknown.QueryInterface(IAudioClient)
    sound = Format(1, 2, RATE, RATE * 4, 4, 16, 0)
    client.Initialize(0, 0x20000 | 0x80000000, 2_000_000, 0, ctypes.addressof(sound), None)  # loopback, in the format asked for; 0.2 s
    capture = client.GetService(byref(IAudioCaptureClient._iid_)).QueryInterface(IAudioCaptureClient)
    client.Start()
    return client, capture
