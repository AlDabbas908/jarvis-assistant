"""A direct line between two friends' Jarvises, for what the letterbox (friends.py) is too small or too slow for: a big file, or two videos kept in step.

    lines.agree(friend, "beam", about, talk)    we'd take a line with that friend about this: talk(line) is run for each, on a thread of its own
    lines.ring(friend, "beam", about)           have their Jarvis come on the line now. True once it has, and talk(line) is running on both sides
    lines.over("beam", about)                   not any more. A line that is open is closed

    line.say({"pause": 12.5}), line.send(some bytes), line.hear(timeout) -> a dict or bytes, whichever they sent. LineLost when it is gone

`what` is the feature, `about` a number of 16 hex digits both know (secrets.token_hex(8)). Both sides must have agreed, each after its own user's yes: a ring
about anything else is let go without a word, so nobody can find out this way whether a computer is on, or its address.

How it gets there: iroh, which is QUIC straight from one computer to the other, through both routers. The one who rings opens a door and sends its address and a
key for one use through the letterbox, locked for that friend. The other knocks. So each knows for certain who is on the line: the key and the address came locked,
and the address is a public key that has to prove itself. Everything on the line is encrypted between the two.
- The two computers learn each other's internet address. That can't be helped, and the user is told before the first yes.
- iroh's public relays help the two find a way (`friends: relay:` in config.yaml takes another). When the routers let nothing through, everything goes by way of a
  relay, slower. It sees both addresses and how much goes, never what.
- Nothing is published anywhere. The door has a new key each time it is opened, and closes when no line has been needed for LINGERS seconds.
- What comes over the line was written by someone else's program. It is bounded here, and to be checked by whoever takes it.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import ipaddress
import importlib.util
import json
import re
import secrets
import struct
import threading
import time

from .friends import NotSent

KIND = "line"
ALPN = b"jarvis/friend-line/1"
CHUNK = 1 << 20      # the most bytes of a file in one piece
WORDS = 1 << 16      # and of JSON
RINGS = 45.0         # how long a door waits for a knock. The letterbox takes a second or two when both are on
DIAL = 20.0          # to get through once it is known where to
HELLO = 10.0
LINGERS = 60.0
FINDING = 6.0        # to learn what this computer's own address looks like from outside
MOST_AGREED = 50
MOST_KNOCKS = 8      # at once
ABOUT = re.compile(r"[0-9a-f]{16}")
_NODE = re.compile(r"[0-9a-f]{64}")
_AT = re.compile(r"(?:\d{1,3}(?:\.\d{1,3}){3}|\[[0-9a-fA-F:.]{2,45}\]):\d{1,5}")
_RELAY = re.compile(r"https://[a-z0-9-]{1,40}\.relay\.n0\.iroh\.link\.?/?")  # iroh's own


def _a_computer(at: str) -> bool:
    """Whether that address can be another computer's."""
    host, _, port = at.rpartition(":")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return 0 < int(port) < 65536 and not (ip.is_loopback or ip.is_multicast or ip.is_unspecified or ip.is_link_local or ip.is_reserved)


class LineLost(Exception):
    """The other one is gone, or what came can't be right."""


def possible() -> bool:
    """Whether this computer has what it takes. There is no iroh for a Mac with an Intel processor."""
    return importlib.util.find_spec("iroh") is not None


class Line:
    """One open line. Its methods wait, so they are for the thread that has it. One thread may hear while another says."""

    def __init__(self, lines, friend: dict, conn, send, recv):
        self.friend, self._lines, self._conn, self._out, self._in = friend, lines, conn, send, recv
        self._saying = threading.Lock()
        self.closed = False

    def _do(self, job, timeout: float | None):
        if self.closed:
            job.close()
            raise LineLost("closed")
        try:
            return self._lines._wait(job, timeout)
        except LineLost:
            raise
        except TimeoutError:
            self.close()  # half a piece may have been read
            raise LineLost("nothing came") from None
        except Exception as e:
            self.close()
            raise LineLost(e.__class__.__name__) from None

    def say(self, words: dict, timeout: float | None = 60):
        body = json.dumps(words, ensure_ascii=False, separators=(",", ":")).encode()
        if len(body) > WORDS:
            raise ValueError("too long for a line")
        with self._saying:
            self._do(self._put(0, body), timeout)

    def send(self, piece: bytes, timeout: float | None = 120):
        """Waits while the way there is full, so it never gets ahead of the other side."""
        if not 0 < len(piece) <= CHUNK:
            raise ValueError("a piece is 1 byte to 1 MB")
        with self._saying:
            self._do(self._put(1, piece), timeout)

    async def _put(self, kind: int, body: bytes):
        await self._out.write_all(struct.pack(">BI", kind, len(body)) + body)

    def hear(self, timeout: float | None = 60) -> dict | bytes:
        """The next thing they said or sent. Raises LineLost, and the line is closed, if nothing comes in time."""
        return self._do(self._get(), timeout)

    async def _get(self):
        kind, size = struct.unpack(">BI", await self._in.read_exact(5))
        if kind > 1 or size > (CHUNK if kind else WORDS) or not size:
            raise ValueError("that isn't a piece")
        body = await self._in.read_exact(size)
        if kind:
            return body
        words = json.loads(body)
        if not isinstance(words, dict):
            raise ValueError("those aren't words")
        return words

    @property
    def direct(self) -> bool:
        """Straight from one computer to the other, not by way of a relay."""
        return any(p.is_selected and p.is_ip for p in self._conn.paths())

    @property
    def delay(self) -> float:
        """Seconds for something to get there and back."""
        return (self._conn.rtt() or 0) / 1000

    def close(self):
        """What hasn't arrived yet is lost, so have the other side say that it's done first."""
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                self._conn.close(0, b"")


