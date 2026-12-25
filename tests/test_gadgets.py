"""Little tools he builds: what is asked for, what a model's code may be, the box it runs in, and what becomes of one (jarvis/gadgets.py, gadget_page.py)."""
import base64
import hashlib
import html
import json
import re
import threading
import time
import types
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from gadget_samples import GRADES, PICKER
from test_deeds import say

from jarvis import gadget_page
from jarvis.actions.runner import Action, ActionRunner, planner_prompt
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.gadget_page import GUARD, RELAY, CantUse, NoBrowser, framed, page, policy, read, try_out, where
from jarvis.gadgets import QUEUE, Gadgets, understand
from jarvis.hud import Hud
from jarvis.hud.stage import Stage
from jarvis.own_chrome import _chrome

CHROME = _chrome() or next((p for p in ["/opt/pw-browsers/chromium"] if Path(p).is_file()), None)
NOW = datetime(2026, 12, 25, 16, 0)


class Model:
    def __init__(self, *answers):
        self.answers, self.asked, self.wait = list(answers or [GRADES]), [], None

    def __call__(self, prompt, schema):
        self.asked.append(prompt)
        if self.wait:
            self.wait.wait(5)
        got = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, str) else json.dumps(got)


def gadgets(folder=None, *answers, stage=None, tried=None):
    model = Model(*answers)
    g = Gadgets(model, path=folder / ".jarvis_gadgets.json" if folder else None, user="Mohammed", try_out=tried or (lambda parts, kept: None), now=lambda: NOW)
    if stage is None:
        stage = Stage(SimpleNamespace(publish=lambda *a, **k: None))
        stage.window = lambda what: True
    g.stage = stage
    return g, model


def wait(g):
    until = time.time() + 5
    while g.busy() and time.time() < until:
        time.sleep(.01)
    assert not g.busy()


def built(folder=None, *answers, **kw):
    g, model = gadgets(folder, *answers, **kw)
    g.handle("make me a grade calculator")
    wait(g)
    return g, model, next(iter(g.tools))


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, what", [
    ("Make me a grade calculator", "grade calculator"), ("Jarvis, can you build me a little tip calculator please", "tip calculator"), ("make a random name picker for my class", "random name picker"),
    ("I want a unit converter", "unit converter"), ("build me a tool that splits a bill with a tip", "little tool"), ("create a chess clock", "chess clock"), ("make me a scoreboard for table tennis", "scoreboard"),
    ("make another grade calculator", "grade calculator"), ("give me a coin flipper", "coin flipper"), ("build me a revision tool that asks me the word and I press the answer", "revision tool")])
def test_what_is_asked_for(said, what):
    assert understand(said) == what


@pytest.mark.parametrize("said", [
    "make me a spreadsheet that works as a grade calculator", "make me a python calculator script", "open the calculator", "I need the calculator", "make a timer for ten minutes", "make me a five minute timer", "give me five minutes",
    "make me a playlist", "make me slides about calculators", "build me a vault for biology", "make me a document that compares converters", "make a website with a calculator", "make it louder", "what is a grade calculator",
    "show me a calculator in 3D", "make me a sandwich", "write a python tool that renames files", "create a reminder", "set a timer", "what's 15 percent of 80"])
def test_what_is_somebody_elses(said):
    assert understand(said) is None
    assert gadgets()[0].handle(said) is None


# ---------- what a model may write ----------
@pytest.mark.parametrize("tool", [GRADES, PICKER], ids=lambda t: t["name"])
def test_good_ones_are_read(tool):
    assert set(read(tool)) == {"body", "css", "js"}


def test_words_that_only_look_dangerous():
    js = 'const rows = { ws: [], notes: 1 }, hint = "Import duty. Cookie recipe, fetch the ball, Worker hours, and // a comment"; function check() { return ""; }'
    assert read({"body": "<p>7:30 a.m.</p>", "css": "", "js": js})["js"] == js


