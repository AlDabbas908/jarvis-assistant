"""Pictures and videos on his own display (pictures.py). Nothing here goes on the internet."""
import io
import json
import random
import types
import urllib.error
import urllib.parse
import urllib.request

import pytest
from PIL import Image

from jarvis import phone, pictures
from jarvis.actions.runner import ActionError
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.page_look import Trouble
from jarvis.pictures import Pictures, understand

CFG = load_config()


def photo(w=1600, h=1000, colour="#a5452b", kind="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(out, kind)
    return out.getvalue()


def scene(name: str) -> bytes:
    """A picture unlike any with another name."""
    noise = random.Random(name)
    img = Image.new("L", (9, 8))
    img.putdata([noise.randrange(256) for _ in range(72)])
    out = io.BytesIO()
    img.convert("RGB").resize((1600, 1000), Image.Resampling.NEAREST).save(out, "PNG")
    return out.getvalue()


class Web:
    """Wikipedia, Openverse and YouTube, in the shapes they really answer in (looked at on 2026-12-23)."""
    def __init__(self, article="Al-Khazneh", description="The Treasury at Petra", media=7, free=0, gone=(), down=False, lead="Lead.jpg", good=0, extra=()):
        self.lead, self.good, self.extra = lead, good, extra
        self.article, self.description, self.media, self.free, self.gone, self.down, self.asked = article, description, media, free, gone, down, []

    def __call__(self, url, most=0, timeout=0):
        self.asked.append(url)
        at = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(at.query).items()}
        if self.down:
            raise Trouble("offline")
        if at.netloc == "commons.wikimedia.org":
            assert "P180=Q1 " in q["gsrsearch"] + " "
            return json.dumps({"query": {"pages": [
                {"title": f"File:Al-Khazneh, good {n} ({n}).jpg", "index": n, "imageinfo": [{"mime": "image/jpeg", "thumburl": f"https://upload.wikimedia.org/Good_{n}.jpg", "descriptionurl": "https://commons.wikimedia.org/x",
                 "extmetadata": {"Artist": {"value": "<a href='//x'>Berthold &amp; Co</a>"}, "LicenseShortName": {"value": "CC BY 4.0"}, "ImageDescription": {"value": f"<b>Seen</b> from side {n}"}}}]}
                for n in range(self.good)] + [{"title": t, "index": -1, "imageinfo": [{"mime": "image/jpeg", "thumburl": f"https://upload.wikimedia.org/{t}"}]}
                                              for t in ("File:A bridge.jpg", "File:Petra from Al-Khazneh.jpg", "File:Reflection of the Al-Khazneh.jpg")]}} if self.good else {"batchcomplete": True}).encode()
        if "titles" in q:
            return json.dumps({"query": {"pages": [{"title": t, "imageinfo": [{"extmetadata": {"Artist": {"value": "Diego"}, "LicenseShortName": {"value": "CC0"}}}]} for t in q["titles"].split("|")]}}).encode()
        if at.path == "/w/api.php":
            return json.dumps({"query": {"pages": [
                {"title": "Petra", "index": 2, "fullurl": "https://en.wikipedia.org/wiki/Petra"},
                {"title": self.article, "index": 1, "fullurl": "https://en.wikipedia.org/wiki/X", "pageimage": self.lead, "pageprops": {"wikibase_item": "Q1"}, "terms": {"description": [self.description]},
                 "thumbnail": {"source": "https://upload.wikimedia.org/lead.jpg", "width": 960, "height": 640}}]}}).encode()
        if at.path.startswith("/api/rest_v1/page/media-list/"):
            names = ["File:Lead.jpg", "File:Map_of_Petra.jpg", "File:Flag of Jordan.svg", "File:Naked_statue.jpg", *self.extra] + [f"File:Petra_{n}.jpg" for n in range(self.media)]
            return json.dumps({"items": [{"title": n, "type": "image", "showInGallery": True, "caption": {"text": f"The {n[5:-4]}  view"} if "Petra_1" in n else None,
                                          "srcset": [{"src": f"//upload.wikimedia.org/{n[5:]}", "scale": "1x"}]} for n in names]}).encode()
        if "openverse" in at.netloc:
            assert q["mature"] == "false"
            return json.dumps({"results": [{"title": f"{q['q']} {n}", "url": f"https://live.staticflickr.com/{n}.jpg", "creator": "Dana", "license": "by-sa", "source": "flickr", "mature": n == 1, "tags": []}
                                           for n in range(self.free)]}).encode()
        if at.path == "/oembed":
            if q["url"][-11:] in self.gone:
                raise Trouble("gone")
            return json.dumps({"title": f"Film {q['url'][-11:]}", "author_name": "National Geographic"}).encode()
        return photo(100, 100) if "Petra_0" in url else scene(url)


