"""What a release is made of, and the Mac's installer and remover run for real in a home folder of their own, with stand-ins for what
is downloaded. (The Windows installer is tried on Windows, by .github/workflows/release.yml.)"""
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from jarvis import release

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "installer"))
import build  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="releases are made on Linux")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist") / "dist"
    subprocess.run([sys.executable, str(ROOT / "installer/build.py"), "1.0.0", "someone/jarvis", "--only", "app", "--out", str(out)], check=True, capture_output=True)
    return out


def test_a_release_is_whole_and_holds_only_what_he_needs(made, tmp_path):
    with zipfile.ZipFile(made / "jarvis-app.zip") as z:
        z.extractall(tmp_path)
        names = set(z.namelist())
    got = release.read(tmp_path)
    assert release.whole(tmp_path) and got["version"] == "1.0.0" and got["repository"] == "someone/jarvis"
    assert names == {*got["files"], "release.json"}
    tops = {n.split("/")[0] for n in names}
    assert tops <= {"jarvis", "installer", ".release", "config.yaml", "notes.example.md", "requirements.txt", "run_jarvis.bat", "run_jarvis.command", "release.json",
                    "LICENSE", "NOTICE.md", "THIRD_PARTY.md"}
    assert not [n for n in names if n.endswith((".shortcut", ".bak", ".pyc")) or "test" in n.split("/")[0]]
    assert (tmp_path / "config.yaml").read_bytes() == (tmp_path / ".release/config.yaml").read_bytes()
    bat = (tmp_path / "run_jarvis.bat").read_bytes()
    assert bat.count(b"\r\n") == bat.count(b"\n")


def test_the_same_files_make_the_same_zip(made, tmp_path):
    subprocess.run([sys.executable, str(ROOT / "installer/build.py"), "1.0.0", "someone/jarvis", "--only", "app", "--out", str(tmp_path / "again")], check=True, capture_output=True)
    assert (tmp_path / "again/jarvis-app.zip").read_bytes() == (made / "jarvis-app.zip").read_bytes()


def test_every_package_is_pinned_and_none_is_missing():
    wanted = [(re.match(r"[\w-]+", x)[0], x) for x in (ROOT / "requirements.txt").read_text().splitlines() if x.strip()]
    for name, platform in (("windows", "win32"), ("windows-nvidia", "win32"), ("mac", "darwin"), ("mac-intel", "darwin")):
        text = (ROOT / f"installer/{name}.txt").read_text()
        pins = {m[1].lower() for m in re.finditer(r"^([\w.-]+)(?:\[.*\])?==\S+", text, re.M)}
        assert len(re.findall(r"^[\w.-]+(?:\[.*\])?==", text, re.M)) <= text.count("--hash=sha256:")
        for w, line in wanted:
            if "sys_platform" not in line or platform in line:
                assert w.lower() in pins, f"{w} isn't in installer/{name}.txt: run installer/lock.sh"
        assert ("onnxruntime-gpu" in pins) != ("onnxruntime" in pins)
        assert ("msvc-runtime" in pins) == (platform == "win32")


def test_windows_installer_is_sound_where_it_can_be_made(tmp_path):
    import shutil

    if not shutil.which("makensis"):
        pytest.skip("no makensis here")
    app = tmp_path / "app"
    (app / "jarvis").mkdir(parents=True)
    (app / "jarvis/x.py").write_text("")
    subprocess.run(["makensis", "-V2", "-WX", "-DVERSION=1.0.0", "-DREPOSITORY=a/b", f"-DAPP={app}", f"-DUV={app / 'jarvis/x.py'}", f"-DOUT={tmp_path / 'a.exe'}", f"-DART={ROOT / 'installer/windows/side.bmp'}",
                    str(ROOT / "installer/windows/jarvis.nsi")], check=True, capture_output=True, text=True)


def test_only_the_list_is_installed():
    """With an NVIDIA card the list has onnxruntime-gpu for onnxruntime, which uv then refuses to do without."""
    assert not re.search(r"(?m)^onnxruntime==", (ROOT / "installer/windows-nvidia.txt").read_text())
    for script in ("windows/jarvis.nsi", "mac/install.sh"):
        assert "--no-deps --require-hashes" in (ROOT / "installer" / script).read_text()


