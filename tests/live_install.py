"""Really install Jarvis from a release, start him as a friend would, install over him, and remove him.

    python tests/live_install.py dist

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
    env = {**os.environ, "JARVIS_APP": (dist / "jarvis-app.zip").resolve().as_uri()}  # not released yet, so not on GitHub
    return subprocess.run(["bash", str(dist / "install-mac.sh"), "--quiet"], env=env, timeout=1200).returncode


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
    if HOME.exists() or KEPT.exists():
        sys.exit(f"There is a Jarvis on this computer already ({HOME} or {KEPT}). This is only for a computer without one.")
    say("installing")
    began = time.time()
    right(install(dist) == 0, "the installer finished")
    print(f"{time.time() - began:.0f} seconds")
    manifest = json.loads((HOME / "release.json").read_text(encoding="utf-8"))
    right(all((HOME / n).is_file() for n in manifest["files"]), f"all {len(manifest['files'])} files of {manifest['version']} are there")
    right(all(p.exists() for p in ICONS), "his icon is there")
    size = sum(f.stat().st_size for f in HOME.rglob("*") if f.is_file() and not f.is_symlink())
    print(f"{size / 1e9:.1f} GB")

    say("starting him the way his icon does")
    p = subprocess.Popen(["cmd", "/c", str(HOME / "run_jarvis.bat")] if WINDOWS else ["bash", str(HOME / "run_jarvis.command")], stdin=subprocess.DEVNULL,
                         cwd=Path.home())
    try:
        right(setup_opens(), "he opened his setup")
        right(remove() != 0 and PYTHON.exists() and (HOME / "release.json").exists(), "he can't be removed while he is open")
    finally:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            subprocess.run(["pkill", "-f", "-m jarvis"])
        p.kill()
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
