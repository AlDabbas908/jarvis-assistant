"""Setting up the whole PC with one sentence, and keeping its windows in order.

- "Study mode", "study mode for physics for 45 minutes": Toddle and the right vault side by side, quiet music, and
  the session timed if a length was said. What a mode opens is under `workspaces:` in config.yaml.
- "Save this layout as homework", then "homework layout": the same windows in the same places, opened if need be.
- "Put this on my other screen", "put Chrome on the left and Word on the right", "clean up my windows".
- "Move yourself to the TV", "put your window on my other screen": Jarvis's own display.
- "Where was I?": brings back what was open last time (whats_open.py), in its places.
- "Put my windows back": undoes the last of these.

No model is asked. Windows are moved and minimised, never closed, so nothing unsaved can be lost. Layouts are kept
in workspace/.jarvis_layouts.json on this PC, with the addresses of the pages that were open.
"""
from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from .request_words import pattern
from .actions import apps
from .actions.pc import EXE_NAMES, ActionError, pick_window
from .actions.runner import plain
from .actions.windows import BROWSERS, Rect, Screen, Window, fills, screen_of
from .focus import subject_name
from .reminders import _SPAN, span

STUDY = {"open": ["Toddle", "vault"], "music": "lofi beats", "volume": 30}
MOST = 10            # windows in a layout
OPEN_SECONDS = 15.0  # how long a window gets to appear

_BRANDS = (r"samsung|acer|lg|sony|dell|hisense|tcl|philips|benq|asus|msi|aoc|hp|lenovo|viewsonic|panasonic|toshiba|xiaomi|sharp|vizio|"
           r"gigabyte|iiyama|predator")
_SCREEN = (rf"(?:(?:my|the|that) )?(?P<{{0}}>other|second|main|primary|first|left|right|top|bottom|upper|lower|big|bigger|small|smaller|tv|{_BRANDS})"
           r"(?:[- ]hand)? (?:screen|monitor|display)")
_PART = r"(?:the |my )?(?P<{0}>left|right|top|bottom)(?:[- ]hand)?(?: (?:side|half))?"
_ON = r"(?:on|onto|on to|to|in|into|over to|across to|over on)"
_MOVE = r"(?:put|move|send|throw|shove|stick|drag|bring|place|get|shift|push|snap|pin)"
_THIS = r"(?:this|that|it|(?:this|that|the|the current|my current) (?:window|app|one|page|tab))"
_TV = r"(?:smart )?(?:tv|t v|telly|television)"
# Jarvis's own display, however it is spoken of: "yourself", "your own tab", "the hologram", "Jarvis's window".
OWN = "yourself"
_OWN = (r"(?:your ?self|you|himself|itself|jarvis(?:'s|s)?|(?:the |your |jarvis(?:'s|s)? )?(?:hologram|hud)(?: (?:window|tab|screen|display))?|"
        r"(?:(?:the|my) )?(?:your|its|it's|his|jarvis(?:'s|s)?) (?:own )?(?:tab|window|screen|display|interface|page|app|ui|orb|sphere|face))")
_LAYOUT = r"(?:layout|workspace|work space|set ?up|arrangement|window layout)"
_GO = r"(?:open|load|start|launch|use|restore|bring up|bring back|pull up|put up|set up|switch to|go to|go into|enter|give me|turn on|activate)"
_WINDOWS = r"(?:(?:all|my|the|these|those|this|of|open) )*(?:windows|screens|monitors|mess|workspace)"

SAVE = re.compile(rf"(?:save|remember|keep|store) (?:(?:this|my|the|these|current|window|screen) )*(?:{_LAYOUT}|windows)(?: (?:as|under|for|called|named|and call it)(?: (?:my|the|a))? (?P<a>.+?))?|"
                  rf"(?:save|remember|keep|store) (?:this|these|everything) as (?:my |the |a )?(?P<b>.+?) {_LAYOUT}")
LIST = re.compile(rf"(?:what|which) (?:{_LAYOUT})s (?:do (?:i|you) have|have (?:i|you) (?:got|saved)|are (?:there|saved))(?: saved)?|"
                  rf"(?:list|show me|tell me|what are) (?:all )?(?:my|the|your) (?:saved )?(?:{_LAYOUT})s")
FORGET = re.compile(rf"(?:forget|delete|remove) (?:the |my )?(?P<name>.+?) (?:{_LAYOUT})")
OPEN = re.compile(rf"(?:{_GO} )?(?:the |my )?(?:(?P<name>.+?) )?(?P<what>{_LAYOUT}|mode)")
SET_UP = re.compile(r"(?:set|get) (?:(?:me|us|everything|things|the pc|my pc|my computer|my windows) )?(?:all )?(?:up|ready) (?:for|to)(?: (?:do|start|some|my|a bit of))* (?P<name>.+)")
OFF = re.compile(r"(?:(?:turn|switch) off|stop|end|leave|exit|finish|quit|close|come out of|get out of) (?:the |my )?(?P<a>.+?) mode|(?:turn |switch )?(?P<b>.+?) mode off|(?:i'm |i am )?done with (?P<c>.+?) mode")
BACK = re.compile(r"(?:put|move|bring) (?:(?:all|my|the|those|these|of) )*(?:windows|everything|them(?: all)?) back(?: (?:to )?(?:how|where|the way|as) (?:it|they|everything) (?:was|were)(?: before)?)?|"
                  r"put back (?:my|the|all my) windows|(?:restore|undo) (?:my|the|that) (?:windows|layout|clean ?up|tidy(?:ing)?(?: up)?|move)|un-?tidy(?: my windows)?")
TIDY = re.compile(rf"(?:clean|tidy|sort|neaten|straighten|organi[sz]e|arrange|declutter)(?: up| out)? {_WINDOWS}(?: up| out)?(?: {_ON} {_SCREEN.format('s')})?|"
                  rf"(?:clean|tidy|sort)(?: up| out)? {_SCREEN.format('t')}(?: up| out)?")
