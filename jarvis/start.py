"""Starts Jarvis on Windows with no window for his text: pythonw -m jarvis.start, from run_jarvis.bat.

What he prints used to go to a black window that was there for as long as he was. Now it comes here, and only the last of it is kept, in
memory, as it has what was said to him in it. It is shown where it is needed:

- he takes long to start, as he does when he downloads something: a small window with what he is doing, and a button to close him. It is also
  what a second click on his icon brings up if he has hung, and the button then closes the one that has
- he stops because of an error: a message with what it was, and the whole of it in logs/why-he-stopped.txt

He still has a console, one without a window. So the programs he starts, which use his, open no black windows either. Where the keyboard is how
he is used (typing, press Enter to talk, or no screen of his own) he gets a window as before.

For a Mac see mac/terminal.py. Only Python's standard library and supervisor.py are loaded before he is started.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from . import supervisor

ROOT = Path(__file__).resolve().parent.parent
SLOW = 10           # seconds before the small window comes. Most starts are over by then
LINES = 200
SLOW_WITH_COMPUTER = 180  # when it was the computer that started him: everything is slow then, and nobody is waiting
CUT_OFF = (0xC000013A, 0x40010004)  # Ctrl+C, and Windows ending him as the PC shuts down
WITH_COMPUTER = "--with-computer"   # from the shortcut in Windows' Startup folder (with_computer.py)
_NOISE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Tail:
    """The last of what he printed."""

    def __init__(self):
        self.lines: deque[str] = deque(maxlen=LINES)
        self._open = ""  # the line he is still at

    def read(self, pipe):
        """Until he is gone. It must go on whatever comes, or he would stand still as soon as the pipe is full."""
        for got in iter(lambda: pipe.read1(4096), b""):
            self.add(got.decode("utf-8", "replace"))

    def add(self, text: str):
        *whole, rest = re.split(r"\r\n|\n|\r(?!$)", self._open + _NOISE.sub("", text))  # a download draws its bar over and over, after a \r
        self.lines.extend(x.rstrip()[:2000] for x in whole if x.strip())
        self._open = rest[-2000:]

    def text(self) -> list[str]:
        return [*self.lines, *([self._open.rstrip()] if self._open.strip() else [])]

    def last(self) -> str:
        return next(iter(self.text()[-1:]), "")


def why(lines: list[str], code: int, was_up: bool, crashed: bool = False) -> str:
    """Once he is up, only main can say he crashed. A traceback from a background thread may be followed by a conversation."""
    before = max((n for n, x in enumerate(lines) if x.startswith(supervisor.CAME_BACK)), default=-1)
    lines = lines[before + 1:]  # an earlier error would bring along all that was said since
    at = max((n for n, x in enumerate(lines) if x.startswith("Traceback (most recent call last)")), default=None)
    if at is not None and (crashed or not was_up):  # before he was up nothing was said to him, and it is why he can't start
        return "\n".join(lines[at:])
    if lines and not was_up:
        return "\n".join(lines[-15:])
    often = [x for x in lines[-3:] if x.startswith(supervisor.STAYS_CLOSED)]
    return "\n".join([f"He was gone without a word (code {code}).", *often])


def short(reason: str) -> str:
    lines = reason.splitlines()
    if not reason.startswith("Traceback"):
        return "\n".join(lines[-3:])[-400:]
    often = len(lines) > 1 and lines[-1].startswith(supervisor.STAYS_CLOSED)
    return "\n".join(lines[-2:] if often else lines[-1:])[-400:]


def settings() -> tuple[str, bool, Path]:
    """What he is called, whether he needs a window to be typed to in, and where his logs go."""
    from .config import load_config

    try:
        cfg = load_config()
        typed = cfg.voice.get("input_mode", "wakeword") != "wakeword" or not (cfg.raw.get("hud") or {}).get("enabled", True)
        return cfg.raw["known_as"], typed, cfg.path(str((cfg.raw.get("debug_log") or {}).get("folder") or "./logs"))
    except Exception:  # he will say himself what is wrong with them
        return "Jarvis", False, ROOT / "logs"


def _end(pid: int):
    """With everything he started."""
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def closed_file(root: Path = ROOT) -> Path:
    """There when he was ended with the button, for the one of these that started him: that was no error."""
    return supervisor.folder(root) / "closed"


def _his(pid: int, root: Path) -> bool:
    """Whether that number is still a Jarvis. Version 1.0.0 doesn't note its own, so it may be from long ago and somebody else's by now."""
    try:
        import psutil

        process = psutil.Process(pid)
        args = process.cmdline()[1:]
        if sys.platform == "win32":
            # An old PID can now be another copy, or even an editor with a Jarvis file open.
            return (args[:2] == ["-m", "jarvis"] and Path(process.cwd()).samefile(root)
                    and not any(a.split("=")[0] in (*supervisor.JUST_LOOKING, "--config", "--no-hud") for a in args[2:]))
        return any("jarvis" in x for x in args)
    except Exception:  # gone, or not ours to look at
        return False


def close(child: subprocess.Popen, root: Path = ROOT, end=_end):
    """The one started here, and one from before that has hung, which this one was waiting for."""
    end(child.pid)
    child.wait()
    if not supervisor._alone(root) and not supervisor.changing(root):  # so somebody holds the mark. Cut off while he updates, the new version would count as bad
        try:
            pid = int(supervisor.pid_file(root).read_text())
        except (OSError, ValueError):
            return
        if not _his(pid, root):
            return
        closed_file(root).touch()
        end(pid)


class Starting:
    """The small window. It goes by itself once he is up, and on closing it he carries on."""

    def __init__(self, name: str, tail: Tail, over, stop):
        import tkinter as tk

        self.tail, self.over = tail, over
        dark, gold, cream = "#04060b", "#f7b548", "#f6ecdc"
        self.w = w = tk.Tk()
        w.withdraw()
        w.title(name)
        try:
            import ctypes

            from .app_icon import APP_ID

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)  # his in the taskbar too, and not Python's
            w.iconbitmap(str(ROOT / "jarvis/hud/static/icon/jarvis.ico"))
        except (tk.TclError, OSError):
            pass
        w.configure(bg=dark, padx=28, pady=22)
        w.resizable(False, False)
        tk.Label(w, text=f"{name} is on his way", bg=dark, fg=gold, font=("Segoe UI Semibold", 15)).pack(anchor="w")
        self.says = tk.Label(w, bg=dark, fg=cream, font=("Segoe UI", 10), width=56, height=3, wraplength=430, justify="left", anchor="nw")
        self.says.pack(anchor="w", pady=(8, 14))
        row = tk.Frame(w, bg=dark)
        row.pack(anchor="e")
        for text, does in ((f"Close {name}", stop), ("Hide this", w.destroy)):
            tk.Button(row, text=text, command=does, bg="#1a1710", fg=cream, activebackground="#2c2414", activeforeground=cream, relief="flat", padx=14, pady=5,
                      font=("Segoe UI", 10)).pack(side="left", padx=(8, 0))
        self._look()
        w.update_idletasks()
        w.geometry(f"+{(w.winfo_screenwidth() - w.winfo_reqwidth()) // 2}+{(w.winfo_screenheight() - w.winfo_reqheight()) // 2}")
        w.deiconify()

    def _look(self):
        if self.over():
            return self.w.destroy()
        said = self.tail.last()
        self.says.configure(text=said if len(said) <= 180 else said[:177] + "...")
        self.w.after(500, self._look)

    def run(self):
        self.w.mainloop()


class Watch:
    """Whether his page is up yet, asked about on a thread of its own, as that can take seconds."""

    def __init__(self, child, page=lambda: supervisor._page(ROOT)[1]):
        self.child, self.page, self.up = child, page, threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while self.child.poll() is None:
            info = self.page()
            if info and info.get("state") != "offline":
                self.up.set()
                return
            time.sleep(1)


def _mark(root: Path | None = None) -> str:
    """He says so himself too: his page may not have come, and he goes on by voice then."""
    try:
        return (supervisor.folder(root or ROOT) / "started").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _shutting_down() -> bool:
    import ctypes

    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))


def tell(name: str, reason: str, logs: Path):
    """Say that he stopped, and offer the whole of it."""
    import ctypes

    file = logs / "why-he-stopped.txt"
    try:
        logs.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{time.strftime('%Y-%m-%d %H:%M')}\n\n{reason}\n", encoding="utf-8")
        more, kind = f"\n\nAll of it is in {file}. Open it now?", 0x10034
    except OSError:
        more, kind = "", 0x10030
    if ctypes.windll.user32.MessageBoxW(None, f"{name} stopped because of an error.\n\n{short(reason)}{more}", name, kind) == 6:
        os.startfile(file)


def main() -> int:
    python = Path(sys.executable).with_name("python.exe")
    name, typed, logs = settings()
    by_computer = WITH_COMPUTER in sys.argv[1:]
    if typed:  # the window stays after an error, as it does from run_jarvis.bat
        subprocess.Popen(f'cmd.exe /d /s /c ""{python}" -m jarvis || pause"', cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE,
                         env={**os.environ, **({supervisor.WITH_COMPUTER: "1"} if by_computer else {})})
        return 0
    closed_file().unlink(missing_ok=True)
    tail = Tail()
    env = {**os.environ, **({supervisor.WITH_COMPUTER: "1"} if by_computer else {}), "PYTHONIOENCODING": "utf-8:replace", "PYTHONUNBUFFERED": "1"}  # to a pipe he would else write in Windows' old alphabet, and late
    child = subprocess.Popen([str(python), "-m", "jarvis"], cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    reader = threading.Thread(target=tail.read, args=(child.stdout,), daemon=True)
    reader.start()
    watch = Watch(child)
    asked = threading.Event()  # to close him

    def over() -> bool:
        return watch.up.is_set() or asked.is_set() or child.poll() is not None

    def stop():
        asked.set()
        threading.Thread(target=close, args=(child,)).start()

    began = time.monotonic()
    while not over() and time.monotonic() - began < (SLOW_WITH_COMPUTER if by_computer else SLOW):
        time.sleep(0.2)
    if not over():
        try:
            Starting(name, tail, over, stop).run()
        except Exception as e:  # no Tk here: he starts all the same
            tail.add(f"\n(the window that says he is starting couldn't open: {e})\n")
    code = child.wait()  # and not for the pipe, which something he started may still hold
    reader.join(1)
    ended = closed_file().exists()
    closed_file().unlink(missing_ok=True)
    if code and code not in CUT_OFF and not (asked.is_set() or ended or _shutting_down()):
        mark = _mark()
        up = watch.up.is_set() or bool(mark)
        if up and logs.is_dir():  # there may be no automatic restart, so no fell.json
            try:
                supervisor.write(logs / "last-exit.json", {"at": time.time(), "code": code})
            except OSError:
                pass
        tell(name, why(tail.text(), code, up, crashed=mark == "crashed"), logs)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # nothing else would show it
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, "Jarvis couldn't start. I don't know why. I'll wait. Try opening Jarvis again.", "Jarvis", 0x10030)
