"""For deeds.py: how each kind of thing is taken back, and what is watched for changes.

KEPT are the things kept on this PC. Each can be read as plain data, told apart before and after a request, and put back.
HOW has one function for each `do`: it takes the thing back, may return what to say, and raises ActionError (speakable) if
it can't, having changed nothing. Each looks first whether things are still as he left them.
"""
from __future__ import annotations

import copy
import os
import re
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import clock, deed_changes, deed_files
from .actions.noted import _and, _on, _short
from .actions.pc import ActionError
from .conversation import unkept
from .ia_plan import ticks
from .mac import IS_MAC
from .media_jobs import undo_edit
from .skills import spoken

CHANGED = "It has changed since, so I've left it as it is."


class Kept:
    """name: also the `do` of its deeds. unless: deeds that already cover a change to it. kept: whether `how` may be written down."""
    name, unless, kept = "", frozenset(), True

    def read(self, brain) -> dict | None:
        """What is there now, or None if this part of Jarvis isn't on."""

    def told(self, before: dict, after: dict, now: datetime):
        """(what was done, how, what to say once it is taken back) for each change."""

    def undo(self, brain, how: dict) -> str | None:
        """Put it back."""


class Keyed(Kept):
    """Things with a name each. how: {"key", "was", "now"}, either of them None if it wasn't there."""

    def told(self, before, after, now):
        for key in dict.fromkeys([*before, *after]):
            was, is_ = before.get(key), after.get(key)
            if was != is_:
                what, back = self.words(key, was, is_)
                yield what, {"key": key, "was": was, "now": is_}, back

    def words(self, key, was, now) -> tuple[str, str]:
        raise NotImplementedError

    def undo(self, brain, how):
        if self.same(self.read(brain).get(how["key"]), how["now"]) is False:
            raise ActionError(CHANGED)
        return self.write(brain, how["key"], copy.deepcopy(how["was"]))

    @staticmethod
    def same(now, left) -> bool:
        return now == left

    def write(self, brain, key: str, value):
        raise NotImplementedError


class ReminderList(Kept):
    name = "reminders"
    KINDS = ("timer", "alarm", "reminder", "power")

    def read(self, brain):
        if not brain.reminders:
            return None
        return {f"{r.kind}|{r.instant or r.due}|{r.what}": asdict(r) for r in list(brain.reminders.items) if r.kind in self.KINDS}

    def told(self, before, after, now):
        def at(r):
            return clock.read(r.get("instant") or r["due"])

        added = [after[k] for k in after if k not in before]
        gone = [before[k] for k in before if k not in after and at(before[k]).timestamp() > now.timestamp()]  # not one that just went off
        for new in list(added):
            old = next((r for r in gone if r["kind"] == new["kind"] and (r["what"] == new["what"] or r["kind"] == "power")), None)
            if old:
                added.remove(new)
                gone.remove(old)
                to = lambda r: re.sub(r"^(?:at|on) ", "", _on(at(r), now))
                yield f"moved {self._name(new, 'your')} to {to(new)}", {"off": [new], "on": [old]}, f"{_cap(self._name(old, 'your'))} is back to {to(old)}."
        for r in added:
            due = at(r)
            if r["kind"] == "power":
                yield f"set the PC to {_lower(r['what']).replace(' the PC', '').replace('put to', 'go to')} {_on(due, now)}", {"off": [r], "on": []}, "The PC stays on."
            else:
                left = max(1, round(clock.elapsed(due, now).total_seconds() / 60))
                yield f"set {self._name(r)} {_on(due, now) if r['kind'] != 'timer' else f'for {left} minute' + 's' * (left > 1)}", {"off": [r], "on": []}, f"{_cap(self._name(r, 'your'))} is gone."
        if len(gone) > 1:
            yield f"cancelled {len(gone)} reminders and timers", {"off": [], "on": gone}, f"All {len(gone)} are back."
        for r in gone if len(gone) == 1 else []:
            yield f"cancelled {self._name(r, 'your')}", {"off": [], "on": [r]}, f"{_cap(self._name(r, 'your'))} is set again, {_on(at(r), now)}."

    @staticmethod
    def _name(r: dict, whose: str = "a") -> str:
        what, kind = "film" if r["kind"] == "alarm" and r["what"] else r["what"], r["kind"]
        if kind == "power":
            return f"the {what.split()[0].lower() if not what.startswith('Shut') else 'shutdown'}"
        if kind != "reminder":
            word = f"{what + ' ' if what else ''}{kind}"
            return f"{'an' if whose == 'a' and word[0] in 'aeiou' else whose} {word}"
        if not what:
            return f"{whose} reminder"
        return f"{whose} reminder {what}" if what.startswith("about ") else f"{whose} reminder, {what}," if re.match(r"(?:you|the|that|your)\b", what) else f"{whose} reminder to {what}"

    def undo(self, brain, how):
        from .reminders import Reminder

        r, now = brain.reminders, brain.reminders.now()
        back = [Reminder(**x) for x in how["on"]]
        if any(x.order() <= now.timestamp() for x in back):
            raise ActionError("Its time has passed already, so there's nothing to put back.")
        with r._lock:
            remaining = list(r.items)
            for expected in how["off"]:
                matches = [i for i, x in enumerate(remaining) if asdict(x) == expected]
                if not matches:
                    raise ActionError("That one has gone off, changed since or been cancelled already.")
                if len(matches) != 1:
                    raise ActionError(CHANGED)
                remaining.pop(matches[0])
            if any(x in remaining for x in back):
                raise ActionError(CHANGED)
            r.items = sorted([*remaining, *back], key=Reminder.order)
            r._save()
        r._changed.set()
        if getattr(brain, "walk", None):
            brain.walk.refresh()


class TripList(Keyed):
    name = "trip"
    WHAT = ("place", "start", "end", "items")

    def read(self, brain):
        return {t["id"]: copy.deepcopy(t) for t in brain.trips.trips} if brain.trips else None

    def told(self, before, after, now):
        plain = lambda t: {k: t[k] for k in self.WHAT} if t else None  # the rest is his own bookkeeping
        same = {k for k in before if k in after and plain(before[k]) == plain(after[k])}
        return super().told({k: v for k, v in before.items() if k not in same}, {k: v for k, v in after.items() if k not in same}, now)

    def words(self, key, was, now):
        t = now or was
        if not was:
            return f"saved your trip to {t['place']}", f"The trip to {t['place']} is off my list."
        if not now:
            return f"called off your trip to {t['place']}", f"Your trip to {t['place']} is back, list and all."
        if (was["place"], was["start"], was["end"]) != (now["place"], now["start"], now["end"]):
            return f"changed the dates of your trip to {t['place']}", f"{t['place']} is back to the dates it had."
        return f"changed the packing list for {t['place']}", f"The packing list for {t['place']} is how it was."

    def same(self, now, left):
        if left is None or now is None:
            return now is left
        return all(now[k] == left[k] for k in self.WHAT)

    def write(self, brain, key, value):
        trips = brain.trips
        with trips._lock:
            at = next((i for i, t in enumerate(trips.trips) if t["id"] == key), len(trips.trips))
            trips.trips[at:at + 1] = [value] if value else []
        trips._save()
        trips._sync()


class MissionList(Keyed):
    """The board fills itself, so only what the user decided about one counts: that it is there, and its budget."""
    name = "mission"

    def read(self, brain):
        return {m["id"]: copy.deepcopy(m) for m in brain.missions.missions} if getattr(brain, "missions", None) else None

    def told(self, before, after, now):
        for key, was in before.items():
            is_, name = after.get(key), was["name"] or "your mission"
            if is_ is None and was["state"] in ("planning", "asking") and not was["before"]:
                continue  # called off before it began, which is told of the job itself
            if is_ is None:
                yield f"deleted {name}", {"key": key, "was": was, "now": None}, f"{name} is back. I've stopped working on it, so tell me if I should go on."
            elif not self.same(was, is_) and is_.get("limit_theirs"):
                yield f"changed the budget of {name}", {"key": key, "was": was, "now": is_}, f"The budget of {name} is what it was."

    def same(self, now, left):
        return now is left if now is None or left is None else all(now.get(k) == left.get(k) for k in ("limit", "currency", "limit_theirs"))

    def write(self, brain, key, value):
        brain.missions.put_back(key, value)


class LeavePlans(Keyed):
    name = "leave"

    def read(self, brain):
        return copy.deepcopy(brain.leaving.plans) if brain.leaving else None

    def told(self, before, after, now):  # one that is over goes by itself
        return super().told({k: p for k, p in before.items() if k in after or datetime.fromisoformat(p["arrive"]) > now}, after, now)

    def words(self, key, was, now):
        p = now or was
        return (f"started watching the traffic for {p['what']}", f"I won't tell you when to leave for {p['what']}.") if not was else \
            (f"stopped watching the traffic for {p['what']}", f"I'll tell you when to leave for {p['what']} again.")

    def write(self, brain, key, value):
        with brain.leaving._lock:
            brain.leaving.plans.pop(key, None)
            if value:
                brain.leaving.plans[key] = value
            brain.leaving._save()


class SavedPlaces(Keyed):
    name = "place"

    def read(self, brain):
        return copy.deepcopy(brain.leaving.places) if brain.leaving else None

    def words(self, key, was, now):
        if not now:
            return f"forgot where {key} is", f"I know where {key} is again."
        return f"noted where {key} is", f"I've {'gone back to where it was before' if was else f'forgotten where {key} is'}."

    def write(self, brain, key, value):
        brain.leaving.take_in({key: value})