def nowhere(p: Pictures):
    """For together.py: nothing it is asked reaches the internet or a model."""
    p.get, p.find, p.quiet = Web(), films("aaaaaaaaaaa", "bbbbbbbbbbb"), lambda: None


def films(*ids, seen=None):
    def find(prompt, schema):
        return {"videos": [{"url": f"https://www.youtube.com/watch?v={i}", "title": "A film - YouTube"} for i in ids]}, \
            " ".join(f"https://www.youtube.com/watch?v={i}" for i in (ids if seen is None else seen))
    return find


@pytest.fixture
def shown():
    """(pictures, the display) with everything there to find."""
    hud = Hud(CFG, weather=None, port=0)
    p = Pictures(find=films("aaaaaaaaaaa", "bbbbbbbbbbb"), get=Web())
    p.stage, hud.stage.pictures = hud.stage, p
    p.windows = []
    hud.stage.window = lambda what: p.windows.append(what) or True
    yield p, hud
    hud.stop()


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, what, kind", [
    ("Show me pictures of Petra", "Petra", "pictures"), ("show me a picture of the Eiffel Tower on your screen", "the Eiffel Tower", "picture"), ("Can you find me some photos of red pandas?", "red pandas", "pictures"),
    ("pictures of Wadi Rum please", "Wadi Rum", "pictures"), ("What does an okapi look like?", "an okapi", "picture"), ("Show me a video about how volcanoes erupt", "how volcanoes erupt", "video"),
    ("Play the GTA VI trailer", "GTA VI trailer", "video"), ("show me a picture of it", "", "picture"), ("show me pictures of them", "", "pictures"),
])
def test_asking_for_them(said, what, kind):
    a = understand(said)
    assert a and (a.tool, a.target, a.text) == ("pictures", what, kind)


@pytest.mark.parametrize("said", [
    "Show me my photos of Petra", "show me the pictures with Omar", "find the video from yesterday", "show me pictures of Petra and then email them to Sara", "play a video about osmosis on YouTube",
    "what does my week look like?", "what does a demand curve look like?", "what does it look like?", "open Photos", "take a picture", "show me the weather", "play some Drake", "what is a trailer?",
])
def test_these_are_for_others(said):
    assert understand(said) is None


# ---------- finding pictures ----------
def test_the_article_on_it_gives_the_pictures():
    web = Web()
    found = Pictures(get=web).look("the Petra treasury")
    assert len(found) == 6 and found[0].title == "Al-Khazneh" and found[1].title == "The Petra_1 view"
    assert not any("openverse" in u for u in web.asked)  # ten searches a day: only when they are needed
    names = " ".join(p.url for p in found)
    assert "Map" not in names and "Flag" not in names and "Naked" not in names and "Petra_0" not in names  # 0 is no bigger than an icon
    assert found[0].by == found[1].by == "Diego, CC0"
    assert found[0].size == (1280, 800) and found[0].data[:2] == b"\xff\xd8"


