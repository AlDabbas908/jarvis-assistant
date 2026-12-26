"""Sharing the screen (screen_share.py): what goes away, what is said aloud, and that what he can't hide is owned up to. Made-up windows only."""
import ctypes
import json
import subprocess
import threading
import types
import urllib.error
import urllib.request

import pytest

from jarvis import main, quiet_hours
from jarvis.actions.windows import Page, Window
from jarvis.brain import Brain, Reply
from jarvis.config import load_config
from jarvis.hud import Hud, HudSpeaker
from jarvis.quiet_hours import ALARMS, OFF, PRIORITY, QuietHours
from jarvis.router import Decision
from jarvis.screen_share import CURTAIN, KEPT_BACK, ScreenShare, private_app, private_page, understand
from test_show import Voice, no

CFG = load_config()
SECRET = "Secret-Papaya"


class Desk:
    """The user's windows, front first."""

    def __init__(self, *windows, pages=(), private=()):
        self.all, self.pages, self.hidden, self.stuck, self.back = list(windows), dict(pages), set(private), set(), []

    def windows(self, own=False):
        return [Window(**vars(w)) for w in self.all]

    def page(self, w):
        return Page(self.pages[w.id], w.title) if w.id in self.pages and w.id not in self.hidden else None

    def is_private(self, w):
        return w.id in self.hidden

    def minimise(self, window):
        if window in self.stuck:
            raise RuntimeError("runs as administrator")
        next(w for w in self.all if w.id == window).minimised = True

    def snapshot(self, own=False):
        return [(w.id, (0, 1, (0, 0), (0, 0), w.rect), w.rect) for w in self.all]

    def put_back(self, before):
        for window, *_ in before:
            next(w for w in self.all if w.id == window).minimised = False
            self.back.append(window)
        return len(before)


def spoke(room):
    """What he said by himself, once he has."""
    for thread in threading.enumerate():
        if thread.name == "screen share says":
            thread.join(5)
    return room.voice.lines


class Hush:
    def __init__(self, was=OFF, takes=(OFF, PRIORITY, ALARMS)):
        self.on, self.takes, self.asked = was, takes, []

    def now(self):
        return self.on

    def set(self, profile):
        self.asked.append(profile)
        if profile in self.takes:
            self.on = profile
        return self.on


def window(n, exe, title="", **more):
    return Window(n, title or exe, exe, rect=(0, 0, 800, 600), **more)


def desk():
    return Desk(window(1, "winword.exe", "Essay - Word"), window(2, "whatsapp.exe", "WhatsApp"), window(3, "chrome.exe", "Inbox - Google Chrome"), window(4, "chrome.exe", "Moles - Google Chrome"),
                window(5, "chrome.exe", "New Tab - Google Chrome"), window(6, "ms-teams.exe", "Class | Microsoft Teams"),
                pages={3: "mail.google.com/mail/u/0", 4: "en.wikipedia.org/wiki/Mole", 5: "example.com"}, private={5})


@pytest.fixture
def room(tmp_path):
    hud, voice = Hud(CFG, port=0), Voice()
    brain = hud.brain = Brain(CFG, ask=no, actions=None)
    brain.show_on(hud.stage)
    clock = types.SimpleNamespace(t=1_000_000.0)
    share = brain.screen_share = ScreenShare(brain, desk(), Hush(), file=tmp_path / "share.json", mac=False, clock=lambda: clock.t, boot=lambda: 5.0)
    share.names, share._watch = lambda: ["Omar Haddad", "Sara"], lambda: None  # no thread: the tests look
    speaker = HudSpeaker(voice, hud.bus)
    share.say = lambda text: main.announcer(brain, speaker, hud.bus)(text, why="sharing the screen", here=True, sound=False)
    yield types.SimpleNamespace(brain=brain, hud=hud, voice=voice, speaker=speaker, share=share, desk=share.desktop, clock=clock)
    share.close()


def answer(room, asked, text, source="voice", **details):
    entry = {"source": source, "text": asked}
    room.voice.lines.clear()
    main._deliver(Reply(text, text, Decision("chat", ""), "sol", details), "chat", 0, room.speaker, room.hud.bus, entry, lambda: 0, room.hud.stage)
    return " ".join(room.voice.lines), entry


