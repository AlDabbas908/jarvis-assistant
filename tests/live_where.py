""" "Where was I?" with real windows: a browser with two tabs, a private window, a text file and a folder, closed and brought back.

    python tests\\live_where.py

It opens and closes windows of its own, in a browser profile of its own, for about a minute. Run it on a spare computer, or
when nobody needs the screen: it goes by what is in front.
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import win32con  # noqa: E402
import win32gui  # noqa: E402

from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.actions.windows import Desktop  # noqa: E402
from jarvis.files import File  # noqa: E402
from jarvis.own_chrome import _chrome  # noqa: E402
from jarvis.whats_open import Eyes, OfficePlace, WhatsOpen  # noqa: E402
from jarvis.workspaces import Workspaces  # noqa: E402

ONE, TWO, SECRET = "https://example.com/", "https://www.iana.org/help/example-domains", "https://www.iana.org/about"
bad = []


def check(what, ok, seen=""):
    print(f"{'ok  ' if ok else 'BAD '} {what} {seen}")
    if not ok:
        bad.append(what)


class Mine(Desktop):
    """Opens pages in the test's own browser, and sees only windows that weren't there before."""
    others: set = set()
    asked_for: list = []

    def windows(self, own=False):
        return [w for w in super().windows(own) if w.id not in self.others]

    def open_sites(self, urls, profile="", exe=""):
        self.asked_for.append((list(urls), profile, Path(exe).name))
        subprocess.Popen([*browser, "--new-window", *urls])


folder = Path(tempfile.mkdtemp(prefix="Jtest papers "))
paper = folder / "Jtest worksheet.txt"
paper.write_text("nothing much")
browser = [_chrome(), f"--user-data-dir={tempfile.mkdtemp(prefix='jtest')}", "--no-first-run", "--no-default-browser-check", "--profile-directory=Profile 4"]
pc = WindowsPC()
desk = Mine(pc)
Mine.others = {w.id for w in Desktop(pc).windows()}
now = [1_800_000_000.0]
booted = [1.0]
files = SimpleNamespace(index=SimpleNamespace(files=lambda: [File(str(paper), 0, 0)]))


def watcher():
    return WhatsOpen(Eyes(desk, files, OfficePlace()), file=folder / "open.json", clock=lambda: now[0], booted=lambda: booted[0])


def wait(title, seconds=20):
    for _ in range(seconds * 4):
        w = next((w for w in desk.windows() if title in w.title), None)
        if w:
            time.sleep(1)
            return w
        time.sleep(0.25)
    raise SystemExit(f"{title} never opened: {[w.title for w in desk.windows()]}")


def work(w, looks=4):
    desk.use(w.id)
    time.sleep(0.5)
    took = 0.0
    for _ in range(looks):
        now[0] += 20
        t = time.time()
        watch.look()
        took = max(took, time.time() - t)
    return took


def close_all():
    for w in desk.windows():
        win32gui.PostMessage(w.id, win32con.WM_CLOSE, 0, 0)
    time.sleep(2)


watch = watcher()
ws = Workspaces(desk, pc)
ws.whats_open = watch
subprocess.Popen([*browser, "--new-window", ONE, TWO])
chrome = wait("Example Domain")
time.sleep(3)
desk.place(chrome.id, (40, 40, 700, 600))
took = work(chrome)
page = desk.page(chrome)
print(page)
check("sees the page, its tabs and its profile", page and page.title == "Example Domain" and len(page.tabs) == 2 and page.profile == "Profile 4")
check("a look is quick", took < 1, f"{took:.2f} s")
win32gui.SetForegroundWindow(chrome.id)
subprocess.run(["powershell", "-c", "(New-Object -ComObject WScript.Shell).SendKeys('^{TAB}')"])
time.sleep(1.5)
work(next(w for w in desk.windows() if w.id == chrome.id))
subprocess.Popen([*browser, "--incognito", SECRET])
hidden = next((w for _ in range(60) if not time.sleep(0.25) for w in desk.windows() if w.exe == "chrome.exe" and w.id != chrome.id), None)
time.sleep(3)
hidden = next(w for w in desk.windows() if w.id == hidden.id)
check("knows a private window, though its title doesn't say", desk.is_private(hidden) and desk.page(hidden) is None and "ncognito" not in hidden.title, hidden.title)
check("and an ordinary one", not desk.is_private(chrome))
work(hidden)
pc._start(str(folder))
work(wait(folder.name))
pc._start(str(paper))
work(wait("Jtest worksheet"))
things = [(e["kind"], e["name"]) for e in watch.sessions[-1]["things"]]
print(things)
check("noted both tabs, the folder and the file", [k for k, _ in things] == ["page", "page", "folder", "file"])
check("nothing private is on the disk", (watch.close(), "iana.org/about" not in (folder / "open.json").read_text(encoding="utf-8"))[1])
close_all()
check("all closed", not desk.windows(), [w.title for w in desk.windows()])

now[0] += 8 * 3600
booted[0] = 50000.0
watch = ws.whats_open = watcher()  # Jarvis started again
said = ws.do(ws.understand("where was I?"))
print(said)
titles = [w.title for w in desk.windows()]
check("the file, the folder and the pages are back", any("Jtest worksheet" in t for t in titles) and any(folder.name in t for t in titles) and
      len(Mine.asked_for) == 1 and ["example-domains" in u or "help" in u for u in Mine.asked_for[0][0]] == [True, False] and Mine.asked_for[0][1:] == ("Profile 4", "chrome.exe"), (titles, Mine.asked_for))
again = next(w for w in desk.windows() if w.exe == "chrome.exe")
check("the browser is where it was", all(abs(a - b) <= 3 for a, b in zip(again.rect, (40, 40, 700, 600))), again.rect)
check("the last thing used is in front", "Jtest worksheet" in next(w for w in desk.windows() if w.id == desk.front()).title)
said = ws.do(ws.understand("where was I?"))
print(said)
check("asked again, nothing opens twice", len(desk.windows()) == 3 and len(Mine.asked_for) == 1, [w.title for w in desk.windows()])
close_all()
sys.exit(f"{len(bad)} wrong" if bad else 0)
