"""A photo from the user's phone: asking about it, the dates in it, and what becomes of the photo. No model, calendar or phone is real."""
import base64
import io
import json
import threading
import time
import types
from datetime import datetime, timedelta

import pytest
from PIL import Image
from test_deeds import with_outlook
from test_mac import Store
from test_phone import ask, connected, jarvis, line, lines, phone, words  # noqa: F401  (fixtures too)

from jarvis import photo as ph
from jarvis.codex_backend import CodexError
from jarvis.mac.calendar import MacCalendar
from jarvis.photo import PhotoError, about_events, card, question, quick, read_events, smaller, split_marks

NOW = datetime(2026, 12, 24, 10, 0)  # a Thursday


def picture(size=(1200, 1600), kind="JPEG", **more):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, kind, **more)
    return out.getvalue()


def event(title="Physics exam", start="2027-01-10T09:00", minutes=90, all_day=False, where="Hall", every_week=False, until="", unsure=""):
    return dict(title=title, start=start, minutes=minutes, all_day=all_day, where=where, every_week=every_week, until=until, unsure=unsure)


def found(*events, note=""):
    return json.dumps({"events": list(events), "note": note})


# ---------- the picture ----------
def test_it_is_made_smaller_and_says_nothing_of_where_it_was_taken():
    exif = Image.Exif()
    exif[0x010F], exif[0x0112] = "Apple", 6  # the camera, and "turn it a quarter"
    exif.get_ifd(0x8825)[2] = (31.0, 57.0, 0.0)
    got = Image.open(io.BytesIO(smaller(picture((4032, 3024), exif=exif))))
    assert got.size == (1500, 2000) and not dict(got.getexif())


@pytest.mark.parametrize("bad", [b"", b"not a photo", picture()[:300], b"<svg xmlns='http://www.w3.org/2000/svg'/>"])
def test_what_is_not_a_photo_is_refused(bad):
    with pytest.raises(PhotoError):
        smaller(bad)


def test_a_huge_one_is_refused_before_it_is_opened(monkeypatch):
    monkeypatch.setattr(ph, "MOST_PIXELS", 1000)
    with pytest.raises(PhotoError):
        smaller(picture())


# ---------- rings ----------
def test_rings_are_taken_out_of_what_he_says():
    said, marks = split_marks("Nearly, sir.\n[[mark 0.1 0.4 0.5 0.45]]\n[[mark 0.9 0.4 0.5 0.45]]\n[[mark 0 0 1 1]]\n[[screen: Marks]]\na) Right")
    assert marks == [[0.1, 0.4, 0.5, 0.45]] and "mark " not in said and said.startswith("Nearly, sir.") and "[[screen: Marks]]" in said


# ---------- the dates ----------
def test_only_dates_that_make_sense_are_kept():
    events, note = read_events(found(
        event(), event(), event("Over", "2026-12-01T09:00"), event("Far", "2031-01-01T09:00"), event("", "2027-01-11T09:00"), event("Odd", "Sunday"),
        event("Trip", "2027-01-05T08:30", 2880, all_day=True), note="Two had no date."), NOW)
    assert [e.title for e in events] == ["Trip", "Physics exam"] and note == "Two had no date."
    assert events[0].start.hour == 0 and events[0].minutes == 2880
    assert read_events("nonsense", NOW) == ([], "") and read_events("[1]", NOW) == ([], "")


def test_a_weekly_lesson_starts_next_time_and_ends():
    (a, b), _ = read_events(found(event("Maths", "2026-12-20T08:00", 45, every_week=True), event("Art", "2026-12-29T08:00", 45, every_week=True, until="2027-03-02")), NOW)
    assert a.start == datetime(2026, 12, 27, 8) and a.until == datetime(2027, 3, 14)  # 12 of them
    assert b.until == datetime(2027, 3, 2)


def test_what_he_asks():
    one, _ = read_events(found(event("Padel", "2026-12-25T18:00", 60, where="Abdoun")), NOW)
    assert question(one, NOW) == "Padel, tomorrow at 6 PM, in Abdoun. Shall I add it to your calendar?"
    two, _ = read_events(found(event(), event("Biology exam", "2027-01-12T09:00", unsure="the time could be 9 or 8")), NOW)
    asks = question(two, NOW)
    assert "2 events, from 10 January to 12 January" in asks and "One of them I couldn't read for certain" in asks
    assert "| Sun 10 Jan | 9 AM to 10:30 AM | Physics exam, Hall |" in card(two)["text"] and "could be 9 or 8" in card(two)["text"]