def test_photographs_before_logos_maps_and_drawings():
    """ "The Eiffel Tower" gave a logo, a plan and the building site, and "red pandas" a range map and a skull (2026-12-23)."""
    extra = ("File:RedPanda_distribution.jpg", "File:First_drawing_of_the_tower.jpg", "File:Ailurus_skull.jpg")
    found = Pictures(get=Web(lead="Tour_Eiffel_logo.png", good=3, extra=extra, media=2)).look("the Petra treasury")
    assert [p.title for p in found] == ["Seen from side 0", "Seen from side 1", "Seen from side 2", "Lead", "The Petra_1 view", "RedPanda distribution"]
    assert found[0].by == "Berthold & Co, CC BY 4.0" and found[0].site == "Wikimedia Commons"
    found = Pictures(get=Web(good=4)).look("the Petra treasury")
    assert [p.title for p in found][:2] == ["Al-Khazneh", "Seen from side 0"]


def test_the_same_photograph_is_shown_once():
    web = Web(good=6)
    one = lambda url, *a: scene("one") if "lead" in url or "Good_2" in url else web(url, *a)  # the article's own, which Commons has too
    found = Pictures(get=one).look("the Petra treasury")
    assert len(found) == 6 and len({p.data for p in found}) == 6


def test_an_article_about_something_else_is_left_alone():
    found = Pictures(get=Web(article="List of tariffs", description="", free=4)).look("okapi calves")
    assert [p.site for p in found] == ["Flickr"] * 3  # the one marked mature is out
    assert found[0].by == "Dana, CC BY-SA"


def test_nothing_and_nobody_there(shown):
    p, _ = shown
    p.get = Web(article="Something else", description="")
    with pytest.raises(ActionError, match="couldn't find a good picture of zorblax"):
        p.act("zorblax", "pictures")
    p.get = Web(down=True)
    with pytest.raises(ActionError, match="aren't answering"):
        p.act("Petra", "pictures")


@pytest.mark.parametrize("what", ["naked people", "porn", "a beheading video"])
def test_not_everything_goes_on_his_screen(shown, what):
    p, hud = shown
    for kind in ("pictures", "video"):
        with pytest.raises(ActionError, match="rather not"):
            p.act(what, kind)
    assert not p.get.asked and hud.stage.card is None


def test_harmless_words_that_look_bad():
    assert not any(map(pictures.unfit, ("Al Gore", "naked mole rats", "a corpse flower", "Essex", "Sussex", "Michelangelo's David")))


def test_no_address_on_this_network():
    for url in ("http://127.0.0.1/x.jpg", "http://192.168.1.1/x.jpg", "file:///etc/passwd"):
        with pytest.raises(Trouble):
            pictures.fetch(url)


@pytest.mark.parametrize("raw", [b"", b"<svg></svg>", photo(120, 90), photo(3000, 300), photo()[:200]])
def test_what_is_no_picture(raw):
    assert pictures.prepare(raw) is None


# ---------- on the display ----------
def test_pictures_go_up_and_are_talked_through(shown):
    p, hud = shown
    assert p.act("the Petra treasury", "pictures") == "Here are 6 pictures of the Petra treasury."
    card = hud.stage.card
    assert (card["kind"], card["at"], len(card["items"])) == ("pictures", None, 6) and "data" not in card["items"][0] and p.windows == ["front"]
    json.dumps(card)
    for said, at in (("The second one", 1), ("next", 2), ("go back", 1), ("show me the last picture", 5), ("all of them", None), ("make it bigger", 0)):
        assert p.handle(said) and hud.stage.card["at"] == at, said
    assert p.handle("picture 9") == "There are only 6."
    assert p.handle("go back") == "That's the first one."
    assert "Number 1 is up large" in hud.stage.card["about"]
    assert p.handle("close the pictures") == "Gone." and "card" not in hud.stage.open
    assert p.handle("next") is None
    assert p.handle("bring the pictures back") == "Here you are." and "card" in hud.stage.open


def test_short_words_are_only_about_them_right_after(shown):
    p, _ = shown
    p.act("Petra treasury", "pictures")
    assert p.handle("what's the time?") is None
    assert p.handle("next") is None and p.handle("stop it") is None  # the music, more likely
    assert p.handle("next picture") == "There." and p.handle("next") == "There."
    assert p.handle("pause") is None  # there is no video


