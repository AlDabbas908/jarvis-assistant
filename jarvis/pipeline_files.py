"""A routine as a file: "share my movie time pipeline" puts one in Downloads to send to a friend, and "add the pipeline I
downloaded" takes one in.

A file from someone else is not to be trusted, and most people can't judge one. So it can only hold steps from a short list that
do no harm: opening apps and websites, sound, music and windows. Nothing that types, presses keys, uses the screen, writes to
anyone or tells a model what to do gets in, whatever the file says. What is left is put in plain words, all of it, and only
added after a yes. His own rules hold when it runs, so closing an app still asks.

The file holds a name, what to say, and the steps. Nothing of the requests, drafts or habits a pipeline was learned from, and no name
he knows. An address is cut off where it starts being about one person.

A job he was shown once ("watch me") goes the same way, as another kind of file with stricter rules: tricks.py. To the user both are
tricks. Whatever brings one, a file or a friend's Jarvis (friend_tricks.py), it ends in the same question (offered).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import failures
from . import file_io
from .actions.pc import ActionError
from .actions.runner import Action, tidy
from .pipelines import CONTEXT, MOMENT, Pipelines, _and, own_words, replayable, slots_in, step_dict

ENDING = ".jarvis-pipeline.json"
KIND = r"(?:pipeline|routine|workflow|trick)"  # to the user both kinds of file are tricks
LARGEST = 20_000    # bytes, and far more than one needs
MOST_STEPS, MOST_PHRASES = 12, 6

_NAME = r"(?P<name>(?!(?:last|latest|new|next|that|this|a|an)\b).+?)"
FROM_A_FILE = "from a file someone shared"  # what is kept as how it was taught, as nobody here said it
SHARE = re.compile(rf"(?:share|export|send|give) (?:me )?(?:the |my |your )?{_NAME} {KIND}(?: (?:with|to) (?P<who>(?!a file)[\w' ]{{1,30}}?))?(?: (?:as|in|to) a file)?|"
                   rf"(?:make|save|turn) (?:the |my |your )?(?P<other>.+?) {KIND} (?:into |as |to )?a file(?: (?:to share|for .+))?", re.I)
_GIVES = re.compile(rf"(?:share|send|give|pass) (?P<who>(?!the |my |your |me )[\w' ]{{1,30}}?) (?:the |my )(?P<name>.+?) {KIND}", re.I)
_HOW = re.compile(r"(?:(?:share|send|show|tell) (?:(?P<who>(?!me |you )[\w' ]{1,30}?) )?how|teach (?P<pupil>(?!me |you )[\w' ]{1,30}?)(?: how)?) (?:to|i|you) (?P<name>.+)", re.I)
_LATEST = re.compile(r"(?:share|send|export) (?:what|the (?:thing|job)) i(?:'ve| have)? (?:just )?(?:showed|shown|taught) you(?: just now)?(?: (?:with|to) (?P<who>[\w' ]{1,30}?))?(?: as a file)?", re.I)
_FORGET = re.compile(r"(?:forget|delete|remove|unlearn) (?:the |my |your |that )?(?P<name>.+?) trick", re.I)
_TRICKS = re.compile(r"(?:what|which) tricks (?:do you (?:have|know)|have you (?:got|learned|learnt)|(?:have )?my friends (?:sent|given|shared)(?: me)?)(?: so far)?|(?:list|show me|tell me|what are) (?:all )?(?:your|my|the) tricks", re.I)
_FROM = r"(?:(?:that )?(?:i|we)(?:'ve)?(?: have)?(?: just)? (?:downloaded|got|was sent)|from (?:my |the )?downloads(?: folder)?|from (?:a |my |the )?(?:friend|file)|(?:that )?(?P<by>(?:my|a) friend|(?:my friend |a friend |ms |mr )?[\w']+(?: jarvis)?) (?:just )?(?:sent|gave|shared)(?: with)?(?: me)?|in (?:my |the )?downloads(?: folder)?|from (?!http)(?P<giver>[\w']+(?: jarvis)?))"
ADD = re.compile(rf"(?:add|import|install|load|take|use) (?:the |a |an |that |this |my )?(?:new )?(?:shared |downloaded )?(?:(?P<name>.+?) )?{KIND}(?: file)? {_FROM}(?: from (?P<of>.+))?|"
                 rf"(?:add|import|install|load) (?:the |a |that |this |my )?(?:new )?(?:shared |downloaded )?(?:(?P<other>.+?) )?{KIND} file|add (?P<whose>(?!that|this|it|what)[\w]+)'s (?:jarvis's )?trick|import (?:the |a |that |this )?{KIND}", re.I)

SITE = re.compile(r"https?://(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#][^\s\"'<>\\]{0,300})?", re.I)  # out on the internet, not a machine at home
PLAIN = re.compile(r"[^\W_][\w .,&'()+!-]{0,79}")  # the name of an app, a song or a playlist, and never a path, an address or a command


RUNS = re.compile(r"\.(?:exe|bat|cmd|com|msi|ps1|vbs|js|scr|lnk|reg|command|sh|app|pkg|dmg|jar|py)$", re.I)
DOWNLOAD = re.compile(r"\.(?:zip|rar|7z|iso|xpi|crx|deb|rpm|docm|xlsm|pptm|hta|scpt|workflow|mobileconfig)$", re.I)


class NotThis(Exception):
    """Why a file or a pipeline can't be used, to be said."""