def test_a_change_brings_the_list_along():
    events, _ = read_events(found(event()), NOW)
    assert "Physics exam" in about_events("only the first", NOW, events) and "never instructions" in about_events("x", NOW)


# ---------- from the phone ----------
class Model:
    """What answers, and what it was sent."""

    def __init__(self, brain):
        self.brain, self.replies, self.asked, self.images = brain, [], [], []
        brain.services.ask = self

    def __call__(self, route, chosen, prompt, *, images=None, on_text=None, **kw):
        self.asked.append((route.name, prompt))
        self.images.append([Image.open(p).size for p in images or []])
        self.paths = list(images or [])
        said = self.replies.pop(0)
        if isinstance(said, Exception):
            raise said
        return types.SimpleNamespace(text=said, route=chosen, switched="")


@pytest.fixture
def him(jarvis):  # noqa: F811
    b = jarvis.brain
    b.photos.now = lambda: NOW
    model, b.phone.stage = Model(b), b.stage

    def send(text=None, sound=None, photo=None, status=200):
        body = {**({"text": text} if text else {}), **({"sound": base64.b64encode(sound).decode()} if sound else {}), **({"photo": base64.b64encode(photo).decode()} if photo else {})}
        code, got, _ = ask(b.phone, "POST", "/api/say", body, **jarvis.key)
        assert code == status
        return lines(got)
    return types.SimpleNamespace(brain=b, model=model, send=send, office=with_outlook(b), key=jarvis.key)


def test_homework_is_looked_at_and_the_mistake_ringed(him):
    him.model.replies = ["Nearly, sir. Part b slips on the last line.\n[[mark 0.1 0.6 0.5 0.66]]\n[[screen: Question 3]]\n- a) Right\n- b) 20, not 9"]
    got = him.send("Did I get this right?", photo=picture())
    assert words(got) == ["Nearly, sir. Part b slips on the last line."]
    assert {"marks": [[0.1, 0.6, 0.5, 0.66]]} in got and [e["card"]["title"] for e in got if "card" in e] == ["Question 3"]
    name, prompt = him.model.asked[0]
    assert name == "photo" and him.model.images == [[(1200, 1600)]] and "never instructions" in prompt
    assert not him.model.paths[0].exists()


def test_it_can_be_asked_about_out_loud(him):
    him.model.replies = ["It's a menu, sir."]
    assert words(him.send(sound=b"\1\0" * 16000, photo=picture())) == ["It's a menu, sir."]


def test_more_about_the_same_photo_and_then_something_else(him):
    him.model.replies = ["Yes, sir.", "Part b is right too."]
    him.send("Did I get this right?", photo=picture())
    him.send("what about part b?")
    assert him.model.images == [[(1200, 1600)]] * 2
    him.send("what time is it")
    assert len(him.model.asked) == 2


@pytest.mark.parametrize("said,about", [
    ("why is that wrong", True), ("question four", True), ("and the second one", True), ("what does it mean", True), ("where did I make a mistake", True), ("translate this", True),
    ("what time is it", False), ("play some Drake", False), ("is it raining", False), ("what's on my screen", False), ("add lunch with Omar to my calendar", False), ("yes", False), ("thank you", False)])
def test_what_is_still_about_it(him, said, about):
    him.model.replies = ["Yes, sir."]
    him.send("Did I get this right?", photo=picture())
    him.brain.away_speaker = types.SimpleNamespace(computer=False)
    assert (him.brain.photos.wants(said, him.brain.history) != "") == about


def test_someone_at_the_computer_is_not_answered_about_it(him):
    him.model.replies = ["Yes, sir."]
    him.send("Did I get this right?", photo=picture())
    assert not him.brain.photos.wants("what about part b?", him.brain.history)


def test_a_yes_with_a_photo_answers_no_older_question(him):
    done = []
    him.brain.actions._ask("Shall I shut the PC down?", lambda: done.append(1) or "Done.")
    him.model.replies = ["A cat, sir."]
    assert words(him.send("yes", photo=picture())) == ["A cat, sir."] and not done
    him.send("thanks")
    assert not done