@pytest.mark.parametrize("body, css, js, why", [
    ("<script>1</script>", "", "", "script"), ('<img src="x">', "", "", "img"), ('<button onclick="go()">x</button>', "", "", "onclick"), ('<iframe></iframe>', "", "", "iframe"), ("<form><input></form>", "", "", "form"),
    ('<svg><use href="http://a.example/x"/></svg>', "", "", "href"), ('<input type="file">', "", "", "file"), ('<input type="password">', "", "", "password"), ('<p style="background:url(x)">x</p>', "", "", "style"), ("<div><p>x</p>", "", "", "never closed"),
    ('<p id="a"></p><p id="a"></p>', "", "", "twice"), ("", "p{background:URL(x)}", "", "css"), ("", "@import 'x';", "", "css"), ("", "p{b\\61 ckground:red}", "", "css"), ("", "</style><script>", "", "css"),
    ("", "", "fetch('/api/known')", "loaded or sent"), ("", "", "new WebSocket(x)", "loaded or sent"), ("", "", "location.href = x", "another page"), ("", "", "window.location = x", "another page"), ("", "", "window.open(x)", "outside itself"), ("", "", "parent.postMessage(1, '*')", "outside itself"),
    ("", "", "eval('1')", "made from text"), ("", "", "setTimeout('go()', 1)", "made from text"), ("", "", "import('x')", "modules"), ("", "", "document.createElement('iframe')", "element"), ("", "", "localStorage.a = 1", "storage"),
    ("", "", "x.innerHTML = '<script>1</script>'", "element"), ("", "", "const at = 'https://a.example/'", "address"), ("", "", "navigator.sendBeacon(x)", "loaded or sent"), ("", "", "alert(1)", "alert")])
def test_what_is_refused(body, css, js, why):
    with pytest.raises(CantUse, match=re.escape(why)):
        read({"body": body or "<p>hello</p>", "css": css, "js": js + "\nfunction check() { return ''; }"})


def test_it_has_to_check_itself():
    with pytest.raises(CantUse, match="check"):
        read({"body": "<p>x</p>", "css": "", "js": "let a = 1;"})


# ---------- the box ----------
def test_only_ours_and_the_one_that_was_read_may_run():
    parts = read(GRADES)
    whole, rules = page(parts, '{"goal":"</script><script>x"}'), policy(parts["js"])
    assert rules.startswith("sandbox allow-scripts; default-src 'none'") and "allow-same-origin" not in rules and "connect-src 'none'" in rules and "frame-src 'none'" in rules
    scripts = re.findall(r"<script>(.*?)</script>", whole, re.S)
    assert len(scripts) == 2 and scripts[1] == GUARD + parts["js"]
    allowed = re.search(r"script-src ([^;]*)", rules)[1]
    assert allowed.split() == [f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in (RELAY, *scripts)]  # no 'unsafe-inline', no 'self'
    assert "</script><script>x" not in whole  # what is typed can't end the script it is in


def test_an_error_is_placed_in_the_script_it_is_in():
    parts = read({"body": "<p>x</p>", "css": "", "js": "function check() {\n return '';\n}\nnope();"})
    before = page(parts).partition(f"<script>{GUARD}{parts['js']}")[0].count("\n")
    assert where(parts, f"nope is not defined (line {before + 4})") == "nope is not defined (line 4 of the script)"


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_trying_one_out():
    flags = ("--no-sandbox",) if CHROME.startswith("/opt/pw") else ()
    try_out(read(GRADES), '{"rows":[{"what":7}],"goal":null}', chrome=CHROME, flags=flags)
    for js, why in (("nope(); function check() { return ''; }", "nope is not defined"), ("function check() { return 'two and two is five'; }", "two and two is five"),
                    ("document.getElementById('x').style.width = '900px'; function check() { return ''; }", "wider")):
        with pytest.raises(CantUse, match=why):
            try_out(read({"body": '<p id="x">hello</p><p>there</p>', "css": "", "js": js}), chrome=CHROME, flags=flags)


