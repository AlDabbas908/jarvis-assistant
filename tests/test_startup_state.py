"""Bad saves must not keep the rest of Jarvis from starting."""
from types import SimpleNamespace

import pytest

from jarvis.backups import Backups
from jarvis.diary import Diary
from jarvis.friend_beam import FriendBeam
from jarvis.game_server import GameServer
from jarvis.had_open import HadOpen
from jarvis.mods import Mods
from jarvis.new_pc import NewPC
from jarvis.past_papers import PastPapers
from jarvis.podcast import Podcasts
from jarvis.replays import Replays
from jarvis.taste import Tastes
from jarvis.walk import Walk
from jarvis.walkie import Walkie
from jarvis.web_mail import WebMail
from jarvis.workshop import Workshop


@pytest.mark.parametrize("data", [b'{"broken":', b"\xff", b"null", b"[" * 10000 + b"]" * 10000], ids=["truncated", "encoding", "null", "nested"])
@pytest.mark.parametrize("which", ["episodes", "designs", "design jobs", "papers", "history", "diary", "taste", "walk", "replays", "computer", "setup jobs",
                                   "backups", "mods", "server", "transfers", "walkie", "mail"])
def test_bad_state_at_start(tmp_path, which, data):
    names = {"backups": ".jarvis_backups.json", "design jobs": ".jarvis_design_jobs.json", "mail": "jarvis-personal-mail.txt"}
    path = tmp_path / names.get(which, "saved.json")
    path.write_bytes(data)
    brain = SimpleNamespace(actions=None, cfg=SimpleNamespace(raw={}, codex={}, path=lambda where: tmp_path))
    talk = SimpleNamespace(friends=SimpleNamespace(on=lambda *args: None), more=[], forgotten=[])
    start = {
        "episodes": lambda: Podcasts(None, path=path, folder=tmp_path, sounds=tmp_path).resume(),
        "designs": lambda: Workshop(None, path=path).resume(),
        "design jobs": lambda: Workshop(None, path=tmp_path / "designs.json").resume(),
        "papers": lambda: PastPapers(None, path),
        "history": lambda: HadOpen(path),
        "diary": lambda: Diary(brain, path),
        "taste": lambda: Tastes(path),
        "walk": lambda: Walk(path=path),
        "replays": lambda: Replays(None, folder=tmp_path, path=path).resume(),
        "computer": lambda: NewPC(file=path).resume(),
        "setup jobs": lambda: NewPC(path=path).resume(),
        "backups": lambda: Backups(brain).rows(),
        "mods": lambda: Mods(brain, tmp_path, path).rows(),
        "server": lambda: GameServer(None, tmp_path, path).rows(),
        "transfers": lambda: FriendBeam(talk, None, path),
        "walkie": lambda: Walkie(talk, None, path),
        "mail": lambda: WebMail(SimpleNamespace(folder=tmp_path))._kind(),
    }
    start[which]()


@pytest.mark.parametrize("which", ["episodes", "design jobs", "replays", "setup jobs"])
def test_one_broken_job_does_not_block_other_jobs(tmp_path, which):
    import json

    path = tmp_path / ".jarvis_design_jobs.json"
    jobs = [{"state": "running", "asked": "2026-12-01", "id": "a" * 12, "topic": "trees", "minutes": 10, "request": "cup", "title": "a clip", "name": "cup"},
            {"state": "waiting", "asked": "bad date", "tries": 1, "not_before": "later", "id": "b" * 12, "topic": "seeds", "minutes": 5, "request": "box", "title": "clip", "name": "box"}]
    good = dict(jobs[0], state="failed", told=True, tries=1, change="", do="look", why="closed")
    jobs.extend([dict(good, state="waiting", not_before="later"), {"state": "running", "asked": "2026-12-02", "tries": 1, "told": False}])
    path.write_text(json.dumps([*jobs, good]))
    queues = {
        "episodes": lambda: Podcasts(None, path=path, folder=tmp_path, sounds=tmp_path),
        "design jobs": lambda: Workshop(None, path=tmp_path / "designs.json"),
        "replays": lambda: Replays(None, folder=tmp_path, path=path),
        "setup jobs": lambda: NewPC(path=path),
    }
    queue = queues[which]()
    queue._go = lambda: pytest.fail("a damaged job started")
    queue.resume()
    assert queue.jobs == [good]


