"""What config.yaml used to say by itself, for a copy that was in use before those settings became neutral.

Jarvis came set for a student in Jordan doing the IB. Now he comes set for anyone, and the first-run setup asks. A copy that was in use
before would lose its country code, its level and the news from home, so on the first start of this version they go into its settings.yaml:
only the ones its own files say nothing about, and only once. A new copy gets nothing. settings.yaml is never changed otherwise.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from . import release
from .config import ROOT, read_settings, save_settings

MARK = ".jarvis_carried.json"
# (where, what it was, what it is now)
WAS = ((("messages", "country_code"), 962, ""), (("quiz", "level"), "IB Diploma", ""), (("debate", "level"), "IB Diploma", ""),
       (("paper", "sections"), ["home", "world", "technology"], ["world", "technology"]))


def _at(d: dict, path: tuple):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def carry(workspace: Path, root: Path = ROOT) -> list[str]:
    """The settings that were written down, like ["quiz.level"]. The settings have to be read again if there are any."""
    if (workspace / MARK).exists():
        return []
    in_use = not release.installed(root) and any(workspace.glob(".jarvis_*.json"))  # no copy from the installer is older than this
    try:
        mine, own = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8")) or {}, read_settings(root)
        found = [(path, was) for path, was, now in WAS if _at(own, path) is None and _at(mine, path) == now] if in_use else []
        more: dict = {}
        for (section, key), was in found:
            more.setdefault(section, {})[key] = was
        if more:
            save_settings(more, root)
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / MARK).write_text(json.dumps({"carried": more}, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError, yaml.YAMLError) as e:  # tried again at the next start; he starts all the same
        print(f"[settings] couldn't write down your earlier settings: {e}")
        return []
    return [".".join(path) for path, _ in found]
