import errno
import io
import zipfile

import pytest

from jarvis import locked_backup as lock

PASS = "Shell lilac circuit comet"
DATA = {"facts": ["I love the hills"]}


@pytest.mark.parametrize("weak", ["", "1234567890123456", "aaaaaaaaaaaaaaaa", "Password123456789!", "jarvis is my password", "a passphrase", "qwertyuiop!234567", "abcdefg" * 4])
def test_weak(weak):
    with pytest.raises(lock.Trouble):
        lock.seal(DATA, weak)


def test_authenticate_before_parsing(monkeypatch):
    blob = lock.seal(DATA, PASS)
    assert blob != lock.seal(DATA, PASS) and b"hills" not in blob
    assert lock.unlock(blob, PASS) == DATA
    monkeypatch.setattr(lock, "document", lambda data: pytest.fail("saw unauthenticated bytes"))
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("../../settings.yaml", b"x" * (lock.LIMIT * 2))
    for bad in (bomb.getvalue(), blob[:len(blob)//2], blob[:-1], blob + b"!", blob[:-1] + bytes([blob[-1] ^ 1])):
        with pytest.raises(lock.Trouble):
            lock.unlock(bad, PASS)
    with pytest.raises(lock.Trouble):
        lock.unlock(blob, "A completely different password")


@pytest.mark.parametrize("bad", [b'{"x":1,"x":2}', b'{"a":1e400}', b'[NaN]', b'[' * 30 + b']' * 30, b'"' + b'x' * 65537 + b'"'])
def test_document_limits(bad):
    with pytest.raises(ValueError):
        lock.document(bad)


def test_disk_fills_up(tmp_path, monkeypatch):
    path = tmp_path / "backup"
    def full(fd):
        raise OSError(errno.ENOSPC, "disk full")
    monkeypatch.setattr(lock.os, "fsync", full)
    with pytest.raises(OSError):
        lock.write(path, b"whole")
    assert not list(tmp_path.iterdir())


def test_no_links(tmp_path):
    p = tmp_path / "file"
    lock.write(p, b"test")
    link = tmp_path / "link"
    link.symlink_to(p)
    with pytest.raises(lock.Trouble):
        lock.read(link)
    with pytest.raises(lock.Trouble):
        lock.write(link, b"new")
    assert p.read_bytes() == b"test"
    directory = tmp_path / "dir"
    directory.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(lock.fs.Unsafe):
        lock.write(directory / "outside", b"new")
