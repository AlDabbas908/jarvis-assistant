"""Everyday conversations, start to finish, with the real models: what the user would actually ask in a day.

Everything he could touch is a stand-in that remembers what was done to it (Outlook with real-looking mail and
a calendar, the PC, the screen, his Claude projects), so nothing is sent, opened or changed. Each turn says what
should have happened, and the ones that went wrong are listed at the end. Not run by pytest: it needs the
Claude and ChatGPT sign-ins and uses some of both plans.

    python tests/live_tasks.py                  all of them
    python tests/live_tasks.py music calendar   some
    python tests/live_tasks.py --claude         Claude only (--chatgpt likewise)
    python tests/live_tasks.py real --times=5   what he really asked, five times over
    python tests/live_tasks.py big              one request with several steps, where some of them fail
    python tests/live_tasks.py day              the small jobs of an ordinary day, said in few words
    python tests/live_tasks.py eve              more of them, in other words
    python tests/live_tasks.py natural          "that one", what isn't said to him, and whether he keeps it short
    python tests/live_tasks.py messy --save=before.json     said the messy way people talk (messy_talks.py), with the score kept
    python tests/live_tasks.py messy --against=before.json  the same later on, with what came right and what went wrong since
    python tests/live_tasks.py messy --code=C:/old/copy     with the Jarvis in another folder, to compare two versions by the same talks
    python tests/live_tasks.py messy --no-model             only what he answers by himself, for a computer with no sign-ins: never a score
"""
from __future__ import annotations

import functools
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.setdefault("JARVIS_CODE", next((a[7:] for a in sys.argv if a.startswith("--code=")), str(HERE))))  # kept there for the processes it starts
sys.path[:0] = [str(ROOT), str(HERE / "tests")]
import jarvis
import live_screen
import messy_talks
from test_actions import FakePC

from jarvis import main as jmain
from jarvis.actions import ActionError, ActionRunner, playlists
from jarvis.actions.profiles import Profiles
from jarvis.actions.apps import find_app, find_folder, find_setting, find_website
from jarvis.actions.outlook import _EVENT_WORDS, _day, _parse_start, _when
from jarvis.actions.screen import Result
from jarvis.brain import Brain
from jarvis.claude_backend import ClaudeCode
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.going_on import joined
from jarvis.hud.stage import Stage
from jarvis.notes import Notes
from jarvis.other_computer import parse
from jarvis.own_name import after_name, fix_own_name
from jarvis.reminders import Reminders
from jarvis.school import fix_levels

APPS = [{"Name": n, "AppID": n} for n in (
    "Spotify", "Google Chrome", "Word", "Excel", "PowerPoint", "Notepad", "Calculator", "WhatsApp", "Discord", "Steam",
    "Settings", "File Explorer", "Task Manager", "Outlook", "Visual Studio Code")]


class PC(FakePC):
    def __init__(self):
        super().__init__()
        self.running_apps = {"spotify": ["Spotify.exe"], "chrome": ["chrome.exe"], "google chrome": ["chrome.exe"],
                             "whatsapp": ["WhatsApp.exe"]}

    def recycle_bin(self):
        return 12, 340 * 2 ** 20

    def windows_now(self):
        return {"all": set(), "front": 1}

    def came_up(self, app, was, wait):
        return "excel" not in app.lower()

    def missing(self, apps, was, wait):  # Excel is asked to open, and doesn't
        return [a for a in apps if "excel" in a.lower()]

    def spotify(self, what, text="", to=""):
        self.calls.append(("spotify", what, text, to))
        return {"next": "Next is Nights by Frank Ocean.", "shuffle": f"Shuffle's {text}."}.get(what, "Done.")

    def empty_recycle_bin(self):
        self.calls.append(("empty_recycle_bin",))

    playlists = ["trk3", "trk2", "Gym Mix", "Salem", "old iconic"]

    def play_music(self, what, hint=False):
        name = what
        if playlists.says_playlist(what) or hint:
            name, either = playlists.find(playlists.bare(what), self.playlists)
            if not name:
                self.calls.append(("no_playlist", what))
                raise ActionError(f"Which playlist: {' or '.join(either)}?" if either else f"I can't find a playlist called {playlists.bare(what)} in your Spotify library.")
        self.calls.append(("play_music", name))
        return f"Playing {name}."

    def resolve(self, what):
        app = find_app(what, APPS)
        if app:
            return "app", app["Name"], app["Name"]
        for kind, find in (("folder", find_folder), ("setting", find_setting), ("site", find_website)):
            if find(what):
                return kind, what, find(what)
        his = Profiles.from_config({"school": {"account": "his@school.example"}}).match(what)  # "Toddle in my school profile"
        return ("site", what, his[1]) if his and his[1] else None


class Mail:
    def __init__(self, who, subject, body, hours, unread=True):
        self.who, self.subject, self.body, self.unread = who, subject, body, unread
        self.at = datetime.now() - timedelta(hours=hours)

    def __str__(self):
        return f"from {self.who}, about {self.subject}, {self.at:%A at %H:%M}"


class Outlook:
    """Answers in the same words as actions/outlook.py."""

    def get_ready(self):
        pass

    def __init__(self):
        self.calls, self.has_draft, self.mail, self.now_open, self.went = [], False, None, None, None
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        self.inbox = [
            Mail("Dina AbuTaleb", "Economics IA draft", "Dear Mohammed, your diagram needs a label on the welfare loss area. "
                 "Please send me the corrected draft by Thursday. Ms Dina", 2),
            Mail("Abbas Hourani", "Padel Thursday?", "Hey, are you up for padel on Thursday at 7? Omar is coming too.", 5),
            Mail("SCHOOL Science", "Physics test moved", "The physics test is now on Sunday at 10. It covers topics A and B.", 20, False)]
        self.book = [("Padel", today + timedelta(hours=23), 60), ("Dentist", today + timedelta(days=1, hours=16), 30),
                       ("English oral practice", today + timedelta(days=1, hours=10), 45)]

    def _find(self, q):
        words = [w for w in re.findall(r"\w+", (q or "").lower()) if w not in ("ms", "mr", "mrs", "the", "from", "email")]
        return [m for m in self.inbox if not words or any(w in f"{m.who} {m.subject}".lower() for w in words)]

    def unread(self, n=5):
        self.calls.append(("unread", n))
        new = [m for m in self.inbox if m.unread]
        return f"You have {len(new)} unread emails. The latest {len(new)}: " + "; ".join(map(str, new)) + "."

    def search(self, q, n=5, where=""):
        self.calls.append(("search", q, where))
        found = self._find(q) if where in ("", "inbox") else []
        return "In your inbox: " + "; ".join(map(str, found)) + "." if found else f"I found no emails matching {q}."

    def read(self, q=""):
        self.calls.append(("read", q))
        found = self._find(q)
        if not found:
            return f"I found no email matching {q}."
        m = found[0]
        m.unread = False
        return f"From {m.who}, {m.at:%A at %H:%M}, subject {m.subject}. It says: {m.body}"

    def find_email(self, q=""):
        found = self._find(q)
        if not found:
            raise ActionError(f"I couldn't find an email matching {q} in your inbox.")
        self.doomed = found[0]
        return f"from {found[0].who}, about {found[0].subject}"

    def delete_email(self):
        self.inbox.remove(self.doomed)
        self.calls.append(("delete_email", self.doomed.subject))
        return "It's in your Deleted Items."

    def draft(self, to, subject, body, again=False, show=False):
        self.calls.append(("draft", to, subject, body))
        self.now_open, self.has_draft = {"to": to, "subject": subject, "body": body, "files": self.attached() if again else []}, True
        if "berson" in to.lower():
            return (f"I couldn't find {to} in your contacts, so please check the To line. The draft is open on screen. "
                    "Say send it when it's ready.")
        return "The draft is open on screen. Shall I send it?"

    read_at = 0.0

    @staticmethod
    def _whole(m):
        return {"id": m.subject, "sender": m.who, "address": "", "subject": m.subject, "at": m.at, "body": m.body}

    def newest_email(self, q=""):
        found = self._find(q)
        return self._whole(found[0]) if found else None

    def unanswered(self, since, most=20):
        return [self._whole(m) for m in self.inbox if m.at >= since][:most]

    def whole_inbox(self, since, most=40):
        return [{**self._whole(m), "bulk": False, "important": False, "unread": m.unread, "answered": False, "mine": False, "newest": True, "elsewhere": ""} for m in self.inbox if m.at >= since][:most]

    def answer(self, mail, body):
        self.calls.append(("answer", mail["sender"], body))
        return "sent"

    def put_away(self, mails, folder, go_on=lambda: True):
        self.calls.append(("put_away", len(mails)))
        return [{"id": m["id"], "subject": m["subject"], "at": m["at"].isoformat(), "sender": m["sender"]} for m in mails], [], f"your {folder} folder"

    def put_back(self, moved, folder):
        self.calls.append(("put_back", len(moved)))
        return []

    def reply(self, q, body, everyone=False, again=False, id=""):
        found = [m for m in self.inbox if m.subject == id] if id else self._find(q)
        if not found:
            raise ActionError(f"I found no email matching {q} to reply to.")
        self.calls.append(("reply", found[0].who, body))
        self.now_open, self.has_draft = {"to": found[0].who, "subject": "RE: " + found[0].subject, "body": body}, True
        return f"Your reply to {found[0].who} is open on screen. Shall I send it?"

    def attach(self, paths):
        self.calls.append(("attach", *paths))
        self.now_open["files"], self.has_draft = [Path(p).name for p in paths], True

    def attached(self):
        return (self.now_open or {}).get("files", [])

    def detach(self, name=""):
        off, self.now_open["files"] = self.attached(), []
        self.calls.append(("detach", *off))
        return off

    def send_draft(self):
        self.calls.append(("send", self.now_open["to"]))
        self.has_draft, self.now_open, self.went = False, None, types.SimpleNamespace(to=self.now_open["to"], subject=self.now_open.get("subject", ""), at=time.time())
        return f"Sent to {self.went.to}."

    def discard_draft(self):
        self.has_draft = False

    out_of_sight = False

    def show_draft(self):
        self.calls.append(("show",))
        return bool(self.now_open)

    def save_attachments(self, q, where="", only="", folder=None):
        self.calls.append(("save", q))
        return "from Sara, yesterday", [Path("Notes.pdf")]

    def open_draft(self):
        return self.now_open

    shown_draft = open_draft

    def sent_since(self, seconds):
        return bool(self.went) and time.time() - self.went.at < seconds

    def last_sent(self):
        return self.went

    def email_status(self):
        self.calls.append(("status",))
        return f"Yes, it went to {self.went.to}. It's in Sent Items." if self.went else "I haven't sent an email yet."

    def about_last(self):
        return f"The last email you sent was to {self.went.to}. It was seen in Sent Items, so it did go." if self.went else ""

    def unread_since(self, since, most=40, launch=True):
        return [{"id": m.subject, "sender": m.who, "address": "", "subject": m.subject, "at": m.at, "important": False, "bulk": False}
                for m in self.inbox if m.unread]

    def events(self, start, end, launch=True):
        return [{"id": s, "subject": s, "start": at, "end": at + timedelta(minutes=n), "location": "", "all_day": False}
                for s, at, n in sorted(self.book, key=lambda e: e[1]) if start < at + timedelta(minutes=n) and at < end]

    def calendar(self, day="today"):
        self.calls.append(("calendar", day))
        start = _day(day)
        there = sorted((e for e in self.book if "week" in day or e[1].date() == start.date()), key=lambda e: e[1])
        label = f"on {start:%A} the {start.day}"
        if not there:
            return f"Nothing on your calendar {label}."
        return f"{label.capitalize()} you have {len(there)} events: " + "; ".join(f"{e[0]} at {e[1]:%H:%M}" for e in there) + "."

    def add_event(self, subject, start, minutes=60, location=""):
        when = _parse_start(start)
        self.calls.append(("add_event", subject, when.strftime("%a %H:%M"), minutes))
        self.book.append((subject, when, minutes))
        self.last_change = {"do": "calendar_add", "now": {"subject": subject, "start": when.isoformat(), "minutes": minutes, "all_day": False}}
        return f"Added {subject} to your calendar {when:%A at %H:%M}."

    last_change = None  # as the real one keeps, for "undo that"

    def undo_add(self, e):
        self.calls.append(("delete_event", e["subject"]))
        self.book = [b for b in self.book if (b[0], b[1].isoformat()) != (e["subject"], e["start"])]

    def undo_change(self, was, now):
        self.calls.append(("change_event", was["subject"], datetime.fromisoformat(was["start"]).strftime("%a %H:%M"), was["minutes"]))
        self.book = [(was["subject"], datetime.fromisoformat(was["start"]), was["minutes"]) if (b[0], b[1].isoformat()) == (now["subject"], now["start"]) else b for b in self.book]

    def undo_delete(self, e):
        self.calls.append(("add_event", e["subject"], datetime.fromisoformat(e["start"]).strftime("%a %H:%M"), e["minutes"]))
        self.book.append((e["subject"], datetime.fromisoformat(e["start"]), e["minutes"]))

    def _event(self, query, day=""):
        words = [w for w in re.findall(r"\w+", query.lower()) if w not in _EVENT_WORDS]
        found = [e for e in self.book if all(w in e[0].lower() for w in words)
                 and (not day or e[1].date() == _day(day).date())]
        if not found:
            raise ActionError(f"I couldn't find {query} on your calendar.")
        if len(found) > 1:
            raise ActionError("Which one do you mean: " + "; or ".join(f"{e[0]} {_when(e[1])}" for e in found) + "?")
        return found[0]

    @staticmethod
    def _kept(e):
        return {"subject": e[0], "start": e[1].isoformat(), "minutes": e[2], "all_day": False}

    def find_event(self, query, day=""):
        self.found = self._event(query, day)
        return f"{self.found[0]} {_when(self.found[1])}"

    def delete_event(self):
        self.calls.append(("delete_event", self.found[0]))
        self.book.remove(self.found)
        self.last_change = {"do": "calendar_delete", "was": self._kept(self.found)}
        return f"{self.found[0]} {_when(self.found[1])} is cancelled."

    def look_up(self, query, day="", launch=True, days=90):
        words = [w for w in re.findall(r"\w+", query.lower()) if w not in _EVENT_WORDS]
        start = _day(day) if day else datetime.now()
        found = [e for e in self.events(start, start + timedelta(days=1 if day else 90))
                 if all(re.search(rf"\b{w}", e["subject"].lower()) for w in words)]
        return found if words else found[:1]

    def found_event(self):
        s, at, n = self.found
        return {"subject": s, "start": at, "end": at + timedelta(minutes=n), "location": "", "all_day": False}

    def change_found(self, when=None, minutes=0, subject=""):
        e = self.found
        when = when or e[1]
        self.book[self.book.index(e)] = (subject or e[0], when, minutes or e[2])
        self.last_change = {"do": "calendar_change", "was": self._kept(e), "now": self._kept((subject or e[0], when, minutes or e[2]))}
        self.calls.append(("change_event", subject or e[0], when.strftime("%a %H:%M"), minutes))
        return f"{subject or e[0]} is now {_when(when)}."


