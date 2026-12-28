"""Only replace study state that was read successfully and hasn't since changed."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path


def unchanged(path: Path, original: bytes | None):
    try:
        previous = path.read_bytes()
    except FileNotFoundError:
        previous = None
    if previous != original or path.is_symlink():
        raise OSError("Study file changed or could not be loaded")


def save(path: Path, original: bytes | None, value) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as out:
        out.write(data)
        out.close()
        unchanged(path, original)
        Path(out.name).replace(path)
    return data
