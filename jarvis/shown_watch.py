"""Watching the user do something once, for "watch me" (shown.py): what they click, choose and type becomes a few plain lines.

What is noted is what things are called ("the button Submit"), never where they are on the screen. What is never noted:

- Key presses. Only shortcuts, Enter, Tab and the like are looked at. What was typed is read from the box it is in once it is
  there, and never from a box for a password, a PIN, a code or a card number.
- Anything on a sign-in or payment page, in a private window, in a password manager or in a window that runs commands.
- Jarvis's own display, and whatever his own hands do.

A picture is only taken of a click on something that has no name, only of the bit of the screen around it, and it is kept in
memory until shown.py has had it put into words.

`look` is the computer's side: actions/watching.py on Windows, mac/watching.py on a Mac, a stand-in in the tests.
"""
from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass, field

from .actions.screen import OFF_LIMITS, RISKY
from .actions.windows import BROWSERS, Window, is_display, page_title
from .mac import IS_MAC
from .whats_open import _NOT_KEPT, _NOT_KEPT_HOST

SECRET = re.compile(r"pass(?:word|code|phrase|wd)|\bpin\b|security (?:code|answer|question)|verification|one[- ]time|\botp\b|\b[2m]fa\b|\bcv[vc]2?\b|card (?:number|no)|"
                    r"credit card|debit card|expiry|expiration|\biban\b|\bsecret\b|api[- ]?key|\btoken\b|كلمة (?:المرور|السر)|رمز (?:التحقق|الأمان|الدخول)|رقم البطاقة", re.I)
MOST_STEPS = 80
MOST_TEXT = 1500      # of one thing typed
MOST_VALUE = 20_000   # of a box that is read: a whole essay is only looked at for what was added to it
DRAGGED = 12          # pixels
DOUBLE = 0.6          # seconds
TICK = 0.25
PICTURES = 8

KINDS = {"button": "the button", "link": "the link", "menuitem": "the menu item", "tab": "the tab", "checkbox": "the tick box", "radio": "the option", "listitem": "the list item",
         "treeitem": "the item", "combobox": "the drop-down list", "edit": "the box", "document": "the text of", "image": "the picture", "text": "the text", "row": "the row", "slider": "the slider"}
BUTTONS = {"button", "link", "menuitem", "listitem"}


@dataclass
class Spot:
    """One thing on the screen, as the accessibility tools describe it."""
    name: str = ""
    kind: str = ""          # one of KINDS, or ""
    secret: bool = False    # a password box, says the program itself
    edit: bool = False      # it can be typed in
    key: object = None      # the same for the same thing
    ref: object = None      # for look.value()

    @property
    def is_secret(self) -> bool:
        return self.secret or (self.edit and bool(SECRET.search(self.name)))

    def __str__(self):
        name = re.sub(r"\s+", " ", self.name).strip()
        name = name if len(name) <= 120 else name[:117] + "..."
        what = KINDS.get(self.kind, "")
        if name:
            return f'{what} "{name}"'.strip()
        return f"{what.removesuffix(' of')} with no name" if what else "something with no name"


@dataclass
class Front:
    """The window something was done in."""
    id: int = 0
    title: str = ""
    exe: str = ""
    address: str = ""       # of the page, if it is a browser
    private: bool = False   # a private window, or one that can't be told from those
    own: bool = False       # Jarvis's

    @property
    def program(self) -> str:
        return self.exe.lower().removesuffix(".exe").replace(" ", "")

    @property
    def hidden(self) -> str:
        """Why what is done here isn't looked at, or ""."""
        if self.program in OFF_LIMITS:
            return "a program I keep out of"
        if self.private:
            return "a private window, or a browser I can't see into"
        if self.address:
            host = re.sub(r"^https?://", "", self.address).split("/")[0].lower()
            # "?token=..." alone doesn't count: plenty of ordinary pages have one, and nothing after the ? is kept
            if "@" in host or _NOT_KEPT_HOST.search(host) or any(not m[0].endswith("=") for m in _NOT_KEPT.finditer(self.address)):
                return "a sign-in or payment page"
        return ""

    def __str__(self):
        from .workspaces import called

        app = called(Window(self.id, self.title, self.exe.lower())) if self.exe else "a window"
        if self.exe.lower() in BROWSERS | {"safari.exe"}:
            page = page_title(self.title)
            where = re.sub(r"^https?://(?:www\.)?", "", self.address).split("?")[0].split("#")[0].rstrip("/")
            return app + (f', on the page "{page}"' if page and not is_display(self.title) else "") + (f" at {where}" if where else "")
        return app + (f', in the window "{self.title}"' if self.title and self.title.lower() != app.lower() else "")


