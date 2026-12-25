"""A routine as a file: "share my movie time pipeline" puts one in Downloads to send to a friend, and "add the pipeline I
downloaded" takes one in.

A file from someone else is not to be trusted, and most people can't judge one. So it can only hold steps from a short list that
do no harm: opening apps and websites, sound, music and windows. Nothing that types, presses keys, uses the screen, writes to
anyone or tells a model what to do gets in, whatever the file says. What is left is put in plain words, all of it, and only
added after a yes. His own rules hold when it runs, so closing an app still asks.

The file holds a name, what to say, and the steps. Nothing of the requests, drafts or habits a pipeline was learned from.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .actions.runner import Action, tidy
from .pipelines import CONTEXT, KIND, MOMENT, Pipelines, _and, own_words, replayable, slots_in, step_dict

ENDING = ".jarvis-pipeline.json"
LARGEST = 20_000    # bytes, and far more than one needs
MOST_STEPS, MOST_PHRASES = 12, 6

_NAME = r"(?P<name>(?!(?:last|latest|new|next|that|this|a|an)\b).+?)"
FROM_A_FILE = "from a file someone shared"  # what is kept as how it was taught, as nobody here said it
SHARE = re.compile(rf"(?:share|export|send|give) (?:me )?(?:the |my |your )?{_NAME} {KIND}(?: (?:with|to) (?:a friend|my friends?|someone|others|[\w' ]{{1,30}}))?(?: (?:as|in|to) a file)?|"
                   rf"(?:make|save|turn) (?:the |my |your )?(?P<other>.+?) {KIND} (?:into |as |to )?a file(?: (?:to share|for .+))?", re.I)
_FROM = r"(?:(?:that )?(?:i|we)(?:'ve)?(?: have)?(?: just)? (?:downloaded|got|was sent)|from (?:my |the )?downloads(?: folder)?|from (?:a |my |the )?(?:friend|file)|(?:that )?[\w']+ (?:just )?sent(?: me)?|in (?:my |the )?downloads(?: folder)?)"
ADD = re.compile(rf"(?:add|import|install|load|take|use) (?:the |a |an |that |this |my )?(?:new )?(?:shared |downloaded )?(?:(?P<name>.+?) )?{KIND}(?: file)? {_FROM}(?: from .+)?|"
                 rf"(?:add|import|install|load) (?:the |a |that |this |my )?(?:new )?(?:shared |downloaded )?(?:(?P<other>.+?) )?{KIND} file|import (?:the |a |that |this )?{KIND}", re.I)

SITE = re.compile(r"https?://(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#][^\s\"'<>\\]{0,300})?", re.I)  # out on the internet, not a machine at home
PLAIN = re.compile(r"[^\W_][\w .,&'()+!-]{0,79}")  # the name of an app, a song or a playlist, and never a path, an address or a command


RUNS = re.compile(r"\.(?:exe|bat|cmd|com|msi|ps1|vbs|js|scr|lnk|reg|command|sh|app|pkg|dmg|jar|py)$", re.I)


class NotThis(Exception):
    """Why a file or a pipeline can't be used, to be said."""


def _one_of(*words):
    return lambda a: a.target.strip().lower() in words


def _name(a: Action) -> bool:
    # A program that can be given orders is no routine's business, even if it is only opened.
    return bool(PLAIN.fullmatch(a.target.strip())) and not RUNS.search(a.target.strip()) and not re.search(r"\b(?:powershell|terminal|command prompt|cmd|regedit|registry|bash|wsl|run|uninstall)\b", a.target, re.I)


def _a_light(a) -> bool:
    from .lights import COLOURS

    how, text = a.target.strip().lower(), a.text.strip().lower()
    return how in ("on", "off") and not text or how == "colour" and text in COLOURS


