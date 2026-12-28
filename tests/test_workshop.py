"""The workshop: what is asked for, sizes changed in words, versions, what a model gives, and that what is saved is a closed solid a printer can
make (jarvis/workshop.py, workshop_shapes.py, workshop_solid.py, workshop_library.py)."""
import base64
import copy
import json
import re
import shutil
import struct
import subprocess
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

import numpy as np
import pytest

from jarvis import workshop_solid
from jarvis.hud import Hud
from jarvis.hud.stage import Stage
from jarvis.solid_shapes import CantBuild
from jarvis.workshop import SCHEMA, Workshop, change_prompt, new_prompt, understand
from jarvis.workshop_library import READY
from jarvis.workshop_shapes import read_shape
from jarvis.workshop_solid import NoKernel, build, check, drawing, tidy, write_3mf, write_stl

STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"


def _size(name, value, side="", unit="mm"):
    return {"name": name, "value": value, "unit": unit, "side": side}


# As a model gives one: written by Claude Opus from new_prompt.
HEADPHONES = {
    "name": "Headphone stand", "about": "It holds your headphones by the band, with a tray in the foot for keys.", "said": "", "stands": True,
    "sizes": [_size("height", 240, "height"), _size("width", 130, "width"), _size("depth", 120, "depth"), _size("post thickness", 22), _size("tray depth", 12), _size("wall thickness", 3)],
    "parts": [
        {"name": "Foot", "piece": "", "tone": "gold", "shapes": ["box 0 (tray_depth+wall_thickness)/2 0 size width tray_depth+wall_thickness depth corners 22"]},
        {"name": "Tray", "piece": "", "tone": "cool", "shapes": ["cut box 0 wall_thickness+tray_depth/2+1 post_thickness/2+4 size width-2*wall_thickness tray_depth+2 depth-post_thickness-8-2*wall_thickness corners 19"]},
        {"name": "Post", "piece": "", "tone": "gold", "shapes": ["smooth plate x at 0 0 0 thick post_thickness: 1 -depth/2+4, 1 -depth/2+4+post_thickness, height*0.4 -depth/2+2+post_thickness, height*0.75 -depth/2+8+post_thickness, height-14 -depth/2+50, height-14 -depth/2+10, height*0.75 -depth/2+4, height*0.4 -depth/2+3"]},
        {"name": "Cradle", "piece": "", "tone": "pale", "shapes": ["lathe x at 0 height-16 -depth/2+34: -26 16, -23 16, -20 13, 20 13, 23 16, 26 16"]}]}


def make(folder, stage=None, ask=lambda prompt, schema: json.dumps(HEADPHONES), **more):
    """One whose jobs never get going by themselves: see run."""
    w = Workshop(ask, path=folder / ".jarvis_designs.json", folder=folder / "3D designs", opener=more.pop("opener", None), user="Mohammed", called_=more.pop("called_", "Omar Haddad"), **more)
    w.stage = stage or Stage(SimpleNamespace(publish=lambda *a, **k: None))
    w.stage.window = lambda what: True
    w.turns = 0
    w.turn = lambda: w.turns
    w._go = lambda: None
    return w


def run(w):
    Workshop._work(w)


def say(w, *said):
    for s in said:
        w.turns += 1
        got = w.handle(s)
    return got


def size_of(w, name=None):
    design = w._now(list(w.designs.values())[-1])["design"]
    return next(s["value"] for s in design["sizes"] if s["name"] == name) if name else w.solid(w._now(list(w.designs.values())[-1])).size


def ready(name):
    d = copy.deepcopy(next(x["design"] for x in READY if x["design"]["name"] == name))
    for p in d["parts"]:
        p["shapes"] = [s.replace("NAME", "OMAR") for s in p["shapes"]]
    return d


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, what", [
    ("Design me a phone stand", "phone stand"), ("Jarvis, can you design a box with a lid, please", "box with a lid"), ("make me a mug", "mug"), ("I want something I can 3D print to hold my headphones", "something to hold my headphones"),
    ("3D print me a dice tower", "dice tower"), ("make me a hook for my 3D printer", "hook"), ("design a stand for my wedding invitations", "stand for my wedding invitations"), ("let's design a card holder", "card holder"),
    ("design me a name tag that says Omar", "name tag that says omar"), ("I'd like to design a plant pot", "plant pot"), ("design me a photo frame", "photo frame"), ("design a test tube rack", "test tube rack")])
def test_asked_for(said, what):
    assert understand(said)[0] == what


