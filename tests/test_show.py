"""A visitor mustn't see the last thing on the screen, or hear the next thing waiting for the owner."""
import json
import queue
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis import friday, main, show
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.conversation import hidden, shown
from jarvis.gaming import GameMode
from jarvis.hud import Hud, HudSpeaker
from jarvis.reminders import Reminder, Reminders
from jarvis.repeats import Repeats
from jarvis.voice_out import SilentSpeaker

CFG = load_config()
PRIVATE = "Secret-Papaya"
NOTICE = "Something came up during the show. Ask me what you missed."


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_silent_demo_and_live_hud():
    subprocess.run(["node", str(Path(__file__).with_name("show.js"))], check=True, timeout=15)


class Voice:
    def __init__(self):
        self.lines, self.as_who, self.guise = [], [], None
        self.last_interrupted = False
        self.before = self.during = lambda: None
        self.has = lambda voice: voice == friday.VOICE.kokoro

    def become(self, guise):
        self.guise = guise

    def interrupt(self):
        self.last_interrupted = True

    def resume(self):
        self.last_interrupted = False

    def say(self, text, began=None, pace=1):
        for s in [text] if isinstance(text, str) else text:
            self.before()  # the voice engine can take as long as it likes
            if self.last_interrupted:
                break
            if began:
                began(s)
            self.lines.append(str(s))
            self.as_who.append(self.guise)
            self.during()


def no(*a, **kw):
    pytest.fail("the show went looking for something real")


@pytest.fixture
def clock(monkeypatch):
    """Advance only the show's timer. No sleeping threads left behind after a performance."""
    timers = []

    class Timer:
        def __init__(self, seconds, run):
            self.at, self.run = now[0] + timedelta(seconds=seconds), run

        def start(self):
            timers.append(self)

        def cancel(self):
            if self in timers:
                timers.remove(self)

    def advance(seconds):
        now[0] += timedelta(seconds=seconds)
        for timer in list(timers):
            if timer.at <= now[0]:
                timer.cancel()
                timer.run()

    now = [datetime(2026, 12, 23, 14)]
    monkeypatch.setattr(show, "Timer", Timer)
    return SimpleNamespace(now=lambda: now[0], advance=advance)


@pytest.fixture
def room(clock):
    hud, voice = Hud(CFG, port=0), Voice()
    brain = hud.brain = Brain(CFG, ask=no, actions=None)
    brain.show_on(hud.stage)
    hud.stage.window = no
    hud.stage.stars = no
    return brain, hud, voice, HudSpeaker(voice, hud.bus)


def ring(announce, clock, *kinds):
    reminders = Reminders(user=PRIVATE, now=clock.now)
    for kind in kinds:
        reminders.add(Reminder(clock.now().isoformat(), kind, what=PRIVATE + " " + kind))

    def one_round(_):
        raise InterruptedError()
    reminders._changed.wait = one_round
    with pytest.raises(InterruptedError):
        reminders.run(announce)


def pending(q):
    events = []
    try:
        while True:
            events.append(q.get_nowait())
    except queue.Empty:
        return events


@pytest.mark.parametrize("text,who", [
    ("Hey Jarvis, show Omar what you can do!", "Omar"), ("Show my friend Nadia what you can do", "Nadia"),
    ("Show my friend what you can do", ""), ("show off", ""), ("Could you do your show please?", ""),
    ("show me what you can do", None), ("what can you do?", None), ("show my notes", None),
    ("message Omar show off", None), ("show me how to show off", None), ("do your shopping", None),
])
def test_invitation(text, who):
    assert show.guest(text) == who


