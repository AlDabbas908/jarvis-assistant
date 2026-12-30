"""Load and check config.yaml, and settings.yaml on top of it.

config.yaml comes with Jarvis. settings.yaml, if there is one beside it, holds only what is different for this user, laid out
the same way: the first-run setup writes it, and an update never touches it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import unreadable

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


class _SettingsLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    def flatten_mapping(self, node):
        # A section written twice counts as one, line by line. Taking only the second could lose an off switch in the first.
        seen, pairs = {}, []
        for key, value in node.value:
            name = key.value if key.tag == "tag:yaml.org,2002:str" else None
            if name in seen:
                before = pairs[seen[name]][1]
                if isinstance(before, yaml.MappingNode) and isinstance(value, yaml.MappingNode):
                    if before is not value:
                        before.value = before.value + value.value
                    continue
                blank = isinstance(value, yaml.ScalarNode) and value.value in ("", "~", "null")
                off = isinstance(before, yaml.ScalarNode) and before.value.lower() in ("false", "no", "off")
                if not (blank or off):  # said to be off anywhere, it is off
                    pairs[seen[name]] = key, value
                continue
            if name is not None:
                seen[name] = len(pairs)
            pairs.append((key, value))
        node.value = pairs
        super().flatten_mapping(node)


class _Wrong(ValueError):
    """What is wrong in the file, in words that name the setting."""


_SWITCH = {"yes": True, "true": True, "on": True, "1": True, "no": False, "false": False, "off": False, "0": False}


def _mapping(path: Path) -> dict:
    try:
        got = yaml.load(path.read_text(encoding="utf-8"), Loader=_SettingsLoader)
        if got is not None and not isinstance(got, dict):
            raise ValueError
        if path.name != SETTINGS and not (got or {}).get("routes"):
            raise ValueError
        # A section with nothing under it says nothing. Config.voice supplies an empty mapping.
        for section in [k for k, v in (got or {}).items() if v is None and k != "voice"]:
            del got[section]
        if (got or {}).get("voice") is not None and not isinstance(got["voice"], dict):
            raise _Wrong("voice needs its settings on the lines under it")
        for section in ("routes", "router", "codex", "claude", "actions"):
            if not isinstance((got or {}).get(section, {}), dict):
                raise _Wrong(f"{section} needs its settings on the lines under it")
        for spec in (got or {}).get("routes", {}).values():
            if not isinstance(spec, dict) or not isinstance(spec.get("claude", {}), dict):
                raise ValueError
            if "sandbox" in spec and spec["sandbox"] not in VALID_SANDBOXES:
                raise ValueError
            if path.name != SETTINGS and "model" not in spec:
                raise ValueError
        for section, keys in (("phone", ("enabled", "alert_text", "remote", "places")),
                              ("messages", ("enabled", "whatsapp", "discord", "read", "alerts")),
                              ("memory", ("learn",)), ("projects", ("confirm",)),
                              ("look_back", ("enabled",)), ("double_files", ("enabled",)),
                              ("file_jobs", ("enabled", "pdf_to_word", "pdf_pages", "pdf_stamps", "gifs")),
                              ("photo_collage", ("enabled",)), ("teleprompter", ("enabled",)),
                              ("what_colour", ("enabled",)), ("app_shortcuts", ("enabled", "look_up")),
                              ("word_list", ("enabled",)), ("timeline", ("enabled",)), ("join_tables", ("enabled",)),
                              ("clean_table", ("enabled",)),
                              ("compare_folders", ("enabled",)), ("speed", ("retry_odd_answers",)),
                              ("same_letter", ("enabled",)), ("making", ("enabled", "speaker_notes")),
                              ("hands_free", ("enabled",)), ("busy_replies", ("enabled",)),
                              ("sharing", ("enabled",)), ("my_voice", ("enabled",)), ("guard", ("enabled",))):
            spec = (got or {}).get(section, {})
            if not isinstance(spec, dict):
                raise _Wrong(f"{section} needs its settings on the lines under it")
            for k in keys:
                if k in spec and type(spec[k]) is not bool:  # even the string "false" is true to a permission check
                    if (word := str(spec[k]).strip().lower()) not in _SWITCH:
                        raise _Wrong(f"{section}.{k} has to be true or false")
                    spec[k] = _SWITCH[word]
        excluded = (got or {}).get("double_files", {}).get("exclude", [])
        if not isinstance(excluded, list) or not all(isinstance(p, str) and p.strip() for p in excluded):
            raise _Wrong("double_files.exclude has to be a list of folders")  # a single string would be treated as one path per character
        return got or {}
    except (yaml.YAMLError, TypeError, ValueError, RecursionError) as e:
        # A new empty settings file could silently re-enable permissions. Leave the original in place.
        copy = unreadable.keep(path)
        line = getattr(getattr(e, "problem_mark", None), "line", None)
        where = f": {e}" if isinstance(e, _Wrong) else f". Look at line {line + 1}" if line is not None else ""
        raise ValueError(f"I couldn't read {path.name}{where}. I've kept it as {copy.name}. Repair the original before starting me.") from None


def read_settings(folder: Path = ROOT) -> dict:
    """The user's own settings.yaml. {} if there is none."""
    try:
        return _mapping(Path(folder) / SETTINGS)
    except FileNotFoundError:
        return {}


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
    raw = _mapping(path)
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
