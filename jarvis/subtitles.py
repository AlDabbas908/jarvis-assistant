"""Live subtitles: whatever this PC plays, a film, a stream or a game, in English at the bottom of the screen while it is being said.

"Put subtitles on this", "it's in Korean", "make the subtitles bigger", "subtitles off". Windows only: a Mac doesn't hand over what it plays.

The listening and the translating happen in a program of their own (subtitle_ears.py), and the drawing in another (hud/captions.py). Both
run only while the subtitles are on, and they are off each time Jarvis starts. Nothing leaves this PC, and the words are kept nowhere:
not in the conversation, not in the log, not here for longer than they are on the screen.

What is said in English is only written out for someone who seems to want it: until another language has been heard, or if they ask for it.
So a friend on a call isn't subtitled over a Japanese stream.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import games
from .mac import IS_MAC
from .personality import normalize

ASKED = 120.0        # seconds in which "show them anyway" is about these
FRESH = 5.0          # and for which the line before stays above the new one
SIZES = (0.8, 1.0, 1.25, 1.55, 1.9)
CERTAIN, VOICE = 0.7, 1.5   # how sure of a language, and after how many seconds of voice, it counts as heard
ODD = {"cy", "la", "nn", "haw", "jw", "sn", "br", "mi", "sa", "yo", "ln", "fo", "oc"}  # what Whisper takes mumbled English for
LANGUAGES = {
    "afrikaans": "af", "albanian": "sq", "amharic": "am", "arabic": "ar", "armenian": "hy", "azerbaijani": "az", "bengali": "bn", "bosnian": "bs",
    "bulgarian": "bg", "cantonese": "yue", "catalan": "ca", "chinese": "zh", "mandarin": "zh", "croatian": "hr", "czech": "cs", "danish": "da",
    "dutch": "nl", "flemish": "nl", "english": "en", "estonian": "et", "farsi": "fa", "persian": "fa", "filipino": "tl", "tagalog": "tl", "finnish": "fi",
    "french": "fr", "georgian": "ka", "german": "de", "greek": "el", "gujarati": "gu", "hebrew": "he", "hindi": "hi", "hungarian": "hu", "icelandic": "is",
    "indonesian": "id", "italian": "it", "japanese": "ja", "kannada": "kn", "kazakh": "kk", "korean": "ko", "latvian": "lv", "lithuanian": "lt",
    "macedonian": "mk", "malay": "ms", "malayalam": "ml", "marathi": "mr", "mongolian": "mn", "nepali": "ne", "norwegian": "no", "polish": "pl",
    "portuguese": "pt", "brazilian portuguese": "pt", "punjabi": "pa", "romanian": "ro", "russian": "ru", "serbian": "sr", "slovak": "sk", "slovenian": "sl",
    "somali": "so", "spanish": "es", "swahili": "sw", "swedish": "sv", "tamil": "ta", "telugu": "te", "thai": "th", "turkish": "tr", "ukrainian": "uk",
    "urdu": "ur", "uzbek": "uz", "vietnamese": "vi", "welsh": "cy"}
NAMES = {code: name.title() for name, code in reversed(LANGUAGES.items())}

# ---------- what is said to him ----------
_LANG = "|".join(sorted(LANGUAGES, key=len, reverse=True))
_KIND = (r"(?:videos?|films?|movies?|streams?|shows?|series|episodes?|games?|anime|clips?|cutscenes?|match|broadcast|livestreams?|dramas?|documentary|documentaries|lectures?|news|"
         r"podcasts?|songs?|call|meeting|trailer|tv|youtube|twitch|netflix|screen|pc|computer)")
_FILM = r"(?:videos?|films?|movies?|streams?|livestreams?|shows?|series|episodes?|anime|clips?|cutscenes?|broadcast|dramas?|documentary)"
_THIS = (rf"(?:(?:this|that|the|my|these|any|every)(?: (?:whole|other|{_LANG}))? {_KIND}|{_KIND}|this|that|it|everything|anything|whatever(?: is|'s)? (?:playing|on)(?: (?:my|the) (?:screen|pc|computer))?|"
         r"what(?:'s| is| i'm| i am) (?:playing|watching|on)(?: (?:my|the) (?:screen|pc|computer))?|what i(?:'m| am) (?:watching|playing|listening to))")
_TOO = r"(?: (?:too|as well|also))"
_FROM = rf"(?:(?:from|for the) (?:{_LANG})(?: (?:in)?to english)?|(?:in|into|to) (?:{_LANG})|(?:which is |it's |its |it is |that's |they(?:'re| are) (?:speaking |talking )?)(?:in )?(?:{_LANG}))"
_TAIL = rf"(?:(?: (?:for|on|to|over|onto|in|of))? {_THIS}| {_FROM}| (?:now|live|please|again|on|as it plays|as i watch|on (?:my|the) screen|at the bottom))*"
_ADJ = rf"(?:(?:the|some|your|my|live|english|real ?time|automatic|translated|a few|{_LANG}) )*"
_IT = r"(?:the |your |my |these |those |live |english )*subtitles?"
_THINGS = rf"(?:{_ADJ}subtitles|{_ADJ}live captions)"
_START = r"(?:turn on|switch on|start|put on|put|show(?: me)?|give me|get me|get|add|enable|use|bring up|bring back|i want|i need|i'd like|can i (?:have|get)|may i have)"
_ON = re.compile(rf"{_START} {_THINGS}{_TAIL}|(?:turn|switch|put) {_THINGS} (?:back )?on{_TAIL}|{_THINGS}(?: on)?{_TAIL}|"
                 rf"{_START} {_ADJ}captions (?:for|on|over|to) (?:this|the|that) {_FILM}{_TAIL}|translate (?:this|that|the) (?:(?:whole|{_LANG}) )?{_FILM}(?: (?:in)?to english)?|"
                 rf"(?:live )?(?:subtitle|caption) {_THIS}{_TAIL}|start (?:live )?(?:subtitling|captioning)(?: {_THIS})?{_TAIL}|"
                 rf"translate (?:(?:this|that|the|my) (?:{_KIND}|(?:{_LANG}) {_KIND})|whatever(?:'s| is) playing|what(?:'s| is| i'm| i am) (?:playing|watching))(?: (?:in)?to english)?(?: (?:for me|live|as it plays|as i watch|while i watch))+|"
                 rf"translate what (?:they|he|she|people|everyone)(?:'re| are|'s| is)? (?:say|says|saying|talking about) (?:in|on) (?:this|that|the|my) {_KIND}(?: (?:in)?to english)?")
_MEDIA = re.compile(rf"\b{_KIND}\b|\bplaying\b|\bwatching\b|\blive\b|\benglish\b")  # it says more than "turn on subtitles", which on a Mac is a player's own
_MINE = re.compile(rf"(?:add|put) {_THINGS} (?:to|on|in|into) my {_FILM}{_TAIL}")  # a file of theirs, to be edited
_INTO = re.compile(rf"\b(?!english)(?:{_LANG}) (?:live )?(?:subtitles|captions)\b|\b(?:subtitles|captions)(?: (?!it's|its|it|that's|they|which|from)\S+)* (?:in|into|to) (?!english)(?:{_LANG})\b")
_OFF = re.compile(rf"(?:turn|switch) off {_IT}{_TAIL}|(?:turn|switch) {_IT} off{_TAIL}|{_IT} off|(?:stop|end|hide|remove|close|get rid of|lose|kill|cancel|disable|take off|no more)(?: (?:showing|putting)(?: me)?)? {_IT}{_TAIL}|"
                  rf"stop (?:subtitling|captioning)(?: {_THIS})?|(?:no|i don't (?:need|want)) {_IT}(?: any ?more| now)?|take {_IT} (?:off|away|down)")
_LANGUAGE = re.compile(rf"(?:no )?(?:it's|it is|this is|that's|that is|they(?:'re| are)(?: speaking| talking)?|he(?:'s| is) speaking|she(?:'s| is) speaking|(?:this|that|the) {_KIND} is|(?:the )?language is|{_IT} (?:are )?from)(?: actually)?(?: in)? (?P<lang>{_LANG})(?: not (?:{_LANG}))?")
_ANY = re.compile(r"(?:work out|find out|detect|guess|figure out) (?:the|what|which) language(?: (?:it is|it's in|they're speaking))?(?: (?:yourself|again|by yourself))?|(?:any|every|all) languages?")
_ENGLISH = re.compile(rf"(?:(?:subtitle|caption|show|include|write|do|put)(?: me)? )?(?:{_IT} for )?(?:the )?english(?: (?:ones|parts?|bits?|lines?|speech|subtitles))?{_TOO}|{_IT} for (?:the )?english(?: (?:ones|parts?|bits?|lines?))?{_TOO}")
_NO_ENGLISH = re.compile(r"(?:don't|do not|stop) (?:subtitl(?:e|ing)|caption(?:ing)?|show(?:ing)?|writ(?:e|ing)(?: out)?)(?: me)? (?:the )?english(?: (?:ones|parts?|bits?|lines?|speech))?(?: (?:any ?more|too))?|"
                         rf"(?:leave|cut) (?:out )?(?:the )?english(?: (?:ones|parts?|bits?|lines?))?(?: out)?|(?:only )?(?:subtitle|show)(?: me)? only (?:the )?(?:foreign|other)(?: languages?| parts?| bits?| lines?)?|no english {_IT}")
_WHERE = re.compile(rf"(?:move|put|show|have) {_IT} (?:up |down |back )?(?:to|at|on|in|over to|onto) (?:the |my )?(?P<where>top|bottom|other (?:screen|monitor|display)|second (?:screen|monitor|display)|next (?:screen|monitor|display)|this (?:screen|monitor|display)|(?:screen|monitor|display) i'm (?:on|using))(?: of (?:the|my) (?:screen|monitor|video|film|movie))?")
_WHERE_THIS = re.compile(rf"(?:move|put|show|have) {_IT} (?:on|to|over|over to) (?:this (?:screen|monitor|display)|here)")
_SIZE = re.compile(rf"(?:make {_IT}|{_IT}|i want {_IT}) (?:a (?:bit|little) |much |even )?(?P<how>bigger|larger|smaller|normal|normal size|the normal size)(?: again)?|(?P<by>bigger|larger|smaller) {_IT}")
_ANYWAY = re.compile(rf"(?:show|put|do) (?:them|it|{_IT})(?: (?:on|over|in) (?:my|the|this) game)? anyway")
_STATUS = re.compile(rf"are (?:the |your )?subtitles (?:still )?on|(?:why|how come) (?:can't i see|don't i see|aren't there|are there no|do i see no|is there no)(?: any)? {_IT}|where are {_IT}|{_IT} (?:aren't|are not) (?:working|showing)|there are no subtitles")
_LEAD = re.compile(r"^(?:(?:hey|ok|okay|so|and|please|can you|could you|will you|would you|jarvis|now|just|let's|sorry|actually) )+|(?: (?:please|jarvis|sir|thanks|thank you|for me|would you|will you|could you))+$")


def bare(text: str) -> str:
    t, was = normalize(text.replace("’", "'")), None
    while t != was:
        was, t = t, _LEAD.sub("", t).strip()
    return t


def _named(t: str) -> str:
    """The language it is to be translated from, if one is named: "in English" is what it becomes."""
    found = [LANGUAGES[m] for m in re.findall(rf"\b({_LANG})\b", t)]
    return next((c for c in found if c != "en"), "")


def time_to_read(text: str) -> float:
    return min(8.0, 2.2 + len(text.split()) / 3)


class Subtitles:
    def __init__(self, *, user: str = "sir", model: str = "auto", place: str = "bottom", file: Path | None = None, mac: bool = IS_MAC, gaming=None,
                 ears=None, screen=None, clock=time.monotonic, screens=None, front=None):
        """gaming() gives the GameMode, if there is one: it is made after this. For the anti-cheat rule and to go easy on the graphics card. file: where size, place and English are kept.
        ears() starts the program that listens; screen() makes what draws (hud.overlay.Overlay). screens(): how many there are.
        front(): the game that fills the screen, as (name, process)."""
        self.user, self.model, self.mac, self._gaming, self.clock, self.file = user, model, mac, gaming or (lambda: None), clock, file
        self.place, self.size, self.english = place if place in ("top", "bottom") else "bottom", 1.0, None  # english: True, False, or None: until another is heard
        self._ears, self._screen, self._screens = ears or self._start_ears, screen or _overlay, screens or _screens
        self._front, self._seen, self._anyway = front or games.front, (-99.0, None), set()  # _anyway: where the user wants them all the same
        self.talking = lambda: False        # he is, so that isn't listened to
        self.covered = lambda: False        # the lock screen is up
        self.tell = lambda text: None       # says something by himself
        self.changed = lambda **what: None  # for his screen
        self.on = False
        self.state_text = ""
        self.language = ""                  # what the user said it is in, or "" to go by the sound
        self.ready = False
        self._proc = None
        self._box = None
        self._other = False                 # a language other than English has been heard
        self._line, self._shown, self._before, self._ended = 0, "", "", -99.0
        self._warned, self._told = -ASKED, {}
        self._again_once = False            # the program that listens stopped, and was started once more
        self._waited = False                # a download was needed, so the user hears when it is done
        self._lock = threading.RLock()
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.place = kept["place"] if kept.get("place") in ("top", "bottom") else self.place
            self.size = kept["size"] if kept.get("size") in SIZES else 1.0
            self.english = kept.get("english") if isinstance(kept.get("english"), bool) else None
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    @property
    def here(self) -> bool:
        """Whether this computer can do it, for the guide."""
        return not self.mac

    # ---------- by voice ----------
    def handle(self, text: str, away: bool = False) -> str | None:
        """What to say if this is about the subtitles, or None. away: asked from the phone or the other computer."""
        t = bare(text)
        want = self._wanted(t)
        if not want:
            return None
        if self.mac:
            return None if want == "on" and not _MEDIA.search(t) or want not in ("on", "into") else f"I can't do that on a Mac, {self.user}: it doesn't let me hear what it plays. On your Windows PC I can."
        if want == "off":
            return self.stop()
        if want == "status":
            return self._status()
        if away:
            return f"The subtitles go on the PC's own screen, {self.user}, so ask me there."
        if want == "into":
            return f"I can only write them in English, {self.user}, whatever the language they come from."
        if want == "anyway":
            game, self._warned = self._game(), -ASKED
            self._anyway.add(game)
            if game and self.gaming and self.gaming.captions:
                self.gaming.captions.allow(game)
            return self.start() if not self.on else f"As you wish, {self.user}."
        if want in ("english", "no english"):
            self.english = want == "english"
            self._keep()
            if self.on and self.english:
                self._speaks("")  # "it's English", after it was taken for something else
            said = f"I'll write out the English too, {self.user}." if self.english else f"I'll leave the English out, {self.user}."
            return said if self.on or not self.english else f"{said} {self.start()}"
        if want in ("bigger", "smaller", "normal"):
            at = SIZES.index(self.size)
            new = 1.0 if want == "normal" else SIZES[min(len(SIZES) - 1, max(0, at + (1 if want == "bigger" else -1)))]
            if new == self.size:
                return f"That's as {'big' if want == 'bigger' else 'small'} as they go, {self.user}." if want != "normal" else f"They are, {self.user}."
            self.size = new
            self._keep()
            self._again()
            return f"{want.capitalize() if want != 'normal' else 'Back to the normal size'}, {self.user}."
        if want in ("top", "bottom"):
            self.place = want
            self._keep()
            self._again()
            return f"They're at the {want} now, {self.user}."
        if want in ("other", "here"):
            if want == "other" and self._screens() < 2:
                return f"I only see one screen, {self.user}."
            if not self.on:
                return f"The subtitles are off, {self.user}. Turn them on and I'll put them there."
            self._send({"move": want})
            self._again()
            return f"They're on {'the other' if want == 'other' else 'this'} screen now, {self.user}."
        if want == "any":
            self._speaks("")
            return f"I'll go by what I hear, {self.user}."
        if want.startswith("from "):
            self._speaks(want[5:])
            return f"{NAMES[want[5:]]} it is, {self.user}."
        if self.on and _named(t) and _named(t) != self.language:
            self._speaks(_named(t))
            return f"From {NAMES[self.language]}, {self.user}."
        return self.start(_named(t))

    def _wanted(self, t: str) -> str:
        """on, into (another language than English), off, status, anyway, english, no english, bigger, smaller, normal, top, bottom, other, here, any, "from ja", or "" for something else."""
        if len(t.split()) > 20:  # none of these is that long, and the patterns take ever longer over one that goes round in circles
            return ""
        if _ANYWAY.fullmatch(t):
            return "anyway" if self.clock() - self._warned < ASKED and self._game() else ""
        if _OFF.fullmatch(t):
            return "off" if self.on or self.mac or t == "subtitles off" else ""  # with none of his up, they mean the ones of the player
        if _STATUS.fullmatch(t):
            return "status"
        if m := _SIZE.fullmatch(t):
            how = m["how"] or m["by"]
            return "bigger" if how in ("bigger", "larger") else "smaller" if how == "smaller" else "normal"
        if _WHERE_THIS.fullmatch(t):
            return "here"
        if m := _WHERE.fullmatch(t):
            return m["where"] if m["where"] in ("top", "bottom") else "here" if m["where"].startswith("this") or "i'm" in m["where"] else "other"
        if _NO_ENGLISH.fullmatch(t) and (self.on or "subtitl" in t):
            return "no english"
        if _ENGLISH.fullmatch(t) and (self.on or "subtitle" in t):
            return "english"
        if self.on and (m := _LANGUAGE.fullmatch(t)):
            return f"from {LANGUAGES[m['lang']]}" if m["lang"] != "english" else "english"
        if self.on and _ANY.fullmatch(t):
            return "any"
        if not _ON.fullmatch(t) or _MINE.fullmatch(t):
            return ""
        return "into" if _INTO.search(t) else "on"

    def _status(self) -> str:
        if not self.on:
            return f"The subtitles are off, {self.user}. Say \"put subtitles on this\"."
        if not self.ready:
            return f"They're on their way, {self.user}." if not self._waited else f"I'm still downloading what I need for them, {self.user}."
        if warning := self._warning():
            return warning
        if self._box and not self._box.available:
            return f"This computer won't let me draw over other windows, {self.user}."
        return (f"They're on, {self.user}. If you see none, I can't make out anyone speaking, or it's in English, or the game has the screen to itself: "
                "set that to borderless window.")

    # ---------- a game with an anti-cheat ----------
    @property
    def gaming(self):
        return self._gaming()

    def _in_front(self) -> str | None:
        """The game that fills the screen, looked up at most once a second. Game mode takes some seconds to be sure of one, and may be off."""
        now = self.clock()
        if now - self._seen[0] >= 1:
            self._seen = now, self._front()
        return self._seen[1] and self._seen[1][0]

    def _game(self) -> str | None:
        """The game that nothing may be drawn over, if one is on."""
        gaming, front = self.gaming, self._in_front()
        allowed = self._anyway | (gaming.captions.anyway if gaming and gaming.captions else set())
        for game in (gaming and gaming.off_limits(), front):
            if game and game not in allowed and games.guarded(game):
                return game
        return None

    def _warning(self) -> str:
        game = self._game()
        if not game:
            return ""
        self._warned = self.clock()
        named = "this game" if game == "your game" else game
        return (f"Not over {named}, {self.user}: it has an anti-cheat, and some of those report any window on top of the game. "
                "If you'll take that chance, say \"show them anyway\".")

    # ---------- on and off ----------
    def start(self, language: str = "") -> str:
        if warning := self._warning():
            return warning
        with self._lock:
            if self.on:
                return f"They're on already, {self.user}." if self.ready else f"They're on their way, {self.user}."
            self.language, self._told = language, {}
            self._other = self._waited = self.ready = self._again_once = False
            self._line, self._shown, self._before, self._ended = 0, "", "", -99.0
            if not self._listen():
                return f"I couldn't start the subtitles, {self.user}."
            self.on = True
        self._show_state("Subtitles starting")
        threading.Thread(target=self._keep_told, args=(self._proc,), name="subtitles", daemon=True).start()
        of = f" from {NAMES[language]}" if language else ""
        return f"Subtitles{of} coming up, {self.user}. Give me a few seconds."

    def stop(self) -> str:
        was = self.on
        self.close()
        return f"Subtitles off, {self.user}." if was else f"They're off, {self.user}."

    def turn_off(self):
        self.close()

    def close(self):
        with self._lock:
            self.on = self.ready = False
            proc, self._proc = self._proc, None
            box, self._box = self._box, None
            self._shown = self._before = ""
        if proc:
            _end(proc)
        if box:
            box.close()
        self._show_state("")

    def state(self) -> dict:
        return {"on": self.on, "text": self.state_text}

    def _show_state(self, text: str):
        self.state_text = text
        self.changed(**self.state())

    # ---------- the program that listens ----------
    def _start_ears(self):
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        return subprocess.Popen([sys.executable, "-m", "jarvis.subtitle_ears", self.model], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={**os.environ, "OPENBLAS_NUM_THREADS": "4"}, **flags)

    def _listen(self) -> bool:
        try:
            self._proc = proc = self._ears()
        except OSError as e:
            print(f"[subtitles] {e.__class__.__name__}: {e}")
            return False
        self._told = {}
        threading.Thread(target=self._read, args=(proc,), name="subtitles read", daemon=True).start()
        self._say_to_it(proc, language=self.language)
        return True

    def _say_to_it(self, proc, **what):
        """Tell it what has changed."""
        new = {k: v for k, v in what.items() if self._told.get(k) != v}
        if not new or proc is None:
            return
        try:
            with self._lock:
                proc.stdin.write((json.dumps(new) + "\n").encode("utf-8"))
                proc.stdin.flush()
                self._told.update(new)
        except (OSError, ValueError):
            pass  # it has gone, which _read notices

    def _keep_told(self, _):
        """Have it know when he talks, and when there is a game."""
        looked = 0.0
        while self.on:
            self._say_to_it(self._proc, talking=bool(self.talking()), gaming=bool(self.gaming and self.gaming.playing or self._in_front()))
            if time.monotonic() - looked >= 1:  # a line that is up goes when such a game comes to the front
                looked = time.monotonic()
                if self._game():
                    self._hide()
            time.sleep(0.05)

    def _read(self, proc):
        lived, failed = self.clock(), ""
        for line in proc.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if self._proc is not proc:
                break
            if "failed" in m:
                failed = m["failed"]
                print(f"[subtitles] {m.get('why')}")
            else:
                try:
                    self.take(m)
                except Exception as e:  # one line lost, not all that follow
                    print(f"[subtitles] {e.__class__.__name__}: {e}")
        with self._lock:
            if self._proc is not proc:
                return  # turned off
            if not failed and self.ready and not self._again_once and self.clock() - lived > 60 and self._listen():
                self._again_once = True
                return  # it had worked for a while: once more
        self.close()
        self.tell({"sound": f"I can't hear what this PC plays, {self.user}, so there are no subtitles. It needs Windows 10 from 2020 or later.",
                   "model": f"I couldn't get the subtitles going, {self.user}. If you're offline, I may still have to download what I need for them."}
                  .get(failed, f"The subtitles have stopped, {self.user}. Ask for them again, and I'll start them afresh."))

    def _speaks(self, language: str):
        self.language = language
        self._say_to_it(self._proc, language=language)

    def take(self, m: dict):
        """Something it told: that it is ready, or a line."""
        if "getting" in m:
            self._waited = True
            self._show_state("Downloading for subtitles")
            self.tell(f"I need to download what I translate with first, {self.user}: {m['getting']} gigabytes, just this once. The subtitles start as soon as it's here.")
        elif "ready" in m:
            again, self.ready = self.ready, True
            print(f"[subtitles] {m['ready']} on {'the graphics card' if m.get('on') == 'cuda' else 'the processor'}")
            self._show_state("Subtitles on")
            if not again:
                self._show("Subtitles on", 3)
            if self._waited:
                self._waited = False
                self.tell(f"The subtitles are ready, {self.user}.")
        elif "line" in m:
            self._take_line(m)
        elif "note" in m:
            print(f"[subtitles] {m['note']}")

    def _take_line(self, m: dict):
        text, language, now = str(m.get("text") or ""), m.get("language"), self.clock()
        done = bool(m.get("done"))
        if language != "en" and done and text and m.get("voice", 0) >= VOICE and m.get("sure", 0) >= (0.95 if language in ODD else CERTAIN):
            self._other = True
        if language == "en" and not (self.english or self.english is None and not self._other):
            if m["line"] == self._line and self._shown:  # it began like another language
                self._shown = ""
                self._hide()
            return
        if not done:
            text = re.sub(r"[\s.…]+$", "", text)  # there is more to come
        if not text:
            return  # what is up stays, for as long as it was to
        if m["line"] != self._line:
            self._before = self._shown if now - self._ended < FRESH else ""
            self._line = m["line"]
        if text != self._shown or done:
            self._shown = text
            self._show(text, time_to_read(text) if done else 6.0)
        self._ended = now

    # ---------- on the screen ----------
    def _show(self, text: str, seconds: float):
        if self._game() or self.covered():
            return self._hide()
        self._send({"subtitle": text, "before": self._before, "for": round(seconds, 1), "place": self.place, "size": self.size, "line": self._line})

    def _again(self):
        """The same, where and as large as it is now to be."""
        if self.on and self.ready:
            self._show(self._shown or "Subtitles on", 4)

    def _hide(self):
        with self._lock:
            if self._box:
                self._box.hide()

    def _send(self, message: dict):
        with self._lock:
            if not self.on:
                return
            if self._box is None:
                self._box = self._screen()
            self._box._send(message)  # in the lock, or one that was just closed starts again

    def _keep(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"place": self.place, "size": self.size, "english": self.english}), encoding="utf-8")
        except OSError as e:
            print(f"[subtitles] not kept: {e}")


def _overlay():
    from .hud.overlay import Overlay

    return Overlay([sys.executable, "-m", "jarvis.hud.captions"])


def _screens() -> int:
    if sys.platform != "win32":
        return 1
    import ctypes

    return ctypes.windll.user32.GetSystemMetrics(80)  # SM_CMONITORS


def _end(proc):
    try:
        proc.stdin.close()  # it ends itself then
        proc.wait(3)
    except Exception:
        proc.kill()


def make_subtitles(cfg, brain) -> Subtitles | None:
    """From `subtitles:` in config.yaml. None when they are switched off."""
    c = cfg.raw.get("subtitles") or {}
    if not c.get("enabled", True):
        return None
    return Subtitles(user=str(cfg.raw.get("user_name", "sir")), model=str(c.get("model", "auto")), place=str(c.get("place", "bottom")).lower(), gaming=lambda: getattr(brain, "gaming", None),
                     file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_subtitles.json")
