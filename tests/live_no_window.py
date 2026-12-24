"""Start him by his icon on a real Windows PC or Mac, and see that no terminal stays in sight.

    python tests/live_no_window.py [pictures folder]

It makes a copy of him in a temporary folder with a stand-in for all he does, so this Jarvis isn't touched, nothing is said and no model is
asked. For a computer nobody is using: his small window and the message about an error open for some seconds each. About a minute.
It needs a Python with PyYAML, and on a Mac pyobjc-framework-Quartz, as his own has.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIN = sys.platform == "win32"
PICTURES = Path(sys.argv[1]).resolve() if sys.argv[1:] else None
failed = []

# What he does here, by the word in the file "does". He starts a console program with no flags, as many parts of him do.
HIM = '''
import http.server, os, subprocess, sys, threading, time
from pathlib import Path
from . import supervisor
from .updates import mark

class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"state": "standby"}')
    def do_POST(self):
        Path("asked").touch(); self.do_GET()
    def log_message(self, *a): pass

def main():
    does = Path("does").read_text().strip()
    print("Starting \\u2713 \\u0645\\u0631\\u062d\\u0628\\u0627")
    if does == "error":
        raise ValueError("no such voice")
    if does == "slow":
        for n in range(1, 200):
            print(f"\\rDownloading his voice: {n}%", end="")
            time.sleep(0.5)
    threading.Thread(target=http.server.HTTPServer(("127.0.0.1", PORT), Page).serve_forever, daemon=True).start()
    if os.name == "nt":
        subprocess.Popen(["ping", "-n", "6", "127.0.0.1"], stdout=subprocess.DEVNULL)
    else:
        from .mac.terminal import hide
        Path("hidden").write_text(str(hide()))
    Path("up").touch()
    while not Path("bye").exists():
        time.sleep(0.2)
    if does == "late error":
        raise ValueError("lost his voice")
    mark("left")
'''


def check(what: str, true):
    print(f"{'ok  ' if true else 'FAIL'} {what}", flush=True)
    if not true:
        failed.append(what)


def until(true, seconds: float):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := true():
            return got
        time.sleep(0.1)
    return true()


def copy_of_him(to: Path) -> Path:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    shutil.copytree(ROOT / "jarvis", to / "jarvis", ignore=shutil.ignore_patterns("__pycache__"))
    (to / "jarvis/main.py").write_text(HIM.replace("PORT", str(port)), encoding="utf-8")
    text = (ROOT / "config.yaml").read_text(encoding="utf-8")
    import yaml

    cfg = yaml.safe_load(text)
    cfg["hud"]["port"] = port
    (to / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    shutil.copy(ROOT / "run_jarvis.bat", to)
    shutil.copy(ROOT / "run_jarvis.command", to)
    return to


def does(home: Path, what: str):
    for name in ("up", "bye", "asked", "hidden"):
        (home / name).unlink(missing_ok=True)
    (home / "does").write_text(what)


# ---------- Windows ----------
def windows() -> list[tuple[int, str, str]]:
    """Those that can be seen, minimised ones too: (window, its kind, its title)."""
    import ctypes
    import ctypes.wintypes
    from ctypes import wintypes as w

    u, got = ctypes.WinDLL("user32"), []
    kind, title = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)

    def one(hwnd, _):
        if u.IsWindowVisible(w.HWND(hwnd)):
            u.GetClassNameW(w.HWND(hwnd), kind, 200)
            u.GetWindowTextW(w.HWND(hwnd), title, 200)
            got.append((hwnd, kind.value, title.value))
        return True
    proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(one)
    u.EnumWindows(proc, 0)
    return got


def picture(name: str):
    if PICTURES:
        PICTURES.mkdir(parents=True, exist_ok=True)
        if WIN:
            from PIL import ImageGrab

            ImageGrab.grab().save(PICTURES / f"{name}.png")
        else:
            subprocess.run(["screencapture", "-x", str(PICTURES / f"{name}.png")])


def on_windows(home: Path):
    import ctypes
    import ctypes.wintypes

    u = ctypes.WinDLL("user32")
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", str(home / ".venv")], check=True)
    before = {x[0] for x in windows()}
    consoles = lambda: [x for x in windows() if x[0] not in before and x[1] in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS")]
    small = lambda: [x for x in windows() if x[0] not in before and x[1] == "TkTopLevel"]
    message = lambda: [x for x in windows() if x[0] not in before and x[1] == "#32770" and x[2] == "Jarvis"]

    def click():
        os.startfile(str(home / "run_jarvis.bat"), "open", "", str(home), 7)  # minimised, as his icon does

    def running() -> list[str]:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"Get-CimInstance Win32_Process | ? {{ $_.Name -like 'python*' -and $_.ExecutablePath -like '{home}*' }} | % {{ $_.Name }}"],
                             capture_output=True, text=True).stdout
        return out.split()

    def press(hwnd: int, where: int):
        """The first (0) or second (1) of the small window's buttons, with the mouse."""
        r = ctypes.wintypes.RECT()
        u.GetWindowRect(ctypes.wintypes.HWND(hwnd), ctypes.byref(r))
        u.SetForegroundWindow(ctypes.wintypes.HWND(hwnd))
        u.SetCursorPos(r.right - (70 if where else 180), r.bottom - 45)
        for what in (2, 4):
            u.mouse_event(what, 0, 0, 0, 0)

    does(home, "up")
    click()
    check("he starts", until((home / "up").exists, 30))
    time.sleep(1.5)
    check("no black window, his or of what he starts", not consoles())
    check("nor the small one", not small())
    click()
    check("a second click shows him", until((home / "asked").exists, 20))
    (home / "bye").touch()
    check("a goodbye ends all of him", until(lambda: not running(), 20))
    check("with no message", not message())

    does(home, "error")
    click()
    got = until(message, 30)
    time.sleep(0.5)
    picture("error")
    check("an error is told", got)
    if got:
        u.PostMessageW(ctypes.wintypes.HWND(got[0][0]), 0x111, 7, 0)  # No
    kept = home / "logs/why-he-stopped.txt"
    check("and kept", kept.is_file() and "ValueError: no such voice" in kept.read_text(encoding="utf-8"))
    check("and then he is gone", until(lambda: not running(), 20))

    does(home, "slow")
    click()
    got = until(small, 40)
    time.sleep(1)
    picture("starting")
    check("a slow start shows the small window", got)
    check("and no black one", not consoles())
    if got:
        press(got[0][0], 1)
        check("which can be hidden", until(lambda: not small(), 5))
        check("and he goes on", len(running()) > 0)
    click()  # as if he had hung
    got = until(small, 40)
    check("a second click brings it up again", got)
    if got:
        press(got[0][0], 0)
        check("and its other button ends the first one too", until(lambda: not running(), 30))
        check("with no message about an error", not message())
        picture("closed")


