"""Stand-ins for every system call. No printer discovery, window, or real queue."""
import sys
from types import SimpleNamespace as NS

import pytest

from jarvis import print_queue as q
from jarvis.file_work import CantDo
from jarvis.print_jobs import Request


@pytest.fixture
def cups(monkeypatch):
    calls = []
    answers = {
        ("lpstat", "-d"): "system default destination: Study_Mini\n",
        ("lpstat", "-p"): "printer Study_Mini is idle. enabled since Wed\n",
        ("lpstat", "-a"): "Study_Mini accepting requests since Wed\n",
        ("lpstat", "-l", "-p"): "printer Study_Mini is idle. enabled since Wed\n",
        ("lpoptions", "-p", "Study_Mini"): "device-uri=usb://test printer-is-shared=true printer-state=3",
        ("lpoptions", "-p", "Study_Mini", "-l"): "Duplex/Two-Sided: *None DuplexNoTumble DuplexTumble\nColorModel/Colour Mode: *RGB Gray",
        ("lp",): "request id is Study_Mini-27 (1 file(s))\n",
        ("cancel", "Study_Mini-27"): ""
    }

    def fake(cmd, **kwargs):
        assert isinstance(cmd, list) and not kwargs.get("shell") and kwargs.get("timeout")
        calls.append(cmd)
        return NS(stdout=answers[tuple(cmd[:1] if cmd[0] == "lp" else cmd)])

    monkeypatch.setattr(q.subprocess, "run", fake)
    monkeypatch.setattr(q, "_cups_job", lambda job: 3 if job.title == "Jarvis-42" else None)
    return calls, answers


def test_mac_uses_argument_lists_and_exact_job_id(cups, tmp_path):
    calls, answers = cups
    mac = q.MacQueue()
    [p] = mac.printers()
    req = Request(edge="short", copies=2, pair=True, colour="mono", landscape=True)
    path = tmp_path / 'ملف "جديد";test.pdf'
    options = mac.check(p, req)
    assert p["shared"] and mac.submit(p, req, path, "Jarvis-42", options) == 27
    assert calls[-1][:7] == ["lp", "-d", "Study_Mini", "-t", "Jarvis-42", "-n", "2"]
    assert calls[-1][-1] == str(path)
    assert {"number-up=2", "print-color-mode=monochrome", "orientation-requested=4", "sides=two-sided-short-edge"} <= set(calls[-1])
    assert mac.job(q.Receipt("Study_Mini", 27, "unrelated"), True) is None
    assert mac.job(q.Receipt("Study_Mini", 27, "Jarvis-42"), True) == "cancelled"
    assert [c for c in calls if c[0] == "cancel"] == [["cancel", "Study_Mini-27"]]


@pytest.mark.parametrize("response", ["", "request id is Office-27 (1 file(s))", "request id is Study_Mini-many", "queued"])
def test_no_mac_receipt_no_success(cups, tmp_path, response):
    calls, answers = cups
    answers["lp",] = response
    assert not q.MacQueue.submit({"name": "Study_Mini"}, Request(), tmp_path / "print.pdf", "Jarvis-1", [])
    assert len(calls) == 1


@pytest.mark.parametrize("state, problem", [("media-empty-error", "out of paper"), ("offline-report", "offline"), ("media-jam", "jammed"), ("stopped", "waiting for attention")])
def test_mac_reports_why_it_stopped(cups, state, problem):
    calls, answers = cups
    answers["lpstat", "-l", "-p"] += f"\tAlerts: {state}\n"
    [p] = q.MacQueue.printers()
    assert q.blocked(p) == problem
    answers["lpstat", "-l", "-p", p["name"]] = state
    assert q.MacQueue.job(q.Receipt(p["name"], 27, "Jarvis-42")) == problem


