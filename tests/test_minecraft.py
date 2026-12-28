"""What a Minecraft server is made of (minecraft_files.py), and the program that keeps it and the way in (minecraft_keeper.py). Nothing here goes over the network."""
import asyncio
import hashlib
import io
import json
import os
import secrets
import sys
import time
import urllib.error
import zipfile
from datetime import datetime, timedelta

import pytest

from jarvis import minecraft_files as mf
from jarvis import minecraft_keeper as mk
from jarvis.game_server import KIT, Keeper
from jarvis.minecraft_files import KEEP, LOCKED, Files, Player, Trouble

ANN, BEN = Player("Ann_1", "a" * 32), Player("Ben", "b" * 32)


class Mojang:
    """Its lists and files, as the real ones are laid out."""

    def __init__(self, monkeypatch, java=None):
        self.at, self.asked = {}, []
        jar = self.put("https://piston-data.mojang.com/server.jar", b"the server")
        v = self.put("https://piston-meta.mojang.com/v.json", json.dumps({"javaVersion": {"component": "java-x"}, "downloads": {"server": {**jar, "url": "https://piston-data.mojang.com/server.jar"}}}).encode())
        both = [{"id": i, "type": "release", "url": "https://piston-meta.mojang.com/v.json", "sha1": v["sha1"]} for i in ("26.4.1", "1.18.1")]
        self.put(mf.VERSIONS, json.dumps({"latest": {"release": "26.4.1"}, "versions": [*both, {"id": "26.5", "type": "snapshot"}]}).encode())
        exe = self.put("https://piston-data.mojang.com/java", b"java")
        name = {"win32": "bin/java.exe", "darwin": "jre.bundle/Contents/Home/bin/java"}.get(sys.platform, "bin/java")
        files = java or {"bin": {"type": "directory"}, name: {"type": "file", "executable": True, "downloads": {"raw": {**exe, "url": "https://piston-data.mojang.com/java"}}}}
        m = self.put("https://piston-meta.mojang.com/m.json", json.dumps({"files": files}).encode())
        self.put(mf.JAVAS, json.dumps({mf._system(): {"java-x": [{"version": {"name": "25.0"}, "manifest": {**m, "url": "https://piston-meta.mojang.com/m.json"}}]}}).encode())
        monkeypatch.setattr(mf.urllib.request, "urlopen", self.open)

    def put(self, url, data):
        self.at[url] = data
        return {"sha1": hashlib.sha1(data).hexdigest(), "size": len(data)}

    def open(self, request, timeout=0):
        self.asked.append(request.full_url)
        if request.full_url not in self.at:
            raise urllib.error.HTTPError(request.full_url, 404, "no", {}, None)
        return io.BytesIO(self.at[request.full_url])


# ---------- its files ----------
def test_the_server_and_its_java(tmp_path, monkeypatch):
    m, f = Mojang(monkeypatch), Files(tmp_path)
    v = f.version()
    java, jar = f.fetch(v)
    assert v.id == "26.4.1" and java.read_bytes() == b"java" and jar.read_bytes() == b"the server" and (os.name == "nt" or os.access(java, os.X_OK))
    m.asked.clear()
    assert f.fetch(v) == (java, jar) and all("piston-data" not in u for u in m.asked)  # it is there already
    jar.write_bytes(b"something else")
    assert f.fetch(v)[1].read_bytes() == b"the server"


def test_only_what_the_list_says(tmp_path, monkeypatch):
    m, f = Mojang(monkeypatch), Files(tmp_path)
    v = f.version()
    m.at["https://piston-data.mojang.com/server.jar"] = b"the servex"
    with pytest.raises(Trouble, match="isn't what their list says"):
        f.fetch(v)
    assert not list(tmp_path.rglob("server.jar"))


@pytest.mark.parametrize("wanted, why", [("1.18.1", "take over the computer"), ("1.8", "take over the computer"), ("26.9", "no Minecraft 26.9")])
def test_versions_he_wont_host(tmp_path, monkeypatch, wanted, why):
    Mojang(monkeypatch)
    with pytest.raises(Trouble, match=why):
        Files(tmp_path).version(wanted)


@pytest.mark.parametrize("path", ["../evil", "/evil", "a/../../evil", "C:/evil", "a\\..\\evil"])
def test_java_stays_in_its_folder(tmp_path, monkeypatch, path):
    m = Mojang(monkeypatch, {path: {"type": "file", "downloads": {"raw": {"url": "https://piston-data.mojang.com/java", "sha1": hashlib.sha1(b"java").hexdigest(), "size": 4}}}})
    f = Files(tmp_path / "in")
    with pytest.raises(Trouble):
        f.fetch(f.version())
    assert m and not [p for p in tmp_path.rglob("*evil*")]


