"""The few facts worth saying on a return. No message, subject line, answer, draft or report belongs here."""
from __future__ import annotations

import re
from collections.abc import Hashable
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import clock, corrections
from .headsup import CALENDAR_TOO_OLD, _due_when, _event_key, _in, _work_key

SOON = timedelta(minutes=30)
PRESSING = timedelta(minutes=10)
TONIGHT = timedelta(hours=6)
WRITERS = ("whatsapp", "email")
JOBS = {"errands": "longer job", "research": "research", "legion": "legion", "skills": "skill", "plugins": "plugin", "lessons": "lesson notes", "vault_maker": "vault", "maker": "file", "workshop": "design", "gadgets": "little tool", "podcasts": "episode", "palaces": "memory palace", "reels": "highlight reel", "deals": "better price", "new_pc": "computer setup", "scam_check": "scam check"}
ORDER = ("missed", "unsent", "unknown", "asking", "failed", *WRITERS, "done", "project", "waiting", "sent", "event", "lesson", "work")


@dataclass(frozen=True)
class News:
    kind: str
    name: str
    at: datetime | None = None    # only for things still to come
    key: Hashable = ""            # identifies this particular notice on its owner's queue
    urgent: bool = False
    owner: str = ""


def short_name(name: str, fallback: str) -> str:
    """One short name. Don't read out addresses, links, numbers or a second line in a display name."""
    name = re.split(r"[\r\n<>;:!?]|\[\[", (name or ""))[0].strip(" .,-")
    if not name or len(name) > 52 or len(name.split()) > 7 or not any(c.isalpha() for c in name) or "@" in name or re.search(r"\b(?:https?|www)\b", name, re.I):
        return fallback
    return " ".join(name.split())


def _and(parts: list[str]) -> str:
    if len(parts) < 3:
        return " and ".join(parts)
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


def _clause(item: News, now: datetime) -> str:
    kind, name = item.kind, item.name
    if item.at:
        if kind == "work":
            return f"{name} is due {_due_when(item.at, now)}"
        return f"{name} starts {_in(clock.elapsed(item.at, now))}"
    if kind == "project":
        return f"the {name} project answered"
    if kind == "done":
        return f"your {name} " + ("are ready" if name == "lesson notes" else "is done")
    if kind == "asking":
        return f"your {name} needs an answer"
    if kind == "failed":
        return f"I couldn't finish your {name}"
    if kind == "unknown":
        return f"I couldn't confirm whether your message to {name} went"
    return f"your message to {name} " + {"sent": "went through", "unsent": "didn't go", "waiting": "hasn't gone yet",
                                        "missed": "still needs your go-ahead"}[kind]


def choose(news: list[News], now: datetime, *, quiet=False, limit=3) -> tuple[list[News], list[News]]:
    """The most important clauses first. Up to three people who wrote fit in one. Keep the rest for a question."""
    def urgent(i):
        return i.urgent or i.kind in ("missed", "unsent") or bool(i.at and clock.elapsed(i.at, now) <= PRESSING)

    active = [i for i in news if not i.at or i.at > now]
    unique = {}
    for i in sorted(active, key=lambda i: (not urgent(i), 0 if i.at and urgent(i) else 1, ORDER.index(i.kind))):
        unique.setdefault(("writer" if i.kind in WRITERS else i.kind, i.name.casefold()), i)
    top, rest, people, count = [], [], 0, 0
    for i in unique.values():
        writer = i.kind in WRITERS
        if (quiet and not urgent(i)) or (writer and people >= 3) or (count >= limit and not (writer and people)):
            rest.append(i)
        else:
            top.append(i)
            count += not (writer and people)
            people += writer
    return top, rest


def words(news: list[News], now: datetime, *, welcome="", more=0) -> str:
    """A single utterance. The question gets just what was left out, with times measured afresh."""
    names = [i.name for i in news if i.kind in WRITERS]
    parts = []
    for i in news:
        if i.kind in WRITERS:
            if names:
                parts.append(f"{_and(names)} wrote")
                names = []
        else:
            parts.append(_clause(i, now))
    if not parts:
        return ""
    if more:
        n = ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")[more] if more < 10 else str(more)
        parts.append(f"there {'are' if more != 1 else 'is'} {n} more thing{'s' if more != 1 else ''} if you ask me what you missed")
    line = _and(parts) + "."
    return f"Welcome back, {welcome} — {line}" if welcome else line[0].upper() + line[1:]


# ---------- only what his other watchers already know ----------
def messages(brain):
    actions = getattr(brain, "actions", None)
    chats = getattr(getattr(actions, "messages", None), "chats", None)
    return getattr(chats, "alerts", None), getattr(actions, "mail_alerts", None)


def _owners(brain):
    chats, mail = messages(brain)
    return {"whatsapp": chats, "email": mail, **{k: getattr(brain, k, None) for k in (*JOBS, "later", "projects", "headsup")}}


