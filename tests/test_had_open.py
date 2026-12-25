""" "What was that site I saw on Tuesday?": keeping what was open for a month, and finding it from half a memory."""
import json
from datetime import datetime, timedelta

import pytest

from test_whats_open import CHEM, World, vaults  # noqa: F401
from jarvis.had_open import SAVE_SECONDS, HadOpen, parse
from jarvis.whats_open import Eyes, WhatsOpen

NOW = datetime(2026, 12, 25, 15, 0)  # a Friday
ROMAN = ("Roman aqueducts and how they carried water - History Today", "https://www.historytoday.com/roman-aqueducts")
BREAD = ("Easy sourdough for beginners | The Loaf", "https://www.theloaf.example/sourdough")
CORAL = ("Why coral bleaches - Ocean News", "https://ocean.example/coral")
FILM = ("How volcanoes work - YouTube", "https://www.youtube.com/watch?v=abc")


class Month(World):
    """The watcher with its month, and a model that answers `picks` when it is asked."""
    def __init__(self, tmp_path):
        self.history_file, self.prompts, self.picks, self.opened, self.copied = tmp_path / "had_open.json", [], [], [], []
        super().__init__(tmp_path)

    def start(self):
        super().start()

        def ask(prompt, schema):
            self.prompts.append(prompt)
            if isinstance(self.picks, Exception):
                raise self.picks
            return json.dumps({"numbers": self.picks})
        self.had = HadOpen(self.history_file, clock=lambda: self.time, ask=ask)
        self.had.watch, self.watch.history = self.watch, self.had
        self.had.open = lambda e: self.watch.open_one(e, self.ws)
        self.had.copy = self.copied.append

    def at(self, when: datetime, *pages, minutes=2):
        """Each of these in front for a while, from then on."""
        self.time = when.timestamp()
        for title, url in pages:
            self.use(self.desk.browser((title, url)), minutes)
        self.desk.all = []
        self.time = NOW.timestamp()

    def ask(self, text, **kw):
        """As brain.py does: at once if it can be told, else with a model."""
        return self.had.handle(text, **kw) or (self.had.by_model(text, there=kw.get("there", True)) if self.had.for_model(text) else None)


@pytest.fixture
def month(tmp_path):
    m = Month(tmp_path)
    m.at(datetime(2026, 12, 22, 16, 0), ROMAN)
    m.at(datetime(2026, 12, 23, 18, 0), BREAD, FILM)
    m.at(datetime(2026, 12, 24, 10, 0), CORAL)
    return m


# ---------- understanding ----------
@pytest.mark.parametrize("said, do, kind, words, when", [
    ("What was that site I saw on Tuesday?", "find", "site", "", "on Tuesday"), ("Hey Jarvis, what was that website I was looking at yesterday about bridges?", "find", "site", "bridges", "yesterday"),
    ("Find the article I was reading last week about coral bleaching", "find", "page", "coral bleaching", "last week"), ("open the page about moles I had open on Monday", "open", "page", "moles", "on Monday"),
    ("what was the name of that site I was on last night", "find", "site", "", "last night"), ("what site was I on on Tuesday night", "find", "site", "", "on Tuesday night"), ("which website did I visit about bread", "find", "site", "bread", ""),
    ("where did I read about coral bleaching", "find", "", "coral bleaching", ""), ("what was I watching last night", "find", "video", "", "last night"), ("what was that site from last weekend", "find", "site", "", "last weekend"),
    ("There was a site I saw on Tuesday about bread, what was it?", "find", "site", "bread", "on Tuesday"), ("I saw a recipe yesterday with chickpeas, can you find it?", "find", "page", "chickpeas", "yesterday"),
    ("find those shoes I was looking at yesterday", "find", "", "shoes", "yesterday"), ("open the essay I was reading on Tuesday", "open", "file", "", "on Tuesday"), ("get me that reddit thread I had open about an hour ago", "find", "page", "reddit", "about an hour ago"),
    ("do you remember that page I was on last Friday with the periodic table?", "find", "page", "periodic table", "last Friday"), ("bring back that tab I had open earlier", "open", "page", "", "")])
