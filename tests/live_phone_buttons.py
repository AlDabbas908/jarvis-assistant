"""PYTHONPATH=. python tests/live_phone_buttons.py. Muted, paired pages over a fake private network."""
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_phone import NAME, Card, ask, connected, line


def check(folder):
    p = line(folder)
    p.stage = Card()
    calls, errors, sent = [], [], []
    p.answer = lambda text, sound: calls.append(text)
    try:
        key = connected(p)["Authorization"].split()[1]
        pad = p.let_in(p.new_code(), "iPad")
        origin = f"https://{NAME}:{p.port}"

        def serve(route):
            req = route.request
            if not req.url.startswith(origin + "/") or "/api/near" in req.url:
                return route.abort()
            path = req.url[len(origin):]
            headers = {k.title(): v for k, v in req.headers.items() if k.startswith("x-") or k in ("authorization", "content-type", "origin")}
            status, body, meta = ask(p, req.method, path, req.post_data_buffer, **headers)
            if path == "/api/outbox":
                sent.append(req.post_data_json)
                if len(sent) == 1:
                    return route.abort()
            route.fulfill(status=status, content_type=meta["Content-Type"], body=body)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"), args=["--mute-audio", "--disable-webgl"])

            def page(width, height, token):
                tab = browser.new_page(viewport=dict(width=width, height=height), screen=dict(width=width, height=height),
                                       has_touch=True, is_mobile=True, user_agent="iPhone" if width < 700 else "iPad",
                                       service_workers="block", reduced_motion="reduce")
                tab.on("pageerror", lambda e: errors.append(str(e)))
                tab.route("**/*", serve)
                if token:
                    tab.add_init_script(f"localStorage.setItem('key', {json.dumps(token)});")
                tab.goto(origin)
                return tab

            phone = page(375, 740, key)
            tablet = page(820, 1080, pad)
            unpaired = page(390, 844, "")
            expect(unpaired.locator("#pair")).to_be_visible()
            expect(unpaired.locator("#shortcuts")).to_be_hidden()
            expect(phone.locator("#shortcuts-edit")).to_be_visible()
            phone.locator("#shortcuts-edit").dispatch_event("click")
            expect(phone.locator("#buttons")).to_be_visible()
            for index in range(8):
                phrase = "What time is it?" if index == 0 else f"Open app {index}"
                label = "<b>Time</b>" if index == 0 else f"App {index}"
                phone.evaluate("""([text,label]) => {
                  $('buttons-label').value = label; $('buttons-words').value = text; $('buttons-form').requestSubmit();
                }""", [phrase, label])
                expect(phone.locator("#buttons-list article")).to_have_count(index + 1)
            expect(phone.locator("#buttons-form")).to_be_hidden()
            assert not phone.locator("#shortcuts-row b").count()
            phone.evaluate("document.querySelector('#buttons-list input').value = 'Clock'")
            phone.locator("#buttons-list button").first.dispatch_event("click")
            expect(phone.locator("#shortcuts-row button").first).to_have_text("Clock")
            phone.get_by_role("button", name="Move Clock down").dispatch_event("click")
            expect(phone.locator("#shortcuts-row button").nth(1)).to_have_text("Clock")
            phone.locator("#buttons-done").dispatch_event("click")
            tablet.evaluate("look()")
            for tab in (phone, tablet):
                expect(tab.locator("#shortcuts-row button").nth(1)).to_have_text("Clock")
                assert tab.evaluate("""() => $('shortcuts').getBoundingClientRect().right <= innerWidth &&
                  $('type').getBoundingClientRect().bottom <= innerHeight && $('shortcuts-row').scrollWidth > $('shortcuts-row').clientWidth""")
            tablet.evaluate("""() => {
              const clock = $('shortcuts-row').children[1]; clock.click(); clock.click();
            }""")
            tablet.wait_for_function("!outbox.busy && !outbox.list().length")
            assert calls == ["What time is it?"] and len(sent) == 2 and sent[0]["id"] == sent[1]["id"]
            assert sent[0]["button"] == p.buttons.items[1]["id"]
            phone.locator("#shortcuts-edit").dispatch_event("click")
            phone.get_by_role("button", name="Remove Clock").dispatch_event("click")
            phone.wait_for_function("!outbox.busy && !outbox.list().length")
            assert sent[-1]["remove"] == p.buttons.items[1]["id"]
            assert calls[-1] == "Take that button off" and len(p.buttons.items) == 8
            p.disconnect("iPad")
            tablet.evaluate("look()")
            expect(tablet.locator("#pair")).to_be_visible()
            assert not tablet.locator("#shortcuts-row button").count()
            assert not errors, errors
            browser.close()
    finally:
        p.close()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