def test_a_click_on_the_page(shown):
    p, hud = shown
    p.act("Petra treasury", "pictures")
    key = hud.stage.card["key"]
    assert p.from_page(key, "pick", 3) and hud.stage.card["at"] == 3
    assert p.from_page(key, "pick", None) and hud.stage.card["at"] is None
    assert not p.from_page(key, "pick", 6) and not p.from_page("pictures-nope", "pick", 0) and not p.from_page(key, "over", 0)


def test_from_the_phone_nothing_comes_to_the_front(shown):
    p, _ = shown
    p.far = lambda: True
    p.act("Petra treasury", "pictures")
    assert p.windows == []


# ---------- videos ----------
def test_a_video(shown):
    p, hud = shown
    hushed = []
    p.quiet = lambda: hushed.append(1)
    assert p.act("how volcanoes erupt", "video") == "Here's Film aaaaaaaaaaa by National Geographic."
    card = hud.stage.card
    assert (card["kind"], card["at"], card["order"]["do"]) == ("video", 0, "play") and hushed and p.loud()
    n = card["order"]["n"]
    assert p.handle("pause the video") == "Paused." and hud.stage.card["order"]["n"] == n + 1 and hud.stage.card["order"]["do"] == "pause" and not p.loud()
    assert p.handle("play") and p.loud()
    assert p.handle("skip ahead 30 seconds") and hud.stage.card["order"]["by"] == 30
    assert p.handle("go back a bit") and hud.stage.card["order"]["by"] == -10
    assert "bbbbbbbbbbb" in p.handle("next video") and hud.stage.card["at"] == 1
    assert p.handle("next video").startswith("That's the last one")
    p.stop()
    assert hud.stage.card["order"]["do"] == "pause" and not p.loud()


def test_going_to_a_moment_of_it(shown):
    p, hud = shown
    p.act("how volcanoes erupt", "video")
    p.handle("pause the video")
    assert p.go_to("aaaaaaaaaaa", 249.6) and p.loud() and {k: hud.stage.card["order"][k] for k in ("do", "by")} == {"do": "seek", "by": 250}
    assert not p.go_to("bbbbbbbbbbb", 5)  # it isn't the one that is up
    p.play("ccccccccccc", "Levers", "Mr Physics", 61)
    assert hud.stage.card["kind"] == "video" and hud.stage.card["items"][0]["id"] == "ccccccccccc" and hud.stage.card["order"]["by"] == 61 and p.loud()


def test_what_the_player_says(shown):
    p, hud = shown
    p.act("volcanoes", "video")
    key = hud.stage.card["key"]
    assert p.from_page(key, "off", 0) and not p.loud() and p.from_page(key, "on", 0) and p.loud()
    assert p.from_page(key, "failed", 0) and hud.stage.card["at"] == 1  # its owner allows it on YouTube only: the next one
    assert not p.from_page(key, "failed", 0)  # said twice
    assert p.from_page(key, "failed", 1) and "https://youtu.be/bbbbbbbbbbb" in hud.stage.card["text"] and hud.stage.card["kind"] != "video"


def test_a_video_leaves_when_it_is_over(shown):
    p, hud = shown
    p.act("volcanoes", "video")
    p.from_page(hud.stage.card["key"], "over", 0)
    assert not p.loud()


def test_an_address_the_model_made_up_is_not_played(shown):
    p, _ = shown
    p.find = films("aaaaaaaaaaa", "ccccccccccc", "ddddddddddd", seen=["ccccccccccc", "ddddddddddd"])
    p.get = Web(gone=("ccccccccccc",))
    assert [v["id"] for v in p.look_for_video("volcanoes")[0]] == ["ddddddddddd"]
    p.find = films("aaaaaaaaaaa", seen=[])
    with pytest.raises(ActionError, match="couldn't find a good video"):
        p.act("volcanoes", "video")


def test_the_makers_own_trailer_comes_first(shown):
    p, _ = shown
    films_, by = films("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"), {"aaaaaaaaaaa": ("GTA VI | Rockstar Games", "Toaster Gta"), "bbbbbbbbbbb": ("GTA 6 trailer", "IGN"), "ccccccccccc": ("Trailer 1", "Rockstar Games")}
    p.find = lambda *a: ({**films_(*a)[0], "maker": "Rockstar Games"}, films_(*a)[1])
    p.get = lambda url, *a: json.dumps(dict(zip(("title", "author_name"), by[url[-11:]]))).encode()
    assert [v["by"] for v in p.look_for_video("the GTA VI trailer")[0]] == ["Rockstar Games", "IGN", "Toaster Gta"]


