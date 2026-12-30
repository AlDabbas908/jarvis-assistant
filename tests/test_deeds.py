"""What Jarvis really did, and taking it back (deeds.py, deeds_kept.py, actions/noted.py)."""
import json
import types
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PIL")
from test_common_tasks import Event, at
from together import everything, owner

from jarvis.actions import Action, ActionError, Plan
from jarvis.actions import outlook as ol
from jarvis.deeds import Deeds, _infinitive
from jarvis.deeds_kept import HOW, files_how


@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    brain, did = everything(tmp_path, monkeypatch)
    brain.did = did
    brain.actions.focus = brain.focus
    brain.deeds.path = tmp_path / "deeds.json"
    brain.deeds.now = brain.reminders.now
    return brain


def say(brain, text):
    reply = brain.instant(text)
    assert reply, f"{text}: nobody took it"
    return reply.text


def do(brain, *steps, said="do it"):
    """What a model planned, done in answer to something said."""
    with brain.deeds.request(new=True):
        brain.actions.moved_on()
        brain.actions.heard = said
        return brain.actions.run(Plan(actions=[Action(**s) for s in steps]))


def later(brain, **time):
    now = brain.deeds.now()
    brain.deeds.now = lambda: now + timedelta(**time)


def listed(brain):
    return [d.did for d in brain.deeds.items if not d.undone]


# ---------- Outlook, with a calendar, an inbox and Deleted Items ----------
class Appointment(Event):
    Class, Body = 26, ""

    def __init__(self, office, subject="", start=None, **kw):
        super().__init__(subject, start, **kw)
        self.office = office

    def Save(self):
        super().Save()
        if self not in self.office.calendar:
            self.office.calendar.append(self)

    def Delete(self):
        self.office.calendar.remove(self)
        if not self.IsRecurring:
            self.office.deleted.append(self)

    def Move(self, folder):
        self.office.deleted.remove(self)
        folder.all.append(self)


class Office:
    def __init__(self, *events):
        self.calendar, self.deleted, self.inbox = [], [], []
        self.calendar += [Appointment(self, *e[:2], **(e[2] if len(e) > 2 else {})) for e in events]

    def folder(self, which):
        rows = {ol.CALENDAR: self.calendar, ol.DELETED: self.deleted, ol.INBOX: self.inbox}[which]

        class Items:
            IncludeRecurrences = False
            Count = property(lambda self: len(rows))
            def Sort(self, *a): pass
            def Item(self, i): return rows[i - 1]
            def Restrict(self, test):
                if test.startswith("@SQL"):
                    return self
                left = iter(sorted(rows, key=lambda e: e.Start.replace(tzinfo=None)))
                step = lambda: next(left, None)
                return types.SimpleNamespace(GetFirst=step, GetNext=step)
        return types.SimpleNamespace(Items=Items(), all=rows)


def with_outlook(brain, *events):
    office, o = Office(*events), ol.Outlook()
    o._call = lambda fn, *a, **k: fn(*a)
    o._folder = office.folder
    o._outlook = lambda: types.SimpleNamespace(CreateItem=lambda kind: Appointment(office))
    brain.actions.outlook = o
    return office


def test_an_event_he_added_comes_off_again_and_can_be_put_back(jarvis):
    office = with_outlook(jarvis, ("Padel", at(2, 18)))
    do(jarvis, dict(tool="calendar_add", subject="Dentist", target=at(3, 16).isoformat(), count=45, text="Abdoun"))
    assert len(office.calendar) == 2 and listed(jarvis)[0].startswith("added Dentist to your calendar, ")
    assert say(jarvis, "undo that") == "Undone, sir. Dentist is off your calendar again."
    assert [e.Subject for e in office.calendar] == ["Padel"] and not listed(jarvis)
    assert "I've done it again" in say(jarvis, "actually, put it back")
    assert [e.Subject for e in office.calendar] == ["Padel", "Dentist"] and office.calendar[1].Location == "Abdoun"