class OrderList(Keyed):
    """What the user said about a parcel or subscription, which takes it off the list, and whether he warns about them."""
    name = "orders"

    def read(self, brain):
        o = brain.orders
        return {**o.closed, "warnings": o.settings["warn"]} if o else None

    def told(self, before, after, now):
        # What is gone altogether was dropped by the clock, or with the mailbox, and not by a request.
        gone = {k for k in before if k not in after}
        return super().told({k: v for k, v in before.items() if k not in gone}, after, now)

    def words(self, key, was, now):
        if key == "warnings":
            return f"turned warnings about parcels and subscriptions {'on' if now else 'off'}", f"They're {'on' if was else 'off'} again."
        kind, _, name = key.partition(" ")
        called = f"{name.split()[0] if name else 'one'} {kind}"
        return f"took the {called} off your list", f"The {called} is back on the list."

    def write(self, brain, key, value):
        o = brain.orders
        with o._lock:
            if key == "warnings":
                o.settings["warn"] = value
            elif value is None:
                o.closed.pop(key, None)
            else:
                o.closed[key] = value
            o._save()


class ReceiptChanges(Kept):
    """Keep the means to undo a correction or permission only in memory, and never undo deletion."""
    name, kept = "spending", False

    def read(self, brain):
        if getattr(brain, "spending", None):
            return brain.spending.snapshot()

    def told(self, before, after, now):
        if before[0] == after[0]:
            access = any(before[1][k] != after[1][k] for k in ("active", "declined", "mailbox"))
            what = "changed which receipts I may check" if access else "corrected your spending list"
            yield what, {"was": before, "now": after}, "I've put it back as it was."

    def undo(self, brain, how):
        brain.spending.restore(how["was"], how["now"])


class IaList(Keyed):
    name = "ia"
    PARTS = ("mine", "not", "done", "topic", "extra", "due", "in")

    def read(self, brain):
        return {f"{part}|{k}": copy.deepcopy(v) for part in self.PARTS for k, v in brain.ias.kept[part].items()} if brain.ias else None

    def words(self, key, was, now):
        part, _, name = key.partition("|")
        called = name if part == "extra" or re.search(r"\b(?:TOK|EE|essay)\b", name, re.I) else f"{name} IA"
        if part == "extra":
            return (f"put {name} on your IA list", f"{name} is off the list again.") if not was else (f"took {name} off your IA list", f"{name} is back on the list.")
        if part == "done":
            if not now:
                return f"put your {called} back on the list", f"Your {called} is off the list again."
            return (f"took your {called} off the list" if now == "off" else f"marked your {called} as finished"), f"Your {called} is back on the list."
        if part == "due":
            on = lambda x: f"{(d := datetime.fromisoformat(x['when'])).day} {d:%B}"
            return (f"noted that your {now['title']} is due on {on(now)}", f"I'm {f'back to {on(was)}' if was else 'going by the school again'} for your {now['title']}.") if now else \
                (f"went back to the school's date for your {called}", f"I'm going by your date for the {called} again, {on(was)}.")
        if part == "in":
            return f"noted that your {called} draft is handed in", f"Your {called} draft is back to not handed in."
        return f"noted which {called} draft is yours", f"I've forgotten what you said about the {called} draft."

    def undo(self, brain, how):
        if "plans" in how:
            plans = brain.ias.kept["plan"]
            name = how["key"].partition("|")[2]
            was, left = how["plans"]
            if plans.get(name) != left or self.read(brain).get(how["key"]) != how["now"]:
                raise ActionError(CHANGED)
            if was is None:
                plans.pop(name, None)
            else:
                plans[name] = copy.deepcopy(was)
        return super().undo(brain, how)

    def write(self, brain, key, value):
        part, _, name = key.partition("|")
        if value is None:
            brain.ias.kept[part].pop(name, None)
        else:
            brain.ias.kept[part][name] = value
        brain.ias._save()


class IaSteps(Keyed):
    """Steps of the plan for an IA ticked off or moved. The plan itself is worked out, so making one isn't told."""
    name = "ia_plan"

    def read(self, brain):
        return copy.deepcopy(brain.ias.kept["plan"]) if brain.ias else None

    def told(self, before, after, now):
        changed = {k for k in before if k in after and ticks(before[k]) != ticks(after[k])}
        return super().told({k: before[k] for k in changed}, {k: after[k] for k in changed}, now)

    def words(self, key, was, now):
        called = f"{key} IA" if not re.search(r"\b(?:TOK|EE|essay)\b", key, re.I) else key
        new = [do for do in ticks(now)[0] if do not in ticks(was)[0]]
        if new:
            return f"ticked off {f'{len(new)} steps' if len(new) > 1 else 'a step'} on your {called}: {'; '.join(map(_lower, new))}", f"{'Those are' if len(new) > 1 else 'That step is'} back to do on your {called}."
        return f"moved the steps on your {called}", f"The steps on your {called} are back where they were."

    def write(self, brain, key, value):
        brain.ias.kept["plan"].pop(key, None)
        if value:
            brain.ias.kept["plan"][key] = value
        brain.ias._save()


class RevisionPlan(Keyed):
    """What they said about the revision plan (exam_season.py). The plan itself is worked out, and so is a block that a study session did."""
    name = "exam_season"
    PARTS = ("exams", "not", "hours", "off", "done")

    def read(self, brain):
        season = getattr(brain, "exam_season", None)
        return {f"{part}#{k}": copy.deepcopy(v) for part in self.PARTS for k, v in season.kept[part].items() if part != "done" or v["by"] != "session"} if season else None

    def words(self, key, was, now):
        part, _, name = key.partition("#")
        x = now or was
        if part == "exams":
            called = f"{x['subject']} {x['paper'].lower() or 'exam'}"
            return (f"put your {called} in the revision plan", f"Your {called} is out of the revision plan.") if now else (f"took your {called} out of the revision plan", f"Your {called} is back in the revision plan.")
        if part == "not":
            called = f"{name.partition('|')[0]} exam"
            return f"left the {called} out of the revision plan", f"The {called} is back in the revision plan."
        if part == "done":
            return f"ticked off {x['subject']} revision", f"That {x['subject']} revision is back to do."
        return "changed how much you revise", "Your revision hours are back as they were."

    def write(self, brain, key, value):
        part, _, name = key.partition("#")
        kept = brain.exam_season.kept
        kept[part].pop(name, None)
        if value is not None:
            kept[part][name] = value
        brain.exam_season.save()


class Watching(Kept):
    """Whose WhatsApps or emails he speaks up about."""

    def __init__(self, name: str, app: str, of):
        self.name, self.app, self.of = name, app, of

    def read(self, brain):
        a = self.of(brain)
        if not a:
            return None
        with a._lock:
            return {"people": copy.deepcopy(a.people), "anyone": bool(getattr(a, "anyone", False))}

    @staticmethod
    def _names(state: dict) -> list[str]:
        return [p["name"] for p in state["people"]] + (["everyone"] if state["anyone"] else [])

    def told(self, before, after, now):
        plain = lambda s: [{**p, "since": p["since"].isoformat()} if isinstance(p.get("since"), datetime) else p for p in s["people"]]
        was, is_ = self._names(before), self._names(after)
        new = [n for n in is_ if n not in was]
        once = [p["name"] for p in before["people"] if p.get("once")]  # that one is over by itself once they have written
        gone = [n for n in was if n not in is_ and n not in once]
        how = {"was": plain(before), "was_anyone": before["anyone"], "now": is_, "next": plain(after), "next_anyone": after["anyone"]}
        if new:
            yield f"started watching for {self.app} from {_and(new)}", how, f"I won't speak up about {_and(new)} any more."
        elif gone:
            yield f"stopped watching for {self.app} from {_and(gone)}", how, f"I'm watching for {self.app} from {_and(gone)} again."

    def undo(self, brain, how):
        a = self.of(brain)
        with a._lock:
            if self._names(self.read(brain)) != how["now"]:
                raise ActionError(CHANGED)
            a.people = [{**p, "since": datetime.fromisoformat(p["since"])} if "since" in p else dict(p) for p in how["was"]]
            if hasattr(a, "anyone"):
                a.anyone = how["was_anyone"]
            a._save()
        a._wake.set()


class PageWatches(Keyed):
    """The web pages he keeps an eye on."""
    name = "page_watch"
    WHAT = ("id", "kind", "url", "name", "title", "how", "amount", "currency", "words", "first", "price", "lines", "made", "finding")

    def read(self, brain):
        p = getattr(brain, "pages", None)
        if not p:
            return None
        with p._lock:
            return {w["id"]: {k: copy.deepcopy(w[k]) for k in self.WHAT if k in w} for w in p.items}

    def told(self, before, after, now):
        return super().told({k: v for k, v in before.items() if k not in after}, {k: v for k, v in after.items() if k not in before}, now)

    def words(self, key, was, now):
        w = now or was
        called = w["name"] or "a page"  # not its title, which somebody else wrote
        return (f"started watching {called} for you", "I've stopped watching it.") if now else (f"stopped watching {called}", "I'm watching it again.")

    @staticmethod
    def same(now, left) -> bool:
        return (now is None) == (left is None)  # the price in it changes by itself

    def write(self, brain, key, value):
        p = brain.pages
        with p._lock:
            p.items = [w for w in p.items if w["id"] != key] + ([{**value, "next": p.clock(), "fails": 0}] if value else [])
            if value and value.get("finding"):
                p.items[-1]["state"] = "waiting"
            p.on_jobs()
            p._save()
        p._wake.set()