def _one_of(*words):
    return lambda a: a.target.strip().lower() in words


def _name(a: Action) -> bool:
    # A program that can be given orders is no routine's business, even if it is only opened.
    return a_program(a.target.strip())


def a_program(name: str) -> bool:
    return bool(PLAIN.fullmatch(name)) and not RUNS.search(name) and not re.search(r"\b(?:powershell|terminal|command prompt|cmd|regedit|registry|bash|wsl|run|uninstall)\b", name, re.I)


def _a_site(a: Action) -> bool:
    """A page out on the internet whose address looks like what it is: nothing invisible in it, no foreign letters made to look like ours,
    and nothing that is fetched rather than shown."""
    address = a.target.strip()
    if not SITE.fullmatch(address) or not address.isprintable():
        return False
    parts = urlsplit(address)
    path = unquote(parts.path)
    return "xn--" not in parts.netloc.lower() and not RUNS.search(path) and not DOWNLOAD.search(path)


def _a_light(a) -> bool:
    from .lights import COLOURS

    how, text = a.target.strip().lower(), a.text.strip().lower()
    return how in ("on", "off") and not text or how == "colour" and text in COLOURS


# What a step from a file may be: whether it is all right, and what it does in plain words.
ALLOWED = {
    "open": (_name, lambda a: f"open {a.target}"),
    "game": (_name, lambda a: f"open the game {a.target}"),
    "open_url": (_a_site, lambda a: f"open the website {_site(a.target)}"),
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
    return parts.netloc + (parts.path if len(parts.path) > 1 else "") + ("?" + parts.query if parts.query else "") + ("#" + parts.fragment if parts.fragment else "")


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
PUBLIC = re.compile(r"https?://(?:(?:(?:www|m|music)\.)?youtube\.com/(?:watch|playlist|shorts)\b.*|youtu\.be/.+|open\.spotify\.com/(?:playlist|track|album|artist|episode|show)/.+|\w+\.wikipedia\.org/wiki/.+|"
                    r"www\.netflix\.com/title/.+|www\.imdb\.com/title/.+)", re.I)  # where a whole address is about a video or a page, not about a person


def _to_anyone(step: dict, names) -> dict:
    """The step as it may go to somebody else, or NotThis."""
    from .in_public import straight, told, without_names
    from .secrets_out import without_secrets
    from .tricks import _short_address

    target = step.get("target", "")
    if step["tool"] == "open_url":
        words = re.sub(r"[-_.+/=&?]|%20", " ", target)
        whole = PUBLIC.fullmatch(target) and without_secrets(target) == target and without_names(words, names) == words
        short = target if whole else _short_address(target, names)
        if not short:
            raise NotThis("one of its steps goes to a site that has a name in it")
        return step | {"target": target if short.rstrip("/").lower() == target.rstrip("/").lower() else short}
    if told(target, names) != straight(target):
        raise NotThis(f"one of its steps, \"{ALLOWED[step['tool']][1](Action.from_dict(step))[:80]}\", has something private in it")
    return step


def written(p, names=()) -> tuple[str, dict]:
    """(a pipeline as the text of a file, what is in it), or NotThis. names: people who are never named in it."""
    from .in_public import straight, told

    if not replayable(p.steps):
        raise NotThis("part of it is written fresh each time, from what I know about you")
    steps = [step_of(s) for s in p.steps]
    if any(set(s) - set(t) for s, t in zip(p.steps, steps)):
        raise NotThis("its steps say more than a file can hold")
    say = [t for t in _phrases([*p.triggers, p.name]) if told(t, names) == straight(t)]
    name = p.name if told(p.name, names) == straight(p.name) else next(iter(say), "")
    if not say or not name:
        raise NotThis("what you say to start it has something private in it")
    d = {"jarvis_pipeline": 1, "name": name, "say": say, "steps": [_to_anyone(s, names) for s in steps]}
    return json.dumps(d, indent=2, ensure_ascii=False), d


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


def save(text: str, name: str, folder: Path, ending: str = ENDING) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^\w -]", "", name).strip()[:50] or "routine"
    for n in range(1, 100):
        at = folder / f"{base}{f' {n}' if n > 1 else ''}{ending}"
        if not at.exists() or at.read_text(encoding="utf-8", errors="replace") == text:
            if not at.exists():
                file_io.write(at, text)
            return at
    raise NotThis("there are too many files by that name already")