# What a step from a file may be: whether it is all right, and what it does in plain words.
ALLOWED = {
    "open": (_name, lambda a: f"open {a.target}"),
    "game": (_name, lambda a: f"open the game {a.target}"),
    "open_url": (lambda a: bool(SITE.fullmatch(a.target.strip())), lambda a: f"open the website {_site(a.target)}"),
    "search_web": (_name, lambda a: f"search Google for {a.target}"),
    "search_youtube": (_name, lambda a: f"search YouTube for {a.target}"),
    "switch_to": (_name, lambda a: f"bring {a.target} to the front"),
    "close_app": (_name, lambda a: f"close {a.target}, after asking you"),
    "volume": (_one_of("up", "down", "mute", "unmute", "set"), lambda a: {
        "set": f"set the volume to {min(100, max(0, a.count))} percent", "up": "turn the volume up", "down": "turn the volume down"}.get(a.target.strip().lower(), f"{a.target} the sound")),
    "play_music": (_name, lambda a: f"play {a.target} on Spotify"),
    "media": (_one_of("play", "pause", "next", "previous"), lambda a: {"play": "press play", "pause": "pause what is playing"}.get(a.target.strip().lower(), f"go to the {a.target} track")),
    "sound_output": (_name, lambda a: f"move the sound to {a.target}"),
    "lights": (_a_light, lambda a: f"turn the PC's lights {(a.text or a.target).strip().lower()}"),
    "show_desktop": (lambda a: True, lambda a: "show the desktop"),
    "lock_pc": (lambda a: True, lambda a: "lock the computer"),
}
KEEPS = {"volume": ("target", "count"), "lights": ("target", "text"), "show_desktop": (), "lock_pc": ()}  # which of a step's parts count. Otherwise only its target


def _site(address: str) -> str:
    parts = urlsplit(address.strip())
    return parts.netloc + (parts.path if len(parts.path) > 1 else "") + ("?" + parts.query if parts.query else "")


def step_of(d) -> dict:
    """The step, with only the parts that count, or NotThis."""
    a = Action.from_dict(d) if isinstance(d, dict) else None
    if a is None:
        raise NotThis("it has a step I don't know")
    fine, says = ALLOWED.get(a.tool, (None, None))
    if fine is None:
        raise NotThis(f"one of its steps is to {_what(a.tool)}, and that's never taken from a file")
    a = Action(a.tool, **{k: getattr(a, k) for k in KEEPS.get(a.tool, ("target",))})
    if slots_in(step_dict(a)) or not fine(a):
        raise NotThis(f"one of its steps, \"{says(a)[:80]}\", could do more than it says")
    return step_dict(a)


def _what(tool: str) -> str:
    return {"type_text": "type for you", "press_keys": "press keys", "use_screen": "use your mouse", "power": "shut the computer down", "message": "message someone"}.get(
        tool, "send or write email" if tool.startswith("email") else tool.replace("_", " "))


def in_words(steps: list[dict]) -> list[str]:
    return [ALLOWED[s["tool"]][1](Action.from_dict(s)) for s in steps]


# ---------- giving one away ----------
def written(p) -> str:
    """A pipeline as the text of a file, or NotThis."""
    if not replayable(p.steps):
        raise NotThis("part of it is written fresh each time, from what I know about you")
    steps = [step_of(s) for s in p.steps]
    if any(set(s) - set(t) for s, t in zip(p.steps, steps)):
        raise NotThis("its steps say more than a file can hold")
    return json.dumps({"jarvis_pipeline": 1, "name": p.name, "say": _phrases([*p.triggers, p.name]), "steps": steps}, indent=2, ensure_ascii=False)


def _phrases(said: list) -> list[str]:
    """Things to say that start it. None that lean on the moment, or that he already takes for something else."""
    from .commands import classify

    out = []
    for t in said:
        t = re.sub(r"\s+", " ", t).strip().lower() if isinstance(t, str) else ""
        words = own_words(t)
        if t and re.fullmatch(r"[\w' -]{2,60}", t) and words and not classify(t) and not set(words) & (CONTEXT | MOMENT) and t not in out:
            out.append(t)
    return out[:MOST_PHRASES]


def save(p, folder: Path) -> Path:
    text = written(p)
    folder.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^\w -]", "", p.name).strip()[:50] or "routine"
    for n in range(1, 100):
        at = folder / f"{base}{f' {n}' if n > 1 else ''}{ENDING}"
        if not at.exists() or at.read_text(encoding="utf-8", errors="replace") == text:
            at.write_text(text, encoding="utf-8")
            return at
    raise NotThis("there are too many files by that name already")


