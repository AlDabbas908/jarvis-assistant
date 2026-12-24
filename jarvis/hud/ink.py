"""Letting the user draw round something on their screen, for circling.py.

The screen is shown as it was a moment ago, a little darker, so nothing under it can move, close or be clicked while they
draw. One line with the mouse, and it is gone again. Esc or the right button leaves it.

It runs as a process of its own (python -m jarvis.hud.ink) for as long as that takes. On stdin it gets the pictures, one per
monitor, as JSON: [{"picture": path, "rect": [left, top, right, bottom]}]. On stdout goes what was drawn: {"view": which
monitor, "points": [[x, y], ...]}, each from 0 to 1 across it, or {} if they left it.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HINT = "Draw round it. Esc to leave it."
SECONDS = 45  # with nothing drawn


def draw(looks: list, command: list[str] | None = None, stopped=lambda: False) -> tuple[int, list[tuple[float, float]]] | None:
    """What the user draws on these pictures (show_how.Look): which one, and the line as shares of its width and height. None: nothing."""
    with tempfile.TemporaryDirectory(prefix="jarvis-ink-") as tmp:
        views = []
        for i, look in enumerate(looks):
            path = Path(tmp) / f"{i}.png"
            look.picture.save(path, compress_level=1)
            views.append({"picture": str(path), "rect": list(look.rect)})
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        p = subprocess.Popen(command or [sys.executable, "-m", "jarvis.hud.ink"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **flags)
        said, wrong, sent = b"", b"", json.dumps(views).encode()
        for _ in range(4 * (SECONDS + 45)):
            try:
                said, wrong = p.communicate(sent, timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                sent = None
                if stopped():
                    break
        if p.poll() is None:
            p.kill()
            p.communicate()
            return None
    try:
        d = json.loads(said or b"{}")
        points = [(float(x), float(y)) for x, y in d.get("points") or []]
    except (ValueError, TypeError, AttributeError):
        return None
    if p.returncode and not points:
        raise OSError(f"the drawing window didn't open: {(wrong.decode('utf-8', 'replace').strip().splitlines() or ['no reason given'])[-1][:300]}")
    return (int(d.get("view", 0)), points) if points else None


def main():
    views = json.loads(sys.stdin.readline() or sys.stdin.read())
    if sys.platform == "darwin":
        from ..mac.ink import main as on_a_mac

        return on_a_mac(views)
    if sys.platform == "win32":
        import ctypes

        u = ctypes.windll.user32
        u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    in_tk(views)


def in_tk(views: list[dict]):
    import tkinter as tk

    from PIL import Image, ImageEnhance, ImageTk

    root = tk.Tk()
    root.withdraw()
    kept, line = [], []

    def finish(i: int = 0):
        drawn = {}
        if line:
            left, top, right, bottom = views[i]["rect"]
            drawn = {"view": i, "points": [[round(x / (right - left), 4), round(y / (bottom - top), 4)] for x, y in line]}
        print(json.dumps(drawn), flush=True)
        root.destroy()

    def leave(_=None):
        line.clear()
        finish()

    for i, v in enumerate(views):
        left, top, right, bottom = v["rect"]
        w, h = right - left, bottom - top
        thick = max(4, round(4 * h / 1080))
        win = tk.Toplevel(root, bg="black", cursor="crosshair")
        win.title("Jarvis: draw round it")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{w}x{h}+{left}+{top}")
        with Image.open(v["picture"]) as img:
            img = img.convert("RGB")
            photo = ImageTk.PhotoImage(ImageEnhance.Brightness(img if img.size == (w, h) else img.resize((w, h))).enhance(0.72), master=root)
        kept.append(photo)
        c = tk.Canvas(win, width=w, height=h, highlightthickness=0, cursor="crosshair")
        c.pack()
        c.create_image(0, 0, image=photo, anchor="nw")
        size = -max(18, round(20 * h / 1080))
        text = c.create_text(w // 2, round(-size * 2.4), text=HINT, fill="#f6ecdc", font=("Bahnschrift", size))
        b = c.bbox(text)
        c.tag_lower(c.create_rectangle(b[0] + size, b[1] + size // 2, b[2] - size, b[3] - size // 2, fill="#0d0a08", outline="#f7b548"), text)

        def down(e):
            line[:] = [(e.x, e.y)]

        def move(e, c=c, thick=thick):
            if line:
                c.create_line(*line[-1], e.x, e.y, fill="#f7b548", width=thick, capstyle="round")
                line.append((e.x, e.y))

        def up(e, i=i):
            if line:
                root.after(250, finish, i)
        c.bind("<Button-1>", down)
        c.bind("<B1-Motion>", move)
        c.bind("<ButtonRelease-1>", up)
        c.bind("<Button-3>", leave)
        win.bind("<Escape>", leave)
        win.lift()
        if not i:
            win.focus_force()

    def patience():
        if not line:
            leave()
    root.after(SECONDS * 1000, patience)
    root.bind_all("<Escape>", leave)
    root.mainloop()


if __name__ == "__main__":
    main()