def test_no_browser_is_not_the_tools_fault(tmp_path):
    with pytest.raises(NoBrowser):
        try_out(read(GRADES), chrome=str(tmp_path / "nothing"))


def test_the_frame_around_it():
    """What it says to the display is passed on, and it can't take itself, with what was typed, to any other page."""
    parts = read({"body": '<p id="x">hello</p>', "css": "", "js": "function check() { return ''; }"})
    around = framed(parts, '{"q":"\\"><script>x</script>"}')
    assert re.findall(r"<script>(.*?)</script>", around, re.S) == [RELAY] and around.count("<iframe") == 1  # nothing gets out of srcdoc="..."
    assert html.unescape(re.search(r'srcdoc="([^"]*)"', around)[1]) == page(parts, '{"q":"\\"><script>x</script>"}')


# ---------- the display's server ----------
def test_the_page_and_what_comes_back(tmp_path):
    g, _, key = built(tmp_path)
    hud = Hud(load_config("config.yaml"), weather=None, port=0)
    hud.start(open_window=False)
    try:
        hud.brain = types.SimpleNamespace(gadgets=g)
        url = f"http://127.0.0.1:{hud.port}"

        def send(what, origin=url):
            r = urllib.request.Request(f"{url}/api/gadget", json.dumps(what).encode(), {"Content-Type": "application/json", "Origin": origin})
            return json.load(urllib.request.urlopen(r))["ok"]
        got = urllib.request.urlopen(f"{url}/api/gadget?n={key}&v=1")
        rules = got.headers.get_all("Content-Security-Policy")
        assert "frame-ancestors 'self'" in rules and any(r.startswith("sandbox allow-scripts;") for r in rules) and got.headers["X-DNS-Prefetch-Control"] == "off"
        assert "camera=()" in got.headers["Permissions-Policy"]
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{url}/api/gadget?n=nothing")
        # nothing in a frame of his page may go elsewhere
        home = urllib.request.urlopen(url)
        assert any(r.startswith("frame-src 'self' https://www.youtube-nocookie.com/embed/") for r in home.headers.get_all("Content-Security-Policy"))
        kept = json.dumps({"rows": ["é" * 15_000]}, ensure_ascii=False)
        assert send({"do": "save", "key": key, "v": 1, "text": kept}) and g.tools[key]["kept"] == kept
        for bad in ({"do": "save", "key": key, "v": 2, "text": "{}"}, {"do": "save", "key": key, "v": 1, "text": "not json"}, {"do": "save", "key": key, "v": 1, "text": f'"{"x" * 20_000}"'}, {"do": "save", "key": key, "v": 1, "text": '"\ud800"'}, {"do": "save", "key": [key], "v": 1, "text": "{}"},
                    {"do": "delete", "key": key, "v": 1, "text": ""}, {}):
            assert not send(bad)
        assert g.tools[key]["kept"] == kept
        with pytest.raises(urllib.error.HTTPError) as e:  # the frame itself has no address, so it isn't trusted here
            send({"do": "save", "key": key, "v": 1, "text": "{}"}, origin="null")
        assert e.value.code == 403
    finally:
        hud.server.shutdown()


# ---------- building ----------
def test_it_is_built_tried_and_put_up(tmp_path):
    tried = []
    g, model = gadgets(tmp_path, tried=lambda parts, kept: tried.append(kept))
    model.wait = threading.Event()
    said = g.handle("Make me a grade calculator")
    assert "building it now" in said and g.stage.card["state"] == "making"
    model.wait.set()
    wait(g)
    assert g.stage.card["kind"] == "gadget" and g.stage.card["title"] == "Grade calculator" and tried == [""]
    assert not any(c.get("state") == "making" for c in g.stage.cards)
    told = []
    g.announce = lambda text, card=None: told.append(text)
    g.tell()
    assert told == ["Your grade calculator is on my screen, Mohammed. Put in each grade and what it counts for, and it shows your average and what you need on the rest."]
    again, _ = gadgets(tmp_path)
    assert [t["name"] for t in again.tools.values()] == ["Grade calculator"]
    assert "Here it is" in again.handle("open my grade calculator") and again.showing()


