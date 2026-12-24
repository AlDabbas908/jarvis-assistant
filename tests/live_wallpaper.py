"""Check Jarvis as the live wallpaper on a real Windows PC: python tests/live_wallpaper.py [pictures folder]

It starts his display's server on a port of its own, hangs him behind the desktop icons for about 40 seconds, and takes him down again. A
window stands in for the app being used; every other window is minimised for a while and brought back at the end. It presses no keys and
clicks nothing, and there is no sound. Don't run it while he is the wallpaper for real.
"""
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import psutil
from PIL import ImageChops, ImageGrab

from jarvis.config import load_config
from jarvis.hud import Hud, wall_windows as win
from jarvis.hud.wallpaper import Wallpaper, title

APP = ("import ctypes, sys; ctypes.windll.shcore.SetProcessDpiAwareness(2); import tkinter as t; r=t.Tk(); r.title('Stand-in app'); r.configure(bg='#e8e8e8');"
       "r.geometry('700x400+40+40'); r.after(200, r.focus_force); r.after(120000, r.destroy)\n"
       "def look():\n import os\n s=open(sys.argv[1]).read() if os.path.exists(sys.argv[1]) else ''\n"
       " if s and s!=r.state(): r.state(s)\n r.after(50, look)\n"
       "look(); r.mainloop()")
os.environ["JARVIS_FLOATING_SEEN"] = "1"


def until(what, seconds: float) -> bool:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        if what():
            return True
        time.sleep(0.02)
    return False


