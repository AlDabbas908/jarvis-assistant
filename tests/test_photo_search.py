"""Private visual searches with synthetic pictures and no live accounts or desktop."""
from datetime import date
import sqlite3

import numpy as np
from PIL import Image
import pytest

from jarvis import photo_finder as finder, photo_index as index, photo_model as model
from test_photo_finder import Encoder, desk, offline, photo


def test_ownership(tmp_path, monkeypatch):
    import together

    brain, _ = together.everything(tmp_path, monkeypatch)
    together.photo_requests(brain)
    for words in ("more", "not those", "only from May", "my latest screenshot", "send my pictures of the beach"):
        assert brain.photo_finder.handle(words) is None


def test_prompts():
    calls = []
    net = model.Model.__new__(model.Model)
    net.vector = lambda text: calls.append(text) or np.eye(3)[len(calls)-1]
    got = net.query(finder.scene(finder.request("Can you find my pictures of the science project please?")[0]))
    assert calls == ["a photo of the science project", "a school science fair project", "a science experiment"]
    assert np.allclose(got, np.ones(3)/np.sqrt(3))
    assert finder.request("The one with the red car") == ("the red car", None)
    assert finder.request("Find the beach in my photos") == ("the beach", None)
    assert finder.request("my photos from May 2024") == ("", (date(2024, 5, 1), date(2024, 6, 1)))


def test_where_and_when(tmp_path):
    root, net = tmp_path / "Pictures", Encoder()
    for n, day in enumerate(("2025:05:07", "2024:05:07", "2025:07:08", "2025:05:07")):
        path = photo(root / f"test{n}.jpg", 255, day)
        with Image.open(path) as pic:
            exif = pic.getexif()
            if n < 3:
                exif[34853] = {1: "N", 2: (29, 32, 0), 3: "E", 4: (35, 0, 0)}
            pic.save(path, exif=exif)
    db = sqlite3.connect(":memory:")
    def run(text):
        return index.search(db, root, *finder.request(text, date(2025, 10, 1)), net, lambda: None)
    assert len(run("My pictures in Aqaba from May")) == 2
    assert len(run("My pictures from May 2025 in Aqaba")) == 1
    assert len(run("Photos from last summer")) == 1
    assert not run("My photos of boats in London")
    assert net.images == 4 and net.texts == ["a photo of boats"]
    assert all("Ignore" not in line for line in db.iterdump())
    db.close()


def test_old_index_still_works_and_location_is_lazy(tmp_path):
    from PIL.PngImagePlugin import PngInfo

    root = tmp_path / "Pictures"
    path = photo(root / "image.png")
    tags = PngInfo()
    tags.add_text("City", "Aqaba")
    with Image.open(path) as image:
        image.save(path, pnginfo=tags)
    key = index.hashlib.sha256(index.os.fsencode(path) + repr(index.fs.stamp(path)).encode()).hexdigest()
    db, net = sqlite3.connect(":memory:"), Encoder()
    db.execute("CREATE TABLE photos (id TEXT PRIMARY KEY, day TEXT, vector BLOB)")
    db.execute("INSERT INTO photos VALUES (?,?,?)", (key, "2025-07-03", np.ones(512, dtype="<f4").tobytes()))
    assert index.search(db, root, "sea", None, net, lambda: None)
    assert index.search(db, root, *finder.request("my photos in Aqaba"), net, lambda: None)
    assert net.images == 0
    assert all("aqaba" not in line.casefold() for line in db.iterdump())
    db.close()


def test_pages_and_confidence(tmp_path):
    root, net = tmp_path / "Pictures", Encoder()
    for n in range(12):
        photo(root / f"pic{n}.png", 83 + n // 2)
    photo(root / "unlikely.png", 75)
    db = sqlite3.connect(":memory:")
    first = index.search(db, root, "turtle", None, net, lambda: None)
    assert first.unsure and len(first) == 9 and first.before
    second = index.search(db, root, "turtle", index.Filters(before=first.before), net, lambda: None)
    assert second.unsure and len(second) == 3 and not second.before
    assert net.images == 13
    db.close()
    rank = index.Ranking(net, "turtle", index.Filters())
    for n in range(320):
        rank.observe(.33 + .01 * (n % 2))
    assert rank.cutoff() > .34
    rank.observe(.41)
    assert .34 < rank.cutoff() <= .41


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_only_follow_up_on_private_card(tmp_path, monkeypatch, only):
    b = desk(tmp_path, only)
    f = b.photo_finder
    f.query = ("the red car", None)
    page = index.Page([(b"private", (300, 260))] * 2)
    page.before, page.unsure = (.34, "key"), True
    assert f.show(0, "", page) == "These two might be it."
    assert b.stage.card["private"]
    f.folder.mkdir()
    (f.folder / "approved").write_text(model.REVISION)
    calls = []
    monkeypatch.setattr(f, "start", lambda q: calls.append(q) or "Looking.")
    for words in ("more", "not those", "only from May"):
        assert b.instant(words).text == "Looking."
    assert calls == [("the red car", index.Filters(before=page.before))] * 2 + [("the red car", index.Filters(month=5))]
    b.away_speaker = object()
    assert f.handle("more") == finder.HERE and len(calls) == 3
    b.away_speaker = None
    b.pictures.handle("close the pictures")
    assert f.handle("more") is None


def test_screenshots_separate_consent_and_cache(tmp_path, monkeypatch):
    b = desk(tmp_path)
    f = b.photo_finder
    f.folder.mkdir()
    (f.folder / "approved").write_text(model.REVISION)
    words = "screenshots of the red car"
    assert b.instant(words).text == finder.ASK_SHOTS
    assert b.actions.pending.themselves
    b.instant("no")
    assert not (f.folder / "screens-approved").exists()
    root, net = tmp_path / "Pictures", Encoder()
    photo(root / "ordinary.png")
    photo(root / "Captured" / "renamed.png")
    photo(root / "Screen Shot 1.png")
    db = sqlite3.connect(":memory:")
    assert len(index.search(db, root, *finder.request(words), net, lambda: None)) == 2
    assert len(index.search(db, root, "car", None, net, lambda: None)) == 1
    assert db.execute("SELECT COUNT(*) FROM screens").fetchone()[0] == 2
    db.close()


def test_a_photo_search_cannot_be_recovered_by_asking_what_was_heard(tmp_path):
    from test_what_heard import heard

    brain = desk(tmp_path)
    query = "Find my pictures of the science project"
    _, entry = heard(brain, query)
    assert entry["local"] == "photo_finder"
    assert brain.actions.awaiting() and brain.actions.pending.themselves
    said, again = heard(brain, "What did you hear?")
    assert "science project" not in str((brain.what_heard.last, brain.what_heard.card, brain.history, said, entry, again))
    # A later yes must not be taken for permission to download or index anything.
    assert not brain.actions.awaiting() and not brain.photo_finder.folder.exists()
