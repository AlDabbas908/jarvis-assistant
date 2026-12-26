"""Memory palaces from the user's own notes (palace.py): what is asked for, the rooms, what a model writes, the walk and the test."""
import json
import re
import math
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from palace_sample import ENZYMES
from test_podcast import NOTES, finished, notes

from jarvis import hud
from jarvis.hud.stage import Stage
from jarvis.palace import PROMPT, CantBuild, Palaces, coloured, how_many, make_palaces, read, understand
from jarvis.palace_rooms import DOOR, ROOM, lay_out, shares
from jarvis.quiz import Quiz, Record

LONG = NOTES * 3
STATIC = Path(hud.__file__).parent / "static"


class Model:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies) or [json.dumps(ENZYMES)], []

    def __call__(self, prompt, schema=None):
        self.prompts.append(prompt)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r


def quiz_at(folder):
    q = Quiz()
    q.record = Record(folder / "quiz.json")
    return q


def display():
    s = Stage(SimpleNamespace(publish=lambda *a, **k: None))
    s.window = lambda what: True
    return s


def make(folder, *replies, stage=None, vault=None, quiz=None, **kw):
    folder.mkdir(parents=True, exist_ok=True)
    model = Model(*replies)
    p = Palaces(model, path=folder / ".jarvis_palaces.json", vault=vault, quiz=quiz if quiz is not None else quiz_at(folder), **kw)
    p.stage, p.model = stage if stage is not None else display(), model
    return p


def with_one(p, key="enzymes00001", **more):
    """One that is there already."""
    p.palaces[key] = p._fit({**ENZYMES, "topic": "enzymes", "made": "2026-12-20T17:00:00", **more})
    return key


class Speaker:
    last_interrupted = False

    def __init__(self, stop_after=None):
        self.said, self.stop_after = [], stop_after

    def say(self, pieces, began):
        for piece in pieces:
            if len(self.said) == self.stop_after:
                self.last_interrupted = True
                return
            began(piece)
            self.said.append(str(piece))


def card(p):
    return p.stage.card


def veiled(p):
    return [bool(s.get("veiled")) for s in card(p)["place"]["spots"]]


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, topic, count", [
    ("make me a memory palace on ionic bonding", "ionic bonding", 0), ("Jarvis, build a mind palace with ten things about the causes of the first world war", "the causes of the first world war", 10),
    ("turn my notes on enzymes into a memory palace", "enzymes", 0), ("help me memorise the reactivity series with a memory palace", "the reactivity series", 0), ("make me a biology memory palace", "biology", 0),
    ("I want a memory palace for enzymes with 3 rooms please", "enzymes", 6), ("make me a memory palace out of my chemistry notes on bonding", "chemistry bonding", 0), ("make me a memory palace", "", 0)])
def test_what_is_asked_for(said, topic, count):
    assert understand(said) == {"topic": topic, "count": count}


@pytest.mark.parametrize("said", [
    "what is a memory palace", "how do memory palaces work", "show me pictures of Buckingham palace", "how far is the palace", "make me slides about memory palaces", "make me a slide deck about memory palaces", "next", "test me on enzymes", "quiz me on palaces",
    "open the palace theatre website", "play Palace by Frank Ocean", "go to the third room", "what does this stand for", "undo that", "write an essay on the palace of Versailles", "is the palace open on Sunday", "directions to the palace"])
def test_what_is_somebody_elses(tmp_path, said):
    p = make(tmp_path)
    assert understand(said) is None and p.handle(said) is None
    with_one(p)
    assert p.handle(said) is None  # there is one, but it isn't up


def test_this_is_left_to_a_model():
    assert understand("turn this into a memory palace") == {"vague": True} == understand("make me a memory palace on enzymes and then email it to Omar")
    assert how_many("a palace with eight facts") == (8, "a palace") and how_many("the four humours")[0] == 0


# ---------- the rooms ----------
@pytest.mark.parametrize("n", range(1, 13))
def test_the_rooms(n):
    things = [{"name": f"T{i}", "shapes": [coloured("box 0 3 0 size 1 2 1 #ff0000")]} for i in range(n)]
    place = lay_out([], things)
    spots, walls = place["spots"], place["walls"]
    assert len(spots) == n and sum(shares(n)) == n
    at = [(t["at"][0][0], t["at"][0][1]) for t in place["things"][1:]]
    assert len(set(at)) == n and all(math.dist(a, b) > 3 for i, a in enumerate(at) for b in at[:i])
    # No step of the way goes through a wall, and nothing stands in it.
    here = tuple(place["start"][:2])
    for spot in spots:
        for to in [*spot["via"], (spot["at"][0], spot["at"][2])]:
            assert not any(_cross(here, to, w) for w in walls), (n, spot["name"], here, to)
            assert all(_near(here, to, t) > 1.4 for t in at), (n, spot["name"], here, to)
            here = tuple(to)
    # Each looks back at the one who stands before it, and stands on its plinth.
    for t, spot in zip(place["things"][1:], spots):
        x, z, turn, size, lift = t["at"][0]
        way = (spot["at"][0] - x, spot["at"][2] - z)
        assert math.sin(math.radians(turn)) * way[0] + math.cos(math.radians(turn)) * way[1] == pytest.approx(math.hypot(*way), abs=0.01)
        assert 2 * size + lift == pytest.approx(0.45)


