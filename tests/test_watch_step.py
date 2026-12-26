"""Two players kept in step (watch_step.py), with made-up players that take their time, over a line that does too. The clock is made up, so an hour takes a moment."""
import heapq
import random

import pytest

from jarvis.watch_step import Player, Reading, Step


class Film(Player):
    """A player as they are: it takes a while to do what it is told, and loads after a jump."""

    def __init__(self, world, rates=True, near=0.3, slow=0.2, loads=0.5, movable=True, tells=True):
        self.w, self.rates, self.near, self.slow, self.loads, self.movable, self.tells = world, rates, near, slow, loads, movable, tells
        self.at, self.on, self.speed, self.until, self.asleep, self.orders = 0.0, False, 1.0, 0.0, False, []
        self.length, self.ready = 7200.0, 0.0

    def run(self, dt):
        if self.on and self.w.now >= self.until:
            self.at = min(self.length, self.at + dt * self.speed)

    def read(self):
        if self.w.now < self.ready:
            return None
        loading = self.on and self.w.now < self.until and self.tells
        return Reading(self.at, self.on and self.at < self.length, self.w.now, loading=loading, over=self.at >= self.length)

    def _later(self, do, *a):
        self.orders.append((do.__name__.strip("_"), *a))
        self.w.later(self.slow, do, *a)

    def _run(self):
        if not self.on:
            self.until = max(self.until, self.w.now + self.loads / 3)
        self.on = True

    def _still(self):
        self.on = False

    def _move(self, at, on):
        self.at, self.on, self.until = at, on, self.w.now + self.loads

    def play(self): self._later(self._run)
    def pause(self): self._later(self._still)
    def go(self, at, on): self._later(self._move, at, on)
    def rate(self, by): self.speed = by


class World:
    def __init__(self, a=None, b=None, way=0.08, off=5000.0, seed=1):
        self.now, self.queue, self.n, self.way, self.up, self.random = 100.0, [], 0, way, True, random.Random(seed)
        self.pa, self.pb = Film(self, **(a or {})), Film(self, **(b or {}))
        self.said, self.moves, self.stuck, self.arrives = [], [], [], {}
        self.a = Step(self.pa, True, lambda w: self.carry("a", w), self.moves.append, lambda: self.stuck.append("a"), lambda: self.now)
        self.b = Step(self.pb, False, lambda w: self.carry("b", w), self.moves.append, lambda: self.stuck.append("b"), lambda: self.now)

    def later(self, s, do, *a):
        self.n += 1
        heapq.heappush(self.queue, (self.now + s, self.n, do, a))

    def carry(self, who, words):
        if self.up:
            self.said.append((who, words))
            self.arrives[who] = max(self.arrives.get(who, 0), self.now + self.way * self.random.uniform(0.7, 1.6))  # never out of turn, as on the real one
            self.later(self.arrives[who] - self.now, (self.b if who == "a" else self.a).heard, dict(words), words.get("t", self.now))

    def run(self, seconds, look=None):
        for _ in range(round(seconds / 0.05)):
            self.now += 0.05
            while self.queue and self.queue[0][0] <= self.now:
                _, _, do, a = heapq.heappop(self.queue)
                do(*a)
            self.pa.run(0.05), self.pb.run(0.05)
            self.a.tick(), self.b.tick()
            if look:
                look()
        return self

    def start(self, at=0.0):
        self.a.begin(at)
        self.a.again(), self.b.again()
        return self.run(8)

    @property
    def apart(self):
        return abs(self.pa.at - self.pb.at)

    def together(self, on=True, by=0.5):
        assert self.pa.on == self.pb.on == on, (self.pa.on, self.pb.on)
        assert self.apart < by, (self.pa.at, self.pb.at)


OWN = {"rates": False, "near": 0.8, "tells": False}
KINDS = pytest.mark.parametrize("a, b, by", [({}, {}, 0.5), (OWN, OWN, 1.1), ({}, {"slow": 0.6, "loads": 2.5}, 0.5), (OWN, {**OWN, "slow": 0.7, "loads": 2.0}, 1.1)])


@KINDS
def test_it_starts_where_the_one_who_asked_is(a, b, by):
    w = World(a, b).start(600)
    w.run(10).together(by=by)
    assert 610 < w.pa.at < 620


