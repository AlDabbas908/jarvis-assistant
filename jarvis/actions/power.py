"""Shutting down, restarting, sleeping, hibernating and signing out: now, or later ("in 30 minutes", "at midnight").

Understood with no model call, and only when it is the whole request. Nothing but calling it off happens without a yes.
Programs are never forced closed: with unsaved work open, Windows shows it and waits (see WindowsPC.power).

A later one is kept with the timers (reminders.py), so Jarvis has to be running when it is due. He then says so and gives
a minute to call it off. If its time went by while he was closed or the PC was asleep, it is left alone.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from ..request_words import pattern
from ..personality import goodbye
from ..reminders import _CLOCK, _DAY, _SPAN, Reminder, say_length, say_when, tidy, when
from .pc import ActionError

KIND = "power"  # of the Reminder that keeps a later one
DOES = {"shutdown": "Shut down the PC", "restart": "Restart the PC", "sleep": "Put the PC to sleep", "hibernate": "Hibernate the PC", "sign out": "Sign out of the PC"}
_IS = {"shutdown": "shut the PC down", "restart": "restart the PC", "sleep": "put the PC to sleep", "hibernate": "hibernate the PC", "sign out": "sign you out"}
WARNING = 60               # seconds between saying it is time and doing it
MISSED = timedelta(minutes=2)

_PC = r"(?:(?:the|my|this) )?(?:whole )?(?:pc|computer|laptop|machine)"
_OFF = r"(?:shut ?down|turn off|switch off|power off|power down)"
_NOW = [(what, re.compile(said)) for what, said in (
    ("shutdown", rf"{_OFF} {_PC}|(?:shut|turn|switch|power) {_PC} (?:down|off)"),
    ("restart", rf"(?:restart|reboot) {_PC}"),
    ("sleep", rf"put {_PC} to sleep|(?:make|let) {_PC} (?:go to )?sleep"),
    ("hibernate", rf"hibernate(?: {_PC})?|put {_PC} (?:in|into) hibernation"),
    ("sign out", rf"(?:sign|log)(?: me)? (?:out|off)(?: of)? (?:{_PC}|windows)|(?:sign|log) me (?:out|off)|(?:sign|log) out"))]
# With a time, "shut down" can't mean Jarvis himself. "Restart" and "go to sleep" are as clear.
_TIMED = [("shutdown", re.compile(r"shut ?down|power off|power down|(?:schedule|set|set up) a shut ?down(?: timer)?")),
          ("restart", re.compile(r"restart|reboot|(?:schedule|set|set up) a (?:restart|reboot)")), ("sleep", re.compile(r"go to sleep"))]
_WHEN = rf"(?:in {_SPAN}|(?:{_DAY} )?at {_CLOCK}(?: {_DAY})?)"
_AFTER = r"(?:when|once|after|as soon as|if) .+"
_THING = r"(?:shut ?down|restart|reboot|hibernation|sign ?out)"
_CANCEL = re.compile(rf"(?:cancel|stop|abort|call off|forget(?: about)?|never ?mind|undo) (?:(?:the|that|my) )?(?:(?:scheduled|planned) )?{_THING}(?: timer)?|"
                     rf"(?:don't|do not) (?:{_OFF}|restart|reboot)(?: {_PC})?(?: (?:any ?more|after all|yet))?|(?:don't|do not) (?:shut|turn|switch) {_PC} (?:down|off)(?: (?:any ?more|after all|yet))?")
_ASKS = re.compile(rf"(?:when|what time)(?: is|'s| will| does) (?:{_PC}|the {_THING})(?: (?:be )?(?:shutting down|restarting|going to sleep|set for|shut down|restart))?|"
                   rf"how long (?:is (?:it |there )?)?(?:until|till|before|to) (?:the {_THING}|{_PC} (?:shuts down|restarts|goes to sleep))|"
                   rf"is {_PC} (?:(?:going|set) to (?:shut down|restart|go to sleep)|shutting down)|is (?:a|the) {_THING} (?:set|scheduled)")


def asked(text: str, now: datetime | None = None):
    """The `power` action this asks for, or None. text: the time as YYYY-MM-DDTHH:MM, "after" (something else), or ""."""
    from .runner import Action

    now = now or datetime.now()
    t = tidy(text)
    t = re.sub(r"^(?:(?:actually|no|wait|sorry|oh|okay|so|then|go ahead and) )+|(?: (?:for me|now|right now|for the night))+$", "", t)
    if len(t.split()) > 16:
        return None
    if _CANCEL.fullmatch(t):
        return Action("power", "cancel")
    if _ASKS.fullmatch(t):
        return Action("power", "when")
    due = ""
    t = pattern(rf"\bafter ({_SPAN})$").sub(r"in \1", pattern(rf"\b({_SPAN}) from now$").sub(r"in \1", t))
    t = pattern(rf"(?<=shutdown timer )for (?={_SPAN}$)|(?<=shut down timer )for (?={_SPAN}$)").sub("in ", t)
    t = pattern(rf"^((?:schedule|set|set up) a (?:{_THING})(?: timer)?) for (?={_CLOCK}\b)").sub(r"\1 at ", t)
    m = pattern(rf"(?P<do>.+?) (?P<w>{_WHEN})").fullmatch(t) or pattern(rf"(?P<w>{_WHEN}) (?P<do>.+)").fullmatch(t)
    if m:
        t, at = m["do"], when(m["w"], now)
        if at is None:
            return None
        due = at.isoformat(timespec="minutes") if at.second == 0 else (at + timedelta(seconds=30)).isoformat(timespec="minutes")
    else:
        m = pattern(rf"(?P<do>.+?) (?P<after>{_AFTER})").fullmatch(t)
        if m:
            t, due = m["do"], "after"
    known = _NOW + (_TIMED if due and due != "after" else [])
    what = next((k for k, said in known if said.fullmatch(t)), None)
    return Action("power", what, text=due) if what else None


class Power:
    """Belongs to an ActionRunner: the question first, then the deed, now or when its time comes."""

    def __init__(self, hands, now=datetime.now):
        self.hands, self.now = hands, now
        self._going_until = 0.0  # Windows is about to be told, and can still be spared it

    def listen(self, reminders):
        reminders.speak[KIND] = self.due

    def _set(self):
        return next((r for r in getattr(self.hands.reminders, "items", ()) if r.kind == KIND), None)

    def going(self) -> bool:
        return time.time() < self._going_until

    def shutdown_set(self) -> str:
        """What is set for later, as in "shut down the PC", or ""."""
        r = self._set()
        return r.what[0].lower() + r.what[1:] if r else ""

    def do(self, target: str, at: str) -> tuple[str, str]:
        """The `power` action: (kind, what to say), as ActionRunner._do gives."""
        what = {"shut down": "shutdown", "reboot": "restart", "signout": "sign out", "log out": "sign out"}.get(target.strip().lower(), target.strip().lower())
        if what == "cancel":
            return "data", self.cancel()
        if what == "when":
            return "data", self._status()
        if what not in DOES:
            raise ActionError("I didn't catch what to do with the PC.")
        at, user = at.strip(), self.hands.user
        if at == "after":
            return "data", f"I can't tell reliably when that's finished, {user}, so I won't risk it. Give me a time instead, such as in an hour."
        if not at:
            return "ask", self.ask_now(what)
        if self.hands.reminders is None:
            raise ActionError("Timers aren't switched on, so I can only do that now.")
        now = self.now()
        try:
            due = datetime.fromisoformat(at).replace(tzinfo=None)
        except ValueError:
            raise ActionError("I didn't catch when to do that.") from None
        if due <= now - timedelta(minutes=1):
            raise ActionError("That time has already gone.")
        old = self._set()
        instead = f" That's instead of the one {say_when(old.at, now)}." if old else ""
        return "ask", self.hands._ask(f"{DOES[what]} {say_when(due, now)}, in {say_length(due - now + timedelta(seconds=30)) if due - now < timedelta(hours=1) else say_length(due - now)}?{instead}{self._players(what)}{self._job_lost(what)}",
                                      lambda: self._later(what, due), allow="" if self._breaks(what) else "power")

    def ask_now(self, what: str) -> str:
        cloud = getattr(getattr(self.hands, "errands", None), "cloud", None)
        offer = cloud.before_off() if cloud and what != "restart" else ""  # after a restart he carries on by himself
        question = self.hands._ask(f"{DOES[what]}? Save anything you need first. I can't bring unsaved work back.{self._players(what)}{self._job_lost(what)}{offer}", lambda: self._go(what), allow="" if offer or self._breaks(what) else "power")
        if offer:
            going = cloud.going_up()  # just what the question names
            self.hands.pending.answer = lambda said: (lambda: self._once_up(what, cloud, going)) if cloud.chosen(said) else (lambda: self.ask_now(what)) if "cloud" in said.lower() else None
        return question

    def _once_up(self, what: str, cloud, going: list) -> str:
        """Hand the jobs over to the cloud, and only then do it."""
        said, there = cloud.hand_over(going, wait=120)
        return f"{said} {self._go(what)}" if there else f"{said} So I've left the PC on."

    def _job_lost(self, what: str) -> str:
        """What to say of an app that is going in, or of a job set for later that this would leave undone (one_job.py)."""
        going_in = self._breaks(what)
        if going_in:
            return f" I'm still {going_in}, and stopping that halfway can break it."
        jobs = getattr(self.hands, "one_jobs", None)
        coming = [i for i in jobs.coming() if i.state == "waiting"] if jobs and what != "restart" else []
        wakes = bool(coming and jobs.waker and jobs.waker.way() == "wake")
        if not coming or wakes and what in ("sleep", "hibernate"):
            return ""
        from ..one_job import at_time

        return f" The job you set for {at_time(coming[0].at, self.now()).removeprefix('at ')} can't run then.{' It can if the PC only sleeps.' if wakes else ''}"

    def _breaks(self, what: str) -> str:
        """The app going in that this would stop halfway, or "". "Always allow" doesn't answer for that."""
        return self._going_in() if what not in ("sleep", "hibernate") else ""

    def _going_in(self) -> str:
        """The app that is being put on the computer just now, as in "installing OBS Studio", or ""."""
        apps, setup = (getattr(self.hands.brain, k, None) for k in ("apps", "new_pc"))
        if apps and apps.busy:
            return f"{apps.busy} {apps.at[2] if apps.at else 'apps'}"
        mods = getattr(self.hands.brain, "mods", None)
        if mods and mods.busy:
            return f"adding {mods.busy} to your game"
        at = next((j["at"] for j in setup.jobs if j["state"] == "running" and j.get("at")), "") if setup else ""
        return f"installing {at}" if at else ""

    def _players(self, what: str) -> str:
        """What to say of a Minecraft server that is up (game_server.py)."""
        games = getattr(self.hands.brain, "game_server", None)
        return games.before_off() if games else ""

    def _shut_games(self, wait: float = 0):
        """Its world is saved before Windows ends every program."""
        games = getattr(self.hands.brain, "game_server", None)
        if games and games.busy():
            games.shut(wait)

    def _go(self, what: str) -> str:
        self._shut_games(100)
        if self.hands.lights:
            self.hands.lights.settle()  # "lights off and put the PC to sleep"
        self.hands.pc.power(what)
        self._going_until = time.time() + 12
        return f"Shutting down. {goodbye(self.hands.heard, user=self.hands.user)}" if what == "shutdown" else "As you wish. See you shortly."

    def _later(self, what: str, due: datetime) -> str:
        self.hands.reminders.replace(KIND, [Reminder(due.isoformat(), KIND, DOES[what])])
        return f"I'll {_IS[what]} {say_when(due, self.now())}, with a minute's warning. I have to be running to do it."

    def due(self, r: Reminder) -> str:
        """Its time has come. Says so, and leaves a minute to call it off."""
        what = next((k for k, v in DOES.items() if v == r.what), None)
        user, now = self.hands.user, self.now()
        if what is None:
            return ""
        if now - r.at > MISSED:
            return f"I was to {_IS[what]} {say_when(r.at, r.at)}, {user}, but that time went by without me, so I've left it."
        if going_in := self._breaks(what):  # it began after the user said when
            return f"It's time to {_IS[what]}, {user}, but I'm still {going_in}, and stopping that halfway can break it. So I've left the PC on. Tell me again when it's done."
        self._shut_games()  # it has the minute
        try:
            self.hands.pc.power(what, WARNING)
        except ActionError as e:
            return f"It's time to {_IS[what]}, {user}, but I couldn't. {e}"
        self._going_until = time.time() + WARNING + 2
        return f"I'll {_IS[what]} in one minute, {user}. Say cancel the {'shutdown' if what == 'shutdown' else 'restart' if what == 'restart' else 'sign out' if what == 'sign out' else 'hibernation'} to stop me."

    def stop(self) -> str | None:
        """Call off what is seconds away. None if nothing is."""
        if not self.going() or not self.hands.pc.cancel_power():
            return None
        self._going_until = 0.0
        return f"Stopped. The PC stays on, {self.hands.user}."

    def cancel(self) -> str:
        asking = self.hands.asking_about_power()
        if asking:
            self.hands._drop_pending()
        stopped, waiting = self.stop(), self._set()
        if waiting:
            self.hands.reminders.replace(KIND, [])
        if stopped or waiting or asking:
            return stopped or f"Called off. The PC stays on, {self.hands.user}."
        return f"Nothing is set to shut the PC down, {self.hands.user}."

    def _status(self) -> str:
        r, user = self._set(), self.hands.user
        if self.going():
            return f"Any moment now, {user}. Say cancel the shutdown to stop it."
        if not r:
            return f"Nothing is set to shut the PC down, {user}."
        what = next((k for k, v in DOES.items() if v == r.what), "shutdown")
        return f"I'm to {_IS[what]} {say_when(r.at, self.now())}, {user}."
