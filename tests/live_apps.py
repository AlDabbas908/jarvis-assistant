"""What app_installer.py makes of the real winget, or Homebrew on a Mac: the list, what is here, what has an update and what would be left alone. Changes nothing.

    python tests/live_apps.py                  looks only
    python tests/live_apps.py "obs" "zoom"     and says which apps those names are
"""
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.app_catalogue import Catalogue  # noqa: E402
from jarvis.app_installer import Installer  # noqa: E402
from jarvis.app_manager import AppManager, called  # noqa: E402
from jarvis.mac import IS_MAC  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if IS_MAC:
        from jarvis.mac.pc import MacPC as PC
    else:
        from jarvis.actions.pc import WindowsPC as PC
    with tempfile.TemporaryDirectory() as folder:
        apps = AppManager(SimpleNamespace(actions=SimpleNamespace(pc=PC())), Installer(Catalogue(Path(folder))))
        look = apps.installer
        for what, do in (("in the list", look.catalogue.rows), ("installed", look.installed), ("with an update", look.updates)):
            at = time.time()
            got = do()
            print(f"{len(got)} {what}, {time.time() - at:.1f} s" + (f", {sum(bool(a.id) for a in got)} from an official list" if what == "installed" else ""))
        for u in got:
            print(f"  {called(u.app)} ({u.app.id}) {u.app.version} -> {u.to} {apps._left(u)}")
        for name in sys.argv[1:]:
            print(name, "is", [(a.id, a.where) for a in look.catalogue.find(name)] or f"in no list. Like it: {[a.id for a in look.catalogue.like(name)]}")


if __name__ == "__main__":
    main()
