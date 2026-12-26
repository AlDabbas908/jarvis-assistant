"""The direct line between two friends' Jarvises (friend_line.py), over the real thing on this computer: only what both agreed to gets one, whoever knocks has to
have the key, and what comes is bounded."""
import json
import os
import re
import struct
import threading
import time

import pytest

iroh = pytest.importorskip("iroh")

from jarvis import friend_line
from jarvis.friend_line import CHUNK, KIND, LineLost, Lines
from jarvis.friends import NotSent

ABOUT, OTHER = "00000000000000aa", "00000000000000bb"


class Post:
    """Stands in for the letterbox of one of two friends, which works at once."""

    def __init__(self, me: str, them: str):
        self.me, self.them, self.handlers, self.sent, self.other, self.lost, self.taken_back = me, {"id": them, "name": them.title(), "sure": True}, {}, [], None, False, []

    def on(self, kind, handler):
        self.handlers[kind] = handler

    def get(self, id):
        return self.them if self.them and id == self.them["id"] else None

    def send(self, friend, kind, body):
        self.sent.append(json.loads(json.dumps(body)))
        if not self.lost:
            self.other.handlers[kind](self.other.them, self.sent[-1])
        return f"m{len(self.sent)}"

    def on_its_way(self, id):
        return "left" if self.lost else ""

    def take_back(self, id):
        self.taken_back.append(id)


class Two:
    def __init__(self):
        a, b = Post("lina", "omar"), Post("omar", "lina")
        a.other, b.other = b, a
        self.a, self.b = Lines(a, relay=None), Lines(b, relay=None)
        self.pa, self.pb, self.lines, self.came = a, b, {}, threading.Semaphore(0)

    def agree(self, about=ABOUT, a=None, b=None):
        self.a.agree("omar", "beam", about, a or self.hold("a"))
        self.b.agree("lina", "beam", about, b or self.hold("b"))

    def hold(self, side):
        def talk(line):
            self.lines[side] = line
            self.came.release()
            while not line.closed:
                time.sleep(0.01)
        return talk

    def both(self):
        assert self.came.acquire(timeout=10) and self.came.acquire(timeout=10)
        return self.lines["a"], self.lines["b"]


@pytest.fixture
def two(monkeypatch):
    monkeypatch.setattr(friend_line, "FINDING", 0.5)
    monkeypatch.setattr(friend_line, "DIAL", 3.0)
    t = Two()
    yield t
    t.a.close(), t.b.close()


def soon(true, seconds=8):
    until = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < until, "it never happened"
        time.sleep(0.01)


def test_words_and_pieces_both_ways(two):
    two.agree()
    assert two.a.ring("omar", "beam", ABOUT)
    a, b = two.both()
    assert a.friend["name"] == "Omar" and b.friend["name"] == "Lina"
    piece = os.urandom(CHUNK)
    a.say({"pause": 12.5}), a.send(piece), b.say({"ok": "نعم"})
    assert b.hear(5) == {"pause": 12.5} and b.hear(5) == piece and a.hear(5) == {"ok": "نعم"}
    assert a.direct and b.direct and a.delay < 1
    assert two.a.on("beam", ABOUT) and not two.a.on("beam", OTHER)
    assert two.a.ring("omar", "beam", ABOUT) and len(two.pa.sent) == 1  # it is open already


def test_nothing_without_both_having_agreed(two):
    assert not two.a.ring("omar", "beam", ABOUT)  # we haven't ourselves: nothing even goes
    assert not two.pa.sent
    two.a.agree("omar", "beam", ABOUT, two.hold("a"))
    two.b.agree("lina", "beam", OTHER, two.hold("b"))
    two.b.agree("lina", "watch", ABOUT, two.hold("b"))
    two.b.agree("sara", "beam", ABOUT, two.hold("b"))  # someone else's
    assert not two.a.ring("omar", "beam", ABOUT, wait=0.5)
    assert not two.pb.sent and two.b._door is None  # they learn nothing: no answer, and no door opened
    assert not two.a.ring("omar", "beam", ABOUT, wait=0.2)


