"""What runs out, and when (run_out.py, run_out_file.py). Every name, number and paper here is made up; the passport's lines are the example of ICAO 9303."""
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from together import everything, owner

from jarvis import corrections
from jarvis.run_out import RunOut, Unsure, describe, kind_of, the_day, without_numbers
from jarvis.run_out_file import Reader, dates_in, words_of
from jarvis.secrets_out import without_secrets

NOW = datetime(2026, 12, 29, 11, 0)  # a Tuesday
FOOT = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<\nL898902C36UTO7408122F1204159ZE184226B<<<<<10"


def make(file=None, now=NOW, read=None):
    """A RunOut whose clock is .at, and which knows what it said last."""
    at = SimpleNamespace(now=now, last="")
    it = RunOut(file, now=lambda: at.now, clock=lambda: at.now.timestamp())
    it.last_said, it.read, it.at = lambda: at.last, read, at
    ask = it.handle

    def handle(text):
        said = ask(text)
        at.last = said or "Something else."
        return said
    it.handle = handle
    return it


def on(it, name):
    return it.kept[name]["on"]


# ---------- telling him ----------
@pytest.mark.parametrize("said, name, day", [
    ("My passport runs out on 14 March 2031", "passport", "2031-03-14"),
    ("Jarvis, my passport expires on the 14th of March 2031", "passport", "2031-03-14"),
    ("my passport expires 2031-03-14", "passport", "2031-03-14"),
    ("my passport is valid until March 14th 2031", "passport", "2031-03-14"),
    ("the expiry date of my passport is 14/03/2031", "passport", "2031-03-14"),
    ("the warranty on my laptop ends on 3 June 2028", "laptop warranty", "2028-06-03"),
    ("my laptop's warranty runs out on 3 June 2028", "laptop warranty", "2028-06-03"),
    ("the dryer has a two year warranty from 3 June 2026", "dryer warranty", "2028-06-03"),
    ("the dryer has a 24 month warranty from 3 June", "dryer warranty", "2028-06-03"),
    ("I bought my phone on 5 May and it has a one year warranty", "phone warranty", "2027-05-05"),
    ("the trip form is due back on Thursday", "trip form", "2026-12-31"),
    ("the consent form for the zoo has to be handed in by 5 January", "zoo consent form", "2027-01-05"),
    ("my mum's passport expires in June 2027", "mum's passport", "2027-06-30"),
    ("my card expires 03/27", "card", "2027-03-31"),
    ("my insurance runs out in 3 months", "insurance", "2027-03-29"),
    ("the milk expires on Friday", "milk", "2027-01-01"),
    ("my passport expired on 3 March", "passport", "2026-03-03"),
])
def test_a_date_he_is_told(said, name, day):
    it = make()
    assert it.handle(said) and on(it, name) == day


@pytest.mark.parametrize("said", [
    "my Spotify subscription expires on 3 May", "my game pass runs out tomorrow",  # orders.py's
    "my time runs out on Friday", "the sale ends on Friday", "the match ends at 6", "how long is a passport valid?", "when does the war end?", "is the shop good?", "is it still valid?",
    "the geography project is due on 20 January", "remind me about my passport in 3 days", "what's running out soon?", "my application form is due on Friday", "renew my passport", "my battery runs out in 2 days",
])
def test_what_is_for_others(said):
    it = make()
    assert it.handle(said) is None and not it.kept


def test_two_days_that_it_could_be_are_asked_about():
    it = make()
    assert it.handle("my passport expires on 3/4/2031") == "Is that on 4 March 2031 or on 3 April 2031, sir?" and not it.kept
    it.handle("3 April")
    assert on(it, "passport") == "2031-04-03"
    it.handle("my visa expires on 3/4/2031")
    it.handle("the earlier one")
    assert on(it, "visa") == "2031-03-04"
    with pytest.raises(Unsure):
        the_day("3/4/2031", NOW.date())
    assert the_day("4/4/2031", NOW.date())[0] == date(2031, 4, 4) and the_day("31 June 2027", NOW.date()) is None


