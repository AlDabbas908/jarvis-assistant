"""How long a question about a photo takes, on ChatGPT alone and on Claude alone, with a made-up page of homework:

    python tests/live_photo_times.py            both, whichever is signed in on this computer
    python tests/live_photo_times.py chatgpt    only that one

It costs four questions of each plan. What the phone and the way to it add is in the log of a real one ("phone_photo")."""
import io
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from PIL import Image, ImageDraw  # noqa: E402

from jarvis.config import load_config  # noqa: E402
from jarvis.photo import about_photo, make_photos, quick, smaller  # noqa: E402

LINES = ["Question 3", "a) 3x + 4 = 19", "   3x = 15", "   x = 5", "b) 2(y - 3) = 14", "   2y - 3 = 14", "   2y = 17", "   y = 8.5"]


def page() -> bytes:
    img = Image.new("RGB", (1500, 2000), (238, 234, 224))
    for i, text in enumerate(LINES):
        ImageDraw.Draw(img).text((120, 150 + i * 150), text, fill=(30, 30, 90), font_size=80)
    out = io.BytesIO()
    img.save(out, "JPEG")
    return smaller(out.getvalue())


def main(only: str = ""):
    cfg = load_config()
    route = make_photos(cfg).route
    with tempfile.TemporaryDirectory() as folder:
        photo = Path(folder) / "photo 1.jpg"
        photo.write_bytes(page())
        services = {}
        if only != "claude":
            from jarvis.codex_server import CodexServer

            services["chatgpt"] = CodexServer(workdir=Path(folder)), route.model, {"service_tier": "fast"} if route.fast else {}
            services["chatgpt"][0]._get()  # as it is when he has been on for a while
        if only != "chatgpt":
            from jarvis.claude_backend import ClaudeCode

            services["claude"] = ClaudeCode(workdir=Path(folder)), route.claude_model, {}
        for name, (ask, model, more) in services.items():
            for question in ("What does this say?", "Did I get this right?"):
                for effort in ("low", "medium"):
                    began, first = time.monotonic(), []
                    try:
                        said = ask(about_photo(question), model=model, effort=effort, sandbox="read-only", images=[photo],
                                   on_text=lambda piece: first or first.append(time.monotonic() - began), **more)
                    except Exception as e:
                        print(f"{name}: {e.__class__.__name__}: {str(e)[:160]}")
                        break
                    used = "low" if quick(question) else "medium"
                    print(f"{name} {effort:6} {question:24} first words {first[0] if first else 0:5.1f} s, all {time.monotonic() - began:5.1f} s"
                          f"{'  <- as he asks it' if effort == used else ''}  {said[:90]!r}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