def test_the_key_is_for_whoever_was_rung_and_for_once(two):
    two.pa.lost = True
    two.agree()
    rung = []
    t = threading.Thread(target=lambda: rung.append(two.a.ring("omar", "beam", ABOUT, wait=6)))
    t.start()
    soon(lambda: two.pa.sent)
    door = two.pa.sent[0]
    for key in ("0" * 64, "", None, 7, ["x"]):
        with pytest.raises(Exception):
            two.b._wait(two.b._dial(door["node"], "", door["at"], key), 5)
    assert not two.lines
    conn, bi = two.b._wait(two.b._dial(door["node"], "", door["at"], door["key"]), 5)
    t.join()
    assert rung == [True]
    with pytest.raises(Exception):
        two.b._wait(two.b._dial(door["node"], "", door["at"], door["key"]), 5)
    conn.close(0, b"")


def test_it_isnt_put_through_to_someone_with_another_address(two):
    """The address is a key of its own, so whoever sits there without it can't take the call."""
    two.agree()
    here = two.a._wait(two.a._where(), 10)
    with pytest.raises(Exception):
        two.b._wait(two.b._dial("ab" * 32, "", here["at"], "0" * 64), 3)


def test_a_ring_that_comes_late_is_answered_with_one(two):
    """It was rung while the other computer was off. By the time it hears, that door is shut, so it rings back."""
    two.pa.lost = True
    two.agree()
    assert not two.a.ring("omar", "beam", ABOUT, wait=0.3)
    assert two.pa.taken_back == ["m1"]
    two.pa.lost = False
    late = {**two.pa.sent[0], "node": "cd" * 32}
    two.pb.handlers[KIND](two.pb.them, late)
    two.both()
    assert two.pb.sent[0]["back"] is True


def test_no_ringing_back_and_forth(two):
    two.agree()
    two.pb.handlers[KIND](two.pb.them, {"what": "beam", "about": ABOUT, "node": "cd" * 32, "relay": "", "at": ["127.0.0.1:9"], "key": "0" * 64, "back": True})
    soon(lambda: not two.b._dialling)
    time.sleep(0.2)
    assert not two.pb.sent


def test_both_ring_at_once(two):
    two.agree()
    # both doors are open first, so that the two rings really cross
    two.a._wait(two.a._where(), 10), two.b._wait(two.b._where(), 10)
    got = []
    them = [threading.Thread(target=lambda x=x, y=y: got.append(x.ring(y, "beam", ABOUT))) for x, y in ((two.a, "omar"), (two.b, "lina"))]
    [t.start() for t in them], [t.join() for t in them]
    assert got == [True, True]
    soon(lambda: two.a.on("beam", ABOUT) and two.b.on("beam", ABOUT))


@pytest.mark.parametrize("change", [{"about": "x"}, {"about": None}, {"node": "zz" * 32}, {"node": 5}, {"key": "short"}, {"at": "127.0.0.1:9"}, {"relay": None}, {"what": []}])
def test_nonsense_from_the_letterbox(two, change):
    two.agree()
    two.pb.handlers[KIND](two.pb.them, {"what": "beam", "about": ABOUT, "node": "cd" * 32, "relay": "", "at": [], "key": "0" * 64, **change})
    assert not two.b._dialling and not two.pb.sent


@pytest.mark.parametrize("raw", [struct.pack(">BI", 0, 1 << 30), struct.pack(">BI", 1, CHUNK + 1), struct.pack(">BI", 7, 3) + b"abc", struct.pack(">BI", 0, 0), struct.pack(">BI", 0, 3) + b"[1]", struct.pack(">BI", 0, 4) + b"\xff\xfe{}", struct.pack(">BI", 0, 60000) + b"[" * 60000])
def test_nonsense_on_the_line(two, raw):
    two.agree()
    two.a.ring("omar", "beam", ABOUT)
    a, b = two.both()
    a._do(a._out.write_all(raw), 5)
    with pytest.raises(LineLost):
        b.hear(5)
    assert b.closed
    with pytest.raises(LineLost):
        b.say({})


