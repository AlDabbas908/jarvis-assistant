"""The small Jarvis over other windows while his own is minimised, and the strip with an Undo button before a message goes.

The small one sits in a corner, turns blue while he listens, and says beside him what he is working on. Clicks pass straight
through him, he never takes the focus, he fades when the mouse comes near, and he isn't shown over a game or anything else
that fills the screen. The strip (last_moment.py) takes clicks, but not the focus. Windows leaves both out of screenshots.

Both are drawn by one small process of their own (python -m jarvis.hud.floating), told what to show as lines of JSON on stdin;
it answers "undo" on stdout, or "trouble ..." before it gives up. Nothing that goes wrong in it can reach Jarvis, and it ends when he does.
"""
from __future__ import annotations

import json
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from ..mac import IS_MAC

CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")
LOOK_EVERY = 1.5 if IS_MAC else 0.4  # seconds between looks at whether his window is minimised. Asking a Mac takes longer
MOST_STARTS = 3
LOUD_EVERY = 0.08


class Floating:
    """Jarvis's end of it."""

    def __init__(self, bus, stage, orb: bool = True, corner: str = "bottom-right", name: str = "Jarvis", command: list[str] | None = None,
                 minimised=None, covered=None):
        self.bus, self.stage, self.on = bus, stage, orb
        self.corner = corner if corner in CORNERS else CORNERS[0]
        self.command = command or [sys.executable, "-m", "jarvis.hud.floating"]
        self.available = command is not None or sys.platform == "win32" or IS_MAC
        self.minimised = minimised or (lambda: hud_minimised(name))
        self.covered = covered or something_fills_the_screen
        self.game = lambda: False
        self.undo = lambda: None  # the button, or Esc
        self._proc: subprocess.Popen | None = None
        self._starts, self._told, self._showing, self._loud_at = 0, None, False, 0.0
        self._lock = threading.Lock()
        self._news = threading.Event()
        self.recording_shown = threading.Event()
        self.stop_recording = threading.Event()
        bus.taps.append(self._heard)

    # ---------- the strip ----------
    def get_ready(self):
        """Have it running, as it takes a moment to start."""
        if self.available and not self.game():
            self._send({})

    def record(self, seconds: float) -> bool:
        """Wait for the strip to be drawn before the microphone opens."""
        self.recording_shown.clear()
        self.stop_recording.clear()
        return bool(self.available and not self.game() and
                    self._send({"leaving": {"app": "recording", "who": "", "words": "", "seconds": seconds}}) and
                    self.recording_shown.wait(5))

    def leaving(self, leaving, seconds: float, notice=None) -> bool:
        """Show that something is about to go. False if that can't be shown here now."""
        return bool(self.available and not self.game() and
                    self._send({"leaving": {"notice": notice, "who": leaving.who, "words": leaving.words[:200], "app": leaving.app, "seconds": seconds}}))

    def left(self):
        self.recording_shown.clear()
        if self._proc:
            self._send({"leaving": None})

    # ---------- him ----------
    def _heard(self, event: str, data: dict):
        """Told of everything the HUD is told, on whichever thread that is: only quick things here."""
        if event in ("voice_level", "level"):
            now = time.monotonic()
            if self._showing and now - self._loud_at > LOUD_EVERY:
                self._loud_at = now
                self._send({"loud": data.get("value", 0)})
        elif event in ("state", "mic", "voice", "stage", "game", "character", "council", "leaving", "away"):
            self._news.set()

    def run(self, stop: threading.Event | None = None):
        while not (stop and stop.is_set()):
            if not self.available:
                return
            try:
                self.look()
            except Exception as e:  # he is only for show
                print(f"[floating] {e.__class__.__name__}: {e}")
                time.sleep(5)
            if self._news.wait(LOOK_EVERY):
                time.sleep(0.05)  # several things often change at once
                self._news.clear()

    def look(self):
        scene = self.scene() if self._wanted() else None
        if scene != self._told and (scene or self._proc) and self._send({"orb": scene}):
            self._told, self._showing = scene, scene is not None

    def _wanted(self) -> bool:
        lock = getattr(self.stage, "lock", None)
        return bool(self.on and self.bus.state not in ("offline", "booting") and not getattr(self.bus, "away", "") and not self.game() and not (lock and lock.up)
                    and self.minimised() and not self.covered())

    def scene(self) -> dict:
        task, state, mic = self.stage.task or {}, self.bus.state, self.bus.mic.get("mode")
        mood, title, text = "idle", "", ""
        doing = next((s for s in task.get("steps", []) if s["state"] == "doing"), None) if task.get("state") == "working" else None
        if mic == "open" and not self.bus.voice:
            mood, title = "hear", "Listening"
        elif self.bus.voice:
            mood = "talk"
        elif state in ("routing", "thinking", "transcribing"):
            mood, title, text = "work", "Working on it", doing["label"] if doing else self.stage.request
            if doing and doing["tool"] == "use_screen" and not getattr(self.stage, "aside", False):
                title = text = ""  # the strip at the top says it (overlay.py)
        elif task.get("state") == "waiting":
            title, text = "Waiting for you", _last_question(task.get("question", ""))
        who = self.bus.council.get("who") or self.bus.character
        return {"mood": mood, "title": title, "text": " ".join(text.split())[:120], "corner": self.corner,
                "tones": (self.bus.own or {}).get("colour", "gold") if who == "own" else who if who != "jarvis" else self.stage.colour}

    # ---------- the process ----------
    def _send(self, message: dict) -> bool:
        with self._lock:
            if not self.available:
                return False
            try:
                if self._proc is None:
                    self._start()
                if message:
                    self._proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
                    self._proc.stdin.flush()
                return True
            except (OSError, ValueError):
                self._gone(self._proc)
                return False

    def _start(self):
        self._starts += 1
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        self._proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags)
        threading.Thread(target=self._listen, args=(self._proc,), name="floating", daemon=True).start()

    def _listen(self, proc):
        for line in proc.stdout:
            if line.strip() == b"recording":
                self.recording_shown.set()
            elif line.startswith(b"shown "):
                self.bus.shown(line[6:].strip().decode("ascii", "replace"))
            elif line.strip() == b"stop recording":
                self.stop_recording.set()
            elif line.strip() == b"undo":
                self.undo()
            elif line.startswith(b"trouble"):
                print(f"[floating] {line.decode('utf-8', 'replace').strip()}")
        with self._lock:
            self._gone(proc)

    def _gone(self, proc):
        """It has ended. It is started again when next needed, unless it keeps ending."""
        if proc is self._proc:
            self.recording_shown.clear()
            self._proc, self._told, self._showing = None, None, False
            self.available = self._starts < MOST_STARTS