class ScreenWatches(Keyed):
    """The windows he watches (on_watch.py)."""
    name = "screen_watch"
    WHAT = ("id", "asked", "words", "heard", "called", "window", "exe", "title", "until", "acts", "each")

    def read(self, brain):
        w = getattr(brain, "on_watch", None)
        return {x["id"]: {k: copy.deepcopy(x[k]) for k in self.WHAT if k in x} for x in w.going()} if w else None

    def words(self, key, was, now):
        called = (now or was)["called"]
        return (f"started watching {called} for you", "I've stopped watching it.") if now else (f"stopped watching {called}", "I'm watching it again.")

    @staticmethod
    def same(now, left) -> bool:
        return (now is None) == (left is None)

    def write(self, brain, key, value):
        w = brain.on_watch
        if value:
            w.again(value)
        else:
            w.forget(lambda x: x["id"] == key)


class ShownTasks(Keyed):
    """What the user has shown him how to do."""
    name = "shown"

    def read(self, brain):
        it = getattr(brain, "shown", None)
        return {t.id: {k: copy.deepcopy(v) for k, v in asdict(t).items() if k != "runs"} for t in list(it.items)} if it else None

    def words(self, key, was, now):
        how = f"how to {_lower((now or was)['name'])}"
        if not was:
            return f"learned {how} from {now['friend']}" if now.get("friend") else f"learned {how} by watching you", f"I've forgotten {how}."
        if not now:
            return f"forgot {how}", f"I know {how} again."
        return f"changed what I know of {how}", f"I'm back to what I knew before of {how}."

    def write(self, brain, key, value):
        brain.shown.put(key, value)


class LittleTools(Keyed):
    """The tools he built for the user, each by its name and version. The tools themselves are kept in gadgets.py."""
    name = "gadgets"

    def read(self, brain):
        it = getattr(brain, "gadgets", None)
        return it.state() if it else None

    def words(self, key, was, now):
        name = f"your {_lower((now or was)['name'])}"
        if not was:
            return f"built {name}", f"{_cap(name)} is gone."
        if not now:
            return f"deleted {name}", f"{_cap(name)} is back, with what you had in it."
        if was["rev"] == now["rev"]:
            return f"renamed your {_lower(was['name'])} to {now['name']}", f"It's {was['name']} again."
        return f"changed {name}", f"{_cap(name)} is as it was before."

    def write(self, brain, key, value):
        if not brain.gadgets.put_back(key, value):
            raise ActionError("I don't have that version any more.")


class ToolApps(Keyed):
    """Which of those tools are an app of their own on this computer, each by the name it was made with (gadget_apps.py)."""
    name = "gadget_apps"

    def read(self, brain):
        it = getattr(brain, "gadgets", None)
        return it.apps.state() if it and it.apps.apps else None

    def words(self, key, was, now):
        name = f"your {_lower(now or was)}"
        return (f"made {name} an app", f"The {_lower(now)} app is gone.") if now else (f"took away {name} app", f"{_cap(name)} app is back.")

    def write(self, brain, key, value):
        if not brain.gadgets.apps.put_back(key, value):
            raise ActionError("I don't have what it was made of any more.")


class OwnCharacter(Keyed):
    """The character the user made up (own_character.py). A voice or a colour of it is a change like any other."""
    name = "character"

    def read(self, brain):
        own = brain.cast.own if getattr(brain, "cast", None) else None
        return None if own is None else {"own": own.design} if own.design else {}

    def words(self, key, was, now):
        if not was:
            return f"made up {now['name']}", f"{now['name']} is gone."
        if not now:
            return f"deleted {was['name']}", f"{was['name']} is back."
        if was["name"] != now["name"]:
            return f"changed {was['name']} into {now['name']}", f"It's {was['name']} again."
        return f"changed {now['name']}", f"{now['name']} is as they were before."

    def write(self, brain, key, value):
        try:
            brain.cast.own.put(value)
        except OSError as e:
            raise ActionError("I couldn't save that.") from e


class Designs(Keyed):
    """What he designed with the user in 3D, each by its name and version. The designs themselves are kept in workshop.py."""
    name = "designs"

    def read(self, brain):
        it = getattr(brain, "workshop", None)
        return it.state() if it else None

    def words(self, key, was, now):
        name = f"your {_lower((now or was)['name'])}"
        if not was:
            return f"designed {name}", f"{_cap(name)} is gone."
        if not now:
            return f"deleted {name}", f"{_cap(name)} is back."
        if was["rev"] == now["rev"]:
            return f"renamed your {_lower(was['name'])} to {now['name']}", f"It's {was['name']} again."
        return f"changed {name}", f"{_cap(name)} is as it was before."

    def write(self, brain, key, value):
        if not brain.workshop.put_back(key, value):
            raise ActionError("I don't have that version any more.")


class WelcomeSettings(Keyed):
    name = "welcome_back"

    def read(self, brain):
        return {"enabled": brain.welcome_back.enabled} if getattr(brain, "welcome_back", None) else None

    def words(self, key, was, now):
        return f"turned your welcome {'on' if now else 'off'}", f"Your welcome is {'on' if was else 'off'} again."

    def write(self, brain, key, value):
        try:
            brain.welcome_back.switch(value)
        except OSError as e:
            raise ActionError("I couldn't save that setting.") from e


class SchoolBag(Keyed):
    """What the user packs for school."""
    name = "school_bag"

    def read(self, brain):
        bag = getattr(brain, "bag", None)
        return bag.shareable() if bag else None

    def told(self, before, after, now):  # what was for a day that is over goes by itself
        return super().told({k: v for k, v in before.items() if k in after or not v["on"] or v["on"] >= now.date().isoformat()}, after, now)

    def words(self, key, was, now):
        from .school_bag import whens

        it = now or was
        called = f"your {it['what']} {whens(it)}"
        return (f"added {called} to your school bag", f"I won't mention {called} any more.") if now else (f"took {called} off your school bag", f"{_cap(called)} is back in the bag.")

    def write(self, brain, key, value):
        brain.bag.take_in({key: value})


class TrackerList(Kept):
    """What he tracks for the user. One request can change several things on a list, and that is one deed."""
    name = "trackers"

    def read(self, brain):
        it = getattr(brain, "trackers", None)
        return it.shareable() if it else None

    def told(self, before, after, now):
        from .trackers import describe

        keys = [k for k in dict.fromkeys([*before, *after]) if before.get(k) != after.get(k)]
        if keys:
            was, is_ = ({k: kept.get(k) for k in keys} for kept in (before, after))
            what, back = describe(was, is_)
            yield what, {"was": was, "now": is_}, back

    def undo(self, brain, how):
        have = self.read(brain) or {}
        if any(have.get(k) != v for k, v in how["now"].items()):
            raise ActionError(CHANGED)
        brain.trackers.take_in(copy.deepcopy(how["was"]))


class RunOutDates(Keyed):
    """The days things run out (run_out.py)."""
    name = "run_out"

    def read(self, brain):
        it = getattr(brain, "run_out", None)
        return it.shareable() if it else None

    def words(self, key, was, now):
        from .run_out import describe

        return describe(was, now)

    def write(self, brain, key, value):
        brain.run_out.take_in({key: value})


class TeamWork(Kept):
    """The user's group projects (group_projects.py). Splitting the work changes every job, and that is one deed."""
    name = "group_projects"

    @staticmethod
    def _plain(v):
        return {k: x for k, x in v.items() if k != "nudged"} if v else v  # that a reminder went can't be taken back

    def read(self, brain):
        it = getattr(brain, "group_projects", None)
        return it.shareable() if it else None

    def told(self, before, after, now):
        from .group_projects import describe

        keys = [k for k in dict.fromkeys([*before, *after]) if self._plain(before.get(k)) != self._plain(after.get(k))]
        if keys:
            was, is_ = ({k: kept.get(k) for k in keys} for kept in (before, after))
            what, back = describe(was, is_)
            yield what, {"was": was, "now": is_}, back

    def undo(self, brain, how):
        have = self.read(brain) or {}
        if any(self._plain(have.get(k)) != self._plain(v) for k, v in how["now"].items()):
            raise ActionError(CHANGED)
        was = copy.deepcopy(how["was"])
        for k, v in was.items():
            if v and "nudged" in v and have.get(k) and have[k]["who"] == v["who"]:
                v["nudged"] = have[k]["nudged"]  # that reminder did go
        brain.group_projects.take_in(was)


class SharedBills(Kept):
    """Bills split with friends, and what was paid back (bills.py)."""
    name = "bills"

    def read(self, brain):
        it = getattr(brain, "bills", None)
        return it.shareable() if it else None

    def told(self, before, after, now):
        from .bills import describe

        keys = [k for k in dict.fromkeys([*before, *after]) if before.get(k) != after.get(k)]
        if keys:
            was, is_ = ({k: kept.get(k) for k in keys} for kept in (before, after))
            what, back = describe(was, is_)
            yield what, {"was": was, "now": is_}, back

    def undo(self, brain, how):
        have = self.read(brain) or {}
        if any(have.get(k) != v for k, v in how["now"].items()):
            raise ActionError(CHANGED)
        brain.bills.take_in(copy.deepcopy(how["was"]))


