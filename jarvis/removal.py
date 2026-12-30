"""Taking Jarvis off a computer. The uninstaller on Windows and Remove Jarvis on a Mac run this first, then delete his folder.

    python -m jarvis.removal [--keep] [--tools]

--keep    move what belongs to the user (their vaults, notes, routines, and whatever he made for them) to Documents first
--tools   also remove Codex and Claude Code with their sign-ins, but only what his setup put on this computer itself

He keeps everything he has in his own folder, but for a sign-in to GitHub and the token of his Discord bot, which are deleted here. So with that folder and his icon gone nothing of him is left, but for the apps he made of little tools: those are the user's, and open without him. Nothing here deletes anything of the user's:
if it can't all be moved, this ends with an error, and the uninstaller then leaves his folder as it is.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import file_io, release

THEIRS = ("vaults", "notes.md", "contacts.md", "pipelines.json", "settings.yaml")
# What he keeps for them under names of his own, and what each is called in their Documents.
KEPT_FOR_THEM = {f"workspace/.jarvis_{k}.json": f"{v}.json" for k, v in {
    "memory": "what he knew about me", "corrections": "what I corrected him on", "taste": "how I like things written", "trackers": "what he tracked for me", "group_projects": "my group projects", "run_out": "when my things run out", "bills": "who owes me what", "mind_maps": "my mind maps", "shown": "jobs I showed him", "repeats": "jobs he repeated",
    "reminders": "my reminders", "trips": "my trips", "designs": "what he designed for me", "setups": "my computers' apps and settings"}.items()}
KEPT_FOR_THEM["workspace/versions"] = "Older file versions"
# In the workspace, his own. Whatever else can be seen in there is something he made for them.
HIS = {"updates", "chrome", "pages-chrome", "plugins", "orders", ".jarvis_spending.json", "skills", "shared-memory", "reading", "podcasts", "bin", "clips", "replays", "reels", "changes", "fixes", "window", "wallpaper", "setup.json", ".jarvis_walk.json", ".jarvis_match.json", "explain_later"}
# What the makers' installers leave, and where each keeps its sign-in.
TOOLS = {
    "chatgpt": ((".codex",), ("Programs/OpenAI/Codex",), (".local/bin/codex",)),
    "claude": ((".claude", ".claude.json", ".local/share/claude", ".local/state/claude"), (), (".local/bin/claude", ".local/bin/claude.exe")),
}


def _says_something(file: Path) -> bool:
    """Not only the empty lists that he writes for everyone."""
    def full(x) -> bool:
        return any(map(full, x.values() if isinstance(x, dict) else x)) if isinstance(x, (dict, list)) else x not in (None, "", 0, False)

    try:
        return full(json.loads(file.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True  # it can't be told, so it is kept


def belongings(root: Path) -> list[Path]:
    """What in his folder is the user's."""
    found = [root / n for n in THEIRS] + [root / n for n in KEPT_FOR_THEM if (root / n).is_dir() or _says_something(root / n)]
    workspace = root / "workspace"
    if workspace.is_dir():
        found += sorted(p for p in workspace.iterdir() if not p.name.startswith(".") and p.name.lower() not in HIS and p not in found)
    return [p for p in found if p.is_file() and p.stat().st_size or p.is_dir() and any(f.is_file() for f in p.rglob("*"))]


def _copy(source, target):
    with file_io.staged(target) as part:
        shutil.copy2(file_io.ready(source), part)
    return target


def keep(root: Path, into: Path) -> Path | None:
    """Move what is theirs into a new folder in `into`. Where it went, or None if there was nothing."""
    theirs = belongings(root)
    if not theirs:
        return None
    to = next(p for n in range(1, 1000) if not (p := into / ("From Jarvis" if n == 1 else f"From Jarvis {n}")).exists())
    to.mkdir(parents=True)
    for p in theirs:
        name = KEPT_FOR_THEM.get(p.relative_to(root).as_posix(), p.name)
        at, n = to / name, 2
        while at.exists():
            at, n = to / f"{Path(name).stem} {n}{Path(name).suffix}", n + 1
        # Copied whole before the original goes, as Documents may be on another drive or in OneDrive.
        if p.is_dir():
            shutil.copytree(p, at, symlinks=True, copy_function=_copy)
            missing = [f for f in p.rglob("*") if f.is_file() and not f.is_symlink() and (at / f.relative_to(p)).stat().st_size != f.stat().st_size]
        else:
            _copy(p, at)
            missing = [p] if at.stat().st_size != p.stat().st_size else []
        if missing:
            raise OSError(f"{missing[0].name} wasn't copied whole")
        if p == root / "workspace" / "versions":
            from .version_store import handover
            handover(at)
    for p in theirs:
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    return to


