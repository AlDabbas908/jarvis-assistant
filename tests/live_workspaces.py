"""Moves real windows about on this PC, to check what the stand-ins can't: borders, scaling, two screens, reading addresses.

    .venv\\Scripts\\python tests\\live_workspaces.py            its own test windows only; yours are left alone
    .venv\\Scripts\\python tests\\live_workspaces.py --look     just lists the screens and windows it sees
    .venv\\Scripts\\python tests\\live_workspaces.py --himself  moves a stand-in for Jarvis's own display; the real one stays put

About 30 seconds. It won't run while a game is on.
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.actions.windows import Desktop, fills, is_display, screen_of  # noqa: E402
from jarvis.games import running_game  # noqa: E402
from jarvis.own_chrome import _chrome  # noqa: E402
from jarvis.workspaces import Workspaces, called, share_of  # noqa: E402

NAMES = ["Jtest Apple", "Jtest Banana", "Jtest Cherry"]
SHOW = ("import tkinter as t,sys,ctypes;sys.argv[3]=='110' or ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4));r=t.Tk();r.title(sys.argv[1]);r.geometry('500x400+%s+%s'%(sys.argv[2],sys.argv[3]));r.after(120000,r.destroy);r.mainloop()")
# (the second one is an older kind of program, which leaves scaling to Windows)
bad = []


class Mine(Desktop):
    """Sees only the test's own windows, so the user's can't be moved."""
    def windows(self, own=False):
        return [w for w in super().windows(own) if w.title.startswith("Jtest") or own is not False and is_display(w.title) and w.id not in self.not_mine]

    not_mine: set = set()  # the real display of a Jarvis that is running

    def front(self):
        return next((w.id for w in self.windows() if not w.minimised), 0)


def check(what, ok, seen=""):
    print(f"{'ok  ' if ok else 'BAD '} {what} {seen}")
    if not ok:
        bad.append(what)


def himself(pc):
    folder = Path(tempfile.mkdtemp(prefix="jarvis-live-"))
    page = folder / "page.html"
    page.write_text("<title>Jarvis</title><body style='background:#000;color:#fc6;font:40px sans-serif'>Test: a stand-in for Jarvis", encoding="utf-8")
    import win32gui

    desk = Mine(pc)
    desk.not_mine = {w.id for w in Desktop(pc).windows(own=True)}
    before = Desktop(pc).snapshot()
    ws = Workspaces(desk, pc, file=folder / "layouts.json")
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")  # what his display opens in
    browser = subprocess.Popen([str(edge) if edge.exists() else _chrome(), f"--user-data-dir={folder / 'browser'}", "--no-first-run", "--no-default-browser-check",
                                "--window-size=900,700", "--window-position=80,80", f"--app={page.as_uri()}"])
    try:
        for _ in range(40):
            time.sleep(0.25)
            if desk.own():
                break
        time.sleep(1)
        screens = desk.screens()
        main_, tv = next(s for s in screens if s.main), desk_tv(ws, screens)

        def say(text, screen, extra=lambda w: True):
            t = time.time()
            said = ws.do(ws.understand(text))
            took = time.time() - t
            time.sleep(0.4)
            w = desk.own()
            check(f'"{text}" -> {said} ({took:.2f} s)', screen_of(w, screens) is screen and extra(w), w.rect)

        say("move your tab to the TV", tv)
        say("move yourself to my main screen", main_)
        say("move your own tab to the Samsung TV", tv)
        say("put yourself on the left of my main screen", main_)
        desk.use(desk.own().id)
        time.sleep(0.5)
        if win32gui.GetForegroundWindow() == desk.own().id:  # the key must go nowhere else
            pc.press("f11")
            time.sleep(1)
        check("the stand-in is in full screen", fills(desk.own(), main_), desk.own().rect)
        say("move yourself to the TV", tv, lambda w: fills(w, tv))
        say("move yourself to my main screen", main_, lambda w: fills(w, main_))
        say("put my windows back", tv, lambda w: fills(w, tv))
        mine = desk.own().id
        after = {i: seen for i, _, seen in Desktop(pc).snapshot()}
        check("your windows didn't move", all(after.get(i, seen) == seen for i, _, seen in before if i != mine))
    finally:
        subprocess.run(["taskkill", "/PID", str(browser.pid)], capture_output=True)
    print("\nAll right." if not bad else f"\n{len(bad)} wrong: {bad}")


def desk_tv(ws, screens):
    return ws._pick("tv", screens[0], screens)


