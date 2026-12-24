"""Check the Windows interfaces with made-up handles, COM callbacks and pixels. No desktop, camera or shell operations."""
import ctypes as c
import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis import recording_files, windows_capture as win
from jarvis.actions.pc import ActionError


@pytest.fixture
def desktop(monkeypatch):
    d = SimpleNamespace(visible=True, minimised=False, cloaked=False, exists=True, owner=(5, 7), monitor=1, secret=False, unlocked=True)
    monitors = {1: {"Work": (-2560, -50, 0, 1390)}, 2: {"Work": (0, 0, 1920, 1040)}}
    monkeypatch.setitem(sys.modules, "win32api", SimpleNamespace(MonitorFromWindow=lambda *a: d.monitor, GetMonitorInfo=monitors.__getitem__))
    monkeypatch.setitem(sys.modules, "win32gui", SimpleNamespace(IsWindow=lambda w: d.exists, IsWindowVisible=lambda w: d.visible, IsIconic=lambda w: d.minimised))
    monkeypatch.setitem(sys.modules, "win32process", SimpleNamespace(GetWindowThreadProcessId=lambda w: d.owner))
    monkeypatch.setattr(win, "_unlocked", lambda: d.unlocked)
    monkeypatch.setattr(win, "_cloaked", lambda hwnd: d.cloaked)
    d.window = win.Desktop.__new__(win.Desktop)
    d.window.window, d.window.owner = 123, d.owner
    d.window.focus = SimpleNamespace(password=lambda: d.secret)
    return d


def test_moving_across_monitors_follows_the_window_even_if_another_window_is_in_front(desktop):
    w = desktop.window
    w.check()
    assert w.area == (-2560, -50, 0, 1390)
    desktop.monitor = 2
    w.check()
    assert w.area == (0, 0, 1920, 1040) and w.window == 123


@pytest.mark.parametrize("change,value,why", [
    ("visible", False, "hidden"), ("cloaked", True, "hidden"), ("minimised", True, "minimised"), ("exists", False, "closed"),
    ("owner", (1, 8), "closed"), ("monitor", 99, "connected"), ("secret", True, "password"), ("unlocked", False, "locked"),
])
def test_stop_instead_of_changing_to_the_desktop(desktop, change, value, why):
    setattr(desktop, change, value)
    with pytest.raises(ActionError, match=why):
        desktop.window.check()


def test_no_focus_information_is_not_permission(desktop):
    desktop.secret = None
    assert desktop.window.check() is False


def test_focus_errors_and_missing_elements_recover_on_the_same_worker():
    events, released = [], threading.Event()

    def focused():
        events.append(threading.get_ident())
        if len(events) == 1:
            raise OSError("window changed")
        if len(events) == 2:
            return None
        return SimpleNamespace(CurrentIsPassword=len(events) == 4)

    def connect():
        worker = threading.get_ident()
        return SimpleNamespace(GetFocusedElement=focused), lambda: released.set() if worker == threading.get_ident() else None

    focus = win.Focus(connect)
    try:
        assert [focus.password() for _ in range(4)] == [None, None, False, True]
    finally:
        focus.close()
    assert released.wait(2) and len(set(events)) == 1 and events[0] != threading.get_ident()


def test_an_all_clear_after_the_deadline_is_not_permission_for_the_next_frame():
    resume = threading.Event()
    calls = []

    def focused():
        calls.append(1)
        if len(calls) == 1:
            resume.wait(5)
            return SimpleNamespace(CurrentIsPassword=False)
        return SimpleNamespace(CurrentIsPassword=True)

    focus = win.Focus(lambda: (SimpleNamespace(GetFocusedElement=focused), lambda: None))
    try:
        assert focus.password() is None
        resume.set()
        assert focus._done.wait(2) and focus.password() is True and len(calls) == 2
    finally:
        resume.set()
        focus.close()


def test_record_chrome_ignores_jarvis_own_display_and_unrelated_windows(desktop, monkeypatch):
    from jarvis.actions.screen import WindowsScreen

    names = {3: "explorer.exe", 8: "chrome.exe", 11: "chrome.exe", 15: "chrome.exe"}
    gui = sys.modules["win32gui"]
    gui.GetWindowTextLength = lambda hwnd: 12
    gui.GetWindowText = lambda hwnd: "Jarvis" if hwnd == 8 else "My tab - Google Chrome"
    monkeypatch.setattr(WindowsScreen, "_program", lambda self, hwnd: names[hwnd])
    target = win.Target("chrome", windows=tuple((hwnd, (hwnd, 7)) for hwnd in names))
    assert win._window(target) == (11, (11, 7))
    with pytest.raises(ActionError, match="Open that app"):
        win._window(win.Target("firefox", windows=target.windows))


