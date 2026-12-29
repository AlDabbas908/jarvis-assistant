"""Open Mac presentations. One Apple event script per operation, including one for the entire index."""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..actions.pc import ActionError
from ..actions.powerpoint import BLACK, RUNNING, WHITE, Slide
from ..conversation import unkept
from ..hud.overlay import Overlay
from . import native, osa
from .office import APPS

POWERPOINT = APPS["PowerPoint"][0]
KEYNOTE = "Keynote"
_NONE = "Open a presentation in PowerPoint or Keynote on this Mac first."
_CHANGED = "That presentation changed. Please check it before starting the show."
_ROW, _FIELD = "\x1e", "\x1f"

# Keep the dictionaries separate. Referencing an absent application, even in a branch
# that never runs, can bring up macOS's 'Where is ...?' dialog at compile time.
# Only constants below are script source. Document identifiers, verbs and numbers are argv.
_SCRIPT = '''
on fieldText(fieldValue)
    set s to fieldValue as text
    if s contains (character id 30) or s contains (character id 31) then return ""
    return s
end fieldText

on run argv
    set jobName to item 1 of argv
    set wanted to item 2 of argv
    set targetValue to item 3 of argv
    set fieldBreak to character id 31
    set rowList to {}
    if application "@APP@" is not running then return "off"
    try
        tell application "@APP@"
            set liveNow to (@LIVE@)
            if jobName is "list" then
                if liveNow then return "busy"
                repeat with d in @DOCS@
                    set end of rowList to (my fieldText(@ID@)) & fieldBreak & (my fieldText(name of d))
                end repeat
            else
                if jobName is "read" or jobName is "start" then
                    if liveNow then return "busy"
                    set foundDeck to missing value
                    repeat with d in @DOCS@
                        if (@ID@ as text) is wanted then
                            if foundDeck is not missing value then return "changed"
                            set foundDeck to contents of d
                        end if
                    end repeat
                    if foundDeck is missing value then return "changed"
                    set d to foundDeck
                    if jobName is "read" then
                        repeat with i from 1 to count of slides of d
                            set s to slide i of d
                            if not (@HIDDEN@) then
                                set titleValue to ""
                                set bodyValue to ""
                                @TEXT@
                                set end of rowList to (i as text) & fieldBreak & (my fieldText(titleValue)) & fieldBreak & (my fieldText(bodyValue))
                            end if
                        end repeat
                    else
                        set n to targetValue as integer
                        if n is 0 then
                            @CURRENT@
                        end if
                        set s to slide n of d
                        if @HIDDEN@ then return "changed"
                        activate
                        @START@
                        return "ok"
                    end if
                else
                    if not liveNow then return "off"
                    @SHOW@
                    if (@ID@ as text) is not wanted then return "changed"
                    if jobName is "where" then return (@AT@) as text
                    if jobName is "go" then
                        set n to targetValue as integer
                        @GO@
                    else if jobName is "step" then
                        @STEP@
                    else if jobName is "end" then
                        @END@
                    else if jobName is "blank" then
                        if targetValue is not "b" and targetValue is not "w" then return "changed"
                        tell application "System Events"
                            if not (frontmost of application process "@APP@") then return "changed"
                            tell application process "@APP@" to keystroke targetValue
                        end tell
                    end if
                    return "ok"
                end if
            end if
        end tell
        set AppleScript's text item delimiters to character id 30
        return rowList as text
    on error number errNum
        if errNum is -1743 or errNum is -25211 or errNum is -1719 then error number errNum
        return "unavailable"
    end try
end run
'''

_KEYNOTE = dict(APP=KEYNOTE, LIVE="playing", DOCS="documents", ID="id of d", HIDDEN="skipped of s",
                CURRENT="set n to slide number of current slide of d", START="start d from s",
                SHOW="set d to front document", AT="slide number of current slide of d",
                GO="set current slide of d to slide n of d", STEP="show next", END="stop d", TEXT='''
    try
        if title showing of s then set titleValue to object text of default title item of s as text
    end try
    try
        if body showing of s then set bodyValue to object text of default body item of s as text
    end try
    repeat with t in text items of s
        set bodyValue to bodyValue & linefeed & (object text of t as text)
    end repeat
    repeat with sh in shapes of s
        try
            set bodyValue to bodyValue & linefeed & (object text of sh as text)
        end try
    end repeat
''')

