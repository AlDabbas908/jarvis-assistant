"""The highlighted text and the clipboard on a Mac: the same methods as clipboard.py's Desk."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ..actions.pc import ActionError
from . import native

MAX_SAVED = 300_000_000
MAX_PICTURE = 80_000_000
COPY_WAIT, PASTE_WAIT = 0.6, 0.5


class MacDesk:
    def __init__(self, pc):
        self.pc = pc
        self.busy = threading.RLock()  # held while the clipboard has something on it that the user didn't copy

    def front(self) -> tuple[int, str, str]:
        w = next(iter(native.on_screen()), None)
        return (w["id"], w["title"], native.exe_of(w["app"])) if w else (0, "", "")

    @staticmethod
    def keyboard_field(front):
        from ..keyboard_field import mac_field

        return mac_field(front)

    def selected(self) -> str:
        """The highlighted text, or "" if there is none. The clipboard is left as it was."""
        from ..quick_ask import current, keys_back
        with self.busy:
            keys_back()
            if req := current.get():
                window, title, _ = self.front()
                if not req.front.window or req.files or window != req.front.window or title and title != req.front.title:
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
        data = native.clip_data("public.html")
        if self.count() != was:
            raise ActionError("The clipboard changed.")
        return text, data[:2_000_000].rstrip(b"\0").decode("utf-8", "replace")

    def _selected(self, read=None):
        native.ax()
        before, was = native.clip_save(MAX_SAVED), native.clip_count()
        self.pc.press("cmd+c")
        end = time.monotonic() + COPY_WAIT
        while native.clip_count() == was:
            if time.monotonic() > end:
                return ""
            time.sleep(0.02)
        time.sleep(0.05)
        try:
            return (read or self.copied)()
        finally:
            self._restore(before)

    def paste(self, text: str, *, check=None):
        self._paste([{native.TEXT: text.encode("utf-8")}], check=check)

    def paste_text(self, text: str, html: str, window: tuple):
        """A temporary rich copy. Recheck the target after touching the clipboard, just before Paste."""
        with self.busy:
            item = {native.TEXT: text.encode("utf-8")}
            if html:
                item["public.html"] = f'<meta charset="utf-8">{html}'.encode()
            self._paste([item], window=window)

    def paste_picture(self, png: bytes):
        self._paste([self._as_picture(png)], PASTE_WAIT * 2)

    def paste_files(self, files: list[str]):
        self._paste(self._as_files(files), PASTE_WAIT * 2)

    def _paste(self, items: list[dict], wait: float = PASTE_WAIT, window=None, *, check=None):
        native.ax()
        before = native.clip_save(MAX_SAVED)
        written = None
        try:
            written = native.clip_write([{**item, native.PASSING: b""} for item in items])
            if window is not None and self.front() != window:
                raise ActionError("The window changed before I could paste.")
            if check:
                check()  # verify the field and the clipboard at the last possible moment
            if written is not None and self.count() != written:
                raise ActionError("The clipboard changed before I could paste.")
            self.pc.press("cmd+v")
            time.sleep(wait)
        finally:
            if written is None or self.count() == written:
                self._restore(before)

    def undo(self):
        self.pc.press("cmd+z")

    def copied(self) -> str:
        return native.clip_text().replace("\r\n", "\n").replace("\r", "\n")

    def put_on_clipboard(self, text: str, passing: bool = False):
        native.clip_write([{native.TEXT: text.encode("utf-8"), **({native.PASSING: b""} if passing else {})}])

    def put_picture(self, picture: bytes):
        native.clip_write([self._as_picture(picture)])

    def put_files(self, files: list[str]):
        native.clip_write(self._as_files(files))

    @staticmethod
    def _as_picture(data: bytes) -> dict:
        return {native.PNG if data.startswith(b"\x89PNG") else native.TIFF: data}

    @staticmethod
    def _as_files(files: list[str]) -> list[dict]:
        return [{native.FILE: Path(f).as_uri().encode()} for f in files]

    # ---------- noticing what is copied (copied.py) ----------
    def closed_to_me(self) -> str:
        """Why what is copied can't be seen, "" if it can. macOS asks the user before an app may read the clipboard by itself."""
        return "" if native.clip_open() else ("macOS won't let me see what you copy, {user}. Open System Settings, Privacy and Security, Paste from Other Apps, "
                                              "and allow it for me.")

    def count(self) -> int:
        return native.clip_count()

    def peek(self) -> tuple[str, object]:
        """As on Windows."""
        if not native.clip_open():  # it would ask about every single thing copied
            return "", None
        kinds = native.clip_kinds()
        if any(k in native.SECRET for k in kinds):
            return "", None
        if native.FILE in kinds:
            return "files", [unquote(urlsplit(f).path) for f in native.clip_each(native.FILE)]
        if native.TEXT in kinds:
            return "text", self.copied()
        for kind in (native.PNG, native.TIFF):
            if kind in kinds:
                data = native.clip_data(kind)
                return ("picture", data) if data and len(data) <= MAX_PICTURE else ("", None)
        return "", None

    def put_rich(self, text: str, html: str):
        """Text with italics and the like, for a program that takes them, and the plain words for one that doesn't."""
        native.clip_write([{native.TEXT: text.encode("utf-8"), "public.html": f'<meta charset="utf-8">{html}'.encode()}])

    def _restore(self, saved: list[dict]):
        try:
            native.clip_write([{**kept, native.PASSING: b""} for kept in saved])
        except ActionError as e:
            print(f"(the clipboard couldn't be put back: {e})")