ONLY = re.compile(r"(?:minimi[sz]e|hide|clear) (?:everything|all(?: (?:my|the|of my|of the))?(?: windows)?|every window|the rest)(?: else)?(?: (?:except|but|apart from|other than)(?: for)? (?:the |my )?(?P<name>.+))?")
SWAP = re.compile(r"(?:swap|switch) (?:(?:my|the|both|two) )*(?:(?:windows|things) on )?(?:(?:my|the|both|two) )*(?:screens|monitors|displays)(?: (?:round|around|over))?")
FILL = re.compile(r"(?:maximi[sz]e|full ?screen) (?:the |my )?(?P<a>.+?)(?: window)?|make (?P<b>.+?) (?:full ?screen|fill the screen|as big as possible)")
SHRINK = re.compile(r"minimi[sz]e (?:the |my )?(?P<a>.+?)(?: window)?")
BESIDE = re.compile(rf"(?:{_MOVE} |have )?(?P<a>.+?) and (?P<b>.+?) (?:side by side|next to each other|beside each other)(?: {_ON} {_SCREEN.format('s')})?|"
                    rf"(?:put )?(?:side by side|split ?screen|split the screen(?: between| with)?) (?P<c>.+?) and (?P<d>.+?)|"
                    rf"split ?screen (?P<g>.+?) (?:with|and) (?P<h>.+)|{_MOVE} (?P<e>.+?) (?:next to|beside|alongside) (?P<f>.+)")
WHERE = re.compile(rf"(?P<what>.+?) {_ON} (?:{_SCREEN.format('s')}|{_PART.format('p')}(?: (?:of|on) {_SCREEN.format('ps')})?|{_SCREEN.format('sp')},? (?:on )?{_PART.format('pp')})")
_NOT_A_NAME = {"game", "gaming", "dark", "light", "silent", "quiet", "airplane", "aeroplane", "flight", "sleep", "night", "power saving", "safe",
               "private", "incognito", "tablet", "do not disturb", "focus", "developer", "voice", "hands free", "keyboard", "page", "slide", "windows",
               "desktop", "mouse", "printer", "new", "full screen", "study session"}
_STUDYING = re.compile(r"(?:studying|study|revising|revise|revision|work|school|schoolwork|homework)")
# Programs by the name people say, for opening one again and talking about it.
_CALLED = {"winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "chrome": "Chrome", "msedge": "Edge", "explorer": "File Explorer", "code": "VS Code",
           "ms-teams": "Teams", "outlook": "Outlook", "onenote": "OneNote", "windowsterminal": "Terminal", "claude": "Claude", "steamwebhelper": "Steam",
           "obs64": "OBS", "vlc": "VLC", "acrobat": "Acrobat", "olk": "Outlook"}


@dataclass
class Want:
    kind: str                   # mode, off, open, save, list, forget, move, beside, tidy, only, swap, fill, shrink, back
    name: str = ""              # of a mode or layout, or the window ("" for the one in front)
    subject: str = ""
    length: object = None       # timedelta, if a session should be timed
    screen: str = ""            # as said: other, left, main...
    moves: list = field(default_factory=list)  # (window, screen, part) for each
    music: bool = True
    ask: object = None          # a whats_open.Ask, for "where was I?"

    @property
    def slow(self) -> bool:
        """Opens things, so he should say something while it happens."""
        return self.kind in ("mode", "open") or self.kind == "where" and self.ask.do in ("open", "again")


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _window_named(said: str) -> str:
    if re.fullmatch(_OWN, said.strip()):
        return OWN
    said = re.sub(r"\b(?:the|my) ", "", said.strip()).strip()
    return "" if re.fullmatch(_THIS, said) or said in ("window", "current window") else re.sub(r" (?:window|app)$", "", said)


def vault_in(title: str) -> str:
    """ "Moles - Chemistry - Obsidian v1.9.1" -> "Chemistry"."""
    m = re.search(r"(?:^| - )([^-]+(?:-[^-\s]+)*) - Obsidian\b[^-]*$", title)
    return m[1].strip() if m else ""


def called(w: Window) -> str:
    """A window as he'd say it: "Chrome", "your Physics vault"."""
    if w.exe == "obsidian.exe" and vault_in(w.title):
        return f"your {vault_in(w.title)} vault"
    stem = w.exe.removesuffix(".exe")
    if stem == "applicationframehost" or not stem:
        return w.title if len(w.title) < 30 else "a window"
    return _CALLED.get(stem) or (stem.capitalize() if stem.islower() else stem)


def parse(text: str, layouts=(), modes=("study",)) -> Want | None:
    """What `text` wants done with the windows, or None. layouts and modes: the names there are."""
    t = re.sub(r"[^\w\s'-]", " ", plain(text).lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t.split()) > 18 or re.search(r"\b(?:then|remind|email|e-mail|playlist)\b", t):
        return None
    if BACK.fullmatch(t):
        return Want("back")
    if (m := SAVE.fullmatch(t)):
        name = _name(m["a"] or m["b"] or "usual")
        return Want("save", name) if name and len(name.split()) <= 4 else None
    if LIST.fullmatch(t):
        return Want("list")
    if (m := FORGET.fullmatch(t)):
        return Want("forget", _name(m["name"])) if _known(m["name"], layouts) else None
    if (m := OFF.fullmatch(t)):
        name = _known(m["a"] or m["b"] or m["c"], [*modes, *layouts])
        return Want("off", name) if name and _name(name) not in _NOT_A_NAME else None
    if (m := SWAP.fullmatch(t)):
        return Want("swap")
    if (m := TIDY.fullmatch(t)):
        return Want("tidy", screen=m["s"] or m["t"] or "")
    if (m := ONLY.fullmatch(t)) and m["name"]:
        return Want("only", _window_named(m["name"]))
    return _arrange(t) or _set_up(t, layouts, modes)


def _name(said: str) -> str:
    return re.sub(rf"^(?:my|the|a) | (?:{_LAYOUT}|mode)$", "", said.strip()).strip()


def _known(said: str | None, names) -> str:
    said = _name(said or "")
    return next((n for n in names if n.lower() == said), "") or next(iter(difflib.get_close_matches(said, list(names), n=1, cutoff=0.85)), "") if said else ""