_PPT = dict(APP=POWERPOINT, LIVE="(count of slide show windows) > 0", DOCS="presentations", ID="full name of d",
            HIDDEN="hidden of slide show transition of s", CURRENT='''
    repeat with w in document windows
        if (full name of presentation of w) is wanted then
            set n to slide index of slide of view of w
            exit repeat
        end if
    end repeat
    if n is 0 then return "changed"
''', START='''
    run slide show (slide show settings of d)
    set showWin to slide show window 1
    if (full name of presentation of showWin) is not wanted then return "changed"
    if (slide index of slide of slide show view of showWin) is not n then go to slide (slide show view of showWin) number n
''', SHOW='''
    if (count of slide show windows) is not 1 then return "changed"
    set showWin to slide show window 1
    set d to presentation of showWin
    set showView to slide show view of showWin
''', AT="slide index of slide of showView", GO="go to slide showView number n", STEP="go to next slide showView", END="exit slide show showView", TEXT='''
    repeat with sh in shapes of s
        try
            if (visible of sh) and (has text frame of sh) then
                set partText to content of text range of text frame of sh as text
                if (name of sh) starts with "Title " then
                    set titleValue to partText
                else
                    set bodyValue to bodyValue & linefeed & partText
                end if
            end if
        end try
    end repeat
''')


def _script(terms):
    return re.sub(r"@([A-Z]+)@", lambda m: terms[m[1]], _SCRIPT)


_SCRIPTS = {t["APP"]: _script(t) for t in (_KEYNOTE, _PPT)}


@dataclass(frozen=True)
class Document:
    program: str
    key: str
    name: str

    @property
    def app(self):
        return self.program.removeprefix("Microsoft ")


def _rows(data, width):
    if data == "busy":
        raise ActionError("A show is already running. End it before asking me to start one.")
    if data == "off":
        raise ActionError(_NONE)
    if data in ("changed", "unavailable"):
        raise ActionError(_CHANGED)
    for line in data.split(_ROW) if data else ():
        fields = line.split(_FIELD)
        if len(fields) != width or not fields[0]:
            raise ActionError(_CHANGED)
        yield fields


def open_decks():
    """Ask only running applications. Test every Automation target before the room goes quiet."""
    running = {name for _, name, _ in native.running_apps()}
    programs = [app for app in _SCRIPTS if app in running]
    if not programs:
        raise ActionError(_NONE)
    native.ax()
    native.screens()
    osa('tell application "System Events" to get name', timeout=60)
    choices = []
    for app in programs:
        data = osa(_SCRIPTS[app], "list", "", "", timeout=60, own_handler=True)
        choices.extend(Document(app, key, name) for key, name in _rows(data, 2))
    if not choices:
        raise ActionError(_NONE)
    return choices


class MacShow:
    def __init__(self, document):
        self.document = document
        self.blank, self.position = RUNNING, None
        self.elapsed = "0:00"
        self.strip = None
        self.showing_clock = False
        self.slides = []
        for index, heading, body in _rows(self._call("read", timeout=40), 3):
            if not index.isdecimal() or int(index) <= 0:
                raise ActionError(_CHANGED)
            lines = [s.strip() for s in body.splitlines() if s.strip()]
            title = heading.strip() or (lines[0] if lines else "")
            self.slides.append(Slide(int(index), unkept(title), unkept(" ".join(lines)), unkept(lines[-1]) if lines else ""))
        if not self.slides:
            raise ActionError("I couldn't find any visible slides in that presentation.")

    def _call(self, verb, value="", timeout=3):
        d = self.document
        return osa(_SCRIPTS[d.program], verb, d.key, str(value), timeout=timeout, own_handler=True)

    def begin(self, start=None):
        try:
            result = self._call("start", 0 if start == "current" else self.slides[0].number, timeout=15)
        except ActionError:
            result = "unavailable"  # the launch might have taken effect before the timeout
        if result != "ok" and self.where() is None:
            raise ActionError("The show isn't running. Check the presentation and try again.")

    def where(self):
        try:
            result = self._call("where")
            if result == "off":
                return None
            if result.isdecimal():
                n = int(result)
                if n != self.position:
                    self.position, self.blank = n, RUNNING
                return n, self.blank
        except ActionError:
            pass
        return 0, None  # a transition, another deck or a timeout is never proof that projection ended

    def _do(self, verb, value=""):
        if self._call(verb, value) != "ok":
            raise ActionError(_CHANGED)

    def _blank(self, state):
        if state != self.blank:
            # The same shortcut toggles a colour back off.
            colour = self.blank if state == RUNNING else state
            self._do("blank", "b" if colour == BLACK else "w")
            self.blank = state

    def black(self, black):
        self._blank(BLACK if black else RUNNING)

    def white(self, white):
        self._blank(WHITE if white else RUNNING)

    def go(self, n):
        self._blank(RUNNING)
        self._do("go", n)

    def step(self):
        self._blank(RUNNING)
        self._do("step")

    def end(self):
        self._do("end")

    def draw(self, time_left, title, asked):
        if not asked:
            if self.showing_clock:
                self.showing_clock = False
                self.strip.unpoint()
            return
        if not self.strip:
            self.strip = Overlay()
        self.showing_clock = True
        self.strip.presenter(self.document.program, f"{self.elapsed} elapsed    {time_left} left")

    def close(self):
        if self.strip:
            self.strip.close()
        self.slides.clear()
