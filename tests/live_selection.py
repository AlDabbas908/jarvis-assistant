"""Try actions/clipboard.py on real Windows windows: python tests/live_selection.py [--keys]

Without --keys it runs in a window station of its own, with its own clipboard, so it can't disturb
whoever is using the PC. The copy and paste keys are played by messages to a text box there.
--keys opens a small window for a few seconds and presses the real keys. It waits until nobody has
touched the mouse or keyboard for a minute and nothing is full screen, and gives up after ten.
"""
import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
KEYS = "--keys" in sys.argv
u = ctypes.WinDLL("user32", use_last_error=True)

if not KEYS:  # before anything makes a window
    u.CreateWindowStationW.restype = u.CreateDesktopW.restype = wintypes.HANDLE
    u.CreateWindowStationW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    u.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    u.SetProcessWindowStation.argtypes = u.SetThreadDesktop.argtypes = [wintypes.HANDLE]
    station = u.CreateWindowStationW(None, 0, 0x37F, None)
    assert station and u.SetProcessWindowStation(station), ctypes.get_last_error()
    desktop = u.CreateDesktopW("test", None, None, 0, 0x1FF, None)
    assert desktop and u.SetThreadDesktop(desktop), ctypes.get_last_error()

from jarvis.actions.clipboard import CF_DIB, CF_HDROP, CF_UNICODETEXT, Desk  # noqa: E402
from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.selection import Selection  # noqa: E402

u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u.SendMessageW.restype = ctypes.c_ssize_t
u.CreateWindowExW.restype = wintypes.HWND
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
failed = 0


def check(what, ok, got=""):
    global failed
    failed += not ok
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else f": {got!r}"), flush=True)


ctypes.WinDLL("msftedit")


def edit(text, flags=0, kind="RICHEDIT50W"):
    """A multi-line text box with everything in it highlighted."""
    style = (0x10CF0000 if KEYS else 0x10000000) | 0x4 | 0x100 | flags
    w = u.CreateWindowExW(8 if KEYS else 0, kind, None, style, 200, 200, 500, 200, None, None, None, None)
    ctypes.windll.user32.SetWindowTextW(wintypes.HWND(w), text.replace("\n", "\r\n"))
    u.SendMessageW(w, 0x00B1, 0, -1)  # EM_SETSEL
    return w


def content(w):
    buf = ctypes.create_unicode_buffer(5000)
    ctypes.windll.user32.SendMessageW(wintypes.HWND(w), 0x000D, 5000, buf)
    return buf.value.replace("\r\n", "\n").rstrip("\n")


class ByMessage:
    box = None

    def press(self, combo):
        u.SendMessageW(self.box, {"ctrl+insert": 0x0301, "ctrl+v": 0x0302, "ctrl+z": 0x0304}[combo], 0, 0)


def isolated():
    pc = ByMessage()
    desk = Desk(pc)
    desk.front = lambda: (pc.box, "Test", "test.exe")
    name = ctypes.create_unicode_buffer(200)
    u.GetProcessWindowStation.restype = wintypes.HANDLE
    u.GetUserObjectInformationW(wintypes.HANDLE(u.GetProcessWindowStation()), 2, name, 400, None)
    check("the clipboard is our own", name.value and name.value != "WinSta0", name.value)
    desk._write({}, passing=False)
    png, html = u.RegisterClipboardFormatW("PNG"), u.RegisterClipboardFormatW("HTML Format")
    dib = (40).to_bytes(4, "little") + (2).to_bytes(4, "little") + (2).to_bytes(4, "little") + bytes([1, 0, 32, 0]) + bytes(24) + bytes(range(16))
    files = (20).to_bytes(4, "little") + bytes(12) + (1).to_bytes(4, "little") + "C:\\a.txt\0\0".encode("utf-16-le")
    before = {CF_UNICODETEXT: "héllo\r\nمرحبا 🎉\0".encode("utf-16-le"), html: b"<b>hello</b>\0", png: b"\x89PNG123", 8: dib, 15: files}
    desk._write(before, passing=False)

    def kept(when):
        now = desk._save()
        check(f"the clipboard is as it was {when}", all(now.get(f, b"")[:len(d)] == d for f, d in before.items()),
              {f: now.get(f) for f in before})

    kept("to begin with")
    check("text with accents, Arabic and emoji", desk.copied() == "héllo\nمرحبا 🎉", desk.copied())
    pc.box = edit("one", kind="EDIT")
    pc.press("ctrl+v")
    pc.press("ctrl+z")
    print(f"note  a plain EDIT box, pasted into and undone with no Jarvis code, holds {content(pc.box)!r} (was 'one')")
    pc.box = edit("He go to school.\nمرحبا 🎉")
    s = Selection(desk)
    check("highlighted text is read", desk.selected() == "He go to school.\nمرحبا 🎉", desk.selected())
    kept("after reading")
    said = s.handle("fix this")
    said, _ = s.put(s.job, "He goes to school.\nمرحبا 🎉")
    check("changed in place", content(pc.box) == "He goes to school.\nمرحبا 🎉" and said.startswith("Done"), (content(pc.box), said))
    kept("after changing")
    s.handle("undo that")
    check("undone", content(pc.box) == "He go to school.\nمرحبا 🎉", content(pc.box))
    u.SendMessageW(pc.box, 0x00B1, 0, 0)
    started = time.time()
    check("nothing highlighted", desk.selected() == "" and time.time() - started < 1, time.time() - started)
    kept("after finding nothing")
    pc.box = edit("He go.", flags=0x800)  # ES_READONLY
    s.handle("fix this")
    said, _ = s.put(s.job, "He goes.")
    check("a page that can't be edited", content(pc.box) == "He go." and "on your clipboard" in said and desk.copied() == "He goes.",
          (content(pc.box), said))
    desk.put_rich("Café. The Zürich Post", "Café. <i>The Zürich Post</i>")  # "cite this page"
    now, page = desk._save(), "<!--StartFragment-->Café. <i>The Zürich Post</i><!--EndFragment-->".encode()
    check("words with italics, for Word, and without, for the rest", desk.copied() == "Café. The Zürich Post" and page in now.get(html, b""), now.get(html))
    noticed(pc, desk, dib)


