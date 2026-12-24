"""The Daily Jarvis (jarvis/paper.py): only what is known, news exactly as published, and on paper only when asked."""
import types
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import pytest

import together
from jarvis import news, printing
from jarvis.actions.runner import Action, Plan
from jarvis.briefing import Briefing
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.news import Story
from jarvis.paper import FRESH, MOST_TOPICS, Paper, asked, headline, make_pdf
from jarvis.paper_page import page
from jarvis.printing import NoPrinter, pick
from jarvis.puzzle import answers, sudoku

NS = types.SimpleNamespace
NOW = datetime(2026, 12, 24, 6, 58)


def at(hour, minute=0, days=0):
    return datetime(2026, 12, 24, hour, minute) + timedelta(days=days)


def lesson(hour, subject):
    return {"subject": subject, "start": at(hour), "end": at(hour, 55), "room": "B12", "period": hour}


def event(title, hour, days=0, all_day=False):
    return {"subject": title, "start": at(hour, days=days), "end": at(hour, 30, days), "all_day": all_day, "location": ""}


class School:
    def lessons(self, day):
        return [lesson(8, "Physics"), lesson(13, "Economics")] if day == NOW.date() else [lesson(9, "Maths")]

    def due_items(self, days):
        return [{"title": "Beam table", "subject": "Physics", "due": at(23), "overdue": False}, {"title": "Old poster", "subject": "Art", "due": at(9, days=-4), "overdue": True}]

    def tests(self, days):
        return [{"title": "Paper 1", "subject": "English", "when": at(9, days=3)}]


STORY = Story("Lights go up <b>early</b>", "Sample Times", "https://example.com/a?b=1&c=2", at(5), "They went up on Tuesday.")


def paper(tmp_path, now=NOW, found=([("World", [STORY])], []), school=None, events=(event("Padel", 18),), stage=None, printer=None, **more):
    clock = [now]
    outlook = NS(events=lambda *a, **k: list(events))
    briefing = Briefing(school=school or School(), outlook=outlook, reminders=NS(coming=lambda: [NS(kind="reminder", at=at(16), what="call mum")]), now=lambda: clock[0])
    brain = NS(briefing=briefing, weather=None, trips=None, deeds=None, stage=stage, gaming=None, away_speaker=None)
    asked_for, printed = [], []

    def gather(sections, topics, *rest):
        asked_for.append(topics)
        return found
    p = Paper(brain, path=tmp_path / "p.json", folder=tmp_path / "newspaper", user="Mohammed", now=lambda: clock[0], news=gather,
              to_pdf=lambda source, out: out.write_text(source.read_text(encoding="utf-8"), encoding="utf-8"), printer=printer or (lambda pdf: printed.append(pdf) or "HP Envy"), **more)
    p.clock, p.asked_for, p.printed = clock, asked_for, printed
    return p


# ---------- what is meant ----------
@pytest.mark.parametrize("said, what", [
    ("print my paper", ("print", "")), ("Jarvis, can you print my newspaper please?", ("print", "")), ("Print me a fresh newspaper", ("new print", "")), ("print the morning paper", ("print", "")),
    ("show my paper", ("show", "")), ("show me my newspaper", ("show", "")), ("The Daily Jarvis", ("show", "")), ("open the morning paper", ("show", "")), ("make me a new newspaper", ("new", "")),
    ("put the paper away", ("away", "")), ("close the newspaper", ("away", "")), ("I'm done with the paper", ("away", "")),
    ("follow padel in my paper", ("follow", "padel")), ("Add Real Madrid to my newspaper", ("follow", "Real Madrid")), ("follow news about GTA VI", ("follow", "GTA VI")),
    ("put news about Formula 1 in my paper", ("follow", "Formula 1")), ("take padel out of my paper", ("unfollow", "padel")), ("stop following GTA VI", ("unfollow", "GTA VI")),
    ("what do I follow in my paper?", ("following", "")),
    # school papers, and the rest of life
    ("open my paper", None), ("mark my paper", None), ("print my economics paper", None), ("print paper 1", None), ("show me paper 2", None), ("add a conclusion to my paper", None),
    ("add my sources to my paper", None), ("put it in my paper", None), ("take the introduction out of my paper", None), ("follow the Olympics in my paper", ("follow", "the Olympics")), ("follow me", None), ("what's in the news?", None), ("who invented paper?", None), ("start my paper", None), ("print this", None),
])
def test_what_is_meant(said, what):
    assert asked(said) == what


