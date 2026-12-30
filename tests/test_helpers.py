"""Real queues, with stand-ins for anything that talks to the outside world."""
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.conversation import hidden, unkept
from jarvis.helpers import Helpers
from jarvis.hud import EventBus, Hud
from jarvis.hud.stage import Stage
from jarvis.lessons import Lessons
from jarvis.page_watch import PageWatch
from jarvis.plugins import Plugins
from jarvis.project_room import Room
from jarvis.research import Research
from jarvis.skills import Skills
from jarvis.storage import Storage

NOW = datetime(2026, 12, 23, 12)


def ago(seconds):
    return (NOW - timedelta(seconds=seconds)).isoformat()


@pytest.fixture
def research(tmp_path):
    return Research(None, folder=tmp_path, path=tmp_path / "research.json", now=lambda: NOW)


def job(state="running", **kw):
    return dict(state=state, topic="Comets", asked=ago(300), began=ago(60), **kw)


def test_estimate_uses_actual_runs_and_never_claims_completion(research):
    helpers = Helpers(SimpleNamespace(research=research))
    current = job(searches=7, pages=4)
    research.jobs = [current, job("failed", ended=ago(30)), job("done", ended=ago(20), short=True), job("done", ended=ago(10), tries=2)]
    row = helpers.snapshot()[0]
    assert row["since"] == NOW.timestamp() - 60 and row["progress"] is None
    assert row["detail"] == "7 searches · 4 pages read"  # the lookup limit isn't a target
    for length in (100, 120, 1000):
        research.jobs.append(dict(state="done", asked=ago(3600), began=ago(600 + length), ended=ago(600)))
    row = helpers.snapshot()[0]
    assert row["duration"] == 120 and row["progress"] == .5
    current["began"] = ago(600)
    assert 0 < helpers.snapshot()[0]["progress"] < 1
    current.update(state="done", ended=ago(1))
    assert helpers.snapshot()[0]["progress"] == 1
    assert not helpers.stop(row["id"], True)
    current["ended"] = ago(4)
    assert helpers.snapshot()[0]["state"] == "failed"
    research.jobs[1]["ended"] = ago(61)
    assert helpers.snapshot() == []


def test_a_vault_being_made(tmp_path):
    from jarvis.vault_maker import VaultMaker

    maker = VaultMaker(None, folder=tmp_path, now=lambda: NOW)
    maker.jobs = [job(subject="Biology", name="Biology", paths=["private"], done=2, of=8), job("waiting", subject="History", name="History", paths=[])]
    b = SimpleNamespace(vault_maker=maker)
    helpers = Helpers(b)
    row, queued = helpers.snapshot()
    assert row["title"] == "Biology vault" and row["detail"] == "Writing the notes · Step 3 of 8" and row["progress"] == .25
    assert "private" not in json.dumps(row)
    called = threading.Event()
    maker._stops[id(maker.jobs[0])] = called.set
    assert helpers.stop(queued["id"]) and helpers.stop(row["id"], True)
    assert helpers.snapshot() == [] and [j["state"] for j in maker.jobs] == ["stopped", "stopped"]  # kept, for "carry on with the vault"


def test_real_steps_questions_and_privacy(tmp_path):
    kw = dict(folder=tmp_path, now=lambda: NOW)
    b = SimpleNamespace(skills=Skills(None, home=tmp_path, **kw), plugins=Plugins(None, home=tmp_path, **kw),
                        lessons=Lessons(None, words=tmp_path, **kw))
    b.skills.jobs = [job("asking", name="slides", request="Slide deck " + unkept("private"), question="private", details="private"), job(name="other")]
    b.plugins.jobs = [job("asking", permit=True, name="gmail", request="Draft", details="private")]
    b.lessons.jobs = [job("listening", subject="Physics", words="private")]
    helpers = Helpers(b)
    rows = helpers.snapshot()
    assert "private" not in json.dumps(rows)
    by_kind = {r["kind"]: r for r in rows}
    assert by_kind["lesson"]["listening"] and by_kind["lesson"]["progress"] is None
    assert "permission" in by_kind["plugin"]["detail"]
    called = threading.Event()
    b.skills._stops[id(b.skills.jobs[1])] = b.plugins._stops[id(b.plugins.jobs[0])] = called.set
    b.skills._asked = (b.skills.jobs[0], 0)
    assert helpers.stop(rows[0]["id"], True)
    assert not called.is_set() and b.skills._asked is None and len(b.skills.jobs) == 1
    assert helpers.stop(by_kind["plugin"]["id"], True) and called.wait(2)