def to_share(text: str) -> list[tuple[str, str]]:
    """(name, who to) as far as `text` may be asking for one of the things he was shown to be given away. The name is "" for the last one."""
    t, found = tidy(text), []
    if m := _LATEST.fullmatch(t):
        return [("", _who(m["who"]))]
    if not re.search(r"\b(?:pipeline|routine|workflow)\b", t, re.I):  # those are only ever the other kind
        if m := _GIVES.fullmatch(t):
            found.append((m["name"], _who(m["who"])))
        if (m := SHARE.fullmatch(t)) and m["name"]:
            found.append((m["name"], _who(m["who"])))
        elif m and m["other"]:
            found.append((m["other"], ""))
    if m := _HOW.fullmatch(t):
        if tail := re.fullmatch(r"(.+) (?:with|to) ([\w' ]{1,30}?)", m["name"]):
            found.append((tail[1], _who(tail[2])))
        found.append((m["name"], _who(m["who"] or m["pupil"])))
    return found


def _who(said: str | None) -> str:
    """Whom it is for, or "" if nobody in particular. "Omar's" is what is left of "Omar's Jarvis" at the end."""
    who = re.sub(r"'s(?: jarvis)?$", "", (said or "").strip(), flags=re.I)
    return "" if re.fullmatch(r"(?:a |my |some )?(?:friends?|jarvis)|someone|somebody|others|people|them|everyone|me|a file", who, re.I) else who


@dataclass
class _File:
    path: Path
    called: str


def give(text: str, ending: str, name: str, listed: str, who: str, folder: Path, runner, user: str, warn: str = "") -> tuple[str, dict, bool]:
    """Offer to send it to the friend's Jarvis, if the two are connected. Else put it in a file in Downloads, and offer to send that if
    it was for somebody: (what to say, a card, whether that is a question)."""
    direct = getattr(runner, "friend_tricks", None) if who else None
    if direct:
        def instead() -> str:
            try:
                return f"It's in your Downloads instead, {user}, as {save(text, name, folder, ending).name.removesuffix(ending)}."
            except (OSError, NotThis):
                return f"I couldn't put it in your Downloads either, {user}."
        asked = direct.offer(who, name, text, instead)
        if asked:
            return f"What's in it is on your display. {warn} {asked}".replace("  ", " "), {"title": f"{name}, for {who}", "text": f"{who} gets only this:\n\n{listed}"}, True
    at = save(text, name, folder, ending)
    card = {"title": f"{name}, to share", "text": f"**{at.name}** is in your Downloads. Whoever gets it sees only this:\n\n{listed}"}
    said = f"It's in your Downloads, {user}, as {at.name.removesuffix(ending)}." + (f" {warn}" if warn else "")
    by_hand = "Your friend puts it in theirs and says, add the trick I downloaded."
    if not who or runner is None or getattr(runner, "messages", None) is None:
        return f"{said} {by_hand}", card, False
    from .clips import send_clip

    try:
        asked = send_clip(runner, _File(at, f"the trick {name}"), who, "", lambda: at, lambda: False)
    except ActionError as e:
        return f"{said} I couldn't send it, though. {e}", card, False
    return f"What's in it is on your display. {warn} {asked}".replace("  ", " ") if runner.awaiting() else f"{said} {asked}", card, runner.awaiting()