def _cross(a, b, w):
    side = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    c, d = (w[0], w[1]), (w[2], w[3])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _near(a, b, p):
    long = math.dist(a, b) ** 2
    k = 0 if not long else max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / long))
    return math.dist(p, (a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])))


def test_a_doorway_is_open():
    place = lay_out([], [{"name": "T", "shapes": [coloured("ball 0 0 0 size 1 1 1 #ff0000")]}])
    front = [w for w in place["walls"] if w[1] == w[3] == ROOM / 2]
    assert sorted(x for w in front for x in (w[0], w[2])) == [-ROOM / 2, -DOOR / 2, DOOR / 2, ROOM / 2]


# ---------- what a model writes ----------
def changed(i=0, **new):
    return json.dumps({**ENZYMES, "things": [{**x, **new} if k == i else x for k, x in enumerate(ENZYMES["things"])]})


def test_shapes_have_colours():
    got = coloured("ball 0 1 0 size .2 .2 .2 repeat 6 around y #3F7FD2 glow")
    assert got["c"] == "#3f7fd2" and got["glow"] and got["repeat"]["n"] == 6 and coloured("box 0 0 0 size 1 1 1, colour #ffffff")["glow"] == 0
    for bad in ("box 0 0 0 size 1 1 1", "line: 0 0 0, 1 1 1 #ffffff", "sphere 1 #ffffff"):
        with pytest.raises(CantBuild):
            coloured(bad)


def test_what_cant_be_used_is_sent_back_and_in_the_end_left_out():
    for raw, why in [("sorry", "JSON"), (changed(question=""), "question"), (changed(name="Snail on a rocket"), "same name"), (changed(shapes=["box 0 0 0 size 1 1 1"] * 5), "colour")]:
        with pytest.raises(CantBuild, match=why):
            read(raw)
    left = read(changed(fact=""), last=True)
    assert len(left["things"]) == 5 and len(left["rooms"]) == 2
    bare = read(json.dumps({**ENZYMES, "rooms": []}))
    assert [r["name"] for r in bare["rooms"]] == ["The first room", "The second room", "The third room"] and all(r["colour"] for r in bare["rooms"])


def test_the_prompt_shows_shapes_that_can_be_read():
    lines = [x.strip() for x in PROMPT.splitlines() if x.startswith("  ") and "#" in x]
    assert len(lines) == 3 and all(coloured(x) for x in lines)


# ---------- making one ----------
def test_one_from_the_notes(tmp_path):
    p = make(tmp_path / "p", changed(fact=""), json.dumps(ENZYMES), vault=notes(tmp_path, Enzymes=LONG))
    said = p.handle("make me a memory palace on enzymes with six things")
    assert "6 things" in said and "your notes" in said
    job = finished(p)
    assert job["state"] == "done" and len(p.model.prompts) == 2 and "active site" in p.model.prompts[0] and "refused: thing 1: no fact" in p.model.prompts[1]
    assert "Say walk me through my palace" in p._tell(job)
    again = make(tmp_path / "p")  # after a restart
    assert [x["title"] for x in again.palaces.values()] == ["How enzymes work"] and again.palaces[job["palace"]]["sources"] == ["Enzymes"]


def test_nothing_in_the_notes_takes_a_yes(tmp_path):
    p = make(tmp_path / "p", vault=notes(tmp_path))
    assert "next to nothing" in p.handle("make me a memory palace on volcanoes") and not p.jobs
    assert "from what I know" in p.handle("yes please") and "comes from what you know" in (finished(p) and p.model.prompts[0])
    p.handle("make me a memory palace on glaciers")
    assert p.handle("no thanks") == "Very good, sir." and p.handle("yes") is None and len(p.jobs) == 1


