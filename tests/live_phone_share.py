"""Run with python -m pytest tests/live_phone_share.py and Playwright's Chromium or the system one."""
import json
import shutil
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import sync_playwright
from test_phone import NAME, ask, connected, phone  # noqa: F401
from test_phone_share import signed  # noqa: F401

from jarvis import phone_share


@pytest.mark.parametrize("device", ["iPhone 15", "iPad Pro 11"])
def test_share_steps(device, phone, signed):
    key = connected(phone)["Authorization"].split()[1]
    pad = device.startswith("iPad")
    if pad:
        phone.phones[0]["name"] = "iPad"
    host = f"https://{NAME}:{phone.port}"

    def tailscale(route):
        req = route.request
        if not req.url.startswith(host + "/") or urlsplit(req.url).path == "/api/near":
            return route.abort()
        headers = {k: v for k, v in req.headers.items() if k in ("authorization", "origin", "content-type")}
        status, data, fields = ask(phone, req.method, req.url[len(host):], req.post_data_buffer, **{k.title(): v for k, v in headers.items()})
        route.fulfill(status=status, body=data, headers={k: v for k, v in fields.items() if k in ("Content-Type", "Content-Security-Policy")})

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"), args=["--mute-audio"])
        page = browser.new_page(**pw.devices[device], service_workers="block")
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", tailscale)
        page.add_init_script(f"localStorage.setItem('key', {json.dumps(key)});")
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
          write: async items => { window.paste = await (await items[0].getType('text/plain')).text() },
          writeText: async text => { window.paste = text }
        }});""")
        for ready in (False, True):
            signed.write_bytes(b"AEA1 signed" if ready else b"bplist00")
            phone.left("iPad" if pad else "phone")
            page.goto(host)
            page.locator("#setup").wait_for()
            row = page.locator('[data-what="share"]')
            assert row.is_visible() == ready
            assert page.locator('[data-what="watch"]').is_visible() != pad
        row.locator("button").tap()
        page.locator("#share").wait_for()
        assert "Show in Share Sheet" in page.locator("#share").inner_text()
        assert page.locator("#share a").get_attribute("href") == phone_share.NAME
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#share-copy").tap()
        page.get_by_text("Copied.", exact=True).wait_for()
        pasted = json.loads(page.evaluate("window.paste"))
        assert pasted["at"] == host and phone.knows(pasted["key"], button=True)
        page.locator("#share-done").tap()
        page.locator("#setup").wait_for()
        assert not errors
        browser.close()