def test_check_capabilities_before_lp(cups):
    calls, answers = cups
    [p] = q.MacQueue.printers()
    answers["lpoptions", "-p", "Study_Mini", "-l"] = "Duplex/Two-Sided: *None DuplexNoTumble"
    for request in (Request(edge="short"), Request(colour="mono"), Request(colour="colour")):
        with pytest.raises(CantDo):
            q.MacQueue.check(p, request)
    assert "sides=two-sided-long-edge" in q.MacQueue.check(p, Request(edge="long"))
    assert not any(c[0] == "lp" for c in calls)


@pytest.fixture
def windows(monkeypatch):
    calls = []
    mode = NS(Fields=15, Copies=4, Color=2, Orientation=1, Duplex=1)
    printer = {"pPrinterName": "Desk", "pPortName": "USB", "pDriverName": "Ink", "Status": 0, "Attributes": 0, "pDevMode": mode}
    job = {"JobId": 13, "pDocument": "Jarvis-42", "Status": 0}
    spool = NS(PRINTER_ENUM_LOCAL=2, PRINTER_ENUM_CONNECTIONS=4, JOB_CONTROL_CANCEL=3, GetDefaultPrinter=lambda: "Desk",
               EnumPrinters=lambda *args: [printer], GetPrinter=lambda *args: printer, OpenPrinter=lambda name: 7,
               DocumentProperties=lambda *args: 1, DeviceCapabilities=lambda *args: 1, ClosePrinter=lambda h: calls.append(("close", h)),
               GetJob=lambda *args: job, SetJob=lambda *args: calls.append(("cancel", *args)))
    con = NS(DM_DUPLEX=1, DM_ORIENTATION=2, DM_COPIES=4, DM_COLOR=8, HORZRES=1, VERTRES=2, LOGPIXELSX=3)
    monkeypatch.setitem(sys.modules, "win32print", spool)
    monkeypatch.setitem(sys.modules, "win32con", con)
    monkeypatch.setitem(sys.modules, "win32gui", NS(CreateDC=lambda *args: 25, DeleteDC=lambda h: calls.append(("delete dc", h))))
    return NS(calls=calls, printer=printer, job=job, mode=mode, spool=spool)


def test_windows_driver_can_reject_an_option(windows):
    [p] = q.WindowsQueue.printers()
    req = Request(copies=3, edge="short", landscape=True, colour="mono")
    q.WindowsQueue.check(p, req)
    assert (windows.mode.Copies, windows.mode.Color, windows.mode.Orientation, windows.mode.Duplex) == (1, 1, 2, 3)
    windows.mode.Fields ^= 1
    with pytest.raises(CantDo, match="double-sided"):
        q.WindowsQueue.check(p, req)
    windows.mode.Fields = 15
    windows.spool.DocumentProperties = lambda *a: setattr(windows.mode, "Duplex", 1) or 1
    with pytest.raises(CantDo, match="double-sided"):
        q.WindowsQueue.check(p, req)


def test_windows_paper_and_job_owner(windows):
    own = q.Receipt("Desk", 13, "Jarvis-42")
    windows.job["Status"] = 64
    assert q.WindowsQueue.job(own) == "out of paper"
    windows.job["Status"] = 32
    assert q.WindowsQueue.job(own) == "offline"
    windows.job["pDocument"] = "A later job"
    assert q.WindowsQueue.job(own, True) is None
    windows.job["pDocument"] = own.title
    assert q.WindowsQueue.job(own, True) == "cancelled"
    assert [c for c in windows.calls if c[0] == "cancel"] == [("cancel", 7, 13, 0, None, 3)]