# ---------- a Mac, as far as Linux can be one ----------
UV = """#!/bin/bash
# Stands in for uv: "installing" is borrowing the packages of the Python that runs the tests.
echo "uv $*" >> "$HOME/uv.log"
if [ "$1" = venv ]; then "{python}" -m venv --without-pip "${{@: -1}}"; echo "{packages}" > "$(echo "${{@: -1}}"/lib/python*/site-packages)/borrowed.pth"; fi
if [ "$1 $2" = "pip install" ] && [ -f "$HOME/offline" ]; then echo "no network"; exit 2; fi
exit 0
"""


@pytest.fixture
def mac(made, tmp_path, monkeypatch):
    """install(): runs the installer for a made-up release, as the friend would."""
    import site

    home, box = tmp_path / "home", tmp_path / "box"
    (home / "Documents").mkdir(parents=True)
    box.mkdir()
    packages = next(p for p in site.getsitepackages() if Path(p, "numpy").is_dir())
    with zipfile.ZipFile(box / "uv.whl", "w") as z:
        z.writestr("uv-1.data/scripts/uv", UV.format(python=sys.executable, packages=packages))
    env = {**os.environ, "HOME": str(home), "JARVIS_APP": f"file://{made / 'jarvis-app.zip'}"}
    env.pop("PYTHONPATH", None)
    monkeypatch.setattr(build, "uv_file", lambda which: {"url": f"file://{box / 'uv.whl'}", "sha256": release.hash_of(box / "uv.whl")})
    (box / "install.sh").write_text(build.mac_script(made / "jarvis-app.zip", "1.0.0", "someone/jarvis"))

    class Mac:
        jarvis = home / "Jarvis"

        def install(self, **more):
            return subprocess.run(["bash", str(box / "install.sh"), "--quiet"], env={**env, **more}, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)

        def remove(self, answers):
            return subprocess.run(["bash", str(self.jarvis / "Remove Jarvis.command")], env={**env, "JARVIS_REMOVE": answers}, capture_output=True, text=True, timeout=60)
    Mac.home = home
    return Mac()


def test_installing_and_removing_on_a_mac(mac):
    done = mac.install()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Everything loads" in done.stdout and release.whole(mac.jarvis) and not (mac.jarvis / ".installing").exists()
    assert "--no-deps --require-hashes" in (mac.home / "uv.log").read_text()

    # Used for a while, then installed over by hand: what is the friend's stays.
    (mac.jarvis / "vaults/Biology").mkdir(parents=True)
    (mac.jarvis / "vaults/Biology/Cells.md").write_text("# Cells")
    config = mac.jarvis / "config.yaml"
    config.write_text(config.read_text().replace("user_name: sir", "user_name: Sam"))
    done = mac.install()
    assert done.returncode == 0, done.stdout + done.stderr
    assert release.whole(mac.jarvis) and "user_name: Sam" in (mac.jarvis / "settings.yaml").read_text() and (mac.jarvis / "vaults/Biology/Cells.md").exists()

    assert "Nothing has been removed" in mac.remove("keep").stdout and mac.jarvis.exists()
    done = mac.remove("keep remove")
    assert "Jarvis is gone" in done.stdout, done.stdout + done.stderr
    assert not mac.jarvis.exists() and (mac.home / "Documents/From Jarvis/vaults/Biology/Cells.md").read_text() == "# Cells"
    assert {p.name for p in mac.home.iterdir()} == {"Documents", "uv.log"}  # nothing else is left of him


def test_an_install_that_was_cut_off_carries_on(mac):
    (mac.home / "offline").touch()
    done = mac.install()
    assert done.returncode and "run this again" in done.stdout
    (mac.home / "offline").unlink()
    assert mac.install().returncode == 0


def test_a_folder_that_is_not_his_is_left_alone(mac):
    mac.jarvis.mkdir()
    (mac.jarvis / "thesis.txt").write_text("mine")
    done = mac.install()
    assert done.returncode and "isn't mine" in done.stdout and [p.name for p in mac.jarvis.iterdir()] == ["thesis.txt"]
    (mac.jarvis / "thesis.txt").unlink()
    (mac.jarvis / ".git").mkdir()
    assert "downloaded with Git" in mac.install().stdout


def test_a_download_that_was_changed_on_the_way_is_not_used(mac, tmp_path):
    (tmp_path / "bad.zip").write_bytes(b"not him")
    done = mac.install(JARVIS_APP=f"file://{tmp_path / 'bad.zip'}")
    assert done.returncode and "didn't arrive" in done.stdout and not (mac.jarvis / "release.json").exists()
