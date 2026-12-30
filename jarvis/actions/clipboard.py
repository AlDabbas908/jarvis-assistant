"""Reading and replacing the highlighted text in whatever window is in front (Windows only).

There is no one way to ask every app for its selection, so this presses the copy key and puts the
clipboard back afterwards, pictures and files included. The key is Ctrl+Insert, not Ctrl+C: in a
terminal with nothing highlighted, Ctrl+C would stop the program running there.
"""
from __future__ import annotations

import ctypes
import re
import struct
import threading
import time
from ctypes import wintypes

from .pc import ActionError

CF_UNICODETEXT = 13
CF_HDROP = 15  # files
CF_DIB = 8     # a picture
# Formats that aren't plain memory (bitmaps, metafiles, palettes), so can't be saved as bytes. Windows
# makes them again from the ones that are, such as CF_DIB for a picture.
_NOT_MEMORY = {2, 3, 9, 14}
# Links back into the program that copied, no use once it has let go of the clipboard.
_NOT_KEPT = {"DataObject", "Ole Private Data", "FileContents"}
MAX_SAVED = 300_000_000  # bytes. With more than this on the clipboard, leave it alone
MAX_PICTURE = 80_000_000  # bytes of one picture kept to paste again (copied.py): two 4K screens
# How a program says that what it copied is a secret, or only there for a moment: any of these, or the last one with a 0 in it.
_SECRET = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
_IN_HISTORY = "CanIncludeInClipboardHistory"

COPY_WAIT = 0.6    # seconds for an app to answer the copy key
PASTE_WAIT = 0.5   # and to have read the clipboard after the paste key


