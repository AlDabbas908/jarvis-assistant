"""PYTHONPATH=. python tests/live_phone_network.py. Headless Chromium with only a loopback test server."""
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_phone import NAME, Card, ask, connected, line
from jarvis.photo import Photos


def check(folder):
    p = line(folder)
    p.stage, p.photos = Card(), Photos(None)
    calls, attempts, errors, offsets = [], [], [], []

    def answer(text, sound):
        calls.append(text if sound is None else len(sound))
        p.tap("partial", {"text": "half"})
        p.tap("reply", {"text": "Complete answer"})

    p.answer = answer
    try:
        key = connected(p)["Authorization"].split()[1]
        origin = f"https://{NAME}:{p.port}"

        def serve(route):
            req = route.request
            if not req.url.startswith(origin + "/") or "/api/near" in req.url:
                return route.abort()
            path = req.url[len(origin):]
            headers = {k.title(): v for k, v in req.headers.items() if k.startswith("x-") or k in ("authorization", "content-type", "origin")}
            status, body, meta = ask(p, req.method, path, req.post_data_buffer, **headers)
            if path == "/api/outbox":
                attempts.append(req.post_data_json)
                if len(attempts) == 1:
                    return route.abort()  # actually done, but even the headers were lost
                if len(attempts) == 2:
                    return route.fulfill(status=200, content_type="text/html", body="<p>Sign in</p>")
                if len(attempts) == 3:
                    body = body.splitlines(keepends=True)[0] + b'{"sa'
                if len(attempts) == 4:
                    body = b'{"request":"wrong","done":true,"part":2}\n'
            if path == "/api/piece":
                offsets.append(int(headers["X-Offset"]))
                if len(offsets) == 2:
                    return route.abort()
            return route.fulfill(status=status, body=body, content_type=meta["Content-Type"])

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"), args=["--mute-audio", "--disable-webgl"])
            tab = browser.new_page(**pw.devices["iPhone 15"], service_workers="block", reduced_motion="reduce")
            tab.on("pageerror", lambda e: errors.append(str(e)))
            tab.route("**/*", serve)
            tab.add_init_script(f"localStorage.setItem('key', {json.dumps(key)});")
            tab.goto(origin)
            tab.wait_for_function("day.met && outbox.prefix")
            tab.evaluate("""() => {
              const real = window.fetch;
              window.fetch = async (url, options) => {
                if (url === '/api/outbox') {
                  if (window.blocked) throw Error('Tailscale waking up');
                  if (!window.slow) { window.slow = true; await new Promise(r => setTimeout(r, 3600)); }
                }
                return real(url, options);
              };
              outbox.keep('What time is it?');
            }""")
            expect(tab.locator("#outbox")).to_contain_text("Still sending")
            expect(tab.locator("#said")).to_contain_text("Complete answer", timeout=20000)
            expect(tab.locator("#outbox")).to_be_hidden()
            assert len({a["id"] for a in attempts}) == 1 and calls == ["What time is it?"]
            assert [a["after"] for a in attempts] == [0, 0, 0, 1, 1]
            assert tab.locator("#said .him").count() == 1

            # A minute while the phone was locked, then network changes in both directions.
            tab.evaluate("""() => {
              window.blocked = true; outbox.keep("weather");
              for (const job of outbox.active.values()) job.last -= 60000;
            }""")
            expect(tab.locator("#outbox")).to_contain_text("No connection")
            tab.evaluate("window.blocked = false; document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('online'))")
            expect(tab.locator("#outbox")).to_be_hidden()
            assert calls[-1] == "weather"
            tab.evaluate("window.blocked = true; outbox.keep('What day is it?')")
            tab.locator("#outbox button").dispatch_event("click")
            tab.evaluate("window.blocked = false; window.dispatchEvent(new Event('online'))")
            expect(tab.locator("#outbox")).to_be_hidden()
            tab.evaluate("ask(new ArrayBuffer(320000), 'voice')")
            assert offsets == [0, 131072, 131072, 262144] and calls[-1] == 160000
            tab.evaluate("""() => {
              const c = document.createElement("canvas"); c.width = c.height = 512;
              const ctx = c.getContext("2d"), pic = ctx.createImageData(512, 512);
              for(let i=0; i<pic.data.length; i+=65536) crypto.getRandomValues(pic.data.subarray(i, i+65536));
              ctx.putImageData(pic, 0, 0);
              return ask({text: "Photo test", photo: c.toDataURL("image/jpeg").split(",")[1]}, "typed");
            }""")
            assert len(offsets) >= 6 and calls == ["What time is it?", "weather", 160000, "Photo test"]
            assert not p.outbox.uploads and not errors, errors
            browser.close()
    finally:
        p.close()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
