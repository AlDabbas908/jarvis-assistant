"""A stand-in for OpenRGB's server, on a port of its own: it speaks version 3 of its protocol, as in its Documentation/OpenRGBSDK.md, and keeps
what it is told. Tried side by side with the real OpenRGB 1.1 and its made-up devices, which have no effects."""
import socket
import struct
import threading


def text(s):
    b = s.encode() + b"\0"
    return struct.pack("<H", len(b)) + b


def mode(name, value=0, flags=0, bright=(0, 0, 0), colours=(), source=0):
    """bright: dimmest, brightest, now."""
    return {"name": name, "value": value, "flags": flags, "bright": list(bright), "colours": [tuple(c) for c in colours], "source": source, "rest": (0, 5, 2, 0)}


class Device:
    def __init__(self, name, modes, leds=0, active=0):
        self.name, self.modes, self.active, self.leds = name, modes, active, [(9, 9, 9)] * leds

    def packed(self):
        b = struct.pack("<i", 5) + b"".join(map(text, (self.name, "Maker", "A device", "1", "S1", f"HID: {self.name}")))
        b += struct.pack("<Hi", len(self.modes), self.active)
        for m in self.modes:
            slow, fast, speed, way = m["rest"]
            b += text(m["name"]) + struct.pack("<12I", m["value"], m["flags"], slow, fast, m["bright"][0], m["bright"][1], len(m["colours"]), len(m["colours"]), speed, m["bright"][2], way, m["source"])
            b += struct.pack("<H", len(m["colours"])) + b"".join(struct.pack("<4B", *c, 0) for c in m["colours"])
        plan = struct.pack("<2I", 1, len(self.leds)) + struct.pack(f"<{len(self.leds)}I", *range(len(self.leds)))
        b += struct.pack("<H", 1) + text("Keys") + struct.pack("<i3IH", 2, len(self.leds), len(self.leds), len(self.leds), len(plan)) + plan
        b += struct.pack("<H", len(self.leds)) + b"".join(text(f"LED {i}") + struct.pack("<I", i) for i in range(len(self.leds)))
        b += struct.pack("<H", len(self.leds)) + b"".join(struct.pack("<4B", *c, 0) for c in self.leds)
        return struct.pack("<I", len(b) + 4) + b

    def told_mode(self, data):
        size, at = struct.unpack_from("<Ii", data)
        assert size == len(data)
        n = struct.unpack_from("<H", data, 8)[0]
        name, v = data[10:10 + n - 1].decode(), struct.unpack_from("<12IH", data, 10 + n)
        colours = [struct.unpack_from("<3B", data, 10 + n + 50 + 4 * i) for i in range(v[12])]
        assert len(data) == 10 + n + 50 + 4 * v[12] and self.modes[at]["name"] == name
        self.active = at
        self.modes[at].update(bright=[v[4], v[5], v[9]], colours=colours, source=v[11], rest=(v[2], v[3], v[8], v[10]))

    def told_leds(self, data):
        size, n = struct.unpack_from("<IH", data)
        assert size == len(data) == 6 + 4 * n and n == len(self.leds)
        self.leds = [struct.unpack_from("<3B", data, 6 + 4 * i) for i in range(n)]

    @property
    def now(self):
        return self.modes[self.active]


def usual():
    """A keyboard that keeps its own effects, memory lit one by one, and a mouse with neither off nor effects."""
    red = [(255, 0, 0)]
    return [Device("Keyboard", [mode("Static", 1, 0x50, (0, 4, 4), red, 2), mode("Breathing", 2, 0x51, (0, 4, 4), red, 2), mode("Rainbow Wave", 3, 0x11, (0, 4, 3)), mode("Off", 0)], 3, 2),
            Device("Memory", [mode("Direct", 0, 0x20, source=1), mode("Rainbow", 1, 1), mode("Off", 2)], 2),
            Device("Mouse", [mode("Direct", 0, 0x20, source=1)], 1)]


class FakeOpenRGB:
    def __init__(self, devices=None, version=5):
        self.devices, self.version, self.deaf, self.trouble = usual() if devices is None else devices, version, False, []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        try:
            self.server.shutdown(socket.SHUT_RDWR)  # or its thread goes on answering
        except OSError:
            pass
        self.server.close()

    def _run(self):
        while True:
            try:
                sock, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock):
        try:
            with sock, sock.makefile("rb") as f:
                while len(head := f.read(16)) == 16:
                    magic, dev, kind, size = struct.unpack("<4s3I", head)
                    self._told(sock, dev, kind, f.read(size), magic)
        except OSError:
            pass
        except Exception as e:
            self.trouble.append(repr(e))

    def _told(self, sock, dev, kind, data, magic):
        say = lambda b, d=0, k=kind: sock.sendall(struct.pack("<4s3I", b"ORGB", d, k, len(b)) + b)
        assert magic == b"ORGB" and kind in (0, 1, 40, 50, 1050, 1101), kind  # above all never 1102, which writes into the device
        if kind == 40:
            say(struct.pack("<I", self.version))
        elif kind == 0:
            say(b"", k=100)  # news, which comes whenever it likes
            say(struct.pack("<I", len(self.devices)))
        elif kind == 1:
            assert struct.unpack("<I", data) == (3,)
            say(self.devices[dev].packed(), dev)
        elif kind == 1101 and not self.deaf:
            self.devices[dev].told_mode(data)
        elif kind == 1050 and not self.deaf:
            self.devices[dev].told_leds(data)


_shared = None


def shared():
    """One for every test that only needs it to be there."""
    global _shared
    _shared = _shared or FakeOpenRGB()
    return _shared