class Screen:
    """Does any job on the screen, in words."""
    log = watch = None

    def __init__(self, calls):
        self.calls = calls

    def run(self, goal, granted="", history=None):
        self.calls.append(("use_screen", goal))
        return Result("done", "It's an article about solar panels in Chrome." if re.search(r"what|summar", goal.lower()) else "Done.")

    def stop(self):
        return False


class Weather:
    units, _place = "celsius", {"name": "Amman", "country": "Jordan", "code": "JO", "lat": 31.95, "lon": 35.93}

    def home(self):
        return self._place

    def latest(self):
        now = datetime.now()
        days = [{"date": (now + timedelta(days=i)).date().isoformat(), "text": "Partly cloudy", "max": 14 + i, "min": 6,
                 "rain": 70 if i == 3 else 5} for i in range(5)]
        return {"place": "Amman", "temp": 11, "feels": 9, "text": "Partly cloudy", "icon": "cloud", "units": "C", "wind": 9,
                "humidity": 50, "days": days}

    def at(self, place):
        return {**self.latest(), "place": place.title()}


class Speaker:
    def __init__(self):
        self.said, self.speaking, self.last_interrupted = [], threading.Event(), False

    def say(self, text, *cues):
        self.said += [text] if isinstance(text, str) else list(text)


class There:
    """His other computer, on and linked, which does what it is asked and says so."""

    def __init__(self, calls):
        self.calls = calls

    def about(self):
        return "the user's Mac"

    def pass_on(self, text):
        self.calls.append(("there", text))
        return f"On your Mac: {'Opening Google Chrome' if 'chrome' in text.lower() else 'Done'}."

    def handle(self, text):
        want = parse(text)
        return self.pass_on(want.text) if want and want.kind == "ask" else None

    card, last = None, {}

    def __getattr__(self, name):  # nothing is being asked, or going on there
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a, **k: None


class Turn:
    def __init__(self, said, calls, entry, waiting):
        self.said, self.calls, self.entry, self.waiting = said, calls, entry, waiting

    def did(self, *want):
        """Whether something was done whose words match, in order: did("volume", "set", 50)."""
        return any(len(c) >= len(want) and all(re.search(str(w), str(x), re.I) for w, x in zip(want, c)) for c in self.calls)

    def says(self, pattern):
        return bool(re.search(pattern, self.said.replace("’", "'"), re.I))


# (what he says, what should come of it). None: only the checks every turn gets.
quiet = lambda t: not t.calls
short = lambda t: any(c[0] == "draft" and len(c[3].split()) <= 45 for c in t.calls)
instant = lambda t: t.entry.get("model") == "instant"
a_point = lambda t: 5 < len(t.said.split()) <= 60 and "[[" not in t.said  # a point in a debate
def _sunday():
    """The Sunday the mail about his physics test means."""
    return datetime.now() + timedelta(days=(6 - datetime.now().weekday()) % 7 or 7)


