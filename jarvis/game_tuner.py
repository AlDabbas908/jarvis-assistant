"""“Make this game run smoother”: measure the game, change what holds it back after a yes, measure again, and put it all back when asked.

- He measures 20 seconds of play by Windows' own record of the frames (game_frames.py), then says what he would change and asks.
- The game's own settings file is changed once the game is closed, as a game writes over it when it closes (game_settings.py).
- "Measure it again" gives the frame rate before and after. "Put my game settings back" changes back only what is still as he left it.

A ban can't be undone, so where an anti-cheat watches (games.guarded, or its folder beside the game) he never touches the game's files, and
only measures once the user has said "measure it anyway" for that game. Windows' own settings are left to a yes there, as anywhere.
Nothing is asked of a model. What he changed is kept in workspace/.jarvis_game_tuner.json, or it couldn't be put back."""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from . import game_settings as gs
from . import games
from .actions.pc import ActionError
from .game_frames import SECONDS, Frames, Look, NotAllowed
from .personality import normalize

FRESH = timedelta(minutes=30)   # a plan can be said yes to for so long
LOOK_EVERY = 3.0                # seconds between looks whether the game was closed
KEEP = 60                       # games remembered
_CARD = "game-tuner"
_ANTICHEAT = re.compile(r"easyanticheat|battleye|^be(?:service|client)|start_protected_game|gameguard|eaanticheat|equ8|xigncode|anticheatexpert|faceit|punkbuster|vanguard|ricochet", re.I)

_LEAD = re.compile(r"^(?:(?:please|now|ok|okay|and|then|so|hey|jarvis|can you|could you|will you|would you|just|go and|try to|help me) )+")
_TAIL = re.compile(r"(?: (?:please|now|then|for me|jarvis|sir|a bit|a little|right now))+$")
_THIS = r"(?:it|this|that|(?:this|my|the|that)(?: \w+)? games?|my games?|games?)"
_BETTER = r"(?:(?:(?:a )?(?:bit|little|lot|much) )?(?:smoother|faster|better|more smoothly|smoothly|at a higher (?:fps|frame ?rate))|smooth)"
_FPS = r"(?:fps|frame ?rates?|frames(?: per second| a second)?)"
_TUNE = (re.compile(rf"(?:make|get) (?P<name>.+?) (?:to )?(?:run|running|play|playing) {_BETTER}"),
         re.compile(r"(?:tune|optimi[sz]e)(?: up)? (?P<name>.+?)(?:(?:'s)? (?:graphics )?settings)?(?: for (?:my|this) (?:pc|computer|graphics card|gpu))?"),
         re.compile(rf"(?:get me|give me|i want|i need|get) (?:more|better|higher|a (?:better|higher)) {_FPS}(?: (?:in|on|for|out of) (?P<name>.+))?"),
         re.compile(rf"(?:boost|improve|increase|raise) (?:my |the )?{_FPS}(?: (?:in|on|for) (?P<name>.+))?"),
         re.compile(r"(?:fix|stop|get rid of) (?:the |my )?(?:stutter(?:s|ing)?|lag(?:ging)?|frame drops)(?: (?:in|on) (?P<name>.+))"))
_MEASURE = re.compile(rf"(?:what(?:'s| is)|check|measure|tell me|how(?:'s| is)) (?:my |the |this game's )?(?:current )?{_FPS}(?: (?:in|on|of) (?P<name>.+))?|(?:what|how many|how much) {_FPS} (?:am i|is (?:it|this|this game)) (?:getting|running at|at)(?: (?:in|on) (?P<other>.+))?")
_AGAIN = re.compile(r"measure (?:it|this) again|measure again|(?:measure|test|check) (?:the|my|this) game(?: again)?|how(?:'s| is) (?:the|my|this) game running|is (?:the|my|this) game (?:any )?(?:smoother|faster)")
_HELPED = re.compile(r"did that help|did it help|(?:is it|did (?:it|that) get) (?:any )?(?:smoother|better|faster)|how(?:'s| is) it running")   # only while the game is on the screen
_MORE = re.compile(r"(?:make it )?(?:even|still) smoother|(?:make it )?smoother still")
_BACK = re.compile(r"(?:put|change|set|turn) (?P<name>.+?)(?:'s)? (?:graphics )?settings back(?: (?:to )?(?:how|the way) (?:they|it) (?:were|was))?|(?:undo|reverse|revert) (?P<other>.+?)(?:'s)? (?:graphics )?settings")
_WITHOUT = re.compile(r"(?:(?:do|try|tune) it |go on |go ahead )?without measuring(?: it)?")
_ANYWAY = re.compile(r"measure (?:it|this|this game|the game) anyway")
_DO = re.compile(r"tune it|make (?:the|those|these) game changes|change (?:the|those) game settings")
_WHAT = re.compile(r"what did you change (?:in|for|about) (?P<name>.+)")
_ANY = re.compile(rf"{_THIS}")