def test_a_question_is_open_only_while_it_is_the_last_thing_he_said():
    it = make()
    it.handle("remind me before my visa runs out")
    it.at.last = "It's sunny, sir."
    assert it.handle("14 March 2030") is None and not it.kept
    it.handle("remind me before my visa runs out")
    it.at.now += timedelta(minutes=5)
    assert it.handle("14 March 2030") is None
    it.handle("remind me two months before my visa runs out")
    it.handle("14 March 2030")
    assert on(it, "visa") == "2030-03-14" and it.kept["visa"]["lead"] == 61


def test_putting_it_right_only_just_after():
    it = make()
    it.handle("My passport runs out on 14 March 2031")
    it.handle("no, it's the 15th")
    assert on(it, "passport") == "2031-03-15"
    it.handle("no, 14 May")
    assert on(it, "passport") == "2031-05-14"
    it.at.last = "I'll remind you to ring Omar on Thursday, sir."
    assert it.handle("no, Friday") is None and on(it, "passport") == "2031-05-14"


def test_one_is_never_taken_for_another():
    it = make()
    it.handle("my mum's passport expires in June 2027")
    assert "haven't told me" in it.handle("when does my passport run out?")
    it.handle("my passport runs out on 14 March 2031")
    it.handle("my car insurance runs out on 3 May")
    it.handle("my insurance runs out on 4 July")
    assert {k: v["on"] for k, v in it.kept.items()} == {"mum's passport": "2027-06-30", "passport": "2031-03-14", "car insurance": "2027-05-03", "insurance": "2027-07-04"}


# ---------- never a number ----------
@pytest.mark.parametrize("said, left", [
    ("my passport number is N1234567 and it expires on 14 March 2031", "my passport expires on 14 March 2031"),
    ("my passport, number N1234567, expires on 14/03/2031", "my passport expires on 14/03/2031"),
    ("my passport N1234567 expires on 14 March 2031", "my passport expires on 14 March 2031"),
    ("My ID card no. 9981 234 567 runs out in June 2027", "My ID card runs out in June 2027"),
    ("my passport expires 2031-03-14", "my passport expires 2031-03-14"), ("the warranty from 3 June 2026", "the warranty from 3 June 2026"),
])
def test_a_number_said_with_it_is_dropped(said, left, tmp_path):
    assert without_numbers(said) == left
    it = make(tmp_path / "it.json")
    if "expires" in said or "runs" in said:
        assert it.handle(said)
        kept = (tmp_path / "it.json").read_text(encoding="utf-8")
        assert len(it.kept) == 1 and not any(n in kept for n in ("1234567", "9981", "234 567"))


def test_a_document_number_is_kept_out_of_the_log():
    for said in ("my passport number is N1234567", "passport no. 123456789", "my passport N1234567 expires on 14 March 2031", "my ID card no. 9981 234 567 runs out"):
        assert "secret" in without_secrets(said) and not any(n in without_secrets(said) for n in ("1234567", "234 567")), said
    for said in ("my passport expires on 14 March 2031", "passport 2031-03-14", "my passport expires 14.03.2031", "the document has 12 pages", "the visa 2027 rules"):
        assert without_secrets(said) == said


# ---------- asking ----------
def test_what_he_answers():
    it = make()
    for said in ("My passport runs out on 14 March 2027", "the dryer has a two year warranty from 3 June 2026", "the trip form is due back on Thursday", "my card expires 01/27"):
        it.handle(said)
    assert it.handle("when does my passport run out?") == "Your passport runs out on 14 March 2027, sir, in 2 months."
    assert it.handle("is my passport still valid?").startswith("Yes, sir.") and "six months" in it.handle("is my passport still valid?")
    assert it.handle("has my passport expired?").startswith("No, sir.")
    assert it.handle("will my passport be valid in December 2027?").startswith("No, sir.")
    assert it.handle("is the dryer still under warranty?") == "Yes, sir. Your dryer warranty runs out on 3 June 2028."
    assert it.handle("what warranties do I have?") == "Your dryer warranty runs out on 3 June 2028, sir."
    assert it.handle("what's running out soon?") == "Your trip form is due on Thursday. Your card runs out at the end of January 2027. Your passport runs out on 14 March 2027, sir."
    assert it.card["private"] and "**Passport**" in it.card["text"]
    assert it.handle("what runs out this year?") == "Your trip form is due on Thursday, sir."
    assert "haven't told me" in it.handle("when does my visa expire?")