def test_an_event_that_was_moved_since_is_left_alone(jarvis):
    office = with_outlook(jarvis)
    do(jarvis, dict(tool="calendar_add", subject="Dentist", target=at(3, 16).isoformat()))
    office.calendar[0].Start = at(4, 9).replace(tzinfo=ol.timezone.utc)
    assert "can't find Dentist on your calendar where I left it" in say(jarvis, "undo that")
    assert len(office.calendar) == 1 and listed(jarvis)


def test_a_cancelled_event_comes_back(jarvis):
    office = with_outlook(jarvis, ("Dentist", at(2, 16), {"Body": "Bring the x-ray"}))
    do(jarvis, dict(tool="calendar_delete", target="dentist"))
    assert "cancelled" in say(jarvis, "yes") and not office.calendar
    assert say(jarvis, "no wait, undo that") == "Dentist is back on your calendar."
    assert office.calendar[0].Body == "Bring the x-ray" and not office.deleted


def test_one_day_of_a_repeating_event_is_made_again_and_he_says_what_is_lost(jarvis):
    office = with_outlook(jarvis, ("Padel", at(2, 18), {"IsRecurring": True, "Body": "Court 3", "Duration": 90}))
    do(jarvis, dict(tool="calendar_delete", target="padel"))
    say(jarvis, "yes")
    said = say(jarvis, "undo it")
    assert "add it afresh" in said and "notes that were in it are lost" in said
    assert office.calendar[0].Duration == 90 and office.calendar[0].Start.replace(tzinfo=None) == at(2, 18)


def test_a_moved_event_goes_back(jarvis):
    office = with_outlook(jarvis, ("Dentist", at(2, 16)))
    do(jarvis, dict(tool="calendar_change", target="dentist", text=at(2, 18).isoformat()))
    say(jarvis, "yes")
    assert office.calendar[0].Start.replace(tzinfo=None) == at(2, 18)
    assert say(jarvis, "undo that").startswith("Undone, sir. Dentist is back to ")
    assert office.calendar[0].Start.replace(tzinfo=None) == at(2, 16)


def test_a_deleted_email_goes_back_to_the_inbox(jarvis):
    office = with_outlook(jarvis)
    mail = types.SimpleNamespace(Class=43, EntryID="1", SenderName="Omar", Subject="Padel", ReceivedTime=datetime(2026, 12, 20, 9, 0))
    mail.Delete = lambda: (office.inbox.remove(mail), office.deleted.append(mail))
    mail.Move = lambda folder: (office.deleted.remove(mail), folder.all.append(mail))
    office.inbox.append(mail)
    jarvis.actions.outlook._find = lambda q, n, which=6: office.inbox[:n]
    do(jarvis, dict(tool="email_delete", target="padel"))
    say(jarvis, "yes")
    assert office.deleted == [mail]
    assert say(jarvis, "undo that") == "Undone, sir. It's back in your inbox." and office.inbox == [mail]


def test_a_sent_email_cannot_be_taken_back_and_he_says_so(jarvis):
    sent = types.SimpleNamespace(to="Omar", subject="Padel", state="sent")
    o = jarvis.actions.outlook
    o.last_sent = lambda: sent if o.went else None
    o.went = None
    do(jarvis, dict(tool="email_draft", to="Omar", subject="Padel", text="See you at six."))
    assert listed(jarvis) == ["wrote an email to Omar about Padel, which hasn't been sent"]
    o.send_draft = lambda: setattr(o, "went", True) or setattr(o, "has_draft", False) or "Sent to Omar."
    say(jarvis, "yes, send it")
    assert listed(jarvis) == ["sent an email to Omar about Padel"]
    said = say(jarvis, "undo that")
    assert said.startswith("That one I can't take back, sir. I sent an email to Omar about Padel, and a sent email can't be called back")
    assert "See you at six" not in jarvis.deeds.path.read_text()


def test_an_email_that_is_only_written_is_thrown_away(jarvis):
    o = jarvis.actions.outlook
    binned = []
    o.bin_draft = lambda: binned.append(1) or True
    do(jarvis, dict(tool="email_draft", to="Omar", subject="Padel", text="See you at six."))
    assert jarvis.actions.awaiting()
    assert say(jarvis, "undo that") == "Undone, sir. I've thrown that email away."
    assert binned and not jarvis.actions.awaiting() and not listed(jarvis)


