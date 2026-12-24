"""One short chance to speak on return. All news stays with its own watcher until delivered."""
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
STALE = 4.0     # the watcher normally checks once a second
MAX_HOLD = 9.0  # includes the six seconds for the lock screen to settle
_OFF = re.compile(r"(?:stop welcoming me back|(?:don't|do not) welcome me back)(?: any ?more)?")
_ON = re.compile(r"(?:welcome me back|(?:start|resume) welcoming me back)(?: again)?")


def on_call() -> bool:
    if IS_MAC:
        from .mac.sound import on_a_call
    else:
        from .calls import on_a_call
    return on_a_call()


def decide(news, now, *, last=None, quiet=False, busy=False, playing=False):
    """No sentence means no handoff, even to 'what did I miss?'."""
    if playing or busy or (last is not None and now.timestamp() - last < COOLDOWN):
        return [], []
    top, more = choose(news, now, quiet=quiet)
    return (top, more) if top else ([], [])


class WelcomeBack:
    def __init__(self, *, enabled=False, minutes=20, user="sir", path: Path | None = None, now=datetime.now,
                 quiet_from="23:00", quiet_until="07:00"):
        self.enabled, self.minutes, self.user, self.path, self.now = enabled, minutes, user, path, now
        self.quiet_from, self.quiet_until = headsup._clock(quiet_from), headsup._clock(quiet_until)
        self.last, self._override = None, None
        self._here: presence.Presence | None = None
        self._claiming = None
        self._recent = 0.0
        self._more: list[News] = []  # references only, checked against the owner's queue when asked
        self._lock = threading.RLock()
        self.brain = self.bus = self.announce = None
        self.requests = lambda: (0.0, 0.0)
        self.free = lambda: True
        self._shutdown = None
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
            self.enabled, self._here = on, None
            if not on:
                self._more.clear()
                self._recent = 0.0

    def handle(self, text: str, gaming=None) -> str | None:
        t = normalize(text.replace("’", "'")).removeprefix("please ").removesuffix(" please")
        if _OFF.fullmatch(t) or _ON.fullmatch(t):
            on = bool(_ON.fullmatch(t))
            try:
                self.switch(on)
            except OSError:
                return f"I couldn't save that setting, {self.user}."
            return f"I'll welcome you back when there's news, {self.user}." if on else f"I won't welcome you back, {self.user}."
        if not self.enabled or not asks_for_news(text):
            return None
        with self._lock:
            here = self._here
            now = self.now()
            returning = here and here.back is not None and self._live(here, now.timestamp()) and not self._claiming
            if not returning and not self._more:
                if now.timestamp() < self._recent and not (gaming and gaming.playing):
                    return (gaming and gaming.news()) or f"Nothing else, {self.user}."
                return None  # let game mode answer as usual
            if returning:
                self._claiming = here
            rest, self._more = self._more, []
        try:
            # An explicit question can win the race with the welcome. Older leftovers may already have been told.
            if rest:
                pending = away_news.pending(self.brain, 0, now)
                rest = [i for i in rest if not i.owner or i in pending]
            if returning:
                rest += away_news.pending(self.brain, here.used, now)
            extra = self._answer(rest, now)
            game = gaming.news() if gaming else None
            return " ".join(filter(None, (extra, game))) or f"Nothing else, {self.user}."
        finally:
            if returning:
                self._finish(here)

    def _live(self, here, t) -> bool:
        return bool(self.enabled and here and not (self._shutdown and self._shutdown.is_set())
                    and 0 <= t - here.checked <= STALE and (here.back is None or 0 <= t - here.back < MAX_HOLD))

    def _observe(self, before, t):
        locked, remote = self._session()
        asked, elsewhere = self.requests()
        return presence.observe(before, t, headsup.idle_seconds(unknown=None), after=self.minutes * 60, locked=locked,
                                remote=remote, asked=asked, elsewhere=elsewhere)

    def holds(self) -> bool:
        """Never hold for absence itself. A watcher can see the first local keystroke just before our next poll."""
        try:
            here = self._here
            if not self.enabled or here is None:
                return False
            t = self.now().timestamp()
            if not self._live(here, t):
                return False
            if here.back is not None:
                return not any(self._session())
            if here.remote or t - here.used < 60 * self.minutes:
                return False
            return self._observe(here, t).back is not None
        except Exception:
            return False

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

    def _may_say_game(self) -> bool:
        """Game mode owns the retry. If this watcher isn't working, keep game mode's ordinary behaviour."""
        try:
            now = self.now()
            if not self._live(self._here, now.timestamp()):
                return True
            return not (self.holds() or any(self._session())) and self._safe()  # at night too: they were just playing
        except Exception:
            return True

    def _answer(self, items, now):
        chosen = choose(items, now, limit=0)[1]
        if not chosen:
            return ""
        delivery = away_news.Delivery(self.brain, away_news.covered(chosen, items))
        answer = ""
        try:
            if delivery.begin(now):
                answer = unkept(words(chosen, now))
            return answer
        finally:
            delivery.finish(bool(answer))

    def _return(self, here, now):
        items = away_news.pending(self.brain, here.used, now)
        top, rest = decide(items, now, last=self.last, quiet=self._quiet(now), busy=not self._safe() or not self.free(),
                           playing=self._playing())
        if not top:
            return
        delivery = away_news.Delivery(self.brain, away_news.covered(top, items))

        def ready():
            # The announcer calls this under the speaker lock, after any other answer has finished.
            at = self.now()
            if self._here is not here or not self._live(here, at.timestamp()) or any(self._session()) or not self._safe():
                return False
            if self._quiet(at) and choose(top, at, quiet=True)[1]:
                return False
            return delivery.begin(at)

        heard = False
        try:
            line = words(top, now, welcome=self.user, more=len(rest))
            heard = self.announce(unkept(line), why="news on returning", here=True, check=ready)
        finally:
            delivery.finish(heard)
        if heard:
            with self._lock:
                self._more = away_news.covered(rest, items)
                self.last = now.timestamp()
                try:
                    self._save()
                except OSError:
                    pass  # the cooldown still applies until he restarts

    def _finish(self, here):
        with self._lock:
            self._claiming = None
            if self._here is here:
                self._recent = self.now().timestamp() + 300
                self._here = replace(here, used=max(here.back, here.input_at), back=None)

    def check(self):
        """Drop the reservation immediately on a bad sample, even when called outside the watch loop."""
        if not self.enabled:
            return
        try:
            self._check()
        except Exception:
            self._here = None
            raise

    def _check(self):
        now = self.now()
        t = now.timestamp()
        before = self._here
        here = self._observe(before, t)
        with self._lock:
            if not self.enabled or self._here is not before or self._claiming:
                return
            self._here = here
        if here.back is None:
            return
        if not self._live(here, t) or not self._safe() or not self.free() or (self.last is not None and t - self.last < COOLDOWN):
            self._finish(here)
            return
        if before.back is None and self._quiet(now) and not choose(away_news.pending(self.brain, here.used, now), now, quiet=True)[0]:
            self._finish(here)
            return
        _, mail = away_news.messages(self.brain)
        if before.back is None and mail:
            mail.check_held()
        if t - here.back < presence.SETTLE or (mail and mail.checking):
            return
        with self._lock:
            if self._here is not here or self._claiming:
                return  # already asked, or switched off
            self._claiming = here
        try:
            self._return(here, now)
        finally:
            self._finish(here)

    def run(self, brain, bus, announce, *, requests, free, shutdown):
        self.brain, self.bus, self.announce = brain, bus, announce
        self.requests, self.free, self._shutdown = requests, free, shutdown
        if brain.headsup:
            brain.headsup.reserved = self.holds
        if brain.gaming:
            brain.gaming.may_say = self._may_say_game

        def loop():
            while not shutdown.is_set():
                try:
                    self.check()
                except Exception as e:
                    print(f"[welcome back] {e.__class__.__name__}")
                shutdown.wait(1)
        try:
            threading.Thread(target=loop, name="welcome-back", daemon=True).start()
        except RuntimeError:
            self._here = None  # no watcher, no reservations


def make_welcome_back(cfg, keep=True) -> WelcomeBack:
    c, h = cfg.raw.get("welcome_back") or {}, cfg.raw.get("headsup") or {}
    try:
        minutes = max(1, int(c.get("minutes", 20)))
    except (TypeError, ValueError):
        minutes = 20
    path = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_welcome_back.json" if keep else None
    return WelcomeBack(enabled=bool(c.get("enabled", False)), minutes=minutes, path=path, user=cfg.raw.get("user_name", "sir"),
                       quiet_from=h.get("quiet_from", "23:00"), quiet_until=h.get("quiet_until", "07:00"))