def test_what_his_notes_know_is_left_to_a_model():
    it = make()
    it.elsewhere = lambda name: name == "visa"
    assert it.handle("when does my visa expire?") is None and it.handle("when does my passport expire?")


def test_renewed_handed_in_quiet_and_forgotten():
    it = make()
    it.handle("My passport runs out on 14 March 2027")
    assert "When does the new one run out?" in it.handle("I've renewed my passport")
    it.handle("14 March 2037")
    assert on(it, "passport") == "2037-03-14"
    it.handle("the trip form is due back tomorrow")
    assert it.handle("I've handed in the trip form") and "trip form" not in it.kept
    it.handle("the dryer warranty ends on 5 January")
    it.handle("stop reminding me about the dryer warranty")
    assert it.due() == [] and it.due_by(date(2027, 1, 5)) == []
    assert it.handle("forget my passport's expiry date") and list(it.kept) == ["dryer warranty"]


# ---------- speaking up ----------
def days(it, until, hour=11):
    """What he says by himself, day by day."""
    out = []
    while it.at.now.date() <= until:
        it.at.now = it.at.now.replace(hour=hour)
        if said := it.line():
            out.append((it.at.now.date().isoformat(), said))
        it.at.now += timedelta(days=1)
    return out


def test_each_step_is_said_once(tmp_path):
    it = make(tmp_path / "it.json")
    it.handle("My passport runs out on 14 March 2028")
    said = days(it, date(2028, 4, 1))
    assert [d for d, _ in said] == ["2027-07-18", "2027-12-15", "2028-02-13", "2028-03-07", "2028-03-15"]
    assert said[0][1].startswith("A heads-up, sir. Your passport runs out on 14 March 2028, in 8 months.") and "ran out yesterday" in said[-1][1]
    again = make(tmp_path / "it.json", now=datetime(2028, 3, 16, 11))  # started again
    assert again.kept == it.kept and again.line() == ""


def test_a_form_in_time_to_hand_it_in():
    it = make()
    it.handle("the trip form is due back on 14 January")
    assert [d for d, _ in days(it, date(2027, 1, 12))] == ["2027-01-07", "2027-01-12"]
    it.at.now = datetime(2027, 1, 13, 11)
    assert it.line() == ""  # they are at school
    it.at.now = datetime(2027, 1, 13, 16, 5)
    assert "is due tomorrow" in it.line()
    it.at.now = datetime(2027, 1, 14, 7, 5)
    assert "is due today" in it.line()


def test_his_own_time_for_it():
    it = make()
    it.handle("My passport runs out on 14 March 2028")
    assert "2 weeks before" in it.handle("remind me two weeks before my passport runs out")
    assert [d for d, _ in days(it, date(2028, 3, 14))][0] == "2028-02-29"


def test_when_he_keeps_it_to_himself():
    it = make()
    it.take_in({"form": {"name": "trip form", "mine": True, "on": "2026-12-30"}})
    it.at.now = datetime(2026, 12, 29, 23, 30)
    assert it.line() == ""
    it.at.now = datetime(2026, 12, 29, 17, 0)
    it.quiet = lambda: True
    assert it.line() == ""
    it.quiet = lambda: False
    it.turn = lambda key, due: "wait"  # the other computer's
    assert it.line() == ""
    it.turn, told = (lambda key, due: "now"), []
    it.mark = told.extend
    assert it.line() and len(told) == 1 and it.line() == ""


