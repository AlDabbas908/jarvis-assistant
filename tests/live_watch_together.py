"""Whether Windows' media controls really move a video in a browser (watch_players.py). Run on the PC: python tests/live_watch_together.py [chrome|edge]

It makes a small video with a hum too soft to hear, opens it in a browser window of its own with an empty profile, out of the way of the user's, and stops, starts and
moves it through Windows. Nothing goes on the internet, no key is pressed, and it all goes again after about half a minute."""
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jarvis.watch_players import Controls, OwnPlayer, video  # noqa: E402

NAME = "Jarvis tries watching together"
WHERE = {"chrome": r"Google\Chrome\Application\chrome.exe", "edge": r"Microsoft\Edge\Application\msedge.exe"}


def film(path: Path, seconds: int = 120):
    import av
    import numpy as np

    with av.open(str(path), "w") as out:
        v, a = out.add_stream("libx264", rate=5), out.add_stream("aac", rate=48000)
        v.width, v.height, v.pix_fmt = 320, 180, "yuv420p"
        a.layout = "mono"
        for i in range(seconds * 5):
            f = av.VideoFrame.from_ndarray(np.full((180, 320, 3), i % 200, np.uint8), "rgb24")
            out.mux(v.encode(f))
        out.mux(v.encode())
        for i in range(seconds * 48000 // 1024):
            t = (np.arange(1024) + i * 1024) / 48000
            f = av.AudioFrame.from_ndarray((np.sin(t * 2 * np.pi * 50) * 0.0004).astype(np.float32)[None], "fltp", "mono")
            f.sample_rate, f.pts = 48000, i * 1024
            out.mux(a.encode(f))
        out.mux(a.encode())


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "chrome"
    exe = next((p for root in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if (p := Path(os.environ.get(root, "")) / WHERE[which]).is_file()), None)
    if not exe:
        sys.exit(f"{which} isn't here")
    folder, failed = Path(tempfile.mkdtemp(prefix="jarvis-watching-")), []
    film(folder / "film.mp4")
    (folder / "index.html").write_text(f"<title>{NAME}</title><video src=film.mp4 autoplay controls></video><script>navigator.mediaSession.metadata=new MediaMetadata({{title:'{NAME}'}})</script>", encoding="utf-8")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = subprocess.Popen([str(exe), f"--user-data-dir={folder / 'profile'}", "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required", "--window-position=-3000,-3000", "--window-size=400,300",
                                "--disable-backgrounding-occluded-windows", f"--app=http://127.0.0.1:{server.server_port}/"])
    controls = None

    def soon(what: str, sure, seconds=6):
        began = time.monotonic()
        while time.monotonic() - began < seconds:
            if sure(p.read()):
                print(f"  ok   {what}, after {time.monotonic() - began:.1f} s")
                return
            time.sleep(0.05)
        failed.append(what)
        print(f"  NOT  {what}: {p.read()}")
    try:
        time.sleep(5)
        began = time.monotonic()
        controls = Controls()
        controls.look()
        print(f"Windows answered after {time.monotonic() - began:.1f} s")
        seen = None
        for _ in range(40):
            seen = next((s for r in controls.rows if r["title"] == NAME and (s := video([r]))), None)
            if seen:
                break
            time.sleep(0.25)
        if not seen:
            sys.exit(f"The video isn't among {len(controls.rows)} players, or doesn't say how long it is")
        print(f"{which}: {seen.app!r}, at {seen.at}, running: {seen.on}")
        p = OwnPlayer(controls, seen)
        soon("it runs", lambda r: r and r.on)
        a = p.read()
        time.sleep(3)
        b = p.read()
        print(f"  in {b.when - a.when:.2f} s it moved {b.at - a.at:.2f} s")
        p.pause()
        soon("pause", lambda r: r and not r.on)
        p.go(60, False)
        soon("moved while it stands still", lambda r: r and not r.on and abs(r.at - 60) < 1)
        p.play()
        soon("play", lambda r: r and r.on)
        p.go(20, True)
        soon("moved while it runs", lambda r: r and r.on and 20 <= r.at < 24)
    finally:
        if controls:
            controls.close()
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
        server.shutdown()
        time.sleep(2)
        shutil.rmtree(folder, ignore_errors=True)
    print("All of it works." if not failed else f"Not: {', '.join(failed)}")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