def test_follows_the_playback_and_the_second_guest_gets_a_new_joke(room):
    brain, hud, voice, speaker = room
    q = hud.bus.subscribe()
    before, during = [], []
    voice.before = lambda: before.append(hud.stage.snapshot()["show"]["cue"])
    voice.during = lambda: during.append(hud.stage.snapshot())
    entry = main.respond(brain, speaker, "Show Omar what you can do", hud.bus)
    assert entry["local"] == "show" and entry["model"] == "instant"
    assert before == ["ready", "hello", "stand", "board", "orbit", "chart", "friday", "stars", "lit", "violet"]
    assert [d["show"]["line"] for d in during] == voice.lines
    assert [d["show"]["cue"] for d in during] == before[1:] + ["joke"]
    assert during[0]["form"] == "sphere" and during[1]["form"] == "figure"
    assert during[-1]["colour"] == "violet"
    assert "Omar" in voice.lines[0] and 140 <= len(" ".join(voice.lines).split()) <= 180
    assert voice.as_who[5] == friday.VOICE and voice.as_who.count(friday.VOICE) == 1 and voice.guise is None
    assert hud.stage.snapshot()["show"]["cue"] == "end" and hud.stage.form == "sphere"
    assert not brain.history and not hud.bus.log
    assert pending(q)[0]["show"]["cue"] == "ready"
    voice.has = lambda voice: False
    main.respond(brain, speaker, "show my friend what you can do", hud.bus)
    assert "Omar" not in str(voice.lines[10:]) and "your friend" in voice.lines[10].lower()
    assert "Friday" not in str(voice.lines[10:]) and voice.lines[9] != voice.lines[-1] and voice.lines[1] != voice.lines[11]


def test_privacy_includes_cached_data_late_cards_new_pages_and_queued_speech(room, clock):
    brain, hud, voice, speaker = room
    s, bus = hud.stage, hud.bus
    page = bus.subscribe()
    bus.publish("heard", text=PRIVATE)
    bus.publish("reply", text=PRIVATE)
    brain.history.append((PRIVATE, PRIVATE))
    s.put_up(PRIVATE, PRIVATE, kind="email", to=PRIVATE)
    s.put_up(PRIVATE, PRIVATE, key=PRIVATE)
    s.show_paper(PRIVATE, PRIVATE)
    s.show("weather", forecast={"place": PRIVATE})
    s.show("task", focus=True)
    s.show("log")
    s.sky = {"by": "user", "used": [{"name": PRIVATE}]}
    s.task, s.view, s.frame = {"title": PRIVATE, "state": "waiting"}, {"window": PRIVATE}, PRIVATE.encode()
    hud.song = SimpleNamespace(shown=no, art=PRIVATE.encode())
    hud.weather = SimpleNamespace(latest=no)
    hud.today = hud.needs = hud.usage = no
    announce = main.announcer(brain, speaker, bus)

    def inspect():
        assert PRIVATE not in json.dumps([s.snapshot(), hud.info(), hud.lists(), hud.weather_json(), hud.lock.scene()])
        assert not (s.open or s.cards or s.paper or s.frame or s.task or s.sky or s._timers)
        assert PRIVATE not in str(voice.lines)
        fresh = bus.subscribe()
        assert pending(fresh)[0]["show"]["cue"] == s.snapshot()["show"]["cue"]
        bus.unsubscribe(fresh)

    def interrupt():
        if len(voice.lines) != 2:
            return
        inspect()
        for event in ("heard", "partial", "reply", "leaving", "song", "week", "stage", "error", "music"):
            bus.publish(event, text=PRIVATE, title=PRIVATE, message=PRIVATE)
        speaker.say(PRIVATE + " direct from a background job")
        s.put_up(PRIVATE, PRIVATE)
        s.show_paper(PRIVATE, PRIVATE)
        s.show("needs")
        s.watch_screen("look", path=PRIVATE)
        s.show_stars()
        assert not announce(PRIVATE + " message", why="WhatsApp", urgent=False)
        ring(announce, clock, "timer", "alarm", "reminder")
        inspect()

    voice.during = interrupt
    main.respond(brain, speaker, "Show Omar what you can do", bus)
    assert "Time's up." in voice.lines and "Your alarm." in voice.lines and "You have a reminder." in voice.lines
    assert "Friday" not in voice.lines[-1]
    assert not announce(PRIVATE + " just arrived", urgent=False)
    speaker.say(PRIVATE + " late")
    bus.publish("song", title=PRIVATE)
    s.put_up(PRIVATE, PRIVATE)
    inspect()
    events = pending(page)
    assert PRIVATE not in json.dumps(events)
    assert [e.get("text") for e in events if e["event"] == "alert"] == [None, None, None]
    assert not bus.log and s.snapshot()["show"] == {"cue": "end", "line": "", "who": "jarvis"}
    assert s.snapshot()["panels"] == [] and s.snapshot()["card"] is None
    assert main.handle_command("stop", "stop", brain, speaker, bus)
    assert PRIVATE not in str(voice.lines)
    held = brain.instant("What did I miss during the show?").text
    assert "message" in shown(held) and "reminder" in shown(held) and "just arrived" in shown(held)
    assert PRIVATE not in hidden(held) and "timer" not in held and "alarm" not in held


