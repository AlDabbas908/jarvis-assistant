"""Check the box with his answers over a game on a real Windows PC: python tests/live_captions.py [pictures folder]

A black window fills the screen for about 25 seconds in place of a game, and the mouse is clicked once in the middle of the box.
It checks that the box is above the game, takes neither the focus nor the click, is left out of screenshots, goes by itself, and
what it costs the processor. No model is called and there is no sound. With a folder, it saves what the box looks like.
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

from jarvis.hud.overlay import Overlay

GAME = ("import tkinter as t; r=t.Tk(); r.title('Stand-in game'); r.configure(bg='#203040');"
        "r.attributes('-fullscreen', True, '-topmost', True); r.bind('<Button-1>', lambda e: print('click', flush=True));"
        "r.after(200, r.focus_force); r.after(25000, r.destroy); r.mainloop()")
u = ctypes.WinDLL("user32")
u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u.FindWindowW.restype = u.GetForegroundWindow.restype = u.GetWindow.restype = ctypes.c_void_p
u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
u.IsWindowVisible.argtypes = [ctypes.c_void_p]
u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]


def above(a, b) -> bool:
    """Whether window a is somewhere over window b."""
    while b:
        b = u.GetWindow(b, 3)  # the one before it
        if b == a:
            return True
    return False


def main():
    wrong = []

    def check(what: str, ok):
        print("ok   " if ok else "WRONG", what)
        if not ok:
            wrong.append(what)

    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    game = subprocess.Popen([sys.executable, "-c", GAME], stdout=subprocess.PIPE, text=True)
    time.sleep(2)
    window = u.FindWindowW(None, "Stand-in game")
    check("the game is in front to begin with", u.GetForegroundWindow() == window)
    before, others, watching = ImageGrab.grab(), {}, threading.Event()

    since = time.perf_counter()

    def watch():  # even a moment without the focus can throw a game out of full screen
        while not watching.wait(0.001):
            if (front := u.GetForegroundWindow()) != window and front not in others:
                title, kind, pid = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80), wintypes.DWORD()
                u.GetWindowTextW(ctypes.c_void_p(front), title, 80)
                u.GetClassNameW(ctypes.c_void_p(front), kind, 80)
                u.GetWindowThreadProcessId(ctypes.c_void_p(front), ctypes.byref(pid))
                others[front] = f"{title.value} ({kind.value}, process {pid.value}) after {time.perf_counter() - since:.2f} s"
    threading.Thread(target=watch, daemon=True).start()
    print("      processes: game", game.pid, "this", os.getpid())
    box = Overlay([sys.executable, "-m", "jarvis.hud.captions"])
    began = time.perf_counter()
    message = {"heard": "how do I beat Hades?", "text": "Keep moving, sir, and save your call for his second half.", "for": 5, "place": "top right"}
    box._send(message)
    hwnd = None
    while time.perf_counter() - began < 6 and not (hwnd and u.IsWindowVisible(hwnd)):
        hwnd = u.FindWindowW(None, "Jarvis's answers")
        time.sleep(0.02)
    print(f"      up {time.perf_counter() - began:.2f} s after the first message")
    time.sleep(0.5)
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    print("      box:", (r.left, r.top, r.right, r.bottom), "screen:", before.size)
    check("the box is on the screen, above the game", u.IsWindowVisible(hwnd) and above(hwnd, window) and r.right <= before.width)
    check("the game still has the focus", u.GetForegroundWindow() == window)
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    check("it is left out of screenshots", not ImageChops.difference(before.convert("RGB"), ImageGrab.grab().convert("RGB")).crop((r.left, r.top, r.right, r.bottom)).getbbox())
    was = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(was))
    u.SetCursorPos(x, y)
    u.mouse_event(2, 0, 0, 0, 0)
    u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.3)
    u.SetCursorPos(was.x, was.y)
    check("the game still has the focus after a click", u.GetForegroundWindow() == window)
    p = psutil.Process(box._proc.pid)
    print("      box process", p.pid)
    kin = [p, *p.children(recursive=True)]  # in a venv, python.exe starts another
    used = lambda: sum(sum(k.cpu_times()[:2]) for k in kin)
    start = used()
    time.sleep(3)
    print(f"      processor: {100 * (used() - start) / 3:.1f}% of one core, memory: {sum(k.memory_info().rss for k in kin) / 1e6:.0f} MB")
    time.sleep(1.5)
    check("it goes by itself", not u.IsWindowVisible(hwnd))
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        shown = Overlay([sys.executable, "-m", "jarvis.hud.captions", "--in-pictures"])
        for name, m in {"answer": message, "waiting": {**message, "text": "...", "place": "bottom left"},
                        "arabic": {**message, "heard": "كم الساعة؟", "text": "الساعة التاسعة والنصف يا سيدي.", "place": "top left"}}.items():
            shown._send(m)
            time.sleep(1.5)
            ImageGrab.grab().save(folder / f"{name}.png")
        shown._proc.stdin.close()
    box._proc.stdin.close()
    check("its process ends", box._proc.wait(5) == 0)
    watching.set()
    check(f"the game had the focus every moment, as he started, showed it and ended {list(others.values()) or ''}", not others)
    said = game.communicate(timeout=20)[0].split("\n")
    check("the click went to the game", "click" in said)
    print("all right" if not wrong else f"{len(wrong)} wrong")
    return len(wrong)


if __name__ == "__main__":
    sys.exit(main())