def _screens_named(t: str) -> tuple[str, bool]:
    """ "to the Samsung TV" as "to the samsung screen", for the patterns above, and whether only a TV or a make was named."""
    room, called_screen = r"(?:(?:the|my|that|your) )?(?:(?:big|living room|bedroom) )?", r"(?: (?:screen|monitor|display))?"
    t = t.replace("sam sung", "samsung")
    plainly = bool(pattern(rf"(?:{_TV}|{_BRANDS}) (?:screen|monitor|display)\b").search(t))
    new = pattern(rf"\b({_ON}) {room}({_BRANDS})(?: {_TV})?{called_screen}(?= |$)").sub(r"\1 the \2 screen", t)
    new = pattern(rf"\b({_ON}) {room}{_TV}{called_screen}(?= |$)").sub(r"\1 the tv screen", new)
    return new, new != t and not plainly


def _about_himself(t: str) -> str:
    """ "Go to my other screen", "show yourself on the TV" as "move yourself to ..."."""
    m = pattern(rf"(?:{_MOVE}|show|display|open|switch|change|have|pop|swap|i want|i need|i'd like) {_OWN}(?P<to> {_ON} .+)").fullmatch(t) or \
        pattern(rf"(?:move|go|jump|hop|come|appear|get)(?P<to> {_ON} {_SCREEN.format('s')})").fullmatch(t)
    return f"move {OWN}{m['to']}" if m else t


def _arrange(t: str) -> Want | None:
    t, only_tv = _screens_named(pattern(rf" (?:up|over|back|across|there) (?={_ON}\b)").sub(" ", t))
    t = _about_himself(t)
    if only_tv and re.match(rf"{_MOVE} (?:it|that|spotify|everything) ", t):
        return None  # "put it on the TV" is the sound, see sound.py
    if (m := BESIDE.fullmatch(t)):
        a, b = m["a"] or m["c"] or m["g"] or m["e"], m["b"] or m["d"] or m["h"] or m["f"]
        return Want("beside", screen=m["s"] or "", moves=[(_window_named(a), "", "left"), (_window_named(b), "", "right")])
    m = pattern(rf"{_MOVE} (.+)").fullmatch(t)
    if m:
        moves = []
        for part in re.split(rf",? and (?:{_MOVE} )?(?=.+ {_ON} )", m[1]):
            w = WHERE.fullmatch(part)
            if not w:
                return None
            moves.append((_window_named(w["what"]), w["s"] or w["ps"] or w["sp"] or "", w["p"] or w["pp"] or ""))
        said = [s for _, s, _ in moves if s]
        if len(said) == 1 and len(moves) > 1 and all(p for _, _, p in moves):  # "... on the right of my other screen": both of them
            moves = [(w, said[0], p) for w, _, p in moves]
        return Want("move", moves=moves)
    if (m := FILL.fullmatch(t)):
        return Want("fill", _window_named(m["a"] or m["b"]))
    if (m := SHRINK.fullmatch(t)) and not re.match(r"(?:everything|all|yourself|every|hud|display|interface|you)\b", m["a"]):
        return Want("shrink", _window_named(m["a"]))
    return None


def _set_up(t: str, layouts, modes) -> Want | None:
    """ "study mode for physics for 45 minutes on my other screen with no music", "homework layout"."""
    want = Want("mode")
    if re.search(r"\bsession\b", t):
        return None  # that is just the timer, see focus.py
    if (m := re.search(r" (?:with no|without(?: any| the)?|and no|no) music$", t)):
        want.music, t = False, t[:m.start()]
    if (m := re.search(rf" {_ON} {_SCREEN.format('s')}$", t)):
        want.screen, t = m["s"], t[:m.start()]
    if (m := re.search(rf"(?: for)?(?: the next)? (?P<span>{_SPAN})(?= |$)", t)):
        want.length, t = span(m["span"]), (t[:m.start()] + t[m.end():]).strip()
    if (m := SET_UP.fullmatch(t)):
        name = m["name"]
        if (found := _known(name, layouts)):
            want.kind, want.name = "open", found
            return want
        found = _known(name, modes)
        about = re.sub(rf"^{_STUDYING.pattern}(?: (?:for|on|some|my))* | (?:{_STUDYING.pattern})$", "", name)
        subject, known = subject_name(about)
        if not found and not known and not _STUDYING.fullmatch(name):
            return None
        want.name, want.subject = found or "study", subject if known else ""
        return want if want.name in modes else None
    m = re.fullmatch(r"(.+? mode)(?: (?:for|with|on) (?:my )?(.+))?", t)
    about = m[2] if m else None
    if about:
        want.subject, known = subject_name(about)
        if not known:
            return None
        t = m[1]
    elif (m := re.fullmatch(rf"(?:{_GO} )?(?:the |my )?(.+?) (study mode)", t)) and subject_name(m[1])[1]:  # "physics study mode"
        want.subject, t = subject_name(m[1])[0], m[2]
    m = OPEN.fullmatch(t)
    if not m:
        return None
    if not m["name"]:
        if m["what"] == "mode" or t == m["what"]:
            return None
        found = "usual" if "usual" in layouts else layouts[0] if len(layouts) == 1 else ""
        want.kind, want.name = ("open", found) if found else ("mode", "study")
        return want if found or "study" in modes else None
    said = _name(m["name"])
    if said in _NOT_A_NAME:
        return None
    if m["what"] == "mode" and (found := _known(said, modes)):
        want.name = found
        return want
    if (found := _known(said, layouts)):
        want.kind, want.name = "open", found
        return want
    if m["what"] in ("layout", "workspace", "work space", "arrangement", "window layout") and len(said.split()) <= 3:
        if (found := _known(said, modes)):
            want.name = found
        else:
            want.kind, want.name = "open", said  # to be told there isn't one
        return want
    return None


# ---------- where things go ----------
def part_of(work: Rect, part: tuple[float, float, float, float]) -> Rect:
    left, top, wide, high = work[0], work[1], work[2] - work[0], work[3] - work[1]
    return (left + round(part[0] * wide), top + round(part[1] * high), left + round(part[2] * wide), top + round(part[3] * high))


def share_of(work: Rect, rect: Rect) -> tuple[float, float, float, float]:
    """The other way round: `rect` as shares of the screen, kept on it."""
    wide, high = work[2] - work[0], work[3] - work[1]
    a = [(rect[0] - work[0]) / wide, (rect[1] - work[1]) / high, (rect[2] - work[0]) / wide, (rect[3] - work[1]) / high]
    w, h = min(1.0, a[2] - a[0]), min(1.0, a[3] - a[1])
    x, y = min(max(a[0], 0.0), 1 - w), min(max(a[1], 0.0), 1 - h)
    return round(x, 4), round(y, 4), round(x + w, 4), round(y + h, 4)


