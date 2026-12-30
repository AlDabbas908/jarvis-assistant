"""Scan it: what is asked for, the pictures from the page, the job in the workshop's queue, and the sums that make a shape of them, on a ball that
is drawn here. No film, no phone and no download is real (jarvis/scan.py, scan_shape.py, scan_kept.py)."""
import base64
import io
import json
import os
import time
from types import SimpleNamespace

import numpy as np
import pytest
import test_phone as tp
import test_workshop as tw
from PIL import Image

from jarvis import scan, scan_kept, scan_shape, u2net
from jarvis.scan import Scanner, verdict, wanted
from jarvis.solid_shapes import CantBuild
from jarvis.workshop import Workshop, change_prompt
from jarvis.workshop_solid import build, check, drawing, tidy

GOOD = {"measured": 0.93, "gap": 25, "low": 12, "pictures": 48, "size": [0.5, 1.0, 0.25]}


def jpeg(size=(640, 480), kind="JPEG"):
    out = io.BytesIO()
    Image.new("RGB", size, (90, 60, 30)).save(out, kind)
    return base64.b64encode(out.getvalue()).decode()


def block(to):
    """A shape as scan_shape.py writes it: 1 high, half as wide, a quarter as deep, red at the top."""
    p = np.array([[x, y, z] for x in (-0.25, 0.25) for y in (0, 1) for z in (-0.125, 0.125)], np.float32)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.uint32)
    np.savez_compressed(to, points=p, faces=f, colours=np.where(p[:, 1:2] > 0, [[200, 10, 20]], [[10, 20, 200]]).astype(np.uint8))


@pytest.fixture
def it(tmp_path, monkeypatch):
    """A workshop with a scanner that has all it needs, and whose shape is always the block."""
    monkeypatch.setattr(scan, "_kit_key", lambda: ("312", "win"))
    monkeypatch.setattr(u2net, "SIZE", 4)
    monkeypatch.setattr(scan_kept, "folder", None)
    w = tw.make(tmp_path, ask=None)
    s = w.scanner = Scanner(w, tmp_path / "scans", tmp_path / "voices")
    s.kit().mkdir(parents=True)
    s.model.write_bytes(b"here")

    def run(job, work, at):
        at(scan.AT["shape"], 0.5)
        s.seen = sorted(p.name for p in (work / "pictures").iterdir())
        block(work / "shape.npz")
        return dict(GOOD)
    s._run = run
    return w


def film(w, n=20, **more):
    return w.scanner.begin({"name": "mug", "pictures": [jpeg()] * n, **more})


# ---------- what is said ----------
@pytest.mark.parametrize("said, what", [
    ("Scan this", ""), ("Can you scan something for me?", ""), ("Scan my mug", "mug"), ("3D scan this vase, please", "vase"), ("Turn this into a hologram", ""), ("Make a hologram of my trophy", "trophy"),
    ("I want to scan my toy car in 3D", "toy car"), ("Do a 3D scan", ""), ("Scan this and make it a hologram", ""), ("Scan my toy dog", "toy dog"),
])
def test_a_thing_to_scan(said, what):
    assert wanted(said) == ("scan", what)


@pytest.mark.parametrize("said", ["Scan my essay", "Scan this document", "Scan my computer for viruses", "Scan the QR code", "Scan my inbox", "Show me a hologram of a bicycle", "Make a hologram of a jet engine",
                                  "Turn my sketch into a hologram", "Turn this photo into a hologram", "Turn yourself into a hologram", "Scan again", "Turn it into a hologram", "Scan the news"])
def test_what_is_about_something_else(said):
    assert wanted(said) is None


@pytest.mark.parametrize("said", ["Scan my dog", "Scan me", "Scan my face", "Scan my room", "Scan my car"])
def test_what_moves_or_is_too_big_is_refused_kindly(it, said):
    assert wanted(said)[0] == "no" and "I can only scan" in it.scanner.handle(said)


def test_at_the_computer_he_sends_them_to_the_phone_and_there_he_opens_the_steps(it):
    s, sent = it.scanner, []
    assert "Open my page on it" in s.handle("Scan my mug")
    s.connected = lambda: False
    assert "connect my phone" in s.handle("Scan my mug")
    s.tell = sent.append
    assert "from all sides" in s.handle("Scan my mug") and sent == [{"scan": "open", "name": "Mug"}]
    assert "won't scan" in s.handle("Scan my pistol") and len(sent) == 1