def test_silence_and_hanging_up(two):
    two.agree()
    two.a.ring("omar", "beam", ABOUT)
    a, b = two.both()
    with pytest.raises(LineLost):
        b.hear(0.2)
    with pytest.raises(LineLost):  # and the other side hears that it is over
        a.hear(5)
    soon(lambda: not two.a.on("beam", ABOUT) and not two.b.on("beam", ABOUT))
    assert two.b.ring("lina", "beam", ABOUT)  # another can be opened
    two.both()


def test_over_and_forgotten(two):
    two.agree(), two.agree(OTHER)
    two.a.ring("omar", "beam", ABOUT)
    a, b = two.both()
    two.a.over("beam", ABOUT)
    assert a.closed
    with pytest.raises(LineLost):
        b.hear(5)
    assert not two.a.ring("omar", "beam", ABOUT)
    two.a.forget("omar")
    assert not two.a._agreed


def test_the_door_shuts_when_nobody_needs_it(two, monkeypatch):
    monkeypatch.setattr(friend_line, "LINGERS", 0.3)
    two.agree()
    two.a.ring("omar", "beam", ABOUT)
    a, b = two.both()
    time.sleep(1)
    a.say({"still": "here"})
    assert b.hear(5) == {"still": "here"} and two.a._door
    two.a.over("beam", ABOUT)
    soon(lambda: two.a._door is None and two.b._door is None)


def test_a_mac_with_an_intel_processor(two, monkeypatch):
    monkeypatch.setattr(friend_line, "possible", lambda: False)
    two.agree()
    with pytest.raises(NotSent):
        two.a.ring("omar", "beam", ABOUT)


def test_one_who_never_listens_finds_out_too(two):
    two.agree()
    two.a.ring("omar", "beam", ABOUT)
    a, b = two.both()
    a.close()
    soon(lambda: b.closed and not two.b.on("beam", ABOUT))


def test_only_what_the_letterbox_may_carry(two):
    """What goes through it: no name, nothing about what it is for but the feature's own word."""
    two.agree()
    two.a.ring("omar", "beam", ABOUT)
    assert two.pa.sent[0].keys() == {"what", "about", "key", "back", "node", "relay", "at"}
    assert re.fullmatch(r"[0-9a-f]{64}", two.pa.sent[0]["key"])


def test_a_friend_does_not_pick_the_servers(two, monkeypatch):
    two.agree()
    asked = []
    monkeypatch.setattr(two.b, "_go", lambda friend, k, node, relay, at, key, back: asked.append((relay, at)) or two.b._dialling.discard(k))
    for relay in ("https://evil.example", "http://evil.example", "https://relay.n0.iroh.link.evil.example", "https://euc1-1.relay.n0.iroh.link./"):
        two.pb.handlers[KIND](two.pb.them, {"what": "beam", "about": ABOUT, "node": "cd" * 32, "relay": relay, "key": "0" * 64, "back": True,
                                            "at": ["127.0.0.1:9", "[::1]:9", "224.0.0.1:9", "0.0.0.0:9", "169.254.1.1:9", "192.168.1.5:0", "999.1.1.1:9", "192.168.1.5:9"]})
        time.sleep(0.05)
    assert asked == [("", ["192.168.1.5:9"])] * 3 + [("https://euc1-1.relay.n0.iroh.link./", ["192.168.1.5:9"])]


def test_a_door_opened_while_the_last_one_closes(two, monkeypatch):
    two.agree()
    assert two.a.ring("omar", "beam", ABOUT)
    for line in two.both():
        line.close()
    import asyncio

    async def both():
        shut = asyncio.ensure_future(two.a._close_door())
        await asyncio.sleep(0)
        await two.a._endpoint()
        await shut
        return [t.done() for t in two.a._minding]
    assert two.a._wait(both(), 10) == [False, False]
    two.agree()
    assert two.a.ring("omar", "beam", ABOUT)