class TaughtSkills(Keyed):
    """The skills he was taught aloud (skill_maker.py), as the text of each."""
    name = "taught_skill"

    def read(self, brain):
        maker = getattr(brain, "skill_maker", None)
        return dict(maker.taught) if maker else None

    def words(self, key, was, now):
        said = spoken(key)
        return (f"learned a skill, {said}", f"I've forgotten your {said} skill.") if was is None else \
            (f"forgot your {said} skill", f"Your {said} skill is back.") if now is None else (f"changed your {said} skill", f"Your {said} skill is as it was.")

    def write(self, brain, key, value):
        maker = brain.skill_maker
        try:
            if maker._now(key) != maker.taught.get(key):
                raise ActionError(CHANGED)
            maker.put(key, value)
        except OSError as e:
            raise ActionError("I couldn't write to the folder of your skills.") from e


class SkillPhrases(Keyed):
    """ "When I say polish my essay, use my humanizer skill"."""
    name = "skill_phrase"

    def read(self, brain):
        maker = getattr(brain, "skill_maker", None)
        return {k: list(v) for k, v in maker.phrases.items()} if maker else None

    def words(self, key, was, now):
        return (f"learned what you mean by \"{key}\"", f"\"{key}\" means nothing special again.") if was is None else \
            (f"forgot what you mean by \"{key}\"", f"\"{key}\" works again.") if now is None else (f"changed what you mean by \"{key}\"", f"\"{key}\" means what it did.")

    def write(self, brain, key, value):
        brain.skill_maker.set_phrase(key, value)


class HeadsUpSettings(Keyed):
    name = "headsup"

    def read(self, brain):
        return dict(brain.headsup.settings) if brain.headsup else None

    def words(self, key, was, now):
        if key == "minutes":
            return f"set your event warnings to {now} minutes before", f"They're back to {was} minutes."
        which = "events" if key == "events" else "schoolwork"
        return f"turned heads-ups about {which} {'on' if now else 'off'}", f"Heads-ups about {which} are {'on' if was else 'off'} again."

    def write(self, brain, key, value):
        brain.headsup._set(**{key: value})


class Layouts(Keyed):
    name = "layout"

    def read(self, brain):
        if not brain.workspaces:
            return None
        # share_of returns a tuple. Both the journal and saved layouts read
        # those coordinates back as a JSON array.
        layouts = copy.deepcopy(brain.workspaces.layouts)
        for windows in layouts.values():
            for window in windows:
                if isinstance(window.get("part"), tuple):
                    window["part"] = list(window["part"])
        return layouts

    def words(self, key, was, now):
        if not now:
            return f"deleted your {key} layout", f"Your {key} layout is back."
        return f"saved your windows as the {key} layout", f"The {key} layout is {'how it was' if was else 'gone'}."

    def write(self, brain, key, value):
        ws = brain.workspaces
        if value is None:
            ws.layouts.pop(key, None)
        else:
            ws.layouts[key] = value
        ws._write()


class RepeatList(Keyed):
    name = "repeat"

    def read(self, brain):
        if not brain.repeats:
            return None
        return {j.id: {k: copy.deepcopy(v) for k, v in asdict(j).items() if k in ("id", "what", "rule", "kind", "paused", "skip", "made", "home")} for j in list(brain.repeats.items)}

    def told(self, before, after, now):
        over = {k for k in before if k not in after and before[k]["rule"]["until"] and before[k]["rule"]["until"] <= now.date().isoformat()}  # by itself
        return super().told({k: v for k, v in before.items() if k not in over}, after, now)

    def words(self, key, was, now):
        from .repeats import Repeats
        from .schedule import in_words

        job = Repeats._from(now or was)
        called = f"{Repeats._called(job)}, {in_words(job.rule)}"
        if not was:
            return f"set a repeating job: {called}", "That repeating job is gone."
        if not now:
            return f"cancelled a repeating job: {called}", "That repeating job is set again."
        if was["paused"] != now["paused"]:
            return f"{'paused' if now['paused'] else 'resumed'} a repeating job: {called}", f"That repeating job is {'on again' if now['paused'] else 'paused again'}."
        if was["rule"] == now["rule"] and was["what"] == now["what"] and was["skip"] != now["skip"]:
            return f"skipped a time of a repeating job: {called}", "That repeating job isn't skipped any more."
        return f"changed a repeating job: {called}", "That repeating job is how it was."

    @staticmethod
    def same(now, left):
        return now == left if not now or not left else all(now[k] == v for k, v in left.items())  # one kept from before has no "skip"

    def write(self, brain, key, value):
        brain.repeats.put(key, value)


class OneJobList(Keyed):
    """Jobs set to be done once, at a later time (one_job.py)."""
    name = "one_job"

    def read(self, brain):
        return brain.one_jobs.snapshot() if getattr(brain, "one_jobs", None) else None

    def told(self, before, after, now):
        return super().told({k: v for k, v in before.items() if k in after or datetime.fromisoformat(v["due"]) > now}, after, now)  # one that has begun wasn't cancelled

    def words(self, key, was, now):
        from .repeats import _said_back

        is_ = now or was
        called, at = _said_back(is_["what"]), _on(datetime.fromisoformat(is_["due"]), datetime.now())
        if not was:
            return f"set a job for later: {called}, {at}", "That job is off."
        if not now:
            return f"cancelled a job for later: {called}", f"That job is set again, {at}."
        return f"moved a job to {re.sub(r'^at ', '', at)}: {called}", f"That job is {_on(datetime.fromisoformat(was['due']), datetime.now())} again."

    def write(self, brain, key, value):
        try:
            brain.one_jobs.put(key, value)
        except ValueError as e:
            raise ActionError(str(e)) from e


class ReactionList(Keyed):
    """What he is to do when something happens (reactions.py)."""
    name = "reaction"

    def read(self, brain):
        return brain.reactions.snapshot() if getattr(brain, "reactions", None) else None

    def told(self, before, after, now):
        for what, how, back in super().told(before, after, now):
            if how["now"] or how["was"]["each"]:  # a "when" that is gone has mostly come
                yield what, how, back

    def words(self, key, was, now):
        from .reactions import Reactions, Rule

        r = Rule(**(now or was))
        when = f"{'whenever' if r.each else 'when'} {Reactions._when(r)}: {Reactions._what(r)}"
        return (f"set something to do {when}", "I won't do that.") if not was else (f"stopped what I was to do {when}", "I'll do that again.") if not now else (f"changed what I'm to do {when}", "That's as it was.")

    @staticmethod
    def same(now, left) -> bool:
        return (now is None) == (left is None)

    def write(self, brain, key, value):
        brain.reactions.put(key, value)


class LaterList(Keyed):
    """Messages set to go at a later time. What they say isn't written down here."""
    name, kept = "later", False

    def read(self, brain):
        return brain.later.snapshot() if brain.later else None

    def words(self, key, was, now):
        from .later import Later

        item = Later._from({"id": key, "made": "", **(now or was)})
        at = _on(item.at, datetime.now())
        if not was:
            return f"set your {item.called} to go {at}", "It won't go any more."
        if not now:
            return f"cancelled your {item.called}", f"It's set to go {at} again."
        return f"moved your {item.called} to go {at}", f"It goes {_on(clock.read(was['due']), datetime.now())} again."

    def write(self, brain, key, value):
        brain.later.put(key, value)


class Notes(Kept):
    """Lines added to or taken out of notes.md. Not when it was the memory's doing: what is forgotten isn't to be kept here."""
    name, unless, kept = "note", frozenset({"memory"}), False

    def read(self, brain):
        if brain.notes:
            raw = brain.notes._raw()
            added = brain.notes._before
            return {"raw": raw, "added": added[1] if added and added[2] == raw else ""}

    def told(self, before, after, now):
        old, new = before["raw"].splitlines(), after["raw"].splitlines()
        real = lambda lines: [l for l in lines if l.strip() and not l.startswith("#")]
        added, gone = [l for l in real(new) if l not in old], [l for l in real(old) if l not in new]
        if added or gone:
            said = _short(after["added"]) if added and after["added"] else unkept(_short(re.sub(r"^\s*[-*]\s*", "", (added or gone)[0])))
            yield (f"noted \"{said}\"" if added and not gone else f"changed a line in your notes, \"{said}\"" if added else "took a line out of your notes"), \
                {"was": before["raw"].split("\n"), "now": after["raw"].split("\n")}, "It's out of your notes." if added and not gone else "Your notes are how they were."

    def undo(self, brain, how):
        # Keep the line lists used by forget_talk.note_ids, including a
        # possible last empty line so even a missing final newline round-trips.
        if brain.notes._raw().split("\n") != how["now"]:
            raise ActionError("Your notes have changed since, so I've left them as they are.")
        brain.notes.put("\n".join(how["was"]))


