"""Drive polling and the timers of a loopback page together, without changing the process clock."""
import json
import time
from contextlib import contextmanager

from jarvis.own_chrome import OwnChrome


class BrowserClock:
    def __init__(self):
        self.start = time.time()
        self.elapsed = 0.0

    def time(self):
        return self.start + self.elapsed

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        # Let Chrome run the site's own timers, waiting for network requests as it goes.
        self.tab.call("Emulation.setVirtualTimePolicy", policy="pauseIfNetworkFetchesPending", budget=seconds * 1000)
        while json.loads(self.tab.ws.recv()).get("method") != "Emulation.virtualTimeBudgetExpired":
            pass
        self.elapsed += seconds


class TimedChrome(OwnChrome):
    def __init__(self, folder, chrome, clock, *, reuse=False):
        super().__init__(folder, chrome=chrome, flags=["--no-sandbox", "--disable-background-networking"])
        self.clock, self.reuse = clock, reuse

    @contextmanager
    def page(self, **options):
        if self.reuse:
            options["keep"] = "loopback"
        with super().page(**options) as page:
            self.clock.tab = page
            call = page.call

            def timed(method, **params):
                result = call(method, **params)
                if method == "Page.navigate":
                    # The previous budget paused the renderer. Let the new document load.
                    self.clock.sleep(0.05)
                return result

            page.call = timed
            try:
                yield page
                if self.reuse:
                    # Keep only this test's browser and storage, never the previous document.
                    page.call("Page.navigate", url="about:blank")
                    page.keep = True
            finally:
                page.call = call