def test_one_that_fails_goes_back_to_the_model():
    bad = {**GRADES, "js": GRADES["js"] + "\nfetch('/x')"}
    times = []

    def tried(parts, kept):
        times.append(1)
        if len(times) == 1:
            raise CantUse("check() found: 84 is not 85")
    g, model, key = built(None, bad, GRADES, GRADES, tried=tried)
    assert len(model.asked) == 3 and "nothing can be loaded or sent" in model.asked[1] and "84 is not 85" in model.asked[2] and g.tools[key]


def test_one_that_never_works_isnt_kept():
    g, model = gadgets(None, "sorry, no")
    g.handle("make me a grade calculator")
    wait(g)
    assert len(model.asked) == 3 and not g.tools and g.stage.card["state"] == "failed"
    assert "didn't work, so I haven't kept it" in g._tell(g.jobs[0])


def test_without_a_browser_he_says_it_wasnt_tried():
    def nowhere(parts, kept):
        raise NoBrowser("none")
    g, _, _ = built(tried=nowhere)
    assert "couldn't try it out" in g._tell(g.jobs[0])


def test_a_full_plan_waits():
    g, _ = gadgets(None, CodexError("full", "limit"), GRADES)
    g.handle("make me a grade calculator")
    time.sleep(.1)
    assert g.jobs[0]["state"] == "waiting" and g.jobs[0]["put_off"] == "limit"


def test_calling_it_off():
    g, model = gadgets()
    model.wait = threading.Event()
    g.handle("make me a grade calculator")
    assert g.handle("how's the grade calculator coming along").startswith(("It's being written", "It's next"))
    assert "stopped" in g.handle("stop making the grade calculator") and not g.jobs and g.stage.card is None
    model.wait.set()
    wait(g)
    assert not g.tools


def test_no_more_than_a_few_at_once():
    g, model = gadgets()
    g._go = lambda: None
    for n in range(QUEUE):
        assert "building" in g.act("make", f"Tool {n}", f"a tool for {n}")
    assert "to do already" in g.act("make", "One more", "one more")


# ---------- one that is there ----------
def test_changing_it(tmp_path):
    g, model, key = built(tmp_path, GRADES, {**GRADES, "css": "p{color:red}"})
    g.from_page({"do": "save", "key": key, "v": 1, "text": '{"goal":"90","rows":[{"what":"Secret subject"}]}'})
    assert "Changing it now" in g.handle("add a box for the exam weight")
    wait(g)
    assert "exam weight" in model.asked[1] and GRADES["js"][:60] in json.loads(re.search(r"^\{.*\}$", model.asked[1], re.M)[0])["js"]
    assert "Secret subject" not in "".join(model.asked)  # what was typed is nobody's business
    tool = g.tools[key]
    assert tool["v"] == 2 and tool["parts"]["css"] == "p{color:red}" and "Secret subject" in tool["kept"] and g.stage.card["v"] == 2
    assert not g.from_page({"do": "save", "key": key, "v": 0, "text": "{}"})  # the page of a version long gone
    assert "as it was before" in g.handle("go back to how it was") and g.tools[key]["parts"]["css"] == GRADES["css"] and "Secret subject" in g.tools[key]["kept"]
    assert "changed your grade" not in (g.handle("make the volume louder") or "")


def test_one_that_goes_wrong_is_mended():
    g, model, key = built()
    assert "What's wrong with it" in g.handle("fix it")
    g.from_page({"do": "broke", "key": key, "v": 1, "text": "x is not defined"})
    assert g.stage.card["broke"]
    assert "Mending it" in g.handle("fix my grade calculator")
    wait(g)
    assert "x is not defined" in model.asked[1] and not g.tools[key]["broke"] and not g.stage.card["broke"]


