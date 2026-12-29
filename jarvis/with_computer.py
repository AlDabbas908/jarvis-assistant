"""Starting with the computer: "start with my computer", "don't start with my computer", "do you start with my computer?".

Off until the user asks for it. There is no setting to keep: what counts is whether the thing that starts him is there, which the computer shows
in its own list too, so it can be switched off there as well.

- Windows: a shortcut in the user's Startup folder, which Task Manager lists under Startup apps. It starts jarvis/start.py, as his icon does by
  way of run_jarvis.bat; that one can't be told that it was the computer, as with a word after its name it keeps its window.
- Mac: a small file in ~/Library/LaunchAgents that opens run_jarvis.command in Terminal, which macOS gave the permissions to. macOS lists it in
  System Settings, General, Login Items, and doesn't tell anyone when it is switched off there.

Started this way he is quiet: no entrance, and no window until he is asked for something to show or his icon is clicked (`always: window:`).
"""
from __future__ import annotations

import plistlib
import re
import shlex
import subprocess
import sys
from pathlib import Path

from . import supervisor
from .app_icon import ICO, ROOT

LABEL = "local.jarvis.with-computer"
NAME = "Jarvis.lnk"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"  # where Task Manager keeps what was switched off there

_PC = r"(?:(?:with|along with|together with) (?:my |the |this )?(?:computer|pc|mac|laptop|macbook|windows|system)|(?:when|whenever|every time|each time|as soon as) (?:i (?:log|sign) ?(?:in|on)|" \
      r"(?:i (?:turn|switch|start) (?:on )?)?(?:my |the |this )?(?:computer|pc|mac|laptop|macbook|windows|system)(?: (?:starts?|boots?|turns on|comes on|is (?:on|turned on|started)))?(?: up| on)?)|" \
      r"at (?:start ?up|log ?in|boot)|on (?:start ?up|log ?in|boot)|automatically(?: at (?:start ?up|log ?in))?)"
_START = r"(?:start|launch|open|boot|run|turn on|come on)(?: up)?(?: (?:yourself|jarvis))?(?: up)?"
_ON = re.compile(rf"(?:always )?{_START} {_PC}|{_START} automatically {_PC}|(?:i want|i'd like) (?:you|jarvis) to (?:always )?{_START} {_PC}|(?:turn|switch) on (?:starting|launching) {_PC}")
_OFF = re.compile(rf"(?:(?:don't|do not|never|no longer) {_START}|(?:stop|quit) (?:starting|launching|opening|booting|running)(?: up)?(?: (?:yourself|jarvis))?|"
                  rf"(?:i don't want|i do not want) (?:you|jarvis) to {_START}|(?:turn|switch) off (?:starting|launching)) {_PC}(?: any ?more)?")
_ASKED = re.compile(rf"(?:do|will|would) you (?:always )?{_START} {_PC}|are you (?:set|going) to {_START} {_PC}")


class Cannot(Exception):
    """Why it couldn't be done, for the user."""


# ---------- Windows ----------
def _place() -> Path:
    from win32com.shell import shell, shellcon

    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, None, 0)) / NAME


def _is_his(path: Path, root: Path) -> bool | None:
    """Whether the shortcut starts this copy of him; None where there is none, or only one of a copy that is gone."""
    from .app_icon import _link, _same
    from .start import WITH_COMPUTER

    if not path.exists():
        return None
    try:
        link = _link(path)
        if link.GetArguments().split() != ["-m", "jarvis.start", WITH_COMPUTER]:
            return False
        cwd, target = link.GetWorkingDirectory(), Path(link.GetPath(0)[0])
        if not cwd or not Path(cwd).is_dir() or not target.exists():
            return None
        return _same(Path(cwd), root) and _same(target, Path(sys.executable).with_name("pythonw.exe"))
    except Exception:  # not a shortcut, or a broken one
        return False


