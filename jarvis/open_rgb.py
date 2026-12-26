"""Lights of any make, through OpenRGB (openrgb.org): a free program that knows most keyboards, mice, memory, motherboards, fans
and strips, and lets other programs on this computer ask it to change them. This is the asking; OpenRGB does the rest.

Written from its public description of that protocol (Documentation/OpenRGBSDK.md), with none of its code in it. Version 3 is
spoken, which every OpenRGB since 0.7 understands. Nothing here touches hardware, installs anything or starts OpenRGB.
"""
from __future__ import annotations

import re
import socket
import struct
from dataclasses import dataclass, field

from .actions.pc import ActionError

PORT = 6742
SPEAKS = 3
CONNECT, ANSWER = 0.4, 4.0   # seconds. Windows takes two to say that nobody is there, so he doesn't wait for that
COUNT, DATA, VERSION, NAME, LEDS, MODE = 0, 1, 40, 50, 1050, 1101
SPEED, BRIGHTNESS, PER_LED, OWN_COLOURS = 1, 1 << 4, 1 << 5, 1 << 6   # what a mode can do
BY_LED, BY_MODE = 1, 2                                     # where a mode takes its colours from
PLAIN = ("direct", "custom", "static")                     # modes that just show a colour, best first
MOST = 1 << 24                                             # bytes of one answer; anything more isn't OpenRGB


class NotRunning(ActionError):
    """Nobody answers there."""


@dataclass
class Mode:
    name: str
    value: int
    flags: int
    speeds: tuple
    dimmest: int
    brightest: int
    counts: tuple      # the fewest and the most colours of its own
    speed: int
    brightness: int
    direction: int
    colours_from: int
    colours: list      # (r, g, b)

    def packed(self) -> bytes:
        return _text(self.name) + struct.pack("<iI2I2I2I4IH", self.value, self.flags, *self.speeds, self.dimmest, self.brightest, *self.counts, self.speed, self.brightness,
                                              self.direction, self.colours_from, len(self.colours)) + _colours(self.colours)


@dataclass
class Device:
    at: int
    name: str
    place: str         # tells two of the same name apart
    active: int
    modes: list
    colours: list = field(default_factory=list)

    @property
    def mode(self) -> Mode | None:
        return self.modes[self.active] if 0 <= self.active < len(self.modes) else None

    def lit(self) -> bool:
        m = self.mode
        if m is None or m.name.lower() == "off" or (m.flags & BRIGHTNESS and m.brightest > m.dimmest == 0 == m.brightness):
            return False
        if m.colours_from == BY_LED:
            return any(map(any, self.colours))
        return any(map(any, m.colours)) if m.colours_from == BY_MODE else True


def _text(s: str) -> bytes:
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<H", len(b)) + b


def _colours(cs) -> bytes:
    return b"".join(struct.pack("<4B", *c, 0) for c in cs)


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.at = data, 0

    def get(self, what: str):
        got = struct.unpack_from("<" + what, self.data, self.at)
        self.at += struct.calcsize("<" + what)
        return got if len(got) > 1 else got[0]

    def text(self) -> str:
        n = self.get("H")
        s = self.data[self.at:self.at + n]
        self.at += n
        return s.split(b"\0")[0].decode("utf-8", "replace")

    def colours(self) -> list:
        return [self.get("4B")[:3] for _ in range(self.get("H"))]


def _device(at: int, data: bytes, version: int) -> Device:
    r = _Reader(data)
    r.get("Ii")  # its size, and what kind of thing it is
    name = r.text()
    if version >= 1:
        r.text()  # who made it
    _, _, serial, place = r.text(), r.text(), r.text(), r.text()
    count, active, modes = *r.get("Hi"), []
    for _ in range(count):
        title = r.text()
        value, flags, *speeds = r.get("iI2I")
        dimmest, brightest = r.get("2I") if version >= 3 else (0, 0)
        counts = r.get("2I")
        speed = r.get("I")
        brightness = r.get("I") if version >= 3 else 0
        direction, source = r.get("2I")
        modes.append(Mode(title, value, flags, tuple(speeds), dimmest, brightest, counts, speed, brightness, direction, source, r.colours()))
    for _ in range(r.get("H")):  # its zones
        r.text()
        r.get("i3I")
        plan = r.get("H")  # where its lights sit
        r.at += plan
    for _ in range(r.get("H")):  # its single lights
        r.text()
        r.get("I")
    return Device(at, name, f"{serial}|{place}", active, modes, r.colours())


