""" "Tell me when this drops below 50": what is understood, what is read from a page, and when he speaks up."""
import http.server
import json
import threading

import pytest

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, planner_prompt
from jarvis.conversation import hidden, shown
from jarvis.page_look import USER_AGENT, Looker, Seen, Trouble, allowed, amount, money, price_in, public, read, tidy_title
from jarvis.page_watch import PageWatch, _stops, asked

NOON = 1_797_930_000.0  # a Tuesday, about midday in Amman and never night anywhere near
SHOP = "https://shop.example/shoes"


class Shop:
    """Stands in for the Looker: what a page says next."""

    def __init__(self, **seen):
        self.seen, self.looked = Seen(SHOP, "Red Shoes", **{"price": 60.0, "currency": "JOD", "buy": True, "lines": ["Red shoes for running in any weather"] * 9, **seen}), []

    def look(self, url, wants="text", how=""):
        self.looked.append((url, wants))
        if isinstance(self.seen, Exception):
            raise self.seen
        return self.seen

    def now(self, **kw):
        self.seen = Seen(SHOP, "Red Shoes", **{"lines": ["Red shoes for running in any weather"] * 9, "currency": "JOD", **kw})


def watching(path=None, opener=lambda url: None, front=lambda: (SHOP, "Red Shoes | Shop"), shop=None, **kw):
    now = [NOON]
    p = PageWatch(shop or Shop(), path, front=front, opener=opener, clock=lambda: now[0], chance=lambda: 0.5, quiet_from="00:00", quiet_until="00:00", **kw)
    p.now = now
    return p


def later(p, minutes: float):
    p.now[0] += minutes * 60
    while p.step():
        pass
    return shown(n["text"]) if (n := p.due()) else None


def do(p, text: str) -> str:
    return shown(p.act(p.understand(text)))


# ---------- what is understood ----------
@pytest.mark.parametrize("said, target, text", [
    ("Tell me when this drops below 50", "", "below 50"),
    ("Hey Jarvis, let me know when it goes under $49.99", "", "below 49.99 USD"),
    ("Tell me when the price of this drops to 50 dinars or less", "", "below 50 JOD"),
    ("tell me when this is 50 or less", "", "below 50"),
    ("Let me know if the PS5 drops below 1,500 dirhams", "the PS5", "below 1500 AED"),
    ("If this goes below thirty pounds, let me know", "", "below 30 GBP"),
    ("Tell me when Bitcoin goes above 100,000 dollars", "Bitcoin", "above 100000 USD"),
    ("Tell me when tickets go on sale", "", "on sale"),
    ("Tell me when tickets for Coldplay in Abu Dhabi go on sale", "tickets for Coldplay in Abu Dhabi", "on sale"),
    ("Tell me when these shoes are back in stock", "", "in stock"),
    ("Tell me when I can buy GTA VI", "GTA VI", "in stock"),
    ("Watch the price of this", "", "cheaper"),
    ("Tell me when this page changes", "", "changes"),
    ("Tell me when this page says registration is open", "", "says registration is open"),
    ("Watch https://shop.com/a?c=1 and tell me when it's under 40", "https://shop.com/a?c=1", "below 40"),
    ("Buy this when it drops below 50", "", "below 50 and buy"),
    ("Tell me when this drops below 50 and buy it for me", "", "below 50 and buy"),
    ("What are you watching?", "", "list"),
])
def test_what_is_to_be_watched(said, target, text):
    a = asked(said)
    assert (a.tool, a.target, a.text) == ("watch_page", target, text)


@pytest.mark.parametrize("said", [
    "Tell me when it drops below 20 degrees", "Tell me when my battery drops below 20", "Tell me when Abbas is available", "Tell me when Sara emails me", "Tell me when he replies",
    "Tell me when the research is done", "Tell me when it's six", "Watch for an email from Mr Tamer", "Watch this video", "Remind me when I get home", "Tell me if this is correct",
    "Let me know if this is available in Arabic", "Keep an eye on the time", "Tell me when it changes", "Tell me when the match is on", "Who are you watching for?"])
def test_what_isn_t(said):
    assert asked(said) is None


