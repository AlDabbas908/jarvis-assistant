"""Run with PYTHONPATH=. python tests/live_phone_places.py and Playwright. No Apple account, device or clipboard."""
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from test_phone import NAME, Card, ask, connected, line
from test_phone_places import Automation, make_shortcut

from jarvis import phone_places


def check(folder):
    p = line(folder)
    p.stage = Card()
    try:
        page_key = connected(p)["Authorization"].split()[1]
        origin = f"https://{NAME}:{p.port}"
        signed = folder / "places.shortcut"

        def serve(route):
            # Stand in for Tailscale. Only the local test server can receive requests.
            req = route.request
            if not req.url.startswith(origin + "/") or "/api/near" in req.url:
                return route.abort()
            code, body, headers = ask(p, req.method, req.url[len(origin):], req.post_data_buffer,
                                      Authorization=req.headers.get("authorization"), Origin=req.headers.get("origin"))
            route.fulfill(status=code, headers=dict(headers.items()), body=body)

        with patch.object(phone_places, "FILE", signed), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"), args=["--mute-audio", "--disable-webgl"])
            context = browser.new_context(**pw.devices["iPhone 15"], service_workers="block", reduced_motion="reduce")
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", serve)
            page.add_init_script(f"localStorage.setItem('key', {json.dumps(page_key)});" + """
                Object.defineProperty(navigator, 'clipboard', { value: {writeText: async s => { window.copied = s; }} });
                window.ClipboardItem = undefined;
            """)
            page.goto(origin)
            page.locator("#left").wait_for()
            page.locator("#left").dispatch_event("click")
            row = page.locator('[data-what="place"] button')
            expect(row).to_have_count(0)
            signed.write_bytes(b"AEA1 stand-in")
            page.reload()
            page.locator("#left").wait_for()
            page.locator("#left").dispatch_event("click")
            row.dispatch_event("click")
            expect(page.locator("#place")).to_be_visible()
            expect(page.locator("#place")).to_contain_text("Ask Before Running")
            page.locator("#place-copy").dispatch_event("click")
            expect(page.locator("#place-copied")).to_have_text("Copied.")
            pasted = page.evaluate("window.copied")
            for word in ("home", "school", "left home", "car"):
                page.select_option("#place-word", word)
                expect(page.locator("#place-label")).to_have_text(word)
                link = urlsplit(page.get_by_role("link", name="Try it").get_attribute("href"))
                assert (link.scheme, link.netloc) == ("shortcuts", "run-shortcut")
                assert parse_qs(link.query) == {"name": ["Tell Jarvis where I am"], "input": ["text"], "text": [word]}
                # Stand in for iOS handling the deep link and returning to the page.
                device = Automation(p, pasted, [], make_shortcut.build_places)
                device.word = word
                device.run()
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                expect(page.locator("#place-result")).to_contain_text(word)
                assert page.locator("#place").evaluate("el => el.scrollWidth <= el.clientWidth")
            page.locator("#place-done").dispatch_event("click")
            expect(page.locator("#setup")).to_be_visible()
            # The spoken setup request opens the steps directly and preselects the right word.
            assert p.places.steps()
            page.reload()
            expect(page.locator("#place")).to_be_visible()
            expect(page.locator("#place-word")).to_have_value("home")
            assert not errors, errors
            browser.close()
    finally:
        p.close()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
    print("iPhone 15 places setup passed")
