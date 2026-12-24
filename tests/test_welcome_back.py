"""Returns, with no sleeps, microphone, desktop or account. The real watchers see only made-up news."""
import itertools
import json
import threading
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from jarvis import headsup, main, presence, welcome_back
from jarvis.alerts import Alerts
from jarvis.away_news import News, choose, coming, words
from jarvis.background import Background
from jarvis.brain import Brain
from jarvis.config import Config, load_config
from jarvis.conversation import Conversation, hidden, shown
from jarvis.gaming import GameMode
from jarvis.headsup import HeadsUp
from jarvis.later import Item, Later
from jarvis.mail_alerts import MailAlerts
from jarvis.mac import native, sound
from jarvis.mac.native import session_state as mac_session
from jarvis.mac.sound import on_a_call as mac_call
from jarvis.presence import session as local_session
from jarvis.welcome_back import WelcomeBack, decide, make_welcome_back

NOW = datetime(2026, 12, 23, 16)
SECRET = "do not say these words"


def sample(previous, at, idle, **kw):
    return presence.observe(previous, 10000 + at, idle, after=1200, **kw)


def test_only_real_input_after_the_threshold():
    none = sample(None, 0, 1200)
    assert none.back is None
    assert sample(none, 1, 1201).back is None
    assert sample(none, 1, None).back is None
    short = sample(None, 0, 1198)
    assert sample(short, 1, 0).back is None
    back = sample(short, 2, 0)
    assert back.back == 10002 and back.used == short.used
    assert sample(back, 4, 0).back == back.back
    assert sample(back, 5, 0, locked=True).back is None


def test_pin_input_does_not_end_a_lock_and_a_dropped_line_can_recover():
    locked = sample(None, 0, 1199, locked=True)
    locked = sample(locked, 4, 0, locked=True, asked=10004)
    assert locked.back is None
    dropped = sample(locked, 5, 1)
    assert dropped.back == 10005
    locked = sample(dropped, 8, 1, locked=True)
    assert locked.back is None and sample(locked, 9, 2).back == 10009


def test_sleep_disconnect_and_a_remote_request_are_not_local_input():
    active = sample(None, 0, 0)
    wake = sample(active, 1800, 0)
    assert wake.back is None and sample(wake, 1801, 1).back is None
    assert sample(wake, 1801, 0).back == 11801
    remote = sample(wake, 1802, 0, remote=True)
    disconnect = sample(remote, 1803, 0)
    assert remote.back is disconnect.back is None
    moved = sample(disconnect, 1804, 0, elsewhere=11803)
    assert moved.back is None and sample(moved, 1810, 0, elsewhere=11803).back == 11810
    assert sample(active, -1, 0).back is None
    locked = sample(active, 2, 0, locked=True)
    assert sample(locked, 1800, 0).back == 11800  # an observed local unlock also counts after sleep


def test_one_line_or_silence_and_an_exact_remainder():
    assert words([], NOW, welcome="sir") == ""
    items = [News("done", "research"), News("whatsapp", "Omar"), News("email", "Sara"), News("email", "omar"),
             News("event", "physics", NOW + timedelta(minutes=20))]
    top, more = choose(items, NOW)
    assert not more
    assert words(top, NOW, welcome="sir") == "Welcome back, sir — Omar and Sara wrote, your research is done, and physics starts in 20 minutes."
    top, more = choose(items + [News("asking", "writing skill"), News("unsent", "Hana")], NOW)
    assert [i.name for i in more] == ["research", "physics"]
    line = words(top, NOW, welcome="sir", more=len(more))
    assert line.index("Hana") < line.index("writing skill") < line.index("Omar")
    assert "two more things" in line and "ask me what you missed" in line and line.count(".") == 1
    assert "19 minutes" in words(more, NOW + timedelta(minutes=1))


def test_only_urgent_items_break_quiet_hours_and_nothing_breaks_a_game_or_cooldown():
    ordinary, urgent = News("email", "Ahmad"), News("event", "chemistry", NOW + timedelta(minutes=9))
    news = [ordinary, urgent]
    assert decide(news, NOW, quiet=True) == ([urgent], [ordinary], [])
    assert decide(news, NOW, playing=True) == ([], [], [urgent, ordinary])
    assert not decide(news, NOW, busy=True)[0]
    assert not decide(news, NOW, last=NOW.timestamp() - 1199)[0]
    assert decide(news, NOW, last=NOW.timestamp() - 1200)[0]
    assert not choose([urgent], NOW + timedelta(minutes=10))[0]


