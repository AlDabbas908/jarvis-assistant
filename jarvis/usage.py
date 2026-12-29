"""The plans' own meters, and optional daily shares of what they say is left."""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

from . import study_store

CHATGPT, CLAUDE = "ChatGPT", "Claude"


@dataclass
class Meter:
    kind: str                       # "session" (a few hours), "weekly_all", or the service's own name
    percent: float
    resets_at: float | None = None  # unix time
    model: str = ""                 # set when the meter is for one model family only, e.g. "Opus"

    def now(self) -> float:
        """Percent used, or 0 once the window has started again."""
        return 0.0 if self.resets_at and self.resets_at <= time.time() else self.percent

    def covers(self, model: str) -> bool:
        return not self.model or self.model.lower() in model.lower()


def percentage(value) -> float | None:
    try:
        n = float(value)
        if not isinstance(value, bool) and 0 <= n <= 100:
            return n
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def codex_meters(reply: dict) -> list[Meter]:
    """Meters from the app server's account/rateLimits/read."""
    limits = reply.get("rateLimits") or {}
    out = []
    for name in ("primary", "secondary"):
        w = limits.get(name)
        if w and (used := percentage(w.get("usedPercent"))) is not None:
            days = (w.get("windowDurationMins") or 0) / 1440
            out.append(Meter("weekly_all" if days >= 6 else "session", used, w.get("resetsAt")))
    if out and reply.get("ordinaryUsageAllowed") is False:
        max(out, key=lambda m: m.percent).percent = 100.0
    return out


# A date is inclusive. A reset is an instant, exclusive. Never divide seconds by 86400:
# a local day can have 23 or 25 hours, and a reset at midnight doesn't buy another day.
def _last(reset: float, now: datetime) -> date:
    return (datetime.fromtimestamp(reset, now.tzinfo) - timedelta(microseconds=1)).date()


def _percent(n: float) -> str:
    return "less than 0.1%" if 0 < n < 0.1 else f"{round(n, 1):g}%"


@dataclass
class Goal:
    until: str                    # ISO local date, or "" for "until it resets"
    kind: str = ""
    reset: float | None = None
    day: str = ""
    opening: float = 0            # remaining at the start of this day's share
    left: float = 0               # last observation, including spending outside Jarvis
    morning: str = ""
    warned: bool = False
    began: int = 0                # local minute when this share started

    def over(self, now: datetime) -> bool:
        if self.until:
            return now.date() > date.fromisoformat(self.until)
        return self.reset is not None and now.timestamp() >= self.reset

    def update(self, meter: Meter, now: datetime):
        today, left = now.date().isoformat(), 100 - meter.percent
        # A new window or a correction upwards is fresh headroom, never negative spending.
        if self.kind != meter.kind or self.reset != meter.resets_at or left > self.left:
            self.opening, self.began = left, now.hour * 60 + now.minute
        elif self.day != today:
            self.opening, self.began = self.left, 0
        self.kind, self.reset, self.day, self.left = meter.kind, meter.resets_at, today, left

    def share(self, now: datetime) -> float:
        end = date.fromisoformat(self.until) if self.until else date.max
        if self.reset:
            end = min(end, _last(self.reset, now))
        return self.opening / max(1, (end - now.date()).days + 1)

    def short(self, now: datetime) -> bool:
        return self.left <= 10 or self.opening - self.left >= self.share(now)

    def progress(self, now: datetime) -> str:
        share, spent = self.share(now), self.opening - self.left
        if not self.left:
            return "There's nothing left."
        if spent >= share:
            return "Today's share is used up."
        minute = now.hour * 60 + now.minute
        end = datetime.fromtimestamp(self.reset, now.tzinfo) if self.reset else None
        finish = end.hour * 60 + end.minute if end and end.date() == now.date() else 1440
        ahead = share * max(0, minute - self.began) / max(1, finish - self.began) - spent
        pace = "You're on track" if abs(ahead) < share / 10 else "You're a little ahead" if ahead > 0 else "You're using it a little fast"
        left = f", with {_percent(share - spent)} still to use today" if spent else ""
        return f"{pace}. Today's share is {_percent(share)} of the plan{left}."