def test_a_computer_it_does_not_work_on_says_so(it, monkeypatch):
    monkeypatch.setattr(scan, "_kit_key", lambda: None)
    monkeypatch.setattr(scan.sys, "platform", "darwin")
    assert "macOS 14" in it.scanner.handle("Scan my mug") and "macOS 14" in it.scanner.state()["why"] and not film(it)["ok"]


@pytest.mark.parametrize("system, chip, mac, there", [("darwin", "arm64", "14.2", True), ("darwin", "arm64", "13.6", False), ("darwin", "x86_64", "15.0", False), ("win32", "AMD64", "", True), ("win32", "ARM64", "", False)])
def test_which_computers_it_works_on(monkeypatch, system, chip, mac, there):
    monkeypatch.setattr(scan.sys, "platform", system)
    monkeypatch.setattr(scan.sys, "version_info", (3, 12, 1))
    monkeypatch.setattr(scan.platform, "machine", lambda: chip)
    monkeypatch.setattr(scan.platform, "mac_ver", lambda: (mac, ("", "", ""), ""))
    monkeypatch.setattr(scan.sysconfig, "get_config_var", lambda name: 0)
    assert bool(scan._kit_key()) is there


# ---------- the pictures ----------
def test_what_is_sent_has_to_be_one_film(it):
    s = it.scanner
    assert "too short" in s.begin({"pictures": [jpeg()] * 5})["why"] and "too short" in s.begin({})["why"]
    for odd in (jpeg((640, 482)), jpeg(kind="PNG"), "not a picture", 7, None):
        assert "couldn't read" in s.begin({"pictures": [jpeg()] * 19 + [odd]})["why"]
    assert "couldn't read" in s.begin({"pictures": [jpeg((200, 200))] * 20})["why"]
    assert "won't" in film(it, name="AR-15")["why"]
    assert not it.jobs and not [p for p in s.folder.glob("*") if p.name != "shapes"]


def test_nothing_is_fetched_without_a_yes(it):
    it.scanner.model.unlink()
    it.scanner.kit().rmdir()
    assert it.scanner.state()["mb"] == 24
    assert "download" in film(it)["why"] and "download" in film(it, download="yes")["why"] and not it.jobs
    assert film(it, download=True)["ok"]


def test_a_download_that_is_not_what_was_asked_for_is_thrown_away(it, monkeypatch):
    s = it.scanner
    s.kit().rmdir()
    monkeypatch.setattr(scan, "AGAIN", (0,))
    asked = []

    class Got(io.BytesIO):
        pass
    monkeypatch.setattr(scan.urllib.request, "urlopen", lambda url, timeout: asked.append(url) or Got(b"something else"))
    assert film(it, download=True)["ok"]
    tw.run(it)
    assert asked == [scan.FROM + scan.KIT["312", "win"][2]] * 2 and it.jobs[-1]["why"] == "download" and not list(s.kits.iterdir())
    assert "couldn't fetch" in it._tell(it.jobs[-1]) and not it.designs


# ---------- from a film to a design ----------
def test_a_scan_is_a_design_like_any_other(it):
    done = []
    it.did = lambda what, how: done.append(what)
    assert film(it, tall="9.5")["ok"] and it.stage.card["state"] == "making" and "hologram" in it.stage.card["state_line"]
    assert it.scanner.handle("How's the scan going?").startswith("Your scan is next")
    tw.run(it)
    job = it.jobs[-1]
    assert job["state"] == "done" and len(it.scanner.seen) == 20 and done == ["scanned your mug"]
    key = it.showing()
    assert key and it.solid(it._now(it.designs[key])).size == (47.5, 95.0, 23.8)
    assert not (it.scanner.folder / job["id"]).exists()  # its pictures are gone
    assert "came out well" in it._tell(job) and "how tall" not in it._tell(job)
    assert tw.say(it, "Make it 12 cm tall") == "It's 12 centimetres high now."
    assert tw.say(it, "Make it 3 cm wide").startswith("It's 3 centimetres wide, 6 centimetres high")
    assert "2 centimetres deep" not in tw.say(it, "1 cm deeper") and it.solid(it._now(it.designs[key])).size[2] == pytest.approx(25, abs=0.2)
    assert "scan" in tw.say(it, "Will it print?") and tw.say(it, "Save it for the printer").startswith("Saved")
    assert tw.say(it, "Go back to how it was").startswith("It's as it was")
    assert it.scanner.handle("Show me my scans").startswith("Here it is")


