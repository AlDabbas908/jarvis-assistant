"""The text of whatever is open in front: a web page, a PDF, an Obsidian note, a Word document, slides (Windows only).

It only looks. A file is read from disk where the window says which one it is, Word and PowerPoint are asked for
their text, and anything else, web pages above all, is read through Windows' accessibility tools: nothing is
clicked or scrolled, no page is fetched again, and one you are signed in to works like any other.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ..aloud_text import Node, page_parts
from .pc import ActionError
from .screen import OFF_LIMITS
from .windows import BROWSERS

BROWSER_NAME = re.compile(r"(?: - Profile \d+| - [^-]{1,30})? [-—–] (?:Google Chrome|Microsoft\u200b? Edge|Mozilla Firefox|Brave|Opera|Vivaldi|Arc)$")
FILE_NAME = re.compile(r"([^\\/:*?\"<>|]+\.(?:pdf|docx|pptx|md|txt))\b", re.I)
_BARE = re.compile(r"^(?:https?://)?(?:www\.)?")  # what a browser may leave out of an address
WAIT = 4.0         # seconds for a browser to describe its page: it only starts once asked
MOST = 40_000      # elements of a page


@dataclass
class Found:
    """Something to read."""
    title: str
    kind: str    # pdf, note, slides, page, document or text
    key: str     # the same thing another day has the same one
    parts: list  # (place, text) or (place, text, whether it is a heading)
    url: str = ""  # a page's address for credit, preserving case, without query or fragment


def file_text(path: str, copy: str | None = None) -> Found:
    """A file's text. copy: a text version of it, for a scan."""
    from ..vault_index import read

    p = Path(path)
    ext = p.suffix.lower()
    if ext not in (".pdf", ".docx", ".pptx", ".md", ".txt"):
        raise ActionError(f"I can't read {ext.lstrip('.') or 'that kind of'} files directly. Open it, and ask me to read it from there.")
    try:
        parts = read(p)[1]
    except ImportError:
        raise ActionError("I can't open PDFs yet: the pypdfium2 package is missing on this PC.") from None
    except PermissionError:
        raise ActionError(f"Another program is holding on to {p.stem}. Close it there and ask again.") from None
    except FileNotFoundError:
        raise ActionError(f"{p.stem} isn't there any more.") from None
    except Exception as e:  # damaged, or a password on it
        raise ActionError(f"I couldn't open {p.stem}. It may be damaged or have a password.") from e
    kind = {".pdf": "pdf", ".md": "note", ".txt": "text", ".pptx": "slides"}.get(ext, "document")
    if kind == "pdf" and sum(len(t) for _, t in parts) < 25 * len(parts):  # pictures of pages
        if not copy:
            raise ActionError(f"{name_of(p.stem)} is a scan, just pictures of its pages, so there's no text in it for me to read.")
        parts, kind = read(Path(copy))[1], "text"
    return Found(name_of(p.stem), kind, os.path.normcase(str(p)), parts)


def name_of(stem: str) -> str:
    """A file's name as you'd say it."""
    return re.sub(r"\s+", " ", re.sub(r"\((?:\d+|final|copy)\)|[_#]", " ", stem, flags=re.I)).strip() or stem


def local_file(address: str) -> str:
    """The path in an address bar showing a file on this PC, or ""."""
    a = unquote(address.strip().split("#")[0].split("?")[0])  # first: one in the file's own name is written %23
    if a.lower().startswith("file:"):
        a = re.sub(r"^file:/*", "", a, flags=re.I)
    return a.replace("/", "\\") if re.match(r"[a-zA-Z]:[\\/]", a) else ""