@pytest.mark.parametrize("start, end", [(23, 1), (0, 1), (23, -1)])
def test_one_hidden_windows_job_including_duplex_padding(windows, monkeypatch, tmp_path, start, end):
    from test_file_jobs import pdf

    [p] = q.WindowsQueue.printers()
    seen = []
    def mark(name, value=1):
        return lambda *a: seen.append(name) or value
    gdi = NS(StartDocW=mark("start", start), EndDoc=mark("end", end), StartPage=mark("page"), EndPage=mark("done"),
             AbortDoc=mark("abort"), GetDeviceCaps=lambda hdc, key: {1: 1200, 2: 800, 3: 300}[key])
    monkeypatch.setattr(q.ctypes, "windll", NS(gdi32=gdi), raising=False)
    monkeypatch.setattr(q.printing, "draw", mark("draw"))
    source = pdf(tmp_path / "pages.pdf", 5)
    def run():
        return q._windows_print(p, Request(pair=True, edge="long", copies=2), str(source), "Jarvis-1")
    if start > 0 and end > 0:
        assert run() == 23
        assert seen.count("page") == 7 and seen.count("draw") == 10
    else:
        with pytest.raises(OSError):
            run()
        assert ("abort" in seen) == (start > 0)
    assert seen.count("start") == 1 and windows.calls[-1] == ("delete dc", 25)


def test_windows_missing_duplex_unit(windows):
    [p] = q.WindowsQueue.printers()
    windows.spool.DeviceCapabilities = lambda *args: 0
    with pytest.raises(CantDo, match="double-sided"):
        q.WindowsQueue.check(p, Request(edge="long"))


def test_excel_export_never_touches_an_open_workbook(tmp_path, monkeypatch):
    from jarvis import file_work
    import psutil

    seen = []
    src = tmp_path / 'التجربة "A".xlsx'
    dst = tmp_path / "result.pdf"

    def opened(name, **kw):
        assert name == str(src) and kw["UpdateLinks"] == 0 and kw["ReadOnly"] and not kw["AddToMru"]
        return NS(ExportAsFixedFormat=lambda *args: seen.append(args), Close=lambda save: seen.append(("close", save)))

    excel = NS(HWND=2, Workbooks=NS(Open=opened), Quit=lambda: seen.append("quit"))
    client = NS(DispatchEx=lambda name: excel if name == "Excel.Application" else pytest.fail("wrong app"))
    for name, standin in {"win32com": NS(client=client), "win32com.client": client, "pythoncom": NS(CoInitialize=lambda: None),
                          "win32process": NS(GetWindowThreadProcessId=lambda h: (10, 7)), "pywintypes": NS(error=OSError, com_error=ValueError)}.items():
        monkeypatch.setitem(sys.modules, name, standin)
    monkeypatch.setattr(psutil, "process_iter", lambda *a: [])
    keys = []
    user = NS(GetAsyncKeyState=lambda key: keys.append(key) or seen.append("keys") or 0)
    monkeypatch.setattr(q.ctypes, "windll", NS(user32=user), raising=False)
    file_work._windows_office(src, dst, False)
    assert keys == [0x11]  # Ctrl is up before launching Office
    assert excel.AutomationSecurity == 3 and not excel.EnableEvents and not excel.DisplayAlerts
    assert seen == ["keys", (0, str(dst)), ("close", False), "quit"]
    client.DispatchEx = lambda name: None
    with pytest.raises(CantDo, match="need Excel"):
        file_work._windows_office(src, dst, False)


def test_mac_office_uses_a_copy_and_closes_on_export_error(tmp_path, monkeypatch):
    from pathlib import Path
    from jarvis import file_work, mac
    from jarvis.actions.pc import ActionError

    src, dst = tmp_path / 'التجربة "A".xlsx', tmp_path / "out.pdf"
    src.write_bytes(b"stand-in")
    exists = Path.exists
    monkeypatch.setattr(Path, "exists", lambda self: self.name == "Numbers.app" if self.name.endswith(".app") else exists(self))

    def export(script, copy, out, **kwargs):
        assert "Numbers" in script and "on error" in script and script.count("close d saving no") == 2
        assert src.name not in script and str(dst) not in script
        assert Path(copy) != src and Path(copy).read_bytes() == src.read_bytes() and out == str(dst)
        raise ActionError("Protected.")

    monkeypatch.setattr(mac, "osa", export)
    with pytest.raises(CantDo, match="Protected"):
        file_work._mac_office(src, dst, False)
