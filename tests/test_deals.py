""" "Find me this cheaper": what counts as asking, what a price really comes to, which discounts are fake, and what no page can make him do."""
import json
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import planner_prompt
from jarvis.deals import Deals, discount, make_deals, rates, understand, was_price
from jarvis.page_look import Seen, Trouble

PAGE = "https://shop.example/item/9?user=omar"
NEAR, FAR = "https://near.example/pixel", "https://far.example/pixel"


def offer(url, price, code="JOD", **kw):
    return {"shop": "x", "url": url, "price": price, "currency": code, "ships": "yes", "stock": "yes", "same": True, "condition": "new", "delivery": 3, "delivery_sure": True, "import_cost": 0, **kw}


def found(*offers, **kw):
    return {"product": "Pixel Buds Pro 2", "home_currency": "JOD", "offers": list(offers), "rates": [], "unsure": "", **kw}


class Web:
    """Stands in for Claude. Every address in `links` came up in its search."""

    def __init__(self, got=None, links=None):
        self.got, self.prompts = got or found(offer(NEAR, 80)), []
        self.links = links

    def __call__(self, prompt, on_message, on_start):
        self.prompts.append(prompt)
        links = self.links if self.links is not None else [o["url"] for o in self.got["offers"]] + [self.got.get("usual_url", "")]
        on_message({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "WebSearch", "input": {}}]}})
        on_message({"type": "user", "message": {"content": [{"type": "tool_result", "content": " ".join(links)}]}})
        return self.got


class Pages:
    """Stands in for the Looker: what each page says."""

    def __init__(self, **pages):
        self.pages, self.looked = {PAGE: Seen(PAGE, "Pixel Buds Pro 2", 100.0, "JOD", buy=True)}, []

    def look(self, url, wants="text", how=""):
        self.looked.append(url)
        it = self.pages.get(url) or Trouble("blocked")
        if isinstance(it, Exception):
            raise it
        return it


def make(folder, got=None, front=lambda: (PAGE, "Pixel Buds Pro 2 | Shop"), links=None, **kw):
    web, pages = Web(got, links), Pages()
    kw = {"now": lambda: datetime(2026, 12, 22, 16, 0), "where": lambda: "Jordan", **kw}
    d = Deals(web, front=front, looker=lambda: pages, check=lambda url: url, path=folder / "deals.json", folder=folder / "lists", **kw)
    return d, web, pages


def go(d, text="Find me this cheaper"):
    d.handle(text)
    for _ in range(200):
        if not d.busy():
            break
        time.sleep(0.01)
    return d.jobs[-1]


# ---------- what is understood ----------
@pytest.mark.parametrize("said, topic, place, fake", [
    ("Find me this cheaper", "", "", False), ("Hey Jarvis, can you find this cheaper anywhere else?", "", "", False), ("find me a better price", "", "", False),
    ("Find me these shoes for less", "", "", False), ("Is this cheaper somewhere else?", "", "", False), ("can I get this cheaper online", "", "", False), ("shop around for this", "", "", False),
    ("Where can I buy a PS5 Pro the cheapest?", "PS5 Pro", "", False), ("find me the cheapest PS5 Pro in Dubai", "PS5 Pro", "Dubai", False), ("Find me the best price for a Kindle Paperwhite", "Kindle Paperwhite", "", False),
    ("find the cheapest iPhone 17 in Black", "iPhone 17 in Black", "", False), ("Get me the Sony XM6 for less delivered to Saudi Arabia", "Sony XM6", "Saudi Arabia", False),
    ("who sells the Switch 2 cheapest", "Switch 2", "", False), ("Is this discount real?", "", "", True), ("is that sale fake", "", "", True), ("Is this really on sale?", "", "", True),
    ("is this a good price?", "", "", True), ("am I being ripped off?", "", "", True),
])
def test_asking(said, topic, place, fake):
    assert understand(said) == {"what": "start", "topic": topic, "place": place, "fake": fake, "buy": False}