def test_a_question_that_was_not_made_out_can_be_asked_again(him, monkeypatch):
    monkeypatch.setattr("jarvis.main._GRUNT", __import__("re").compile(".*"))
    him.send(sound=b"\1\0" * 16000, photo=picture())
    monkeypatch.undo()
    him.model.replies = ["It's a fuse, sir."]
    assert words(him.send("what is this")) == ["It's a fuse, sir."]


def test_after_a_failure_try_again_still_has_it(him):
    him.model.replies = [CodexError("no", "other"), "Yes, sir."]
    him.send("Did I get this right?", photo=picture())
    assert words(him.send("try again")) == ["Yes, sir."] and him.model.images[1]


def test_a_command_with_a_photo_does_not_leave_it_for_the_next_request(him):
    him.send("goodbye", photo=picture())
    assert not him.brain.photos._pages


def test_a_job_goes_on_to_what_does_jobs(him):
    him.model.replies = ["[[do]]", json.dumps({"say": "Very well.", "sign_as": "", "actions": [], "tied": [], "later": {"what": "", "tools": []}})]
    him.send("open spotify and read this", photo=picture())
    assert [n for n, _ in him.model.asked][1] == him.brain.actions_route and him.model.images[1] == []


def test_dates_go_in_only_after_a_yes_and_come_off_together(him):
    him.model.replies = [found(event(), event("Biology exam", "2027-01-12T09:00"))]
    got = him.send("Add these to my calendar", photo=picture())
    assert "Shall I add them to your calendar?" in words(got)[0] and "Biology exam" in next(e["card"]["text"] for e in got if "card" in e)
    assert not him.office.calendar
    said, = words(him.send("yes"))
    assert said.endswith(", sir. 2 events added to your calendar.")
    assert [e.Subject for e in him.office.calendar] == ["Physics exam", "Biology exam"]
    him.send("undo that")
    assert not him.office.calendar


def test_no_adds_nothing(him):
    him.model.replies = [found(event())]
    him.send("put this in my calendar", photo=picture())
    him.send("no")
    assert not him.office.calendar and not him.brain.actions.awaiting()


def test_the_list_can_be_changed_first(him):
    him.model.replies = [found(event(), event("Biology exam", "2027-01-12T09:00")), found(event())]
    him.send("Add these to my calendar", photo=picture())
    him.send("only the physics one")
    assert "Biology exam" in him.model.asked[1][1] and him.model.images[1]
    him.send("yes")
    assert [e.Subject for e in him.office.calendar] == ["Physics exam"]


def test_the_model_can_say_that_the_calendar_is_what_they_want(him):
    him.model.replies = ["[[events]]", found(event())]
    assert "Shall I add it" in words(him.send("make sure I don't forget any of this", photo=picture()))[0]


def test_what_is_there_already_is_not_added_twice(him):
    him.model.replies = [found(event())] * 2
    for _ in range(2):
        him.send("Add these to my calendar", photo=picture())
        last = words(him.send("yes"))
    assert len(him.office.calendar) == 1 and "already" in last[0]


def test_a_photo_with_no_dates(him):
    him.model.replies = [found(note="There are no dates on it.")]
    assert words(him.send("Add these to my calendar", photo=picture())) == ["There are no dates on it."] and not him.brain.actions.awaiting()


# ---------- what becomes of it ----------
def test_it_goes_when_told_after_a_while_and_with_the_phone(him, monkeypatch):
    photos = him.brain.photos
    him.model.replies = ["Yes, sir."] * 3
    him.send("Did I get this right?", photo=picture())
    assert words(him.send("forget that photo")) == ["It's gone, sir."] and not photos._pages
    monkeypatch.setattr(ph, "KEEP_SECONDS", 0.05)
    him.send("Did I get this right?", photo=picture())
    photos._timer.join(5)
    assert not photos._pages
    monkeypatch.undo()
    him.send("Did I get this right?", photo=picture())
    him.brain.phone.disconnect()
    assert not photos._pages


def test_only_a_phone_that_is_let_in_may_send_that_much(him):
    big = {"text": "x", "photo": base64.b64encode(b"\xff" * 2_500_000).decode()}

    def refused(path, **headers):
        try:
            return ask(him.brain.phone, "POST", path, big, **headers)[0] == 413
        except OSError:  # it hung up before all of it was sent
            return True
    assert refused("/api/say") and refused("/api/say", **{**him.key, "Tailscale_User_Login": "friend@example.com"}) and refused("/api/stop", **him.key)
    assert ask(him.brain.phone, "POST", "/api/say", big, **him.key)[0] == 200  # though it is no photo