def _last_question(text: str) -> str:
    """ "Shall I send it?" out of all that he read back before it."""
    return re.split(r'(?<=[.!:"”])\s+', text.strip())[-1]


def hud_minimised(name: str) -> bool:
    if IS_MAC:
        from ..mac.floating import hud_minimised as on_a_mac

        return on_a_mac()
    if sys.platform != "win32":
        return False
    from .float_windows import minimised

    return minimised((name, "● "))


def something_fills_the_screen() -> bool:
    """A film, a presentation, or a game nobody has recognised. The desktop doesn't count."""
    if IS_MAC:
        from ..mac.floating import something_fills_the_screen as on_a_mac

        return on_a_mac()
    from ..games import _front_window

    front = _front_window()
    return bool(front and not front[0].lower().endswith("explorer.exe"))


# ---------- the process that draws ----------
SIZE, MARGIN = 190, 14
SPEED = {"idle": 1.0, "hear": 1.0, "talk": 1.6, "work": 2.8}


class Show:
    """What is on the screen, one picture after another. screen: float_windows.Screen, or the one in mac/floating.py."""

    def __init__(self, screen, undo):
        self.screen, self.undo = screen, undo
        self.him, self.card, self.strip = screen.pane(), screen.pane(), screen.pane(click=self._clicked)
        self.scene, self.shown, self.there, self.near = None, None, 0.0, 1.0  # there: how far he has come in; near: how much is left of him by the mouse
        self.at, self.loud, self.last = 0.0, 0.0, time.monotonic()
        self.leaving, self.since = None, 0.0
        self._card = None

    def told(self, m: dict):
        if "loud" in m:
            self.loud = max(self.loud, min(1.0, float(m["loud"]) * 4))
        if "orb" in m:
            self.scene = m["orb"]
            self.shown = m["orb"] or self.shown
        if "leaving" in m:
            self.leaving, self.since = m["leaving"], time.monotonic()
            self.screen.escape(self.undo if self.leaving else None)
            if not self.leaving:
                self.strip.hide()

    def _clicked(self, x: float, y: float):
        from .float_pictures import UNDO

        left, top, wide, high = UNDO
        if self.leaving and left - 8 <= x <= left + wide + 8 and top - 8 <= y <= top + high + 8:
            self.undo()

    def busy(self) -> bool:
        return bool(self.scene or self.leaving or self.there > 0)

    def draw(self) -> float:
        """Draw all of it as it is now. Returns how long that is good for, in seconds."""
        from . import float_pictures as pictures

        now = time.monotonic()
        passed, self.last = min(0.2, now - self.last), now
        ease = lambda a, b, speed: b if abs(a - b) < 0.01 else a + (b - a) * min(1.0, passed * speed)
        mood = (self.scene or self.shown or {}).get("mood", "idle")
        self.at += passed * (2.0 if self.leaving and not self.scene else SPEED.get(mood, 1.0))
        self.loud = ease(self.loud, 0.0, 5)
        area, scale = self.screen.area(), self.screen.scale
        k = scale * self.screen.dots  # picture dots
        if self.leaving:
            left = 1 - (now - self.since) / max(0.1, self.leaving["seconds"])
            wide = pictures.STRIP[0] * scale
            self.strip.show(pictures.strip(self.leaving["who"], self.leaving["words"], self.leaving["app"], max(0.0, left), self.at, k),
                            (area.full[0] + area.full[2] - wide) / 2, area.full[1] + self.screen.top_gap, 1.0)
        self.there = ease(self.there, 1.0 if self.scene else 0.0, 7)
        if self.shown and self.there > 0:
            self._draw_him(pictures, area, scale, k, mood, ease, now)
        elif self._card is not None or self.him.up:
            self.him.hide()
            self.card.hide()
            self._card = None
        return 0.033 if self.leaving or mood in ("talk", "work", "hear") or 0 < self.there < 1 else 0.07

    def _draw_him(self, pictures, area, scale, k, mood, ease, now):
        import math

        s, size = self.shown, SIZE * scale
        right, low = s["corner"].endswith("right"), s["corner"].startswith("bottom")
        left, top, r, b = area.work
        x = r - size - MARGIN * scale if right else left + MARGIN * scale
        y = b - size - MARGIN * scale if low else top + MARGIN * scale
        mx, my = self.screen.mouse()
        words = (s["title"], s["text"], right)
        if words != (self._card or (None,))[0]:
            picture = pictures.card(s["title"], s["text"], k, right) if s["title"] or s["text"] else None
            self._card = (words, picture)
        picture = self._card[1]
        close = math.hypot(mx - x - size / 2, my - y - size / 2) < size * 0.62
        if picture is not None:
            w, h = picture.shape[1] / self.screen.dots, picture.shape[0] / self.screen.dots
            cx, cy = (x + 8 * scale - w if right else x + size - 8 * scale), y + (size - h) / 2
            close = close or cx - 20 <= mx <= cx + w + 20 and cy - 20 <= my <= cy + h + 20
        self.near = ease(self.near, 0.1 if close else 1.0, 9)
        seen = self.there * self.near
        tones = pictures.tones_of("ice" if mood == "hear" and s["tones"] != "ice" else s["tones"])
        strong = 1 + 0.1 * math.sin(now * 2 * math.pi / 5) + (0.7 * self.loud if mood in ("talk", "hear") else 0)
        if picture is not None:
            self.card.show(picture, cx, cy, seen)
        else:
            self.card.hide()
        self.him.show(pictures.orb(round(SIZE * k), self.at, tones, strong), x, y, seen)