@dataclass
class Step:
    what: str
    where: str = ""
    program: str = ""       # "chrome"
    button: str = ""        # what was pressed, if that sends, buys or deletes
    unread: str = ""        # the box whose text couldn't be read
    typed: str = ""
    picture: bytes = b""
    control: str = ""  # exact accessible name for a list of clicks
    control_window: int = 0
    control_kind: str = ""


@dataclass
class _Typing:
    spot: Spot
    front: Front
    before: str
    value: str | None = None    # as last read
    secret: bool = False
    seen: bool = False


class Recorder:
    """Turns what the hands do into steps. Fed by one thread, in order: down, up, wheel, key and text."""

    def __init__(self, look, changed=lambda steps: None, clock=time.monotonic, wait=time.sleep):
        self.look, self.changed, self.clock, self.wait = look, changed, clock, wait
        self.steps: list[Step] = []
        self.waiting = lambda: 0                 # how many things the hands did since, that weren't looked at yet
        self.kept_out: list[str] = []            # why something wasn't looked at, once for each reason
        self._typing: _Typing | None = None
        self._rest: tuple = (None, "")           # the box the cursor is in, and what it says while nobody types
        self._down: tuple | None = None          # (x, y, Spot, Front) of a press not let go of yet
        self._clicked: tuple | None = None       # (x, y, when, Step) of the last click, for a double one
        self._secrets: set = set()

    # ---------- what the hands did ----------
    def down(self, x: int, y: int, button: str = "left"):
        self.finish_typing()
        self._down = None
        front = self.look.window(x, y)
        if front.own or self._keep_out(front, page=False):
            return
        spot = self.look.at(x, y)
        front = self.look.page(front)  # after what was clicked is known: that may be gone a moment later
        if self._keep_out(front):
            return
        self._down = (x, y, spot, front, button)

    def up(self, x: int, y: int):
        if not self._down:
            return
        (x1, y1, spot, front, button), self._down = self._down, None
        if max(abs(x - x1), abs(y - y1)) > DRAGGED and button == "left":
            to = self.look.at(x, y)
            self._clicked = None
            same = to.key == spot.key and to.key is not None or str(to) == str(spot)
            if same and spot.kind in ("edit", "document", "text", ""):
                self._add(f"selected some of {spot}", front)
            else:
                self._add(f"dragged {spot} to {to}", front)
            return
        last = self._clicked
        if button == "left" and last and self.clock() - last[2] <= DOUBLE and max(abs(x - last[0]), abs(y - last[1])) <= DRAGGED and self.steps and self.steps[-1] is last[3]:
            last[3].what = re.sub(r"^clicked", "double clicked", last[3].what)
            return
        picture = b""
        if not spot.name and sum(bool(s.picture) for s in self.steps) < PICTURES and not spot.is_secret:
            picture = self.look.picture(x, y) or b""
        press = spot.name.strip() if spot.kind in BUTTONS and len(spot.name) <= 60 and RISKY.search(spot.name) else ""
        step = self._add(f"{'clicked' if button == 'left' else 'right clicked'} {spot}", front, button=press, picture=picture,
                         control=spot.name if not spot.is_secret and not spot.edit and spot.kind in ("button", "checkbox", "listitem", "radio") else "",
                         control_window=front.id, control_kind=spot.kind)
        self._clicked = (x, y, self.clock(), step)

    def wheel(self, notches: int):
        front = self.look.window()
        if front.own or self._keep_out(self.look.page(front)):
            return
        self.finish_typing()
        what = f"scrolled {'down' if notches > 0 else 'up'}"
        if self.steps and self.steps[-1].what.startswith("scrolled"):
            self.steps[-1].what = what
        else:
            self._add(what, self.look.page(front))

    def key(self, combo: str):
        """A shortcut, or a key that isn't a letter."""
        front = self.look.window()
        if front.own:
            return
        t = self._typing
        if combo in ("backspace", "delete", "ctrl+v", "cmd+v", "ctrl+x", "cmd+x", "ctrl+z", "cmd+z") and (t or self._box()):
            return self.text()   # it changes what the box says, which is read afterwards
        if combo in ("left", "right", "up", "down", "home", "end") and t:
            return
        if combo == "enter" and t and not t.secret and t.value is not None:
            self.wait(0.12)
            now = self._read(t.spot)
            if now is not None and len(now) > len(t.value) and now.replace("\r", "").count("\n") > t.value.replace("\r", "").count("\n"):
                t.value = now  # only a new line in it
                return
        self.finish_typing()
        if self._keep_out(self.look.page(front)):
            return
        self._add(f"pressed {combo}", self.look.page(front))

    def text(self):
        """Something was typed. Which key it was isn't known here."""
        front = self.look.window()
        if front.own:
            return
        spot = self._box()
        t = self._typing
        if t and spot and t.spot.key != spot.key:
            self.finish_typing()
            t = None
        if t is None:
            front = self.look.page(front)
            if self._keep_out(front):
                return
            spot = spot or Spot()
            secret = self._is_secret(spot)
            known = self._rest[1] if self._rest[0] is not None and self._rest[0] == spot.key else None
            t = self._typing = _Typing(spot, front, known or "", secret=secret)
            if not secret and known is None:
                first = self._read(spot)
                t.before = first if first and len(first) > max(3, 1 + self.waiting()) else ""  # that little can be what was typed just now
        if not t.secret:
            t.secret = self._is_secret(t.spot)
        if not t.secret:
            now = self._read(t.spot)
            t.value = now if now is not None else t.value

    def tick(self):
        """Nothing is happening: see which box the cursor is in and what it says, to tell later what was added."""
        t = self._typing
        if t:
            if not t.secret:
                now = self._read(t.spot)
                t.value = now if now else t.value
            return
        front = self.look.window()
        if front.own or front.hidden:
            return
        spot = self._box()
        if spot and not self._is_secret(spot) and not self.look.page(front).hidden:
            says = self._read(spot) or ""
            if not self.waiting():  # else some of it was typed while it was being read
                self._rest = (spot.key, says)

    def finish_typing(self):
        t, self._typing = self._typing, None
        if not t:
            return
        box = f"{t.spot}" if t.spot.name or t.spot.kind else "a box I couldn't make out"
        if t.secret:
            self._add("typed something private there, which wasn't kept", t.front)
            return
        if t.value is None:
            self._add(f"typed something into {box}, which couldn't be read", t.front, unread=t.spot.name or "one of the boxes")
            return
        self._rest = (t.spot.key, t.value)
        new, old = added(t.before, t.value)
        if card_number(new):
            self._add("typed something private there, which wasn't kept", t.front)
        elif t.before == t.value:
            return
        elif not t.value.strip():
            self._add(f"emptied {box}", t.front)
        elif not t.before.strip():
            self._add(f'typed "{short(t.value.strip())}" into {box}', t.front, typed=t.value.strip())
        elif len(t.before) <= 200 and len(t.value) <= 200:
            self._add(f'changed {box} from "{t.before.strip()}" to "{t.value.strip()}"', t.front, typed=t.value.strip())
        elif new.strip():
            self._add(f'typed "{short(new.strip())}" into {box}, which had other text in it already', t.front, typed=new.strip())
        else:
            self._add(f'took "{short(old.strip(), 200)}" out of {box}', t.front)

    def finish(self) -> list[Step]:
        self.finish_typing()
        while self.steps and self.steps[-1].what.startswith("scrolled"):
            self.steps.pop()
        return self.steps

    # ---------- the parts of it ----------
    def _box(self) -> Spot | None:
        spot = self.look.focus()
        return spot if spot and (spot.edit or spot.secret) else None

    def _is_secret(self, spot: Spot) -> bool:
        if spot.is_secret:
            self._secrets.add(spot.key)
        return spot.is_secret or (spot.key is not None and spot.key in self._secrets)  # also once "show password" is pressed

    def _read(self, spot: Spot) -> str | None:
        if spot.ref is None:
            return None
        got = self.look.value(spot)
        return got if got is None or len(got) <= MOST_VALUE else got[:MOST_VALUE]

    def _keep_out(self, front: Front, page: bool = True) -> bool:
        why = front.hidden
        if not why:
            return False
        if why not in self.kept_out:
            self.kept_out.append(why)
        if page and why.startswith("a sign-in"):
            what = "used a sign-in or payment page themselves, which wasn't looked at"
            if not (self.steps and self.steps[-1].what == what):
                self._add(what, Front(front.id, "", front.exe))
        return True

    def _add(self, what: str, front: Front, **more) -> Step:
        step = Step(what, str(front), front.program, **more)
        if len(self.steps) < MOST_STEPS:
            self.steps.append(step)
            self.changed(self.steps)
        return step