class Jobs(Background):
    def _tell(self, job):
        job["told"] = True
        return "Your research is ready."


class Desk:
    def __init__(self, folder, monkeypatch):
        self.t, self.idle, self.locked, self.remote = NOW, 0, False, False
        self.call = self.quiz = self.out = self.sent = False
        self.voice, self.log, self.pushes = [], [], []
        self.bus = NS(state="idle", muted={"voice": False}, publish=lambda *a, **k: None)
        self.lock = NS(up=False)
        self.h = HeadsUp(now=self.now)
        self.chat = Alerts(NS(_on=lambda *a: pytest.fail("no reply armed")), folder / "wa.json", clock=self.clock)
        self.chat.anyone = True
        self.chat.look([])
        self.mail = MailAlerts(NS(unread_since=self.unread), folder / "mail.json", clock=self.clock, now=self.now)
        self.inbox = []
        self.mail.people = [{"name": "Sara", "since": NOW}]
        self.jobs = Jobs(path=folder / "jobs.json", user="sir", now=self.now, quiet_from="23:00", quiet_until="07:00")
        self.game = GameMode()
        self.w = WelcomeBack(now=self.now, path=folder / "welcome.json")
        hands = NS(mail_alerts=self.mail, messages=NS(chats=NS(alerts=self.chat)), awaiting=lambda: False, deeds=NS(did=lambda *a, **k: None))
        self.later = Later(hands, now=self.now)
        self.b = NS(stage=NS(lock=self.lock), gaming=self.game, history=Conversation(10), actions=hands, research=self.jobs, focus=None, lessons=None,
                    quiz=None, quizzing=lambda: self.quiz, dictation=None, cfg=NS(raw={}), aloud=None, headsup=self.h, later=self.later, welcome_back=self.w,
                    log=NS(write=lambda what, **kw: self.log.append((what, kw))),
                    phone=NS(alerts=NS(takes=lambda: self.out, left=lambda: self.out, send=self.send)))
        self.speaker = NS(say=self.voice.append, last_interrupted=False)
        self.announce = main.announcer(self.b, self.speaker, self.bus)
        self.game.say = lambda text: self.announce(text, why="game")
        monkeypatch.setattr(headsup, "idle_seconds", lambda unknown=0: self.idle)
        monkeypatch.setattr(presence, "session", lambda: (self.locked, self.remote))
        monkeypatch.setattr(welcome_back, "on_call", lambda: self.call)
        monkeypatch.setattr(main, "_last_request", [0.0])
        monkeypatch.setattr(main, "_last_phone", [0.0])
        monkeypatch.setattr(main, "_shutdown", threading.Event())
        monkeypatch.setattr(main, "_offered", threading.Event())
        with monkeypatch.context() as patch:
            patch.setattr(threading.Thread, "start", lambda t: None)  # step each watcher by hand
            self.w.run(self.b, self.bus, self.announce, requests=lambda: (0, 0), free=lambda: main._free(self.b, self.bus, returning=True),
                       phone=lambda: self.out, shutdown=main._shutdown)
            main._watch_messages(self.b, self.speaker, self.bus, self.announce)
            main._tell_jobs(self.b, self.bus, self.announce)
            main._send_later(self.b, self.speaker, self.bus, self.announce)
        self.w.check()

    def now(self):
        return self.t

    def clock(self):
        return self.t.timestamp()

    def step(self, seconds, idle=None):
        self.t += timedelta(seconds=seconds)
        self.idle = self.idle + seconds if idle is None else idle
        self.w.check()

    def away(self, seconds=1200):
        self.step(seconds)
        assert not self.voice

    def back(self):
        self.idle, self.locked, self.lock.up = 0, False, False
        self.w.check()
        self.step(5)
        assert not self.voice
        self.step(1)

    def chat_from(self, name="Omar", unread=1):
        self.chat.look([dict(name=name, id=name, unread=unread, mine=False, at="16:10", last=SECRET, who="", group=False, muted=False)])

    def unread(self, since, **kwargs):
        return self.inbox

    def email(self, read=False):
        self.inbox = [] if read else [dict(id="a", sender="Sara", at=self.t, subject=SECRET, address="", important=False)]
        assert self.mail.look()

    def job(self, state="done", **kw):
        at = self.t.isoformat()
        self.jobs.jobs.append(dict(state=state, asked=at, ended=at, told=False, **kw))

    def event(self, mins=20):
        self.h.events_at = self.t
        self.h.events = [{"start": self.t + timedelta(minutes=mins), "subject": "Physics", "location": SECRET}]

    def send(self, text, short="", *args):
        self.pushes.append(short or text)
        if not self.sent:
            self.out = False
        return self.sent


