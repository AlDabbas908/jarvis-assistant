"""Works real windows on Jarvis's own monitor while a window of the test's holds the keyboard, to check what the stand-ins can't.

    .venv\\Scripts\\python tests\\live_his_monitor.py

Only the test's own windows are touched, on the second monitor, or on the right half of the only one. About a minute. No model
is asked and nothing is sent. Don't click or change window while it runs. It won't run while a game is on.
"""
import ctypes
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions import his_monitor  # noqa: E402
from jarvis.actions.his_monitor import HisMonitor, NeedsHands  # noqa: E402
from jarvis.actions.pc import ActionError, WindowsPC, _send_unicode, _to_front  # noqa: E402
from jarvis.actions.windows import Desktop, Screen  # noqa: E402
from jarvis.games import running_game  # noqa: E402
from jarvis.own_chrome import _chrome  # noqa: E402

PAGE = """<!doctype html><title>Jtest page</title><body style="font:20px sans-serif;margin:20px">
<input id=name placeholder="Name"><br><br><textarea id=words rows=3></textarea><br><br>
<label><input type=checkbox id=tick> Agree</label> <button id=go>Go</button> <a href="#there" id=link>There</a><br><br>
<div id=rich contenteditable style="border:1px solid;height:40px;width:300px"></div><br>
<form id=form><input id=search placeholder="Search"></form><div id=out></div><div style="height:3000px">Long</div>
<script>
let n = 0; const s = {}, tell = () => fetch('/said', {method: 'POST', body: JSON.stringify({...s, n: ++n, scroll: Math.round(scrollY)})})
const $ = i => document.getElementById(i)
for (const i of ['name', 'words', 'rich', 'search']) $(i).addEventListener('input', e => { s[i] = e.target.value ?? e.target.innerText; tell() })
$('go').onclick = () => { s.go = (s.go || 0) + 1; tell() }
$('tick').onchange = e => { s.tick = e.target.checked; tell() }
$('form').onsubmit = e => { e.preventDefault(); s.sent = (s.sent || 0) + 1; tell() }
onhashchange = () => { s.hash = location.hash; tell() }; onscroll = tell
const at = () => { const out = {}; for (const e of document.querySelectorAll('[id]')) { const r = e.getBoundingClientRect(); out[e.id] = [r.x + r.width / 2, r.y + r.height / 2] }
  fetch('/at', {method: 'POST', body: JSON.stringify({at: out, top: outerHeight - innerHeight, left: (outerWidth - innerWidth) / 2, x: screenX, y: screenY, by: devicePixelRatio})}) }
setInterval(at, 300)
</script>"""
FORM = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form -Property @{Text='Jtest form'; Width=420; Height=320; StartPosition='CenterScreen'}
$b = New-Object Windows.Forms.TextBox -Property @{Left=20; Top=20; Width=300; Name='box'}
$n = New-Object Windows.Forms.Button -Property @{Left=20; Top=60; Width=120; Text='Count'}
$c = New-Object Windows.Forms.CheckBox -Property @{Left=20; Top=100; Text='Tick'}
$l = New-Object Windows.Forms.ListBox -Property @{Left=20; Top=140; Width=200; Height=80}
1..40 | % { [void]$l.Items.Add("Row $_") }
$d = New-Object Windows.Forms.Button -Property @{Left=160; Top=60; Width=120; Text='Dialog'}
$f.Controls.AddRange(@($b, $n, $c, $l, $d))
$script:k = 0
$n.add_Click({ $script:k++ })
$d.add_Click({ [void][Windows.Forms.MessageBox]::Show('Hello', 'Jtest box') })
$t = New-Object Windows.Forms.Timer -Property @{Interval=200}
$t.add_Tick({ $r = $f.RectangleToScreen($f.ClientRectangle); [IO.File]::WriteAllText('OUT', (ConvertTo-Json @{box=$b.Text; count=$script:k; tick=$c.Checked; row="$($l.SelectedItem)"; top=$l.TopIndex; x=$r.X; y=$r.Y})) })
$t.Start()
[void]$f.ShowDialog()
"""
USER = ("import tkinter as t,sys\nr=t.Tk();r.title('Jtest user');r.geometry('380x200+20+40');b=t.Text(r);b.pack();b.focus_force()\n"
        "def w():\n open(sys.argv[1],'w').write(b.get('1.0','end-1c'));r.after(100,w)\nw();r.after(300000,r.destroy);r.mainloop()")
bad, said, where, doing = [], {}, {}, ['']


def check(what, ok, seen=""):
    print(f"{'ok  ' if ok else 'BAD '} {what}  {seen}", flush=True)
    if not ok:
        bad.append(what)


def attempt(what, do, right, seen=lambda: ""):
    error, doing[0] = "", what
    began = time.time()
    try:
        do()
    except Exception as e:
        error = f"{e.__class__.__name__}: {e}"
    end = time.time() + 2.5
    while not right() and time.time() < end:
        time.sleep(0.05)
    check(what, right(), f"{seen()} {error} ({time.time() - began:.1f} s)")


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(PAGE.encode())

    def do_POST(self):
        got = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/at":
            where.update(got)
        elif got["n"] > said.get("n", 0):  # they don't always come in order
            said.update(got)
        self.send_response(204); self.end_headers()

    def log_message(self, *a): pass


def main():
    if running_game():
        return print("A game is on, so not now.")
    import win32gui

    folder = Path(tempfile.mkdtemp(prefix="jarvis-live-"))
    pc = WindowsPC()
    desk = Desktop(pc)
    screens = desk.screens()
    his = next((s for s in screens if not s.main), None)
    if not his:
        f, w = screens[0].full, screens[0].work
        half = f[2] // 2
        his = Screen(screens[0].name, (half, f[1], f[2], f[3]), (half, w[1], w[2], w[3]))
    print("screens:", screens, "\nhis:", his)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    typed, form = folder / "typed.txt", folder / "form.json"
    procs = [subprocess.Popen([sys.executable, "-c", USER, str(typed)])]
    title = lambda t: next((w for w in desk.windows() if w.title.startswith(t)), None)
    text = lambda: typed.read_text() if typed.exists() else ""

    def wait(t, s=20):
        end = time.time() + s
        while time.time() < end and not title(t):
            time.sleep(0.1)
        return title(t)
    try:
        mine = wait("Jtest user")
        _to_front(mine.id)
        him = HisMonitor(pc, desk, his, "sir")
        print("programs may take the front after:", his_monitor._lock_now(), "ms, by the registry", his_monitor._usual_lock())
        usual = his_monitor._lock_now()
        him.prepare()
        check("other programs are kept from the front", his_monitor._lock_now() == his_monitor.HELD, his_monitor._lock_now())
        front = lambda: win32gui.GetForegroundWindow() == mine.id
        check("the user's window is in front", front())
        going, sent = threading.Event(), [0]

        def typing():  # the user, typing all the while
            while not going.wait(0.12):
                _send_unicode("a"); sent[0] += 1

        def watching():
            last = time.time()
            while not going.wait(0.005):
                now = time.time()
                if win32gui.GetForegroundWindow() != mine.id:
                    away[doing[0]] = away.get(doing[0], 0) + now - last
                last = now
        away = {}
        threading.Thread(target=watching, daemon=True).start()
        threading.Thread(target=typing, daemon=True).start()
        pointer = him.pointer()

        # an ordinary program
        out = str(form).replace("'", "''")
        script = folder / "form.ps1"
        script.write_text(FORM.replace("OUT", out), encoding="utf-8")
        him._acted = time.monotonic()
        procs.append(subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], creationflags=0x08000000))
        theirs = wait("Jtest form")  # as if it had been open already, on the user's side
        him.desktop.place(theirs.id, (30, 300, 30 + theirs.rect[2] - theirs.rect[0], 300 + theirs.rect[3] - theirs.rect[1]))
        was = title("Jtest form").rect
        him._before = {theirs.id: theirs}
        him._take(title("Jtest form"), "the form")
        attempt("a new window is put on his monitor", lambda: None, lambda: him.front_window() == "Jtest form", him.front_window)
        attempt("the user keeps the keyboard", him.touched, front)
        time.sleep(0.5)

        def f():
            try:
                return json.loads(form.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {}
        by = ctypes.windll.user32.GetDpiForWindow(title("Jtest form").id) / 96
        spot = lambda x, y: (round(f()["x"] + x), round(f()["y"] + y))  # (the form isn't scaled)
        attempt("button", lambda: him.click(*spot(80, 72)), lambda: f().get("count") == 1, f)
        attempt("tick box", lambda: him.click(*spot(30, 112)), lambda: f().get("tick") is True)
        attempt("text box", lambda: (him.click(*spot(100, 30)), him.type_text("Hello é there")), lambda: f().get("box") == "Hello é there", f)
        attempt("text added", lambda: him.type_text(" again"), lambda: f().get("box") == "Hello é there again", f)
        attempt("text replaced", lambda: (him.press("ctrl+a"), him.type_text("New")), lambda: f().get("box") == "New", f)
        attempt("backspace", lambda: him.press("backspace"), lambda: f().get("box") in ("Ne", "ew"), f)
        attempt("list", lambda: him.click(*spot(60, 165)), lambda: f().get("row", "").startswith("Row"), f)
        attempt("scrolling a list", lambda: him.scroll(*spot(60, 165), 5), lambda: f().get("top", 0) > 0, f)
        attempt("a button that opens a dialog", lambda: him.click(*spot(220, 72)), lambda: win32gui.FindWindow(None, "Jtest box"))
        attempt("the user keeps the keyboard", him.touched, front)
        box = win32gui.FindWindow(None, "Jtest box")
        if box:
            l, t, r, b = win32gui.GetWindowRect(box)
            print("     dialog at", (l, t, r, b), "on his:", him._on_mine(box))
            win32gui.PostMessage(box, 0x10, 0, 0)

        # a page
        from jarvis.actions.watching import called_at
        browser = [_chrome(), f"--user-data-dir={folder / 'browser'}", "--no-first-run", "--no-default-browser-check", "--new-window", f"http://127.0.0.1:{server.server_port}/"]
        him._acted = time.monotonic()
        procs.append(subprocess.Popen(browser))
        w = wait("Jtest page")
        him._take(w, "the page")
        time.sleep(1.5)
        l, t, r, b = win32gui.GetWindowRect(w.id)
        part = win32gui.FindWindowEx(w.id, 0, "Chrome_RenderWidgetHostHWND", None)
        pl, pt, _, _ = win32gui.GetWindowRect(part)
        at = lambda i: (round(pl + where["at"][i][0] * where["by"]), round(pt + where["at"][i][1] * where["by"]))
        print("    ", w, (l, t, r, b), (pl, pt), where)
        called_at(*at("go")); time.sleep(1.5)
        print("     go is", called_at(*at("go")))
        attempt("page: button", lambda: him.click(*at("go")), lambda: said.get("go") == 1, lambda: said)
        attempt("page: tick box", lambda: him.click(*at("tick")), lambda: said.get("tick") is True, lambda: said)
        attempt("page: link", lambda: him.click(*at("link")), lambda: said.get("hash") == "#there", lambda: said)
        attempt("page: box", lambda: (him.click(*at("name")), him.type_text("Omar")), lambda: said.get("name") == "Omar", lambda: said)
        attempt("page: box added to", lambda: him.type_text(" B"), lambda: said.get("name") == "Omar B", lambda: said)
        attempt("page: box replaced", lambda: (him.press("ctrl+a"), him.type_text("Sara")), lambda: said.get("name") == "Sara", lambda: said)
        attempt("page: long box", lambda: (him.click(*at("words")), him.type_text("Some words")), lambda: said.get("words") == "Some words", lambda: said)
        attempt("page: rich box", lambda: (him.click(*at("rich")), him.type_text("Rich words")), lambda: said.get("rich") == "Rich words", lambda: said)
        attempt("page: rich box replaced", lambda: (him.press("ctrl+a"), him.type_text("New é words")), lambda: said.get("rich", "").replace("\xa0", " ") == "New é words", lambda: said)
        attempt("page: Enter sends a form once", lambda: (him.click(*at("search")), him.type_text("moles"), him.press("enter")), lambda: said.get("sent") == 1 and said.get("search") == "moles", lambda: said)
        time.sleep(0.6)
        check("page: and only once", said.get("sent") == 1, said.get("sent"))
        attempt("page: scrolling", lambda: him.scroll(*at("go"), 5), lambda: said.get("scroll", 0) > 50, lambda: said)
        attempt("the user keeps the keyboard", him.touched, front)

        # Windows' own
        for what, name in (("notepad", "Notepad"), (str(folder), "Explorer")):
            (folder / "Jtest file.txt").write_text("x")
            if name == "Notepad":
                attempt("opening Notepad on his monitor", lambda: him.open("notepad"), lambda: "otepad" in him.front_window(), him.front_window)
                if "otepad" in him.front_window():
                    n = him._top()
                    attempt("typing in Notepad", lambda: (him.click((n.rect[0] + n.rect[2]) // 2, (n.rect[1] + n.rect[3]) // 2), him.type_text("From Jarvis")),
                            lambda: him._box is not None and him._hand.do(lambda u, m: "From Jarvis" in (him._box.GetCurrentPattern(m.UIA_ValuePatternId).QueryInterface(m.IUIAutomationValuePattern).CurrentValue)), him.front_window)
        for name, do in (("dragging", lambda: him.drag(1, 1, 2, 2)), ("a shortcut", lambda: him.press("ctrl+s"))):
            try:
                do()
                check(f"{name} is refused", False)
            except NeedsHands as e:
                check(f"{name} is refused", True, e)
        try:
            him._take(title("Jtest user"), "that")
            check("the user's own window is left alone", False)
        except ActionError as e:
            check("the user's own window is left alone", True, e)
        size, real = him.capture(folder / "his.png", 1600)
        check("a picture of his monitor alone", real == (his.full[2] - his.full[0], his.full[3] - his.full[1]), (size, real))
        time.sleep(0.4)
        going.set(); time.sleep(0.4)
        check("the pointer never moved", him.pointer() == pointer, (pointer, him.pointer()))
        check("every letter the user typed went where they typed it", text() == "a" * sent[0], f"{len(text())} of {sent[0]}")
        print("     seconds their window wasn't in front:", {k: round(v, 2) for k, v in away.items() if v > 0.02})
        check("he sees no reason to stop", him.touched() == "", him.touched())
        him.finish()
        check("the user's window is back where it was", title("Jtest form").rect == was, (was, title("Jtest form").rect))
        order = [w.title for w in desk.windows() if w.rect[0] < his.full[0]]
        check("behind the one they are using", order.index("Jtest user") < order.index("Jtest form") and front(), order)
        time.sleep(2.5)
        check("other programs may come to the front as before", his_monitor._lock_now() == usual, his_monitor._lock_now())
    finally:
        for p in procs:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        if bad:
            from PIL import ImageGrab
            ImageGrab.grab(all_screens=True).save(Path(tempfile.gettempdir()) / "his_monitor.png")
        server.shutdown()
    print("\nAll right." if not bad else f"\nWrong: {bad}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
