"""The few facts worth saying on a return. No message, subject line, answer, draft or report belongs here."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from .headsup import CALENDAR_TOO_OLD, _due_when, _event_key, _in, _work_key

SOON = timedelta(minutes=30)
PRESSING = timedelta(minutes=10)
TONIGHT = timedelta(hours=6)
WRITERS = ("whatsapp", "email")
JOBS = {"research": "research", "skills": "skill", "plugins": "plugin", "lessons": "lesson notes", "vault_maker": "vault"}
ORDER = ("missed", "unsent", "unknown", "asking", "failed", *WRITERS, "done", "project", "waiting", "sent", "event", "lesson", "work")


@dataclass(frozen=True)
class News:
    kind: str
    name: str
    at: datetime | None = None    # only for things still to come
    key: str = ""                 # the source's own id, for checking again before saying it
    urgent: bool = False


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
        return f"{name} starts {_in(item.at - now)}"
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
        return i.urgent or i.kind in ("missed", "unsent") or bool(i.at and i.at - now <= PRESSING)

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


def take(brain, since: float) -> list[News]:
    """Take from the owners under their own locks, including what will wait for 'what did I miss?'."""
    chats, mail = messages(brain)
    out = []
    if chats:
        out += [News("whatsapp", short_name(name, "someone"), key=key) for key, name in chats.take_names(since)]
    if mail:
        out += [News("email", short_name(name, "someone"), key=key, urgent=urgent) for key, name, urgent in mail.take_names(since)]
    for attr, job in JOBS.items():
        results = getattr(getattr(brain, attr, None), "take_results", None)
        if not results:
            continue
        for state, name, asked in results(since):
            label = job
            if name and attr in ("skills", "plugins", "vault_maker"):
                name = short_name(re.sub(r"[_-]+", " ", name.rpartition(":")[2]), "")
                if name:
                    label = f"{name} {job}"
            out.append(News(state, label, key=f"{attr} {asked}" if state == "asking" and asked else ""))
    later = getattr(brain, "later", None)
    if later:
        kinds = {"sent": "sent", "read": "sent", "delivered": "sent", "failed": "unsent", "waiting": "waiting", "missed": "missed"}
        out += [News(kinds.get(status, "unknown"), short_name(who, "your contact"), key=key) for status, who, key in later.take_results(since)]
    return out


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
    if h.settings["events"] and h.events_at and timedelta() <= now - h.events_at <= CALENDAR_TOO_OLD:
        for e in h.events:
            if e.get("all_day") or not e.get("start") or not now < e["start"] <= now + SOON or re.match(r"cancell?ed\b", e.get("subject") or "", re.I):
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
            if not isinstance(due, datetime) or item.get("overdue") or due.date() != now.date() or not now < due <= now + TONIGHT:
                continue
            name = short_name(item.get("subject"), "")
            candidates.append(News("work", f"your {name} work" if name else "an assignment", due, _work_key(item)))
    seen = set()
    for i in sorted(candidates, key=lambda i: i.at):
        same = i.name.casefold(), i.at  # a deadline may also be on the school calendar
        if same in seen:
            continue
        seen.add(same)
        if i.key not in h.said and f"last {i.key}" not in h.said and h.turn(i.key, now) == "now":
            return i
    return None
