"""The user's own playlist, by a phrase: "drop my needle".

The first time he asks which of their Spotify playlists that is, plays it, and remembers it. "Make Gym my needle" changes it, "what's my
needle?" says which it is. A pipeline of the user's own for the phrase comes first. No model is asked. Which one it is stays in
workspace/.jarvis_needle.json, and is only kept once it has really played.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .actions.playlists import bare, find

ANSWER = 180   # seconds a bare name still answers "which playlist?"
LONGEST = 80   # letters of a playlist's name

_WHERE = r"(?P<where> (?:on|through|to|over) (?:my |the )?.+)?"
_DROP = re.compile(rf"(?:drop|put down|lower) (?:my|the|that|a) needle{_WHERE}|needle drop{_WHERE.replace('where', 'where2')}", re.I)
_SET = (re.compile(r"(?:make|use) (?P<x>.+?) (?:as )?my needle", re.I), re.compile(r"my needle(?:'s| is| should be) (?P<x>.+)", re.I),
        re.compile(r"(?:change|set|switch) my needle to (?P<x>.+)", re.I))
_WHICH = re.compile(r"(?:what|which)(?:'s| is)?(?: playlist is)? my needle(?: playlist| set to)?|(?:change|set|switch) my needle", re.I)
_LEAD = re.compile(r"^(?:(?:um|uh|oh|ok|okay|yeah|yes|please|it's|it is|that's|that would be|make it|call it|play|use|put on|the one called|it's called)[, ]+)+", re.I)
_NO = re.compile(r"(?:no|nothing|none|cancel|stop|forget it|never ?mind|not now|leave it|don't)(?: thanks| thank you| sir)*", re.I)
_ELSE = re.compile(r"^(?:what|who|where|when|why|how|is|are|do|does|did|can|could|will|would|should|open|close|send|remind|set|turn|tell|show|message|email)\b", re.I)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u2019", "'")).strip(" .!?,\"\u201c\u201d")


class Needle:
    def __init__(self, playlist: str = "", file: Path | None = None, user: str = "sir", names=lambda: [], clock=time.monotonic):
        """playlist: from config.yaml. file: where the one they named is kept; None: not at all. names: the user's playlists, as far as they are known."""
        self.file, self.user, self.names, self.clock = file, user, names, clock
        self.playlist, self._asked, self._where = playlist, -1e9, ""
        try:
            self.playlist = str(json.loads(file.read_text(encoding="utf-8"))["playlist"])[:LONGEST] or playlist if file else playlist
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def handle(self, text: str) -> tuple[str, str, str] | None:
        """("say", words, "") or ("play", the playlist's name, " on my headset" or ""), or None if this isn't about it."""
        t = _plain(text)
        waiting, self._asked = self.clock() - self._asked < ANSWER, -1e9
        m = _DROP.fullmatch(t)
        if m:
            where = m["where"] or m["where2"] or ""
            if self.playlist:
                return "play", self.playlist, where
            return self._ask(where)
        if _WHICH.fullmatch(t):
            if re.match(r"(?:change|set|switch)", t, re.I) or not self.playlist:
                return self._ask("")
            return "say", f"It's {self.playlist}, {self.user}. Say make another one my needle to change it.", ""
        m = next((m for rx in _SET if (m := rx.fullmatch(t))), None)
        if m:
            return self._named(m["x"], "")
        if waiting:
            if _NO.fullmatch(t):
                return "say", f"Very well, {self.user}.", ""
            said = _LEAD.sub("", t)
            if text.strip().endswith("?") or _ELSE.match(said) or len(said.split()) > 7:
                return None  # on to something else
            return self._named(said, self._where)
        return None

    def _ask(self, where: str):
        self._asked, self._where = self.clock(), where
        return "say", f"Which of your Spotify playlists should that play, {self.user}? Just say its name, and I'll remember it.", ""

    def _named(self, said: str, where: str):
        name = bare(said)[:LONGEST] or ""
        if not name:
            return self._ask(where)
        known = self.names()
        return "play", (find(name, known)[0] if known else None) or name, where

    def again(self, where: str):
        """It didn't come on. Another name may still follow."""
        self._asked, self._where = self.clock(), where

    def played(self, name: str):
        """It came on, so this is the one from now on."""
        if name == self.playlist:
            return
        self.playlist = name
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps({"playlist": name}, ensure_ascii=False), encoding="utf-8")
            except OSError as e:
                print(f"[needle] not saved: {e}")


def make_needle(cfg, names=lambda: [], keep: bool = True) -> Needle | None:
    """From `needle:` in config.yaml (on when it's missing)."""
    s = cfg.raw.get("needle") or {}
    if not s.get("enabled", True):
        return None
    return Needle(str(s.get("playlist") or "").strip(), cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_needle.json" if keep else None,
                  cfg.raw.get("user_name", "sir"), names)
