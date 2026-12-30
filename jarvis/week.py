"""Your week in 30 seconds: "show my week", and by itself every Friday evening.

A short film on the HUD (hud/static/week.js) of what the user studied, played and finished, told by Jarvis. Everything in
it is something he saw himself: study sessions timed with him (focus.py), games on the screen (gaming.py), steps ticked off
the IA plan, work he watched turn to handed in on Toddle, notes, quiz topics and what he did for them (deeds.py). What he
can't know he leaves out, a part with nothing in it isn't shown, and work that is late is never brought up. No model calls.

A week is the seven days that end today, so on a Friday it runs from Saturday to Friday.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from .aloud import Say
from .deeds import MOST
from .focus import _join, spent
from .reminders import _CLOCK, _WEEKDAYS, read_clock, tidy

LOOK_EVERY = 10.0                 # seconds between looks at what is being played
KEEP = timedelta(days=35)         # how long play and handed-in work are remembered
QUIET = (23, 8)                   # he doesn't start it by himself between these hours
OFFERED = timedelta(seconds=75)   # how long "yes" means "show it"
WORDS_A_SECOND = 3.0              # about how fast he talks, for when he is muted
NOT_NAMED = "your game"           # gaming.py's word for one it doesn't know

_DAYS = "|".join(_WEEKDAYS)
_LENGTH = r"(?: in (?:30|thirty|half a) (?:seconds|minute))"
_RECAP = r"(?:recap|review|film|movie|summary|highlights|replay|story)"
_MINE = rf"(?:my (?P<last>last |past )?week{_LENGTH}?|(?:my|the) (?:weekly {_RECAP}|week in review)|(?:the|a|my) {_RECAP} of my (?P<last2>last |past )?week|my week(?:'s)? {_RECAP})"
_SEE = r"(?:(?:i want to|i'd like to|let me|let's|let us) )?(?:show|show me|play|play me|give me|see|watch|run|do)(?: again)?"
_SHOW = re.compile(rf"(?:{_SEE} )?{_MINE}(?: again)?|(?:recap|sum up|wrap up|summari[sz]e|review) my (?P<last3>last |past )?week{_LENGTH}?|week in review|weekly recap|"
                   rf"{_SEE} (?P<last4>last) week|recap (?P<last5>last) week|"
                   r"(?:so )?(?:how was|how did) (?:my|this|(?P<last6>last|my last)) week(?: go)?|what (?:did i (?:do|get done|finish|achieve)|have i (?:done|finished|got done)) (?:this|(?P<last7>last)) week")
_BARE = re.compile(r"my (?:last |past )?week")  # said alone it could be about anything
_BY_ITSELF = rf"(?:by yourself|automatically|on (?:{_DAYS})s?|every (?:week|{_DAYS}))"
_OFF = re.compile(rf"(?:stop|don't|do not|no more|quit)(?: (?:show|showing|play|playing|do|doing))?(?: me)? (?:my week|(?:my|the) weekly {_RECAP})(?: {_BY_ITSELF})?(?: any ?more)?|"
                  rf"(?:turn|switch) off (?:my|the) weekly {_RECAP}|(?:turn|switch) (?:my|the) weekly {_RECAP} off")
_ON = re.compile(rf"(?:turn|switch) on (?:my|the) weekly {_RECAP}|(?:turn|switch) (?:my|the) weekly {_RECAP} on|"
                 rf"(?:start showing|show)(?: me)? my week (?:every week|by yourself|automatically)(?: again)?")
_WHEN = rf"(?:every (?P<day>{_DAYS})|on (?P<days>{_DAYS})s)(?: (?P<part>morning|afternoon|evening|night))?(?: at (?P<at>{_CLOCK}))?(?: in the (?P<part2>morning|afternoon|evening))?"
_SET = re.compile(rf"(?:(?:start showing|show|play|do|move)(?: me)? (?:my week|(?:my|the) weekly {_RECAP})(?: to)? {_WHEN}|{_WHEN.replace('?P<', '?P<x')} (?:show|play|do)(?: me)? (?:my week|(?:my|the) weekly {_RECAP}))(?: again)?")
_YES = re.compile(r"(?:yes|yeah|yep|sure|ok|okay|go on|go ahead|go for it|show me|show it|show it to me|play it|do it|let's see|let's see it|why not)(?: (?:please|then|go ahead|go on|show me|show it|play it|let's see it))?")
_NO = re.compile(r"(?:no|nope|not now|later|maybe later|not today|no thanks|no thank you)")


def _number(n: int) -> str:
    return "zero one two three four five six seven eight nine ten eleven twelve".split()[n] if n <= 12 else str(n)


def _count(n: int, one: str, many: str = "") -> str:
    return f"{_number(n)} {one if n == 1 else many or one + 's'}"


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _some(items: list[str], most: int, others: str) -> str:
    """ "a, b and three others"."""
    return _join(items if len(items) <= most else [*items[:most], f"{_number(len(items) - most)} {others}"])


def _tidy_seconds(seconds: float) -> str:
    """As said: past ten hours nobody wants the minutes."""
    return spent(round(seconds / 3600) * 3600) if seconds >= 36000 else spent(seconds)


class Diary:
    """What nothing else in Jarvis writes down: how long each game was played, and when schoolwork was handed in."""

    def __init__(self, path: Path | None = None, now=datetime.now, clock=time.monotonic):
        self.path, self.now, self._clock = path, now, clock
        self.kept: dict = {"since": now().isoformat(timespec="seconds"), "games": [], "handed": [], "waiting": {}, "set": {}, "shown": ""}
        self.new = True             # nothing was kept before this run
        self._lock = threading.RLock()
        self._at: float | None = None
        self._saved = 0.0
        self._toddle = None
        if path and path.exists():
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
                datetime.fromisoformat(d["since"])
                [(datetime.fromisoformat(g["start"]), float(g["seconds"]), g["game"]) for g in d["games"]]
                [(datetime.fromisoformat(h["at"]), h["title"]) for h in d["handed"]]
                self.kept.update({k: d[k] for k in self.kept if isinstance(d.get(k), type(self.kept[k]))})
                self.new = False
            except (OSError, ValueError, TypeError, KeyError) as e:
                print(f"(what I kept about your weeks couldn't be read: {e})")

    def save(self):
        with self._lock:
            self._saved = self._clock()
            old = (self.now() - KEEP).isoformat()
            self.kept["games"] = [g for g in self.kept["games"] if g["start"] > old]
            self.kept["handed"] = [h for h in self.kept["handed"] if h["at"] > old]
            if not self.path:
                return
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_name(self.path.name + ".new")
                new.write_text(json.dumps(self.kept, ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            except OSError as e:
                print(f"(what I keep about your weeks couldn't be saved: {e})")

    def played(self, game: str | None):
        """Called every LOOK_EVERY seconds or so with the game on the screen."""
        with self._lock:
            now, before = self._clock(), self._at
            self._at = now if game else None
            if not game or game == NOT_NAMED or before is None:
                if not game and before is not None:
                    self.save()
                return
            gone = now - before
            if gone > LOOK_EVERY * 3:  # the PC was asleep, or too busy to look: not known to be play
                return
            last = self.kept["games"][-1] if self.kept["games"] else None
            here = self.now()
            if last and last["game"] == game and last["start"][:10] == here.date().isoformat() \
                    and here - datetime.fromisoformat(last["start"]) < timedelta(seconds=last["seconds"] + 600):
                last["seconds"] += gone
            else:
                self.kept["games"].append({"game": game, "start": (here - timedelta(seconds=gone)).isoformat(timespec="seconds"), "seconds": gone})
            if now - self._saved > 60:
                self.save()

    def look_back(self, folder: Path):
        """The first time: game mode's comings and goings are in the debug log, which goes back two weeks."""
        on: dict[str, tuple[datetime, str]] = {}  # which run -> the game that began, and when
        found = []
        for f in sorted(Path(folder).glob("jarvis-*.jsonl"), key=lambda f: (f.name[:17], len(f.name), f.name)):
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                if '"game_mode"' not in line:
                    continue
                try:
                    e = json.loads(line)
                    if e["event"] != "game_mode":
                        continue
                    at, run = datetime.fromisoformat(e["ts"]), e["session"]
                except (ValueError, KeyError, TypeError):
                    continue
                if run in on:
                    start, game = on.pop(run)
                    if 0 < (at - start).total_seconds() < 12 * 3600 and game != NOT_NAMED:
                        found.append({"game": game, "start": start.isoformat(timespec="seconds"), "seconds": (at - start).total_seconds()})
                if e.get("on") and e.get("game"):
                    on[run] = (at, str(e["game"]))
        with self._lock:
            now = self.now().isoformat()
            self.kept["games"] = [g for g in sorted(found, key=lambda g: g["start"]) if g["start"] < now] + self.kept["games"]
            if found:
                self.kept["since"] = min(self.kept["since"], found[0]["start"], *(g["start"] for g in found))
            self.save()

    def school(self, data: dict | None):
        """What Toddle last said (never looked up for this). Work that wasn't in and now is was handed in since."""
        if not data or data is self._toddle:
            return
        self._toddle = data
        from .toddle import _clean, subject

        with self._lock:
            waiting, changed = self.kept["waiting"], False
            for t in [*(data.get("upcoming") or []), *(data.get("overdue") or [])]:
                key, state = str(t.get("id") or ""), str(t.get("state") or "")
                if not key or not t.get("title"):
                    continue
                if state.startswith("TURNED_IN"):
                    if waiting.pop(key, None):
                        self.kept["handed"].append({"at": self.now().isoformat(timespec="seconds"), "title": _clean(t["title"]),
                                                    "subject": subject(t["course"]) if t.get("course") else ""})
                        changed = True
                elif state != "SUBMISSION_NOT_REQUIRED" and key not in waiting:
                    waiting[key], changed = self.now().date().isoformat(), True
            old = (self.now() - timedelta(days=120)).date().isoformat()
            for key in [k for k, at in waiting.items() if at < old]:
                del waiting[key]
            if changed:
                self.save()


