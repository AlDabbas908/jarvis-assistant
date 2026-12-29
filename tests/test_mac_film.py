"""Mac framework boundaries. No native libraries, windows, devices or network."""
from contextlib import nullcontext
from types import SimpleNamespace as Obj
import sys

import numpy as np
import pytest

from jarvis.actions.pc import ActionError
from jarvis.mac import film, film_frameworks, film_sign, film_stream, native
from jarvis.windows_capture import GONE, LOCKED, PRIVATE, SECRET

# Save the pure orchestration before conftest blocks the device entry points.
pin = film.pin
start = film_stream.Stream.__init__


def row(number, pid, name, title=""):
    return dict(kCGWindowNumber=number, kCGWindowOwnerPID=pid, kCGWindowOwnerName=name, kCGWindowName=title)


@pytest.fixture
def desktop(monkeypatch):
    ui = Obj(locked=False, away=False, permission=True, asleep=False, role="AXTextField", subrole=None, display=3,
             rows=[row(40, 101, "Jarvis", "Jarvis Quick Ask"), row(41, 102, "Notification Center"),
                   row(42, 103, "Python"), row(43, 104, "Google Chrome", "Mira's demo"), row(44, 105, "Pages")])
    ui.q = Obj(CGMainDisplayID=lambda: ui.display, CGDisplayBounds=lambda d: Obj(size=Obj(width=1200, height=800)),
               CGDisplayIsAsleep=lambda d: ui.asleep, kCGWindowListOptionOnScreenOnly=1, kCGNullWindowID=0,
               CGWindowListCopyWindowInfo=lambda *args: ui.rows)
    monkeypatch.setitem(sys.modules, "objc", Obj(autorelease_pool=nullcontext))
    monkeypatch.setattr(native, "_own_name", lambda app, pid: "Passwords" if app == "Passwörter" else app)
    monkeypatch.setattr(native, "may_see", lambda: ui.permission)
    monkeypatch.setattr(native, "session_state", lambda: (ui.locked, ui.away))
    monkeypatch.setattr(native, "ax", lambda: Obj(AXUIElementCreateSystemWide=object, AXUIElementSetMessagingTimeout=lambda *args: 0))
    monkeypatch.setattr(native, "get", lambda *args: object())
    monkeypatch.setattr(native, "several", lambda obj, names: (ui.role, ui.subrole))
    monkeypatch.setattr(native, "quartz", lambda: ui.q)
    monkeypatch.setattr(native, "on_screen", lambda: [dict(id=43, pid=104, app="Google Chrome", title="Mira's demo")])
    monkeypatch.setattr(film, "modern", lambda: False)
    return ui


def test_original_id_and_pid_even_if_covered_or_reused(desktop):
    target = pin("window")
    assert target == pin("chrome") == film.Target(3, (0, 0, 1200, 800), 43, 104)
    assert "Mira" not in repr(target)
    desk = film.Desk(target)
    desktop.rows.reverse()
    assert desk.check() and desk.allowed == [43]
    desktop.rows[1]["kCGWindowOwnerPID"] = 109
    with pytest.raises(ActionError, match=GONE):
        desk.check()
    with pytest.raises(ActionError):
        pin("spotify")


@pytest.mark.parametrize("change,why", [
    (dict(locked=True), LOCKED), (dict(away=True), LOCKED), (dict(asleep=True), film.SLEEP),
    (dict(role=None), PRIVATE), (dict(subrole="AXSecureTextField"), SECRET), (dict(permission=False), "Terminal"),
    (dict(display=4), "main screen changed"), (dict(rows=[row(60, 310, "Passwords")]), SECRET),
    (dict(rows=[row(61, 311, "SecurityAgent")]), SECRET),
    (dict(rows=[row(63, 313, "Passwörter")]), SECRET),
    (dict(rows=[row(62, 312, "Safari", "Enter your password")]), SECRET),
])
def test_fail_closed_on_transition(desktop, change, why):
    desk = film.Desk(pin("area"))
    vars(desktop).update(change)
    with pytest.raises(ActionError, match=why):
        desk.check()


