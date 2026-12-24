"""Check the small Jarvis and the undo strip on a real Windows PC: python tests/live_floating.py [pictures folder]

A window in the middle stands in for the app being used. It checks that they are above it, take neither the focus nor (him) the
click, that the Undo button and Esc work, that both are left out of screenshots, and what he costs the processor. It moves the mouse,
clicks and presses Esc for about 25 seconds. Nothing is sent to anyone, no model is called and there is no sound.
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import psutil
from PIL import ImageChops, ImageGrab

from jarvis.hud import EventBus
from jarvis.hud.floating import Floating
from jarvis.hud.stage import Stage
from jarvis.last_moment import Leaving

APP = ("import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(2); import tkinter as t; r=t.Tk(); r.title('Stand-in app'); r.configure(bg='#e8e8e8');"
       "r.geometry(f'{r.winfo_screenwidth()}x{r.winfo_screenheight()-120}+0+0'); r.overrideredirect(False);"
       "r.bind('<Button-1>', lambda e: print('click', flush=True)); r.bind('<Escape>', lambda e: print('esc', flush=True));"
       "r.after(200, r.focus_force); r.after(60000, r.destroy); r.mainloop()")
u = ctypes.WinDLL("user32")
u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u.GetForegroundWindow.restype = u.FindWindowW.restype = u.WindowFromPoint.restype = ctypes.c_void_p
u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
u.IsWindowVisible.argtypes = u.IsWindow.argtypes = [ctypes.c_void_p]
LOOK = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def windows() -> list[tuple[int, int, int, int]]:
    """Where his windows are that can be seen."""
    found = []

    def look(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(ctypes.c_void_p(hwnd), name, 64)
        if name.value == "JarvisFloating" and u.IsWindowVisible(hwnd):
            r = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(r))
            found.append((r.left, r.top, r.right, r.bottom))
        return True
    u.EnumWindows(LOOK(look), None)
    return found


def until(what, seconds: float) -> bool:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        if what():
            return True
        time.sleep(0.02)
    return False


def click(x: float, y: float):
    u.SetCursorPos(round(x), round(y))
    time.sleep(0.05)
    u.mouse_event(2, 0, 0, 0, 0)
    u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.4)


def esc():
    u.keybd_event(0x1B, 1, 0, 0)
    time.sleep(0.05)
    u.keybd_event(0x1B, 1, 2, 0)
    time.sleep(0.4)


def main():
    wrong = []

    def check(what: str, ok):
        print("ok   " if ok else "WRONG", what, flush=True)
        if not ok:
            wrong.append(what)

    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    heard = []
    app = subprocess.Popen([sys.executable, "-c", APP], stdout=subprocess.PIPE, text=True)
    threading.Thread(target=lambda: heard.extend(iter(app.stdout.readline, "")), daemon=True).start()
    time.sleep(2.5)
    front = u.GetForegroundWindow()
    check("the app is in front to begin with", front and front == u.FindWindowW(None, "Stand-in app"))
    u.SetCursorPos(400, 400)
    time.sleep(0.3)
    before, others, done = ImageGrab.grab(), {}, threading.Event()

    def watch():
        while not done.wait(0.001):
            if (now := u.GetForegroundWindow()) != front and now not in others:
                name = ctypes.create_unicode_buffer(80)
                u.GetClassNameW(ctypes.c_void_p(now), name, 80)
                others[now] = name.value
    threading.Thread(target=watch, daemon=True).start()

    bus = EventBus()
    bus.state = "thinking"
    stage = Stage(bus)
    stage.request = "Finding your last chemistry worksheet"
    small = Floating(bus, stage, minimised=lambda: True)
    undone = []
    small.undo = lambda: undone.append(1)
    began = time.perf_counter()
    small.look()
    check("he comes up", until(lambda: len(windows()) == 2, 8))
    print(f"      after {time.perf_counter() - began:.2f} s")
    time.sleep(1.5)
    both = windows()
    print("      windows:", both, "screen:", before.size)
    check("he and his card are on the screen", len(both) == 2 and all(r <= before.width and b <= before.height for _, _, r, b in both))
    now = ImageGrab.grab()
    check("he is left out of screenshots", not any(ImageChops.difference(before.convert("RGB"), now.convert("RGB")).crop(w).getbbox() for w in both))
    p = psutil.Process(small._proc.pid)
    kin = [p, *p.children(recursive=True)]
    used = lambda: sum(sum(k.cpu_times()[:2]) for k in kin)
    for state in ("thinking", "idle"):
        bus.state = state
        small.look()
        time.sleep(1)
        start = used()
        time.sleep(3)
        print(f"      processor while {state}: {100 * (used() - start) / 3:.1f}% of one core, memory: {sum(k.memory_info().rss for k in kin) / 1e6:.0f} MB")
    him = max(both, key=lambda w: w[3] - w[1])
    click((him[0] + him[2]) / 2, (him[1] + him[3]) / 2)
    check("a click on him goes to the app", heard.count("click\n") == 1)
    u.SetCursorPos(400, 400)

    small.leaving(Leaving("Omar", "Running ten minutes late", "WhatsApp"), 5)
    strip = lambda: next((w for w in windows() if w[1] <= 0), None)
    check("the strip comes up at the top", until(strip, 2))
    left, top, right, bottom = strip() or (0, 0, 1, 1)
    check("the strip is in the middle", abs((left + right) / 2 - before.width / 2) < 3)
    scale = (right - left) / 620
    time.sleep(0.3)
    click(left + 200 * scale, top + 40 * scale)
    check("a click beside the button does nothing", not undone and heard.count("click\n") == 1)
    click(left + 543 * scale, top + 45 * scale)
    check("the button undoes it", len(undone) == 1)
    esc()
    check("Esc undoes it, and doesn't reach the app", len(undone) == 2 and "esc\n" not in heard)
    small.left()
    check("the strip goes", until(lambda: not strip(), 1))
    esc()
    check("afterwards Esc is the app's again", len(undone) == 2 and "esc\n" in heard)
    small.on = False
    small.look()
    check("he goes when told to", until(lambda: not windows(), 2))
    proc = small._proc
    proc.stdin.close()
    check("his process ends with Jarvis", proc.wait(5) == 0)
    done.set()
    check(f"the app had the focus every moment {list(others.values()) or ''}", not others)

    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        os.environ["JARVIS_FLOATING_SEEN"] = "1"
        bus.state = "thinking"
        shown = Floating(bus, stage, minimised=lambda: True)
        shown.look()
        shown.leaving(Leaving("Omar", "Running ten minutes late", "WhatsApp"), 5)
        time.sleep(3.5)
        ImageGrab.grab().save(folder / "both.png")
        shown._proc.stdin.close()
    app.kill()
    print("all right" if not wrong else f"{len(wrong)} wrong")
    return len(wrong)


if __name__ == "__main__":
    sys.exit(main())
