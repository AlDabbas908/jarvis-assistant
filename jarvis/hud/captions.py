"""Jarvis's answers in a small box over the game being played.

It is an ordinary window on top of the others, drawn by a small process of its own that runs only while there is a game.
Nothing is put into the game and nothing in it is read. Clicks pass straight through, it never takes the focus, and it is gone
once there has been time to read it. Windows leaves it out of screenshots, streams and recordings of the screen.

It shows over borderless games and over full screen as most games since Windows 10 do it. Where a game really has the screen
to itself ("exclusive" full screen: older games, or with Windows' "full-screen optimisations" turned off), no window can.

The live subtitles (subtitles.py) are drawn by the same program, in a process of their own.

Some anti-cheats report any window that lies over their game. So where there is one, he leaves the box out, and only the user can
say otherwise ("show them anyway").
"""
from __future__ import annotations

import json
import queue
import re
import sys
import threading
import time
from pathlib import Path

from ..personality import normalize
from .overlay import Overlay

PLACES = ("top right", "top left", "bottom right", "bottom left")
LONGEST = 280        # characters. The rest is in his window
WAIT = 90.0          # seconds a question stays up without an answer
ASKED = 120.0        # how long "show them anyway" is about what he has just said
PLACE = r"(?P<where>(?:top|upper|bottom|lower)[ -](?:left|right))(?: (?:hand )?corner)?"

_IT = r"(?:your |the )?(?:answers?|replies|captions)"
_GAME = r"(?:my|the|this|a) games?"
_OVER = rf"(?:over|on top of|on|in) (?:{_GAME}|games)"
_NAMED = rf"(?:{_IT} {_OVER}|(?:the |your )?game captions)"  # never only "captions": those are a video's
_ON = re.compile(rf"(?:show|put|start showing|display) (?:me )?{_NAMED}(?: again)?|(?:turn|switch) on {_NAMED}|(?:turn|switch) {_NAMED} on|game captions on")
_OFF = re.compile(rf"(?:hide|stop showing|don't show|do not show|stop putting) (?:me )?{_NAMED}(?: any ?more)?|(?:turn|switch) off {_NAMED}|"
                  rf"(?:turn|switch) {_NAMED} off|game captions off")
_ANYWAY = re.compile(rf"(?:show|put) (?:them|it|{_IT})(?: {_OVER})? anyway")
_MOVE = re.compile(rf"(?:show|put|move) (?:{_NAMED}|{_IT}) (?:to|in|at|into) (?:the )?{PLACE}(?: of (?:{_GAME}|(?:the|my) screen))?")
_WHY = re.compile(rf"why (?:can't i see|don't i see|aren't you showing|don't you show|are you not showing) (?:{_NAMED}|{_IT})")
_POLITE = re.compile(r"^(?:(?:please|and|ok|okay|can you|could you|will you|would you) )+|(?: (?:please|sir|thanks|jarvis|for me))+$")


def time_to_read(text: str) -> float:
    return min(25.0, 3.5 + len(text.split()) / 2.5)


def short(text: str) -> str:
    """An answer as it fits in the box."""
    from ..brain import clean_for_speech

    text = clean_for_speech(text.replace("(the code is on screen.)", ""))
    if len(text) <= LONGEST:
        return text
    return text[:LONGEST].rsplit(" ", 1)[0].rstrip(" ,.;:") + "... The rest is in my window."