@pytest.mark.parametrize("said", [
    "design me a poster", "design a logo for my club", "design an experiment about heat", "design me a workout", "design a website", "make me a calculator", "make me a presentation about mugs", "make me a file for the printer", "make a playlist for the gym",
    "make me a 3D model of a mug", "show me a hologram of a phone stand", "design a study plan", "print my essay", "print me a copy of my essay", "make me a box plot", "make me a name tag", "design me a revision timetable", "open the box", "design a card for my mum",
    "design a dress", "how do I design a mug?", "make me a sandwich", "design a slide about boxes", "get me some ink for my printer", "I need a cable for the printer", "I need a form to print", "make me a calendar to print", "I want a mug", "I like a mug", "I need a box"])
def test_not_asked_for(said):
    assert understand(said) is None


@pytest.mark.parametrize("said", ["design me a gun", "design a silencer for the printer", "make me a knuckle duster I can 3D print", "design a magazine for a rifle", "design me a sword", "design a toy gun", "design a throwing star"])
def test_no_weapons(tmp_path, said):
    w = make(tmp_path)
    assert "won't" in say(w, said) and not w.designs and not w.jobs


def test_a_glue_gun_holder_is_no_weapon(tmp_path):
    w = make(tmp_path)
    assert "designing it now" in say(w, "design me a holder for my glue gun") and len(w.jobs) == 1


# ---------- the designs that are ready ----------
@pytest.mark.parametrize("name", [x["design"]["name"] for x in READY])
def test_a_ready_design_can_be_printed_and_resized(name):
    """Each as it is, and with each of its sizes a fifth down and a third up."""
    d = ready(name)
    built = build(d)
    assert check(built) == [] and not any(p.supports for p in built.pieces)
    for i, s in enumerate(d["sizes"]):
        for k in (0.8, 1.3):
            other = copy.deepcopy(d)
            other["sizes"][i]["value"] = s["value"] + (k - 1) * 25 if s["unit"] == "degrees" else s["value"] * k
            assert check(build(other)) == [], (name, s["name"], k)


@pytest.mark.parametrize("name", [x["design"]["name"] for x in READY])
def test_what_is_saved_is_closed(tmp_path, name):
    """In both files every edge has a triangle on either side, the other way round, and they hold what the solid does. That is what a slicer calls manifold."""
    built = build(ready(name))
    write_stl(built, tmp_path / "x.stl")
    write_3mf(built, tmp_path / "x.3mf")
    raw = (tmp_path / "x.stl").read_bytes()
    n = struct.unpack("<I", raw[80:84])[0]
    assert len(raw) == 84 + 50 * n
    tri = np.frombuffer(raw[84:], dtype=[("n", "<f4", 3), ("p", "<f4", (3, 3)), ("a", "<u2")])["p"].astype(float)
    volume = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6
    assert volume == pytest.approx(sum(p.solid.volume() for p in built.pieces), rel=1e-3)
    assert abs(tri[:, :, 2].min()) < 1e-3  # on the plate
    space = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(tmp_path / "x.3mf") as z:
        root = ElementTree.fromstring(z.read("3D/3dmodel.model"))
    assert root.get("unit") == "millimeter" and [o.get("name") for o in root.iterfind(".//m:object", space)] == [p.name for p in built.pieces]
    for o in root.iterfind(".//m:object", space):
        edges = Counter()
        for t in o.iterfind(".//m:triangle", space):
            a, b, c = (t.get(k) for k in ("v1", "v2", "v3"))
            edges.update([(a, b), (b, c), (c, a)])
        assert all(k == 1 and edges[b, a] == 1 for (a, b), k in edges.items())


def test_a_slicer_agrees(tmp_path):
    slicer = shutil.which("prusa-slicer")
    if not slicer:
        pytest.skip("no slicer here")
    built = build(ready("Mug"))
    write_3mf(built, tmp_path / "x.3mf")
    told = subprocess.run([slicer, "--info", str(tmp_path / "x.3mf")], capture_output=True, text=True, timeout=60).stdout
    assert "manifold = yes" in told and re.search(r"size_z = 95\.", told), told


def test_the_mug_is_hollow_and_its_handle_is_open():
    b = build(ready("Mug"))
    solid = b.pieces[0].solid
    assert solid.ray_cast((0, 200, 0), (0, -10, 0))[0].distance == pytest.approx((200 - 4) / 210, abs=0.01)  # down to the bottom, 4 mm thick
    assert solid.genus() == 1  # one hole, which is the handle's