# ---------- a Mac ----------
def on_a_mac(home: Path):
    import venv

    venv.create(home / ".venv", system_site_packages=True, with_pip=False)
    import Quartz

    def seen() -> int:
        """Terminal's windows on the screen. Asked of macOS, which wants no permission for it."""
        all_ = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
        return sum(w["kCGWindowOwnerName"] == "Terminal" and w["kCGWindowLayer"] == 0 for w in all_)

    def click():
        subprocess.run(["open", "-g", "-a", "Terminal", str(home / "run_jarvis.command")], check=True)

    before = seen()
    does(home, "up")
    click()
    check("his window opens", until(lambda: seen() == before + 1, 30))
    check("he starts", until((home / "up").exists, 60))
    check("his window is out of sight", until(lambda: seen() == before, 10))
    time.sleep(3)
    check("and stays so", seen() == before)
    (home / "bye").touch()
    check("a goodbye ends all of him", until(lambda: subprocess.run(["pgrep", "-f", str(home)], capture_output=True).returncode, 20))
    time.sleep(3)
    check("and nothing is left on the screen", seen() == before)
    does(home, "error")
    click()
    check("an error is seen", until(lambda: seen() == before + 1, 40))
    time.sleep(4)
    check("and stays there to be read", seen() == before + 1)
    picture("mac-error")
    does(home, "late error")
    click()
    check("he starts again", until((home / "up").exists, 60))
    check("out of sight", until(lambda: seen() == before + 1, 10))
    (home / "bye").touch()
    check("an error once he is hidden brings the window back", until(lambda: seen() == before + 2, 20))
    picture("mac-late-error")


def main():
    with tempfile.TemporaryDirectory(prefix="jarvis-no-window-", ignore_cleanup_errors=True) as tmp:
        home = copy_of_him(Path(tmp).resolve() / "Jarvis")
        on_windows(home) if WIN else on_a_mac(home)
    print("\n" + (f"{len(failed)} wrong: {'; '.join(failed)}" if failed else "All right."))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
