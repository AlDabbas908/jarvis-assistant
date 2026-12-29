"""One submission. A receipt identifies a job by printer, queue number AND an unpredictable document title."""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from . import printing
from .file_work import CantDo, NO_WINDOW


@dataclass(frozen=True)
class Receipt:
    printer: str
    number: int
    title: str


def blocked(p):
    if p.get("off"):
        return "offline"
    if p.get("problem"):
        return p["problem"]
    state = p.get("status", 0)
    for mask, reason in ((0x80 | 0x1000 | 0x800000, "offline"), (0x10 | 0x40, "out of paper"), (8, "jammed"), (1, "paused"),
                         (0x40000, "out of ink or toner"), (0x400000, "open"), (2 | 4 | 0x800 | 0x100000 | 0x200000, "waiting for attention")):
        if state & mask:
            return reason
    return ""


def _cups_problem(text):
    for pattern, reason in (("media-empty|media-needed|out of paper", "out of paper"), ("media-jam", "jammed"),
                            ("offline|not-connected|unreachable|unable to connect|connecting-to-device|not responding", "offline"),
                            ("disabled|paused|not accepting|printer-is-accepting-jobs=false|printer-state=5", "paused"),
                            ("cover-open|door-open|toner-empty|marker-supply-empty|stopped|filter-failed", "waiting for attention")):
        if re.search(pattern, text, re.I):
            return reason
    return ""


def _run(*args):
    return subprocess.run(list(args), check=True, capture_output=True, text=True, errors="replace", timeout=30,
                          env={**os.environ, "LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin"}).stdout


def _cups_job(job):
    """lpstat doesn't reliably include titles. Ask the local CUPS library for just this user's active jobs."""
    from ctypes import POINTER, Structure, byref, c_char_p, c_int, c_long

    class Job(Structure):
        _fields_ = [("id", c_int), ("dest", c_char_p), ("title", c_char_p), ("user", c_char_p), ("format", c_char_p),
                    ("state", c_int), ("size", c_int), ("priority", c_int), ("completed", c_long), ("created", c_long), ("processing", c_long)]

    cups = ctypes.CDLL("/usr/lib/libcups.2.dylib")
    jobs = POINTER(Job)()
    count = cups.cupsGetJobs(byref(jobs), job.printer.encode(), 1, 0)
    if count < 0:
        raise OSError("couldn't check CUPS")
    try:
        for n in range(count):
            j = jobs[n]
            if j.id == job.number and j.dest == job.printer.encode() and j.title == job.title.encode():
                return j.state
    finally:
        cups.cupsFreeJobs(count, jobs)


def _cups_options(says, request):
    """Sides and ink depend on the printer. Orientation, fitting and number-up are standard CUPS filters."""
    sides = f"two-sided-{request.edge}-edge" if request.edge else "one-sided"
    options = ["fit-to-page", "number-up=" + ("2" if request.pair else "1"), "orientation-requested=" + ("4" if request.landscape else "3"),
               f"sides={sides}", "Collate=True"]
    choices = {}
    for line in says.splitlines():
        key, _, values = line.partition(":")
        choices[key.partition("/")[0].lower()] = [v.lstrip("*").lower() for v in values.split()]
    if request.edge:
        allow = choices.get("duplex", []) + choices.get("sides", [])
        if ("duplexnotumble" if request.edge == "long" else "duplextumble") not in allow and sides not in allow:
            raise CantDo(f"I can't verify double-sided printing on the {request.edge} edge with that printer")
    if request.colour:
        models = choices.get("colormodel", []) + choices.get("print-color-mode", []) + choices.get("colormode", [])
        if request.colour == "mono":
            if not set(models) & {"gray", "grey", "grayscale", "black", "mono", "monochrome", "blackandwhite"}:
                raise CantDo("I can't verify black and white on that printer")
            options.append("print-color-mode=monochrome")
        else:
            if not set(models) & {"rgb", "srgb", "cmyk", "color", "colour"}:
                raise CantDo("I can't verify colour on that printer")
            options.append("print-color-mode=color")
    return options


