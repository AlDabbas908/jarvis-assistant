"""Two videos kept in step, one on each side of a direct line (watch_together.py). Each side has one Step, which looks at its own player, tells the other what the
user does there, and has the player do what the other's user did. Neither is in charge: what was done last counts, on both.

What they agree on is a place, a moment and whether it runs: "12.5 at that moment, running". Each works out from it where its own player should be now.
- The user pressing pause or play, or moving it, is told from what the player says of itself, so it makes no difference whether that was with the mouse, the
  keyboard or by asking Jarvis. A player that is only slow falls behind and never jumps, and that is how the two are told apart.
- Nobody misses anything: when one falls behind, the other waits for it, or runs a little slower where the player can. While one is loading, both stand still.
- A player that doesn't do what it is told isn't argued with: where it really is then counts for both. So the two can't pull at each other for ever.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass

SETTLES = 4.0        # seconds a player gets to do what it was told
STALE = 6.0          # what it said longer ago than this is no use
FLICKER = 0.45       # a pause shorter than this is the player's own doing, as while it is moved
LOADING = 1.2        # and loading shorter than this isn't worth stopping the other for
JUMP = 1.5           # seconds it has moved more than it could have by playing
FAR = 1.0            # out of place by more than this after something was done: moved there
GENTLE = 4.0         # up to here it goes a little faster or slower instead
WAITS = 10.0         # and up to here the one ahead stands still for as long
BETWEEN = 4.0        # seconds between putting it right and doing so again
HERE = 5.0           # near enough, for one that the user has to move by hand
LONGEST = 100 * 3600.0
MOST_AHEAD = 1000    # of numbers a friend's copy may skip


@dataclass
class Reading:
    """What the player says of itself. `when` is this computer's clock."""
    at: float
    on: bool
    when: float
    loading: bool = False   # it would run if it could
    over: bool = False      # it has come to its end


@dataclass
class Place:
    n: int
    mine: bool              # it was this side that said so
    at: float
    when: float
    on: bool
    done: bool = True       # someone did it. False: a player was only slow


class Player:
    """What a Step needs of a player. Its methods return at once."""
    near = 0.4              # seconds out of step that nobody notices, and that it can be kept to
    rates = False           # whether it can go a little faster and slower
    movable = True

    def read(self) -> Reading | None: ...
    def play(self): ...
    def pause(self): ...
    def go(self, at: float, on: bool): ...
    def rate(self, by: float): ...
    def close(self): ...


def number(x, low: float, high: float) -> float | None:
    return float(x) if type(x) in (int, float) and math.isfinite(x) and low <= x <= high else None