class _Ring:
    def __init__(self, id: str, what: str, about: str):
        self.friend, self.what, self.about, self.key, self.node = id, what, about, secrets.token_hex(32), ""
        self.done, self.ok = threading.Event(), False

    def end(self, ok: bool):
        self.ok = self.ok or ok
        self.done.set()


class Lines:
    def __init__(self, friends, relay: str | None = ""):
        """friends: friends.Friends, the letterbox. relay: "" for iroh's own, another's address, or None for none at all, as in the tests."""
        self.friends, self.relay = friends, relay
        self._agreed: dict[tuple, object] = {}   # (friend's id, what, about) -> talk
        self._open: dict[tuple, Line] = {}
        self._rings: dict[tuple, _Ring] = {}
        self._dialling: set[tuple] = set()
        self._loop, self._door, self._opening, self._knocks, self._minding = None, None, None, 0, []
        self._used, self._shut = 0.0, False
        self._lock = threading.RLock()
        friends.on(KIND, self._rung)

    # ---------- for the features ----------
    def agree(self, friend, what: str, about: str, talk):
        """The user is fine with a line to that friend for this. talk(line) is called for each that comes about, and the line closed after it."""
        if not ABOUT.fullmatch(about):
            raise ValueError(about)
        with self._lock:
            if len(self._agreed) >= MOST_AGREED:
                raise NotSent("Too much is going on with other Jarvises already.")
            self._agreed[self._id(friend), what, about] = talk

    def over(self, what: str, about: str):
        with self._lock:
            keys = [k for k in self._agreed if k[1:] == (what, about)]
            for k in keys:
                self._agreed.pop(k)
            lines = [self._open.pop(k) for k in keys if k in self._open]
            rings = [self._rings.pop(k) for k in keys if k in self._rings]
        for r in rings:
            r.end(False)
        for line in lines:
            line.close()

    def forget(self, id: str = ""):
        """That friend is gone, or everyone."""
        with self._lock:
            them = {k[1:] for k in self._agreed if not id or k[0] == id}
        for what, about in them:
            self.over(what, about)

    def on(self, what: str, about: str) -> bool:
        """Whether a line about this is open now."""
        with self._lock:
            return any(k[1:] == (what, about) for k in self._open)

    def ring(self, friend, what: str, about: str, wait: float = RINGS, back: bool = False) -> bool:
        """Have their Jarvis come on the line. False if it didn't within `wait` seconds: their computer is off, or they haven't agreed.
        Raises NotSent if it can't even be tried. It costs one of the letterbox's few hundred messages a day, so don't ring again at once."""
        id = self._id(friend)
        key = (id, what, about)
        if not possible():
            raise NotSent("This computer can't open a direct line to another.")
        with self._lock:
            if key not in self._agreed:
                return False
            if key in self._open:
                return True
            r = self._rings.get(key)
            mine = r is None
            if mine:
                r = self._rings[key] = _Ring(id, what, about)
        sent = ""
        try:
            if mine:
                door = self._wait(self._where(), FINDING + 20)
                r.node = door["node"]
                until = time.monotonic() + DIAL
                while key in self._dialling and not r.done.is_set() and time.monotonic() < until:
                    time.sleep(0.05)  # they have just rung, and one line is enough
                if not r.done.is_set():
                    sent = self.friends.send(id, KIND, {"what": what, "about": about, "key": r.key, "back": back, **door})
            r.done.wait(wait)
            return r.ok
        except NotSent:
            raise
        except Exception as e:
            print(f"[friends' line] no door: {e.__class__.__name__}: {e}")
            raise NotSent("I couldn't open a line from this computer.") from None
        finally:
            if mine:
                with self._lock:
                    if self._rings.get(key) is r:
                        self._rings.pop(key)
                r.end(False)
                if sent and self.friends.on_its_way(sent):
                    with contextlib.suppress(OSError):
                        self.friends.take_back(sent)  # that door is shut by the time it would be handed over again

    def close(self):
        with self._lock:
            self._shut = True
            lines, self._agreed = list(self._open.values()), {}
            rings = list(self._rings.values())
        for r in rings:
            r.end(False)
        for line in lines:
            line.close()
        if self._loop:
            with contextlib.suppress(Exception):
                self._wait(self._close_door(), 2)
            self._loop.call_soon_threadsafe(self._loop.stop)

    @staticmethod
    def _id(friend) -> str:
        return friend["id"] if isinstance(friend, dict) else friend

    # ---------- the door ----------
    def _wait(self, job, timeout: float | None):
        """Have `job` done on the lines' own loop, from any other thread."""
        with self._lock:
            if self._loop is None:
                self._loop = asyncio.new_event_loop()
                threading.Thread(target=self._loop.run_forever, name="friends' lines", daemon=True).start()
        return asyncio.run_coroutine_threadsafe(asyncio.wait_for(job, timeout), self._loop).result()

    async def _bind(self):
        import iroh  # not at the top: without it he only loses this

        relay = iroh.RelayMode.disabled() if self.relay is None else iroh.RelayMode.custom_from_urls([self.relay]) if self.relay else iroh.RelayMode.default_mode()
        # "minimal" and not "n0": that one would publish where this computer is, for whoever has its key
        self._door = await iroh.Endpoint.bind(iroh.EndpointOptions(preset=iroh.preset_minimal(), alpns=[ALPN], relay_mode=relay))
        self._minding = [asyncio.ensure_future(self._answer(self._door)), asyncio.ensure_future(self._tend(self._door))]
        if self.relay is not None:
            with contextlib.suppress(asyncio.TimeoutError):  # without a relay the two may still be in one house
                await asyncio.wait_for(self._door.online(), FINDING)
        return self._door

    async def _endpoint(self):
        self._used = time.monotonic()
        if self._door is None or self._door.is_closed():
            if self._opening is None:
                self._opening = asyncio.ensure_future(self._bind())
                self._opening.add_done_callback(lambda _: setattr(self, "_opening", None))
        return await asyncio.shield(self._opening) if self._opening else self._door

    async def _where(self) -> dict:
        at = (await self._endpoint()).addr()
        return {"node": str(at.id()), "relay": at.relay_url() or "", "at": at.direct_addresses()[:12]}

    async def _tend(self, door):
        while self._door is door:
            await asyncio.sleep(min(5.0, LINGERS))
            with self._lock:
                busy = self._open or self._rings or self._dialling or self._knocks
            if busy:
                self._used = time.monotonic()
            elif time.monotonic() - self._used > LINGERS:
                await self._close_door()

    async def _close_door(self):
        door, minding, self._door, self._minding = self._door, self._minding, None, []  # another may be opened while this one closes
        if door:
            others = [t for t in minding if t is not asyncio.current_task()]
            for t in others:
                t.cancel()
            await asyncio.gather(*others, return_exceptions=True)
            await door.close()

    # ---------- being rung ----------
    def _rung(self, friend: dict, body: dict):
        """From the letterbox, on its thread. Only for what the user has agreed to, and what else is in it is let go."""
        what, about, node, relay, at, key = (body.get(k) for k in ("what", "about", "node", "relay", "at", "key"))
        if not (all(isinstance(x, str) for x in (what, about, node, relay, key)) and isinstance(at, list) and ABOUT.fullmatch(about) and _NODE.fullmatch(node) and re.fullmatch(r"[0-9a-f]{64}", key)):
            return
        if relay and relay.rstrip("/") != (self.relay or "").rstrip("/") and not _RELAY.fullmatch(relay):
            relay = ""  # a friend doesn't pick the servers this computer turns to. Straight there may still work
        at = [a for a in at[:12] if isinstance(a, str) and _AT.fullmatch(a) and _a_computer(a)]
        k = (friend["id"], what, about)
        with self._lock:
            if k not in self._agreed or k in self._dialling or self._shut or not possible():
                return
            ours = self._rings.get(k)
            if ours and ours.node and ours.node < node and body.get("back") is not True:
                return  # both rang at once: they come to our door
            self._dialling.add(k)
        threading.Thread(target=self._go, args=(friend, k, node, relay, at, key, body.get("back") is True), name="friends' line", daemon=True).start()

    def _go(self, friend: dict, k: tuple, node: str, relay: str, at: list[str], key: str, back: bool):
        try:
            conn, bi = self._wait(self._dial(node, relay, at, key), DIAL)
        except Exception as e:
            print(f"[friends' line] didn't get through: {e.__class__.__name__}")
            conn = None
        finally:
            with self._lock:
                self._dialling.discard(k)
        if conn:
            self._begin(friend, k, conn, bi)
        elif not back:  # it was rung while this computer was off, or only the other way round works
            with contextlib.suppress(NotSent):
                self.ring(friend, k[1], k[2], back=True)

    async def _dial(self, node: str, relay: str, at: list[str], key: str):
        import iroh

        door = await self._endpoint()
        conn = await door.connect(iroh.EndpointAddr(iroh.EndpointId.from_string(node), relay or None, at), ALPN)
        try:
            bi = await conn.open_bi()
            hello = json.dumps({"key": key}).encode()
            await bi.send().write_all(struct.pack(">BI", 0, len(hello)) + hello)
            if await bi.recv().read_exact(2) != b"ok":
                raise ValueError("turned away")
        except BaseException:
            conn.close(1, b"")
            raise
        return conn, bi

    # ---------- a knock at the door ----------
    async def _answer(self, door):
        while (knock := await door.accept_next()) is not None:
            if self._knocks >= MOST_KNOCKS or not self._rings:
                await knock.ignore()
                continue
            self._knocks += 1
            asyncio.ensure_future(self._let_in(knock))

    async def _let_in(self, knock):
        conn = None
        try:
            async with asyncio.timeout(HELLO):
                conn = await (await knock.accept()).connect()
                bi = await conn.accept_bi()
                kind, size = struct.unpack(">BI", await bi.recv().read_exact(5))
                if kind or size > 200:
                    raise ValueError("no hello")
                key = json.loads(await bi.recv().read_exact(size))["key"]
                with self._lock:
                    r = next((r for r in self._rings.values() if hmac.compare_digest(r.key.encode(), str(key).encode())), None)
                    if r is None or r.done.is_set():
                        raise ValueError("nobody we rang")
                    r.key = secrets.token_hex(32)  # it was for once
                await bi.send().write_all(b"ok")
            friend = self.friends.get(r.friend)
            if not friend:
                raise ValueError("not a friend any more")
            await asyncio.to_thread(self._begin, friend, (r.friend, r.what, r.about), conn, bi)
        except Exception as e:
            print(f"[friends' line] a knock came to nothing: {e.__class__.__name__}")
            if conn:
                conn.close(1, b"")
        finally:
            self._knocks -= 1

    def _begin(self, friend: dict, k: tuple, conn, bi):
        line = Line(self, friend, conn, bi.send(), bi.recv())
        with self._lock:
            talk = self._agreed.get(k)
            old = self._open.pop(k, None)
            if talk:
                self._open[k] = line
            r = self._rings.get(k)
        if old:
            old.close()  # the newer one counts: the other side has started again
        if not talk:
            line.close()
            return
        asyncio.run_coroutine_threadsafe(self._until_gone(line), self._loop)
        if r:
            r.end(True)
        threading.Thread(target=self._talk, args=(k, line, talk), name=f"friends' line: {k[1]}", daemon=True).start()

    @staticmethod
    async def _until_gone(line: Line):
        """So that whoever only waits, or only says something now and then, finds out too."""
        with contextlib.suppress(Exception):
            await line._conn.closed()
        line.closed = True

    def _talk(self, k: tuple, line: Line, talk):
        try:
            talk(line)
        except LineLost as e:
            print(f"[friends' line] {k[1]}: lost ({e})")
        except Exception as e:
            print(f"[friends' line] {k[1]}: {e.__class__.__name__}: {e}")
        finally:
            line.close()
            with self._lock:
                if self._open.get(k) is line:
                    self._open.pop(k)


def make_lines(cfg, friends) -> Lines:
    relay = str((cfg.raw.get("friends") or {}).get("relay") or "").strip()
    if relay and not _RELAY.fullmatch(relay):
        print("(friends: the relay in config.yaml isn't an https address, so the usual ones are used)")
        relay = ""
    return Lines(friends, relay)
