"""One speaker on a return. The other watchers keep looking, but leave their queues alone until we've chosen."""
from __future__ import annotations

import json
import re
import threading
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from . import away_news, headsup, presence
from .away_news import News, choose, words
from .conversation import unkept
from .gaming import asks_for_news
from .mac import IS_MAC
from .personality import normalize

COOLDOWN = 20 * 60
_OFF = re.compile(r"(?:stop welcoming me back|(?:don't|do not) welcome me back)(?: any ?more)?")
_ON = re.compile(r"(?:welcome me back|(?:start|resume) welcoming me back)(?: again)?")


def on_call() -> bool:
    if IS_MAC:
        from .mac.sound import on_a_call
    else:
        from .calls import on_a_call
    return on_a_call()


def decide(news, now, *, last=None, quiet=False, busy=False, playing=False):
    """Only the game, the welcome or the answer to a later question gets each piece of news."""
    if playing:
        return [], [], choose(news, now, limit=0)[1]
    recent = last is not None and now.timestamp() - last < COOLDOWN
    top, more = choose(news, now, quiet=quiet, limit=0 if recent or busy else 3)
    return top, more, []


class WelcomeBack:
    def __init__(self, *, enabled=True, minutes=20, user="sir", path: Path | None = None, now=datetime.now,
                 quiet_from="23:00", quiet_until="07:00"):
        self.enabled, self.minutes, self.user, self.path, self.now = enabled, minutes, user, path, now
        self.quiet_from, self.quiet_until = headsup._clock(quiet_from), headsup._clock(quiet_until)
        self.last, self._override = None, None
        self._here: presence.Presence | None = None
        self._claiming = None
        self._until = self._recent = 0.0
        self._more: list[News] = []
        self._game: list[News] = []
        self._projects: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self.brain = self.bus = self.announce = None
        self.requests = lambda: (0.0, 0.0)
        self.free = lambda: True
        self.phone = lambda: False
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            if isinstance(saved.get("enabled"), bool):
                self.enabled = self._override = saved["enabled"]
            if saved.get("last"):
                self.last = float(saved["last"])
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part = self.path.with_suffix(".part")
            part.write_text(json.dumps({"enabled": self._override, "last": self.last}), encoding="utf-8")
            part.replace(self.path)

    def switch(self, on: bool):
        with self._lock:
            before = self._override
            self._override = on
            try:
                self._save()
            except OSError:
                self._override = before
                raise
            self.enabled, self._here, self._until = on, None, 0.0
            if not on:
                self._more.extend(self._answers())

    def handle(self, text: str, gaming=None) -> str | None:
        t = normalize(text.replace("’", "'")).removeprefix("please ").removesuffix(" please")
        if _OFF.fullmatch(t) or _ON.fullmatch(t):
            on = bool(_ON.fullmatch(t))
            try:
                self.switch(on)
            except OSError:
                return f"I couldn't save that setting, {self.user}."
            return f"I'll welcome you back when there's news, {self.user}." if on else f"I won't welcome you back, {self.user}."
        if not asks_for_news(text):
            return None
        with self._lock:
            here = self._here
            if here and here.back is not None and here is not self._claiming:
                self._more.extend(self._collect(here, self.now()))
                self._finish(here)
            if not self._more:
                if self.now().timestamp() < self._recent and not (gaming and gaming.playing):
                    return (gaming and gaming.news()) or f"Nothing else, {self.user}."
                return None  # let game mode answer as usual
            rest, self._more = self._more, []
        extra = self._answer(rest)
        game = gaming.news() if gaming else None
        return " ".join(filter(None, (extra, game))) or f"Nothing else, {self.user}."

    def holds(self, phone=False) -> bool:
        """Checked *before* removing news, even if a watcher wakes before this thread on the first keystroke."""
        here = self._here
        if not self.enabled:
            return False
        if not here:
            return self.brain is not None and not phone  # first sample still to come
        now = self.now().timestamp()
        if here.back is not None or now < self._until:
            return True
        return not phone and (here.locked or here.remote or now - here.used >= min(headsup.AWAY_AFTER, 60 * self.minutes))

    def project(self, name: str, stop: threading.Event) -> bool:
        """The watcher is cancelled if they ask that project themselves in the meantime."""
        if not self.holds():
            return False
        if self.phone() and not self.holds(True):
            line = words([News("project", away_news.short_name(name, "Claude"))], self.now())
            if self.announce(unkept(line), why="a project answered", urgent=False, retry=True) is not None:
                return True
        with self._lock:
            self._projects[name] = stop
            return True

    def _quiet(self, now: datetime) -> bool:
        t, a, b = now.time(), self.quiet_from, self.quiet_until
        return a <= t or t < b if a > b else a <= t < b

    def _playing(self) -> bool:
        game = getattr(self.brain, "gaming", None)
        return bool(game and game.playing)

    def _safe(self) -> bool:
        b = self.brain
        return not (getattr(self.bus, "muted", {}).get("voice") or getattr(getattr(b, "lessons", None), "on", False)
                    or getattr(getattr(b, "focus", None), "phase", "") == "work" or getattr(getattr(b, "aloud", None), "on", False)
                    or b.quizzing() or self._playing() or on_call())

    def _session(self):
        locked, remote = presence.session()
        lock = getattr(getattr(self.brain, "stage", None), "lock", None)
        return bool(locked or (lock and lock.up)), bool(remote or getattr(self.brain, "away_speaker", None))

    def _still_here(self) -> bool:
        return self.enabled and not any(self._session()) and self._safe()

    def _mark(self, items: list[News]):
        h = getattr(self.brain, "headsup", None)
        for i in items:
            if h and i.at:
                h._mark([i.key, f"last {i.key}"] if i.kind == "work" else [i.key])

    def _current(self, item: News, now: datetime) -> bool:
        """A notification can have been read on the phone, or a calendar warning given, since the welcome."""
        if item.at:
            h = getattr(self.brain, "headsup", None)
            return bool(item.at > now and h and item.key not in h.said and f"last {item.key}" not in h.said)
        if item.kind in away_news.WRITERS:
            chats, mail = away_news.messages(self.brain)
            source = chats if item.kind == "whatsapp" else mail
            return bool(source and source.still_unread(item.key))
        if item.kind == "asking" and item.key:
            attr, _, asked = item.key.partition(" ")
            jobs = getattr(self.brain, attr, None)
            return bool(jobs and jobs.still_asking(asked))
        if item.kind in ("missed", "waiting") and item.key:
            return self.brain.later.still_due(item.key)
        projects = getattr(self.brain, "projects", None)
        if item.kind == "project" and item.key and projects:
            return projects.waiting_for(item.key)
        return True

    def _answer(self, items: list[News]) -> str:
        now = self.now()
        valid = choose([i for i in items if self._current(i, now)], now, limit=0)[1]
        self._mark(valid)
        return unkept(words(valid, now)) if valid else ""

    def _game_news(self) -> str:
        with self._lock:
            news, self._game = self._game, []
        return self._answer(news)

    def _answers(self) -> list[News]:
        with self._lock:
            projects, self._projects = self._projects, {}
        return [News("project", away_news.short_name(name, "Claude"), key=name) for name, stop in projects.items() if not stop.is_set()]

    def _collect(self, here, now):
        nxt = away_news.coming(self.brain, now)
        items = away_news.take(self.brain, here.used) + self._answers()
        return items + ([nxt] if nxt else [])

    def _return(self, here, now):
        items = self._collect(here, now)
        if not items:
            return
        top, rest, game = decide(items, now, last=self.last, quiet=self._quiet(now), busy=not self._safe() or not self.free(),
                                 playing=self._playing())
        said = words(top, now, welcome=self.user, more=len(rest))
        with self._lock:
            self._more.extend(rest)
            self._game.extend(game)
        if not said:
            return
        heard = False
        try:
            def ready():
                return self._still_here() and all(self._current(i, self.now()) for i in top)
            heard = self.announce(unkept(said), why="news on returning", here=True, check=ready)
            if heard:
                self._mark(top)
                with self._lock:
                    self.last = now.timestamp()
                    try:
                        self._save()
                    except OSError:
                        pass  # the cooldown still applies until he restarts
        finally:
            if not heard:
                with self._lock:
                    (self._game if self._playing() else self._more).extend(top)

    def _finish(self, here):
        now = self.now().timestamp()
        self._until = now + (0 if self._playing() else presence.SETTLE)
        self._recent = now + 300
        self._here = replace(here, used=max(here.back, here.input_at), back=None)

    def check(self):
        """One pass of the watcher. Nothing here runs on the voice loop."""
        if not self.enabled:
            return
        now = self.now()
        t = now.timestamp()
        locked, remote = self._session()
        asked, elsewhere = self.requests()
        idle = headsup.idle_seconds(unknown=None)
        with self._lock:
            before = self._here
            self._here = here = presence.observe(before, t, idle, after=self.minutes * 60, locked=locked, remote=remote,
                                                 asked=asked, elsewhere=elsewhere)
        if here.back is None:
            if self._projects and not self.holds() and self.free() and self._safe() and not self._quiet(now):
                # A short lock doesn't earn a welcome, but a project still deserves its ordinary notice.
                if line := words(self._answers(), now):
                    self.announce(unkept(line), why="a project answered", here=True, check=self._still_here)
            return
        _, mail = away_news.messages(self.brain)
        if before.back is None and mail:
            mail.check_held()
        phone = getattr(getattr(self.brain, "phone", None), "alerts", None)
        sending = getattr(phone, "sending", lambda: False)
        if t - here.back < presence.SETTLE or (t - here.back < 45 and (sending() or (mail and mail.checking) or (not self.free() and self._safe()))):
            return
        with self._lock:
            if self._here is not here:
                return  # just asked "what did I miss?" or switched off
            self._claiming = here
        try:
            self._return(here, now)
        finally:
            with self._lock:
                self._claiming = None
                if self._here is here:
                    self._finish(here)

    def run(self, brain, bus, announce, *, requests, free, phone, shutdown):
        self.brain, self.bus, self.announce = brain, bus, announce
        self.requests, self.free, self.phone = requests, free, phone
        if brain.headsup:
            brain.headsup.reserved = lambda: self.holds(phone()) or (self._playing() and any(i.at for i in self._game))
        if brain.gaming:
            brain.gaming.more_news = self._game_news
            brain.gaming.may_say = lambda: not self.enabled or (not self.holds() and self._safe() and not self._quiet(self.now()))

        def loop():
            while not shutdown.is_set():
                try:
                    self.check()
                except Exception as e:
                    print(f"[welcome back] {e.__class__.__name__}")
                shutdown.wait(1)
        threading.Thread(target=loop, name="welcome-back", daemon=True).start()


def make_welcome_back(cfg, keep=True) -> WelcomeBack:
    c, h = cfg.raw.get("welcome_back") or {}, cfg.raw.get("headsup") or {}
    try:
        minutes = max(1, int(c.get("minutes", 20)))
    except (TypeError, ValueError):
        minutes = 20
    path = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_welcome_back.json" if keep else None
    return WelcomeBack(enabled=bool(c.get("enabled", False)), minutes=minutes, path=path, user=cfg.raw.get("user_name", "sir"),
                       quiet_from=h.get("quiet_from", "23:00"), quiet_until=h.get("quiet_until", "07:00"))