def test_understood(said, do, kind, words, when):
    a = parse(said, NOW)
    assert a and (a.do, a.kind, " ".join(a.words), a.when) == (do, kind, words, when)


@pytest.mark.parametrize("said", [
    "what's that site where you can make flowcharts", "find me a site about bread", "what was the email I was reading yesterday", "open the document I was working on", "find the photo I saw yesterday", "what did I do yesterday?", "open YouTube",
    "find the page about moles I had open and send it to Omar", "what was that place I found on the map", "show me the project I was looking at", "what is the best site for bread", "what was the thing Omar said I was on about",
    "open the page I had open on my Mac", "what was the message I saw this morning", "read me the page I had open", "where was I?", "what was I working on last night?", "what was the homework I was looking at yesterday"])
def test_not_this(said):
    assert parse(said, NOW) is None


@pytest.mark.parametrize("said, a, b", [
    ("on Tuesday", (22, 4), (23, 4)), ("last night", (24, 17), (25, 4)), ("this morning", (25, 4), (25, 12)), ("on Tuesday evening", (22, 16), (23, 4)), ("last weekend", (18, 4), (21, 4)), ("two days ago", (23, 4), (24, 4)), ("the day before yesterday", (23, 4), (24, 4)),
    ("an hour ago", (25, 13), (25, 14))])
def test_the_time_that_is_meant(said, a, b):
    ask = parse(f"what was that site I saw {said}", NOW)
    assert [(d.day, d.hour) for d in map(datetime.fromtimestamp, (ask.since, ask.until))] == [a, b]


# ---------- finding ----------
def test_by_the_day(month):
    assert month.ask("What was that site I saw on Tuesday?") == "That was Roman aqueducts and how they carried water on historytoday.com, on Tuesday at 4:02 PM, sir. Shall I open it?"
    assert "historytoday" in month.had.card["text"] and month.had.card["private"] and "https" not in month.had.card["text"]
    assert month.ask("yes") == "Here's Roman aqueducts and how they carried water on historytoday.com, sir."
    assert month.desk.opened[-1] == (ROMAN[1], "Profile 4") and not month.prompts


def test_by_a_word_of_it(month):
    assert "sourdough" in month.ask("what was that page I saw about sourdough")
    assert "volcanoes" in month.ask("which video did I watch about volcanoes") and not month.prompts
    assert month.ask("open the page about coral I had open yesterday").startswith("Here's Why coral bleaches")


def test_the_wrong_day_is_said_so(month):
    month.picks = []
    said = month.ask("what was that site I saw on Tuesday about coral")
    assert said == "Not on Tuesday, sir, but you had Why coral bleaches on ocean.example open yesterday at 10:02 AM. Shall I open that?"
    assert month.ask("yes please").startswith("Here's Why coral")


def test_several(month):
    said = month.ask("what was that site I saw on Wednesday?")
    assert said.startswith("It could be one of these on Wednesday, sir: ") and " or " in said and said.endswith("Which one shall I open?")
    second = month.had._list[1][1]
    assert month.ask("the second one").startswith(f"Here's {second['name']}") and month.desk.opened[-1][0] == second["key"]


def test_not_that_one(month):
    month.ask("what was that site I saw on Wednesday?")
    assert month.ask("none of them").startswith("Then tell me more")
    assert "volcanoes" in month.ask("it was about volcanoes")
    assert "one I can find" in month.ask("not that one")