def keep_skills(home: Path, into: Path) -> Path | None:
    """The skills they taught him are in Claude Code's own folder, which goes with Claude Code. Copied, as that one is deleted right after."""
    skills = home / ".claude" / "skills"
    if not skills.is_dir() or not any(skills.rglob("SKILL.md")):
        return None
    to = next(p for n in range(1, 1000) if not (p := into / ("skills" if n == 1 else f"skills {n}")).exists())
    shutil.copytree(skills, to, copy_function=_copy)
    return to


def put_there(root: Path) -> list[str]:
    """Which of the two tools his setup installed: "chatgpt", "claude"."""
    try:
        got = json.loads((root / "workspace" / "setup.json").read_text(encoding="utf-8")).get("installed") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [k for k in TOOLS if k in got]


def remove_tools(root: Path, home: Path | None = None, local: Path | None = None):
    home = home or Path.home()
    local = local or (Path(os.environ["LOCALAPPDATA"]) if os.environ.get("LOCALAPPDATA") else None)
    for key in put_there(root):
        in_home, in_local, links = TOOLS[key]
        for at in [*(home / n for n in (*in_home, *links)), *(local / n for n in in_local if local)]:
            try:
                shutil.rmtree(at, ignore_errors=True) if at.is_dir() and not at.is_symlink() else at.unlink(missing_ok=True)
            except OSError as e:  # Windows keeps a program that is open. Their notes have been moved by now, so this must not count as failing
                print(f"{at.name} couldn't be removed: {e.__class__.__name__}")


def take_icon_away():
    """His shortcuts, or his app on a Mac (app_icon.py, where there is one)."""
    import importlib.util

    if importlib.util.find_spec("jarvis.app_icon"):
        subprocess.run([sys.executable, "-m", "jarvis.app_icon", "--remove"], cwd=release.ROOT, stdin=subprocess.DEVNULL, timeout=120)


def sign_out():
    """The user's sign-in to GitHub, if they gave him one: out of the keychain, and cancelled. And the token of his Discord bot."""
    try:
        from . import certificates
        from .github import removed

        certificates.use_this_computers()
        removed()
    except Exception as e:  # he has to be removable whatever happens
        print("I couldn't remove the GitHub sign-in. Check authorised apps in GitHub.")
    try:
        from .discord_call import forget_bot

        forget_bot()
    except Exception as e:
        print("I couldn't remove the Discord sign-in. Check the bot in Discord.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="What is done before Jarvis's folder is deleted.")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--tools", action="store_true")
    parser.add_argument("--look", action="store_true", help="only say what there is, a line each")
    args = parser.parse_args(argv)
    root = release.ROOT
    if args.look:
        print("\n".join([*(f"theirs {p.name}" for p in belongings(root)), *(f"tool {k}" for k in put_there(root))]))
        return 0
    if not release.installed(root):
        print("This copy of Jarvis came from git. Delete its folder yourself.")
        return 2
    if args.keep:
        from .my_notes import documents

        to = keep(root, documents())
        if args.tools and "claude" in put_there(root):
            to = to or documents() / "From Jarvis"
            to = to if keep_skills(Path.home(), to) or to.exists() else None
        print(f"Kept in {to}" if to else "There was nothing of yours to keep.")
    if args.tools:
        remove_tools(root)
    sign_out()
    try:
        take_icon_away()
    except (OSError, subprocess.SubprocessError) as e:
        print(f"His icon couldn't be removed: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