class Desk:
    """The window in front, its highlighted text and the clipboard."""

    def __init__(self, pc):
        self.pc = pc
        self.busy = threading.RLock()  # held while the clipboard has something on it that the user didn't copy
        self.u = ctypes.WinDLL("user32", use_last_error=True)  # own copies, so the types below stay here
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k = self.u, self.k
        for f, res, args in (
                (u.GetForegroundWindow, wintypes.HWND, []),
                (u.GetWindowTextW, ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
                (u.GetWindowThreadProcessId, wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
                (u.CreateWindowExW, wintypes.HWND, [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                                    wintypes.HINSTANCE, wintypes.LPVOID]),
                (u.DestroyWindow, wintypes.BOOL, [wintypes.HWND]),
                (u.OpenClipboard, wintypes.BOOL, [wintypes.HWND]),
                (u.CloseClipboard, wintypes.BOOL, []),
                (u.EmptyClipboard, wintypes.BOOL, []),
                (u.EnumClipboardFormats, wintypes.UINT, [wintypes.UINT]),
                (u.GetClipboardFormatNameW, ctypes.c_int, [wintypes.UINT, wintypes.LPWSTR, ctypes.c_int]),
                (u.RegisterClipboardFormatW, wintypes.UINT, [wintypes.LPCWSTR]),
                (u.IsClipboardFormatAvailable, wintypes.BOOL, [wintypes.UINT]),
                (u.GetClipboardData, wintypes.HANDLE, [wintypes.UINT]),
                (u.SetClipboardData, wintypes.HANDLE, [wintypes.UINT, wintypes.HANDLE]),
                (u.GetClipboardSequenceNumber, wintypes.DWORD, []),
                (k.GlobalAlloc, wintypes.HGLOBAL, [wintypes.UINT, ctypes.c_size_t]),
                (k.GlobalFree, wintypes.HGLOBAL, [wintypes.HGLOBAL]),
                (k.GlobalLock, wintypes.LPVOID, [wintypes.HGLOBAL]),
                (k.GlobalUnlock, wintypes.BOOL, [wintypes.HGLOBAL]),
                (k.GlobalSize, ctypes.c_size_t, [wintypes.HGLOBAL])):
            f.restype, f.argtypes = res, args

    # ---------- the window in front ----------
    def front(self) -> tuple[int, str, str]:
        """(window, its title, its program's name) for the window in front."""
        import psutil

        window = self.u.GetForegroundWindow()
        if not window:
            return 0, "", ""
        title, owner = ctypes.create_unicode_buffer(300), wintypes.DWORD()
        self.u.GetWindowTextW(window, title, 300)
        self.u.GetWindowThreadProcessId(window, ctypes.byref(owner))
        try:
            program = psutil.Process(owner.value).name()
        except (psutil.Error, ValueError):
            program = ""
        return window, title.value, program

    # ---------- highlighted text ----------
    @staticmethod
    def keyboard_field(front):
        from ..keyboard_field import windows_field

        return windows_field(front)

    def selected(self) -> str:
        """The highlighted text, or "" if there is none. The clipboard is left as it was."""
        from ..quick_ask import current, keys_back
        with self.busy:
            keys_back()
            if req := current.get():
                if not req.front.window or req.files or self.front()[0] != req.front.window:
                    return ""
            return self._selected()

    def read_text(self, selected: bool) -> tuple[str, str]:
        """Plain and HTML versions of the same copy, respecting the application's privacy markers."""
        with self.busy:
            return (self._selected(self._rich_copy) or ("", "")) if selected else self._rich_copy()

    def _rich_copy(self):
        was = self.count()
        kind, text = self.peek()
        if kind != "text":
            return "", ""
        with _Open(self):
            data = self._read(self.u.RegisterClipboardFormatW("HTML Format")) or b""
        if self.count() != was:
            raise ActionError("The clipboard changed.")
        return text, data[:2_000_000].rstrip(b"\0").decode("utf-8", "replace")

    def _selected(self, read=None):
        before = self._save()
        was = self.u.GetClipboardSequenceNumber()
        self.pc.press("ctrl+insert")
        deadline = time.time() + COPY_WAIT
        while self.u.GetClipboardSequenceNumber() == was:
            if time.time() > deadline:
                return ""  # nothing was copied, so nothing to put back
            time.sleep(0.02)
        time.sleep(0.05)  # apps that write several formats, one after another
        try:
            return (read or self.copied)()
        finally:
            self._restore(before)

    def paste(self, text: str, *, check=None):
        """Type over the highlighted text by pasting. The clipboard is left as it was."""
        self._paste({CF_UNICODETEXT: self._as_text(text)}, check=check)

    def paste_text(self, text: str, html: str, window: tuple):
        """A temporary rich copy. Recheck the target after touching the clipboard, just before Paste."""
        with self.busy:
            data = {CF_UNICODETEXT: self._as_text(text)}
            if html:
                data[self.u.RegisterClipboardFormatW("HTML Format")] = html_format(html)
            self._paste(data, window=window)

    def paste_picture(self, dib: bytes):
        self._paste({CF_DIB: dib}, PASTE_WAIT * 2)

    def paste_files(self, files: list[str]):
        self._paste({CF_HDROP: self._as_files(files)}, PASTE_WAIT * 2)

    def _paste(self, data: dict[int, bytes], wait: float = PASTE_WAIT, window=None, *, check=None):
        before = self._save()
        written = None
        try:
            written = self._write(data, passing=True)
            if window is not None and self.front() != window:
                raise ActionError("The window changed before I could paste.")
            if check:
                check()  # verify the field and the clipboard at the last possible moment
            if written is not None and self.count() != written:
                raise ActionError("The clipboard changed before I could paste.")
            self.pc.press("ctrl+v")
            time.sleep(wait)
        finally:
            if written is None or self.count() == written:
                self._restore(before)

    def paste_file(self, file, press):
        """Paste a file, as if it had been copied in a folder. press(): press the paste key where it goes. The clipboard is left as it was."""
        before = self._save()
        self._write({CF_HDROP: self._as_files([file])}, passing=True)
        try:
            press()
            time.sleep(PASTE_WAIT * 2)
        finally:
            self._restore(before)

    def undo(self):
        self.pc.press("ctrl+z")

    # ---------- the clipboard ----------
    def copied(self) -> str:
        with _Open(self):
            data = self._read(CF_UNICODETEXT)
        if not data:
            return ""
        return re.sub(r"\r\n?", "\n", data[:len(data) // 2 * 2].decode("utf-16-le", "replace").split("\0", 1)[0])

    def put_on_clipboard(self, text: str, passing: bool = False):
        """passing: only there for a moment, so keep it out of the clipboard history (Win+V)."""
        self._write({CF_UNICODETEXT: self._as_text(text)}, passing)

    def put_picture(self, dib: bytes):
        self._write({CF_DIB: dib}, passing=False)

    def put_files(self, files: list[str]):
        self._write({CF_HDROP: self._as_files(files)}, passing=False)

    @staticmethod
    def _as_text(text: str) -> bytes:
        return (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le")

    @staticmethod
    def _as_files(files: list) -> bytes:
        # DROPFILES: where the names start, no point, not in a window's frame, wide characters; then the names.
        return struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("".join(f"{f}\0" for f in files) + "\0").encode("utf-16-le")

    # ---------- noticing what is copied (copied.py) ----------
    def closed_to_me(self) -> str:
        """Why what is copied can't be seen, "" if it can."""
        return ""

    def count(self) -> int:
        """Goes up each time something is put on the clipboard."""
        return self.u.GetClipboardSequenceNumber()

    def peek(self) -> tuple[str, object]:
        """("text", it), ("files", their paths), ("picture", its bytes), or ("", None) for anything else and for what the program
        that copied it says is a secret or only there for a moment, as password managers and private windows do."""
        with _Open(self):
            if any(self.u.IsClipboardFormatAvailable(self.u.RegisterClipboardFormatW(f)) for f in _SECRET):
                return "", None
            history = self.u.RegisterClipboardFormatW(_IN_HISTORY)
            if self.u.IsClipboardFormatAvailable(history) and not any(self._read(history) or b"\0"):
                return "", None
            if self.u.IsClipboardFormatAvailable(CF_UNICODETEXT):
                data = self._read(CF_UNICODETEXT) or b""
                return "text", re.sub(r"\r\n?", "\n", data[:len(data) // 2 * 2].decode("utf-16-le", "replace").split("\0", 1)[0])
            if self.u.IsClipboardFormatAvailable(CF_HDROP):
                data = self._read(CF_HDROP) or b""
                if len(data) > 20:
                    start, wide = struct.unpack_from("<I", data)[0], struct.unpack_from("<I", data, 16)[0]
                    names = data[start:]
                    names = (names[:len(names) // 2 * 2].decode("utf-16-le", "replace") if wide else names.decode("mbcs", "replace")).split("\0\0", 1)[0]
                    return "files", [n for n in names.split("\0") if n]
            if self.u.IsClipboardFormatAvailable(CF_DIB):
                data = self._read(CF_DIB)
                if data and len(data) <= MAX_PICTURE:
                    return "picture", data
        return "", None

    def put_rich(self, text: str, html: str):
        """Text with italics and the like, for a program that takes them, and the plain words for one that doesn't."""
        self._write({CF_UNICODETEXT: (text.replace("\n", "\r\n") + "\0").encode("utf-16-le"), self.u.RegisterClipboardFormatW("HTML Format"): html_format(html)}, passing=False)

    def _save(self) -> dict[int, bytes]:
        saved, size, fmt = {}, 0, 0
        with _Open(self):
            while fmt := self.u.EnumClipboardFormats(fmt):
                if fmt in _NOT_MEMORY or 0x80 <= fmt <= 0x8F or 0x200 <= fmt <= 0x3FF or self._name(fmt) in _NOT_KEPT:
                    continue
                data = self._read(fmt)
                if data is not None:
                    saved[fmt] = data
                    size += len(data)
                if size > MAX_SAVED:
                    raise ActionError("There's too much on the clipboard to keep it safe.")
        return saved

    def _restore(self, saved: dict[int, bytes]):
        try:
            self._write(saved, passing=True)
        except ActionError as e:
            print(f"(the clipboard couldn't be put back: {e})")

    def _name(self, fmt: int) -> str:
        buf = ctypes.create_unicode_buffer(200)
        return buf.value if fmt >= 0xC000 and self.u.GetClipboardFormatNameW(fmt, buf, 200) else ""

    def _read(self, fmt: int) -> bytes | None:
        handle = self.u.GetClipboardData(fmt)
        size = self.k.GlobalSize(handle) if handle else 0
        at = self.k.GlobalLock(handle) if size else None
        if not at:
            return None
        try:
            return ctypes.string_at(at, size)
        finally:
            self.k.GlobalUnlock(handle)

    def _write(self, data: dict[int, bytes], passing: bool):
        if passing:
            data = {**data, self.u.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"): b"\0"} if data else data
        with _Open(self):
            self.u.EmptyClipboard()
            for fmt, content in data.items():
                handle = self.k.GlobalAlloc(0x0002, max(1, len(content)))  # GMEM_MOVEABLE
                at = self.k.GlobalLock(handle) if handle else None
                if not at:
                    raise ActionError("Windows is out of memory for the clipboard.")
                ctypes.memmove(at, content, len(content))
                self.k.GlobalUnlock(handle)
                if not self.u.SetClipboardData(fmt, handle):  # on success Windows owns the memory
                    self.k.GlobalFree(handle)
                    if fmt == CF_UNICODETEXT:
                        raise ActionError("Windows refused the text.")
            return self.count()


def html_format(html: str) -> bytes:
    """As Windows wants it on the clipboard: headed by how many bytes in each part of it begins and ends."""
    head = "Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\nStartFragment:{:010d}\r\nEndFragment:{:010d}\r\n"
    before, body, after = b"<html><body>\r\n<!--StartFragment-->", html.encode("utf-8"), b"<!--EndFragment-->\r\n</body></html>"
    start = len(head.format(0, 0, 0, 0))
    first = start + len(before)
    return head.format(start, first + len(body) + len(after), first, first + len(body)).encode("ascii") + before + body + after + b"\0"


class _Open:
    """The clipboard, opened by a window of our own: without one, Windows may refuse to fill it."""

    def __init__(self, desk: Desk):
        self.u = desk.u

    def __enter__(self):
        self.window = self.u.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        for _ in range(50):  # another program may have it for a moment
            if self.u.OpenClipboard(self.window):
                return self
            time.sleep(0.01)
        self.u.DestroyWindow(self.window)
        raise ActionError("Another program is holding on to the clipboard.")

    def __exit__(self, *exc):
        self.u.CloseClipboard()
        self.u.DestroyWindow(self.window)