def test_cover_expires_from_the_end_of_the_last_show_and_leaves_an_empty_stage(room, clock):
    brain, hud, voice, speaker = room
    hud.stage.put_up(PRIVATE, PRIVATE)
    hud.stage.show("log")
    main.respond(brain, speaker, "Show off", hud.bus)
    old = brain.show_off._timer
    clock.advance(450)
    main.respond(brain, speaker, "Do your show", hud.bus)
    old.run()  # even a callback already in progress belongs to the previous show
    clock.advance(599)
    assert brain.show_off.covered and hud.stage.presenting and not main._free(brain, hud.bus)
    clock.advance(1)
    assert main._free(brain, hud.bus) and not brain.show_off.covered and not hud.stage.presenting
    assert not hud.stage.cards and not hud.stage.open and PRIVATE not in str(hud.stage.snapshot())
    announce = main.announcer(brain, speaker, hud.bus)
    assert announce("Normal again.") and voice.lines[-1] == "Normal again." and NOTICE not in voice.lines


@pytest.mark.parametrize("lift", ["request", "timeout"])
def test_held_reminder_and_news_are_offered_once_and_read_only_on_request(room, clock, lift):
    brain, hud, voice, speaker = room
    page = hud.bus.subscribe()
    announce = main.announcer(brain, speaker, hud.bus)
    main.respond(brain, speaker, "Show off", hud.bus)
    clock.advance(120)
    ring(announce, clock, "reminder")
    assert voice.lines[-1] == "You have a reminder."
    assert not announce(PRIVATE + " message", urgent=False)
    assert NOTICE not in voice.lines and PRIVATE not in str((voice.lines, pending(page), list(brain.history)))
    if lift == "timeout":
        clock.advance(480)
        assert announce("Another announcement.")
    else:
        main.respond(brain, speaker, "What can you do?", hud.bus)
    assert not brain.show_off.covered and voice.lines.count(NOTICE) == 1
    if lift == "timeout":
        assert announce("Still here.") and voice.lines.count(NOTICE) == 1
    assert PRIVATE not in str((voice.lines, pending(page)))
    answer = main.respond(brain, speaker, "What did I miss?", hud.bus)
    assert answer["local"] == "show" and PRIVATE not in str(answer)
    assert voice.lines[-1].count(PRIVATE + " reminder") == 1 and PRIVATE + " message" in voice.lines[-1]
    assert brain.instant("What did I miss during the show?").text == "You didn't miss a thing."
    assert brain.instant("What did I miss?") is None
    clock.advance(600)
    assert announce("Later.") and voice.lines.count(NOTICE) == 1


def test_game_gets_first_say_and_asking_directly_needs_no_notice(room, clock):
    brain, hud, voice, speaker = room
    main.respond(brain, speaker, "Show off", hud.bus)
    assert not main.announcer(brain, speaker, hud.bus)(PRIVATE)
    clock.advance(600)
    brain.gaming = GameMode()
    brain.gaming.playing = "A game"
    assert brain.gaming.hold("The game's news.")
    assert "The game's news." in brain.instant("What did I miss?").text
    assert PRIVATE in shown(brain.instant("What did I miss during the show?").text)
    assert not brain.show_off.notice()


def test_muting_does_not_use_up_the_notice(room, clock):
    brain, hud, voice, speaker = room
    announce = main.announcer(brain, speaker, hud.bus)
    main.respond(brain, speaker, "Show off", hud.bus)
    assert not announce(PRIVATE)
    clock.advance(600)
    hud.bus.muted["voice"] = True
    announce("While muted.")
    assert NOTICE not in voice.lines
    hud.bus.muted["voice"] = False
    announce("Back.")
    assert voice.lines[-1] == NOTICE and PRIVATE not in str(voice.lines)