HALVES = {"left": (0, 0, .5, 1), "right": (.5, 0, 1, 1), "top": (0, 0, 1, .5), "bottom": (0, .5, 1, 1), "": (0, 0, 1, 1)}


def tiles(n: int, screen: Screen) -> list[tuple[float, float, float, float]]:
    """Places for n windows, none over another."""
    tall = screen.work[3] - screen.work[1] > screen.work[2] - screen.work[0]
    if n == 1:
        return [HALVES[""]]
    if n == 2:
        return [HALVES["top"], HALVES["bottom"]] if tall else [HALVES["left"], HALVES["right"]]
    if n == 3 and not tall:
        return [HALVES["left"], (.5, 0, 1, .5), (.5, .5, 1, 1)]
    across = 1 if tall and n == 3 else 2 if n <= 4 else 3
    down = -(-n // across)
    return [((i % across) / across, (i // across) / down, (i % across + 1) / across, (i // across + 1) / down) for i in range(n)]


def in_view(windows: list[Window]) -> dict[int, float]:
    """How much of each window can be seen, given the ones in front of it (front to back)."""
    out = {}
    for i, w in enumerate(windows):
        l, t, r, b = w.rect
        points = [(l + (r - l) * (x + .5) / 20, t + (b - t) * (y + .5) / 12) for x in range(20) for y in range(12)]
        free = sum(not any(o.rect[0] <= x < o.rect[2] and o.rect[1] <= y < o.rect[3] for o in windows[:i]) for x, y in points)
        out[w.id] = free / len(points)
    return out


class Workspaces:
    def __init__(self, desktop, pc, *, file: Path | None = None, modes: dict | None = None, user: str = "sir", clock=time.monotonic, song=None, hold=True):
        """desktop: a Desktop (actions/windows.py). modes: name -> what it opens, its music and volume. song(): what is playing."""
        self.desktop, self.pc, self.file, self.user, self.clock = desktop, pc, file, user, clock
        self.modes = modes if modes is not None else {"study": STUDY}
        self.unfill = lambda: False  # takes his own window out of full screen, True if it was in it; set by Brain
        self.focus = None   # a Focus, to time a session; set by Brain
        self.mac_focus = None  # Set Focus shortcuts, separate from the session timer
        self.toddle = None  # a Toddle, for which subject is due next; set by Brain
        self.whats_open = None  # a WhatsOpen, for "where was I?"; set by Brain
        self.song = song
        self._before: list | None = None  # where windows were, for "put my windows back"
        self.moves = 0        # how often that was noted, so an "undo that" knows whether it is still about the same ones
        self._on: dict = {}   # the mode that is on, and what it started
        self.layouts: dict[str, list[dict]] = {}
        from .held_place import HeldPlace

        self.held = HeldPlace(self, file.with_name(".jarvis_held_place.json") if file else None) if hold else None
        try:
            saved = json.loads(file.read_text(encoding="utf-8")) if file and file.exists() else {}
            self.layouts = {str(k): [e for e in v if isinstance(e, dict) and e.get("exe") and len(e.get("part") or []) == 4] for k, v in saved.items()}
        except (OSError, ValueError, AttributeError, TypeError) as e:
            print(f"(saved layouts couldn't be read: {e})")

    def _write(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_name(self.file.name + ".new")
                new.write_text(json.dumps(self.layouts, indent=1, ensure_ascii=False), encoding="utf-8")
                new.replace(self.file)
            except OSError as e:
                raise ActionError("I couldn't save that layout.") from e

    # ---------- what was said ----------
    def understand(self, text: str) -> Want | None:
        """What to do about `text`, or None if it isn't about windows, or names one that isn't here."""
        ask = self.whats_open.asked(text) if self.whats_open else None
        if ask:
            return Want("where", ask=ask)
        want = parse(text, list(self.layouts), list(self.modes))
        if not want or want.kind not in ("move", "beside", "fill", "shrink", "only"):
            return want
        if want.name == OWN:
            return None  # "minimise yourself": hud/stage.py
        names = [w for w, _, _ in want.moves if w != OWN] or [want.name]
        try:
            open_ = self.desktop.windows() if any(names) else []
        except ActionError:
            return None
        # "Put the weather on the left": not a window, so someone else's to answer.
        opens = want.kind in ("move", "beside")
        return want if all(not n or self._find(n, open_) or (opens and self._can_open(n)) for n in names) else None

    def _can_open(self, name: str) -> bool:
        found = self.pc.resolve(name)
        return bool(found) and found[0] in ("app", "builtin", "website", "vault", "profile")

    def do(self, want: Want) -> str:
        """Carry it out and return what to say. Raises ActionError."""
        return getattr(self, f"_{want.kind}")(want)

    def act(self, target: str) -> str:
        """The model's `arrange_windows` action: one of the commands in plain words."""
        want = self.understand(target) or self._himself(target)
        if not want:
            raise ActionError("I couldn't work out which window you meant.")
        return self.do(want)

    @staticmethod
    def _himself(target: str) -> Want | None:
        """However the model puts it, his own display and a screen can only mean one thing."""
        t = _screens_named(re.sub(r"[^\w' ]", " ", target.lower().replace("’", "'")))[0]
        to = re.search(rf"\b{_ON} {_SCREEN.format('s')}", t)
        return Want("move", moves=[(OWN, to["s"], "")]) if to and re.search(rf"\b{_OWN}(?= |$)", t[:to.start()]) else None

    # ---------- finding windows and screens ----------
    def _find(self, name: str, windows: list[Window]) -> Window | None:
        """The open window meant by "Chrome", "Toddle" or "my physics vault"."""
        vault = apps.find_vault(name if re.search(r"\b(?:vault|notes)\b", name) else f"{name} vault")
        if vault and (w := next((w for w in windows if vault_in(w.title) == vault[0]), None)):
            return w
        found = pick_window(name, [(w.id, w.title, w.exe) for w in windows])
        return next((w for w in windows if w.id == found), None)

    def _front(self, windows: list[Window]) -> Window:
        front = self.desktop.front()
        found = next((w for w in windows if w.id == front), None)
        if not found:
            raise ActionError("There's no window in front to move.")
        return found

    def _get(self, name: str) -> Window:
        """That window, opened if it isn't yet. "" for the one in front, OWN for Jarvis's."""
        if name == OWN:
            own = self.desktop.own()
            if not own:
                raise ActionError("My display isn't open, so there's nothing of me to move.")
            return own
        windows = self.desktop.windows()
        found = self._find(name, windows) if name else self._front(windows)
        return found or self._open_and_wait(name, windows)

    def _pick(self, said: str, now: Screen, screens: list[Screen]) -> Screen:
        """The screen meant by "other" or "left". now: the one the window is on."""
        if len(screens) == 1:
            if said in ("main", "primary", "first", ""):
                return screens[0]
            tv = " Is the TV on, and set to extend the desktop?" if said == "tv" else ""
            raise ActionError(f"I can only see one screen, {self.user}.{tv}")
        if not said:
            return now
        if said == "tv" or re.fullmatch(_BRANDS, said):
            named = [s for s in screens if re.search(rf"\b{said}\b", s.label.lower())]
            if named:
                return named[0]
            others = [s for s in screens if not s.main]
            if said != "tv" and any(s.label for s in screens) and len(others) > 1:
                raise ActionError(f"I can't tell which screen is the {_shown(said)}. I can see {_and([s.label or 'one with no name' for s in screens])}.")
            # A TV rarely says that it is one: of the screens that aren't the main one, the biggest.
            return max(others, key=lambda s: (s.full[2] - s.full[0]) * (s.full[3] - s.full[1]))
        if said in ("main", "primary", "first"):
            return next((s for s in screens if s.main), screens[0])
        if said == "second":
            return next(s for s in screens if not s.main)
        if said == "other":
            return screens[(screens.index(now) + 1) % len(screens)]
        size = lambda s: (s.full[2] - s.full[0]) * (s.full[3] - s.full[1])
        middle = lambda s: ((s.full[0] + s.full[2]) / 2, (s.full[1] + s.full[3]) / 2)
        return {"left": lambda: min(screens, key=lambda s: middle(s)[0]), "right": lambda: max(screens, key=lambda s: middle(s)[0]),
                "top": lambda: min(screens, key=lambda s: middle(s)[1]), "upper": lambda: min(screens, key=lambda s: middle(s)[1]),
                "bottom": lambda: max(screens, key=lambda s: middle(s)[1]), "lower": lambda: max(screens, key=lambda s: middle(s)[1]),
                "small": lambda: min(screens, key=size), "smaller": lambda: min(screens, key=size)}.get(said, lambda: max(screens, key=size))()

    def _remember(self, moves=()):
        self.moves += 1
        self._before = self.desktop.snapshot(own=any(name == OWN for name, _, _ in moves))

    def _put(self, w: Window, screen: Screen, part, maximise: bool = False):
        """part: shares of the screen. Filling the whole of it means maximised."""
        if tuple(part) == (0, 0, 1, 1):
            maximise, part = w.resizable, (.1, .1, .9, .9) if w.resizable else part
        if not w.resizable:  # it keeps its size: put it in the middle of its place
            at, wide, high = part_of(screen.work, part), w.rect[2] - w.rect[0], w.rect[3] - w.rect[1]
            x, y = (at[0] + at[2] - wide) // 2, max(screen.work[1], (at[1] + at[3] - high) // 2)
            self.desktop.place(w.id, (x, y, x + wide, y + high))
            return
        self.desktop.place(w.id, part_of(screen.work, part), maximise)

    def _not_full_screen(self, w: Window, screens: list[Screen]):
        if fills(w, screen_of(w, screens)):
            raise ActionError(f"{called(w).capitalize() if called(w).startswith('your') else called(w)} is full screen. Come out of that first and I'll move it.")

    def put_at(self, w: Window, spot: dict):
        """Put a window where another was: {"screen", "main", "maximised", "part"}. {} leaves it where it is."""
        if not spot:
            return
        screens = self.desktop.screens()
        s = next((s for s in screens if s.name == spot.get("screen")), None) or \
            next((s for s in screens if s.main == bool(spot.get("main"))), screens[0])
        self._put(w, s, HALVES[""] if spot.get("maximised") else tuple(spot["part"]))

    def _where(self, want: Want) -> str:
        return self.whats_open.do(want.ask, self)

    # ---------- moving ----------
    def _move(self, want: Want) -> str:
        screens, said = self.desktop.screens(), []
        if len(screens) == 1:
            for _, where, _ in want.moves:
                self._pick(where, screens[0], screens)  # says so if it's another one that is wanted
        self._remember(want.moves)
        main = next((s for s in screens if s.main), screens[0])
        for name, where, part in want.moves:
            w, own = self._get(name), name == OWN
            now = screen_of(w, screens)
            who = "I'm" if own else f"{called(w)} is"
            full = own and (fills(w, now) or w.minimised and not w.resizable)
            if own and part and self.unfill():
                w = self._get(name)
            if own:
                w = replace(w, resizable=True)  # a browser in full screen says it isn't, but moves as told
            else:
                self._not_full_screen(w, screens)
            to = self._pick(where, now if len(want.moves) == 1 else main, screens)  # two go to the same one, wherever each is
            if to is now and not part and own and not w.minimised:
                said.append(f"I'm already on {_place(where)}" if where else "I'm already there")
                continue
            if part:
                self._put(w, to, HALVES[part])
                said.append(f"{who} on the {part}" + (f" of {_place(where)}" if where else ""))
            else:
                if to is now and not w.minimised and w.id != 0 and where != "other":
                    said.append(f"{called(w)} is already on that screen")
                    continue
                if full:
                    self.desktop.place(w.id, to.full)
                else:
                    self._put(w, to, HALVES[""] if w.maximised else share_of(now.work, w.rect) if not w.minimised else HALVES[""])
                said.append(f"{who} on {_place(where)}")
        if not own:  # his own display never takes the keyboard from what the user is doing
            self.desktop.use(w.id)
        return self._sentence(_and(said))

    @staticmethod
    def _sentence(s: str) -> str:
        return f"{s[0].upper()}{s[1:]}."

    def _beside(self, want: Want) -> str:
        screens = self.desktop.screens()
        self._remember(want.moves)
        two = [self._get(name) for name, _, _ in want.moves]
        if two[0].id == two[1].id:
            raise ActionError("I can only find one window for that.")
        for i, (name, _, _) in enumerate(want.moves):
            if name == OWN:
                two[i] = replace(self._get(name) if self.unfill() else two[i], resizable=True)
            else:
                self._not_full_screen(two[i], screens)
        main = next((s for s in screens if s.main), screens[0])
        on = self._pick(want.screen, main if want.screen else screen_of(two[0], screens), screens)
        self._tile(two, on)
        names = ["I" if name == OWN else called(w) for w, (name, _, _) in zip(two, want.moves)]
        self.desktop.use(two[names[0] == "I"].id)
        return self._sentence(f"{_and(sorted(names, key='I'.__eq__))} are side by side")

    def _tile(self, windows: list[Window], screen: Screen):
        for w, part in zip(windows, tiles(len(windows), screen)):
            self._put(w, screen, part)

    def _fill(self, want: Want) -> str:
        screens, w = self.desktop.screens(), self._get(want.name)
        self._not_full_screen(w, screens)
        self._remember()
        self._put(w, screen_of(w, screens), HALVES[""])
        self.desktop.use(w.id)
        return self._sentence(f"{called(w)} fills the screen")

    def _shrink(self, want: Want) -> str:
        w = self._get(want.name)
        self._remember()
        self.desktop.minimise(w.id)
        return self._sentence(f"{called(w)} is minimised")

    def _only(self, want: Want) -> str:
        w = self._get(want.name)
        self._remember()
        n = self._minimise([o for o in self.desktop.windows() if o.id != w.id and not o.minimised])
        return self._sentence(f"Just {called(w)} now" + (f", with {_count(n)} minimised" if n else ""))

    def _minimise(self, windows: list[Window]) -> int:
        n = 0
        for w in windows:
            try:
                self.desktop.minimise(w.id)
                n += 1
            except ActionError:  # not responding: it stays where it is
                pass
        return n

    def _swap(self, want: Want) -> str:
        screens = self.desktop.screens()
        if len(screens) != 2:
            raise ActionError(f"I can only see one screen, {self.user}." if len(screens) == 1 else "I can only swap two screens.")
        self._remember()
        moved = 0
        for w in reversed(self.desktop.windows()):  # back to front, so they stay in order
            now = screen_of(w, screens)
            if w.minimised or fills(w, now):
                continue
            try:
                self._put(w, screens[1 - screens.index(now)], HALVES[""] if w.maximised else share_of(now.work, w.rect))
                moved += 1
            except ActionError:
                pass
        return "Your screens have swapped over." if moved else "There's nothing open to swap."

    def _tidy(self, want: Want) -> str:
        """Keep what is in view, side by side, and minimise what is buried. Never a full-screen game or video."""
        screens = self.desktop.screens()
        windows = [w for w in self.desktop.windows() if not w.minimised]
        only = self._pick(want.screen, screen_of(self._front(windows), screens), screens) if want.screen and windows else None
        self._remember()
        kept, hidden, left = [], 0, False
        for s in [only] if only else screens:
            here = [w for w in windows if screen_of(w, screens) is s and not w.on_top]
            if any(fills(w, s) for w in here):
                left = True
                continue
            view = in_view(here)
            most = 4 if s.work[2] - s.work[0] >= 2500 else 2
            keep = [w for i, w in enumerate(here) if i == 0 or (view[w.id] >= .2 and w.resizable)][:most]
            hidden += self._minimise([w for w in here if w not in keep])
            if len(keep) > 1:
                keep.sort(key=lambda w: (w.rect[0], w.rect[1]))
                self._tile(keep, s)
            elif keep:
                self._put(keep[0], s, HALVES[""] if keep[0].maximised else share_of(s.work, keep[0].rect))  # all of it on the screen
            kept.append(keep)
        if not hidden and not any(kept):
            return f"Your windows are already tidy, {self.user}." if not left else "I've left your full-screen window alone. There's nothing else to tidy."
        said = [f"{_and([called(w) for w in k])} {'are side by side' if len(k) == 2 else 'are laid out together' if len(k) > 2 else 'stays'}" for k in kept if k]
        more = f" {_count(hidden).capitalize()} minimised, nothing closed." if hidden else ""
        return f"Tidied. {self._sentence(_and(said))}{more}"

    def _back(self, want: Want) -> str:
        if not self._before:
            return f"I haven't moved any windows lately, {self.user}."
        before, self._before = self._before, None
        return "Back as they were." if self.desktop.put_back(before) else "Those windows have all been closed since."

    # ---------- layouts ----------
    def _save_as(self, w: Window, screens: list[Screen], urls: dict, folders: dict) -> dict:
        s = screen_of(w, screens)
        e = {"exe": w.exe, "path": w.path, "title": w.title, "screen": s.name, "main": s.main, "maximised": w.maximised, "part": share_of(s.work, w.rect)}
        for k, v in (("url", urls.get(w.id)), ("folder", folders.get(w.id)), ("vault", vault_in(w.title) if w.exe == "obsidian.exe" else "")):
            if v:
                e[k] = v
        return e

    def _save(self, want: Want) -> str:
        screens = self.desktop.screens()
        here = [w for w in self.desktop.windows() if not w.minimised and not fills(w, screen_of(w, screens))]
        here = [w for w in here if not re.search(r"\((?:Incognito|InPrivate|Private)\)$|InPrivate|Private Browsing", w.title)
                and not (w.exe in BROWSERS and self.desktop.is_private(w))]  # those aren't for keeping
        # Ones buried under others were not part of what is on the screen.
        view = in_view(here)
        here = [w for w in here if view[w.id] >= .05][:MOST]
        if not here:
            raise ActionError("There are no windows open to save.")
        name = _known(want.name, self.layouts) or want.name
        urls = self.desktop.addresses(here)
        folders = self.desktop.folders() if any(w.exe == "explorer.exe" for w in here) else {}
        again = name in self.layouts
        self.layouts[name] = [self._save_as(w, screens, urls, folders) for w in here]
        self._write()
        return (f"{'Updated' if again else 'Saved'} your {name} layout: {_and([called(w) for w in here])}. "
                f"Say {name} layout to bring it back.")

    def _list(self, want: Want) -> str:
        if not self.layouts:
            return f"None yet, {self.user}. Arrange your windows, then say save this layout as homework."
        return f"You have {_and(list(self.layouts))}." if len(self.layouts) > 1 else f"Just one: {next(iter(self.layouts))}."

    def _forget(self, want: Want) -> str:
        name = _known(want.name, self.layouts)
        if not name:
            raise ActionError(f"I don't have a layout called {want.name}.")
        del self.layouts[name]
        self._write()
        return f"Forgotten. The {name} layout is gone."

    def _open(self, want: Want) -> str:
        if want.name not in self.layouts:
            raise ActionError(f"I don't have a layout called {want.name}. " + (f"You have {_and(list(self.layouts))}." if self.layouts else
                              f"Arrange your windows, then say save this layout as {want.name}."))
        self._remember()
        placed, trouble = self._restore(want.name)
        if not placed:
            raise ActionError(f"I couldn't open anything in your {want.name} layout.")
        timed = self._time(want)
        return " ".join(x for x in (f"Your {want.name} layout is up.", f"I couldn't open {_and(trouble)}." if trouble else "", timed) if x)

    def _restore(self, name: str) -> tuple[list[Window], list[str]]:
        """Put a layout's windows in place. Returns them, front first, and what couldn't be opened."""
        entries = self.layouts[name]
        windows = self.desktop.windows()
        got, taken, trouble = {}, set(), []
        for test in (_same, _much_the_same, _will_do):
            for i, e in enumerate(entries):
                if i not in got and (w := next((w for w in windows if w.id not in taken and w.exe == e["exe"] and test(e, w)), None)):
                    got[i] = w
                    taken.add(w.id)
        placed = []
        for i, e in reversed(list(enumerate(entries))):  # back to front, so they overlap as they did
            try:
                w = got.get(i) or self._reopen(e)
                self.put_at(w, e)
                placed.insert(0, w)
            except ActionError:
                trouble.append(e.get("vault") and f"your {e['vault']} vault" or called(Window(0, e.get("title", ""), e["exe"])))
        if placed:
            self.desktop.use(placed[0].id)
        return placed, trouble

    def _reopen(self, e: dict) -> Window:
        before = self.desktop.windows()
        name = called(Window(0, e.get("title", ""), e["exe"]))
        if e.get("url"):
            self.desktop.open_site(e["url"])
        elif e.get("vault"):
            found = apps.find_vault(f"{e['vault']} vault")
            if not found:
                raise ActionError(f"I can't find your {e['vault']} vault.")
            self.desktop.open_target(found[1])
        elif e.get("folder"):
            self.desktop.open_target(e["folder"])
        elif (self.pc.resolve(name) or ("",))[0] in ("app", "builtin"):
            self.pc.open(name)
        elif e.get("path") and Path(e["path"]).is_file():
            self.desktop.open_target(e["path"])
        else:
            raise ActionError(f"I couldn't open {name}.")
        return self._wait(before, lambda w: w.exe == e["exe"] and (not e.get("vault") or vault_in(w.title) == e["vault"]), name)

    # ---------- opening ----------
    def _open_and_wait(self, name: str, before: list[Window]) -> Window:
        found = self.pc.resolve(name)
        if not found:
            raise ActionError(f"I couldn't find {name}.")
        kind, shown, target = found
        if kind == "vault":
            self.desktop.open_target(target)
            vault = apps.find_vault(name)
            return self._wait(before, lambda w: w.exe == "obsidian.exe" and (not vault or vault_in(w.title) == vault[0]), shown)
        if kind in ("website", "profile"):
            url = target if kind == "website" else (self.pc.profiles.match(name) or ("", ""))[1]
            if url:
                self.desktop.open_site(url)
            else:
                self.pc.open(name)
            return self._wait(before, lambda w: w.exe in BROWSERS, shown)
        self.pc.open(name)
        exe = EXE_NAMES.get(apps._norm(shown), apps._norm(shown)).replace(" ", "")
        return self._wait(before, lambda w: w.exe.removesuffix(".exe").replace(" ", "") == exe or apps._norm(shown) in apps._norm(w.title), shown)

    def _wait(self, before: list[Window], fits, name: str) -> Window:
        """The window that has just opened, or one that was there and has come forward."""
        was, until = {w.id: w for w in before}, self.clock() + OPEN_SECONDS
        started = self.clock()
        while self.clock() < until:
            self.desktop.wait(0.3)
            now = [w for w in self.desktop.windows() if fits(w) and not w.minimised]
            new = next((w for w in now if w.id not in was and w.resizable), None)
            if new:
                self.desktop.wait(0.7)  # it may still be finding its own place
                return next((w for w in self.desktop.windows() if w.id == new.id), new)
            if self.clock() - started > 3 and now and now[0].id == self.desktop.front():
                return now[0]
        raise ActionError(f"{name[0].upper()}{name[1:]} didn't open in time.")

    # ---------- modes ----------
    def _time(self, want: Want) -> str:
        if not (want.length and self.focus):
            return ""
        minutes = round(want.length.total_seconds() / 60)
        try:
            said = self.focus.act("start", want.subject, minutes)
        except ValueError:
            return "I didn't start a session, because of its length."
        self._on["session"] = True
        return said

    def _subject(self) -> tuple[str, str]:
        """(the subject to get out, why) when none was said: the session running, or what is due next."""
        running = (getattr(self.focus, "current", None) or {}).get("subject")
        if running:
            return running, ""
        try:
            due = [x for x in self.toddle.due_items(3, wait=False) if x["subject"] and not x["overdue"]] if self.toddle else []
        except Exception:  # nothing saved from Toddle yet, which is no reason to stop
            due = []
        return (due[0]["subject"], f"{due[0]['subject']} is due next, so I picked that vault.") if due else ("", "")

    def _mode(self, want: Want) -> str:
        mode = self.modes[want.name]
        self._remember()
        self._on = {"name": want.name, "before": self._before}
        music = self._music(mode) if want.music else ""  # first, as Spotify comes to the front
        why, trouble = "", []
        if want.name in self.layouts:  # "save this layout as study": theirs instead of the usual
            placed, trouble = self._restore(want.name)
            said = [f"your {want.name} layout is up"] if placed else []
        else:
            placed, why, trouble = self._gather(mode, want)
            if placed:
                screens = self.desktop.screens()
                main = next((s for s in screens if s.main), screens[0])
                # Named from where the windows are now, so "other" is the one without the taskbar clock.
                on = self._pick(want.screen or str(mode.get("screen") or "main"), main, screens)
                self._tile(placed, on)
                self.desktop.use(placed[-1].id)
            names = [self._as(w) for w in placed]
            said = [f"{names[0]} and {names[1]} are side by side" if len(names) == 2 else f"{_and(names)} {'is' if len(names) == 1 else 'are'} up"] if names else []
        if not said and not music:
            raise ActionError(f"I couldn't open anything for {want.name} mode.")
        if self.mac_focus and want.name == "study" and self.mac_focus.start("study", want.length):
            self._on["mac_focus"] = True
            said.append("Study Focus is on")
        parts = [f"{want.name.capitalize()} mode.", *[self._sentence(s) for s in said], why, music,
                 f"I couldn't open {_and(trouble)}." if trouble else "", self._time(want)]
        return " ".join(p for p in parts if p)

    def _as(self, w: Window) -> str:
        return getattr(w, "said", "") or called(w)

    def _gather(self, mode: dict, want: Want) -> tuple[list[Window], str, list[str]]:
        """The mode's windows, opened if need be; why that subject; and what couldn't be opened."""
        placed, trouble, why = [], [], ""
        for item in [str(x) for x in mode.get("open") or []]:
            name = item
            if item.lower() in ("vault", "notes"):
                subject = want.subject
                if not subject:
                    subject, why = self._subject()
                name = f"{subject} vault" if subject and apps.find_vault(f"{subject} vault") else "Obsidian"
                if name == "Obsidian":
                    why = ""
                    if want.subject:
                        trouble.append(f"a {want.subject} vault")
                        continue
            try:
                windows = self.desktop.windows()
                site = (self.pc.resolve(name) or ("",))[0] in ("website", "profile")
                w = self._find(name, [x for x in windows if x.exe in BROWSERS] if site else windows) or self._open_and_wait(name, windows)
                if site:
                    w.said = item
                if all(w.id != p.id for p in placed):
                    placed.append(w)
            except ActionError:
                trouble.append(name)
        return placed, why, trouble

    def _music(self, mode: dict) -> str:
        """Something quiet, unless music is already on: then that, turned down."""
        what, volume = str(mode.get("music") or ""), int(mode.get("volume") or 0)
        if not what:
            return ""
        track = self.song() if self.song else None
        try:
            if not (track and track.playing):
                self.pc.play_music(what)
                self._on["music"] = True
            if volume:
                self.pc.volume("set", volume)
        except ActionError:
            return "I couldn't get any music going."
        how = f" at {volume} percent" if volume else ""
        return f"{what[0].upper()}{what[1:]}{how}." if self._on.get("music") else f"I've left your music on{how}."

    def _off(self, want: Want) -> str:
        on, self._on = self._on, {}
        if on.get("name") != want.name:
            if want.name == "study" and self.focus and self.focus.current:  # only the session was started
                self._on = on
                return self.focus.handle("stop the session")
            return f"{want.name.capitalize()} mode isn't on, {self.user}."
        if on.get("music"):
            self.pc.media("pause")
        if on.get("before"):
            self.desktop.put_back(on["before"])
            self._before = None
        ended = self.focus.handle("stop the session") if on.get("session") and self.focus and self.focus.current else ""
        if on.get("mac_focus") and not self.mac_focus.stop("study"):
            ended = (ended + " Check Focus in Control Centre.").strip()
        return " ".join(x for x in (f"{want.name.capitalize()} mode off. Your windows are back where they were.", ended) if x)


def _shown(brand: str) -> str:
    return brand.upper() if len(brand) <= 3 else brand.capitalize()


def _place(where: str) -> str:
    """A screen as he'd say it: "the TV", "the Samsung", "your other screen"."""
    return "the TV" if where == "tv" else f"the {_shown(where)}" if re.fullmatch(_BRANDS, where) else f"your {where} screen"


def _count(n: int) -> str:
    return {1: "one other", 2: "two others", 3: "three others", 4: "four others", 5: "five others"}.get(n, f"{n} others")


# How well an open window does for a saved one, best first.
def _same(e: dict, w: Window) -> bool:
    return w.title == e.get("title")


def _much_the_same(e: dict, w: Window) -> bool:
    if e.get("vault"):
        return vault_in(w.title) == e["vault"]
    return difflib.SequenceMatcher(None, w.title, e.get("title", "")).ratio() > .7


def _will_do(e: dict, w: Window) -> bool:
    """Any window of the program, unless it is one that shows different things."""
    return not (e.get("url") or e.get("vault") or e.get("folder"))


def make_workspaces(cfg, pc, *, files=None) -> Workspaces | None:
    """From the config's `workspaces:` section. On, with study mode, when there isn't one."""
    from .mac import IS_MAC
    from .nowplaying import now_playing

    if IS_MAC:
        from .mac.desktop import MacDesktop as Desktop
    else:
        from .actions.windows import Desktop
    c = cfg.raw.get("workspaces") or {}
    if not c.get("enabled", True):
        return None
    modes = {"study": STUDY}
    for name, m in (c.get("modes") or {}).items():
        name = str(name).lower().removesuffix(" mode")
        if m and name not in _NOT_A_NAME:
            modes[name] = {**modes.get(name, {}), **m}
        elif not m:
            modes.pop(name, None)
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    ws = Workspaces(Desktop(pc), pc, file=folder / ".jarvis_layouts.json", modes=modes, user=cfg.raw.get("user_name", "sir"), song=now_playing, hold=c.get("hold_my_place", True))
    if ws.held:
        from .saved import make_saved
        from .whats_open import Eyes

        ws.held.open_docs = make_saved(files).office.open_now
        ws.held.document = Eyes(ws.desktop, files)._document
    return ws
