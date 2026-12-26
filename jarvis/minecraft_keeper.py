"""The program beside Jarvis that keeps a Minecraft server going, or a friend's way to one (game_server.py starts it).

It is a program of its own so that the world is always saved and the way in always shut: when Jarvis closes, falls over or says so, its input ends, and
then it lets nobody in any more, has the server save and stop, and copies the world.

THE WAY IN. The server itself only listens to this computer, and no port of it is opened to anyone. (iroh may ask the router for a port for its own
connection, which answers nobody without an invited key.) Friends come through iroh, a connection
between two computers that is encrypted from end to end and goes straight from one to the other where it can, else through a relay that can't read it.
- Each side is known by a key. The host's is new each time, and is only told to friends who were invited, through the locked letterbox between the two
  Jarvises (friends.py). Nothing is published anywhere (no discovery service).
- Whoever calls must have the key of an invited friend. Anyone else is hung up on before a single byte reaches the server.
- What a friend gets is one port: the Minecraft server's. There's no way to name another, or another computer.
- Behind it Minecraft checks for itself that it is a real account and on the list (minecraft_files.LOCKED).
With nobody invited, there is no way in at all.

Started as `python -P -m jarvis.minecraft_keeper`. The first line it reads says what to do, each later one changes that; each line it writes tells what happened.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ALPN = b"jarvis-minecraft/1"
SHAKE = 10.0               # seconds a caller has to say who they are
STREAMS, LINES = 8, 3      # at a time, from one friend: connections to the server, and to here
CALLERS = 16               # who haven't said yet who they are
PIECE = 1 << 16
STARTS = 300.0             # seconds, at most, for a world to be made
STOPS = 90.0
EVERY = 3600.0             # between copies of the world, while somebody plays
LOST, LOOK = 240.0, 15.0    # a friend's end: how long the host may be gone, and how often to look
FIRST_WAIT = 3600.0        # nobody has come yet
RELAYS = re.compile(r"https://[a-z0-9-]+\.relay\.n0\.iroh\.link\.?/?")
COMMAND = re.compile(r"whitelist reload|kick [A-Za-z0-9_]{3,16}|say [ -~]{1,120}")
_LINE = r"\[[^\]]{4,40}\] \[Server thread/INFO\]: (?:System chat: )?"  # since 26.1 what everyone is told has those words in front
JOINED, LEFT = re.compile(_LINE + r"([A-Za-z0-9_]{1,16})(?: \(formerly known as [^)]*\))? joined the game"), re.compile(_LINE + r"([A-Za-z0-9_]{1,16}) left the game")
DONE, SAVED = re.compile(_LINE + r"Done \("), re.compile(_LINE + r"Saved the game")


def tell(**what):
    try:
        print(json.dumps(what), flush=True)
    except (OSError, ValueError):  # Jarvis is gone. The rest is still done
        pass


def told(loop, line, over):
    """What Jarvis writes, each line to line(dict), and over() once he has gone."""
    def read():
        for raw in sys.stdin.buffer:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict):
                loop.call_soon_threadsafe(line, d)
        loop.call_soon_threadsafe(over)
    threading.Thread(target=read, name="told", daemon=True).start()


# ---------- between the two computers ----------
async def _bind(secret: bytes | None = None, answers: bool = False, relays: bool = True, address: str | None = None):
    from iroh import Endpoint, EndpointOptions, Preset, RelayMode

    class Quiet(Preset):
        """iroh as it comes, without the service that tells the world which key is where."""
        def apply(self, builder):
            builder.apply_minimal()
            builder.relay_mode(RelayMode.default_mode() if relays else RelayMode.disabled())
    more = {"bind_addr": address} if address else {}
    return await Endpoint.bind(EndpointOptions(preset=Quiet(), secret_key=secret, alpns=[ALPN] if answers else [], **more))


async def pump(stream, reader, writer):
    """One Minecraft connection, both ways, until either end has had enough."""
    async def out():
        while data := await reader.read(PIECE):
            await stream.send().write_all(data)
        await stream.send().finish()

    async def back():
        while data := await stream.recv().read(PIECE):
            writer.write(data)
            await writer.drain()

    ways = [asyncio.ensure_future(out()), asyncio.ensure_future(back())]
    try:
        await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.wait(ways, timeout=3)
    finally:
        for w in ways:
            w.cancel()
        await asyncio.gather(*ways, return_exceptions=True)
        writer.close()


class Door:
    """The host's end: lets in who is invited, to one port of this computer."""

    def __init__(self, port: int, relays: bool = True, address: str | None = None):
        self.port, self.relays, self.address = port, relays, address
        self.allowed: set[str] = set()
        self.lines: dict[str, list] = {}
        self.end, self._jobs, self._asking, self._shut, self._at_it = None, set(), 0, False, asyncio.Lock()

    async def let(self, allowed: set[str]):
        """These from now on, and whoever is in and isn't among them goes."""
        self.allowed = set(allowed)
        for who in [w for w in self.lines if w not in self.allowed]:
            for c in self.lines.pop(who):
                c.close(1, b"")
        async with self._at_it:
            if self.allowed and not self.end and not self._shut:
                self.end = await _bind(answers=True, relays=self.relays, address=self.address)
                self._job(self._answer())
                self._job(self._where())

    def _job(self, work):
        t = asyncio.ensure_future(work)
        self._jobs.add(t)
        t.add_done_callback(self._jobs.discard)
        return t

    async def _where(self):
        """Tell where this is, once there's a relay, and again whenever that changes."""
        last = None
        if not self.relays:  # on one network, as in the tests
            tell(way={"host": str(self.end.id()), "relay": None, "addresses": self.end.addr().direct_addresses()})
            return
        while not self._shut:
            relay = self.end.addr().relay_url()
            if relay and relay != last:
                last = relay
                tell(way={"host": str(self.end.id()), "relay": relay})
            await asyncio.sleep(1 if not last else 10)

    async def _answer(self):
        while (caller := await self.end.accept_next()) is not None:
            if self._shut or self._asking >= CALLERS:
                await caller.refuse()
                continue
            self._asking += 1
            self._job(self._hear(caller))

    async def _hear(self, caller):
        line, who = None, ""
        try:
            try:
                async def shake():
                    return await (await caller.accept()).connect()
                line = await asyncio.wait_for(shake(), SHAKE)
            finally:
                self._asking -= 1
            who = str(line.remote_id())
            mine = self.lines.setdefault(who, []) if who in self.allowed else None
            if mine is None or self._shut:
                line.close(1, b"")
                return
            while len(mine) >= LINES:
                mine.pop(0).close(0, b"")
            mine.append(line)
            line.set_max_concurrent_uni_streams(0)
            line.set_max_concurrent_bi_streams(STREAMS)
            live = set()  # counted here too: a caller has some 100 to use before it hears of the limit
            while True:
                stream = await line.accept_bi()
                if len(live) >= STREAMS:
                    line.close(1, b"")
                    return
                t = self._job(self._through(stream))
                live.add(t)
                t.add_done_callback(live.discard)
        except (Exception, asyncio.TimeoutError):  # the caller has gone, or never said who it is
            pass
        finally:
            if line in self.lines.get(who, ()):
                self.lines[who].remove(line)

    async def _through(self, stream):
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", self.port), 5)
        except (OSError, asyncio.TimeoutError):
            try:
                await stream.send().finish()
            except Exception:
                pass
            return
        try:
            await pump(stream, reader, writer)
        except Exception:
            pass

    async def close(self):
        self._shut, self.allowed = True, set()
        for them in self.lines.values():
            for c in them:
                c.close(0, b"")
        async with self._at_it:
            if self.end:
                await asyncio.wait_for(self.end.close(), 5)
        for t in list(self._jobs):
            t.cancel()