def test_sleep_without_a_lock_still_stops(desktop):
    desk = film.Desk(pin("screen"))
    desk.last -= 20
    with pytest.raises(ActionError, match=film.SLEEP):
        desk.check()


@pytest.mark.parametrize("target", ["area", "screen", "window"])
def test_monterey_uses_only_checked_ids_and_respects_stride(desktop, target):
    desk = film.Desk(pin(target))
    if target == "area":
        desk.crop = (10, 20, 90, 110)
    desk.check()
    seen = []
    q = desktop.q
    q.CGRectMake, q.CGRectNull = lambda *args: args, None
    q.kCGWindowImageBoundsIgnoreFraming, q.kCGWindowImageNominalResolution = 1, 16
    q.CGWindowListCreateImageFromArray = lambda *args: seen.append(args) or object()
    q.CGImageGetBitsPerPixel, q.CGImageGetWidth, q.CGImageGetHeight, q.CGImageGetBytesPerRow = lambda i: 32, lambda i: 4, lambda i: 6, lambda i: 24
    q.CGImageGetDataProvider = lambda i: i
    q.CGDataProviderCopyData = lambda p: bytes(range(144))
    frame = desk.open().read()
    assert frame.to_ndarray(format="bgra")[1, 0, 0] == 24
    expected = {"area": (10, 20, 80, 90), "screen": (0, 0, 1200, 800), "window": None}
    assert seen == [(expected[target], [43] if target == "window" else [43, 44], 17)]
    with pytest.raises(ActionError, match="macOS 13"):
        desk.open(object())


class Configuration:
    def __init__(self):
        self.settings = {}

    def __getattr__(self, name):
        assert name.startswith("set")
        return lambda v: self.settings.update({name[3:-1]: v})


def application(pid, name, bundle=""):
    return Obj(processID=lambda: pid, applicationName=lambda: name, bundleIdentifier=lambda: bundle)


def framework():
    app = application(104, "Google Chrome")
    apps = [application(101, "Other language", film_stream.BUNDLE), application(102, "NotificationCenter"),
            application(103, "Sign"), app]
    window = Obj(windowID=lambda: 43, owningApplication=lambda: app, frame=lambda: Obj(size=Obj(width=803, height=507)))
    display = Obj(displayID=lambda: 3)
    content = Obj(windows=lambda: [window], applications=lambda: apps, displays=lambda: [display])
    filters = Obj(initWithDesktopIndependentWindow_=lambda w: ("window", w),
                  initWithDisplay_excludingApplications_exceptingWindows_=lambda d, omit, exceptions: ("display", d, omit, exceptions))
    sc = Obj(SCContentFilter=Obj(alloc=lambda: filters), SCStreamOutputTypeScreen=0, SCStreamOutputTypeAudio=1,
             SCShareableContent=Obj(getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_=
                                    lambda hide, visible, callback: callback(content, None)))
    return sc, content


def test_independent_window_filter_never_falls_back_to_display(desktop):
    sc, content = framework()
    desk = film.Desk(pin("window"))
    cfg = Configuration()
    assert film_stream._filter(sc, content, desk, cfg) == ("window", content.windows()[0])
    assert cfg.settings == {"Width": 802, "Height": 506}
    content.windows()[0].owningApplication = lambda: application(600, "Other")
    with pytest.raises(ActionError, match=GONE):
        film_stream._filter(sc, content, desk, cfg)


def media():
    return Obj(CMTimeMake=lambda a, b: (a, b), CMSampleBufferGetImageBuffer=lambda sample: sample,
               CMSampleBufferGetFormatDescription=lambda sample: sample, CMSampleBufferGetDataBuffer=lambda sample: sample.tobytes(),
               CMSampleBufferGetNumSamples=lambda sample: len(sample),
               CMAudioFormatDescriptionGetStreamBasicDescription=lambda desc: (16000, int.from_bytes(b"lpcm", "big"), 1, 4, 1, 4, 1, 32, 0),
               CMBlockBufferCopyDataBytes=lambda data, start, count, dst: (0, data[start:start+count]))