class Talk:
    """One conversation with OpenRGB. Use it in a `with`."""

    def __init__(self, host: str = "127.0.0.1", port: int = PORT):
        self.where, self.sock, self.version = (host, port), None, 0

    def __enter__(self) -> "Talk":
        try:
            self.sock = socket.create_connection(self.where, timeout=CONNECT)
        except OSError:
            raise NotRunning("OpenRGB isn't running, or its server isn't on.") from None
        try:
            self.sock.settimeout(ANSWER)
            self._say(VERSION, struct.pack("<I", SPEAKS))
            self.version = min(SPEAKS, struct.unpack("<I", self._hear(VERSION)[:4])[0])
            if self.version < SPEAKS:
                raise ActionError("This OpenRGB is too old for me. A newer one is at openrgb.org.")
            self._say(NAME, b"Jarvis\0")
        except BaseException:
            self.sock.close()
            raise
        return self

    def __exit__(self, *_):
        self.sock.close()

    def _say(self, what: int, data: bytes = b"", device: int = 0):
        try:
            self.sock.sendall(struct.pack("<4s3I", b"ORGB", device, what, len(data)) + data)
        except OSError:
            raise ActionError("OpenRGB stopped answering.") from None

    def _bytes(self, n: int) -> bytes:
        got = bytearray()
        while len(got) < n:
            try:
                more = self.sock.recv(min(n - len(got), 65536))
            except OSError:
                more = b""
            if not more:
                raise ActionError("OpenRGB stopped answering.")
            got += more
        return bytes(got)

    def _hear(self, what: int, device: int = 0) -> bytes:
        for _ in range(200):  # it also sends news of its own in between
            magic, dev, kind, size = struct.unpack("<4s3I", self._bytes(16))
            if magic != b"ORGB" or size > MOST:
                raise ActionError("Something else than OpenRGB answers there.")
            data = self._bytes(size)
            if kind == what and dev == device:
                return data
        raise ActionError("OpenRGB didn't answer.")

    def devices(self) -> list[Device]:
        self._say(COUNT)
        found = []
        try:
            for i in range(struct.unpack("<I", self._hear(COUNT)[:4])[0]):
                self._say(DATA, struct.pack("<I", self.version), i)
                found.append(_device(i, self._hear(DATA, i), self.version))
        except struct.error:
            raise ActionError("I couldn't make out what OpenRGB said about your lights.") from None
        return found

    def set_mode(self, d: Device, at: int, mode: Mode):
        data = struct.pack("<i", at) + mode.packed()
        self._say(MODE, struct.pack("<I", len(data) + 4) + data, d.at)
        d.active, d.modes[at] = at, mode

    def set_colours(self, d: Device, colours: list):
        data = struct.pack("<H", len(colours)) + _colours(colours)
        self._say(LEDS, struct.pack("<I", len(data) + 4) + data, d.at)
        d.colours = list(colours)


# ---------- a whole setting of the lights, to put back later ----------
def scene(devices: list[Device]) -> list[dict]:
    kept = []
    for d in devices:
        if (m := d.mode) is not None:
            kept.append({"name": d.name, "place": d.place, "mode": m.name, "speed": m.speed, "brightness": m.brightness, "direction": m.direction, "from": m.colours_from,
                         "own": _hex(m.colours), "leds": _hex(d.colours) if m.colours_from == BY_LED else ""})
    return kept


def _hex(colours) -> str:
    return "".join("%02x%02x%02x" % tuple(c) for c in colours)


def _unhex(s: str) -> list:
    return [tuple(bytes.fromhex(s[i:i + 6])) for i in range(0, len(s), 6)]