class MyNotes(Keyed):
    """The user's own spoken notes. What they say isn't written down here, only that there was one."""
    name, kept = "my_note", False

    def read(self, brain):
        return brain.my_notes.snapshot() if brain.my_notes else None

    def told(self, before, after, now):
        gone = {k: v for k, v in before.items() if k not in after}
        if len(gone) > 1 and all(before[k] == v for k, v in after.items() if k in before):
            yield f"deleted {len(gone)} of your notes", {"many": gone}, f"All {len(gone)} notes are back."
        else:
            yield from super().told(before, after, now)

    def words(self, key, was, now):
        if was is None:
            return "wrote down a note for you", "That note is gone."
        return ("deleted one of your notes", "Your note is back.") if now is None else ("changed one of your notes", "The note says what it did before.")

    def undo(self, brain, how):
        if "many" not in how:
            return super().undo(brain, how)
        there = self.read(brain)
        for key, text in how["many"].items():
            if key not in there:
                brain.my_notes.put(key, text)

    def write(self, brain, key, value):
        brain.my_notes.put(key, value)


class DiaryLines(Keyed):
    """What the user had put in their diary themselves. What it says isn't written down here."""
    name, kept = "diary_line", False

    def read(self, brain):
        return brain.diary.own() if getattr(brain, "diary", None) else None

    def told(self, before, after, now):  # what they delete there is gone for good, as he told them
        return super().told({k: v for k, v in before.items() if k in after}, after, now)

    def words(self, key, was, now):
        return "put a line in your diary", "That line is gone from your diary."

    def write(self, brain, key, value):
        brain.diary.put(key, value and {"lines": value, "at": datetime.now().isoformat(timespec="seconds")})


class Routines(Keyed):
    """The ones the user taught. What he picks up by himself in the background isn't a deed."""
    name = "routine"

    def read(self, brain):
        if not brain.pipelines:
            return None
        return {p.name: {k: v for k, v in asdict(p).items() if k in ("name", "steps", "how", "triggers", "told", "forgotten")}
                for p in list(brain.pipelines.items) if p.taught or p.forgotten or p.told}

    def words(self, key, was, now):
        if now and now["forgotten"] or not now:
            return f"forgot the {key} routine", f"I know the {key} routine again."
        if now["told"] != (was or {}).get("told", []):
            return f"made a habit of what you asked: {_lower(now['told'][-1]).rstrip('.') if now['told'] else key}", "I'll go back to how I did it."
        return f"{'changed' if was else 'learned'} the {key} routine", f"The {key} routine is {'how it was' if was else 'forgotten'}."

    def write(self, brain, key, value):
        p = brain.pipelines
        with p._lock:
            item = next((x for x in p.items if x.name == key), None)
            if value is None and item:
                if item.taught:
                    p.items.remove(item)
                else:  # one he had picked up by himself, before a habit was added to it
                    item.told, item.forgotten = [], False
            elif item:
                for k, v in value.items():
                    setattr(item, k, v)
            elif value is not None:
                raise ActionError(f"I can't bring the {key} routine back. Teach it to me again.")
            p._save()


class PaperTopics(Keyed):
    name = "paper_topics"

    def read(self, brain):
        paper = getattr(brain, "paper", None)
        if paper:
            with paper._lock:
                return {"topics": list(paper.kept["topics"])}

    def words(self, key, was, now):
        return "changed the topics in your newspaper", "Your paper follows the same topics again."

    def write(self, brain, key, value):
        paper = brain.paper
        with paper._lock:
            paper.kept["topics"] = value
            paper.last = None
            paper._save()


class CentrePanels(Keyed):
    name = "centre"

    def read(self, brain):
        centre = getattr(getattr(brain, "stage", None), "centre", None)
        if centre and hasattr(centre, "_as_it_is"):
            with centre._lock:
                places, big, words = centre._as_it_is()
                return {"layout": [places, sorted(big), words]}

    def words(self, key, was, now):
        return "changed the command centre panels", "Your command centre panels are back."

    def undo(self, brain, how):
        deed_changes._here(brain)
        centre = brain.stage.centre
        with centre._lock:
            if self.read(brain)["layout"] != how["now"]:
                raise ActionError(CHANGED)
            old = set(centre._up())
            centre._restore(how["was"])
            centre._before = None
            gone = old - set(centre._up())
        centre._took(gone)
        centre._changed()
        centre._watch()


class DisplayOptions(Keyed):
    name = "easy"

    def read(self, brain):
        easy = getattr(getattr(brain, "stage", None), "easy", None)
        return easy.now() if easy else None

    def words(self, key, was, now):
        return "changed " + key.replace("_", " ") + " on my display", "My display is back as it was."

    def write(self, brain, key, value):
        if not brain.stage.easy.set(**{key: value}):
            return "I put it back, but couldn't save it for next time."


class Football(Kept):
    """Keep no scores or names among his deeds. Ending by itself isn't a request to stop."""
    name, kept = "match", False

    def read(self, brain):
        if follow := getattr(brain, "match", None):
            return follow.undo_state()

    def told(self, before, after, now):
        was, left = before["settings"], after["settings"]
        if before["forgot"] != after["forgot"] or before["turn"] == after["turn"] or was == left:
            return
        what, back = "changed how I follow football", "Back as it was."
        if was["watch"] != left["watch"]:
            what = "followed a football match" if left["watch"] else "stopped following a football match"
            back = "I'll follow it again." if was["watch"] else "I've stopped following it."
        yield what, {"was": before, "now": after}, back

    def undo(self, brain, how):
        if not brain.match.restore(how["was"], how["now"]):
            raise ActionError(CHANGED)


class Party(Kept):
    """Only for as long as this display is running."""
    name, kept = "party", False

    def read(self, brain):
        if HousePartyOn().read(brain):
            return None  # it is part of that
        return getattr(getattr(brain, "stage", None), "party", None)

    def told(self, before, after, now):
        yield "turned party mode " + ("on" if after else "off"), {"on": before}, ""

    def undo(self, brain, how):
        if not getattr(brain, "stage", None):
            raise ActionError("My display is off.")
        if self.read(brain) != (not how["on"]):
            raise ActionError(CHANGED)
        return brain.stage.party_mode(how["on"])


class HousePartyOn(Kept):
    """On every screen (house_party.py). Only for as long as he is running."""
    name, kept = "house_party", False

    def read(self, brain):
        return brain.house_party.on if getattr(brain, "house_party", None) else None

    def told(self, before, after, now):
        yield ("started" if after else "ended") + " the house party", {"on": before}, "The party's back on." if before else "Party's over. Everything is going back as it was."

    def undo(self, brain, how):
        if self.read(brain) != (not how["on"]):
            raise ActionError(CHANGED)
        brain.house_party.start() if how["on"] else brain.house_party.end()


class Session(Kept):
    """A study session begun or ended by the user."""
    name, unless = "session", frozenset({"mode_off"})

    def read(self, brain):
        f = brain.focus
        if not f:
            return None
        with f._lock:
            return {"current": copy.deepcopy(f.current), "which": id(f.current) if f.current else 0, "log": len(f.log)}

    def told(self, before, after, now):
        a, b = before["current"], after["current"]
        name = lambda c: f"{c['subject'] + ' ' if c['subject'] else ''}study session"
        if b and before["which"] != after["which"]:
            yield f"started a {name(b)}", {"on": None, "subject": b["subject"], "started": b}, "The session is off."
        elif a and not b:
            yield f"ended your {name(a)}", {"on": a, "counted": after["log"] - before["log"]}, f"Your {name(a)} carries on where it was."

    def undo(self, brain, how):
        f = brain.focus
        with f._lock:
            if not how["on"]:
                if not f.current or f.current["subject"] != how["subject"]:
                    raise ActionError("That session is over already.")
                if any(f.current.get(k) != v for k, v in how.get("started", {}).items() if k != "seen"):
                    raise ActionError(CHANGED)
                # Cancelling the start did not complete any study time.
                f.current = None
                f._save()
                f._sync()
                return
            if f.current:
                raise ActionError("Another study session is running now, so I've left it.")
            c = copy.deepcopy(how["on"])
            if c["left"] is None and datetime.fromisoformat(c["ends"]) <= f.now():
                raise ActionError("It would have been over by now, so there's nothing to go back to.")
            if how["counted"] and f.log and f.log[-1]["start"] == c["began"]:
                f.log.pop()  # it is counted when it ends
            f.current = c
            f._save()
            f._sync()


class Jobs(Kept):
    """Work begun in the background."""

    def __init__(self, name: str, of, words):
        self.name, self.of, self.words = name, of, words

    @staticmethod
    def key(job):
        return str(job.get("asked", "")) + str(job.get("topic") or job.get("name") or job.get("subject") or "")

    def read(self, brain):
        o = self.of(brain)
        return {self.key(j): j["state"] in ("waiting", "running") for j in list(o.jobs) if not o.held(j)} if o else None

    def told(self, before, after, now):
        for key, going in after.items():
            if key not in before and going:
                yield self.words(key), {"key": key}, ""

    def undo(self, brain, how):
        # A topic search can match another job with similar words. Use the same
        # exact job as the Stop button, including the feature's own cleanup.
        owner = self.of(brain)
        if not owner:
            raise ActionError("That queue is no longer available.")
        with owner._lock:
            matches = [j for j in owner.jobs if self.key(j) == how["key"]]
            if len(matches) > 1:
                raise ActionError(CHANGED)
            if not matches or matches[0]["state"] not in ("waiting", "running") or owner.held(matches[0]):
                raise ActionError("That is finished already.")
            job = matches[0]
            if self.name != "errand_job":
                stop = owner.stop_job(job)
        if self.name == "errand_job":
            return owner.stop(job)  # also withdraw questions and account for any sends
        if stop:
            stop()
        if self.name in ("gadget_job", "design_job", "podcast_job"):
            owner.stopped(job)
        return "I've stopped that job. Anything it already made is still there."


