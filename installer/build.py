"""Makes everything a release holds, on Linux or a Mac: python installer/build.py 1.2.0 owner/name [--out dist]

  Jarvis-Setup.exe   for Windows (needs makensis, from the package nsis)
  Jarvis-Mac.zip     for a Mac: one file to open, Install Jarvis
  install-mac.sh     the same as one line for Terminal, which macOS asks nothing about
  jarvis-app.zip     Jarvis himself. His own updates download this one, and so does the Mac's installer
  SHA256SUMS.txt     to check any of them against

Only files that git knows are taken, and of those only what he needs to run (TAKEN). No package, voice or speech model is in here:
those come from their own sites, each under its own licence, when he is installed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jarvis import release  # noqa: E402

TAKEN = ("jarvis/", "config.yaml", "notes.example.md", "requirements.txt", "run_jarvis.bat", "run_jarvis.command", "LICENSE", "LICENSE.txt", "LICENSE.md", "NOTICE", "NOTICE.md",
         "THIRD_PARTY.md", "THIRD_PARTY_LICENSES.md", "installer/windows.txt", "installer/windows-nvidia.txt", "installer/mac.txt", "installer/mac-intel.txt", "installer/mac/Remove Jarvis.command")
LEFT_OUT = re.compile(r"(?:^|/)\.|\.bak$|~$|^jarvis/hud/static/phone/jarvis\.shortcut$")  # the last was signed on one person's Mac
WHEN = (2026, 1, 1, 0, 0, 0)  # every file's date in a zip, so that the same files make the same zip
# uv, which fetches Python and the packages. From PyPI, and only the files whose hashes are in uv.json.
UV_FILES = {"windows": "win_amd64", "mac": "macosx_11_0_arm64", "mac-intel": "macosx_10_12_x86_64"}


def run(*args, **kw) -> str:
    done = subprocess.run(args, capture_output=True, text=True, **kw)
    if done.returncode:
        raise SystemExit(f"{args[0]} didn't work:\n{(done.stdout + done.stderr)[-3000:]}")
    return done.stdout


def files(source: Path) -> list[str]:
    names = run("git", "-C", str(source), "ls-files", "-z").split("\0")
    new = run("git", "-C", str(source), "ls-files", "--others", "--exclude-standard", "jarvis")
    if new:
        raise SystemExit(f"Add these to git first, or he would be installed without them:\n{new}")
    out = sorted(n for n in names if n and (n in TAKEN or n.startswith("jarvis/")) and not LEFT_OUT.search(n) and (source / n).is_file())
    wrong = [n for n in out if not release.safe(n)]
    if wrong:
        raise SystemExit(f"These can't be in a release: {wrong}")
    return out


def app(source: Path, to: Path, version: str, repository: str) -> Path:
    """Jarvis as he is installed, with his release.json."""
    for name in files(source):
        (to / name).parent.mkdir(parents=True, exist_ok=True)
        data = (source / name).read_bytes()
        if name.endswith(".bat"):  # Windows reads a batch file wrongly without its own line ends
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (to / name).write_bytes(data)
    came = to / release.AS_IT_CAME
    came.parent.mkdir()
    shutil.copyfile(to / release.CONFIG, came)
    hashes = {p.relative_to(to).as_posix(): release.hash_of(p) for p in sorted(to.rglob("*")) if p.is_file()}
    (to / release.NAME).write_text(json.dumps({"version": version, "repository": repository, "files": hashes}, indent=1), encoding="utf-8")
    if not release.whole(to):
        raise SystemExit("The release isn't whole")
    return to


def pack(at: Path, entries: list[tuple[str, bytes, bool]]) -> Path:
    """entries: (name, data, whether it can be run)."""
    with zipfile.ZipFile(at, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data, runs in entries:
            i = zipfile.ZipInfo(name, WHEN)
            i.compress_type, i.create_system = zipfile.ZIP_DEFLATED, 3
            i.external_attr = (stat.S_IFREG | (0o755 if runs else 0o644)) << 16
            z.writestr(i, data)
    return at


def uv_file(which: str) -> dict:
    """{"url", "sha256"} of uv for one kind of computer."""
    pinned = json.loads((ROOT / "installer" / "uv.json").read_text(encoding="utf-8"))
    with urllib.request.urlopen(f"https://pypi.org/pypi/uv/{pinned['version']}/json", timeout=60) as r:
        got = json.load(r)["urls"]
    f = next(f for f in got if f["filename"].endswith(f"{UV_FILES[which]}.whl"))
    if pinned[which] != f["digests"]["sha256"]:
        raise SystemExit(f"uv for {which} isn't the one in installer/uv.json")
    return {"url": f["url"], "sha256": f["digests"]["sha256"]}


def uv_for_windows(to: Path) -> Path:
    f = uv_file("windows")
    with urllib.request.urlopen(f["url"], timeout=300) as r:
        wheel = r.read()
    if hashlib.sha256(wheel).hexdigest() != f["sha256"]:
        raise SystemExit("uv didn't arrive whole")
    at = to / "uv.whl"
    at.write_bytes(wheel)
    with zipfile.ZipFile(at) as z:
        (to / "uv.exe").write_bytes(z.read(next(n for n in z.namelist() if n.endswith("scripts/uv.exe"))))
    return to / "uv.exe"


def windows(folder: Path, out: Path, tmp: Path, version: str, repository: str) -> Path:
    ico = folder / "jarvis/hud/static/icon/jarvis.ico"
    at = out / "Jarvis-Setup.exe"
    run("makensis", "-V2", "-WX", f"-DVERSION={version}", f"-DREPOSITORY={repository}", f"-DAPP={folder}", f"-DUV={uv_for_windows(tmp)}", f"-DOUT={at}", f"-DART={ROOT / 'installer/windows/side.bmp'}",
        *([f"-DICON={ico}"] if ico.is_file() else []), str(ROOT / "installer/windows/jarvis.nsi"))
    return at


def mac_script(app_zip: Path, version: str, repository: str) -> str:
    text = (ROOT / "installer/mac/install.sh").read_text(encoding="utf-8")
    arm, intel = uv_file("mac"), uv_file("mac-intel")
    for name, value in {"VERSION": version, "REPOSITORY": repository, "APP_SHA": release.hash_of(app_zip), "UV_ARM": arm["url"], "UV_ARM_SHA": arm["sha256"],
                        "UV_INTEL": intel["url"], "UV_INTEL_SHA": intel["sha256"]}.items():
        text = text.replace(f"@{name}@", value)
    left = re.findall(r"@[A-Z_]+@", text)
    if left:
        raise SystemExit(f"installer/mac/install.sh has {left} left in it")
    return text


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("version")
    p.add_argument("repository", help="where it is released, and where his updates come from: owner/name")
    p.add_argument("--out", type=Path, default=ROOT / "dist")
    p.add_argument("--source", type=Path, default=ROOT, help="the checkout to release")
    p.add_argument("--only", choices=["app", "mac", "windows"], help="leave the others out")
    args = p.parse_args()
    if not release.number(args.version) or args.version.startswith("v") or not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repository):
        p.error("a version like 1.2.0 and a repository like owner/name")
    args.out = args.out.resolve()  # makensis works from the folder of its script
    shutil.rmtree(args.out, ignore_errors=True)
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        folder = app(args.source, tmp / "Jarvis", args.version, args.repository)
        zipped = pack(args.out / "jarvis-app.zip", [(f.relative_to(folder).as_posix(), f.read_bytes(), f.suffix == ".command") for f in sorted(folder.rglob("*")) if f.is_file()])
        if args.only in (None, "mac"):
            script = mac_script(zipped, args.version, args.repository)
            (args.out / "install-mac.sh").write_text(script, encoding="utf-8")
            pack(args.out / "Jarvis-Mac.zip", [("Install Jarvis.command", script.encode(), True)])
        if args.only in (None, "windows"):
            windows(folder, args.out, tmp, args.version, args.repository)
    made = sorted(f for f in args.out.iterdir())
    (args.out / "SHA256SUMS.txt").write_text("".join(f"{release.hash_of(f)}  {f.name}\n" for f in made), encoding="utf-8")
    for f in made:
        print(f"{f.stat().st_size / 1e6:8.1f} MB  {f.name}")


if __name__ == "__main__":
    main()