def test_a_bad_walkie_friend_does_not_turn_it_back_on(tmp_path):
    path = tmp_path / "walkie.json"
    path.write_text('{"friends": {"ben": null}, "off_until": null}')
    talk = SimpleNamespace(friends=SimpleNamespace(on=lambda *args: None), more=[], forgotten=[])
    walkie = Walkie(talk, None, path)
    assert walkie.off and not walkie.kept


@pytest.mark.parametrize("which", ["diary", "taste", "walkie", "history"])
def test_unrepresentable_numbers_in_saved_state(tmp_path, which):
    path = tmp_path / "state.json"
    huge = "9" * 500
    path.write_text('{"kept": {}, "done": {}, "me": "desk", "off": true, "tastes": [], "calls": ["", 1e999],'
                    '"off_until": ' + huge + ', "since": ' + huge + ', "things": []}')
    talk = SimpleNamespace(friends=SimpleNamespace(on=lambda *a: None), more=[], forgotten=[])
    if which == "diary":
        assert Diary(None, path).fresh
    elif which == "taste":
        assert not Tastes(path).items
    elif which == "walkie":
        assert not Walkie(talk, None, path).kept
    else:
        assert HadOpen(path, clock=lambda: 123).since == 123


@pytest.mark.parametrize("which", ["episodes", "design jobs", "replays", "setup jobs"])
@pytest.mark.parametrize("broken", [b'[{"state":"running",', b'[{"state":"running","asked":"bad"}]'])
def test_restarting_keeps_the_damaged_queue_for_recovery(tmp_path, which, broken):
    path = tmp_path / ".jarvis_design_jobs.json"
    path.write_bytes(broken)
    queues = {
        "episodes": lambda: Podcasts(None, path=path, folder=tmp_path, sounds=tmp_path),
        "design jobs": lambda: Workshop(None, path=tmp_path / "designs.json"),
        "replays": lambda: Replays(None, folder=tmp_path, path=path),
        "setup jobs": lambda: NewPC(path=path),
    }
    queues[which]().resume()
    assert any(p.read_bytes() == broken for p in tmp_path.iterdir() if p.is_file())


@pytest.mark.parametrize("which", ["mods", "backups"])
def test_slow_workers_return_even_without_a_callback(monkeypatch, which):
    import threading
    gate = threading.Event()
    wait = threading.Event.wait

    def short(event, timeout=None):
        if timeout == 60:
            return False
        return wait(event, timeout)
    monkeypatch.setattr(threading.Event, "wait", short)
    worker = SimpleNamespace(ready=None, brain=SimpleNamespace(deeds=SimpleNamespace(group=1)), busy=False, _tidy=lambda: None)
    try:
        job = lambda: gate.wait(5)
        result = Mods._work(worker, job, "waiting") if which == "mods" else Backups._work(worker, job)
        assert "too long" in result
    finally:
        gate.set()


def test_recovery_collision_leaves_both_originals_alone(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.background.uuid.uuid4", lambda: SimpleNamespace(hex="a" * 32))
    original = tmp_path / "queue"
    original.write_text("broken")
    earlier = tmp_path / "queue.aaaaaaaa.bad"
    earlier.write_text("previous")
    queue = Podcasts(None, path=original, folder=tmp_path, sounds=tmp_path)
    queue.resume()
    assert original.read_text() == "broken" and earlier.read_text() == "previous"


def test_queue_save_leaves_existing_partial_copy_alone(tmp_path):
    part = tmp_path / "jobs.part"
    part.write_bytes(b"unfinished")
    queue = Podcasts(None, path=tmp_path / "jobs.json", folder=tmp_path, sounds=tmp_path)
    queue._put_down([])
    assert part.read_bytes() == b"unfinished"
