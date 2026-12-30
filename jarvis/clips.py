"""Game clips: "clip that" keeps the last 30 seconds of the game, "send that clip to Omar on Discord" gets it to a friend.

NVIDIA's own Instant Replay does the recording, on the part of the graphics card made for it, and Jarvis asks NVIDIA's app
for it (actions/nvidia.py). He turns it on when a game starts and off again when it ends, unless it was on already. What
it saves is as long as its own setting says, so he keeps just the end of it, up to where the user began to talk to him.

Sending goes the way of any message (messages.py): WhatsApp after a yes, and on Discord the user presses Enter.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import arabic_names
from . import clip_video, file_io
from .actions.nvidia import NvidiaApp, NvidiaError
from .actions.pc import ActionError
from .mac import IS_MAC
from .messages import APPS, Messages, app_named
from .actions.runner import Action, tidy

LATELY = 600      # seconds that "send it to Omar" can still mean the clip
SAVE_WAIT = 20    # for NVIDIA's app to write the recording
LONGEST = 1200    # seconds, as long as Instant Replay goes

_NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())} | \
    {"a": 1, "an": 1, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "couple of": 2, "few": 3}
_N = r"(?P<n>\d+|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + r")"
_LAST = rf"(?:the )?(?:last|past|previous) (?:{_N}[ -]?)?(?P<unit>half a minute|half minute|sec(?:ond)?s?|min(?:ute)?s?)"
_IT = r"(?:that|this|it)"
_GAME = r"(?: (?:of|from|in) (?:the |my |this )?(?:game|gameplay|match|round))?"
_SEND = r"(?:,? and (?:then )?(?P<send>(?:send|share) (?:it|that|the clip) (?:to|with) .+))?"
_CLIP = re.compile(
    rf"(?:(?:clip|klip) (?:{_IT}|{_LAST})(?: (?:one|play|moment|bit|kill|goal|shot))?|(?:clip|save|keep|record|capture|get) {_LAST.replace('?P<n>', '?P<n2>').replace('?P<unit>', '?P<unit2>')}{_GAME}|"
    rf"(?:save|make|take|get|grab)(?: me)? (?:a |the |that |this )?(?:game )?clip(?: of (?:{_IT}(?: (?:play|moment|kill|goal|shot))?|{_LAST.replace('?P<n>', '?P<n3>').replace('?P<unit>', '?P<unit3>')}))?{_GAME}|"
    rf"save (?:the |that |an? )?(?:instant )?replay){_SEND}", re.I)
_MISHEARD = re.compile(r"(?:click|flip|clips?|quick|glib|lip|clipped) (?:that|dat|it)|clip(?: bat| hat| dad)", re.I)  # taken for it only in a game
_WHICH = r"(?:(?:the|that|this|my)(?: last| latest)? (?:game )?(?:clip|replay)(?: of .{2,40}?)?)"
_APP = r"(?: (?:on|over|via|through|using) (?P<app>what'?s ?app|whats ?up|discord|this ?cord))?"
_WHO = rf"(?P<who>[\w][\w{arabic_names.MARKS}() .'-]{{0,40}}?)"
_TO = [re.compile(p + _APP, re.I) for p in (
    rf"(?:send|share|forward|drop|show) (?P<what>{_WHICH}|it|that|this) (?:to|with) {_WHO}", rf"(?:send|show|drop) (?!me\b|it\b|that\b|the\b|this\b|my\b){_WHO} (?P<what>{_WHICH})")]
_BARE = re.compile(rf"(?:send|share) {_WHICH}{_APP}", re.I)
_SHOW = re.compile(rf"(?:show me|play|open|watch|let me see|let's see|see|bring up|pull up) {_WHICH}|where(?:'s| is| did you (?:put|save)) {_WHICH}", re.I)
_OFF = re.compile(r"(?:stop|don't|do not|quit) (?:recording|clipping|capturing)(?: (?:my|the))? (?:games?|gameplay|clips)|(?:turn|switch) off (?:game |my )?clips|(?:turn|switch) (?:game |my )?clips off|(?:game )?clips off", re.I)
_ON = re.compile(r"(?:start|keep) (?:recording|clipping|capturing)(?: (?:my|the))? (?:games?|gameplay)|(?:turn|switch) on (?:game |my )?clips|(?:turn|switch) (?:game |my )?clips on|(?:game )?clips on", re.I)
_GROUP = re.compile(r"(?:the |my )?(?:boys|group|gang|squad|guys|lads|everyone|everybody|chat|friends|team|.* (?:group|chat|server|channel))", re.I)

SWITCH = "Open the NVIDIA app, then Settings, Features, and turn on In-Game Overlay."


@dataclass
class Clip:
    path: Path
    game: str
    seconds: int
    at: float
    small: Path | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def called(self) -> str:
        return f"your {self.game} clip" if self.game else "your clip"


def _long(seconds: float) -> str:
    n = round(seconds)
    if n >= 60 and n % 60 == 0:
        return "minute" if n == 60 else f"{n // 60} minutes"
    return f"{n} second{'' if n == 1 else 's'}"


def _seconds(m: re.Match) -> int | None:
    """What "the last two minutes" comes to, or None if no length was said."""
    d = m.groupdict()
    unit = d.get("unit") or d.get("unit2") or d.get("unit3")
    if not unit:
        return None
    if "half" in unit.lower():
        return 30
    n = (d.get("n") or d.get("n2") or d.get("n3") or "").lower()
    count = int(n) if n.isdigit() else _NUMBERS.get(n, 0)
    if not count:  # "the last minute", but "the last seconds" says nothing
        return 60 if re.fullmatch(r"min(?:ute)?", unit, re.I) else None
    return max(5, min(LONGEST, count * (60 if unit.lower().startswith("min") else 1)))


class Clips:
    def __init__(self, app=None, *, seconds: int = 30, keep_ready: bool = True, send_mb: float = 15, workspace: Path = Path("."), user: str = "sir",
                 runner=None, playing=lambda: None, opener=None, did=lambda what, files: None, woken=lambda: 0.0, video=clip_video,
                 sleep=time.sleep, clock=time.time, mac: bool = IS_MAC):
        """app: an NvidiaApp. playing(): the game that is on, or None. woken(): when he last heard his name. The rest is for tests."""
        self.app, self.seconds, self.keep_ready, self.send_mb, self.user = app or NvidiaApp(), seconds, keep_ready, send_mb, user
        self.folder, self.state = workspace / "clips", workspace / ".jarvis_clips.json"
        self.runner, self.playing, self.opener, self.did, self.woken = runner, playing, opener, did, woken
        self.video, self.sleep, self.clock, self.mac = video, sleep, clock, mac
        self.last: Clip | None = None
        self._mine = False  # he turned Instant Replay on himself, so he turns it off again
        self._now = threading.Lock()
        try:
            self.off = bool(json.loads(self.state.read_text(encoding="utf-8")).get("off"))
        except (OSError, ValueError, AttributeError):
            self.off = False

    @property
    def here(self) -> bool:
        """Whether this computer can do it, for the guide."""
        return not self.mac

    # ---------- keeping the game ready to clip ----------
    def game(self, name: str | None):
        """A game started (its name) or ended (None). NVIDIA's app can take a moment, so it isn't waited for."""
        if not self.mac:
            threading.Thread(target=self._game, args=(name,), name="clips", daemon=True).start()

    def _game(self, name: str | None):
        with self._now:
            try:
                if not name:
                    self._let_go()
                elif self.keep_ready and not self.off and self.playing():
                    self._ready()
            except NvidiaError as e:
                print(f"[clips] {'not ready to clip' if name else 'not let go'}: {e.code}")

    def _ready(self) -> bool:
        """Have Instant Replay on. True if it was already."""
        if self.app.replaying():
            return True
        self.app.replay(True)
        self._mine = True
        return False

    def _let_go(self):
        if self._mine:
            self.app.replay(False)
            self._mine = False  # not before: one that didn't answer is asked again, at the end of the next game or as he closes

    def close(self):
        """Jarvis is shutting down: nothing he started goes on recording."""
        try:
            self._let_go()
        except NvidiaError:
            pass

    # ---------- by voice ----------
    def handle(self, text: str, fresh: bool = False) -> str | None:
        """The reply to something about clips, or None if it isn't. fresh: the clip is what was just talked about, so
        "send it to Omar" means that."""
        said = tidy(text.replace("’", "'"))
        m = _CLIP.fullmatch(said)
        if m or (self.playing() and _MISHEARD.fullmatch(said)):
            reply = self._try(lambda: self._clip(_seconds(m) if m else None, len(said.split())))
            to = m and m["send"]
            return f"{reply} {self.handle(to, True) or ''}".strip() if to and self._just_made() else reply
        if _OFF.fullmatch(said):
            return self._try(lambda: self._switch(True))
        if _ON.fullmatch(said):
            return self._try(lambda: self._switch(False))
        if _SHOW.fullmatch(said):
            return self._try(lambda: self._show(said))
        for m in filter(None, (rx.fullmatch(said) for rx in _TO)):
            if re.match(r"(?:it|that|this)$", m["what"], re.I) and not (fresh and self.last and self.clock() - self.last.at < LATELY):
                return None
            return self._try(lambda: self._send(m["who"].strip(), app_named(m["app"] or "")))
        if _BARE.fullmatch(said):
            return f"Who to, {self.user}? Say it like: send that clip to Omar on Discord." if self.last else self._none()
        return None

    def _try(self, run) -> str:
        try:
            return run()
        except NvidiaError as e:
            return self._why(e)
        except ActionError as e:
            return str(e)

    def _just_made(self) -> bool:
        return bool(self.last and self.clock() - self.last.at < 30)

    def _none(self) -> str:
        return f"I haven't made a clip since I started, {self.user}. Say \"clip that\" during a game."

    def _why(self, e: NvidiaError) -> str:
        print(f"[clips] {e.code}: {e}")
        if e.code == "overlay_not_available":
            return f"I can't clip yet, because NVIDIA's In-Game Overlay is off. {SWITCH}"
        if e.code in ("missing", "closed"):
            return "I can't reach the NVIDIA app, which does the recording. " + (
                "Install it, or update it if you have it already." if e.code == "missing" else "Open it, and check in its settings that AI agents are allowed to use it.")
        if e.code == "nothing":
            return f"The NVIDIA app has nothing to save, {self.user}. It only records inside games it knows."
        return "The NVIDIA app refused. I don't know why. I'll wait. Check the overlay in the app."

    def _switch(self, off: bool) -> str:
        self.off = off
        try:
            self.state.parent.mkdir(parents=True, exist_ok=True)
            self.state.write_text(json.dumps({"off": off}), encoding="utf-8")
        except OSError as e:
            print(f"[clips] not kept: {e}")
        if off:
            with self._now:
                self._let_go()
            return f"I'll stop keeping your games ready to clip, {self.user}. Say \"clips on\" to have it back."
        if self.playing():
            with self._now:
                self._ready()
        return "Clips are on. While you play, say \"clip that\"."

    # ---------- making one ----------
    def _clip(self, seconds: int | None, words: int) -> str:
        if self.mac:
            return "I can only clip games on your Windows PC, where the NVIDIA app records them."
        asked, now = seconds or self.seconds, self.clock()
        woken = self.woken()
        talk = now - woken + 1.0 if 0 <= now - woken < 20 else 1.0 + 0.4 * words  # his friends don't need to hear "Hey Jarvis"
        game = self.playing() or ""
        with self._now:
            if not self.app.replaying():
                if not game:
                    return f"I don't see a game to clip, {self.user}."
                self._ready()
                return "I wasn't recording yet, so I missed that one. I am now: say \"clip that\" after the next."
            home = self.app.folder()
            had = set(self._videos(home))
            self.app.save_replay()
            raw = self._written(home, had)
        made = datetime.now()
        name = re.sub(r'[<>:"/\\|?*]+', "", game).strip(" .") or "Clip"
        out = raw.with_name(f"{name} {made:%Y-%m-%d %H.%M.%S}.mp4")
        try:
            with file_io.staged(out) as part:
                got = self.video.cut(raw, part, asked, talk)
        except Exception as e:
            self.last = Clip(raw, game, 0, self.clock())
            self.did(f"saved a clip{f' of {game}' if game else ''}", [raw])
            return file_io.message(e, "I saved it, but I couldn't trim it, so it's longer than you asked for.")
        try:
            raw.unlink()  # the whole of what NVIDIA held, which only this asked for
        except OSError as e:
            self.last = Clip(out, game, round(got), self.clock())
            self.did(f"saved a clip{f' of {game}' if game else ''}", [out])
            if file_io.reason(e) == "locked":
                return "The original is longer than you asked and still locked, so use the trimmed copy."
            return file_io.message(e, "I kept the original too, so use the trimmed copy.")
        self.last = Clip(out, game, round(got), self.clock())
        self.did(f"saved a clip{f' of {game}' if game else ''}", [out])
        short = got < asked - 3
        return f"Clipped, but only the last {_long(got)}, as that's all there was." if short else f"Clipped the last {_long(asked)}."

    @staticmethod
    def _videos(home: Path) -> list[Path]:
        return [*home.glob("*.mp4"), *home.glob("*/*.mp4")]

    def _written(self, home: Path, had: set[Path]) -> Path:
        """The recording NVIDIA's app has just saved, once it is all there."""
        size = -1
        for _ in range(int(SAVE_WAIT / 0.25)):
            self.sleep(0.25)
            new = [p for p in self._videos(home) if p not in had]
            new = [p for p in new if "dvr" in p.name.lower()] or new
            if not new:
                continue
            newest = max(new, key=lambda p: p.stat().st_mtime)
            now = newest.stat().st_size
            if now and now == size:
                try:
                    if self.video.length(newest) > 0:  # it can only be read once it is finished
                        return newest
                except Exception:
                    pass
            size = now
        raise ActionError("I asked the NVIDIA app to save it, but no clip turned up. Is it a game it can record?")

    # ---------- afterwards ----------
    def _there(self) -> Clip:
        if not self.last:
            raise ActionError(self._none())
        if not self.last.path.is_file():
            raise ActionError("That clip isn't there any more.")
        return self.last

    def _show(self, said: str) -> str:
        clip = self._there()
        if said.lower().startswith("where"):
            return f"It's in your {clip.path.parent.name} folder, called {clip.path.stem}."
        self.opener(str(clip.path))
        return f"Here's {clip.called}."

    def small(self, clip: Clip) -> Path:
        """The copy that is small enough to send, made the first time it is needed."""
        with clip.lock:
            if not (clip.small and clip.small.is_file()):
                to = self.folder / f"{clip.path.stem}.mp4"
                for old in self.folder.glob("*.mp4"):  # only ever the last one
                    try:
                        old.unlink()
                    except OSError:
                        pass  # still being sent
                try:
                    self.video.shrink_quietly(clip.path, to, self.send_mb)
                except (ValueError, OSError) as e:
                    print(f"[clips] no small copy: {e}")
                    raise ActionError(f"I couldn't make {clip.called} small enough to send. The clip itself is fine, in your {clip.path.parent.name} folder.") from e
                clip.small = to
            return clip.small

    def _send(self, who: str, app: str) -> str:
        clip, through = self._there(), getattr(self.runner, "messages", None)
        if not through:
            raise ActionError("Messages are switched off in my settings, so I can't send it.")
        if _GROUP.fullmatch(who):
            raise ActionError("I can only send it to one person at a time, not to a group. Who should get it?")
        threading.Thread(target=self._ahead, args=(clip,), daemon=True).start()  # made while he decides
        return send_clip(self.runner, clip, who, app, lambda: self.small(clip), self.playing)

    def _ahead(self, clip: Clip):
        try:
            self.small(clip)
        except ActionError:
            pass  # said when it is needed


