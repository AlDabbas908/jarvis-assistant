"""Voice typing into a real window, with Windows' real keyboard input. Opens a small text box of its own and
types only while that is in front, and only once nobody has used the PC for `idle` seconds:

    .venv\\Scripts\\python tests\\live_typing.py [idle seconds, 60] [give up after, 100]
"""
import ctypes
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.dictation import Dictation, Window  # noqa: E402


def idle_for() -> float:
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
    i = Info(ctypes.sizeof(Info), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i))
    return ((ctypes.windll.kernel32.GetTickCount() - i.time) & 0xFFFFFFFF) / 1000


def main():
    need, deadline = float(sys.argv[1]) if len(sys.argv) > 1 else 60, time.time() + (float(sys.argv[2]) if len(sys.argv) > 2 else 100)
    while idle_for() < need:
        if time.time() > deadline:
            sys.exit(f"Someone is using this PC (idle {idle_for():.0f} s). Not typed anything.")
        time.sleep(1)
    root = tk.Tk()
    root.title("Voice typing test")
    root.attributes("-topmost", True)
    box = tk.Text(root, width=60, height=10)
    box.pack()
    root.update()
    ours = ctypes.windll.user32.GetAncestor(root.winfo_id(), 2)
    root.focus_force(); box.focus_set(); root.update()
    failed = []

    class Safe(WindowsPC):
        """Refuses to press anything unless the test's own window is in front."""
        def _check(self):
            if ctypes.windll.user32.GetForegroundWindow() != ours:
                print("The test window isn't in front. Stopped."); failed.append("focus"); raise SystemExit
        def type_text(self, text): self._check(); super().type_text(text)
        def press(self, combo): self._check(); super().press(combo)
        def tap(self, key, times=1): self._check(); super().tap(key, times)

    def check(name, want):
        time.sleep(0.4)
        got = box.get("1.0", "end-1c")
        print("ok   " if got == want else "WRONG", name, repr(got), "" if got == want else f"wanted {want!r}")
        if got != want:
            failed.append(name)

    def run():
        try:
            d = Dictation({}, Safe(), Window())
            d.can_hear = True
            d.handle("start typing")
            print("front:", d.window.front()[1:])
            started = time.time()
            d.hear("Dear Mr. Abbas, new line, thank you for the notes on café prices.")
            print(f"typed in {time.time() - started:.2f} s")
            check("text, line break and accent", "Dear Mr. Abbas,\nThank you for the notes on café prices.")
            d.hear("Are you coming."); d.hear("Question mark.")
            check("mark after a pause", "Dear Mr. Abbas,\nThank you for the notes on café prices. Are you coming?")
            d.hear("Scratch that."); d.hear("Scratch that.")
            check("scratch twice", "Dear Mr. Abbas,\nThank you for the notes on café prices.")
            d.hear("Scratch that.")
            check("scratch a line break", "")
            d.hear("One two three."); d.hear("Delete the last word.")
            check("last word", "One two")
            ctypes.windll.user32.keybd_event(0x27, 0, 0, 0); ctypes.windll.user32.keybd_event(0x27, 0, 2, 0)  # the right arrow
            time.sleep(0.1)
            print("after a key press:", d.hear("Scratch that.").say)
            check("left alone after a key press", "One two")
        except SystemExit:
            pass
        finally:
            root.after(0, root.destroy)
    threading.Thread(target=run, daemon=True).start()
    root.mainloop()
    print("FAILED: " + ", ".join(failed) if failed else "All good.")


if __name__ == "__main__":
    main()