def put_back(talk: Talk, devices: list[Device], kept: list[dict]) -> int:
    """How many of the devices could be put back."""
    from dataclasses import replace

    done = 0
    for d in devices:
        k = next((k for k in kept if (k["name"], k["place"]) == (d.name, d.place)), None) or \
            next((k for k in kept if k["name"] == d.name and sum(x["name"] == d.name for x in kept) == 1), None)
        at = next((i for i, m in enumerate(d.modes) if k and m.name == k["mode"]), None)
        if at is None:
            continue
        talk.set_mode(d, at, replace(d.modes[at], speed=k["speed"], brightness=k["brightness"], direction=k["direction"], colours_from=k["from"], colours=_unhex(k["own"])))
        leds = _unhex(k["leds"])
        if leds and len(leds) == len(d.colours):
            talk.set_colours(d, leds)
        done += 1
    return done


# ---------- what can be asked of one device. Each says whether it could be done ----------
def _find(d: Device, names) -> int | None:
    said = [re.sub(r"[^a-z]+", " ", m.name.lower()).strip() for m in d.modes]
    for n in names:
        for i, s in enumerate(said):
            if s == n:
                return i
    for n in names:
        for i, s in enumerate(said):
            if re.search(rf"\b{re.escape(n)}\b", s):
                return i
    return None


def show(talk: Talk, d: Device, rgb: tuple) -> bool:
    """One colour all over."""
    from dataclasses import replace

    for name in PLAIN:
        at = next((i for i, m in enumerate(d.modes) if m.name.lower() == name), None)
        if at is None:
            continue
        m = d.modes[at]
        m = replace(m, brightness=m.brightest if m.flags & BRIGHTNESS and (d.active != at or not m.brightness) else m.brightness)
        if m.flags & PER_LED and d.colours:
            talk.set_mode(d, at, replace(m, colours_from=BY_LED))
            talk.set_colours(d, [rgb] * len(d.colours))
            return True
        if m.flags & OWN_COLOURS and (m.colours or m.counts[0] or m.counts[1]):
            talk.set_mode(d, at, replace(m, colours_from=BY_MODE, colours=[rgb] * max(1, len(m.colours) or m.counts[0])))
            return True
    return False


def put_out(talk: Talk, d: Device) -> bool:
    at = next((i for i, m in enumerate(d.modes) if m.name.lower() == "off"), None)
    if at is None:
        return show(talk, d, (0, 0, 0))
    talk.set_mode(d, at, d.modes[at])
    return True


def level(d: Device) -> float | None:
    """How bright it is, from 0 to 1, or None if that can't be changed as it is now."""
    m = d.mode
    if m is None:
        return None
    if m.flags & BRIGHTNESS and m.brightest > m.dimmest:
        return (m.brightness - m.dimmest) / (m.brightest - m.dimmest)
    colours = d.colours if m.colours_from == BY_LED else m.colours if m.colours_from == BY_MODE else []
    return max((max(c) for c in colours), default=0) / 255 if colours else None


def dim(talk: Talk, d: Device, to: float) -> bool:
    from dataclasses import replace

    now, m = level(d), d.mode
    if now is None:
        return False
    if m.flags & BRIGHTNESS and m.brightest > m.dimmest:
        least = max(m.dimmest, 1) if to else m.dimmest  # a nought there is off
        talk.set_mode(d, d.active, replace(m, brightness=max(least, round(m.dimmest + to * (m.brightest - m.dimmest)))))
        return True
    if not now:
        return False  # black stays black
    scaled = lambda cs: [tuple(min(255, round(x * to / now)) for x in c) for c in cs]
    if m.colours_from == BY_LED:
        talk.set_colours(d, scaled(d.colours))
    else:
        talk.set_mode(d, d.active, replace(m, colours=scaled(m.colours)))
    return True


def move(talk: Talk, d: Device, names, pace: float | None = None) -> bool:
    """An effect of its own, by what the makers call it. pace: from 0, its slowest, to 1, where the device lets that be set."""
    from dataclasses import replace

    at = _find(d, names)
    if at is None:
        return False
    m = d.modes[at]
    if m.colours_from == BY_MODE and not any(map(any, m.colours)):
        m = replace(m, colours=[(255, 255, 255)] * max(1, len(m.colours)))
    if m.flags & BRIGHTNESS and m.brightness == m.dimmest:
        m = replace(m, brightness=m.brightest)
    if pace is not None and m.flags & SPEED:
        slowest, fastest = m.speeds  # the slowest can be the larger number
        m = replace(m, speed=round(slowest + pace * (fastest - slowest)))
    talk.set_mode(d, at, m)
    return True