def test_it_says_that_the_size_is_a_guess(it):
    film(it)
    tw.run(it)
    assert max(it.solid(it._now(it.designs[it.showing()])).size) == 100 and "Tell me how tall" in it._tell(it.jobs[-1])


def test_how_well_it_went_is_said_plainly():
    assert "came out well" in verdict(GOOD)[0] and not verdict(GOOD)[1]
    assert "fair" in verdict({**GOOD, "measured": 0.7})[0]
    how, said = verdict({**GOOD, "measured": 0.4, "gap": 120, "low": 41})
    assert "rough" in how and "One side wasn't filmed" in said and "from above only" in said
    assert "shiny" in verdict({**GOOD, "measured": 0.4})[1]


@pytest.mark.parametrize("why, said", [("lost", "pattern"), ("nothing", "middle of the picture"), ("oneside", "all the way round"), (None, "I don't know why it stopped. I'll wait. Try filming it in better light")])
def test_a_film_that_gives_no_shape(it, why, said):
    it.scanner._run = lambda job, work, at: {"error": why} if why else None
    film(it)
    tw.run(it)
    assert it.jobs[-1]["state"] == "failed" and said in it._tell(it.jobs[-1]) and not it.designs
    assert said in it.scanner.state()["jobs"][-1]["said"]  # and on the page


def test_calling_it_off_leaves_nothing(it):
    film(it)
    assert "stopped" in it.scanner.handle("Stop the scan")
    assert not it.jobs and not [p for p in it.scanner.folder.iterdir() if p.name != "shapes"]

    def run(job, work, at):
        it.cancel(job)
        block(work / "shape.npz")
        return dict(GOOD)
    it.scanner._run = run
    film(it)
    tw.run(it)
    assert not it.jobs and not it.designs and not (it.scanner.folder / "shapes").exists()


def test_after_a_restart_it_goes_on(it):
    it._put_down([{"state": "x", "asked": "2026-12-26T10:00:00"}])
    film(it)
    it.jobs[-1]["state"] = "running"
    it.jobs[-1]["tries"] = 1
    went = []
    it._go = lambda: went.append(1)
    it.resume()
    assert went and it.jobs[-1]["state"] == "waiting" and (it.scanner.folder / it.jobs[-1]["id"] / "pictures").is_dir()


def test_its_file_goes_when_no_design_has_it(it):
    film(it)
    tw.run(it)
    key, file = it.showing(), next(scan_kept.folder.glob("*.npz"))
    it.forget(key, for_good=False)
    os.utime(file, (time.time() - 9000,) * 2)
    it._keep()
    assert file.exists()  # still there for "undo that"
    it.forget(key)
    assert not file.exists()


def test_scans_are_kept_while_his_designs_cannot_be_read(tmp_path, monkeypatch):
    monkeypatch.setattr(scan_kept, "folder", tmp_path / "shapes")
    scan_kept.folder.mkdir()
    file = scan_kept.folder / "scan_0123456789ab.npz"
    (tmp_path / "designs.json").write_text("{spoilt")
    for kept in (True, False):
        file.write_bytes(b"x")
        os.utime(file, (time.time() - 9000,) * 2)
        w = Workshop(None, path=tmp_path / "designs.json")
        w._keep()
        assert file.exists() is kept


