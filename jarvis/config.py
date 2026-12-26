"""Load and check config.yaml, and settings.yaml on top of it.

config.yaml comes with Jarvis. settings.yaml, if there is one beside it, holds only what is different for this user, laid out
the same way: the first-run setup writes it, and an update never touches it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = "settings.yaml"
VALID_PREFER = {"chatgpt", "claude", "balanced"}
VALID_SANDBOXES = {"read-only", "workspace-write"}


@dataclass
class Route:
    name: str
    description: str
    model: str
    effort: str = "low"
    sandbox: str = "read-only"
    keywords: list[str] = field(default_factory=list)
    ack: list[str] = field(default_factory=list)  # lines said while a slow model works
    fast: bool = False  # ask Codex for Fast mode (quicker, uses more of the plan)
    claude_model: str = ""  # the Claude model for the same work ("" = this route stays on ChatGPT)
    claude_effort: str = "low"
    prefer: str = "chatgpt"  # chatgpt, claude or balanced (whichever plan has more left)
    service: str = "ChatGPT"  # which one `model` belongs to; set when a request is sent (services.py)


@dataclass
class Config:
    raw: dict
    routes: dict[str, Route]
    folder: Path = ROOT  # where its config.yaml and settings.yaml are

    def __getitem__(self, key):
        return self.raw[key]

    @property
    def codex(self) -> dict:
        return self.raw.get("codex", {})

    @property
    def claude(self) -> dict:
        return self.raw.get("claude") or {}

    @property
    def router(self) -> dict:
        return self.raw.get("router", {})

    @property
    def voice(self) -> dict:
        return self.raw.get("voice") or {}

    def path(self, value: str) -> Path:
        """Resolve a path from the config relative to the project folder."""
        p = Path(value).expanduser()
        return p if p.is_absolute() else ROOT / p


def _lines(value) -> list[str]:
    if not value:
        return []
    return [str(v) for v in value if v] if isinstance(value, list) else [str(value)]


def on_top(base: dict, more: dict) -> dict:
    """`base` with the settings in `more` put over it, section by section."""
    out = dict(base)
    for k, v in more.items():
        out[k] = on_top(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def read_settings(folder: Path = ROOT) -> dict:
    """The user's own settings.yaml. {} if there is none."""
    try:
        got = yaml.safe_load((Path(folder) / SETTINGS).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise ValueError(f"{SETTINGS} can't be read: {e}") from e
    if got is not None and not isinstance(got, dict):
        raise ValueError(f"{SETTINGS} should hold settings like those in config.yaml.")
    return got or {}


def save_settings(more: dict, folder: Path = ROOT):
    """Put these over what settings.yaml holds: save_settings({"voice": {"speech_speed": 1.3}}). They count from the next start."""
    _write_settings(on_top(read_settings(folder), more), folder)


def drop_settings(keys, folder: Path = ROOT):
    """Take these out of settings.yaml ("voice.speech_speed"), so that what config.yaml says counts again."""
    kept = read_settings(folder)
    for key in keys:
        *into, last = key.split(".")
        at = kept
        for part in into:
            at = at.get(part) if isinstance(at, dict) else None
        if isinstance(at, dict):
            at.pop(last, None)
    _write_settings({k: v for k, v in kept.items() if v != {}}, folder)


def _write_settings(settings: dict, folder: Path):
    at = Path(folder) / SETTINGS
    text = ("# Your own settings, over those in config.yaml. Anything there can be set here, laid out the same way.\n"
            "# Updates leave this file alone.\n" + yaml.safe_dump(settings, allow_unicode=True, sort_keys=False))
    part = at.with_name(at.name + ".part")
    part.write_text(text, encoding="utf-8")
    os.replace(part, at)


def load_config(path: str | Path | None = None) -> Config:
    path = Path(path) if path else ROOT / "config.yaml"
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    raw = on_top(raw, read_settings(path.parent))
    # Inside he is always Jarvis; what the user calls him goes on at the doors (known_as.py).
    raw["known_as"], raw["assistant_name"] = str(raw.get("known_as") or raw.get("assistant_name") or "Jarvis"), "Jarvis"
    raw["user_name"] = str(raw.get("user_name") or "sir")  # left blank by hand, nothing could be said, and he wouldn't start

    routes: dict[str, Route] = {}
    for name, spec in (raw.get("routes") or {}).items():
        if not spec or "model" not in spec:
            raise ValueError(f"Route '{name}' in {path} needs a model.")
        sandbox = spec.get("sandbox", "read-only")
        if sandbox not in VALID_SANDBOXES:
            raise ValueError(f"Route '{name}': sandbox must be one of {sorted(VALID_SANDBOXES)}.")
        prefer = str(spec.get("prefer", "chatgpt")).lower()
        if prefer not in VALID_PREFER:
            raise ValueError(f"Route '{name}': prefer must be one of {sorted(VALID_PREFER)}.")
        claude = spec.get("claude") or {}
        routes[name] = Route(
            name=name,
            description=spec.get("description", ""),
            model=spec["model"],
            effort=str(spec.get("effort", "low")),
            sandbox=sandbox,
            keywords=[k.lower() for k in spec.get("keywords", []) or []],
            ack=_lines(spec.get("ack")),
            fast=bool(spec.get("fast", False)),
            claude_model=str(claude.get("model", "")),
            claude_effort=str(claude.get("effort", "low")),
            prefer=prefer,
        )
    if not routes:
        raise ValueError(f"{path} defines no routes.")

    fallback = (raw.get("router") or {}).get("fallback_route", next(iter(routes)))
    if fallback not in routes:
        raise ValueError(f"router.fallback_route '{fallback}' is not a route.")
    return Config(raw=raw, routes=routes, folder=path.parent)
