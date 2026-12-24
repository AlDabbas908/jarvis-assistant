"""Saying by himself, every few days, that there is a newer version of him: "There's a new version of me, sir. Shall I update?"

- He looks once a day at most, and only when a reminder could be given: at the finished releases for a copy from the
  installer, at the main branch for one from git (updates.py). Nothing about the user is sent.
- A reminder comes at most once every `remind_days`, whichever version it is about, and only when the user is there and nothing
  else is going on. It never updates anything without a yes. A version that wouldn't start here isn't brought up.
- "Remind me later", "remind me tomorrow", "stop reminding me about updates". The switch is `updates: remind:` in the settings.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .reminders import tidy

LOOK_EVERY = timedelta(days=1)
LOOK_AGAIN = timedelta(hours=1)      # after GitHub couldn't be reached
SETTLE = timedelta(minutes=5)        # after he starts: not the first thing he says
JUST_NOW = timedelta(minutes=10)     # how long "stop reminding me about that" means this

_UPDATES = r"(?:(?:the|your|any|new|jarvis|jarvis's|more|available) )*(?:updates?|versions?(?: of (?:you|yourself|jarvis))?|updating(?: yourself| you| jarvis)?)"
_MORE = r"(?: any ?more| again| for now)?"
_OFF = re.compile(rf"(?:stop|quit) (?:reminding|telling|nagging|bugging|asking) me (?:about|of|for) (?P<what>{_UPDATES}|that|this|it){_MORE}|"
                  rf"(?:don't|do not|never) (?:remind|tell|nag|bug|ask) me (?:about|of|for) (?P<what2>{_UPDATES}|that|this|it){_MORE}|"
                  rf"(?:stop|no more|turn off|switch off|disable) (?:the |your )?updates? reminders?{_MORE}")
_ON = re.compile(rf"(?:start )?remind(?:ing)? me (?:about|of) {_UPDATES}(?: again)?|(?:turn|switch) (?:on|back on) (?:the |your )?updates? reminders?(?: again)?|"
                 r"(?:tell me|let me know|remind me) (?:when|whenever|if) (?:there(?:'s| is)|you have|you've got) an? (?:new )?(?:update|version of (?:you|yourself|jarvis))")
_LATER = re.compile(r"(?:(?:no|not now|not yet) )?(?:remind|ask|tell) me (?:again )?(?P<when>later(?: on)?|another time|some other time|tomorrow|next week|in a few days|in a week)")
_WHEN = {"tomorrow": 1, "next week": 7, "in a week": 7}  # days; anything else is the usual wait


class UpdateReminders:
    def __init__(self, updates, raw: dict, *, path: Path | None = None, user: str = "sir", now=datetime.now):
        """raw: the running config, which is read each time, as its settings can be changed while he runs."""
        self.updates, self.raw, self.path, self.user, self.now = updates, raw, path, user, now
        self.free = lambda: False                    # whether he may speak up now, set by main
        self.say = lambda text, card, version: None  # says it, and asks; the same
        self.switch = lambda on: None                # keeps the setting, set by Brain
        self.found = None                            # an updates.Newer
        self._next_look = now() + SETTLE
        self._reminded = self._not_before = datetime.min
        self._stop = threading.Event()
        self._load()

    # ---------- what is remembered ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self._reminded, self._not_before = (datetime.fromisoformat(d[k]) if d.get(k) else datetime.min for k in ("reminded", "not_before"))
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"[updates] when I last mentioned one couldn't be read: {e}")
        self._reminded = min(self._reminded, self.now())  # the clock may have been wrong

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({"reminded": self._reminded.isoformat(), "not_before": self._not_before.isoformat()}), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"[updates] {e}")

    # ---------- when ----------
    def _section(self, name: str) -> dict:
        return self.raw.get(name) or {}

    @property
    def on(self) -> bool:
        return bool(self._section("updates").get("remind", True))

    @property
    def every(self) -> timedelta:
        try:
            return timedelta(days=max(1.0, float(self._section("updates").get("remind_days", 3))))
        except (TypeError, ValueError):
            return timedelta(days=3)

    def _quiet(self) -> bool:
        from .headsup import _clock

        c, t = self._section("headsup"), self.now().time()
        a, b = _clock(c.get("quiet_from", "23:00")), _clock(c.get("quiet_until", "07:00"))
        return a <= t or t < b if a > b else a <= t < b

    def _due(self) -> bool:
        last = max(self._reminded, self.updates.told_at)  # they may have asked about it themselves
        return self.on and self.now() >= self._not_before and self.now() - last >= self.every

    def step(self):
        """Look, if it is time to, and speak up if there is something and it is a good moment."""
        now = self.now()
        if not self._due():
            return
        if now >= self._next_look:
            self._next_look = now + LOOK_AGAIN
            self.found = None
            self.found = self.updates.newer()  # None when he is up to date; raises when he can't tell
            self._next_look = now + LOOK_EVERY
        found = self.found
        if not found or self._quiet() or not self.free():
            return
        says = self.updates.in_words(found)  # may take a while, if a model puts it in plain words
        if not (self._due() and self.free()):
            return
        self._reminded = self.now()
        self._save()
        what = f"There's a new version of me, {self.user}" + (f": {found.name}" if found.name else "")
        self.say(f"{what}. {says} Shall I update? I'd be gone for a minute or so.", self.updates.changes_card(found), found.id)

    def run(self, every: float = 60):
        """For ever, on a thread of its own."""
        from .updates import Trouble

        while not self._stop.wait(every):
            try:
                self.step()
            except Trouble:  # no internet, or a copy that can't update itself. It says why when the user asks
                pass
            except Exception as e:
                print(f"[updates] {e.__class__.__name__}: {e}")

    def close(self):
        self._stop.set()

    # ---------- by voice ----------
    def refused(self) -> str:
        """What to say to a no."""
        return f"Very well, {self.user}. I'll mention it again {self._in(self.every.days)}. If you'd rather I didn't, say \"stop reminding me about updates\"."

    @staticmethod
    def _in(days: int) -> str:
        return "tomorrow" if days <= 1 else "in a week" if days == 7 else f"in {days} days"

    def answers(self, text: str) -> bool:
        """Whether `text`, with nobody having called him, puts off what he just asked, or ends it."""
        t = tidy(text)
        return self.now() - self._reminded < JUST_NOW and bool(_LATER.fullmatch(t) or _OFF.fullmatch(t))

    def handle(self, text: str) -> str | None:
        """What to say if `text` is about being reminded of updates, else None."""
        t = tidy(text)
        just_now = self.now() - self._reminded < JUST_NOW
        if m := _OFF.fullmatch(t):
            if (m["what"] or m["what2"]) in ("that", "this", "it") and not just_now:
                return None
            self.switch(False)
            return f"I won't bring up updates again, {self.user}. Say \"update yourself\" whenever you want one."
        if _ON.fullmatch(t):
            self.switch(True)
            return f"I'll tell you when there's a new version of me, {self.user}."
        if just_now and (m := _LATER.fullmatch(t)):
            days = _WHEN.get(m["when"], self.every.days)
            # Exactly a day on would be the same minute: tomorrow is any time tomorrow.
            day = (self.now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
            self._not_before, self._reminded = day, min(self._reminded, day - self.every)
            self._save()
            return f"Very well, {self.user}. I'll mention it again {self._in(days)}."
        return None


def make_update_reminders(cfg, updates, keep: bool = True) -> UpdateReminders | None:
    """None when updating himself is switched off."""
    if updates is None:
        return None
    return UpdateReminders(updates, cfg.raw, path=updates.dir / "reminded.json" if keep else None, user=cfg.raw.get("user_name", "sir"))