@KINDS
@pytest.mark.parametrize("who", ["pa", "pb"])
def test_pause_play_and_jumps_go_across(a, b, by, who):
    w = World(a, b).start()
    w.run(20)
    mine = getattr(w, who)
    mine._still()
    w.run(3).together(False, by=1.8)
    was = w.pa.at
    w.run(60).together(False, by=1.8)
    assert abs(w.pa.at - was) < 0.1
    mine._run()
    w.run(15).together(by=by)
    for to in (3000.0, 40.0, 75.0):
        mine._move(to, True)
        w.run(20).together(by=by)
        assert to < w.pa.at < to + 25
    mine._still()
    w.run(3)
    mine._move(500.0, False)  # moved while it stands still
    w.run(5).together(False, by=1.5)
    assert abs(w.pb.at - 500) < 1.5 and abs(w.pa.at - 500) < 1.5


@KINDS
def test_nobody_misses_anything_when_one_is_loading(a, b, by):
    w = World(a, b).start()
    w.run(20)
    at = w.pb.at
    w.pb.until = w.now + 6
    seen = []
    w.run(30, lambda: seen.append(w.pb.at))
    w.together(by=by)
    assert max(y - x for x, y in zip(seen, seen[1:])) < 0.1 and w.pb.at < at + 26  # theirs waited, and this one was never moved ahead


@KINDS
def test_it_settles_and_then_leaves_them_alone(a, b, by):
    w = World(a, b).start()
    w.run(30)
    w.pa.orders.clear(), w.pb.orders.clear(), w.said.clear()
    w.run(1800).together(by=by)
    assert not w.pa.orders and not w.pb.orders and not w.said


def test_one_that_runs_a_little_fast_is_held(monkeypatch):
    w = World(OWN, OWN).start()
    far = []
    fast = w.pa.run
    w.pa.run = lambda dt: fast(dt * 1.01)
    w.run(600, lambda: far.append(w.apart))
    assert max(far) < 1.6 and w.pa.on and w.pb.on


def test_both_at_the_same_moment_end_the_same():
    for seed in range(20):
        w = World(seed=seed).start()
        w.run(10)
        w.pa._move(1000.0, True), w.pb._move(2000.0, True)
        w.run(20).together()
        w.pa._still()
        w.run(0.05 * seed)
        w.pb._move(50.0, True)
        w.run(20)
        assert w.pa.on == w.pb.on and w.apart < 1.5, seed


def test_whatever_they_do_they_end_together():
    for seed in range(40):
        r = random.Random(seed)
        kinds = [{}, OWN, {"slow": 0.5, "loads": 1.8}]
        w = World(r.choice(kinds), r.choice(kinds), way=r.choice((0.03, 0.2, 0.5)), seed=seed).start(r.uniform(0, 500))
        for _ in range(12):
            p = r.choice((w.pa, w.pb))
            r.choice((p._still, p._run, lambda: p._move(r.uniform(0, 5000), p.on), lambda: setattr(p, "until", w.now + 3)))()
            w.run(r.uniform(0.1, 5))
        w.run(30)
        assert w.pa.on == w.pb.on and w.apart < 1.6, (seed, w.pa.at, w.pb.at, w.pa.on, w.pb.on)


def test_a_flicker_isnt_a_pause():
    w = World().start()
    w.run(10)
    w.said.clear()
    w.pa._still()
    w.run(0.2)
    w.pa._run()
    w.run(10).together()
    assert not [s for s in w.said if s[1].get("on") is False and s[1]["do"] == "is"]


def test_one_that_cant_be_moved_waits_for_the_user():
    w = World(OWN, {**OWN, "movable": False}).start()
    w.run(10)
    w.pa._move(900.0, True)
    w.run(10)
    assert w.moves == [pytest.approx(900, abs=0.5)] and not w.pa.on and not w.pb.on and not [o for o in w.pb.orders if o[0] == "move"]
    w.pb._move(902.0, False)  # by hand
    w.run(12).together(by=1.2)
    assert 900 < w.pa.at < 920
    w.pa._move(100.0, True)
    w.run(5)
    w.pb._run()  # they would rather go on here
    w.run(12).together(by=1.2)
    assert w.pa.at > 900