def _switched_off(name: str = NAME) -> bool:
    """In Task Manager. The first byte is odd then."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as k:
            return bool(winreg.QueryValueEx(k, name)[0][0] & 1)
    except (OSError, IndexError, TypeError):
        return False


def _switch_on_again(name: str = NAME):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except OSError:  # it isn't in there
        pass


def _windows(do: str, root: Path, path: Path | None = None) -> bool:
    import pythoncom

    from .start import WITH_COMPUTER

    pythoncom.CoInitialize()
    try:
        path = path or _place()
        his = _is_his(path, root)
        if do == "on":
            if his is False:
                raise Cannot("Another copy of me starts with this computer already. Tell that one to stop first.")
            from .app_icon import _link

            quiet = Path(sys.executable).with_name("pythonw.exe")
            if not quiet.exists():
                raise Cannot("A part I need to start without a window isn't here. Installing me again puts it back.")
            link = _link()
            link.SetPath(str(quiet))
            link.SetArguments(f"-m jarvis.start {WITH_COMPUTER}")
            link.SetWorkingDirectory(str(root))
            link.SetIconLocation(str(root / ICO), 0)
            link.SetDescription("Starts Jarvis with the computer")
            path.parent.mkdir(parents=True, exist_ok=True)
            link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), True)
            _switch_on_again()
            his = _is_his(path, root)
        elif do == "off" and his:
            path.unlink()
            his = None
        return bool(his) and not _switched_off()
    finally:
        pythoncom.CoUninitialize()


# ---------- a Mac ----------
def _agent() -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def _mac(do: str, root: Path, path: Path | None = None) -> bool:
    path = path or _agent()
    try:
        home = str(plistlib.loads(path.read_bytes()).get("JarvisHome") or "")
    except (OSError, ValueError, AttributeError, plistlib.InvalidFileException):
        home = ""
    his = home == str(root)
    if do == "on" and not his:
        if home and Path(home).is_dir():
            raise Cannot("Another copy of me starts with this Mac already. Tell that one to stop first.")
        # The mark first, by which he knows that it was the computer. -g: Terminal doesn't come to the front.
        line = f": > {shlex.quote(str(supervisor.login_mark(root)))}; exec /usr/bin/open -g -a Terminal {shlex.quote(str(root / 'run_jarvis.command'))}"
        path.parent.mkdir(parents=True, exist_ok=True)
        # It counts from the next time they log in. Loaded now, it would start him a second time.
        path.write_bytes(plistlib.dumps({"Label": LABEL, "JarvisHome": str(root), "ProgramArguments": ["/bin/sh", "-c", line], "RunAtLoad": True,
                                         "LimitLoadToSessionType": "Aqua"}))
        his = True
    elif do == "off" and his:
        path.unlink()
        his = False
    if do == "on":
        subprocess.run(["launchctl", "enable", f"gui/{_uid()}/{LABEL}"], capture_output=True)  # it may have been switched off before
    return his


def _uid() -> int:
    import os

    return os.getuid()


# ---------- both ----------
def _do(do: str, root: Path = ROOT) -> bool:
    if sys.platform == "win32":
        return _windows(do, root)
    if sys.platform == "darwin":
        return _mac(do, root)
    if do == "on":
        raise Cannot("I can only start with a Windows computer or a Mac.")
    return False


def on(root: Path = ROOT) -> bool:
    """Whether he starts with the computer."""
    try:
        return _do("look", root)
    except Exception as e:
        print(f"[with the computer] {e.__class__.__name__}: {e}")
        return False


def turn(wanted: bool, root: Path = ROOT):
    """Raises Cannot, with why, unless it is so afterwards."""
    try:
        now = _do("on" if wanted else "off", root)
    except Cannot:
        raise
    except Exception as e:
        print(f"[with the computer] {e.__class__.__name__}: {e}")
        raise Cannot("This computer wouldn't let me change that.") from e
    if now != wanted:
        raise Cannot("I tried to change that, but it didn't stay.")


def handle(text: str, user: str = "sir") -> str | None:
    """What to say if `text` is about this, else None. text: tidied, in small letters."""
    if _OFF.fullmatch(text):
        wanted = False
    elif _ON.fullmatch(text):
        wanted = True
    elif _ASKED.fullmatch(text):
        return f"Yes, {user}. I start with the computer, quietly, with my window closed." if on() else f"No, {user}. Say \"start with my computer\" and I will."
    else:
        return None
    try:
        was = on()
        turn(wanted)  # also when it is so already: it may have been switched off in the computer's own list
        if was == wanted:
            return (f"I do already, {user}." + (" If I don't come, look whether I'm switched off in System Settings, under Login Items." if sys.platform == "darwin" else "")) if wanted else \
                f"I don't, {user}. I only start when you open me."
    except Cannot as e:
        return str(e)
    return f"From now on I'll be here when your computer starts, {user}, quietly, with my window closed. Say \"don't start with my computer\" to end that." if wanted else \
        f"Very well, {user}. From now on I only start when you open me."
