"""Read Chromium's AppleScript objects in the user's running process. Safari has no reliable private-window flag."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..actions.pc import ActionError
from ..actions.windows import BROWSERS, is_display
from ..tab_plan import Tab
from . import native, osa
from .desktop import SCRIPTED

_BROWSERS = {**SCRIPTED, "chromium.exe": "Chromium", "opera.exe": "Opera", "arc.exe": "Arc"}

# Scripting Bridge addresses the *process*, even when Jarvis has a second copy of Chrome open.
# JSON keeps a tab title containing tabs, quotes or newlines in a single field. Missing flags stay unknown.
_SCRIPT = '''
use framework "Foundation"
use framework "ScriptingBridge"
use scripting additions
on checkError(obj)
    set problem to obj's lastError()
    if problem is not missing value then error "Browser didn't answer" number (problem's code() as integer)
end checkError
on flagValue(props, choices)
    repeat with k in choices
        set v to props's objectForKey:(contents of k)
        if v is not missing value then
            if (v as text) is in {"0", "false"} then return 0
            if (v as text) is in {"1", "true"} then return 1
        end if
    end repeat
    return -1
end flagValue
on run argv
    set browserProcess to current application's SBApplication's applicationWithProcessIdentifier:((item 1 of argv) as integer)
    if browserProcess is missing value or not (browserProcess's isRunning() as boolean) then return "[]"
    set rows to current application's NSMutableArray's array()
    set wins to browserProcess's |windows|()
    set n to wins's |count|()
    my checkError(browserProcess)
    repeat with wi from 1 to n
        set w to wins's objectAtIndex:(wi - 1)
        if (w's mode() as text) is "normal" then
            set wid to w's |id|() as integer
            if (item 2 of argv is "look") or ((wid as text) is item 3 of argv) then
                set frame to {}
                try
                    set {{x, y}, {width_, height_}} to (w's |bounds|()) as list
                    set frame to {x, y, x + width_, y + height_}
                end try
                set w to wins's objectWithID:wid
                if (w's mode() as text) is not "normal" then return "[]"
                set ts to w's tabs()
                set tabCount to ts's |count|() as integer
                set active to w's activeTabIndex() as integer
                set frontTitle to (w's activeTab()'s title()) as text
                if frontTitle is not "Jarvis" and frontTitle does not start with "Jarvis at work" then
                    repeat with i from 1 to tabCount
                        set t to ts's objectAtIndex:(i - 1)
                        set tid to t's |id|() as integer
                        if item 2 of argv is "look" or ((tid as text) is item 4 of argv and (i as text) is item 5 of argv) then
                            set pn to -1
                            set au to -1
                            try
                                set props to t's properties()
                                set pn to my flagValue(props, {"pinned", "isPinned"})
                                set au to my flagValue(props, {"audible", "isAudible", "audioPlaying"})
                            end try
                            set ttl to t's title() as text
                            set addr to t's |URL|() as text
                            my checkError(browserProcess)
                            if item 2 of argv is "focus" then
                                set exactURL to current application's NSString's stringWithString:addr
                                if not (exactURL's isEqualToString:(item 6 of argv)) then return "[]"
                                if (w's mode() as text) is not "normal" or ((ts's objectAtIndex:(i - 1))'s |id|() as integer) is not tid then return "[]"
                                w's setActiveTabIndex:i
                                w's setIndex:1
                                browserProcess's activate()
                                my checkError(browserProcess)
                                return "[true]"
                            end if
                            if item 2 of argv is "close" then
                                considering case
                                    if addr is not item 6 of argv or ttl is not item 7 of argv then return "[]"
                                end considering
                                if pn is 1 or au is 1 or i is active or (w's mode() as text) is not "normal" then return "[]"
                                if (pn is not 0 or au is not 0) and (item 8 of argv is not "checked" or frame is {}) then return "[]"
                                -- Address by ID again, never close whatever now occupies the slot.
                                set stable to ts's objectWithID:tid
                                if (w's activeTabIndex() as integer) is i or ((ts's objectAtIndex:(i - 1))'s |id|() as integer) is not tid then return "[]"
                                set exactURL to current application's NSString's stringWithString:(stable's |URL|())
                                if not (exactURL's isEqualToString:(item 6 of argv)) then return "[]"
                                stable's |close|()
                                my checkError(browserProcess)
                                if (stable's |exists|() as boolean) then return "[]"
                                return "[true]"
                            end if
                            rows's addObject:{(w's mode() as text), wid, i, tid, ttl, addr, active, pn, au, frame, frontTitle, tabCount}
                        end if
                    end repeat
                end if
            end if
        end if
    end repeat
    my checkError(browserProcess)
    set bytes to current application's NSJSONSerialization's dataWithJSONObject:rows options:0 |error|:(missing value)
    return (current application's NSString's alloc()'s initWithData:bytes encoding:4) as text
end run
'''


def script(pid, operation, *args):
    return json.loads(osa(_SCRIPT, str(pid), operation, *args, own_handler=True))


def strip_flags(pid, frame, front_title):
    """Match a normal script window by process, unique rectangle and front title. Read only its tab strip."""
    if len(frame) != 4 or not native.may_control():
        return []
    matches = [w for w in native.ax_windows(pid).values() if native.rect_of(w) == tuple(frame)]
    if len(matches) != 1:
        return []
    name = native.get(matches[0], "AXTitle")
    if name != front_title and name not in {f"{front_title} - {brand}" for brand in _BROWSERS.values()}:
        return []
    todo = [matches[0]]
    for _ in range(100):
        if not todo:
            break
        element = todo.pop()
        role = native.get(element, "AXRole")
        if role == "AXTabGroup":
            tabs = native.get(element, "AXTabs") or [child for child in native.get(element, "AXChildren") or ()
                                                     if native.get(child, "AXRole") in ("AXRadioButton", "AXTab")]
            if tabs:
                out = []
                for item in tabs:
                    title, description, help_, selected = native.several(item, ("AXTitle", "AXDescription", "AXHelp", "AXValue"))
                    words = {str(s) for s in (title, description, help_) if s}
                    close = False
                    for child in native.get(item, "AXChildren") or ():
                        role, name, desc, enabled = native.several(child, ("AXRole", "AXTitle", "AXDescription", "AXEnabled"))
                        if role == "AXButton" and enabled and (name in ("Close", "Close tab") or desc in ("Close", "Close tab")):
                            close = True
                        else:
                            words.update(str(s) for s in (name, desc) if s)
                    out.append((words, close, selected))
                return out
        # The web page, sheets, alerts and toolbars cannot contain the browser's tab strip.
        if role in ("AXWindow", "AXGroup", "AXSplitGroup", "AXTabGroup"):
            todo.extend(native.get(element, "AXChildren") or ())
    return []


class MacTabs:
    may_select = False

    def __init__(self, desktop, *, run=script, running=native.running_apps, flags=strip_flags):
        self.desktop, self.run, self.running, self.flags = desktop, run, running, flags

    def _apps(self):
        import psutil

        own = getattr(self.desktop.pc, "own_chrome", None)
        for pid, name, path in self.running():
            exe = native.exe_of(Path(path).stem or name)
            if exe not in BROWSERS | _BROWSERS.keys() | {"safari.exe"}:
                continue
            if own:
                try:
                    args = psutil.Process(pid).cmdline()
                    if not args or any(str(own.folder).casefold() in a.casefold() for a in args):
                        continue
                except psutil.Error:
                    continue
            yield pid, exe

    def scan(self):
        tabs, notes = [], []
        for pid, exe in self._apps():
            if exe not in _BROWSERS:
                notes.append("I left Safari out because it doesn't identify its private windows." if exe == "safari.exe" else
                             "I left out a browser whose private windows I can't recognise.")
                continue
            try:
                tabs.extend(self._read(pid, exe))
            except ActionError as e:
                notes.append(str(e))
            except Exception:
                notes.append(f"I couldn't read the tabs in {_BROWSERS[exe]}.")
        return tabs, list(dict.fromkeys(notes))

    def _read(self, pid, exe, *target, checked=None):
        flags = {-1: None, 0: False, 1: True}
        rows = self.run(pid, "one" if target else "look", *target)
        found, strips = [], {}
        for mode, w, i, tid, title, url, active, pinned, sound, frame, front_title, total in rows:
            if mode != "normal" or is_display(title) or is_display(front_title):
                continue
            pin, audio = flags[pinned], flags[sound]
            if frame and (pin is None or audio is None):
                if w not in strips:
                    controls = self.flags(pid, frame, front_title)
                    selected = [n for n, (_, _, v) in enumerate(controls, 1) if v == 1]
                    strips[w] = controls if len(controls) == total and selected == [active] else []
                if 0 < i <= len(strips[w]):
                    names, close, selected = strips[w][i - 1]
                    if names == {title} and close and selected in (0, 1) and bool(selected) == (i == active):
                        # Chromium describes audio/pinning in the accessible tab name. An undecorated
                        # title and the individual close button are required, just as on Windows.
                        if checked is not None:
                            checked.add(tid)
                        pin = False if pin is None else pin
                        audio = False if audio is None else audio
                    elif any(re.search(r"\b(audio playing|playing audio)\b", n, re.I) for n in names):
                        audio = True
            found.append(Tab(exe, w, i, f"{pid}.{tid}", title, url, active == i, pin, audio))
        return found

    def read(self, tab, checked=None):
        pid, tid = map(int, tab.identity.split("."))
        if (pid, tab.browser) in self._apps():
            rows = self._read(pid, tab.browser, str(tab.window), str(tid), str(tab.slot), checked=checked)
            return next((t for t in rows if (t.window, t.slot, t.identity) == (tab.window, tab.slot, tab.identity)), None)

    def focus(self, tab, url):
        pid, tid = tab.identity.split(".")
        return tab.url == url and (int(pid), tab.browser) in self._apps() and self.run(
            int(pid), "focus", str(tab.window), tid, str(tab.slot), url) == [True]

    def close(self, tab):
        pid, tid = tab.identity.split(".")
        checked = set()
        if not tab.closable or self.read(tab, checked) != tab:
            return False
        evidence = "checked" if int(tid) in checked else "script"
        return self.run(int(pid), "close", str(tab.window), tid, str(tab.slot), tab.url, tab.title, evidence) == [True]