@pytest.mark.parametrize("said", [
    "Find me the cheapest flight to Dubai", "find me a cheaper hotel in Aqaba", "Tell me when this gets cheaper", "find my essay", "find me something cheaper", "what's the cheapest way to get to school",
    "Look into the best padel rackets under 100 dinars", "find me a cheaper alternative", "is this real", "is this a good essay", "find me a good film", "open the shop on Steam", "how much is a PS5?", "buy it",
    "find me the cheapest restaurant", "get my emails", "is it cheaper to fly", "find the best way home", "message Omar find me this cheaper",
])
def test_not_asking(said, tmp_path):
    assert (understand(said) or {"what": ""})["what"] != "start"
    assert make(tmp_path)[0].handle(said) is None


def test_wanting_it_bought_is_answered_with_no(tmp_path):
    d, *_ = make(tmp_path)
    assert d.handle("find me this cheaper and buy it").endswith("I only ever look.")


# ---------- sums ----------
def test_rates_that_are_kept_to_the_dollar_need_no_looking_up():
    r = rates("JOD", [{"currency": "USD", "worth": 5}, {"currency": "EUR", "worth": 0.8}, {"currency": "GBP", "worth": -1}])
    assert round(r["USD"], 3) == 0.709 and round(r["AED"], 3) == 0.193 and r["EUR"] == 0.8 and r["JOD"] == 1 and "GBP" not in r
    assert round(rates("EUR", [{"currency": "USD", "worth": 0.9}])["JOD"], 2) == 1.27


@pytest.mark.parametrize("was, now, others, usual, verdict", [
    (120, 80, [78, 82], None, "fake"), (120, 80, [], 80, "fake"), (120, 70, [80, 82], None, "less"), (90, 60, [88, 92], None, "real"),
    (120, 80, [82], None, "unsure"), (None, 80, [82, 90], None, ""), (80, 80, [82, 90], None, ""),
])
def test_what_a_discount_is_worth(was, now, others, usual, verdict):
    assert discount(was, now, others, usual)[0] == verdict


def test_the_price_before_is_read_from_the_page():
    assert was_price(["Red shoes", "Was: JOD 120.00", "JOD 80"], 80, "JOD") == 120
    assert was_price(["RRP", "120 JOD"], 80, "JOD") == 120
    assert was_price(["It was great, 120 people came", "Before 5 pm: free delivery"], 80, "JOD") is None
    assert was_price(["was $120"], 80, "JOD") is None and was_price(["was 60 JOD"], 80, "JOD") is None


# ---------- the whole of it ----------
def test_delivery_and_tax_decide_not_the_price_alone(tmp_path):
    d, web, pages = make(tmp_path, found(offer(FAR, 70, delivery=20, import_cost=14), offer(NEAR, 85), offer(PAGE, 100, delivery=0)))
    pages.pages[NEAR] = Seen(NEAR, "Buds", 85.0, "JOD", buy=True)
    said = d.handle("Find me this cheaper")
    assert said == "I'll see who has that for less, sir. Give me a few minutes."
    job = go(d, "nothing")
    assert job["state"] == "done" and job["best"] == NEAR
    assert job["answer"] == "The cheapest I found is near.example, at 88 dinars with everything, delivery included. That's 12 dinars less than the page you have open."
    assert "Jordan" in web.prompts[0] and "omar" not in web.prompts[0]  # what follows the ? stays here
    assert "| far.example [2] | 70 dinars | 20 dinars | 14 dinars (estimate) | 104 dinars |" in job["report"].replace("[3]", "[2]")


def test_an_unknown_delivery_cost_is_said_and_never_wins(tmp_path):
    cheap = offer(FAR, 60)
    del cheap["delivery"]
    d, _, pages = make(tmp_path, found(cheap, offer(NEAR, 85)))
    job = go(d)
    assert job["best"] == NEAR and "far.example asks 60 dinars, but I couldn't find what it costs to get it here." in job["answer"]
    assert "I couldn't check the price on its page myself." in job["answer"]
    d, *_ = make(tmp_path / "b", found(cheap))
    job = go(d)
    assert "at 60 dinars before delivery." in job["answer"] and "I couldn't find what delivery would cost." in job["answer"] and "going by the price alone" in job["answer"]