def test_the_others_things_stay_theirs():
    g, _, _ = built()
    for said in ("make it louder", "turn it up", "add a reminder for six", "add milk to my shopping list", "what's the weather", "make it a document", "stop", "open the calculator", "open Spotify", "delete that email", "call Dad", "make the lights blue", "open Word",
                 "remove the last event from my calendar", "next", "make this window bigger"):
        assert g.handle(said) is None, said


def test_names_lists_and_closing():
    g, _, key = built()
    assert g._renamed("the grade calculator lucky wheel".split(), "") == (key, "lucky wheel")
    assert "called Marks" in g.handle("call it Marks") and g.stage.card["title"] == "Marks"
    assert "Gone" in g.handle("close it") and not g.showing()
    assert "marks" in g.handle("show me my tools") and "Marks" in g.card["text"]
    assert "Here it is" in g.handle("open marks") and "gone" in g.handle("delete my marks tool") and not g.tools
    assert "None yet" in g.handle("what tools do I have")


def test_asked_from_the_phone():
    g, _, key = built()
    g.stage.hide("card")
    g.far = lambda: True
    assert "only works on my screen" in g.handle("open my grade calculator") and not g.showing()


def test_a_file_that_was_meddled_with(tmp_path):
    g, _, key = built(tmp_path)
    kept = json.loads(g.file.read_text(encoding="utf-8"))
    kept["tools"][key]["parts"]["js"] = "fetch('https://a.example/')\nfunction check() { return ''; }"
    g.file.write_text(json.dumps(kept), encoding="utf-8")
    assert not gadgets(tmp_path)[0].tools
    g.file.write_text("{", encoding="utf-8")
    assert not gadgets(tmp_path)[0].tools and g.file.with_suffix(".unreadable").exists()


# ---------- with the rest of him ----------
@pytest.fixture
def brain(tmp_path):
    b = Brain(load_config("config.yaml"), ask=lambda *a, **k: "no", actions=ActionRunner(SimpleNamespace(), None))
    stage = Stage(SimpleNamespace(publish=lambda *a, **k: None))
    stage.window = lambda what: True
    b.show_on(stage)
    b.use_gadgets(gadgets(tmp_path, stage=stage)[0])
    b.gadgets.did = b._tool_done
    return b


def test_by_voice_and_undone(brain):
    g = brain.gadgets
    assert "building it now" in say(brain, "Make me a grade calculator")
    wait(g)
    key = next(iter(g.tools))
    g.from_page({"do": "save", "key": key, "v": 1, "text": '{"goal":"90"}'})
    assert "gone" in say(brain, "delete my grade calculator") and not g.tools
    assert "back" in say(brain, "undo that") and g.tools[key]["kept"] == '{"goal":"90"}'
    say(brain, "call my grade calculator Marks")
    assert g.tools[key]["name"] == "Marks" and "Grade calculator" in say(brain, "undo that") and g.tools[key]["name"] == "Grade calculator"


def test_undo_right_after_he_said_it_is_changed(brain):
    g = brain.gadgets
    say(brain, "make me a grade calculator")
    wait(g)
    g.ask.answers = [{**GRADES, "css": "p{color:red}"}]
    say(brain, "make it show letters too")
    wait(g)
    key = next(iter(g.tools))
    g._tell(g.jobs[-1])
    say(brain, "undo that")
    assert g.tools[key]["parts"]["css"] == GRADES["css"]


def test_the_planners_action(brain):
    assert "little_tool" not in planner_prompt("x", user="M", name="Jarvis") and "Grade calculator (on your" in planner_prompt("x", user="M", name="Jarvis", gadgets="Grade calculator (on your display now)")
    hands = brain.actions
    kind, said = hands._do(Action("little_tool", "make", "a thing where I put in my hours and it says my pay", to="Pay calculator"))[:2]
    assert kind == "data" and "building" in said and brain.gadgets.jobs[-1]["name"] == "Pay calculator"


def test_it_is_only_what_was_talked_about_last(brain):
    g = brain.gadgets
    say(brain, "make me a grade calculator")
    wait(g)
    say(brain, "open my grade calculator")
    assert "Changing it" in say(brain, "make it show letters too")
    wait(g)
    say(brain, "what time is it?")
    say(brain, "what's the date?")
    assert not (r := brain.instant("make it seven")) or r.details.get("local") != "little_tool"


