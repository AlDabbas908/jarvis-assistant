"""What the user means by "this": the web page, or the file, that is in front of them or selected in their folders."""
from __future__ import annotations

import os
import re

from .actions.front_text import local_file
from .actions.pc import ActionError
from .actions.windows import BROWSERS, web_address
from .mac import IS_MAC, osa

FOLDERS = {"explorer.exe", "finder.exe"}
_NAMED = re.compile(r"([^\\/:*?\"<>|]+\.[A-Za-z0-9]{2,5})\b(?: *\*)?(?: [-–—(\[]|$)")


class InFront:
    def __init__(self, desktop, files=None, office=None):
        """desktop: windows.Desktop or the Mac's. files: files.Files, to find one by the name in a window's title. office: saved.Office."""
        self.desktop, self.files, self.office = desktop, files, office

    def _window(self):
        from .quick_ask import current
        if request := current.get():
            front = request.front.window
            if not front or request.files:
                return None
        else:
            front = self.desktop.front()
        return next((w for w in self.desktop.windows() if w.id == front), None)

    def look(self, window=None, *, sending=False) -> tuple[str, object]:
        """("page", its address), ("files", their paths) or ("", None) for what is in front."""
        from .quick_ask import current
        if request := current.get():
            # The quick box can infer a document from its title. Only explicit attachments are safe to offer.
            return request.look() if not sending or request.files else ("", None)
        w = window or self._window()
        if w is None:
            return "", None
        exe = w.exe.lower()
        if sending:
            from .selection import off_limits

            if off_limits(exe):
                return "", None
        if exe in BROWSERS or exe == "safari.exe":
            if sending:
                # Only the browser's own bar, outside the page, or the Mac's document attribute.
                if IS_MAC:
                    path = self._mac_document(w)
                else:
                    page = self.desktop.page(w)
                    path = local_file(page.address) if page else ""
                return ("files", [path]) if path else ("", None)
            url = self._address(w)
            path = local_file(url)
            if path and os.path.isfile(path):
                return "files", [path]
            return ("page", url) if web_address(url) else ("", None)
        paths = self._selected(w, sending=sending) if exe in FOLDERS else self._document(w, sending=sending)
        if not sending:  # a missing item in a selection mustn't silently decide which to send
            paths = [p for p in paths if os.path.exists(p)]
        return ("files", paths) if paths else ("", None)

    def open_documents(self) -> list[str]:
        """Saved documents in other windows too. Never activate a window or start an editor."""
        paths = []
        if self.office:
            paths.extend(d.path for d in self.office.open_now() if d.program == "Word" and d.path and os.path.isabs(d.path))
        for w in self.desktop.windows():
            exe = w.exe.lower()
            if exe in FOLDERS or self.office and exe in ("winword.exe", "excel.exe", "powerpnt.exe"):
                continue
            if exe in BROWSERS or exe == "safari.exe":
                path = local_file(self._address(w))
                if path:
                    paths.append(path)
            else:
                paths.extend(self._document(w))
        return list(dict.fromkeys(paths))

    def _address(self, w) -> str:
        url = self.desktop.addresses([w]).get(w.id, "")
        if url or IS_MAC:
            return url or (self._mac_document(w) if IS_MAC else "")
        try:  # a file open in the browser isn't a web address, so that didn't give it
            from .actions.front_text import FrontText

            return FrontText(self.desktop)._address(w.id)
        except Exception:
            return ""

    # ---------- files ----------
    def _selected(self, w, *, sending=False) -> list[str]:
        """What is selected in the folder window in front."""
        if IS_MAC:
            try:
                if sending:  # reject Finder aliases before coercing them to paths, including a link to an ordinary file
                    out = osa('set out to ""\ntell application "Finder"\nset chosen to selection\nrepeat with f in chosen\n'
                              'if class of f is alias file then return ""\nset p to POSIX path of (f as alias)\n'
                              'if p contains linefeed or p contains return then return ""\nset out to out & p & linefeed\n'
                              'end repeat\nend tell\nreturn out')
                    return [p for p in out.split("\n") if p]
                return [p for p in osa('set out to ""\ntell application "Finder" to set chosen to selection as alias list\nrepeat with f in chosen\n'
                                       'set out to out & POSIX path of f & linefeed\nend repeat\nreturn out').splitlines() if p]
            except ActionError as e:
                if "allow" in str(e):
                    raise
                return []
        try:
            tab = self._tab(w)
            return [str(i.Path) for i in tab.Document.SelectedItems()] if tab else []
        except Exception:  # Explorer is busy, or the window closed as it was read
            return []

    def folder(self) -> str:
        """The folder open in the window in front, or ""."""
        w = self._window()
        if w is None or w.exe.lower() not in FOLDERS:
            return ""
        try:
            if IS_MAC:
                return osa('tell application "Finder" to return POSIX path of (target of front Finder window as alias)')
            tab = self._tab(w)
            path = str(tab.Document.Folder.Self.Path) if tab else ""
            return path if os.path.isdir(path) else ""  # "This PC" isn't one
        except Exception:
            return ""

    @staticmethod
    def _tab(w):
        """The tab being looked at in a File Explorer window."""
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        tabs = [t for t in win32com.client.Dispatch("Shell.Application").Windows() if int(t.HWND) == w.id]
        if len(tabs) > 1:  # each tab of a window is listed: the one it is named after is the one being looked at
            tabs = [t for t in tabs if t.LocationName and w.title.startswith(str(t.LocationName))]
        return tabs[0] if len(tabs) == 1 else None

    def _document(self, w, *, sending=False) -> list[str]:
        """The file the window in front shows."""
        if IS_MAC:
            path = self._mac_document(w)
            if path:
                return [path]
        elif self.office and w.exe.lower() in ("winword.exe", "excel.exe", "powerpnt.exe"):
            program = {"winword.exe": "Word", "excel.exe": "Excel", "powerpnt.exe": "PowerPoint"}[w.exe.lower()]
            mine = next((d for d in self.office.open_now() if d.front and d.program == program), None)
            if mine and not mine.path:
                raise ActionError("That document has never been saved, so there's no file to send yet. Save it, then ask me again.")
            if sending and mine and mine.changed:
                raise ActionError("That document has unsaved changes. Save it, then ask me again.")
            if mine and os.path.isabs(mine.path) and os.path.exists(mine.path):
                return [mine.path]
        if sending:
            return []
        named = _NAMED.search(w.title)
        if not named or not self.files:
            return []
        name = named[1].strip().lower()
        fits = [f for f in self.files.index.files() if not f.folder and f.name.lower() == name]
        if len(fits) != 1:  # two files with that name: sending the wrong one is worse than asking for it by name
            return []
        return [fits[0].path]

    @staticmethod
    def _mac_document(w) -> str:
        from .mac.front_text import Element, file_of
        from .mac.native import ax_windows, on_screen

        try:
            pid = getattr(w, "pid", 0) or next((x["pid"] for x in on_screen() if x["id"] == w.id), 0)
            ref = ax_windows(pid).get(w.id) if pid else None
            return file_of(str(Element(ref).get("AXDocument") or "")) if ref is not None else ""
        except Exception:
            return ""


def make_in_front(pc, files=None) -> InFront | None:
    """None when neither on Windows nor on a Mac."""
    from .actions.pc import IS_WINDOWS

    if IS_MAC:
        from .mac.desktop import MacDesktop

        return InFront(MacDesktop(pc), files)
    if not IS_WINDOWS:
        return None
    from .actions.windows import Desktop
    from .saved import Office

    return InFront(Desktop(pc), files, Office())