@pytest.fixture
def desk(tmp_path, monkeypatch):
    return Desk(tmp_path, monkeypatch)


def test_the_first_thread_to_wake_does_not_steal_news(desk, tmp_path):
    d = desk
    d.away()
    d.chat.people = [dict(name="Omar", id="Omar", once=True)]
    d.chat_from()
    d.email()
    d.job(report=SECRET)
    d.event()
    d.step(5)
    d.idle = 0  # the input has returned before the return watcher runs
    assert not d.chat.due() and not d.mail.due()
    d.jobs.tell()
    d.w.check()
    d.step(5)
    d.jobs.tell()
    assert not d.voice and not d.mail.due() and not d.chat.due()
    d.step(1)
    assert len(d.voice) == 1 and "Omar and Sara wrote, your research is done, and Physics starts in 20 minutes" in d.voice[0]
    assert not d.chat.people and not d.pushes and not main._offered.is_set()
    assert SECRET not in str(d.voice) + str(d.log) + str(d.b.history) and "Omar" not in str(d.log) + str(d.b.history)
    assert d.jobs.jobs[0]["told"] and json.loads((tmp_path / "jobs.json").read_text())[0]["told"]
    assert "a" in MailAlerts(None, tmp_path / "mail.json").told
    d.step(601)
    d.step(1, 0)
    d.jobs.tell()
    d.email()
    assert not d.chat.due() and not d.mail.due() and not d.h.event_line() and len(d.voice) == 1
    assert not d.game.news() and d.w.handle("what did I miss?", d.game) is None


def test_read_on_the_phone_already_told_or_nothing_at_all(desk):
    d = desk
    d.job()
    d.jobs.jobs[0]["told"] = True
    d.away()
    d.chat_from()
    d.chat_from(unread=0)
    d.email()
    d.email(read=True)
    d.event(4)
    d.h.said[headsup._event_key(d.h.events[0])] = d.t.isoformat()
    d.back()
    assert not d.voice and d.w.last is None and not d.log


def test_locked_pin_reconnect_and_relock_cancel_the_welcome(desk):
    d = desk
    d.lock.up = True
    d.step(1)
    d.step(1200, 0)
    d.chat_from()
    d.step(8)
    d.lock.up = False
    d.step(1)
    d.lock.up = True
    d.step(3)
    d.step(30)
    assert not d.voice and not d.chat.due()
    d.back()
    assert len(d.voice) == 1 and "Omar wrote" in d.voice[0]


def test_check_again_after_waiting_for_the_speaker(desk):
    d = desk
    d.away()
    d.job()
    def locks(text, **kwargs):
        d.locked = True
        return d.announce(text, **kwargs)
    d.w.announce = locks
    d.back()
    assert not d.voice and not d.log and not d.w.last


@pytest.mark.parametrize("why", ["muted", "call", "quiz", "lesson", "quiet", "recent"])
def test_silent_returns_do_not_let_a_message_speaker_take_over(desk, why):
    d = desk
    d.away()
    d.chat_from()
    if why == "muted":
        d.bus.muted["voice"] = True
    elif why == "call":
        d.call = True
    elif why == "quiz":
        d.quiz = True
    elif why == "lesson":
        d.b.lessons = NS(on=True)
    elif why == "quiet":
        d.w.quiet_from, d.w.quiet_until = headsup._clock("15:00"), headsup._clock("18:00")
    else:
        d.w.last = d.clock() - 10
    d.back()
    d.step(25)
    d.step(15)
    assert not d.voice and not d.chat.due()
    assert "Omar wrote" in shown(d.w.handle("What did I miss?"))


def test_important_mail_is_the_only_name_at_night(desk):
    d = desk
    d.w.quiet_from = headsup._clock("15:00")
    d.away()
    d.chat_from()
    d.email()
    d.inbox[0]["important"] = True
    d.back()
    assert len(d.voice) == 1 and "Sara" in d.voice[0] and "Omar" not in d.voice[0]
    d.chat_from(unread=0)
    assert d.w.handle("what did I miss?") == "Nothing else, sir."