class Week:
    def __init__(self, brain, diary: Diary, *, user: str = "sir", now=datetime.now, by_itself: bool = True, day: str = "friday", at: str = "18:00"):
        self.brain, self.diary, self.user, self.now = brain, diary, user, now
        self._usual = {"on": by_itself, "day": day if day in _WEEKDAYS else "friday", "at": at if re.fullmatch(r"\d{1,2}:\d\d", at) else "18:00"}
        self.film: dict | None = None      # what was just asked for, for main to show
        self.turn = lambda key, due: "now"  # else it may be for the user's other computer to do (shared.py)
        self.told = lambda key: None       # tells the other computer that it has been done
        self._offered: datetime | None = None
        self._stop = threading.Event()
        self.on = False                    # it is being shown

    # ---------- keeping track ----------
    def look(self):
        gaming, toddle = getattr(self.brain, "gaming", None), getattr(self.brain.actions, "toddle", None)
        self.diary.played(gaming.in_front if gaming else None)
        self.diary.school(getattr(toddle, "_data", None))

    # ---------- when ----------
    @property
    def rule(self) -> dict:
        return {**self._usual, **self.diary.kept["set"]}

    def _last_due(self, now: datetime) -> datetime:
        """When it was last time for it, today included."""
        r = self.rule
        hour, minute = map(int, r["at"].split(":"))
        due = (now - timedelta(days=(now.weekday() - _WEEKDAYS.index(r["day"])) % 7)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        return due if due <= now else due - timedelta(days=7)

    def due(self) -> date | None:
        """The day whose week is to be shown now without being asked: on the day itself, or the day after if there was no good moment."""
        now = self.now()
        at = self._last_due(now)
        if not self.rule["on"] or now.date() - at.date() > timedelta(days=1) or not QUIET[1] <= now.hour < QUIET[0] or self.diary.kept["shown"] >= at.date().isoformat():
            return None
        return at.date() if self.turn(f"week {at.date()}", at) == "now" else None

    def done(self, day: date):
        self.diary.kept["shown"] = day.isoformat()
        self.diary.save()
        self.told(f"week {day}")

    def offer(self) -> str:
        """What he says when there is no window in sight to show it in."""
        self._offered = self.now()
        return f"Your week is ready, {self.user}. Shall I show it?"

    def _is_offered(self) -> bool:
        return bool(self._offered and self.now() - self._offered < OFFERED)

    def answers(self, text: str) -> bool:
        """Whether `text`, heard straight after he offered it, is about that."""
        t = tidy(text)
        return self._is_offered() and bool(_YES.fullmatch(t) or _NO.fullmatch(t) or _SHOW.fullmatch(t))

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about this, else None. With a film to show, that is in `film`."""
        self.film, t = None, tidy(text)
        if self._is_offered() and (_YES.fullmatch(t) or _NO.fullmatch(t)):
            self._offered = None
            if _NO.fullmatch(t):
                return f"As you like, {self.user}. It will keep: just say, show my week."
            return self._ready(False)
        if _OFF.fullmatch(t):
            self._set(on=False)
            return f"I won't put it on by myself any more, {self.user}. It's still there when you say, show my week."
        if _ON.fullmatch(t):
            self._set(on=True)
            return f"Very good. {self._when()}"
        if m := _SET.fullmatch(t):
            g = {k.lstrip("x"): v for k, v in m.groupdict().items() if v}
            at = self._time(g)
            self._set(on=True, day=g.get("day") or g.get("days"), **({"at": at} if at else {}))
            return f"Very good. {self._when()}"
        if (m := _SHOW.fullmatch(t)) and not _BARE.fullmatch(t):
            self._offered = None
            return self._ready(any(v for k, v in m.groupdict().items() if k.startswith("last")))
        self._offered = None  # on to something else: a yes from here on isn't about this
        return None

    def _ready(self, last: bool) -> str:
        self.film = self.make(last=last)
        return self.film["said"]

    def _set(self, **what):
        self.diary.kept["set"].update(what)
        now = self.now()
        self.diary.kept["shown"] = max(self.diary.kept["shown"], self._last_due(now).date().isoformat())  # from next time on
        self.diary.save()

    @staticmethod
    def _time(g: dict) -> str:
        part = g.get("part") or g.get("part2") or ""
        if not g.get("at"):
            return {"morning": "09:00", "afternoon": "15:00", "evening": "18:00", "night": "20:00"}.get(part, "")
        hour, minute, exact = read_clock(g["at"])
        if hour > 23 or minute > 59:
            return ""
        if not exact and hour < 12 and part != "morning":  # it is for the end of a day
            hour += 12
        return f"{hour:02d}:{minute:02d}"

    def _when(self) -> str:
        r = self.rule
        at = datetime.strptime(r["at"], "%H:%M").strftime("%I:%M %p").lstrip("0").replace(":00", "")
        return f"Your week in thirty seconds, every {r['day'].capitalize()} at {at}, or as soon after that as you're free."

    # ---------- what happened ----------
    def days(self, last: bool = False, ending: date | None = None) -> tuple[date, date]:
        """The first and the last day of the week meant."""
        today = self.now().date()
        if last:
            back = (today.weekday() - _WEEKDAYS.index(self.rule["day"])) % 7 or 7
            ending = today - timedelta(days=back)
        end = ending or today
        return end - timedelta(days=6), end

    def facts(self, first: date, end: date, starts: int = 0) -> dict:
        """Everything known about the days from `first` to `end`. A part nothing is known about is left out. starts: the hour a day begins."""
        b, now = self.brain, self.now()
        start, stop = (datetime.combine(d, datetime.min.time()) + timedelta(hours=starts) for d in (first, end + timedelta(days=1)))
        week = [first + timedelta(days=i) for i in range(7)]
        out: dict = {"first": first, "end": end}

        def within(at) -> bool:
            try:
                at = datetime.fromisoformat(at) if isinstance(at, str) else at
                return bool(at) and start <= at.replace(tzinfo=None) < stop
            except (ValueError, AttributeError):
                return False

        focus = getattr(b, "focus", None)
        if focus:
            log = focus._between("altogether")
            mine = [e for e in log if within(e["start"]) and e["seconds"] >= 60]
            if sum(e["seconds"] for e in mine) >= 60:
                each = [sum(e["seconds"] for e in mine if e["start"][:10] == d.isoformat()) for d in week]
                before = sum(e["seconds"] for e in log if start - timedelta(days=7) <= datetime.fromisoformat(e["start"]) < start)
                out["study"] = {"seconds": sum(each), "days": each, "subjects": focus._by_subject(mine), "before": before}
        games = [g for g in self.diary.kept["games"] if within(g["start"])]
        if games:
            each_game = Counter()
            for g in games:
                each_game[g["game"]] += g["seconds"]
            named = [(n, s) for n, s in each_game.most_common() if s >= 60]
            if named:
                out["games"] = {"seconds": sum(s for _, s in named), "each": named}
        if getattr(b, "gaming", None) and (since := datetime.fromisoformat(self.diary.kept["since"]).date()) > first:
            out["since"] = since  # play wasn't kept before that
        ias = getattr(b, "ias", None)
        if ias:
            kept = ias.kept
            steps = [(name, s["do"]) for name, plan in kept.get("plan", {}).items() for s in plan.get("steps", []) if s.get("done") and within(s["done"])]
            finished = [name for name, at in kept.get("done", {}).items() if at != "off" and within(at)]
            if steps:
                out["steps"] = steps
            if finished:
                out["finished"] = [ias._name(n) for n in finished]
        handed = [h for h in self.diary.kept["handed"] if within(h["at"])]
        if handed:
            out["handed"] = [(h["title"], h.get("subject", "")) for h in handed]
        record = getattr(getattr(b, "quiz", None), "record", None)
        if record:
            topics = [(s, t) for s, each in record.topics.items() for t, r in each.items() if r.get("when") and within(r["when"])]
            if topics:
                out["topics"] = topics
        notes = getattr(b, "my_notes", None)
        if notes:
            try:
                n = sum(within(x.when) for x in notes.notes())
            except Exception as e:  # the file is the user's own, and may be open or gone
                print(f"(your notes couldn't be counted: {e.__class__.__name__})")
                n = 0
            if n:
                out["notes"] = n
        deeds = getattr(b, "deeds", None)
        if deeds:
            all_of_it = [d for d in deeds.items if not d.undone and not getattr(d, "private", False)]
            whole = len(deeds.items) < MOST - 5 or deeds.items[0].when < start  # else the oldest were dropped to make room
            mine = [d for d in all_of_it if within(d.at)]
            if mine and whole and start > now - timedelta(days=14):
                out["deeds"] = len(mine)
            songs = Counter(d.did.removeprefix("played ") for d in mine if d.small and d.did.startswith("played "))
            if songs and songs.most_common(1)[0][1] >= 2:
                out["song"] = songs.most_common(1)[0]
            made = [d.did for d in mine if d.alone]
            if made:
                out["made"] = made
        return out

    # ---------- the film ----------
    def make(self, last: bool = False, ending: date | None = None) -> dict:
        """The scenes in order, each with what it shows and what he says over it, what he says without a screen, and the card for afterwards."""
        first, end = self.days(last, ending)
        f = self.facts(first, end)
        pick = end.toordinal() // 7
        scenes = [{"kind": "open", "from": _day(first), "to": _day(end), "least": 3.2,
                   "say": f"{'Last week' if last else 'Your week'}, {self.user}. In thirty seconds."}]
        study, games = f.get("study"), f.get("games")
        if study:
            scenes.append(self._study(study, first))
            if len([s for s, _ in study["subjects"] if s]) > 1:
                scenes.append(self._subjects(study))
        if games:
            scenes.append(self._games(games, f.get("since"), bool(study)))
        done = self._done(f)
        if done:
            scenes.append(done)
        if not (study or games or done):
            scenes.append(self._nothing(f, pick))
        if f.get("deeds", 0) >= 3:
            scenes.append(self._jarvis(f))
        scenes.append(self._end(f, pick, first, end))
        if len(scenes) < 5:  # not much of a week: it won't take that long
            scenes[0]["say"] = scenes[0]["say"].replace(" In thirty seconds.", "")
        return {"scenes": scenes, "said": " ".join(s["say"] for s in scenes), "first": first.isoformat(), "end": end.isoformat(), "card": self._card(f)}

    @staticmethod
    def _study(study: dict, first: date) -> dict:
        days, best = study["days"], max(range(7), key=lambda i: study["days"][i])
        say = f"You studied for {_tidy_seconds(study['seconds'])}."
        if sum(1 for d in days if d >= 60) > 1:
            say += f" {(first + timedelta(days=best)):%A} was the big one."
        change, note = study["seconds"] - study["before"], ""
        if study["before"] >= 1800 and abs(change) >= 900:
            note = f"{_tidy_seconds(abs(change))} {'more' if change > 0 else 'less'} than the week before"
        return {"kind": "study", "seconds": round(study["seconds"]), "days": [[f"{first + timedelta(days=i):%a}", round(s), spent(s) if s >= 60 else ""] for i, s in enumerate(days)],
                "best": best, "note": note, "say": say, "least": 5}

    @staticmethod
    def _subjects(study: dict) -> dict:
        each = [(s or "General study", t) for s, t in study["subjects"]]
        top, rest = each[0][0], [s for s, _ in each[1:]]
        lead = each[0][1] / study["seconds"]
        say = (f"Mostly {top}, " if lead >= 0.5 else f"{top} came first, ") + f"then {_join(rest[:2])}."
        return {"kind": "subjects", "each": [[s, round(t), spent(t)] for s, t in each[:6]], "say": say, "least": 4}

    @staticmethod
    def _games(games: dict, since: date | None, studied: bool) -> dict:
        each = games["each"]
        say = f"{'Then you played' if studied else 'You played'}: {_tidy_seconds(each[0][1])} of {each[0][0]}"
        if len(each) == 2:
            say += f", and {_tidy_seconds(each[1][1])} of {each[1][0]}"
        elif len(each) > 2:
            say += f", then {_some([g for g, _ in each[1:]], 2, 'more')}"
        return {"kind": "play", "seconds": round(games["seconds"]), "each": [[g, round(s), spent(s)] for g, s in each[:4]],
                "note": f"Counted since {since:%A}" if since else "", "say": say + ".", "least": 5}

    def _done(self, f: dict) -> dict | None:
        """Everything that got finished, the biggest first."""
        rows, said = [], []
        for name in f.get("finished", []):
            rows.append([_cap(name), "Finished"])
        if f.get("finished"):
            said.append(f"your {_join(f['finished'])}")
        for title, subject in f.get("handed", []):
            rows.append([title, f"Handed in{f', {subject}' if subject else ''}"])
        if f.get("handed"):
            subjects = list(dict.fromkeys(s for _, s in f["handed"] if s))
            said.append(f"{_count(len(f['handed']), 'piece')} of work handed in" + (f" for {_join(subjects)}" if 0 < len(subjects) <= 2 else ""))
        steps = f.get("steps", [])
        names = Counter(n for n, _ in steps)
        for name, do in steps:
            rows.append([do, f"Step done, {self._called(name)}"])
        if steps:
            said.append(f"{_count(len(steps), 'step')} of {_join([f'your {self._called(n)}' for n in names]) if len(names) <= 2 else 'your IAs'}")
        if f.get("topics"):
            subjects = list(dict.fromkeys(s for s, _ in f["topics"]))
            rows.append([_cap(_count(len(f["topics"]), "quiz topic")), _join(subjects[:3])])
            said.append(_count(len(f["topics"]), "quiz topic"))
        if f.get("notes"):
            rows.append([_cap(_count(f["notes"], "note")), "In your own words"])
            said.append(f"{_count(f['notes'], 'note')} taken")
        if not rows:
            return None
        big = f.get("finished") or f.get("handed") or steps
        return {"kind": "done", "count": len(rows), "each": rows[:5], "more": max(0, len(rows) - 5),
                "say": f"{'And you got things done' if big else 'And you kept at it'}: {_join(said[:2])}.", "least": 5}

    def _called(self, name: str) -> str:
        ias = getattr(self.brain, "ias", None)
        return ias._name(name) if ias else name

    def _nothing(self, f: dict, pick: int) -> dict:
        since = f.get("since")
        games = "" if not getattr(self.brain, "gaming", None) or (since and since >= f["end"]) else f" and no games{f' since {since:%A}' if since else ''}"
        return {"kind": "quiet", "say": [f"No study sessions with me{games}. Either you rested, or you studied in secret.",
                                         f"No study sessions with me{games}. I'm choosing to call it strategy.",
                                         f"No study sessions with me{games}. Suspiciously peaceful."][pick % 3], "least": 5}

    def _jarvis(self, f: dict) -> dict:
        n = f["deeds"]
        say = f"As for me, I did {n} things for you"
        song = f.get("song")
        if song:
            say += f", and played {song[0]} {'twice' if song[1] == 2 else f'{_number(song[1])} times'}"
        return {"kind": "jarvis", "count": n, "song": list(song) if song else None, "say": say + ".", "least": 4}

    def _end(self, f: dict, pick: int, first: date, end: date) -> dict:
        study, play = f.get("study", {}).get("seconds", 0), f.get("games", {}).get("seconds", 0)
        whole = "since" not in f  # else play wasn't counted all week, and it is no fair fight
        if study and play and whole and abs(study - play) >= 600:
            by = _tidy_seconds(abs(study - play))
            title, say = ("Study wins", f"Study wins, by {by}. I'm almost proud.") if study > play else ("Games win", f"Games win, by {by}. I saw nothing.")
        elif study and study >= 5 * 3600:
            title, say = "A good week", "That was a proper week's work. Well done."
        elif study or f.get("finished") or f.get("handed") or f.get("steps"):
            title, say = "Not bad at all", ["Not bad at all. Same again next week?", "Not bad at all. I've seen far worse."][pick % 2]
        elif play:
            title, say = "A week well played", "A week well played. Quite literally."
        else:
            title, say = "To be continued", "The next one is a blank page."
        return {"kind": "end", "title": title, "from": _day(first), "to": _day(end), "say": say.replace("next week?", f"next week, {self.user}?"), "least": 4}

    def _card(self, f: dict) -> dict:
        """What stays on the display."""
        parts, study, games = [], f.get("study"), f.get("games")
        if study:
            minutes = [(f"{f['first'] + timedelta(days=i):%a}", round(s / 60)) for i, s in enumerate(study["days"])]
            parts += [f"**Studied: {spent(study['seconds'])}**", "```chart\nbar min\n" + "\n".join(f"{d}: {m}" for d, m in minutes) + "\n```",
                      "\n".join(f"- {s or 'General study'}: {spent(t)}" for s, t in study["subjects"])]
        if games:
            parts += [f"**Played: {spent(games['seconds'])}**" + (f", counted since {f['since']:%A}" if "since" in f else ""), "\n".join(f"- {g}: {spent(s)}" for g, s in games["each"])]
        rows = [f"- {_cap(n)}: finished" for n in f.get("finished", [])] + [f"- {t}: handed in" for t, _ in f.get("handed", [])] + [f"- {do} ({self._called(n)})" for n, do in f.get("steps", [])]
        if f.get("topics"):
            rows.append(f"- {_cap(_count(len(f['topics']), 'quiz topic'))} gone over")
        if f.get("notes"):
            rows.append(f"- {_cap(_count(f['notes'], 'note'))} taken")
        if rows:
            parts += ["**Done**", "\n".join(rows)]
        rows = [f"- {f['deeds']} things done for you"] if f.get("deeds") else []
        rows += [f"- I {m}" for m in f.get("made", [])[-4:]]
        if rows:
            parts += ["**Me**", "\n".join(rows)]
        if not parts:
            parts = ["Nothing to show for these days: no study sessions with me, and nothing ticked off."]
        return {"title": f"Your week, {_day(f['first'])} to {_day(f['end'])}", "text": "\n\n".join([*parts, "Only what I saw on this computer."]), "kind": "note", "key": "week", "private": True}

    # ---------- showing it ----------
    def stop(self):
        self._stop.set()

    def show(self, film: dict, speaker, publish, voiced, stopped=lambda: False) -> bool:
        """Run the film on the page that took it, in time with his voice. voiced(): whether he can be heard. False if it was cut short."""
        scenes, at = film["scenes"], [-1]
        self._stop.clear()
        self.on = True

        def go(i: int):
            if i > at[0]:
                at[0] = i
                publish("week", do="scene", n=i)

        def cut() -> bool:
            return self._stop.is_set() or stopped() or bool(getattr(speaker, "last_interrupted", False))
        try:
            go(0)
            if voiced():
                self._stop.wait(1.4)  # the title comes up before he speaks
                if not cut():
                    speaker.say((Say.line(s["say"], i, max(0.5, s["least"] - _aloud(s["say"]))) for i, s in enumerate(scenes) if not self._stop.is_set()), lambda line: go(getattr(line, "i", 0)))
                if at[0] == len(scenes) - 1:
                    self._stop.wait(1.2)
                    return not cut()
            while not cut():  # muted, or there is nothing to play it on: the words are on the screen
                s = scenes[at[0]]
                until = time.monotonic() + max(s["least"], _aloud(s["say"]) + 0.6)
                while time.monotonic() < until and not cut():
                    self._stop.wait(0.05)
                if at[0] == len(scenes) - 1:
                    break
                if not cut():
                    go(at[0] + 1)
            return not cut()
        finally:
            self.on = False
            publish("week", do="end", cut=cut())


def _aloud(line: str) -> float:
    return len(line.split()) / WORDS_A_SECOND


def _day(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B}"


def make_week(cfg, brain, keep: bool = True) -> Week | None:
    """From the `week:` section of config.yaml. On when there is no such section."""
    c = cfg.raw.get("week") or {}
    if not c.get("enabled", True):
        return None
    diary = Diary(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_week.json" if keep else None)
    return Week(brain, diary, user=cfg.raw.get("user_name", "sir"), by_itself=bool(c.get("by_itself", True)),
                day=str(c.get("day", "friday")).lower(), at=str(c.get("at", "18:00")))