@pytest.mark.parametrize("sound", [True, False])
def test_modern_stream_and_cleanup(desktop, monkeypatch, sound):
    sc, content = framework()
    cfg, events, audio = Configuration(), [], []
    output = Obj()
    stream = Obj(addStreamOutput_type_sampleHandlerQueue_error_=lambda delegate, kind, queue, err: (True, events.append(kind)),
                 startCaptureWithCompletionHandler_=lambda done: done(events.append("started")),
                 stopCaptureWithCompletionHandler_=lambda done: done(events.append("stopped")))
    filters = []
    sc.SCStreamConfiguration = Obj(alloc=lambda: Obj(init=lambda: cfg))
    sc.SCStream = Obj(alloc=lambda: Obj(initWithFilter_configuration_delegate_=lambda *args: filters.append(args[0]) or stream))
    q = Obj(kCVPixelFormatType_32BGRA=111, CVPixelBufferGetPixelFormatType=lambda p: 111, CVPixelBufferLockBaseAddress=lambda p, how: 0,
            CVPixelBufferUnlockBaseAddress=lambda p, how: events.append("released"), CVPixelBufferGetHeight=lambda p: 6,
            CVPixelBufferGetWidth=lambda p: 4, CVPixelBufferGetBytesPerRow=lambda p: 24,
            CVPixelBufferGetBaseAddress=lambda p: Obj(as_buffer=lambda n: bytes([p])*n))
    sc.dispatch_queue_create = lambda *args: object()
    monkeypatch.setitem(sys.modules, "Quartz", q)
    monkeypatch.setattr(film_frameworks, "load", lambda: (sc, media()))
    monkeypatch.setattr(film_stream, "_output_class", lambda: Obj(alloc=lambda: Obj(init=lambda: output)))
    desk = film.Desk(pin("area"))
    desk.crop, desk.sign_pid = (300, 80, 700, 380), 103
    capture = film_stream.Stream.__new__(film_stream.Stream)
    start(capture, desk, Obj(tap=audio.append) if sound else None, desk.check)
    assert filters == [("display", content.displays()[0], content.applications()[:3], [])]
    assert cfg.settings["SourceRect"] == ((300, 80), (400, 300))
    assert cfg.settings["CapturesAudio"] == sound
    assert events == ([0, 1, "started"] if sound else [0, "started"])
    assert "ExcludesCurrentProcessAudio" in cfg.settings if sound else "SampleRate" not in cfg.settings
    assert capture.read() is None
    capture.receive(12, 0)
    capture.receive(24, 0)
    assert capture.read().to_ndarray(format="bgra")[5, 3, 0] == 24 and capture.read() is None
    capture.receive(np.array([0, .5, -.5], np.float32), 1)
    assert [a.tolist() for a in audio] == ([[0, 16383, -16383]] if sound else [])
    if sound:
        capture.receive(np.array([np.nan], np.float32), 1)
        with pytest.raises(ActionError, match="Mac sound"):
            capture.read()
    capture.close()
    assert events[-2:] == ["released", "stopped"] and output.owner is None and not capture.frames


def test_sign_reports_click_but_incomplete_or_stalled_answer_fails_closed(monkeypatch):
    clicks = []
    sign = film_sign.Sign.__new__(film_sign.Sign)
    sign.child = Obj(stdout=Obj(fileno=lambda: 4), poll=lambda: None)
    sign.stop, sign.label, sign.again = lambda: clicks.append(True), None, 0
    packets, sent = [b"shown\n", b"stop\n", b"sho"], []
    sign._send = sent.append
    monkeypatch.setattr(film_sign, "select", Obj(select=lambda readers, *args: (readers if packets else [], [], [])))
    monkeypatch.setattr(film_sign, "os", Obj(read=lambda *args: packets.pop(0)))
    state = dict(label="REC 00:01", countdown=0, voice=True, system=True)
    sign.show(state, ())
    sign.show(state, ())
    assert clicks == [True] and sent[0]["voice"] and sent[0]["sound"]
    for _ in range(2):
        with pytest.raises(ActionError, match="sign"):
            sign.show(dict(state, label=f"REC 00:0{2 + _}"), ())