_topic = lambda key: re.sub(r"^\d{4}-\d\d-\d\d[T ][\d:.]+", "", key)


def _using(one: str):
    """For a skill or plugin, which goes by its full name: "openai-curated:Gmail"."""
    return lambda key: f"started using your {spoken(_topic(key))} {one}" if _topic(key) else f"started using one of your {one}s"


KEPT = [
    WelcomeSettings(), ReceiptChanges(), PaperTopics(), DisplayOptions(), CentrePanels(),
    ReminderList(), RepeatList(), OneJobList(), ReactionList(), LaterList(), TripList(), MissionList(), LeavePlans(), SavedPlaces(), OrderList(), IaList(), IaSteps(), RevisionPlan(), HeadsUpSettings(), Layouts(), Notes(), MyNotes(), DiaryLines(), Routines(), Session(),
    Watching("whatsapp_alerts", "WhatsApps", lambda b: getattr(getattr(getattr(b.actions, "messages", None), "chats", None), "alerts", None)),
    Watching("mail_alerts", "email", lambda b: getattr(b.actions, "mail_alerts", None)),
    PageWatches(), ScreenWatches(), ShownTasks(), Party(), HousePartyOn(), Football(), SchoolBag(), TrackerList(), TeamWork(), RunOutDates(), SharedBills(), TaughtSkills(), SkillPhrases(), Designs(), LittleTools(), ToolApps(), OwnCharacter(),
    Jobs("research", lambda b: b.research, lambda k: f"started looking into {_topic(k)}"),
    Jobs("deals_job", lambda b: getattr(b, "deals", None), lambda k: f"started looking for a better price on {_topic(k)}"),
    Jobs("scam_job", lambda b: getattr(b, "scam_check", None), lambda k: f"started looking up what others say about {_topic(k)}"),
    Jobs("legion_job", lambda b: getattr(b, "legion", None), lambda k: f"sent the legion out for {_topic(k)}"),
    Jobs("errand_job", lambda b: getattr(b, "errands", None), lambda k: f"started on {_topic(k)}" if _topic(k) else "started on a longer job"),
    Jobs("vault_job", lambda b: b.vault_maker, lambda k: f"started on your {_topic(k)} vault"),
    Jobs("making_job", lambda b: b.maker, lambda k: "started on a file for you"),
    Jobs("gadget_job", lambda b: getattr(b, "gadgets", None), lambda k: f"started on your {_lower(_topic(k))}"),
    Jobs("podcast_job", lambda b: getattr(b, "podcasts", None), lambda k: f"started on an episode about {_topic(k)}"),
    Jobs("palace_job", lambda b: getattr(b, "palaces", None), lambda k: f"started on a memory palace about {_topic(k)}"),
    Jobs("design_job", lambda b: getattr(b, "workshop", None), lambda k: f"started on your {_lower(_topic(k))}"),
    Jobs("plugin_job", lambda b: b.plugins, _using("plugin")),
    Jobs("skill_job", lambda b: b.skills, _using("skill")),
]


# ---------- the rest: done by actions ----------
def _outlook(brain):
    ol = getattr(brain.actions, "outlook", None)
    if ol is None or not hasattr(ol, "undo_change"):
        raise ActionError("I can't get at Outlook to undo that.")
    return ol


def _draft(brain, how):
    hands = brain.actions
    if not hands._bin_draft():
        raise ActionError("I couldn't find that email to throw it away. It may be open in a window, or gone already.")
    if hands.pending and hands.pending.sending:
        hands._drop_pending()


def _open(brain, how):
    brain.actions.pc.open(how["name"])


def _windows(brain, how):
    ws = brain.workspaces
    if ws is None or how["turn"] != ws.moves or not ws._before:
        raise ActionError("I've lost track of where those windows were.")
    if "now" in how and ws.desktop.snapshot() != how["now"]:
        raise ActionError("Your windows have changed since, so I left them alone.")
    said = ws._back(None)
    if not said.startswith("Back"):
        raise ActionError(said)


def _apple_note(brain, how):
    from .mac import notes_app

    if not brain.apple_apps or not brain.apple_apps.mac or not brain.apple_apps.direct():
        raise ActionError("Ask me to undo that yourself on your Mac.")
    return notes_app.undo(how)


def _mode_off(brain, how):
    from .workspaces import Want

    ws = brain.workspaces
    if ws is None or ws._on.get("name") != how["name"]:
        raise ActionError(f"{how['name'].capitalize()} mode isn't on any more.")
    if ws.moves != how.get("turn") or ws.desktop.snapshot() != how.get("now"):
        raise ActionError("Your windows have changed since, so I left them alone.")
    return ws._off(Want("off", name=how["name"]))


def _files(brain, how):
    """Out of the way, not deleted: they go to the `undone` folder in Jarvis's workspace. "from" and "to" change places to bring them back."""
    from .file_moves import _mark, carry

    deed_files.check(brain, how)
    moves = [(Path(a), Path(b)) for a, b in how["moves"]]
    for (a, b), left in zip(moves, how["left"]):
        if not a.exists():
            raise ActionError(f"{unkept(a.name)} isn't there any more.")
        # Older undo entries kept only size and whole seconds.
        if left and ([a.stat().st_size, int(a.stat().st_mtime)] if len(left) == 2 else _mark(a)) != left:
            raise ActionError(f"{unkept(a.name)} has been changed since, so I've left it.")
        if os.path.lexists(b):
            raise ActionError(f"There's another file called {unkept(b.name)} there now.")
    done = []
    try:
        for a, b in moves:
            b.parent.mkdir(parents=True, exist_ok=True)
            carry(a, b)
            done.append((a, b))
        # Undo and redo share this list. Moving changes ctime and can cross a volume.
        how["left"][:] = [_mark(b) for a, b in moves]
    except OSError as e:
        for a, b in done:
            carry(b, a)
        raise ActionError(f"I couldn't move {unkept(a.name)}. If it's open, close it and ask me again.") from e
    if brain.files:
        brain.files.index.refresh()


def _renamed(brain, how):
    """Their old names again. Those that have been moved or deleted since are left out."""
    from .file_jobs import move

    deed_files.check(brain, how, missing=True)

    moves = [(Path(a), Path(b)) for a, b in how["moves"]]
    there = [(a, b) for a, b in moves if a.exists()]
    if not there:
        raise ActionError(f"{unkept(moves[0][0].name)} isn't there any more." if len(moves) == 1 else "Those files aren't there any more.")
    move(there)
    # Only destinations we actually restored belong to a later redo.
    how["moves"] = [[str(a), str(b)] for a, b in there]
    if brain.files:
        brain.files.index.refresh()
    gone = len(moves) - len(there)
    return f"Undone. {len(there)} have their old names back, but {gone} {'is' if gone == 1 else 'are'} not there any more." if gone else None


def _moved(brain, how):
    """Each back where it was, out of the bin too. One whose old name has been taken since stays where it is. remake: it is being done again."""
    from .file_moves import Across, carry

    deed_files.check(brain, how, missing=True)
    moves, made = [(Path(a), Path(b)) for a, b in how["moves"]], [Path(p) for p in how["made"]]
    ids = how.get("folder_ids", {})
    for p in made:
        if how.get("remake") and not os.path.lexists(p):
            continue
        if (not moves or how.get("remake")) and not _our_folder(p, ids):
            raise ActionError("That folder has changed since. Check that the original folder is back in its place.")
    if not moves and not how.get("remake") and any(p.is_dir() and any(p.iterdir()) for p in made):
        raise ActionError(f"There's something in {next(p.name for p in made if p.is_dir() and any(p.iterdir()))} now, so I've left it.")
    if how.get("remake"):
        for p in sorted(made, key=lambda p: len(p.parts)):
            if not _our_folder(p, ids):
                try:
                    p.mkdir(parents=True)
                except OSError:
                    raise ActionError("I couldn't remake that folder. Check whether its name is already taken.") from None
                ids[str(p)] = deed_files.folder_id(p)
    there = [(a, b) for a, b in moves if os.path.lexists(a)]
    if moves and not there:
        raise ActionError(f"{moves[0][1].name} isn't there any more." if len(moves) == 1 else "Those aren't there any more.")
    left, restored = [], []
    for a, b in there:
        try:
            if "rule_file" in how:
                from . import downloads_fs as fs, version_fs

                mark = fs.stamp(a)
                if list(mark[:-1]) != how["rule_file"]:
                    raise ActionError("A different file has taken its place. I've left it alone.")
                try:
                    keys = [version_fs.folder_key(p.parent) for p in (a, b)]
                    if list(map(list, keys)) != how["rule_folders"]:
                        raise ActionError("A folder has changed. I've left the file alone.")
                    fs.rename(a, b, mark, *keys)
                except version_fs.Unsafe:
                    raise ActionError("A folder has changed. I've left the file alone.")
            else:
                b.parent.mkdir(parents=True, exist_ok=True)
                carry(a, b)
            restored.append([str(a), str(b)])
        except FileExistsError:
            left.append(f"There's another {unkept(b.name)} there now")
        except (OSError, Across):
            left.append(f"I couldn't move {unkept(b.name)}, which may be open")
    if not how.get("remake"):
        _empty_ones(how)
    if brain.files:
        brain.files.index.refresh()
    if left and len(left) == len(there):
        raise ActionError(f"{left[0]}, so I've left {'it' if len(there) == 1 else 'them'}.")
    gone = len(moves) - len(there)
    if left or gone:
        how["moves"] = restored
        n = len(there) - len(left)
        return f"{n} {'is' if n == 1 else 'are'} back. " + (f"{left[0]}{f', and {len(left) - 1} more stayed too' if len(left) > 1 else ''}. " if left else "") + (f"{gone} {'is' if gone == 1 else 'are'} not there any more." if gone else "")


