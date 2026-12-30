"""Windows tab-strip controls. Read background addresses only during an agreed visit, and restore the selected tab."""
from __future__ import annotations

import re
import time
from dataclasses import replace
from urllib.parse import unquote_plus

from ..tab_plan import Tab, address, settled
from .boxes import MOST, SEARCH
from .windows import BROWSERS, is_display, page_title, private, web_address

_BRANDS = {"chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "brave.exe": "Brave",
           "vivaldi.exe": "Vivaldi", "opera.exe": "Opera"}

_MEMORY = re.compile(r" - Memory usage - [\d.,]+ [KMG]B\b")  # Chrome adds it to a tab's name, and it changes all the time


class Strip:
    """One live Chromium tab strip. Never walk the web document or act on a dialog."""
    def __init__(self, desktop, window):
        import ctypes
        import win32gui

        popup = ctypes.WinDLL("user32").GetLastActivePopup
        popup.argtypes, popup.restype = [ctypes.c_void_p], ctypes.c_void_p
        self.window = window
        self.u, self.m, self.root = desktop._browser_window(window.id)
        self.allowed = lambda: (win32gui.IsWindowEnabled(window.id) and popup(window.id) == window.id
                                and self.normal())
        self.items, self.bar = {}, None
        if not self.root or not self.allowed():
            return
        walker = self.u.ControlViewWalker

        def walk(parent, depth):
            e = walker.GetFirstChildElement(parent)
            while e:
                kind, cls = e.CurrentControlType, e.CurrentClassName or ""
                if kind == self.m.UIA_TabItemControlTypeId:
                    key = self.identity(e)
                    if key in self.items:
                        raise ValueError("The browser gave two tabs the same ID.")
                    self.items[key] = e
                elif kind == self.m.UIA_EditControlTypeId and "Omnibox" in cls:
                    self.bar = e
                elif depth and kind not in (self.m.UIA_DocumentControlTypeId, self.m.UIA_ButtonControlTypeId) and "Contents" not in cls and "Chrome_" not in cls:
                    walk(e, depth - 1)
                e = walker.GetNextSiblingElement(e)
        walk(self.root, 10)

    def normal(self):
        name = (self.root.CurrentName or "").replace("\u200b", "")
        brand = _BRANDS.get(self.window.exe)
        return (brand and not private(name) and re.search(r" [-–—] " + re.escape(brand) + r"(?: (?:Beta|Dev|Canary))?(?: - [^()]+)?$", name)
                and not re.search(r"\b(?:incognito|inprivate|guest|private browsing)\b", name, re.I) and not is_display(page_title(name)) and not page_title(name).startswith("Jarvis at work"))

    @staticmethod
    def identity(e):
        runtime = e.GetRuntimeId()
        if not runtime:
            raise ValueError("The browser didn't identify that tab.")
        return ".".join(map(str, (e.CurrentProcessId, *runtime)))

    def selection(self, key):
        return self.items[key].GetCurrentPattern(self.m.UIA_SelectionItemPatternId).QueryInterface(self.m.IUIAutomationSelectionItemPattern)

    def selected(self):
        active = [key for key in self.items if self.selection(key).CurrentIsSelected]
        return active[0] if len(active) == 1 else None

    def select(self, key):
        if not self.allowed():
            return False
        self.selection(key).Select()
        return self.selected() == key

    def button(self, key):
        # A labelled, individual close button is positive evidence the tab isn't pinned.
        m = self.m
        button = self.items[key].FindFirst(m.TreeScope_Children, self.u.CreateAndCondition(
            self.u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, m.UIA_ButtonControlTypeId),
            self.u.CreatePropertyCondition(m.UIA_NamePropertyId, "Close")))
        return button if button and button.CurrentIsEnabled and not button.CurrentIsOffscreen else None

    def tab(self, key):
        e = self.items[key]
        name = _MEMORY.sub("", e.CurrentName or "")
        selected = bool(self.selection(key).CurrentIsSelected)
        url, audible = "", True if re.search(r"\b(?:audio playing|playing audio|playing sound)\b", name, re.I) else None
        pin = True if re.search(r"\bpinned tab\b", name, re.I) else False if self.button(key) else None
        if selected and self.allowed() and self.bar and not self.bar.CurrentHasKeyboardFocus:
            value = self.bar.GetCurrentPattern(self.m.UIA_ValuePatternId).QueryInterface(self.m.IUIAutomationValuePattern)
            url = address(web_address(value.CurrentValue or ""))  # the bar leaves out "https://"
            # Chromium adds its playing/pinned/sharing descriptions to the accessible tab name.
            # Only accept the plain page title with a recognised English close button.
            if audible is not True and pin is False and not e.CurrentItemStatus and name == re.split(r" [-–—] " + re.escape(_BRANDS[self.window.exe]) + r"\b", self.root.CurrentName)[0]:
                audible = False
        return Tab(self.window.exe, self.window.id, list(self.items).index(key) + 1, key, page_title(name), url, selected,
                   pin, audible)

    def typed(self, url, wait=1.5):
        """Whether something is typed into a box of the page in front, None if that can't be told. What a site puts in its address, as a
        search does, isn't lost with the page."""
        m, u = self.m, self.u
        of = lambda kind: u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, kind)
        until = time.monotonic() + wait
        while True:  # a browser only describes its page once it is asked to
            page = u.ElementFromHandle(self.window.id).FindFirst(m.TreeScope_Descendants, of(m.UIA_DocumentControlTypeId))
            if page and page.FindFirst(m.TreeScope_Children, u.CreateTrueCondition()):
                break
            if time.monotonic() > until:
                return None
            time.sleep(.1)
        found, address_ = page.FindAll(m.TreeScope_Descendants, of(m.UIA_EditControlTypeId)), {unquote_plus(v).strip().casefold() for v in re.split(r"[?&#]", url)[1:] for v in v.split("=", 1)}
        if found.Length > MOST:
            return None
        for i in range(found.Length):
            e = found.GetElement(i)
            if e.CurrentIsPassword or SEARCH.search(e.CurrentName or ""):
                continue
            pattern = e.GetCurrentPattern(m.UIA_ValuePatternId)
            if not pattern:
                return None
            value = pattern.QueryInterface(m.IUIAutomationValuePattern)
            if not value.CurrentIsReadOnly and (text := (value.CurrentValue or "").strip().casefold()) and text not in address_:
                return True
        return False

    def invoke_close(self, key):
        button = self.button(key)
        active = self.selected()
        if not button or not active or active == key or not self.allowed():
            return False
        button.GetCurrentPattern(self.m.UIA_InvokePatternId).QueryInterface(self.m.IUIAutomationInvokePattern).Invoke()
        return True