def test_only_leftovers_when_asked_even_with_game_news(desk):
    d = desk
    d.away()
    d.chat_from()
    d.job()
    d.event()
    stopped = threading.Event()
    assert d.w.project("Archive", stopped)
    stopped.set()  # they have asked it themselves
    assert d.w.project("Website", threading.Event())
    assert d.w.project("Robot", threading.Event())
    d.back()
    assert len(d.voice) == 1 and "two more things" in d.voice[0] and "Archive" not in d.voice[0]
    d.game.playing = "Rocket League"
    assert d.game.hold("Your clip is ready.")
    answer = d.w.handle("What did I miss?", d.game)
    assert "clip" in shown(answer) and "Robot" in shown(answer) and "Physics" in shown(answer)
    assert "Robot" not in hidden(answer) and "Omar" not in answer and "research" not in answer and "Website" not in answer
    assert not d.game.news() and d.w.handle("What did I miss?", d.game) is None


@pytest.mark.parametrize("ask", [True, False])
def test_a_return_during_a_game_goes_with_the_game_once(desk, ask):
    d = desk
    d.away()
    d.job()
    d.game.playing = "Darts"
    d.game.hold("Your clip is ready.")
    d.back()
    assert not d.voice and d.jobs.jobs[0]["told"]
    d.step(7)
    if ask:
        answer = d.game.handle("What did I miss?")
        assert "research" in shown(answer) and "clip" in shown(answer)
    d.game._set(None)
    assert not d.game.news() and len(d.voice) == int(not ask)
    if not ask:
        assert "research" in d.voice[0] and "clip" in d.voice[0]


def test_calendar_alert_kept_for_the_game_is_not_spoken_over_it(desk):
    d = desk
    d.away()
    d.event(9)
    d.game.playing = "Darts"
    d.back()
    d.step(30)
    assert not d.h.event_line() and not d.voice
    d.game._set(None)
    assert len(d.voice) == 1 and "Physics starts" in d.voice[0] and not d.h.event_line()


@pytest.mark.parametrize("sent", [True, False])
@pytest.mark.parametrize("kind", ["email", "job", "project"])
def test_phone_success_counts_as_told_and_failure_has_only_one_way_back(desk, monkeypatch, sent, kind):
    d = desk
    d.away()
    d.out, d.sent = True, sent
    if kind == "email":
        d.email()
        ticks = iter([False, True])
        monkeypatch.setattr(d.mail._stop, "wait", lambda seconds: next(ticks))
        d.mail._speak()
    elif kind == "project":
        assert d.w.project("Website", threading.Event())
        assert "Website" in d.pushes[0] and "Website" not in str(d.log)
    else:
        d.job()
        d.jobs.tell()
    assert len(d.pushes) == 1 and not d.voice
    d.out = False
    d.back()
    assert len(d.voice) == int(not sent) and SECRET not in str(d.voice)
    if not sent:
        assert {"email": "Sara", "job": "research", "project": "Website"}[kind] in d.voice[0]
    d.step(10)
    d.jobs.tell()
    assert not d.mail.due() and len(d.pushes) == 1 and len(d.voice) == int(not sent)


@pytest.mark.parametrize("result,phrase", [("delivered", "went through"), ("waiting", "hasn't gone yet"), ("failed", "didn't go"),
                                            ("", "couldn't confirm"), ("missed", "needs your go-ahead")])
def test_scheduled_outcomes_without_the_draft_or_sending_again(desk, result, phrase):
    d = desk
    d.away()
    sent = []
    d.later._go = lambda item: sent.append(item.id) or result
    when = d.t.isoformat()
    d.later.items = [Item("1", "whatsapp", "Hana", SECRET, when, when, ask=result == "missed")]
    d.later.step()
    d.back()
    d.step(15)
    d.later.step()
    assert len(d.voice) == 1 and phrase in d.voice[0] and "Hana" in d.voice[0] and SECRET not in d.voice[0]
    assert sent == ([] if result == "missed" else ["1"])
    assert bool(d.later.items) == (result == "missed")


def test_failed_and_asking_jobs_use_only_the_status(desk):
    d = desk
    d.away()
    d.job("failed", why=SECRET)
    d.b.skills = Jobs(path=None, user="sir", now=d.now, quiet_from="23:00", quiet_until="07:00")
    d.b.skills.TO_SAY = ("failed", "done", "asking")
    d.b.skills.jobs = [dict(state="asking", name="school:essay-writing", question=SECRET, told=False, asked=d.t.isoformat())]
    d.back()
    assert len(d.voice) == 1 and "essay writing skill needs an answer" in d.voice[0]
    assert "couldn't finish your research" in d.voice[0] and SECRET not in d.voice[0]
    assert d.b.skills.jobs[0]["told"] and d.b.skills.jobs[0]["state"] == "asking"


