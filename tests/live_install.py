"""Really install Jarvis from a release, start him as a friend would, install over him, and remove him.

    python tests/live_install.py dist [--pictures folder]

`dist` is what installer/build.py made. It installs where a friend's would go, so it refuses to run where there is a Jarvis already, or
anything of his in Documents: it is for GitHub's machines (.github/workflows/release.yml), not for a computer that someone uses. Run it with a
Python of its own, not Jarvis's. Nothing is signed in to. It downloads 250 MB and takes some minutes.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
HOME = Path(os.environ["LOCALAPPDATA"]) / "Jarvis" if WINDOWS else Path.home() / "Jarvis"
PYTHON = HOME / (".venv/Scripts/python.exe" if WINDOWS else ".venv/bin/python")
KEPT = Path.home() / "Documents/From Jarvis"
ICONS = [Path.home() / "Desktop/Jarvis.lnk", Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Jarvis.lnk"] if WINDOWS else [
    Path.home() / "Applications/Jarvis.app"]
SETUP = "http://127.0.0.1:7777/api/setup/first"


def say(text: str):
    print(f"\n===== {text}", flush=True)


def right(true, what: str):
    if not true:
        log = HOME / "install.log"
        if log.is_file():
            print(log.read_text(encoding="utf-8", errors="replace")[-6000:])
        sys.exit(f"FAILED: {what}")
    print(f"ok: {what}", flush=True)


def install(dist: Path) -> int:
    if WINDOWS:
        return subprocess.run([str(dist / "Jarvis-Setup.exe"), "/S"], timeout=1200).returncode
    env = {**os.environ, "JARVIS_ZIP": (dist / "jarvis-app.zip").resolve().as_uri()}  # not released yet, so not on GitHub
    return subprocess.run(["bash", str(dist / "install-mac.sh"), "--quiet"], env=env, timeout=1200).returncode


def powershell(command: str):
    subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, timeout=60)


def picture(folder: Path, name: str):
    powershell("Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $s=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
               "$b=New-Object System.Drawing.Bitmap $s.Width,$s.Height; [System.Drawing.Graphics]::FromImage($b).CopyFromScreen($s.Location,"
               f"[System.Drawing.Point]::Empty,$s.Size); $b.Save('{folder.resolve() / name}.png')")


def install_by_hand(dist: Path, pictures: Path) -> bool:
    """With the installer's window, pressing its buttons as someone would, and a picture now and then. Its last button starts him."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetDlgItem.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
    user32.GetDlgItem.argtypes = wintypes.HWND, ctypes.c_int
    user32.FindWindowExW.argtypes = wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR
    user32.FindWindowExW.restype = wintypes.HWND
    user32.IsWindowEnabled.argtypes = [wintypes.HWND]
    user32.SendMessageW.argtypes = user32.PostMessageW.argtypes = wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    pictures.mkdir(parents=True, exist_ok=True)

    def its_window():  # its title goes on, such as "Jarvis Setup: Installing"
        window, title = None, ctypes.create_unicode_buffer(80)
        while window := user32.FindWindowExW(None, window, "#32770", None):
            user32.GetWindowTextW(window, title, 80)
            if title.value.startswith("Jarvis Setup"):
                return window

    def bar(window) -> int:
        """How far his own bar is: the one that is his goes to 1000."""
        page = None
        while page := user32.FindWindowExW(window, page, "#32770", None):
            one = None
            while one := user32.FindWindowExW(page, one, "msctls_progress32", None):
                if user32.SendMessageW(one, 0x407, 0, 0) == 1000:  # PBM_GETRANGE, its high end
                    return user32.SendMessageW(one, 0x408, 0, 0)  # PBM_GETPOS
        return -1

    p = subprocess.Popen([str(dist / "Jarvis-Setup.exe")])
    seen, began, shots = set(), time.time(), 0
    while p.poll() is None and time.time() - began < 480:
        time.sleep(1)
        window = its_window()
        if not window:
            continue
        at, onward = bar(window), user32.GetDlgItem(window, 1)
        if at >= 0:
            seen.add(at)
        if len(seen) > 3 * shots and shots < 8:
            shots += 1
            picture(pictures, f"installing-{shots}-{at}")
        if onward and user32.IsWindowEnabled(onward) and (at < 0 or at == 1000):
            picture(pictures, f"page-{int(time.time() - began):04}")
            user32.PostMessageW(window, 0x111, 1, 0)  # its Next, Install or Finish button
    print("his bar went", sorted(seen))
    if p.poll() is None:
        picture(pictures, "stuck")
        p.kill()
    return p.returncode == 0 and len(seen) > 5 and max(seen) >= 900