def test_when_the_makers_own_is_missing_he_looks_again_and_says_so(shown):
    p, _ = shown
    asked = []

    def find(prompt, schema):
        asked.append(prompt)
        got, seen = films("aaaaaaaaaaa" if len(asked) % 2 else "bbbbbbbbbbb")(prompt, schema)
        return {**got, "maker": "Rockstar Games"}, seen
    p.find = find
    assert p.act("the GTA VI trailer", "video") == "I couldn't find the one from Rockstar Games themselves, so this is Film aaaaaaaaaaa by National Geographic."
    assert len(asked) == 2 and "official YouTube channel of Rockstar Games" in asked[1]
    usual = p.get
    p.get = lambda url, *a: json.dumps({"title": "Trailer 1", "author_name": "Rockstar Games"}).encode() if "bbbbbbbbbbb" in url else usual(url)
    assert p.act("the GTA VI trailer", "video") == "Here's Trailer 1 by Rockstar Games."


def test_without_claude_and_when_it_fails(shown):
    p, _ = shown

    def broken(*a):
        raise RuntimeError("limit")
    for find, words in ((None, "takes ChatGPT or Claude"), (broken, "couldn't look for a video")):
        p.find = find
        with pytest.raises(ActionError, match=words):
            p.act("volcanoes", "video")


def test_a_video_for_the_phone_is_a_link(shown):
    p, hud = shown
    p.far = lambda: True
    assert "link" in p.act("volcanoes", "video") and hud.stage.card["link"] == "https://youtu.be/aaaaaaaaaaa" and not p.loud()


def test_in_a_game(shown):
    p, _ = shown
    p.game = lambda: "GTA VI"
    with pytest.raises(ActionError, match="while you're in GTA VI"):
        p.act("volcanoes", "video")
    assert "for when you're out of the game" in p.act("Petra treasury", "pictures") and p.windows == []


# ---------- the page and the phone ----------
def test_the_page_gets_them(shown):
    p, hud = shown
    p.act("Petra treasury", "pictures")
    key, base = hud.stage.card["key"], hud.start(open_window=False).rstrip("/")

    def code(path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""
    status, got = code(f"/api/picture?key={key}&n=0")
    assert status == 200 and Image.open(io.BytesIO(got)).size == (1280, 800)
    assert [code(f"/api/picture?key={key}&n={n}")[0] for n in ("9", "-1", "x", "")] == [404] * 4 and code("/api/picture?key=nope&n=0")[0] == 404
    assert json.loads(code("/api/pictures", {"key": key, "do": "pick", "n": 2})[1])["ok"] and hud.stage.card["at"] == 2
    assert code("/api/pictures", {"key": key, "do": "pick", "n": "2"})[0] == 400 and code("/api/pictures", {"key": key, "do": "pick", "n": True})[0] == 400


def test_the_phone_gets_small_ones(shown):
    p, hud = shown
    p.act("Petra treasury", "pictures")
    small = p.small(hud.stage.card)
    assert len(small) == 4 and all(s.startswith("data:image/jpeg;base64,") for s in small)
    p.handle("the second one")
    assert len(p.small(hud.stage.card)) == 1
    assert "img-src 'self' data:" in phone.GUARD["Content-Security-Policy"]


def test_switched_off_and_never_haiku():
    cfg = types.SimpleNamespace(raw={"pictures": {"enabled": False}})
    assert pictures.make_pictures(cfg, types.SimpleNamespace()) is None
    asked = []
    claude = types.SimpleNamespace(research=lambda prompt, **k: asked.append(k["model"]) or {"videos": []})
    pictures.make_pictures(types.SimpleNamespace(raw={"pictures": {"model": "haiku"}}), types.SimpleNamespace(web=claude)).find("x", {})
    assert asked == ["claude-sonnet"]
