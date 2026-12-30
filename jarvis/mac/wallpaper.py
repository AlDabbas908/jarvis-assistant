"""The desktop windows in Jarvis.app. No window titles, conversation or commands go to their pages."""
from __future__ import annotations

from ..hud.wall_windows import covered
from ..version_fs import saving_power
from ..wake_up import plugged_in
from . import native


def visible(wall):
    """Visible screens in Quartz coordinates, including those left of or above the main display."""
    try:
        if saving_power() or not wall.on_battery and not plugged_in():
            return []
        screens = native.screens()
        by = [w["rect"] for w in native.on_screen()]
        return [list(s["full"]) for s in screens
                if (wall.where == "all" or s["main"] == (wall.where == "main") or len(screens) == 1)
                and not covered(s["work"], by)]
    except Exception:
        return []  # displays may be changing, or power unknown. Try again with the next bar update.


def scene(hud):
    """Only what moves him. The top bar adds at most one optional label after its final privacy check."""
    bus, stage = hud.bus, hud.stage
    if bus.voice or bus.state == "speaking":
        phase = "speaking"
    elif bus.state == "listening" or bus.mic.get("mode") == "open":
        phase = "listening"
    elif bus.state in ("routing", "thinking", "transcribing"):
        phase = "thinking"
    else:
        phase = "idle"
    return {"where": hud.wallpaper.where, "visible": visible(hud.wallpaper), "phase": phase, "colour": stage.colour,
            "form": stage.form, "space": stage.space, "still": hud.easy.now()["movement"] == "less"}
