"""The first-run setup, for someone who has just installed Jarvis: he introduces himself, learns their name, checks that they can
hear each other, and helps them sign in to their own ChatGPT or Claude and whatever else they use.

It has his window to itself, before the rest of him is loaded. What they choose goes into settings.yaml (choices.py), and what they
have done so far into workspace/setup.json, so it can be closed and carried on with later. "Run your setup" opens it again.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from .. import release, unreadable
from ..config import ROOT

FILE = "setup.json"
_keeping = threading.Lock()


def folder(cfg) -> Path:
    return cfg.path(cfg.codex.get("workspace", "./workspace"))


def kept(workspace: Path) -> dict:
    """What setup.json says: {"answers": {...}, "done": "2026-12-24T10:00:00", "installed": ["codex"], "left": [...]}."""
    try:
        got = json.loads((workspace / FILE).read_text(encoding="utf-8"))
        if not isinstance(got, dict) or not isinstance(got.get("answers", {}), dict):
            raise ValueError
        return got
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        unreadable.keep(workspace / FILE, move=True)
        return {}


def keep(workspace: Path, **more) -> dict:
    with _keeping:
        data = {**kept(workspace), **more}
        workspace.mkdir(parents=True, exist_ok=True)
        part = workspace / (FILE + ".part")
        part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, workspace / FILE)
        return data


def needed(cfg, asked: bool = False) -> bool:
    """asked: they want to go through it again. By itself it opens only for a copy from the installer, the first time."""
    return asked or bool(release.installed(ROOT) and not kept(folder(cfg)).get("done"))


def afterwards(cfg) -> dict | None:
    """What was left for once he is running, told once: {"card": {...}, "ask": [...]}. None on every other start."""
    left = kept(folder(cfg)).get("left")
    if not left:
        return None
    keep(folder(cfg), left=None)
    return left


def finish(cfg, answers: dict, left: dict):
    keep(folder(cfg), answers=answers, left=left, done=datetime.now().isoformat(timespec="seconds"))
