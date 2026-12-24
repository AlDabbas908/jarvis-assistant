"""Really install the release people have now, let it update itself to a new one, and start him.

    python tests/live_update.py dist

`dist` is what installer/build.py made. The old one comes from the releases page of the same repository. All of it is the old version's own
work, as it will be on people's computers, but for one thing: the new release isn't out yet, so it is told of the one in `dist`. Like
live_install.py it is only for a computer without a Jarvis, such as GitHub's (.github/workflows/release.yml).
"""
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_install import HOME, KEPT, PYTHON, ROOT, WINDOWS, install, right, say

THE_PUBLIC_ONE = "AlDabbas908/jarvis-assistant"  # for a try in the private repository, which has no releases

# Run by the old version's own Python, in his folder.
UPDATE = r'''
import hashlib, json, sys
from pathlib import Path
from jarvis import release
from jarvis.release_updates import ReleaseUpdates
from jarvis.supervisor import Supervisor, read

app, version, root = Path(sys.argv[1]).read_bytes(), sys.argv[2], Path.cwd()
latest = {"tag_name": "v" + version, "draft": False, "prerelease": False, "body": "- Something new", "assets": [
    {"name": "jarvis-app.zip", "digest": "sha256:" + hashlib.sha256(app).hexdigest(), "browser_download_url": "https://github.com/jarvis-app.zip"}]}
u = ReleaseUpdates(root, kept=lambda: True, get=lambda url: app if url.endswith(".zip") else json.dumps(latest).encode())
print(u.answer("update")[0])
if not u.job:
    sys.exit("He didn't want to update.")
print("packages to install:", u.job["install"])
u.leave()
s = Supervisor([], root=root)
if not s._change(read(s.request_file)):
    sys.exit(f"The update was undone: {read(s.news_file)}")
s._keep()  # what he does himself once he has started
s.request_file.unlink()
'''


def fetched(repository: str, to: Path) -> bool:
    """Its latest release's installer. False if it has none, or is private."""
    with contextlib.suppress(urllib.error.HTTPError):
        for name in ["Jarvis-Setup.exe"] if WINDOWS else ["install-mac.sh", "jarvis-app.zip"]:
            urllib.request.urlretrieve(f"https://github.com/{repository}/releases/latest/download/{name}", to / name)
        return True
    return False


def main():
    new = Path(sys.argv[1]).resolve() / "jarvis-app.zip"
    with zipfile.ZipFile(new) as z:
        to = json.loads(z.read("release.json"))
    if HOME.exists() or KEPT.exists():
        sys.exit(f"There is a Jarvis on this computer already ({HOME} or {KEPT}). This is only for a computer without one.")
    old = Path(tempfile.mkdtemp())
    say("installing the version people have")
    if not (fetched(to["repository"], old) or fetched(THE_PUBLIC_ONE, old)):
        return print("Nothing has been released yet, so there is nothing to update from.")
    right(install(old) == 0, "it was installed")
    print("version", json.loads((HOME / "release.json").read_text(encoding="utf-8"))["version"])
    own = {"vaults/Biology/Cells.md": "# Cells", "notes.md": "- a note", "workspace/memory/kept.md": "kept"}
    for name, text in own.items():
        (HOME / name).parent.mkdir(parents=True, exist_ok=True)
        (HOME / name).write_text(text, encoding="utf-8")
    config = HOME / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("user_name: sir", "user_name: Sam"), encoding="utf-8")

    say(f"he updates himself to {to['version']}")
    env = {**os.environ, "PYTHONPATH": str(HOME)}
    right(subprocess.run([str(PYTHON), "-c", UPDATE, str(new), to["version"]], cwd=HOME, env=env, timeout=600).returncode == 0, "the update went through")
    here = json.loads((HOME / "release.json").read_text(encoding="utf-8"))
    right(here == to and all((HOME / n).is_file() for n in to["files"]), f"he is {to['version']}, with all {len(to['files'])} files")
    right(all((HOME / n).read_text(encoding="utf-8") == t for n, t in own.items()), "their notes, vault and memory are as they were")
    right("user_name: Sam" in (HOME / "settings.yaml").read_text(encoding="utf-8"), "their setting is kept")

    say("talking to the updated one, typed, with stand-ins for ChatGPT and Claude")
    right(subprocess.run([str(PYTHON), str(ROOT / "tests/live_start.py"), "--typed", "--from", str(HOME)], timeout=420).returncode == 0, "he answered")


if __name__ == "__main__":
    main()