def test_told_not_to_bring_it_up(monkeypatch):
    it = make(now=NOW.replace(hour=17))
    it.take_in({"form": {"name": "trip form", "mine": True, "on": "2026-12-30"}})
    monkeypatch.setattr(corrections, "quiet", lambda key: key == "run out")
    assert it.line() == "" and "run out" in corrections.QUIET and corrections._WHY["something of the user's runs out soon"] == "run out"


def test_the_briefing_counts_as_said():
    it = make(now=NOW.replace(hour=17))
    it.handle("the trip form is due back on 6 January")
    it.at.now += timedelta(days=5)
    assert it.brief() == "Your trip form is due on Wednesday." and it.line() == ""


# ---------- kept ----------
def test_a_file_that_cannot_be_read_is_put_aside(tmp_path):
    file = tmp_path / "it.json"
    file.write_text("{broken", encoding="utf-8")
    assert make(file).kept == {} and (tmp_path / "it.unreadable").exists()
    file.write_text('{"kept": {"a": {"name": "passport", "on": "soon"}, "b": {"name": "visa", "on": "2027-05-05"}, "c": 4}}', encoding="utf-8")
    assert list(make(file).kept) == ["visa"]


def test_the_same_on_both_computers_and_what_is_said_of_a_change():
    a, b = make(), make()
    a.handle("My passport runs out on 14 March 2031")
    b.take_in(a.shareable())
    assert b.kept == a.kept
    b.take_in({"passport": None})
    assert not b.kept
    assert describe(None, a.kept["passport"])[0] == "noted when your passport runs out" and kind_of("dryer warranty") == "warranty" and kind_of("milk") == ""


# ---------- found in a file ----------
@pytest.mark.parametrize("kind, text, found", [
    ("passport", "Date of issue 15 MAR 2021\nDate of expiry 14 MAR 2031", ["2031-03-14"]),
    ("passport", "Date of issue   Date of expiry\n15 MAR 2021   14 MAR 2031", ["2031-03-14"]),
    ("passport", "Date of birth / Date de naissance\n02 FEB 2009\nDate of issue / Date de délivrance\n15 MAR/MARS 2021\nDate of expiry / Date d'expiration\n14 MAR/MARS 2031", ["2031-03-14"]),
    ("passport", FOOT, ["2012-04-15"]),
    ("passport", FOOT.replace("1204159", "1204158"), []),  # misread: the check digit doesn't fit
    ("warranty", "Receipt\nDate: 3 June 2026\nDryer 8kg\n2 year warranty", ["2028-06-03"]),
    ("warranty", "Invoice date 03/04/2026\nWarranty: 24 months", ["2028-03-04", "2028-04-03"]),
    ("warranty", "Your guarantee is valid until 13/06/2028.", ["2028-06-13"]),
    ("form", "The trip is on 20 January 2027. Please return this slip by 12 January 2027.", ["2027-01-12"]),
    ("form", "Please sign and return this form no later than Thursday 14 January 2027", ["2027-01-14"]),
    ("", "Nothing here says so. 14 March 2031", []),
])
def test_the_day_in_a_file(kind, text, found):
    assert [d.isoformat() for d in dates_in(text, kind)] == found


def reader(folder, **kw):
    brain = SimpleNamespace(on_schedule=False, away_speaker=False, perhaps_not_me=False, actions=None, files=None, _picked=lambda: list(folder.iterdir()))
    vars(brain).update(kw)
    return Reader(brain, now=lambda: NOW, by_eye=lambda shot: "Date of expiry 14 MAR 2031")