class Game(NamedTuple):
    name: str
    pid: int
    path: str   # "" where the game hides it


class Here:
    """What the tuner needs of this computer. Tests have one of their own."""

    here = gs.Windows.here

    def __init__(self):
        self.windows = gs.Windows()

    def game(self) -> Game | None:
        """The game on the screen, or else one that is running."""
        import psutil

        front = games.front()
        if front:
            return Game(front[0], front[1], self._path(front[1]))
        for p in psutil.process_iter(["exe", "name"]):
            path = p.info.get("exe") or ""
            if name := games.game_name(path or p.info.get("name") or "", "", frozenset(), games.also, games.not_games):
                return Game(name, p.pid, path)
        return None

    def in_front(self) -> bool:
        """Whether a game is on the screen, and not only open somewhere."""
        return games.front() is not None

    @staticmethod
    def _path(pid: int) -> str:
        import psutil

        try:
            return psutil.Process(pid).exe() or ""
        except psutil.Error:
            return ""

    def running(self, exe: str) -> bool:
        """Whether a program of this file name runs."""
        import psutil

        name = re.split(r"[\\/]", exe)[-1].lower()
        return any((p.info.get("name") or "").lower() == name for p in psutil.process_iter(["name"]))

    def installed(self) -> list[str]:
        from . import my_games

        return [g["Name"] for g in my_games.installed()]

    def card(self):
        """(name, its memory in GB, whether that is full)."""
        from .readings import GB, Readings

        c = Readings().card()
        if c and c.total:
            return c.name, c.total / GB, c.used / c.total > .93
        return next(iter(self.windows.cards()), ""), 0, False


