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
import yaml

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
    assert not [n for n in names if n.endswith((".bak", ".pyc")) or "test" in n.split("/")[0]]
    assert {"jarvis/hud/static/phone/jarvis.shortcut", "jarvis/hud/static/phone/jarvis-car.shortcut", "jarvis/hud/static/phone/jarvis-watch.shortcut"} <= names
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
            if name == "mac-intel" and 'platform_machine == "arm64"' in line:
                assert w.lower() not in pins  # there is none for it
            elif "sys_platform" not in line or platform in line:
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
    env = {**os.environ, "HOME": str(home), "JARVIS_ZIP": f"file://{made / 'jarvis-app.zip'}"}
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
    assert {p.name for p in mac.home.iterdir()} - {"Applications"} == {"Documents", "uv.log"}  # nothing else is left of him
    assert not list(mac.home.glob("Applications/*"))  # the folder itself is there where his app could be built


def test_a_moved_folder_is_not_deleted_with_what_is_theirs_in_it(mac):
    """His Python has the place it was installed in written into it."""
    assert mac.install().returncode == 0
    (mac.jarvis / "vaults/Biology").mkdir(parents=True)
    (mac.jarvis / "vaults/Biology/Cells.md").write_text("# Cells")
    (mac.jarvis / ".venv/bin/python").unlink()
    done = mac.remove("keep remove")
    assert done.returncode and "nothing has been removed" in done.stdout and (mac.jarvis / "vaults/Biology/Cells.md").exists()
    (mac.jarvis / "vaults/Biology/Cells.md").unlink()
    for folder in ("vaults/Biology", "vaults"):
        (mac.jarvis / folder).rmdir()
    assert "Jarvis is gone" in mac.remove("keep remove").stdout and not mac.jarvis.exists()


def test_an_install_that_was_cut_off_carries_on(mac):
    (mac.home / "offline").touch()
    done = mac.install()
    assert done.returncode and "run this again" in done.stdout
    (mac.home / "offline").unlink()
    assert mac.install().returncode == 0


def test_it_is_not_put_over_a_jarvis_that_is_open(mac):
    assert mac.install().returncode == 0
    python = subprocess.Popen(["python3", "-c", "print(1, flush=True); input()"], cwd=mac.jarvis, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        python.stdout.readline()
        done = mac.install()
        assert done.returncode and "Jarvis is open" in done.stdout
    finally:
        python.communicate(b"\n")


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
    done = mac.install(JARVIS_ZIP=f"file://{tmp_path / 'bad.zip'}")
    assert done.returncode and "didn't arrive" in done.stdout and not (mac.jarvis / "release.json").exists()


def test_what_a_release_says():
    """installer/release-notes.md: the page strangers see first. release.yml fills in the repository, and he reads its lists out after an update."""
    from jarvis.release_updates import _changes

    notes, flow = ((ROOT / n).read_text(encoding="utf-8") for n in ("installer/release-notes.md", ".github/workflows/release.yml"))
    assert "github.com/OWNER/NAME/releases/latest/download/install-mac.sh | bash" in notes and "Jarvis-Setup.exe" in notes
    assert 's|OWNER/NAME|$GITHUB_REPOSITORY|g' in flow and "--draft" in flow and "--notes-file notes/notes.md" in flow
    assert _changes(notes) and all(len(line) < 200 and "http" not in line for line, _ in _changes(notes))
    new = notes.split("## New in this version")[1].split("\n## ")[0]
    assert _changes(notes) == _changes(new)  # what he could do before is listed with "+", which looks the same on the page and isn't read out as new


@pytest.mark.skipif(sys.platform == "win32", reason="GitHub runs it on Linux")
@pytest.mark.parametrize("there, does, fails", [("true", ["view", "upload", "edit"], False), ("false", ["view"], True), ("", ["view", "create"], False)])
def test_a_release_goes_into_the_owners_own_draft(tmp_path, there, does, fails):
    """GitHub shows whoever made the draft. One that is out already is never changed."""
    steps = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))["jobs"]["draft"]["steps"]
    gh = tmp_path / "gh"
    gh.write_text(f'#!/bin/bash\necho "$*" >> asked\nif [ "$2" = view ]; then [ -n "{there}" ] && echo "{there}" || exit 1; fi\n')
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "VERSION": "1.2.0", "GITHUB_SHA": "abc"}
    done = subprocess.run(["bash", "-e", "-c", steps[-1]["run"]], cwd=tmp_path, env=env, capture_output=True, text=True)
    asked = (tmp_path / "asked").read_text().splitlines()
    assert [a.split()[1] for a in asked] == does and bool(done.returncode) == fails
    assert all("--draft" in a for a in asked if a.split()[1] in ("edit", "create"))


@pytest.mark.parametrize("system, release, wanted", [("win32", "11", False), ("win32", "2025Server", False), ("linux", "6.8.0-1021-azure", False),
                                                      ("darwin", "22.6.0", False), ("darwin", "23.1.0", False), ("darwin", "23.2.0", True), ("darwin", "27.3.0", True)])
def test_a_condition_on_a_package_can_be_read_on_every_computer(system, release, wanted):
    """pip stopped at a >= on platform_release with Windows Server's "2025Server"."""
    from pip._vendor.packaging.markers import Marker

    lines = [y for x in (ROOT / "requirements.txt").read_text().splitlines() if ";" in (y := x.split("  #")[0])]
    got = {x.split("==")[0]: Marker(x.split(";", 1)[1].strip()).evaluate({"sys_platform": system, "platform_release": release, "platform_machine": "arm64"}) for x in lines}
    assert got["catap"] is wanted