def test_a_picture_that_says_it_is_enormous_is_refused(it, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    assert not film(it)["ok"] and not it.jobs and not [p for p in it.scanner.folder.iterdir() if p.name != "shapes"]


def test_a_scan_that_is_gone_is_no_crash(it):
    film(it)
    tw.run(it)
    key = it.showing()
    next(scan_kept.folder.glob("*.npz")).write_bytes(b"spoilt")
    it._built.clear()
    it._drawn.clear()
    assert it.drawn(key) == b"" and "didn't come out right" in it.open(key)


def test_a_model_may_add_to_it_and_no_check_for_thin_walls_stands_in_the_way(it):
    film(it, tall="9")
    tw.run(it)
    design = it._now(it.designs[it.showing()])["design"]
    assert "scanned with a phone" in change_prompt("add a handle", design, (45, 90, 22)) and "scanned with" not in change_prompt("add a handle", tw.READY[0]["design"], (1, 1, 1))
    more = tidy({**design, "parts": [*design["parts"], {"name": "Handle", "piece": "", "tone": "cool", "shapes": ["tube 5: 15 30 0, 40 45 0, 15 60 0"]}]})
    built = build(more)
    assert len(built.pieces) == 1 and not check(built)
    drawn = drawing(built)["pieces"][0]
    paint = np.frombuffer(base64.b64decode(drawn["paint"]), np.uint8).reshape(-1, 4)
    assert len(paint) == len(base64.b64decode(drawn["points"])) // 12 and {0, 255} == set(paint[:, 3])
    assert (paint[paint[:, 3] == 255][:, 0] > 150).any() and "paint" not in drawing(build(tw.READY[0]["design"]))["pieces"][0]
    with pytest.raises(CantBuild):
        build({**design, "parts": [{**design["parts"][0], "shapes": ["scan scan_ffffffffffff at 0 0 0 high 10"]}]})


# ---------- the page ----------
def test_the_way_from_the_page_and_back(it, tmp_path):
    p = tp.line(tmp_path)
    p.stage, p.scan = tp.Card(), it.scanner
    try:
        key = tp.connected(p)
        assert tp.ask(p, "GET", "/api/scan")[0] == 401 and tp.ask(p, "POST", "/api/scan", {"pictures": []})[0] == 401
        assert p.picture()["scans"] is True and json.loads(tp.ask(p, "GET", "/api/scan", **key)[1]) == {"why": "", "mb": 0, "jobs": []}
        big = {"name": "Mug", "pictures": [jpeg((1280, 960))] * 48, "pad": "x" * 3_000_000}  # more than any recording may be
        status, body, _ = tp.ask(p, "POST", "/api/scan", big, **key)
        assert status == 200 and json.loads(body)["ok"]
        tw.run(it)
        job = json.loads(tp.ask(p, "GET", "/api/scan", **key)[1])["jobs"][0]
        assert job["state"] == "done" and "came out well" in job["said"]
        assert json.loads(tp.ask(p, "GET", f"/api/scan?n={job['design']}", **key)[1])["pieces"][0]["paint"]
        assert tp.ask(p, "GET", "/api/scan?n=nothing", **key)[0] == 404
        p.scan = None
        assert tp.ask(p, "GET", "/api/scan", **key)[0] == 404 and tp.ask(p, "POST", "/api/scan", {}, **key)[0] == 404
    finally:
        p.close()


# ---------- the sums ----------
def test_a_field_comes_out_closed():
    import manifold3d as m
    x, y, z = np.mgrid[:22, :22, :22] - 10.5
    v, f = scan_shape.surface((8 - np.sqrt(x * x + y * y + z * z)).astype(np.float32))
    ball = m.Manifold(m.Mesh(vert_properties=v.astype(np.float32), tri_verts=f.astype(np.uint32)))
    assert ball.status() == m.Error.NoError and ball.volume() == pytest.approx(4 / 3 * np.pi * 512, rel=0.03) and ball.genus() == 0


def ball_film(folder, half=False):
    """Pictures of a ball with a coarse pattern on a table, from 28 places round it whose place is known, and what the thing is in each."""
    grain = np.random.default_rng(5).random((24, 24, 24)).astype(np.float32)
    from scipy.ndimage import map_coordinates
    folder.mkdir()
    views, wide, high, f = [], 240, 180, 260.0
    for i in range(28):
        a, up = (np.pi if half else 2 * np.pi) * i / 28, 0.35 if i % 2 else 0.9
        eye = 4.2 * np.array([np.cos(a) * np.cos(up), np.sin(up), np.sin(a) * np.cos(up)]) + [0, 1, 0]
        ahead = (np.array([0, 1.0, 0]) - eye) / 4.2
        right = np.cross(ahead, [0, 1.0, 0])
        right /= np.linalg.norm(right)
        turn = np.stack([right, np.cross(ahead, right), ahead])
        v = scan_shape.View(f"{i:03d}.jpg", turn, -turn @ eye, f, 0.0, (wide, high))
        u, w = np.meshgrid((np.arange(wide) + 0.5) / wide, (np.arange(high) + 0.5) / high)
        way = v.rays(u, w)
        way /= np.linalg.norm(way, axis=-1, keepdims=True)
        to = eye - [0, 1, 0]
        b = way @ to
        root = b * b - (to @ to - 1)
        on = root > 0
        far = np.where(on, -b - np.sqrt(np.maximum(root, 0)), -eye[1] / np.minimum(way[..., 1], -1e-3))
        p = eye + way * far[..., None]
        shade = map_coordinates(grain, [(p[..., k] * 5) % 23 for k in range(3)], order=1)
        rgb = np.stack([shade, shade * np.where(on, 0.4, 1), shade * np.where(on, 0.2, 1)], -1)
        Image.fromarray((rgb * 255).clip(0, 255).astype(np.uint8)).save(folder / v.name, quality=95)
        v.mask = on.astype(np.float32)
        views.append(v)
    rng = np.random.default_rng(2)
    floor = np.stack([rng.uniform(-3, 3, 900), rng.normal(0, 0.002, 900), rng.uniform(-3, 3, 900)], 1)
    return views, floor[np.hypot(floor[:, 0], floor[:, 2]) > 0.6]


def test_a_ball_on_a_table_comes_out_as_a_ball(tmp_path, monkeypatch):
    views, points = ball_film(tmp_path / "pictures")
    monkeypatch.setattr(scan_shape, "GRID", 64)
    monkeypatch.setattr(scan_shape, "WORK", 240)
    monkeypatch.setattr(scan_shape, "places", lambda *a: (views, points))
    monkeypatch.setattr(scan_shape, "outlines", lambda *a: None)
    got = scan_shape.scan(tmp_path / "pictures", tmp_path, tmp_path / "no model")
    assert got["gap"] < 30 and got["low"] in range(15, 26) and got["size"] == pytest.approx([1, 1, 1], abs=0.08) and got["measured"] > 0.4
    with np.load(tmp_path / "shape.npz") as d:
        p, colours = d["points"], d["colours"].astype(int)
    off = np.linalg.norm(p - [0, 0.5, 0], axis=1)[p[:, 1] > 0.25]
    assert abs(np.median(off) - 0.5) < 0.02 and np.quantile(np.abs(off - 0.5), 0.9) < 0.04
    assert np.mean(colours[:, 0] > colours[:, 2]) > 0.9  # it is redder than the table


def test_a_film_of_one_side_is_refused(tmp_path, monkeypatch):
    views, points = ball_film(tmp_path / "pictures", half=True)
    views = views[:20]
    monkeypatch.setattr(scan_shape, "places", lambda *a: (views, points))
    monkeypatch.setattr(scan_shape, "outlines", lambda *a: None)
    with pytest.raises(scan_shape.CantScan, match="oneside"):
        scan_shape.scan(tmp_path / "pictures", tmp_path, tmp_path / "no model")


def test_the_side_filmed_first_is_the_front():
    p = np.array([[x, 0, z] for x in (-2, 2) for z in (-1, 1)], float)
    turn = np.array([[np.cos(0.6), 0, np.sin(0.6)], [0, 1, 0], [-np.sin(0.6), 0, np.cos(0.6)]])
    out = scan_shape._faced(p @ turn.T, (np.array([0.2, 0, 3]) @ turn.T)[[0, 2]])
    assert np.ptp(out, axis=0) == pytest.approx([4, 0, 2], abs=0.05)


def test_switched_off_it_is_not_there(tmp_path):
    cfg = SimpleNamespace(raw={"scan": {"enabled": False}}, path=lambda p: tmp_path / p, codex={}, voice={})
    assert scan.make_scan(cfg, object()) is None and scan.make_scan(SimpleNamespace(**{**vars(cfg), "raw": {}}), None) is None
    w = Workshop(None)
    assert scan.make_scan(SimpleNamespace(**{**vars(cfg), "raw": {}}), w) is w.scanner


def test_what_is_about_words_or_his_own_models_is_left_alone():
    for said in ("scan this article", "scan my slides", "scan the whiteboard", "scan my answer", "scan this and tell me what it says", "scan the leaflet and summarise it", "scan this to my email",
                 "make me a 3d hologram of the eiffel tower", "turn the eiffel tower into a hologram"):
        assert scan.wanted(said) is None, said
    for said, what in (("scan this and make it a hologram", ""), ("make a 3d scan of the vase", "vase"), ("scan this board game", "board game"), ("make a hologram of my shoe", "shoe")):
        assert scan.wanted(said) == ("scan", what), said