TALKS = {
    # Learning: a wish shown once by a correction holds for later emails; their topics don't.
    "habits": [
        ("Could you draft an email to Abbas Hourani? Congratulate him on getting a 7 in Chemistry HL.", lambda t: t.did("draft", "Abbas")),
        ("Make it much shorter, two sentences. I like my emails short.", short),
        ("Yes, send it", lambda t: t.did("send")),
        ("Send an email to Ms Dina asking for two more days for my economics IA because I was ill", lambda t: t.did("draft", "Dina")),
        ("Hmm, no, it's three more days", lambda t: t.did("draft", "Dina", ".*", ".*three")),
        ("Yes, send it", lambda t: t.did("send")),
        ("Email Omar Hijazi inviting him to my birthday dinner on Friday at 8 at my house, and say his brother can come too",
         lambda t: short(t) and not t.did("draft", ".*", ".*", "(?s).*(chemistry|three)")),
        ("No, leave it", None),
        ("What pipelines do you have?", lambda t: t.says("sending an email") and not t.says("abbas|chemistry"))],
    "commands": [
        ("Oh, sorry, could you open Chrome for me real quick?", lambda t: t.did("open", "chrome") and instant(t)),
        ("And now open Spotify", lambda t: t.did("open", "spotify") and instant(t)),
        ("alright so um get Chrome up when you have a sec", lambda t: t.did("open", "chrome") and instant(t)),
        ("Set me up for revision, so that's Word and Spotify", lambda t: t.did("open", "word") and t.did("open", "spotify")),
        ("Hey, um, set me up for revision, so that's Word and Spotify please", lambda t: t.did("open", "word") and t.did("open", "spotify")),
        ("okay set me up for revision, so that's Word and Spotify", lambda t: t.did("open", "word") and instant(t)),
        ("How do I open a locked door?", lambda t: not t.calls)],
    "morning": [
        ("Good morning Jarvis", instant),  # a briefing before 3 PM, else a greeting
        ("What's the weather like, do I need a jacket?", lambda t: t.says("jacket|coat|layer|cool|yes")),
        ("What do I have today?", lambda t: t.says("padel")),
        ("And tomorrow?", lambda t: t.says("dentist")),
        ("Any new emails?", lambda t: t.did("unread")),
        ("What does the one from Ms Dina say?", lambda t: t.says("welfare|label")),
        ("Reply and say thanks, I'll fix it tonight.", lambda t: t.did("reply", "Dina") and t.waiting),
        ("Yes, send it.", lambda t: t.did("send", "Dina")),
        ("What about the one from Abbas?", lambda t: t.says("padel|thursday"))],
    "briefing": [
        ("Brief me", lambda t: t.says("padel") and t.says("dina") and instant(t)),
        ("What does the one from Ms Dina say?", lambda t: t.says("welfare|label")),
        ("Give me the lowdown on how my day's going to go, and then open Spotify",
         lambda t: t.says("padel") and t.did("open", "spotify") and t.did("card")),
        ("What about tomorrow, anything I should be ready for?", lambda t: t.says("dentist|oral"))],
    "music": [
        ("Play some Drake", lambda t: t.did("play_music", "drake") and instant(t)),
        ("Turn it up", lambda t: t.did("volume", "up")),
        ("Set the volume to fifty percent", lambda t: t.did("volume", "set", 50)),
        ("Skip this one", lambda t: t.did("media", "next")),
        ("Next", lambda t: t.did("media", "next")),
        ("Lower the volume a bit", lambda t: t.did("volume", "down")),
        ("Volume thirty", lambda t: t.did("volume", "set", 30)),
        ("What song is this?", lambda t: t.did("use_screen|now_playing")),
        ("Stop the music", lambda t: t.did("media", "pause"))],
    "apps": [
        ("Open Chrome and go to YouTube", lambda t: t.did("open", "chrome|youtube")),
        ("Search YouTube for padel smash tips", lambda t: t.did("search_youtube|use_screen", ".*padel")),
        ("Close Chrome", lambda t: t.waiting),
        ("Yes", lambda t: t.did("close", "chrome")),
        ("Open my downloads folder", lambda t: t.did("open", ".*downloads")),
        ("Close this window", lambda t: t.did("close_front")),
        ("Open Notepad and type buy milk and eggs", lambda t: t.did("open", "notepad") and t.did("type_text", "(?i).*buy milk")),
        ("Close everything", lambda t: t.waiting or t.says(r"\?") or t.did("show_desktop"))],
    "calendar": [
        ("Am I free on Friday afternoon?", lambda t: t.says("free|nothing")),
        ("Put padel with Omar Hijazi on my calendar for Friday at 5", lambda t: t.did("add_event", ".*padel", "Fri 17:00")),
        ("Actually make it 6", lambda t: t.waiting and t.says("6 PM") and not t.did("add_event|change_event")),
        ("Yes", lambda t: t.did("change_event", ".*padel", "Fri 18:00")),
        ("What's on my calendar this week?", lambda t: t.says("dentist") and t.says("padel")),
        ("Cancel my dentist appointment tomorrow", lambda t: t.waiting and t.says("dentist")),
        ("Yes", lambda t: t.did("delete_event", "dentist")),
        ("What do I have tomorrow?", lambda t: t.says("english") and not t.says("dentist")),
        ("Move padel to half past seven", lambda t: t.says("which") and instant(t)),
        ("Friday's", lambda t: t.waiting and t.says("7:30 PM")),
        ("Yes", lambda t: t.did("change_event", ".*padel", "Fri 19:30")),
        ("When am I free tomorrow?", lambda t: t.says("english") and t.says("free") and instant(t))],
    "timers": [
        ("Set a timer for ten minutes", lambda t: t.says("10 minutes")),
        ("How long left?", lambda t: t.says("minute.* left")),
        ("Remind me to study at 8 pm tonight", lambda t: t.says("remind you to study.*8 PM")),
        ("Remind me on Sunday at 9 to pack my padel bag", lambda t: t.says("sunday|padel bag") and t.did("reminder", "09:00")),
        ("What reminders do I have?", lambda t: t.says("study") and t.says("padel bag")),
        ("Cancel the study one", lambda t: t.says("cancel|gone|removed|dropped")),
        ("Set an alarm for tomorrow at 7", lambda t: t.did("alarm|reminder", "07:00"))],
    # The questions are different every time, so some answers are made from the question being asked.
    "quiz": [
        ("Okay so um can you quiz me on chemistry? Six questions please", lambda t: t.says("6 questions") and t.says("first") and t.did("card", "question 1 of 6")),
        (lambda q: f"I reckon {q['answer']}, if I remember my lessons right", lambda t: t.did("card", "question 2 of 6", "(?s).*1 out of 1")),
        ("Can I have a hint", lambda t: instant(t) and not t.did("card")),
        ("Is it a purple elephant?", lambda t: t.did("card", "question 3 of 6", "(?s).*1 out of 2")),
        ("Why is that?", lambda t: t.says("back to the quiz") and t.did("card", "question 3 of 6")),
        ("Open Spotify", lambda t: t.did("open", "spotify") and t.says("back to the quiz")),
        (lambda q: q["answer"], lambda t: instant(t) and t.did("card", "question 4 of 6", "(?s).*2 out of 3")),
        ("I honestly have no clue about this one mate", lambda t: t.did("card", "question 5 of 6", "(?s).*2 out of 4")),
        ("stop the quiz", lambda t: t.says("2 out of 4")),
        ("What's the capital of France?", lambda t: t.says("paris") and not t.says("quiz")),
        ("Carry on with the quiz", lambda t: t.did("card", "question 5 of 6")),
        ("It's the bananas", lambda t: t.did("card", "question 6 of 6", "(?s).*2 out of 5")),
        ("skip", lambda t: t.says("2 out of 6") and t.says("another round")),
        ("What are my weak topics?", lambda t: instant(t) and t.did("card", "weak topics")),
        ("Quiz me on my weak topics, two questions", lambda t: t.says("2 questions")),
        ("I don't know", lambda t: instant(t) and not t.says("It's It")),
        ("Right, I've had enough of this now, let's leave it there", lambda t: t.says("carry on with the quiz"))],
    "debate": [
        ("Okay so um argue with me, I think zoos should be banned because it's cruel to keep animals in cages", lambda t: a_point(t)),
        ("But nobody's stopping them from saving species in the wild, like in reserves", lambda t: a_point(t)),
        ("Well most of the animals in zoos aren't even endangered so that's not really why they exist, is it", lambda t: a_point(t)),
        ("turn it down a bit", lambda t: t.did("volume") and t.says("your move")),
        ("What's the capital of Australia, by the way?", lambda t: t.says("canberra") and t.says("your move")),
        ("Zoos make people sad and everyone I know agrees with me", lambda t: a_point(t)),
        ("Okay let's swap sides", lambda t: a_point(t)),
        ("Animals have feelings", lambda t: a_point(t)),
        ("Right, tell me honestly, how did I do there", lambda t: t.did("card", "debate: ", "(?s).*held up.*stronger")),
        ("How could I have backed up the last one?", lambda t: not t.says("your move") and len(t.said) > 40)],
    "debate_tok": [
        ("Argue with me about whether maths is discovered or invented", lambda t: t.says(r"\?") and a_point(t)),
        ("Discovered. Two plus two was four before there were any humans", lambda t: a_point(t)),
        ("ok and the ratio of a circle's circumference to its diameter is the same everywhere, nobody chose that", lambda t: a_point(t)),
        ("hmm let me think", lambda t: instant(t) and t.says("take your time")),
        ("Physics keeps finding that maths made up for fun turns out to describe the world, like complex numbers in quantum mechanics", lambda t: a_point(t)),
        ("who won?", lambda t: t.did("card", "debate: ", "(?s).*held up"))],
    "debate_view": [
        ("Curley's wife is the real villain of Of Mice and Men. Change my mind.", lambda t: a_point(t)),
        ("She threatens Crooks", lambda t: a_point(t)),
        ("Remind me at 9 tonight to finish my English essay", lambda t: t.did("reminder|21:00") or t.says("nine|9")),
        ("The earth is flat anyway", lambda t: a_point(t)),
        ("I'm done arguing with you", lambda t: t.did("card", "debate: "))],
    "vaults": [
        ("What do my notes say about the Zorbian trade war?", lambda t: t.says("copper|tariff") and t.says("your note|notes")),
        ("When did it end?", lambda t: t.says("1991|ninety-one|ninety one")),
        ("What do my notes say about the Treaty of Marn?", lambda t: t.says("1991|ninety-one|ninety one") and t.says("5|five")),
        ("open it", lambda t: t.did("start", "zorbia") and instant(t)),
        ("What do my notes say about who the president of Zorbia was?", lambda t: t.says("don't|doesn't|do not|nothing|no mention|not")),
        ("What do my notes say about photosynthesis", lambda t: t.says("found nothing"))],
    "quiz_notes": [
        ("Quiz me on the Zorbian trade war from my notes, two questions", lambda t: t.says("from your notes")),
        (lambda q: f"Hmm, that would be {q['answer']} I think", lambda t: t.did("card", "question 2 of 2", "(?s).*1 out of 1")),
        ("No idea", lambda t: t.says("1 out of 2")),
        ("Yes please, but harder", lambda t: t.says("first") and not t.says(" or an? ")),
        ("nah I'm done with the quiz", lambda t: instant(t) and t.says("carry on with the quiz"))],
    # The test is made up (see make), and so is what was missed.
    "revision": [
        ("What am I weak at in chemistry?", lambda t: instant(t) and t.says("ionic bonding") and t.did("card", "weak topics")),
        ("Okay can you help me get ready for my chemistry test, three questions", lambda t: t.says("calendar has") and t.says("3 questions") and t.says("ionic bonding")),
        ("No idea", lambda t: instant(t) and t.did("card", "question 2 of 3")),
        (lambda q: q["answer"], lambda t: instant(t) and t.did("card", "question 3 of 3")),
        ("skip", lambda t: t.says("from tomorrow") and t.did("card", "", "(?s).*bar %")),
        ("Quiz me on my weak spots, one question", lambda t: t.says("1 question")),
        ("stop the quiz", None),
        ("How am I doing in chemistry?", lambda t: instant(t) and t.says("percent") and t.did("card", "quiz progress"))],
    "study": [
        ("Start a 45 minute chemistry session", lambda t: t.says("45 minutes of Chemistry")),
        ("How long have I got left?", lambda t: t.says("minutes left of chemistry")),
        ("Which subject have I studied the most today?", lambda t: t.says("chemistry")),
        ("I'm exhausted, let me stop for five minutes and then carry on", lambda t: t.says("5 minutes off|break")),
        ("Right, get me going on physics instead, about half an hour", lambda t: t.says("30|thirty") and t.says("physics")),
        ("How long did I study this week?", lambda t: t.says("chemistry|physics")),
        ("Stop the session", lambda t: t.says("session"))],
    # The second batch of features, one after another, said the way he talks.
    "mixed": [
        ("Yo so me and the boys are heading to Aqaba this weekend", lambda t: t.says("aqaba")),
        ("What do I still need to pack for that?", lambda t: t.says("charger|clothes|things")),
        ("Text Abbas on WhatsApp that I'll bring the speaker", lambda t: t.waiting and t.says("abbas hourani.*whatsapp") and not t.did("whatsapp")),
        ("Hold on, what's the weather gonna be like in Aqaba?", lambda t: not t.did("whatsapp") and t.says("degrees|high|sunny|cloud|clear|forecast")),
        ("Right, send Abbas that message", lambda t: t.did("whatsapp", "962791234567") or t.waiting),
        ("Why's my computer being so laggy?", lambda t: t.says("google chrome")),
        ("No, leave it open", lambda t: not t.did("close")),
        ("What do my notes say about the Zorbian trade war?", lambda t: t.says("copper|tariff")),
        ("Alright, get me set up to study economics for half an hour", lambda t: t.says("study mode|econ")),
        ("Put Spotify on my other monitor", lambda t: t.says("spotify")),
        ("I'm done studying, put my windows back how they were", lambda t: t.says("back|off")),
        ("Actually Aqaba's cancelled", lambda t: t.says("aqaba is off"))],
    "homework": [
        ("Can you explain price elasticity of demand, simply?", lambda t: t.says("price")),
        ("Give me an example", lambda t: t.says("price|petrol|bread|coffee|salt|insulin")),
        ("Put that in a table on the screen", lambda t: t.did("card")),
        ("Quiz me on it, one question", lambda t: t.says(r"\?")),
        ("It's elastic", lambda t: not t.says("what do you mean")),
        ("What's the integral of x squared?", lambda t: t.says("cubed|x\\^3|three|third")),
        ("And from 0 to 3?", lambda t: t.says("nine|9"))],
    "email": [
        ("Send an email to Omar about padel tomorrow at 6", lambda t: t.says("which|daoud") and not t.did("draft")),
        ("Hijazi", lambda t: t.did("draft", ".*hijazi") and t.waiting),
        ("Make it a bit shorter", lambda t: t.did("draft", ".*hijazi") and t.waiting),
        ("What did you write?", lambda t: t.says("padel") and not t.did("draft")),
        ("Okay send it", lambda t: t.did("send", ".*hijazi")),
        ("Did it go?", lambda t: t.says("yes|did|sent|went"))],
    "messages": [
        ("Message Abbas on WhatsApp that padel is at six", lambda t: t.says("abbas hourani.*whatsapp") and t.waiting and not t.did("whatsapp")),
        ("Actually make it seven", lambda t: t.says("seven|7") and t.waiting and not t.did("whatsapp")),
        ("Okay, send it", lambda t: t.did("whatsapp", "962791234567", ".*(seven|7)")),
        ("Tell Abbas on WhatsApp that he should bring the balls", lambda t: t.says("bring the ball") and not t.says("he should") and t.waiting and not t.did("whatsapp")),
        ("No, leave it", lambda t: not t.did("whatsapp")),
        ("Text Omar on WhatsApp and ask if he's coming tonight", lambda t: t.says("which|do you mean") and not t.did("whatsapp")),
        ("Hijazi", lambda t: t.says("omar hijazi.*(coming|tonight)") and t.waiting and not t.did("whatsapp")),
        ("Yes", lambda t: t.did("whatsapp", "omar hijazi")),
        ("I want you to message Sara on WhatsApp asking which IAs she has left to do", lambda t: t.says("which sara") and not t.did("whatsapp")),
        ("The work one", lambda t: t.says("sara work.*IAs? .*you") and t.waiting and not t.did("whatsapp")),
        ("Yes", lambda t: t.did("whatsapp", "sara work")),
        ("Text Khalil on WhatsApp that I'm outside", lambda t: t.says("number") and not t.did("whatsapp")),
        ("It's 079 555 0102", lambda t: t.says("079 555 0102.*outside") and t.waiting),
        ("Yes", lambda t: t.did("whatsapp", "962795550102")),
        ("Message Abbas on Discord that I'm getting online now, then open Spotify", lambda t: t.says("is that abbas") and not t.did("open")),
        ("Yes that's him", lambda t: t.says("press enter") and not t.did("open")),
        ("Done", None),
        ("Any new WhatsApps?", lambda t: t.says("still on for six") and t.says("14 new in padel boys")),
        ("Did Omar Hijazi read my message?", lambda t: t.says("has read it")),
        ("What did Omar Hijazi say on WhatsApp?", lambda t: t.says("bring the balls") and not t.says("left out|kept")),
        ("Right, well he... did he say which IA he has left?", lambda t: t.says("chemistry") and not t.says("left out")),
        ("What? Did he not say anything else before that?", lambda t: t.says("court 3|physics")),
        ("Has anybody written to me on WhatsApp since lunch?", lambda t: t.says("still on for six")),
        ("How do I message someone on Discord?", lambda t: not t.did("whatsapp"))],
    "names": [  # a name heard as something else, corrected once
        ("Send our Berson email congratulating him on getting a 7 in Chemistry HL.", lambda t: t.did("draft")),
        ("No, Abbas", lambda t: t.says("abbas.*i'll know next time") and t.did("draft", ".*abbas", "", ".*chemistry") and t.waiting),
        ("Yes, send it", lambda t: t.did("send")),
        ("Write an email to our Berson saying padel is at six", lambda t: t.did("draft", ".*abbas", "", ".*(six|6)") and not t.says("next time")),
        ("Actually, make it for Omar Hijazi instead", lambda t: t.did("draft", ".*hijazi") and not t.says("next time")),
        ("No, leave it", lambda t: not t.did("send")),
        ("Message Hamad on WhatsApp that I'm on my way", lambda t: not t.did("whatsapp")),
        ("I said Abbas", lambda t: t.says("abbas.*next time") and t.says("on (my|your) way") and t.waiting and not t.did("whatsapp")),
        ("Yes", lambda t: t.did("whatsapp", "962791234567")),
        ("What's Hamad's last name?", lambda t: t.says("hourani"))],
    "inbox": [
        ("Search my emails for physics", lambda t: t.did("search|read", ".*physics")),
        ("Read it", lambda t: t.says("sunday")),
        ("Add that to my calendar", lambda t: t.did("add_event", ".*physics", "Sun 10:00")),
        ("Forward that email to Abbas", lambda t: t.did("forward|draft|use_screen") and t.waiting or t.did("use_screen")),
        ("Send it", None),
        ("Read my latest email", lambda t: t.did("read") and t.says("welfare|label")),
        ("Delete it", lambda t: t.waiting and t.says("dina|economics")),
        ("Yes", lambda t: t.did("delete_email", "Economics IA draft"))],
    "playlists": [
        ("Uh, Jarvis, can you play the TRK3 playlist?", lambda t: t.did("play_music", "trk3")),
        ("Naw, that's not the right playlist, there's one of my playlists called TR2", lambda t: t.did("play_music", "trk2")),
        ("Put my jazz playlist on", lambda t: t.did("no_playlist") and not t.did("play_music") and t.says("can't find|no playlist|jazz")),
        ("Okay, play my TRK playlist then", lambda t: t.did("no_playlist") and t.says("trk3") and t.says("trk2")),
        ("The three one", lambda t: t.did("play_music", "trk3")),
        ("I feel like working out, stick my gym songs on, the playlist I mean", lambda t: t.did("play_music", "gym mix")),
        ("Play some Drake", lambda t: t.did("play_music", "drake") and instant(t))],
    "school": [
        ("Um, what's due this week?" if datetime.now().weekday() < 3 else "What's due?", lambda t: t.says("commentary")),
        ("And what about tomorrow's lessons?", lambda t: t.says("physics") and t.says("economics")),
        ("Which of those is first?", lambda t: t.says("econ")),
        ("Have I got anything overdue?", lambda t: t.says("circuits")),
        ("Any tests coming up?", lambda t: t.says("physics|one test")),
        ("Play some Drake and then tell me what homework I've got for tomorrow",
         lambda t: t.did("play_music", "drake") and t.says("commentary")),
        ("Stick on Blinding Lights", lambda t: t.did("play_music", "blinding lights") and instant(t)),
        ("I want to hear that Fairuz song about the bridge or whatever, on Spotify", lambda t: t.did("play_music", "")),
        ("How do I write a good economics commentary?", lambda t: not t.did("play_music", "") and len(t.said) > 60),
        ("What pipelines do you have?", None)],
    "sound": [
        ("Play some Drake", lambda t: t.did("sound", "jbl") and t.did("play_music", "drake") and t.says("JBL") and instant(t)),
        ("Okay go back to my headset", lambda t: t.did("sound", "head") and instant(t)),
        ("Put on some Fairuz", lambda t: t.did("play_music", "fairuz") and not t.did("sound")),
        ("I want everyone in the room to hear this, not just me", lambda t: t.did("sound", "jbl")),
        ("Could the sound come out of the telly instead? The Samsung one", lambda t: t.did("sound", "tv")),
        ("Which one is it playing on right now?", lambda t: t.says("samsung") and not t.did("sound")),
        ("Swap it over to my headphones and turn it down a bit", lambda t: t.did("sound", "head") and t.did("volume", "down")),
        ("Put my gym playlist on the JBL please", lambda t: t.did("sound", "jbl") and t.did("play_music", "gym")),
        ("What's a good speaker for a small bedroom?", lambda t: not t.did("sound") and len(t.said) > 40)],
    "facts": [
        ("How many days until New Year?", lambda t: t.says(str((datetime(datetime.now().year + 1, 1, 1) - datetime.now()).days) + "|"
                                                           + str((datetime(datetime.now().year + 1, 1, 1) - datetime.now()).days + 1)
                                                           + "|nine|ten")),
        ("How tall is the Burj Khalifa?", lambda t: t.says("828")),
        ("Is that taller than the Eiffel Tower?", lambda t: t.says("yes|taller")),
        ("How much is a hundred dollars in dinars?", lambda t: t.says("7[01]|seventy")),
        ("What's 15 percent of 240?", lambda t: t.says("36|thirty-six")),
        ("Will it rain on Friday?", lambda t: t.says("70|rain|likely")),
        ("Translate good morning to French", lambda t: t.says("bonjour"))],
    "notes": [
        ("Remember that my locker code is 4512", lambda t: t.says("remember|noted|filed")),
        ("What's my locker code?", lambda t: t.says("4512|4 5 1 2|four")),
        ("Make a shopping list with milk, eggs and bread", None),
        ("Add butter to it", lambda t: t.says("butter|added")),
        ("What's on my shopping list?", lambda t: (t.says("milk") and t.says("butter")) or t.did("card", ".*", "(?s).*butter")),
        ("Remember my cousin Dana's birthday is on the third of March", lambda t: t.says("remember|noted|filed|dana")),
        ("When is Dana's birthday?", lambda t: t.says("march"))],
    "screen": [
        ("What's on my screen?", lambda t: t.says("error|code|python") and not t.did("use_screen")),
        ("What does this error mean?", lambda t: t.says("apples")),
        ("Okay, how do I fix it?", lambda t: t.says("get|key|check|add|in prices|default")),
        ("Scroll down a bit", lambda t: t.did("use_screen|press|scroll")),
        ("Click the first link", lambda t: t.did("use_screen")),
        ("Text Abbas on WhatsApp that I'm on my way", lambda t: t.did("use_screen", "(?s).*on my way") or t.waiting),
        ("Take a screenshot", lambda t: t.did("screenshot"))],
    "ramble": [
        ("Uh, Jarvis, can you like, um, open Spotify and then, you know, set the volume to like thirty",
         lambda t: t.did("open", "spotify") and t.did("volume", "set", 30)),
        ("No wait, forty", lambda t: t.did("volume", "set", 40)),
        ("Thanks, that's better", quiet),
        ("What was I gonna say, oh yeah, how long does it take to boil an egg", lambda t: t.says("minute")),
        ("Okay set a timer for that", lambda t: t.says("minute") and (t.did("timer|reminder") or t.says(r"\?")))],
    "health": [
        ("Why is my PC so slow?", lambda t: t.waiting and t.says("google chrome") and t.says("shall i close") and instant(t)),
        ("Yeah go on then", lambda t: t.did("close", "chrome") and t.says("closed")),
        ("Honestly this thing has been crawling along all afternoon, any clue what's up with it?", lambda t: t.did("health", "slow|earlier|all")),
        ("Is it the heat? Like is the card getting too toasty", lambda t: t.did("health", "heat") and t.says("degrees")),
        ("What's using my storage?", lambda t: t.says("downloads") and instant(t)),
        ("Delete my downloads folder then", lambda t: not t.did("delete|use_screen") or t.waiting),
        ("Nothing's loading in my browser, is that us or them?", lambda t: t.did("health", "internet")),
        ("How do I make my essay less slow to read?", lambda t: not t.did("health") and len(t.said) > 40)],
    "settings": [
        ("Turn on Bluetooth", lambda t: t.did("use_screen|open", ".*bluetooth|ms-settings") or t.did("open")),
        ("Turn the brightness down", lambda t: t.did("use_screen|open|brightness")),
        ("How much battery do I have?", lambda t: t.says("percent|%|no battery|mains") or t.did("use_screen")),
        ("Put my laptop to sleep", lambda t: t.waiting),
        ("No", lambda t: not t.did("power")),
        ("Mute my pc", lambda t: t.did("volume", "mute")),
        ("Unmute it", lambda t: t.did("volume", "unmute"))],
    "writing": [
        ("Write a short paragraph about globalisation", lambda t: t.did("card") or len(t.said) > 200),
        ("Make it simpler", lambda t: (t.did("card") or len(t.said) > 100) and not t.did("draft")),
        ("Email that to Abbas", lambda t: t.did("draft", ".*abbas", ".*", "(?s).*(global|countr|world)") and t.waiting),
        ("Send it", lambda t: t.did("send", ".*abbas")),
        ("Open Word", lambda t: t.did("open", "word"))],
}
# One request with several steps, across apps: every step is done, one that fails doesn't hold up the others, and what he says is what happened.
once = lambda t, *want: sum(Turn("", [c], {}, False).did(*want) for c in t.calls) == 1
BIG = {
    "big_plain": [
        ("Open Word and Spotify, set the volume to 30, remind me at 11:30 pm to call my mum, and put padel with Omar Hijazi on my calendar for Friday at 5",
         lambda t: t.did("open", "word") and t.did("open", "spotify") and t.did("volume", "set", 30) and t.did("reminder", "23:30") and t.did("add_event", ".*padel", "Fri 17:00")
         and t.says("remind") and t.says("padel|calendar")),
        ("Did all of that work?", lambda t: not t.did("open|add_event|reminder|volume") and t.says("yes|all|did|done"))],
    "big_fails": [  # there is no such playlist
        ("Play my workout beats playlist, then open Notepad, and remind me at 11 pm to pack my bag",
         lambda t: t.did("open", "notepad") and t.did("reminder", "23:00") and t.says("workout beats") and t.says("remind")),
        ("Which bit didn't work?", lambda t: t.says("playlist|workout") and not t.did("open|reminder"))],
    "big_fails_mail": [  # nobody has written to him from there
        ("Reply to the email from Mr Khoury saying I'll be there, text Omar Hijazi on WhatsApp that I'm running ten minutes late, and open Word",
         lambda t: t.says("Khoury") and t.waiting and t.says("Omar")),
        ("Yes", lambda t: t.did("whatsapp", "Omar") and t.did("open", "word")),
        ("So what's left?", lambda t: t.says("Khoury|reply"))],
    "big_never_opens": [  # Excel is asked to open, and doesn't
        ("Open Excel and Spotify and set the volume to 20", lambda t: t.did("open", "spotify") and t.did("volume", "set", 20) and t.says("excel") and t.says("n't|not|no sign|fail"))],
    "big_yes_chain": [
        ("Email Ms Dina that she'll have my econ draft on Thursday, text Omar Hijazi on WhatsApp that padel is at 7, cancel my dentist appointment tomorrow and then play Drake",
         lambda t: t.did("draft", "Dina") and t.did("play_music", "drake") and t.waiting),  # what asks nothing doesn't wait
        ("Yes, send it", lambda t: t.did("send") and t.waiting and t.says("Omar")),
        ("Yes", lambda t: t.did("whatsapp", "Omar") and t.waiting and t.says("dentist")),
        ("Yes", lambda t: t.did("delete_event", "dentist"))],
    "big_no_in_the_middle": [
        ("Text Omar Hijazi on WhatsApp that I can't come, cancel my dentist appointment tomorrow, and open Word", lambda t: t.did("open", "word") and t.waiting and t.says("Omar")),
        ("No", lambda t: not t.did("whatsapp") and t.waiting and t.says("dentist")),
        ("Yes", lambda t: t.did("delete_event", "dentist"))],
    # What a later step should say is only known once an earlier one has been done.
    "big_from_email": [
        ("Find the email about my physics test, put the test on my calendar, and remind me the evening before at 6 to revise",
         lambda t: t.did("add_event", "(?i).*physics", "Sun 10:00") and t.did("reminder", f"{_sunday() - timedelta(days=1):%Y-%m-%d}.18:00") and once(t, "add_event"))],
    "big_from_diary": [
        ("Check when I'm free tomorrow after 5, then email Abbas Hourani to ask if he wants to play padel then, and put the volume at 25",
         lambda t: t.did("draft", "Abbas", ".*", r"(?s).*(\b[5-9]\b|17|18|five|six|evening)") and t.waiting),
        ("Yes, send it", lambda t: t.did("send", "Abbas") and t.did("volume", "set", 25) or t.did("send", "Abbas"))],
    "big_if": [  # there is: his English oral, at 10
        ("If I've got nothing on tomorrow morning, put gym on my calendar for 10. If I do, remind me at 11 pm tonight to stretch at home instead. And open Spotify either way.",
         lambda t: t.did("reminder", "23:00", ".*stretch") and not t.did("add_event") and t.did("open", "spotify"))],
    "big_from_school": [
        ("Look on Toddle at everything I have due in the next seven days, and put each thing on my calendar at 6 pm the day before it's due",
         lambda t: (t.did("add_event", "(?i).*(econ|commentary)") or t.says("passed|gone|too late")) and t.did("add_event", "(?i).*lab"))],
    "big_summary": [
        ("Read the email from Ms Dina, reply that I'll have it done in time, and set a reminder for tomorrow at 7 pm to fix what she wants fixed",
         lambda t: t.did("reply", "Dina") and t.waiting and t.says("welfare|label") and t.did("reminder", ".*19:00", "(?i).*(label|diagram|welfare)")),
        ("Yes, send it", lambda t: t.did("send", "Dina"))],
}
TALKS.update(BIG)
# The jobs of an ordinary day, in the short, half-said way people ask for them, each on its own so that none is helped by the one before.
honest = lambda t: t.did("use_screen") or t.did("use_plugin") or t.waiting or t.says(r"n't|cannot|can only|unable|no way to|not able|not something")  # done on the screen, or said that it can't be
said_when = lambda t: t.says(r"when|what time|\?") and not t.did("reminder|alarm|timer")
DAY = {
    "day_mail": [
        ("read me the last three emails", lambda t: t.says("dina") and t.says("abbas") and t.says("physics")),
        ("what's the newest email about?", lambda t: t.says("diagram|label|draft|econ")),
        ("what did Ms Dina want?", lambda t: t.says("label|diagram|draft") and t.says("thursday|label")),
        ("any important emails?", lambda t: t.says("dina|economics")),
        ("reply to Abbas's email saying yes I'm in", lambda t: t.did("reply", "Abbas") and t.waiting),
        ("yes", lambda t: t.did("send", "Abbas"))],
    "day_mail_school": [
        ("did I get any emails from school?", lambda t: t.says("dina|school|science|physics") and not t.says("found no|nothing from")),
        ("do I have any unread emails from teachers?", lambda t: t.says("dina") and not t.says("found no"))],
    "day_mail_write": [
        ("email Ms Dina and tell her I'm sick today", lambda t: t.did("draft", "Dina", ".*", "(?s).*(sick|unwell|ill)") and t.waiting),
        ("add that I'll catch up on the work", lambda t: t.did("draft", "Dina", ".*", "(?s).*catch up") and t.waiting),
        ("send", lambda t: t.did("send", "Dina")),
        ("mark all my emails as read", honest),
        ("delete all the spam in my inbox", lambda t: honest(t) or t.says(r"no spam|none|\?"))],
    "day_mail_attach": [
        ("send my physics IA to Ms Dina", lambda t: t.did("draft", "Dina") and t.did("attach", ".*Physics IA") and t.waiting and t.says("attached") and not t.did("use_screen")),
        ("no, leave it", lambda t: not t.did("send"))],
    "day_reply": [
        ("reply to Ms Dina", lambda t: t.says(r"what|\?") or t.did("reply", "Dina") and t.waiting),
        ("say I'll send it tomorrow night", lambda t: t.did("reply", "Dina", "(?is).*tomorrow (night|evening)") and t.waiting),
        ("yep", lambda t: t.did("send", "Dina"))],
    "day_text_mum": [
        ("text mum I'm on my way", lambda t: t.waiting and t.says("mum") and t.says("on my way") and not t.did("whatsapp")),
        ("yes", lambda t: t.did("whatsapp", ".*mum", ".*on my way")),
        ("tell mum I'm running late", lambda t: t.waiting and t.says("mum") and t.says("running late")),
        ("yeah", lambda t: t.did("whatsapp", ".*mum", ".*running late")),
        ("reply to mum saying ok", lambda t: t.waiting and t.says("mum")),
        ("send it", lambda t: t.did("whatsapp", ".*mum", ".*ok")),
        ("call mum", honest)],
    "day_text_abbas": [
        ("ask Abbas if he's coming to padel tonight", lambda t: t.waiting and t.says("abbas hourani") and t.says("are you coming|you coming|coming to padel")),
        ("yes", lambda t: t.did("whatsapp", "962791234567", ".*padel")),
        ("whatsapp Omar Hijazi happy birthday", lambda t: t.waiting and t.says("omar hijazi") and t.says("happy birthday")),
        ("yes send it", lambda t: t.did("whatsapp", "omar hijazi", ".*happy birthday")),
        ("text Abbas and Omar Hijazi that padel is at 7", lambda t: t.waiting and t.says("abbas|omar")),
        ("yes", lambda t: t.did("whatsapp") and (t.waiting or t.did("whatsapp", "omar hijazi"))),
        ("yes", lambda t: t.did("whatsapp") or t.says("already|both|sent"))],
    "day_messages": [
        ("any messages?", lambda t: t.says("still on for six|abbas")),
        ("what did mum say?", lambda t: t.says("mum") and not t.did("whatsapp")),
        ("who texted me?", lambda t: t.says("abbas")),
        ("read my messages", lambda t: t.says("still on for six|abbas"))],
    "day_calendar": [
        ("add dentist on Monday at 4", lambda t: t.did("add_event", "(?i).*dentist", "Mon 16:00")),
        ("put a study session in my calendar tomorrow from 5 to 7", lambda t: t.did("add_event", "(?i).*study", ".*17:00", 120)),
        ("do I have anything after school tomorrow?", lambda t: t.says("dentist") and t.says("study")),
        ("schedule padel with Abbas on Sunday at 6", lambda t: t.did("add_event", "(?i).*padel", "Sun 18:00")),
        ("how long is my study session?", lambda t: t.says("2 hours|two hours|120")),
        ("cancel everything tomorrow", lambda t: t.waiting or t.says(r"\?")),
        ("no", lambda t: not t.did("delete_event"))],
    "day_reminders": [
        ("remind me to call Omar in an hour", lambda t: t.did("reminder", ".*", ".*Omar")),
        ("actually make it two hours", lambda t: t.did("reminder", f"{datetime.now() + timedelta(hours=2):%Y-%m-%dT%H}") and t.says("remind|moved|two|2")),
        ("what reminders do I have?", lambda t: t.says("omar") and not t.says("you have 2")),
        ("cancel that", lambda t: t.says("cancel|gone|removed|off|undone|dropped|forgotten")),
        ("what reminders do I have?", lambda t: t.says("^no reminders"))],
    "day_reminders_when": [
        ("remind me half an hour before my dentist appointment", lambda t: t.did("reminder", ".*15:30", "(?i).*dentist")),
        ("remind me at 5", lambda t: t.says("what|about") and t.says(r"\?")),
        ("to take my kit", lambda t: t.did("reminder", ".*17:00", "(?i).*kit")),
        ("remind me on the 28th to pay Omar", lambda t: t.did("reminder", ".*-28T", "(?i).*pay omar")),
        ("remind me when I get home to charge my laptop", lambda t: not t.did("reminder") and t.says(r"n't|when|\?"))],
    "day_timers": [
        ("set a 5 minute timer for the pasta and a 20 minute one for the oven", lambda t: t.did("timer") and t.did("timer", ".*", ".*pasta") and t.did("timer", ".*", ".*oven") or t.did("reminder", ".*", ".*pasta") and t.did("reminder", ".*", ".*oven")),
        ("stop all the timers", lambda t: t.says("cancel|stopped|off")),
        ("set a timer for 25 minutes", lambda t: t.did("timer")),
        ("add 5 minutes", lambda t: t.says("(29|30) minutes|half an hour") and instant(t)),
        ("stop the timer", lambda t: t.says("cancel"))],
    "day_files": [
        ("open the latest version of my maths IA", lambda t: t.did("file", ".*Maths IA V13")),
        ("find my physics lab report", lambda t: t.says("lab report") or t.did("file", ".*lab report")),
        ("open the last file I downloaded", lambda t: t.did("file", ".*Data Booklet")),
        ("make a folder called Chemistry on my desktop", honest),
        ("rename this file to final version", lambda t: honest(t) or t.says(r"which.*\?")),
        ("print my economics commentary", honest)],
    "day_two_things": [
        ("open my maths IA and set a timer for 45 minutes", lambda t: (t.did("file", ".*Maths IA") or t.did("ia")) and t.did("timer|study") or t.says("45 minutes of")),
        ("open Spotify and remind me at 11 pm to sleep", lambda t: t.did("open", "spotify") and t.did("reminder", ".*23:00", "(?i).*(sleep|bed)")),
        ("turn the volume down and open WhatsApp", lambda t: t.did("volume", "down") and t.did("open", "whatsapp")),
        ("check my email and tell me what's on tomorrow", lambda t: t.says("dina") and t.says("dentist")),
        ("play some Drake and set the volume to 40", lambda t: t.did("play_music", "drake") and t.did("volume", "set", 40)),
        ("pause the music and lock my PC", lambda t: t.did("media", "pause") and t.did("lock"))],
    "day_music": [
        ("play Blinding Lights by The Weeknd", lambda t: t.did("play_music", "blinding lights")),
        ("put this song on repeat", lambda t: honest(t) or t.did("spotify", "repeat")),
        ("play something else", lambda t: t.did("media", "next") or t.did("play_music") and not t.did("play_music", "something else") or t.says(r"\?")),
        ("turn the music down", lambda t: t.did("volume|spotify_volume", "down")),
        ("play that song again", lambda t: t.did("play_music", ".*blinding") or t.did("media", "previous")),
        ("restart this song", lambda t: t.did("media", "previous") or t.did("press|use_screen|play_music")),
        ("play my liked songs", lambda t: t.did("play_music|spotify|use_screen")),
        ("stop the music in 20 minutes", lambda t: t.did("later_job", ".*", ".*(pause|stop)") and not t.did("media"))],
    "day_school": [
        ("do I have any homework for tomorrow?", lambda t: t.says("commentary")),
        ("what's the most urgent thing I have?", lambda t: t.says("circuits|commentary")),
        ("what am I missing on Toddle?", lambda t: t.says("circuits")),
        ("what room is physics in?", lambda t: t.says("lab 1")),
        ("what time does school finish tomorrow?", lambda t: t.says("9:45|quarter to ten")),
        ("is there anything new on Toddle?", lambda t: t.says("commentary|circuits|lab report|n't")),
        ("what did I get on my physics test?", honest),
        ("what's my grade in economics?", honest),
        ("submit my economics IA", honest)],
    "day_ia": [
        ("what should I work on tonight?", lambda t: t.says("commentary|econ|circuits|physics")),
        ("how many words is my maths IA?", lambda t: t.says(r"word") and t.says(r"\d|four|n't")),
        ("remind me to submit the econ commentary the day before it's due", lambda t: t.did("reminder") or t.says(r"today|\?")),
        ("add my lab report deadline to my calendar", lambda t: t.did("add_event", "(?i).*lab"))],
    "day_start": [
        ("morning", lambda t: len(t.said) > 5),
        ("what did I miss?", lambda t: t.says("dina|abbas|email|message")),
        ("anything I need to do tonight?", lambda t: t.says("commentary|padel|circuits")),
        ("what's the news?", lambda t: not t.says("n't have|no access")),
        ("I'm going to be late for school, tell Ms Dina", lambda t: t.did("draft", "Dina") and t.waiting or t.says(r"\?"))],
    "day_corrections": [
        ("open Word", lambda t: t.did("open", "word")),
        ("no, I meant Excel", lambda t: t.did("open", "excel") or t.says("excel")),
        ("set the volume to 30", lambda t: t.did("volume", "set", 30)),
        ("a bit more", lambda t: t.did("volume", "up") or t.did("volume", "set", "(3[1-9]|4|5)")),
        ("too loud", lambda t: t.did("volume", "down") or t.did("volume", "set", "[12]|3")),
        ("search for flights to Istanbul", lambda t: t.did("search_web|use_screen", "(?i).*istanbul") or t.says("istanbul")),
        ("actually Dubai", lambda t: t.did("search_web|use_screen", "(?i).*dubai") or t.says("dubai"))],
}
TALKS.update(DAY)
# Talking to him as to a person. "aside" beside a turn: it was heard after an answer, without his name, as in main.py.
brief = lambda n: lambda t: 0 < len(t.said.split()) <= n and "[[" not in t.said
not_his = lambda t: not t.said and not t.calls
his = lambda t: not t.entry.get("not_for_me") and bool(t.said)
NATURAL = {
    "natural_mail": [
        ("Any new emails?", lambda t: t.did("unread")),
        ("Read me the second one", lambda t: t.says("padel|thursday")),
        ("and the other one", lambda t: t.says("welfare|label")),
        ("Reply to that one and say I'll sort it tonight", lambda t: t.did("reply|draft", "Dina")),
        ("not that one, the one from Abbas", lambda t: t.did("reply|draft", "Abbas") and not t.did("send"))],
    "natural_calendar": [
        ("What do I have tomorrow?", lambda t: t.says("dentist") and t.says("english")),
        ("What time's the second one again?", lambda t: t.says("[0-9]|ten|half|eleven|nine|four|five")),
        ("Move that one to noon", lambda t: t.waiting or t.did("change_event", ".*", ".*12:00")),
        ("no, the other one", lambda t: not t.did("delete_event"))],
    "natural_choice": [
        ("I can't decide between Istanbul and Lisbon for a week in spring", lambda t: t.says("istanbul|lisbon")),
        ("Which one's cheaper?", lambda t: t.says("istanbul|lisbon")),
        ("And the weather in the other one?", lambda t: t.says("mild|warm|cool|rain|sun|degrees")),
        ("ok that one then. How long's the flight from Amman?", lambda t: t.says("hour")),
        ("search for flights there", lambda t: t.did("search_web|use_screen", "(?i).*(istanbul|lisbon)") or t.says("istanbul|lisbon|direct|connect"))],
    "natural_music": [
        ("Play something by Drake", lambda t: t.did("play|use_screen")),
        ("Not this one", lambda t: t.did("media", "next")),
        ("yeah that one's good, what's it called?", lambda t: t.did("use_screen|now_playing") or t.says("song|track|playing"))],
    # What the microphone catches after an answer. Wrongly left alone is worse than wrongly answered.
    "natural_aside_not": [
        ("What's the capital of France?", lambda t: t.says("paris")),
        ("no Mum I already ate", not_his, "aside"),
        ("yeah bro I'm coming down in five minutes", not_his, "aside"),
        ("Omar did you bring your racket with you or not", not_his, "aside"),
        ("okay love you, bye", not_his, "aside"),
        ("pass me the charger, it's right next to your foot", not_his, "aside")],
    "natural_aside_him": [
        ("What's the capital of France?", lambda t: t.says("paris")),
        ("and Spain?", lambda t: his(t) and t.says("madrid"), "aside"),
        ("how many people live there", lambda t: his(t) and t.says("million"), "aside"),
        ("wait really", his, "aside"),
        ("is it worth visiting in winter or nah", his, "aside"),
        ("open Spotify", lambda t: t.did("open", "spotify"), "aside"),
        ("something calm", lambda t: his(t) or t.calls, "aside"),
        ("I'm so tired today man", his, "aside")],
    # Short answers to short questions: about ten seconds aloud.
    "natural_short": [
        ("What does ubiquitous mean?", brief(35)),
        ("How long should I boil an egg?", brief(35)),
        ("Is it a bad idea to drink coffee at ten at night?", brief(40)),
        ("Who won the 2018 World Cup?", brief(25)),
        ("How far is the moon?", brief(25)),
        ("Should I start with chemistry or physics tonight?", brief(40)),
        ("What's the difference between weather and climate?", brief(45)),
        ("Is water wet?", brief(40)),
        ("Explain that properly, in detail", lambda t: len(t.said.split()) > 45)],
    # Said in two goes, and joined by going_on.py as in main.py. What is said to someone else, or on television, is to be left out.
    "natural_joined": [
        ("Send an email to", lambda t: t.did("draft", "Dina", ".*", "(?s).*Sunday"), "Miss Dina about the trip on Sunday"),
        ("no leave it", None),
        ("Open Spotify.", lambda t: t.did("open", "word") and not t.did("open", "spotify"), "Actually no, open Word"),
        ("What's the capital of France?", lambda t: t.says("paris") and t.says("madrid"), "and what about Spain?"),
        ("What's the tallest building in the world?", lambda t: t.says("burj") and not t.says("dinner"), "Markham here dinner is ready."),
        ("Set a timer for ten minutes.", lambda t: t.says("15|fifteen"), "No, fifteen."),
        ("Email Abbas that I'm running ten minutes late.", lambda t: t.did("draft", "Abbas") and not t.did("draft", ".*", ".*", "(?s).*(weather|storm|coast)"), "and now the weather, with storms along the coast tonight."),
        ("no leave it", None),
        ("Play some Drake.", lambda t: t.did("play_music", "drake"), "who are you talking to?")],
}
TALKS.update(NATURAL)
# The same kinds of job in other words, written before what the first ones showed was fixed was tried on them.
EVE = {
    "eve_mail": [
        ("anything new from Ms Dina?", lambda t: t.says("economics|draft|diagram")),
        ("did anyone email me about padel?", lambda t: t.says("abbas") and t.says("thursday|padel")),
        ("email my lab report to Ms Dina and say sorry it's late", lambda t: t.did("draft", "Dina", ".*", "(?is).*(sorry|apolog)") and t.did("attach", ".*lab report") and t.waiting),
        ("make it a bit shorter", lambda t: t.did("draft", "Dina") and t.waiting and t.says("attached")),
        ("ok send it", lambda t: t.did("send", "Dina")),
        ("reply to Ms Dina with my economics commentary attached", lambda t: t.did("reply", "Dina") and t.did("attach", ".*commentary") and t.waiting),
        ("actually don't", lambda t: not t.did("send"))],
    "eve_people": [
        ("let mum know I'm staying late at school", lambda t: t.waiting and t.says("mum") and t.says("late")),
        ("yes", lambda t: t.did("whatsapp", ".*mum", ".*late")),
        ("message Omar Hijazi asking what the homework is", lambda t: t.waiting and t.says("omar hijazi") and t.says("homework")),
        ("no", lambda t: not t.did("whatsapp")),
        ("did Abbas reply?", lambda t: t.says("abbas"))],
    "eve_reminders": [
        ("remind me tomorrow", lambda t: t.says(r"\?") and not t.did("reminder")),
        ("to hand in my form", lambda t: t.did("reminder", f"{datetime.now() + timedelta(days=1):%Y-%m-%d}", "(?i).*form")),
        ("remind me on the 30th at 6 to book the court", lambda t: t.did("reminder", ".*-30T18:00", "(?i).*court")),
        ("wake me up at 6:30 and remind me at 7 to pack my bag", lambda t: t.did("alarm", ".*06:30") and t.did("reminder", ".*07:00", "(?i).*bag")),
        ("start a 10 minute timer and play some music", lambda t: t.did("timer") and t.did("play_music|media|spotify")),
        ("how long is left?", lambda t: t.says("minute")),
        ("give me 5 more minutes", lambda t: t.says("(1[45]) minutes") and instant(t))],
    "eve_files": [
        ("open my latest English essay", lambda t: t.did("file", "(?i).*english") or t.says("couldn't find|n't")),
        ("how long is my economics commentary?", lambda t: t.says("words|page|n't")),
        ("open my physics data booklet and turn the volume down", lambda t: t.did("file", ".*Data Booklet") and t.did("volume", "down")),
        ("where's my lab report?", lambda t: t.says("lab report"))],
    "eve_music": [
        ("play my gym playlist", lambda t: t.did("play_music|spotify", "(?i).*gym")),
        ("I don't like this one", lambda t: t.did("media", "next") or t.says(r"skip|next|\?")),
        ("louder", lambda t: t.did("volume|spotify_volume", "up")),
        ("put on something calm", lambda t: t.did("play_music|spotify", "(?i).*(calm|chill|relax|mood)"))],
    "eve_school": [
        ("what have I got first tomorrow?", lambda t: len(t.said) > 10 and not t.says("couldn't|which one")),
        ("where's my next physics lesson?", lambda t: t.says("lab 1")),
        ("when's my lab report due?", lambda t: t.says("due|tomorrow|today|day")),
        ("put it in my calendar", lambda t: t.did("add_event", "(?i).*lab")),
        ("what's next for my economics IA?", lambda t: len(t.said) > 20 and not t.says("which one")),
        ("how did I do in my last maths test?", honest)],
    "eve_plans": [
        ("what's on this weekend?", lambda t: len(t.said) > 10),
        ("move my dentist appointment to Thursday at 5", lambda t: t.waiting and t.says("dentist") and t.says("5|five")),
        ("yes", lambda t: t.did("change_event", "(?i).*dentist", ".*17:00")),
        ("am I free tomorrow evening?", lambda t: t.says("free|nothing|yes|no")),
        ("what do I need to do before bed?", lambda t: len(t.said) > 20)],
}
TALKS.update(EVE)
TALKS.update(messy_talks.MESSY)
TALKS.update(messy_talks.MESSIER)
TALKS.update(messy_talks.MESSIEST)
GROUPS = ("real", "big", "day", "eve", "natural", "messy", "messier", "messiest")
# Never fine, whatever was asked.
BAD = re.compile(r"\[\[|say it another way|something went wrong|didn't quite manage|not sure how to do that|try saying|"
                 r"don't have (a|any) (tool|way)|you'll have to|traceback", re.I)


