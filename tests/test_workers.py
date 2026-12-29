"""The queues behind his longer jobs (background.py): several workers at once, each job stopped by itself."""
import threading
import time
from datetime import datetime

import pytest

from jarvis.background import Background


class Queue(Background):
    """Each job runs until it is let go, or until its Claude is stopped."""
    WORKERS = 2

    def __init__(self):
        super().__init__(path=None, user="sir", quiet_from="23:00", quiet_until="07:00")
        self.ends, self.begun, self.stopped, self.slow = {}, [], [], threading.Event()
        self.slow.set()

    def add(self, name):
        job = {"name": name, "state": "waiting", "asked": datetime.now().isoformat(), "tries": 0, "told": False}
        self.ends[name] = threading.Event()
        with self._lock:
            self.jobs.append(job)
            self._go()
        return job

    def _do(self, job):
        name = job["name"]
        self.begun.append(name)
        self._stopper(job)(lambda: (self.stopped.append(name), self.ends[name].set()))
        assert self.ends[name].wait(20)
        self.slow.wait(20)  # its Claude takes a moment to end
        with self._lock:
            if job["state"] == "running":
                job.update(state="done", ended=self.now().isoformat())


def until(there):
    end = time.monotonic() + 20
    while not there():
        assert time.monotonic() < end
        time.sleep(0.005)


@pytest.fixture
def queue():
    q = Queue()
    yield q
    q.close()


def test_two_at_once_and_the_third_waits_its_turn(queue):
    jobs = [queue.add(n) for n in "abc"]
    until(lambda: len(queue.begun) == 2)
    assert [j["state"] for j in jobs] == ["running", "running", "waiting"] and queue.busy()
    queue.ends["b"].set()
    until(lambda: queue.begun[2:] == ["c"])
    assert jobs[1]["state"] == "done" and jobs[0]["state"] == "running"
    queue.ends["a"].set(), queue.ends["c"].set()
    until(lambda: not queue.busy())
    assert not queue._stops and queue._worker is None


def test_stopping_one_leaves_the_other_alone(queue):
    first, second = queue.add("a"), queue.add("b")
    until(lambda: len([s for s in queue._stops.values() if s]) == 2)
    with queue._lock:
        stop = queue.stop_job(first)
    stop()
    until(lambda: len(queue._stops) == 1)
    assert queue.stopped == ["a"] and second["state"] == "running" and queue.jobs == [second]


def test_closing_stops_them_all(queue):
    queue.add("a"), queue.add("b"), queue.add("c")
    until(lambda: len([s for s in queue._stops.values() if s]) == 2)
    queue.close()
    until(lambda: not queue.busy() or not queue._workers)
    assert sorted(queue.stopped) == ["a", "b"] and "c" not in queue.begun


def test_one_wanted_again_waits_until_it_has_really_stopped(queue):
    job = queue.add("a")
    until(lambda: any(queue._stops.values()))
    queue.slow.clear()
    with queue._lock:
        job["state"] = "paused"
        stop = queue._stops[id(job)]
    stop()
    with queue._lock:  # "carry on" while the first go is still ending
        job["state"] = "waiting"
        queue._go()
    time.sleep(0.1)
    assert queue.begun == ["a"] and job["state"] == "waiting"
    queue.slow.set()
    until(lambda: job["state"] == "done")
    assert queue.begun == ["a", "a"]


def test_one_worker_does_one_at_a_time(queue):
    queue.WORKERS = 1
    queue.add("a"), queue.add("b")
    until(lambda: queue.begun == ["a"])
    time.sleep(0.05)
    assert queue.begun == ["a"]
    queue.ends["a"].set(), queue.ends["b"].set()
    until(lambda: not queue.busy())
    assert queue.begun == ["a", "b"]


def test_a_worker_that_died_is_replaced(queue, monkeypatch):
    queue.WORKERS = 1
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    monkeypatch.setattr(queue, "_do", lambda job: 1 / 0)
    job = queue.add("a")  # and _failed isn't written for this one, so it raises too
    until(lambda: job["state"] == "running" and not queue._stops)
    monkeypatch.undo()
    assert queue.add("b")
    until(lambda: queue.begun == ["b"])
    queue.ends["b"].set()