class MacQueue:
    @staticmethod
    def printers():
        found = printing._cups()
        if not found:
            return []
        status = _run("lpstat", "-l", "-p")
        accepting = _run("lpstat", "-a")
        for p in found:
            name = re.escape(p["name"])
            detail = re.search(rf"^printer {name} .*(?:\n[ \t]+.*)*", status, re.M)
            if not detail or not re.search(rf"^{name} accepting requests\b", accepting, re.M):
                p["problem"] = "not accepting jobs"
            else:
                p["problem"] = _cups_problem(detail[0])
        return found

    @staticmethod
    def check(p, request):
        name = p["name"]
        if not printing.paper(p):
            raise CantDo("Use that destination's app to choose where it goes")
        if name.startswith("-") or not re.fullmatch(r"[^/\s#]+", name):
            raise CantDo("I can't verify that printer name")
        info = _run("lpoptions", "-p", name)
        problem = _cups_problem(info) if info else "unavailable"
        if problem:
            raise CantDo(f"That printer is {problem}")
        if re.search(r"device-uri=(?:file|cups-pdf):", info, re.I):
            raise CantDo("That destination writes a file. Choose a paper printer")
        p["shared"] = "printer-is-shared=true" in info
        p["port"] = next((part for part in info.split() if part.startswith("device-uri=")), "")
        return _cups_options(_run("lpoptions", "-p", name, "-l") if request.edge or request.colour else "", request)

    @staticmethod
    def submit(p, request, path, title, options):
        name = p["name"]
        result = _run("lp", "-d", name, "-t", title, "-n", str(request.copies), *(s for opt in options for s in ("-o", opt)), "--", str(path))
        match = re.search(rf"^request id is {re.escape(name)}-(\d+)\b", result, re.M)
        return int(match[1]) if match else None

    @staticmethod
    def job(receipt, cancel=False):
        state = _cups_job(receipt)
        if state is None:
            return None
        if cancel:
            _run("cancel", f"{receipt.printer}-{receipt.number}")
            return "cancelled"
        return _cups_problem(_run("lpstat", "-l", "-p", receipt.printer)) or ("on hold" if state in (4, 6) else "printing" if state == 5 else "")


class WindowsQueue:
    printers = staticmethod(printing._windows)

    @staticmethod
    def check(p, request):
        if not p.get("port") or not p.get("driver"):
            raise CantDo("I can't verify the printer's driver and connection")
        if not printing.paper(p) and p["name"].casefold() != "microsoft print to pdf":
            raise CantDo("That destination needs its own window. Use its app to choose where it goes")
        _mode(p, request)  # validate a private DEVMODE, never set the system or printer defaults

    @staticmethod
    def submit(p, request, path, title, options):
        # Keep PDFium in a separate process, as for file_work. Never restart a timed-out worker.
        args = {"printer": p, "request": asdict(request), "path": str(path), "title": title}
        got = subprocess.run([sys.executable, "-m", "jarvis.print_queue"], input=json.dumps(args).encode(), capture_output=True,
                             creationflags=NO_WINDOW, timeout=300, check=True, cwd=Path(__file__).resolve().parent.parent)
        result = json.loads(got.stdout.splitlines()[-1])
        if "error" in result:
            raise CantDo(result["error"])
        return result["id"]

    @staticmethod
    def job(receipt, cancel=False):
        import win32print

        handle = win32print.OpenPrinter(receipt.printer)
        try:
            try:
                job = win32print.GetJob(handle, receipt.number, 1)
            except Exception as e:  # pywintypes.error on Windows
                if getattr(e, "winerror", None) in (2, 87):  # it left the queue
                    return None
                raise
            if job["pDocument"] != receipt.title or job["JobId"] != receipt.number or job["Status"] & (4 | 128 | 256 | 4096):
                return None
            if cancel:
                win32print.SetJob(handle, receipt.number, 0, None, win32print.JOB_CONTROL_CANCEL)
                return "cancelled"
            flags = job["Status"]
            if flags & 64:
                return "out of paper"
            if flags & 32:
                return "offline"
            return blocked({"status": win32print.GetPrinter(handle, 2)["Status"]}) or ("on hold" if flags & (1 | 2 | 512) else "printing" if flags & 16 else "")
        finally:
            win32print.ClosePrinter(handle)


