"""What needs the user today, for the home screen, the phone page and "what needs me?": schoolwork due by tomorrow night,
tests, IA dates and the step of an IA plan whose week ends today, an email or a job waiting for a yes, and people waiting
for a reply (replies.py).

It is looked at every few seconds, so it only uses what is known already: no model, no WhatsApp, no Outlook. Toddle alone is
read again now and then, in the background. What is overdue is left out on purpose. Anything can be waved away, for good.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import corrections
from .conversation import shown
from .personality import normalize

SCHOOL_KEPT = 12 * 3600                    # seconds Toddle's answers are still worth showing, with their time
READ_AGAIN = timedelta(hours=1)            # how old they get before they are read again
TRY_AGAIN = 30 * 60                        # seconds, when that didn't work
SAY_WHEN = timedelta(minutes=90)           # from this age on he says when he looked
PRESSING = timedelta(hours=6)              # due this soon, it stands out
KEPT = timedelta(hours=12)                 # an email nobody said yes to
GOOD_FOR = 5                               # seconds one look serves everyone who asks
MOST_SPOKEN = 4

_ME = r"(?:me|my attention)"
_ASKED = re.compile(
    rf"(?:(?:so|and) )?(?:(?:show|tell)(?: me)? )?(?:what|which things?)(?:'s| is| are)?(?: there)?(?: that)?(?: still)? needs? {_ME}(?: (?:for|to do))?(?: (?:right )?now| today| next| most)*|"
    rf"(?:is there |have you got |do you have )?(?:anything|something)(?: else)?(?: that)?(?: still)? needs? {_ME}(?: (?:right )?now| today)*|"
    rf"does (?:anything|something)(?: else)?(?: still)? need {_ME}(?: (?:right )?now| today)*|"
    r"(?:show(?: me)? )?(?:what|which things?)(?:'s| is| are) (?:still )?waiting (?:for|on) me(?: (?:right )?now| today)*|"
    r"is (?:anything|something) (?:still )?waiting (?:for|on) me(?: (?:right )?now| today)*|"
    r"(?:show(?: me)?|open|bring up|pull up) (?:the |my )?(?:things? that needs? me|needs me list)")


def asked_for(text: str) -> bool:
    return bool(_ASKED.fullmatch(normalize(text)))


def _hour(at: datetime) -> str:
    return f"{at:%H:%M}"


def _spoken(at: datetime) -> str:
    return at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _in(left: timedelta) -> str:
    m = max(1, round(left.total_seconds() / 60))
    return f"in {m} min" if m < 60 else f"in {m // 60} h{f' {m % 60} min' if m % 60 and m < 180 else ''}"


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.lower()))


class Needs:
    def __init__(self, brain, path: Path | None = None, now=datetime.now):
        self.brain, self.path, self.now = brain, path, now
        self.events = lambda: None      # today's calendar as the home screen has it, or None. Set by main
        self.hold = lambda: False       # true while nothing is to be read in the background
        self._school = None             # Toddle, for as long as its answers are worth showing
        self._tried = -1e9
        self._last: tuple[float, list[dict]] = (-1e9, [])
        self._left_out = 0  # of what the user told him not to bring up
        self._lock = threading.RLock()
        self._gone: dict[str, str] = {}  # what was waved away: key -> the day
        try:
            kept = json.loads(path.read_text(encoding="utf-8")) if path else {}
            self._gone = {str(k): str(v) for k, v in kept.items()} if isinstance(kept, dict) else {}
        except (OSError, ValueError):
            pass

    # ---------- the list ----------
    def items(self) -> list[dict]:
        """Most urgent first: {"key", "kind", "title", "note", "when", "hot", "due", "said"}, and "text" (to read there) or
        "ask" (what to say to Jarvis about it). What others wrote is in "note" only."""
        with self._lock:
            at, found = self._last
            if time.monotonic() - at < GOOD_FOR:
                return found
            found, self._left_out = [], 0
            for look in (self._waiting, self._schoolwork, self._tracked, self._team, self._run_out, self._people):
                try:
                    found += look()
                except Exception as e:  # the others still stand
                    print(f"[needs] {look.__name__}: {e.__class__.__name__}: {e}")
            found = sorted((i for i in found if i["key"] not in self._gone), key=lambda i: i.pop("order"))
            self._last = time.monotonic(), found
            return found

    def picture(self) -> dict:
        """For the pages. sure: whether an empty list means that there is nothing."""
        return {"items": self.items(), "sure": self._read_at() is not None}

    def skip(self, key: str) -> bool:
        """Leave this one out from now on."""
        with self._lock:
            if not any(i["key"] == key for i in self.items()):
                return False
            old = (self.now() - timedelta(days=30)).date().isoformat()
            self._gone = {**{k: d for k, d in self._gone.items() if d > old}, key: self.now().date().isoformat()}
            self._last = (-1e9, [])
            self._save()
            from .deed_changes import dismissed
            dismissed(self.brain, key, self._gone[key])
            return True

    def _save(self):
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self._gone, ensure_ascii=False), encoding="utf-8")
            except OSError as e:
                print(f"[needs] not saved: {e}")

    # ---------- waiting for the user's word ----------
    def _waiting(self) -> list[dict]:
        out, a = [], getattr(self.brain, "actions", None)
        p, lapsed = getattr(a, "pending", None), getattr(a, "lapsed", None)
        if p is not None and p.sending:
            out.append(self._message(p.about, a.last_draft, p.question, datetime.fromtimestamp(p.asked), time.time() < p.expires))
        elif lapsed and self.now() - datetime.fromtimestamp(lapsed[0]) < KEPT and a.unsent():
            out.append(self._message("", a.last_draft, "", datetime.fromtimestamp(lapsed[0]), False))
        for jobs, kind in ((getattr(self.brain, "skills", None), "skill"), (getattr(self.brain, "plugins", None), "plugin")):
            for job in getattr(jobs, "jobs", ()):
                if job["state"] == "asking" and job.get("question"):
                    at = datetime.fromisoformat(job.get("ended") or job["asked"])
                    name = re.sub(r"[-_]+", " ", str(job.get("name") or "").rpartition(":")[2])
                    title = f"Your {name} {kind} has a question" if name else f"A {kind} of yours has a question"
                    out.append({"key": f"{kind} {job['asked']}", "kind": "yes", "title": title, "note": shown(job["question"]), "when": self._since(at), "hot": False,
                                "due": "", "said": f"{title[:1].lower() + title[1:]}", "ask": f"how's the {kind} going?", "order": (1, at)})
        return out

    def _message(self, about: str, draft: str, question: str, at: datetime, live: bool) -> dict:
        """An email or message that is written. live: a yes would send it now."""
        if about:  # a chat message, or one for a Claude project
            what = re.sub(r", (?:not sent yet, )?saying:.*", "", about, flags=re.S).removeprefix("A ").replace("project_send", "Message")
            title, text = what[:1].upper() + what[1:], about.partition("saying: ")[2] or question
        else:
            head, _, text = draft.partition("\n\n")
            to = re.search(r"^To: (.+)$", head, re.M)
            title = f"Email to {re.sub(r' *<[^>]*>', '', to[1]).strip()}" if to else "Your email"
        return {"key": f"message {at:%Y-%m-%d %H:%M:%S}", "kind": "yes", "title": title, "when": self._since(at), "hot": False, "due": "", "text": text.strip(),
                "note": "Written and waiting for your yes" if live else "Written, but I haven't sent it. Say “send the email” if it should go",
                "said": f"your {title[:1].lower() + title[1:]} is written and {'waiting for your yes' if live else 'not sent'}".replace("your your", "your"), "order": (1, at)}

    def _since(self, at: datetime) -> str:
        return f"since {_hour(at)}" if at.date() == self.now().date() else f"since {at:%A}"

    # ---------- school ----------
    def _toddle(self, refresh=True):
        """Toddle as last read, however long ago within reason. None if it never was."""
        t = getattr(getattr(self.brain, "actions", None), "toddle", None)
        if t is None or not t.connected:
            return None
        read = datetime.fromtimestamp(t._data.get("at", 0))
        if refresh and self.now() - read > READ_AGAIN and time.monotonic() - self._tried > TRY_AGAIN and not self.hold():
            self._tried = time.monotonic()
            t.refresh_soon()
        if self._school is None or self._school._data.get("at") != t._data.get("at"):
            self._school = t.further(t.ahead, SCHOOL_KEPT, t.file.name)
            self._school._data, self._school.now = t._data, self.now
        return self._school if self._school.fresh() else None

    def _look_now(self) -> bool:
        """Read Toddle there and then if it never was: "nothing needs you" is worth a few seconds. True if there is something new."""
        t = getattr(getattr(self.brain, "actions", None), "toddle", None)
        if t is None or not t.connected or self._read_at():
            return False
        try:
            t.due_items(1)
        except Exception as e:  # the answer then says that it couldn't be looked at
            print(f"[needs] {e}")
        with self._lock:
            self._last = (-1e9, [])
        return self._read_at() is not None

    def _read_at(self) -> datetime | None:
        t = self._toddle()
        return datetime.fromtimestamp(t._data["at"]) if t else None

    def _schoolwork(self) -> list[dict]:
        now, t, out, known = self.now(), self._toddle(), [], []
        tomorrow = now.date() + timedelta(days=1)

        def add(kind: str, subject: str, title: str, at: datetime | date, note: str, verb: str, order: int):
            timed = isinstance(at, datetime) and (at.hour or at.minute)
            day = at.date() if isinstance(at, datetime) else at
            if day > tomorrow or day < now.date() or (timed and at <= now):
                return
            about = _words(f"{subject} {title}") - {"due", "test", "the", "and"}
            if any(day == d and (about <= w or w <= about) for d, w in known):
                return  # the school calendar and the assignment, for the same thing
            known.append((day, about))
            if corrections.leaves_out(f"{subject} {title}"):
                self._left_out += 1
                return
            called = title if not subject or subject.lower() in title.lower() else f"{subject}, {title}"
            when = "today" if day == now.date() else "tomorrow"
            hot = verb == "due" and bool(timed) and at - now <= PRESSING
            out.append({"key": f"{kind} {day} {called}", "kind": kind, "title": called, "note": note, "hot": hot,
                        "when": (f"due {_hour(at)} {when}" if verb else f"{when} {_hour(at)}") if timed else f"{verb} {when}".strip(),
                        "due": at.isoformat() if timed else "", "said": f"{called} is {verb} {when}".replace("  ", " ") + (f" at {_spoken(at)}" if timed else ""),
                        "order": (0 if hot else 2 if when == "today" else 4, datetime(day.year, day.month, day.day, *((at.hour, at.minute) if timed else (23, 59))))})
        if t:
            old = now - datetime.fromtimestamp(t._data["at"])
            note = "Not handed in" + (f" when I looked at {_hour(now - old)}" if old > SAY_WHEN else " yet")
            try:
                for x in t.due_items(1, wait=False):
                    if x["due"] and not x["overdue"]:
                        add("work", x["subject"], x["title"], x["due"], note, "due", 0)
            except Exception as e:  # Toddle gives its parts one by one, and one can be missing
                print(f"[needs] {e}")
        ias = getattr(self.brain, "ias", None)
        if ias:
            done = ias.kept["done"]
            dates = {**ias._due(), **{name: x for name in ias.extras() if (x := ias.next_item(name))}}
            for name, x in dates.items():
                if name not in done:
                    step = ias.plan.coming(name)
                    add("ia", name, x["title"], x["when"], f"Next step: {step[:1].lower() + step[1:]}" if step else "From your school calendar", "due", 0)
            for name, plan in ias.plan.plans.items():
                step = next((s for s in plan["steps"] if not s["done"] and s.get("by") == now.date().isoformat()), None)
                if step and name not in done and not corrections.leaves_out(ias.plan.called(name)):
                    called = ias.plan.called(name)
                    out.append({"key": f"step {step['by']} {name}", "kind": "ia", "title": f"This week's {called} step", "note": step["do"], "when": "by tonight", "hot": False,
                                "due": "", "said": f"this week's {called} step is for today", "order": (5, now)})
        if t:
            try:
                for x in t.tests(1, wait=False):
                    add("test", x["subject"], x["title"], x["when"], "A test", "", 0)
            except Exception as e:
                print(f"[needs] {e}")
        return out

    def _tracked(self) -> list[dict]:
        """What he tracks for the user (trackers.py) that is due by tomorrow night."""
        it, today = getattr(self.brain, "trackers", None), self.now().date()
        out = []
        found = corrections.without(it.due_by(today + timedelta(days=1)) if it else [], lambda x: f"{x['list']} {x['name']}")
        self._left_out += found.left_out
        for x in found:
            when = "today" if x["due"] == today else "tomorrow"
            out.append({"key": f"track {x['due']} {x['list']} {x['name']}", "kind": "work", "title": x["name"], "note": x["step"] or f"One of your {x['list']}", "when": f"due {when}", "hot": False, "due": "",
                        "said": f"{x['name']} is due {when}", "order": (2 if when == "today" else 4, datetime(x["due"].year, x["due"].month, x["due"].day, 23, 59))})
        return out

    def _team(self) -> list[dict]:
        """What is late or due by tomorrow night in the user's group projects (group_projects.py), theirs and the others'."""
        it, today = getattr(self.brain, "group_projects", None), self.now().date()
        out = []
        found = corrections.without(it.due_by(today + timedelta(days=1)) if it else [], lambda x: f"{x['project']} {x['name']}")
        self._left_out += found.left_out
        for x in found:
            days, who = (x["due"] - today).days, "You" if x["who"] == "me" else x["who"] or "Nobody"
            when = "due tomorrow" if days == 1 else "due today" if not days else "was due yesterday" if days == -1 else f"was due {-days} days ago"
            out.append({"key": f"team {x['due']} {x['key']}", "kind": "work", "title": f"{x['name'][:1].upper()}{x['name'][1:]}", "note": f"{who}, {x['project']}", "when": when, "hot": False, "due": "",
                        "said": f"{x['name']}, {'yours' if who == 'You' else 'with nobody on it' if who == 'Nobody' else f'from {who}'}, {when}", "order": (2 if days <= 0 else 4, datetime(x["due"].year, x["due"].month, x["due"].day, 23, 59))})
        return out

    def _run_out(self) -> list[dict]:
        """What runs out by tomorrow night: a form that is due back, a voucher, a warranty (run_out.py)."""
        it, today = getattr(self.brain, "run_out", None), self.now().date()
        out = []
        found = corrections.without(it.due_by(today + timedelta(days=1)) if it else [], lambda x: x["name"])
        self._left_out += found.left_out
        for x in found:
            when = f"{'due' if x['form'] else 'runs out'} {'today' if x['on'] == today else 'tomorrow'}"
            name = f"{x['name'][:1].upper()}{x['name'][1:]}"
            out.append({"key": f"run out {x['on']} {x['key']}", "kind": "work", "title": name, "note": "To hand in" if x["form"] else "", "when": when, "hot": False, "due": "",
                        "said": f"{name} {'is ' if x['form'] else ''}{when}", "order": (2 if x["on"] == today else 4, datetime(x["on"].year, x["on"].month, x["on"].day, 23, 59))})
        return out

    # ---------- people ----------
    def _people(self) -> list[dict]:
        replies, now, out = getattr(self.brain, "replies", None), self.now(), []
        events = [e for e in self.events() or [] if not e["all_day"] and datetime.fromisoformat(e["start"]) > now]
        for p in replies.known() if replies and hasattr(replies, "known") else []:
            who, asks = shown(p["who"]), shown(p.get("asks") or "").strip()
            event = next((e for e in events if _words(who) & _words(e["title"])), None)  # "Padel with Omar"
            timed = p["at"].hour or p["at"].minute
            out.append({"key": f"reply {p.get('id', who)} {p['at'].isoformat()}", "kind": "reply", "title": event["title"] if event else who,
                        "note": f"{who if event else ''} {asks}".strip()[:1].upper() + f"{who if event else ''} {asks}".strip()[1:] if asks else f"{who + ' is w' if event else 'W'}aiting for a reply on {p['app']}",
                        "when": _in(datetime.fromisoformat(event["start"]) - now) if event else self._since(p["at"]) if timed or p["at"].date() != now.date() else "today",
                        "hot": False, "due": "", "said": f"{p['who']} is waiting for a reply", "ask": "who needs a reply?", "order": (3, p["at"])})
        return out

    # ---------- asked ----------
    def answer(self, user: str = "sir") -> str:
        found = self.items()
        if not found and self._look_now():
            found = self.items()
        if not found:
            return f"Nothing {'else ' if self._left_out else ''}needs you just now, {user}." + ("" if self._read_at() else " I haven't been able to look at Toddle, though.")
        first = "One thing needs" if len(found) == 1 else f"{('Two', 'Three', 'Four', 'Five', 'Six')[len(found) - 2] if len(found) < 7 else len(found)} things need"
        listed = [i["said"][:1].upper() + i["said"][1:] for i in found[:MOST_SPOKEN]]
        more = len(found) - MOST_SPOKEN
        return f"{first} you, {user}. {'. '.join(listed)}." + (f" The other {'one is' if more == 1 else f'{more} are'} on my display." if more > 0 else "")

    # ---------- the phone's day ----------
    def day(self) -> dict:
        """{"next", "needs", "weather"}, each None when there is nothing to go by."""
        return {"next": self._next(), "needs": self.picture(), "weather": self._weather()}

    def today(self) -> list[dict] | None:
        """Today by the hour, for a page with room for it: the calendar, the lessons and the reminders, what is in two of them once.
        "when" is "past", "now", "next" or "later". None if none of it could be read."""
        now, t, found = self.now(), self._toddle(), []
        events = self.events()
        for e in events or []:
            found.append((datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"]), e["title"], e.get("where") or "", bool(e["all_day"])))
        try:
            for x in t.lessons(now.date(), wait=False) if t else []:
                a, b = x["start"].replace(tzinfo=None), (x.get("end") or x["start"]).replace(tzinfo=None)
                if not any(a == o[0] and not o[4] for o in found) and not corrections.leaves_out(x["subject"]):
                    found.append((a, b, x["subject"], x["room"] or "", False))
        except Exception as e:
            print(f"[needs] lessons: {e}")
        reminders = getattr(self.brain, "reminders", None)
        found += [(r.at, r.at, r.what[:1].upper() + r.what[1:], "", False) for r in (reminders.coming() if reminders else []) if r.kind == "reminder" and r.what and r.at.date() == now.date()]
        if events is None and t is None and not found:
            return None
        out, ahead = [], False
        for a, b, title, where, whole in sorted(found, key=lambda x: (not x[4], x[0])):
            state = "now" if whole or a <= now < b else "past" if a <= now else "later" if ahead else "next"
            ahead = ahead or state == "next"
            out.append({"at": "" if whole or a.date() != now.date() else _hour(a), "to": _hour(b) if b > a and not whole else "", "title": title, "where": where, "when": state})
        return out

    def _next(self) -> dict | None:
        now, t, out, tomorrow = self.now(), self._toddle(), [], []
        events = self.events()
        for e in events or []:
            if not e["all_day"]:
                out.append((datetime.fromisoformat(e["start"]), e["title"], e.get("where") or ""))
        lessons = None
        try:
            if t:
                lessons = t.lessons(now.date(), wait=False)
                out += [(x["start"].replace(tzinfo=None), x["subject"], x["room"]) for x in lessons]
                tomorrow = [(x["start"].replace(tzinfo=None), x["subject"], x["room"]) for x in t.lessons(now.date() + timedelta(days=1), wait=False)]
        except Exception as e:
            print(f"[needs] lessons: {e}")
        reminders = getattr(self.brain, "reminders", None)
        out += [(r.at, r.what[:1].upper() + r.what[1:], "") for r in (reminders.coming() if reminders else []) if r.kind == "reminder" and r.what]
        ahead = sorted(x for x in out if x[0] > now and x[0].date() == now.date())
        if ahead:
            at, title, where = ahead[0]
            return {"title": "Next", "when": _in(at - now), "text": ", ".join(filter(None, (title, _hour(at), where)))}
        if tomorrow:
            at, title, where = min(tomorrow)
            return {"title": "Tomorrow", "when": _hour(at), "text": ", ".join(filter(None, (f"Starts with {title}", where)))}
        return {"title": "Next", "when": "", "text": "Nothing else today"} if events is not None else None

    def _weather(self) -> dict | None:
        service = getattr(self.brain, "weather", None)
        w = service.latest() if service else None
        if not w or w.get("temp") is None or time.time() - w.get("fetched", 0) > 3 * 3600:
            return None
        today = (w.get("days") or [None])[0]
        line = w.get("headline") or w["text"] + (f", up to {round(today['max'])}°" + (f", {today['rain']}% chance of rain" if (today.get("rain") or 0) >= 20 else "") if today else "")
        return {"temp": f"{round(w['temp'])}°", "text": line, "icon": w.get("icon", "cloud"), "day": w.get("is_day", True)}


def make_needs(cfg, brain) -> Needs:
    return Needs(brain, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_needs.json")