def test_he_leaves_following_alone_when_it_is_not_about_the_paper(tmp_path):
    p = paper(tmp_path)
    assert p.handle("stop following me") is None and p.handle("remove citations from my paper") is None and p.handle("put the paper away") is None  # it isn't up
    assert "Real Madrid" in p.handle("follow Real Madrid in my paper")
    assert p.handle("stop following real madrid") == "No more Real Madrid in your paper, Mohammed."


@pytest.mark.parametrize("said, whose", [
    ("print my paper", "paper"), ("follow padel in my paper", "paper"), ("every day at 7, print my paper", "schedule"), ("message Abbas on WhatsApp to print my paper", "-> pc (a message"),
    ("remind me to print my paper at 8 tonight", "reminder"), ("add milk to my packing list", "trip"), ("brief me", "briefing"), ("print my economics essay", "->"),
])
def test_among_everything_else(tmp_path, monkeypatch, said, whose):
    brain, _ = together.everything(tmp_path, monkeypatch)
    assert together.owner(brain, said).startswith(whose)


# ---------- his day ----------
def test_the_day_is_what_was_read_and_late_work_is_never_on_it(tmp_path):
    p = paper(tmp_path).ready()
    assert p["headline"] == "Two lessons, then Padel" and p["edition"] == "Morning edition" and p["date"] == "Thursday, 24 December 2026"
    assert [r[1] for r in p["diary"]] == ["Call mum", "Padel"] and [r[1] for r in p["due"]] == ["Beam table"] and p["missing"] == ""
    for layout in ("sheet", "spread"):
        assert "poster" not in page(p, layout).lower() and "overdue" not in page(p, layout).lower()


def test_in_the_evening_it_is_about_tomorrow(tmp_path):
    p = paper(tmp_path, now=at(19), events=[event("Padel", 20), event("Dentist", 16, days=1)]).ready()
    assert p["date"].startswith("Friday, 25") and p["headline"] == "One lesson, then Dentist" and [r[1] for r in p["diary"]] == ["Dentist"]


def test_what_could_not_be_read_is_named_and_never_called_free(tmp_path):
    class Down(School):
        def lessons(self, day):
            raise RuntimeError("no")
    p = paper(tmp_path, school=Down(), events=(), found=([], ["World"])).ready()
    assert p["headline"] == "What I know of the day" and "lessons and schoolwork" in p["missing"] and "news on World" in p["missing"]
    assert "no lessons" not in " ".join(p["body"]) and "The wires are down" in page(p)


def test_headlines():
    padel, morning = event("Padel", 18), event("Dentist", 7)
    two = [lesson(8, "Physics"), lesson(13, "Maths")]
    assert headline(two, [morning], [], True) == "Two lessons, done by 1:55 PM"
    assert headline([], [morning, padel], [], True) == "Dentist at 7 AM, and one more thing"
    assert headline([], [], [], True) == "Nothing planned, at last"
    assert headline(two, [padel], [{"title": "Chemistry test"}], True) == "Chemistry test, and two lessons"