# ---------- what is said to him ----------
@pytest.mark.parametrize("text,what", [
    ("I'm sharing my screen", "start"), ("Hey Jarvis, I'm about to share my screen with my class", "start"), ("I’m going to share my screen on Zoom", "start"), ("screen share mode", "start"), ("turn on screen sharing mode", "start"),
    ("I'm screen sharing", "start"), ("they can see my screen", "start"), ("I'm sharing", "start"), ("I'm sharing my window", "start"), ("I'm sharing my screen again", "start"), ("I'm sharing my second monitor", "start"), ("I'm done sharing", "stop"), ("I'm done sharing my screen", "stop"), ("I've stopped sharing my screen", "stop"), ("I'm not sharing my screen any more", "stop"),
    ("screen share mode off", "stop"), ("they can't see my screen any more", "stop"), ("am I sharing my screen?", "status"), ("what can they see?", "see"), ("what can't you hide?", "see"),
    ("I'm sharing my notes with Omar", ""), ("share my screen recording with Omar", ""), ("I'm presenting tomorrow", ""), ("stop sharing", ""), ("I'm done", ""), ("share your memory with my other computer", ""), ("how do I share my screen", ""),
    ("message Omar I'm sharing my screen", ""), ("remind me I'm sharing my screen at 8", "")])
def test_what_he_takes_for_it(text, what):
    assert understand(text) == what


@pytest.mark.parametrize("text,what", [("stop sharing", "stop"), ("the call is over", "stop"), ("I'm done", ""), ("stop sharing my screen", "stop"), ("done sharing", "stop"), ("they can't hear you", "ears"), ("I'm on headphones", "ears"), ("they can hear you", "no ears"), ("what's the time", "")])
def test_shorter_words_while_it_is_on(text, what):
    assert understand(text, on=True) == what


def test_asked_while_nothing_is_hidden(room):
    assert "hiding nothing" in room.brain.instant("what can they see?").text and "Not as far as I know" in room.brain.instant("am I sharing my screen?").text
    assert room.brain.instant("I'm done sharing").text == "I wasn't hiding anything." and not room.share.on


# ---------- windows ----------
@pytest.mark.parametrize("exe,title,private", [
    ("whatsapp.exe", "WhatsApp", True), ("Discord.exe", "Friends - Discord", True), ("outlook.exe", "Inbox", True), ("olk.exe", "Mail", True), ("bitwarden.exe", "Bitwarden", True), ("applicationframehost.exe", "Calendar", True),
    ("applicationframehost.exe", "Phone Link", True), ("applicationframehost.exe", "Calculator", False), ("winword.exe", "Mail merge - Word", False), ("powerpnt.exe", "Moles", False), ("ms-teams.exe", "Class", False), ("zoom.exe", "Zoom", False),
    ("windowsterminal.exe", "PowerShell", False)])
def test_which_programs_are_private(exe, title, private):
    assert private_app(window(1, exe.lower(), title)) is private


@pytest.mark.parametrize("address,private", [
    ("mail.google.com/mail/u/0", True), ("outlook.office.com/mail", True), ("web.whatsapp.com", True), ("discord.com/channels/1", True), ("instagram.com/direct/inbox", True), ("instagram.com/example", False), ("calendar.google.com", True),
    ("www.examplebank.com", True), ("paypal.com", True), ("accounts.google.com/signin", True), ("docs.google.com/presentation/d/1", False), ("meet.google.com/abc", False), ("en.wikipedia.org/wiki/Mole", False),
    ("localhost:3000/login", False), ("youtube.com/watch?v=1", False), ("teams.microsoft.com", False)])
def test_which_pages_are_private(address, private):
    assert private_page(address) is private


def small(room):
    return {w.id for w in room.desk.all if w.minimised}


def test_start_and_end(room):
    said = room.brain.instant("I'm sharing my screen").text
    assert small(room) == {2, 3, 5} and room.share.quiet.on == ALARMS
    assert "3 windows" in said and "otifications are off" in said and "I can't hide the names on your tabs" in said
    said = room.brain.instant("I'm done sharing").text
    assert small(room) == set() and room.share.quiet.on == OFF and "3 windows are back" in said
    assert room.hud.bus.showcase is None and room.hud.bus.share is None and not room.share.file.exists()


