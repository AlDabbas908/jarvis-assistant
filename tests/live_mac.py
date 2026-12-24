"""Try the Mac parts on a real Mac.

    python tests/live_mac.py            only looks: no sound, nothing opened, and macOS asks nothing
    python tests/live_mac.py --bin      also puts a small file of its own in the Trash and takes it back
    python tests/live_mac.py --hands    also uses it: opens TextEdit, types in it, moves and closes it, changes the
                                        volume and puts it back. Needs Accessibility and Screen Recording for the
                                        app it is run from. For a Mac nobody is using.
"""
import io
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.mac import native, osa  # noqa: E402
from jarvis.mac.desk import MacDesk  # noqa: E402
from jarvis.mac.desktop import MacDesktop  # noqa: E402
from jarvis.mac.pc import MacPC, installed  # noqa: E402
from jarvis.mac.screen import MacEyes, MacScreen, idle_seconds  # noqa: E402
from jarvis.mac.sound import MacSound, on_a_call, something_on  # noqa: E402

failed = []


def check(name: str, does, right=lambda x: x not in (None, False, "")):
    try:
        got = does()
        ok = bool(right(got))
    except Exception as e:
        got, ok = f"{e.__class__.__name__}: {e}", False
        if "-v" in sys.argv:
            traceback.print_exc()
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {str(got)[:160]}", flush=True)
    if not ok:
        failed.append(name)
    return got


