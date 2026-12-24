"""Where the time at the computer went: "where did my day go?", hours by app, website and game on one card.

- "Where did my day go?", "how did I spend yesterday?", "where did my week go?", "what was my screen time on Friday?"
- "How long was I on YouTube today?", "how much time did I spend in Word this week?"
- "Forget my screen time", "stop counting my screen time", "start counting my screen time".

It keeps no watch of its own. whats_open.py says what is in front each time it looks, so its rules hold here too: nothing of a
private window, a sign-in or payment page or a password manager, and nothing while nobody is at the keyboard. The one
exception is a film, which is watched without touching anything: it goes on counting for as long as that program makes a
sound. Games are counted by week.py, which looks at them already.

Only names and how long are kept ("YouTube, 40 minutes"), never a page, a title or a file, for two weeks in
workspace/.jarvis_my_day.json on this computer. The user's other computer isn't told, and neither is a model: what he says
about it is kept out of the conversation, the memory and the log (conversation.unkept). He never brings it up himself.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .actions import apps
from .conversation import unkept
from .focus import _join, spent
from .games import KNOWN, game_name
from .mac import IS_MAC
from .reminders import _WEEKDAYS, tidy
from .whats_open import DAY_STARTS, LOOK_SECONDS, VIDEO

KEEP_DAYS = 15          # last week, seen from the end of this one
WRITE_SECONDS = 60
FILM = 4 * 3600         # after this long without a touch he has fallen asleep in front of it
SHOWN, SHOWN_WEEK = 8, 5  # rows on the card, the rest together. A week has its days above them
LEAST = 60              # seconds: less than this is only passing by

_PLAYERS = {"vlc.exe", "mpv.exe", "mpc-hc64.exe", "wmplayer.exe", "microsoft.media.player.exe", "video.ui.exe", "netflix.exe", "iina.exe", "quicktime player.exe", "tv.exe"}
_NOBODY = {"python.exe", "pythonw.exe", "lockapp.exe", "maclock.exe", "loginwindow.exe", "screensaverengine.exe", "searchhost.exe", "searchapp.exe",
           "startmenuexperiencehost.exe", "shellexperiencehost.exe"}  # himself, the lock screen and the Start menu
_BROWSER = re.compile(r"chrome|edge|firefox|brave|opera.*|vivaldi|arc|safari", re.I)
_SITES = {"docs.google.com": "Google Docs", "sheets.google.com": "Google Sheets", "slides.google.com": "Google Slides", "calendar.google.com": "Google Calendar",
          "claude.ai": "Claude", "outlook.live.com": "Outlook", "outlook.office365.com": "Outlook", "outlook.cloud.microsoft": "Outlook", "music.youtube.com": "YouTube Music",
          "youtu.be": "YouTube", "web.whatsapp.com": "WhatsApp Web", "x.com": "X", "wikipedia.org": "Wikipedia", "khanacademy.org": "Khan Academy", "discord.com": "Discord"}
for _name, _url in apps.WEBSITES.items():
    _SITES.setdefault(urlsplit(_url).hostname.removeprefix("www."), apps._SPELT.get(_name, _name.title()))
_KINDS = {"game": "Games", "site": "Websites", "app": "Apps"}

_DAYS = "|".join(_WEEKDAYS)
_WHEN = rf"(?: (?:for |in |over |so far )?(?P<when>today|yesterday|this week|(?:the )?(?:last|past) (?:week|seven days|7 days)|(?:on |last |on last )?(?:{_DAYS}))(?: so far)?)?"
_LEAD = r"(?:(?:so|and|tell me|show me|do you know) )*"
_SPAN = r"(?P<span>day|week|time|today|yesterday)"
_PC = r"(?:my |the |this )?(?:pc|computer|mac|macbook|laptop|screen)"
_ALL = [re.compile(_LEAD + p + _WHEN) for p in (
    rf"where (?:did|has|have|does|is)(?: all)?(?: (?:my|the))?(?: whole)? {_SPAN} (?:go|gone|been going)(?: to)?", rf"where(?:'s| is)(?: all)? my {_SPAN} gone",
    rf"(?:how|what) (?:did|have) i (?:spend|spent)(?: (?:most of|all))?(?: (?:my|the))?(?: whole)? {_SPAN}(?: on| doing)?",
    rf"where (?:i (?:spent|spend) )?my {_SPAN}(?: (?:went|goes|has gone))?", rf"how (?:i (?:spent|spend) )?my {_SPAN}(?: was spent)?", r"what (?:did|have) i (?:spend|spent)(?: the)? most(?: of my)? time on",
    r"what (?:have|has) (?:i|my time) been (?:spending my time|going) on", rf"what (?:did|have) i (?:do|done|been doing) on {_PC}",
    r"(?:(?:what's|what is|what was|how much is|how much was|how's|check) )?my screen time", r"how much screen time (?:did i have|have i had|do i have|did i get)")]
_HOW_LONG = re.compile(rf"{_LEAD}how (?:long|much time|many hours) (?:(?:did|have|was|had) )?i (?:(?:spend|spent|been|was|play|played|use|used|watch|watched|playing|using|watching|spending) )*"
                       rf"(?:(?:time|on|in|at|using|playing|watching) )*(?P<what>.+?){_WHEN}")
_WHERE = r"(?:where|how) (?:my (?:day|time|week) (?:goes|went)|i (?:spend|spent) my (?:time|day|days))"
_MINE = rf"(?:my screen time|(?:my|the) (?:time|hours) (?:at|on) {_PC}|{_WHERE})"
_FORGET = re.compile(rf"(?:forget|delete|erase|clear|wipe) (?:all (?:of )?)?{_MINE}")
_OFF = re.compile(rf"(?:stop|quit|don't|do not) (?:keep(?:ing)? track of|track(?:ing)?|count(?:ing)?|record(?:ing)?|measur(?:e|ing)) {_MINE}(?: any ?more)?")
_ON = re.compile(rf"(?:start|resume|go back to)(?: (?:keeping track of|tracking|counting|recording|measuring)) {_MINE}(?: again)?")


def site_name(host: str) -> str:
    """ "m.youtube.com" -> "YouTube", "www.bbc.co.uk" -> "bbc.co.uk"."""
    host = host.lower().removeprefix("www.").removeprefix("m.")
    if host in _SITES:
        return _SITES[host]
    parts = host.split(".")
    base = ".".join(parts[-3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "edu", "gov", "org", "net", "ac", "sch") else -2:])
    return _SITES.get(base, base)


def _start(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time()) + timedelta(hours=DAY_STARTS)


def _short(seconds: float) -> str:
    """ "2 h 10 min"."""
    minutes = round(seconds / 60)
    return " ".join(f"{n} {u}" for n, u in ((minutes // 60, "h"), (minutes % 60, "min")) if n) or "0 min"


class MyDay:
    def __init__(self, *, file: Path | None = None, user: str = "sir", clock=time.time, diary=None, gaming=lambda: None, sounding=lambda exe: False):
        self.file, self.user, self.clock, self.diary = file, user, clock, diary
        self.gaming = gaming          # the GameMode, if there is one
        self.sounding = sounding      # whether a program ("chrome.exe") is making a sound
        self.card: dict | None = None  # to go with what was just said
        self.off = False
        self.since = clock()
        self.days: dict[str, dict[str, float]] = {}  # "2026-12-24" -> {"site:YouTube": seconds}
        self._film: tuple[str, str, float] | None = None  # (which, its program, when it was last touched) while that is what is in front
        self._left: float | None = None                   # when it was last seen going on by itself
        self._written = 0.0
        self._lock = threading.RLock()
        try:
            if file and file.exists():
                d = json.loads(file.read_text(encoding="utf-8"))
                self.off, self.since = bool(d["off"]), float(d["since"])
                self.days = {date.fromisoformat(day).isoformat(): {str(k): float(s) for k, s in each.items()} for day, each in d["days"].items()}
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"(where your time went couldn't be read: {e})")

    # ---------- counting: called by whats_open.py, on its thread ----------
    def saw(self, thing, window, passed: float):
        """`thing` has been in front for `passed` seconds. None: something that isn't noted."""
        with self._lock:
            self._film = self._left = None
            which = self._which(thing, window) if thing and not self.off else None
            if not which:
                return
            now = self.clock()
            if thing.kind == "page" and VIDEO.search(thing.site) and "spotify" not in thing.site or window.exe in _PLAYERS:
                self._film = which, window.exe, now
            self._add(which, passed, now)

    def left_alone(self):
        """Nobody has touched anything for a while. A film in front goes on counting while it can be heard."""
        with self._lock:
            film, now = self._film, self.clock()
        if not film or self.off:
            return
        try:
            on = now - film[2] < FILM and self.sounding(film[1])
        except Exception:  # there is no telling
            on = False
        with self._lock:
            if self._film is not film:
                return
            if not on:  # a pause may be a quiet scene, so it can go on again
                self._left = None
                return
            self._add(film[0], min(max(now - self._left, 0), 2 * LOOK_SECONDS) if self._left else LOOK_SECONDS, now)
            self._left = now

    def _which(self, thing, window) -> str:
        if thing.kind == "page":
            return f"site:{site_name(thing.site)}"
        if window.exe in _NOBODY:
            return ""
        gaming = self.gaming()
        if gaming and gaming.in_front:
            return ""  # week.py is counting it
        if thing.kind == "app" and (game := game_name(window.path or window.exe, window.title)):
            return f"game:{game}"
        if window.exe == "applicationframehost.exe":  # an app from the Store goes by its title, which can say more than its name
            return f"app:{window.title.split(' - ')[-1].strip()[:30]}"
        name = "Finder" if IS_MAC and thing.kind == "folder" else thing.app
        return f"app:Files in {name}" if thing.kind == "file" and _BROWSER.fullmatch(name) else f"app:{name}"

    def _add(self, which: str, seconds: float, now: float):
        day = (datetime.fromtimestamp(now) - timedelta(hours=DAY_STARTS)).date()
        each = self.days.setdefault(day.isoformat(), {})
        each[which] = each.get(which, 0.0) + seconds
        if now - self._written >= WRITE_SECONDS:
            self.save()

    def save(self):
        with self._lock:
            self._written = now = self.clock()
            oldest = (datetime.fromtimestamp(now) - timedelta(hours=DAY_STARTS, days=KEEP_DAYS - 1)).date().isoformat()
            self.days = {d: each for d, each in self.days.items() if d >= oldest}
            if not self.file:
                return
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_name(self.file.name + ".new")
                new.write_text(json.dumps({"off": self.off, "since": self.since, "days": {d: {k: round(s) for k, s in each.items()} for d, each in self.days.items()}},
                                          ensure_ascii=False), encoding="utf-8")
                new.replace(self.file)
            except OSError as e:
                print(f"(where your time went couldn't be saved: {e})")

    def forget(self, games: bool = False):
        with self._lock:
            self.days, self.since, self._film, self.card = {}, self.clock(), None, None
            self.save()
        if games and self.diary:
            with self.diary._lock:
                self.diary.kept["games"] = []
                self.diary.save()

    # ---------- adding it up ----------
    def spent(self, day: date) -> Counter:
        """(kind, name) -> seconds, of one day (from 4 AM to 4 AM)."""
        with self._lock:
            out = Counter({tuple(k.split(":", 1)): s for k, s in self.days.get(day.isoformat(), {}).items()})
        a, b = _start(day), _start(day) + timedelta(days=1)
        for g in list(self.diary.kept["games"]) if self.diary else ():
            start = datetime.fromisoformat(g["start"])
            in_it = (min(b, start + timedelta(seconds=g["seconds"])) - max(a, start)).total_seconds()
            if in_it > 0:
                out["game", g["game"]] += in_it
        return out

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` asks about this, else None. What goes on the display with it is in `card`."""
        self.card, t = None, tidy(text)
        if _FORGET.fullmatch(t):
            self.forget(games=True)
            return f"Forgotten, {self.user}: the apps, websites and games."
        if _OFF.fullmatch(t):
            self.off = True
            self.forget()
            return "I've stopped counting your apps and websites, and cleared what I had."
        if _ON.fullmatch(t):
            if self.off:
                self.off = False
                self.forget()
            return f"I'll count from now on, {self.user}, on this computer only."
        m = next((m for p in _ALL if (m := p.fullmatch(t))), None)
        if m:
            g = m.groupdict()
            return unkept(self._report(g["when"] or {"week": "this week", "yesterday": "yesterday"}.get(g.get("span") or "", "today")))
        m = _HOW_LONG.fullmatch(t)
        if not m:
            return None
        said = self._report(m["when"] or "today") if re.fullmatch(_PC, m["what"]) else self._one(m["what"], m["when"] or "today")
        return unkept(said) if said else None

    def _span(self, when: str) -> tuple[list[date], str]:
        """The days meant, and how to say so."""
        today = (datetime.fromtimestamp(self.clock()) - timedelta(hours=DAY_STARTS)).date()
        if "week" in when or "days" in when:
            last = when.endswith("last week")
            end = today - timedelta(days=7 if last else 0)
            return [end - timedelta(days=i) for i in range(6, -1, -1)], "in the week before" if last else "in the last seven days"
        day = when.split(" ")[-1]
        if day in _WEEKDAYS:
            return [today - timedelta(days=(today.weekday() - _WEEKDAYS.index(day)) % 7 or 7)], f"on {day.capitalize()}"
        return ([today - timedelta(days=1)], "yesterday") if day == "yesterday" else ([today], "today")

    def _stopped(self) -> str:
        return f"I'm not counting that, {self.user}. Say start counting my screen time, and I will."

    def _partly(self, days: list[date]) -> str:
        """When counting began, if that was after the first of these days began."""
        since = datetime.fromtimestamp(self.since)
        if since <= _start(days[0]):
            return ""
        clock = since.strftime("%I:%M %p").lstrip("0")
        return f"at {clock}" if (since - timedelta(hours=DAY_STARTS)).date() == days[-1] else f"on {since:%A} at {clock}"

    def _report(self, when: str) -> str:
        if self.off:
            return self._stopped()
        days, said = self._span(when)
        each = [self.spent(d) for d in days]
        total = sum(each, Counter())
        top, everything, since = [(k, s) for k, s in total.most_common() if s >= LEAST], sum(total.values()), self._partly(days)
        if not top:
            return f"I have nothing {said}, {self.user}." + (f" I only started counting apps and websites {since}." if since else "")
        self.card = self._card(days, each, total, top, since)
        first = [f"{name} {spent(s)}" for (_, name), s in top[1:3]]
        out = f"{spent(everything)} at the computer {said}, {self.user}. "
        out += f"{'Mostly' if top[0][1] >= everything / 2 else 'The most went on'} {top[0][0][1]}, {spent(top[0][1])}" + (f", then {_join(first)}" if first else "") + "."
        by_day = [sum(c.values()) for c in each]
        if sum(s >= LEAST for s in by_day) > 1:
            out += f" {days[by_day.index(max(by_day))]:%A} was the longest day."
        return out + (f" I only started counting apps and websites {since}." if since else "")

    def _card(self, days, each, total, top, since) -> dict:
        kinds = Counter()
        for (kind, _), s in total.items():
            kinds[kind] += s
        parts = [f"**{_short(sum(total.values()))} at the computer.** " + ", ".join(f"{_KINDS[k]} {_short(s)}" for k, s in kinds.most_common() if s >= LEAST)]
        if len(days) > 1:
            parts.append(_chart([(f"{d:%a}", sum(c.values())) for d, c in zip(days, each)]))
        rows = [(name, s) for (_, name), s in top]
        most = SHOWN_WEEK if len(days) > 1 else SHOWN
        if len(rows) > most:
            rows = [*rows[:most], ("Everything else", sum(s for _, s in rows[most:]))]
        parts.append(_chart(rows) if len(rows) > 1 else f"- {rows[0][0]}: {_short(rows[0][1])}")
        parts.append((f"Apps and websites counted from {since.removeprefix('at ').removeprefix('on ')}. " if since else "") + "Private windows and sign-in pages aren't counted.")
        title = "Where your week went" if len(days) > 1 else "Where your day went" if days[0] == self._span("today")[0][0] else f"Where {days[0]:%A} went"
        return {"title": title, "text": unkept("\n\n".join(parts)), "key": "my_day"}

    def _one(self, what: str, when: str) -> str | None:
        """How long one app, website or game was in front. None if `what` is nothing of the kind: it is about something else."""
        words = apps._norm(re.sub(r"^(?:the|my) | (?:app|website|site|game)$", "", what))
        if not words or len(words.split()) > 5:
            return None
        days, said = self._span(when)
        total = sum((self.spent(d) for d in days), Counter())
        if words in ("games", "video games", "gaming"):
            found, name = [s for (kind, _), s in total.items() if kind == "game"], "games"
        else:
            everything = Counter(dict.fromkeys((tuple(k.split(":", 1)) for each in list(self.days.values()) for k in list(each)), 0))
            everything.update(total)
            hits = {k: s for k, s in everything.items() if re.search(rf"\b{re.escape(words)}\b", apps._norm(k[1]))}
            exact = {k: s for k, s in hits.items() if apps._norm(k[1]) == words}
            hits = exact or hits
            found = [s for s in hits.values() if s]
            known = {apps._norm(n): n for n in [*_SITES.values(), *filter(None, KNOWN.values())]}
            if not hits and words not in known:
                return None
            name = max(hits, key=hits.get)[1] if hits else known[words]
        if self.off:
            return self._stopped()
        since = self._partly(days)
        tail = f" I only started counting {since}." if since else ""
        if sum(found) < LEAST:
            return f"{'None that I saw' if name == 'games' else f'I have not seen you on {name}'} {said}, {self.user}.{tail}"
        return f"{spent(sum(found))} {'of' if name == 'games' else 'on'} {name} {said}, {self.user}.{tail}"


def _chart(rows: list[tuple[str, float]]) -> str:
    return "```chart\nbar time\n" + "\n".join(f"{name}: {round(s / 60)}" for name, s in rows) + "\n```"


def _sounding(actions):
    """fn(exe): whether that program is making a sound."""
    def on(exe: str) -> bool:
        if IS_MAC:  # a film keeps the display awake
            import subprocess

            out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, timeout=5).stdout
            return bool(re.search(r"^\s*pid \d+\((?!caffeinate|amphetamine|powerd)[^)]*\):.*(?:NoDisplaySleep|PreventUserIdleDisplaySleep)", out, re.M | re.I))
        windows = getattr(getattr(actions, "sound", None), "windows", None)
        return bool(windows and windows.sounding(exe))
    return on


def make_my_day(cfg, brain, keep: bool = True) -> MyDay | None:
    """It hears from the watcher in whats_open.py, so there is none without that (`whats_open:` in config.yaml)."""
    watch = getattr(brain, "whats_open", None)
    if watch is None:
        return None
    file = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_my_day.json" if keep else None
    day = MyDay(file=file, user=cfg.raw.get("user_name", "sir"), diary=brain.week.diary if brain.week else None,
                gaming=lambda: getattr(brain, "gaming", None), sounding=_sounding(brain.actions))
    watch.tally = day
    return day