def test_one_they_minimised_or_closed_is_left_alone(room):
    room.desk.all[1].minimised = True  # WhatsApp was down already
    room.share.start()
    room.desk.all = [w for w in room.desk.all if w.id != 3]
    room.share.stop()
    assert small(room) == {2} and room.desk.back == [5]


def test_what_opens_later_goes_too_and_what_they_bring_back_stays(room):
    room.share.start()
    room.voice.lines.clear()
    room.desk.all.append(window(9, "telegram.exe", "Telegram"))
    room.share.look()
    assert 9 in small(room) and spoke(room) == ["I've put a window away. Open it again if you want it up, and I'll leave it."]
    room.desk.all[1].minimised = False
    room.share.look(), room.share.look()
    assert 2 not in small(room) and len(spoke(room)) == 2 and "WhatsApp" not in room.voice.lines[1]
    assert any("brought back" in s for s in room.hud.bus.showcase["show"]["still"])
    room.share.stop()
    assert 2 not in room.desk.back  # it is up as they left it


def test_a_page_that_turns_private_goes(room):
    room.share.start()
    room.desk.pages[4] = "mail.google.com/mail"
    room.clock.t += 6
    room.share.look()
    assert 4 in small(room)


def test_what_he_could_not_see_or_move_he_says(room):
    room.desk.all.append(window(7, "firefox.exe", "Mozilla Firefox"))
    room.desk.stuck.add(2)
    said = room.share.start()
    still = " ".join(room.share.still())
    assert 7 not in small(room) and "can't see into" in said and "can't see into" in still and "wasn't allowed" in still and "meeting app" in still


def test_words_of_their_own(room):
    room.share.leave, room.share.hide = ["whatsapp"], ["essay"]
    room.share.start()
    assert small(room) == {1, 3, 5}


# ---------- notifications ----------
def test_priority_only_is_said(room):
    room.share.quiet = Hush(takes=(OFF, PRIORITY))
    assert "gave priority can still" in room.share.start() and room.share.silenced == "priority"
    room.share.stop()
    assert room.share.quiet.on == OFF


@pytest.mark.parametrize("quiet", [None, Hush(was=""), Hush(takes=())])
def test_it_never_says_they_are_off_when_they_are_not(room, quiet):
    room.share.quiet = quiet
    said = room.share.start()
    assert "otifications are off" not in said and "turn on Do Not Disturb yourself" in said and "Do Not Disturb yourself" in room.share.still()[0]


def test_what_was_on_already_stays_on(room):
    room.share.quiet = Hush(was=ALARMS)
    assert "otifications are off" in room.share.start()
    room.share.stop()
    assert room.share.quiet.asked == [] and room.share.quiet.on == ALARMS


def test_on_a_mac_he_says_how(room):
    room.share.mac, room.share.quiet = True, None
    assert "under Focus, as macOS won't let me" in room.share.start()