def test_which_topic(tmp_path):
    p = make(tmp_path / "p", vault=notes(tmp_path, Enzymes=LONG))
    p._go = lambda: None
    assert p.handle("make me a memory palace").startswith("What should it") and "building it" in p.handle("enzymes")
    assert "is a lot" in p.handle("make me a memory palace on biology") and p.handle("what's the weather") is None
    assert "already" in p.handle("turn enzymes into a memory palace")
    assert "next in line" in p.handle("how's my palace coming along") and "stopped" in p.handle("stop building the palace") and not p.jobs


def test_when_it_goes_wrong(tmp_path):
    p = make(tmp_path / "p", "no", vault=notes(tmp_path, Enzymes=LONG))
    p.handle("make me a memory palace on enzymes")
    job = finished(p)
    assert job["state"] == "failed" and "wouldn't stand up" in p._tell(job) and not p.palaces


# ---------- walking through it ----------
def test_the_walk(tmp_path):
    p = make(tmp_path)
    key = with_one(p)
    said = p.handle("walk me through my palace")
    assert "padlock" in said and "Say test me" in said and card(p)["kind"] == "place" and card(p)["private"]
    where = []
    p.stage.change_card = (lambda real: lambda k, s, **new: (where.append(new.get("order")), real(k, s, **new)))(p.stage.change_card)
    p.walk.give(Speaker(), p.stage)
    assert [w.get("to", w["do"]) for w in where if w] == ["start", *(x["name"] for x in ENZYMES["things"])] and p.at == 5
    p._last = p.turn()
    assert "last one" in p.handle("next") and p.showing() == key
    assert "egg" in p.handle("go to the melting egg") and p.walk.settle() is None and p.at == 3
    assert "lemons" in p.handle("next").lower() and "snail" in p.handle("go to the last one") and "glove" in p.handle("what does the glove stand for").lower()
    assert p.handle("the kitchen") is None and "lemons" in p.handle("go to the kitchen").lower()
    assert "Gone" in p.handle("close it") and not p.showing() and p.handle("next") is None


def test_stopped_on_the_way_it_goes_on_from_there(tmp_path):
    p = make(tmp_path)
    with_one(p)
    p.handle("show me around my palace")
    p.walk.give(Speaker(stop_after=6), p.stage)
    at = p.at
    assert 0 <= at < 5
    assert p.palaces["enzymes00001"]["things"][at]["scene"] in p.handle("carry on")


def test_next_is_spotifys_once_something_else_was_asked(tmp_path):
    p, turn = make(tmp_path), [1]
    p.turn = lambda: turn[0]
    with_one(p)
    p.handle("open my memory palace")
    p.at, turn[0] = 0, 2
    assert p.handle("next")
    turn[0] = 5
    assert p.handle("next") is None and p.handle("go back") is None and p.handle("go to the glove")


# ---------- the test ----------
def answer(p, text, model=None):
    said = p.quiz.handle(text) or p.quiz.answer(text, model)
    return said, p.asked(said)


def test_the_test(tmp_path):
    p = make(tmp_path)
    key = with_one(p)
    said = p.handle("test me in my palace")
    p.asked(said).give(Speaker(), p.stage)
    q = p.palaces[key]["things"]
    assert said.endswith(q[0]["question"]) and all(veiled(p)) and p.at == 0 and p.quiz.card is None
    assert not any(x["name"] in json.dumps(card(p)) or x["fact"] in json.dumps(card(p)) for x in q)  # nothing on the display gives it away
    hint, walk = answer(p, "give me a hint")
    walk.give(Speaker(), p.stage)
    assert "This stood here" in hint and not card(p)["place"]["spots"][0]["thing"] and card(p)["place"]["spots"][1]["thing"] and all(veiled(p)) and p.at == 0
    said, walk = answer(p, "the active site")
    speaker = Speaker(stop_after=1)
    walk.give(speaker, p.stage)  # told that it's right: it is back, and he hasn't walked on yet
    assert veiled(p) == [False] + [True] * 5 and p.at == 0
    walk.give(Speaker(), p.stage)
    assert p.at == 1 and card(p)["place"]["spots"][0]["name"] == "Padlock with teeth"
    for i in range(1, 6):
        said, walk = answer(p, "skip" if i == 2 else q[i]["answer"])
        walk.give(Speaker(), p.stage)
    assert "5 out of 6" in said and not any(veiled(p)) and p.palaces[key]["tests"][0]["got"] == 5 and p._test is None
    assert "83%" in (p.listed() and p.card["text"])
    said, walk = answer(p, "another round")
    assert walk and p.testing(key) and all(veiled(p)) and not p.quiz.wants("another round please").startswith("setting")


def test_nothing_is_told_during_the_test(tmp_path):
    p = make(tmp_path)
    with_one(p)
    p.handle("test me in my palace")
    assert p.handle("what's this") is None and p.handle("go to the padlock") is None and p.handle("next") is None
    p.quiz.handle("stop the quiz")
    assert p.quiz.on_hold and p.handle("next") is None and p.asked("whatever") is not None


