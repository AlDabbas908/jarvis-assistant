"""Works a real page with the real mouse and keyboard, to check what the stand-ins can't. A script leads him, not a model.

    .venv\\Scripts\\python tests\\live_hands.py

It takes the mouse and keyboard for about half a minute, so don't touch them. Only the test's own windows are touched, and nothing is sent.
"""
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions.pc import WindowsPC, _to_front  # noqa: E402
from jarvis.actions.screen import ScreenUser, WindowsScreen  # noqa: E402
from jarvis.own_chrome import _chrome  # noqa: E402

PAGE = """<!doctype html><title>Jtest hands</title><body style="font:20px sans-serif;margin:60px">
<button id=go style="padding:20px 60px">Download</button><br><br><br>
<div id=menu style="width:200px;border:1px solid">Menu<div id=item style="display:none">Settings</div></div><br><br>
<input id=name placeholder="Name"><div style="height:3000px"></div>
<div id=ad style="display:none;position:fixed;left:0;top:0;width:700px;height:400px;background:purple"><button id=shut style="margin:300px 0 0 500px">Close</button></div>
<script>
const $ = i => document.getElementById(i), s = {presses: [], ad: 0}
const tell = () => { const at = {}; for (const e of document.querySelectorAll('[id]')) { const r = e.getBoundingClientRect(); at[e.id] = [(r.x + r.width / 2) * devicePixelRatio, (r.y + r.height / 2) * devicePixelRatio] }
  return fetch('/', {method: 'POST', body: JSON.stringify({...s, name: $('name').value, item: $('item').style.display, scroll: scrollY, at})}).then(r => r.json()).then(want => { $('ad').style.display = want.ad && !s.shut ? '' : 'none' }) }
$('go').onclick = e => s.presses.push({ctrl: e.ctrlKey, shift: e.shiftKey})
$('ad').onclick = () => { s.ad++ }; $('shut').onclick = () => { s.shut = true }
$('menu').onmouseenter = () => $('item').style.display = 'block'; $('menu').onmouseleave = () => $('item').style.display = 'none'
const loop = () => tell().catch(() => 0).then(() => setTimeout(loop, 60)); loop()
</script>"""
said, want, bad = {}, {"ad": False}, []


class Site(http.server.BaseHTTPRequestHandler):
    def _give(self, what, kind):
        self.send_response(200); self.send_header("Content-Type", kind); self.end_headers(); self.wfile.write(what.encode())

    def do_GET(self): self._give(PAGE, "text/html")

    def do_POST(self):
        said.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self._give(json.dumps(want), "application/json")

    def log_message(self, *a): pass


def check(what, ok, seen=""):
    print(f"{'ok  ' if ok else 'BAD '} {what}  {seen}", flush=True)
    if not ok:
        bad.append(what)


def soon(right, seconds=4):
    end = time.time() + seconds
    while not right() and time.time() < end:
        time.sleep(0.05)
    return right()


def main():
    import win32gui
    from PIL import ImageGrab

    folder = Path(tempfile.mkdtemp(prefix="jarvis-hands-"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    procs = [subprocess.Popen([_chrome(), f"--user-data-dir={folder / 'browser'}", "--no-first-run", "--no-default-browser-check", "--window-size=1000,740", "--window-position=0,0",
                               f"--app=http://127.0.0.1:{server.server_port}/"])]
    screen, pc = WindowsScreen(), WindowsPC()
    try:
        soon(lambda: win32gui.FindWindow(None, "Jtest hands") and "at" in said, 40)
        window = win32gui.FindWindow(None, "Jtest hands")
        _to_front(window)
        time.sleep(1.5)
        part = win32gui.FindWindowEx(window, 0, "Chrome_RenderWidgetHostHWND", None)

        def at(i):  # on the whole screen
            left, top, *_ = win32gui.GetWindowRect(part)
            return round(left + said["at"][i][0]), round(top + said["at"][i][1])

        size, real = screen.capture(folder / "a.png", 100000)
        check("the whole monitor is seen", real == size == ImageGrab.grab().size and screen.origin == (0, 0), (real, screen.origin, screen.monitors))
        screen.hover(*at("menu"))
        check("pointing opens a menu", soon(lambda: said["item"] == "block"), said["item"])
        screen.click(*at("go"), held=("ctrl",))
        screen.click(*at("go"), held=("ctrl", "shift"))
        screen.click(*at("go"))
        check("keys are held for a click, and let go", soon(lambda: said["presses"] == [{"ctrl": True, "shift": False}, {"ctrl": True, "shift": True}, {"ctrl": False, "shift": False}]), said["presses"])

        def led(*answers):
            """Has him do a job by these answers. Returns what he said, what he was told at each look and how long it took."""
            told, began = [], time.time()

            def ask(prompt, images, output_schema):
                told.append(prompt)
                status, say, steps = answers[len(told) - 1](images[0])
                return json.dumps({"status": status, "say": say, "note": "", "actions": steps})
            return ScreenUser(pc, ask, screen).run("the test"), told, time.time() - began

        def step(tool, place=None, text="", label="the test"):
            """In the pixels of the picture, as a model gives them."""
            from jarvis.actions.screen import MAX_WIDTH
            x, y = at(place) if place else (0, 0)
            by = min(1, MAX_WIDTH / real[0])
            return dict(tool=tool, x=round(x * by), y=round(y * by), x2=0, y2=0, text=text, amount=0, label=label, risky=False)

        def advert(shot):
            steps = [step("click", "go")]
            want["ad"] = True
            time.sleep(1)
            return "working", "", steps
        done = lambda shot: ("done", "Done.", [])  # noqa: E731
        r, told, took = led(advert, lambda shot: ("working", "", [step("click", "shut")]), lambda shot: ("working", "", [step("click", "go")]), done)
        check("an advert that comes up meanwhile isn't pressed", soon(lambda: len(said["presses"]) == 4) and said["ad"] <= 1 and "something else had come up there" in told[1], (r.text, said["ad"], len(said["presses"]), f"{took:.1f} s"))
        r, told, took = led(lambda shot: ("working", "", [step("click", "name"), step("type", text="Omar é"), step("keys", text="ctrl+a"), step("type", text="Sara")]), done)
        check("a box is filled in", soon(lambda: said["name"] == "Sara") and "not done" not in told[-1], (r.text, said["name"], f"{took:.1f} s"))
        r, told, took = led(lambda shot: ("working", "", [step("scroll", "go")]), done)
        check("the page is scrolled", soon(lambda: said["scroll"] > 50) and "nothing on the screen had changed" not in told[-1], said["scroll"])

        def another(shot):
            procs.append(subprocess.Popen(["notepad"]))
            soon(lambda: "otepad" in screen.front_window(), 10)
            time.sleep(0.5)
            return "working", "", [step("type", text="wrong")]
        r, told, took = led(another, done)
        check("nothing is typed in a program that comes to the front meanwhile", "another program had come to the front" in told[-1], (screen.front_window(), told[-1].split("so far:")[-1][:150]))
        check("nor in the page", said["name"] == "Sara", said["name"])
    finally:
        if bad:
            ImageGrab.grab(all_screens=True).save(Path(tempfile.gettempdir()) / "hands.png")
        for p in procs:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        server.shutdown()
    print("\nAll right." if not bad else f"\nWrong: {bad}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