def test_a_question_answered_and_a_message_cancelled_before_asking_for_news(desk, tmp_path):
    from jarvis.plugins import Plugins

    d = desk
    started = (d.t - timedelta(minutes=2)).isoformat()
    d.away()
    d.call = True
    d.b.plugins = Plugins(None, home=tmp_path, folder=tmp_path, now=d.now)
    d.b.plugins.jobs = [dict(state="asking", name="photos", permit=True, question=SECRET, told=False, asked=started)]
    d.later.items = [Item("1", "whatsapp", "Hana", SECRET, d.t.isoformat(), started, ask=True)]
    d.back()
    assert not d.voice and {n.kind for n in d.w._more} == {"missed", "asking"}
    d.b.plugins.jobs[0]["state"] = "running"
    d.later.items.clear()
    assert d.w.handle("what did I miss?") == "Nothing else, sir."


def test_no_new_lookups_and_only_the_next_cached_thing(desk):
    d = desk
    d.event(25)
    d.h._read_calendar = d.h.due_items = d.mail.look = d.chat.chats.unread = lambda: pytest.fail("nothing to open")
    lesson = dict(subject="Maths", start=d.t + timedelta(minutes=12))
    work = dict(id="12", subject="Chemistry", title=SECRET, due=d.t + timedelta(hours=4), overdue=False)
    def items(one):
        def cached(day, wait):
            assert wait is False
            return [one]
        return cached
    def cache(refresh):
        assert not refresh
        return NS(lessons=items(lesson), due_items=items(work),
                  deadlines=items({"when": work["due"], "subject": work["subject"], "title": SECRET}) if not work["overdue"] else None)
    d.b.needs = NS(_toddle=cache)
    assert coming(d.b, d.t).name == "Maths"
    lesson["start"] += timedelta(hours=1)
    assert coming(d.b, d.t).name == "Physics"
    d.h.events[0]["all_day"] = True
    next_item = coming(d.b, d.t)
    assert next_item.kind == "work" and SECRET not in words([next_item], d.t)
    d.w._mark([next_item])
    assert not coming(d.b, d.t)
    d.h.said.clear()
    work["overdue"] = True
    assert not coming(d.b, d.t)
    d.h.events[0]["all_day"] = False
    d.h.events_at -= timedelta(hours=25)
    assert not coming(d.b, d.t)


def test_calendar_deadline_survives_missing_assignments_and_timetable(desk):
    d = desk
    def absent(*a, **kw):
        raise ValueError("no cache")
    when = d.t + timedelta(hours=5)
    def deadlines(days, wait):
        assert days == 0 and wait is False
        return [{"when": when, "subject": "English", "title": SECRET}]
    d.b.needs = NS(_toddle=lambda refresh: NS(lessons=absent, due_items=absent, deadlines=deadlines))
    next_item = coming(d.b, d.t)
    assert "English work is due tonight" in words([next_item], d.t) and SECRET not in words([next_item], d.t)
    when += timedelta(hours=5)
    assert not coming(d.b, d.t)


def test_settings_keep_only_the_preference_and_cooldown(tmp_path):
    raw = {"codex": {"workspace": str(tmp_path)}, "welcome_back": {"minutes": 7, "enabled": False}}
    cfg = Config(raw=raw, routes={})
    w = make_welcome_back(cfg)
    assert not w.enabled and w.minutes == 7
    assert w.handle("Welcome me back again, please.")
    assert make_welcome_back(cfg).enabled
    assert w.handle("Stop welcoming me back.")
    assert not make_welcome_back(cfg).enabled
    w.last = NOW.timestamp()
    w._more.append(News("email", SECRET))
    w.switch(True)
    assert make_welcome_back(cfg).last == w.last and SECRET not in w.path.read_text()


def test_voice_controls_and_undo_need_no_model():
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("no model"), actions=None, claude=None)
    assert not b.welcome_back.enabled  # as config.yaml comes
    assert b.instant("welcome me back").details["local"] == "welcome_back" and b.welcome_back.enabled
    assert b.instant("stop welcoming me back").details["local"] == "welcome_back" and not b.welcome_back.enabled
    assert b.instant("undo that") and b.welcome_back.enabled
    b.welcome_back._more.append(News("done", "research"))
    reply = b.instant("What did I miss?")
    assert "research" in shown(reply.spoken) and "research" not in str(b.history)
    assert b.welcome_back.handle("message Sara to welcome me back again") is None


def test_a_setting_that_cannot_be_saved_is_not_claimed(tmp_path):
    path = tmp_path / "broken.json"
    path.mkdir()
    w = WelcomeBack(path=path)
    assert "couldn't save" in w.handle("stop welcoming me back") and w.enabled