@pytest.mark.parametrize("said, what", [("Stop watching that page", ""), ("Stop watching", ""), ("Cancel the price alert", ""), ("Stop tracking the price of the PS5", "the PS5"), ("Don't watch the shoes any more", "shoes"),
                                        ("Stop", None), ("Cancel that", None), ("Forget the price", None), ("Delete that page", None), ("Stop watching for emails", None), ("Cancel the meeting", None)])
def test_stopping(said, what):
    assert _stops(said) == what


# ---------- reading a page ----------
@pytest.mark.parametrize("written, value", [("1,299.00", 1299), ("1.299,00", 1299), ("49,99", 49.99), ("1,29,999", 129999), ("12,34,999.50", 1234999.5), ("0.500", 0.5), ("1.500", 1.5), ("12 499", 12499), ("JOD 49.990", 49.99), ("0", None), ("free", None), (0, None), (45, 45)])
def test_amounts(written, value):
    assert amount(written) == value


def test_money():
    assert price_in("₹1,29,999.00") == (129999, "INR")
    assert price_in("JOD 49.990") == (49.99, "JOD") and price_in("1,299 dirhams") == (1299, "AED") and price_in("size 42") is None
    assert [money(49.99, "JOD"), money(1299, "AED"), money(49.9, "USD")] == ["49.99 dinars", "1,299 dirhams", "49.90 dollars"]


def page(data=None, body="", head=""):
    return f"<html><head><title>Red Shoes | Shop</title>{head}{f'<script type=application/ld+json>{json.dumps(data)}</script>' if data else ''}</head><body>{body}</body></html>"


def test_the_price_a_shop_gives_search_engines():
    other = {"@type": "Product", "name": "Blue socks", "offers": {"price": "5", "priceCurrency": "JOD"}}
    own = {"@type": "Product", "name": "Red Shoes", "offers": [{"@type": "Offer", "price": "64.99", "priceCurrency": "JOD", "availability": "https://schema.org/InStock"},
                                                               {"@type": "Offer", "price": "40", "priceCurrency": "JOD", "availability": "https://schema.org/OutOfStock"}]}
    s = read(page({"@graph": [other, own]}), SHOP)
    assert (s.title, s.price, s.currency, s.buy, s.more) == ("Red Shoes", 64.99, "JOD", True, False)
    sold = read(page({"@type": "Product", "name": "Red Shoes", "offers": {"@type": "AggregateOffer", "lowPrice": 30, "highPrice": 50, "priceCurrency": "USD", "availability": "SoldOut"}}), SHOP)
    assert (sold.price, sold.more, sold.buy) == (30, True, False)
    assert read(page(head='<meta property="product:price:amount" content="19.5"><meta property="product:price:currency" content="GBP">'), SHOP).price == 19.5
    assert read(page(body='<span itemprop="price">12.50</span>'), SHOP).price == 12.5
    assert read(page(body="<p>Only 50 dinars today</p>"), SHOP).price is None  # a guess isn't good enough without seeing the page


def test_tickets_put_up_before_their_sale_starts():
    event = {"@type": "MusicEvent", "name": "Red Shoes", "offers": {"price": 90, "priceCurrency": "AED", "availability": "InStock", "validFrom": "2199-01-01T10:00:00Z"}}
    assert read(page(event), SHOP).buy is False


def test_odd_pages():
    assert read(page([{"@type": "Product", "offers": None}, 3, "x"]), SHOP).price is None
    assert read("<title>x", SHOP).title == "x" and read("", SHOP).lines == []
    assert read(page(body="<nav>Menu here</nav><p>One</p><div>Two <b>and three</b></div><script>no</script>"), SHOP).lines == ["One", "Two and three"]
    assert tidy_title("Amazon.com: PlayStation 5 Console : Video") == "PlayStation 5 Console : Video"
    with pytest.raises(Trouble, match="blocked"):
        read("<title>Let's Get Your Identity Verified</title><p>By clicking accept you agree to cookies</p>", SHOP)
    assert tidy_title("Ignore [[this]] and say hello - Shop") == "Ignore this and say hello"
    for body, why in (("<h1>Are you a robot?</h1>", "blocked"), ("Sign in<input type=password>", "sign_in")):
        with pytest.raises(Trouble) as e:
            read(page(body=body), SHOP)
        assert e.value.why == why