@pytest.mark.parametrize("app", ["Jarvis", "Python", "Notification Center"])
def test_new_private_window_after_the_filter_was_made(desktop, app):
    desk = film.Desk(pin("screen"))
    desk.modern, desk.omitted = True, {101, 102, 103}
    assert desk.check()
    desktop.rows.append(row(120, 204, app, "Jarvis Quick Ask" if app == "Jarvis" else ""))
    with pytest.raises(ActionError, match="private window"):
        desk.check()


def test_recording_bindings_use_the_system_frameworks(monkeypatch):
    libraries, metadata, signatures, functions = [], {}, {}, {}

    def load(path):
        libraries.append(path)
        return Obj(load=lambda: True)

    def register(cls, sel, extra):
        metadata[sel] = extra

    def symbols(bundle, found, entries):
        for name, *info in entries:
            functions[name] = info
            found[name] = lambda name=name: name

    def signature(name, encoding, type_id):
        signatures[name] = encoding, type_id

    monkeypatch.setitem(sys.modules, "Foundation", Obj(NSBundle=Obj(bundleWithPath_=load)))
    monkeypatch.setitem(sys.modules, "objc", Obj(lookUpClass=lambda name: name, registerMetaDataForSelector=register,
                                               loadBundleFunctions=symbols, registerCFSignature=signature))
    sc, cm = film_frameworks.load.__wrapped__()
    assert set(libraries) == {"/System/Library/Frameworks/ScreenCaptureKit.framework", "/System/Library/Frameworks/CoreMedia.framework"}
    assert sc.SCStream == "SCStream" and sc.dispatch_queue_create() == "dispatch_queue_create"
    assert sc.SCStreamOutputTypeScreen == 0 and sc.SCStreamOutputTypeAudio == 1
    assert cm.CMSampleBufferGetImageBuffer() == "CMSampleBufferGetImageBuffer"
    sample = signatures["CMSampleBufferRef"]
    assert sample == (b"^{opaqueCMSampleBuffer=}", "CMSampleBufferGetTypeID")
    assert metadata[b"stream:didOutputSampleBuffer:ofType:"]["arguments"][3]["type"] == sample[0]
    assert set(signatures) == {"CMSampleBufferRef", "CMBlockBufferRef", "CMFormatDescriptionRef"}
    assert functions["CMBlockBufferCopyDataBytes"][-1]["arguments"][3] == {"c_array_length_in_arg": 2, "type_modifier": b"o"}
    share = metadata[b"getShareableContentExcludingDesktopWindows:onScreenWindowsOnly:completionHandler:"]
    assert len(share["arguments"][4]["callable"]["arguments"]) == 3
    for selector in (b"startCaptureWithCompletionHandler:", b"stopCaptureWithCompletionHandler:"):
        assert len(metadata[selector]["arguments"][2]["callable"]["arguments"]) == 2
    assert metadata[b"addStreamOutput:type:sampleHandlerQueue:error:"]["arguments"][5]["type_modifier"] == b"o"


def test_missing_framework_never_falls_back_to_a_broader_capture(desktop, monkeypatch):
    desk = film.Desk(pin("window"))
    desk.modern = True
    monkeypatch.setitem(sys.modules, "Quartz", desktop.q)
    monkeypatch.setitem(sys.modules, "Foundation", Obj(NSBundle=Obj(bundleWithPath_=lambda _: None)))
    monkeypatch.setattr(film_frameworks, "load", film_frameworks.load.__wrapped__)
    monkeypatch.setattr(film_stream.Stream, "__init__", start)
    with pytest.raises(ActionError, match="frameworks"):
        desk.open()