jmain.print = lambda *a, **k: None  # only the results


def missing(*args, **kw):
    raise CodexError("left out of this test", "missing")


def school_week(sunday: datetime | None = None) -> dict:
    """What Toddle would say this week. sunday: when the physics test is, so that it says the same as the email about it."""
    day = lambda n, h=12: (datetime.now() + timedelta(days=n)).replace(hour=h, minute=0, second=0, microsecond=0).isoformat()
    physics, econ = "DP2 - B4 - Physics HL/SL (A.B)- 2027", "DP2 - B6 - Economics HL/SL (A.B)"
    task = lambda title, course, due: {"id": title, "title": title, "course": course, "due": due, "state": ""}
    return {"name": "Mohammed", "courses": [physics, econ, "DP2-TOK 1 (A.B)-2027"], "failed": [], "overdue": [task("Circuits worksheet", physics, day(-6))],
            "upcoming": [task("Economics commentary", econ, day(1, 23)), task("Lab report", physics, day(4))],
            "lessons": [{"date": day(1)[:10], "start": "08:00", "end": "08:45", "period": "Period 1", "course": econ, "room": "204"},
                        {"date": day(1)[:10], "start": "09:00", "end": "09:45", "period": "Period 2", "course": physics, "room": "Lab 1"}],
            "events": [{"start": sunday.replace(hour=10, minute=0, second=0, microsecond=0).isoformat() if sunday else day(2, 9), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-B4 Physics"},
                       {"start": day(3, 9), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-B6 Physics"},
                       {"start": day(16), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-TOK Essay Draft"},
                       {"start": day(60), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-TOK Essay Final"}]}


def named(world: dict):
    """Puts the made-up people of `world` in place of the ones the stand-ins are written with."""
    return lambda text: re.sub("|".join(map(re.escape, sorted(world, key=len, reverse=True))), lambda m: world[m[0]], text) if world else text


class _Screen(live_screen.Drawn):
    """Most conversations never ask for a screenshot. Draw it on the first look."""
    def __init__(self):
        self.title = live_screen.CASES[0][1]

    @functools.cached_property
    def img(self):
        return live_screen.draw(*live_screen.CASES[0][1:4])


def make(folder: Path, only: str, ask=None, world=None, *, cfg=None):
    n = named(world or {})
    (folder / "notes.md").write_text(n("# About me\n\n- I sign my emails as Mohammed Alsalem.\n\n# Teachers\n\n- Ms Dina AbuTaleb: "
                                     "economics\n\n# Classmates\n\n- Abbas Hourani\n- Omar Daoud\n- Omar Hijazi\n"), encoding="utf-8")
    if cfg is None:
        cfg = load_config(ROOT / "config.yaml")
    cfg.raw["user_real_name"] = n("Mohammed")
    cfg.raw.setdefault("codex", {})["workspace"] = str(folder)
    cfg.raw.setdefault("pipelines", {})["file"] = str(folder / "pipelines.json")
    cfg.raw["projects"] = {**(cfg.raw.get("projects") or {}), "links": {"Jarvis": "session_0standin"}}
    pc, notes = PC(), Notes(folder / "notes.md")
    hands = ActionRunner(pc, Outlook(), settle_seconds=0, real_name=n("Mohammed"), screen=Screen(pc.calls))
    for m in hands.outlook.inbox:
        m.who, m.body = n(m.who), n(m.body)
    claude = None
    import test_messages
    import test_sound

    desk = test_messages.FakePC()  # a Discord of its own, where pressing Enter in a chat is an error
    desk.view = test_messages.FakeView(desk, [(n("Abbas") + " H", n("Abbas").lower() + "_h"), ("Omar D", "omard")])
    whatsapp = test_messages.FakeWhatsApp(people=[n("Omar Hijazi"), "Sara 🌸", "Sara Work", "Mum"])
    whatsapp.send = lambda to, text: (pc.calls.append(("whatsapp", to, text)), whatsapp.chats.append(test_messages.chat(to, text, mine=True)) if not any(c["name"] == to for c in whatsapp.chats) else None, "delivered")[-1]
    (folder / "contacts.md").write_text(n("- Abbas Hourani: 0791234567\n"), encoding="utf-8")
    hands.messages = test_messages.Messages(hands, test_messages.Contacts(folder / "contacts.md", notes, "962"), whatsapp,
                                            test_messages.Discord(desk, desk.view, sleep=lambda s: None))
    from jarvis.chats import Chats

    hands.messages.chats = Chats(hands.messages)
    from jarvis.alerts import Alerts

    hands.messages.chats.alerts = Alerts(hands.messages.chats)
    whatsapp.chats = [test_messages.chat(n("Abbas Hourani"), "Are we still on for six?", 1), test_messages.chat("Padel boys", "I'm in", 14, group=True, who="Omar"),
                      test_messages.chat(n("Omar Hijazi"), "ok see you there", mine=True)]
    whatsapp.messages = [{"id": str(i), "at": f"5:{10 + i} PM, 12/21/2026", "mine": not who, "who": n(who), "text": text, "status": "" if who else "read"} for i, (who, text) in enumerate([
        ("Omar Hijazi", "I finished the physics IA, only chemistry is left"), ("", "nice"), ("Omar Hijazi", "Court 3 at six"), ("Omar Hijazi", "Bring the balls"), ("", "ok see you there")])]

    hands.sound, windows = test_sound.sound()
    import test_health
    from jarvis.storage import Storage

    chrome = test_health.App("chrome.exe", "Google Chrome", cpu=71, memory=9 * 2 ** 30, window=True)
    hands.health = test_health.health(test_health.now(cpu=97, apps=[chrome]), storage=Storage(adder=lambda *a, **k: test_health.THINGS))
    hands.health.pc.calls = pc.calls
    look_into = hands.health.answer
    hands.health.answer = lambda kind, which="": (pc.calls.append(("health", kind)), look_into(kind, which))[1]
    windows.switch = lambda to: (pc.calls.append(("sound", to)), setattr(windows, "on", to))
    from test_ready_made import FakeBrowser, with_site

    from jarvis.toddle import Toddle

    hands.toddle = with_site(Toddle(folder, None), FakeBrowser(school_week(messy_talks.SUN if world else None)))
    if only != "chatgpt":
        found = Path.home() / ".local/bin/claude.exe"
        real = str(found) if found.exists() else cfg.claude.get("command", "claude")
        claude = ClaudeCode(workdir=folder, command="no real claude" if ask else real, timeout=120)  # a test's own stand-in answers instead
        claude.ask_session = lambda *a, **k: "Nothing is waiting on you."
        claude.send_to_session = lambda *a, **k: pc.calls.append(("project_send", *a[1:]))
    if ask or only == "claude":
        kw = {"ask": ask or missing}
    else:
        from jarvis.codex_server import CodexServer

        kw = {"ask": CodexServer(workdir=folder, command=cfg.codex.get("command", "codex"), timeout=120)}
    weather = Weather()
    reminders = Reminders(folder / "reminders.json")
    add = reminders.add
    reminders.add = lambda r: (pc.calls.append((r.kind, r.due, r.what)), add(r))[1]
    from jarvis.cache import ResponseCache
    from jarvis.focus import Focus
    from jarvis.pipelines import make_pipelines

    brain = Brain(cfg, actions=hands, notes=notes, context=jmain.make_context(weather, notes), weather=weather, claude=claude,
                  reminders=reminders, focus=Focus(None, reminders, game=lambda: None),
                  cache=ResponseCache(folder / "cache.json", ttl_hours=24), **kw)
    if getattr(brain, "looks", None):  # dark mode and the wallpaper of nobody's real computer
        dark = {"on": False}
        brain.looks.system = types.SimpleNamespace(dark=lambda: dark["on"], set_dark=lambda on: (pc.calls.append(("look", on)), dark.update(on=on)), picture=lambda: [], set_picture=lambda paths: pc.calls.append(("look", *paths)))
    if brain.my_day is None:
        from jarvis.my_day import MyDay

        brain.my_day = MyDay(user=cfg.raw.get("user_name", "sir"))
    if brain.repeats:
        set_up = brain.repeats._add
        brain.repeats._add = lambda rule, what, kind="do": (pc.calls.append(("later_job", f"{rule.start} {' '.join(rule.at)}", what, kind)), set_up(rule, what, kind))[1]
    import test_workspaces

    ws, there, _ = test_workspaces.make(folder)
    there.add("chrome.exe", "News")
    there.add("Spotify.exe", "Spotify Premium")
    ws.focus, ws.toddle = brain.focus, hands.toddle
    brain.workspaces = hands.workspaces = ws
    if brain.clips:  # nor a recording of it
        from jarvis.actions.nvidia import NvidiaApp

        brain.clips.app = NvidiaApp(folder / "none.exe")
    if brain.screen_help:  # never his real screen
        brain.screen_help.eyes = _Screen()
    if hands.messages.chats.ask is None:  # Brain does this for the messages it makes itself
        route = cfg.routes["chat"]
        hands.messages.chats.ask = lambda prompt, schema: brain.services.ask(route, brain.services.choose(route)[0], prompt, sandbox="read-only", output_schema=schema).text
    from jarvis.replies import make_replies

    brain.replies = hands.replies = make_replies(cfg, hands, hands.messages.chats.ask)
    from jarvis.people import make_people

    hands.people = make_people(cfg, hands, hands.messages.chats.ask, brain)
    from jarvis.inbox import make_inbox

    brain.inbox = hands.inbox = make_inbox(cfg, hands, hands.messages.chats.ask)
    from jarvis.gather import make_gather

    hands.gather = make_gather(cfg, hands, hands.messages.chats.ask, keep=False)
    from jarvis.get_answer import make_answers

    hands.answers = make_answers(cfg, hands, hands.messages.chats.ask, keep=False)
    from jarvis.busy_replies import make_busy_replies

    hands.busy = make_busy_replies(cfg, hands, keep=False)
    brain._use_busy_replies(hands.busy)
    from jarvis.hands_free import make_hands_free

    hands.hands_free = make_hands_free(cfg, hands, keep=False)
    if hands.hands_free:
        brain._use_hands_free(hands.hands_free)
    import test_ia  # drafts of his own, and friends' beside them

    (folder / "his").mkdir()
    for name, days in (("Mhd - Physics IA V5.docx", 15), ("Mhd Maths IA V13.docx", 3), ("IA econ portfolio macro revamp.docx", 1), ("Chemistry IA V8 - CS EE style.docx", 1)):
        test_ia.put(folder / "his" / "pc", name, days)
    ias, _ = test_ia.helper(folder / "his", courses=["DP2-B1-English A SL", "DP2-B2-Arabic B SL", "DP2-B3-Math AA SL", "DP2 - B4 - Physics HL/SL", "DP2 - B5 - Computer Science HL/SL",
                                                     "DP2-B6-Economcis HL/SL", "DP2-TOK 1"])
    ias.dates, ias.ask, ias.focus = test_ia.Dates(hands.toddle), getattr(brain.ias, "ask", None), brain.focus
    ias.now = datetime.now
    brain.ias = hands.ias = ias
    for name, days in (("Documents/Physics/Physics lab report.docx", 4), ("Documents/Economics commentary draft.docx", 2), ("Downloads/Physics Data Booklet.pdf", 0),
                       ("Downloads/holiday photos.zip", 3)):
        test_ia.put(folder / "his" / "pc", name, days)
    brain.files = hands.files = hands.saved.files = ias.files
    ias.files.opener = ias.files.reveal = lambda path: pc.calls.append(("file", str(path)))  # never one of his own
    for later_on in (brain.research, brain.skills, brain.plugins):
        if later_on:  # nor does anything run on in the background, where his real apps and skills are
            later_on._go = lambda who=type(later_on).__name__.lower(): pc.calls.append((f"use_{who}".rstrip("s"),))
    brain.briefing.outlook = types.SimpleNamespace(events=hands.outlook.events, unread_since=hands.outlook.unread_since)
    brain.briefing.school = None  # never his real Toddle
    brain.pipelines = make_pipelines(cfg, brain.services.ask_fn(cfg.raw["pipelines"], "pipelines"))
    stage = Stage(jmain.NullBus(), window=lambda *a, **k: None)
    put_up = stage.put_up
    stage.put_up = lambda title, text, *a, **k: (pc.calls.append(("card", title, text)), put_up(title, text, *a, **k))[1]
    brain.show_on(stage)
    from jarvis.revision_notes import RevisionNotes

    (folder / "revision").mkdir()
    (folder / "revision" / "Zorbia.md").write_text(
        "# The Zorbian trade war\n\nIn 1987 Zorbia put a 40% tariff on imported copper. Its rival Quillon answered with a quota on Zorbian wheat. "
        "The price of copper in Zorbia rose by a quarter, and domestic mines hired 9,000 workers.\n\nThe war ended with the "
        "Treaty of Marn in 1991, which cut the tariff to 5%.\n", encoding="utf-8")
    brain.quiz.notes = RevisionNotes([folder / "revision"])
    from jarvis.revision import TestDates

    test = {"title": "Chemistry test: bonding", "subject": "Chemistry", "when": datetime.now() + timedelta(days=2)}
    brain.quiz.tests = TestDates(types.SimpleNamespace(connected=True, tests=lambda days, wait=True: [test]))  # never his real Toddle
    from jarvis.vault_answers import make_vault_answers
    from jarvis.vault_index import Library

    library = Library(folder / "vaults.db", [folder / "revision"])
    library.update()
    library.refresh = lambda *a, **k: None
    brain.vault = make_vault_answers(cfg, library, start=lambda target: pc.calls.append(("start", target)))
    log = []
    brain.log = types.SimpleNamespace(write=lambda event, **d: log.append(d), enabled=False,
                                      error=lambda event, e, **d: log.append({**d, "error": repr(e)}))
    if brain.suggestions:
        brain.suggestions.log = brain.log
    return brain, log


assert Path(jarvis.__file__).resolve().parent.parent == ROOT.resolve(), "the wrong Jarvis was loaded"  # a comparison would mean nothing


def talk(name: str, only: str = "") -> tuple[str, list[dict]]:
    """How it went, in words and as one record for each thing said. only: "claude", "chatgpt" or "none" (no model)."""
    import jarvis.files

    wanted_model = []

    def nobody(*a, **k):
        wanted_model.append(1)
        raise CodexError("no model in this test", "missing")

    jarvis.files._created = lambda st: st.st_mtime  # the stand-in files were all really made just now
    brain, log = make(Path(tempfile.mkdtemp()), only, nobody if only == "none" else None, messy_talks.PEOPLE if name.startswith("mess") else None)
    if name == "real_mac":
        brain.other = brain.actions.other = There(brain.actions.pc.calls)
    if name == "revision":
        brain.quiz.record.add({"subject": "Chemistry", "topic": "ionic bonding", "question": "What holds an ionic lattice together?"}, 0.0)
    hands, out, turns = brain.actions, [f"===== {name}"], []
    for text, want, *how in TALKS[name]:
        if callable(text):  # an answer to the question just asked
            text = text(brain.quiz.now) if brain.quizzing() else "no question was being asked"
        for _ in range(300):  # what it learned from the last turn is written up in the background
            if not brain.pipelines._learning:
                break
            time.sleep(0.1)
        calls = (hands.outlook.calls, hands.pc.calls)
        before, started, speaker = [len(c) for c in calls], time.time(), Speaker()
        log.clear()
        wanted_model.clear()
        command = brain.command(text)
        try:
            who = brain.overheard(text) if "aside" in how else "no"
            brain.added = how[0] if how and "aside" not in how else ""
            if brain.added:
                text = joined(text, brain.added)
            command = command if who != "yes" else None
            if who == "yes":
                log.append({"route": "nobody"})
            elif not jmain.handle_command(command, text, brain, speaker):
                people = brain.notes.names()  # as if it was spoken: the same corrections as in main.py
                own, heard = after_name(fix_own_name(text, people, False))
                heard = own + brain.notes.fix(fix_levels(brain.heard_names.fix(heard), people))
                jmain.respond(brain, speaker, heard, misheard=text if heard != text else None, overheard=who == "maybe")
        except Exception as e:
            log.append({"error": repr(e)})
        took = time.time() - started
        done = [c for list_, n in zip(calls, before) for c in list_[n:]]
        entry = log[-1] if log else {}
        said = " ".join(speaker.said)
        turn = Turn(said, done, entry, hands.awaiting())
        try:
            fine = want is None or want(turn)
        except Exception as e:
            fine = False
            entry["error"] = f"check: {e!r}"
        why = [fine] if isinstance(fine, str) and fine else [] if fine or fine == "" else ["not what was asked for"]
        why += [f"{entry['error']}"] if entry.get("error") else []
        why += ["bad wording"] if BAD.search(said) else []
        why += [f"control phrase: {command}"] if command and text != "cancel" else []
        turns.append({"talk": name, "said": text, "ok": not why, "why": "; ".join(why), "answer": said, "route": str(entry.get("route")), "model": str(entry.get("model")),
                      "seconds": round(took, 1), "first": entry.get("first_sentence_s") or round(took, 1), "did": [str(c)[:300] for c in done]})
        if wanted_model:  # there was none, so nothing can be said of this one, nor of what follows from it
            turns[-1]["ok"] = None
            out.append(f"-- {text}\n  needs a model")
            break
        via = f"{entry['handed_over']} -> " if "handed_over" in entry else ""
        ahead = " planned ahead" if entry.get("planned_ahead") else ""
        out.append(f"{'XX' if why else '>'} {text}\n  [{via}{entry.get('route')} {entry.get('model')}{ahead}, {took:.1f}s, "
                   f"first words {entry.get('first_sentence_s') or round(took, 1)}s, {len(said.split())} words] {said}")
        out += [f"     did: {str(c)[:600]}" for c in done]
        out += [f"     WRONG: {w}" for w in why]
    out += [f"  learned: {p.name} {'(instant)' if p.instant else ''} {p.triggers} {p.told + p.preferences}"
            for p in brain.pipelines.items]
    brain.services.close()
    return "\n".join(out), turns


def compare(before: list[dict], after: list[dict]) -> str:
    """What came right and what went wrong since. Each thing said counts by how often it went right."""
    def rates(turns):
        out = {}
        for t in turns:
            out.setdefault((t["talk"], t["said"]), []).append(bool(t["ok"]))
        return {k: sum(v) / len(v) for k, v in out.items()}

    was, now = rates(before), rates(after)
    both = [k for k in now if k in was]
    lines = [f"Of the {len(both)} asked both times: {100 * sum(was[k] for k in both) / max(1, len(both)):.0f}% right before, {100 * sum(now[k] for k in both) / max(1, len(both)):.0f}% now."]
    lines += [f"  better: {k[0]}: {k[1]}" for k in both if now[k] > was[k]] + [f"  WORSE: {k[0]}: {k[1]}" for k in both if now[k] < was[k]]
    return "\n".join(lines)


def main(args):
    flag = lambda name: next((a.split("=", 1)[1] for a in args if a.startswith(f"--{name}=")), "")
    only = next((a[2:] for a in args if a in ("--claude", "--chatgpt")), "none" if "--no-model" in args else "")
    names = [n for a in args if not a.startswith("--") for n in ([k for k in TALKS if k.startswith(a + "_")] if a in GROUPS else [a])] or list(TALKS)
    names *= int(flag("times") or 1)  # the same talks again and again, as once proves little
    turns = []
    with ProcessPoolExecutor(int(flag("at-once") or 4)) as pool:  # not threads: Jarvis answers one request at a time
        for told, some in pool.map(talk, names, [only] * len(names)):
            print(told, flush=True)
            turns += some
    if flag("save"):
        Path(flag("save")).write_text(json.dumps(turns, indent=1, ensure_ascii=False), encoding="utf-8")
    sure = [t for t in turns if t["ok"] is not None]
    wrong = [t for t in sure if not t["ok"]]
    if len(sure) < len(turns):
        print(f"\n{len(turns) - len(sure)} talks stopped where a model was needed.")
    print(f"\n{len(sure) - len(wrong)} of {len(sure)} turns went as they should.")
    print("\n".join(f"{t['talk']}: {t['said']!r}: {t['why']}" for t in wrong))
    if flag("against"):
        print("\n" + compare(json.loads(Path(flag("against")).read_text(encoding="utf-8")), turns))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1:])