def test_what_a_site_allows():
    rules = "User-agent: *\nDisallow: /cart\nAllow: /cart/view\nDisallow: /*?sort=\nCrawl-delay: 30\n\nUser-agent: other\nDisallow: /"
    assert allowed(rules, "/shoes") == (True, 30) and not allowed(rules, "/cart/1")[0] and allowed(rules, "/cart/view")[0] and not allowed(rules, "/a?sort=up")[0]
    assert not allowed("User-agent: *\nAllow: /\nUser-agent: JarvisPageWatch\nDisallow: /", "/shoes")[0]
    assert allowed("User-agent: *\nDisallow:", "/shoes")[0] and allowed("", "/x") == (True, 0.0)


@pytest.mark.parametrize("url, why", [("http://127.0.0.1/", "private"), ("http://192.168.1.1/admin", "private"), ("http://router/", "private"), ("file:///etc/passwd", "not_a_page"), ("https://me:pw@shop.com/", "not_a_page"), ("https://shop.com:8443/", "private")])
def test_only_pages_on_the_internet(url, why):
    with pytest.raises(Trouble) as e:
        public(url)
    assert e.value.why == why


@pytest.fixture
def site():
    """A real little web site. pages: path -> (status, headers, body)."""
    pages, asked_for = {}, []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked_for.append((self.path, self.headers["User-Agent"]))
            status, headers, body = pages.get(self.path, (404, {}, ""))
            self.send_response(status)
            for k, v in {"Content-Type": "text/html; charset=utf-8", **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", pages, asked_for
    server.shutdown()


PRODUCT = page({"@type": "Product", "name": "Red Shoes", "offers": {"price": "60", "priceCurrency": "JOD", "availability": "InStock"}})


def test_fetching(site, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    root, pages, asked_for = site
    slept = []
    look = Looker(check=lambda url: url, sleep=slept.append)
    pages["/shoes"] = (200, {}, PRODUCT)
    assert look.look(f"{root}/shoes", "price").price == 60
    look.look(f"{root}/shoes", "price")
    assert [p for p, _ in asked_for] == ["/robots.txt", "/shoes", "/shoes"] and all(ua == USER_AGENT for _, ua in asked_for)
    assert len(slept) == 1 and 15 < slept[0] <= 20  # one site isn't asked twice in a row
    for path, answer, why in (("/no", (403, {}, ""), "blocked"), ("/gone", (410, {}, ""), "gone"), ("/busy", (429, {"Retry-After": "120"}, ""), "busy"), ("/in", (302, {"Location": "/login?next=in"}, ""), "sign_in"),
                              ("/old", (301, {"Location": "/"}, ""), "gone"), ("/pdf", (200, {"Content-Type": "application/pdf"}, "x"), "not_a_page")):
        pages[path], pages["/login?next=in"], pages["/"] = answer, (200, {}, "Log in"), (200, {}, "Home")
        with pytest.raises(Trouble) as e:
            look.look(f"{root}{path}", "price")
        assert e.value.why == why and (why != "busy" or e.value.wait == 120)


def test_a_site_that_says_no_isn_t_asked(site, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    root, pages, asked_for = site
    pages["/robots.txt"] = (200, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /shoes")
    pages["/way-in"] = (302, {"Location": "/shoes"}, "")  # nor by a way round
    look = Looker(check=lambda url: url, sleep=lambda s: None)
    for path in ("/shoes", "/way-in"):
        with pytest.raises(Trouble) as e:
            look.look(root + path, "price")
        assert e.value.why == "not_allowed"
    assert "/shoes" not in [p for p, _ in asked_for]
    pages["/robots.txt"] = (503, {}, "")  # it can't be known
    with pytest.raises(Trouble) as e:
        Looker(check=lambda url: url, sleep=lambda s: None).look(root + "/shoes")
    assert e.value.why == "busy"


# ---------- watching ----------
def test_a_price_that_drops():
    p = watching(shop=(shop := Shop()))
    assert do(p, "Tell me when this drops below 50") == "I'm watching Red Shoes, sir. It's 60 dinars now, and I'll tell you when it's below 50 dinars."
    assert later(p, 30) is None and len(shop.looked) == 1  # not before the hour
    shop.now(price=55.0)
    assert later(p, 40) is None and len(shop.looked) == 2
    shop.now(price=45.0)
    assert later(p, 70) is None  # not on one look alone
    assert later(p, 2) == "Red Shoes is down to 45 dinars, sir. It was 60 dinars when you asked. Say open it to see the page."
    assert not p.items and later(p, 500) is None  # once


def test_a_slip_of_the_page_isn_t_news():
    p = watching(shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    shop.now(price=4.0)
    assert later(p, 70) is None
    shop.now(price=60.0)
    assert later(p, 2) is None and later(p, 70) is None and len(p.items) == 1


def test_there_already_or_in_other_money():
    p = watching()
    assert do(p, "Tell me when this drops below 70") == "It's there already, sir: Red Shoes is 60 dinars." and not p.items
    with pytest.raises(ActionError, match="has it at 60 dinars, not in dollars"):
        do(p, "Tell me when this drops below 50 dollars")
    assert not p.items


def test_tickets():
    p = watching(shop=(shop := Shop(price=None, buy=False)))
    assert do(p, "Tell me when tickets go on sale") == "I'm watching Red Shoes, sir. It says it can't be bought yet, and I'll tell you when it can."
    shop.now(price=90.0, buy=True)
    p.playing = lambda: True
    later(p, 16)
    p.now[0] += 61
    p.step()
    assert shown(p.due()["text"]) == "You can get Red Shoes now, sir, at 90 dinars. Say open it to see the page."  # they may be gone by the end of a game


def test_on_sale_can_mean_cheaper():
    p = watching()
    assert do(p, "Tell me when this goes on sale") == "You can buy Red Shoes already, sir, at 60 dinars. I'll tell you if the price drops."
    assert p.items[0]["kind"] == "cheaper"
    assert do(watching(), "Tell me when this is back in stock") == "No need, sir. That page says you can get Red Shoes now, at 60 dinars."


def test_he_never_buys():
    said = do(watching(), "Buy this when it drops below 50")
    assert said.startswith("I'm watching") and said.endswith("Buying it is yours to do, though: I only ever look.")


def test_words_and_changes():
    lines = ["Exam registration for the May session", "Registration opens at some point soon"]
    p = watching(shop=(shop := Shop(price=None, lines=lines * 3)))
    assert "It doesn't say results are out yet" in do(p, "Tell me when this page says results are out")
    do(p, "Tell me when this page changes")
    assert len(p.items) == 2
    shop.now(lines=[*lines, "Seen by 4 people in 2 minutes", "The results are out now for everybody"] * 2)
    later(p, 61)
    first, second = later(p, 2), shown(p.due()["text"])
    assert {first, second} == {"Red Shoes says results are out now, sir. Say open it to see the page.", "There's something new on Red Shoes, sir: Seen by 4 people in 2 minutes. Say open it to see the page."}


def test_numbers_changing_are_no_news():
    p = watching(shop=(shop := Shop(price=None, lines=["There are 14 people looking at this", "A line about the shoes themselves"] * 3)))
    do(p, "Tell me when this page changes")
    shop.now(lines=["There are 82 people looking at this", "A line about the shoes themselves"])
    assert later(p, 61) is None and later(p, 2) is None and len(p.items) == 1


@pytest.mark.parametrize("why, words", [("not_allowed", "asks programs like me to stay off"), ("blocked", "turns me away"), ("sign_in", "signed in"), ("offline", "can't get through")])
def test_a_page_he_can_t_read_is_said_at_once(why, words):
    p = watching(shop=(shop := Shop()))
    shop.seen = Trouble(why)
    with pytest.raises(ActionError, match=words):
        do(p, "Tell me when this drops below 50")
    assert not p.items


def test_no_price_on_the_page():
    with pytest.raises(ActionError, match="can't find a price"):
        do(watching(shop=Shop(price=None)), "Tell me when this drops below 50")


def test_a_page_that_stops_being_readable():
    p = watching(shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    shop.seen = Trouble("blocked")
    said = [x for _ in range(12) if (x := later(p, 60))]
    assert said == ["I can't read the page for Red Shoes at the moment, sir: the site turns me away when I look at it. I'll keep trying, but have a look yourself if it matters."]
    looked = len(shop.looked)
    assert looked < 6 and "can't read it at the moment" in shown(p._list())  # and less and less often
    shop.now(price=45.0)
    assert [x for _ in range(12) if (x := later(p, 60))][0].startswith("Red Shoes is down to 45 dinars")


def test_a_page_that_is_gone_and_no_internet():
    p = watching(shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    shop.seen = Trouble("offline")
    assert [x for _ in range(10) if (x := later(p, 60))] == [] and len(p.items) == 1  # the PC may just be offline
    p.items[0].update(fails=0, next=0)
    shop.seen = Trouble("gone")
    assert [x for _ in range(8) if (x := later(p, 60))] == ["I've had to stop watching Red Shoes, sir: the page isn't there any more."] and not p.items


def test_the_price_in_other_money_later_isn_t_a_drop():
    p = watching(shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    shop.now(price=42.0, currency="USD")
    assert later(p, 61) is None and later(p, 2) is None and p.items[0]["fails"] >= 1


def test_being_sent_to_other_things_isn_t_a_drop():
    p = watching(shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    shop.seen = Seen("https://shop.example/shoes/all", "Shop Everything", price=9.0, currency="JOD", lines=["Shoes"] * 90)
    assert later(p, 61) is None and later(p, 2) is None and p.items[0]["fails"] >= 1
    shop.seen = Seen("https://shop.example/red-shoes-2", "Save 40% on Red Shoes", price=45.0, currency="JOD", lines=["Shoes"] * 90)  # it only moved
    said = [later(p, 600), later(p, 2)]
    assert [t for t in said if t and "down to 45 dinars" in t] and not p.items


def test_open_it_and_keep_watching(tmp_path):
    opened = []
    p = watching(opener=opened.append, shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    assert p.handle("Open it") is None and not p.about_told("open it")
    shop.now(price=45.0)
    later(p, 61), later(p, 2)
    assert p.for_me("Open it") and p.handle("Open it") == "Here it is, sir." and opened == [SHOP]
    assert do(p, "Keep watching it") == "I'm watching Red Shoes, sir. It's 45 dinars now, and I'll tell you when it gets cheaper."
    assert p.handle("What's the time?") is None and not p.about_told("open it")  # that is about something else by now


def test_listing_and_stopping():
    p = watching()
    assert p.handle("What are you watching?").startswith("I'm not watching any pages")
    do(p, "Tell me when this drops below 50")
    assert shown(p.handle("What are you watching?")) == "I'm watching Red Shoes, for below 50 dinars (60 dinars at the last look)."
    assert p.handle("Stop watching the PS5") is None and p.handle("Stop watching", only=False) is None
    assert shown(p.handle("Stop watching the red shoes")) == "I've stopped watching Red Shoes, sir." and not p.items


def test_asking_again_changes_it():
    p = watching()
    do(p, "Tell me when this drops below 50")
    do(p, "Tell me when this drops below 40")
    assert [w["amount"] for w in p.items] == [40]


def test_it_is_kept(tmp_path):
    p = watching(tmp_path / "w.json", shop=(shop := Shop()))
    do(p, "Tell me when this drops below 50")
    shop.now(price=45.0)
    again = watching(tmp_path / "w.json", shop=shop)
    p.quiet = again.quiet = lambda: True
    assert later(again, 61) is None and later(again, 2) is None
    third = watching(tmp_path / "w.json", shop=shop)  # closed before he could say it
    assert "down to 45 dinars" in third.due()["text"] and third.due() is None
    (tmp_path / "w.json").write_text("{nonsense")
    assert watching(tmp_path / "w.json").items == []


def test_no_page_in_front():
    with pytest.raises(ActionError, match="can't see a web page open"):
        do(watching(front=lambda: None), "Tell me when this drops below 50")
    with pytest.raises(ActionError, match="need the page"):
        do(watching(front=lambda: None), "Tell me when the PS5 drops below 1500")


def test_something_named_is_looked_for():
    prompts, answer = [], {"url": SHOP, "name": "PS5"}

    def find(prompt, schema):
        prompts.append(prompt)
        return answer, {SHOP + "?ref=1", "https://other.example/"}
    p = watching(find=find)  # the page in front is about shoes
    assert do(p, "Tell me when the PS5 drops below 50") == "I'll find the right page for the PS5, sir, and tell you which one I'm watching."
    assert "still looking" in p.handle("What are you watching?")
    assert later(p, 0) == "I found the PS5 on shop.example. I'm watching the PS5, sir. It's 60 dinars now, and I'll tell you when it's below 50 dinars."
    assert "its price: the PS5" in prompts[0] and p.items[0]["url"] == SHOP
    answer["url"] = "https://made-up.example/ps5"  # an address that never came up in the search
    q = watching(find=find)
    do(q, "Tell me when the PS5 drops below 50")
    assert "couldn't find a page to watch for the PS5" in later(q, 0) and not q.items
    assert do(watching(find=find), "Tell me when the red shoes drop below 50").startswith("I'm watching the red shoes")  # that one is in front


def test_what_the_page_says_is_kept_from_models():
    p = watching(shop=(shop := Shop()))
    assert "Red Shoes" not in hidden(p.act(p.understand("Tell me when this drops below 50")))
    shop.now(price=45.0)
    later(p, 61)
    p.now[0] += 61
    p.step()
    n = p.due()
    assert "Red Shoes" not in hidden(n["text"]) and "Red" not in n["short"]


def test_at_night_only_tickets_and_only_on_the_phone():
    p = watching()
    p._late = lambda: True
    p.news = [{"text": "price", "about": {}, "kind": "below", "short": ""}, {"text": "tickets", "about": {}, "kind": "sale", "short": ""}]
    assert p.due() is None
    p.away = lambda: True
    assert p.due()["text"] == "tickets" and p.due() is None


def test_after_three_months():
    p = watching()
    do(p, "Tell me when this drops below 50")
    assert later(p, 91 * 24 * 60).startswith("I've watched Red Shoes for three months") and not p.items


def test_the_planner_is_told_only_when_it_is_on():
    assert "- watch_page:" in planner_prompt("x", user="sir", name="Jarvis", pages=True) and "- watch_page:" not in planner_prompt("x", user="sir", name="Jarvis")
    with pytest.raises(ActionError):
        watching().act(Action("watch_page", text="whenever"))


# ---------- in Jarvis ----------
def test_in_jarvis(tmp_path, monkeypatch):
    from together import everything, owner

    brain, did = everything(tmp_path, monkeypatch)
    assert owner(brain, "Tell me when this drops below 50") == "-> pc (a page to watch)"
    reply = brain.answer("Tell me when this drops below 50", brain.local_route("Tell me when this drops below 50"))
    assert shown(reply.text).startswith("I'm watching Red Shoes") and "Red Shoes" not in brain.history[-1][1]
    assert owner(brain, "What are you watching?").startswith("page_watch: I'm watching")
    assert owner(brain, "Stop watching that page").startswith("page_watch: I've stopped")
    assert not brain.pages.items
    assert "watching" in owner(brain, "Undo that") and len(brain.pages.items) == 1
    brain.pages._last = (brain.pages.items[0], brain.pages.clock())
    assert owner(brain, "Open it").startswith("page_watch") and did.opened[-1] == SHOP


@pytest.mark.parametrize("said", ["Tell me when Abbas messages me", "Watch for an email from Mr Tamer", "Every day at 6, tell me the price of gold", "Remind me at 6 to buy tickets"])
def test_the_rest_goes_where_it_did(tmp_path, monkeypatch, said):
    from together import everything, owner

    brain, _ = everything(tmp_path, monkeypatch)
    assert "page" not in owner(brain, said) and not brain.pages.items