def test_reading_a_word_file_a_text_and_a_scan(tmp_path):
    from docx import Document
    from PIL import Image

    paper = Document()
    paper.add_paragraph("Please return this form by 12 January 2027.")
    paper.save(tmp_path / "zoo consent form.docx")
    it = make(read=reader(tmp_path))
    assert "Found it. Your zoo consent form is due on 12 January 2027, sir." in it.handle("get the expiry date from this file")
    (tmp_path / "zoo consent form.docx").unlink()
    Image.new("RGB", (60, 40), "white").save(tmp_path / "passport scan.png")
    assert it.handle("find when my passport runs out in this file").startswith("Found it. Your passport runs out on 14 March 2031, sir.")
    assert list(words_of(tmp_path / "passport scan.png", lambda shot: 1 / 0)) == []  # no text reader on this computer
    Image.new("RGB", (600, 800), "white").save(tmp_path / "visa scan.pdf")  # a PDF that is only a picture
    (tmp_path / "passport scan.png").unlink()
    assert it.handle("find when my visa runs out in this file").startswith("Found it. Your visa runs out on 14 March 2031, sir.")
    (tmp_path / "visa scan.pdf").unlink()
    (tmp_path / "permit.txt").write_text("Residence permit No 99812345", encoding="utf-8")
    assert "What's the date?" in it.handle("find when my residence permit runs out in this file")
    it.handle("30 April 2027")
    assert on(it, "residence permit") == "2027-04-30" and "99812345" not in str(it.kept)


@pytest.mark.parametrize("why", [{"away_speaker": True}, {"perhaps_not_me": True}, {"on_schedule": True}, {"actions": SimpleNamespace(_locked=lambda: True)}])
def test_a_paper_is_only_opened_with_the_user_there(why, tmp_path):
    (tmp_path / "passport.txt").write_text("Date of expiry 14 March 2031", encoding="utf-8")
    it = make(read=reader(tmp_path, **why))
    assert "at this computer" in it.handle("find when my passport runs out in this file") and not it.kept


# ---------- in Jarvis ----------
def test_in_jarvis(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    from jarvis import conversation

    assert owner(brain, "my passport number is N1234567 and it expires on 14 March 2031").startswith("run_out: Your passport runs out on 14 March 2031")
    assert "1234567" not in str(list(brain.history)) and conversation  # what a model would be told of it
    assert owner(brain, "undo that") == "deeds: Undone, sir. I've forgotten when your passport runs out."
    assert owner(brain, "stop reminding me about my passport").startswith("-> correction")
    owner(brain, "my passport expires on 3/4/2031")
    assert owner(brain, "the later one").startswith("run_out: Your passport runs out on 3 April 2031")
    assert owner(brain, "stop reminding me about my passport").startswith("run_out: I won't bring your passport up")
    owner(brain, "the trip form is due back tomorrow")
    assert "Trip form is due tomorrow" in owner(brain, "what needs me?")
    assert owner(brain, "I've handed in the trip form").startswith("run_out: Good, sir.")
    assert owner(brain, "when does my Spotify subscription renew?").startswith("orders")


def test_a_file_named_in_jarvis(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    paper = tmp_path / "permit scan.txt"
    paper.write_text("Residence permit No 99812345\nDate of issue 1 May 2025\nDate of expiry 30 April 2027\n", encoding="utf-8")
    monkeypatch.setattr("jarvis.given_files.find", lambda said, *a, **k: ([paper], "") if said == "permit scan.txt" else ([], ""))
    assert owner(brain, "find when my residence permit runs out in permit scan.txt").startswith("run_out: Found it. Your residence permit runs out on 30 April")
    assert "99812345" not in str(brain.run_out.kept) + str(list(brain.history))


def test_in_the_next_week_does_not_include_expiries_months_away():
    it = make()
    it.handle("My passport runs out on 14 March 2027")
    it.handle("the trip form is due back on Thursday")
    answer = it.handle("what runs out in the next week?")
    assert "trip form" in answer and "passport" not in answer


def test_a_warranty_counted_from_a_month_ends_at_month_end():
    it = make()
    assert it.handle("the dryer has a two year warranty from June 2026")
    assert on(it, "dryer warranty") == "2028-06-30"