# ---------- what is kept on the PC ----------
def test_a_reminder_is_undone_and_a_cancelled_one_set_again(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    assert listed(jarvis) == ["set a reminder to call mum at 8 PM"]
    assert say(jarvis, "undo that") == "Undone, sir. Your reminder to call mum is gone." and not jarvis.reminders.items
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "cancel my reminder to call mum")
    assert not jarvis.reminders.items
    assert say(jarvis, "undo that") == "Undone, sir. Your reminder to call mum is set again, at 8 PM."
    assert [r.what for r in jarvis.reminders.items] == ["call mum"]


def test_a_reminder_that_went_off_is_not_put_back_or_called_a_deed(jarvis):
    say(jarvis, "set a timer for 5 minutes")
    r = jarvis.reminders
    with jarvis.deeds.request(new=True):
        r.now = lambda: datetime.now().replace(hour=15, minute=10)
        jarvis.deeds.now = r.now
        r.items = []  # as when it goes off
    assert len(listed(jarvis)) == 1
    with pytest.raises(ActionError, match="gone off"):
        HOW["reminders"](jarvis, jarvis.deeds.items[0].how)


def test_a_moved_reminder_whose_old_time_has_passed_stays(jarvis):
    r = jarvis.reminders
    say(jarvis, "set a timer for 5 minutes")
    say(jarvis, "add 20 minutes to the timer")
    ten = r.now() + timedelta(minutes=10)
    r.now = jarvis.deeds.now = lambda: ten
    assert "time has passed" in say(jarvis, "undo that")
    assert [x.kind for x in r.items] == ["timer"]


def test_a_skipped_day_of_a_repeating_job(jarvis):
    say(jarvis, "wake me up every day at 7")
    first = jarvis.repeats.items[0].due
    say(jarvis, "skip my alarm tomorrow")
    skipped = jarvis.repeats.items[0].due
    assert skipped > first
    say(jarvis, "cancel my repeating alarm")
    say(jarvis, "undo that")
    assert jarvis.repeats.items[0].due == skipped  # still not tomorrow
    say(jarvis, "cancel my repeating alarm"); say(jarvis, "undo that")
    say(jarvis, "undo the skipped one")
    assert jarvis.repeats.items[0].due == first


def test_a_trip_and_its_reminder_go_together(jarvis):
    say(jarvis, "I'm going to Aqaba with Omar this weekend")
    assert jarvis.trips.trips
    assert "Aqaba" in say(jarvis, "undo that") and not jarvis.trips.trips
    say(jarvis, "I'm going to Aqaba with Omar this weekend")
    say(jarvis, "cancel my trip to Aqaba")
    assert not jarvis.trips.trips and "is back, list and all" in say(jarvis, "undo that") and jarvis.trips.trips


def test_the_ia_list_goes_back(jarvis):
    do(jarvis, dict(tool="ia", target="remove", text="economics"))
    assert jarvis.ias.kept["done"]
    say(jarvis, "undo that")
    assert not jarvis.ias.kept["done"]


def test_windows_go_back_and_his_own_way_of_asking_still_works(jarvis):
    desk = jarvis.did.desk
    before = [w.rect for w in desk.windows()]
    say(jarvis, "put Chrome and Spotify side by side")
    assert [w.rect for w in desk.windows()] != before
    assert say(jarvis, "undo that") == "Undone, sir. Your windows are back where they were."
    assert [w.rect for w in desk.windows()] == before
    say(jarvis, "put Chrome and Spotify side by side")
    say(jarvis, "put my windows back")
    assert [w.rect for w in desk.windows()] == before and not listed(jarvis)


def test_only_the_latest_move_of_windows_can_be_undone(jarvis):
    say(jarvis, "put Chrome and Spotify side by side")
    say(jarvis, "minimise Chrome")
    assert [bool(d.how) for d in jarvis.deeds.items] == [False, True]