class Captions:
    def __init__(self, gaming, file: Path | None = None, *, on: bool = True, place: str = PLACES[0], guarded=None, pipe=None,
                 clock=time.monotonic):
        """gaming: the GameMode. file: where the user's choices are kept; on and place are for when there are none.
        guarded(game): whether an anti-cheat watches over it. pipe() makes the Overlay that draws. These and clock are for tests."""
        from .. import games

        self.gaming, self.file, self.user = gaming, file, gaming.user
        self.on, self.place = on, place if place in PLACES else PLACES[0]
        self.anyway: set[str] = set()  # games with an anti-cheat where the user wants it all the same
        self._guarded = guarded or games.guarded
        self._make = pipe or (lambda: Overlay([sys.executable, "-m", "jarvis.hud.captions"]))
        self._clock = clock
        self._pipe: Overlay | None = None
        self._waiting = ""             # a question that has no answer yet
        self._warned = 0.0
        self._told: queue.Queue = queue.Queue()
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.on = bool(kept.get("on", self.on))
            self.place = kept["place"] if kept.get("place") in PLACES else self.place
            self.anyway = {str(g) for g in kept.get("anyway") or ()}
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    # ---------- what he says, as it goes by ----------
    visiting = staticmethod(lambda: False)

    def hide_for_guest(self):
        self._waiting = ""
        if self._pipe:
            self._pipe.hide()

    def tap(self, event: str, data: dict):
        """For EventBus.taps. It only makes a note: whoever is talking isn't held up."""
        if event in ("heard", "partial", "reply", "error", "leaving") or (event == "state" and data.get("state") in ("idle", "standby", "offline")):
            self._told.put((event, data))

    def game(self, name: str | None):
        """A game started, or ended (None)."""
        self._told.put(("game", {"name": name}))

    def run(self):
        while True:
            try:
                self.take(*self._told.get())
            except Exception as e:  # never in the way of a game, or of him
                print(f"[captions] {e.__class__.__name__}: {e}")

    def take(self, event: str, data: dict):
        if self.visiting():
            return self.hide_for_guest()
        if event == "game":
            if not data["name"]:
                self._close()
        elif event == "heard":
            self._waiting = str(data.get("text") or "")
            self._show("...", WAIT)
        elif event in ("partial", "reply"):
            text = short(str(data.get("text") or ""))
            if text:
                self._show(text, time_to_read(text))
            if event == "reply":
                self._waiting = ""
        elif event == "leaving":  # a message about to go, which can still be stopped
            if data.get("on"):
                self._show(f"Sending to {data.get('who') or 'them'}. Say \"undo\" to stop it.", float(data.get("seconds") or 5))
        elif event == "error":
            self._show(data.get("said") or "I don't know why. I'll wait. Check my window.", 6)
            self._waiting = ""
        elif self._waiting:  # he has stopped without an answer: there was nothing to say
            self._waiting = ""
            if self._pipe:
                self._pipe.hide()

    @property
    def playing(self) -> str | None:
        """The game on the screen at this moment."""
        return self.gaming.in_front or ("your game" if self.gaming.playing == "your game" else None)

    def _show(self, text: str, seconds: float):
        game = self.playing
        if not self.on or not game or self._kept_out(game):
            return
        if not self._pipe:
            self._pipe = self._make()
        if self.visiting():  # starting the overlay process can take a while
            return self.hide_for_guest()
        self._pipe._send({"text": text, "heard": self._waiting[:120], "for": round(seconds, 1), "place": self.place})

    def _kept_out(self, game: str) -> bool:
        return game not in self.anyway and self._guarded(game)

    def _close(self):
        """The process that draws ends with the game."""
        pipe, self._pipe, self._waiting = self._pipe, None, ""
        if pipe and pipe._proc:
            with pipe._lock:
                try:
                    pipe._proc.stdin.close()
                    pipe._proc.wait(3)
                except Exception:
                    pipe._proc.kill()

    def allow(self, game: str | None):
        """The user takes the chance with this game's anti-cheat, for all that is drawn over it."""
        if game:
            self.anyway.add(game)
            self._keep()

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """The reply to something about these, or None if it's about something else."""
        t = normalize(text)
        t = _POLITE.sub("", _POLITE.sub("", t))
        if m := _MOVE.fullmatch(t):
            self.place = m["where"].replace("-", " ").replace("upper", "top").replace("lower", "bottom")
            return self._turn(True, f"My answers go in the {self.place} of your game now, {self.user}.")
        if _ANYWAY.fullmatch(t) and self._clock() - self._warned < ASKED and self._warned and (game := self.playing or self.gaming.playing):
            self.allow(game)
            self._warned = 0.0
            return self._turn(True, f"As you wish, {self.user}. {_named(game)} only.")
        if _ON.fullmatch(t):
            return self._turn(True, f"You'll see my answers in the {self.place} of your game, {self.user}.")
        if _OFF.fullmatch(t):
            self.on = False
            self._keep()
            if self._pipe:
                self._pipe.hide()
            return f"I'll keep my answers off your game, {self.user}."
        if _WHY.fullmatch(t):
            return self._why()
        return None

    def _turn(self, on: bool, said: str) -> str:
        self.on = on
        self._keep()
        return self._warning() or said

    def _warning(self) -> str:
        game = self.playing or self.gaming.playing
        if not game or not self._kept_out(game):
            return ""
        self._warned = self._clock()
        return (f"Not over {_named(game)}, {self.user}: it has an anti-cheat, and some of those report any window on top of the game. "
                "If you'll take that chance, say \"show them anyway\".")

    def _why(self) -> str:
        if not self.on:
            return f"You've had them turned off, {self.user}. Say \"show your answers over my game\"."
        if warning := self._warning():
            return warning
        if not (self.playing or self.gaming.playing):
            return f"I only show them over a game, {self.user}, and I don't see one."
        if self._pipe and not self._pipe.available:
            return f"This computer won't let me draw over other windows, {self.user}."
        return f"The game probably has the screen to itself, {self.user}. Set it to borderless window in its video settings, and they'll show."

    def _keep(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"on": self.on, "place": self.place, "anyway": sorted(self.anyway)}), encoding="utf-8")
        except OSError as e:
            print(f"[captions] not kept: {e}")


