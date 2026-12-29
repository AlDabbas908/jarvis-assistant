"""Jarvis's icon where apps are opened from: python -m jarvis.app_icon   (--remove takes away what it added)

Windows: a Jarvis shortcut on the desktop and one in the Start menu, for this user only. A Mac: Jarvis.app in the user's own Applications
folder, a window of its own built here from mac/app/Jarvis.swift with Apple's command line tools; where those are missing, a plain app that
only starts him. Both start what is in the folder this is run from, need no administrator, and can be run again at any time.

`refresh` is for Jarvis himself as he starts: it brings ones that start this copy of him up to date, and never adds any.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICO, ICNS = "jarvis/hud/static/icon/jarvis.ico", "jarvis/hud/static/icon/jarvis.icns"
APP_ID = "JarvisVoice.Jarvis"  # what Windows knows his windows and his shortcuts by, so that they are one thing in the taskbar
BUNDLE = "local.jarvis.window"
SWIFT = "jarvis/mac/app/Jarvis.swift"
LOWEST = "12.0"  # the oldest macOS the app is built for
_TEXT = ["public.utf8-plain-text", "NSStringPboardType"]
# In the right-click menu of other apps, under Services. NSMessage is the function in Jarvis.swift. No NSReturnTypes: nothing goes back into the app.
SERVICES = [{"NSMenuItem": {"default": name}, "NSMessage": does, "NSPortName": "Jarvis", "NSTimeout": "3000", "NSSendTypes": _TEXT, **files}
            for name, does, files in (("Ask Jarvis", "askJarvis", {"NSSendFileTypes": ["public.item"]}), ("Read It Aloud with Jarvis", "readAloud", {}), ("Save for Later with Jarvis", "saveForLater", {}))]


# ---------- Windows ----------
def _places() -> list[Path]:
    from win32com.shell import shell, shellcon

    return [Path(shell.SHGetFolderPath(0, place, None, 0)) / "Jarvis.lnk" for place in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PROGRAMS)]


def _link(path: Path | None = None):
    """A shortcut, as it is at `path` or new."""
    import pythoncom
    from win32com.shell import shell

    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    if path:
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    return link


def _starts(path: Path) -> Path | None:
    """What the shortcut at `path` starts."""
    try:
        return Path(_link(path).GetPath(0)[0])
    except Exception:  # not a shortcut, or a broken one
        return None


def _same(a: Path | None, b: Path) -> bool:
    return a is not None and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _write_link(path: Path, root: Path):
    import pythoncom
    from win32com.propsys import propsys, pscon

    link = _link()
    link.SetPath(str(root / "run_jarvis.bat"))
    link.SetWorkingDirectory(str(root))
    link.SetIconLocation(str(root / ICO), 0)
    link.SetDescription("Jarvis")
    link.SetShowCmd(7)  # minimised: run_jarvis.bat has a window for the moment it takes to start him without one (start.py)
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID))
    store.Commit()
    path.parent.mkdir(parents=True, exist_ok=True)
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), True)


def _windows(remove: bool, only_mine: bool, root: Path, places: list[Path] | None = None) -> list[str]:
    import pythoncom

    pythoncom.CoInitialize()
    try:
        said = []
        for path in places or _places():
            mine = path.exists() and _same(_starts(path), root / "run_jarvis.bat")
            if remove:
                if mine:
                    path.unlink()
                    said.append(f"Removed {path}")
            elif mine or not path.exists() and not only_mine:
                _write_link(path, root)
                said.append(f"Jarvis's icon is at {path}")
            elif path.exists() and not only_mine:
                said.append(f"Left {path} alone: it starts something else")
        if said:
            import ctypes

            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # have Windows draw the icons again
        return said
    finally:
        pythoncom.CoUninitialize()


# ---------- a Mac ----------
def _app() -> Path:
    return Path(os.environ.get("JARVIS_APP") or Path.home() / "Applications/Jarvis.app")


def _info(app: Path) -> dict:
    try:
        return plistlib.loads((app / "Contents/Info.plist").read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return {}


def _old_app(app: Path, root: Path) -> bool:
    """Whether this is the plain app install_mac.command makes, for this copy of him."""
    try:
        script = subprocess.run(["osadecompile", str(app)], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return str(root / "run_jarvis.command") in script


def _version(root: Path) -> str:
    """Changes when what the app is made of does."""
    made = hashlib.sha256((root / SWIFT).read_bytes() + (root / ICNS).read_bytes() + Path(__file__).read_bytes())
    return made.hexdigest()[:16]


def mac_app(root: Path = ROOT) -> Path | None:
    """His own window's app, if it is there and is this copy's."""
    info = _info(_app())
    return _app() if info.get("CFBundleIdentifier") == BUNDLE and info.get("JarvisWindow") and info.get("JarvisHome") == str(root) else None


def _build(root: Path, app: Path) -> bool:
    """Make the app with a window of its own. False if this Mac can't, with why printed."""
    if subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:  # else asking for swiftc would have macOS offer to install it
        print("Without Apple's command line tools I can't put a ring in the top bar. My app still starts me.")
        return False
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    try:
        done = subprocess.run(["xcrun", "swiftc", "-O", "-target", f"{os.uname().machine}-apple-macos{LOWEST}", "-framework", "Cocoa", "-framework", "WebKit", "-framework", "Carbon", "-framework", "UserNotifications",
                               str(root / SWIFT), "-o", str(contents / "MacOS/Jarvis")], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"His app couldn't be built: {e}")
        return False
    if done.returncode:
        print(f"His app couldn't be built: {done.stderr.strip()[-600:]}")
        return False
    _dress(root, app, window=True)
    return True