def test_volume_goes_back_to_where_it_was(jarvis):
    jarvis.actions.pc.volume_now = lambda: (34, False)
    say(jarvis, "set the volume to 80")
    assert say(jarvis, "undo that") == "Undone, sir. The volume is back at 34 percent."
    assert jarvis.actions.pc.calls[-1] == ("volume", "set", 34)
    say(jarvis, "mute my PC")
    say(jarvis, "undo that")
    assert jarvis.actions.pc.calls[-1][:2] == ("volume", "unmute")


def test_spotify(jarvis):
    pc = jarvis.actions.pc
    done = []
    pc.spotify = lambda what, text="", to="": done.append((what, text)) or {
        "like": "Added Hotline by Drake to your Liked Songs.", "shuffle": "Shuffle is on.", "queue": "Queued Not Like Us by Kendrick Lamar.",
        "add": "Added Hotline by Drake to Gym Mix."}.get(what, "")
    do(jarvis, dict(tool="spotify", target="like"))
    assert "out of your Liked Songs" in say(jarvis, "undo that") and done[-1] == ("unlike", "Hotline by Drake")
    do(jarvis, dict(tool="spotify", target="shuffle", text="on"))
    say(jarvis, "undo that")
    assert done[-1] == ("shuffle", "off")
    do(jarvis, dict(tool="spotify", target="queue", text="Not Like Us"))
    assert "can't reach into Spotify's queue" in say(jarvis, "undo that")
    do(jarvis, dict(tool="spotify", target="add", to="gym"))
    jobs = []
    jarvis.actions._use_screen = lambda goal, *a: jobs.append(goal) or ("data", "It's out of Gym Mix.")
    assert say(jarvis, "undo that").endswith("with the mouse. Shall I?") and not jobs
    assert say(jarvis, "yes") == "It's out of Gym Mix." and "Hotline by Drake" in jobs[0]
    assert not [d for d in listed(jarvis) if "Gym Mix" in d]


# ---------- files ----------
def test_a_file_he_made_is_moved_out_of_the_way_not_deleted(jarvis, tmp_path):
    f = tmp_path / "Photo.pdf"
    f.write_text("x")
    jarvis.actions.outlook.save_attachments = lambda *a: ("from Omar, today", [f])
    do(jarvis, dict(tool="email_save", target="Omar"))
    how = jarvis.deeds.items[0].how
    assert "out of your Downloads" in say(jarvis, "undo that") and not f.exists()
    assert ol.Path(how["moves"][0][1]).read_text() == "x"
    say(jarvis, "put that back")
    assert f.read_text() == "x"


def test_a_file_changed_since_is_left(jarvis, tmp_path):
    f = tmp_path / "Report.docx"
    f.write_text("his")
    jarvis.deeds.finished("made a new version of your essay", [str(f)])
    f.write_text("his, with an hour of the user's own work")
    assert "changed since" in jarvis.deeds.undo([jarvis.deeds.items[-1]]) and f.exists()
    assert files_how(jarvis, [tmp_path / "nothing.docx"]) is None


# ---------- which one is meant ----------
def test_undo_that_asks_when_something_else_came_in_between(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "what time is it?")
    say(jarvis, "what can you do?")
    assert say(jarvis, "undo that") == "The last thing I did was set a reminder to call mum at 8 PM. Shall I undo it?"
    assert jarvis.reminders.items
    assert "is gone" in say(jarvis, "yes") and not jarvis.reminders.items


def test_naming_another_one_answers_the_question_too(jarvis):
    say(jarvis, "set a timer for 20 minutes")
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "what time is it?")
    say(jarvis, "undo that")
    assert say(jarvis, "undo the timer") == "Undone, sir. Your timer is gone."
    assert [r.kind for r in jarvis.reminders.items] == ["reminder"] and not jarvis.actions.awaiting()