def _named(game: str) -> str:
    return "this game" if game == "your game" else game


# ---------- the process that draws ----------
def listen(tell):
    """Pass on each message from Jarvis, and None when he has gone."""
    for line in sys.stdin.buffer:
        try:
            tell(json.loads(line))
        except ValueError:
            pass
    tell(None)


def corner(place: str, area: tuple[int, int, int, int], size: tuple[int, int], margin: int) -> tuple[int, int]:
    """Where the box's top left goes. area: left, top, right, bottom of the monitor. Neither left nor right: in the middle."""
    left, top, right, bottom = area
    return (left + margin if "left" in place else right - margin - size[0] if "right" in place else (left + right - size[0]) // 2, top + margin if "top" in place else bottom - margin - size[1])


def windows():
    """Drawn with Windows' own calls. Tk, as in overlay.py, takes the focus for a moment as its window is made, which would throw
    some games out of full screen, and it puts the words of an Arabic sentence in the wrong order."""
    import ctypes
    from ctypes import wintypes as w

    LRESULT, HANDLE = ctypes.c_ssize_t, ctypes.c_void_p
    PROC = ctypes.WINFUNCTYPE(LRESULT, HANDLE, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

    class Kind(ctypes.Structure):  # WNDCLASSW
        _fields_ = [("style", w.UINT), ("proc", PROC), ("extra", ctypes.c_int), ("window_extra", ctypes.c_int), ("instance", HANDLE),
                    ("icon", HANDLE), ("cursor", HANDLE), ("brush", HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

    class Monitor(ctypes.Structure):  # MONITORINFO
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    class Paint(ctypes.Structure):  # PAINTSTRUCT
        _fields_ = [("dc", HANDLE), ("erase", w.BOOL), ("rect", w.RECT), ("restore", w.BOOL), ("update", w.BOOL), ("reserved", ctypes.c_byte * 32)]

    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")

    def call(dll, name, result, *arguments):
        f = getattr(dll, name)
        f.restype, f.argtypes = result, arguments
        return f
    n, rect = ctypes.c_int, ctypes.POINTER(w.RECT)
    default = call(u, "DefWindowProcW", LRESULT, HANDLE, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
    create = call(u, "CreateWindowExW", HANDLE, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, n, n, n, n, HANDLE, HANDLE, HANDLE, HANDLE)
    place = call(u, "SetWindowPos", w.BOOL, HANDLE, HANDLE, n, n, n, n, w.UINT)
    post = call(u, "PostMessageW", w.BOOL, HANDLE, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
    timer = call(u, "SetTimer", ctypes.c_size_t, HANDLE, ctypes.c_size_t, w.UINT, HANDLE)
    write = call(u, "DrawTextW", n, HANDLE, w.LPCWSTR, n, rect, w.UINT)
    fill = call(u, "FillRect", n, HANDLE, rect, HANDLE)
    frame = call(u, "FrameRect", n, HANDLE, rect, HANDLE)
    get_dc, free_dc = call(u, "GetDC", HANDLE, HANDLE), call(u, "ReleaseDC", n, HANDLE, HANDLE)
    begin, end = (call(u, f, r, HANDLE, ctypes.POINTER(Paint)) for f, r in (("BeginPaint", HANDLE), ("EndPaint", w.BOOL)))
    font = call(g, "CreateFontW", HANDLE, *[n] * 5, *[w.DWORD] * 8, w.LPCWSTR)
    use, drop = call(g, "SelectObject", HANDLE, HANDLE, HANDLE), call(g, "DeleteObject", w.BOOL, HANDLE)
    ink, see_through = call(g, "SetTextColor", w.DWORD, HANDLE, w.DWORD), call(g, "SetBkMode", n, HANDLE, n)
    brush = call(g, "CreateSolidBrush", HANDLE, w.DWORD)
    in_front = call(u, "GetForegroundWindow", HANDLE)
    EACH = ctypes.WINFUNCTYPE(w.BOOL, HANDLE, HANDLE, HANDLE, ctypes.c_ssize_t)
    every = call(u, "EnumDisplayMonitors", w.BOOL, HANDLE, HANDLE, EACH, ctypes.c_ssize_t)
    monitor = call(u, "MonitorFromWindow", HANDLE, HANDLE, w.DWORD)
    about = call(u, "GetMonitorInfoW", w.BOOL, HANDLE, ctypes.POINTER(Monitor))
    call(u, "SetProcessDpiAwarenessContext", w.BOOL, HANDLE)(HANDLE(-4))  # real pixels

    HIDE, TOLD, PAINT, TIMER, DESTROY = 0x80 | 0x1 | 0x2 | 0x10, 0x8001, 0x0F, 0x113, 0x02  # HIDE: hidden, not moved, not activated
    dark, gold = brush(0x080A0D), brush(0x48B5F7)  # blue, green, red
    told: queue.Queue = queue.Queue()
    lines: list[tuple] = []  # (text, font, colour, where, how) of what is up now
    film = {"screen": None, "line": None, "wide": 0, "up": False}  # the subtitles: which monitor, and how wide the line has grown. up: no frame around it

    def subtitles(window, m: dict):
        """Under a film: the line being said, and the one before it, on the monitor that was in use when they began. The box only grows
        while a line does, and the words begin at the left, so that they stay where they are as more come."""
        info = Monitor(size=ctypes.sizeof(Monitor))
        if film["screen"] is None or not about(film["screen"], ctypes.byref(info)):
            film["screen"] = monitor(in_front(), 1)
            about(film["screen"], ctypes.byref(info))
        area = (info.all.left, info.all.top, info.all.right, info.all.bottom)
        scale = max(0.6, min((area[3] - area[1]) / 1080, (area[2] - area[0]) / 1500)) * m.get("size", 1)
        pad, y, widest = round(20 * scale), round(10 * scale), round((area[2] - area[0]) * 0.66)
        for line in lines:
            drop(line[1])
        lines.clear()
        dc, need = get_dc(window), 0
        for key, colour in (("before", 0x9AA4AC), ("subtitle", 0xF4FAFF)):
            text = m.get(key) or ""
            if text:
                f, r, how = font(-round(28 * scale), 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI"), w.RECT(0, 0, widest - 2 * pad, 0), 0x10 | 0x800 | 0x2000
                old = use(dc, f)
                write(dc, text, -1, ctypes.byref(r), how | 0x400)  # only measured
                use(dc, old)
                need = max(need, r.right - r.left)
                lines.append((text, f, colour, [pad, y, widest, y + r.bottom - r.top], how))
                y += r.bottom - r.top + round(4 * scale)
        free_dc(window, dc)
        need += 2 * pad + 2
        wide = widest if need > widest * 0.6 else round(widest * 0.6) if need > widest * 0.3 else need
        film["wide"] = max(film["wide"], wide) if m.get("line") == film["line"] else wide
        film["line"], film["up"] = m.get("line"), True
        size = min(widest, film["wide"]), y + round(8 * scale)
        x, top = corner(m.get("place") or "bottom", area, size, round(64 * max(0.8, (area[3] - area[1]) / 1080)))
        u.InvalidateRect(HANDLE(window), None, True)
        place(window, HANDLE(-1), x, top, *size, 0x10 | 0x40)
        timer(window, 1, round(1000 * m.get("for", 6)), None)

    def move(where: str):
        """The subtitles to the next monitor, or to the one in use."""
        found: list = []
        every(None, None, EACH(lambda one, *_: found.append(one) or True), 0)
        now = film["screen"] if film["screen"] in found else monitor(in_front(), 1)
        film["screen"] = monitor(in_front(), 1) if where == "here" else found[(found.index(now) + 1) % len(found)] if now in found else now

    def show(window, m: dict):
        if "subtitle" in m:
            return subtitles(window, m)
        film["up"] = False
        info = Monitor(size=ctypes.sizeof(Monitor))
        about(monitor(in_front(), 1), ctypes.byref(info))
        area = (info.all.left, info.all.top, info.all.right, info.all.bottom)
        scale = max(0.8, (area[3] - area[1]) / 1080)
        pad, y, wide = round(14 * scale), round(8 * scale), 0
        for line in lines:
            drop(line[1])
        lines.clear()
        dc = get_dc(window)
        for key, size, colour in (("heard", 14, 0x8CA4B3), ("text", 18, 0xDCECF6)):
            text = m.get(key) or ""
            if text:
                how = 0x10 | 0x800 | 0x2000  # wrapped, "&" as it is, long words broken
                if re.search(r"[\u0600-\u06ff]", text):
                    how |= 0x2 | 0x20000  # from the right
                f, r = font(-round(size * scale), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Bahnschrift"), w.RECT(0, 0, round(400 * scale), 0)
                old = use(dc, f)
                write(dc, text, -1, ctypes.byref(r), how | 0x400)  # only measured
                use(dc, old)
                width, height = r.right - r.left, r.bottom - r.top
                lines.append((text, f, colour, [pad, y, pad + width, y + height], how))
                wide, y = max(wide, width), y + height + round(4 * scale)
        free_dc(window, dc)
        for line in lines:
            line[3][2] = pad + wide
        size = wide + 2 * pad, y + round(6 * scale)
        x, top = corner(m.get("place") or PLACES[0], area, size, round(28 * scale))
        u.InvalidateRect(HANDLE(window), None, True)
        place(window, HANDLE(-1), x, top, *size, 0x10 | 0x40)  # above the game again, shown, without activating it
        timer(window, 1, round(1000 * m.get("for", 8)), None)

    def paint(window):
        p, r = Paint(), w.RECT()
        dc = begin(window, ctypes.byref(p))
        u.GetClientRect(HANDLE(window), ctypes.byref(r))
        fill(dc, ctypes.byref(r), dark)
        if not film["up"]:
            frame(dc, ctypes.byref(r), gold)
        see_through(dc, 1)
        for text, f, colour, where, how in lines:
            old = use(dc, f)
            ink(dc, colour)
            write(dc, text, -1, ctypes.byref(w.RECT(*where)), how)
            use(dc, old)
        end(window, ctypes.byref(p))

    def happened(window, what, a, b):
        if what == PAINT:
            paint(window)
        elif what == TIMER:
            u.KillTimer(HANDLE(window), ctypes.c_size_t(1))
            place(window, None, 0, 0, 0, 0, HIDE)
        elif what == TOLD:
            last = False  # only the newest of what has come is worth drawing
            while not told.empty():
                new = told.get()
                if new is None:
                    u.DestroyWindow(HANDLE(window))
                    return 0
                if "move" in new:
                    move(new["move"])
                else:
                    last = new
            if last:
                place(window, None, 0, 0, 0, 0, HIDE) if last.get("hide") else show(window, last)
        elif what == DESTROY:
            u.PostQuitMessage(0)
        else:
            return default(window, what, a, b)
        return 0

    proc = PROC(happened)  # kept, as Windows calls it
    kind = Kind(proc=proc, name="JarvisAnswers")
    u.RegisterClassW(ctypes.byref(kind))
    # From the start: on top, clicks pass through, not in the taskbar, layered, never activated. No frame.
    window = create(0x8 | 0x20 | 0x80 | 0x80000 | 0x08000000, "JarvisAnswers", "Jarvis's answers", 0x80000000, 0, 0, 1, 1, None, None, None, None)
    if not window:
        sys.exit(1)
    u.SetLayeredWindowAttributes(HANDLE(window), 0, 230, 2)
    if "--in-pictures" not in sys.argv and not u.SetWindowDisplayAffinity(HANDLE(window), 0x11):  # WDA_EXCLUDEFROMCAPTURE. The switch is for tests/live_captions.py
        sys.exit(1)

    def tell(m):
        told.put(m)
        post(window, TOLD, 0, 0)
    threading.Thread(target=listen, args=(tell,), daemon=True).start()
    message = w.MSG()
    while u.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        u.DispatchMessageW(ctypes.byref(message))


def main():
    if sys.platform == "win32":
        windows()
    elif sys.platform == "darwin":
        from ..mac.captions import run

        run()


if __name__ == "__main__":
    main()