def added(before: str, after: str) -> tuple[str, str]:
    """(what is new in `after`, what is gone from `before`)"""
    i = 0
    while i < min(len(before), len(after)) and before[i] == after[i]:
        i += 1
    j = 0
    while j < min(len(before), len(after)) - i and before[-1 - j] == after[-1 - j]:
        j += 1
    return after[i:len(after) - j], before[i:len(before) - j]


def card_number(text: str) -> bool:
    """Whether there is a bank card's number in it."""
    for m in re.findall(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)", text):
        digits = [int(c) for c in m if c.isdigit()][::-1]
        total = sum(digits[0::2]) + sum(sum(divmod(2 * d, 10)) for d in digits[1::2])
        if total and total % 10 == 0:
            return True
    return False


def short(text: str, most: int = MOST_TEXT) -> str:
    return text if len(text) <= most else text[:most - 3] + "..."


def as_lines(steps: list[Step]) -> list[str]:
    """The steps in words, each saying where it is when that is somewhere else than the one before."""
    lines, where = [], ""
    for s in steps:
        lines.append(f"In {s.where}: {s.what}." if s.where != where else f"{s.what[:1].upper()}{s.what[1:]}.")
        where = s.where
    return lines


@dataclass
class Watched:
    steps: list[Step] = field(default_factory=list)
    kept_out: list[str] = field(default_factory=list)
    trouble: str = ""


