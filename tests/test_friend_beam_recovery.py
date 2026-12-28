"""File transfer recovery without opening a connection."""
import io
from types import SimpleNamespace

import pytest

from jarvis import friend_beam
from jarvis.friend_beam import FriendBeam, LineLost


def test_a_part_that_shrinks_while_resuming_does_not_spin(tmp_path, monkeypatch):
    beam = object.__new__(FriendBeam)
    item = {"size": 4}
    transfer = {"id": "a" * 16, "into": str(tmp_path), "files": [item]}
    beam._part(transfer, 0).write_bytes(b"abcd")

    class Shorter(io.BytesIO):
        def read(self, n):
            assert not getattr(self, "eof", False), "read again after end of file"
            data = super().read(n)
            self.eof = not data
            return data

    # The file has shrunk since the length check, just as it opens.
    monkeypatch.setattr(friend_beam, "open", lambda *a: Shorter(b"ab"), raising=False)
    line = SimpleNamespace(hear=lambda timeout: {"file": 0, "from": 4})
    with pytest.raises(LineLost):
        beam._one_in(transfer, line, 0, item)


def test_a_damaged_transfer_does_not_reopen_a_line(tmp_path):
    import json

    path = tmp_path / "beams.json"
    beam = {"at": "2026-12-01", "id": "a" * 16, "mine": "false", "who": "ben", "state": "taking", "told": 0,
            "files": [{"name": "notes.txt", "size": 2, "path": "notes.txt"}]}
    path.write_text(json.dumps({"beams": [beam]}))
    talk = SimpleNamespace(friends=SimpleNamespace(on=lambda *a: None), more=[], forgotten=[])
    lines = SimpleNamespace(agree=lambda *a: pytest.fail("reopened an invalid transfer"))
    assert not FriendBeam(talk, lines, path).beams


@pytest.mark.parametrize("damage", [None, {"state": "came", "told": 1, "last": "tomorrow"}, {"paths": []}, {"into": None}])
def test_one_bad_arrival_does_not_block_the_next_notice(tmp_path, damage):
    import json
    from datetime import datetime

    path = tmp_path / "beams.json"
    file = str(tmp_path / "notes.txt")
    good = {"at": "2026-12-01", "id": "b" * 16, "mine": False, "who": "ben", "state": "here", "told": 0,
            "into": str(tmp_path), "paths": [file], "files": [{"name": "notes.txt", "size": 2, "path": file}]}
    broken = dict(good, id="a" * 16, **damage) if damage else None
    path.write_text(json.dumps({"beams": [broken, good]}))
    talk = SimpleNamespace(friends=SimpleNamespace(on=lambda *a: None, get=lambda who: {"name": "Ben"}), more=[], forgotten=[], now=datetime.now, user="sir")
    beam = FriendBeam(talk, None, path)
    _, _, heard = beam.due()
    heard()
    assert beam.beams[-1]["told"] == 1
