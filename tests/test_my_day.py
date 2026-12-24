""" "Where did my day go?": the hours by app, website and game."""
import json
import types
from datetime import datetime, timedelta

import pytest

from test_whats_open import CHEM, World, vaults  # noqa: F401
from jarvis.conversation import hidden, shown
from jarvis.hud.blocks import blocks, chart
from jarvis.my_day import KEEP_DAYS, MyDay, _short, site_name
from jarvis.week import Diary
from jarvis.whats_open import LOOK_SECONDS

TUBE = "https://www.youtube.com/watch?v=1"


class Day(World):
    def start(self):
        super().start()
        self.gaming, self.sounds = None, set()
        self.diary = Diary(now=lambda: datetime.fromtimestamp(self.time))
        self.day = self.watch.tally = MyDay(file=self.file.with_name("day.json"), clock=lambda: self.time, diary=self.diary, gaming=lambda: self.gaming,
                                            sounding=lambda exe: exe in self.sounds)

    def spend(self, minutes):
        for _ in range(minutes * 60 // LOOK_SECONDS):
            self.time += LOOK_SECONDS
            self.watch.look()

    def at(self, *when):
        self.time = datetime(*when).timestamp()

    def played(self, game, start, minutes):
        self.diary.kept["games"].append({"game": game, "start": start.isoformat(), "seconds": minutes * 60})

    def ask(self, text):
        said = self.day.handle(text)
        return shown(said) if said else None

    @property
    def card(self):
        return shown(self.day.card["text"])


@pytest.fixture
def w(tmp_path):
    return Day(tmp_path)


def test_a_day_adds_up_by_app_site_and_game(w):
    w.desk.browser(("Cats", TUBE))
    w.spend(130)
    w.desk.browser(("Moles", CHEM))
    w.spend(20)
    w.desk.add("winword.exe", "Physics IA draft - Word")
    w.spend(55)
    w.played("GTA V", datetime(2026, 12, 22, 18), 90)
    said = w.ask("Where did my day go?")
    assert said == "4 hours and 55 minutes at the computer today, sir. The most went on YouTube, 2 hours and 10 minutes, then GTA V 1 hour and 30 minutes and Word 55 minutes. I only started counting apps and websites at 9:00 PM."
    assert "Websites 2 h 30 min, Games 1 h 30 min, Apps 55 min" in w.card and w.day.card["title"] == "Where your day went"
    assert "YouTube: 130\nGTA V: 90\nWord: 55\nKhan Academy: 20" in w.card
    assert "Apps and websites counted from 9:00 PM." in w.card


def test_only_names_are_kept_and_nothing_said_goes_to_a_model(w):
    w.desk.browser(("A very private question", CHEM))
    w.spend(5)
    w.day.save()
    kept = (w.file.with_name("day.json")).read_text(encoding="utf-8")
    assert "Khan Academy" in kept and "question" not in kept and "moles" not in kept
    said = w.day.handle("where did my day go")
    assert "Khan" in said and "Khan" not in hidden(said) and "Khan" not in hidden(w.day.card["text"])


def test_private_windows_sign_in_pages_and_absence_do_not_count(w):
    b = w.desk.browser(("Secret", TUBE))
    w.desk.hidden.add(b.id)
    w.spend(10)
    w.desk.browser(("Sign in", "https://accounts.google.com/signin"))
    w.spend(10)
    assert not w.day.days
    w.desk.browser(("Moles", CHEM))
    w.watch.away = lambda: True
    w.spend(10)
    w.watch.away, w.watch.playing = (lambda: False), (lambda: True)
    w.spend(10)
    assert not w.day.days and w.ask("where did my day go").startswith("I have nothing today, sir.")


def test_a_film_counts_while_it_can_be_heard(w):
    w.desk.browser(("Cats", TUBE))
    w.spend(1)
    w.watch.away, w.sounds = (lambda: True), {"chrome.exe"}
    w.spend(30)
    assert w.day.days["2026-12-22"]["site:YouTube"] == 31 * 60
    w.sounds = {"spotify.exe"}  # the film is over, and music plays in something else
    w.spend(30)
    assert w.day.days["2026-12-22"]["site:YouTube"] == 31 * 60


def test_an_article_left_open_does_not_count_like_a_film(w):
    w.desk.browser(("Moles", CHEM))
    w.spend(1)
    w.watch.away, w.sounds = (lambda: True), {"chrome.exe"}
    w.spend(30)
    assert w.day.days["2026-12-22"]["site:Khan Academy"] == 60


def test_asleep_in_front_of_it(w):
    w.desk.browser(("Cats", TUBE))
    w.spend(1)
    w.watch.away, w.sounds = (lambda: True), {"chrome.exe"}
    w.spend(6 * 60)
    assert w.day.days["2026-12-22"]["site:YouTube"] <= 4 * 3600 + 60


def test_a_game_is_never_counted_twice(w):
    w.desk.add("rocketleague.exe", "Rocket League")
    w.gaming = types.SimpleNamespace(in_front="Rocket League")
    w.spend(5)
    assert not w.day.days
    w.gaming.in_front = None  # in a small window, which game mode takes no notice of
    w.spend(5)
    assert w.day.days["2026-12-22"] == {"game:Rocket League": 300}


def test_after_midnight_is_still_the_day_before(w):
    w.at(2026, 12, 23, 1, 0)
    w.desk.browser(("Cats", TUBE))
    w.spend(30)
    w.played("GTA V", datetime(2026, 12, 23, 3, 30), 60)  # half of it after four
    assert "GTA V: 30" in (w.ask("where did today go"), w.card)[1] and "YouTube: 30" in w.card
    w.at(2026, 12, 23, 12, 0)
    assert "GTA V, 30 minutes" in w.ask("where did my day go")
    assert "yesterday" in w.ask("how did I spend yesterday") and "YouTube: 30" in w.card
    assert w.day.card["title"] == "Where Tuesday went" and "YouTube" in w.ask("what was my screen time on Tuesday")


def test_a_week(w):
    w.day.since = w.time - 20 * 86400
    for back, minutes in ((0, 60), (2, 200), (6, 30), (8, 500)):
        day = (datetime(2026, 12, 22) - timedelta(days=back)).date().isoformat()
        w.day.days[day] = {"site:YouTube": minutes * 60, **{f"app:App {i}": 120 for i in range(10)}}
    said = w.ask("where did my week go?")
    assert "in the last seven days" in said and "Sunday was the longest day." in said and "since" not in said
    assert "Wed: 50\nThu: 0\nFri: 0\nSat: 0\nSun: 220\nMon: 0\nTue: 80" in w.card and "Everything else: 36" in w.card
    assert "8 hours and 40 minutes at the computer in the week before" in w.ask("where did my time go last week")


def test_one_thing(w):
    w.desk.browser(("Cats", TUBE))
    w.spend(40)
    w.day.since -= 86400
    assert w.ask("How long was I on YouTube today?") == "40 minutes on YouTube today, sir."
    assert w.ask("how much time did I spend on youtube this week").startswith("40 minutes on YouTube in the last seven days")
    assert w.ask("how long have I been on Netflix today") == "I have not seen you on Netflix today, sir."
    w.played("GTA V", datetime(2026, 12, 22, 18), 90)
    assert w.ask("how long did I play GTA today").startswith("1 hour and 30 minutes on GTA V") and w.ask("how long did I play games today").startswith("1 hour and 30 minutes of games")
    assert "at the computer" in w.ask("how long have I been on my computer today")


@pytest.mark.parametrize("said", ["how long did I play padel today", "how long did I spend on my physics IA", "how long did I sleep", "where did my keys go", "how long was I in Aqaba",
                                  "what did I do today", "where was I", "how long did I study this week", "what time is it", "how was my day", "where did my file go", "how do I spend my money"])
def test_what_is_about_something_else(w, said):
    w.desk.browser(("Cats", TUBE))
    w.spend(5)
    assert w.day.handle(said) is None


@pytest.mark.parametrize("said", ["Where did my day go?", "Jarvis, where did the day go", "where did today go", "where has my time gone today", "so where did all my time go", "how did I spend my day",
                                  "what did I spend most of my time on today", "what's my screen time", "show me my screen time", "how much screen time did I have today", "tell me where my day went",
                                  "what have I been spending my time on", "how have I spent today", "what did I do on my PC today", "where's my day gone"])
def test_ways_of_asking(w, said):
    w.desk.browser(("Cats", TUBE))
    w.spend(5)
    assert "YouTube" in (w.ask(said) or ""), said


def test_forgetting_and_switching_off(w):
    w.desk.browser(("Cats", TUBE))
    w.spend(5)
    w.played("GTA V", datetime(2026, 12, 22, 18), 90)
    assert "Forgotten" in w.ask("forget my screen time") and not w.day.days and not w.diary.kept["games"]
    w.spend(5)
    w.watch._settings("forget")  # "forget what I had open"
    assert not w.day.days
    assert "stopped" in w.ask("stop counting my screen time")
    w.spend(5)
    assert not w.day.days and "not counting" in w.ask("where did my day go")
    w.start()
    assert w.day.off
    assert "from now on" in w.ask("start counting my screen time")
    w.spend(5)
    assert w.day.days


def test_kept_over_a_restart_for_two_weeks(w):
    w.desk.browser(("Cats", TUBE))
    w.spend(5)
    w.watch.close()
    w.start()
    assert w.day.days == {"2026-12-22": {"site:YouTube": 300}}
    w.time += KEEP_DAYS * 86400
    w.day.save()
    assert not w.day.days
    w.file.with_name("day.json").write_text(json.dumps({"off": 1, "days": []}), encoding="utf-8")
    w.start()  # nonsense in it doesn't stop him
    assert w.day.days == {} and not w.day.off


@pytest.mark.parametrize("host,name", [("m.youtube.com", "YouTube"), ("en.wikipedia.org", "Wikipedia"), ("web.toddleapp.com", "Toddle"), ("mail.google.com", "Gmail"), ("www.bbc.co.uk", "bbc.co.uk"),
                                       ("news.example.com", "example.com"), ("www.google.com", "Google"), ("docs.google.com", "Google Docs"), ("x.com", "X")])
def test_sites_go_by_their_names(host, name):
    assert site_name(host) == name


def test_hours_on_a_chart():
    assert [r[2] for r in chart(["bar time", "YouTube: 130", "Word: 60", "Counter-Strike 2: 5", "None: 0"])["rows"]] == ["2 h 10 min", "1 h", "5 min", "0 min"]
    assert _short(7800) == "2 h 10 min" and blocks("```chart\nbar time\nA: 1\nB: 2\n```")[0]["t"] == "bars"
