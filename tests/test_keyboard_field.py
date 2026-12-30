"""Native adapters, with in-memory UI Automation, Accessibility and clipboard stand-ins."""
from types import SimpleNamespace as Object

import pytest

from jarvis.actions.clipboard import Desk
from jarvis.actions.front_text import FrontText
from jarvis.actions.pc import ActionError
from jarvis.keyboard_field import mac_field, windows_field
from jarvis.mac import native
from jarvis.mac.desk import MacDesk

FRONT = 81, "Writing", "editor.exe"


class Range:
    def __init__(self, app, start, end):
        self.app, self.bounds = app, [start, end]

    def GetText(self, n):
        text = self.app.content[slice(*self.bounds)]
        return text[:n] if n >= 0 else text

    def MoveEndpointByRange(self, side, other, edge):
        self.bounds[side] = other.bounds[edge]

    def MoveEndpointByUnit(self, side, unit, n):
        self.bounds[side] += n

    def Clone(self):
        return Range(self.app, *self.bounds)

    def Select(self):
        self.app.picked = self.bounds


class Windows:
    CurrentIsPassword = False
    CurrentHasKeyboardFocus = CurrentIsEnabled = True
    CurrentControlType = 1
    CurrentName = CurrentClassName = ""
    CurrentIsReadOnly = False
    content = "start\r\nاثممخ rest"
    picked = (12, 12)
    Length = 1

    def GetRuntimeId(self):
        return [1, 2, 3]

    def GetCurrentPattern(self, pattern):
        assert not self.CurrentIsPassword
        return self

    def QueryInterface(self, what):
        return self

    def GetSelection(self):
        return self

    def GetElement(self, index):
        return Range(self, *self.picked)

    @property
    def DocumentRange(self):
        return Range(self, 0, len(self.content))

    @property
    def CurrentValue(self):
        return self.content


def test_windows_exact_selection_and_stops(monkeypatch):
    e = Windows()
    u = Object(GetFocusedElement=lambda: e, ElementFromHandle=lambda hwnd: e, CompareElements=lambda left, right: left is right)
    m = Object(UIA_EditControlTypeId=1, UIA_DocumentControlTypeId=2, UIA_ValuePatternId=3, UIA_TextPatternId=4, IUIAutomationValuePattern=5,
               IUIAutomationTextPattern=6, TextPatternRangeEndpoint_Start=0, TextPatternRangeEndpoint_End=1, TextUnit_Character=0)
    monkeypatch.setattr(FrontText, "_start", lambda self: (u, m))
    box = windows_field(FRONT)
    assert box.before == "start\nاثممخ" and box.after == " rest"
    box.select_back("اثممخ")
    assert windows_field(FRONT).selected == "اثممخ"
    for attr, now in (("CurrentIsPassword", True), ("CurrentName", "password"), ("CurrentName", "Terminal"),
                      ("CurrentIsReadOnly", True), ("Length", 2), ("CurrentHasKeyboardFocus", False)):
        with monkeypatch.context() as mp:
            mp.setattr(e, attr, now)
            assert windows_field(FRONT) is None


def test_mac_utf16_and_secure_field_checked_before_value(monkeypatch):
    e = object()
    values = {"AXFocusedUIElement": e, "AXWindow": 11, "AXRole": "AXTextArea", "AXValue": "🙂lvpfh here", "AXSelectedTextRange": (7, 0)}
    a = Object(AXUIElementCreateSystemWide=object, AXUIElementIsAttributeSettable=lambda *a: (0, True), kAXValueCFRangeType=1,
               AXValueGetValue=lambda pos, *a: (True, pos), AXValueCreate=lambda kind, pos: pos,
               AXUIElementSetAttributeValue=lambda ref, key, value: values.update({key: value}) or 0)
    monkeypatch.setattr(native, "ax", lambda: a)
    monkeypatch.setattr(native, "_window_id_call", lambda: lambda w, out: (0, 81))
    monkeypatch.setattr(native, "get", lambda ref, key: values.get(key))
    monkeypatch.setattr(native, "several", lambda ref, names: [values.get(k) for k in names])
    box = mac_field(FRONT)
    assert box.before == "🙂lvpfh" and box.after == " here"
    box.select_back("lvpfh")
    assert values["AXSelectedTextRange"] == (2, 5)
    assert mac_field(FRONT).selected == "lvpfh"
    values["AXSubrole"] = "AXSecureTextField"
    monkeypatch.setattr(native, "get", lambda ref, key: pytest.fail("secret") if key == "AXValue" else values.get(key))
    assert mac_field(FRONT) is None


@pytest.mark.parametrize("mac", [False, True])
@pytest.mark.parametrize("failure", ["", "changed", "refused"])
def test_clipboard_restored_even_on_failure(mac, failure, monkeypatch):
    board, presses, checks = [], [], []
    original = [{"image": b"picture", "format": b"other"}] if mac else {8: b"picture", 13: b"text"}

    def write(data, *a, **kw):
        board.append(data)

    def press(keys):
        presses.append(keys)
        if failure == "refused":
            raise ActionError("refused")

    def check():
        checks.append(board[-1])
        if failure == "changed":
            raise ActionError("changed")

    monkeypatch.setattr("time.sleep", lambda seconds: None)
    if mac:
        desk = MacDesk(Object(press=press))
        monkeypatch.setattr(native, "ax", lambda: None)
        monkeypatch.setattr(native, "clip_save", lambda most: original)
        monkeypatch.setattr(native, "clip_write", write)
    else:
        desk = Desk.__new__(Desk)
        desk.pc, desk._save, desk._write = Object(press=press), lambda: original, write
    if failure:
        with pytest.raises(ActionError):
            desk.paste("hello", check=check)
    else:
        desk.paste("hello", check=check)
    assert presses == ([] if failure == "changed" else ["cmd+v" if mac else "ctrl+v"])
    assert checks == [board[0]] and len(board) == 2
    assert board[-1] == ([{**original[0], native.PASSING: b""}] if mac else original)


@pytest.mark.parametrize("mac", [False, True])
@pytest.mark.parametrize("when", ["during", "before"])
def test_new_clipboard_content_wins_over_a_temporary_paste(mac, when, monkeypatch):
    board, presses = [], []

    def write(data, **kwargs):
        board.append(data)
        return len(board)

    def press(keys):
        presses.append(keys)
        write("a new copy")

    def check():
        if when == "before":
            write("a new copy")

    monkeypatch.setattr("time.sleep", lambda seconds: None)
    if mac:
        desk = MacDesk(Object(press=press))
        monkeypatch.setattr(native, "ax", lambda: None)
        monkeypatch.setattr(native, "clip_save", lambda most: [{"text": b"old"}])
        monkeypatch.setattr(native, "clip_write", write)
    else:
        desk = Desk.__new__(Desk)
        desk.pc, desk._save, desk._write = Object(press=press), lambda: {13: b"old"}, write
    desk.count = lambda: len(board)
    if when == "before":
        with pytest.raises(ActionError):
            desk.paste("edited", check=check)
        assert not presses
    else:
        desk.paste("edited", check=check)
    assert board[-1] == "a new copy"