# ---------- what is refused ----------
@pytest.mark.parametrize("change, why", [
    (lambda d: d["parts"][0]["shapes"].append("box 300 5 0 size 9 9 9"), "don't touch"), (lambda d: d["parts"][0]["shapes"].append("box 0 5 0 size widht 9 9"), "can't work out"), (lambda d: d["parts"][0]["shapes"].append("cube 1 2 3"), "cube"),
    (lambda d: d["parts"].append(d["parts"][0]), "name of its own"), (lambda d: d["sizes"].append(_size("sin", 3)), "can't be called"), (lambda d: d["parts"][0]["shapes"].append("box 0 5 0 size __import__('os') 9 9"), "can't work out"),
    (lambda d: d["parts"][0]["shapes"].append("box 0 5 0 size 9**9**9 9 9"), "can't work out"), (lambda d: d["parts"][0]["shapes"].append("ball 0 0 0 size 1 1 1 repeat 60 by 1 0 0 repeat 60 by 0 1 0"), "copies")])
def test_refused(change, why):
    d = ready("Pen cup")
    change(d)
    with pytest.raises(CantBuild, match=re.escape(why)):
        build(d)


def test_what_cannot_be_printed_is_found():
    thin = ready("Pen cup")
    thin["sizes"][2]["value"] = 0.4
    assert "thick" in check(build(thin))[0]
    top = {"name": "x", "about": "", "stands": True, "sizes": [], "parts": [{"name": "Foot", "shapes": ["box 0 5 0 size 10 10 10", "box 30 12 0 size 80 6 10"]}]}
    assert "fall over" in check(build(top))[0]
    through = ready("Box with a lid")
    through["sizes"][4]["value"] = -1
    assert "same place" in check(build(through))[0]
    assert "is the most" in check(build({**ready("Pen cup"), "scale": 15}))[0]


def test_a_flowing_foot_stays_flat():
    """A smooth outline doesn't swing past its corners, or a stand would rock."""
    b = build(HEADPHONES)
    assert b.low[1] == pytest.approx(0, abs=1e-4) and check(b) == []


def test_sums():
    s = read_shape("cut box 0 height/2 min(a,b) size 2*(a+b) 4 5 repeat 3 by a 0 0", {"height": 10.0, "a": 2.0, "b": 3.0})
    assert s["cut"] and s["at"] == [0, 5, 2] and s["size"] == [10, 4, 5] and s["repeat"][0]["n"] == 3


# ---------- sizes, in words ----------
@pytest.mark.parametrize("said, want", [
    ("wider", (89.5, None)), ("a bit taller", (None, 93)), ("make it 10 cm wide", (100, None)), ("make it 100 millimetres wide", (100, None)), ("make it 10 wide", (100, None)), ("two centimeters wider", (96, None)), ("make it 2 cm wider", (96, None)),
    ("wider by 1 cm", (86, None)), ("make it twice as wide", (152, None)), ("make it 12 cm tall", (None, 120)), ("make it half as wide", (38, None)), ("make it 10 percent wider", (83.5, None)), ("wider and 12 cm tall", (89.5, 120)), ("a lot wider please", (110, None)),
    ("make it a little bit narrower", (71, None)), ("set the width to 9 cm", (90, None)), ("make the width bigger", (84, None)), ("make the phone stand 10 cm wide", (100, None)), ("make it 4 inches wide", (101.6, None)), ("make the phone stand a bit wider", (81.5, None))])
def test_a_size_changes_at_once(tmp_path, said, want):
    w = make(tmp_path, ask=None)
    say(w, "design me a phone stand")
    before = size_of(w)
    got = say(w, said)
    after = size_of(w)
    for i in range(2):
        assert after[i] == pytest.approx(want[i] or before[i], abs=0.6), (got, after)
    assert "now" in got and w.stage.card["how"] == "size" and w.stage.card["v"] == 2


@pytest.mark.parametrize("said, name, value", [("make the walls 3 mm", "wall thickness", 3), ("thicker walls", "wall thickness", 5.9), ("a much bigger wing", None, None), ("make the walls thicker", "wall thickness", 5.9), ("thicker", "wall thickness", 5.9), ("make the lean 60 degrees", "lean", 60),
                                               ("make the lean smaller", "lean", 61), ("make the phone thickness 1.5 cm", "phone thickness", 15), ("make the foot length smaller", "foot length", 79.5)])
def test_a_size_by_its_name(tmp_path, said, name, value):
    w = make(tmp_path)
    say(w, "design me a phone stand", said)
    if name:
        assert size_of(w, name) == pytest.approx(value, abs=0.6) and not w.jobs
    else:
        assert len(w.jobs) == 1  # a model's then