@pytest.mark.parametrize("cancelled", [False, True])
def test_area_panel_uses_top_left_points_and_cancels_without_capture(desktop, monkeypatch, capsys, cancelled):
    import json

    class View:
        @classmethod
        def alloc(cls):
            return cls()

        def initWithFrame_(self, frame):
            self.frame = frame
            return self

        def convertPoint_fromView_(self, point, parent):
            assert self.isFlipped()
            return point

        def setNeedsDisplay_(self, dirty):
            assert dirty

    used = []
    panel = Obj(setFrame_display_=lambda f, now: used.append(f), setLevel_=lambda l: None, collectionBehavior=lambda: 1,
                setCollectionBehavior_=lambda c: None, setContentView_=lambda view: used.append(view),
                orderFrontRegardless=lambda: None, isVisible=lambda: True, orderOut_=lambda _: used.append("hidden"))
    kit = Obj(NSView=View, NSMakeRect=lambda *args: args, NSScreenSaverWindowLevel=9, NSWindowCollectionBehaviorFullScreenAuxiliary=256)
    monkeypatch.setitem(sys.modules, "AppKit", kit)
    monkeypatch.setattr(film_sign, "select", Obj(select=lambda *a: ([], [], [])))

    def point(x, y):
        return Obj(locationInWindow=lambda: Obj(x=x, y=y))

    def pump(_):
        if cancelled:
            screen.cancel()
            return
        view = used[1]
        view.mouseDown_(point(804, 553))
        view.mouseDragged_(point(500, 321))
        view.mouseUp_(point(300, 140))

    stopped = []
    screen = Obj(pane=lambda click: Obj(panel=panel), pump=pump)
    screen.escape = lambda fn: setattr(screen, "cancel", fn)
    full = (0, 0, 1200, 900)
    result = film_sign._select(screen, full, lambda: stopped.append(True), lambda: bool(stopped))
    reply = capsys.readouterr().out
    assert used[0] == used[1].frame == full
    if cancelled:
        assert not result and stopped and not reply
    else:
        assert result and used[-1] == "hidden" and film.rectangle(json.loads(reply), full) == (300, 140, 804, 553)


@pytest.mark.parametrize("event", ["sleep", "click", "hidden"])
def test_stop_panel_acknowledges_only_if_visible(desktop, monkeypatch, capsys, event):
    import io
    from jarvis.hud import recording as hud
    from jarvis.mac import floating

    observers, shown = {}, []
    panel = Obj(setLevel_=lambda l: None, collectionBehavior=lambda: 1, setCollectionBehavior_=lambda c: None,
                isVisible=lambda: True, occlusionState=lambda: 0 if event == "hidden" else 2)

    def pane(click):
        screen.click = click
        return Obj(panel=panel, show=lambda *a: shown.append(a))

    def pump(seconds):
        if shown and seconds == 0.03:
            if event == "sleep":
                observers["sleep"](object())
            else:
                screen.click(2, 3)

    def observe(name, obj, queue, handler):
        observers[name] = handler
        return name

    center = Obj(addObserverForName_object_queue_usingBlock_=observe, removeObserver_=observers.pop)
    kit = Obj(NSWorkspace=Obj(sharedWorkspace=lambda: Obj(notificationCenter=lambda: center)), NSWorkspaceWillSleepNotification="sleep",
              NSWorkspaceScreensDidSleepNotification="dark", NSWorkspaceSessionDidResignActiveNotification="lock",
              NSScreenSaverWindowLevel=9, NSWindowCollectionBehaviorFullScreenAuxiliary=256, NSWindowOcclusionStateVisible=2)
    screen = Obj(pane=pane, pump=pump, dots=2)
    monkeypatch.setattr(floating, "Screen", lambda: screen)
    monkeypatch.setitem(sys.modules, "AppKit", kit)
    monkeypatch.setattr(hud, "picture", lambda label, voice, dots, system: (label, voice, dots, system))
    monkeypatch.setattr(film_sign, "select", Obj(select=lambda readers, *a: (readers, [], [])))
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"label":"REC 01:23","voice":true,"sound":true,"area":[0,20,1200,900]}\n'))
    film_sign._button()
    assert shown == [(("REC 01:23", True, 2, True), 938, 36, 1.0)]
    assert capsys.readouterr().out.splitlines() == ([] if event == "hidden" else ["shown", "stop"])
