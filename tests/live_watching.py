""" "Watch me" on a real Windows PC: a page and a window with password boxes are used with real clicks and keys, and he watches.

Moves the mouse and types for about half a minute, in a Chrome (or Edge) of its own and a window of its own. No model is asked
and nothing leaves the PC. Not run by pytest.

    python tests/live_watching.py
"""
from __future__ import annotations

import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
import win32api
import win32con

from jarvis.actions.pc import WindowsPC
from jarvis.actions.watching import WindowsLook, called_at
from jarvis.shown_watch import Watching, as_lines

PAGE = b"""<title>CAS log</title><body style="font:20px sans-serif;padding:30px">
<p><label>Activity <input id=a></label><p><label>Password <input type=password></label><p><label>Door code <input id=c aria-label="PIN"></label>
<p><label><input type=checkbox> Signed by my supervisor</label>
<p><div contenteditable role=textbox aria-label=Reflection style="border:1px solid;height:60px"></div>
<p><button aria-label="" style="width:90px;height:40px"></button> <button onclick="document.title='CAS log - sent'">Submit</button>"""
FORM = """using System.Windows.Forms;
class P { static void Main() {
  var f = new Form { Text = "Old program", Width = 400, Height = 220, TopMost = true };
  f.Controls.Add(new Label { Text = "Name", Top = 10 });
  f.Controls.Add(new TextBox { Top = 35, Left = 5, Width = 200 });
  f.Controls.Add(new TextBox { Top = 75, Left = 5, Width = 200, UseSystemPasswordChar = true, AccessibleName = "Nothing special" });
  f.Controls.Add(new Button { Text = "Save", Top = 120 });
  Application.Run(f); } }"""


def old_program(folder: str) -> str:
    """Built here, as he keeps out of PowerShell's own windows."""
    (Path(folder) / "old.cs").write_text(FORM)
    subprocess.run([os.path.expandvars(r"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"), "/nologo", "/target:winexe", "/r:System.Windows.Forms.dll", f"/out:{folder}\\old.exe", f"{folder}\\old.cs"], check=True)
    return f"{folder}\\old.exe"


class Serve(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a): pass


def click(at, times=1):
    win32api.SetCursorPos(at)
    time.sleep(0.15)
    for _ in range(times):
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)
        time.sleep(0.05)
    time.sleep(0.8)


def press(*vks):
    for vk in vks:
        win32api.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.04)


def type_(text):
    for c in text:
        k = win32api.VkKeyScan(c)
        press(*([0x10] if k >> 8 & 1 else []), k & 0xFF)
    time.sleep(0.5)


class Finder:
    """Where things are, asked of Windows the slow way."""

    def __init__(self, look):
        self.look = look
        look.ready()

    def __call__(self, window, name="", kind=None, nth=0, wait=25):
        import win32gui

        uia, end = self.look._uia, time.time() + wait
        while time.time() < end:
            ids = []
            win32gui.EnumWindows(lambda h, _: ids.append(h) if win32gui.IsWindowVisible(h) and window in win32gui.GetWindowText(h) else None, None)
            for h in ids:
                every = uia.ElementFromHandle(h).FindAll(4, uia.CreateTrueCondition())
                fits = [e for e in (every.GetElement(i) for i in range(every.Length)) if (kind is None or e.CurrentControlType == kind) and (not name or e.CurrentName == name)]
                if len(fits) > nth:
                    r = fits[nth].CurrentBoundingRectangle
                    return (r.left + r.right) // 2, (r.top + r.bottom) // 2
            time.sleep(0.5)
        raise SystemExit(f"{name or kind} isn't in {window}")


def main():
    pc = WindowsPC(Path(tempfile.mkdtemp()) / "apps.json")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Serve)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = next(p for p in (Path(os.environ[v]) / sub for v in ("ProgramFiles", "ProgramFiles(x86)") for sub in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"))
                   if p.exists())
    folder = tempfile.mkdtemp()
    chrome = [str(browser), f"--user-data-dir={folder}", "--no-first-run", "--no-default-browser-check", "--window-size=900,700", "--window-position=0,0",
              f"--host-resolver-rules=MAP toddle.test 127.0.0.1:{server.server_port}"]
    ours = [subprocess.Popen([*chrome, "--new-window", "http://toddle.test/cas?token=abc123"])]
    old = old_program(tempfile.mkdtemp())
    watching = Watching(WindowsLook(pc))
    try:
        find = Finder(WindowsLook(pc))
        find("CAS log", "Submit")
        watching.start()
        time.sleep(1)
        click(find("CAS log", "Activity", 50004)); type_("Padel with Omar"); press(0x08); type_("r!")
        click(find("CAS log", "Password", 50004)); type_("hunter2secret"); press(0x0D)
        click(find("CAS log", "PIN", 50004)); type_("90817")
        click(find("CAS log", "Signed by my supervisor", 50002))
        click(find("CAS log", "Reflection", 50004)); type_("It went well")
        press(0x11, ord("A"))
        box = find("CAS log", "Submit")
        click((box[0] - 80, box[1]))
        time.sleep(0.7)
        named = called_at(*box)
        click(box)
        ours.append(subprocess.Popen([old]))
        click(find("Old program", kind=50004)); type_("Mo")
        click(find("Old program", kind=50004, nth=1)); type_("topsecret99")
        click(find("Old program", "Save"))
        got = watching.stop()
        ours.append(subprocess.Popen([*chrome, "--incognito", "http://toddle.test/cas"]))
        time.sleep(5)
        private = Watching(WindowsLook(pc))
        private.start()
        time.sleep(1)
        click((300, 400)); type_("privately")
        hidden = private.stop()
    finally:
        for p in ours:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    lines = as_lines(got.steps)
    print("\n".join(lines), "\npictures:", [len(s.picture) for s in got.steps if s.picture], "\nkept out:", got.kept_out, "\ntrouble:", got.trouble, "\ncalled:", named,
          "\nprivate:", as_lines(hidden.steps), hidden.kept_out, hidden.trouble)
    said = "\n".join(lines)
    wrong = [f"kept {s!r}" for s in ("hunter2", "90817", "topsecret", "abc123", "privately") if s in said + str(hidden.steps)]
    wrong += [f"missed {s!r}" for s in ('at toddle.test/cas: clicked the box "Activity"', 'typed "Padel with Omar!" into the box "Activity"', 'the tick box "Signed by my supervisor"', 'typed "It went well" into the',
                                        "ressed ctrl+a", "the button with no name", 'licked the button "Submit"', 'typed "Mo" into', 'licked the button "Save"') if s.lower() not in said.lower()]
    wrong += [f"{said.count('wasn’t kept') or said.count(chr(39) + 't kept')} private boxes noticed, not 3"] if said.count("wasn't kept") != 3 else []
    wrong += ["no picture of the button with no name"] if not any(s.picture for s in got.steps) else []
    wrong += [f"the last look gave {named}"] if named != ("Submit", "button") else []
    wrong += [f"trouble: {got.trouble}"] if got.trouble else []
    wrong += ["the private window was looked at"] if hidden.steps else []
    print("\nWRONG: " + "; ".join(wrong) if wrong else "\nAll as it should be.")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