def test_an_ordinary_quiz_after_it(tmp_path):
    p = make(tmp_path)
    with_one(p)
    p.asked(p.handle("test me in my palace"))
    said = p.quiz.answer("quiz me on chemistry", lambda *a: json.dumps({"title": "Chemistry", "problem": "", "questions": [{"subject": "Chemistry", "topic": "bonding", "question": "Q?", "answer": "A", "accept": [], "why": "", "hint": ""}]}))
    assert p.quiz.card and p.asked(said) is None and not p.testing()


def test_from_the_phone(tmp_path):
    p = make(tmp_path)
    with_one(p)
    p.far = lambda: True
    assert "at the computer" in p.handle("walk me through my palace") and p.walk is None and not p.showing()
    said = p.handle("test me in my palace")
    assert "Picture yourself" in said and p.asked(said) is None and not p.showing()


# ---------- the ones there are ----------
def test_the_ones_there_are(tmp_path):
    p = make(tmp_path)
    assert "none yet" in p.handle("what memory palaces do I have?")
    key = with_one(p)
    assert "one" in p.handle("show me my memory palaces") and "haven't built" in p.handle("open my memory palace on volcanoes")
    assert p.handle("open my palace on enzymes").startswith("How enzymes work, 6 things in 3 rooms")
    assert "is gone" in p.handle("delete my memory palace on enzymes") and not p.showing() and not p.palaces
    assert "back" in p.handle("undo that") and key in p.palaces
    p.forget(key)
    assert not p.palaces and not p.gone


def test_what_the_planner_may_do(tmp_path):
    p = make(tmp_path)
    with_one(p)
    p._go = lambda: None
    assert "Follow me" in p.act("walk", "enzymes") and p.walk and "Gone" in p.act("close") and "one" in p.act("list")
    assert p.act("make", "this").startswith("What should it") and p.about() == "How enzymes work"
    with pytest.raises(ValueError):
        p.act("paint")


def test_the_page_may_say_where_they_walked_to():
    """Every address that the page posts to has to be let in by the server. The power button is answered by another one, once he is off (off.py)."""
    from pathlib import Path

    import jarvis.hud as hud

    page, server = Path(hud.__file__).with_name("static"), Path(hud.__file__).read_text(encoding="utf-8")
    let_in = re.search(r"if self\.path not in \((.*?)\):\n\s+return self\._send\(404", server)[1]
    posts = {m for f in page.glob("*.js") for m in re.findall(r"\bpost\([\"'](/api/[\w-]+)", f.read_text(encoding="utf-8"))}
    assert "/api/place" in posts and not {p for p in posts - {"/api/power"} if f'"{p}"' not in let_in}


def test_a_file_that_cant_be_read_is_put_aside(tmp_path):
    (tmp_path / ".jarvis_palaces.json").write_text("{", encoding="utf-8")
    assert not make(tmp_path).palaces and (tmp_path / ".jarvis_palaces.unreadable").exists()


def test_where_they_walked_to_by_themselves(tmp_path):
    p = make(tmp_path)
    key = p._key(with_one(p))
    assert not p.from_page(key, ENZYMES["things"][3]["name"])  # it isn't up
    p.handle("open my memory palace")
    assert p.from_page(key, ENZYMES["things"][3]["name"]) and "egg" in p.handle("what does this stand for") and "lemons" in p.handle("next").lower()
    assert not p.from_page(key, "Somebody else's") and not p.from_page("palace:x", ENZYMES["things"][3]["name"])
    p.asked(p.handle("test me in my palace"))
    assert not p.from_page(key, ENZYMES["things"][3]["name"]) and "hint" in card(p)["tools"]


def demo():
    """What ?demo=palace shows: run this file to make it again."""
    p = make(Path(tempfile.mkdtemp()))
    with_one(p)
    p.handle("open my memory palace")
    out = {"palace": card(p)}
    p.asked(p.handle("test me in my palace"))
    return json.loads(json.dumps({k: {n: c[n] for n in ("title", "text", "kind", "key", "palace", "place", "tools")} for k, c in {**out, "test": card(p)}.items()}))


def test_the_demo_is_what_he_really_shows():
    assert json.loads((STATIC / "demo_palace.json").read_text(encoding="utf-8")) == demo()


def test_switched_off():
    assert make_palaces(SimpleNamespace(raw={"memory_palace": {"enabled": False}}), None) is None


if __name__ == "__main__":
    (STATIC / "demo_palace.json").write_text(json.dumps(demo(), separators=(",", ":")), encoding="utf-8")
