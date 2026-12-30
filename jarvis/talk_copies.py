"""Scrub Jarvis recovery copies. Never walk user folders or change a reminder,
a message, a user backup, a version history or the other computer's file."""
from __future__ import annotations

import json
from pathlib import Path

from . import file_io
from .known import BY_KEY, _copies, _workspace
from .personality import normalize


def _stores(b):
    for key in ("facts", "corrections", "taste", "talk", "habits", "heard", "diary", "deeds", "dictations", "routines"):
        yield from BY_KEY[key].files
    for owner in (b.memory, b.cache, b.corrections, b.taste, b.habits, b.deeds, b.pipelines, b.heard_names,
                  b.doing, b.notes, getattr(b, "shared", None), b.diary, getattr(b.dictation, "past", None)):
        path = getattr(owner, "path", None) or getattr(owner, "file", None)
        if isinstance(path, Path) and path.parent == _workspace(b):
            yield path.name


def _replace(path, data):
    file_io.write(path, data, replace=True)


def _linked(path):
    return path.is_symlink() or path.is_junction()


def _copies_of(b):
    root = _workspace(b)
    names = {n for n in _stores(b) if n and n.endswith((".json", ".md"))}
    # notes.md and pipelines.json normally sit beside config.yaml, outside
    # the workspace. Only their own recovery suffixes belong to Jarvis.
    if b.notes and isinstance(b.notes.path, Path):
        names.add(b.notes.path.name)
        yield b.notes.path.with_name(b.notes.path.name + ".new.bak")
    if b.pipelines and isinstance(b.pipelines.path, Path):
        path = b.pipelines.path
        names.add(path.name)
        for ext in (".tmp", ".bad"):
            yield path.with_name(path.name + ext)
    for saved in _copies(b):
        if _linked(saved):
            continue
        if saved.is_dir() and saved.name.startswith("before-linking-"):
            yield from (f for f in saved.iterdir() if f.name in names)
        elif any(saved.name.startswith(n + ".") or saved == (root / n).with_suffix(".unreadable") for n in names):
            yield saved
    for name in names:
        if not name.startswith(".jarvis_"):
            continue
        for ext in (".new", ".tmp", ".new.bak", ".part"):
            yield root / (name + ext)
            yield (root / name).with_suffix(ext)
    if b.log.enabled:
        yield from b.log.folder.glob("jarvis-*.jsonl.new")


def clean(selection):
    phrases = selection.removed | set(selection.words)
    removed = {normalize(p) for p in phrases if p and len(p) >= 4}

    def redacted(value):
        if isinstance(value, str):
            return "" if normalize(value) in removed or selection.matches(value) else value
        if isinstance(value, list):
            return [redacted(v) for v in value]
        if isinstance(value, dict):
            if value.get("event") == "exchange" and not selection.during(value.get("ts")):
                return value
            return {k: redacted(v) if k not in ("reminders", "later", "my_notes") else v
                    for k, v in value.items() if normalize(k) not in removed}
        return value

    for path in set(_copies_of(selection.brain)):
        if _linked(path) or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        try:
            value = json.loads(text)
        except ValueError:
            # An incomplete JSON write can be just one line. Preserve the
            # unrelated data even if the enclosing record cannot be parsed.
            new = text
            for phrase in sorted(phrases, key=len, reverse=True):
                if len(phrase.strip()) >= 4:
                    new = new.replace(phrase, "").replace(json.dumps(phrase)[1:-1], "")
        else:
            scrubbed = redacted(value)
            new = text if value == scrubbed else json.dumps(scrubbed, ensure_ascii=False)
        if text != new:
            _replace(path, new)