def test_windows_own_switch():
    """The table of functions as Windows has it, with one of our own behind it."""
    call, chosen, freed, kept = quiet_hours._CALL, [OFF], [], []

    @call(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    def get(me, out):
        kept.append(ctypes.create_unicode_buffer(chosen[-1]))
        out[0] = ctypes.addressof(kept[-1])
        return 0

    @call(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p)
    def put(me, profile):
        chosen.append(profile)
        return 0
    table = (ctypes.c_void_p * 5)(None, None, None, ctypes.cast(get, ctypes.c_void_p), ctypes.cast(put, ctypes.c_void_p))
    thing = ctypes.pointer(ctypes.cast(table, ctypes.c_void_p))
    it = ctypes.cast(thing, ctypes.c_void_p)
    assert quiet_hours.read(it, freed.append) == OFF and quiet_hours.choose(it, ALARMS) and quiet_hours.read(it, freed.append) == ALARMS and len(freed) == 2


def test_a_windows_that_has_it_differently():
    done = lambda code, out: lambda *a, **k: types.SimpleNamespace(returncode=code, stdout=out)

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("x", 8)
    assert [QuietHours(run).set(ALARMS) for run in (done(3221225477, ""), done(0, "something"), slow, done(0, ALARMS + "\n"))] == ["", "", "", ALARMS]
    assert QuietHours(no).set("anything else") == ""


# ---------- his own screen ----------
def get(hud, path):
    try:
        with urllib.request.urlopen(hud.url + path, timeout=5) as r:
            return r.read().decode()
    except urllib.error.HTTPError as e:
        return str(e.code)


def test_nothing_of_theirs_leaves_the_server(room):
    hud, share = room.hud, room.share
    hud.start(open_window=False)
    hud.bus.publish("reply", text=SECRET, model="x", route="chat", seconds=1)
    hud.stage.put_up(SECRET, SECRET)
    assert SECRET in get(hud, "api/info")
    q = hud.bus.subscribe()
    hud.bus.publish("partial", text=SECRET)  # waiting for a page that is slow
    share.start()
    for event in ("heard", "partial", "reply", "alert", "song", "leaving", "state", "voice"):
        hud.bus.publish(event, text=SECRET, who=SECRET, state="idle", on=True)
    hud.stage.put_up("Another", SECRET)
    hud.stage.show("card")
    pages = ["api/info", "api/lists", "api/weather", "api/lock?vaults=x", "api/settings", "api/known", "api/stars", "api/guide", "paper", "api/picture?key=1&n=1"]
    assert not any(SECRET in get(hud, p) for p in pages if "lock" not in p) and get(hud, "api/known") == "404" and SECRET not in json.dumps(hud.lock.scene())
    seen = []
    while not q.empty():
        seen.append(q.get_nowait())
    assert SECRET not in json.dumps(seen) and [e["show"]["line"] for e in seen if e["event"] == "stage"][0] == CURTAIN
    share.stop()
    assert "Another" in get(hud, "api/info")  # it is all there again, with what came meanwhile
    hud.server.shutdown()


def test_a_visitors_show_does_not_lift_it(room):
    room.share.start()
    room.hud.stage.present(None), room.hud.stage.present("ready")
    assert room.hud.bus.showcase["show"]["cue"] == "sharing"
    assert "sharing your screen" in room.brain.instant("show Omar what you can do").text


# ---------- what he says ----------
def test_an_answer_of_theirs_waits_for_tell_me_anyway(room):
    room.share.start()
    said, entry = answer(room, "what did Omar write?", f"Omar wrote that the {SECRET} is ripe.", local="messages")
    assert said == KEPT_BACK and SECRET in entry["reply"] and room.hud.bus.showcase["show"]["line"] == KEPT_BACK
    reply = room.brain.instant("tell me anyway")
    main._deliver(reply, "instant", 0, room.speaker, room.hud.bus, {"source": "voice", "text": "tell me anyway"}, lambda: 0, room.hud.stage)
    assert SECRET in room.voice.lines[-1] and SECRET not in json.dumps(room.hud.bus.showcase)
    assert room.brain.instant("tell me anyway") is None  # once


@pytest.mark.parametrize("asked,text,details,heard", [
    ("what's the capital of France?", "Paris is the capital of France.", {}, True), ("how does osmosis work?", "Water moves through a membrane towards the saltier side.", {}, True),
    ("open Spotify", "Opening Spotify.", {"local": "quick_command", "steps": [{"tool": "open"}]}, True), ("what time is it?", "It's 4:20 PM, sir.", {"local": "instant_answer"}, True),
    ("what's on today?", "You have the dentist at four.", {"local": "quick_command", "steps": [{"tool": "calendar"}]}, False), ("what's the capital of France?", "Paris, as Sara told you.", {}, False), ("what is DNA?", "It holds the instructions in every cell. It's in your blood too.", {}, False), ("what is DNA?", "The molecule DNA holds the instructions in every cell.", {}, True),
    ("who's coming?", "Tariq and Lina are coming at six.", {}, False), ("how was it?", "The interview at Zain went badly.", {}, False), ("set a timer for five minutes", "Timer set for five minutes.", {"local": "reminder"}, True),
    ("remind me to call the clinic at five", "I'll remind you to call the clinic at five.", {"local": "reminder"}, True), ("remind me at five", "I'll remind you at five to see the dentist.", {"local": "reminder"}, False),
    ("what should I revise?", "Start with moles.", {}, False), ("what did I just say?", "Moles.", {"local": "repeat"}, False), ("any news?", "Nothing.", {"local": "email"}, False),
    ("who wrote?", "Write to omar@example.com", {}, False), ("why is the sky blue?", "Light scatters. By the way, your appointment is at four.", {}, False)])
def test_which_answers_are_heard(room, asked, text, details, heard):
    room.share.start()
    said, _ = answer(room, asked, text, **details)
    assert said == (text if heard else KEPT_BACK)
    assert (room.hud.bus.showcase["show"]["line"] == text) is heard


def test_a_yes_is_to_hearing_it_never_to_a_question_nobody_heard(room):
    room.share.start()
    answer(room, "write to Omar", "Shall I send it to Omar?", local="quick_command")
    reply = room.brain.instant("yes")
    assert reply.text.strip("\ue000\ue001") == "Shall I send it to Omar?" and reply.details["local"] == "screen_share"
    assert room.brain._about_screen_share("yes") is None  # and the next one is the answer to it


def test_the_rest_of_what_is_said_goes_by_the_same_gate(room):
    room.share.start()
    room.voice.lines.clear()
    for line in ("One moment, sir.", f"You have a message from Sara about the {SECRET}.", iter(["read", "aloud"])):
        room.speaker.say(line)
    assert room.voice.lines == ["One moment, sir."]
    said, _ = answer(room, "how is my day?", "That's all.", local="briefing")  # and what was left out is part of the answer
    assert said == KEPT_BACK and SECRET in room.share.withheld


def test_headphones(room):
    room.share.start()
    room.brain.instant("they can't hear you")
    said, _ = answer(room, "what did Omar write?", f"Omar wrote {SECRET}.", local="messages")
    assert SECRET in said and SECRET not in json.dumps(room.hud.bus.showcase)


def test_his_own_news_waits(room):
    announce = main.announcer(room.brain, room.speaker, room.hud.bus)
    room.share.start()
    room.voice.lines.clear()
    announce(f"Sara wrote about the {SECRET}."), announce(f"Time's up for {SECRET}.", timer=True), announce(f"Remember the {SECRET}.", reminder=True)
    assert announce("Private", check=lambda: True) is False
    assert room.voice.lines == ["Time's up.", "You have a reminder."]
    assert "2 things came up" in room.brain.instant("I'm done sharing").text
    news = room.brain.instant("what did I miss?").text
    assert "Sara wrote" in news and "Remember the" in news and room.share.on is False


def test_a_job_nobody_waits_for_is_told_afterwards(room):
    room.share.start()
    said, _ = answer(room, "what's in my inbox", f"Two about the {SECRET}.", source="schedule", local="email")
    assert said == "" and room.share._news and not room.share.withheld


def test_who_it_goes_to_is_not_said(room):
    room.brain.actions = types.SimpleNamespace(last_moment=types.SimpleNamespace(source="", say=None))
    room.share.start()
    main._can_be_stopped(room.brain, "voice", room.speaker)
    room.voice.lines.clear()
    room.brain.actions.last_moment.say("Sending that to Omar.")
    assert room.voice.lines == ["That's about to go. Say undo to stop it."]
    room.brain.actions = None


def test_nothing_is_said_before_it_was_looked_at(room, monkeypatch):
    monkeypatch.setattr(room.brain.services, "can_stream", lambda route: True)
    assert room.brain.can_stream(Decision("chat", ""))
    room.share.start()
    assert not room.brain.can_stream(Decision("chat", ""))


def test_someone_on_the_call_cannot_lift_it(room):
    room.share.start()
    answer(room, "what did Omar write?", f"Omar wrote {SECRET}.", local="messages")
    room.brain.perhaps_not_me = True
    assert all(SECRET not in room.brain.instant(said).text for said in ("tell me anyway", "yes")) and room.share.withheld
    room.brain.perhaps_not_me = True
    assert room.brain.instant("I'm done sharing").text.startswith("Say") and room.share.on


# ---------- a restart ----------
def again(room, boot=5.0):
    it = ScreenShare(room.brain, room.desk, room.share.quiet, file=room.share.file, mac=False, clock=lambda: room.clock.t, boot=lambda: boot)
    it._watch = lambda: None
    return it


def test_it_lasts_over_a_restart_of_his(room):
    room.share.start()
    room.share.close()
    room.hud.bus.showcase = room.hud.bus.share = None
    new = again(room)
    new.begin()
    assert new.on and room.hud.bus.showcase["show"]["line"] == CURTAIN
    new.stop()
    assert small(room) == set() and room.share.quiet.on == OFF


def test_after_the_computer_restarted_only_notifications_come_back(room):
    room.share.start()
    room.share.close()
    room.hud.bus.showcase = room.hud.bus.share = None
    new = again(room, boot=9000.0)
    new.begin()
    assert not new.on and room.hud.bus.showcase is None and room.share.quiet.on == OFF and not room.share.file.exists()


def test_it_says_when_it_has_been_long_and_never_ends_by_itself(room):
    room.share.start()
    room.voice.lines.clear()
    room.clock.t += 3 * 3600
    room.share.look(), room.share.look()
    assert spoke(room) == ["I'm still keeping things private. Say I'm done sharing when you've stopped."] and room.share.on


def test_with_no_display_he_does_not_pretend(room):
    room.brain.stage.bus = main.NullBus()  # as it is with `hud: enabled: false`
    assert "Nothing is hidden" in room.share.start() and not room.share.on


# ---------- what goes wrong ----------
def test_a_question_nobody_heard_keeps_its_yes(room):
    room.share.start()
    answer(room, "write to Omar", "Shall I send it to Omar?", local="quick_command")
    room.brain.actions, asked = types.SimpleNamespace(awaiting=lambda: True), room.share.withheld
    room.share.handle("something else entirely")
    assert room.share.withheld == asked
    room.brain.actions = None  # it has lapsed
    room.share.handle("something else entirely")
    assert not room.share.withheld and room.share.news


def test_what_waits_is_not_lost(room):
    room.share.start()
    room.share.hold(f"Sara wrote about the {SECRET}.", "")
    room.share.stop(), room.share.start(), room.share.close()
    new = again(room)
    new.begin()
    new.stop()
    assert SECRET in new.handle("what did I miss?")[0] and not new.news_file.exists() and new.handle("what did I miss?") is None


def test_what_he_says_by_himself_is_kept_too(room):
    room.share.start()
    room.share.busy = lambda: False
    room.voice.lines.clear()
    room.speaker.say(f"Your research on the {SECRET} is done.")
    assert not room.voice.lines and SECRET in room.share.news[0]


def test_the_watcher_goes_on_after_an_error_and_says_when_it_cannot(room, monkeypatch):
    del room.share._watch
    monkeypatch.setattr("jarvis.screen_share.EVERY", 0.01)
    look, fails = room.share.look, [True]

    def shaky():
        if fails[0]:
            raise RuntimeError("no")
        look()
    room.share.look = shaky

    def until(true):
        for _ in range(500):
            if true():
                return True
            threading.Event().wait(0.01)
    room.share.start()
    blind = lambda: any("can't watch" in s for s in room.hud.bus.showcase["show"]["still"])
    assert until(blind) and "can't watch" in room.brain.instant("what can they see?").text
    fails[0] = False
    room.desk.all.append(window(9, "telegram.exe", "Telegram"))
    assert until(lambda: 9 in small(room) and not blind())


def test_a_line_of_his_does_not_hold_the_windows_up(room):
    room.share.start()
    go = threading.Event()
    room.share.say = lambda text: go.wait(5)  # he is in the middle of an answer
    for n, exe in ((8, "slack.exe"), (9, "telegram.exe")):
        room.desk.all.append(window(n, exe))
        room.share.look()
    assert {8, 9} <= small(room)
    go.set()


def test_a_meeting_joined_later_is_on_the_list(room):
    room.desk.all.pop()
    room.share.start()
    chats = lambda: "Chats inside your meeting app" in room.hud.bus.showcase["show"]["still"]
    assert not chats()
    room.desk.all.append(window(6, "ms-teams.exe", "Class | Microsoft Teams"))
    room.share.look()
    assert chats()


def test_windows_that_cannot_come_back_are_counted(room):
    room.desk.snapshot = lambda own=False: []
    room.share.start()
    assert "3 windows I put away are still on your taskbar" in room.share.stop()


def test_the_watcher_ends(room):
    del room.share._watch
    room.share.start()
    thread = room.share._thread
    room.share.stop()
    thread.join(3)
    assert not thread.is_alive() and threading.current_thread().is_alive()