def test_windows_checks_which_desktop_and_closes_its_handle(monkeypatch):
    import ctypes

    console, desktop, handles = [2], ["Default"], []
    def session_id(pid, into):
        into._obj.value = 2
        return True
    def name(handle, key, buf, size, needed):
        buf.value = desktop[0]
        return True
    kernel = NS(ProcessIdToSessionId=session_id, WTSGetActiveConsoleSessionId=lambda: console[0])
    user = NS(GetSystemMetrics=lambda key: False, OpenInputDesktop=lambda *a: 2**38, GetUserObjectInformationW=name,
              CloseDesktop=lambda handle: handles.append(handle.value))
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    monkeypatch.setattr(ctypes, "windll", NS(kernel32=kernel, user32=user), raising=False)
    monkeypatch.setattr(presence, "sys", NS(platform="win32"))
    monkeypatch.setattr(presence, "IS_MAC", False)
    assert local_session() == (False, False)
    desktop[0] = "Winlogon"
    assert local_session() == (True, False)
    console[0] = 1
    assert local_session() == (False, True)
    assert handles == [2**38, 2**38]


def test_mac_is_on_the_console_and_logged_in(monkeypatch):
    state = {"console": True, "login": True}
    monkeypatch.setattr(native, "quartz", lambda: NS(kCGSessionOnConsoleKey="console", kCGSessionLoginDoneKey="login",
                                                    CGSessionCopyCurrentDictionary=lambda: state))
    assert mac_session() == (False, False)
    state["CGSSessionScreenIsLocked"] = True
    assert mac_session() == (True, False)
    state["console"] = False
    assert mac_session()[1]
    state = {"kCGSSessionOnConsoleKey": True, "kCGSSessionLoginDoneKey": True}
    monkeypatch.setattr(native, "quartz", lambda: NS(CGSessionCopyCurrentDictionary=lambda: state))
    assert mac_session() == (False, False)
    state["kCGSSessionRemoteKey"] = True
    assert mac_session()[1]


def test_mac_counts_a_call_apps_mic_but_not_his_own(monkeypatch):
    processes = {1: "org.python", 2: "com.apple.Music"}
    monkeypatch.setattr(sound, "_size", lambda *a: 8)
    monkeypatch.setattr(sound, "_read", lambda process, key, typ: list(processes) if key == "prs#" else NS(value=True))
    monkeypatch.setattr(sound, "_text", lambda process, key: processes[process])
    assert not mac_call()
    processes[2] = "us.zoom.xos"
    assert mac_call()
    processes[2] = "com.apple.Safari"
    assert mac_call()
    def closed(*args):
        raise sound.ActionError("closed")
    monkeypatch.setattr(sound, "_read", closed)
    assert mac_call()


def test_project_watcher_passes_only_the_name(desk, monkeypatch):
    from jarvis import projects

    d = desk
    d.away()
    ready = threading.Event()
    d.b.projects = p = projects.Projects([], None)
    p._look = lambda *a: (SECRET, None)
    p.announce = lambda text: d.voice.append(text)
    def keep(name, stop):
        held = d.w.project(name, stop)
        ready.set()
        return held
    p.hold_answer = keep
    monkeypatch.setattr(projects, "CHECKS", (0,))
    p._watch(NS(name="Website"), SECRET)
    assert ready.wait(2)
    d.back()
    assert len(d.voice) == 1 and "Website project answered" in d.voice[0] and SECRET not in str(d.voice)


def test_a_project_asked_directly_no_longer_counts_as_missed(desk):
    from jarvis.projects import Projects

    d = desk
    d.away()
    d.b.projects = projects = Projects([], None)
    stop = projects._watching["Website"] = threading.Event()
    assert d.w.project("Website", stop)
    d.call = True
    d.back()
    projects._stop_watching(NS(name="Website"))
    assert d.w.handle("what did I miss?") == "Nothing else, sir."


def test_read_on_the_phone_while_waiting_for_the_speaker(desk):
    d = desk
    d.away()
    d.chat_from()
    def announce(text, **kwargs):
        d.chat_from(unread=0)
        return d.announce(text, **kwargs)
    d.w.announce = announce
    d.back()
    assert not d.voice and not d.log
    assert d.w.handle("what did I miss?") == "Nothing else, sir."