def send_clip(runner, clip: Clip, who: str, app: str, small, playing, *, confirm_discord=False):
    """Both kinds of video use the same contacts, confirmation and attachment handling."""
    through = runner.messages
    sender = _Sender(through, clip, small)
    app = app or sender._usual(through.contacts.find(who))
    def go():
        if app == "discord" and confirm_discord:
            small()  # check the recording is still his and unchanged before even opening the chat
        return sender.act(Action("message", app, text=clip.called, to=who))[1]

    in_game = app == "discord" and playing()
    if app == "discord" and (in_game or confirm_discord):
        what = f"Putting {clip.called} in a Discord chat with {who}."
        ask = f"Shall I put {clip.called} in your Discord chat with {who}? You'll press Enter to send it."
        if in_game:
            ask = "Discord has to come to the front for that, so you'd leave your game. " + (ask if confirm_discord else "Shall I?")
        question = runner._ask(ask, go, about=what)
        if hasattr(clip, "protect"):
            clip.protect(runner)
        return question
    return go()


class _Sender(Messages):
    """The usual way to message someone, for a clip in place of words."""
    can_wait = False

    def __init__(self, through: Messages, clip: Clip, small):
        super().__init__(through.runner, through.contacts, through.whatsapp and _WhatsApp(through.whatsapp, small),
                         through.discord and _Discord(through.discord, small), through.default)
        self.through, self.clip = through, clip

    def _ask(self, *args, **kwargs):
        reply = super()._ask(*args, **kwargs)
        if self.runner.pending.leaving and hasattr(self.clip, "protect"):
            self.clip.protect(self.runner)
        return reply

    def quoted(self, text: str) -> str:
        return f"{text}."

    def _did(self, who: str, app: str, gone: bool):
        if app == "whatsapp":
            self.through.sent_to, self.through.sent_at = who, time.time()  # for "did it arrive?"
        self.runner.deeds.did(f"sent {who} {self.clip.called} on {APPS[app]}", why=f"it's {APPS[app]}'s to take back: you can delete it there for everyone")