def test_in_other_words_a_model_looks(month):
    """Titles, sites and times go to it, and nothing else."""
    text = "what was that site I saw this week about old water pipes"
    assert month.had.handle(text) is None and not month.prompts
    ask = month.had.for_model(text)
    n = [e["site"] for e in month.had._some(ask)].index("historytoday.com") + 1
    month.picks = [n, 99, n]
    assert month.had.by_model(text).startswith("That was Roman aqueducts")
    assert "old water pipes" in month.prompts[0] and "Roman aqueducts" in month.prompts[0] and "https://" not in month.prompts[0] and "/roman-aqueducts" not in month.prompts[0]
    assert month.ask("yes").startswith("Here's Roman")


def test_no_model_to_be_had(month):
    month.picks = OSError("no internet")
    assert "can't find that" in month.ask("what was that site I saw this week about cheap plumbing")
    assert "Roman aqueducts" in month.ask("what was that site I saw this week about roman plumbing")


def test_only_what_is_surely_about_this_gets_a_no(month):
    assert month.ask("open the pdf about enzymes I was reading on Tuesday") is None  # files.py may have it
    month.had.ask = None
    assert month.ask("where did I read about enzymes") is None
    assert "can't find" in month.ask("what was that site I saw about enzymes")


def test_an_everyday_site_and_a_search_come_last(month):
    for day in range(16, 25):
        month.at(datetime(2026, 12, day, 20, 0), ("Home feed", "https://everyday.example/"), minutes=30)
    month.at(datetime(2026, 12, 22, 19, 0), ("aqueducts - Google Search", "https://www.google.com/search?q=aqueducts"), minutes=30)
    month.ask("what was that site I saw on Tuesday?")
    assert [e["site"] for e in month.had._list[1]][0] == "historytoday.com"
    assert month.ask("what was that page I saw about aqueducts").startswith("That was Roman aqueducts")


def test_the_last_one(month):
    assert "coral" in month.ask("open the last site I was on")
    assert month.desk.opened[-1][0] == CORAL[1]


def test_still_open(month):
    w = month.desk.browser(CORAL)
    other = month.essay()
    month.use(other, 1)
    assert "was still open" in month.ask("open the page about coral I had open")
    assert month.desk.front() == w.id


def test_a_tab_behind_another_is_opened_afresh(month):
    month.desk.browser(("News", "https://news.example/"), CORAL)
    assert month.ask("open the page about coral I had open").startswith("Here's") and month.desk.opened[-1][0] == CORAL[1]


def test_a_file(month):
    month.time = datetime(2026, 12, 22, 17, 0).timestamp()
    month.use(month.essay(), 3)
    month.desk.all, month.time = [], NOW.timestamp()
    assert "Macbeth essay" in month.ask("what was that document I had open on Tuesday")
    month.ask("yes")
    assert month.desk.opened[-1].endswith("Macbeth essay.docx")
    (month.docs / "Macbeth essay.docx").unlink()
    month.desk.all = []
    assert "isn't there any more" in month.ask("open the document about macbeth I had open on Tuesday")


def test_from_the_phone_it_only_tells(month):
    said = month.ask("what was that site I saw on Tuesday?", there=False)
    assert "Shall I" not in said and "Roman" in said
    assert "at the computer" in month.ask("open it", there=False) and not month.desk.opened


def test_the_link(month):
    month.ask("what was that site I saw on Tuesday?")
    assert "clipboard" in month.ask("copy the link") and month.copied == [ROMAN[1]]


def test_a_yes_to_something_else(month):
    month.ask("what was that site I saw on Tuesday?")
    assert month.had.handle("yes", asking=True) is None and month.had.handle("yes") is None and not month.desk.opened
    month.ask("what was that site I saw on Tuesday?")
    assert month.had.handle("what time is it") is None and month.had.handle("yes") is None
    month.ask("what was that site I saw on Tuesday?")
    month.time += 600
    assert month.had.handle("yes") is None