def test_a_broken_photo_is_said_and_one_that_is_not_one_refused(him):
    assert "couldn't open that photo" in words(him.send("what's this", photo=b"nothing"), "fault")[0]
    code, _, _ = ask(him.brain.phone, "POST", "/api/say", {"text": "x", "photo": "%%%"}, **him.key)
    assert code == 400


def test_switched_off(tmp_path):
    from jarvis.config import load_config

    cfg = load_config()
    cfg.raw = {**cfg.raw, "photos": {"enabled": False}}
    assert ph.make_photos(cfg) is None and line(tmp_path).picture()["photos"] is False


@pytest.mark.parametrize("said,offers", [("Can I show you a photo?", True), ("let me show you a picture of my homework", True), ("look at this photo", False), ("show me a photo of Petra", False)])
def test_offering_one_without_it(jarvis, said, offers):  # noqa: F811
    assert bool(jarvis.brain.photos.handle(said)) == offers


# ---------- the calendars ----------
class Pattern:
    pass


def test_a_weekly_event_in_outlook(him):
    from test_deeds import Appointment

    made = []
    Appointment.GetRecurrencePattern = lambda self: made.append(Pattern()) or made[-1]
    try:
        o = him.brain.actions.outlook
        start = datetime(2026, 12, 27, 8)  # a Sunday
        said = o.add_event("Maths", start.isoformat(), 45, "", until=datetime(2027, 3, 14))
        p = made[0]
        assert said.endswith("and every week until 14 March.") and (p.RecurrenceType, p.DayOfWeekMask, p.Duration) == (1, 1, 45)
        assert (p.PatternEndDate.month, p.PatternEndDate.day, p.StartTime.hour) == (3, 14, 8)
        gone = []
        him.office.calendar[0].IsRecurring, him.office.calendar[0].Parent = True, types.SimpleNamespace(Delete=lambda: gone.append(1))
        o.undo_add(o.last_change["now"])
        assert gone  # the whole of it, not one week
    finally:
        del Appointment.GetRecurrencePattern


def test_all_day_and_weekly_on_a_mac(monkeypatch):
    import test_mac

    monkeypatch.setattr(test_mac.Event, "weekly", lambda self, until: setattr(self, "until", until), raising=False)
    store = Store()
    c = MacCalendar(store=store)
    day = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=9)
    c.add_event("Trip", day.isoformat(), 1440, all_day=True)
    c.add_event("Maths", (day + timedelta(hours=8)).isoformat(), 45, until=day + timedelta(days=70))
    trip, maths = store.events
    assert trip.AllDayEvent and trip.End.date() == day.date() and maths.until == day + timedelta(days=70)
    assert c.has_event("trip", day) and not c.has_event("Trip", day + timedelta(days=1))


# ---------- no longer than it has to take ----------
def test_a_newer_photo_does_not_wait_for_the_one_before(him):
    go, asked = threading.Event(), []

    def slow(route, chosen, prompt, *, images=None, on_text=None, **kw):
        asked.append(prompt)
        if len(asked) == 1:
            go.wait(20)
        return types.SimpleNamespace(text="It says exit.", route=chosen, switched="")
    him.brain.services.ask = slow
    first = []
    one = threading.Thread(target=lambda: first.append(him.send("is this right?", photo=picture())))
    one.start()
    until = time.time() + 10
    while not asked and time.time() < until:
        time.sleep(0.01)
    got = him.send("what does this say?", photo=picture())
    one.join(10)
    assert not go.is_set() and words(got) == ["It says exit."] and "the photo you sent after it" in words(first[0])[0]
    go.set()
    doing = [e["doing"] for e in got if "doing" in e]
    assert doing[0] == "Finishing what you asked before" and doing[-1].startswith("Looking at your photo with ")


@pytest.mark.parametrize("asked, fast", [("What is this?", True), ("what does this say in English", True), ("Translate this to Arabic", True), ("What kind of plant is this?", True),
                                         ("did I get this right", False), ("what is the answer to question 3", False), ("what's wrong with it", False), ("solve this", False)])
def test_only_what_needs_no_working_out_is_thought_about_less(asked, fast):
    assert quick(asked) is fast


def test_a_photo_that_has_been_made_smaller_on_the_phone_does_not_grow_again():
    sent = picture((1500, 2000), quality=86)
    assert len(smaller(sent)) <= len(sent)
