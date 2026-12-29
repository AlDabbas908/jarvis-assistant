"""The public site's five canned examples run without the assistant, locally and on a narrow screen."""
import functools
import http.server
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from test_messages import CHROME
from test_welcome import until

from jarvis.own_chrome import OwnChrome

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site" if (ROOT / "site").is_dir() else ROOT / "tools/public/overlay/site"
NODE = shutil.which("node")
SCENES = ["confirm", "table", "chart", "board", "ticks"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not NODE:
        pytest.skip("building the website needs Node")
    folder = tmp_path_factory.mktemp("website")
    site = shutil.copytree(SITE, folder / "site")
    # The same inputs as fill.sh on systems without a shell.
    files = re.findall(r"jarvis/\S+", (site / "fill.sh").read_text("utf-8"))
    for name in files:
        shutil.copyfile(ROOT / name, site / Path(name).name)
    hud = folder / "jarvis/hud/static"
    hud.mkdir(parents=True)
    for file in ("demo.js", "board.js", "markdown.js", "panels.js", "hud.css"):
        shutil.copyfile(ROOT / "jarvis/hud/static" / file, hud / file)
    subprocess.run([NODE, "site/screens.cjs"], cwd=folder, check=True, timeout=30)
    return site


def test_only_the_five_examples_are_built(built):
    code = (built / "screens.js").read_text("utf-8")
    assert all(s not in code.lower() for s in ("ultron", ".mp4", "/api/", "fetch(", "https://", "<script", "getusermedia"))
    cards = json.loads(code.split("export const screens = ")[1].split(";\n")[0])
    requests = re.findall(r'<button [^>]*data-scene="(\S+?)"[^>]*>(.*?)</button>', (built / "index.html").read_text("utf-8"))
    assert list(cards) == [name for name, _ in requests] == SCENES
    for name, request in requests:
        assert request.replace("’", "'") == cards[name]["request"]
        assert cards[name]["answer"] and cards[name]["html"]
    assert "Shall I send it?" in cards["confirm"]["answer"]
    assert '<svg class="board"' in cards["board"]["html"]


def test_first_evening_is_for_the_released_version():
    page = (SITE / "first-evening.html").read_text("utf-8")
    for word in ("1.4.2", "Jarvis-Setup.exe", "macOS 13", "index.html#mac", "ChatGPT or Claude", "Tailscale",
                 "connect my phone", "ten minutes", "What can you do?", "Use the invitation I copied"):
        assert word in page
    assert "Paste it here" not in page and "<script" not in page


@pytest.mark.skipif(not CHROME, reason="needs headless Chrome")
def test_five_keyboard_buttons_and_no_requests_except_static_files(built, tmp_path):
    seen = []

    class Local(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            seen.append((self.command, self.path))

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Local, directory=str(built)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        with OwnChrome(tmp_path / "chrome", chrome=CHROME, flags=["--no-sandbox", "--disable-background-networking", "--disable-webgl"]).page() as page:
            page.call("Emulation.setEmulatedMedia", features=[dict(name="prefers-reduced-motion", value="reduce")])
            page.go(url + "index.html#try")
            page.eval("document.fonts.ready.then(() => true)")
            assert page.eval("document.querySelectorAll('#try button').length") == 5
            assert "Nothing is sent" in page.eval("document.querySelector('#try').innerText")
            assert not any(path.endswith((".mp3", ".mp4", "screens.js")) for _, path in seen)
            assert not page.eval("document.querySelector('video').currentSrc")
            for width in (320, 1280):
                page.call("Emulation.setDeviceMetricsOverride", width=width, height=800, deviceScaleFactor=1, mobile=width == 320)
                for i, name in enumerate(SCENES):
                    # Native buttons in a muted, headless test tab. No system input.
                    page.eval(f"document.querySelector('[data-scene={name}]').focus()")
                    assert page.eval("document.activeElement.matches('button:enabled') && document.activeElement.tabIndex === 0")
                    key, number = ("Enter", 13) if i % 2 else (" ", 32)
                    for action in ("keyDown", "keyUp"):
                        page.call("Input.dispatchKeyEvent", type=action, key=key, windowsVirtualKeyCode=number, text=key if number == 32 else "\r")
                    until(lambda: page.eval("document.activeElement.matches('[aria-pressed=true]') && !document.querySelector('.try .answer').textContent.includes('Loading')"))
                    assert page.eval("document.querySelectorAll('#try [aria-pressed=true]').length") == 1
                    assert page.eval("document.activeElement.getBoundingClientRect().top >= document.querySelector('header').getBoundingClientRect().bottom")
                    assert page.eval("document.querySelector('#panel').shadowRoot.querySelector('.panel h2').textContent")
                    assert page.eval("document.querySelector('#example').scrollWidth <= document.querySelector('#example').clientWidth")
            assert page.eval("Array.from(document.querySelector('#panel').shadowRoot.querySelectorAll('button')).every(b => b.disabled)")
            assert [p for _, p in seen].count("/screens.js") == 1
            assert all(method == "GET" and (built / path.lstrip("/")).is_file() and not path.endswith((".mp3", ".mp4")) for method, path in seen)
            assert page.eval("performance.getEntriesByType('resource').every(e => new URL(e.name).origin === location.origin)")
            page.go(url + "first-evening.html")
            assert page.eval("document.querySelectorAll('.evening section').length") == 3
    finally:
        server.shutdown()
        server.server_close()


def test_examples_forbid_submissions_and_external_connections():
    for name in ("index.html", "first-evening.html"):
        page = (SITE / name).read_text("utf-8")
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)[1]
        for rule in ("default-src 'self'", "form-action 'none'", "connect-src 'none'"):
            assert rule in policy.split("; ")


@pytest.mark.skipif(not NODE, reason="needs Node")
def test_stalled_example_times_out():
    code = (SITE / "page.js").read_text("utf-8")
    load = code[code.index("async function loadExample"):code.index("  let selected;")]
    subprocess.run([NODE, "-e", load + """
const assert = require('node:assert');
assert.rejects(loadExample(new Promise(() => {}), .01), /timed out/);
"""], timeout=5, check=True)