def _slate(brain):
    if not brain.clean_slate:
        raise ActionError("The clean slate protocol is switched off in my settings.")
    return brain.clean_slate


def _look(brain, how):
    if brain.looks is None:
        raise ActionError("Changing how your desktop looks is switched off in my settings.")
    brain.looks.back(how)


def _our_folder(p, ids):
    return ids.get(str(p)) and ids[str(p)] == deed_files.folder_id(p)


def _empty_ones(how):
    """Only remove our own empty folders. A redo must create a fresh one at a vacated name."""
    ids = how.get("folder_ids", {})
    for p in sorted(map(Path, how["made"]), key=lambda p: -len(p.parts)):
        try:
            if not _our_folder(p, ids):
                raise OSError
            p.rmdir()
            del ids[str(p)]
        except OSError:
            if not how["moves"]:
                raise ActionError("I couldn't remove that folder. Check that it's still empty and closed.") from None


def _left(p: Path) -> list:
    """What a file or folder he has just made looks like, to see whether it has been worked on since."""
    each = [p] if not p.is_dir() else [Path(at) / f for at, _, files in os.walk(p) for f in files]
    seen = [f.lstat() for f in each]
    return [len(seen), sum(s.st_size for s in seen), max((int(s.st_mtime) for s in seen), default=0)]


def _made(brain, how):
    """Copies and unzipped folders go to `undone` in his workspace, as files he made do. None of them, if one has changed."""
    from .file_moves import Across, carry

    if how.get("clean_table") and not (brain.spreadsheet and brain.spreadsheet.here()):
        raise ActionError("Ask me at the computer to undo the cleaned copy.")
    moves = [(Path(a), Path(b)) for a, b in how["moves"]]
    checked = {}
    deed_files.check(brain, how)
    if "compared" in how:
        from . import downloads_fs as fs, file_io, folder_diff, version_fs

        def verify(path):
            folder, expected = checked[path]
            if (not brain.at_unlocked_computer() or folder_diff.folder_key(path.parent) != folder
                    or version_fs.mark(path, inside=True) != expected):
                raise OSError

        if not brain.at_unlocked_computer():
            raise ActionError("Ask me to undo the copies on this computer.")
        try:
            for (path, dest), (folder, mark, digest) in zip(moves, how["compared"], strict=True):
                actual = version_fs.mark(path, inside=True)
                if (folder_diff.folder_key(path.parent) != tuple(folder) or actual[:-1] != tuple(mark)
                        or version_fs.digest(path, actual) != digest or os.path.lexists(dest)):
                    raise OSError
                checked[path] = tuple(folder), actual
            # Hashing the later files can take minutes. Recheck the whole batch before moving any.
            for path in checked:
                verify(path)
        except (OSError, ValueError, version_fs.Unsafe):
            raise ActionError("I couldn't verify every copy is unchanged. I've left them all alone.") from None
    for (a, b), left in zip(moves, how["left"]):
        if os.path.lexists(b):
            raise ActionError("There's another file there now. I've left them all alone.")
        if not a.exists():
            raise ActionError(f"{unkept(a.name)} isn't there any more.")
        if "rule_output" in how:
            from . import downloads_fs as fs
            try:
                if list(fs.stamp(a)[:-1]) != how["rule_output"]:
                    raise ActionError("The output changed. I've left it alone.")
            except OSError as e:
                raise ActionError("I couldn't check the file.") from e
        if _left(a) != left:
            raise ActionError(f"{unkept(a.name)} has been changed since, so I've left it.")
    for a, b in moves:
        try:
            b.parent.mkdir(parents=True, exist_ok=True)
            if checked:
                try:
                    target = version_fs.folder_key(b.parent)
                    file_io.check_lock(a)
                    verify(a)
                    folder, expected = checked[a]
                    if target[0] == expected.device:
                        fs.rename(a, b, expected, folder, target, trash=folder_diff.drive_root(a.parent))
                        continue
                except (OSError, version_fs.Unsafe):
                    raise ActionError("I couldn't verify the next copy. I stopped there.") from None
            carry(a, b)
        except Across as e:
            raise ActionError(f"{unkept(a.name)} is on another drive, so delete that copy yourself.") from e
        except OSError as e:
            raise ActionError(f"I couldn't move {unkept(a.name)}. If it's open, close it and ask me again.") from e
    _empty_ones(how)
    if brain.files:
        brain.files.index.refresh()


def made_how(brain, paths, made=(), *, compared=None) -> dict:
    """The `how` for files and folders he has just made. made: folders that were made to hold them."""
    folder = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")).resolve() / "undone" / f"{datetime.now():%Y-%m-%d %H%M%S} {time.time_ns()}"
    how = {"do": "made", "moves": [[str(p), str(folder / str(i) / Path(p).name)] for i, p in enumerate(paths)], "made": list(made)}
    if compared:
        # Use the verified output stamps. Unplugging the stick after publication mustn't lose the undo record.
        return {**how, "compared": compared, "left": [[1, mark[2], int(mark[3] / 1e9)] for _, mark, _ in compared]}
    return {**how, "left": [_left(Path(p)) for p in paths], "marks": deed_files.marks(how["moves"])}


def files_how(brain, paths) -> dict | None:
    """The `how` for files he has just made."""
    from .file_moves import _mark

    paths = [Path(p) for p in paths]
    if not paths or not all(p.is_file() for p in paths):
        return None
    folder = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")).resolve() / "undone" / f"{datetime.now():%Y-%m-%d %H%M%S} {time.time_ns()}"
    moves = [[os.path.abspath(p), str(folder / (str(i) if i else "") / p.name)] for i, p in enumerate(paths)]
    return {"do": "files", "moves": moves, "marks": deed_files.marks(moves),
            "left": [_mark(p) for p in paths]}


def _helpers(brain, how):
    if brain.helpers.visible != how["now"]:
        raise ActionError(CHANGED)
    brain.helpers.show(how["was"])


def _volume(brain, how):
    pc = brain.actions.pc
    if how.get("now") and list(pc.volume_now() or ()) != how["now"]:
        raise ActionError("The volume has changed since, so I've left it.")
    pc.volume(how["to"], how.get("count", 0))
    if how.get("was") and how["to"] == "set":
        level = pc.volume_now()
        if level and level[1] != how["was"][1]:
            pc.volume("mute" if how["was"][1] else "unmute", 0)


def _lights(brain, how):
    lights = brain.actions.lights
    if lights is None or not lights.ready():
        raise ActionError("I can't reach your lights any more.")
    if isinstance(how["to"], list) != bool(lights.open()):
        raise ActionError("Your lights are switched another way now, so I've left them.")
    if lights.open():
        return lights.open().back(how["to"], how["now"])
    if brain.actions._locked():
        raise ActionError("The PC is locked, and I can only switch the lights while it's open.")
    if lights.playing():
        raise ActionError(f"That would bring Armoury Crate up over your game. Say \"lights {how['to']}\" if you want it anyway.")
    if lights.state() not in (how["now"], "unknown"):
        raise ActionError("The lights have been switched since, so I've left them.")
    return lights.switch(how["to"])


def _own_sound(brain, how):
    if "mic" in how["was"]:
        deed_changes._here(brain)
    if not brain.own_sound:
        raise ActionError("I can only do that while my display is on.")
    if any(brain.own_sound.bus.muted.get(k) != v for k, v in how["now"].items()):
        raise ActionError(CHANGED)
    said = [brain.own_sound.act("mute" if on else "unmute", what) for what, on in how["was"].items()]
    return " ".join(dict.fromkeys(said))


def _spotify_volume(brain, how):
    pc = brain.actions.pc
    if "now" not in how or pc.spotify_volume_now() != how["now"]:
        raise ActionError("Spotify's volume may have changed since. I've left it alone.")
    pc.spotify_volume("set", how["was"])


def _desktop(brain, how):
    """The same keys bring the windows back, but only until another one is opened."""
    if time.time() - how["at"] > 120:
        raise ActionError("That was a while ago, so I'd only be guessing which windows were up. Tell me which one you want.")
    brain.actions.pc.show_desktop()


def _ctrl_z(brain, how):
    hands = brain.actions
    if hands._locked():
        raise ActionError("The PC is locked, so I'm leaving the keyboard alone. Unlock it and ask me again.")
    if how["title"].lstrip("*● ") != hands.pc.front_title().lstrip("*● "):  # a star or dot: not saved yet
        raise ActionError(f"Click back into {how['title'] or 'that window'} first, then say it again.")
    from .headsup import input_seconds

    # A title alone doesn't tell us which edit the application's undo would affect.
    elapsed = time.monotonic() - how.get("at", 0)
    if not how["title"] or elapsed < 0 or elapsed > 120 or input_seconds(unknown=-1) < elapsed:
        raise ActionError("The last edit may have changed since. I've left the keyboard alone.")
    hands.pc.press("ctrl+z")
    return "I've pressed Ctrl+Z there. Say it's not all back and I'll press it again."