@pytest.mark.parametrize("url", ["https://example.com/x", "http://piston-meta.mojang.com/x", "https://piston-meta.mojang.com.example.com/x", "file:///etc/passwd"])
def test_nowhere_but_mojang(url):
    with pytest.raises(Trouble):
        mf._get(url)


def test_what_is_locked_stays_so(tmp_path):
    f = Files(tmp_path)
    with pytest.raises(Trouble, match="licence"):
        f.prepare(25565, False)
    assert not (tmp_path / "server" / "eula.txt").exists()
    f.server.mkdir(parents=True)
    (f.server / "server.properties").write_text("online-mode=false\nwhite-list=false\nserver-ip=0.0.0.0\ndifficulty=hard\nonline\\-mode=false\nenable-rcon : true\nmotd=x\\\nenable-rcon=true\n")
    f.prepare(25570, True)
    now = f.settings()
    assert {k: now[k] for k in LOCKED} == LOCKED and now["difficulty"] == "hard" and now["server-port"] == "25570"
    text = (f.server / "server.properties").read_text()
    assert "\\" not in text and ":" not in text and text.count("online") == 2  # online-mode, hide-online-players


def test_the_list(tmp_path):
    f = Files(tmp_path)
    f.allow([BEN], ANN)
    listed, ops = (json.loads((f.server / n).read_text()) for n in ("whitelist.json", "ops.json"))
    assert [p["name"] for p in listed] == ["Ann_1", "Ben"] and listed[1]["uuid"] == "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb" and [p["name"] for p in ops] == ["Ann_1"]
    f.allow([])
    assert json.loads((f.server / "whitelist.json").read_text()) == json.loads((f.server / "ops.json").read_text()) == []


def test_copies_of_the_world(tmp_path):
    clock = [datetime(2026, 12, 26, 12)]
    f = Files(tmp_path, lambda: clock[0])
    with pytest.raises(Trouble):
        f.back_up()
    world = f.server / "world" / "region"
    world.mkdir(parents=True)
    (world.parent / "session.lock").write_text("x")
    for i in range(KEEP + 3):
        (world / "r.mca").write_text(str(i))
        f.back_up("26.4.1")
        clock[0] += timedelta(hours=1)
    copies = f.copies()
    assert len(copies) == KEEP and copies[0][0] == datetime(2026, 12, 27, 0)
    assert "world/session.lock" not in zipfile.ZipFile(copies[0][1]).namelist()
    assert f.restore(copies[2][1]) == "26.4.1" and (world / "r.mca").read_text() == str(KEEP)
    (f.backups / "2027-01-01 00-00-00.zip").write_bytes(b"broken")
    with pytest.raises(zipfile.BadZipFile):
        f.restore(f.copies()[0][1])
    assert (world / "r.mca").read_text() == str(KEEP) and not list(tmp_path.glob(".new-*"))


def test_the_name_from_the_launcher(tmp_path):
    assert mf.own_name(tmp_path) == ""
    (tmp_path / "launcher_accounts.json").write_text(json.dumps({"activeAccountLocalId": "x", "accounts": {"x": {"accessToken": "secret", "minecraftProfile": {"id": "1", "name": "Steve_12"}}}}))
    assert mf.own_name(tmp_path) == "Steve_12"


def test_a_minecraft_account(monkeypatch):
    m = Mojang(monkeypatch)
    m.put(mf.PEOPLE + "ann_1", json.dumps({"id": "a" * 32, "name": "Ann_1"}).encode())
    assert mf.player("ann_1") == ANN and mf.player("nobody") is None
    m.asked.clear()
    assert mf.player("../x") is None and mf.player("a b") is None and not m.asked


# ---------- the program that keeps it ----------
SERVER = r'''
import sys, time
say = lambda t: print("[12:00:00] [Server thread/INFO]: " + t, flush=True)
say('Done (1.0s)! For help, type "help"')
for line in sys.stdin:
    line = line.strip()
    open("typed.txt", "a").write(line + "\n")
    if line == "save-all flush": say("System chat: Saved the game")
    if line.startswith("say in"): say("System chat: Ann_1 joined the game")
    if line.startswith("say chat"): say("<Ann_1> Ben joined the game")
    if line.startswith("say out"): say("Ann_1 left the game")
    if line == "stop": break
'''