_SERVICE = r"(?:chat ?gpt|claude)"
_BOTH = rf"(?:both(?: (?:my )?plans)?|{_SERVICE} and {_SERVICE})"
_WHICH = rf"(?:{_BOTH}|{_SERVICE})"
_THING = r"(?:usage|allowance|plans?)"
_START = re.compile(rf"make (?:my )?(?:(?P<which>{_WHICH})(?:'s)?(?: {_THING})?|{_THING}) last"
                    rf"(?: (?:on|for) (?P<on>{_WHICH}))? (?:until|till|through|to) (?P<end>.+?)(?: (?:on|for) (?P<also>{_WHICH}))?")
_RESET = re.compile(r"(?:(?:it|they|my plan|the plan) )?(?:(?:my|the|its) )?(?:next )?resets?")
_STOP = re.compile(rf"use (?:it|them|(?:my )?(?P<which>{_WHICH})(?: {_THING})?|my {_THING}) normally again")
_STATUS = re.compile(rf"(?:how(?:'s| is) (?:my )?(?:(?P<which>{_SERVICE}) )?(?:usage|allowance|usage plan|daily share) (?:going|doing|holding up|looking)|"
                     r"how (?:am i|are we) doing (?:on|with) (?:my |the )?(?:usage|allowance|daily share)|how much of today's share (?:is left|have i used))")


def _names(named: str | None, default) -> list[str]:
    if not named:
        return list(default)
    if re.fullmatch(_BOTH, named):
        return [CHATGPT, CLAUDE]
    return [CLAUDE if named == "claude" else CHATGPT]