class Step:
    def __init__(self, player: Player, first: bool, send, move=lambda at: None, stuck=lambda: None, clock=time.monotonic):
        """first: this side did the inviting, and wins when both do something at the same moment. send(words): to the other side, lost if there is no line.
        move(at): the user has to go there by hand. stuck(): the player wouldn't go where it was told, so the other comes back to it."""
        self.player, self.first, self.send, self.move, self.stuck, self.clock = player, first, send, move, stuck, clock
        self.now_at: Place | None = None
        self.waiting, self.theirs = True, False     # which of the two isn't ready
        self.over_since: float | None = None
        self.linked = False                         # there is a line
        self._new = True                            # it hasn't been ready yet
        self._last: Reading | None = None
        self._told: tuple | None = None             # what the player is doing: on, at or None, since, until
        self._hold: float | None = None             # it stands still until then, for the other to come level
        self._loading: float | None = None
        self._flip: float | None = None
        self._fixed = -99.0
        self._rate = 1.0
        self._adrift = False
        self._lock = threading.RLock()

    # ---------- where it should be ----------
    def place(self, when: float) -> float:
        p = self.now_at
        still = not p.on or self.waiting or self.theirs
        return p.at if still else p.at + max(0.0, when - p.when)

    def _wanted(self) -> bool:
        return bool(self.now_at and self.now_at.on and not self.theirs and self._hold is None and not self._adrift)

    def begin(self, at: float, on: bool = True):
        """The side that invited says where it starts."""
        with self._lock:
            self.now_at = Place(1, True, at, self.clock(), on)
            self._say()

    def again(self):
        """There is a line, for the first time or once more."""
        with self._lock:
            self.linked, self.theirs = True, False
            if self.waiting:
                self.send({"do": "wait", "on": True})
            if self.now_at and self.now_at.mine:
                self._say()

    def alone(self):
        """The line is gone. This one goes on by itself meanwhile."""
        with self._lock:
            self.linked = False
            if self.theirs:
                self.theirs = False
                if self.now_at and self._last:
                    self.now_at.at, self.now_at.when = self._last.at, self.clock()
                self._follow(False)

    def level(self) -> bool:
        """ "We're out of step": both go to exactly where this one is."""
        with self._lock:
            r = self._last
            if not r or not self.now_at or self.waiting:
                return False
            self._fixed = -99.0
            self._publish(r.at + (self.clock() - r.when if r.on else 0), self.now_at.on)
            return True

    def _say(self):
        p, now = self.now_at, self.clock()  # as it is now: what was said while there was no line may be long ago
        self.send({"do": "is", "n": p.n, "at": round(self.place(now), 3), "on": p.on, "t": now, "done": p.done, "wait": self.waiting})

    def _publish(self, at: float, on: bool, done: bool = True, when: float | None = None):
        self.now_at = Place((self.now_at.n if self.now_at else 0) + 1, True, max(0.0, at), self.clock() if when is None else when, on, done)
        self._hold = None
        self._steady()
        self._say()

    # ---------- the player ----------
    def _tell(self, on: bool, at: float | None = None):
        now = self.clock()
        self._told, self._flip = (on, at, now, now + SETTLES), None
        if at is not None:
            self.player.go(at, on)
        elif on:
            self.player.play()
        else:
            self.player.pause()

    def _steady(self, rate: float = 1.0):
        if self.player.rates and rate != self._rate:
            self._rate = rate
            self.player.rate(rate)

    def _follow(self, move: bool):
        """Have the player be as it should. move: and where."""
        if not self.now_at:
            return
        now, r = self.clock(), self._last
        self._steady()
        at, on = self.place(now), self._wanted()
        off_by = None if r is None else r.at + (now - r.when if r.on and not r.loading else 0) - at
        if move and (off_by is None or abs(off_by) > (FAR if self.player.movable else HERE)):
            if self.player.movable:
                return self._tell(on, at)
            if r is not None:
                self._adrift, self.waiting = True, True
                self.send({"do": "wait", "on": True})
                self._tell(False)
                return self.move(at)
        if on and r and not r.on and self.player.near < off_by <= WAITS:
            self._hold = now + off_by
        elif r is None or r.on != on or self._told and self._told[0] != on:  # the last: it was told otherwise a moment ago, and hasn't done it yet
            self._tell(on)

    # ---------- what the other side says ----------
    def heard(self, words: dict, when: float):
        """when: the moment it speaks of, by this computer's clock."""
        with self._lock:
            now = self.clock()
            if words.get("do") == "wait":
                if words.get("on") is True and not self.theirs:
                    self.theirs = True
                    if self.now_at and self._last and not self.waiting:  # where it stands still
                        self.now_at.at, self.now_at.when = self._last.at, now
                    self._follow(False)
                return
            n, at = words.get("n"), number(words.get("at"), 0, LONGEST)
            if type(n) is not int or at is None or any(type(words.get(k)) is not bool for k in ("on", "done", "wait")):
                return
            old = self.now_at
            if not 0 < n <= (old.n if old else 0) + MOST_AHEAD or old and (n < old.n or n == old.n and (old.mine == self.first or not old.mine)):
                if old and 0 < n <= old.n and self.theirs and not words["wait"]:  # this side's place counts, but they are ready now, so it goes on from there
                    self.theirs = False
                    self._publish(old.at, old.on, done=old.done)
                    self._follow(False)
                return
            self.now_at = Place(n, False, at, when if now - 10 <= when <= now + 1 else now, words["on"], words["done"])
            self.theirs, self._hold = words["wait"], None
            if self._adrift:
                self._adrift = self.waiting = False
            if self._new and self._last is None:
                return  # it goes there once it is ready
            self._follow(words["done"])

    # ---------- looking at the player ----------
    def tick(self):
        with self._lock:
            r, now = self.player.read(), self.clock()
            if r is None or now - r.when > STALE:
                return
            before, self._last = self._last, r
            if not self.now_at:
                return
            if self._new:
                self._new, self.waiting = False, False
                p = self.now_at
                self._publish(p.at, p.on, done=True)
                return self._follow(True)
            if self._adrift:
                return self._by_hand(r)
            if r.over:
                self.over_since = self.over_since or now
                self._told = self._hold = None
                return
            self.over_since = None
            if before and r.when - before.when < STALE and not (self._told and self._told[1] is not None):
                could, moved = (r.when - before.when if before.on else 0), r.at - before.at
                if moved < -JUMP / 2 or moved > could * 1.3 + JUMP:  # someone moved it. Now, as it may be loading there for a while
                    self._told = self._flip = None
                    return self._publish(r.at, self.now_at.on, when=r.when)
            if r.loading:
                if self._wanted():
                    self._loading = self._loading or now
                    if not self.waiting and now - self._loading > LOADING:
                        self.waiting = True
                        self.send({"do": "wait", "on": True})
                return
            self._loading = None
            if self.waiting:
                if self._told and self._told[1] is not None and now < self._told[3] and abs(r.at - self._told[1]) > FAR + now - self._told[2]:
                    return  # still on its way there
                self.waiting, self._told = False, None
                self._publish(r.at, self.now_at.on, done=False, when=r.when)
                return self._follow(False)
            if self._told:
                on, at, since, until = self._told
                right = r.when > since + 0.15 and r.on == on and (at is None or abs(r.at - at - (r.when - since if on else 0)) < 2.5)
                if not right and now < until:
                    return
                self._told = None
                if not right:  # it is what it is
                    if at is not None and r.on == on:
                        self.stuck()
                    self._publish(r.at, r.on, when=r.when)
                return
            if self._hold is not None:
                if now >= self._hold:
                    self._hold = None
                    self._tell(True)
                return
            if r.on != self._wanted():
                self._flip = self._flip or now
                if now - self._flip < FLICKER:
                    return
                self._flip = None
                self.theirs = self.theirs and not r.on  # the user would rather go on than wait
                return self._publish(r.at, r.on, when=r.when)
            self._flip = None
            if r.on:
                self._keep(r, now)

    def _by_hand(self, r: Reading):
        """The user has to go to the place: until then the other waits. Pressing play somewhere else brings the other there instead."""
        there = abs(r.at - self.now_at.at) < HERE
        if self._told and self.clock() < self._told[3] and r.on:
            return  # it is still pausing
        self._told = None
        if there or r.on:
            self._adrift = self.waiting = False
            self._publish(r.at, r.on or self.now_at.on, when=r.when)
            self._follow(False)

    def _keep(self, r: Reading, now: float):
        """It runs, and so does the other. How far out is it?"""
        off = r.at - self.place(r.when)
        if self._rate != 1.0 and (abs(off) < 0.1 or (off > 0) == (self._rate > 1)):
            self._steady()
        if abs(off) <= self.player.near:
            return
        if self.player.rates and abs(off) <= GENTLE:
            return self._steady(1.25 if off < 0 else 0.75)
        if now - self._fixed < BETWEEN:
            return
        self._fixed = now
        if off < 0:
            self._publish(r.at, True, done=False, when=r.when)
        elif off <= WAITS:
            self._hold = now + off
            self._told = None
            self.player.pause()
        elif self.player.movable:
            self._tell(True, self.place(now))