def _joined(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def anticheat_beside(path: str) -> bool:
    """Whether an anti-cheat came with this game: its folder or program lies between the game's own folder and the game."""
    if not path:
        return True  # hidden from everyone: that is an anti-cheat's doing
    at = Path(path)
    m = games._LIBRARY.search(path.replace("/", "\\"))
    top = m[1].lower() if m else ""
    try:
        for folder in list(at.parents)[:6]:
            if any(_ANTICHEAT.search(f.name) for f in folder.iterdir()):
                return True
            if folder.name.lower() == top or (not top and folder == at.parents[min(3, len(at.parents) - 1)]):
                break
    except OSError:
        return True
    return False


class GameTuner:
    """Belongs to a Brain."""

    def __init__(self, brain, file: Path, *, pc=None, frames=None, user: str = "sir", now=datetime.now):
        self.brain, self.file, self.user, self.now = brain, file, user, now
        self.pc, self.frames = pc or Here(), frames or Frames(file.parent)
        self.tell = lambda text, yes=None, no=None, instead="": print(f"\nJarvis: {text}\n")   # says something later. With a yes it is a question: instead is what to say where no answer could reach it. Set by main
        self.plan: dict | None = None       # what he would change, until it is agreed to
        self.asked_for: tuple[Game, datetime, bool] | None = None   # the last game he was asked about, when, and whether to tune it, for "without measuring"
        self.lock = threading.RLock()
        self._measuring = self._watching = False
        self._closed = threading.Event()
        self.kept = self._read()

    @property
    def here(self) -> bool:
        return self.pc.here

    # ---------- what is kept ----------
    def _read(self) -> dict:
        empty = {"games": [], "anyway": [], "joined": ""}
        try:
            kept = json.loads(self.file.read_text(encoding="utf-8"))
            return {**empty, **kept} if isinstance(kept, dict) and isinstance(kept.get("games", []), list) else empty
        except (OSError, ValueError):
            return empty

    def _save(self):
        self.kept["games"] = self.kept["games"][-KEEP:]
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_suffix(".tmp")
        part.write_text(json.dumps(self.kept, ensure_ascii=False), encoding="utf-8")
        part.replace(self.file)

    def rows(self) -> list[dict]:
        return list(reversed(self.kept["games"]))

    def forget(self, ids):
        """Forget these, for the page of all he keeps. Those settings stay as they are, and he can't put them back any more."""
        with self.lock:
            self.kept["games"] = [r for r in self.kept["games"] if r["id"] not in ids]
            self._save()

    def _last(self, name: str = "", states=("done", "waiting")) -> dict | None:
        """The newest record, of this game if one is named."""
        return next((r for r in self.rows() if r["state"] in states and (not name or _joined(r["game"]) == _joined(name))), None)

    # ---------- what the user says ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about how smoothly a game runs, else None."""
        t = _TAIL.sub("", _LEAD.sub("", normalize(text.replace("’", "'"))))
        try:
            return self._handle(t)
        except ActionError as e:
            return str(e)
        except (OSError, ValueError) as e:
            print(f"[game tuner] {e.__class__.__name__}: {e}")
            return f"Something went wrong with that, {self.user}, so I've changed nothing more."

    def _handle(self, t: str) -> str | None:
        fresh = self.plan and self.now() - self.plan["at"] < FRESH
        if fresh and _DO.fullmatch(t):
            return self._agreed(self.plan)
        if self.asked_for and self.now() - self.asked_for[1] < FRESH:
            if _WITHOUT.fullmatch(t):
                return self._offer(self.asked_for[0], None)
            if _ANYWAY.fullmatch(t):
                return self._anyway(self.asked_for[0], self.asked_for[2])
        if m := _BACK.fullmatch(t):
            name = m["name"] or m["other"]
            record = self._last("" if _ANY.fullmatch(name) else name)
            if record:
                return self._all_back(record["game"])
            return f"I haven't changed any game's settings, {self.user}." if re.search(r"\bgames?\b", name) else None
        if m := _WHAT.fullmatch(t):
            record = self._last("" if _ANY.fullmatch(m["name"]) else m["name"])
            return self._told(record) if record and "game" in t or record and not _ANY.fullmatch(m["name"]) else None
        tuned = self._last()
        lately = tuned and self.now() - datetime.fromisoformat(tuned["at"]) < timedelta(days=1)
        if lately and (_AGAIN.fullmatch(t) or self.pc.here and _HELPED.fullmatch(t) and self.pc.in_front()):
            return self._start(tuned["game"], tune=False)
        if lately and _MORE.fullmatch(t) and self.pc.here and self.pc.game():
            return self._start(tuned["game"], tune=True)
        if m := _MEASURE.fullmatch(t):
            return self._start(m["name"] or m["other"] or "", tune=False)
        for pattern in _TUNE:
            if m := pattern.fullmatch(t):
                name = m["name"] or ""
                if not name and not self.pc.here:
                    return self._only_windows()
                if re.search(r"\b(?:pc|computer|laptop|internet|wi ?fi)\b", name):
                    return None  # health.py's
                if re.fullmatch("it|this|that", name) and not (self.pc.here and self.pc.in_front()):
                    return None  # something else than a game
                return self._start(name, tune=True)
        return None

    def _only_windows(self) -> str:
        return f"I can only tune games on a Windows PC, {self.user}."

    def _start(self, name: str, tune: bool) -> str | None:
        """Measure the game they mean. None if it isn't a game they named."""
        named = "" if not name or _ANY.fullmatch(name) else name
        if not self.pc.here:
            return None if named else self._only_windows()
        game = self.pc.game()
        if named and not (game and _joined(named) in (_joined(game.name), _joined(game.name).removeprefix("the"))):
            known = next((g for g in [r["game"] for r in self.rows()] + self.pc.installed() + list(games.KNOWN.values()) if _joined(g) == _joined(named)), None)
            return f"Start {known} and play until it's busy, {self.user}, then ask me again. I go by how it really runs." if known else None
        if not game:
            return f"I don't see a game running, {self.user}. Start it, play until it's busy, then ask me again."
        if self._measuring:
            return f"I'm still measuring, {self.user}. Keep playing."
        self.asked_for = (game, self.now(), tune)
        if self._protected(game) and game.name not in self.kept["anyway"]:
            return self._careful(game, tune)
        if not self.frames.allowed():
            return self._ask_windows(game, tune)
        return self._measure(game, tune)

    def _protected(self, game: Game) -> bool:
        return games.guarded(game.name) or anticheat_beside(game.path)

    # ---------- being allowed to measure ----------
    def _ask_windows(self, game: Game, tune: bool) -> str:
        other = " Or say “without measuring”, and I'll go by your graphics card alone." if tune else ""
        if self.kept["joined"] and self.now() - datetime.fromisoformat(self.kept["joined"]) < timedelta(days=7):
            return f"Windows lets me read frame rates from the next time you sign in, {self.user}. Sign out and in again, then ask me once more.{other}"

        def yes():
            if not self.frames.join():
                return f"Windows didn't allow it, {self.user}, so I can't see frame rates.{other}"
            with self.lock:
                self.kept["joined"] = self.now().isoformat()
                self._save()
            return f"Thank you, {self.user}. Windows counts it from your next sign-in, so sign out and in again, then ask me once more.{other}"
        return self._ask(f"To see how {game.name} runs I need Windows' permission to read frame rates, {self.user}. It asks you once, and it counts from your next sign-in. "
                         f"I'd use a small free program of Intel's for it. Shall I have Windows ask you?{other}", yes)

    def _anyway(self, game: Game, tune: bool) -> str:
        if self._measuring:
            return f"I'm still measuring, {self.user}. Keep playing."
        with self.lock:
            if game.name not in self.kept["anyway"]:
                self.kept["anyway"].append(game.name)
                self._save()
        return self._ask_windows(game, tune) if not self.frames.allowed() else self._measure(game, tune)

    def _careful(self, game: Game, tune: bool) -> str:
        """A game with an anti-cheat: what is left to do about it."""
        watched = game.name in games.GUARDED or anticheat_beside(game.path)
        why = f"There's an anti-cheat {f'watching {game.name}' if watched else 'running on this PC'}, {self.user}, and a ban can't be undone, so I leave its files alone and don't measure it."
        if not tune:
            return f"{why} Its own menu can usually show the frame rate. If you want me to all the same, say “measure it anyway”."
        return self._offer(game, None, before=why + " ")

    # ---------- measuring ----------
    def _measure(self, game: Game, tune: bool) -> str:
        self._measuring = True
        threading.Thread(target=self._look, args=(game, tune), name="game tuner", daemon=True).start()
        return f"Keep playing, {self.user}. I'm watching {game.name} for {SECONDS} seconds."

    def _look(self, game: Game, tune: bool):
        try:
            try:
                look = self.frames.measure(game.pid)
            finally:
                self._measuring = False
            if self._closed.is_set():
                return
            if look is None:
                self.tell(f"I couldn't see enough of {game.name}'s frames to tell, {self.user}. Some games hide them.")
            elif tune:
                self._offer(game, look, aloud=True)
            else:
                self.tell(self._compared(game, look))
        except NotAllowed:
            self.tell(f"Windows doesn't let me read frame rates yet, {self.user}. Sign out and in again, then ask me once more.")
        except ActionError as e:
            self.tell(str(e))
        except Exception as e:
            print(f"[game tuner] {e.__class__.__name__}: {e}")
            self.tell(f"Something went wrong while I measured {game.name}, {self.user}.")

    def _compared(self, game: Game, look: Look) -> str:
        """What it runs at now, beside what it was before he changed anything."""
        said = f"{game.name} runs at {look.fps:.0f} frames a second"
        record = self._last(game.name)
        before = record and record.get("before")
        if not before or record["state"] == "waiting":
            waits = " My changes to its settings file wait until you close it." if record and record["state"] == "waiting" and self._in_file(record) else ""
            return f"{said}, and about {look.low:.0f} at its slowest, {self.user}.{waits}"
        with self.lock:
            record["after"] = {"fps": look.fps, "low": look.low}
            self._save()
        self._show(record)
        gain, steadier = look.fps / before["fps"], look.low / max(before["low"], .1)
        numbers = f"{game.name} went from {before['fps']:.0f} to {look.fps:.0f} frames a second, and its slowest moments from {before['low']:.0f} to {look.low:.0f}"
        undone = self._undone(record)
        if gain >= 1.05 or gain > .95 and steadier >= 1.1:
            return f"{numbers}, {self.user}." + (" Say “even smoother” if you want more." if not self._protected(game) else "")
        if undone:
            return f"{numbers}, {self.user}. The game put {'my change' if undone == 1 else f'{undone} of my changes'} back itself, so those need its own menu. {self._by_hand(game)}"
        return f"{numbers}, {self.user}, so that {'made it worse' if gain < .95 else 'made no real difference'}. Say “put my game settings back” and I will."

    def _undone(self, record: dict) -> int:
        """How many of his changes the game's file no longer has."""
        count = 0
        for file, changes in _by_file(record["changes"]).items():
            try:
                now = gs.values(Path(file))
            except (OSError, ValueError):
                continue
            count += sum(now.get(c["key"]) == c["was"] for c in changes)
        return count

    # ---------- the plan ----------
    def _offer(self, game: Game, look: Look | None, before: str = "", aloud: bool = False) -> str:
        """Say what he would change, and ask. aloud: by himself, once he has measured."""
        protected, windows = self._protected(game), self.pc.windows
        monitor, (card, memory, full) = windows.monitor(), self.pc.card()
        screen = monitor[2] if monitor else 60
        changes = gs.plan_windows(windows, game.path)
        file = None if protected else gs.settings_file(game.path)
        if file:
            changes += gs.plan_file(file, look, screen, full)
        waiting = self._last(game.name, ("waiting",))
        if waiting:  # the newer plan starts from the file as it is, so the older one would be counted twice
            changes = [c for c in changes if c["in"] == "windows"]
        if look:
            before = f"{game.name} runs at {look.fps:.0f} frames a second, and about {look.low:.0f} at its slowest, {self.user}. "
            if monitor and look.fps >= monitor[1] * .95 and not look.dips and not any(c["key"] == "refresh" for c in changes):
                return self._say(before + "That's all your monitor can show, so there's nothing to gain.", aloud)
        menu = gs.by_hand(card, memory)
        limit = gs.held(look, screen)
        if limit and not any("FrameRateLimit" in c["key"] or "VSync" in c["key"] for c in changes):
            before += f"Something holds it at {limit}, and your graphics card could do more. Look for a frame limit or v-sync in its menu. "
        self._table(game, look, changes, menu if not file else [], card)
        if not changes:
            if waiting:
                return self._say(f"{before}My changes to its settings wait until you close it.", aloud)
            return self._say(before + (self._by_hand(game) if not limit else "I'd leave the rest as it is."), aloud)
        says = list(dict.fromkeys(c["says"] for c in changes))
        shown = f"{_and(says[:3])}" + (f", and {len(says) - 3} more on the display" if len(says) > 3 and self.brain.stage else f", and {len(says) - 3} more" if len(says) > 3 else "")
        closes = " The part in the game's own settings goes in when you next close it." if any(c["in"] == "file" for c in changes) else ""
        own = " What helps most is in its own menu, and that's on the display." if not file and self.brain.stage else ""
        self.plan = plan = {"game": game, "changes": changes, "look": look, "at": self.now()}
        text = f"{before}I'd change {shown}.{closes}{own}"

        def no():
            if self.plan is plan:
                self.plan = None
        if aloud:
            self.tell(f"{text} Shall I?", lambda: self._agreed(plan), no, f"{text} Say “tune it” and I will.")
            return text
        return self._ask(f"{text} Shall I?", lambda: self._agreed(plan), no)

    def _say(self, text: str, aloud: bool) -> str:
        if aloud:
            self.tell(text)
        return text

    def _ask(self, question: str, run, no=None) -> str:
        hands = self.brain.actions
        if hands:
            question = hands._ask(question, run, about=_CARD)
            hands.pending.refused = no
        return question

    def _by_hand(self, game: Game) -> str:
        """For what he can't change himself."""
        best = gs.by_hand(*self.pc.card()[:2])
        return f"In {game.name}'s own menu, try {best[0].split(',')[0]} on Quality, then shadows one step down." + (" The rest is on the display." if self.brain.stage else "")

    def _table(self, game: Game, look: Look | None, changes: list[dict], menu: list[str], card: str):
        if not self.brain.stage:
            return
        lines = [f"**Now:** {look.fps:.0f} frames a second, {look.low:.0f} at its slowest", ""] if look else []
        if changes:
            lines += ["**I'd change**", "", *dict.fromkeys(f"- {_cap(c['says'])}" for c in changes), ""]
        if menu:
            lines += [f"**In the game's own menu{f', for your {card}' if card else ''}**", "", *(f"- {m}" for m in menu)]
        if lines:
            self.brain.stage.put_up(title=f"{game.name}, smoother", text="\n".join(lines), key=_CARD)

    def _show(self, record: dict):
        if not self.brain.stage:
            return
        b, a = record.get("before"), record.get("after")
        lines = ["| | Before | After |", "|---|---|---|", f"| Frames a second | {b['fps']:.0f} | {a['fps']:.0f} |", f"| At its slowest | {b['low']:.0f} | {a['low']:.0f} |", ""] if a and b else []
        lines += ["**What I changed**", "", *dict.fromkeys(f"- {_cap(c['says'])}" for c in record["changes"])]
        self.brain.stage.put_up(title=f"{record['game']}, before and after" if a and b else record["game"], text="\n".join(lines), key=_CARD)

    def _told(self, record: dict) -> str:
        self._show(record)
        says = list(dict.fromkeys(c["says"] for c in record["changes"]))
        waits = " Those in its settings file wait until you close it." if record["state"] == "waiting" else ""
        return f"In {record['game']} I changed {_and(says)}, {self.user}.{waits}"

    # ---------- doing it ----------
    @staticmethod
    def _in_file(record: dict) -> bool:
        return any(c["in"] == "file" for c in record["changes"])

    def _agreed(self, plan: dict) -> str:
        with self.lock:
            if self.plan is not plan:
                return f"I've done that already, {self.user}."
            self.plan = None
            game, done, trouble = plan["game"], [], ""
            for c in plan["changes"]:
                if c["in"] == "windows":
                    try:
                        if self.pc.windows.read(c["key"], c["where"]) == c["was"]:
                            self.pc.windows.set(c["key"], c["where"], c["now"])
                            done.append(c)
                    except ActionError as e:
                        trouble = f" {e}"
            files = [c for c in plan["changes"] if c["in"] == "file"]
            if not done and not files:
                return f"I couldn't change anything, {self.user}.{trouble}"
            look = plan["look"]
            record = {"id": uuid.uuid4().hex[:12], "game": game.name, "exe": game.path, "at": self.now().isoformat(), "state": "waiting" if files else "done",
                      "changes": done + files, "before": {"fps": look.fps, "low": look.low} if look else None, "after": None}
            self.kept["games"].append(record)
            self._save()
        if self.brain.deeds:
            self.brain.deeds.did(f"changed settings to make {game.name} run smoother", {"do": "game_tuner", "id": record["id"]}, tag=f"game {record['id']}")
        again = f" and say “measure it again” in the same place, {self.user}" if look else ""
        if files:
            self.watch()
            return f"{'Windows is done. ' if done else ''}When you close {game.name} I'll change its settings. Then start it again{again}.{trouble}"
        restart = f"Start {game.name} again{again}" if any(c["key"] in ("game_mode", "card") for c in done) else f"Play on{again}" if again else f"That should help, {self.user}"
        return f"Done. {restart}.{trouble}"

    def _all_back(self, game: str) -> str:
        """Every round of changes to this game, newest first, so that it ends up as it was before the first."""
        said = [self.put_back(r["id"]) for r in self.rows() if r["game"] == game and r["state"] in ("done", "waiting")]
        waits = next((s for s in said if "when you close it" in s), "")
        return waits or next((s for s in said if "left" in s), said[-1])

    def put_back(self, id: str) -> str:
        """Change back what is still as he left it. For "undo that" too."""
        with self.lock:
            record = next((r for r in self.kept["games"] if r["id"] == id and r["state"] in ("done", "waiting")), None)
            if not record:
                raise ActionError("Those game settings are back already.")
            game, back, left, trouble = record["game"], 0, 0, ""
            for c in record["changes"]:
                if c["in"] == "windows":
                    try:
                        if self.pc.windows.read(c["key"], c["where"]) == c["now"]:
                            self.pc.windows.set(c["key"], c["where"], c["was"])
                            back += 1
                        else:
                            left += 1
                    except ActionError as e:
                        trouble, left = f" {e}", left + 1
            later = False
            if record["state"] == "waiting":
                record["state"] = "back"  # the file was never touched
            elif not self._in_file(record):
                record["state"] = "back"
            elif self.pc.running(record["exe"]):
                record["state"], later = "undoing", True
            else:
                n, wanted = self._write(record, back=True)
                back, left, record["state"] = back + n, left + wanted - n, "back"
            self._save()
        if self.brain.deeds:
            self.brain.deeds.taken_back(tag=f"game {id}")
        if later:
            self.watch()
            return f"I'll put {game}'s settings back when you close it, {self.user}."
        if left and not back:
            return f"{game}'s settings have been changed since, {self.user}, so I left them.{trouble}"
        return f"{game}'s settings are back as they were, {self.user}." + (" What has been changed since, I left." if left else "") + trouble

    def _write(self, record: dict, back: bool = False) -> tuple[int, int]:
        """Put his values in the game's file, or the ones before them. (how many went in, how many there were)."""
        n = total = 0
        for file, changes in _by_file(record["changes"]).items():
            total += len(changes)
            n += len(gs.write(Path(file), [(c["key"], c["now"], c["was"]) if back else (c["key"], c["was"], c["now"]) for c in changes]))
        return n, total

    # ---------- waiting for the game to be closed ----------
    def watch(self):
        """Look for the games whose settings wait, until none does. Also when he starts, for those from before."""
        with self.lock:
            if self._watching or self._closed.is_set() or not self.pc.here or not self._waiting():
                return
            self._watching = True
        threading.Thread(target=self._watch, name="game tuner", daemon=True).start()

    def _waiting(self) -> list[dict]:
        """Those to undo first, newest first, as each only knows the values just before it."""
        return [r for r in self.rows() if r["state"] == "undoing"] + [r for r in self.kept["games"] if r["state"] == "waiting"]

    def _watch(self):
        gone: set[str] = set()
        while not self._closed.wait(LOOK_EVERY):
            for record in self._waiting():
                try:
                    if self.pc.running(record["exe"]):
                        gone.discard(record["id"])
                    elif record["id"] in gone:  # not there twice running, so it has finished writing its file
                        self._closed_now(record)
                    else:
                        gone.add(record["id"])
                except Exception as e:
                    print(f"[game tuner] {e.__class__.__name__}: {e}")
            with self.lock:
                if not self._waiting():
                    self._watching = False
                    return

    def _closed_now(self, record: dict):
        with self.lock:
            if record["state"] not in ("waiting", "undoing"):
                return
            back, trouble, n = record["state"] == "undoing", "", 0
            try:
                n, _ = self._write(record, back=back)
            except (ActionError, OSError, ValueError) as e:
                trouble = str(e) if isinstance(e, ActionError) else "I couldn't write its settings file."
            record["state"] = "back" if back and not trouble else "done"  # what couldn't be put back can be asked for again
            if not back and not n:  # nothing of the file to put back
                record["changes"] = [c for c in record["changes"] if c["in"] != "file"]
                if not record["changes"]:
                    record["state"] = "back"
            self._save()
        game = record["game"]
        if trouble or not n:
            self.tell(f"I couldn't {'put back' if back else 'change'} {game}'s settings, {self.user}. {trouble or 'They have been changed since.'}")
        elif back:
            self.tell(f"{game}'s settings are back as they were, {self.user}.")
        else:
            again = " Play to the same place and say “measure it again”." if record["before"] else ""
            self.tell(f"{game}'s settings are changed, {self.user}. You can start it again.{again}")

    def close(self):
        self._closed.set()
        self.frames.close()


def _by_file(changes: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for c in changes:
        if c["in"] == "file":
            out.setdefault(c["where"], []).append(c)
    return out


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if names else ""


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def make_game_tuner(cfg, brain) -> GameTuner | None:
    """From the `game_tuner:` section of the config. On when there is no such section."""
    if not (cfg.raw.get("game_tuner") or {}).get("enabled", True):
        return None
    return GameTuner(brain, Path(cfg.path(cfg.codex.get("workspace", "./workspace"))) / ".jarvis_game_tuner.json", user=cfg.raw.get("user_name", "sir"))