def _dress(root: Path, app: Path, window: bool):
    """His icon and name, and what the app has to know."""
    contents = app / "Contents"
    shutil.copy(root / ICNS, contents / "Resources/Jarvis.icns")
    info = _info(app)
    info.pop("CFBundleIconName", None)  # what macOS would otherwise look for first
    info.update(CFBundleIconFile="Jarvis", CFBundleName="Jarvis", CFBundleDisplayName="Jarvis", CFBundleIdentifier=BUNDLE, JarvisHome=str(root), JarvisVersion=_version(root))
    if window:
        info.update(CFBundleExecutable="Jarvis", CFBundlePackageType="APPL", CFBundleInfoDictionaryVersion="6.0", CFBundleShortVersionString="1.0", CFBundleVersion="1", JarvisWindow=True, NSServices=SERVICES,
                    LSUIElement=True, LSMinimumSystemVersion=LOWEST, NSHighResolutionCapable=True, NSPrincipalClass="NSApplication", LSApplicationCategoryType="public.app-category.utilities",
                    NSAppTransportSecurity={"NSAllowsLocalNetworking": True})  # his page is on this Mac, with no certificate
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], capture_output=True)  # by this Mac, for this Mac


def _plain(root: Path, app: Path) -> bool:
    command = str(root / "run_jarvis.command").replace("\\", "\\\\").replace('"', '\\"')
    done = subprocess.run(["osacompile", "-o", str(app), "-e", f'do shell script "open -a Terminal " & quoted form of "{command}"'], capture_output=True, text=True)
    if done.returncode:
        print(f"His app couldn't be made: {done.stderr.strip()}")
        return False
    _dress(root, app, window=False)
    return True


def _mac(remove: bool, only_mine: bool, root: Path) -> list[str]:
    app = _app()
    info = _info(app)
    mine = info.get("JarvisHome") == str(root) or bool(info) and "JarvisHome" not in info and _old_app(app, root)
    if remove:
        if not mine:
            return []
        shutil.rmtree(app)
        return [f"Removed {app}"]
    if only_mine and (not mine or info.get("JarvisVersion") == _version(root)):
        return []
    if app.exists() and not mine:
        return [f"Left {app} alone: it starts something else"]
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".jarvis-app-", dir=app.parent) as tmp:  # beside it, so it can be put in place in one go
        new = Path(tmp) / "Jarvis.app"
        if not _build(root, new):
            shutil.rmtree(new, ignore_errors=True)
            if not _plain(root, new):
                return []
        if app.exists():
            app.rename(Path(tmp) / "old.app")
        new.rename(app)
    subprocess.run(["/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister", "-f", str(app)], capture_output=True)
    if (pbs := Path("/System/Library/CoreServices/pbs")).exists():  # has macOS look again at what is in the right-click menus
        subprocess.run([str(pbs), "-update"], capture_output=True)
    return [f"Jarvis's app is at {app}"]


# ---------- both ----------
def install(remove: bool = False, only_mine: bool = False, root: Path = ROOT) -> list[str]:
    """What was done, a line for each. only_mine: bring up to date what already starts this copy of him, and add nothing."""
    if sys.platform == "win32":
        return _windows(remove, only_mine, root)
    if sys.platform == "darwin":
        return _mac(remove, only_mine, root)
    return []


def refresh(folder: Path, say=None):
    """As he starts: an icon from an earlier version becomes this one's. Tried once for each version of it. folder: where that is noted."""
    done, now = Path(folder) / ".jarvis_app_icon.json", ""
    try:
        now = hashlib.sha256(Path(__file__).read_bytes() + (ROOT / ICO).read_bytes() + (ROOT / SWIFT).read_bytes()).hexdigest()[:16]
        last = json.loads(done.read_text(encoding="utf-8")) if done.exists() else {}
        if last.get("version") == now:
            return
        done.parent.mkdir(parents=True, exist_ok=True)
        last["version"] = now
        done.write_text(json.dumps(last), encoding="utf-8")
        for line in install(only_mine=True):
            print(f"[icon] {line}")
        if say and sys.platform == "darwin" and not mac_app() and not last.get("warned") and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:
            last["warned"] = True
            done.write_text(json.dumps(last), encoding="utf-8")
            say("I need Apple's command line tools for the top bar. You can still use my window and talk to me.")
    except Exception as e:  # never in the way of starting
        print(f"[icon] {e.__class__.__name__}: {e}")


def main() -> int:
    p = argparse.ArgumentParser(description="Put Jarvis's icon on the desktop and in the Start menu, or in Applications on a Mac.")
    p.add_argument("--remove", action="store_true", help="take away what this added")
    remove = p.parse_args().remove
    if sys.platform not in ("win32", "darwin"):
        print("There is nothing to do on this computer: this is for Windows and Macs.")
        return 0
    said = install(remove)
    if remove:  # what starts him with the computer would be left starting nothing
        from . import with_computer

        try:
            was = with_computer.on()
            with_computer.turn(False)  # also when it was only switched off in Task Manager
            if was:
                said.append("He no longer starts with the computer")
        except with_computer.Cannot as e:
            said.append(str(e))
    print("\n".join(said) or ("There was nothing to remove." if remove else "Nothing was made."))
    return 0 if said or remove else 1


if __name__ == "__main__":
    sys.exit(main())