class FrontText:
    def __init__(self, desktop, find=lambda name, within="": None):
        """desktop: windows.Desktop. find(name, within): the path of the newest file with that name, in a folder called `within` if given."""
        self.desktop, self.find = desktop, find
        self.shape = page_parts  # what makes parts of a page's elements (ask_page.py has another)
        self.cut = False         # the last page had more elements than are looked at
        self._uia = self._mod = None

    def look(self, page_only: bool = False) -> Found | None:
        """What is open in front. None if there's no text in it. ActionError says why it can't be read."""
        front = self.desktop.front()
        w = next((w for w in self.desktop.windows() if w.id == front), None)
        if w is None:
            raise ActionError("I can't see anything open to read.")
        exe = w.exe.lower()
        if exe.removesuffix(".exe").replace(" ", "") in OFF_LIMITS:
            raise ActionError("I don't read out what's in that program.")
        if exe in BROWSERS:
            return self._browser(w, page_only)
        if page_only:
            return None
        if exe == "obsidian.exe":
            m = re.fullmatch(r"(?P<note>.+) - (?P<vault>.+?) - Obsidian.*", w.title)
            path = self.find(f"{m['note']}.md", m["vault"]) if m else None
            if path:
                return file_text(path)
        elif exe == "winword.exe":
            found = self._word()
            if found:
                return found
        elif exe == "powerpnt.exe":
            found = self._slides()
            if found:
                return found
        named = FILE_NAME.search(w.title)
        path = self.find(named[1].strip()) if named else None
        return file_text(path) if path else self._seen(w.id, w.title)

    # ---------- browsers ----------
    def _browser(self, w, page_only: bool = False) -> Found | None:
        title = BROWSER_NAME.sub("", w.title).strip()
        address = self._address(w.id)
        path = local_file(address)
        if page_only and (path or not re.match(r"^(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:[/:?#]|$)", address, re.I)):
            return None
        if not path and re.search(r"\.pdf$", title, re.I) and not address:
            path = self.find(title) or ""
        if path and os.path.splitext(path)[1].lower() in (".pdf", ".md", ".txt", ".docx"):
            return file_text(path)
        found = self._seen(w.id, title)
        if found is None and re.search(r"\.pdf(?:$|[?#])", address, re.I):
            raise ActionError("Your browser isn't showing me the text of that PDF. Download it, and I'll read it from there.")
        if found and address:
            u = urlsplit(address if "://" in address else f"https://{address}")
            found.key = f"{u.netloc}{u.path}?{u.query}".lower()
            found.url = u._replace(query="", fragment="").geturl()
        return found

    def _bar(self, window: int):
        """(a browser window's address bar, what is in it as something to read and change), or (None, None)."""
        u, m = self._start()
        import comtypes

        try:
            edit = u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, m.UIA_EditControlTypeId)
            bar = u.CreateOrCondition(u.CreatePropertyCondition(m.UIA_AccessKeyPropertyId, "Ctrl+L"),
                                      u.CreatePropertyCondition(m.UIA_NamePropertyId, "Address and search bar"))
            found = u.ElementFromHandle(window).FindFirst(m.TreeScope_Descendants, u.CreateAndCondition(edit, bar))
            p = found.GetCurrentPattern(m.UIA_ValuePatternId) if found else None
            return (found, p.QueryInterface(m.IUIAutomationValuePattern)) if p else (None, None)
        except comtypes.COMError:
            return None, None

    def _address(self, window: int) -> str:
        import comtypes

        try:
            value = self._bar(window)[1]
            return (value.CurrentValue or "") if value else ""
        except comtypes.COMError:
            return ""

    def go_to(self, window: int, url: str) -> bool:
        """Have the tab that window shows go to `url`, as if it had been typed in its address bar. False, with nothing pressed, if that isn't possible."""
        import comtypes

        try:
            bar, value = self._bar(window)
            if not bar:
                return False
            self.desktop.use(window)
            bar.SetFocus()
            value.SetValue(url)
            time.sleep(0.1)
            if _BARE.sub("", value.CurrentValue or "") != _BARE.sub("", url) or not bar.CurrentHasKeyboardFocus or self.desktop.front() != window:
                return False  # Enter would land somewhere else
            self.desktop.pc.press("enter")
            return True
        except comtypes.COMError:
            return False

    # ---------- anything, through UI Automation ----------
    def _start(self):
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitialize()  # requests may come from any thread
        except OSError:
            pass  # that thread is set up another way already
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient

        # Made afresh each time: one made on another thread may not be used on this one.
        self._mod = UIAutomationClient
        self._uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=UIAutomationClient.IUIAutomation)
        return self._uia, self._mod

    def _seen(self, window: int, title: str) -> Found | None:
        """The document in a window, once it has described itself."""
        deadline, before = time.time() + WAIT, 0
        while True:
            parts = self._parts(window)
            size = sum(len(p[1]) for p in parts)
            if (size > 200 and size == before) or time.time() > deadline:
                break
            before = size
            time.sleep(0.3)
        if size < 40:
            return None
        return Found(title or "this page", "page", f"window:{title.lower()}", parts)

    def _parts(self, window: int) -> list:
        import comtypes

        u, m = self._start()
        try:
            top = u.ElementFromHandle(window)
            of = u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, m.UIA_DocumentControlTypeId)
            docs = top.FindAll(m.TreeScope_Descendants, of)
            wanted = u.CreateCacheRequest()
            for p in (_TYPE, _NAME, _ARIA, _LANDMARK, _HEADING):
                try:
                    wanted.AddProperty(p)
                except comtypes.COMError:  # an older Windows without headings
                    pass
            wanted.TreeScope = m.TreeScope_Subtree
            best: list = []
            for i in range(min(docs.Length, 6)):
                e = docs.GetElement(i)
                left = [MOST]
                parts = self.shape(_node(e.BuildUpdatedCache(wanted), left))
                if not parts:
                    parts = self._plain(e, m)
                if sum(len(p[1]) for p in parts) > sum(len(p[1]) for p in best):
                    best, self.cut = parts, left[0] <= 0
            return best
        except comtypes.COMError:  # the page changed under it
            return []

    @staticmethod
    def _plain(e, m) -> list:
        """The whole text of a document that has no parts, such as Notepad's."""
        p = e.GetCurrentPattern(m.UIA_TextPatternId)
        text = p.QueryInterface(m.IUIAutomationTextPattern).DocumentRange.GetText(1_000_000) if p else ""
        return [("", text)] if text and text.strip() else []

    # ---------- Office ----------
    @staticmethod
    def _office(program: str):
        import pythoncom
        import win32com.client

        try:
            pythoncom.CoInitialize()
        except pythoncom.com_error:
            pass
        return win32com.client.GetActiveObject(program)

    def _word(self) -> Found | None:
        try:
            app = self._office("Word.Application")
            try:
                doc = app.ActiveDocument
            except Exception:  # opened read-only from the internet
                doc = app.ActiveProtectedViewWindow.Document
            text = str(doc.Content.Text)
            name = str(doc.Name)
            key = str(doc.FullName)
        except Exception:  # busy, or asking something
            return None
        text = re.sub(r"\r?\x07", "\r", text)  # the ends of table cells
        return Found(name_of(os.path.splitext(name)[0]), "document", os.path.normcase(key), [("", text)]) if text.strip() else None

    def _slides(self) -> Found | None:
        try:
            deck = self._office("PowerPoint.Application").ActivePresentation
            name, key, parts = str(deck.Name), str(deck.FullName), []
            for slide in deck.Slides:
                texts = [str(s.TextFrame.TextRange.Text) for s in slide.Shapes if s.HasTextFrame and s.TextFrame.HasText]
                parts.append((f"slide {slide.SlideIndex}", "\n".join(texts)))
        except Exception:
            return None
        return Found(name_of(os.path.splitext(name)[0]), "slides", os.path.normcase(key), parts) if any(t.strip() for _, t in parts) else None


