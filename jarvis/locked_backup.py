"""One authenticated document. No archive, paths, compression, objects or file-supplied work factors.

The only fields used before authentication are a fixed format marker, salt and nonce.
The writer, computer, date, kind names and counts are all inside the seal.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import stat
from contextlib import contextmanager
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import backup_store, downloads_fs, file_io, version_fs as fs
from .backup_store import Trouble

MAGIC = b"JARVIS\x00\x01"
LIMIT = 8 * 1024**2
HEADER = len(MAGIC) + 16 + 12
BAD = "I can't unlock that backup. The password may be wrong or the file may be damaged."
WEAK = "Choose four unrelated words or a long mix of letters, numbers and symbols. Use at least 16 characters."


def strong(password: str) -> bool:
    if not 16 <= len(password.strip()) <= 256 or not password.isprintable():
        return False
    t = password.casefold()
    if len(set(t)) < 8 or re.fullmatch(r"(.+)\1+", t) or re.search(r"password|p@ssw[o0]rd|letmein|qwerty|123456|abcdef|jarvis", t):
        return False
    words = {w for w in t.split() if len(w) >= 3 and w.isalpha()}
    return len(words) >= 4 or any(c.isalpha() for c in t) and any(c.isdigit() for c in t) and any(not c.isalnum() for c in t)


def _cipher(password, salt):
    key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode("utf-8"))
    return AESGCM(key)


def encoded(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _object(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError
    return d


def _number(s):
    if len(s) > 32 or not math.isfinite(float(s)):
        raise ValueError
    return float(s)


# Marks that hide or turn text around. The joiners and direction marks that emoji, Arabic and Persian are written with may stay.
UNFIT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u202a-\u202e\u2060-\u206f\ud800-\udfff\ue000-\ue003]")


def document(data: bytes):
    # Bound allocation and nesting even for a *validly signed* hostile document.
    if len(data) > LIMIT or sum(data.count(c) for c in b",[{") > 120_000:
        raise ValueError
    raw = data.decode("utf-8")
    value = json.loads(raw, object_pairs_hook=_object, parse_float=_number, parse_constant=_number)

    def check(v, depth):
        if depth > 12 or isinstance(v, int) and abs(v) > 2**53:
            raise ValueError
        if isinstance(v, str):
            if len(v) > 65536 or UNFIT.search(v):
                raise ValueError
        elif isinstance(v, dict):
            for k, x in v.items():
                if len(k) > 512:
                    raise ValueError
                check(k, depth + 1)
                check(x, depth + 1)
        elif isinstance(v, list):
            for x in v:
                check(x, depth + 1)

    check(value, 0)
    return value


def seal(value, password: str) -> bytes:
    if not strong(password):
        raise Trouble(WEAK)
    try:
        data = encoded(value)
        document(data)  # never make a file we wouldn't be able to read
    except (ValueError, RecursionError) as e:
        raise Trouble("There's too much to fit safely in one backup, or some text I can't keep.") from e
    salt, nonce = os.urandom(16), os.urandom(12)
    header = MAGIC + salt + nonce
    return header + _cipher(password, salt).encrypt(nonce, data, header)


def unlock(blob: bytes, password: str):
    if not HEADER + 16 < len(blob) <= LIMIT + HEADER + 16 or not blob.startswith(MAGIC) or not 0 < len(password) <= 256:
        raise Trouble(BAD)
    header = blob[:HEADER]
    try:
        plain = _cipher(password, header[-28:-12]).decrypt(header[-12:], blob[HEADER:], header)
    except (InvalidTag, ValueError) as e:
        raise Trouble(BAD) from e
    try:
        return document(plain)
    except (ValueError, RecursionError) as e:
        raise Trouble("That doesn't contain a readable Jarvis backup.") from e


def read(path: Path, limit=LIMIT + HEADER + 16) -> bytes:
    fs.parents(path)
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or not st.st_ino or st.st_nlink != 1 or st.st_size > limit
            or downloads_fs.protected(path.name, st) in ("Links or junctions", "Only in the cloud")):
        raise Trouble("I need an ordinary file on this disk, small enough to open safely.")
    with open(path, "rb", opener=downloads_fs.read_fd) as f:
        if not os.path.samestat(os.fstat(f.fileno()), st):
            raise Trouble("The file changed while I was opening it.")
        data = f.read(limit + 1)
    if len(data) != st.st_size or path.lstat().st_mtime_ns != st.st_mtime_ns:
        raise Trouble("The file changed while I was reading it.")
    return data


@contextmanager
def staged(path: Path, data: bytes):
    """An exclusive, owner-only sibling, read back before it can replace anything."""
    fs.parents(path)
    part = fs.part_name(path.parent)
    key = None
    try:
        with open(part, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
            st = os.fstat(out.fileno())
            key = st.st_dev, st.st_ino
            if out.write(data) != len(data):
                raise OSError("short write")
            out.flush()
            os.fsync(out.fileno())
        if read(part) != data:
            raise Trouble("The copy didn't come out the same.")
        yield part
    finally:
        if key:
            fs.remove_part(part, key)


def write(path: Path, blob: bytes):
    fs.parents(path)
    if shutil.disk_usage(path.parent).free < len(blob) + backup_store.SPARE:
        raise backup_store.Full("There isn't enough room on that disk.")
    with staged(path, blob) as part:
        if os.path.lexists(path):
            raise Trouble("There is already something there.")
        file_io.claim(part, path)
    return hashlib.sha256(blob).hexdigest()