class Lane:
    """A friend's end: a port of their own computer that leads to the host's server."""

    def __init__(self, host: str, relay: str | None, secret: bytes, addresses=(), relays: bool = True, address: str | None = None):
        self.host, self.relay, self.secret, self.addresses, self.relays, self.address = host, relay, secret, list(addresses), relays, address
        self.end = self.line = self.server = None
        self._calling = asyncio.Lock()

    async def call(self):
        from iroh import EndpointAddr, EndpointId

        async with self._calling:
            if self.line is None or self.line.close_reason() is not None:
                self.end = self.end or await _bind(self.secret, relays=self.relays, address=self.address)
                self.line = await asyncio.wait_for(self.end.connect(EndpointAddr(EndpointId.from_string(self.host), self.relay, self.addresses), ALPN), 30)
            return self.line

    async def open(self, port: int) -> int:
        line = await self.call()
        # Someone who isn't invited is hung up on straight after, so a moment's wait tells
        try:
            await asyncio.wait_for(line.closed(), .7)
            raise ConnectionError("hung up")
        except asyncio.TimeoutError:
            pass
        try:
            self.server = await asyncio.start_server(self._one, "127.0.0.1", port)
        except OSError:  # a server of their own has it
            self.server = await asyncio.start_server(self._one, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def _one(self, reader, writer):
        try:
            await pump(await (await self.call()).open_bi(), reader, writer)
        except Exception:
            writer.close()

    async def watch(self, over):
        """Until over, or until the host has been away for LOST seconds. Whether it is still there."""
        seen = time.monotonic()
        while not over.is_set():
            try:
                line = await self.call()
                await asyncio.sleep(.7)  # hung up on, if no longer invited
                if line.close_reason() is None:
                    seen = time.monotonic()
            except Exception:
                pass
            if time.monotonic() - seen > LOST:
                return False
            try:
                await asyncio.wait_for(over.wait(), LOOK)
            except asyncio.TimeoutError:
                pass
        return True

    async def close(self):
        if self.server:
            self.server.close()
        if self.line:
            self.line.close(0, b"")
        if self.end:
            await asyncio.wait_for(self.end.close(), 5)


# ---------- the server ----------
class Server:
    def __init__(self, d: dict):
        from .minecraft_files import Files

        self.d, self.files = d, Files(Path(d["folder"]))
        self.door = Door(int(d["port"]), d.get("relays", True), d.get("address"))
        self.on: list[str] = []
        self.up, self.saved, self.over = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.played, self.why, self.p = False, "", None
        self.quiet_since, self.copied = time.monotonic(), time.monotonic()
        self.guests = set(d.get("guests", ()))
        self.empty = float(d.get("empty", 1800))
        self._copying, self._letting = asyncio.Lock(), None

    def write(self, line: str):
        if self.p and self.p.returncode is None:
            self.p.stdin.write((line + "\n").encode())

    def line(self, d: dict):
        if isinstance(d.get("guests"), list):
            self.guests = {str(g) for g in d["guests"]}
            if self.up.is_set() and not self.over.is_set():
                self._letting = asyncio.ensure_future(self._let())
        if COMMAND.fullmatch(str(d.get("do") or "")):
            self.write(d["do"])
        if d.get("copy"):
            asyncio.ensure_future(self._copy(asked=True))
        if d.get("stop"):
            self.stop("asked")

    async def _let(self):
        try:
            await self.door.let(self.guests)
        except Exception as e:
            tell(trouble="way", error=e.__class__.__name__)

    def stop(self, why: str):
        self.why = self.why or why
        self.over.set()

    async def _read(self):
        async for raw in self.p.stdout:
            text = raw.decode("utf-8", "replace").rstrip()
            if m := JOINED.fullmatch(text):
                self.on = [n for n in self.on if n != m[1]] + [m[1]]
                self.played = True
            elif m := LEFT.fullmatch(text):
                self.on = [n for n in self.on if n != m[1]]
                self.quiet_since = time.monotonic()
            elif SAVED.match(text):
                self.saved.set()
                continue
            elif DONE.match(text):
                self.up.set()
                continue
            else:
                continue
            tell(on=self.on)
        self.stop("fell")

    async def _copy(self, asked: bool = False, last: bool = False):
        """A copy of the world, while the server holds still, or once it has stopped."""
        async with self._copying:
            if self.p.returncode is None:
                self.saved.clear()
                self.write("save-off")
                self.write("save-all flush")
                try:
                    await asyncio.wait_for(self.saved.wait(), 60)
                except asyncio.TimeoutError:
                    self.write("save-on")
                    tell(copied=False, asked=asked)
                    return
            elif not last:
                return
            try:
                await asyncio.to_thread(self.files.back_up, self.d["version"])
                self.copied, self.played = time.monotonic(), bool(self.on)
                tell(copied=True, asked=asked)
            except Exception as e:
                tell(copied=False, asked=asked, error=str(e) if e.__class__.__name__ == "Trouble" else e.__class__.__name__)
            finally:
                self.write("save-on")

    async def run(self):
        low = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        memory = int(self.d["memory"])
        self.p = await asyncio.create_subprocess_exec(
            self.d["java"], f"-Xmx{memory}M", f"-Xms{min(memory, 1024)}M", "-jar", self.d["jar"], "--nogui", cwd=self.files.server,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, limit=1 << 20, **({"creationflags": low} if low else {}))
        _mark(self.files.folder, self.p.pid)
        reading = asyncio.ensure_future(self._read())
        first = [asyncio.ensure_future(e.wait()) for e in (self.up, self.over)]
        await asyncio.wait(first, timeout=STARTS, return_when=asyncio.FIRST_COMPLETED)
        for f in first:
            f.cancel()
        if self.up.is_set() and not self.over.is_set():
            self.quiet_since = time.monotonic()
            tell(up=True)
            await self._let()
        elif not self.over.is_set():
            self.stop("slow")
        while not self.over.is_set():
            try:
                await asyncio.wait_for(self.over.wait(), 5)
            except asyncio.TimeoutError:
                now = time.monotonic()
                if not self.on and self.empty and now - self.quiet_since > (self.empty if self.played else max(self.empty, FIRST_WAIT)):
                    self.stop("empty")
                elif self.played and now - self.copied > EVERY:
                    await self._copy()
        tell(stopping=self.why)
        try:
            await self.door.close()  # before anything else: nobody gets in from here on
        except Exception as e:
            tell(trouble="way", error=e.__class__.__name__)
        clean = True
        if self.p.returncode is None:
            self.write("stop")
            try:
                await asyncio.wait_for(self.p.wait(), STOPS)
            except asyncio.TimeoutError:
                clean = False
                self.p.kill()
                await self.p.wait()
        reading.cancel()
        if self.played or self.up.is_set() and not self.files.copies():
            await self._copy(last=True)
        tell(stopped=self.why, clean=clean, code=self.p.returncode)


async def host(d: dict, loop, lines):
    s = Server(d)
    lines(s.line, lambda: s.stop("closed"))
    for name in ("SIGINT", "SIGTERM", "SIGHUP") if os.name != "nt" else ():  # the computer is shutting, or somebody ends it
        loop.add_signal_handler(getattr(signal, name), s.stop, "closed")
    await s.run()


async def join(d: dict, loop, lines):
    over = asyncio.Event()
    relay = d.get("relay")

    def line(d: dict):
        if d.get("stop"):
            over.set()
        if RELAYS.fullmatch(str(d.get("relay") or "")):
            lane.relay = d["relay"]
    lane = Lane(d["host"], relay if relay and RELAYS.fullmatch(relay) else None, bytes.fromhex(d["secret"]), d.get("addresses", ()), d.get("relays", True), d.get("address"))
    lines(line, over.set)
    try:
        port = await lane.open(int(d.get("port", 25565)))
        tell(joined=port)
    except Exception as e:
        tell(failed=e.__class__.__name__)
        over.set()
    if not await lane.watch(over):
        tell(failed="gone")
    try:
        await lane.close()
    except Exception:
        pass
    tell(stopped="asked")


# ---------- this program ----------
def _awake():
    """The computer doesn't fall asleep under the players. Its screen still may."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000001))  # goes with this thread
    elif sys.platform == "darwin":
        try:
            subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def _mark(folder: Path, pid: int):
    """Which program the server is, should this one be ended by force and leave it behind."""
    try:
        (folder / "server.pid").write_text(str(pid))
    except OSError:
        pass


def _end_the_last(folder: Path):
    """A server whose keeper was ended by force goes on without one, and holds the world. Only a program from this very folder is ended."""
    mark = folder / "server.pid"
    try:
        import psutil

        p = psutil.Process(int(mark.read_text()))
        if Path(p.exe()).resolve().is_relative_to((folder / "java").resolve()):
            p.terminate()  # on a Mac it saves first
            try:
                p.wait(60)
            except psutil.TimeoutExpired:
                p.kill()
    except (OSError, ValueError, ImportError):
        pass
    except Exception as e:  # psutil's own: it isn't there any more, or isn't ours
        if e.__class__.__name__ not in ("NoSuchProcess", "AccessDenied", "ZombieProcess"):
            raise
    mark.unlink(missing_ok=True)


def _alone(folder: Path, wait: float = STOPS + 60):
    """The one before may still be saving the same world. The mark goes with the program that holds it."""
    folder.mkdir(parents=True, exist_ok=True)
    held, until = open(folder / "running", "ab"), time.monotonic() + wait
    while True:
        try:
            if os.name == "nt":
                import msvcrt

                held.seek(0)
                msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _end_the_last(folder)
            return held
        except OSError:
            if time.monotonic() >= until:
                held.close()
                return None
            time.sleep(.5)


def main():
    first = sys.stdin.buffer.readline()
    try:
        d = json.loads(first)
        what = {"host": host, "join": join}[d["what"]]
    except (ValueError, KeyError, TypeError):
        return
    held = _alone(Path(d["folder"])) if what is host else True
    if held is None:
        tell(stopped="busy", clean=True)
        return
    if what is host:
        _awake()

    async def go():
        loop = asyncio.get_running_loop()
        await what(d, loop, lambda line, over: told(loop, line, over))
    asyncio.run(go())
    sys.stdout.flush()
    os._exit(0)  # the thread that reads what Jarvis says would hold it up


if __name__ == "__main__":
    main()