def test_a_player_that_doesnt_do_as_told_isnt_argued_with():
    w = World(OWN, OWN).start()
    w.run(10)
    w.pb._move = lambda at, on: None
    w.pa._move(900.0, True)
    w.run(25).together(by=1.6)
    assert w.pa.at < 100 and w.stuck == ["b"]
    w.pb._still = lambda: None
    w.pa._still()
    w.run(25)
    assert w.pa.on and w.pb.on


def test_the_line_breaks_and_comes_back():
    w = World().start()
    w.run(10)
    w.up = False
    w.a.alone(), w.b.alone()
    w.pa._still()
    w.run(10)
    assert w.pb.on and not w.pa.on  # each on its own
    w.up = True
    w.a.again(), w.b.again()
    w.run(5).together(False, by=1.5)
    w.pb.until = w.now + 100
    w.pa._run()
    w.run(5)
    assert not w.pa.on
    w.up = False
    w.a.alone()
    w.run(3)
    assert w.pa.on  # it doesn't wait for one who is gone


def test_nobody_is_left_waiting_when_both_get_ready_at_once():
    for seed in range(150):
        r = random.Random(seed)
        w = World(r.choice(({}, OWN)), r.choice(({}, OWN)), way=r.uniform(0.02, 0.12), seed=seed)
        w.pa.at, w.pa.on, w.pb.ready = 300.0, True, 100 + r.uniform(0, 0.3)
        w.b.again()
        w.run(r.uniform(0, 0.2))
        w.a.begin(300.0)
        w.a.again()
        w.run(20).together(by=1.2)
        w.pa.loads = w.pb.loads = r.uniform(1.4, 3)
        r.choice((w.pa, w.pb))._move(2000.0, True)
        w.run(25).together(by=1.2)


def test_play_right_after_wait_isnt_lost():
    w = World({"slow": 0.4}).start()
    now = w.a.now_at
    w.a.heard({"do": "wait", "on": True}, w.now)
    w.run(0.1)  # its player hasn't stopped yet, and still says that it runs
    w.a.heard({"do": "is", "n": now.n + 1, "at": w.pb.at, "on": True, "t": w.now, "done": False, "wait": False}, w.now)
    w.run(10).together()


def test_what_was_done_without_a_line_is_still_right():
    w = World().start()
    w.up = False
    w.a.alone(), w.b.alone()
    w.pa._still()
    w.run(2)
    w.pa._run()
    w.run(36)
    w.up = True
    w.a.again(), w.b.again()
    w.run(15).together()


def test_the_end_and_once_more():
    w = World().start(7190)
    w.run(20)
    assert w.a.over_since and w.b.over_since
    w.pa._move(0.0, True)
    w.run(10).together()
    assert w.a.over_since is None and w.pb.at < 20


def test_level():
    w = World(OWN, OWN).start()
    w.run(20)
    w.pb.at += 0.7
    assert w.a.level()
    w.run(10).together(by=0.9)


@pytest.mark.parametrize("words", [
    {}, {"do": "is"}, {"do": "is", "n": 99, "at": -1, "on": True, "done": True, "wait": False}, {"do": "is", "n": 99, "at": float("nan"), "on": True, "done": True, "wait": False},
    {"do": "is", "n": 10 ** 9, "at": 5, "on": True, "done": True, "wait": False}, {"do": "is", "n": True, "at": 5, "on": True, "done": True, "wait": False}, {"do": "is", "n": 99, "at": "5", "on": True, "done": True, "wait": False},
    {"do": "is", "n": 99, "at": 5, "on": 1, "done": True, "wait": False}, {"do": "wait", "on": "yes"}, {"do": "is", "n": 1, "at": 5, "on": False, "done": True, "wait": False}])
def test_nonsense_does_nothing(words):
    w = World().start()
    w.run(5)
    was = w.a.now_at
    w.a.heard(words, w.now)
    assert w.a.now_at == was and not w.a.theirs


def test_a_moment_that_cant_be_is_now():
    w = World().start()
    w.a.heard({"do": "is", "n": 50, "at": 100, "on": True, "done": True, "wait": False}, -1e9)
    assert w.a.now_at.when == w.now
