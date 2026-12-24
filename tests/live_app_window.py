"""Check Jarvis's own window on a real computer: python tests/live_app_window.py [pictures folder]

It opens his window with nothing behind it but the page (no model, no microphone, no sound), fills the screen, leaves that, minimises it and
brings it back, and does it again with a window that fills the screen standing in for a game. On a Mac it first builds the app, in a
scratch folder. On Windows it also makes the two shortcuts, in a scratch folder. It takes about a minute, and moves nothing of yours.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image

from jarvis import app_icon
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.hud.window import AppWindow

WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
FULL = ("import ctypes, sys; sys.platform == 'win32' and ctypes.windll.shcore.SetProcessDpiAwareness(2); import tkinter as t; r=t.Tk(); r.title('Stand-in game'); r.configure(bg='#305030');"
        "r.overrideredirect(True); r.geometry(f'{r.winfo_screenwidth()}x{r.winfo_screenheight()}+0+0'); r.after(300, r.focus_force);"
        "r.after(40000, r.destroy); r.mainloop()")
LSREGISTER = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
# A Mac puts tkinter's a few dots off the edge, which no game is.
MAC_FULL = ("import AppKit as A; a=A.NSApplication.sharedApplication(); a.setActivationPolicy_(0); w=A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(A.NSScreen.mainScreen().frame(), 0, 2, False);"
            "w.setBackgroundColor_(A.NSColor.darkGrayColor()); w.makeKeyAndOrderFront_(None); a.setPresentationOptions_(10); a.activateIgnoringOtherApps_(True);"
            "A.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(40, False, lambda t: a.terminate_(None)); a.run()")  # 10: no Dock, no menu bar
wrong, pictures = [], Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None


def check(what, ok):
    print("ok   " if ok else "WRONG", what, flush=True)
    if not ok:
        wrong.append(what)


def until(what, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.05)
    return False


def keep(name):
    if not pictures:
        return
    pictures.mkdir(parents=True, exist_ok=True)
    if MAC:
        subprocess.run(["screencapture", "-x", str(pictures / f"{name}.png")])
    else:
        from PIL import ImageGrab

        ImageGrab.grab(xdisplay=os.environ.get("DISPLAY")).save(pictures / f"{name}.png")


def screen_and_window(w: AppWindow):
    """(the main screen's rect, his window's), or None for his if he has none that can be seen."""
    if WIN:
        import ctypes
        from ctypes import wintypes

        from jarvis.hud import app_windows

        u = ctypes.WinDLL("user32")
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        u.GetWindowRect.argtypes, u.IsIconic.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)], [wintypes.HWND]
        hwnd, r = app_windows.find(w.folder), wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r))
        return (0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1)), None if not hwnd or u.IsIconic(hwnd) else (r.left, r.top, r.right, r.bottom)
    if MAC:
        from jarvis.mac import native

        him = next((tuple(x["rect"]) for x in native.on_screen() if x["app"] == "Jarvis"), None)
        return tuple(next(s["full"] for s in native.screens() if s["main"])), him
    with __import__("jarvis.hud.window", fromlist=["_Browser"])._Browser(w.folder) as b:
        at = b.window(w.url)["bounds"]
    return (0, 0, 1600, 900), None if at["windowState"] == "minimized" else (at["left"], at["top"], at["left"] + at["width"], at["top"] + at["height"])


def filling(w):
    screen, him = screen_and_window(w)
    return bool(him) and him[0] <= screen[0] and him[1] <= screen[1] and him[2] >= screen[2] and him[3] >= screen[3]


def main():
    scratch = Path(tempfile.mkdtemp(prefix="jarvis-window-"))
    if MAC:
        os.environ["JARVIS_APP"] = str(scratch / "Applications/Jarvis.app")
        # The app looks for him in the folder it was made for. In a test nothing may be started from it, so there it has a stand-in to start.
        began = time.monotonic()
        print("     ", *app_icon.install())
        check(f"the app was built, in {time.monotonic() - began:.0f} s", app_icon.mac_app() is not None)
    if WIN:
        places = [scratch / "Desktop/Jarvis.lnk", scratch / "Start/Jarvis.lnk"]
        app_icon._windows(False, False, ROOT, places)
        import pythoncom

        pythoncom.CoInitialize()  # making them closed it again
        print("     ", *(app_icon._starts(p) for p in places))
        check("the shortcuts start him", all(app_icon._same(app_icon._starts(p), ROOT / "run_jarvis.bat") for p in places))
    cfg = load_config()
    cfg.raw["hud"] = {**(cfg.raw.get("hud") or {}), "entrance": False, "sounds": False, "weather": False}
    cfg.codex["workspace"] = str(ROOT / "workspace") if MAC else str(scratch / "workspace")  # the Mac app reads it there
    hud = Hud(cfg, port=0)
    if not (WIN or MAC):
        hud.window.browsers = lambda: [Path(os.environ["JARVIS_TEST_BROWSER"])]
    w = hud.window
    game = None
    try:
        began = time.monotonic()
        hud.start(open_window=True)
        hud.bus.publish("state", state="standby")
        check("his window opens", until(hud.bus.watched, 40))
        check(f"and fills the screen, after {time.monotonic() - began:.1f} s", until(lambda: w.full and filling(w), 20))
        check("his page knows", until(lambda: w.info() == {"can": True, "full": True}))
        time.sleep(4)
        keep("full")
        check("he knows that the window in front is his", w.in_front())
        check("and doesn't take himself for a game", not w.covered())
        print("     ", hud.stage.command("leave full screen"))
        check("asked to, he leaves full screen", until(lambda: not w.full and not filling(w)))
        time.sleep(1.5)
        keep("window")
        print("     ", hud.stage.command("go full screen"))
        check("and fills it again", until(lambda: w.full and filling(w)))
        check("he hides", hud.stage.command("hide yourself") == "Out of the way." and until(lambda: screen_and_window(w)[1] is None))
        time.sleep(1)
        check("he knows he is minimised", hud.floating.minimised())
        keep("minimised")
        check("he comes back, still filling the screen", hud.stage.command("show yourself") == "Here I am." and until(lambda: filling(w), 6))
        time.sleep(1)
        if WIN:
            press_f11()
            check("F11 leaves full screen, and he knows", until(lambda: not w.full and not filling(w)))
            press_f11()
            check("F11 fills it again", until(lambda: w.full and filling(w)))
            time.sleep(1)
        if MAC and not may_press():
            print("      (this program may not press keys on this Mac, so Escape is left out)")
            hud.stage.command("leave full screen")
        else:
            press_escape()
        check("Escape leaves full screen" if not MAC or may_press() else "he leaves it again", until(lambda: not w.full and not filling(w)))
        time.sleep(1)

        # Opened afresh with a game on.
        close(w)
        check("his window closes", until(lambda: not hud.bus.watched(), 40))
        if not (WIN or MAC):
            return
        game = subprocess.Popen([sys.executable, "-c", MAC_FULL if MAC else FULL])
        time.sleep(3)
        if w.covered():
            hud.reopen()
            time.sleep(6)
            keep("game")
            check("but nothing of him covers it", screen_and_window(w)[1] is None and not w.full)
            check("and it still has the screen", w.covered())
            check("and he is still there", w.by_app or not MAC)
            game.terminate()
            check("once it is over, his window opens" + ("" if MAC else ", minimised"), until(hud.bus.watched, 40) and until(lambda: w.due and not screen_and_window(w)[1], 10))
            time.sleep(3)
            keep("game-over")
            check("and stays out of the way", w.mine() and w.due and screen_and_window(w)[1] is None)
            hud.stage.command("show yourself")
            check("looked at afterwards, he fills the screen", until(lambda: w.full and filling(w)))
        else:
            check("the stand-in game fills the screen", False)
        time.sleep(1)
        keep("after")
        close(w)
        if WIN:  # his window as it was before: in the user's own browser
            from jarvis.hud import app_windows, browsers

            until(lambda: not hud.bus.watched(), 40)
            subprocess.Popen([str(browsers()[0]), f"--app={w.url}", "--no-first-run"])
            check("a window of the old kind opens", until(hud.bus.watched, 40) and not w.mine())
            time.sleep(3)
            hud._open_unless_back(w.url)
            check("his own takes its place, filling the screen", until(lambda: w.full and filling(w), 20))
            check("and the old one is gone", until(lambda: len(app_windows.titled("Jarvis")) == 1))
            print("     ", [(h, app_windows._his(app_windows._user(), h, w.folder)) for h in app_windows.titled("Jarvis")], "his:", app_windows.find(w.folder))
            time.sleep(4)
            keep("swapped")
            close(w)
    finally:
        if game:
            game.terminate()
        if MAC:
            close(w)
        hud.stop()
        if MAC:
            time.sleep(2)
            subprocess.run([LSREGISTER, "-u", os.environ["JARVIS_APP"]], capture_output=True)
            shutil.rmtree(scratch, ignore_errors=True)


def press_f11():
    from jarvis.actions.pc import WindowsPC

    WindowsPC().press("f11")


def press_escape():
    if WIN:
        from jarvis.actions.pc import WindowsPC

        WindowsPC().press("esc")
    elif MAC:
        from jarvis.mac import native

        native.press(["esc"])
    else:
        subprocess.run(["xdotool", "key", "Escape"])


def may_press() -> bool:
    from jarvis.mac import native

    return native.may_control()


def close(w):
    if MAC:  # only the one made for this test, by where it is: the user's own Jarvis has the same name. Asked this way macOS has no question
        from AppKit import NSRunningApplication

        name = Path(os.environ["JARVIS_APP"]).parent.parent.name  # the scratch folder's, which nothing else has
        for pid in subprocess.run(["pgrep", "-f", name], capture_output=True, text=True).stdout.split():
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(pid))
            if app:
                app.terminate()
    else:
        from jarvis.hud.window import _Browser

        with _Browser(w.folder) as b:
            b.ask("Browser.close")


if __name__ == "__main__":
    main()
    print(f"\n{len(wrong)} wrong" if wrong else "\nAll as it should be")
    sys.exit(bool(wrong))
