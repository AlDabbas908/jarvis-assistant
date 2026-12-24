"""Reading pages with the real Chrome: python tests/live_pages.py [address ...]

With no address it serves a few pages of its own, built the way shops build theirs. With addresses, it looks once at each, as
"tell me when this drops below ..." would, and prints what it made of it."""
import http.server
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jarvis.own_chrome import OwnChrome
from jarvis.page_look import Looker, Trouble, public

SCRIPTED = """<title>Red Shoes - Shop</title><nav><b style="font-size:60px">$1.00</b></nav><main id=m></main><script>setTimeout(() => m.innerHTML = `%s`, 1500)</script>"""
FILL = "<p>%s</p>" % ("These shoes are for running in any weather. " * 12)
# what shops put under the thing itself
ROW = "<ul>" + "".join(f'<li class="card"><b style="font-size:40px">${n}.39</b><button>Add to cart</button></li>' for n in (78, 68, 58)) + "</ul>"
PAGES = {
    "/crossed-out": (SCRIPTED % f'<h1>Red Shoes</h1><del style="font-size:40px">JOD 80.00</del> <span style="font-size:32px"><span>JOD</span> <span>49.990</span></span><p>Delivery 3 JOD</p><button>Add to cart</button>{FILL}', (49.99, "JOD", True)),
    "/sold-out": (SCRIPTED % f'<h1>Coldplay</h1><b style="font-size:20px">AED 350</b><button disabled>Buy tickets</button><p>Sold out</p>{FILL}', (350, "AED", False)),
    "/soon": (SCRIPTED % f'<h1>Coldplay</h1><p>Tickets go on sale on Friday at 10</p>{FILL}', (None, "", False)),
    "/arabic": (SCRIPTED % f'<h1>حذاء</h1><b style="font-size:30px">45 دينار</b><button>أضف إلى السلة</button>{FILL}', (45, "JOD", True)),
    "/pieces": (SCRIPTED % f'<h1>Console</h1><div style="font-size:28px"><span>$910<i style="display:block">.</i></span><span>00</span></div>{ROW}<p>Only 1 left in stock - order soon.</p>{FILL}', (910, "USD", True)),
    "/others": (SCRIPTED % f"<h1>Console</h1><p>Currently unavailable.</p>{ROW}{FILL}", (None, "", False)),
    "/shelf": (SCRIPTED % f'<h1>A Light</h1><p style="font-size:26px">£51.77</p><p>In stock (22 available)</p>{FILL}', (51.77, "GBP", True)),
    "/identity": (SCRIPTED % "<h1>Let's Get Your Identity Verified</h1>" + f'<div style="display:none">{FILL * 9}</div>', "blocked"),
    "/none": (SCRIPTED % f"<h1>News</h1>{FILL}", (None, "", None)),
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path, ("", 0))[0].encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main():
    folder = Path(tempfile.mkdtemp())
    chrome = OwnChrome(folder / "pages-chrome", flags=("--no-sandbox",) if sys.platform == "linux" else ())
    own = not sys.argv[1:]
    look = Looker(chrome, check=(lambda url: url) if own else public)
    wrong = 0
    try:
        if own:
            import jarvis.page_look as p

            p.BETWEEN = 0
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        for at in [f"http://127.0.0.1:{server.server_port}{p}" for p in PAGES] if own else sys.argv[1:]:
            for wants in ("price", "buy") if own else ("price",):
                try:
                    s = look.look(at, wants)
                    got = (s.price, s.currency, s.buy)
                    print(f"{at} [{wants}]: {s.title!r} {got} {s.how}, {sum(map(len, s.lines))} letters")
                except Trouble as e:
                    got = e.why
                    print(f"{at}: {e.why}")
                wrong += own and got != PAGES["/" + at.rsplit("/", 1)[1]][1]
    finally:
        chrome.let_go()
        shutil.rmtree(folder, ignore_errors=True)
    print("All as it should be." if own and not wrong else f"{wrong} wrong" if own else "")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
