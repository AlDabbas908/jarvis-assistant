"""One practical task at a time. Only the user moves the bookmark, starts a timer or resumes after an interruption."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta

from . import clock as times
from . import walk_words as words
from .actions import ActionError
from .conversation import unkept
from .page_look import Looker
from .personality import normalize
from .reminders import Reminder, say_length
from .walk_plan import HOB, TO, Problem, allergies, checked, kind, quantities, refusal, rendered, spoken, timer_name
from .walk_numbers import has_temperature
from .walk_sources import Sources, picture

QUIET = 600
MISSING = "I need ChatGPT or Claude signed in for a walkthrough, and I can't reach either just now."


def _length(minutes):
    return say_length(timedelta(minutes=minutes))


class Walk:
    def __init__(self, sources=None, reminders=None, path=None, now=datetime.now, clock=time.monotonic):
        self.sources, self.reminders, self.path, self.now, self.clock = sources, reminders, path, now, clock
        self.stage = self.pictures = None
        self.remembered = lambda: ""
        self.needs_name = lambda: False
        self.blocked = lambda: False
        self.here = lambda: True  # whether it is asked for at this computer
        self.tell = lambda text, check: None  # called in the background, with a last check before he speaks
        self.did = lambda *a, **kw: None
        self.log = lambda *a, **kw: None
        self._lock = threading.RLock()
        self.listening = threading.Event()  # also wakes the voice loop after a typed request
        self._job = self._turn = 0
        self._cancel = self._stopped = self._previous = None
        self._until = 0.0
        self._clear()
        self._load()

    def _clear(self):
        self.plan = None
        self.at, self.serves, self.units = -1, 0, {}
        self.day, self.due = "", {}
        self._warned = set()
        self.busy = self.paused = False
        self.listening.clear()
        self._photos = {}

    @property
    def on(self):
        return self.listening.is_set()

    @property
    def turn(self):
        """Only use a recording if it's still the same step and the same listener."""
        return self._turn, self.on

    def _today(self):
        return self.now().date().isoformat()

    def _place(self):
        return {"at": self.at, "serves": self.serves, "units": self.units.copy(), "paused": self.paused}

    def _bookmark(self):
        return {**self._place(), "day": self.day, "plan": self.plan, "due": self.due.copy(), "warned": sorted(self._warned),
                "verified": getattr(self.plan, "verified", [])}

    def _restore(self, mark):
        self.at, self.serves, self.units, self.paused = (mark[k] for k in ("at", "serves", "units", "paused"))
        if "plan" in mark:
            self._warned = {key for key in mark.get("warned", ()) if isinstance(key, str)}

    def _put_back(self, mark):
        self.plan, self.day, self.due = mark["plan"], mark["day"], mark["due"]
        self._restore(mark)

    def _load(self):
        if not self.path or not self.path.is_file():
            return
        try:
            if self.path.stat().st_size <= 150000:
                mark = json.loads(self.path.read_text(encoding="utf-8"))
                if mark["day"] == self._today():
                    self.plan = checked(mark["plan"], verified=mark.get("verified", []))
                    self._restore(mark)
                    self.day, self.due = mark["day"], mark["due"]
                    if (type(self.at) is int and -1 <= self.at < len(self.plan["steps"]) and type(self.serves) is int
                            and 0 <= self.serves <= 100 and bool(self.serves) == bool(self.plan["serves"]) and type(self.paused) is bool
                            and isinstance(self.units, dict) and all(u in TO.values() and k == kind(u) for k, u in self.units.items()) and isinstance(self.due, dict)
                            and all(k in {timer_name(s) for s in self.plan["steps"]} and isinstance(v, str) for k, v in self.due.items())):
                        return  # the place, never an open microphone
        except (ValueError, TypeError, KeyError, OSError, RecursionError):
            pass
        self.forget()

    def _save(self):
        if not self.path:
            return
        new = self.path.with_suffix(".tmp")
        try:
            if not self.plan:
                self.path.unlink(missing_ok=True)
                new.unlink(missing_ok=True)
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                new.write_text(json.dumps(self._bookmark(), ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            except OSError:
                new.unlink(missing_ok=True)
                raise
        except OSError:
            return " I couldn't save your place on disk." if self.plan else " I couldn't delete the saved place on disk."

    def _touch(self):
        self._until = self.clock() + QUIET
        self.listening.set()

    def interrupt(self):
        """Muted, a call, a lesson, a game, or ten quiet minutes. No automatic restart."""
        with self._lock:
            if self.on:
                self.listening.clear()
                self._turn += 1
                self._hide()

    def check(self):
        if not self.on:
            return
        if self.blocked():
            self.interrupt()
        elif self.clock() >= self._until:
            self.interrupt()
            turn = self.turn
            self.tell("I've paused the walkthrough. Say my name and ask where we were.", lambda: turn == self.turn and not self.blocked())
        elif self.due:
            self.refresh()

    def accepts(self, text):
        with self._lock:
            return self.on and words.short(text, self.plan["needed"] if self.plan else [], self.at == -1, self.paused)

    def ends(self, text):
        return self.on and normalize(text.replace("’", "'")) in words.END

    def _display(self, method, *args, **kw):
        """A disconnected display mustn't cost them the spoken step."""
        if self.stage:
            try:
                getattr(self.stage, method)(*args, **kw)
            except Exception:
                self.stage = None

    def _hide(self):
        self._display("forget_card", "walk")

    def forget(self):
        with self._lock:
            self._job += 1
            self._turn += 1
            self._clear()
            self._stopped = self._previous = None
            self._hide()
            trouble = self._save()
            if self._cancel:
                threading.Thread(target=self._cancel, daemon=True).start()
                self._cancel = None
            return trouble

    # ---------- in the background ----------
    def _begin(self, topic, here):
        if why := refusal(topic):
            self.log("walk_refused", reason="unsafe_request", repair=False)
            return why
        if self.blocked():
            return "Ask me again when we're free to start a walkthrough."
        if self.busy or self.on:
            return "We're in a walkthrough already. Say stop to leave it first."
        if not self.sources:
            self.log("walk_refused", reason="missing_model", repair=False)
            return MISSING
        # Leave the earlier bookmark on disk until the new one checks out.
        self._previous = self._bookmark() if self.plan and self.day == self._today() else None
        self._stopped = None
        self._clear()
        self._job += 1
        self._turn += 1
        self.busy = True
        self._touch()
        self.did("started a walkthrough", {"do": "walk", "job": self._job, "start": True}, kept=False, back="I've left that walkthrough.")
        threading.Thread(target=self._prepare, args=(self._job, topic, here), name="walkthrough", daemon=True).start()
        return "I'll get the steps ready."

    def _prepare(self, job, topic, here):
        def started(cancel):
            with self._lock:
                if job == self._job:
                    self._cancel = cancel
                    return
            cancel()

        plan, reason, repair = None, "lookup_failed", False
        try:
            plan = checked(self.sources.prepare(topic, here, started), topic)
        except Problem as e:
            said, reason, repair = str(e), e.reason, e.repaired
        except Exception as e:
            said = MISSING if getattr(e, "kind", "") in ("missing", "login") else "I couldn't get those steps ready. Try again later."
        with self._lock:
            if job != self._job:
                return
            if not plan:
                self.log("walk_refused", reason=reason, repair=repair)
            self.busy, self._cancel = False, None
            if plan:
                self._turn += 1
                self.plan, self.day, self.serves = plan, self._today(), plan["serves"]
                said = self._intro() + (self._save() or "")
            elif self._previous:
                self._put_back(self._previous)
                self._previous = None
                self._job += 1
            if not self.on or self.blocked():
                self.interrupt()
                return
            if plan:
                self._touch()
                self._show()
            else:
                self.listening.clear()
            turn = self._turn
        self.tell(unkept(spoken(said)), lambda: turn == self._turn and not self.blocked())

    def _advice(self, question):
        if why := refusal(question):
            return why
        if not self.sources:
            return MISSING
        turn = self._turn
        context = {"title": self.plan["title"], "needed": self._amounts(), "step": self._step(self.at) if self.at >= 0 else "Getting ready"}

        def ask():
            try:
                answer = self.sources.advise(question, context)
                check = allergies([{"name": answer, "tool": False}], self.remembered())
                if check:
                    answer = "That suggestion may involve something you're allergic to. I wouldn't use it."
            except Exception:
                answer = "I couldn't check that. I'll keep your place."
            self.tell(unkept(spoken(answer)), lambda: turn == self._turn and self.on and not self.blocked())
        threading.Thread(target=ask, name="walkthrough question", daemon=True).start()
        return "Let me check."

    # ---------- words and the card ----------
    def _amounts(self):
        return quantities(self.plan, self.serves, self.units)

    def _step(self, at, *, speaking=False):
        steps = self.plan["steps"]
        return rendered(steps[at], self._amounts(), self.units.get("degrees", ""), original=self.plan["serves"],
                        serves=self.serves, needed=self.plan["needed"], units=self.units, previous_heat=steps[at - 1]["heat"] if at else "",
                        warned=self._warned if speaking else None)

    def _allergy(self):
        return allergies(self.plan["needed"], self.remembered())

    def _about(self):
        return (f"For {self.serves}. " if self.serves else "") + f"About {_length(self.plan['minutes'])}."

    def _intro(self):
        check = self._allergy()
        ready = "I can't match your voice, so say my name before ready and each command." if self.needs_name() else "Say ready to start."
        return (check + " " if check else "") + f"{self.plan['title']}. {self._about()} You'll need {', '.join(self._amounts())}. {ready}"

    def _read(self, step=None):
        if self.at < 0:
            return self._intro()
        if step is None:
            step = self._step(self.at, speaking=True)
        text = f"Step {self.at + 1}. {step['say']}"
        if step["warning"]:
            text = f"{step['warning']} {text}"
        if step["minutes"]:
            text += " " + self._time(step)
        return text

    def _card(self):
        waiting, total = self.at < 0, len(self.plan["steps"])
        step = None if waiting else self._step(self.at)

        def glimpse(n):
            if not 0 <= n < total or waiting:
                return ""
            near = self._step(n)
            return (near["warning"] + " " if near["warning"] else "") + near["say"]

        return dict(title=self.plan["title"], text=unkept(self._read(step)), kind="walk", key="walk", private=True, at=self.at, total=total,
                    about="A private walkthrough", summary=self._about(), paused=self.paused, named=self.needs_name(), sources=self.plan["sources"],
                    needed=self._amounts() if waiting else [], warning=self._allergy() if waiting else step["warning"],
                    say=step["say"] if step else "", show=step["show"] if step else "", before=glimpse(self.at - 1), after=glimpse(self.at + 1),
                    timer=step["timer"] if step else "", wait=_length(step["minutes"]) if step and step["minutes"] else "", can_time=bool(self.reminders),
                    timers=[{"name": r.what, "due": r.due} for r in self._running()], photo=self._photos.get(self.at))

    def _show(self):
        if not self.stage or not self.plan or not self.on:
            return
        card = self._card()
        self._display("put_up", **card)
        self._display("change_card", "walk", QUIET)
        if self.stage and self.at >= 0 and self.pictures and self.at not in self._photos and self.plan["steps"][self.at]["picture"]:
            self._photos[self.at] = None
            threading.Thread(target=self._photo, args=(self._job, self.at, self._step(self.at)), name="walkthrough picture", daemon=True).start()

    def _photo(self, job, at, step):
        try:
            got = picture(self.pictures, step)
        except Exception:
            return
        with self._lock:
            if job == self._job and got:
                self._photos[at] = got
                if self.at == at and self.on and self.stage:
                    self._display("renew", "walk", photo=got)

    # ---------- the timers belong to reminders, including after "stop" ----------
    def _running(self):
        return [r for r in list(self.reminders.items) if r.kind == "timer" and self.due.get(r.what) == r.due] if self.reminders else []

    def _time(self, step):
        name = timer_name(step)
        running = next((r for r in self._running() if r.what == name), None)
        if running:
            return f"{say_length(times.elapsed(running.at, self.reminders.now())).capitalize()} left on the {running.what} timer."
        if not step["minutes"]:
            return "There's no wait for this step."
        return f"Allow {_length(step['minutes'])}." + (f" For a {name} timer, say start the timer." if self.reminders else "")

    def _timer(self, start):
        if not self.reminders:
            return "Timers aren't available here."
        step = self.plan["steps"][self.at] if self.at >= 0 else None
        name, running = timer_name(step) if step else "", self._running()
        current = next((r for r in running if r.what == name), None)
        if not start:
            if not current and len(running) > 1:
                return "There are several timers. Go back to the step you want to stop."
            chosen = current or (running[0] if running else None)
            if not chosen:
                return "No walkthrough timer is running."
            self.reminders.take_in([], lambda r: r is chosen)
            return f"{chosen.what.capitalize()} timer stopped."
        if not name:
            return "There's no wait for this step."
        if current:
            return self._time(step)
        now = self.reminders.now()
        timer = Reminder.timed(times.fixed(now, timedelta(minutes=step["minutes"])), "timer", name)
        said = self.reminders._set(timer, now)
        self.due[name] = timer.due
        return said

    def refresh(self):
        """An ordinary timer was cancelled or put back by undo."""
        with self._lock:
            if self.on and self.stage and self.plan:
                self._display("renew", "walk", timers=[{"name": r.what, "due": r.due} for r in self._running()])

    # ---------- what the user said ----------
    def _change(self, how, value):
        if how == "amount":
            which = words.ingredient(value, self.plan["needed"])
            if len(which) != 1:
                return "Which one do you mean?" if which else "That isn't on the list."
            i = which[0]
            return self._amounts()[i].capitalize() + "." if self.plan["needed"][i]["amount"] else "There's no amount given for that."
        if how == "advice":
            return self._advice(value)
        if how == "serves":
            if not self.serves:
                return "This one doesn't have servings."
            if not 1 <= value <= 100:
                return "How many people, between one and a hundred?"
            self.serves = value
            return f"For {value}. Times may change. " + ", ".join(self._amounts()) + "."
        group = kind(value)
        if value in ("C", "F"):
            if not any((s["heat"] and s["heat"] not in HOB) or has_temperature(s) for s in self.plan["steps"]):
                return "There's no temperature given."
            self.units[group] = value
            return "Temperatures in degrees " + ("Celsius." if value == "C" else "Fahrenheit.") + (" " + self._read() if self.at >= 0 else "")
        lead = "Cups are US cups. " if value == "cup" else ""
        if not any(kind(i["unit"]) == group for i in self.plan["needed"]):
            return lead + "There's nothing I can convert that way without guessing."
        self.units[group] = value
        return lead + "I'll keep weights and volumes separate. " + ", ".join(self._amounts()) + "."

    def _move(self, t):
        if t == "pause":
            self.paused = True
            return "Paused. Say carry on when you're ready."
        if t == "carry on" or t in words.RESUME:
            self.paused = False
            return self._read()
        if self.paused:
            return "We're paused. Say carry on when you're ready."
        if t == "how long":
            return self._about() if self.at < 0 else self._time(self.plan["steps"][self.at])
        if t in ("start the timer", "stop the timer"):
            return self._timer(t == "start the timer")
        if t == "repeat":
            return self._read()
        if self.at < 0:
            if t != "ready":
                return "Say ready to start."
            self.at = 0
        elif t == "back":
            self.at = max(0, self.at - 1)
        elif t in ("next", "what's next", "what is next"):
            if self.at == len(self.plan["steps"]) - 1:
                return "That's the last step. Say I'm done to finish."
            self.at += 1
        return self._read()

    def handle(self, text):
        if not self.on and not self.plan and not any(w in text.lower() for w in ("through", "step")):
            return None
        t = normalize(text.replace("’", "'"))
        start = words.request(text)
        with self._lock:
            if start:
                return self._begin(*start)
            if not self.on and not ((self.plan or self.busy) and (t in words.RESUME - {"where was i"} or t == "stop the walkthrough")):
                return None
            if t in words.END:
                return self.stop()
            if self.blocked():
                self.interrupt()
                return "I'll keep your place for later." if t in words.RESUME else None
            if self.busy:
                if t in words.RESUME or t == "ready":
                    self._touch()
                    return "I'm still getting the steps ready."
                return None
            if not self.plan:
                return None
            how, value = words.change(t)
            if not how and t not in words.RESUME | words.SIMPLE | {"ready"}:
                return None
            if self.day != self._today() and not self.on:
                self.forget()
                return "I only keep your place for the day."
            self.day = self._today()
            self._turn += 1
            self._touch()
            before = self._place()
            said = self._change(how, value) if how else self._move(t)
            if before != self._place():
                self.did("changed your walkthrough", {"do": "walk", "job": self._job, "was": before}, kept=False, back="I've put the walkthrough back as it was.")
            self._show()
            return unkept(said + (self._save() or ""))

    def stop(self):
        with self._lock:
            running = self._running()
            mark = self._bookmark() if self.plan else None
            previous = self._previous if self.busy else None
            trouble = self.forget()
            if previous:
                self._put_back(previous)
                trouble = self._save()
            if mark:
                self._stopped = mark
                self.did("stopped the walkthrough", {"do": "walk", "job": self._job}, kept=False, back="I've brought the walkthrough back.")
            left = (" Your timer is" if len(running) == 1 else " Your timers are") + " still running." if running else ""
            return "Walkthrough stopped." + left + (trouble or "")

    def undo(self, how):
        if not self.here():
            raise ActionError("Ask me to bring the walkthrough back at the computer it was on.")
        with self._lock:
            if how.get("start") and self._job == how["job"] and (self.plan or self.busy):
                previous = self._previous
                self.forget()
                if previous and previous["day"] == self._today():
                    self._put_back(previous)
                    self._save()
                return
            mark = self._stopped if "was" not in how else self._bookmark()
            if self._job != how["job"] or not mark or not mark["plan"] or mark["day"] != self._today():
                raise ActionError("That walkthrough has gone.")
            if self.blocked():
                raise ActionError("Ask me when we're free to resume the walkthrough.")
            self._put_back(mark)
            if "was" in how:
                self._restore(how["was"])
            self._stopped = None
            self._turn += 1
            self._touch()
            self._save()
            self._show()


def _equipment(brain):
    return brain.services.web, lambda: getattr(brain.aloud, "front", None), brain.pictures


def make_walk(cfg, brain, keep=True):
    section = cfg.raw.get("walk") or {}
    if not section.get("enabled", True):
        return None
    path = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_walk.json" if keep else None
    web, front, pictures = _equipment(brain)
    sources = Sources(web, front, section.get("model"), pages=Looker()) if web else None
    walk = Walk(sources, brain.reminders, path)

    def remembered():
        facts = [f.text for f in getattr(brain.memory, "facts", []) if not getattr(f, "until", "") or f.until >= walk._today()]
        if brain.notes:
            try:
                facts.append(brain.notes.text())
            except OSError:
                pass
        return "\n".join(facts)

    walk.here = lambda: not (brain.away_speaker or brain.on_schedule or brain.actions and brain.actions.last_moment.source == "computer")
    walk.remembered, walk.did = remembered, brain.deeds.did
    if getattr(brain, "log", None):
        walk.log = brain.log.write
    walk.pictures = pictures
    return walk