def test_recurring_reminder_rings_once_without_its_words_and_can_be_recovered(room, clock):
    brain, hud, voice, speaker = room
    repeats = brain.repeats = Repeats(now=clock.now)
    repeats.run = lambda: None  # drive its clock here
    main._run_repeats(brain, speaker, hud.bus, main.announcer(brain, speaker, hud.bus))
    repeats.handle("Remind me every day at 2:01 PM to take my medicine")
    main.respond(brain, speaker, "Show off", hud.bus)
    clock.advance(60)
    repeats.step()
    assert voice.lines[-1] == "You have a reminder." and "medicine" not in str(voice.lines)
    main.respond(brain, speaker, "What did I miss during the show?", hud.bus)
    assert "medicine" in voice.lines[-1] and NOTICE not in voice.lines


@pytest.mark.parametrize("sent", [True, False])
def test_away_after_the_show_bells_reach_the_phone_with_their_own_words(room, clock, monkeypatch, sent):
    brain, hud, voice, speaker = room
    page, phone = hud.bus.subscribe(), []
    brain.phone = SimpleNamespace(alerts=SimpleNamespace(takes=lambda: True, send=lambda text, short: phone.append(text) or sent))
    monkeypatch.setattr(main, "ALARM_TIMES", 1)
    announce = main.announcer(brain, speaker, hud.bus)
    voice.during = lambda: ring(announce, clock, "timer") if len(voice.lines) == 1 else None
    main.respond(brain, speaker, "Show off", hud.bus)
    assert not phone
    clock.advance(180)
    voice.lines.clear()
    voice.during = lambda: None
    ring(announce, clock, "timer", "alarm", "reminder")
    assert len(phone) == 3 and all(PRIVATE in line for line in phone)
    assert PRIVATE + " timer" in phone[0] and "alarm" in phone[1] and PRIVATE + " reminder" in phone[2]
    assert voice.lines == (["Your alarm."] if sent else ["Time's up.", "Your alarm.", "You have a reminder."])
    assert PRIVATE not in str((voice.lines, pending(page), list(brain.history)))
    clock.advance(420)
    announce("Normal phone alert.")
    assert phone[-1] == "Normal phone alert."
    assert voice.lines[-1] == ("Your alarm." if sent else NOTICE)


def test_a_slow_page_gets_the_clear_screen_even_if_the_queue_is_full(room):
    brain, hud, voice, speaker = room
    page = hud.bus.subscribe()

    def slow():
        if len(voice.lines) == 10:
            for _ in range(page.maxsize):
                hud.bus.publish("voice_level", value=0.2)
    voice.during = slow
    main.respond(brain, speaker, "show off", hud.bus)
    assert pending(page)[0]["show"]["cue"] == "end"
    assert main.announcer(brain, speaker, hud.bus)(PRIVATE, timer=True)
    assert voice.lines[-1] == "Time's up." and PRIVATE not in str(pending(page))


def test_a_late_response_cannot_send_the_previous_sky_to_the_visitor(room):
    brain, hud, voice, speaker = room
    url = hud.start(open_window=False)
    started, finish, returned = threading.Event(), threading.Event(), []

    def slow():
        started.set()
        finish.wait(4)
        return {"vaults": [{"name": PRIVATE}]}

    def ask():
        try:
            with urllib.request.urlopen(url + "api/stars", timeout=5) as response:
                returned.append(response.read())
        except urllib.error.HTTPError as e:
            returned.append((e.code, e.read()))

    hud.stage.stars = slow
    thread = threading.Thread(target=ask, daemon=True)
    try:
        thread.start()
        assert started.wait(3)
        voice.during = finish.set
        main.respond(brain, speaker, "show off", hud.bus)
        thread.join(4)
        assert returned == [(409, b"")]
    finally:
        finish.set()
        hud.stop()


def test_a_barge_in_does_not_resume_the_private_answer_before_the_show(monkeypatch):
    from test_voice_loop import ANSWER, Q, talk

    lines, waits, brain = talk(monkeypatch, [Q, "show Omar what you can do"], one_breath=[True, True], cut_at="I'm Jarvis.")
    assert lines[0] == ANSWER and "Omar" in lines[1] and len(lines) == 2
    assert len(waits) == 2 and not brain.show_off.on