def _mode(p, request):
    import win32con as con
    import win32print as spool

    name = p["name"]
    handle = spool.OpenPrinter(name)
    try:
        fresh = spool.GetPrinter(handle, 2)
        if (fresh["pPortName"] != p["port"] or fresh["pDriverName"] != p["driver"] or
                fresh["Attributes"] & 0x400 or blocked({"status": fresh["Status"]})):
            raise CantDo("That printer changed or isn't ready")
        mode = fresh["pDevMode"]
        if mode is None:
            raise CantDo("I can't check the settings on that printer")
        # Some drivers keep a Duplex or Color field even without the corresponding hardware.
        for wanted, capability, label in ((request.edge, 7, "double-sided printing"), (request.colour == "colour", 32, "colour")):
            if wanted and spool.DeviceCapabilities(name, p["port"], capability) != 1:  # DC_DUPLEX, DC_COLORDEVICE
                raise CantDo(f"That printer doesn't report support for {label}")
        changes = []
        for field, bit, value, need, label in [
            ("Duplex", con.DM_DUPLEX, {"": 1, "long": 2, "short": 3}[request.edge], request.edge, "double-sided printing"),
            ("Orientation", con.DM_ORIENTATION, 2 if request.landscape else 1, request.landscape, "landscape"),
            ("Copies", con.DM_COPIES, 1, False, "the copy count"),
            ("Color", con.DM_COLOR, 2 if request.colour == "colour" else 1, request.colour == "colour", "colour"),
        ]:
            if field == "Color" and not request.colour:
                continue
            if mode.Fields & bit:
                setattr(mode, field, value)
                changes.append((field, bit, value, label))
            elif need:
                raise CantDo(f"That printer doesn't offer {label}")
        if spool.DocumentProperties(0, handle, name, mode, mode, 10) != 1:  # DM_IN_BUFFER | DM_OUT_BUFFER, no prompt
            raise CantDo("The printer wouldn't confirm those settings")
        for field, bit, value, label in changes:
            if not mode.Fields & bit or getattr(mode, field) != value:
                raise CantDo(f"That printer wouldn't accept {label}")
        return mode
    finally:
        spool.ClosePrinter(handle)


def _sides(total, request):
    """Manual copies in a single GDI job. Pad an odd last side only between duplex copies."""
    step = 2 if request.pair else 1
    for copy in range(request.copies):
        for i in range(0, total, step):
            yield range(i, min(i + step, total))
        if request.edge and copy + 1 < request.copies and ((total + step - 1) // step) % 2:
            yield ()


def _windows_print(printer, request, path, title):
    import pypdfium2
    import win32con
    import win32gui
    from contextlib import closing
    from ctypes import Structure, byref, c_int, c_void_p, c_wchar_p, sizeof
    from .downloads_fs import downloads

    class DocInfo(Structure):
        _fields_ = [("size", c_int), ("name", c_wchar_p), ("out", c_wchar_p), ("kind", c_wchar_p), ("flags", c_int)]

    def checked(value):
        if value <= 0:
            raise OSError("GDI print failure")
        return value

    mode = _mode(printer, request)
    output = None
    if not printing.paper(printer):
        if printer["name"].casefold() != "microsoft print to pdf":
            raise CantDo("That destination needs its own window")
        dest = downloads() / f"{title}.pdf"
        if not dest.parent.is_dir() or dest.exists():
            raise CantDo("I couldn't find a new name in Downloads")
        output = str(dest)
    with closing(pypdfium2.PdfDocument(path)) as pdf:
        dc = win32gui.CreateDC("WINSPOOL", printer["name"], mode)
        hdc, gdi = c_void_p(int(dc)), ctypes.windll.gdi32
        try:
            width = checked(gdi.GetDeviceCaps(hdc, win32con.HORZRES))
            height = checked(gdi.GetDeviceCaps(hdc, win32con.VERTRES))
            dots = min(300, checked(gdi.GetDeviceCaps(hdc, win32con.LOGPIXELSX)))
            across = request.pair and width > height
            w, h = width // (2 if across else 1), height // (2 if request.pair and not across else 1)
            # StartDocW gives the spooler's id. EndDoc must also succeed before returning it.
            info = DocInfo(sizeof(DocInfo), title, output, None, 0)
            job = checked(gdi.StartDocW(hdc, byref(info)))
            try:
                for side in _sides(len(pdf), request):
                    checked(gdi.StartPage(hdc))
                    for place, index in enumerate(side):
                        with closing(pdf[index]) as page:
                            printing.draw(page, int(dc), dots, place * w if across else 0, 0 if across else place * h,
                                          w, h, request.colour == "mono")
                    checked(gdi.EndPage(hdc))
                checked(gdi.EndDoc(hdc))
                return job
            except Exception:
                gdi.AbortDoc(hdc)
                raise
        finally:
            win32gui.DeleteDC(dc)


if __name__ == "__main__":
    from .print_jobs import Request

    args = json.load(sys.stdin.buffer)
    args["request"] = Request(**args["request"])
    try:
        print(json.dumps({"id": _windows_print(**args)}))
    except CantDo as e:  # only preflight can raise this
        print(json.dumps({"error": str(e)}))