# ---------- what a review found ----------
def named(g, *names):
    for n, name in enumerate(names):
        g.put(f"k{n}", {"name": name, "about": "", "asked": "", "made": NOW.isoformat(), "v": 1, "rev": f"r{n}", "kept": "", "broke": "", "gone": "", "before": None, "parts": read(GRADES)})


def test_a_card_that_isnt_up_is_kept_right():
    g, _, key = built()
    for change in (lambda: (g.change(key, "round it up"), wait(g)), lambda: g.back(key), lambda: (setattr(g, "game", lambda: "Chess"), g.change(key, "round it up"), wait(g))):
        g.stage.put_up("Another", "words")
        change()
        card = next(c for c in g.stage.cards if c.get("page") == key)
        assert card["v"] == g.tools[key]["v"] and not card["busy"] and g.stage.card["title"] == "Another"


def test_what_is_typed_while_it_changes_is_kept():
    g, _, key = built()
    g.change(key, "round it up")
    wait(g)
    send = lambda v, text: g.from_page({"do": "save", "key": key, "v": v, "text": text})
    assert send(1, '"late"') and g.tools[key]["kept"] == '"late"'
    assert send(2, '"new"') and not send(1, '"later still"') and g.tools[key]["kept"] == '"new"'


def test_the_right_tool_is_meant():
    g, _ = gadgets()
    g._go = lambda: None
    named(g, "Tip calculator", "Tip splitter", "Bill calculator", "Word counter", "Calculator")
    g.handle("make the tip splitter round up")
    assert g.jobs[-1]["change"] == "k1"
    assert g.handle("make my bill splitter show the tip per person") is None
    for said in ("open word", "remove the tip", "delete the tip", "open the calculator"):
        assert g.handle(said) is None, said
    assert "Here it is" in g.handle("open my calculator") and g.showing() == "k4"
    g.open("k0")
    g.change("k1", "round it up")
    assert "tip splitter is gone" in g.handle("delete it")  # the one talked about, not the one that is up


def test_two_alike_are_not_guessed_at():
    g, _ = gadgets()
    g._go = lambda: None
    named(g, "Name picker", "Name wheel")
    assert g.handle("delete my name tool") is None and "building" in g.handle("make me a name generator")


def test_renamed_or_put_back_while_it_changes():
    g, model, key = built()
    model.wait = threading.Event()
    g.change(key, "round it up")
    while len(model.asked) < 2:
        time.sleep(.01)
    g.rename(key, "Marks")
    model.wait.set()
    wait(g)
    assert g.tools[key]["name"] == "Marks" and g.tools[key]["v"] == 2
    model.wait = threading.Event()
    g.change(key, "show letters")
    while len(model.asked) < 3:
        time.sleep(.01)
    g.back(key)
    rev = g.tools[key]["rev"]
    model.wait.set()
    wait(g)
    assert len(model.asked) == 4 and g.tools[key]["before"]["rev"] == rev  # it began again, from the one that was brought back


def test_stopping_is_about_the_last_thing_asked(brain):
    brain.gadgets._go = lambda: None
    say(brain, "make me a grade calculator")
    say(brain, "what time is it?")
    say(brain, "what's the date?")
    brain.instant("cancel that")
    assert brain.gadgets.jobs


def test_closing_him_stops_the_queue():
    g, _ = gadgets()
    g.stage = None
    g.close()
    assert g._closing


def test_one_that_is_done_during_another_request_is_told_once(brain):
    g = brain.gadgets
    with brain.deeds.request(new=True):
        g.make("make me a grade calculator", "grade calculator")
        wait(g)
        brain.deeds.did("turned the lights blue", why="no")
    assert sum("grade calculator" in d.did and d.how and d.how["do"] == "gadgets" for d in brain.deeds.items) == 1
    brain.deeds.undo_last()
    assert g.tools