def test_padded_rows_are_copied_before_returning_the_texture(monkeypatch):
    pytest.importorskip("av")
    width, height, pitch = 36, 20, 256
    backing = np.full((height, pitch), 192, np.uint8)
    backing[:, :width * 4] = np.arange(height, dtype=np.uint8)[:, None]
    calls = []

    def fake_call(obj, slot, *args, **kw):
        calls.append(slot)
        if slot == 14:
            m = c.cast(args[-1], c.POINTER(win._Map)).contents
            m.data, m.pitch = backing.ctypes.data, pitch
        if slot == 15:
            backing.fill(0)  # the frame returns to the pool

    monkeypatch.setattr(win, "_call", fake_call)
    fake = SimpleNamespace(size=SimpleNamespace(cx=width, cy=height), staging=object(), context=object())
    frame = win.Capture._pixels(fake, object())
    assert calls == [47, 14, 15]
    data = frame.to_ndarray()
    assert data.shape == (height, width, 4) and (data[15] == 15).all() and (data[-1] == height - 1).all()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows COM ABI")
def test_capture_call_uses_a_full_size_pointer_and_size_by_value():
    # A local stub with the same argument shapes as CreateFreeThreaded. No activation factory or native device.
    result = 0x7FFF_0000_1234 if c.sizeof(win.P) == 8 else 0x7FFF_1234
    signature = c.WINFUNCTYPE(c.c_long, win.P, win.P, win.N, win.N, win.w.SIZE, win.P)
    seen = []

    @signature
    def callback(this, device, fmt, count, size, address):
        seen.append((device, fmt, count, size.cx, size.cy))
        c.cast(address, c.POINTER(win.P))[0] = result
        return 0

    methods = (win.P * 7)()
    methods[6] = c.cast(callback, win.P)
    obj = c.pointer(c.cast(methods, win.P))
    out = win.P()
    win._call(obj, 6, win.P(result), 87, 2, win.w.SIZE(1920, 1080), c.byref(out))
    assert out.value == result and seen == [(result, 87, 2, 1920, 1080)]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows COM ABI")
def test_the_recycle_callback_works_on_this_pywin32_without_calling_the_shell(monkeypatch):
    pythoncom = pytest.importorskip("pythoncom")
    from win32com.server.exception import COMException
    from win32com.shell import shell, shellcon

    receipt, sink = recording_files._receipt()
    assert sink.QueryInterface(shell.IID_IFileOperationProgressSink, pythoncom.IID_IUnknown)
    with pytest.raises(COMException):
        receipt.PreDeleteItem(0, None)
    receipt.PreDeleteItem(shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE, None)
    monkeypatch.setattr(shell, "SHGetIDListFromObject", lambda item: [b"\x01\x02", b"\xff"])
    receipt.PostDeleteItem(0, None, 0, "stand-in")
    assert receipt.item == ["0102", "ff"]


@pytest.mark.parametrize("excluded", [True, False])
def test_the_stop_sign_asks_to_be_left_out_and_can_still_show_if_denied(monkeypatch, excluded):
    from jarvis.hud import float_windows as fw

    calls = []
    stub = SimpleNamespace(CreateWindowExW=lambda *a: 804, DestroyWindow=lambda hwnd: calls.append(("destroy", hwnd)),
                           SetWindowDisplayAffinity=lambda hwnd, mode: calls.append((hwnd, mode)) or excluded)
    monkeypatch.setattr(fw, "user", stub)
    monkeypatch.setattr(fw, "kernel", SimpleNamespace(GetModuleHandleW=lambda module: None))
    monkeypatch.delenv("JARVIS_FLOATING_SEEN", raising=False)
    pane = fw.Pane(click=lambda x, y: None, require_exclusion=False)
    assert calls == [(804, 0x11)] and fw.PANES[804] is pane
    pane.close()
    assert calls[-1] == ("destroy", 804) and 804 not in fw.PANES
    if not excluded:
        with pytest.raises(OSError, match="screenshots"):
            fw.Pane()