def test_stop_by_id_rechecks_state_and_identity(research):
    helpers = Helpers(SimpleNamespace(research=research))
    active, waiting = job(), job("waiting")
    research.jobs = [active, waiting]
    first, second = helpers.snapshot()
    research._save()
    assert first["id"] not in research.path.read_text()
    assert second["since"] == NOW.timestamp() - 300 and second["progress"] == 0
    assert helpers.stop(second["id"]) and research.jobs == [active]
    fresh = job("waiting")
    research.jobs.append(fresh)
    assert not helpers.stop(second["id"], True)
    key = helpers.snapshot()[1]["id"]
    fresh["state"] = "running"
    assert not helpers.stop(key) and not helpers.stop(key, "yes")
    assert helpers.stop(key, True) and research.jobs == [active]
    assert helpers.snapshot()[0]["id"] == first["id"]


def test_only_finding_a_page_is_a_job_and_stopping_discards_a_late_answer(tmp_path):
    def find(*args):
        row, = helpers.snapshot()
        if row["state"] == "running" and row["steps"] == 2:
            helpers.stop(row["id"], True)
        return {"url": "https://example.test"}, ["https://example.test"]

    pages = PageWatch(None, tmp_path / "pages.json", find=find, clock=lambda: NOW.timestamp())
    watch = dict(name="Shoes", kind="sale", url="", id="a", next=0, made=NOW.timestamp())
    pages.items = [dict(watch, id="b", next=NOW.timestamp() + 100), dict(watch, finding=True, state="waiting")]
    helpers = Helpers(SimpleNamespace(pages=pages))
    row, = helpers.snapshot()
    assert row["state"] == "waiting" and pages.step()
    assert helpers.snapshot() == [] and not pages.news and len(pages.items) == 1


def test_disk_scan_has_steps_and_stops_without_publishing_half_a_count():
    called = threading.Event()
    steps = []

    def add(root, stop, **kw):
        row, = helpers.snapshot()
        steps.append(row["progress"])
        if root == "two":
            helpers.stop(row["id"], True)
            steps.append(stop())
        return {"files": 0, "things": []}

    storage = Storage(adder=add)
    helpers = Helpers(SimpleNamespace(actions=SimpleNamespace(health=SimpleNamespace(storage=storage))))
    assert storage.start([SimpleNamespace(root=name, name=name) for name in ("one", "two")], then=called.set)
    assert storage.wait(2)
    assert steps == [0, .5, True] and not storage.drives and not called.is_set() and not helpers.snapshot()


def test_stopped_preview_does_not_put_up_a_late_result(tmp_path):
    def draw(*args, **kw):
        row, = helpers.snapshot()
        helpers.stop(row["id"], True)
        return json.dumps({"page": "<p>Draft</p>", "said": "Here."})

    room = Room(None, draw, folder=tmp_path)
    room.stage = Stage(EventBus())
    helpers = Helpers(SimpleNamespace(room=room))
    room._drawing = dict(state="running", project="Test", title="Draft", what="", change="", key="draft", at=room.now())
    room._draw(room._drawing)
    assert room._drawing["state"] == "stopped" and not room.previews and not helpers.snapshot()


def test_voice_is_local_and_undo_restores_visibility(research):
    b = Brain(load_config(), ask=lambda *a, **kw: pytest.fail("asked a model"))
    b.research = research
    b.show_on(Stage(EventBus()))
    research.jobs = [job()]

    def say(text):
        reply = b.instant(text)
        assert reply.model == "instant"
        return reply.spoken

    assert "Comets" in say("What are you working on?")
    assert "Comets" not in hidden(b.history[-1][1])
    assert "don't know" in say("How long will it take?")
    research.jobs.append(dict(state="done", began=ago(400), ended=ago(220)))
    assert "2 minutes" in say("How long will it take?")
    research.jobs[0]["began"] = ago(200)
    assert "longer than usual" in say("How long will it take?")
    say("Show me your helpers")
    say("Hide them")
    assert not b.stage.work()
    say("Undo that")
    assert b.stage.work()
    research.jobs.append(job("waiting"))
    assert "2 research" in say("stop the research one")
    research.jobs.pop()
    assert "Stopped" in say("stop the research one")
    assert not b.stage.work()