class Watching:
    """One go at it: from start() to stop(). Everything is looked at on one thread, in the order it happened."""

    def __init__(self, look, changed=lambda steps: None, *, longest: float = 600, quiet: float = 180, over=lambda why: None, held=lambda: False, clock=time.monotonic):
        """over(why) is called when it has gone on for too long, or nothing has happened for a while.
        held(): Jarvis is doing something himself, so it isn't the user."""
        self.look, self.over, self.held, self.clock = look, over, held, clock
        self.longest, self.quiet = longest, quiet
        self.recorder = Recorder(look, changed, clock)
        self._events: queue.Queue = queue.Queue()
        self.recorder.waiting = self._events.qsize
        self._done = threading.Event()
        self._thread: threading.Thread | None = None
        self.trouble = ""

    def start(self):
        """ActionError (speakable) if this computer won't let him."""
        self.look.start(self._heard)
        self._thread = threading.Thread(target=self._run, name="watching", daemon=True)
        self._thread.start()

    def _heard(self, what: str, *data):
        if not self.held():
            self._events.put((what, data))

    def _run(self):
        began = last = self.clock()
        told = False
        self.look.ready()
        while True:
            try:
                what, data = self._events.get(timeout=TICK)
            except queue.Empty:
                if self._done.is_set():
                    break
                what, data = "tick", ()
            try:
                getattr(self.recorder, what)(*data)
            except Exception as e:  # one click that couldn't be looked at mustn't end it
                if not self.trouble:
                    self.trouble = f"{e.__class__.__name__}: {e}"
                    print(f"(watching: {self.trouble})")
            now = self.clock()
            last = now if what != "tick" else last
            if not told and not self._done.is_set() and (now - began > self.longest or now - last > self.quiet):
                told = True
                threading.Thread(target=self.over, args=("long" if now - began > self.longest else "quiet",), daemon=True).start()
        try:
            self.recorder.finish()  # here, as what reads a box belongs to the thread that asks
        except Exception as e:
            self.trouble = self.trouble or f"{e.__class__.__name__}: {e}"

    def stop(self) -> Watched:
        self.look.stop()
        self._done.set()
        if self._thread:
            self._thread.join(8)
        return Watched(list(self.recorder.steps), list(self.recorder.kept_out), self.trouble)


def make_look(pc):
    """What sees the user's hands on this computer. ActionError where it can't be done."""
    from .actions.pc import IS_WINDOWS, ActionError

    if IS_MAC:
        from .mac.watching import MacLook

        return MacLook()
    if IS_WINDOWS:
        from .actions.watching import WindowsLook

        return WindowsLook(pc)
    raise ActionError("I can only watch you on Windows or a Mac.")