class WindowsTabs:
    may_select = True

    def __init__(self, desktop, strip=Strip):
        self.desktop, self.strip = desktop, strip

    def scan(self):
        out, notes = [], []
        for w in self.desktop.windows():  # Desktop excludes his display and own Chrome by process.
            if w.exe not in BROWSERS or is_display(w.title):
                continue
            if w.exe not in _BRANDS:
                notes.append("I left out a browser whose private windows I can't recognise.")
                continue
            try:
                strip = self.strip(self.desktop, w)
                if strip.items and strip.allowed() and strip.selected():
                    out.extend([t for k in strip.items if not is_display((t := strip.tab(k)).title)])
            except Exception:
                notes.append("I couldn't read all the browser windows.")
        return out, list(dict.fromkeys(notes))

    def whole(self, w, most=30):
        """The address of every tab of a window that is about to be closed, the one in front first, so that all of them can be opened again.
        [] if any of them can't be, or has something going on in it: then the window is to stay. Each is brought to the front for a moment."""
        if w.exe not in _BRANDS or is_display(w.title):
            return []
        strip = self.strip(self.desktop, w)
        first = strip.selected() if strip.items and strip.allowed() else None
        if not first or len(strip.items) > most:
            return []
        at, urls = first, []
        try:
            for key in [first, *(k for k in strip.items if k != first)]:
                if strip.selected() != at:
                    at = None  # the user is choosing tabs himself
                    return []
                if key != at and not strip.select(key):
                    return []
                at = key
                tab = strip.tab(key)
                for _ in range(8):  # the address bar follows a moment after the tab
                    time.sleep(.06)
                    before, tab = tab, strip.tab(key)
                    if tab == before and tab.front and (tab.url or tab.title == "New Tab"):
                        break
                else:
                    return []
                if tab.title == "New Tab" and not tab.url:
                    continue
                if not settled(tab) or strip.typed(tab.url) is not False:
                    return []
                urls.append(tab.url)
            return urls
        finally:
            if at and at != first and strip.allowed() and strip.selected() == at:
                strip.select(first)

    def _strip(self, tab):
        w = next((w for w in self.desktop.windows() if w.id == tab.window and w.exe == tab.browser and not is_display(w.title)), None)
        if w:
            strip = self.strip(self.desktop, w)
            if strip.items and strip.allowed() and tab.identity in strip.items:
                return strip

    def read(self, tab):
        strip = self._strip(tab)
        if not strip:
            return None
        key = tab.identity
        before = strip.tab(key)
        if (before.slot, before.title) != (tab.slot, tab.title):
            return None
        if before.front:
            return before
        first = strip.selected()
        if not first or not strip.bar or strip.bar.CurrentHasKeyboardFocus:
            return before
        current = None
        try:
            if not strip.select(key):
                return None
            # Selection and the address bar are separate UI Automation events. Discard a changing read.
            first_read = strip.tab(key)
            time.sleep(.06)
            second_read = strip.tab(key)
            if second_read == first_read and second_read.front and second_read.title == before.title and strip.allowed():
                current = replace(second_read, front=False)
        finally:
            # If the user selected a third tab, their choice takes precedence.
            if strip.allowed() and strip.selected() == key:
                if not strip.select(first):
                    raise RuntimeError("The selected tab could not be restored.")
            else:
                current = None
        return current

    def focus(self, tab, url):
        """Select one of the newly opened tabs only if its address matches. Never type into a page."""
        live = self.read(tab)
        if not live or live.url != url:
            return False
        strip = self._strip(live)
        if not strip or not strip.select(live.identity):
            return False
        self.desktop.restore_focus(live.window)
        return True

    def close(self, tab):
        # read() visits the tab, checks its exact address and returns to the original.
        if not tab.closable or self.read(tab) != tab:
            return False
        strip = self._strip(tab)
        if not strip:
            return False
        current = strip.tab(tab.identity)
        if current.front or current.slot != tab.slot or current.title != tab.title or current.pinned is not False or current.audible:
            return False
        if not strip.invoke_close(tab.identity):
            return False
        # A beforeunload question leaves the tab in place. Never answer it or count it as closed.
        for _ in range(4):
            time.sleep(.04)
            fresh = self.strip(self.desktop, strip.window)
            if not fresh.items or not fresh.allowed():
                return False
            if tab.identity not in fresh.items:
                return True
        return False