def test_in_flight_push_gets_time_to_fail_and_put_the_job_back(desk):
    from jarvis.phone_alerts import PhoneAlerts

    d = desk
    d.away()
    d.out = True
    alerts = PhoneAlerts(NS(user="sir"), clock=d.clock)
    d.b.phone.alerts.sending, d.b.phone.alerts.send = alerts.sending, alerts.send
    alerts._phones = lambda: [{}]
    def post(*args):
        d.out = False
        d.back()  # the user returned during the network request
        assert alerts.sending() and not d.voice
        return False
    alerts._to = post
    d.job()
    d.jobs.tell()
    assert not d.jobs.jobs[0]["told"]
    d.step(2)
    assert len(d.voice) == 1 and "research is done" in d.voice[0]
    assert d.jobs.jobs[0]["told"]


@pytest.mark.parametrize("now_unread", [True, False])
def test_only_the_existing_mail_watch_rechecks_after_sleep_without_launch(desk, now_unread):
    d = desk
    d.away()
    d.email()
    d.mail._watching = True
    calls = []
    d.mail.outlook.unread_since = lambda since, most, launch: calls.append(launch) or (d.inbox if now_unread else [])
    d.mail.may_start = lambda: pytest.fail("no need to ask whether it may be launched")
    d.step(1, 0)
    assert not calls and d.mail._wake.is_set()  # the welcome itself didn't look
    d.mail.look()  # one pass of the normal watcher
    d.step(6)
    assert calls == [False] and len(d.voice) == int(now_unread)
    if now_unread:
        assert "Sara wrote" in d.voice[0] and SECRET not in d.voice[0]


def test_asking_during_the_pause_takes_the_place_of_a_welcome(desk):
    d = desk
    d.away()
    d.chat_from()
    d.job()
    d.step(1, 0)
    answer = d.w.handle("What did I miss?", d.game)
    assert "Omar wrote" in shown(answer) and "research is done" in shown(answer) and SECRET not in answer
    d.step(12)
    assert not d.voice and not d.chat.due() and d.jobs.jobs[0]["told"]
    assert d.w.handle("What did I miss?", d.game) == "Nothing else, sir."


def test_a_short_absence_and_disabled_mode_leave_the_normal_queue_alone(desk):
    d = desk
    d.away(1199)
    d.chat.chats._on = lambda *a: None  # a short break keeps the usual offer to reply
    d.chat_from()
    d.back()
    assert not d.voice and d.chat.due()["row"]["name"] == "Omar"
    d.w.switch(False)
    d.away()
    d.email()
    d.back()
    assert not d.voice and d.mail.due()[0]["id"] == "a"


def test_sleep_alone_then_a_whole_remote_session_are_silent(desk):
    d = desk
    d.step(1200, 0)
    d.chat_from()
    d.step(10)
    d.remote = True
    d.step(1, 0)
    d.step(9, 0)
    d.remote = False
    d.step(1, 0)
    d.step(10)
    assert not d.voice and not d.chat.due()
    d.step(1, 0)
    d.step(6)
    assert len(d.voice) == 1 and "Omar wrote" in d.voice[0]


def test_recent_local_requests_count_but_a_phone_command_cannot_trigger_a_return(desk):
    d = desk
    d.away()
    d.job()
    d.b.away_speaker = object()
    d.step(1, 0)
    d.step(7, 0)
    d.b.away_speaker = None
    d.step(1)
    d.step(6)
    assert not d.voice
    d.w.requests = lambda: (d.clock(), 0.0)
    d.step(1)
    d.step(6)
    assert len(d.voice) == 1 and "research" in d.voice[0]


def test_a_missed_time_after_sleep_before_the_sender_has_run(desk):
    d = desk
    due = (d.t + timedelta(minutes=17)).isoformat()
    d.later.items = [Item("1", "whatsapp", "Hana", SECRET, due, d.t.isoformat())]
    d.later._go = lambda item: pytest.fail("a welcome cannot send anything")
    d.away()
    d.back()
    d.step(20)
    d.later.step()
    assert len(d.voice) == 1 and "Hana still needs your go-ahead" in d.voice[0] and SECRET not in d.voice[0]
    assert len(d.later.items) == 1


def test_a_deadline_covered_here_does_not_get_either_school_warning(desk):
    d = desk
    d.away()
    d.h.school_time = headsup._clock("12:00")
    due = dict(id="2", subject="Physics", due=d.t + timedelta(hours=1), title=SECRET)
    d.h.due_items = lambda: [due]
    d.h.watching = [due]
    d.b.needs = NS(_toddle=lambda refresh: NS(lessons=lambda *a, **k: [], due_items=lambda *a, **k: [due]))
    d.back()
    assert len(d.voice) == 1 and "Physics work is due" in d.voice[0] and SECRET not in d.voice[0]
    d.step(10)
    assert not d.h.school_line()