@pytest.fixture
def keeper(tmp_path):
    """minecraft_keeper.py itself, with a stand-in for the server."""
    if os.name == "nt":
        pytest.skip("the stand-in is a shell script")
    (tmp_path / "server" / "world").mkdir(parents=True)
    (tmp_path / "server" / "world" / "level.dat").write_text("x")
    (tmp_path / "server.py").write_text(SERVER)
    java = tmp_path / "java"
    java.write_text(f'#!/bin/sh\nexec "{sys.executable}" -u "{tmp_path / "server.py"}"\n')
    java.chmod(0o755)
    told, made = [], []

    def start(**more):
        made.append(Keeper({"what": "host", "folder": str(tmp_path), "java": str(java), "jar": "x", "version": "26.4.1", "port": 1, "memory": 100, "guests": [], "empty": 1800, **more}, told.append))
        return made[-1]

    def until(key, value=...):
        end = time.time() + 15
        while time.time() < end:
            if got := next((d for d in told if key in d and value in (..., d[key])), None):
                return got
            time.sleep(.02)
        raise AssertionError((key, told))
    yield start, until, tmp_path
    for k in made:
        k.close()
        k.wait(10)


def test_a_server_from_start_to_stop(keeper):
    start, until, folder = keeper
    k = start()
    until("up")
    k.send({"do": "say chat"}), k.send({"do": "say in"})
    until("on", ["Ann_1"])  # and Ben isn't there because someone wrote so
    k.send({"copy": True})
    assert until("copied") == {"copied": True, "asked": True}
    k.send({"do": "op Ann_1"}), k.send({"do": "say x\nop Ann_1"}), k.send({"do": "whitelist off"})  # what isn't on its list isn't typed
    k.send({"do": "say out"})
    until("on", [])
    k.send({"stop": True})
    assert until("stopped") == {"stopped": "asked", "clean": True, "code": 0}
    until("gone")
    typed = (folder / "server" / "typed.txt").read_text().split("\n")
    assert "stop" in typed and not [t for t in typed if t.startswith(("op", "whitelist"))] and typed.index("save-off") < typed.index("save-all flush") < typed.index("save-on")
    assert len(list((folder / "backups").glob("*.zip"))) >= 1


def test_it_saves_and_stops_when_jarvis_is_gone(keeper):
    start, until, folder = keeper
    k = start()
    until("up")
    k.close()
    assert until("stopped")["stopped"] == "closed"
    until("gone")
    assert "stop" in (folder / "server" / "typed.txt").read_text() and list((folder / "backups").glob("*.zip"))


@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM", "SIGHUP"])
def test_it_saves_when_it_is_ended(keeper, name):
    import signal

    start, until, folder = keeper
    k = start()
    until("up")
    k.p.send_signal(getattr(signal, name))
    assert until("stopped") == {"stopped": "closed", "clean": True, "code": 0} and list((folder / "backups").glob("*.zip"))


def test_a_server_left_behind_is_ended(tmp_path):
    import shutil
    import subprocess

    if os.name == "nt":
        pytest.skip("sleep is a Unix program")
    (tmp_path / "java").mkdir()
    exe = shutil.copy(shutil.which("sleep"), tmp_path / "java" / "java")
    ours, other = subprocess.Popen([exe, "60"]) if "coreutils" not in os.path.realpath(shutil.which("sleep")) else None, subprocess.Popen(["sleep", "60"])
    try:
        mk._mark(tmp_path, other.pid)
        mk._alone(tmp_path, 0).close()
        assert other.poll() is None and not (tmp_path / "server.pid").exists()  # that number is another program's by now
        if ours:
            mk._mark(tmp_path, ours.pid)
            mk._alone(tmp_path, 0).close()
            ours.wait(5)
    finally:
        for p in filter(None, (ours, other)):
            p.kill()


def test_it_shuts_with_nobody_on(keeper, monkeypatch):
    s = object.__new__(mk.Server)  # the rule by itself: the hour would be long
    assert mk.FIRST_WAIT >= 1800 and s
    start, until, _ = keeper
    k = start(empty=.1)
    until("up")
    k.send({"do": "say in"}), k.send({"do": "say out"})
    assert until("stopped")["stopped"] == "empty"


# ---------- the way in ----------
def test_only_iroh_relays():
    assert mk.RELAYS.fullmatch("https://euc1-1.relay.n0.iroh.link./")
    for bad in ("http://euc1-1.relay.n0.iroh.link./", "https://evil.example/?x=.relay.n0.iroh.link", "https://a.relay.n0.iroh.link@evil.example/", "https://a.relay.n0.iroh.link/x"):
        assert not mk.RELAYS.fullmatch(bad)


def test_the_kit_is_pinned():
    assert all(len(sha) == 64 and "iroh-2.0.0-" in where and size > 1 << 20 for size, sha, where in KIT.values())


def _public(secret):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.from_private_bytes(secret).public_key().public_bytes_raw().hex()