def main():
    wrong = []

    def check(what: str, ok):
        print("ok   " if ok else "WRONG", what, flush=True)
        if not ok:
            wrong.append(what)

    win.real_pixels()
    pictures = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    scratch = Path(tempfile.mkdtemp(prefix="jarvis-wall-"))
    grab = lambda: ImageGrab.grab().convert("RGB")
    differ = lambda a, b: sum(ImageChops.difference(a, b).convert("L").point(lambda v: 255 * (v > 12)).histogram()[255:]) / (a.width * a.height)

    def keep(name):
        if pictures:
            pictures.mkdir(parents=True, exist_ok=True)
            grab().save(pictures / f"{name}.jpg", quality=80)

    shell = lambda what: subprocess.run(["powershell", "-NoProfile", "-c", f"(New-Object -ComObject Shell.Application).{what}()"])
    shell("MinimizeAll")
    time.sleep(1.5)
    desk = grab()
    state = scratch / "state"
    app = subprocess.Popen([sys.executable, "-c", APP, str(state)])
    until(lambda: win.user.FindWindowW(None, "Stand-in app"), 5)
    time.sleep(1.5)
    front = win.in_front()
    check("the app is in front to begin with", front and win._title(front) == "Stand-in app")

    cfg = load_config()
    cfg.raw["hud"] = {**(cfg.raw.get("hud") or {}), "entrance": False, "wallpaper": False}
    cfg.codex["workspace"] = str(scratch / "workspace")
    hud = Hud(cfg, port=0)
    hud.start(open_window=False)
    hud.bus.publish("state", state="standby")
    playing = []
    wall = hud.wallpaper
    wall.game = lambda: bool(playing)
    away, done = [0.0, 0.0], threading.Event()

    def watch():  # how long the app was without the keyboard, in all and at one go
        gone = None
        while not done.wait(0.002):
            now = time.perf_counter()
            if win.in_front() != front:
                gone = gone or now
            elif gone:
                away[0], away[1], gone = away[0] + now - gone, max(away[1], now - gone), None
    threading.Thread(target=watch, daemon=True).start()
    threading.Thread(target=wall.run, daemon=True).start()
    began = time.perf_counter()
    print("     ", hud.stage.command("be my wallpaper"))
    screen = win.screens()[0]
    up = lambda: next(iter(wall._up.values()), None)
    check("he goes up", until(lambda: up() and win.hung(up(), win.place(), screen.full), 25))
    print(f"      after {time.perf_counter() - began:.1f} s, on {sys.getwindowsversion().build}, {screen}")
    check("his page has found him, and doesn't count as his display being open", until(lambda: hud.bus.wants("state"), 30) and not hud.bus.watched())
    time.sleep(3)  # he has taken shape
    done.set()
    print(f"      the app was without the keyboard for {away[0]:.2f} s, {away[1]:.2f} s at most at one go")
    check("the app has the keyboard again", win.in_front() == front)
    pid = win.owner(up())
    kin = [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]

    def used(seconds):
        def spent():
            total = 0.0
            for k in kin:
                try:
                    total += sum(k.cpu_times()[:2])
                except psutil.Error:  # one that has ended
                    pass
            return total
        start = spent()
        time.sleep(seconds)
        return 100 * (spent() - start) / seconds
    print(f"      processor while drawing: {used(3):.0f}% of one core; memory of its own: {sum(k.memory_full_info().uss for k in kin) / 1e6:.0f} MB")

    state.write_text("zoomed")
    check("covered by a window that fills the screen, he stops", until(lambda: not wall.drawing(1), 6))
    check("and nobody listens to the music for him", not hud.bus.wants("music"))
    time.sleep(1)
    print(f"      processor while covered: {used(3):.0f}% of one core")
    state.write_text("iconic")
    check("in sight again, he goes on", until(lambda: wall.drawing(1), 6))
    time.sleep(1)
    one = grab()
    time.sleep(2)
    animated = ctypes.c_int()
    win.user.SystemParametersInfoW(0x1042, 0, ctypes.byref(animated), 0)
    moved = differ(one, grab())
    check(f"he is on the desktop ({differ(desk, one):.0%} of it)", differ(desk, one) > 0.3)
    check(f"he moves ({moved:.1%} of it)" if animated.value else "he keeps still, as Windows is set to show no animations", (moved > 0.005) == bool(animated.value))
    playing.append("a game")
    check("in a game he stops", until(lambda: not wall.drawing(1), 6))
    time.sleep(1)
    one = grab().crop((0, 0, screen.work[2], screen.work[3]))
    time.sleep(1)
    check("nothing of him moves then", differ(one, grab().crop((0, 0, screen.work[2], screen.work[3]))) < 0.0005)
    playing.clear()
    time.sleep(1)

    small = hud.floating
    small.minimised, small.covered = lambda: True, lambda: False
    hud.bus.publish("mic", mode="open")
    began = time.perf_counter()
    small.look()
    orb = lambda: any(win._class(h) == "JarvisFloating" and win.user.IsWindowVisible(h) for h in win._top_windows())
    check("the small Jarvis still floats over it", until(orb, 45))
    print(f"      after {time.perf_counter() - began:.1f} s")
    time.sleep(2)
    check("which doesn't count as covering him", wall.drawing(1))
    keep("listening")
    hud.bus.publish("mic", mode="wake")
    small.on = False
    small.look()
    time.sleep(2)
    keep("desktop")

    again = Wallpaper(hud.bus, scratch / "workspace" / "wallpaper", lambda: hud.url, browsers=lambda: 1 / 0)
    again.windows = win
    was = up()
    again.look()
    check("after a restart he remembers, and takes the same window", again.on and list(again._up.values()) == [was])
    print("     ", hud.stage.command("stop being my wallpaper"))
    check("he goes when told to", until(lambda: not win.find(title(1)), 6))
    check("and so does his browser", until(lambda: not psutil.pid_exists(pid), 10))
    time.sleep(1.5)
    left = differ(desk, grab())
    check(f"the desktop is as it was ({left:.1%} differs)", left < 0.02)
    keep("afterwards")
    app.kill()
    shell("UndoMinimizeALL")
    print("all right" if not wrong else f"{len(wrong)} wrong")
    return len(wrong)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