# ---------- taking one in ----------
def read(at: Path) -> tuple[str, list[str], list[dict]]:
    """(name, what to say, steps) of a file from anyone at all, or NotThis."""
    try:
        with at.open("rb") as f:
            raw = f.read(LARGEST + 1)
        if len(raw) > LARGEST:
            raise NotThis("it's far too large for one")
        d = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        raise NotThis("I can't read it") from None
    if not isinstance(d, dict) or d.get("jarvis_pipeline") != 1:
        raise NotThis("it isn't a pipeline, or it's from a newer version of me")
    name = re.sub(r"\s+", " ", str(d.get("name") or "")).strip()
    steps = d.get("steps")
    if not re.fullmatch(r"[^\W_][\w' -]{1,49}", name) or not isinstance(steps, list) or not 0 < len(steps) <= MOST_STEPS:
        raise NotThis("it isn't put together as it should be")
    phrases = _phrases([*(d["say"][:20] if isinstance(d.get("say"), list) else []), name])
    if not phrases:
        raise NotThis("what you'd say to start it already means something else to me")
    return name, phrases, [step_of(s) for s in steps]


def waiting(folder: Path, name: str = "") -> list[Path]:
    """Pipeline files in Downloads, newest first. A browser adds "(1)" to the name of a second one."""
    try:
        found = [p for p in folder.glob("*.json") if re.search(r"\.jarvis-pipeline(?: ?\(\d+\))?\.json$", p.name, re.I) and p.is_file()]
        found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    wanted = set(own_words(name)) - {"the", "a", "my", "new"}
    return [p for p in found if wanted <= set(own_words(p.name))]


class PipelineFiles:
    def __init__(self, pipelines: Pipelines, user: str = "sir", folder=None):
        """folder(): where downloads are kept."""
        self.pipelines, self.user, self.folder = pipelines, user, folder or _downloads

    def handle(self, text: str):
        """(what to say, a card or None, what to do on a yes or None) for a request about one, else None."""
        t = tidy(text)
        if m := ADD.fullmatch(t):
            return self._take((m["name"] or m["other"] or "").strip(" \"'"))
        if m := SHARE.fullmatch(t):
            return self._give((m["name"] or m["other"]).strip(" \"'"))
        return None

    def _give(self, name: str):
        p = self.pipelines.named(name)
        if not p:
            return f"I don't have a pipeline called {name}, {self.user}.", None, None
        try:
            at = save(p, self.folder())
        except NotThis as e:
            return f"I can't put {p.name} in a file, {self.user}: {e}.", None, None
        except OSError as e:
            return f"I couldn't save it, {self.user}. {e.__class__.__name__}.", None, None
        steps = in_words(p.steps)
        card = {"title": f"{p.name}, to share", "text": f"**{at.name}** is in your Downloads. Whoever gets it sees only this:\n\n" + _listed(p.triggers or [p.name], steps)}
        return f"It's in your Downloads, {self.user}, as {at.name.removesuffix(ENDING)}. Your friend puts it in theirs and says, add the pipeline I downloaded.", card, None

    def _take(self, name: str):
        found = waiting(self.folder(), name)
        if not found:
            return f"There's no {name + ' ' if name else ''}pipeline file in your Downloads, {self.user}. Its name ends in jarvis-pipeline.", None, None
        at = found[0]
        try:
            called, phrases, steps = read(at)
        except NotThis as e:
            return f"I won't use the file {at.name.split('.')[0]}, {self.user}: {e}.", None, None
        mine = self.pipelines.named(called)
        if mine:
            return f"You already have a pipeline called {mine.name}, {self.user}. Say forget the {mine.name} pipeline first if you want this one.", None, None
        used = [t for t in phrases if self.pipelines.match(t)]
        phrases = [t for t in phrases if t not in used]
        if not phrases:
            return f"What starts {called} already starts another of your pipelines, {self.user}, so I've left it.", None, None
        card = {"title": f"{called}, from a file", "text": f"From **{at.name}** in your Downloads. Nothing has been added yet.\n\n" + _listed(phrases, in_words(steps))}
        said = f"When you say {phrases[0]}, this one would {_and(in_words(steps))}. Shall I add it, {self.user}?"
        return said, card, lambda: self._add(called, phrases, steps)

    def _add(self, name: str, phrases: list[str], steps: list[dict]) -> str:
        said = self.pipelines._add(name, steps, how=FROM_A_FILE, triggers=phrases)
        return said.replace(f'Say "{name}"', f'Say "{phrases[0]}"').replace("Learned.", "Added.")


def _listed(phrases: list[str], steps: list[str]) -> str:
    return "Say: " + ", ".join(f"“{t}”" for t in phrases) + "\n\n" + "\n".join(f"{i}. {s[0].upper()}{s[1:]}" for i, s in enumerate(steps, 1))


def _downloads() -> Path:
    from .actions.outlook import _downloads as folder

    return folder()
