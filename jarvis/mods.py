"""“Add Sodium to Minecraft”, “add this mod to my game”, “take that mod out”: mods, put in with a copy of the saves first, and taken out so that the game is as it was.

A mod is a stranger's program that runs as the user, so
- it only comes from Modrinth or Thunderstore, or is a file the user downloaded from there, Nexus or CurseForge themselves (mod_sites.py);
- he says whose it is, how many use it, how new it is and what comes with it, and puts it in after a yes that only the user can give, at this computer.
  "Always allow" doesn't answer that, nor does the phone;
- it is looked over before it goes in: the site's own sum where there is one, Windows Defender, and no programs or files that lead out of the game (mod_files.py).
  That finds the clumsy ones. Nobody can promise that a mod is safe, and he doesn't.

Never into a game with an anti-cheat, as a ban can't be undone (mod_games.watched), and he doesn't help with cheats or copied games.
Nothing is asked of a model. What he put in is in workspace/.jarvis_mods.json, and the copies are in workspace/mods.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import failures
from . import file_io
from . import mod_files as mf
from . import mod_games as mg
from . import my_games
from .actions.pc import IS_WINDOWS, ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .commands import ANOTHER_STEP
from .mod_games import LOADERS, MINECRAFT, Game
from .mod_sites import Mod, Plan, Release, Sites, best, from_page, host_of, joined, known_site, settled
from .mod_sites import plain as clean
from .mod_sites import title

QUICK = .3                       # seconds he waits before he says that he is on it
AGREED = timedelta(minutes=30)   # a yes holds so long while the game is being closed
JUST = timedelta(hours=1)        # a download this old is still "this mod"
FEW = 1000                       # downloads, below which he says how few they are
ABOUT = "a mod for a game"
HERE = "Mods are only for when you're at this computer, as they're other people's programs."

_LEAD = r"(?:(?:please|jarvis|can you|could you|will you|would you|go ahead and|go and|i want you to|i need you to|i want to|i'd like to|help me|let's|hey|just|now|and|okay|ok) )*"
_TAIL = r"(?: (?:for me|please|now|again|thanks|jarvis|sir|on (?:my|this) (?:pc|computer)))*"
_ADD_WORD = r"(?:add|install|put|get(?! rid )|set up|download(?: and install)?)"
_NEW = r"(?:mod|mods|modification|resource pack|texture pack|shaders?|shader pack|plugin)"
_THIS = rf"(?:(?:this|that|the|my) {_NEW}(?: file)?(?: (?:page|here|on (?:my|the) screen|i(?:'ve| have)? (?:just )?downloaded|from (?:my )?downloads))?|the {_NEW} i(?:'ve| have)? (?:just )?(?:got|downloaded)|the (?:last|latest|newest) {_NEW} i downloaded)"
_ADD_THIS = re.compile(rf"{_LEAD}{_ADD_WORD} {_THIS}(?: in)?(?: (?:to|into|in|on|for) (?P<game>.+?))?{_TAIL}")
_ADD = re.compile(rf"{_LEAD}{_ADD_WORD}(?: me)? (?P<what>.+) (?:to|into|in|on|onto|for) (?P<game>.+?){_TAIL}")
_ADD_MOD = re.compile(rf"{_LEAD}{_ADD_WORD}(?: me)? (?:the |a )?(?:(?P<what>.+?) {_NEW}|{_NEW} (?:called|named) (?P<other>.+?)){_TAIL}")
_WITH = re.compile(rf"{_LEAD}mod (?P<game>.+?) with (?P<what>.+?){_TAIL}")
_OUT_WORD = r"(?:remove|uninstall|delete|take out|take|get rid of|pull out)"
_OUT_ALL = re.compile(rf"{_LEAD}{_OUT_WORD} (?:all(?: of)? )?(?:the |my |those |these )?mods(?: out)?(?: (?:of|from|in|for|out of) (?P<game>.+?))?(?: out)?{_TAIL}")
_OUT_THAT = re.compile(rf"{_LEAD}{_OUT_WORD} (?:that|the|this|the last|the new) (?:mod|resource pack|texture pack|shaders?)(?: (?:i|you) (?:just )?(?:added|installed|put in))?(?: (?:back )?out)?(?: (?:of|from|in) (?P<game>.+?))?{_TAIL}")
_OUT = re.compile(rf"{_LEAD}{_OUT_WORD} (?P<what>.+?)(?: (?:back )?out)?(?: (?:of|from|in|for) (?P<game>.+?))?{_TAIL}")
_LIST = re.compile(rf"{_LEAD}(?:(?:what|which)(?: of my)? mods (?:do i have|have i got|are (?:there|installed|in there)|have you (?:put in|added|installed)|did you (?:put in|add|install)|am i (?:using|running))(?: (?:in|on|for|to|into) (?P<a>.+?))?|"
                   rf"(?:what|which) mods are (?:in|on|installed in) (?P<b>.+?)|(?:show me|list|tell me)(?: all)? (?:the |my )?mods(?: (?:in|for|on) (?P<c>.+?))?|(?:show me|list) (?:my |the )?(?P<d>.+?) mods|is (?P<e>.+?) modded){_TAIL}")
_SAVES = r"(?:saves?(?: files?| games?)?|saved games?|worlds?|progress)"
_SAVE = re.compile(rf"{_LEAD}(?:(?:put|bring|get|give me) (?:back )?(?:my |the )?(?P<a>.+? )?{_SAVES}(?: back)?|restore (?:my |the )?(?P<b>.+? )?{_SAVES})(?: (?:in|for|of) (?P<c>.+?))?"
                   rf"(?P<how>(?: (?:from|to))?(?: (?:the way|how|as|like) (?:it|they) (?:was|were))?(?: from)? before (?:the |that |any |all the |i had |you added )?(?:the |any )?mods?(?: (?:went in|was added))?)?{_TAIL}")
_GO = re.compile(r"(?:(?:ok|okay|right|alright|yes|now|jarvis|please) )*(?:(?:add|install|put) it(?: in)?|(?:it's|it is|the game is|i've|i have|the game's|the launcher is) (?:closed|closed it)(?: now)?|i closed it)(?: (?:now|then|please|add it|go ahead))*")
_HOW = re.compile(r"(?:how(?:'s| is| are) (?:the |that |my )?mods?(?: (?:going|coming along|getting on))?|(?:is|are) (?:the|that|my) mods? (?:in|installed|done|ready)(?: yet)?)")
_STOP = re.compile(r"(?:stop|cancel|abort)(?: (?:the|that|adding|installing|putting in))*(?: (?:mods?|it|that|download))?")
_ANY = re.compile(r"(?:it|this|that|there|(?:my|the|this|that)(?: \w+)? game|my games?|the game)")
_VAGUE = re.compile(r"(?:(?:a|an|any|some|more|new|good|cool|the best|another|the|my|few|a few) )*(?:mods?|mod pack|modpack|shaders?|texture packs?|resource packs?|something|stuff|things?)|some|any|more|a few|new|good|cool|an?|the|(?:the )?(?:latest|newest|best)")
# Beside a game but not a mod, unless "mod" is said too.
_OTHER = re.compile(r"(?:my|our|an?|some|\d+)\b.*|.*\b(?:friends?|servers?|updates?|patch|dlcs?|expansion|demo|wiki|trailer|soundtrack|stats|timer|reminder|controller|it|this|that|these|those|them|me|us)\b.*")
_CHEATS = re.compile(r"\b(?:cheats?|cheat ?engine|cheat menu|hacks?|hacked client|hacking|aim ?bot|aim ?assist|wall ?hacks?|esp|x-?ray|trigger ?bot|auto ?clicker|kill ?aura|dupe|duper|unlimited (?:money|robux|v ?bucks)|free robux|skin changer|spinbot)\b", re.I)
_COPIED = re.compile(r"\b(?:cracked|crack|pirated?|torrent|repack|fitgirl|no ?cd|(?:dlc|skin) unlock(?:er)?|unlock(?:s|er for)? (?:all )?(?:the )?dlcs?|free dlcs?|denuvo|anti ?cheat (?:bypass|remover))\b", re.I)


@dataclass
class Answer:
    say: str
    yes: object = None         # what to do after a yes
    card: dict | None = None


@dataclass
class Item:
    """One mod on its way in."""
    id: str
    name: str
    release: Release | None = None
    file: Path | None = None   # what the user downloaded, in his own folder by now
    sha: str = ""
    loader: str = ""           # for what loads mods: the folder in its pack that goes into the game
    needs: tuple = ()
    kind: str = "mod"


@dataclass
class Adding:
    game: Game
    main: Item
    also: list = field(default_factory=list)
    fabric: dict | None = None


class NotClosed(ActionError):
    """It can go on once that is closed."""


class Side:
    """What he needs of this computer. Tests have one of their own."""

    windows = IS_WINDOWS
    installed = staticmethod(my_games.folders)
    minecrafts = staticmethod(mg.minecrafts)
    running = staticmethod(mg.running)
    launcher_open = staticmethod(mg.launcher_open)
    manager = staticmethod(mg.manager_has)

    @staticmethod
    def of(name, address, folder, schema) -> Game:
        return mg.of(name, address, folder, schema)

    @staticmethod
    def playing() -> str:
        from .games import running_game

        return running_game() or ""

    @staticmethod
    def scan(file: Path) -> bool | None:
        from .scam_files import scanned

        return scanned(file)

    @staticmethod
    def newest() -> Path | None:
        from .downloads_fs import downloads
        from .scam_files import newest

        return newest(downloads())

    @staticmethod
    def from_where(path: Path) -> str:
        from .scam_files import came_from

        return came_from(path, itself=True)


def _and(names) -> str:
    names = list(names)
    return f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else "".join(names)


def _some(names, most: int = 3) -> str:
    names = list(names)
    return _and([*names[:most], f"{len(names) - most} more"] if len(names) > most + 1 else names)


def _people(n: int) -> str:
    return f"{n / 1e6:.0f} million" if n >= 2e6 else "over a million" if n >= 1e6 else f"{round(n, -3):,}" if n >= 10_000 else f"{n:,}"


class Mods:
    """Belongs to a Brain."""

    def __init__(self, brain, folder: Path, file: Path, *, sites: Sites | None = None, side=None, user: str = "sir", now=datetime.now):
        self.brain, self.hands, self.folder, self.file, self.user, self.now = brain, brain.actions, folder, file, user, now
        self.sites, self.side = sites or Sites(folder), side or Side()
        self.page = lambda: None          # (address, title) of the page in front, set by the brain
        self.ready = None                 # the voice loop says what came of something slow, once he is free (main.py)
        self.card: dict | None = None
        self.busy = ""                    # what he is putting in, while he is
        self.stop = threading.Event()
        self.agreed: tuple | None = None  # (until when, what) for a yes that waits for the game to be closed
        self._just = False                # nothing else was talked of since he asked for that, so "install it" is about the mod
        self.lock = threading.RLock()
        self._history = []  # enough to show and forget, never enough to change a game
        self.kept = self._read()
        if any(r.get("half") for r in self.kept["mods"]):
            threading.Thread(target=self._tidy, name="mods tidy", daemon=True).start()

    # ---------- what is kept ----------
    def _read(self) -> dict:
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("mods"), list):
                saves = d.get("saves")
                installed = []
                for r in d["mods"]:
                    if self._record(r):
                        installed.append(r)
                    elif isinstance(r, dict) and not r.get("half") and all(isinstance(r.get(k), str) and r[k] for k in ("id", "game", "name", "at")):
                        self._history.append(r)
                return {"mods": installed,
                        "saves": [r for r in saves if self._record(r, save=True)] if isinstance(saves, list) else []}
        except (OSError, ValueError, RecursionError):
            pass
        return {"mods": [], "saves": []}

    @staticmethod
    def _record(r, save=False) -> bool:
        # Half-finished installs are undone at startup. Check the whole record before touching any files.
        if not isinstance(r, dict) or not all(isinstance(r.get(k), str) for k in ("id", "key", "at", "game")) or not re.fullmatch("[0-9a-f]{12}", r["id"]):
            return False
        try:
            datetime.fromisoformat(r["at"])
            if save:
                return (type(r["before"]) is bool and all(mf.safe(r[k]) == r[k] and "/" not in r[k] for k in ("in", "folder"))
                        and isinstance(r["places"], list) and bool(r["places"])
                        and all(isinstance(p, str) and Path(p).is_absolute() and n == str(i) for i, (p, n) in enumerate(r["places"])))
            return (all(isinstance(r[k], str) for k in ("name", "kind", "root", "for", "version", "mod", "profile")) and Path(r["root"]).is_absolute()
                    and all(type(r[k]) is bool for k in ("fresh", "needed", "loader")) and type(r.get("half", False)) is bool
                    and all(isinstance(r[k], list) for k in ("files", "dirs", "needs"))
                    and all(isinstance(n, str) for n in r["needs"]) and all(mf.safe(d) for d in r["dirs"])
                    and all(mf.safe(f["path"]) and re.fullmatch("[0-9a-f]{64}", f["sha"]) and (f["was"] == "" or re.fullmatch("[0-9a-f]{32}", f["was"])) for f in r["files"]))
        except (KeyError, ValueError, TypeError, AttributeError, ActionError):
            return False

    def _save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_suffix(".tmp")
        kept = {**self.kept, "mods": self._history + self.kept["mods"]}
        part.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
        part.replace(self.file)

    def rows(self, *, installed=False) -> list[dict]:
        """What is in, the newest first. Only the privacy page needs incomplete history."""
        rows = [r for r in reversed(self.kept["mods"]) if not r.get("half")]
        return rows if installed else rows + self._history[::-1]

    def forget(self, ids=None):
        """Forget these, or everything with the copies too, for the page of all he keeps. The mods stay in the games, and he can't take them out any more."""
        if self.busy:
            raise ActionError(f"I'm still adding {self.busy}, {self.user}. Ask me again in a moment.")
        with self.lock:
            self._history = [r for r in self._history if ids is not None and r["id"] not in ids]
            gone = [r for r in self.kept["mods"] if ids is None or r["id"] in ids]
            self.kept["mods"] = [r for r in self.kept["mods"] if r not in gone]
            for r in gone:
                shutil.rmtree(self.folder / "old" / r["id"], ignore_errors=True)
            if ids is None:
                self.kept["saves"] = []
                for name in ("old", "saves", "out", "downloads", "own", "work"):
                    shutil.rmtree(self.folder / name, ignore_errors=True)
            self._save()

    def _tidy(self) -> list[dict]:
        """Take out what only went in halfway, because he was closed or the computer went off. Those he can't yet."""
        with self.lock:
            for r in [r for r in reversed(self.kept["mods"]) if r.get("half")]:
                if self.side.running(self._as_kept(r)) or r["profile"] and self.side.launcher_open():
                    continue
                if not self._undo_files(r)[1]:
                    self.kept["mods"].remove(r)
                self._save()
            return [r for r in self.kept["mods"] if r.get("half")]

    def _of(self, key: str) -> list[dict]:
        return [r for r in self.kept["mods"] if r["key"] == key]

    # ---------- what is said ----------
    def _elsewhere(self) -> bool:
        b = self.brain
        return bool(b.on_schedule or b.away_speaker or b.perhaps_not_me or b.actions.last_moment.source == "computer")

    def moved_on(self, waiting):
        """They talked of something else since `waiting`, what was agreed then: only "it's closed" is still about that."""
        if waiting and self.agreed is waiting:
            self._just = False

    def understand(self, text: str) -> tuple | None:
        """(what to do, which mod, which game's name) if `text` is about mods. The game's name is as it was said, or ""."""
        t = plain(text).casefold().replace("’", "'").strip(" .!?")
        t = " ".join(re.sub(r"[!?,]", " ", t).split())
        if len(t) > 200:
            return None
        if self.agreed and _GO.fullmatch(t) and (self._just or "closed" in t):
            return "go", "", ""
        if self.busy and _STOP.fullmatch(t):
            return "stop", "", ""
        if _HOW.fullmatch(t) and (self.busy or self.kept["mods"]):
            return ("how", "", "") if self.busy else ("list", "", "")
        if ANOTHER_STEP.search(re.sub(rf"^{_LEAD}{_ADD_WORD}\b", "", t).replace("and install", "")):
            return None
        said_mod = bool(re.search(rf"\b{_NEW}\b", t))
        if m := _LIST.fullmatch(t):
            name = next((g for g in m.groupdict().values() if g), "")
            return ("list", "", name) if not name or self._game_like(name) else None
        if m := _SAVE.fullmatch(t):
            name = (m["a"] or m["b"] or m["c"] or "").strip()
            if m["how"] or name and re.search(r"\bback\b|\brestore\b", t) and any(self._same(s["game"], name) for s in self.kept["saves"]):
                return "save", "first" if m["how"] and re.search(r"\b(?:any|all)\b", m["how"]) else "", name
        if m := _OUT_ALL.fullmatch(t):
            return "out all", "", m["game"] or ""
        if m := _OUT_THAT.fullmatch(t):
            return "out", "", m["game"] or ""
        if m := _OUT.fullmatch(t):
            what, game = self._bare(m["what"]), m["game"] or ""
            mine = [r for r in self.kept["mods"] if what and joined(self._bare(r["name"].casefold())) == joined(what)]
            if mine or said_mod and (self._game_like(game) if game else re.search(r"\bmods?\b", t)):
                return "out", what, game
        if (m := _ADD_THIS.fullmatch(t)) and ("plugin" not in t or m["game"] and self._game_like(m["game"])):  # browsers and Obsidian have those too
            return "this", "", m["game"] or ""
        if m := _WITH.fullmatch(t):
            return ("add", self._bare(m["what"]), m["game"]) if self._game_like(m["game"]) else None
        # "to" may be in the mod's own name, so each is tried as the one before the game, the last one first
        for cut in reversed([m.start() for m in re.finditer(r" (?:to|into|in|on|onto|for) ", t)]):
            if (m := re.fullmatch(rf"{_LEAD}{_ADD_WORD}(?: me)? (?P<what>.+)", t[:cut])) and (g := re.fullmatch(rf"(?:\w+) (?P<game>.+?){_TAIL}", t[cut + 1:])):
                # "get my stats for Rocket League" and "put it on for Caves" are about something else
                clear = said_mod or not _ANY.fullmatch(self._my(g["game"])) and not _OTHER.fullmatch(m["what"]) and re.fullmatch(rf"{_LEAD}(?:(?:add|install|download)\b.*|put\b.* (?:to|into|in))", f"{t[:cut]} {t[cut + 1:].split()[0]}")
                if clear and (self._game_like(g["game"]) or said_mod and mg.by_name(self._my(g["game"]))):
                    return "add", self._bare(m["what"]), g["game"]
        if m := _ADD_MOD.fullmatch(t):
            what = self._bare(m["what"] or m["other"])
            return ("add", what, "") if re.search(r"\bmods?\b", t) or what and not re.fullmatch(r"(?:chatgpt|codex|browser|chrome|obsidian|claude)", what) and "shader" in t else None
        if m := _OUT_ALL.fullmatch(t):
            return "out all", "", m["game"] or ""
        if m := _OUT_THAT.fullmatch(t):
            return "out", "", m["game"] or ""
        if m := _OUT.fullmatch(t):
            what, game = self._bare(m["what"]), m["game"] or ""
            mine = [r for r in self.kept["mods"] if joined(r["name"]) == joined(what) and what]
            if mine or said_mod and game and self._game_like(game):
                return "out", what, game
        return None

    @staticmethod
    def _my(name: str) -> str:
        return re.sub(r"^(?:my|the) (?!game)(?=.+)", "", name)

    def _called(self, said: str) -> str:
        """The game's own name for what was said."""
        if self._minecraft(said):
            return MINECRAFT
        return next((g for g in dict.fromkeys(r["game"] for r in self.kept["mods"]) if self._same(g, said)), "") or (self._named(said) or [self._my(said)])[0]

    @staticmethod
    def _bare(what: str) -> str:
        """The mod's name without what is said around it."""
        what = re.sub(rf"^(?:the|a|an|my) (?=.+ {_NEW}$)|^{_NEW} (?:called |named )|^(?:the|a) {_NEW} (?:called |named )", "", what.strip())
        return re.sub(r"^(?:the|an?) (?=\S)", "", re.sub(r"(?<=.) (?:mods?|modification|plugin)$", "", what)).strip()

    @staticmethod
    def _minecraft(name: str) -> re.Match | None:
        return re.fullmatch(r"(?:my |the )?minecraft(?:'s)?(?: java)?(?: edition)?(?: (?:version )?(?P<v>\d{1,2}(?:\.\d{1,2}){1,2}))?(?: (?:game|instance))?", name.strip())

    def _same(self, game: str, said: str) -> bool:
        return joined(game) == joined(self._my(said)) or bool(my_games.find(self._my(said), [{"Name": game, "AppID": my_games.STEAM}]))

    def _here(self) -> list[tuple]:
        try:
            return self.side.installed()
        except Exception as e:
            print(f"[mods] couldn't look for games: {e.__class__.__name__}: {e}")
            return []

    def _named(self, said: str) -> tuple | None:
        """The installed game called that: (name, address, folder)."""
        here = self._here()
        rows = [{"Name": n, "AppID": a} for n, a, _ in here]
        found = my_games.find(self._my(said), rows) or my_games.nearly(self._my(said), rows)
        return next((g for g in here if found and g[1] == found["AppID"]), None)

    def _game_like(self, said: str) -> bool:
        """Whether that is a game, and not "my list" or "the calendar"."""
        said = said.strip()
        return bool(_ANY.fullmatch(said) or self._minecraft(said) or self._named(said) or any(self._same(r["game"], said) for r in self.kept["mods"]))

    def handle(self, text: str) -> str | None:
        """What to say if `text` is about mods, else None."""
        asked = self.understand(text)
        if not asked:
            return None
        do, what, game = asked
        self.card = None
        if do == "list":
            return self._list(game)
        if do == "how":
            return f"I'm still adding {self.busy}, {self.user}."
        if self._elsewhere():
            return "I only do that for you, and I'm not sure that was you." if self.brain.perhaps_not_me else HERE
        if do == "stop":
            self.stop.set()
            return f"I'll stop, {self.user}, if it isn't in yet."
        if self.busy:
            return f"I'm still adding {self.busy}, {self.user}. Ask me again in a moment."
        self.hands.moved_on()
        self.hands.trace, self.hands.heard = [], text
        if do == "go":
            until, adding = self.agreed
            self.agreed = None
            if self.brain.always_allow.standing_in:
                return HERE
            return self._go(adding) if self.now() < until else f"That was a while ago, {self.user}. Ask me for the mod again."
        self.agreed = None
        if do == "add" and (_CHEATS.search(what) or _COPIED.search(what)):
            return self._no_cheats(what)
        if do == "add" and (not what or _VAGUE.fullmatch(what)):
            return f"Which mod, {self.user}? Tell me its name and the game, or open its page and say “add this mod”."
        if do == "add":
            return self._work(lambda: self._look_for(what, game), f"I'm looking for {what}.")
        if do == "this":
            page = self.page()  # what is in front now, not in a moment
            return self._work(lambda: self._this(page, game), "Let me look at it.")
        if do == "save":
            return self._work(lambda: self._save_back(game, what == "first"), "Let me look at the copies.")
        return self._work(lambda: self._out(what, game, do == "out all"), "I'm taking it out.")

    @staticmethod
    def _no_cheats(what: str) -> str:
        return "I don't help with copied games or getting around what's paid for." if _COPIED.search(what) else "I don't put cheats into games."

    # ---------- slow things, while he carries on ----------
    def _work(self, job, meanwhile: str, *, adding=False) -> str:
        """job() beside everything else, and then its Answer. A question is only put if nothing else has been asked for since."""
        group, complete, told, came = self.brain.deeds.group, threading.Event(), threading.Event(), []
        later = False

        def said(late: bool) -> str:
            got: Answer = came[0]
            still = not late or group == self.brain.deeds.group and (not self.hands.awaiting() or self.hands.pending.parked)
            if got.yes and not still:
                return f"By the way, {got.say[:1].lower() if got.say.startswith(('That', 'There')) else got.say[:1]}{got.say[1:].rsplit('. ', 1)[0]}. Ask me again when you want it."
            self.card = got.card
            if late and got.card and self.brain.stage:
                self.brain.stage.put_up(**got.card)
            if got.yes:
                self._ask(got)
            return got.say

        def work():
            try:
                if left := self._tidy():
                    raise ActionError(f"{left[-1]['name']} only went into {left[-1]['game']} halfway last time, {self.user}. Close the game{' and its launcher' if left[-1]['profile'] else ''}, then ask me again, and I'll take that out first.")
                came.append(job())
            except ActionError as e:
                came.append(Answer(str(e)))
            except Exception as e:
                print(f"[mods] {e.__class__.__name__}: {e}")
                came.append(Answer(f"I stopped at that mod. {failures.caught(e)}"))
            finally:
                if adding:  # even if tidying a previous install kept this one from starting
                    self.busy = ""
                complete.set()
            if told.wait(30) and later and self.ready:
                self.ready(lambda: said(True))
        threading.Thread(target=work, name="mods", daemon=True).start()
        later = not complete.wait(QUICK if self.ready else 60)
        told.set()
        if later and not self.ready:
            return "The mod job is taking too long. Check the result before trying again."
        return meanwhile if later else said(False)

    def _ask(self, a: Answer):
        wrong = lambda: HERE if self._elsewhere() or self.brain.always_allow.standing_in else None
        self.hands._ask(a.say, lambda: wrong() or a.yes(), about=ABOUT, themselves=True)
        self.hands.pending.adjust = lambda text: wrong() if confirm_reply(text) == "yes" else None

    # ---------- which game ----------
    def _game(self, said: str, loaders=None) -> Game:
        """The game that is meant, once it is certain that he may put mods into it."""
        name = said.strip()
        if not name or _ANY.fullmatch(name):
            name = self.side.playing() or (self.kept["mods"][-1]["game"] if self.kept["mods"] else "")
            if not name:
                raise ActionError(f"Which game, {self.user}? Say “add it to” and the game's name.")
        if m := self._minecraft(name.casefold()):
            return self._which_minecraft(m["v"] or "", loaders)
        found = self._named(name)
        if not found:
            if mg.by_name(name):
                self._watched(name)
            raise ActionError(f"I can't find {name} among your Steam and Epic games, {self.user}, so I don't know where its mods go.")
        name, address, folder = found
        appid = address.removeprefix(my_games.STEAM) if address.startswith(my_games.STEAM) else ""
        if mg.watched(name, folder):
            self._watched(name)
        game = self.side.of(name, address, folder, self.sites.games())
        strict = game.kind == "unreal"  # nothing vouches for it being a game people put mods into
        says = self.sites.steam_says(appid) if appid else None
        if says is None and (strict or appid):
            raise ActionError(f"I can't find out whether {name} has an anti-cheat, {self.user}, and a ban can't be undone. So I leave it alone.")
        if mg.watched(name, folder, says, strict):
            self._watched(name, strict and not says & {8, 20})
        if not game.kind:
            raise ActionError(game.why)
        if who := self.side.manager(game):
            raise ActionError(f"You look after {name}'s mods with {who}, {self.user}, so add it there. The two of us would get in each other's way.")
        return game

    def _watched(self, name: str, online: bool = False):
        why = "People play it against each other online, where mods can get you banned" if online else f"{name} has an anti-cheat, and mods can get you banned"
        raise ActionError(f"{why}. A ban can't be undone, {self.user}, so I leave its files alone.")

    def _which_minecraft(self, version: str, loaders=None) -> Game:
        found = self.side.minecrafts()
        if not found:
            raise ActionError(f"I can't find Minecraft: Java Edition here, {self.user}. Start it once from its launcher, then ask me again. The Bedrock Edition doesn't take these mods.")
        game = mg.which_minecraft(found, version, loaders)
        if not game:
            raise ActionError(f"You haven't played Minecraft {version} here, {self.user}. Start that version once from the launcher, then ask me again.")
        return game

    # ---------- finding a mod ----------
    def _look_for(self, what: str, said_game: str, id: str = "") -> Answer:
        game = self._game(said_game)
        if game.kind == "minecraft":
            return self._from_modrinth(game, what)
        if game.kind != "bepinex":
            raise ActionError(f"Mods for {game.name} are mostly on Nexus, {self.user}, and it only gives them to you in your browser. Download the mod there, then say “add the mod I just downloaded to {game.name}”.")
        mod, exact = best(what, self.sites.find_thunder(game.community, what))
        if not mod:
            raise ActionError(f"I can't find a mod called {what} for {game.name} on Thunderstore, {self.user}. Open its page there and say “add this mod”.{self._two(what)}")
        return self._from_thunder(game, mod, "" if exact else what)

    @staticmethod
    def _two(what: str) -> str:
        return " If those are two mods, ask me for one at a time." if " and " in what else ""

    def _judge(self, mod: Mod):
        """Refuse a cheat, by what it is called."""
        if _CHEATS.search(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", mod.name)) or _COPIED.search(mod.name):
            raise ActionError(f"{self._no_cheats(mod.name)} So I've left {mod.name}.")

    def _from_modrinth(self, game: Game, what: str = "", mod: Mod | None = None) -> Answer:
        exact = True
        if not mod:
            mod, exact = best(what, self.sites.find_minecraft(what, game.version))
            if not mod or not exact:
                anywhere, sure = best(what, self.sites.find_minecraft(what, ""))
                if anywhere and sure:
                    raise ActionError(f"{anywhere.name} isn't out for Minecraft {game.version}, {self.user}, which is the one you play. So I've put nothing in.")
            if not mod:
                raise ActionError(f"I can't find a mod called {what} on Modrinth, {self.user}. If it's on CurseForge, download it there and say “add the mod I just downloaded”.{self._two(what)}")
        self._judge(mod)
        loader = game.loader or ("fabric" if mod.kind == "mod" else "")
        found = self.sites.releases_minecraft(mod, loader, game.version)
        if not found and loader == "quilt":  # which loads Fabric's too
            loader = "fabric"
            found = self.sites.releases_minecraft(mod, loader, game.version)
        if not found:
            self._not_out(mod, game, loader)
        return self._offer_minecraft(game, settled(found, self.sites.now()), loader, "" if exact else what)

    def _not_out(self, mod: Mod, game: Game, loader: str):
        if mod.kind == "mod" and not game.loader:
            for other in ("neoforge", "forge"):
                if self.sites.releases_minecraft(mod, other, game.version):
                    raise ActionError(f"{mod.name} needs {LOADERS[other]} on Minecraft {game.version}, {self.user}, and that has an installer of its own. Run it once from {LOADERS[other]}'s website, then ask me again.")
        raise ActionError(f"{mod.name} isn't out for Minecraft {game.version}{f' with {LOADERS[loader]}' if loader else ''}, {self.user}. So I've put nothing in.")

    def _offer_minecraft(self, game: Game, release: Release, loader: str, asked: str = "", file: Path | None = None) -> Answer:
        there = {r["mod"] for r in self._of(game.key)}
        if release.mod.id in there:
            raise ActionError(f"{release.mod.name} is in Minecraft already, {self.user}.")
        plan = self.sites.plan_minecraft(release, loader, game.version, there) if release.mod.kind == "mod" else Plan(release)
        fabric = None
        if release.mod.kind == "mod" and not game.loader:
            if game.launcher != "official":
                raise ActionError(f"That Minecraft has nothing yet that loads mods, {self.user}. In Prism, open the instance's Edit window and press Install Loader, then ask me again.")
            fabric = self.sites.fabric(game.version)
            game = replace(game, loader="fabric")
        items = [Item(r.mod.id, r.mod.name, r, needs=tuple(p for p, _ in r.needs if p), kind=r.mod.kind) for r in plan.all]
        return self._offer(Adding(game, items[-1], items[:-1], fabric), asked)

    def _from_thunder(self, game: Game, mod: Mod, asked: str = "") -> Answer:
        self._judge(mod)
        records, loaders = self._of(game.key), self._loaders()
        there = {r["mod"] for r in records}
        if mod.id in there:
            raise ActionError(f"{mod.name} is in {game.name} already, {self.user}.")
        if mod.id not in loaders and any((game.folder / "BepInEx" / d / mod.id).exists() for d in ("plugins", "patchers")):
            raise ActionError(f"{mod.name} is in {game.name} already, {self.user}, and it wasn't me who put it in. So I've left it.")
        release = self.sites.newest_thunder(mod)
        if not release:
            raise ActionError(f"Thunderstore doesn't have {mod.name} any more, {self.user}.")
        plan = self.sites.plan_thunder(release, game.community, set(loaders), there, (game.folder / "BepInEx" / "core").is_dir())
        items = [Item(r.mod.id, r.mod.name, r, loader=loaders.get(r.mod.id, ""), needs=tuple(p for p, _ in r.needs)) for r in plan.all]
        return self._offer(Adding(game, items[-1], items[:-1]), asked)

    def _loaders(self) -> dict[str, str]:
        """The packages that load mods, with the folder in each that goes into the game."""
        return {str(p["packageId"]): str(p.get("rootFolder") or "") for p in self.sites.games().get("modloaderPackages") or [] if isinstance(p, dict) and p.get("loader") == "bepinex" and p.get("packageId") and p.get("rootFolder")}

    # ---------- "this mod" ----------
    def _this(self, page, said_game: str) -> Answer:
        url = page[0] if page else ""
        if there := from_page(url):
            site, community, id = there
            if site == "Modrinth":
                mod = self.sites.minecraft(id)
                if not mod:
                    raise ActionError(f"That page isn't a mod I can fetch, {self.user}.")
                if said_game and not _ANY.fullmatch(said_game) and not self._minecraft(said_game):
                    raise ActionError(f"{mod.name} is a mod for Minecraft, {self.user}.")
                return self._from_modrinth(self._game(said_game if said_game and self._minecraft(said_game) else MINECRAFT), mod=mod)
            game = self._game(self._of_community(community, said_game))
            if game.kind != "bepinex" or community and game.community != community:
                raise ActionError(f"That mod is for another game than {game.name}, {self.user}.")
            mod = self.sites.thunder(game.community, id)
            if not mod:
                raise ActionError(f"Thunderstore doesn't have that mod for {game.name}, {self.user}.")
            return self._from_thunder(game, mod)
        file, site = self._downloaded()
        if file:
            return self._from_file(file, site, said_game)
        host = host_of(url)
        if known_site(url) in ("Nexus Mods", "CurseForge"):
            raise ActionError(f"{known_site(url)} only gives its files to you, in your browser, {self.user}. Download the mod there, then say “add the mod I just downloaded”.")
        if host in ("steamcommunity.com", "www.steamcommunity.com"):
            raise ActionError(f"That's on Steam's Workshop, {self.user}. Press Subscribe there, and Steam puts it in. Unsubscribe takes it out again.")
        raise ActionError(f"I only take mods from Modrinth and Thunderstore, or ones you've just downloaded from there, Nexus or CurseForge, {self.user}. Open the mod's page, or tell me its name.")

    def _of_community(self, community: str, said: str) -> str:
        """The name of the game this page of Thunderstore is about, unless another one was named."""
        if said and not _ANY.fullmatch(said) or not community:
            return said
        schema = self.sites.games()
        return next((n for n, a, f in self._here() if (on := mg._on_thunderstore(schema, n, a.removeprefix(my_games.STEAM) if a.startswith(my_games.STEAM) else "")) and on[0] == community), community.replace("-", " "))

    def _downloaded(self) -> tuple[Path | None, str]:
        """(what was downloaded just now, from which of the mod sites)."""
        file = self.side.newest()
        try:
            if not file or not file.is_file() or datetime.now() - datetime.fromtimestamp(max(file.stat().st_mtime, file.stat().st_ctime)) > JUST:
                return None, ""
        except OSError:
            return None, ""
        if file.suffix.lower() not in (".zip", ".jar", ".7z", ".rar", ".pak"):
            return None, ""
        if site := known_site(self.side.from_where(file)):
            return file, site
        raise ActionError(f"The last thing you downloaded, {clean(file.name, 50)}, isn't from Modrinth, Thunderstore, Nexus or CurseForge as far as I can tell, {self.user}. So I've left it.")

    def _from_file(self, file: Path, site: str, said_game: str) -> Answer:
        """A mod the user downloaded: looked over first, then asked about. From here on he works with a copy of his own."""
        if file.stat().st_size > mf.LARGEST:
            raise ActionError(f"That file is far bigger than a mod should be, {self.user}, so I've left it.")
        shutil.rmtree(self.folder / "own", ignore_errors=True)  # one he asked about before
        own = self.folder / "own" / (uuid.uuid4().hex + file.suffix.lower())
        own.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, own)
        try:
            return self._from_own(own, file, site, said_game)
        except BaseException:
            own.unlink(missing_ok=True)
            raise

    def _from_own(self, own: Path, file: Path, site: str, said_game: str) -> Answer:
        self._scan(own, clean(file.name, 40))
        name = title(re.sub(r"(?:-\d+)+$|\s*\(\d+\)$", "", file.stem), 50) or "that mod"  # Nexus puts its numbers behind the name
        if _CHEATS.search(name) or _COPIED.search(name):
            raise ActionError(self._no_cheats(name))
        if site == "Thunderstore" and (m := re.fullmatch(r"([A-Za-z0-9_]+-[A-Za-z0-9_]+)-\d+\.\d+\.\d+(?: ?\(\d+\))?", file.stem)):
            game = self._game(said_game)
            if game.kind == "bepinex" and (mod := self.sites.thunder(game.community, m[1])):
                own.unlink(missing_ok=True)
                return self._from_thunder(game, mod)
        if site in ("Modrinth", "CurseForge"):
            with own.open("rb") as f:
                release = self.sites.of_file(hashlib.file_digest(f, "sha512").hexdigest())
            if release:
                self._judge(release.mod)
                loaders = mf.jar_of(own)[0] if release.mod.kind == "mod" else None
                game = self._game(said_game or MINECRAFT, loaders)
                if game.kind != "minecraft":
                    raise ActionError(f"{release.mod.name} is a mod for Minecraft, {self.user}.")
                own.unlink(missing_ok=True)
                return self._from_modrinth(game, mod=release.mod)
        item = Item(f"file:{mf.sum_of(own)[:16]}", name, file=own, sha=mf.sum_of(own))
        if own.suffix == ".jar":
            loaders, id = mf.jar_of(own)
            game = self._game(said_game if said_game and self._minecraft(said_game) else MINECRAFT, loaders)
            if not game.loader and "fabric" in loaders and game.launcher == "official":
                return self._offer(Adding(replace(game, loader="fabric"), item, [], self.sites.fabric(game.version)), site=site)
            if game.loader not in loaders:
                raise ActionError(f"{name} is made for {_and(sorted(LOADERS[x] for x in loaders if x != 'quilt'))}, {self.user}, and your Minecraft {game.version} {f'has {LOADERS[game.loader]}' if game.loader else 'has nothing yet that loads mods'}. So I've put nothing in.")
            return self._offer(Adding(game, item), site=site)
        game = self._game(said_game)
        if game.kind == "minecraft":
            raise ActionError(f"For Minecraft I take the mod's .jar file, {self.user}, or its name.")
        work = self.folder / "work" / uuid.uuid4().hex
        try:
            self._pairs(game, item, own, work)  # so that what can't go in is said before anything is asked
        finally:
            shutil.rmtree(work, ignore_errors=True)
        also = []
        if game.kind == "bepinex" and not (game.folder / "BepInEx" / "core").is_dir():
            loaders = self._loaders()
            plan = self.sites.plan_thunder(Release(Mod(site, item.id, name), "", "", "", datetime.now(timezone.utc)), game.community, set(loaders), set(), False)
            also = [Item(r.mod.id, r.mod.name, r, loader=loaders.get(r.mod.id, "")) for r in plan.also]
        if game.kind == "stardew" and not any((game.folder / f).exists() for f in ("StardewModdingAPI.exe", "StardewModdingAPI")):
            raise ActionError(f"Stardew Valley needs SMAPI before any mod works, {self.user}, and that has an installer of its own. Get it from smapi.io, run it once, then ask me again.")
        return self._offer(Adding(game, item, also), site=site)

    # ---------- asking ----------
    def _offer(self, a: Adding, asked: str = "", site: str = "") -> Answer:
        r, game = a.main.release, a.game
        for i in a.also:
            if i.release:
                self._judge(i.release.mod)
        out = lambda r: "today" if (d := (self.sites.now() - r.out).days) < 1 else "yesterday" if d == 1 else f"{d} days ago"
        if r:
            by = f" by {r.mod.owner}" if r.mod.owner and joined(r.mod.owner) not in joined(r.mod.name) else ""
            words = lambda x: set(re.findall(r"[a-z0-9]+", x.casefold()))
            sure = words(asked) <= words(r.mod.name)  # "Iris" for Iris Shaders
            said = [("That's" if sure else f"I found nothing called exactly {asked}. The nearest is") + f" {r.mod.name}{by}, from {r.mod.site}" + (f", downloaded {_people(r.mod.downloads)} times." if r.mod.downloads >= FEW else ".")]
            if r.mod.downloads < FEW:
                said.append(f"Only {r.mod.downloads} people have downloaded it.")
            if r.young(self.sites.now()):
                said.append(f"It came out {out(r)}, so nobody has had long to look at it.")
        else:
            said = [f"That's {a.main.name}, which you got from {site}."]
            if game.kind == "minecraft":
                said.append(f"I can't tell which version of Minecraft it's for, and yours is {game.version}.")
        needs = [*(i.name for i in a.also), *(["Fabric"] if a.fabric else [])]
        if needs:
            said.append(f"{_some(needs)}{', which loads mods,' if a.fabric and len(needs) <= 4 else ''} {'comes' if len(needs) == 1 else 'come'} with it.")
        if young := [i for i in a.also if i.release and i.release.young(self.sites.now())]:
            said.append(f"{young[0].name} only came out {out(young[0].release)}." if len(young) == 1 else f"{_some(i.name for i in young)} only came out in the last week.")
        what = "worlds" if game.kind == "minecraft" else "saves"
        said.append(f"I'll copy your {what} first." if mf.has_saves(game) else f"I found no {what} to copy.")
        if self.side.running(game):
            said.append(f"Close {game.name} before you say yes.")
        elif a.fabric and self.side.launcher_open():
            said.append("Close Minecraft's launcher before you say yes.")
        said.append(f"It's somebody else's program, so I check it but can't vouch for it. Shall I add it to {game.said}?" if a.main.kind == "mod" and game.kind != "unreal" else f"Shall I add it to {game.said}?")
        return Answer(" ".join(said), lambda: self._go(a), self._shown(a, site))

    def _shown(self, a: Adding, site: str) -> dict:
        r = a.main.release
        rows = [f"**{a.main.name}** {r.version if r else ''}".strip() + (f" · {r.mod.site} · {r.mod.owner or 'unknown'} · {r.mod.downloads:,} downloads · {r.out:%d %B %Y}" if r else f" · downloaded from {site}")]
        if r and r.mod.about:
            rows += ["", r.mod.about]
        if a.fabric or a.also:
            rows += ["", "**Comes with it**", "", *(["- Fabric, from fabricmc.net"] if a.fabric else []), *(f"- {i.name} {i.release.version}, by {i.release.mod.owner or 'unknown'}" for i in a.also)]
        rows += ["", f"Goes into `{a.game.folder}`. “Take that mod out” makes the game as it was."]
        return {"title": f"A mod for {a.game.name}", "text": "\n".join(rows)}

    # ---------- putting it in ----------
    def _go(self, a: Adding) -> str:
        if self.busy:
            return f"I'm still adding {self.busy}, {self.user}."
        self.busy = a.main.name
        self.stop.clear()

        def job() -> Answer:
            try:
                with self.lock:
                    said = self._put_in(a)
                shutil.rmtree(self.folder / "own", ignore_errors=True)
                return said
            except NotClosed as e:
                self.agreed, self._just = (self.now() + AGREED, a), True
                return Answer(str(e))
        return self._work(job, f"I'm adding {a.main.name}. I'll tell you when it's in.", adding=True)

    def _closed(self, game: Game, launcher: bool = False):
        if self.side.running(game):
            raise NotClosed(f"{game.name} is still open, {self.user}. Close it, then say “add it now”.")
        if launcher and self.side.launcher_open():
            raise NotClosed(f"Minecraft's launcher is still open, {self.user}, and it would undo what I do. Close it, then say “add it now”.")

    def _scan(self, file: Path, name: str) -> bool:
        """Whether Windows Defender looked at it. Raises if it found something."""
        found = self.side.scan(file)
        if found or not file.exists():  # it is taken away while he looks, too
            raise ActionError(f"Windows Defender finds something harmful in {name}, {self.user}, so I've put nothing in.")
        return found is False

    def _pairs(self, game: Game, item: Item, file: Path, work: Path) -> list[tuple[Path, str]]:
        """Where each of its files goes, once it has been looked over."""
        if game.kind == "minecraft":
            if item.kind == "mod":
                loaders, _ = mf.jar_of(file)
                if game.loader and game.loader not in loaders:
                    raise ActionError(f"{item.name} isn't made for {LOADERS[game.loader]}, {self.user}, so I've put nothing in.")
            return mf.for_minecraft(file, item.release.file if item.release and item.release.file else item.name, item.kind)
        if file.suffix == ".pak":
            top = work / item.id.replace(":", "-")
            top.mkdir(parents=True)
            shutil.copyfile(file, top / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', item.name)}.pak")
        else:
            top = mf.unpack(file, work / item.id.replace(":", "-"))
        if game.kind == "bepinex":
            return mf.for_bepinex(top, re.sub(r"[^A-Za-z0-9_-]+", "_", item.name) if item.id.startswith("file:") else item.id, game, item.loader)
        return mf.for_stardew(top)[0] if game.kind == "stardew" else mf.for_unreal(top)

    def _put_in(self, a: Adding) -> Answer:
        game = a.game
        self._closed(game, bool(a.fabric))
        work, done, looked, copy = self.folder / "work" / uuid.uuid4().hex, [], True, None
        try:
            ready = []
            for item in [*a.also, a.main]:
                if self.stop.is_set():
                    raise ActionError(f"I've stopped, {self.user}, and put nothing in.")
                file = item.file or self.sites.download(item.release, self.folder / "downloads", self.stop.is_set)
                if item.file and (not file.exists() or mf.sum_of(file) != item.sha):
                    raise ActionError(f"That file isn't what it was when I looked at it, {self.user}, so I've put nothing in.")
                looked &= self._scan(file, item.name)
                ready.append((item, self._pairs(game, item, file, work)))
            ready = self._without_doubles(game, a, ready)
            self._closed(game, bool(a.fabric))  # all that took a while
            copy = self._copy_saves(game)
            fresh = not (game.folder / "BepInEx").exists()

            def note(record: dict):
                """Written down before anything of it is in the game, so that it can always be taken out."""
                done.append(record)
                self.kept["mods"].append(record)
                self._save()
            if a.fabric:
                self._add_fabric(game, a.fabric, note)
            for item, pairs in ready:
                if self.stop.is_set():
                    raise ActionError(f"I've stopped, {self.user}, and put nothing in.")
                id, theirs = uuid.uuid4().hex[:12], {f["path"].lower(): r["name"] for r in self._of(game.key) for f in r["files"]}
                r = item.release
                mf.put_in(game.folder, pairs, self.folder / "old" / id, theirs, lambda put, item=item, r=r, id=id: note({"id": id, "game": game.name, "key": game.key, "kind": game.kind, "root": str(game.folder), "site": r.mod.site if r else "", "mod": item.id, "name": item.name, "version": r.version if r else "", "release": r.id if r else "",
                             "sha512": r.sha512 if r else "", "for": game.version, "at": self.now().isoformat(), **put, "needed": item is not a.main, "needs": list(item.needs), "loader": bool(item.loader), "fresh": bool(item.loader) and fresh, "profile": "", "half": True}))
            for r in done:
                del r["half"]
            self._save()
        except BaseException:
            for r in reversed(done):
                r["half"] = True
                if not self._undo_files(r)[1]:
                    self.kept["mods"].remove(r)
            try:
                self._save()
            except OSError:
                pass  # what the file still says is tidied up when he starts again
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)
            shutil.rmtree(self.folder / "downloads", ignore_errors=True)
        main = done[-1]
        self.brain.deeds.did(f"added {main['name']} to {game.name}", {"do": "mods", "id": main["id"]}, tag=f"mod {main['id']}")
        with_it = [r["name"] for r in done[:-1]]
        said = [f"{main['name']} is in {game.name}{f', with {_some(with_it)}' if with_it else ''}, {self.user}{', and your ' + ('worlds' if game.kind == 'minecraft' else 'saves') + ' are copied' if copy else ''}."]
        if self.side.windows and not looked:
            said.append("Windows Defender couldn't look at it, though.")
        if a.fabric:
            said.append(f"In the launcher, pick fabric-loader-{game.version} beside the Play button.")
            server = getattr(self.brain, "game_server", None)
            if server and server.version and server.version != game.version:
                said.append(f"Your Minecraft server is on {server.version}, though, so pick that one when you play there.")
        elif a.main.kind == "resourcepack":
            said.append("Switch it on in Minecraft's options, under Resource Packs.")
        elif a.main.kind == "shader":
            said.append("Pick it in Minecraft's video settings, under Shader Packs. That needs Iris.")
        said.append("If you don't like it, say “take that mod out”.")
        return Answer(" ".join(said))

    def _without_doubles(self, game: Game, a: Adding, ready: list) -> list:
        """Leave out what somebody put into Minecraft already: with two of one mod it doesn't start."""
        if game.kind != "minecraft":
            return ready
        here = {}
        try:
            for f in sorted((game.folder / "mods").glob("*.jar"))[:500]:
                try:
                    here.setdefault(mf.jar_of(f)[1], f.name)
                except ActionError:
                    continue
        except OSError:
            pass
        here.pop("", None)
        out = []
        for item, pairs in ready:
            id = mf.jar_of(pairs[0][0])[1] if item.kind == "mod" else ""
            if id not in here:
                out.append((item, pairs))
            elif item is a.main:
                raise ActionError(f"{item.name} is in Minecraft already, {self.user}, as {clean(here[id])}. So I've left it as it is.")
        return out

    def _add_fabric(self, game: Game, profile: dict, note):
        launcher = mg.minecraft_folder() if not hasattr(self.side, "launcher") else self.side.launcher
        was = (launcher / "versions" / profile["id"]).exists()
        way = f"versions/{profile['id']}/{profile['id']}"
        files = [] if was else [{"path": f"{way}.json", "sha": hashlib.sha256(json.dumps(profile).encode()).hexdigest(), "was": ""}, {"path": f"{way}.jar", "sha": hashlib.sha256(b"").hexdigest(), "was": ""}]
        note({"id": uuid.uuid4().hex[:12], "game": game.name, "key": game.key, "kind": "fabric", "root": str(launcher), "site": "Fabric", "mod": "fabric", "name": "Fabric", "version": profile["id"], "release": "", "sha512": "", "for": game.version,
                "at": self.now().isoformat(), "files": files, "dirs": [] if was else [f"versions/{profile['id']}"], "needed": True, "needs": [], "loader": True, "fresh": False, "profile": profile["id"], "half": True})
        mg.add_profile(launcher, profile, game.folder)

    def _copy_saves(self, game: Game) -> dict | None:
        """A copy of the saves as they are now. None if there are none."""
        place = self.folder / "saves" / re.sub(r"[^A-Za-z0-9]+", "-", f"{game.name} {uuid.uuid5(uuid.NAMESPACE_URL, game.key).hex[:8]}")
        copy = mf.copy_saves(game, place, self.now())
        if copy:
            mine = [s for s in self.kept["saves"] if s["key"] == game.key]
            self.kept["saves"].append({"id": uuid.uuid4().hex[:12], "game": game.name, "key": game.key, "in": place.name, **copy, "before": not self._of(game.key)})
            for old in mine[1:-(mf.COPIES - 2)] if len(mine) >= mf.COPIES else []:  # the first ever stays
                shutil.rmtree(self.folder / "saves" / old["in"] / old["folder"], ignore_errors=True)
                self.kept["saves"].remove(old)
            self._save()
        return copy

    # ---------- taking it out ----------
    def _undo_files(self, record: dict) -> tuple[int, int]:
        root, out = Path(record["root"]), self.folder / "out" / f"{re.sub(r'[^A-Za-z0-9]+', '-', record['name'])}-{record['id']}"
        others = {f["path"].lower(): (r, f) for r in self.kept["mods"] if r["id"] != record["id"] and r["root"] == record["root"] for f in r["files"]}
        for f in record["files"]:
            if f["was"] and (heir := others.get(f["path"].lower())) and (kept := self.folder / "old" / record["id"] / f["was"]).is_file():
                # another mod has the same file, so what lay there before comes back when that one goes
                to = self.folder / "old" / heir[0]["id"] / f["was"]
                to.parent.mkdir(parents=True, exist_ok=True)
                with file_io.staged(to) as part:
                    shutil.copy2(kept, part)
                heir[1]["was"] = f["was"]
        if record["profile"]:
            mg.drop_profile(root, record["profile"])
        got = mf.take_out(root, record, self.folder / "old" / record["id"], out, others)
        if record["fresh"] and not got[1] and (root / "BepInEx").is_dir():  # its log, and the settings it wrote for each mod
            try:
                out.mkdir(parents=True, exist_ok=True)
                shutil.move(root / "BepInEx", mf._free(out / "BepInEx"))
            except (OSError, shutil.Error):
                got = got[0], got[1] + 1
        if not got[1]:
            shutil.rmtree(self.folder / "old" / record["id"], ignore_errors=True)
        return got

    def _out(self, what: str, said_game: str, every: bool) -> Answer:
        records = [r for r in self.rows(installed=True) if not r["needed"]]
        if said_game and not _ANY.fullmatch(said_game):
            records = [r for r in records if self._minecraft(said_game) and r["game"] == MINECRAFT or self._same(r["game"], said_game)]
        where = f" into {self._called(said_game)}" if said_game and not _ANY.fullmatch(said_game) else ""
        if what:
            named = [r for r in self.rows(installed=True) if joined(self._bare(r["name"].casefold())) == joined(what) and (not where or r["key"] in {x["key"] for x in records} or self._same(r["game"], said_game))]
            if not named:
                raise ActionError(f"I haven't put a mod called {what}{where or ' into anything'}, {self.user}, and I only take out what I put in.")
            records = named
        if not records:
            raise ActionError(f"I haven't put any mods{where or ' in'}, {self.user}, and I only take out what I put in.")
        records = [r for r in records if r["key"] == records[0]["key"]] if every else records[:1]
        first = records[0]
        lean = self._leaning(records)
        if lean:
            return Answer(f"{_some(r['name'] for r in lean)} {'needs' if len(lean) == 1 else 'need'} {first['name']}, so {'that comes' if len(lean) == 1 else 'those come'} out too. Shall I?", lambda: self._work(lambda: Answer(self.take_out([*records, *lean])), "I'm taking them out."))
        return Answer(self.take_out(records))

    def _leaning(self, records: list[dict]) -> list[dict]:
        """The other mods there that don't work without these."""
        gone, out = {r["mod"] for r in records}, []
        rest = [r for r in self._of(records[0]["key"]) if r not in records]
        loader = any(r["loader"] for r in records)
        while more := [r for r in rest if r not in out and (loader and not r["loader"] and r.get("kind") != "fabric" or gone & set(r["needs"]))]:
            out += more
            gone |= {r["mod"] for r in more}
        return out

    def take_out(self, records: list[dict]) -> str:
        """Take these out, with what only they needed, so that the game is as it was."""
        with self.lock:
            records = [r for r in records if r in self.kept["mods"]]
            if not records:
                raise ActionError("That mod is out already.")
            first, key = records[0], records[0]["key"]
            game = self._as_kept(first)
            if self.side.running(game):
                raise ActionError(f"{first['game']} is still open, {self.user}. Close it, then ask me again.")
            rest, extra, kept_loader = [r for r in self._of(key) if r not in records], [], False
            while loose := [r for r in rest if r not in extra and r["needed"] and not any(r["mod"] in x["needs"] or r["loader"] and not x["loader"] for x in rest if x is not r and x not in extra)]:
                extra += loose
            for r in [r for r in extra if r["loader"]]:
                if self._strangers(r):
                    extra.remove(r)  # mods he didn't put in need it
                    kept_loader = True
            if any(r["profile"] for r in extra) and self.side.launcher_open():
                raise ActionError(f"Minecraft's launcher is still open, {self.user}, and it would undo what I do. Close it, then ask me again.")
            copied = True
            try:
                self._copy_saves(game)
            except ActionError:
                copied = False
            changed = stuck = 0
            for r in [*records, *extra]:
                c, s = self._undo_files(r)
                changed, stuck = changed + c, stuck + s
                if not s:
                    self.kept["mods"].remove(r)
                    if heir := next((x for x in self.kept["mods"] if x["root"] == r["root"]), None):  # a folder both are in goes with the last of them
                        heir["dirs"] += [d for d in r["dirs"] if d not in heir["dirs"] and (Path(r["root"]) / d).is_dir()]
                self._save()
                self.brain.deeds.taken_back(tag=f"mod {r['id']}")
        if stuck:
            raise ActionError(f"I couldn't take all of it out of {first['game']}, {self.user}, as something still has it open. Ask me again once that's closed.")
        names = _some(r["name"] for r in records)
        said = [f"{names} {'is' if len(records) == 1 else 'are'} out of {first['game']}{f', with {_some(r['name'] for r in extra)}' if extra else ''}, {self.user}."]
        if changed:
            said.append(f"{'A file' if changed == 1 else f'{changed} files'} had been changed since, so I kept {'it' if changed == 1 else 'them'} in my folder.")
        if kept_loader:
            said.append("What loads the mods stays, as others you put in need it.")
        if not self._of(key) and not kept_loader:
            said.append("The game is as it was before.")
        if any(s["key"] == key for s in self.kept["saves"]):
            said.append(f"If something you {'built' if first['kind'] == 'minecraft' else 'saved'} needed it, say “put my {first['game']} {'worlds' if first['kind'] == 'minecraft' else 'saves'} back”.")
        if not copied:
            said.append("I couldn't copy your saves this time.")
        return " ".join(said)

    def _strangers(self, loader: dict) -> bool:
        """Whether there are mods beside his that this loads."""
        mine = {f["path"].lower() for r in self.kept["mods"] if r["root"] == loader["root"] for f in r["files"]}
        root = Path(loader["root"])
        if loader["kind"] == "fabric":
            return False  # the profile is only a way to start the game, and they may have another
        try:
            return any(f.relative_to(root).as_posix().lower() not in mine for d in ("plugins", "patchers") for f in (root / "BepInEx" / d).rglob("*.dll"))
        except OSError:
            return True

    def _as_kept(self, r: dict) -> Game:
        """The game of a record, as far as it takes to see whether it is open and to copy its saves."""
        key = r["key"]
        root = next((Path(x["root"]) for x in self._of(key) if x["kind"] != "fabric"), Path(r["root"]))
        kind = "minecraft" if r["game"] == MINECRAFT else r["kind"]
        places = tuple(dict.fromkeys(Path(p) for s in self.kept["saves"] if s["key"] == key for p, _ in s["places"]))
        return Game(r["game"], kind, root, key, version=r["for"], saves=places)

    def undo(self, id: str) -> str:
        """For "undo that"."""
        record = next((r for r in self.kept["mods"] if r["id"] == id), None)
        if not record:
            raise ActionError("That mod is out already.")
        if self._elsewhere():
            raise ActionError(HERE)
        if self.busy:
            raise ActionError(f"I'm still adding {self.busy}, {self.user}. Ask me again in a moment.")
        if self._leaning([record]):
            raise ActionError(f"Other mods need {record['name']} now. Say “take the {record['name']} mod out”, and I'll tell you which.")
        return self.take_out([record])

    # ---------- the saves ----------
    def _save_back(self, said: str, first: bool) -> Answer:
        copies = [s for s in self.kept["saves"] if not said or _ANY.fullmatch(said) or self._same(s["game"], said)]
        if not copies:
            raise ActionError(f"I have no copy of {f'your {self._called(said)} saves' if said else 'any saves'}, {self.user}. I make one whenever I put a mod in.")
        copies = [s for s in copies if s["key"] == copies[-1]["key"]]
        before = [s for s in copies if s["before"]]
        copy = before[-1] if before else copies[0] if first else copies[-1]
        what = "worlds" if copy["game"] == MINECRAFT else "saves"
        at = datetime.fromisoformat(copy["at"])
        days = (self.now().date() - at.date()).days
        when = f"{'today' if days == 0 else 'yesterday' if days == 1 else f'on {at.day} {at:%B}'} at {at:%H:%M}"

        def yes() -> str:
            return self._work(lambda: Answer(self._put_saves(copy, what)), f"I'm putting your {what} back.")
        return Answer(f"That puts your {copy['game']} {what} back to how they were {when}, before the mods went in, {self.user}. What you've played since goes, and I keep a copy of it. Shall I?" if copy["before"] else
                      f"That puts your {copy['game']} {what} back to how they were {when}, {self.user}. What you've played since goes, and I keep a copy of it. Shall I?", yes)

    def _put_saves(self, copy: dict, what: str) -> str:
        with self.lock:
            records = [r for r in self.kept["mods"] if r["key"] == copy["key"]]
            places = tuple(Path(p) for p, _ in copy["places"])
            kind = "minecraft" if copy["game"] == MINECRAFT else ""
            root = Path(records[0]["root"]) if records else places[0].parent if kind else next((f for n, a, f in self._here() if a == copy["key"]), Path(copy["places"][0][0]))
            game = Game(copy["game"], kind, root, copy["key"], saves=places)
            if self.side.running(game):
                raise ActionError(f"{copy['game']} is still open, {self.user}. Close it, then ask me again.")
            out = self.folder / "out" / f"{re.sub(r'[^A-Za-z0-9]+', '-', copy['game'])}-{what}-{self.now().strftime(mf.MARK)}"
            mf.put_saves_back(copy, self.folder / "saves" / copy["in"], places, out)
        self.brain.deeds.did(f"put your {copy['game']} {what} back to an earlier copy", why=f"the ones from before are in {out}")
        steam = " If Steam asks which saves to keep, choose the ones on this computer." if copy["key"].startswith(my_games.STEAM) else ""
        return f"Your {copy['game']} {what} are back, {self.user}. The ones from before are in my folder.{steam}"

    # ---------- which are there ----------
    def _list(self, said: str) -> str:
        records = [r for r in self.rows(installed=True) if not said or _ANY.fullmatch(said) or self._minecraft(said) and r["game"] == MINECRAFT or self._same(r["game"], said)]
        if not records:
            return f"I haven't put any mods into {self._called(said) if said and not _ANY.fullmatch(said) else 'your games'}, {self.user}. I don't know about ones you put in yourself."
        games: dict[str, list] = {}
        for r in records:
            games.setdefault(r["game"], []).append(r)
        self.card = {"title": "Mods I put in", "text": "\n\n".join(f"**{g}**\n\n" + "\n".join(f"- {r['name']} {r['version']}" + (", as another needs it" if r["needed"] else "") for r in rs) for g, rs in games.items())}
        parts = [f"{_some((r['name'] for r in rs if not r['needed']), 5) or _some(r['name'] for r in rs)} in {g}" for g, rs in games.items()]
        return f"I put {_and(parts)}, {self.user}."

    def close(self):
        self.stop.set()
        if self.lock.acquire(timeout=5):  # a mod on its way in is taken out again first
            self.lock.release()


def make_mods(cfg, brain, native: bool) -> Mods | None:
    """From the `mods:` section of the config. On when there is no such section: nothing is looked at until the user asks."""
    if not (cfg.raw.get("mods") or {}).get("enabled", True) or not brain.actions:
        return None
    workspace = Path(cfg.path(cfg.codex.get("workspace", "./workspace")))

    def nothing(*a, **k):
        raise OSError("nothing is fetched here")
    folder = workspace / "mods"
    return Mods(brain, folder, workspace / ".jarvis_mods.json", sites=Sites(folder) if native else Sites(folder, fetch=nothing), user=cfg.raw.get("user_name", "sir"))
