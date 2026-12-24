"""Which app on a Mac is a game: the ones whose maker says so, those in Steam's folder, and the names games.py knows."""
from __future__ import annotations

import functools
import plistlib
from pathlib import Path

from ..actions.pc import ActionError
from . import native


@functools.lru_cache(256)
def _says_game(path: str) -> bool:
    """Every app from the App Store, and many others, names its kind: "public.app-category.role-playing-games"."""
    try:
        with open(Path(path) / "Contents/Info.plist", "rb") as f:
            return str(plistlib.load(f).get("LSApplicationCategoryType", "")).endswith("games")
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False


def _game(app: str, path: str, extra=(), never=()) -> str | None:
    from ..games import game_name

    if app.lower() in {n.lower().removesuffix(".exe").removesuffix(".app") for n in never}:
        return None
    if _says_game(path) or app.lower() in {n.lower().removesuffix(".exe").removesuffix(".app") for n in extra}:
        return app
    return game_name(path.removesuffix(".app") + ".exe", app, (), extra, never)


def running(extra=(), never=()) -> str | None:
    try:
        return next((g for _, app, path in native.running_apps() if (g := _game(app, path, extra, never))), None)
    except ActionError:
        return None


def front(extra=(), never=()) -> tuple[str, int] | None:
    """(name, process id) of the game filling the screen."""
    try:
        w = next(iter(native.on_screen()), None)
        if not w:
            return None
        width, height = w["rect"][2] - w["rect"][0], w["rect"][3] - w["rect"][1]
        if not any(width >= s["full"][2] - s["full"][0] and height >= 0.95 * (s["full"][3] - s["full"][1]) for s in native.screens()):  # beside the notch it's a little less
            return None
        name = next((g for pid, app, path in native.running_apps() if pid == w["pid"] and (g := _game(app, path, extra, never))), None)
        return (name, w["pid"]) if name else None
    except ActionError:
        return None
