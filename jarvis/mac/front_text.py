"""The text of whatever is open in front on a Mac: the same as FrontText, with macOS's ways of finding it out.

Most Mac apps say which file a window shows, so that file is read. A web page is read through the accessibility tools.
"""
from __future__ import annotations

import os
import re
from urllib.parse import unquote, urlsplit

from ..actions.front_text import Found, FrontText, file_text, name_of
from ..aloud_text import Node
from . import native
from .reach import Element

READABLE = (".pdf", ".docx", ".pptx", ".md", ".txt")
# macOS's word for a part of a page. A landmark or an article is in the second list, by its subrole.
_ROLES = {"AXStaticText": "text", "AXLink": "link", "AXHeading": "heading", "AXList": "list", "AXButton": "button", "AXImage": "image", "AXTable": "table",
          "AXTextField": "edit", "AXTextArea": "edit", "AXComboBox": "combobox", "AXCheckBox": "checkbox", "AXRadioButton": "radio", "AXPopUpButton": "button",
          "AXMenuButton": "button", "AXMenu": "menu", "AXMenuBar": "menubar", "AXMenuItem": "menuitem", "AXToolbar": "toolbar", "AXTabGroup": "tablist",
          "AXOutline": "tree", "AXSlider": "slider", "AXProgressIndicator": "progressbar", "AXScrollBar": "scrollbar", "AXListMarker": "scrollbar"}
_PARTS = {"AXLandmarkNavigation": "navigation", "AXLandmarkMain": "main", "AXLandmarkBanner": "banner", "AXLandmarkContentInfo": "contentinfo",
          "AXLandmarkComplementary": "complementary", "AXLandmarkSearch": "search", "AXLandmarkForm": "form", "AXDocumentArticle": "article",
          "AXDocumentNote": "note", "AXApplicationDialog": "dialog", "AXApplicationAlertDialog": "alertdialog", "AXApplicationAlert": "alert",
          "AXApplicationStatus": "status", "AXDocumentMath": "math", "AXCodeStyleGroup": "code", "AXTimeGroup": "time", "AXStrongStyleGroup": "strong",
          "AXEmphasisStyleGroup": "emphasis", "AXSuperscriptStyleGroup": "superscript", "AXSubscriptStyleGroup": "subscript", "AXSwitch": "switch"}


def node(e: Element, left: list) -> Node:
    role = _PARTS.get(e.subrole) or _ROLES.get(e.role) or {"blockquote": "blockquote", "figure": "figure"}.get(e.kind, "group")
    n = Node(role, e.name)
    left[0] -= 1
    if role != "text":  # its insides are the same words again, line by line
        for ref in e.refs:
            if left[0] <= 0:
                break
            n.inside.append(node(Element(ref), left))
    if role == "group" and n.inside and any(c.role == "text" for c in n.inside):
        n.role = "paragraph"
    return n


def file_of(url: str) -> str:
    """The path in "file:///Users/me/An%20essay.pdf", or ""."""
    u = urlsplit(url or "")
    return unquote(u.path) if u.scheme == "file" else ""


class MacFrontText(FrontText):
    def look(self, page_only: bool = False) -> Found | None:
        native.ax()  # says what to allow, if it isn't
        return super().look(page_only)

    def _window(self, number: int) -> tuple[Element | None, int]:
        pid = next((w["pid"] for w in native.on_screen() if w["id"] == number), 0)
        ref = native.ax_windows(pid).get(number) if pid else None
        return (Element(ref) if ref is not None else None), pid

    def _file(self, w) -> Found | None:
        """The file an app says this window shows."""
        window, _ = self._window(w.id)
        path = file_of(str(window.get("AXDocument") or "")) if window else ""
        return file_text(path) if os.path.splitext(path)[1].lower() in READABLE else None

    def _word(self) -> Found | None:
        from .office import word_text

        got = word_text()
        return Found(name_of(os.path.splitext(got[0])[0]), "document", got[1], [("", got[2].replace("\r", "\n"))]) if got else None

    def _slides(self) -> Found | None:
        return None  # its file is read instead

    def _seen(self, window: int, title: str) -> Found | None:
        w = next((w for w in self.desktop.windows() if w.id == window), None)
        return (self._file(w) if w else None) or super()._seen(window, title)

    def _browser(self, w, page_only: bool = False) -> Found | None:
        address = self.desktop.addresses([w]).get(w.id, "")
        window, _ = self._window(w.id)
        shown = str(window.get("AXDocument") or "") if window else ""
        path = file_of(shown)
        if page_only and (path or urlsplit(address or shown).scheme not in ("http", "https")):
            return None
        title = re.sub(r" [-–] (?:Google Chrome|Brave|Microsoft Edge|Mozilla Firefox)(?: [-–] .+)?$", "", w.title).strip() or w.title
        if not page_only and not path and not address and re.search(r"\.pdf$", title, re.I):
            path = self.find(title) or ""
        if os.path.splitext(path)[1].lower() in READABLE:
            return file_text(path)
        found = super()._seen(w.id, title)
        if found and (address or shown):
            u = urlsplit(address or shown)
            found.key = f"{u.netloc}{u.path}?{u.query}".lower()
            found.url = u._replace(query="", fragment="").geturl()
        return found

    def _parts(self, window: int) -> list:
        top, pid = self._window(window)
        if top is None:
            return []
        native.describe_yourself(pid)
        best: list = []
        pages = [e for e in top.inside(400) if e.role == "AXWebArea"][:6] or [e for e in top.inside(400) if e.role == "AXTextArea"][:3]
        for e in pages:
            left = [6000]
            parts = [("", e.text)] if e.role == "AXTextArea" and e.text.strip() else self.shape(node(e, left))
            if sum(len(p[1]) for p in parts) > sum(len(p[1]) for p in best):
                best, self.cut = parts, left[0] <= 0
        return best