def test_asking_what_he_did_does_not_come_in_between(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    assert "Say undo that" in say(jarvis, "what did you just do?")
    say(jarvis, "what did you do today?")
    assert say(jarvis, "undo that").startswith("Undone")


def test_repeated_questions_about_the_last_action_do_not_fill_the_turn_list(jarvis):
    say(jarvis, "set a timer for 20 minutes")
    for _ in range(8):
        assert "Say undo that" in say(jarvis, "what did you just do?")
    assert len(jarvis.deeds._turns) == 2
    assert say(jarvis, "undo that").startswith("Undone")


def test_no_leaves_it(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    later(jarvis, minutes=40)
    assert "Shall I undo it?" in say(jarvis, "undo that")
    say(jarvis, "no")
    assert jarvis.reminders.items and listed(jarvis)


def test_by_name_and_a_step_further_back(jarvis):
    office = with_outlook(jarvis)
    do(jarvis, dict(tool="calendar_add", subject="Dentist", target=at(3, 16).isoformat()))
    say(jarvis, "remind me to call mum at 8 tonight")
    assert "off your calendar" in say(jarvis, "undo the dentist appointment") and not office.calendar
    assert jarvis.reminders.items
    assert jarvis.deeds.handle("undo the knot in my tie") is None  # not about anything he did


def test_several_things_in_one_request_are_undone_together(jarvis):
    office = with_outlook(jarvis)
    do(jarvis, dict(tool="calendar_add", subject="Dentist", target=at(3, 16).isoformat()),
       dict(tool="reminder", target=at(1, 9).isoformat(), text="call the dentist"), dict(tool="open", target="Spotify"))
    say(jarvis, "undo that")
    assert not office.calendar and not jarvis.reminders.items
    assert listed(jarvis) == ["opened Spotify"]


def test_undo_alone_is_ctrl_z_unless_he_has_just_done_something(jarvis):
    pc = jarvis.actions.pc
    say(jarvis, "undo")
    assert pc.calls[-1] == ("press", "ctrl+z")
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "undo")
    assert not jarvis.reminders.items
    say(jarvis, "remind me to call mum at 8 tonight")
    later(jarvis, minutes=5)
    pc.calls.clear()
    say(jarvis, "undo")
    assert pc.calls == [("press", "ctrl+z")] and jarvis.reminders.items


def test_a_question_waiting_is_called_off_not_the_thing_before(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "close Spotify")
    assert jarvis.actions.awaiting()
    say(jarvis, "undo that")
    assert not jarvis.actions.awaiting() and jarvis.reminders.items


def test_nothing_to_undo_is_said(jarvis):
    assert "haven't done anything" in say(jarvis, "undo that")
    say(jarvis, "open Spotify")
    assert say(jarvis, "undo that") == "All I did was open Spotify, sir, so there's nothing to take back."


def test_forgetting_and_undoing_that(jarvis):
    say(jarvis, "remember that Abbas's number is 079 555 0100")
    assert "noted" in listed(jarvis)[0]
    say(jarvis, "undo that")
    assert "0100" not in jarvis.notes.text()
    say(jarvis, "forget that I play padel")
    assert "padel" in say(jarvis, "undo that").lower() and jarvis.memory.facts
    assert "padel" not in jarvis.deeds.path.read_text()  # what was forgotten isn't kept here


# ---------- the list ----------
def test_what_did_you_do_today(jarvis):
    assert say(jarvis, "what did you do today?") == "Nothing yet today, sir, apart from talking."
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "open Spotify")
    say(jarvis, "undo the reminder")
    reply = jarvis.instant("what did you do today?")
    assert reply.text == "Today, I set a reminder to call mum at 8 PM, which I took back, and opened Spotify."
    assert "(taken back)" in reply.card["text"] and "Opened Spotify" in reply.card["text"]


def test_only_what_worked_is_on_the_list(jarvis):
    def fails(*a):
        raise ActionError("No.")
    jarvis.actions.outlook.add_event = fails
    do(jarvis, dict(tool="calendar_add", subject="Dentist", target=at(3, 16).isoformat()))
    say(jarvis, "close Spotify")
    say(jarvis, "no")
    assert not listed(jarvis)


def test_days(jarvis):
    d = jarvis.deeds
    now = datetime(2026, 12, 23, 1, 30)  # Wednesday, though still Tuesday to whoever is up
    for when, what in [(datetime(2026, 12, 21, 20), "did monday"), (datetime(2026, 12, 22, 9), "did tuesday"), (datetime(2026, 12, 23, 1), "did late")]:
        d.now = lambda when=when: when
        d.did(what)
    d.now = lambda: now
    assert [x.did for x in d._during("today")[0]] == ["did tuesday", "did late"]
    assert [x.did for x in d._during("yesterday")[0]] == ["did monday"] == [x.did for x in d._during("on monday")[0]]
    assert [x.did for x in d._during("this morning")[0]] == ["did tuesday"]
    assert [x.did for x in d._during("this week")[0]] == ["did monday", "did tuesday", "did late"]


