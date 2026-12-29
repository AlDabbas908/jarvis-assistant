"""What is still to set up on a phone, and what is missing for it to reach him."""
import json

from test_phone import FakeTailscale, ask, code_of, line, NAME
from test_phone import Card

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 27_1)"


class Network(FakeTailscale):
    """Tailscale, which also says what else is in the private network."""
    peers: list = []

    def run(self, *args, timeout=15):
        code, out = super().run(*args, timeout=timeout)
        if args == ("status", "--json"):
            out = json.dumps({**json.loads(out), "Peer": {str(n): p for n, p in enumerate(self.peers)}})
        return code, out


def connected(tmp_path, *peers):
    net = Network()
    net.peers = list(peers)
    p = line(tmp_path, net)
    p.stage = Card()
    p.handle("connect my phone")
    return p


def let_in(p):
    _, body, _ = ask(p, "POST", "/api/pair", {"code": code_of(p)}, User_Agent=IPHONE)
    return {"Authorization": f"Bearer {json.loads(body)['key']}"}


def state(p, key):
    return json.loads(ask(p, "GET", "/api/state", **key)[1])["setup"]


MINE = {"OS": "iOS", "UserID": 7, "Online": True}


def test_it_says_when_the_phone_is_not_in_tailscale(tmp_path):
    for peers in ([], [{**MINE, "Online": False}], [{**MINE, "UserID": 8}], [{**MINE, "OS": "windows"}]):
        p = connected(tmp_path, *peers)
        try:
            assert "I can't see your phone in Tailscale" in p.stage.card["text"] and "me@example.com" in p.stage.card["text"]
            assert p.handle("connect my phone").startswith("I can't see your phone")
        finally:
            p.close()


def test_it_says_nothing_of_it_when_the_phone_is_there(tmp_path):
    p = connected(tmp_path, MINE)
    try:
        assert "1. Turn on Tailscale" in p.stage.card["text"]
        let_in(p)
        assert p.handle("is my phone connected") == "Yes, sir, your iPhone. Nobody else can reach me."
    finally:
        p.close()


def test_what_is_left_is_said_and_listed_until_each_has_been_used(tmp_path):
    p = connected(tmp_path, MINE)
    try:
        assert p.handle("what's left to set up on my phone") == "No phone is connected yet, sir. Say connect my phone first."
        key = let_in(p)
        assert state(p, key) == {"show": False, "button": "new", "car": "new", "watch": "new", "share": "new", "place": "new", "places": [], "forPlace": ""}
        said = p.handle("What’s still missing on my iPhone?")
        assert said == "Still to do on your phone, sir: alerts, the one-press button, the car, your watch, Send to Jarvis and places. Open me on it, and they're listed there."
        assert state(p, key)["show"] is True
        _, body, _ = ask(p, "POST", "/api/button", {}, **key)
        pressed = {"Authorization": f"Bearer {json.loads(json.loads(body)['paste'])['key']}"}
        assert state(p, key)["button"] == "untried"
        assert ask(p, "POST", "/api/press", {"text": ""}, **pressed)[0] == 200
        assert state(p, key)["button"] == "ok" and "one-press" not in p.handle("finish setting up my phone")
    finally:
        p.close()


def test_the_home_screen_app_and_its_browser_are_one_phone(tmp_path):
    p = connected(tmp_path, MINE)
    try:
        browser = let_in(p)
        _, body, _ = ask(p, "POST", "/api/again", {}, **browser)
        _, body, _ = ask(p, "POST", "/api/pair", {"code": json.loads(body)["code"]}, User_Agent=IPHONE)
        app = {"Authorization": f"Bearer {json.loads(body)['key']}"}
        ask(p, "POST", "/api/button", {"car": True}, **browser)
        assert state(p, app)["car"] == "untried"
    finally:
        p.close()