class _WhatsApp:
    def __init__(self, whatsapp, small):
        self._whatsapp, self._small = whatsapp, small

    def __getattr__(self, name):
        return getattr(self._whatsapp, name)

    def send(self, phone: str, text: str) -> str:
        return self._whatsapp.send_file(phone, self._small())

    def send_to(self, name: str, text: str, still=None, *, direct="") -> str:
        if direct:
            return self._whatsapp.send_file_to(name, self._small(), still=still, direct=direct)
        if still:
            return self._whatsapp.send_file_to(name, self._small(), still=still)
        return self._whatsapp.send_file_to(name, self._small())


class _Discord:
    def __init__(self, discord, small):
        self._discord, self._small = discord, small

    def __getattr__(self, name):
        return getattr(self._discord, name)

    def fill(self, text: str, replacing: str = ""):
        self._discord.attach(self._small())

    def waiting(self, shown: str, text: str) -> bool | None:
        return self._discord.attached(shown, self._small())


def make_clips(cfg, brain) -> Clips | None:
    """From `clips:` in config.yaml. None when it is switched off."""
    o = cfg.raw.get("clips") or {}
    if not o.get("enabled", True):
        return None
    pc = getattr(brain.actions, "pc", None)
    return Clips(seconds=int(o.get("seconds", 30)), keep_ready=bool(o.get("keep_ready", True)), send_mb=float(o.get("send_mb", 15)),
                 workspace=Path(cfg.path(cfg.codex.get("workspace", "./workspace"))), user=cfg.raw.get("user_name", "sir"), runner=brain.actions,
                 playing=lambda: brain.gaming.playing if brain.gaming else None, opener=getattr(pc, "_start", None), did=brain.deeds.finished,
                 woken=lambda: brain.woken_at)