# ---------- elements into Nodes ----------
_TYPE, _NAME, _ARIA, _LANDMARK, _HEADING = 30003, 30005, 30101, 30157, 30173
_TYPES = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50006: "image", 50007: "listitem", 50008: "list", 50009: "menu", 50010: "menubar",
          50011: "menuitem", 50012: "progressbar", 50013: "radio", 50014: "scrollbar", 50015: "slider", 50018: "tablist", 50019: "tab", 50020: "text", 50021: "toolbar",
          50022: "tooltip", 50023: "tree", 50028: "grid", 50036: "table"}
_LANDMARKS = {80001: "form", 80002: "main", 80003: "navigation", 80004: "search"}
_KNOWN = {"navigation", "banner", "contentinfo", "complementary", "search", "main", "article", "paragraph", "heading", "blockquote", "listitem", "list", "dialog", "alertdialog",
          "alert", "status", "figure", "note", "strong", "emphasis", "code", "mark", "subscript", "superscript", "time", "math", "form", "menu", "toolbar", "table", "grid",
          "doc-endnotes", "doc-bibliography", "switch", "tablist"}


def role_of(kind: int, aria: str, landmark: int, heading: int) -> str:
    """What an element is, from what Windows says of it."""
    if aria.lower() in _KNOWN:
        return aria.lower()
    if 80051 <= (heading or 0) <= 80059:  # heading levels 1 to 9
        return "heading"
    return _LANDMARKS.get(landmark or 0) or _TYPES.get(kind, "group")


def _node(e, left: list) -> Node:
    def value(p, default):
        try:
            v = e.GetCachedPropertyValue(p)
            return v if isinstance(v, type(default)) else default
        except Exception:  # not known here
            return default
    n = Node(role_of(value(_TYPE, 0), value(_ARIA, ""), value(_LANDMARK, 0), value(_HEADING, 0)), value(_NAME, ""))
    left[0] -= 1
    inside = e.GetCachedChildren() if left[0] > 0 else None
    if inside:
        for i in range(inside.Length):
            if left[0] <= 0:
                break
            n.inside.append(_node(inside.GetElement(i), left))
    return n


def make_front_text(pc, files=None) -> FrontText | None:
    """None when neither on Windows nor on a Mac."""
    from ..mac import IS_MAC
    from .pc import IS_WINDOWS

    if not (IS_WINDOWS or IS_MAC):
        return None
    from .windows import Desktop

    def find(name: str, within: str = "") -> str | None:
        if files is None:
            return None
        fits = [f for f in files.index.files() if not f.folder and f.name.lower() == name.lower()
                and (not within or within.lower() in (p.lower() for p in Path(f.path).parts[:-1]))]
        return max(fits, key=lambda f: f.modified).path if fits else None
    if IS_MAC:
        from ..mac.desktop import MacDesktop
        from ..mac.front_text import MacFrontText

        return MacFrontText(MacDesktop(pc), find)
    return FrontText(Desktop(pc), find)
