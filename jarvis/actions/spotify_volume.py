"""Spotify's own volume, apart from the PC's: "Spotify to full volume", "turn Spotify down a bit".

It moves the slider in the Spotify app through Windows' accessibility tools, so the app can stay where it is.
Now and then the app shows Windows none of its controls. Then it is brought forward and its own keys are used.
"""
from __future__ import annotations

import re
import time

from .music import _bring_forward, _in_front, _window, _windows
from .pc import IS_WINDOWS, ActionError

_SET = """
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$auto = [Windows.Automation.AutomationElement]
$window = $auto::FromHandle([IntPtr]{window})
$sliders = New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, [Windows.Automation.ControlType]::Slider)
foreach ($try in 1..10) {{
  $slider = $window.FindAll('Descendants', $sliders) | Where-Object {{ $_.Current.Name -eq 'Change volume' }} | Select-Object -First 1
  if ($slider -and $slider.Current.IsEnabled) {{
    $range = $slider.GetCurrentPattern([Windows.Automation.RangeValuePattern]::Pattern)
    {change}
    [int][Math]::Round(100 * $range.Current.Value); exit
  }}
  Start-Sleep -Milliseconds 300
}}
"""

_MINE = r"(?:the |my )?spotify(?:'s)?"
_ALL = rf"(?:{_MINE}(?: volume)?|(?:the )?volume (?:on|of|in|for) {_MINE})"
_LEVEL = r"(?P<level>[\w-]+(?: [\w-]+)?)"
_TO = re.compile(rf"(?:(?:set|turn|put|change|raise|lower|bring|crank) )?{_ALL}(?: up| down)?(?: to| at| on)? (?:(?:the )?(?P<most>max|maximum|full)(?: volume)?|{_LEVEL}?(?: ?%| percent)?)")
_MOST_ON = re.compile(rf"(?:play |put )?(?:max|maximum|full) volume (?:on|in|for) {_MINE}")
_MAX_OUT = re.compile(rf"max (?:it |that |the (?:volume|sound) )?(?:out|up)(?: all the way)? (?:on|in|for) {_MINE}(?: (?:the )?app)?|max(?: out)? {_ALL}(?: (?:the )?app)?")
_BY = re.compile(rf"turn {_ALL} (?P<a>up|down)(?P<lot> a lot)?(?: a bit| a little)?|"
                 rf"turn (?P<b>up|down) {_ALL}|"
                 rf"(?:turn|put|bring) (?:the )?volume (?P<c>up|down) (?:on|in|for) {_MINE}|{_MINE} (?:volume )?(?P<d>up|down)")


def asked(text: str):
    """The action for a request about only Spotify's volume, or None."""
    from .runner import Action, _percent, normalize  # it needs this module

    t = re.sub(r"^(?:(?:well|no|and|just|now|ok|okay|alright|then)[, ]+)+", "", normalize(text.replace("’", "'")))
    if "spotify" not in t:
        return None
    if (m := _BY.fullmatch(t)):
        return Action("volume", next(g for g in m.group("a", "b", "c", "d") if g), text="spotify", count=30 if m["lot"] else 10)
    if re.match("max", t) and _MAX_OUT.fullmatch(t):
        return Action("volume", "set", text="spotify", count=100)
    m = _TO.fullmatch(t)
    level = 100 if _MOST_ON.fullmatch(t) or (m and m["most"]) else _percent(re.sub(" ?%| percent$", "", m["level"])) if m and m["level"] else None
    return Action("volume", "set", text="spotify", count=level) if level is not None else None


def current(pc) -> int | None:
    """Read only. Don't launch the app, bring it forward or use a key as a fallback."""
    if IS_WINDOWS and (windows := _windows()):
        now = pc._powershell(_SET.format(window=int(windows[0][0]), change=""), 25).strip()
        if now.isdigit() and int(now) <= 100:
            return int(now)


def change(pc, how: str, amount: int) -> int | None:
    """up or down by `amount` percent, or set to it. Returns the volume it is at now, or None if that can't be seen."""
    if not IS_WINDOWS:
        raise ActionError("I can only do that on Windows.")
    if how not in ("up", "down", "set"):
        raise ActionError(f"I can't do {how} on just Spotify.")
    amount = max(0, min(100, int(amount or (0 if how == "set" else 10)))) / 100
    level = {"set": f"{amount}", "up": f"($range.Current.Value + {amount})", "down": f"($range.Current.Value - {amount})"}[how]
    window = _window(pc)
    write = f"$range.SetValue([Math]::Max([double]0, [Math]::Min([double]1, [double]({level}))))\n    Start-Sleep -Milliseconds 400"
    now = pc._powershell(_SET.format(window=int(window), change=write), 25).strip()
    return int(now) if now.isdigit() else _by_keys(pc, window, how, round(amount * 10))


def _by_keys(pc, window: int, how: str, tenths: int) -> int | None:
    """With Ctrl+Up and Ctrl+Down, a tenth each."""
    _bring_forward(pc)
    presses = {"up": [("ctrl+up", max(1, tenths))], "down": [("ctrl+down", max(1, tenths))],
               "set": [("ctrl+up", 14)] if tenths >= 10 else [("ctrl+down", 14), ("ctrl+up", tenths)]}[how]
    for keys, times in presses:
        for _ in range(times):
            if _in_front() != window:  # they'd do something else in another app
                raise ActionError("I couldn't reach Spotify's volume.")
            pc.press(keys)
            time.sleep(0.15)
    return tenths * 10 if how == "set" else None