def test_it_pauses_reading_and_restores_the_old_voice_even_when_cut_short(room):
    brain, hud, voice, speaker = room
    hud.bus.subscribe()
    voice.guise = friday.VOICE
    brain.aloud = SimpleNamespace(on=True, pause=lambda: setattr(brain.aloud, "on", False))
    hud.bus.publish("mic", mode="wake")
    speaker.barge_armed = True
    voice.during = brain.show_off.stop
    main.respond(brain, speaker, "show off", hud.bus)
    assert not brain.aloud.on and voice.as_who == [None] and voice.guise == friday.VOICE
    assert hud.bus.mic["mode"] == "wake"


def test_a_silent_failure_does_not_skip_through_all_the_pictures(room):
    brain, hud, voice, speaker = room
    q = hud.bus.subscribe()
    voice.say = lambda *a: None
    main.respond(brain, speaker, "show off", hud.bus)
    frames = [e["show"] for e in pending(q) if e["event"] == "stage"]
    assert [f["cue"] for f in frames] == ["ready", "end"]
    assert "couldn't" in frames[-1]["line"]


def test_the_page_cannot_request_private_data_or_reopen_a_panel(room):
    brain, hud, voice, speaker = room
    url = hud.start(open_window=False)
    q = hud.bus.subscribe()
    hud.stage.guide = hud.stage.stars = no

    def check():
        for path in ["api/info", "api/lists", "api/weather"]:
            with urllib.request.urlopen(url + path, timeout=2) as response:
                assert PRIVATE not in response.read().decode()
        for path in ["api/stars", "api/cover", "api/view.jpg", "api/guide", "api/preview", "api/picture", "api/system", "paper"]:
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(url + path, timeout=2)
            assert error.value.code == 404
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(url + "api/stage", b'{"do":"show","panel":"log"}', timeout=2)
        assert error.value.code == 409

    try:
        hud.bus.publish("reply", text=PRIVATE)
        voice.during = lambda: check() if len(voice.lines) == 1 else None
        main.respond(brain, speaker, "show off", hud.bus)
        assert len(voice.lines) == 10 and PRIVATE not in str(pending(q))
        check()
        main.respond(brain, speaker, "What can you do?", hud.bus)
        assert not brain.show_off.covered and "guide" in hud.stage.open and not hud.bus.showcase
    finally:
        hud.stop()


@pytest.mark.parametrize("stop", ["stop", "that's enough", "talk", "failed"])
def test_interruptions_and_a_failure_never_leave_the_stage_or_voice_changed(room, stop):
    brain, hud, voice, speaker = room
    hud.bus.subscribe()
    hud.stage.set_colour("ice")

    def cut():
        if len(voice.lines) == 6:
            if stop == "failed":
                raise RuntimeError(PRIVATE)
            if stop == "talk":
                voice.interrupt()
            else:
                assert main.handle_command(brain.command(stop), stop, brain, speaker, hud.bus, source="typed")
    voice.during = cut
    entry = main.respond(brain, speaker, "Do your show", hud.bus)
    assert len(voice.lines) == (7 if stop == "failed" else 6)
    assert PRIVATE not in str((voice.lines, entry))
    assert hud.stage.form == "sphere" and hud.stage.snapshot()["colour"] == "ice" and not hud.stage.open
    assert not brain.show_off.on and voice.guise is None and hud.bus.state == "idle"
    assert not voice.last_interrupted or stop == "talk"


def test_typed_stop_cuts_the_current_utterance_without_waiting_for_the_voice_lock(room):
    brain, hud, voice, speaker = room
    hud.bus.subscribe()
    started, cut = threading.Event(), threading.Event()
    voice.during = lambda: (started.set(), cut.wait(3))
    voice.interrupt = lambda: (setattr(voice, "last_interrupted", True), cut.set())
    thread = threading.Thread(target=main.respond, args=(brain, speaker, "show off", hud.bus), daemon=True)
    thread.start()
    try:
        assert started.wait(2)
        assert main.handle_command("stop", "stop", brain, speaker, hud.bus, source="typed")
        assert cut.is_set()
        thread.join(1)
        assert not thread.is_alive() and len(voice.lines) == 1 and not voice.last_interrupted
    finally:
        cut.set()
        thread.join(3)


