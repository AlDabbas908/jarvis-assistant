"""The circle that shows where to click, and drawing round something, on the real screen: a small window of its own is opened and
clicked, with the model's answers made up. It takes the mouse for about half a minute. Windows, and on a Mac the drawing only.

    python tests/live_show_how.py [DIR]     DIR: where pictures of it go
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]

from jarvis.circling import pictures
from jarvis.hud import ink
from jarvis.hud.overlay import Overlay
from jarvis.screen_help import _eyes
from jarvis.show_how import ShowHow, alike

SEEN = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
SEEN.mkdir(parents=True, exist_ok=True)
APP = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$f = New-Object System.Windows.Forms.Form -Property @{Text='Practice'; Width=640; Height=420; StartPosition='Manual'; Left=120; Top=120; TopMost=$false}
$m = New-Object System.Windows.Forms.MenuStrip
$file = $m.Items.Add('File')
$e = $file.DropDownItems.Add('Export'); $e.add_Click({ [Console]::Out.WriteLine('Export'); [Console]::Out.Flush() })
$null = $file.DropDownItems.Add('Close')
$b = New-Object System.Windows.Forms.Button -Property @{Text='Share'; Left=300; Top=200; Width=110; Height=34}
$b.add_Click({ [Console]::Out.WriteLine('Share'); [Console]::Out.Flush() })
$t = New-Object System.Windows.Forms.TextBox -Property @{Left=60; Top=200; Width=180; AccessibleName='Name'}
$f.Controls.AddRange(@($b, $t, $m)); $f.MainMenuStrip = $m
$f.add_Shown({ $f.Activate(); [Console]::Out.WriteLine('up'); [Console]::Out.Flush() })
[System.Windows.Forms.Application]::Run($f)
"""
failed = []


def check(what: str, ok, more=""):
    print(f"{'ok  ' if ok else 'FAIL'} {what} {more}", flush=True)
    if not ok:
        failed.append(what)


def until(what, seconds=8):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.05)
    return what()


def drawing(eyes, mouse):
    """The user draws round something: here a hand does it for them."""
    looks = eyes.photos()
    rect = looks[0].rect
    print("monitors:", [x.rect for x in looks], "pictures:", [x.picture.size for x in looks])
    corners = [(rect[0] + x, rect[1] + y) for x, y in ((300, 300), (500, 300), (500, 420), (300, 420), (300, 310))]
    got: list = []
    t = threading.Thread(target=lambda: got.append(ink.draw(looks)))
    began = time.time()
    t.start()
    time.sleep(5)
    picture = eyes.photos()[0].picture
    picture.save(SEEN / "drawing.png")
    mouse(corners)
    t.join(20)
    check("what was drawn comes back", got and got[0] and got[0][0] == 0 and len(got[0][1]) >= 4, f"{time.time() - began:.1f}s")
    if got and got[0]:
        xs, ys = [p[0] * (rect[2] - rect[0]) for p in got[0][1]], [p[1] * (rect[3] - rect[1]) for p in got[0][1]]
        box = [round(v) for v in (min(xs), min(ys), max(xs), max(ys))]
        check("and is where it was drawn", max(abs(a - b) for a, b in zip(box, (300, 300, 500, 420))) < 6, box)
        for name, p in zip(("whole", "close"), pictures(looks[0].picture, got[0][1])):
            p.save(SEEN / f"circled-{name}.png")
    time.sleep(0.5)
    check("the screen is as it was", alike(eyes.photos()[0].picture, looks[0].picture, 4))


