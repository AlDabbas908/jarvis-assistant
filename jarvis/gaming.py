"""Game mode: while a game fills the screen, Jarvis keeps out of its way.

- Answers are cut down to a sentence or so.
- Speech recognition moves off the graphics card and onto the processor, and back again afterwards.
- News that can wait (a Claude project answering, an offer to improve himself) is kept until the game
  ends, then said in one go. Timers, alarms and reminders are still said at the time.

It starts and ends by itself. "Game mode on" and "game mode off" override it, "what did I miss?" reads
out what is waiting, and "what song is this?" is answered here too (see nowplaying.py).
"""
from __future__ import annotations

import re
import threading
import time

from . import games, nowplaying
from .personality import normalize

LOOK_EVERY = 3.0   # seconds between looks at the window in front
STAYS_OFF = 12 * 3600  # seconds that it stays off for a game they turned it off in, however often they leave it and come back
AWAY = 180.0       # a game left in the background this long is taken to be over

_NAME = r"(?:the |your )?(?:game|gaming) ?mode"
_ON = re.compile(rf"(?:(?:turn|switch|put) on|start|enter|enable|activate|go into) {_NAME}|(?:turn|switch|put) {_NAME} (?:back )?on|(?:turn|switch) back on {_NAME}|{_NAME} back on|"
                 rf"{_NAME}(?: on)?|(?:i'm|i am) (?:about to (?:start )?(?:game|gaming)|gaming(?: now)?)")
_OFF = re.compile(rf"(?:(?:turn|switch) off|stop|exit|leave|end|disable|deactivate|get out of|come out of) {_NAME}|"
                  rf"(?:turn|switch) {_NAME} off|{_NAME} off|(?:i'm|i am) (?:done|finished) gaming(?: now)?")
# Said as something that happened. With it on, they had turned it off and are complaining; without, they want it.
_CAME_BACK = re.compile(rf"(?:{_NAME}|it)(?: (?:has|is|was|just|got|went|came|keeps?))* (?:turn(?:ed|ing|s)?|switch(?:ed|ing|es)?|com(?:es?|ing))?(?: itself)? ?(?:back )?on(?: again)?(?: by itself)?")
_IS_ON = re.compile(rf"(?:am i|are you|are we) in {_NAME}|is {_NAME} on|what game am i (?:playing|in)(?: right)?(?: now)?")
_MISSED = re.compile(r"(?:so )?what (?:did|have) i miss(?:ed)?(?: while i was (?:playing|gaming|in game))?|did i miss anything|"
                     r"(?:is there )?any(?:thing)? news for me|what's waiting for me")
_POLITE = re.compile(r"^(?:(?:please|and|ok|okay|can you|could you|will you|would you) )+|(?: (?:please|sir|thanks|jarvis|for me))+$")

_current: "GameMode | None" = None


def holding() -> bool:
    """True while speech that isn't urgent should wait, because a game is on. Never raises."""
    return _current is not None and _current.holding


def asks_for_news(text: str) -> bool:
    return bool(_MISSED.fullmatch(_POLITE.sub("", _POLITE.sub("", normalize(text)))))