def test_kept_over_a_restart_but_not_what_must_not_be(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "remember that Abbas's number is 079 555 0100")
    again = Deeds(jarvis, jarvis.deeds.path)
    assert [bool(d.how) for d in again.items] == [True, False]
    assert "079 555 0100" in jarvis.deeds.path.read_text()  # only in the line that says what was noted
    assert len(json.loads(jarvis.deeds.path.read_text())) == 2
    assert "can't take back" in again.undo_last()
    jarvis.deeds.path.write_text("{broken")
    assert Deeds(jarvis, jarvis.deeds.path).items == []


def test_a_message_is_on_the_list_by_name_only(jarvis):
    m = jarvis.actions.messages
    m._did("Abbas", "whatsapp", True)
    assert listed(jarvis) == ["sent Abbas a message on WhatsApp"]
    assert "delete it there for everyone" in jarvis.deeds.undo_last(sure=True)


def test_a_model_can_ask_for_both(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    assert "set a reminder to call mum" in jarvis.deeds.about()
    said = do(jarvis, dict(tool="what_i_did", target="today"), said="give me a rundown of everything you got up to")
    assert "reminder to call mum" in said
    do(jarvis, dict(tool="take_back", target="reminder"), said="get rid of the reminder thing you just made")
    assert not jarvis.reminders.items


def test_a_plan_says_what_really_happened(jarvis):
    assert "can't see that among" in do(jarvis, dict(tool="take_back", target="helicopter"))


@pytest.mark.parametrize("did, says", [("opened Spotify", "open Spotify"), ("set a timer", "set a timer"), ("took Dentist off", "take Dentist off"),
                                       ("moved your windows", "move your windows"), ("saved a", "save a"), ("rewrote the text", "rewrite the text"),
                                       ("muted the sound", "mute the sound"), ("called off your trip", "call off your trip"), ("marked it", "mark it")])
def test_said_the_other_way(did, says):
    assert _infinitive(did) == says


@pytest.mark.parametrize("said, whose", [
    ("undo that", "deeds"), ("can you undo that please", "deeds"), ("undo what you just did", "deeds"), ("take that back", "deeds"), ("put it back how it was", "deeds"),
    ("what did you do today?", "deeds"), ("what have you done today", "deeds"), ("what did you do yesterday?", "deeds"), ("what did you change on my PC?", "deeds"),
    ("what did you do last night", "deeds"), ("tell me everything you did today", "deeds"), ("what did you just do?", "deeds"),
    ("undo", "quick_command press_keys"), ("undo the shutdown", "quick_command power"), ("what did I do today?", "->"),
    ("what do I have today?", "quick_command calendar"), ("put my windows back", "windows"), ("go back to the last version", "-> pc (about my own version"),
    ("how do I undo a commit in git?", "->"), ("message Abbas on WhatsApp what did you do today", "-> pc (a message"), ("remind me to undo that at 8 tonight", "reminder"),
    ("what did you do that for?", "->"),
])
def test_who_takes_it(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


def heard(brain, *said) -> list[str]:
    return [owner(brain, s) for s in said]


def test_several_at_once_are_named_first(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    heard(brain, "set a timer for 10 minutes", "remind me to stretch at 9 tonight", "I'm going to Petra from Friday to Sunday")
    asked = owner(brain, "undo the last two things")
    assert "stretch" in asked and "Petra" in asked and "timer" not in asked and asked.endswith("Shall I undo that?")
    assert len(brain.reminders.items) > 1 and brain.trips.trips  # nothing yet
    owner(brain, "yes")
    assert not brain.trips.trips and [r.kind for r in brain.reminders.items] == ["timer"]
    assert "timer" in owner(brain, "undo everything you did today")
    owner(brain, "no")
    assert brain.reminders.items


def test_the_desktop_goes_back_unless_something_was_opened_since(tmp_path, monkeypatch):
    brain, did = everything(tmp_path, monkeypatch)
    assert "up again" in heard(brain, "minimize everything", "undo that")[1]
    assert "Shall I" not in heard(brain, "minimize everything", "open Spotify", "undo that")[2]


def test_a_plugin_goes_by_its_spoken_name(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    assert "started using your Google Calendar plugin." in heard(brain, "use my Google Calendar plugin to add padel at 6", "what did you just do?")[1]


def test_spotifys_volume_is_not_called_nothing(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    assert "didn't see how loud" in heard(brain, "Spotify to full volume", "undo that")[1]


@pytest.mark.parametrize("said", ["un do that", "never mind, undo that"])
def test_other_ways_of_asking(jarvis, said):
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, said)
    assert not jarvis.reminders.items


@pytest.mark.parametrize("said, whose", [("check my Gmail", "-> pc (one of your connected apps)"), ("read my Gmail", "-> pc (one of your connected apps)"),
                                         ("open my Gmail", "quick_command open"), ("any new emails?", "quick_command email"), ("remind me to check my Gmail at 6", "reminder")])
def test_a_connected_app_without_naming_chatgpt(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


def test_a_reminder_that_went_off_is_not_among_them(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    for d in jarvis.deeds.items:
        d.how["off"][0]["due"] = "2020-01-01T08:00:00"
    assert "nothing there I can take back" in say(jarvis, "undo everything you did today")


def test_an_old_yes_cannot_undo_a_reminder(jarvis):
    say(jarvis, "remind me to call mum at 8 tonight")
    say(jarvis, "what time is it?")
    say(jarvis, "what can you do?")
    assert "Shall I undo" in say(jarvis, "undo that")
    jarvis.actions.received_at = 0
    say(jarvis, "yes")
    assert jarvis.reminders.items


@pytest.mark.parametrize("swap", [True, False])
def test_undo_put_back_and_undo_again_only_move_the_same_file(jarvis, tmp_path, swap):
    from pathlib import Path

    path = tmp_path / "Garden.docx"
    path.write_bytes(b"mine")
    jarvis.deeds.finished("made the Word copy", [str(path)])
    deed = jarvis.deeds.items[-1]
    saved = Path(deed.how["moves"][0][1])
    assert "Undone" in jarvis.deeds.undo([deed])
    if swap:
        saved.rename(saved.with_name("original.docx"))
        saved.write_bytes(b"next")
        assert "changed" in jarvis.deeds._redo()
        assert not path.exists() and saved.read_bytes() == b"next"
    else:
        assert "again" in jarvis.deeds._redo()
        assert "Undone" in jarvis.deeds.undo([deed])
        assert not path.exists() and saved.read_bytes() == b"mine"


def test_undo_never_replaces_a_dangling_link_at_the_destination(jarvis, tmp_path):
    from pathlib import Path

    path = tmp_path / "Garden.docx"
    path.write_bytes(b"mine")
    jarvis.deeds.finished("made the Word copy", [str(path)])
    deed = jarvis.deeds.items[-1]
    saved = Path(deed.how["moves"][0][1])
    saved.parent.mkdir(parents=True)
    saved.symlink_to(tmp_path / "absent.docx")
    jarvis.deeds.undo([deed])
    assert path.exists() and saved.is_symlink()


def test_undo_leaves_a_file_that_arrives_after_preflight(jarvis, tmp_path, monkeypatch):
    from pathlib import Path

    path = tmp_path / "Garden.docx"
    path.write_bytes(b"mine")
    jarvis.deeds.finished("made the Word copy", [str(path)])
    deed = jarvis.deeds.items[-1]
    saved = Path(deed.how["moves"][0][1])
    mkdir = Path.mkdir

    def race(folder, *args, **kwargs):
        mkdir(folder, *args, **kwargs)
        if folder == saved.parent:
            saved.write_bytes(b"another program")

    monkeypatch.setattr(Path, "mkdir", race)
    jarvis.deeds.undo([deed])
    assert path.exists() and saved.read_bytes() == b"another program"