def windows():
    import ctypes
    import ctypes.wintypes

    eyes, u = _eyes(), ctypes.windll.user32
    path = SEEN / "app.ps1"
    path.write_text(APP, encoding="ascii")
    app = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-File", str(path)], stdout=subprocess.PIPE, text=True)
    said: list[str] = []
    threading.Thread(target=lambda: [said.append(x.strip()) for x in app.stdout], daemon=True).start()
    try:
        check("the practice window opened", until(lambda: "up" in said, 40))
        time.sleep(1)
        if eyes.front_window() != "Practice":
            u.SetForegroundWindow(ctypes.c_void_p(eyes._user32().FindWindowW(None, "Practice")))
            time.sleep(0.5)
        print("in front:", eyes.front_window(), eyes.front_program())
        look = eyes.photo()
        spots = {}
        rect = ctypes.wintypes.RECT()
        u.GetWindowRect(ctypes.c_void_p(eyes._user32().FindWindowW(None, "Practice")), ctypes.byref(rect))
        for y in range(rect.top + 10, rect.bottom, 14):
            for x in range(rect.left + 10, rect.right, 24):
                if len(spots) < 3:
                    found = eyes.thing_at(x, y)
                    if found and found[0] in ("File", "Share", "Name"):
                        spots[found[0]] = found[1]
        check("Windows names the buttons", set(spots) == {"File", "Share", "Name"}, spots)

        front, watching, others = u.GetForegroundWindow(), [True], set()

        def watch():
            while watching[0]:
                now = u.GetForegroundWindow()
                if now != front:
                    others.add(eyes.front_window() or now)
                time.sleep(0.001)
        threading.Thread(target=watch, daemon=True).start()
        overlay = Overlay()
        overlay.point(spots["Share"], "Click Share, in the middle.")
        time.sleep(4)
        check("the circle never takes the focus", not others, others)
        overlay.say("Trying the strip", 0.5, 0.5)
        time.sleep(1.5)
        check("nor does the strip", not others, others)
        overlay.hide()
        time.sleep(0.3)
        watching[0] = False
        seen = eyes.photo()
        check("the circle isn't in Jarvis's pictures", alike(seen.picture, look.picture, 0.3) and overlay.can_point and overlay._proc.poll() is None)
        bare = Overlay([sys.executable, "-m", "jarvis.hud.overlay", "--seen"])
        for name, box, words in (("circle", spots["Share"], "Click Share, in the middle."), ("wide", spots["Name"], "Type your name here, then press Enter. After that I'll show you the next one."),
                                 ("corner", (look.rect[2] - 60, look.rect[3] - 50, look.rect[2] - 10, look.rect[3] - 10), "Right down here.")):
            bare.point(box, words)
            time.sleep(3 if name == "circle" else 0.6)
            eyes.photo().picture.save(SEEN / f"{name}.png")
        bare.say("Opening the \u0645\u0644\u0641 & its menu", 0.3, 0.6)
        time.sleep(0.4)
        eyes.photo().picture.save(SEEN / "strip.png")
        bare._proc.terminate()

        def plan(status, target, name, does="click", say=""):
            b = spots.get(name, (0, 0, 0, 0))
            k = look.small_size()[0] / (look.rect[2] - look.rect[0])
            box = [round((v - look.rect[i % 2]) * k) for i, v in enumerate(b)]
            return json.dumps({"status": status, "say": say or f"Click {target}.", "target": target, "does": does, "sure": True, "alike": False, **dict(zip(("left", "top", "right", "bottom"), box))})
        replies = [lambda: plan("point", "Share", "Share"), lambda: plan("point", "File", "File"), lambda: plan("point", "Export", "Export"), lambda: json.dumps({"sees": "Export", "right": "yes"}), lambda: plan("done", "", "", say="Done.")]
        asked, steps, under = [], [], []

        def ask(prompt, images=(), output_schema=None):
            asked.append(prompt)
            if len(asked) == 3:  # the menu is open. Windows only names the whole of it, so he has to take his second look
                f = spots["File"]
                under.append(eyes.thing_at(f[0] + 40, f[3] + 14))
                spots["Export"] = (f[0] + 4, f[3] + 4, f[0] + 90, f[3] + 22)
            return replies[len(asked) - 1]()
        s = ShowHow(ask, eyes=eyes, overlay=overlay)
        s.say = steps.append

        def click(name):
            b = spots[name]
            eyes.click((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
        check("the first step", s.begin("show me how to export") == "Click Share." and s.step.box == spots["Share"])
        time.sleep(1.5)
        click("Share")
        check("a click goes through the circle, and brings the next step", until(lambda: steps == ["Click File."]) and "Share" in said, (steps, said))
        time.sleep(1)
        click("File")
        check("the menu stays open while he looks, and Export is circled in it", until(lambda: len(steps) == 2) and "Export" in spots and s.step and s.step.box == spots.get("Export"), (steps, spots.get("Export"), under))
        time.sleep(1)
        if "Export" in spots:
            click("Export")
            check("and that was the last", until(lambda: len(steps) == 3) and "Export" in said and not s.on and len(asked) == 5, (steps, said))
        s.close()

        def mouse(corners):
            eyes._move(*corners[0])
            eyes._mouse(0x02)
            for a, b in zip(corners, corners[1:]):
                for i in range(1, 9):
                    eyes._move(a[0] + (b[0] - a[0]) * i // 8, a[1] + (b[1] - a[1]) * i // 8)
            eyes._mouse(0x04)
        drawing(eyes, mouse)
        overlay._proc.stdin.close()
        check("the circle's window goes when Jarvis does", overlay._proc.wait(10) == 0)
    finally:
        app.terminate()


def mac():
    from jarvis.mac import native

    eyes = _eyes()
    before = eyes.photo().picture
    bare = Overlay([sys.executable, "-m", "jarvis.hud.overlay", "--seen"])
    rect = eyes.photo().rect
    for name, box, words in (("circle", (300, 300, 340, 330), "Click Share, in the middle."), ("wide", (500, 400, 800, 430), "Type your name here, then press Enter. After that I'll show you the next one."),
                             ("corner", (rect[2] - 60, rect[3] - 50, rect[2] - 10, rect[3] - 10), "Right down here.")):
        bare.point(box, words)
        time.sleep(4 if name == "circle" else 1)
        eyes.photo().picture.save(SEEN / f"{name}.png")
        if name == "circle":
            check("the circle is on the screen", not alike(eyes.photo().picture.crop((0, 0, 900, 900)), before.crop((0, 0, 900, 900)), 0.1) and bare._proc.poll() is None)
    bare.unpoint()
    time.sleep(1)
    check("and goes again", alike(eyes.photo().picture, before, 1))
    bare._proc.stdin.close()
    check("its process ends with Jarvis", bare._proc.wait(10) == 0)
    hidden = Overlay()
    hidden.point((300, 300, 340, 330), "Click Share")
    time.sleep(3)
    print("left out of pictures by this macOS:", alike(eyes.photo().picture, before, 0.2))
    hidden.unpoint()
    print("Accessibility allowed:", native.may_control(), "| at the Apple menu:", eyes.thing_at(20, 10))

    def mouse(corners):
        native.mouse(5, *corners[0])
        native.mouse(1, *corners[0], 0, 1)
        for a, b in zip(corners, corners[1:]):
            for i in range(1, 9):
                native.mouse(6, a[0] + (b[0] - a[0]) * i // 8, a[1] + (b[1] - a[1]) * i // 8)
                time.sleep(0.02)
        native.mouse(2, *corners[-1], 0, 1)
    if native.may_control():
        eyes.pressed()
        drawing(eyes, mouse)
        print("clicks are noticed:", eyes.pressed())


if __name__ == "__main__":
    mac() if sys.platform == "darwin" else windows()
    print("pictures in", SEEN)
    sys.exit(len(failed))