@pytest.mark.parametrize("with_hud", [False, True])
def test_spoken_show_without_a_page(room, with_hud):
    brain, hud, voice, speaker = room
    if not with_hud:
        brain.stage = None
    else:
        hud.bus.subscribe(without=("music", "song"))  # the lock screen alone isn't his window
    main.respond(brain, speaker, "Show Omar what you can do", hud.bus)
    assert "Omar" in voice.lines[0] and "better with the display" in voice.lines[1]
    assert len(voice.lines) == 11 and not brain.show_off.on


@pytest.mark.parametrize("why", ["game", "voice", "mic", "silent"])
def test_explains_why_he_cant_perform(room, why):
    brain, hud, voice, speaker = room
    if why == "game":
        brain.gaming = SimpleNamespace(playing=PRIVATE)
    elif why == "silent":
        speaker = SilentSpeaker()
    else:
        hud.bus.muted[why] = True
    entry = main.respond(brain, speaker, "show off", hud.bus)
    assert {"game": "game mode", "voice": "voice", "mic": "microphone", "silent": "voice"}[why] in entry["reply"]
    assert hud.bus.log[-1]["text"] == entry["reply"] and not brain.show_off.covered
    assert len(voice.lines) == int(why in ("game", "mic")) and PRIVATE not in str(voice.lines)


# ---------- beside what else he does ----------
def test_jobs_and_a_party_leave_the_screen_but_a_recording_keeps_its_sign(room):
    brain, hud, voice, speaker = room
    jobs = [{"id": "a" * 32, "title": PRIVATE, "state": "running"}]
    hud.stage.helpers = SimpleNamespace(visible=True, snapshot=lambda: jobs, company=lambda: [])
    hud.stage.party_mode(True)
    brain.recordings._shown = {"on": True, "label": "REC 00:12", "voice": False}
    page = hud.bus.subscribe()
    pending(page)
    seen = []

    def during():
        seen.append((hud.stage.work(), hud.info()))
        hud.bus.publish("helpers", jobs=jobs)
        hud.bus.publish("recording", **brain.recordings._shown, title=PRIVATE)
    voice.during = during
    main.respond(brain, speaker, "show Omar what you can do", hud.bus)
    assert seen and all(work == [] and info["recording"]["on"] and PRIVATE not in str(info) for work, info in seen)
    sent = pending(page)
    assert any(e["event"] == "recording" and e["label"] == "REC 00:12" for e in sent)
    assert PRIVATE not in str(sent) and not hud.stage.party
    brain.show_off.back(hud.stage)
    assert hud.stage.work() == jobs


def test_a_question_waits_until_the_visitor_has_gone(room, monkeypatch):
    from jarvis import main as jmain

    brain, waits = room[0], []
    brain.show_off.covered = True

    def sleep(seconds):
        waits.append(seconds)
        brain.show_off.covered = len(waits) < 3
    monkeypatch.setattr(jmain.time, "sleep", sleep)
    jmain._after_show(brain)
    assert len(waits) == 3


def test_news_of_a_return_goes_back_where_it_came_from(room):
    brain, hud, voice, speaker = room
    say = main.announcer(brain, speaker, hud.bus)
    brain.show_off.covered = True
    before = list(voice.lines)
    assert say(PRIVATE, here=True, check=lambda: True) is False
    assert voice.lines == before and not brain.show_off._news


def test_his_window_and_wallpaper_still_hear_what_to_do(room):
    _, hud, _, _ = room
    page = hud.bus.subscribe()
    hud.stage.present("ready")
    pending(page)
    hud.bus.publish("wallpaper", screen=1, draw=False)
    hud.bus.publish("window", do="leave", can=True, full=False, title=PRIVATE)
    sent = pending(page)
    assert [e["event"] for e in sent] == ["wallpaper", "window"] and sent[0]["draw"] is False and PRIVATE not in str(sent)