class Pacing:
    """Only dates, balances, notices and a few comparable meter changes survive a restart.
    Always read again before quoting figures. A saved balance is a baseline, not a live reading."""

    def __init__(self, path: Path | None = None, now=datetime.now, *, enabled=True):
        self.enabled = enabled
        self.path, self.now = path, now
        self._lock = threading.RLock()
        self._original = None
        self.goals: dict[str, Goal] = {}
        self.costs: dict[str, list[float]] = {}
        self._measuring = {}    # service -> thread measuring it, or None after an overlap
        self._job = threading.local()
        self._busy = Counter()
        self._used = set()      # which of the possible plans actually took a call
        self.current: dict[str, list[Meter]] = {}
        self.signed_out = set()  # only an explicit login error, never inferred from a missing meter
        if path and path.exists():
            try:
                self._original = path.read_bytes()
                data = json.loads(self._original)
                for name, fields in data.get("goals", {}).items():
                    goal = Goal(**fields)
                    if name not in (CHATGPT, CLAUDE) or not (goal.until or goal.reset) or goal.over(now()):
                        continue
                    if goal.reset is not None:
                        _last(goal.reset, now())
                    if not 0 <= goal.began < 1440 or not 0 <= goal.left <= goal.opening <= 100:
                        continue
                    self.goals[name] = goal
                self.costs = {k: [float(n) for n in v[-5:] if percentage(n)] for k, v in data.get("costs", {}).items() if isinstance(v, list)}
            except (AttributeError, OSError, ValueError, TypeError, OverflowError):
                print("[usage] Couldn't read the daily shares.")

    def _save(self) -> bool:
        if self.path:
            data = {"goals": {k: asdict(g) for k, g in self.goals.items()}, "costs": self.costs}
            try:
                self._original = study_store.save(self.path, self._original, data)
            except OSError:
                print("[usage] Couldn't save the daily shares.")
                return False
        return True

    def wipe(self):
        with self._lock:
            self._measuring.clear()
            self._used.clear()
            self.goals.clear()
            self.costs.clear()
            self.current.clear()
            self.signed_out.clear()
            if self.path:
                self.path.unlink(missing_ok=True)
                self._original = None

    def names(self) -> list[str]:
        with self._lock:
            return list(self.goals) if self.active() else []

    def active(self, service: str = "") -> bool:
        with self._lock:
            if not self.enabled or not self.goals:
                return False
            now = self.now()
            expired = [s for s, goal in self.goals.items() if goal.over(now)]
            for s in expired:
                del self.goals[s]
                self.current.pop(s, None)
            if expired:
                self._save()
            return service in self.goals if service else bool(self.goals)

    def observe(self, name: str, meters: list[Meter], *, signed_out=False):
        """Take the weekly balance where available. A short session is a separate limit, never added to it."""
        with self._lock:
            if not self.active(name):
                return
            now, goal = self.now(), self.goals[name]
            if signed_out:
                self.signed_out.add(name)
            else:
                self.signed_out.discard(name)
            fresh = []
            for m in meters:
                if m.model or m.kind not in ("weekly_all", "session") or (used := percentage(m.percent)) is None:
                    continue
                if m.resets_at is not None:
                    try:
                        _last(m.resets_at, now)
                        if m.resets_at <= now.timestamp():
                            continue
                    except (OSError, TypeError, ValueError, OverflowError):
                        continue
                fresh.append(Meter(m.kind, used, m.resets_at))
            fresh.sort(key=lambda m: (m.kind != "weekly_all", -m.percent))
            self.current[name] = fresh
            if not fresh:
                return
            m = fresh[0]
            # A corrected reset time alone needn't mean a fresh window. A new
            # deadline *and* a replenished balance mark an early reset.
            if (not goal.until and goal.reset and goal.kind == m.kind and m.resets_at
                    and abs(goal.reset - m.resets_at) > 1 and 100 - m.percent > goal.left):
                del self.goals[name]
                self.current.pop(name, None)
                self._save()
                return
            if not goal.until and goal.reset and not m.resets_at:
                self.current[name] = []
                return
            if goal.kind == "weekly_all" and m.kind != goal.kind:
                return  # the weekly figure went missing, not a new weekly allowance
            before = asdict(goal)
            goal.update(m, now)
            if asdict(goal) != before:
                self._save()

    def _meter(self, name: str) -> Meter | None:
        meters = self.current.get(name)
        if meters and self.active(name) and meters[0].kind == self.goals[name].kind:
            m = meters[0]
            if not m.resets_at or m.resets_at > self.now().timestamp():
                return m
        return None

    def _status(self, name: str) -> str:
        now, goal = self.now(), self.goals[name]
        parts = []
        for m in self.current.get(name, []):
            if m.resets_at and m.resets_at <= now.timestamp():
                continue
            at = datetime.fromtimestamp(m.resets_at, now.tzinfo) if m.resets_at else None
            when = f"resets {at:%A} at {at:%H:%M}" if at else "reset time unknown"
            parts.append(f"{_percent(100 - m.percent)} left {'this week' if m.kind == 'weekly_all' else 'this session'}, {when}.")
        if name in self.signed_out:
            parts.append("You're signed out, so I can't read the balance or reset.")
        elif not self._meter(name):
            parts.append("I can't read the weekly balance." if parts else "I can't read the balance or reset just now.")
        else:
            parts.append(goal.progress(now))
        through = f" through {date.fromisoformat(goal.until):%A}" if goal.until else " until reset"
        return f"{name}{through}, " + " ".join(parts)

    def report(self, names, *, automatic=False) -> str:
        """One morning update and one shortage notice. Combine them when both are due."""
        with self._lock:
            now, lines, changed = self.now(), [], False
            today = now.date().isoformat()
            for name in names:
                if not self.active(name):
                    continue
                g = self.goals[name]
                morning = 7 <= now.hour < 12 and g.morning != today
                short = not g.warned and bool(self._meter(name)) and (g.short(now) or any(m.percent >= 100 for m in self.current[name]))
                if automatic and not (morning or short):
                    continue
                if morning:
                    g.morning = today
                if short:
                    g.warned = True
                changed |= morning or short
                lines.append(("Running short. " if short else "") + self._status(name))
            if changed:
                self._save()
            return " ".join(lines)

    def handle(self, text: str, available: list[str], refresh) -> str | None:
        if not self.enabled:
            return None
        t = re.sub(r"^(?:(?:could you|can you|please) )+| please$", "", text)
        if t.endswith(" last"):
            t += " until the next reset"
        start, stop, status = _START.fullmatch(t), _STOP.fullmatch(t), _STATUS.fullmatch(t)
        if not (start or stop or status):
            return None
        if stop:
            with self._lock:
                for s in _names(stop["which"], self.goals):
                    self.goals.pop(s, None)
                    self.current.pop(s, None)
                return "I'll use it normally again." if self._save() else "I'll use it normally until I restart. I couldn't save that change."
        until = None
        if start and not _RESET.fullmatch(start["end"]):
            from .trips import _DAY, _WD, _day

            end = start["end"]
            if not re.fullmatch(_DAY, end):
                return None
            # For a deadline, the unqualified name includes today.
            until = _day("this " + end if re.fullmatch(_WD, end) else end, self.now().date())
            if not until:
                return "I couldn't tell which day that was."
        named = (start["which"] or start["on"] or start["also"]) if start else status["which"]
        wanted = _names(named, available if start else self.names())
        names = [n for n in wanted if n in available]
        lines = [f"{n} isn't set up here." for n in wanted if n not in available]
        if start and names:
            with self._lock:
                for s in names:
                    self.goals[s] = Goal(until.isoformat() if until else "")
                    self.current.pop(s, None)

        if names:
            refresh(names)
        if start:
            with self._lock:
                for s in names:
                    if not until and s in self.goals and not self.goals[s].reset:
                        del self.goals[s]
                        reason = f"You're signed out of {s}" if s in self.signed_out else f"I don't know when {s} resets"
                        lines.append(f"{reason}, so I can't set that deadline.")
                started = [s for s in names if s in self.goals]
                if started:
                    lines.append(f"I'll pace {' and '.join(started)} " + (f"through {until:%A}, {until.day} {until:%B}." if until else "until the next reset."))
                if not self._save():
                    lines.append("I couldn't save that for a restart.")
        lines.append(self.report(names))
        if start and any(self.active(s) for s in names):
            lines.append("I'll leave safety checks, sending, money and marking schoolwork at full strength.")
        return " ".join(filter(None, lines)) or "I'm using your plans normally."

    def warning(self, name: str, job: str) -> str:
        with self._lock:
            if not self.active(name):
                return ""
            g, m = self.goals[name], self._meter(name)
            if m and (not g.left or any(x.percent >= 100 for x in self.current[name])):
                return f"There's nothing left on one of your {name} limits. I can't estimate a share of that."
            samples = self.costs.get(f"{name}/{job}/{m.kind}") if m else None
            if not samples:
                missing = f"I can't read your {name} balance. " if not m else ""
                return missing + f"I don't know yet how much of your {name} plan that will take."
            end = date.fromisoformat(g.until) if g.until else None
            when = "until the reset" if not end or g.reset and _last(g.reset, self.now()) < end else f"through {end:%A}"
            fraction = median(samples) / g.left
            amount = "a tenth" if 0.095 <= fraction < 0.105 else _percent(100 * fraction)
            left_today = g.share(self.now()) - (g.opening - g.left)
            over = " That's over today's remaining share." if median(samples) > left_today else ""
            return f"Going by earlier jobs like this, that takes about {amount} of your remaining {name} allowance {when}.{over}"

    @contextmanager
    def using(self, name: str):
        """Only credit a job with a change on a plan it used by itself."""
        with self._lock:
            self._busy[name] += 1
            if name in self._measuring:
                if self._measuring[name] == threading.get_ident():
                    self._used.add(name)
                else:
                    self._measuring[name] = None
        try:
            yield
        finally:
            with self._lock:
                self._busy[name] -= 1

    def measuring(self, name: str) -> bool:
        return name in getattr(self._job, "plans", ())

    def approved_web(self) -> str:
        return getattr(self._job, "web", "")

    @contextmanager
    def measure(self, names, kind, refresh, done=lambda: True, *, web=""):
        """Compare fresh readings bracketing a completed job. No prompt or result is kept."""
        names = [s for s in names if self.active(s)]
        if not names and not web:
            yield
            return
        thread = threading.get_ident()
        old_web, self._job.web = self.approved_web(), web
        previous, self._job.plans = getattr(self._job, "plans", ()), names
        with self._lock:
            owned = [s for s in names if s not in self._measuring]
            for s in names:
                self._measuring[s] = thread if s in owned and not self._busy[s] else None
        try:
            if owned:
                refresh(owned)
            with self._lock:
                before = {s: m for s in owned if (m := self._meter(s))}
            yield
            if before and done():
                refresh(owned)
                with self._lock:
                    for s, old in before.items():
                        if self._measuring.get(s) == thread and s in self._used and (new := self._meter(s)):
                            self.record(s, kind, old, new)
        finally:
            self._job.plans, self._job.web = previous, old_web
            with self._lock:
                for s in owned:
                    self._measuring.pop(s, None)
                    self._used.discard(s)

    def record(self, name: str, job: str, before: Meter, after: Meter):
        """Never infer a price across a reset, from a missing figure or a rounded zero."""
        with self._lock:
            if not self.active(name) or not before.resets_at or before.resets_at != after.resets_at or before.kind != after.kind:
                return
            spent = after.percent - before.percent
            if 0 < spent <= 100 and after.resets_at > self.now().timestamp():
                key = f"{name}/{job}/{before.kind}"
                self.costs[key] = [*self.costs.get(key, []), spent][-5:]
                self._save()


