"""Host the loopback quick page inside our own capture-excluded HWND.

Use the installed Microsoft WebView2 runtime. An ordinary Edge --app window
belongs to another process, so Windows won't let us exclude it from capture.
All COM calls, including disposal, are on the window's STA thread.
"""
from __future__ import annotations

import ctypes as c
import json
import os
import platform
import uuid
from ctypes import wintypes as w
from pathlib import Path

from .float_windows import _callback

PTR, HR, OUT, TEXT = c.c_void_p, c.c_int32, c.POINTER(c.c_void_p), c.c_wchar_p
UNKNOWN = uuid.UUID("00000000-0000-0000-c000-000000000046").bytes_le
# The original (unversioned) interfaces in WebView2.h, after IUnknown.
ENVIRONMENT = "4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d"
CONTROLLER = "6c4819f3-c9b7-4260-8127-c9f5bde7f68c"
NAVIGATING = "9adbe429-f36d-432b-9ddc-f8881fbd76e3"
MESSAGE = "57213f19-00e6-49fa-8e07-898ea01ecbd2"
POPUP = "d4c185fe-c81c-4989-97af-2d3fa7ab5651"


def runtime():
    """The Evergreen runtime's bootstrap entry point. Never search PATH or the current directory."""
    arch = {"AMD64": "x64", "ARM64": "arm64", "X86": "x86"}.get(platform.machine().upper())
    if arch:
        for root in ("ProgramFiles(x86)", "ProgramFiles"):
            if base := os.environ.get(root):
                apps = Path(base) / "Microsoft/EdgeWebView/Application"
                versions = [p for p in apps.glob("*") if all(n.isdecimal() for n in p.name.split("."))]
                for version in sorted(versions, key=lambda p: tuple(map(int, p.name.split("."))), reverse=True):
                    dll = version / "EBWebView" / arch / "EmbeddedBrowserWebView.dll"
                    if dll.is_file():
                        return c.WinDLL(str(dll))
    raise OSError("Microsoft WebView2 isn't available")


def check(result):
    if result < 0:
        raise OSError(f"WebView2 failed ({result & 0xffffffff:#x})")


def call(obj, slot, *args):
    """One COM method, with explicit argument types (in particular, HWNDs are pointer sized)."""
    address = c.cast(obj, c.POINTER(OUT))[0][slot]
    method = _callback(HR, PTR, *(kind for kind, value in args))(address)
    check(method(obj, *(value for kind, value in args)))


def get(obj, slot):
    value = PTR()
    call(obj, slot, (OUT, c.byref(value)))
    if not value:
        raise OSError("WebView2 returned no object")
    return value


def string(obj, slot):
    value = get(obj, slot)
    try:
        return c.wstring_at(value)
    finally:
        c.windll.ole32.CoTaskMemFree(value)


class Handler:
    """One WebView2 callback. Keep the functions and their vtable alive until COM releases its last reference."""
    live = {}

    def __init__(self, iid, invoke, failed):
        interface = uuid.UUID(iid).bytes_le
        self.references = 0

        @_callback(HR, PTR, PTR, OUT)
        def query(this, kind, out):
            if c.string_at(kind, 16) in (interface, UNKNOWN):
                out[0] = this
                retain(this)
                return 0
            out[0] = None
            return -2147467262  # E_NOINTERFACE

        @_callback(c.c_uint32, PTR)
        def retain(this):
            Handler.live[this] = self
            self.references += 1
            return self.references

        @_callback(c.c_uint32, PTR)
        def release(this):
            self.references -= 1
            if not self.references:
                Handler.live.pop(this, None)
            return self.references

        @_callback(HR, PTR, HR if iid in (ENVIRONMENT, CONTROLLER) else PTR, PTR)
        def run(this, sender, args):
            try:
                if iid in (ENVIRONMENT, CONTROLLER):
                    check(sender)
                    if not args:
                        raise OSError("WebView2 didn't start")
                invoke(args)
                return 0
            except Exception as e:
                failed(e)
                return -2147467259  # E_FAIL

        self.table = (PTR * 4)(*(c.cast(f, PTR) for f in (query, retain, release, run)))
        self.address = c.pointer(c.cast(self.table, PTR))


class WebView:
    def __init__(self, hwnd, url, data, receive):
        self.hwnd, self.url, self.receive = hwnd, url, receive
        self.error = self.view = self.controller = None
        self.dll = runtime()
        # Same entry point as the Evergreen loader, installed runtime (0), default options.
        create = self.dll.CreateWebViewEnvironmentWithOptionsInternal
        create.argtypes = [w.BOOL, c.c_int, TEXT, PTR, PTR]
        create.restype = HR
        check(create(True, 0, str(data.absolute()), None, self.handler(ENVIRONMENT, self.environment)))

    def handler(self, iid, fn):
        return Handler(iid, fn, self.failed).address

    def failed(self, error):
        self.error = error

    def environment(self, env):
        if self.hwnd:
            call(env, 3, (w.HWND, self.hwnd), (PTR, self.handler(CONTROLLER, self.created)))

    def created(self, controller):
        if not self.hwnd:
            return
        call(controller, 1)  # AddRef, borrowed by the callback
        self.controller = controller
        self.view = get(controller, 25)  # get_CoreWebView2
        settings = get(self.view, 3)
        try:
            for slot in (8, 10, 12, 14, 16, 18, 20):  # dialogs, status, devtools, context menus, host objects, zoom, error pages
                call(settings, slot, (w.BOOL, False))
        finally:
            call(settings, 2)
        for slot, iid, fn in ((7, NAVIGATING, self.navigating), (34, MESSAGE, self.message), (44, POPUP, self.popup)):
            call(self.view, slot, (PTR, self.handler(iid, fn)), (c.POINTER(c.c_int64), c.byref(c.c_int64())))
        call(self.view, 5, (TEXT, self.url))  # Navigate

    def navigating(self, args):
        if string(args, 3) != self.url:
            call(args, 8, (w.BOOL, True))  # put_Cancel

    def popup(self, args):
        call(args, 6, (w.BOOL, True))  # put_Handled

    def message(self, args):
        if not self.hwnd or string(args, 3) != self.url:
            return
        data = json.loads(string(args, 4))
        if isinstance(data, dict) and isinstance(data.get("do"), str):
            ok = self.receive(data)
            if type(data.get("seq")) is int:
                self.send(seq=data["seq"], ok=bool(ok))

    def send(self, **message):
        if self.view:
            call(self.view, 32, (TEXT, json.dumps(message)))  # PostWebMessageAsJson

    def resize(self, width, height):
        call(self.controller, 6, (w.RECT, w.RECT(0, 0, width, height)))  # put_Bounds
        call(self.controller, 23)  # NotifyParentWindowPositionChanged

    def focus(self):
        call(self.controller, 12, (c.c_int, 0))  # MoveFocus(PROGRAMMATIC)

    def close(self):
        self.hwnd = None
        if self.controller:
            call(self.controller, 24)  # Close
            if self.view:
                call(self.view, 2)
            call(self.controller, 2)
            self.controller = self.view = None