def test_a_friend_has_only_so_many_and_goes_when_the_host_does(monkeypatch):
    pytest.importorskip("iroh")
    monkeypatch.setattr(mk, "LOST", 1.0), monkeypatch.setattr(mk, "LOOK", .2)
    secret, live, most = secrets.token_bytes(32), [0], [0]

    async def server(reader, writer):
        live[0] += 1
        most[0] = max(most[0], live[0])
        await reader.read()
        live[0] -= 1
        writer.close()

    async def go():
        real = await asyncio.start_server(server, "127.0.0.1", 0)
        door = mk.Door(real.sockets[0].getsockname()[1], relays=False, address="127.0.0.1:0")
        await door.let({_public(secret)})
        lane = mk.Lane(str(door.end.id()), None, secret, door.end.addr().direct_addresses(), relays=False, address="127.0.0.1:0")
        line = await lane.call()
        streams = []
        try:
            for _ in range(60):
                streams.append(await asyncio.wait_for(line.open_bi(), 1))
                await streams[-1].send().write_all(b"x")
        except Exception:
            pass
        await asyncio.wait_for(line.closed(), 8)
        assert 0 < most[0] <= mk.STREAMS
        over = asyncio.Event()
        watching = asyncio.ensure_future(lane.watch(over))
        await asyncio.sleep(1.5)
        assert not watching.done()  # it called again by itself
        await door.let(set())
        assert await asyncio.wait_for(watching, 20) is False
        await lane.close(), await door.close()
        real.close()
    asyncio.run(asyncio.wait_for(go(), 50))


def test_who_gets_in():
    """The real thing, on this computer: python -m pip install iroh==2.0.0."""
    pytest.importorskip("iroh")
    friend, stranger = secrets.token_bytes(32), secrets.token_bytes(32)
    reached = []

    async def server(reader, writer):
        reached.append(await reader.read(100))
        writer.write(b"hello " + reached[-1])
        await writer.drain()
        while data := await reader.read(1 << 16):
            writer.write(data)
            await writer.drain()

    async def go():
        real = await asyncio.start_server(server, "127.0.0.1", 0)
        door = mk.Door(real.sockets[0].getsockname()[1], relays=False, address="127.0.0.1:0")
        await door.let(set())
        assert door.end is None  # nobody invited: no way in at all
        await door.let({_public(friend)})
        lane = lambda secret: mk.Lane(str(door.end.id()), None, secret, door.end.addr().direct_addresses(), relays=False, address="127.0.0.1:0")  # noqa: E731

        bad = lane(stranger)
        with pytest.raises(Exception):
            await bad.open(0)
        await bad.close()
        good = lane(friend)
        port = await good.open(0)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"Ann")
        assert await asyncio.wait_for(reader.readexactly(9), 5) == b"hello Ann"
        big = os.urandom(3 << 20)

        async def send():
            writer.write(big)
            await writer.drain()
        sending = asyncio.ensure_future(send())
        assert await asyncio.wait_for(reader.readexactly(len(big)), 20) == big
        await sending
        await door.let(set())  # taken off the list while playing
        assert await asyncio.wait_for(reader.read(10), 8) == b""
        reader2, writer2 = await asyncio.open_connection("127.0.0.1", port)
        writer2.write(b"again")
        try:
            assert await asyncio.wait_for(reader2.read(10), 8) == b""
        except ConnectionError:
            pass
        assert reached == [b"Ann"]
        await good.close(), await door.close()
        real.close()
    asyncio.run(asyncio.wait_for(go(), 60))


def test_two_world_copies_in_one_second_keep_both(tmp_path):
    f = Files(tmp_path, lambda: datetime(2026, 12, 26, 12))
    data = f.server / "world" / "level.dat"
    data.parent.mkdir(parents=True)
    data.write_text("before")
    first = f.back_up("26.4.1")
    data.write_text("after")
    second = f.back_up("26.4.1")
    assert second != first and f.copies()[0][1] == second
    assert f.restore(first) == "26.4.1" and data.read_text() == "before"


def test_world_backup_never_replaces_staging_files_or_rotates_unrelated_zips(tmp_path):
    f = Files(tmp_path, lambda: datetime(2026, 12, 26, 12))
    data = f.server / "world" / "level.dat"
    data.parent.mkdir(parents=True)
    data.write_text("world")
    f.backups.mkdir(parents=True, exist_ok=True)
    staged = f.backups / "2026-12-26 12-00-00.new"
    other = f.backups / "2000-01-01 00-00-00 notes.zip"
    for p in (staged, other):
        p.write_bytes(b"mine")
    for _ in range(KEEP + 1):
        f.back_up()
    assert staged.read_bytes() == other.read_bytes() == b"mine"


def test_a_world_is_copied_on_a_disk_without_links(tmp_path, monkeypatch):
    f = Files(tmp_path, lambda: datetime(2026, 12, 26, 12))
    data = f.server / "world" / "level.dat"
    data.parent.mkdir(parents=True)
    data.write_text("world")
    monkeypatch.setattr(mf.os, "link", lambda *a: (_ for _ in ()).throw(OSError("not supported")))
    first, second = f.back_up(), f.back_up()
    assert first != second and all(zipfile.ZipFile(p).testzip() is None for p in (first, second))
