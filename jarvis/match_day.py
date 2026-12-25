"""Follow one football match. Only the user's questions and a match still on can start a lookup.

The reader and the speaker never hold the lock. Stopping, hiding and forgetting must work while
the site is slow, or while another answer has the floor.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import match_words as words
from .conversation import unkept
from .match_events import changes, panel
from .match_words import Request
from .scoreboard import Match, Scoreboard

LIVE, HALF, EARLY = 25, 180, 900
OVER = ("final", "off")
SORRY = "I can't get the score just now."


def _next(game: Match, now: float) -> float:
    if game.phase == "before":
        return max(LIVE, min(EARLY, game.start - now)) if game.start else EARLY
    if game.phase in ("half", "delay"):
        return HALF
    return LIVE


class MatchDay:
    def __init__(self, path: Path | None = None, *, board=None, clock=time.time, user="sir"):
        self.path, self.clock, self.user = path, clock, user
        self.board = board or Scoreboard(clock)
        self.publish = lambda **data: None
        self.say = None
        self._lock, self._wake, self._stop = threading.RLock(), threading.Event(), threading.Event()
        self.watch = None
        self.quiet = self.hidden = False
        self.protected = {}  # the user's own names for the teams, or just a match reference
        self.game: Match | None = None
        self._point = {}
        self._due = self._leave = self._failed = self._revision = self._forgot = 0
        self._waiting = None
        self._held = False
        self._load()

    def _today(self):
        return datetime.fromtimestamp(self.clock()).date()

    def settings(self):
        """Just what the user changed. Minutes, goals and the like don't count for undo."""
        with self._lock:
            return {"watch": self.watch, "quiet": self.quiet, "hidden": self.hidden, "protected": dict(self.protected)}

    def _load(self):
        if not self.path or not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            now = self.clock()
            self.quiet = data.get("quiet") is True
            self.protected = {k: v for k, v in data.get("protected", {}).items() if v > now}
            w = data.get("watch")
            if w and w["until"] > now and isinstance(w["key"], str) and date.fromisoformat(w["day"]):
                self.watch, self.hidden = w, data.get("hidden") is True
                point = data.get("point") or {}
                last, seen, score = point.get("last"), point.get("seen"), point.get("score")
                if isinstance(last, list) and len(last) == 2 and isinstance(seen, list) and all(isinstance(k, str) for k in last + seen) and \
                        (score is None or isinstance(score, list) and len(score) == 2 and all(isinstance(n, int) for n in score)):
                    self._point = point
            else:
                self._save()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.watch, self._point = None, {}

    def _save(self):
        if not self.path:
            return
        try:
            if not self.kept():
                self.path.unlink(missing_ok=True)
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({**self.settings(), "point": self._point}), encoding="utf-8")
            new.replace(self.path)
        except OSError:
            print("(I couldn't save the football settings.)")

    def kept(self):
        return bool(self.watch or self.quiet or self.protected)

    def forget(self):
        with self._lock:
            self._forgot += 1
            self.protected, self.quiet, self._waiting = {}, False, None
            self._clear()
            self._changed()

    def undo_state(self):
        with self._lock:
            return {"settings": self.settings(), "turn": self._revision, "forgot": self._forgot}

    def restore(self, was, after):
        with self._lock:
            if self.settings() != after["settings"] or after["forgot"] != self._forgot:
                return False
            s = was["settings"]
            if s["watch"] and s["watch"]["until"] <= self.clock():
                return False
            if self.watch != s["watch"]:
                self._clear()
                self.watch = s["watch"]  # the worker checks it's still on before anything comes back up
            self.quiet, self.hidden, self.protected = s["quiet"], s["hidden"], dict(s["protected"])
            self._changed()
            return True

    def _clear(self):
        self.watch = self.game = None
        self._point, self._due, self._leave, self._failed = {}, 0, 0, 0
        self._held = self.hidden = False

    def _changed(self):
        self._revision += 1
        self._held = False
        self._save()
        self.publish(**self.shown())
        self._wake.set()

    def _blocks(self, game):
        return [k for k, until in self.protected.items() if until > self.clock() and (k == game.key or words.matches(game, k))]

    def shown(self):
        with self._lock:
            if not self.game or self.hidden or self._blocks(self.game) or not self.watch and self.clock() >= self._leave:
                return {}
            return panel(self.game, bool(self._failed))

    # ---------- what he was asked ----------
    def request(self, text: str) -> Request | None:
        if q := words.asked(text):
            return q
        waiting = self._waiting
        if waiting and self.clock() < waiting[0]:
            _, q, games = waiting
            if games and (game := words.choice(text, games)):
                return Request(q.kind, q.team, game.key)
            if not games and (team := words.named(text)):
                return Request(q.kind, team)

    def begin(self, text: str):
        """His question about which match or team is over once something else is asked: "the second one" is then about that."""
        if self._waiting and self.request(text) is None:
            self._waiting = None

    @staticmethod
    def lookup(q: Request) -> bool:
        return bool(q.team and q.kind in ("follow", "when", "score", "scorers"))

    def _ask(self, q, games):
        self._waiting = self.clock() + 75, q, games
        return unkept(words.which(games).rstrip("?")) + "?" if games else f"Which team, {self.user}?"

    def _read(self, day):
        try:
            games = self.board(day)
            if games is not None:
                return [replace(m, phase="before") if m.phase == "unknown" and m.start and m.start > self.clock() else m for m in games]
        except Exception:
            return None

    def _find(self, q, today):
        """Search locally by club. Don't carry on through the week if the site isn't answering."""
        utc = datetime.fromtimestamp(self.clock(), timezone.utc).date()
        days = [today] + ([utc] if utc < today else []) + [today + timedelta(days=i) for i in range(1, 5)]
        for day in days:
            rows = self._read(day)
            if rows is None:
                return None
            here, later = [], []
            for m in rows:
                if not words.matches(m, q.team):
                    continue
                on = m.local_day
                if q.kind == "when" and m.phase in OVER:
                    continue
                if on == today or m.phase in ("live", "half"):
                    here.append(m)
                elif on > today and m.phase not in OVER:
                    later.append(m)
            if here:
                return here
            if later:
                first = min(m.local_day for m in later)
                return [m for m in later if m.local_day == first]
        return []

    def handle(self, q: Request | str) -> str | None:
        if isinstance(q, str):
            q = self.request(q)
        if not q:
            return None
        today = self._today()
        with self._lock:
            previous, self._waiting = self._waiting, None
            if not self.lookup(q):
                return self._control(q, today)
            revision = self._revision
            if self.game and self.watch and not self._failed and q.kind in ("score", "scorers") and words.matches(self.game, q.team):
                self._held = False
                return self._take(q, self.game, today)
            if q.pick and previous:
                picked = next((m for m in previous[2] if m.key == q.pick), None)
                if picked:
                    return self._take(q, picked, today)
        games = self._find(q, today)
        with self._lock:
            if revision != self._revision or self._stop.is_set():
                return "I've left that alone."
            if games is None:
                return "I can't get the fixtures just now." if q.kind == "when" else SORRY
            if not games:
                return "I can't see a match for them today or in the next four days."
            if len(games) > 1:
                return self._ask(q, games)
            return self._take(q, games[0], today)

    def _control(self, q, today):
        game = self.game
        if q.kind in ("quiet", "calls"):
            self.quiet = q.kind == "quiet"
            self._changed()
            return "No calls. I'll leave the score up." if self.quiet else "I'll call out the goals."
        if q.kind == "protect":
            name = q.team or (game.key if game else self.watch["key"] if self.watch else "")
            if not name:
                return self._ask(q, [])
            until = datetime.combine(today + timedelta(days=1), datetime.min.time()).timestamp()
            if self.watch and (name == self.watch["key"] or game and words.matches(game, name)):
                until = max(until, self.watch["until"])
                name = self.watch["key"]
            self.protected[name] = until
            self._changed()
            return "No spoilers. I'll keep that match quiet and out of sight."
        if q.kind == "stop":
            if not self.watch or q.team and (not game or not words.matches(game, q.team)):
                return "I'm not following that match."
            self._clear()
            self._changed()
            return "I've stopped following the match."
        if q.kind == "hide":
            self.hidden = bool(game or self.watch)
            self._changed()
            return "Gone."
        if not game:
            if self.watch:
                return SORRY
            return self._ask(Request("score") if q.kind == "show" else q, [])
        if q.kind == "show":
            self.hidden = False
            for k in self._blocks(game):
                del self.protected[k]
            self._changed()
        elif self._blocks(game):
            return "I'm keeping that result quiet. Ask for the team by name when you're ready."
        if self._failed:
            return SORRY
        self._held = False
        return unkept((words.scorers if q.kind == "scorers" else words.score)(game, today))

    def _take(self, q, game, today):
        if q.kind == "when" or game.local_day > today:
            when = words.kickoff(game, today)
            return unkept(("Nothing today. " if q.kind != "when" else "") + when)
        blocked = self._blocks(game)
        if blocked and q.kind == "follow":
            return "I'm keeping that match out of sight. Ask for the score when you're ready."
        if blocked:
            for k in blocked:
                del self.protected[k]
            self._changed()
        if q.kind != "follow" or game.phase in OVER:
            return unkept((words.scorers if q.kind == "scorers" else words.score)(game, today))
        now = self.clock()
        if not self.watch or self.watch["key"] != game.key:
            self._clear()
            self.watch = {"key": game.key, "day": game.day.isoformat(), "until": max(now, game.start or now) + 6 * 3600}
        self.hidden = False
        self.game = game
        self._point, _, _ = changes(game, self._point, today)
        self._failed = int(game.missing_score)
        self._due = now + _next(game, now)
        self._changed()
        if game.phase == "before":
            return unkept(f"{words.kickoff(game, today)} I'll follow it from kick-off.")
        if self._failed:
            return "I'm following it but I can't get the score yet."
        return unkept(f"I'm following it, {self.user}. {words.score(game, today)}")

    # ---------- the live match ----------
    def _can_say(self, game, revision):
        with self._lock:
            return not (self._stop.is_set() or self.quiet or self._revision != revision or self.game is not game or
                        (self._blocks(game) if game else self.protected))

    def _call(self, line, game, revision):
        if line and self.say and self._can_say(game, revision):
            now = self.clock()
            said = self.say(unkept(line), lambda: self._can_say(game, revision) and self.clock() - now < 35)
            with self._lock:
                if self._can_say(game, revision):
                    self._held = said is False and not self._failed

    def step(self):
        """One look if due. On coming back give the score, never a backlog of goals."""
        with self._lock:
            now, watch = self.clock(), self.watch
            if any(v <= now for v in self.protected.values()):
                self.protected = {k: v for k, v in self.protected.items() if v > now}
                self._save()
            if watch and watch["until"] <= now or self._leave and now >= self._leave:
                self._clear()
                self._changed()
                return
            look = watch and now >= self._due
            if look:
                due, self._due = self._due, now + LIVE
            elif self._held and self.game:
                game, revision = self.game, self._revision
            else:
                return
        if not look:  # free to speak again, even at half or full time when there isn't another look due
            return self._call(words.score(game, self._today()), game, revision)
        rows = self._read(date.fromisoformat(watch["day"]))
        game = next((m for m in rows or () if m.key == watch["key"]), None)
        with self._lock:
            if watch is not self.watch or self._stop.is_set():
                return
            now = self.clock()
            if not game or game.missing_score and game.phase not in OVER:
                self._failed += 1
                base = _next(self.game, now) if self.game else LIVE
                self._due = now + max(base, min(300, LIVE * self._failed))
                if self._failed > 1:
                    return
                line, lit, game = SORRY, [], self.game
            else:
                gap = bool(self._failed or not self.game or now - due > 35)
                before = self._point
                self._point, line, lit = changes(game, before, self._today(), gap)
                if self._held or self._failed and not line:
                    line = words.score(game, self._today())
                self.game, self._failed = game, 0
                if game.phase in OVER:
                    self.watch, self._point, self._leave = None, {}, now + 90
                else:
                    self._due = now + _next(game, now)
                if self._point != before or not self.watch:
                    self._save()
            view = self.shown()
            if view and lit:
                view["goal"] = lit
            self.publish(**view)
            revision = self._revision
        self._call(line, game, revision)

    def run(self):
        threading.Thread(target=self._run, name="match-day", daemon=True).start()

    def close(self):
        self._stop.set()
        self._wake.set()

    def _run(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                self.step()
                with self._lock:
                    due = self._due if self.watch else self._leave or min(self.protected.values(), default=0)
                    if self._held:
                        due = min(due, self.clock() + 10)
                if self._stop.is_set():
                    break
                self._wake.wait(max(1, due - self.clock()) if due else None)
            except Exception:  # one bad reply or a voice that failed shouldn't end the watch
                self._wake.wait(LIVE)
