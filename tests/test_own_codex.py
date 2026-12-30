"""Which Codex the jobs on ChatGPT use, and getting one that will do (codex_worker.py, own_codex.py). Nothing is fetched here."""
import base64
import hashlib
import io
import os
import sys
import tarfile
import time
from types import SimpleNamespace

import pytest

from jarvis import codex_worker, own_codex
from jarvis.codex_worker import TOO_OLD, ChatGPTWorker
from jarvis.own_codex import REGISTRY, NotFetched, OwnCodex

EXE = "codex.exe" if sys.platform == "win32" else "codex"


def package(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(text), 0o755
            t.addfile(info, io.BytesIO(text))
    return out.getvalue()


GOOD = {f"package/vendor/some-triple/bin/{EXE}": b"program", "package/vendor/some-triple/codex-path/rg": b"rg", "package/vendor/some-triple/codex-resources/voice/x": b"no", "package/package.json": b"{}"}


class Registry:
    def __init__(self, version="0.180.0", files=GOOD, sums=None, address=None):
        self.version, self.data, self.asked, self.fetched = version, package(files), [], 0
        self.sums = sums or base64.b64encode(hashlib.sha512(self.data).digest()).decode()
        self.address = address or f"{REGISTRY}-/codex-{version}.tgz"

    def read(self, address):
        self.asked.append(address)
        return {"version": self.version, "dist": {"tarball": self.address, "integrity": f"sha512-{self.sums}"}}

    def open(self, address, timeout=0):
        self.fetched += 1
        return io.BytesIO(self.data)


def own(tmp_path, r):
    return OwnCodex(tmp_path / "codex", r.read, r.open)


def test_it_is_fetched_once_and_a_newer_one_takes_its_place(tmp_path):
    r = Registry()
    o = own(tmp_path, r)
    assert o.there() == ""
    got = o.fetch()
    assert got == o.there() == str(tmp_path / "codex" / "0.180.0" / "bin" / EXE) and open(got).read() == "program"
    assert sorted(p.name for p in (tmp_path / "codex" / "0.180.0").iterdir()) == ["bin", "codex-path"] and [p.name for p in (tmp_path / "codex").iterdir()] == ["0.180.0"]
    assert o.fetch() == got and r.fetched == 1 and own_codex.kind_of_computer() in r.asked[1]
    newer = own(tmp_path, Registry("0.181.0"))
    assert "0.181.0" in newer.fetch() and [p.name for p in (tmp_path / "codex").iterdir()] == ["0.181.0"]


@pytest.mark.parametrize("r, why", [(Registry(sums="AAAA"), "threw it away"), (Registry(address="https://evil.example/codex.tgz"), "wasn't it"), (Registry(files={"package/x": b"1"}), "FileNotFoundError"),
                                    (Registry(files={**GOOD, "package/vendor/../../../../../out": b"1"}), ""), (Registry(version="../x"), "newest")])
def test_nothing_is_kept_of_what_is_not_right(tmp_path, r, why):
    with pytest.raises(NotFetched, match=why):
        own(tmp_path, r).fetch()
    assert not own(tmp_path, r).there() and not list(tmp_path.rglob("out")) and not [p for p in tmp_path.rglob(EXE) if p.is_file()]


def test_without_room_or_a_connection(tmp_path, monkeypatch):
    r = Registry()
    monkeypatch.setattr(own_codex.shutil, "disk_usage", lambda p: SimpleNamespace(free=10))
    o = own(tmp_path, r)
    for _ in range(2):  # and it isn't tried over and over
        with pytest.raises(NotFetched, match="room"):
            o.fetch()
    assert len(r.asked) == 2 and not r.fetched
    o = OwnCodex(tmp_path / "b", lambda a: (_ for _ in ()).throw(OSError("no net")))
    with pytest.raises(NotFetched, match="OSError"):
        o.fetch()
    assert o._failed is None


class Own:
    def __init__(self, there="", fetch="new"):
        self.is_there, self.new, self.fetches = there, fetch, 0

    def there(self):
        return self.is_there

    def fetch(self):
        self.fetches += 1
        if not self.new:
            raise NotFetched("No room.")
        self.is_there = self.new
        return self.new


@pytest.fixture
def tried(monkeypatch):
    """Which ones were tried. Those with "old" in their name won't do."""
    seen = []
    monkeypatch.setattr(ChatGPTWorker, "_try", lambda self, command: seen.append(command) or (TOO_OLD if "old" in command or command == "codex" else ""))
    monkeypatch.setattr(codex_worker, "others", lambda: [])
    return seen


def test_the_one_on_the_computer_is_used_when_it_will_do(tried, monkeypatch):
    o = Own()
    w = ChatGPTWorker("mine", o)
    assert not w.look() and w.using == "mine" and not o.fetches


def test_an_old_one_is_passed_over_for_the_chatgpt_apps(tried, monkeypatch):
    """Seen on 30 December 2026: 0.172 on the PATH, and 0.180 beside it in the ChatGPT app."""
    monkeypatch.setattr(codex_worker, "others", lambda: ["old installed", "the app's"])
    o = Own()
    w = ChatGPTWorker("codex", o)
    assert not w.look() and w.using == "the app's" and tried == ["codex", "old installed", "the app's"] and not o.fetches


def test_else_a_newer_one_is_got_and_used_from_then_on(tried):
    o = Own()
    w = ChatGPTWorker("codex", o)
    assert not w.look() and w.using == "new" and not w.unfit
    assert not w.look() and o.fetches == 1
    assert not ChatGPTWorker("codex", o).look() and o.fetches == 1  # he was started again


def test_he_says_why_there_is_none_and_looks_again_later(tried, monkeypatch):
    o = Own(fetch="")
    w = ChatGPTWorker("codex", o)
    assert "too old" in w.look() and "No room." in w.unfit
    n = len(tried)
    w.look()
    assert len(tried) == n
    now = time.monotonic()
    monkeypatch.setattr(codex_worker.time, "monotonic", lambda: now + codex_worker.AGAIN + 1)
    o.new = "new"
    assert w.unfit == "" and w.look() == "" and w.using == "new"


def test_where_the_apps_codex_is(tmp_path, monkeypatch):
    monkeypatch.setattr(codex_worker.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(codex_worker, "_installed_at", lambda: tmp_path / "none")
    for name, at in (("aaaa", 10), ("bbbb", 20)):
        f = tmp_path / "OpenAI" / "Codex" / "bin" / name / "codex.exe"
        f.parent.mkdir(parents=True)
        f.write_text("")
        os.utime(f, (at, at))
    (tmp_path / "OpenAI" / "Codex" / "bin" / "cccc").mkdir()  # only rg.exe is in there
    assert [p.split(os.sep)[-2] for p in codex_worker.others()] == ["bbbb", "aaaa"]


@pytest.mark.parametrize("name,content", [("other", b"other"), (EXE, b"")])
def test_incomplete_program_does_not_displace_the_previous_copy(tmp_path, name, content):
    current = own(tmp_path, Registry())
    working = current.fetch()
    newer = own(tmp_path, Registry("0.181.0", {f"package/vendor/some-triple/bin/{name}": content}))
    with pytest.raises(NotFetched):
        newer.fetch()
    assert current.there() == working
    with open(working, "rb") as program:
        assert program.read() == b"program"


def test_local_discovery_ignores_a_link_in_place_of_the_installed_program(tmp_path):
    current = own(tmp_path, Registry())
    working = current.fetch()
    directory = current.folder / "0.181.0" / "bin"
    directory.mkdir(parents=True)
    (directory / EXE).symlink_to(working)
    assert current.there() == working
