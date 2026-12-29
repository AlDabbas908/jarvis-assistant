"""Putting a PDF on paper. Only ever on a real printer that is on: never a "printer" that makes a file, which would
open a window asking where to save, and never one that is off, which would print it whenever it is next turned on."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

_NOT_PAPER = re.compile(r"\bpdf\b|pdfcreator|pdfwriter|cups-pdf|\bxps\b|one ?note|\bfax\b|virtual printer|document writer|snagit|image writer|send to|anydesk|remote desktop", re.I)
_NOT_A_PORT = re.compile(r"PORTPROMPT:|nul:?|FILE:|SHRFAX:|XPSPort:|.*\.pdf", re.I)


class NoPrinter(Exception):
    """There is no printer to use. `off` names one that is set up but not on."""

    def __init__(self, off: str = ""):
        super().__init__(off or "no printer")
        self.off = off


def paper(p: dict) -> bool:
    return not _NOT_PAPER.search(f"{p['name']} {p.get('driver', '')}".replace("_", " ")) and not _NOT_A_PORT.fullmatch(p.get("port", ""))


def pick(printers: list[dict]) -> str:
    """The one to use of [{"name", "port", "driver", "default", "off"}]: the user's usual one if it is real, or another that is."""
    real = [p for p in printers if paper(p)]
    real.sort(key=lambda p: not p.get("default"))
    ready = next((p for p in real if not p.get("off")), None)
    if ready is None:
        raise NoPrinter(real[0]["name"] if real else "")
    return ready["name"]


def print_pdf(path: Path) -> str:
    """Print it, once, and return the printer's name. NoPrinter if there is nothing to print on."""
    if sys.platform == "win32":
        name = pick(_windows())
        _on_windows(path, name)
        return name
    if not shutil.which("lp"):
        raise NoPrinter
    name = pick(_cups())
    subprocess.run(["lp", "-d", name, "-o", "fit-to-page", str(path)], check=True, capture_output=True, timeout=30)
    return name.replace("_", " ")


def _cups() -> list[dict]:
    """The printers of a Mac (or Linux)."""
    def ask(*args) -> str:
        return subprocess.run(["lpstat", *args], capture_output=True, text=True, timeout=10, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin"}).stdout
    usual = re.search(r"destination: (\S+)", ask("-d"))
    return [{"name": m[1], "default": bool(usual) and usual[1] == m[1], "off": "disabled" in m[2]}
            for m in re.finditer(r"^printer (\S+) (.*)$", ask("-p"), re.M)]


def _windows() -> list[dict]:
    import win32print

    try:
        usual = win32print.GetDefaultPrinter()
    except Exception:  # there is none
        usual = ""
    found = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS, None, 2)
    offline, away = 0x400, 0x80 | 0x1000  # PRINTER_ATTRIBUTE_WORK_OFFLINE; PRINTER_STATUS_OFFLINE and _NOT_AVAILABLE
    return [{"name": p["pPrinterName"], "port": p["pPortName"] or "", "driver": p["pDriverName"] or "", "default": p["pPrinterName"] == usual,
             "off": bool(p["Attributes"] & offline or p["Status"] & away), "shared": bool(p["Attributes"] & (8 | 16)),
             "status": p["Status"]} for p in found]


def _on_windows(path: Path, name: str):
    """Windows can't print a PDF by itself, so each page goes to the printer as a picture, at its own fineness up to 300 dots an inch."""
    import pypdfium2
    import win32con
    import win32ui

    pdf, dc = pypdfium2.PdfDocument(str(path)), win32ui.CreateDC()
    try:
        dc.CreatePrinterDC(name)
        wide, high = dc.GetDeviceCaps(win32con.PHYSICALWIDTH), dc.GetDeviceCaps(win32con.PHYSICALHEIGHT)
        left, top = dc.GetDeviceCaps(win32con.PHYSICALOFFSETX), dc.GetDeviceCaps(win32con.PHYSICALOFFSETY)
        dots = min(300, dc.GetDeviceCaps(win32con.LOGPIXELSX))
        dc.StartDoc(path.stem)
        for page in pdf:
            dc.StartPage()
            draw(page, dc.GetHandleOutput(), dots, -left, -top, wide, high)
            dc.EndPage()
        dc.EndDoc()
    finally:
        dc.DeleteDC()
        pdf.close()


def draw(page, hdc, dots, x, y, wide, high, mono=False):
    """Fit the whole page in its part of a sheet, even for an unusually large source PDF."""
    from PIL import ImageWin

    scale = min(dots / 72, 4800 / max(page.get_size()))
    picture = page.render(scale=scale).to_pil().convert("L" if mono else "RGB")
    k = min(wide / picture.width, high / picture.height)
    w, h = round(picture.width * k), round(picture.height * k)
    x, y = x + (wide - w) // 2, y + (high - h) // 2
    ImageWin.Dib(picture).draw(hdc, (x, y, x + w, y + h))