def remove() -> int:
    if WINDOWS:  # with _?= it doesn't go on from a copy of itself, so this can wait for it. Then it can't delete itself
        code = subprocess.run(f'"{HOME / "Uninstall.exe"}" /S _?={HOME}', timeout=300).returncode
        if not code:
            (HOME / "Uninstall.exe").unlink()
            HOME.rmdir()  # and nothing else may be left
        return code
    return subprocess.run(["bash", str(HOME / "Remove Jarvis.command")], env={**os.environ, "JARVIS_REMOVE": "keep remove"}, timeout=300).returncode


def setup_opens() -> bool:
    for _ in range(90):
        try:
            with urllib.request.urlopen(SETUP, timeout=5) as r:
                return bool(json.load(r))
        except (OSError, ValueError):
            time.sleep(1)
    return False


def main():
    dist = Path(sys.argv[1])
    pictures = Path(sys.argv[3]) if WINDOWS and sys.argv[2:3] == ["--pictures"] else None  # with the window, and he is started from it
    if HOME.exists() or KEPT.exists():
        sys.exit(f"There is a Jarvis on this computer already ({HOME} or {KEPT}). This is only for a computer without one.")
    say("installing")
    began = time.time()
    right(install_by_hand(dist, pictures) if pictures else install(dist) == 0, "the installer finished")
    print(f"{time.time() - began:.0f} seconds")
    manifest = json.loads((HOME / "release.json").read_text(encoding="utf-8"))
    right(all((HOME / n).is_file() for n in manifest["files"]), f"all {len(manifest['files'])} files of {manifest['version']} are there")
    right(all(p.exists() for p in ICONS), "his icon is there")
    size = sum(f.stat().st_size for f in HOME.rglob("*") if f.is_file() and not f.is_symlink())
    print(f"{size / 1e9:.1f} GB")

    say("starting him the way his icon does" if not pictures else "the installer started him")
    if not pictures:
        subprocess.Popen(["cmd", "/c", str(HOME / "run_jarvis.bat")] if WINDOWS else ["bash", str(HOME / "run_jarvis.command")], stdin=subprocess.DEVNULL,
                         cwd=Path.home())
    try:
        right(setup_opens(), "he opened his setup")
        if pictures:
            time.sleep(8)
            picture(pictures, "his-setup")
        right(remove() != 0 and PYTHON.exists() and (HOME / "release.json").exists(), "he can't be removed while he is open")
    finally:
        if WINDOWS:
            # Also the window he opened and the console that waits for a key: they hold on to his folder.
            powershell(f"Get-CimInstance Win32_Process | Where-Object {{ $_.ProcessId -ne $PID -and ($_.CommandLine + $_.ExecutablePath) -like '*{HOME}\\*' }}"
                       " | ForEach-Object { taskkill /T /F /PID $_.ProcessId }")
        else:
            subprocess.run(["pkill", "-f", "--", "-m jarvis"])
    time.sleep(3)

    say("talking to him, typed, with stand-ins for ChatGPT and Claude")
    right(subprocess.run([str(PYTHON), str(ROOT / "tests/live_start.py"), "--typed", "--from", str(HOME)], timeout=420).returncode == 0, "he answered")

    say("installing over him, with things of theirs there")
    (HOME / "vaults/Biology").mkdir(parents=True)
    (HOME / "vaults/Biology/Cells.md").write_text("# Cells", encoding="utf-8")
    config = HOME / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("user_name: sir", "user_name: Sam"), encoding="utf-8")
    right(install(dist) == 0, "the installer finished again")
    right("user_name: Sam" in (HOME / "settings.yaml").read_text(encoding="utf-8") and (HOME / "vaults/Biology/Cells.md").exists(), "their settings and vault are still there")

    say("removing him")
    right(remove() == 0 and not HOME.exists(), "his folder is gone")
    right((KEPT / "vaults/Biology/Cells.md").read_text(encoding="utf-8") == "# Cells", "their vault is in Documents")
    right(not any(p.exists() for p in ICONS), "his icon is gone")
    if WINDOWS:
        left = subprocess.run(["reg", "query", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis"], capture_output=True).returncode
        right(left != 0, "he is no longer among the installed apps")
    shutil.rmtree(KEPT)
    print("\nInstalled, started, installed over and removed.")


if __name__ == "__main__":
    main()