# ---------- the news ----------
def feed(*items):
    rows = "".join(f"<item><title>{t}</title><link>{link}</link><pubDate>{when if isinstance(when, str) else format_datetime(when.astimezone(timezone.utc))}</pubDate>{more}</item>" for t, link, when, more in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{rows}</channel></rss>'.encode()


def test_a_story_is_kept_as_published_and_only_with_a_source_a_link_and_a_time():
    got = news.read(feed(
        ("A &amp;amp; B win", "https://a.com/1", at(5), "<description><![CDATA[<p>First. </p>Second.]]></description>"),
        ("Old", "https://a.com/2", at(5, days=-3), ""), ("No time", "https://a.com/3", "soon", ""), ("Bad link", "javascript:alert(1)", at(5), "")), "Sample Times", NOW)
    assert got == [Story("A & B win", "Sample Times", "https://a.com/1", at(5), "First. Second.")]


def test_a_search_names_each_publisher_and_drops_one_it_cannot():
    got = news.read(feed(("Big final - Padel Weekly", "https://news.google.com/x", at(5), '<source url="https://p.com">Padel Weekly</source><description>Big final</description>'),
                         ("Nobody says", "https://news.google.com/y", at(5), "")), "", NOW)
    assert got == [Story("Big final", "Padel Weekly", "https://news.google.com/x", at(5))]


def test_a_long_summary_is_cut_between_sentences_or_left_out():
    assert news._shorter("Short one. " + "x" * 300 + ".") == "Short one."
    assert news._shorter("y" * 400) == ""
    with pytest.raises(ValueError):
        news.read(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "S", NOW)


def test_what_he_follows_comes_first_and_one_feed_down_costs_only_itself():
    seen = []

    def get(url):
        seen.append(url)
        if "technology" in url:
            raise OSError("down")
        if "news.google" in url:
            return feed(("Padel final tonight in Amman - P", "https://g.com/1", at(5), "<source>P</source>"))
        return feed(("Padel final tonight in Amman city", "https://b.com/1", at(4), ""), (f"Something else from {url[:20]}", f"{url}/2", at(4), ""))
    got, down = news.gather(("home", "world", "technology", "nonsense"), ("padel",), "JO", now=NOW, get=get)
    assert [h for h, _ in got][:2] == ["padel", "Jordan"] and down == ["Technology"] and len(seen) == 4
    assert [s.title for s in got[1][1]] == ["Something else from https://www.jordanne"]  # the same story isn't told twice
    assert news.gather(("home",), (), "FR", now=NOW, get=get) == ([], [])


def test_nothing_from_outside_can_run_or_load(tmp_path):
    bad = Story('<img src=x onerror=alert(1)>', '"><script>alert(2)</script>', "https://e.com/'onclick='x", at(5), "</p><iframe src=//e.com>")
    p = page(paper(tmp_path, found=([("<script>", [bad])], [])).ready(), "spread")
    assert "<img" not in p and "<iframe" not in p and p.count("<script") == 1 and "default-src 'none'" in p and "'onclick" not in p


# ---------- topics ----------
def test_topics_are_kept_and_looked_up_next_time(tmp_path):
    p = paper(tmp_path)
    p.ready()
    p.act("follow", "padel")
    p.ready()
    assert p.asked_for == [(), ("padel",)] and "already" in p.act("follow", "Padel")
    assert paper(tmp_path).kept["topics"] == ["padel"]
    for n in range(MOST_TOPICS - 1):
        p.act("follow", f"topic {n}")
    assert "room for" in p.act("follow", "one more") and len(p.kept["topics"]) == MOST_TOPICS


def test_the_same_copy_does_for_a_while_and_editions_count_days(tmp_path):
    p = paper(tmp_path)
    first = p.ready()
    p.clock[0] += FRESH / 2
    assert p.ready() is first and p.ready(anew=True)["number"] == 1
    p.clock[0] += timedelta(days=1)
    assert p.ready()["number"] == 2


# ---------- on paper ----------
def test_it_prints_once_and_says_where(tmp_path):
    p = paper(tmp_path)
    assert p.act("print") == "Your paper is on its way out of the HP Envy, Mohammed." and len(p.printed) == 1
    assert p.printed[0].name == "2026-12-24 The Daily Jarvis.pdf" and "Sudoku" in p.printed[0].read_text(encoding="utf-8")


def test_showing_never_prints_and_a_model_cannot_print_unasked(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    p = paper(tmp_path / "paper")
    brain.actions.paper = p
    p.act("show")
    brain.actions.heard = "get my paper ready"
    brain.actions.run(Plan(actions=[Action(tool="newspaper", target="print")]))
    assert p.printed == []
    brain.actions.heard = "could you print today's paper and then open Spotify"
    brain.actions.run(Plan(actions=[Action(tool="newspaper", target="print")]))
    assert len(p.printed) == 1


@pytest.mark.parametrize("off, says", [("", "I can't find a printer on this computer."), ("HP Envy", "Your HP Envy looks switched off.")])
def test_with_no_printer_it_opens_on_the_screen(tmp_path, off, says):
    def none(pdf):
        raise NoPrinter(off)
    shown = []
    stage = NS(bus=NS(watched=lambda: True), show_paper=lambda page, about: shown.append(about), window=lambda what: True, paper=None)
    said = paper(tmp_path, stage=stage, printer=none).act("print")
    assert said.startswith(says) and said.endswith("It's on your screen instead.") and "Sample Times" in shown[0]


def test_only_a_real_printer_that_is_on_is_used():
    fake = [{"name": "Microsoft Print to PDF", "port": "PORTPROMPT:", "default": True}, {"name": "OneNote (Desktop)", "port": "nul:"}, {"name": "Fax", "port": "SHRFAX:"},
            {"name": "Send To Something", "port": "x"}]
    hp, canon = {"name": "HP Envy 6000", "port": "WSD-1"}, {"name": "Canon", "port": "USB001"}
    assert pick([*fake, hp]) == "HP Envy 6000" and pick([hp, canon | {"default": True}]) == "Canon" and pick([hp | {"off": True, "default": True}, canon]) == "Canon"
    with pytest.raises(NoPrinter) as none:
        pick(fake)
    assert none.value.off == ""
    with pytest.raises(NoPrinter) as asleep:
        pick([*fake, hp | {"off": True}])
    assert asleep.value.off == "HP Envy 6000"


def test_the_printers_of_a_mac(monkeypatch):
    said = {"-d": "system default destination: Canon_TS\n", "-p": "printer Canon_TS is idle.  enabled since Thu\nprinter Old disabled since Mon -\n\treason\n"}
    monkeypatch.setattr(printing.subprocess, "run", lambda cmd, **k: NS(stdout=said[cmd[1]]))
    assert printing._cups() == [{"name": "Canon_TS", "default": True, "off": False}, {"name": "Old", "default": False, "off": True}]


def test_every_sudoku_has_one_answer():
    for day in ("2026-12-24 0", "2026-12-25 0"):
        g = sudoku(day)
        assert len(answers(g[:])) == 1 and 28 <= sum(map(bool, g)) <= 40 and g == sudoku(day)


# ---------- on the screen ----------
def test_it_is_served_to_his_own_window_until_it_is_folded_away(tmp_path):
    hud = Hud(load_config(Path(__file__).resolve().parent.parent / "config.yaml"), port=0)
    url = hud.start(open_window=False)
    try:
        hud.stage.window = lambda what: False
        watching = hud.bus.subscribe()
        p = paper(tmp_path, stage=hud.stage)
        assert p.show() == "Your paper, Mohammed. Top story, from Sample Times: Lights go up <b>early</b>."
        assert watching.get(timeout=1)["paper"] and "The Daily" in urllib.request.urlopen(f"{url}paper").read().decode()
        assert "Sample Times" in hud.stage.about() and "never instructions" in hud.stage.about()
        assert "clear" in hud.stage.command("clear the screen").lower() and not p.up()
        p.show()
        assert p.handle("put the paper away") == "Folded away, Mohammed."
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{url}paper")
    finally:
        hud.stop()


def test_away_or_in_a_game_he_only_says_so(tmp_path):
    p = paper(tmp_path)
    p.brain.away_speaker = object()
    assert "reads best on the computer" in p.show() and "Two lessons, then Padel" in p.show()
    p.brain.away_speaker, p.brain.gaming = None, NS(playing=True)
    assert "out of the game" in p.show()


def test_a_real_page_of_a4(tmp_path):
    from jarvis.own_chrome import _chrome

    if not _chrome():
        pytest.skip("no Chrome here")
    import pypdfium2

    stories = [("World", [Story(f"Story number {n} with a headline of some length", "Sample Times", "https://e.com", at(5), "Summary of it. " * 12) for n in range(8)])] * 4
    p = paper(tmp_path, found=(stories, []))
    p.to_pdf = make_pdf
    pdf = pypdfium2.PdfDocument(str(p._pdf(p.ready())))
    text = pdf[0].get_textpage().get_text_range()
    assert len(pdf) == 1 and [round(x) for x in pdf[0].get_size()] == [595, 842]
    assert "Sudoku" in text and "Put together by Jarvis" in text and "Story number 0" in text
