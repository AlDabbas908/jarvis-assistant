"""Moving, copying, zipping and deleting with the computer's real disk, folder window and bin, on files made for it in a folder of its own.

    python tests/live_moves.py              the disk and the bin, all out of sight
    python tests/live_moves.py window       also opens that folder with a file selected, and closes nothing
    python tests/live_moves.py look         also switches dark mode and the desktop picture, and back again after two seconds

Nothing of the user's is changed, nothing is sent and there is no sound.
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions.pc import ActionError
from jarvis.deeds_kept import HOW
from jarvis.desktop_look import DesktopLook
from jarvis.file_jobs import FileJobs
from jarvis.file_moves import FileMoves


class Deeds:
    def __init__(self, brain):
        self.brain, self.how = brain, None

    def did(self, what, how, **_):
        self.how = how

    def undo(self):
        return HOW[self.how["do"]](self.brain, self.how) if self.how else "nothing kept to undo it with"


class Front:
    """The files picked in a folder window."""
    def __init__(self):
        self.paths, self.at = [], ""

    def look(self):
        return ("files", self._selected(None)) if self.paths else ("", None)

    def folder(self):
        return self.at

    def _window(self):
        return SimpleNamespace(id=1, exe="explorer.exe")

    def _selected(self, w):
        return [str(p) for p in self.paths]


def main():
    root = Path(tempfile.mkdtemp(prefix="jarvis moves "))
    (root / "Physics").mkdir()
    for name in ("Waves.txt", "Light.txt", "Petra.txt"):
        (root / name).write_text(name)

    def names():
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))

    front, asked = Front(), []
    jobs = FileJobs(None, front)
    brain = SimpleNamespace(files=None, looks=None, file_jobs=jobs, cfg=SimpleNamespace(path=Path, codex={"workspace": str(root) + " undone"}))
    deeds = jobs.deeds = Deeds(brain)
    moves = FileMoves(jobs, SimpleNamespace(_ask=lambda question, yes, about="": asked.append(yes) or question))
    before = names()
    fine = True

    def check(what, *paths, act, now):
        nonlocal fine
        front.paths, front.at, deeds.how = [root / p for p in paths], str(root), None
        try:
            began = time.time()
            said = moves.act(*act)
            if asked:
                said += " YES. " + asked.pop()()
            took = time.time() - began
            there = names() == sorted([*(n for n in before if n not in now[0]), *now[1]])
            back = deeds.undo()
            ok = there and names() == before
        except (ActionError, OSError) as e:
            said, back, ok, took = f"{e.__class__.__name__}: {e}", "", False, 0
        fine = fine and ok
        print("ok " if ok else "NOT", f"{what} ({took:.2f} s): {said} / back: {back or 'yes'}{'' if ok else f' / there now: {names()}'}")

    check("move two", "Waves.txt", "Light.txt", act=("these", "move", str(root / "Physics")), now=(["Waves.txt", "Light.txt"], ["Physics/Waves.txt", "Physics/Light.txt"]))
    check("new folder", act=("here", "new folder", "Biology"), now=([], ["Biology"]))
    check("copy a folder", "Physics", act=("these", "copy", ""), now=([], ["Physics (2)"]))
    check("zip", "Waves.txt", "Light.txt", act=("these", "zip", "Notes"), now=([], ["Notes.zip"]))
    check("rename a folder", "Physics", act=("these", "name", "Maths"), now=(["Physics"], ["Maths"]))
    check("delete a file", "Petra.txt", act=("these", "delete"), now=(["Petra.txt"], []))
    check("delete a folder", "Physics", act=("these", "delete"), now=(["Physics"], []))
    if "window" in sys.argv:
        from jarvis.actions.pc import PC
        from jarvis.in_front import make_in_front

        subprocess.Popen(f'explorer.exe /select,"{root / "Waves.txt"}"' if sys.platform == "win32" else ["open", "-R", str(root / "Waves.txt")])
        time.sleep(4)
        jobs._front = make_in_front(PC())
        print("selected:", jobs._selected(), "in", jobs.in_front.folder())
        print(moves.act("this", "move", str(root / "Physics")), deeds.undo() or "And back.")
    if "look" in sys.argv:
        from PIL import Image

        look = brain.looks = DesktopLook(jobs, root / "picture")
        look.deeds = deeds
        was = look.system.dark(), look.system.picture()
        print("dark mode, desktop picture:", was)
        Image.linear_gradient("L").resize((1600, 900)).convert("RGB").save(root / "Picture.png")
        front.paths, jobs._front = [root / "Picture.png"], front
        for act in (("light" if was[0] else "dark",), ("background", "this photo")):
            print(look.act(*act), look.system.dark(), look.system.picture())
            time.sleep(2)
            deeds.undo()
        same = (look.system.dark(), look.system.picture()) == was
        fine = fine and same
        print("ok " if same else "NOT", "as it was:", look.system.dark(), look.system.picture())
    print("ALL FINE" if fine else "NOT ALL FINE", "- made in", root)
    return 0 if fine else 1


if __name__ == "__main__":
    sys.exit(main())