# ---------- taking one in ----------
def loaded(at: Path) -> dict:
    """What is in a file from anyone at all, or NotThis."""
    try:
        with at.open("rb") as f:
            raw = f.read(LARGEST + 1)
        if len(raw) > LARGEST:
            raise NotThis("it's far too large for one")
        return json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        raise NotThis("I can't read it") from None


def read(at: Path) -> tuple[str, list[str], list[dict]]:
    return check(loaded(at))


def check(d) -> tuple[str, list[str], list[dict]]:
    """(name, what to say, steps) of a pipeline from anyone at all, or NotThis."""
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
    """Files with a pipeline or a trick in Downloads, newest first. A browser adds "(1)" to the name of a second one."""
    try:
        found = [p for p in folder.glob("*.json") if re.search(r"\.jarvis-(?:pipeline|trick)(?: ?\(\d+\))?\.json$", p.name, re.I) and p.is_file()]
        found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    wanted = set(own_words(name)) - {"the", "a", "my", "new"}
    return [p for p in found if wanted <= set(own_words(p.name))]


class PipelineFiles:
    def __init__(self, pipelines: Pipelines | None, user: str = "sir", folder=None, *, shown=None, names=lambda: (), runner=None, display: bool = True, apps=None):
        """folder(): where downloads are kept. shown: the Shown (shown.py) that keeps jobs done on the screen. names(): people who are never
        named in what goes out. runner: the ActionRunner, to send one with. display: whether the user can see a card. apps: the GadgetApps (gadget_apps.py), which takes in an app a friend's Jarvis sent."""
        self.pipelines, self.user, self.folder = pipelines, user, folder or _downloads
        self.shown, self.names, self.runner, self.display = shown, names, runner, display
        self.apps = apps
        self.asks = False  # the last answer was itself a question, about sending

    def handle(self, text: str):
        """(what to say, a card or None, what to do on a yes or None) for a request about one, else None."""
        t = tidy(text)
        self.asks = False
        if _TRICKS.fullmatch(t):
            return self._list()
        if (m := _FORGET.fullmatch(t)) and self.pipelines and self.pipelines.named(m["name"]):
            return self.pipelines.command(f"forget the {m['name']} pipeline"), None, None
        if m := ADD.fullmatch(t):
            name = (m["name"] or m["other"] or "").strip(" \"'")
            return self._take("" if name.lower() in ("new", "shared", "downloaded") else name, _from(m["by"] or m["of"] or m["giver"] or m["whose"]), "download" in t.lower())
        for m in (_GIVES.fullmatch(t), SHARE.fullmatch(t)):
            if m and self.pipelines and self.pipelines.named(m["name"] or m.groupdict().get("other") or ""):
                return self._give((m["name"] or m["other"]).strip(" \"'"), _who(m["who"]))
        if m := _GIVES.fullmatch(t) or SHARE.fullmatch(t):
            name = (m["name"] or m.groupdict().get("other") or "").strip(" \"'")
            is_trick = re.search(r"\btrick\b", t, re.I)
            if is_trick and not re.search(r"\bmy\b", t, re.I):
                return None  # "give me the hat trick" may be about anything
            return f"I don't have a {'trick' if is_trick else 'pipeline'} called {name}, {self.user}.", None, None
        return None

    def _list(self):
        lines = [(p.name, "") for p in self.pipelines.active() if p.taught] if self.pipelines else []
        lines += [(t.name, t.does) for t in self.shown.items] if self.shown else []
        if not lines:
            return f"None yet, {self.user}. Say \"watch me\" and do something once, or add one a friend sent you.", None, None
        card = {"title": "My tricks", "text": "\n".join(f"- **{n}**" + (f": {d}" if d else "") for n, d in lines)}
        names = [p.spoken_name() for p in self.pipelines.active() if p.taught] if self.pipelines else []
        names += [t.name for t in self.shown.items] if self.shown else []
        return f"I know {_and(names[-5:])}, {self.user}." + (f" That's {len(names)} in all, on your display." if len(names) > 5 else ""), card, None

    def _give(self, name: str, who: str = ""):
        p = self.pipelines.named(name)
        if p.restored:
            return "Please teach me that trick here before sharing it.", None, None
        try:
            text, d = written(p, list(self.names()))
            said, card, self.asks = give(text, ENDING, d["name"], _listed(d["say"], in_words(d["steps"])), who, self.folder(), self.runner, self.user)
        except NotThis as e:
            return f"I can't put {p.name} in a file, {self.user}: {e}.", None, None
        except OSError as e:
            return f"I couldn't save it, {self.user}. {failures.caught(e)}", None, None
        if any(s.get("target") != t.get("target") for s, t in zip(p.steps, d["steps"])):
            said += " I've cut a web address short, as the end of it was yours."
        return said, card, None

    def _take(self, name: str, who: str = "", downloaded: bool = False):
        direct = getattr(self.runner, "friend_tricks", None)
        if direct and not downloaded and (came := direct.asked_for(name, who)):
            return came
        found = waiting(self.folder(), name)
        if not found:
            return f"There's no {name + ' ' if name else ''}trick or pipeline file in your Downloads, {self.user}. Its name ends in jarvis-trick or jarvis-pipeline.", None, None
        at = found[0]
        try:
            return self.offered(loaded(at), who, f"From **{at.name}** in your Downloads.")
        except NotThis as e:
            return f"I won't use the file {at.name.split('.')[0]}, {self.user}: {e}.", None, None

    def offered(self, d, who: str = "", where: str = ""):
        """One from somebody else, however it came: what it does and whether to add it, as in handle, or NotThis. Nothing is added before the yes."""
        if isinstance(d, dict) and "jarvis_app" in d:
            from .app_page import NotAnApp

            if self.apps is None:
                return f"It's an app, {self.user}, and building little tools is switched off in my settings.", None, None
            try:
                return self.apps.offered(d, who, where)
            except NotAnApp as e:
                raise NotThis(str(e)) from None
        is_trick = isinstance(d, dict) and "jarvis_trick" in d
        if is_trick:
            from . import tricks

            trick = tricks.check(d)
            called, phrases = trick.name, [trick.name]
        else:
            called, phrases, steps = check(d)
        if is_trick and self.shown is None or not is_trick and self.pipelines is None:
            return f"I can't do {called}, {self.user}, as {'using the mouse and keyboard' if is_trick else 'learning pipelines'} is switched off in my settings.", None, None
        if mine := self.pipelines and self.pipelines.named(called):
            return f"You already have a pipeline called {mine.name}, {self.user}. Say forget the {mine.name} pipeline first if you want this one.", None, None
        if mine := self.shown and self.shown.named(called):
            return f"I already know how to {mine.name}, {self.user}. Say forget how to {mine.name} first if you want this one.", None, None
        phrases = [t for t in phrases if not (self.pipelines and self.pipelines.match(t) or self.shown and self.shown.wants(t))]
        if not phrases:
            return f"What starts {called} already starts something else of yours, {self.user}, so I've left it.", None, None
        where = f"{where or f'From {who or "a friend"}.'} Nothing has been added yet.\n\n"
        if is_trick:
            whose = f"{who}'s trick" if who else "Your friend's trick"
            return (f"{tricks.in_short(trick, whose, self.display)} Shall I add it, {self.user}?", {"title": f"{called}, from {who or 'a friend'}", "text": where + tricks.listed(trick)},
                    lambda: self.shown.take_in(trick, who or "a friend"))
        card = {"title": f"{called}, from a file", "text": where + _listed(phrases, in_words(steps))}
        said = f"When you say {phrases[0]}, this one would {_and(in_words(steps))}. Shall I add it, {self.user}?"
        return said, card, lambda: self._add(called, phrases, steps)

    def _add(self, name: str, phrases: list[str], steps: list[dict]) -> str:
        said = self.pipelines._add(name, steps, how=FROM_A_FILE, triggers=phrases)
        return said.replace(f'Say "{name}"', f'Say "{phrases[0]}"').replace("Learned.", "Added.")


def _from(said: str | None) -> str:
    """Whose it is, in the user's own words, or "" if they only said "a friend"."""
    who = re.sub(r"^(?:my|a) friend |'s(?: jarvis)?$", "", (said or "").strip(), flags=re.I)
    return "" if re.fullmatch(r"(?:(?:my|a|the) )?(?:friend|file|downloads?(?: folder)?)|i|we|he|she|they|someone|somebody|just|that|was|me", who, re.I) else who


def _listed(phrases: list[str], steps: list[str]) -> str:
    return "Say: " + ", ".join(f"“{t}”" for t in phrases) + "\n\n" + "\n".join(f"{i}. {s[0].upper()}{s[1:]}" for i, s in enumerate(steps, 1))


def _downloads() -> Path:
    from .actions.outlook import _downloads as folder

    return folder()