# ---------- keeping ----------
def test_what_is_never_kept(month):
    before = len(month.had.things)
    month.at(NOW - timedelta(hours=1), ("Your results - Gmail", "https://mail.google.com/mail/u/0/#inbox/1"), ("(3) WhatsApp", "https://web.whatsapp.com/"), ("Direct", "https://www.instagram.com/direct/t/1"),
             ("Sign in", "https://accounts.google.com/signin"), ("My bank", "https://online.mybank.com/"))
    w = month.desk.browser(("Secret", "https://secret.example/"))
    month.desk.hidden.add(w.id)  # a private window
    month.use(w)
    month.watch.playing = lambda: True
    month.use(month.desk.browser(("In a game", "https://game.example/")))
    assert len(month.had.things) == before


def test_a_month_and_no_more_and_over_a_restart(month):
    month.watch.close()
    month.start()
    assert "Roman" in month.ask("what was that site I saw on Tuesday?")
    month.time = (NOW + timedelta(days=28, hours=16)).timestamp()
    month.use(month.desk.browser(("New", "https://new.example/")), SAVE_SECONDS / 60 + 1)
    assert {e["site"] for e in month.had.things.values()} == {"ocean.example", "new.example"}


def test_a_second_visit_is_a_second_time(month):
    month.at(datetime(2026, 12, 24, 20, 0), ROMAN)
    assert "Tuesday" in month.ask("what was that site I saw on Tuesday?") and "yesterday at 8" in month.ask("what was that site I saw about aqueducts")
    assert len(month.had.things["page", ROMAN[1]]["seen"]) == 2


def test_it_begins_with_the_week_there_is_already(month):
    month.watch.close()
    month.history_file.unlink()
    month.start()
    month.had.begin_with(month.watch.sessions)
    assert "Roman" in month.ask("what was that site I saw on Tuesday?")
    old = month.ask("what was that site I saw two weeks ago about padel")
    assert "since Tuesday 22 December" in old


def test_a_broken_file_is_no_trouble(month):
    for text in ("[1, 2", "[]", '{"things": [{"kind": "page"}]}'):
        month.history_file.write_text(text)
        month.start()
        assert not month.had.things


@pytest.mark.parametrize("url", ["https://outlook.live.com/mail/0/", "https://outlook.office365.com/mail", "https://chat.google.com/room/1", "https://team.slack.com/archives/1", "https://discord.com/channels/1", "https://x.com/i/chat/1",
                                 "https://www.reddit.com/chat/room/1", "https://www.icloud.com/mail/", "https://mail.google.com/mail/u/0", "https://app.fastmail.com/mail/Inbox"])
def test_mail_and_chats_are_not_kept(url):
    site = url.split("/")[2].removeprefix("www.")
    assert not HadOpen._kept("page", url, site)
    assert HadOpen._kept("page", "https://www.reddit.com/r/padel", "reddit.com") and HadOpen._kept("page", "https://www.dailymail.co.uk/news", "dailymail.co.uk")


# ---------- forgetting ----------
def test_forgotten_while_it_is_still_in_front(month):
    w = month.desk.browser(ROMAN)
    month.use(w, 1)
    month.ask("what was that page I saw about aqueducts")
    month.ask("forget that page")
    month.use(w, 5)
    month.watch.close()
    assert "aqueducts" not in month.history_file.read_text(encoding="utf-8") + month.file.read_text(encoding="utf-8")
    month.use(month.desk.browser(CORAL), 1)
    month.use(w, 1)  # gone back to, so it is seen anew
    assert ("page", ROMAN[1]) in month.had.things


def test_deleting_all_of_it_on_the_page_of_what_he_keeps(month):
    month.had.wipe()
    assert not month.had.things and not month.watch.sessions


def test_what_isnt_more_about_it(month):
    month.ask("what was that site I saw on Tuesday?")
    for text in ("I was on the phone with Omar", "that was about it thanks", "I was about to ask how tall is Everest", "something for dinner", "it was on the news yesterday", "it was great"):
        month.ask("what was that site I saw on Tuesday?")
        assert month.had.handle(text) is None and not month.had.for_model(text), text


