"""Voice typing: "start typing", and what you say goes in at the cursor of whatever app is in front,
until "stop typing".

The voice loop (main.py) hands every transcript here while it is on, so no "Hey Jarvis" is needed and
nothing goes to a model. Words like "goodbye" and "that's all" are typed, not obeyed.

For a sentence there is a key to hold instead (hold_key.py). Either way what was typed can be had again (dictations.py).
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass

from .actions.pc import ActionError
from .actions.screen import OFF_LIMITS
from .commands import _is_name
from .mac import IS_MAC

TERMINALS = {"cmd", "powershell", "powershell_ise", "pwsh", "windowsterminal", "wt", "openconsole", "conhost", "wsl",
             "bash", "mintty"}
# Where Enter only starts a new line. Anywhere else it might send a message, so Shift+Enter is used.
EDITORS = {"notepad", "notepad++", "winword", "wordpad", "onenote", "code", "obsidian", "outlook", "olk"}

# ---------- what is said to Jarvis rather than typed ----------
_POLITE = r"(?:(?:ok|okay|alright|right|so|now|please|and|then|can you|could you|would you|will you) )*"
_START = (r"(?:start|begin|turn on|take|do|enable|switch on) (?:the |some )?(?:voice )?(?:typing|dictation|dictating)(?: mode)?"
          r"|(?:start )?(?:type|typing|write|writing)(?: down)? (?:out )?(?:what|everything|whatever) i(?:'m| am)? say(?:ing)?"
          r"|(?:start )?(?:type|typing) (?:as|while) i (?:speak|talk)"
          r"|(?:dictation|voice typing)(?: mode)?|let me dictate|start voice typing")
_TAIL = r"(?: (?:for me|please|now|here|there|sir|jarvis))*"
_STARTS = re.compile(rf"{_POLITE}(?:{_START}){_TAIL}")
_IN_APP = re.compile(rf"{_POLITE}(?:(?P<open>open|switch to|go to|launch) (?P<a>[\w .+-]{{2,40}}?) and (?:then )?(?:{_START})"
                     rf"|(?:{_START}) in(?:to)? (?P<b>[\w .+-]{{2,40}}?)){_TAIL}")
_STOP_CORE = (r"(?:stop|end|finish|quit|exit|turn off|switch off) (?:the |voice )?(?:typing|taping|tapping|dictation|dictating|writing)(?: mode)?"
              r"|(?:i'm|i am) (?:done|finished) (?:typing|dictating)")
_STOPS = re.compile(rf"{_POLITE}(?:{_STOP_CORE}|stop){_TAIL}")
# At the end of a sentence, set off from it: "See you tomorrow, stop typing."
_STOPS_AFTER = re.compile(rf"[.,!?;:…-]\s*{_POLITE}(?:{_STOP_CORE}){_TAIL}\W*$", re.IGNORECASE)
# ...or run straight on, unless the words before make it part of the sentence ("told him to stop typing").
_STOPS_RUN_ON = re.compile(rf"\b(?P<before>[\w']+) (?:{_STOP_CORE})\W*$", re.IGNORECASE)
_PART_OF_SENTENCE = set("to not don't didn't can't cannot couldn't won't wouldn't never i you he she it they we and or but "
                        "will would should could must let's me him her them us please just always when if than".split())
_SCRATCH_ALONE = re.compile(rf"{_POLITE}(?:no )?(?:scratch|delete|undo|erase|strike|remove) (?:that|this|it)(?: please)?")
_SCRATCH_INSIDE = re.compile(r"(?:^|(?<=[.,!?;:…-]))\s*(?:no,? )?(?:scratch|strike) that\b[\s.,!?;:…-]*"
                             r"|(?<!\bto)(?<!\bor)(?<!\band)(?<!\bdon't)(?<!\bcan't)(?<!\bi)\s(?:scratch|strike) that\b[\s.,!?;:…-]*", re.IGNORECASE)
_LAST_WORD = re.compile(rf"{_POLITE}(?:scratch|delete|undo|erase|remove) (?:the |that )?last word(?: please)?")


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w' .+-]+|\.(?=\s|$)", " ", text.lower().replace("’", "'")).split())


def _addressed(text: str) -> tuple[bool, str]:
    """(True, the rest) for "Hey Jarvis, ..."."""
    m = re.match(r"\W*hey,? ([\w']+)\W*", text, re.IGNORECASE)
    if m and _is_name(m[1].lower(), "jarvis"):
        return True, text[m.end():].strip()
    return False, text


def starts(text: str) -> tuple[str, str, bool] | None:
    """(app, words to type at once, open it) if this asks for voice typing, else None."""
    text = _addressed(text)[1]
    said = _plain(text)
    if _STARTS.fullmatch(said):
        return "", "", False
    m = _IN_APP.fullmatch(said)
    if m:
        app = m["a"] or m["b"]
        return re.sub(r"^(the|my) ", "", app), "", (m["open"] or "") in ("open", "launch")
    first = re.match(r"([^.,:;!?]+)[.,:;!]\s*(.+)", text, re.DOTALL)  # "Start typing. Dear Mr Abbas, ..."
    if first and _STARTS.fullmatch(_plain(first[1])):
        return "", first[2].strip(), False
    return None


# ---------- spoken punctuation ----------
_NOT_A_MARK = r"(?<!\ba )(?<!\ban )(?<!\bthe )(?<!\bmy )(?<!\byour )(?<!\bevery )(?<!\banother )"
_AROUND = r"[ ,.;:!?…]*"
_MARKS = [
    (r"full stop", "."), (r"question,? (?:marks?|mock)", "?"), (r"exclamation,? (?:marks?|mock|point)", "!"),
    (r"semi-?\s?colon", ";"), (r"comma(?![ -]?(?:separated|delimited|splice))", ","),
]
# Also ordinary words, so only a mark when set off from the sentence on both sides.
_SET_OFF = [(r"period", "."), (r"colon", ":"), (r"dash", " -")]
_BREAKS = re.compile(rf"(?P<before>{_AROUND}){_NOT_A_MARK}\b(?P<what>new\s?lines?|new para\w+)\b[ ,.;:!?…]*", re.IGNORECASE)
_OPEN = re.compile(rf"[ ,]*{_NOT_A_MARK}\bopen (?P<what>quotes?|brackets?)\b[ ,.]*", re.IGNORECASE)
_CLOSE = re.compile(rf"[ ,]*\bclose (?P<what>quotes?|brackets?)\b,?", re.IGNORECASE)
_GREETING = re.compile(r"(?:^|\n)\s*(?:dear|hi|hello|hey|good (?:morning|afternoon|evening)|kind regards|best regards|"
                       r"regards|best wishes|yours \w+|many thanks|thanks)\b(?:[^\n.!?]|\b(?:mr|mrs|ms|dr|prof)\.)*$", re.IGNORECASE)


def punctuate(text: str) -> str:
    """ "Dear Omar comma new line" -> "Dear Omar,\\n". Speech recognition adds its own marks around
    the spoken ones, so those are dropped."""
    text = text.strip()
    text = re.sub(r"([?!])\s*(?:mark|mock)\W*$", r"\1", text, flags=re.IGNORECASE)  # half of it heard as a mark
    for said, mark in _MARKS:
        text = re.sub(rf"{_AROUND}{_NOT_A_MARK}\b{said}\b{_AROUND}", mark + " ", text, flags=re.IGNORECASE)
    for said, mark in _SET_OFF:
        text = re.sub(rf"(?:^|\s*[,.;:!?…]\s*)\b{said}\b(?:[,.;:!?…]+\s*|\s*$)", mark + " ", text, flags=re.IGNORECASE)

    def line(m):
        before = m["before"].strip()
        if before.startswith(",") and not _GREETING.search(text[:m.start()]):
            before = ""  # only the pause before saying "new line"
        return before + ("\n\n" if "para" in m["what"].lower() else "\n")
    text = _BREAKS.sub(line, text)
    text = _OPEN.sub(lambda m: ' "' if "quote" in m["what"].lower() else " (", text)
    text = _CLOSE.sub(lambda m: '"' if "quote" in m["what"].lower() else ")", text)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"(\n|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), text)
    return re.sub(r" {2,}", " ", text).strip(" ")


# ---------- joining one piece to the next ----------
# A sentence doesn't end on these, so a full stop after one is only a pause to think...
_UNFINISHED = set("the a an to of and or but with for in on at by from my your his her our their is are was were be that "
                  "which because if so as than very".split())
# ...and the next piece carries on, so these lose the capital they were given.
_SMALL = _UNFINISHED | set("then this these it he she they we you there when where what who how not no also just maybe "
                           "do did has have had will would can could should".split())


def _open_ended(text: str) -> str:
    """Without the full stop a pause was given in the middle of a sentence."""
    if re.search(r"(\.\.\.|…)$", text):
        return re.sub(r"\s*(\.\.\.|…)$", "", text)
    last = re.search(r"([\w']+)\.$", text)
    return text[:-1] if last and last[1].lower() in _UNFINISHED else text


def join(before: str, piece: str) -> tuple[int, str]:
    """(characters to take back, what to type) to put `piece` after `before`."""
    if not before or before.endswith("\n"):
        return 0, piece
    if piece[0] == "\n":
        return 0, piece
    guessed = before[-1] in ".," and not before.endswith("..")
    if piece[0] in ".,;:!?":  # "Question mark", after a pause that was already given a full stop
        return (1 if guessed or before[-1] in "!?" else 0), piece
    back = 0
    if before[-1] not in ".!?:":
        first = re.match(r"[A-Za-z']+", piece)
        if first and first[0].lower() in _SMALL:
            piece = piece[0].lower() + piece[1:]
    elif before[-1] == "." and guessed and piece[0].islower():
        back = 1
    return back, piece if before[-1] in '(' or piece[0] == ")" else " " + piece


@dataclass
class Heard:
    typed: str = ""     # what went in at the cursor
    say: str = ""       # what Jarvis should say out loud (usually nothing)
    request: str = ""   # "Hey Jarvis, ...": typing is over, and this is an ordinary request


class Window:
    """The window in front, and whether the user has pressed or clicked anything since settle()."""

    def __init__(self):
        from .actions.screen import WindowsScreen

        self._screen = WindowsScreen()
        self.but: set[int] = set()  # keys that don't move the cursor: the one held to dictate

    def front(self) -> tuple[int, str, bool]:
        """(window, program, whether it is Jarvis's own)."""
        window = self._screen._user32().GetForegroundWindow() or 0
        return window, self._screen.front_program(), self._screen.front_window() in ("Jarvis", "Jarvis at work")

    def settle(self):
        self.touched()

    def touched(self) -> bool:
        # The low bit is "pressed since last asked". 1 to 6 are the mouse buttons, 0xE7 is typed text.
        state = self._screen._user32().GetAsyncKeyState
        return any([state(k) & 0x8001 for k in range(1, 0xFF) if k != 0xE7 and k not in self.but])


def _window():
    if IS_MAC:
        from .mac.screen import MacWindow

        return MacWindow()
    return Window()


class Dictation:
    def __init__(self, options: dict, pc, window=None, user: str = "sir", clock=time.monotonic):
        self.pc, self.user, self.clock = pc, user, clock
        self.window = window or _window()
        self.idle_seconds = float(options.get("idle_seconds", 60) or 0)
        self.can_hear = False  # set by the voice loop: there is a microphone to listen to
        self.on = False
        self.past = None       # a Dictations (dictations.py), set by Brain
        self._one = threading.RLock()  # the key and the voice loop have a thread each
        self._reset()

    def _reset(self):
        self._pieces: list[tuple[str, str]] = []  # (what was taken back, what was typed) since the cursor last moved
        self._text = ""       # all of that as it stands
        self._before: list[str] = []  # what went in before the cursor moved, since typing began
        self._where = None    # the window it went into
        self._held = ""       # said while Jarvis's own window was in front
        self._told = ""       # why that still can't be typed, already said
        self._last = self.clock()

    def is_set(self) -> bool:
        """So the voice loop can stop waiting for "Hey Jarvis" once this is on."""
        return self.on

    # ---------- on and off ----------
    def handle(self, text: str) -> str | None:
        """Start or stop voice typing if that is what is asked, and what to say. None if it isn't."""
        if self.on and _STOPS.fullmatch(_plain(text)):
            return self.stop()
        wanted = starts(text)
        if wanted is None:
            return None
        if not self.can_hear:
            return f"I'd need the microphone for that, {self.user}. Start me in voice mode first."
        app, words, launch = wanted
        if app:
            try:
                if launch or not self.pc.switch_to(app):
                    self.pc.open(app)
            except ActionError as e:
                return str(e)
        self._reset()
        self.on = True
        if words:
            return self.hear(words).say or "Go on."
        try:
            mine = not app and self.window.front()[2]
        except ActionError:
            mine = False
        if mine:
            return f"Click where you want it, {self.user}, then just talk."
        return f"Go ahead, {self.user}. Say stop typing when you're done."

    def stop(self, why: str = "") -> str:
        self.on = False
        lost = bool(self._held)
        if self.past:
            self.past.add("\n".join(x.strip() for x in (*self._before, self._text, self._held) if x.strip()))
        self._reset()
        if lost:
            return "I've stopped typing. Your last words had nowhere to go, as my own window was in front."
        return why or f"Done typing, {self.user}."

    def tick(self) -> str | None:
        """Call now and then while nobody speaks. Returns what to say if it has stopped by itself."""
        if self._held:
            said = self._put("").say
            if said != self._told:
                self._told = said
                if said:
                    return said
        if self.idle_seconds and self.clock() - self._last > self.idle_seconds:
            return self.stop("I've stopped typing, as you'd gone quiet.")
        return None

    def context(self) -> str:
        """The text before the cursor, for speech recognition to carry on from. With none yet, a line
        of ordinary writing, as it then puts in the full stops and commas."""
        return self._text.strip()[-200:] or "Good morning, everyone. This is the first part of it, and here is the rest."

    def once(self, text: str) -> tuple[str, str]:
        """One piece, said while the key was held. (What was typed, what to say if it couldn't be.)"""
        with self._one:
            said = _plain(text)
            if _SCRATCH_ALONE.fullmatch(said):
                return "", self._scratch()
            if _LAST_WORD.fullmatch(said):
                return "", self._last_word()
            got = self._sentences(text)
            if self._held:  # there is nobody to put it in later
                self._held, words = "", self._held
                got = Heard(say=f"My own window was in front, {self.user}, so I couldn't type that." + (" Say copy my last dictation." if self._keep(words) else ""))
            elif got.typed:
                self._keep(got.typed)
            elif got.say:
                self._keep(punctuate(text))
            return got.typed, got.say

    def _keep(self, text: str) -> bool:
        if self.past:
            self.past.add(text)
        return bool(self.past and self.past.keep)

    def moved(self):
        """Something else was pressed: the next piece begins afresh."""
        self._where = None

    # ---------- what is said ----------
    def hear(self, text: str) -> Heard:
        self._last = self.clock()
        called, rest = _addressed(text)
        if called:
            stopping = not rest or _STOPS.fullmatch(_plain(rest))
            if stopping or not starts(rest):
                said = self.stop()
                return Heard(say=said) if stopping else Heard(request=rest)
            return Heard()  # "Hey Jarvis, start typing": he already is
        said = _plain(text)
        if _STOPS.fullmatch(said):
            return Heard(say=self.stop())
        if _SCRATCH_ALONE.fullmatch(said):
            return Heard(say=self._scratch())
        if _LAST_WORD.fullmatch(said):
            return Heard(say=self._last_word())
        cut = _STOPS_AFTER.search(text)
        if cut:
            end = cut.start() + (text[cut.start()] in ".!?…")
        else:
            cut = _STOPS_RUN_ON.search(text)
            if cut and cut["before"].lower().replace("’", "'") in _PART_OF_SENTENCE:
                cut = None
            end = cut.end("before") if cut else len(text)
        got = self._sentences(text[:end])
        if cut:
            lost = bool(self._held)
            said = self.stop()
            got.say = said if lost else got.say or said
        return got

    def _sentences(self, text: str) -> Heard:
        """Type it, dropping anything followed by "scratch that"."""
        parts = _SCRATCH_INSIDE.split(text)
        say = ""
        for part in parts[:-1]:
            part = punctuate(part)
            if not part:
                say = self._scratch()  # nothing before it in this breath: the piece before
            last = max((m.end() for m in re.finditer(r"(?<=[.!?…])\s+|\n+", part)), default=0)
            if part[:last]:
                got = self._put(part[:last].strip(" "), ready=True)
                say = say or got.say
        got = self._put(parts[-1])
        got.say = got.say or say
        return got

    # ---------- typing ----------
    def _undisturbed(self, window) -> bool:
        """The cursor is still where the last piece left it, as far as can be told."""
        return self._where == window and not self.window.touched()

    def _put(self, text: str, ready: bool = False) -> Heard:
        """Type a piece at the cursor. ready: its spoken punctuation has been dealt with."""
        piece = _open_ended(text if ready else punctuate(text))
        if not piece and not self._held:
            return Heard()
        try:
            window, program, mine = self.window.front()
            program = re.sub(r"\.exe$", "", program.lower()).replace(" ", "")
            if mine or not window:
                first, self._held = not self._held, f"{self._held} {piece}".strip()
                return Heard(say=f"Click where you want it, {self.user}, and I'll type it." if first else "")
            if program in OFF_LIMITS - TERMINALS:
                return Heard(say=f"I don't type into that one, {self.user}.")
            if self._held:
                piece, self._held = f"{self._held} {piece}".strip(), ""
            if not self._undisturbed(window):
                if self.on and self._text.strip():
                    self._before.append(self._text)
                self._pieces, self._text = [], ""
            if program in TERMINALS:  # Enter would run it
                piece = re.sub(r"\s*\n\s*", " ", piece).strip()
                if not piece:
                    return Heard()
            back, piece = join(self._text, piece)
            took = self._text[len(self._text) - back:] if back else ""
            if back:
                self.pc.tap("backspace", back)
            self._type(piece, program)
        except ActionError as e:
            return Heard(say=str(e))
        self._text = self._text[:len(self._text) - back] + piece
        self._pieces.append((took, piece))
        self._where = window
        self.window.settle()
        return Heard(typed=piece.strip(" "))

    def _type(self, text: str, program: str):
        for i, line in enumerate(text.split("\n")):
            if i:
                self.pc.press("enter" if program in EDITORS else "shift+enter")
            if line:
                self.pc.type_text(line)

    # ---------- corrections ----------
    def _scratch(self) -> str:
        """Take back the last piece. Returns what to say if it can't be done."""
        if self._held:
            self._held = ""
            return ""
        return self._take_back(lambda took, piece: (took, len(piece)))

    def _last_word(self) -> str:
        return self._take_back(lambda took, piece: ("", len(piece) - len(re.sub(r"\s*\S+\s*$", "", piece))))

    def _take_back(self, how) -> str:
        if not self._pieces:
            return f"There's nothing of mine to take back, {self.user}."
        try:
            window, program, _ = self.window.front()
            if not self._undisturbed(window):
                self._pieces, self._text = [], ""
                return "You've moved since, so I've left it alone."
            took, piece = self._pieces.pop()
            put_back, n = how(took, piece)
            self.pc.tap("backspace", n)
            if put_back:
                self._type(put_back, program)
        except ActionError as e:
            return str(e)
        if n < len(piece):
            self._pieces.append((took, piece[:len(piece) - n]))
        self._text = self._text[:len(self._text) - n] + put_back
        self.window.settle()
        return ""


def make_dictation(cfg, actions) -> Dictation | None:
    options = cfg.raw.get("dictation") or {}
    if not actions or not options.get("enabled", True):
        return None
    return Dictation(options, actions.pc, user=cfg.raw.get("user_name", "sir"))