def main():
    pc = WindowsPC()
    if "--look" in sys.argv:
        d = Desktop(pc)
        for s in d.screens():
            print(s)
        print("Jarvis himself:", d.own())
        for w in d.windows():
            print(called(w), w.exe, w.rect, "minimised" if w.minimised else "maximised" if w.maximised else "")
        return
    if running_game():
        sys.exit("A game is running, so not now.")
    if "--himself" in sys.argv:
        return himself(pc)
    folder = Path(tempfile.mkdtemp(prefix="jarvis-live-"))
    desk = Mine(pc)
    ws = Workspaces(desk, pc, file=folder / "layouts.json")
    shown = [subprocess.Popen([sys.executable, "-c", SHOW, n, str(60 + 50 * i), str(60 + 50 * i)]) for i, n in enumerate(NAMES)]
    browser = subprocess.Popen([_chrome(), f"--user-data-dir={folder / 'browser'}", "--no-first-run", "--no-default-browser-check", "--new-window",
                                "--window-size=900,700", "https://example.com/"])
    before = Desktop(pc).snapshot()
    try:
        for _ in range(40):
            time.sleep(0.25)
            if len(desk.windows()) == 3:
                break
        screens = desk.screens()
        two = len(screens) > 1
        get = lambda n: next(w for w in desk.windows() if w.title == n)

        def say(text):
            want = ws.understand(text)
            t = time.time()
            said = ws.do(want) if want else "NOT UNDERSTOOD"
            time.sleep(0.3)
            print(f"     \"{text}\" -> {said} ({time.time() - t - 0.3:.2f} s)")
            return said

        def at(n, screen, part):
            w = get(n)
            got = share_of(screen.work, w.rect)
            return screen_of(w, screens) is screen and all(abs(a - b) < .004 for a, b in zip(got, part)), f"{w.rect}"

        main_ = next(s for s in screens if s.main)
        say("put Jtest Apple on the left and Jtest Banana on the right")
        check("left half, edge to edge", *at(NAMES[0], main_, (0, 0, .5, 1)))
        check("right half", *at(NAMES[1], main_, (.5, 0, 1, 1)))
        if two:
            other = next(s for s in screens if not s.main)
            say("put Jtest Apple on my other screen")
            check("same half of the other screen, whatever its scaling", *at(NAMES[0], other, (0, 0, .5, 1)))
            say("maximise Jtest Apple")
            check("maximised there", get(NAMES[0]).maximised and screen_of(get(NAMES[0]), screens) is other, get(NAMES[0]).rect)
            say("put Jtest Apple on my other screen")
            check("still maximised on the main one", get(NAMES[0]).maximised and screen_of(get(NAMES[0]), screens) is main_, get(NAMES[0]).rect)
            say("put my windows back")
            check("back on the other screen, maximised", get(NAMES[0]).maximised and screen_of(get(NAMES[0]), screens) is other, get(NAMES[0]).rect)
            say("put Jtest Apple and Jtest Cherry side by side on my other screen")
            check("side by side there", *at(NAMES[2], other, (.5, 0, 1, 1)))
        say("save this layout as test")
        was = {n: get(n).rect for n in NAMES}
        say("put Jtest Apple and Jtest Cherry side by side on my main screen")
        say("minimise Jtest Banana")
        check("minimised", get(NAMES[1]).minimised)
        say("test layout")
        check("layout is back to the pixel", all(max(abs(a - b) for a, b in zip(get(n).rect, was[n])) <= 2 for n in NAMES), {n: get(n).rect for n in NAMES})
        say("clean up my windows")
        check("tidied", sum(not w.minimised for w in desk.windows()) >= 2)
        web = [w for w in Desktop(pc).windows() if w.title.startswith("Example Domain")]
        read = Desktop(pc).addresses(web)
        check("reads a page's address", list(read.values()) == ["https://example.com/"] or list(read.values()) == ["https://example.com"], read)
        after = {i: seen for i, _, seen in Desktop(pc).snapshot()}
        check("your windows didn't move", all(after.get(i, seen) == seen for i, _, seen in before if i not in {w.id for w in [*desk.windows(), *web]}))
    finally:
        for p in shown:
            p.kill()
        subprocess.run(["taskkill", "/PID", str(browser.pid)], capture_output=True)
    print("\nAll right." if not bad else f"\n{len(bad)} wrong: {bad}")


if __name__ == "__main__":
    main()