def test_a_model_never_opens_one_by_itself(month):
    month.picks = [1]
    assert month.ask("open the page about old plumbing I had open on Tuesday").endswith("Shall I open it?") and not month.desk.opened


def test_vague_times():
    days = lambda s: [datetime.fromtimestamp(x).day for x in (parse(f"what was that site I saw {s}", NOW).since, parse(f"what was that site I saw {s}", NOW).until)]  # noqa: E731
    assert days("a few days ago") == [19, 24] and days("a couple of days ago") == [22, 25] and days("at the weekend") == [18, 21]


def test_forgetting_one(month):
    month.ask("what was that site I saw on Tuesday?")
    assert month.ask("forget that page").startswith("Forgotten")
    kept = month.history_file.read_text(encoding="utf-8") + month.file.read_text(encoding="utf-8")
    assert "aqueducts" not in kept and "sourdough" in kept


def test_forgetting_all_of_it(month):
    month.say("forget what I had open")
    assert not month.had.things and "aqueducts" not in month.history_file.read_text(encoding="utf-8")
    month.say("stop keeping track of what I open")
    month.use(month.desk.browser(CORAL))
    assert not month.had.things and "not keeping track" in month.ask("what was that site I saw on Tuesday?")
    assert month.ask("where did I read about coral") is None


def test_what_is_dropped_elsewhere_goes_here_too(month):
    month.had.drop(lambda text: "coral" in text.lower())
    assert CORAL[1] not in {k for _, k in month.had.things} and len(month.had.things) == 3
    from jarvis.known import _drop_open, _id

    _drop_open(month.watch, {_id(month.watch.sessions[0]["start"])})  # Tuesday's sitting, on the page of what he keeps
    assert ROMAN[1] not in {k for _, k in month.had.things} and len(month.had.things) == 2


# ---------- through Jarvis ----------
def test_through_jarvis(month, tmp_path, monkeypatch):
    import together

    (tmp_path / "all").mkdir()
    brain, _ = together.everything(tmp_path / "all", monkeypatch)
    brain.workspaces = brain.actions.workspaces = month.ws
    brain.whats_open = month.watch
    copy = month.had.copy
    brain.use_had_open(month.had)
    month.had.copy = copy
    assert together.owner(brain, "What was that site I saw on Tuesday?").startswith("had_open: That was Roman")
    assert together.owner(brain, "yes").startswith("had_open: Here's Roman")
    together.owner(brain, "What was that site I saw on Tuesday?")
    brain.history.append(("what's the capital of Peru", "Lima, sir."))  # by a model
    assert not together.owner(brain, "yes").startswith("had_open")
    from jarvis.config import Route

    month.had.route, text = Route("had_open", "", "x"), "what was that site I saw on Tuesday about old water pipes?"
    assert brain.instant(text) is None and brain.route(text).route == "had_open"
    d = brain.local_route(text)
    assert d.route == "had_open"
    month.picks = [1]
    reply = brain.answer(text, d)
    assert reply.text.startswith("That was Roman") and reply.card and brain.history.last() == reply.text
    brain._drop(lambda t: "aqueducts" in t)
    assert ROMAN[1] not in {k for _, k in month.had.things}


def test_a_step_of_a_plan(month):
    import types

    from jarvis import own_jobs

    brain = types.SimpleNamespace(had_open=month.had, on_schedule=False, away_speaker=None)
    said, card = own_jobs.do(brain, "had_open", "find the page I had open about coral")
    assert "Why coral bleaches" in said and card["key"] == "had_open"


def test_switched_off(tmp_path):
    import types

    from jarvis.had_open import make_had_open

    kept = tmp_path / ".jarvis_had_open.json"
    kept.write_text("{}")
    cfg = types.SimpleNamespace(raw={"whats_open": {"history_days": 0}}, codex={}, path=lambda p: tmp_path)
    assert make_had_open(cfg, types.SimpleNamespace(whats_open=WhatsOpen(Eyes(None), file=tmp_path / "open.json"))) is None and not kept.exists()