def main():
    if IS_MAC:
        from ..mac.floating import Screen
    elif sys.platform == "win32":
        from .float_windows import Screen
    else:
        return
    told: queue.Queue = queue.Queue()

    def read():
        for line in sys.stdin:
            try:
                told.put(json.loads(line))
            except ValueError:
                pass
        told.put(None)  # Jarvis has gone

    def undo():
        print("stop recording" if show.leaving and show.leaving["app"] == "recording" else "undo", flush=True)
    screen = Screen()
    show = Show(screen, undo)
    from . import float_pictures as pictures

    # Everything is loaded and drawn once before anyone reads stdin: on Windows, loading a library waits for as long as a read of a pipe
    # does. It also has the strip there at once.
    k = screen.scale * screen.dots
    pictures.orb(round(SIZE * k), 0, pictures.TONES["gold"])
    pictures.card("Working on it", "Jarvis", k)
    pictures.strip("Jarvis", "Jarvis", "WhatsApp", 1.0, 0, k)
    threading.Thread(target=read, daemon=True).start()
    while True:
        try:
            while True:
                m = told.get(timeout=0.2) if not show.busy() and told.empty() else told.get_nowait()
                if m is None:
                    return
                show.told(m)
        except queue.Empty:
            pass
        screen.pump(show.draw() if show.busy() else 0.0)
        if show.leaving and not show.leaving.get("shown"):
            show.leaving["shown"] = True
            if show.leaving["app"] == "recording":
                print("recording", flush=True)
            elif show.leaving.get("notice"):
                show.since = time.monotonic()
                print("shown", show.leaving["notice"], flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        where = traceback.extract_tb(e.__traceback__)[-1]
        print(ascii(f"trouble {e.__class__.__name__}: {e} ({Path(where.filename).name}, line {where.lineno})")[1:-1], flush=True)
        sys.exit(1)