# Only the user's own yes can start these. The job stays with the part of Jarvis
# that knows how to run it (and what else, such as sending, still needs a yes).
ABOUT = "Whether to use some of the plan for a large job"


class BigJobs:
    def __init__(self, brain):
        self.brain = brain
        self.services = brain.services
        self.pacing = brain.services.pacing
        self._approved = threading.local()

    def attach(self):
        b = self.brain
        for worker in (b.research, b.legion, b.deals, b.vault_maker, b.maker, b.errands, b.podcasts, b.skills, b.plugins):
            if worker:
                worker.budget = self

    def plans(self, worker) -> list[str]:
        if not self.pacing.active():
            return []
        if worker.NAME in ("research", "deals"):
            return [worker.plan()]
        if worker.NAME == "errand":
            # Its steps aren't planned yet. Warn for either plan it could use, including a fallback.
            return worker._could({"uses": []})
        if worker.NAME in ("skills", "plugins"):
            return [worker.SERVICE]
        # Files, podcasts and the Legion can use different plans for research and writing.
        return self.services.available()

    def ask(self, worker, run, why="") -> str:
        if getattr(self._approved, "worker", None) is worker:
            return ""
        return self.confirm(self.plans(worker), worker.NAME, run, why, worker)

    def confirm(self, names, kind, run, why="", worker=None) -> str:
        affected = [s for s in names if self.pacing.active(s)]
        if not affected:
            return ""
        b, a = self.brain, self.brain.actions
        if not a or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in:
            return "I'm saving your usage. I need you to ask me directly before I start that job."
        if a.awaiting() and not a.pending.parked:
            return "I haven't started that job. Please ask again once the earlier question is settled."
        self.services.refresh(affected)
        cost = " ".join(self.pacing.warning(s, kind) for s in affected)
        if not cost:
            return ""

        def yes():
            self._approved.worker = worker
            self._approved.web = names[0] if worker and worker.NAME in ("research", "deals") else ""
            try:
                return run()
            finally:
                self._approved.worker, self._approved.web = None, ""

        # The original usage threshold can be based on an older reading.
        # Preserve the daily count, but never repeat a cached percentage.
        question = f"{why}. {cost}" if why and "percent" not in why else cost
        return a._ask(f"{question} Shall I go ahead?", yes, about=ABOUT, themselves=True)

    def approved(self, worker) -> dict:
        """Keep the plan the user agreed to, even if the queue runs much later."""
        if getattr(self._approved, "worker", None) is worker and self._approved.web:
            return {"approved_plan": self._approved.web}
        return {}

    def run(self, worker, job):
        web = job.get("approved_plan", "") if worker.NAME in ("research", "deals") else ""
        names = [web] if web else self.plans(worker)
        # A queued errand can change plans. Only measure one that finished on the plan it started on.
        errand = worker.pick(job) if names and worker.NAME == "errand" else None
        if errand:
            names = [errand]

        def completed():
            return job.get("state") == "done" and (not errand or job.get("on") == errand)

        direct = names and worker.NAME in ("skills", "plugins", "errand")
        with self.pacing.measure(names, worker.NAME, self.services.refresh, completed, web=web):
            with self.pacing.using(names[0]) if direct else nullcontext():
                worker._do(job)