def test_bigger_is_all_of_it(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand")
    a = size_of(w)
    assert "wide" in say(w, "make it twice as big")
    assert size_of(w) == pytest.approx([2 * v for v in a], abs=0.2)
    assert next(s for s in w.stage.card["sizes"] if s["name"] == "width")["value"] == 152
    say(w, "make it 10 cm wide")  # in what it really measures, not what it was drawn at
    assert size_of(w)[0] == pytest.approx(100, abs=0.2)


def test_as_far_as_it_goes(tmp_path):
    w = make(tmp_path, ask=None)
    say(w, "design me a phone stand")
    assert "as far as I go" in say(w, "make it 3 metres tall")
    assert "can't be made" in say(w, "make it 1 cm tall")
    assert "left it" in say(w, "make the walls 0.3 mm")
    assert len(w.stage.card and next(iter(w.designs.values()))["versions"]) == 1


def test_the_buttons_say_what_he_understands(tmp_path):
    """Every size of every ready design, by the words on its minus and plus."""
    for x in READY:
        w = make(tmp_path / x["design"]["name"], ask=None)
        say(w, f"design me a {x['design']['name']} that says Omar" if x.get("takes") else f"design me a {x['design']['name']}")
        for s in x["design"]["sizes"]:
            for way in ("bigger", "smaller"):
                was = size_of(w, s["name"])
                got = say(w, f"make the {s['name'].lower()} {way}")
                assert got and (size_of(w, s["name"]) - was) * (1 if way == "bigger" else -1) > 0, (x["design"]["name"], s["name"], way, got)


# ---------- what isn't about it ----------
@pytest.mark.parametrize("said", ["make it louder", "turn the volume up", "add a reminder for 5", "add milk to the shopping list", "turn it up", "what time is it", "make it dark mode", "next song", "make it shorter and send it to Omar", "open my essay", "delete the email", "call Omar", "go back to sleep", "play it again", "turn the heating up", "lower the blinds", "turn the page", "change the channel", "add a timer", "give me a summary", "replace the battery", "make it brighter", "make it 7 pm", "move it to friday", "more coffee", "less noise",
                                  "without a doubt", "it must be late", "that needs more work", "call it a day", "call it off"])
def test_left_alone(tmp_path, said):
    w = make(tmp_path)
    say(w, "design me a phone stand")
    v = w.stage.card["v"]
    assert say(w, said) is None and w.stage.card["v"] == v and not w.jobs


def test_a_bare_it_is_only_the_last_thing_asked_about(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand")
    w.turns += 5
    for said in ("make it bigger", "close it", "save it", "print it", "add a handle", "delete it", "go back", "bigger", "how big is it"):
        assert say(w, said) is None, said
    assert "wide now" in say(w, "wider")  # that can only be about it


# ---------- versions ----------
def test_back_forward_and_first(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand", "make it 80 mm wide", "make it 90 mm wide", "make it 100 mm wide")
    assert "before" in say(w, "go back to how it was") and size_of(w)[0] == 90
    say(w, "go back")
    assert size_of(w)[0] == 80
    say(w, "go forward again")
    assert size_of(w)[0] == 90
    say(w, "go back to the first one")
    assert size_of(w)[0] == 76 and "first one" in say(w, "go back")
    say(w, "go forward", "make it 70 mm wide")
    assert "latest" in say(w, "go forward") and size_of(w)[0] == 70


def test_kept_over_a_restart_and_only_what_fits(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand", "make it 100 mm wide", "call it Desk stand", "design me a mug")
    again = make(tmp_path)
    assert [t["name"] for t in again.designs.values()] == ["Desk stand", "Mug"]
    assert "10 centimetres wide" in say(again, "open my desk stand")
    say(again, "go back")
    assert again.stage.card["sizes"][0]["value"] == 76
    kept = json.loads((tmp_path / ".jarvis_designs.json").read_text(encoding="utf-8"))
    next(iter(kept["designs"].values()))["versions"][0]["design"]["parts"] = "nonsense"
    (tmp_path / ".jarvis_designs.json").write_text(json.dumps(kept), encoding="utf-8")
    assert [t["name"] for t in make(tmp_path).designs.values()] == ["Mug"]


def test_never_more_than_so_many_versions(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.workshop.VERSIONS", 4)
    w = make(tmp_path)
    say(w, "design me a phone stand", *(f"make it {80 + i} mm wide" for i in range(8)))
    it = next(iter(w.designs.values()))
    assert [v["design"]["sizes"][0]["value"] for v in it["versions"]] == [76, 85, 86, 87] and it["at"] == 3


def test_deleted_and_put_back(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand", "wider")
    was = w.state()
    key = next(iter(was))
    assert "gone" in say(w, "delete it") and not w.designs and w.showing() == ""
    assert w.put_back(key, was[key]) and w.state() == was and size_of(w)[0] == pytest.approx(89.5)
    assert w.put_back(key, None) and not w.designs
    assert not w.put_back(key, {"name": "x", "rev": "gone"})


# ---------- on his display ----------
def test_turned_and_taken_apart(tmp_path):
    w = make(tmp_path)
    say(w, "design me a box with a lid")
    assert w.stage.card["pieces"] == 2 and say(w, "take it apart") == "There." and w.stage.card["apart"]
    say(w, "put it back together")
    assert not w.stage.card["apart"]
    say(w, "turn it left")
    assert w.stage.card["order"] == {"n": 1, "do": "left"}
    say(w, "zoom in")
    assert w.stage.card["order"]["do"] == "bigger" and len(next(iter(w.designs.values()))["versions"]) == 1
    assert "kept" in say(w, "close it") and not w.showing()
    assert say(w, "design me a phone stand") and "one piece" in say(w, "take it apart")


def test_the_drawing(tmp_path):
    """What the page gets: numbers it can read, every one within reach, and all three marks along the sides."""
    w = make(tmp_path)
    say(w, "design me a box with a lid")
    d = json.loads(w.drawn(w.showing()))
    assert len(d["pieces"]) == 2 and d["size"] == [90.0, 47.4, 60.0] and len(w.drawn(w.showing())) < 500_000
    for p in d["pieces"]:
        lines, points = (np.frombuffer(base64.b64decode(p[k]), "<i2") for k in ("lines", "points"))
        faces = np.frombuffer(base64.b64decode(p["faces"]), "<u4").reshape(-1, 4)
        assert lines.size % 11 == 0 and points.size % 6 == 0 and lines.size and faces[:, :3].max() < points.size // 6 and faces[:, 3].max() < len(d["parts"])
        assert lines.reshape(-1, 11)[:, 10].max() < len(d["parts"])
    assert w.drawn("nothing") == b""


def test_the_demo_is_what_he_really_draws():
    demo = json.loads((STATIC / "demo_design.json").read_text(encoding="utf-8"))
    real = json.loads(json.dumps(drawing(build(ready("Phone stand")))))
    assert {k: demo[k] for k in ("size", "parts")} == {k: real[k] for k in ("size", "parts")} and len(demo["pieces"]) == len(real["pieces"])
    assert demo["card"]["sizes"] == tidy(ready("Phone stand"))["sizes"]


def test_the_page_and_the_paint():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node here")
    for name in ("workshop.js", "solid.js"):
        subprocess.run([node, "--check", str(STATIC / name)], check=True, timeout=30)
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert page.index("solid.js") < page.index("workshop.js")


def test_asked_from_the_phone(tmp_path):
    w = make(tmp_path)
    w.far = lambda: True
    assert "7.6 centimetres wide" in say(w, "design me a phone stand") and not w.showing()
    assert "10 centimetres wide" in say(w, "make it 10 cm wide")
    assert "at the computer" in say(w, "open my phone stand")


def test_questions(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand")
    assert "7.6 centimetres wide" in say(w, "how big is it") and "7.6 centimetres wide" in say(w, "how wide is it")
    assert "grams" in say(w, "how much plastic does it need") and say(w, "will it print").startswith("Yes") and "66 degrees" in say(w, "what's the lean")
    assert "phone stand" in say(w, "show me my designs") and "What shall we design" in say(w, "let's design something")


# ---------- for the printer ----------
def test_saved_under_a_free_name(tmp_path):
    opened, told = [], []
    w = make(tmp_path, opener=opened.append)
    w.saved = lambda what, files: told.append((what, [f.name for f in files]))
    say(w, "design me a phone stand")
    got = say(w, "save it for the printer")
    assert "Phone stand.3mf" in got and "without supports" in got and w.stage.card["saved"]
    assert "saved already" in say(w, "save it as an STL")
    say(w, "wider")
    assert not w.stage.card["saved"]
    assert "Phone stand 2.3mf" in say(w, "print it")
    assert sorted(p.name for p in (tmp_path / "3D designs").iterdir()) == ["Phone stand 2.3mf", "Phone stand 2.stl", "Phone stand.3mf", "Phone stand.stl"]
    assert "Opening" in say(w, "open it in my slicer") and opened[0].endswith("Phone stand 2.3mf")
    assert told[0] == ("saved your phone stand for the printer", ["Phone stand.3mf", "Phone stand.stl"])
    assert "too big" in say(w, "make it 40 cm wide", "save it")


# ---------- a model's ----------
def test_a_new_one_by_a_model(tmp_path):
    asked = []
    w = make(tmp_path, ask=lambda prompt, schema: asked.append((prompt, schema)) or json.dumps(HEADPHONES))
    did = []
    w.did = lambda what, how: did.append((what, how))
    assert "designing it now" in say(w, "design me a headphone stand with a tray for my keys") and w.stage.card["state"] == "making" and w.stage.card["title"] == "Headphone stand"
    run(w)
    assert w.stage.card["state"] == "ready" and w.stage.card["title"] == "Headphone stand" and len(w.stage.cards) == 1
    assert "tray for my keys" in asked[0][0] and asked[0][1] is SCHEMA and "Phone stand" in asked[0][0]
    w.announce = lambda text, card=None: did.append(text)
    w.now = lambda: __import__("datetime").datetime.now().replace(hour=12)
    w.tell()
    assert did[0][0] == "designed your headphone stand" and did[0][1]["was"] is None and "on my screen" in did[-1] and "13 centimetres wide" in did[-1]
    assert "now" in say(w, "make it 20 cm tall") and size_of(w)[1] == pytest.approx(200, abs=0.3)


def test_a_change_by_a_model(tmp_path):
    asked = []

    def ask(prompt, schema):
        asked.append(prompt)
        d = ready("Phone stand")
        d["parts"].append({"name": "Pen tray", "piece": "", "tone": "pale", "shapes": ["box width/2+8 6 0 size 20 12 60 corners 4"]})
        return "Here it is: " + json.dumps({**d, "said": "There's a tray for pens on its right."})
    w = make(tmp_path, ask=ask)
    say(w, "design me a phone stand")
    assert "On it" in say(w, "add a tray for my pens") and "add a tray" in w.stage.card["busy"]
    run(w)
    card = w.stage.card
    assert card["v"] == 2 and card["changed"] == ["Pen tray"] and card["how"] == "change" and not card["busy"] and card["back"] and '"Phone stand"' in asked[0]
    assert w._tell(w.jobs[-1]).startswith("There's a tray for pens")
    say(w, "go back")
    assert size_of(w)[0] == 76


def test_what_cannot_be_printed_goes_back_to_be_put_right(tmp_path):
    asked = []

    def ask(prompt, schema):
        asked.append(prompt)
        d = copy.deepcopy(HEADPHONES)
        if len(asked) == 1:
            d["parts"][3]["shapes"] = ["ball 0 400 0 size 20 20 20"]
        return json.dumps(d) if len(asked) != 2 else "Sorry?"
    w = make(tmp_path, ask=ask)
    say(w, "design me a headphone stand with a tray")
    run(w)
    assert len(asked) == 3 and "don't touch" in asked[1] and "isn't the JSON" in asked[2] and w.jobs[-1]["state"] == "done"


def test_one_that_never_works_is_not_kept(tmp_path):
    w = make(tmp_path, ask=lambda prompt, schema: "{}")
    say(w, "design me a phone stand", "add a dragon to it")
    before = w.stage.card
    run(w)
    assert w.jobs[-1]["state"] == "failed" and w.stage.card["v"] == before["v"] and not w.stage.card["busy"] and "as it was" in w._tell(w.jobs[-1])
    say(w, "design me a headphone stand")
    run(w)
    assert w.stage.card["state"] == "failed" and len(w.designs) == 1


def test_no_parts_is_a_no(tmp_path):
    asked = []
    w = make(tmp_path, ask=lambda prompt, schema: asked.append(1) or json.dumps({**HEADPHONES, "parts": []}))
    say(w, "design me a sense of humour")
    run(w)
    assert len(asked) == 1 and "solid thing" in w._tell(w.jobs[-1])


def test_made_wider_while_a_model_is_at_it(tmp_path):
    """Both changes count: the model is asked again, about the wider one."""
    asked = []
    w = make(tmp_path)

    def ask(prompt, schema):
        asked.append(json.loads(re.search(r"^\{.*\}$", prompt, re.M)[0]))
        if len(asked) == 1:
            say(w, "make it 100 mm wide")
        d = {**asked[-1], "said": "Done."}
        d["parts"] = [*d["parts"], {"name": "Bump", "piece": "", "tone": "gold", "shapes": ["ball 0 5 20 size 4 4 4"]}]
        return json.dumps(d)
    w.ask = ask
    say(w, "design me a phone stand", "add a bump")
    run(w)
    assert len(asked) == 2 and size_of(w)[0] == 100 and "Bump" in w.drawn(w.showing()).decode()


def test_a_size_that_needs_more_than_a_size(tmp_path):
    asked = []
    w = make(tmp_path, ask=lambda prompt, schema: asked.append(prompt) or json.dumps(ready("Pen cup") | {"said": ""}))
    say(w, "design me a pen cup")
    assert "more than a new size" in say(w, "make the walls 0.3 mm")
    run(w)
    assert "0.3 mm thick" in asked[0] and "make the walls 0.3 mm" in asked[0]


def test_called_off(tmp_path):
    w = make(tmp_path)
    say(w, "design me a headphone stand")
    assert "stopped" in say(w, "cancel it") and not w.jobs and not any(c.get("kind") == "design" for c in w.stage.cards)
    say(w, "design me a phone stand", "add a tray")
    assert "as it was" in say(w, "cancel that") and not w.stage.card["busy"]


def test_with_no_model_or_no_kernel(tmp_path, monkeypatch):
    w = make(tmp_path, ask=None)
    assert "neither is set up" in say(w, "design me a headphone stand") and "phone stand" in say(w, "design me a headphone stand")

    def none():
        raise NoKernel("no manifold3d")
    monkeypatch.setattr(workshop_solid, "_kernel", none)
    assert "missing the part" in say(w, "design me a mug") and not w.designs


def test_a_name_on_it(tmp_path):
    w = make(tmp_path)
    say(w, "design a key ring that says Sami")
    assert any("SAMI" in s for p in w._now(next(iter(w.designs.values())))["design"]["parts"] for s in p["shapes"])
    say(w, "design me a name tag with my name on it")
    assert any("OMAR" in s for p in w._now(list(w.designs.values())[-1])["design"]["parts"] for s in p["shapes"])
    say(w, "design me a name tag that says سامي")
    assert len(w.jobs) == 1  # letters he hasn't got, so a model sees to it


def test_his_action(tmp_path):
    w = make(tmp_path)
    assert "holds a phone" in w.act("new", "phone stand", "a phone stand")
    assert "10 centimetres wide" in w.act("change", "phone stand", "make it 10 cm wide") and "On it" in w.act("change", "", "give it a little lip for a pen")
    assert "Saved" in w.act("save", "phone stand") and "as it was" in w.act("back", "") and "no design" in w.act("open", "teapot") and "gone" in w.act("delete", "phone stand")
    assert "designing it now" in w.act("new", "earbud tray", "a small tray for my earbuds, 6 cm across") and w.jobs[-1]["name"] == "Earbud tray" and "6 cm" in w.jobs[-1]["request"]
    with pytest.raises(ValueError):
        w.act("juggle", "earbud tray") if w.designs else w.act("new", "phone stand") and w.act("juggle", "phone stand")


def test_the_prompts():
    d = tidy({**ready("Phone stand"), "scale": 2})
    told = change_prompt("add a tray", d, (152, 170, 176), "Omar", "too thin")
    assert "divided by 2" in told and '"add a tray"' in told and "too thin" in told and "Omar" in told
    for t in (told, new_prompt("a hook")):
        assert "millimetres" in t and "Never a weapon" in t and "{" + "ABOUT" not in t


@pytest.mark.parametrize("said", ["add a handle", "add a tray for my keys", "make it look like a dragon", "round the corners", "put my name on it", "the lip should be higher at the ends", "make room for a second phone", "remove the brace", "add two holes", "make the back curved", "it needs to hold a tablet", "give it little feet"])
def test_a_change_for_a_model(tmp_path, said):
    w = make(tmp_path)
    say(w, "design me a phone stand")
    assert "On it" in (say(w, said) or ""), said


def test_undo_it_is_one_step(tmp_path):
    w = make(tmp_path)
    say(w, "design me a phone stand", "make it 80 mm wide", "make it 90 mm wide", "undo it")
    assert size_of(w)[0] == 80
    say(w, "close it", "go back")  # and with its card closed
    assert size_of(w)[0] == 76


def test_a_kept_design_that_no_longer_builds_takes_nothing_else_down(tmp_path, monkeypatch):
    w = make(tmp_path)
    say(w, "design me a phone stand")
    again = make(tmp_path)

    def none():
        raise NoKernel("no manifold3d")
    monkeypatch.setattr(workshop_solid, "_kernel", none)
    assert "missing the part" in say(again, "open my phone stand") and say(again, "what's the weather like", "how big is it") is None


def test_a_kept_file_that_was_tampered_with(tmp_path):
    """It can't have another file opened, and a bad date costs that one design and no more."""
    opened = []
    w = make(tmp_path)
    say(w, "design me a phone stand", "design me a mug")
    file = tmp_path / ".jarvis_designs.json"
    kept = json.loads(file.read_text(encoding="utf-8"))
    stand, mug = kept["designs"].values()
    (tmp_path / "evil.bat").write_text("x")
    stand.update(saved=[str(tmp_path / "evil.bat")], saved_rev=stand["versions"][0]["rev"])
    mug["gone"] = "garbage"
    file.write_text(json.dumps(kept), encoding="utf-8")
    w = make(tmp_path, opener=opened.append)
    say(w, "open my phone stand", "open it in my slicer")
    assert [Path(p).name for p in opened] == ["Phone stand.3mf"] and "wide" in say(w, "design me a pen cup")


def test_too_much_to_work_out_is_refused_at_once():
    point = ", ".join(f"{i} {i % 7} 0" for i in range(60))
    for shapes in (["ball 0 0 0 size 9 9 9 repeat 60 by 3 0 0 repeat 10 by 0 3 0"], [f"tube 3: {point}"] * 24):
        with pytest.raises(CantBuild, match="too much detail"):
            build({"name": "x", "sizes": [], "parts": [{"name": "A", "shapes": shapes}]})


def test_one_that_is_done_later_comes_up_quietly(tmp_path):
    w, front = make(tmp_path), []
    say(w, "design me a headphone stand")
    w.stage.window = front.append
    w.turns += 4
    run(w)
    assert w.showing() and not front and say(w, "delete it") is None
    say(w, "design me a stand for my watch")
    w.stage.show_paper("x", "x")
    run(w)
    assert w.stage.paper


def test_pieces_go_on_the_printer_together_if_they_can(tmp_path):
    w = make(tmp_path)
    say(w, "design me a box")
    got = say(w, "make it 18 cm wide", "save it")
    assert "too big" not in got and "one at a time" not in got
    across, deep, _ = workshop_solid.plate(w.solid(w._now(next(iter(w.designs.values())))), True)
    assert across == pytest.approx(180, abs=0.5) and deep == pytest.approx(126, abs=0.5)
    assert "one at a time" in say(w, "make it 15 cm deep", "save it") and "One piece at a time" in w.stage.card["state_line"]


def test_a_size_whose_name_is_a_word_of_another_feature(tmp_path):
    d = ready("Pen cup")
    d["sizes"].append(_size("light gap", 3))
    w = make(tmp_path, ask=lambda prompt, schema: json.dumps(d))
    say(w, "design me a lamp shade stand")
    run(w)
    w._about(w.showing())
    assert "light gap" in say(w, "make the light gap bigger")


def test_the_page_gets_the_drawing(tmp_path):
    hud = Hud(SimpleNamespace(raw={}, routes={}, router={}), port=0)
    try:
        w = make(tmp_path, stage=hud.stage)
        hud.brain = SimpleNamespace(workshop=w)
        say(w, "design me a phone stand")
        base = hud.start(open_window=False).rstrip("/")
        with urllib.request.urlopen(f"{base}/api/design?n={w.showing()}&v=1") as r:
            assert json.loads(r.read())["size"] == list(size_of(w))
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/api/design?n=nothing&v=1")
    finally:
        hud.stop()


def test_a_failed_save_does_not_open_a_stale_path(tmp_path):
    opened = []
    w = make(tmp_path, opener=opened.append)
    say(w, "design me a phone stand")
    key, = w.designs
    it = w.designs[key]
    it.update(saved=[str(tmp_path / "other.txt")], saved_rev=w._now(it)["rev"])
    w.folder.write_text("no room for a folder")
    answer = w.slice(key)
    assert not opened and "couldn't write" in answer


def test_the_readable_designs_can_be_saved_without_losing_the_unreadable_one(tmp_path):
    w = make(tmp_path)
    say(w, "design me a mug")
    saved = json.loads(w.file.read_text(encoding="utf-8"))
    saved["designs"]["broken"] = {"versions": [], "name": "Birch"}
    w.file.write_text(json.dumps(saved), encoding="utf-8")
    again = make(tmp_path)
    assert len(again.designs) == 1
    again._keep()
    assert any("Birch" in p.read_text(encoding="utf-8") for p in tmp_path.iterdir() if p.is_file())


def test_a_bad_version_number_does_not_prevent_startup(tmp_path):
    w = make(tmp_path)
    say(w, "design me a mug")
    saved = json.loads(w.file.read_text(encoding="utf-8"))
    next(iter(saved["designs"].values()))["at"] = float("inf")
    w.file.write_text(json.dumps(saved), encoding="utf-8")
    assert not make(tmp_path).designs


def test_both_print_formats_refuse_existing_paths(tmp_path):
    built = build(ready(READY[0]["design"]["name"]))
    for ext, write in (("stl", write_stl), ("3mf", write_3mf)):
        target = tmp_path / f"drawing.{ext}"
        target.write_bytes(b"mine")
        with pytest.raises(FileExistsError):
            write(built, target)
        assert target.read_bytes() == b"mine"


def test_linked_design_cannot_be_opened_as_saved(tmp_path):
    w = make(tmp_path)
    say(w, "design me a mug")
    it = next(iter(w.designs.values()))
    w.folder.mkdir(exist_ok=True, parents=True)
    path = w.folder / "link.stl"
    other = tmp_path / "other.stl"
    other.write_bytes(b"unrelated")
    path.symlink_to(other)
    it.update(saved=[str(path)], saved_rev=w._now(it)["rev"])
    assert not w._is_saved(it)