def test_a_slow_inbox_check_holds_the_other_speakers_until_it_finishes(desk):
    d = desk
    d.away()
    d.chat_from()
    d.email()
    d.mail._watching = True
    d.step(1, 0)
    d.step(7)
    assert not d.voice and d.mail.checking and not d.chat.due()
    d.mail.look()
    d.step(1)
    assert len(d.voice) == 1 and "Omar and Sara wrote" in d.voice[0]


def test_unread_summary_on_the_phone_cancels_the_name_in_the_remainder(desk):
    d = desk
    d.away()
    d.call = True
    d.chat_from()
    d.back()
    d.chat.heard([dict(id="Omar", unread=1, last=SECRET, at="16:10")])
    assert d.w.handle("what did I miss?") == "Nothing else, sir."


def test_a_job_already_in_the_game_is_not_also_welcomed(desk):
    d = desk
    d.game.playing = "Darts"
    d.job()
    d.jobs.tell()
    d.away()
    d.chat_from()
    d.back()
    d.game._set(None)
    assert len(d.voice) == 1 and d.voice[0].count("research") == 1 and "Omar wrote" in d.voice[0]
    assert not d.game.news()


def test_a_scheduled_message_failure_report_that_did_not_reach_the_phone(desk):
    d = desk
    d.away()
    d.out = True
    now = d.t.isoformat()
    d.later.items = [Item("1", "whatsapp", "Hana", SECRET, now, now, ask=True)]
    d.later.step()
    assert d.pushes and SECRET not in str(d.pushes)
    d.back()
    assert len(d.voice) == 1 and "Hana still needs your go-ahead" in d.voice[0] and SECRET not in d.voice[0]


def test_held_names_do_not_include_numbers_addresses_or_a_second_line(desk):
    d = desk
    d.away()
    d.chat_from("Omar\n" + SECRET)
    d.chat_from("+962 123456789")
    d.email()
    d.inbox[0]["sender"] = "sara@example.com"
    d.back()
    assert len(d.voice) == 1 and "Omar" in d.voice[0] and "someone" in d.voice[0]
    assert SECRET not in d.voice[0] and "123456789" not in d.voice[0] and "@" not in d.voice[0]


def test_news_of_a_shrunk_video_is_kept_for_the_return():
    """It has no queue of its own to go back to, so the announcer has to keep it."""
    from types import SimpleNamespace

    from jarvis import main as jmain

    told, jobs = [], SimpleNamespace(announce=None)
    jmain._tell_jobs(SimpleNamespace(file_jobs=jobs, stage=None, actions=None), SimpleNamespace(muted={}), lambda text, **kw: told.append((text, kw)))
    jobs.announce("Your video is ready.")
    assert told == [("Your video is ready.", {"why": "news of a video the user asked for", "urgent": False, "keep": True})]


def test_switched_off_it_holds_nothing_back_in_any_state(desk):
    d = desk
    d.w.enabled = False
    d.w._here = None
    for locked, up, remote, call, idle in itertools.product((False, True), (False, True), (False, True), (False, True), (0, 700, 5000)):
        d.locked, d.lock.up, d.remote, d.call = locked, up, remote, call
        d.step(1, idle=idle)
        assert not d.w.holds() and not d.w.holds(True) and not d.h.reserved() and d.game.may_say() and not d.w.project("Website", threading.Event())
    d.locked = d.lock.up = d.remote = d.call = False
    d.step(1, idle=0)
    d.chat.chats._on = lambda *a: None
    d.chat_from()
    d.step(10, idle=0)
    assert d.chat.due() and not d.voice


@pytest.mark.parametrize("kind", ["alarm", "timer", "reminder", "job"])
@pytest.mark.parametrize("state", ["here", "away", "locked", "back", "muted", "night"])
def test_a_bell_never_waits_for_the_welcome(desk, monkeypatch, kind, state):
    """Timers, reminders, alarms and repeating ones go straight to the speaker, also with the welcome on."""
    d = desk
    monkeypatch.setattr(threading.Thread, "start", lambda t: None)  # an alarm's later rings
    if state == "night":
        d.t = d.t.replace(hour=23, minute=30)
    if state == "locked":
        d.locked = True
    if state != "here":
        d.step(1500)
    if state == "back":
        d.idle = 0
        d.w.check()
        assert d.w.holds()
    d.announce("Stretch, sir.", kind == "alarm", timer=kind == "timer", reminder=kind in ("reminder", "job"))
    assert any("Stretch" in v for v in d.voice)