def test_display_updates_and_only_accepts_ids_from_its_own_page(research):
    hud = Hud(load_config(), port=0)
    helpers = Helpers(SimpleNamespace(research=research))
    helpers.attach(hud.stage)
    research.jobs = [job()]
    url = hud.start(open_window=False)

    def post(data, **headers):
        req = urllib.request.Request(url + "api/helpers", data=json.dumps(data).encode(), headers={"Content-Type": "application/json", **headers})
        with urllib.request.urlopen(req, timeout=3) as response:
            return json.load(response)

    try:
        with urllib.request.urlopen(url + "events", timeout=3) as events:
            def event():
                return json.loads(events.readline().split(b"data: ")[1])

            assert events.readline().startswith(b"retry") and not events.readline().strip()
            first = event()
            assert first["event"] == "helpers"
            key = first["jobs"][0]["id"]
            research.jobs[0].update(pages=1)
            research._save()
            assert not events.readline().strip()
            assert "1 page read" in event()["jobs"][0]["detail"]
            assert "Comets" not in json.dumps(hud.stage.snapshot())
            with urllib.request.urlopen(url + "api/info", timeout=3) as response:
                assert json.load(response)["helpers"][0]["id"] == key
            good = {"id": key, "confirmed": True}
            for headers in ({"Origin": "https://example.test"}, {"Host": "example.test"}):
                with pytest.raises(urllib.error.HTTPError) as e:
                    post(good, **headers)
                assert e.value.code == 403
            for body in ({"id": "research"}, {"id": key, "confirmed": 1}, dict(good, text="stop"), {"id": [key]}):
                with pytest.raises(urllib.error.HTTPError) as e:
                    post(body)
                assert e.value.code == 400
            assert not post({"id": "a" * 32})["ok"] and not post({"id": key})["ok"]
            helpers.show(False)
            assert not post(good)["ok"]
            helpers.show(True)
            assert post(good) == {"ok": True, "jobs": []}
            assert not post(good)["ok"] and not research.jobs and hud.requests.empty()
    finally:
        hud.stop()


def test_a_shop_being_checked_has_a_light_of_its_own(tmp_path):
    from jarvis.helpers import _doing

    assert _doing("scam", None, {"topic": "shop.example", "state": "running"})[0] == "Is shop.example real?"


def test_a_longer_job_shows_its_steps_and_what_it_is_doing(tmp_path):
    from jarvis.errands import Errands

    e = Errands(None, None, SimpleNamespace(), folder=tmp_path, path=tmp_path / "e.json", now=lambda: NOW)
    e.jobs = [dict(state="running", title="Omar's citations", asked=ago(90), began=ago(60), questions=[], _now=[{"at": "11:58", "what": "Reading a"}, {"at": "11:59", "what": "Reading b"}],
                   parts=[{"what": "Get the file", "state": "done"}, {"what": "Check each source", "state": "doing"}])]
    row = Helpers(SimpleNamespace(errands=e)).snapshot()[0]
    assert row["title"] == "Omar's citations" and row["plan"] == [{"what": "Get the file", "state": "done"}, {"what": "Check each source", "state": "doing"}]
    assert [n["what"] for n in row["now"]] == ["Reading b", "Reading a"]
    e.jobs[0]["state"] = "paused"
    assert Helpers(SimpleNamespace(errands=e)).snapshot()[0]["now"] == []


def test_a_finished_job_stays_with_what_it_made(tmp_path):
    from jarvis.errands import Errands

    opened = []
    e = Errands(None, None, SimpleNamespace(), folder=tmp_path, path=tmp_path / "e.json", now=lambda: NOW, opener=opened.append)
    (tmp_path / "report.docx").write_text("x")
    e.jobs = [dict(state="done", title="Omar's citations", asked=ago(90), began=ago(80), ended=ago(60), questions=[], say="Two were wrong.", files=[str(tmp_path / "report.docx")], parts=[{"what": "Get the file", "state": "done"}])]
    h = Helpers(SimpleNamespace(errands=e))
    row = h.snapshot()[0]
    assert (row["state"], row["said"], row["files"]) == ("done", "Two were wrong.", ["report.docx"]) and row["left"] > 100
    assert h.open(row["id"], 0) and opened == [str(tmp_path / "report.docx")]
    assert not h.open(row["id"], 1) and not h.open("0" * 32, 0) and not h.open(row["id"], -1)
    e.jobs[0]["ended"] = ago(3600)
    assert h.snapshot() == []


def test_an_old_file_button_cannot_open_a_different_result(tmp_path):
    from jarvis.errands import Errands

    opened = []
    e = Errands(None, None, SimpleNamespace(), folder=tmp_path, path=tmp_path / "e.json", now=lambda: NOW, opener=opened.append)
    paths = [tmp_path / name for name in ("East.docx", "West.docx")]
    for path in paths:
        path.write_text("example")
    e.jobs = [dict(state="done", title="Notes", asked=ago(90), began=ago(80), ended=ago(60),
                   questions=[], files=list(map(str, paths)), parts=[])]
    h = Helpers(SimpleNamespace(errands=e))
    row = h.snapshot()[0]
    paths[0].rename(tmp_path / "Moved.docx")
    assert not h.open(row["id"], 0)
    fresh = h.snapshot()[0]
    assert not h.open(row["id"], 0) and not opened
    assert h.open(fresh["id"], 0) and opened == [str(paths[1])]
