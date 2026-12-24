"""How much of a plan has been used, as reported by Codex or Claude Code."""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Meter:
    kind: str                       # "session" (a few hours), "weekly_all", or the service's own name
    percent: float
    resets_at: float | None = None  # unix time
    model: str = ""                 # set when the meter is for one model family only, e.g. "Opus"

    def now(self) -> float:
        """Percent used, or 0 once the window has started again."""
        return 0.0 if self.resets_at and self.resets_at <= time.time() else self.percent

    def covers(self, model: str) -> bool:
        return not self.model or self.model.lower() in model.lower()


def codex_meters(reply: dict) -> list[Meter]:
    """Meters from the app server's account/rateLimits/read."""
    limits = reply.get("rateLimits") or {}
    out = []
    for name in ("primary", "secondary"):
        w = limits.get(name)
        if w:
            days = (w.get("windowDurationMins") or 0) / 1440
            out.append(Meter("weekly_all" if days >= 6 else "session", float(w.get("usedPercent") or 0), w.get("resetsAt")))
    if out and reply.get("ordinaryUsageAllowed") is False:
        max(out, key=lambda m: m.percent).percent = 100.0
    return out