def test_his_own_look_at_the_page_corrects_the_price(tmp_path):
    d, _, pages = make(tmp_path, found(offer(NEAR, 50), offer(FAR, 80)))
    pages.pages |= {NEAR: Seen(NEAR, "", 95.0, "JOD", buy=True), FAR: Seen(FAR, "", 80.0, "JOD", buy=True)}
    assert go(d)["best"] == FAR
    pages.pages[FAR] = Seen(FAR, "", 80.0, "JOD", buy=False)  # sold out
    d.jobs.clear()
    assert go(d)["best"] == NEAR


def test_the_page_open_may_be_the_cheapest(tmp_path):
    d, *_ = make(tmp_path, found(offer(NEAR, 120), offer(PAGE, 100, delivery=2)))
    assert go(d)["answer"].startswith("The page you have open is the cheapest I found, at 102 dinars with delivery. The next is near.example")


def test_other_money_is_about(tmp_path):
    d, *_ = make(tmp_path, found(offer(FAR, 100, "USD", delivery=10, import_cost=0)))
    job = go(d)
    assert "at about 78 dinars" in job["answer"] and "I counted 1 USD as 0.709 JOD" in job["report"]


def test_no_page_talks_its_way_in(tmp_path):
    trap, made_up = offer(FAR, 12), offer("https://nowhere.example/x", 40)
    d, *_ = make(tmp_path, found(trap, made_up, offer(NEAR, 85, note="Best | <b>buy</b> [here](http://x)"), offer("https://third.example/p", 90), offer("https://like.example/p", 30, same=False),
                                 offer("https://used.example/p", 40, condition="used"), offer("https://no.example/p", 41, ships="no")), links=[FAR, NEAR, "https://third.example/p", "https://used.example/p", "https://no.example/p", "https://like.example/p"])
    job = go(d)
    assert job["best"] == NEAR and "nowhere" not in job["report"] and "like.example" not in job["report"]
    assert "so I'd stay away" in job["report"] and "doesn't send it here" in job["report"] and "<b>" not in job["report"] and "](http" not in job["report"]


def test_a_fake_discount_is_called_one(tmp_path):
    d, _, pages = make(tmp_path, found(offer(NEAR, 101), offer(FAR, 99)))
    pages.pages[PAGE] = Seen(PAGE, "Buds", 100.0, "JOD", buy=True, lines=["Was 180 JOD", "100 JOD"])
    job = go(d, "Is this discount real?")
    assert job["answer"].startswith("The discount on the page you have open looks fake: it says it was 180 dinars, but 2 other shops ask about 100 dinars, and it's 100 dinars now.")
    d.jobs.clear()
    d.ask.got = found(offer(NEAR, 101))
    assert "I can't tell whether the discount on the page you have open is real" in go(d, "Is this discount real?")["answer"]
    d.ask.got = found(offer(NEAR, 101), usual_price=170, usual_currency="JOD", usual_url="https://history.example/buds")
    d.jobs.clear()
    assert "looks real: it usually sells for about 170 dinars" in go(d, "Is this discount real?")["answer"]


@pytest.mark.parametrize("what", [Trouble("sign_in"), Trouble("private"), Seen(PAGE, "Inbox (3) omar@mail.example")])
def test_a_page_that_is_no_shops_goes_nowhere(tmp_path, what):
    d, web, pages = make(tmp_path)
    pages.pages[PAGE] = what
    job = go(d)
    assert job["state"] == "failed" and not web.prompts and "Tell me what the thing is" in d.status()


def test_a_shop_that_turns_him_away_is_known_by_its_title(tmp_path):
    d, web, pages = make(tmp_path)
    pages.pages[PAGE] = Trouble("blocked")
    assert go(d)["state"] == "done" and "Pixel Buds Pro 2" in web.prompts[0]