class GameMode:
    def __init__(self, user: str = "sir", *, short_replies: bool = True, hold_news: bool = True, extra=None, never=None,
                 look=None, alive=None, song=None, clock=time.monotonic):
        """extra and never: programs that are, or aren't, games. look, alive, song and clock are for tests."""
        self.user, self.short_replies, self.hold_news = user, short_replies, hold_news
        self._look = look or (lambda: games.front(extra, never))
        self._alive = alive or _alive
        self._song = song or nowplaying.now_playing
        self._clock = clock
        self.playing: str | None = None  # the game's name while game mode is on ("your game" if it isn't known)
        self.on_change: list = []        # called with `playing` whenever it changes; use watch() to add one
        self.say = None                  # says a line out loud unprompted; set by main
        self.may_say = lambda: True      # ending a game can coincide with locking or leaving the PC
        self.captions = None             # his answers over the game (hud/captions.py); set by main
        self._forced: bool | None = None  # the user said on or off
        self._game: tuple[str, int] | None = None  # the game noticed, and its process
        self._not: dict[str, float] = {}  # games they turned it off in, and until when that holds
        self._seen = 0.0                 # when it last filled the screen
        self._sightings = 0
        self._news: list[str] = []
        self._lock = threading.Lock()
        self._wake = threading.Event()

    # ---------- noticing ----------
    def watch(self, fn):
        """Call fn(name or None) on every change, and now if a game is already on."""
        self.on_change.append(fn)
        if self.playing:
            fn(self.playing)

    def run(self):
        """Keep looking, for ever (on its own thread). Everything that follows from a change happens here."""
        while True:
            try:
                self.check()
            except Exception as e:
                print(f"[game mode] {e.__class__.__name__}: {e}")
            self._wake.wait(LOOK_EVERY)
            self._wake.clear()

    def check(self):
        found, now = self._look(), self._clock()
        if found:
            self._sightings = self._sightings + 1 if self._game == found or not self._game else 1
            self._game, self._seen = found, now
        elif self._game and (not self._alive(self._game[1]) or now - self._seen > AWAY):
            self._game, self._sightings = None, 0
            self._forced = None  # on or off was for this game; the next one is noticed as usual
        noticed = self._game[0] if self._game and self._sightings >= 2 else None  # twice, so not a passing splash screen
        if self._game and self._forced is False:
            self._not[self._game[0]] = now + STAYS_OFF
        elif noticed and self._forced is None and self._not.get(noticed, now) > now:
            noticed = None
        if self._forced is not None:
            noticed = (self._game[0] if self._game else "your game") if self._forced else None
        self._set(noticed)

    def _set(self, playing: str | None):
        if playing == self.playing:
            self._tell_news()  # a game that ended during a call or at night gets another chance every look
            return
        self.playing = playing
        print(f"(game mode on: {playing})" if playing else "(game mode off)")
        for fn in list(self.on_change):
            try:
                fn(playing)
            except Exception as e:
                print(f"[game mode] {e.__class__.__name__}: {e}")
        self._tell_news()

    def _tell_news(self):
        if self.playing or not self._news or not self.say or not self.may_say():
            return
        with self._lock:
            if self.playing or not self._news:
                return  # they may just have asked for it
            kept, self._news = self._news, []
        try:
            self.say(self._words(kept))
        except Exception:
            with self._lock:
                self._news[:0] = kept
            raise

    def off_limits(self) -> str | None:
        """The game on the screen, if an anti-cheat watches over it: some report any window on top of the game, and a ban can't be
        undone. So he draws nothing there, unless the user said "show them anyway" (hud/captions.py)."""
        game = self.in_front or ("your game" if self.playing == "your game" else None)
        if not game or (self.captions and game in self.captions.anyway):
            return None
        return game if games.guarded(game) else None

    @property
    def in_front(self) -> str | None:
        """The game on the screen at this moment. One left in the background isn't being played."""
        return self._game[0] if self._game and self._sightings >= 2 and self._clock() - self._seen < 3 * LOOK_EVERY else None

    # ---------- what changes ----------
    @property
    def holding(self) -> bool:
        return bool(self.playing and self.hold_news)

    def hold(self, text: str) -> bool:
        """Keep some news until the game ends. False if there is no need to: say it now."""
        with self._lock:
            if not self.holding:
                return False
            self._news.append(text)
            return True

    def news(self) -> str | None:
        """What was kept, as one thing to say, and forget it."""
        with self._lock:
            kept, self._news = self._news, []
        return self._words(kept) if kept else None

    def _words(self, kept: list[str]) -> str:
        return f"While you were playing, {self.user}: {' '.join(kept)}"

    def rule(self) -> str:
        """For the prompt: how to answer someone in the middle of a game."""
        if not (self.playing and self.short_replies):
            return ""
        game = "" if self.playing == "your game" else f" The game is {self.playing}, so \"this game\" means that."
        return ("Right now the user is in the middle of a full-screen game." + game + " Answer in one short sentence, two at "
                "the very most: just the answer, with no suggestion, no remark and nothing on the display, unless they ask "
                "for more detail or for something to be written.")

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """The reply to something about game mode or the music, or None if it is neither."""
        if nowplaying.asked(text):
            return nowplaying.say(self._song(), self.user)
        if self.captions and (said := self.captions.handle(text)):
            return said
        t = normalize(text)
        t = _POLITE.sub("", _POLITE.sub("", t))
        if _ON.fullmatch(t):
            self._force(True)
            return f"Game mode on. I'll keep it brief, {self.user}."
        if _OFF.fullmatch(t):
            self._force(False)
            return f"Game mode off, {self.user}."
        if _CAME_BACK.fullmatch(t) and re.search(_NAME, t):
            on = not self.playing
            self._force(on)
            return f"Game mode on. I'll keep it brief, {self.user}." if on else f"I've turned it off, {self.user}, and it stays off for this game."
        if _IS_ON.fullmatch(t):
            if not self.playing:
                return f"No game that I can see, {self.user}." if "what game" in t else f"Game mode is off, {self.user}."
            named = self.playing != "your game"
            if "what game" in t:
                return f"{self.playing}, {self.user}." if named else f"I can't tell which one, {self.user}."
            return f"Game mode is on{f', for {self.playing}' if named else ''}."
        if _MISSED.fullmatch(t):
            return self.news() or (f"Nothing, {self.user}." if self.playing else None)
        return None

    def _force(self, on: bool):
        self._forced = on
        if on:
            self._not.clear()
        self._wake.set()  # the watching thread makes the change, so it is never made twice at once


def _alive(pid: int) -> bool:
    try:
        import psutil

        return psutil.pid_exists(pid)
    except Exception:
        return True


def make_gaming(cfg) -> GameMode | None:
    """From the `game_mode:` section of the config. On when there is no such section."""
    global _current
    c = cfg.raw.get("game_mode") or {}
    games.also = tuple(str(g) for g in c.get("games") or ())  # study sessions look for games too, with or without game mode
    games.not_games = tuple(str(g) for g in c.get("not_games") or ())
    if not c.get("enabled", True):
        _current = None
        return None
    _current = GameMode(cfg.raw.get("user_name", "sir"), short_replies=bool(c.get("short_replies", True)),
                        hold_news=bool(c.get("hold_news", True)))
    return _current
