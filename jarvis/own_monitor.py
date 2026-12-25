"""A monitor of Jarvis's own, for someone with two or more: "use my left monitor for your work". He does his work in apps and on
websites there, without the mouse and keyboard, while the user carries on with theirs on the other (actions/his_monitor.py).

- Nothing changes until the user gives him one. It is kept in workspace/.jarvis_own_monitor.json, by the monitor's own name.
- What is about something already in front of the user ("click the blue button", "fill in this form") is still done where it is,
  with the mouse and keyboard.
- If his monitor is unplugged or switched off, he works as he did before he had one.
Windows only: on a Mac nothing here is offered.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .actions.pc import ActionError
from .actions.runner import Action, plain
from .actions.windows import Screen, screen_of
from .workspaces import _BRANDS, _SCREEN, _TV

_THE = rf"(?:{_SCREEN.format('s')}|(?:the |my )?(?P<tv>{_TV}))"
_WORK = r"(?:work|jobs|tasks|stuff|things|own work)"
_WHILE = r"(?:,? (?:while|so(?: that)?|and) (?:i|let me|leave me|i'll) .+)?"
_GIVE = re.compile(rf"(?:(?:you can |you may |please |just |from now on |i want you to |let's have you )*"
                   rf"(?:(?:use|have|take|keep|control|take over) {_THE}(?: (?:for (?:yourself|your (?:own )?{_WORK})|as your(?: own)?(?: (?:screen|monitor|display))?|to (?:work|do your {_WORK})(?: on)?)|(?=,? (?:while|so) ))"
                   rf"|(?:work|do your {_WORK}|do your {_WORK} only|only work|keep)(?: only)? (?:on|to) {_THE.replace('?P<s>', '?P<s2>').replace('?P<tv>', '?P<tv2>')})"
                   rf"|{_THE.replace('?P<s>', '?P<s3>').replace('?P<tv>', '?P<tv3>')} is (?:yours|for you|your (?:own )?(?:screen|monitor|display))(?: now)?"
                   rf"|make {_THE.replace('?P<s>', '?P<s4>').replace('?P<tv>', '?P<tv4>')} your(?:s| own(?: (?:screen|monitor|display))?| (?:screen|monitor|display))"
                   rf"|(?:you can (?:have|take|use|control)|(?:please )?(?:take|control)) {_SCREEN.format('s5')}){_WHILE}(?: now)?")
# "Control one monitor and let me use the other": the one the user isn't in.
_ONE = re.compile(rf"(?:you can |please |just )*(?:use|have|take|keep|control|take over|work on) (?:just |only )?(?:one|one of (?:my|the)|a) (?:screens?|monitors?|displays?)"
                  rf"(?: (?:for (?:yourself|your (?:own )?{_WORK})|as your own|to (?:work|do your {_WORK}) on)|(?:,? and work on (?:it|that))|{_WHILE[3:-2]})+(?: now)?")
_OWN = r"your (?:own )?(?:screen|monitor|display)"
_BACK = re.compile(rf"(?:please )?(?:(?:give (?:me )?|i want |i need |let me have ){_THE}(?: back)|give (?:me )?back {_THE.replace('?P<s>', '?P<s3>').replace('?P<tv>', '?P<tv3>')}|i(?:'ll| will) have {_THE.replace('?P<s>', '?P<s2>').replace('?P<tv>', '?P<tv2>')} back"
                   rf"|(?:stop using|stop working on|give up|you don't need|leave) {_OWN}"
                   r"|(?:you can )?(?:use|work on) (?:all|any|both)(?: of)?(?: my| the)? (?:screens|monitors|displays)(?: again)?"
                   r"|(?:use (?:my|the) mouse(?: and keyboard)? again|go back to using (?:my|the) mouse(?: and keyboard)?))(?: now)?")
_WHICH = re.compile(rf"(?:which|what) (?:screen|monitor|display) (?:is yours|(?:do|are) you (?:use|using|have|work on|working on))(?: for your work)?|which is {_OWN}|do you have your own (?:screen|monitor|display)|what is {_OWN}")
# Said of what the user has in front of them, which is where it has to be done.
_THEIRS = re.compile(r"\b(?:on|in) (?:my|this) (?:own )?(?:screen|monitor|window|page|tab)\b|\b(?:in front of me|what i(?:'m| am) looking at)\b", re.I)
_HIS = re.compile(rf"\bon {_OWN}\b", re.I)


class OwnMonitor:
    def __init__(self, desktop, pc, *, file: Path | None = None, user: str = "sir", pick=None, make=None):
        """pick(said, now, screens): the Screen meant by "other" or "left" (Workspaces._pick). make(screen, hands): what works on one."""
        self.desktop, self.pc, self.file, self.user, self.pick = desktop, pc, file, user, pick
        self.make = make or self._make
        self.moved: list = []  # the user's windows that are on his monitor for a job, and how they were
        self.kept: dict = {}  # {"name", "label", "at", "said"}
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file and file.exists() else {}
            self.kept = {k: v if k == "at" else str(v) for k, v in kept.items()} if isinstance(kept, dict) and kept.get("name") else {}
        except (OSError, ValueError) as e:
            print(f"(which monitor is mine couldn't be read: {e})")

    def _save(self, kept: dict):
        self.kept = kept
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_name(self.file.name + ".new")
            new.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            new.replace(self.file)
        except OSError as e:
            raise ActionError("I couldn't make a note of that, so it only holds until I'm restarted.") from e

    def forget(self):
        self._save({})

    # ---------- which one ----------
    def screen(self, screens: list[Screen] | None = None) -> Screen | None:
        """His monitor, if he has one, it is on, and the user has another."""
        if not self.kept:
            return None
        try:
            screens = screens or self.desktop.screens()
        except ActionError:
            return None
        if len(screens) < 2:
            return None
        label, name = self.kept.get("label"), self.kept["name"]
        if label:  # Windows may number them another way after one was unplugged
            same = [s for s in screens if s.label == label]
            if len(same) < 2:
                return same[0] if same else None
            sure = [s for s in same if s.name == name and list(s.full) == self.kept.get("at")]  # two of a kind: rather none than the user's
            return sure[0] if sure else None
        return next((s for s in screens if s.name == name), None)

    @property
    def on(self) -> bool:
        return self.screen() is not None

    def place(self, hands: bool = False):
        """What works on his monitor now, or None. hands: with the user's mouse and keyboard, which they have lent him."""
        s = self.screen()
        return self.make(s, hands) if s else None

    def _make(self, screen: Screen, hands: bool):
        from .actions.his_monitor import Borrowed, HisMonitor

        his = (Borrowed if hands else HisMonitor)(self.pc, self.desktop, screen, self.user)
        his.moved = self.moved
        return his

    def for_it(self, a: Action, heard: str = "") -> bool:
        """Whether a use_screen step is to be done on his monitor. The model that planned it says "front" for what is before the user."""
        said = f"{heard} {a.text}"
        if a.tool != "use_screen" or not self.on:
            return False
        return a.target == "aside" or bool(_HIS.search(said)) or not (a.target.strip().lower() == "front" or _THEIRS.search(said))

    # ---------- what was said ----------
    def handle(self, text: str) -> str | None:
        tidy = lambda s: re.sub(r"\s+", " ", re.sub(r"[^\w\s',-]", " ", s.lower().replace("’", "'"))).strip()  # noqa: E731
        t = tidy(plain(text))
        if not t or len(t.split()) > 22:
            return None
        if _WHICH.fullmatch(t):
            return self._which()
        if _BACK.fullmatch(t) or _BACK.fullmatch(tidy(text)):  # plain() takes off "again"
            return self._back()
        if _ONE.fullmatch(t):
            return self._give("other")
        m = _GIVE.fullmatch(t)
        if not m:
            return None
        found = {k: v for k, v in m.groupdict().items() if v}
        return self._give("tv" if any(k.startswith("tv") for k in found) else next(iter(found.values())))

    def _give(self, said: str) -> str:
        try:
            screens = self.desktop.screens()
            if len(screens) < 2:
                return f"I can only see one monitor, {self.user}. I need a second one to have one to myself."
            front = self.desktop.front()
            w = next((w for w in self.desktop.windows() if w.id == front), None)
            now = screen_of(w, screens) if w else next((s for s in screens if s.main), screens[0])
            s = self.pick(said, now, screens)
            self._save({"name": s.name, "label": s.label, "at": list(s.full), "said": self._called(s, screens)})
        except ActionError as e:
            return str(e)
        return (f"{self.kept['said'].capitalize()} is mine, then. I'll do my work in apps and websites there, without your mouse and keyboard. "
                "Click on it if you want me to stop.")

    @staticmethod
    def _called(s: Screen, screens: list[Screen]) -> str:
        if len(screens) == 2 and s.full[0] != next(o for o in screens if o is not s).full[0]:
            return f"the {'left' if screens.index(s) == 0 else 'right'} monitor"
        if s.main:
            return "the main monitor"
        make = re.search(rf"\b(?:{_BRANDS})\b", s.label, re.I)
        return f"the {make[0].capitalize()}" if make else "that monitor"

    def _back(self) -> str | None:
        if not self.kept:
            return None
        try:
            self.forget()
        except ActionError as e:
            return str(e)
        return f"It's all yours again, {self.user}. I'll use your mouse and keyboard on the main monitor when I need to."

    def _which(self) -> str:
        if not self.kept:
            return "I don't have one of my own. Say \"use my left monitor for your work\", or whichever you can spare."
        said = self.kept.get("said") or "one of them"
        return f"{said.capitalize()}, {self.user}." if self.on else f"{said.capitalize()} is mine, but I can't see it just now, so I'm working on yours."


def make_own_monitor(cfg, workspaces, pc) -> OwnMonitor | None:
    from .mac import IS_MAC

    if IS_MAC or not workspaces:
        return None
    if sys.platform == "win32":
        import atexit

        from .actions import his_monitor

        try:
            his_monitor.let_go()  # a job of his may have been cut short
        except OSError as e:
            print(f"(couldn't check which programs may come to the front: {e})")
        atexit.register(his_monitor.let_go, False)
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return OwnMonitor(workspaces.desktop, pc, file=folder / ".jarvis_own_monitor.json", user=cfg.raw.get("user_name", "sir"), pick=workspaces._pick)