def _preview(attr, owner, since):
    if attr == "whatsapp":
        for key, name in owner.pending_names(since):
            yield News(attr, short_name(name, "someone"), key=key, owner=attr)
    elif attr == "email":
        for key, name, urgent in owner.pending_names(since):
            yield News(attr, short_name(name, "someone"), key=key, urgent=urgent, owner=attr)
    elif attr in JOBS and hasattr(owner, "pending_results"):
        for key, state, name in owner.pending_results(since):
            label = JOBS[attr]
            if name and attr in ("skills", "plugins", "vault_maker"):
                name = short_name(re.sub(r"[_-]+", " ", name.rpartition(":")[2]), "")
                if name:
                    label = f"{name} {label}"
            yield News(state, label, key=key, owner=attr)
    elif attr == "later":
        kinds = {"sent": "sent", "read": "sent", "delivered": "sent", "failed": "unsent", "waiting": "waiting", "missed": "missed"}
        for key, status, who in owner.pending_results(since):
            yield News(kinds.get(status, "unknown"), short_name(who, "your contact"), key=key, owner=attr)
    elif attr == "projects":
        for key, name in owner.pending_answers():
            yield News("project", short_name(name, "Claude"), key=key, owner=attr)


def pending(brain, since: float, now: datetime) -> list[News]:
    """Read only. Even a one-off subscription stays intact until its name is said."""
    items = [item for attr, source in _owners(brain).items() if source
             for item in _preview(attr, source, since) if item.key not in source._reporting]
    if nxt := coming(brain, now):
        items.append(nxt)
    return items


def covered(chosen, items):
    """One 'Omar wrote' can cover several alerts, including email and WhatsApp from the same person."""
    names = {i.name.casefold() for i in chosen if i.kind in WRITERS}
    return [i for i in items if i in chosen or (i.kind in WRITERS and i.name.casefold() in names)]


class Delivery:
    """Check again at the speaker. Exclude just these IDs during speech, without holding a queue lock over audio."""
    def __init__(self, brain, items):
        self.brain, self.items = brain, items
        self.active = []

    def begin(self, now: datetime) -> bool:
        owners = _owners(self.brain)
        for attr in {i.owner for i in self.items if i.owner}:
            owner = owners.get(attr)
            if not owner:
                return False
            wanted = [i for i in self.items if i.owner == attr]
            keys = {i.key for i in wanted}
            if attr == "headsup" and coming(self.brain, now) not in wanted:
                return False  # the event could have moved, or the work been handed in
            with owner._lock:
                if not keys.isdisjoint(owner._reporting):
                    return False
                if attr == "headsup":
                    if any(i.at <= now or i.key in owner.said or f"last {i.key}" in owner.said for i in wanted):
                        return False
                elif not set(wanted).issubset(_preview(attr, owner, 0)):
                    return False  # read on the phone, answered directly, or already announced
                owner._reporting.update(keys)
                self.active.append((owner, keys))
        return True

    def finish(self, heard: bool):
        for owner, keys in self.active:
            with owner._lock:
                try:
                    if heard:
                        owner.welcomed(keys)
                except Exception as e:
                    # A broken save or display callback mustn't strand another owner's alert.
                    print(f"[welcome back] {type(owner).__name__}: {type(e).__name__}")
                finally:
                    owner._reporting.difference_update(keys)
        self.active.clear()


def _cached(read, *args):
    """Toddle can have a timetable but no assignments, or vice versa."""
    try:
        return read(*args, wait=False) if read else ()
    except Exception:
        return ()


def coming(brain, now: datetime) -> News | None:
    """Pick just the next thing from the calendar cache and the timetable already on hand."""
    h = getattr(brain, "headsup", None)
    if not h:
        return None
    candidates = []
    if h.settings["events"] and not corrections.quiet("events") and h.events_at and timedelta() <= clock.elapsed(now, h.events_at) <= CALENDAR_TOO_OLD:
        for e in h.events:
            if corrections.leaves_out(e.get("subject") or "") or e.get("all_day") or not e.get("start") or not timedelta() < clock.elapsed(e["start"], now) <= SOON or re.match(r"cancell?ed\b", e.get("subject") or "", re.I):
                continue
            candidates.append(News("event", short_name(e.get("subject"), "your next event"), e["start"], _event_key(e)))
    needs = getattr(brain, "needs", None)
    if h.settings["school"] and needs:
        try:
            school = needs._toddle(refresh=False)
        except Exception:
            school = None
        for lesson in _cached(getattr(school, "lessons", None), now.date()):
            if lesson.get("start"):
                at = lesson["start"].replace(tzinfo=None)
                if now < at <= now + SOON:
                    key = _event_key({**lesson, "start": at})
                    candidates.append(News("lesson", short_name(lesson.get("subject"), "your next lesson"), at, key))
        work = list(_cached(getattr(school, "due_items", None), 0))
        work += [{**x, "due": x["when"]} for x in _cached(getattr(school, "deadlines", None), 0) if x.get("when")]
        for item in work:
            due = item.get("due")
            if corrections.leaves_out(f"{item.get('subject') or ''} {item.get('title') or ''}") or not isinstance(due, datetime) or item.get("overdue") or due.date() != now.date() or not now < due <= now + TONIGHT:
                continue
            name = short_name(item.get("subject"), "")
            candidates.append(News("work", f"your {name} work" if name else "an assignment", due, _work_key(item)))
    seen = set()
    for i in sorted(candidates, key=lambda i: i.at):
        same = i.name.casefold(), i.at  # a deadline may also be on the school calendar
        if same in seen:
            continue
        seen.add(same)
        if i.key not in h.said and f"last {i.key}" not in h.said and i.key not in h._reporting and h.turn(i.key, now) == "now":
            return News(i.kind, i.name, i.at, i.key, owner="headsup")
    return None