def noticed(pc, desk, dib):
    """What is copied, noticed and pasted again (copied.py)."""
    from jarvis.copied import Copied

    c = Copied(desk)
    look = lambda: (c.look(), c.look())

    def copy(data):
        desk._write(data, passing=False)
        look()
    look()
    words = lambda text: {CF_UNICODETEXT: (text + "\0").encode("utf-16-le")}
    mark = u.RegisterClipboardFormatW
    copy(words("https://example.org/one"))
    copy({**words("from a password manager"), mark("ExcludeClipboardContentFromMonitorProcessing"): b"\0"})
    copy({**words("from a private window"), mark("CanIncludeInClipboardHistory"): bytes(4)})
    copy({**words("Line one\r\nمرحبا 🎉"), mark("CanIncludeInClipboardHistory"): b"\1\0\0\0"})
    copy({CF_HDROP: desk._as_files([__file__, "C:\\é.txt"])})
    copy({CF_DIB: dib})
    check("copied things are noticed, and secrets are not", [(i.kind, i.text) for i in c.items] ==
          [("link", "https://example.org/one"), ("text", "Line one\nمرحبا 🎉"), ("files", f"{__file__}\nC:\\é.txt"), ("picture", "")], [(i.kind, i.text) for i in c.items])
    pc.box = edit("take this out")
    desk.selected()
    look()
    check("highlighted text isn't taken for copied", len(c.items) == 4, len(c.items))
    said = c.handle("paste the link I copied")
    check("the link is pasted", content(pc.box) == "https://example.org/one", (content(pc.box), said))
    look()
    check("and the clipboard is as it was", len(c.items) == 4 and desk._save().get(CF_DIB, b"")[:len(dib)] == dib, len(c.items))
    c.handle("copy the picture I copied")
    check("a picture is put back", desk.peek() == ("picture", dib) or desk.peek()[1][:len(dib)] == dib)
    c.handle("copy the files I copied")
    check("files are put back", desk.peek() == ("files", [__file__, "C:\\é.txt"]), desk.peek())


class LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("at", wintypes.DWORD)]


def idle():
    last = LastInput(8, 0)
    u.GetLastInputInfo(ctypes.byref(last))
    return ((ctypes.windll.kernel32.GetTickCount() - last.at) & 0xFFFFFFFF) / 1000


def full_screen():
    """A game or a film in front: a controller doesn't count as input, so idle() can't tell."""
    box = wintypes.RECT()
    u.GetWindowRect(wintypes.HWND(ctypes.windll.user32.GetForegroundWindow()), ctypes.byref(box))
    return box.right - box.left >= u.GetSystemMetrics(0) and box.bottom - box.top >= u.GetSystemMetrics(1)


def pump(seconds):
    msg, until = wintypes.MSG(), time.time() + seconds
    while time.time() < until:
        while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))
        time.sleep(0.01)


def with_keys():
    import threading

    give_up = time.time() + 600
    while idle() < 60 or full_screen():
        if time.time() > give_up:
            sys.exit("The PC is in use, so the keys weren't tried.")
        time.sleep(5)
    desk, was = Desk(WindowsPC()), ctypes.windll.user32.GetForegroundWindow()
    box = edit("He go to school.")
    u.SetForegroundWindow(wintypes.HWND(box))
    u.SetFocus(wintypes.HWND(box))
    pump(0.5)
    out = {}

    def work():
        s = Selection(desk)
        if desk.front()[0] != box:
            out["said"] = "our window isn't in front"
            return
        before = desk._save()
        s.handle("fix this")
        out["read"] = s.job and s.job.text
        if s.job:
            out["said"], _ = s.put(s.job, "He goes to school.")
            out["changed"] = content(box)
            s.handle("undo that")
            time.sleep(0.3)
            out["undone"] = content(box)
        out["kept"] = all(desk._save().get(f) == d for f, d in before.items())
    t = threading.Thread(target=work)
    t.start()
    while t.is_alive():
        pump(0.05)
    ctypes.windll.user32.DestroyWindow(wintypes.HWND(box))
    u.SetForegroundWindow(wintypes.HWND(was))
    check("read with Ctrl+Insert", out.get("read") == "He go to school.", out)
    check("changed with Ctrl+V", out.get("changed") == "He goes to school.", out)
    check("undone with Ctrl+Z", out.get("undone") == "He go to school.", out)
    check("the clipboard is as it was", out.get("kept"), out)


with_keys() if KEYS else isolated()
sys.exit(1 if failed else 0)