def wait(true, seconds: float = 8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if (got := true()):
            return got
        time.sleep(0.2)
    return None


def look():
    t = time.perf_counter()
    check("apps on it", lambda: f"{len(installed())}", lambda n: int(n) > 20)
    check("Finder is one", lambda: next(a["AppID"] for a in installed() if a["Name"] == "Finder"))
    print(f"     listed in {time.perf_counter() - t:.2f} s")
    t = time.perf_counter()
    check("apps running", lambda: [a[1] for a in native.running_apps()], lambda a: "Finder" in a)
    print(f"     listed in {time.perf_counter() - t:.2f} s")
    check("windows showing (their number)", lambda: str(len(native.on_screen())))
    check("app at the middle of the screen", lambda: bool(native.at_point(400, 400)))
    check("screens", native.screens, lambda s: s and s[0]["main"] and s[0]["work"][1] >= 0)
    check("pointer", native.pointer)
    check("seconds since it was used", idle_seconds, lambda s: s >= 0)
    check("count of real key presses", native.presses, lambda n: n >= 0)
    check("Esc isn't down", native.esc_down, lambda d: not d)
    check("clipboard has a count", native.clip_count, lambda n: n >= 0)
    check("volume", lambda: osa("output volume of (get volume settings)"))
    check("sound outputs", lambda: [o.name for o in MacSound().outputs()])
    check("the one in use", MacSound().current)
    check("whether sound is on", lambda: str(something_on()))
    check("the lock call is there", lambda: __import__("ctypes").CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login").SACLockScreenImmediate)
    check("locked, away from the console", lambda: str(native.session_state()))
    check("whether a call is on", lambda: str(on_a_call()))
    check("an event every week can be made", every_week, lambda rule: rule == (1, 1, True))
    clipboard()
    files()
    check("may control apps", lambda: str(native.may_control()))
    check("may see the screen", lambda: str(native.may_see()))


def every_week():
    """The rule an event that repeats gets, on an event that is never saved."""
    from datetime import datetime, timedelta

    import EventKit

    from jarvis.mac.calendar import _Store

    days = _Store.__new__(_Store)
    days.kit = EventKit
    event = EventKit.EKEvent.eventWithEventStore_(EventKit.EKEventStore.alloc().init())
    days.weekly(event, datetime.now() + timedelta(weeks=5))
    rule = event.recurrenceRules()[0]
    return int(rule.frequency()), int(rule.interval()), rule.recurrenceEnd().endDate() is not None


def clipboard():
    """What copied.py does with the clipboard, on one of this program's own. The user's isn't read or changed."""
    from AppKit import NSPasteboard
    from PIL import Image

    real, own = native._board, NSPasteboard.pasteboardWithUniqueName()
    print(f"     macOS on reading the user's own: {'not asked for' if not hasattr(real(), 'accessBehavior') else int(real().accessBehavior())} (0 not asked yet, 1 asks, 2 yes, 3 no)")
    native._board = lambda: own
    try:
        desk, png = MacDesk(None), io.BytesIO()
        Image.new("RGB", (40, 30), "navy").save(png, "PNG")
        desk.put_on_clipboard("https://example.com/a")
        check("text copied is noticed", desk.peek, lambda got: got == ("text", "https://example.com/a"))
        desk.put_picture(png.getvalue())
        check("a picture too", lambda: desk.peek()[0], lambda kind: kind == "picture")
        desk.put_files(["/tmp/a b.txt", "/tmp/é.txt"])
        check("and files", desk.peek, lambda got: got == ("files", ["/tmp/a b.txt", "/tmp/é.txt"]))
        desk.put_rich("Smith (2020)", "<i>Smith</i> (2020)")
        check("a reference, with its plain words", desk.peek, lambda got: got == ("text", "Smith (2020)"))
        desk.put_on_clipboard("secret", passing=True)
        check("but not what is marked as passing", desk.peek, lambda got: got == ("", None))
    finally:
        native._board = real
        own.releaseGlobally()


def files():
    from PIL import Image

    from jarvis import file_work
    from jarvis.mac import downloads

    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        photo = folder / "photo.jpg"
        Image.effect_noise((2400, 1800), 60).convert("RGB").save(photo, quality=97)
        subprocess.run(["sips", "-s", "format", "heic", str(photo), "--out", str(folder / "iphone.heic")], capture_output=True)
        check("an iPhone's photo and a JPEG into one PDF", lambda: file_work.join([folder / "iphone.heic", photo], folder / "both.pdf"))
        check("that PDF smaller", lambda: file_work.shrink(folder / "both.pdf", folder / "small.pdf", 1_000_000), lambda got: got["size"] <= 1_000_000)
        try:
            import av
        except ImportError:
            check("PyAV, for videos", lambda: False)
        else:
            clip = folder / "clip.mov"
            with av.open(str(clip), "w") as out:
                stream = out.add_stream("libx264", rate=24)
                stream.width, stream.height, stream.pix_fmt, stream.bit_rate = 1280, 720, "yuv420p", 12_000_000
                for n in range(48):
                    out.mux(stream.encode(av.VideoFrame.from_image(Image.effect_noise((1280, 720), 20 + n).convert("RGB"))))
                out.mux(stream.encode())
            check("a video smaller", lambda: file_work.shrink(clip, folder / "clip.mp4", 700_000), lambda got: 0 < got["size"] <= 700_000)
        check("a file nobody has open may be moved", lambda: downloads.available(photo) is None)
        with open(photo, "rb"):
            check("one that is open may not", lambda: _in_use(downloads, photo))


def _in_use(downloads, path) -> bool:
    try:
        downloads.available(path)
    except OSError:
        return True
    return False


def bin_():
    """One small file of its own into the Trash and back, as cleaning up Downloads and undoing that do."""
    from jarvis import downloads_bin
    from jarvis.mac import downloads

    paper = Path(tempfile.mkdtemp(dir=Path.home() / "Library/Caches")) / f"jarvis test {os.getpid()}.txt"
    paper.write_text("Jarvis's own test. It can go.")
    there = check("into the Trash", lambda: downloads.recycle(paper), lambda got: got and not paper.exists())
    check("which is where undo looks", lambda: Path(there).parent == downloads_bin.location(paper.parent))
    check("he may look at it there", lambda: os.lstat(there).st_size)
    check("and hold the Trash meanwhile", lambda: os.close(os.open(Path(there).parent, os.O_DIRECTORY | os.O_NOFOLLOW)) or True)
    check("and back", lambda: os.rename(there, paper) or paper.read_text())
    if paper.exists():
        paper.unlink()
        paper.parent.rmdir()


def hands():
    pc = MacPC()
    d = MacDesktop(pc)
    folder = Path(tempfile.mkdtemp())
    paper = folder / "jarvis paper.txt"
    paper.write_text("")
    subprocess.run(["open", "-a", "TextEdit", str(paper)], check=True)
    ours = lambda: next((w for w in d.windows() if w.title.startswith("jarvis paper")), None)
    w = check("TextEdit opens a file", lambda: wait(ours, 20))
    if not w:
        return
    check("it can be brought to the front", lambda: pc.switch_to("jarvis paper") and wait(lambda: d.front() == w.id))
    said = "Hello, sir. Café, 25 °C, مرحبا 😀\nSecond line."
    check("typing", lambda: (pc.type_text(said), time.sleep(0.5), pc.press("ctrl+s"), wait(lambda: paper.read_text() == said), paper.read_text())[-1], lambda t: t == said)
    desk = MacDesk(pc)
    desk.put_on_clipboard("mine")
    pc.press("ctrl+a")
    time.sleep(0.3)
    check("reading what is highlighted", desk.selected, lambda t: t == said)
    check("the clipboard was put back", desk.copied, lambda t: t == "mine")
    desk.paste("Pasted.")
    check("pasting over it", lambda: (pc.press("ctrl+a"), time.sleep(0.3), desk.selected())[-1], lambda t: t == "Pasted.")
    desk.undo()
    time.sleep(0.3)
    check("undo", lambda: (pc.press("ctrl+a"), time.sleep(0.3), desk.selected())[-1], lambda t: t == said)
    pc.press("cmd+s")

    s = d.screens()[0]
    before = d.snapshot()
    half = (s.work[0], s.work[1], (s.work[0] + s.work[2]) // 2, s.work[3])
    check("moving a window", lambda: (d.place(w.id, half), time.sleep(0.3), ours().rect)[-1], lambda r: all(abs(a - b) <= 12 for a, b in zip(r, half)))
    check("filling the screen", lambda: (d.place(w.id, half, maximise=True), time.sleep(0.3), ours())[-1], lambda x: x.maximised)
    check("minimising", lambda: (d.minimise(w.id), wait(lambda: (x := ours()) and x.minimised))[-1])
    check("putting windows back", lambda: (d.put_back(before), wait(lambda: (x := ours()) and not x.minimised and x.rect == w.rect), ours())[1:], lambda x: x[0])
    check("a picture of the screen", lambda: MacScreen().capture(folder / "s.png", 1600), lambda x: x[0][0] > 300 and x[1][0] > 300)
    check("a picture of the screen in use", lambda: (MacEyes().look(folder / "s.jpg"), (folder / "s.jpg").stat().st_size)[-1], lambda n: n > 5000)
    x, y = (w.rect[0] + w.rect[2]) // 2, (w.rect[1] + w.rect[3]) // 2
    d.use(w.id)
    check("clicking", lambda: (MacScreen().click(x, y, times=2), time.sleep(0.2), MacScreen().pointer())[-1], lambda at: abs(at[0] - x) < 3 and abs(at[1] - y) < 3)
    check("what is under the pointer", lambda: MacScreen().program_at(x, y), lambda e: e == "textedit.exe")
    check("which window is in front", lambda: MacScreen().front_window(), lambda t: t.startswith("jarvis paper"))
    check("closing the window in front", lambda: (pc.close_front(), wait(lambda: not ours()))[-1])
    check("closing an app", lambda: (pc.close("notepad"), wait(lambda: not pc.running("TextEdit")))[-1])

    was = osa("output volume of (get volume settings)")
    if was.isdigit():
        pc.volume("set", 30)
        check("volume", lambda: (pc.volume("up", 10), osa("output volume of (get volume settings)"))[-1], lambda v: abs(int(v) - 40) <= 4)
        pc.volume("set", int(was))
    check("mute and back", lambda: (pc.set_mute(True), osa("output muted of (get volume settings)"), pc.set_mute(False))[1], lambda m: m == "true")
    check("the Bin", pc.recycle_bin)
    check("settings", lambda: (pc.open("wifi settings"), wait(lambda: pc.running("settings"), 20))[-1])
    pc.close("settings")
    subprocess.run(["open", str(folder)])
    time.sleep(2)
    for how in ("target of Finder window 1 as text", "POSIX path of (target of Finder window 1 as alias)", "URL of target of Finder window 1"):
        r = subprocess.run(["osascript", "-e", f'tell application "Finder" to get {how}'], capture_output=True, text=True)
        print("     ", how, "=>", (r.stdout + r.stderr).strip())
    check("Finder's folders", lambda: (subprocess.run(["open", str(folder)]), wait(lambda: folder.resolve() in {Path(p).resolve() for p in d.folders().values()}))[-1])


if __name__ == "__main__":
    look()
    if "--bin" in sys.argv:
        bin_()
    if "--hands" in sys.argv:
        hands()
    print(f"\n{len(failed)} failed: {', '.join(failed)}" if failed else "\nAll right.")
    sys.stdout.flush()
    os._exit(bool(failed))