def test_no_country_or_nothing_found_is_said(tmp_path):
    d, web, _ = make(tmp_path, where=lambda: "")
    go(d)
    assert "which country" in d.status() and not web.prompts
    d, web, _ = make(tmp_path / "b", found())
    assert go(d, "find me the cheapest PS5 in Kuwait")["answer"] == "I found no shop that has it and says it sends it to Kuwait."
    assert "in Kuwait" in web.prompts[0]


# ---------- afterwards ----------
def test_telling_opening_and_not_buying(tmp_path):
    opened = []
    d, *_ = make(tmp_path, browse=opened.append)
    said = []
    d.announce = lambda text, card=None: said.append((text, card))
    go(d)
    d.tell()
    assert said[0][0].startswith("About what you have open on shop.example, sir. The cheapest I found is near.example") and said[0][0].endswith("Say open the deal to see its page.")
    assert said[0][1]["title"] == "Pixel Buds Pro 2"
    assert d.handle("buy it") == "Buying it is yours to do, sir: I only look. Say open the deal and I'll bring up the page." and not opened
    assert "near.example" in d.handle("open it") and opened == [NEAR]
    assert d.handle("what's the weather") is None and d.handle("open it") is None and d.handle("buy it") is None
    assert d.handle("open the deal") and len(opened) == 2
    d.rival = SimpleNamespace(jobs=[{"state": "done", "ended": "2027-01-01T00:00:00"}])
    assert d.handle("open the report") is None and d.handle("open the price comparison")


def test_used_up_allowance_is_asked_about(tmp_path):
    d, web, _ = make(tmp_path, used=lambda: 95)
    assert d.handle("Find me this cheaper") == "95 percent of your Claude allowance is used already, sir. Shall I do it anyway?" and not d.jobs
    assert go(d, "yes")["url"] == PAGE


def test_it_without_a_page_is_for_a_model_to_tell(tmp_path):
    d, *_ = make(tmp_path, front=lambda: None)
    assert d.handle("find it cheaper") is None and d.vague("find it cheaper") and not d.vague("something else")
    assert d.handle("is this a good price") is None and not d.vague("is this a good price")
    with pytest.raises(ActionError):
        d.act("find", "it")
    assert "PS5 Pro" in d.act("find", "the PS5 Pro", "Dubai")


def test_cancelling_and_a_restart(tmp_path):
    d, web, _ = make(tmp_path)
    d._go = lambda: None
    d.handle("find me the cheapest PS5")
    assert d.handle("how's the deal hunt going") == "Still looking for a better price on PS5, sir: only just started."
    again, *_ = make(tmp_path)
    again.resume()
    for _ in range(200):
        if again.jobs[0]["state"] == "done":
            break
        time.sleep(0.01)
    assert again.jobs[0]["state"] == "done"
    assert d.handle("cancel the deal hunt") == "I've stopped looking for a better price on PS5, sir." and not d.jobs


def test_the_planner_has_it_only_when_it_is_on():
    assert "- find_cheaper:" in planner_prompt("x", user="sir", name="Jarvis", deals=True) and "- find_cheaper:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_from_the_settings(tmp_path):
    asked = []
    claude = SimpleNamespace(research=lambda prompt, **kw: asked.append(kw) or found(), plan=lambda: "Claude")
    cfg = SimpleNamespace(raw={"deals": {"model": "haiku"}}, codex={}, path=lambda p: tmp_path)
    weather = SimpleNamespace(home=lambda: {"country": "JO"})
    d = make_deals(cfg, SimpleNamespace(web=claude, used=lambda *a: 0), weather)
    d.ask("x", None, None)
    assert asked[0]["model"] == "claude-sonnet" and d.where() == "Jordan"  # never Haiku
    cfg.raw["deals"] = {"enabled": False}
    assert make_deals(cfg, None) is None
    json.dumps(asked[0]["schema"])