def captures():
    if IS_MAC:
        from .mac.pc import screenshots
        return set(screenshots().glob("Screenshot *.png"))
    homes = [Path.home(), *(Path(os.environ[k]) for k in ("OneDrive",) if os.environ.get(k))]
    return {p for h in homes for p in (h / "Pictures" / "Screenshots").glob("*.png")}


def _screenshot(brain, how):
    """Windows saved it, so he looks for the picture that was made just then."""
    found = [p for p in captures() if -2 < p.stat().st_mtime - how["at"] < 8]
    if len(found) != 1:
        raise ActionError("I can't find that screenshot. It would be in your Pictures, in Screenshots.")
    if found[0].stat().st_mtime != how["at"]:
        raise ActionError("The date on that picture differs from my receipt. I've left it alone.")
    _files(brain, files_how(brain, found))
    return "That screenshot is out of your Pictures."


def _sound(brain, how):
    s = brain.actions.sound
    if s is None or s.now() != how["now"]:
        raise ActionError("Sound has been moved since, so I've left it.")
    s.put_back(how["was"])
    if s.now() != how["was"]:
        raise ActionError("I couldn't move the sound back. It may not be connected any more.")


def _selection(brain, how):
    s = brain.selection
    said = s._undo("undo that") if s else None
    if said is None or s._changed:  # too long ago, or another window is in front
        raise ActionError(said or "That was too long ago for me to change it back. Ctrl+Z in that window may still do it.")
    return said


def _playlists(brain):
    if not brain.playlists:
        raise ActionError("Making playlists is switched off in my settings.")
    return brain.playlists


def _clipboard(brain, how):
    if not brain.copied or not brain.at_unlocked_computer():
        raise ActionError("I can't put that clipboard text back here.")
    brain.copied.put_back(how)


def _copied(brain, how):
    if not brain.copied:
        raise ActionError("Ctrl+Z in that window will take it out.")
    elapsed = time.monotonic() - how.get("at", 0)
    if elapsed < 0 or elapsed > 120 or brain.copied.idle() < elapsed:
        raise ActionError("The last edit may have changed since. I've left the paste alone.")
    brain.copied.undo(how["window"])


def _finish_form(brain, how):
    if not brain.finisher:
        raise ActionError("Ctrl+Z in those boxes will take it out.")
    return brain.finisher.undo_form(how)


def _memory(brain, how):
    said = brain.memory._put_back() if brain.memory and brain.memory._undo else None
    if not said:
        raise ActionError("I've really forgotten it by now, so you'd have to tell me again.")
    return said


def _correction(brain, how):
    if not brain.corrections or not brain.corrections.put(how["was"], [c["id"] for c in how["now"]]):
        raise ActionError(CHANGED)


def _tuner(brain):
    if not getattr(brain, "game_tuner", None):
        raise ActionError("Tuning games is switched off in my settings, so I can't put those back.")
    return brain.game_tuner


def _privacy(brain, how):
    if not brain.privacy:
        raise ActionError("Those switches are off in my settings. Windows' own are in its settings, under Privacy.")
    return brain.privacy.undo(how)


def _wifi_name(brain, how):
    if not brain.wifi:
        raise ActionError("Looking round your Wi-Fi is switched off in my settings.")
    return brain.wifi.undo(how)


def _inbox(brain):
    if not brain.inbox:
        raise ActionError("Sorting your inbox is switched off in my settings. They are in the folder I put them in.")
    return brain.inbox


def _changed(brain):
    if not brain.changed:
        raise ActionError("Keeping an eye on what changes is switched off in my settings, so I've left it.")
    return brain.changed


def _new_pc(brain, how):
    if not brain.new_pc:
        raise ActionError("Setting up computers is switched off in my settings.")
    return brain.new_pc.undo(how)


def _repair(brain, how):
    if not brain.actions.repairs:
        raise ActionError("Putting this computer right is switched off in my settings.")
    return brain.actions.repairs.undo(how)


def _mods(brain):
    if not getattr(brain, "mods", None):
        raise ActionError("Mods are switched off in my settings, so I can't take that one out.")
    return brain.mods


HOW = {
    **deed_changes.HOW,
    **{k.name: k.undo for k in KEPT},
    "print_queue": lambda b, h: b.print_jobs.undo(h),
    "spreadsheet": lambda b, h: b.spreadsheet.undo(h["id"]),
    "held_place": lambda b, h: b.workspaces.held.undo(h["id"]),
    "clean_slate": lambda b, h: _slate(b).undo(h),
    "tabs": lambda b, h: b.tab_cleaner.undo(h["id"]),
    "game_tuner": lambda b, h: _tuner(b).put_back(h["id"]),
    "mods": lambda b, h: _mods(b).undo(h["id"]),
    "privacy": _privacy,
    "pc_change": lambda b, h: _changed(b).undo(h),
    "new_pc": _new_pc,
    "self_backup": lambda b, h: b.self_backup.undo(),
    "walk": lambda b, h: b.walk.undo(h),
    "repair": _repair,
    "helpers": _helpers,
    "screenshots": lambda b, h: b.screenshots.undo(h),
    "downloads": lambda b, h: b.downloads.undo(h),
    "double_photos": lambda b, h: b.double_photos.undo(h),
    "double_files": lambda b, h: b.double_files.undo(h),
    "versions": lambda b, h: b.versions.undo(h),
    "backups": lambda b, h: b.backups.undo(h),
    "wifi_name": _wifi_name,
    "inbox": lambda b, h: _inbox(b).undo(h),
    "restore_recording": lambda b, h: b.recordings.files.undo(h),
    "pdf_marks": lambda b, h: b.pdf_jobs.undo(h),
    "edit_media": undo_edit,
    "calendar_add": lambda b, h: _outlook(b).undo_add(h["now"]),
    "calendar_delete": lambda b, h: _outlook(b).undo_delete(h["was"]),
    "calendar_change": lambda b, h: _outlook(b).undo_change(h["was"], h["now"]),
    "email_restore": lambda b, h: _outlook(b).undo_delete_email(h),
    "the_rest": lambda b, h: b.shown.rest.undo(h["id"]),
    "draft": _draft, "open": _open, "windows": _windows, "mode_off": _mode_off, "files": _files, "renamed": _renamed, "moved": _moved, "made": _made, "look": _look, "volume": _volume, "sound": _sound, "lights": _lights,
    "spotify_volume": _spotify_volume, "own_sound": _own_sound, "ctrl_z": _ctrl_z, "desktop": _desktop, "screenshot": _screenshot,
    "apple_note": _apple_note,
    "word_edit": lambda b, h: b.word_edit.undo(h),
    "essay": lambda b, h: b.essay.undo(h),
    "selection": _selection, "wrong_keyboard": lambda brain, how: brain.wrong_keyboard.undo(how), "copied": _copied, "clipboard": _clipboard, "finish_form": _finish_form, "memory": _memory, "correction": _correction,
    "unlike": lambda b, h: b.actions.pc.spotify("unlike", h["song"]),
    "forget_playlist": lambda b, h: _playlists(b).forget(h["uri"], h["name"]),
    "playlist_songs": lambda b, h: _playlists(b).put_back(h["uri"], h["was"], h["now"]),
    "shuffle": lambda b, h: b.actions.pc.spotify("shuffle", h["to"]),
}


def flipped(how: dict) -> dict | None:
    """How to do it again after it was taken back, or None if that has to be asked for afresh."""
    do = how["do"]
    if do == "ia" and "plans" in how:
        return {**how, "was": how["now"], "now": how["was"], "plans": how["plans"][::-1]}
    if do == "reminders":
        return {**how, "off": how["on"], "on": how["off"]}
    if do in ("settings", "centre", "easy", "paper_topics", "helpers", "self_backup", "new_pc", "own_sound", "page_watch", "screen_watch", "shown", "designs", "gadgets", "gadget_apps", "character", "repeat", "one_job", "reaction", "later", "trip", "leave", "place", "orders", "spending", "trackers", "group_projects", "run_out", "bills", "ia", "ia_plan", "exam_season", "headsup", "welcome_back", "layout", "note", "calendar_change", "correction", "backups", "wifi_name") or do == "my_note" and "many" not in how:
        return {**how, "was": how["now"], "now": how["was"]}
    if do == "playlist_songs":
        return {**how, "was": how["now"], "now": how["was"]}
    if do == "calendar_add":
        return {"do": "calendar_delete", "was": how["now"]}
    if do == "calendar_delete":
        return {"do": "calendar_add", "now": how["was"]}
    if do == "lights":
        return {**how, "to": how["now"], "now": how["to"]}
    if do == "renamed":
        return {**how, "moves": [[b, a] for a, b in how["moves"]]}
    if do == "look":
        return {k: v[::-1] if isinstance(v, list) else v for k, v in how.items()}
    if do == "moved" and not how.get("bin"):  # he asks before anything goes in the bin
        return {**how, "moves": [[b, a] for a, b in how["moves"]], "remake": not how.get("remake")}
    if do == "files":
        return {**how, "moves": [[b, a] for a, b in how["moves"]]}
    return None


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _lower(s: str) -> str:
    return s[:1].lower() + s[1:]

