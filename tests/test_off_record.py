"""A whole request, with an isolated workspace and no speaker, account or real desktop."""
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import live_tasks
import together
from jarvis import main
from jarvis.convlog import ConversationLog
from jarvis.hud import EventBus
from jarvis.off_record import command
from jarvis.past import Past
from jarvis.shared import Once

MARK = "quartzpetal"


@pytest.fixture
def home(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    b.log = ConversationLog(tmp_path / "logs")
    b.log.record = b.record
    b.past = Past(b.log)
    b.deeds.path = tmp_path / "deeds.json"
    b.reminders.now = b.deeds.now = datetime.now
    bus = EventBus()
    b.record.bind(bus)
    voice = live_tasks.Speaker()

    def talk(words, source="typed"):
        before = len(voice.said)
        entry = main.respond(b, voice, words, bus, source)
        assert len(voice.said) > before, entry
        return voice.said[-1]

    yield b, talk, bus
    b.subtitles.close()


def contains(folder, mark=MARK):
    return [str(f.relative_to(folder)) for f in folder.rglob("*") if f.is_file() and
            (mark in f.name.lower() or any(mark.encode(encoding) in f.read_bytes().lower() for encoding in ("utf-8", "utf-16-le")))]


def test_whole_talk(home, tmp_path, monkeypatch):
    b, talk, bus = home
    noticed = []
    b.log.noticed = lambda event, data: noticed.append(data)
    calls = []

    def ask(route, chosen, prompt, **kw):
        calls.append((prompt, kw))
        return SimpleNamespace(text=json.dumps({"answer": "My answer is " + MARK}))

    monkeypatch.setattr(b.services, "ask", ask)
    assert "sent message" in talk("Off the record")
    assert MARK in talk("Tell me a joke about " + MARK, "voice")
    assert len(calls) == 1 and MARK in calls[0][0]
    assert calls[0][1]["no_tools"] and calls[0][1]["sandbox"] == "read-only"
    assert MARK not in talk("Remember that I love " + MARK)
    b.log.error("exchange", ValueError(MARK), text=MARK)
    assert not contains(tmp_path)
    assert "back on the record" in talk("Back on the record")
    talk("What time is it?")
    assert not contains(tmp_path)
    assert MARK not in str((b.history, b.history.earlier(), b.memory.waiting, b._steps_run, bus.log, noticed, b.actions.trace))
    assert b.past._entries(None, None)[-1].text == "What time is it?"
    assert "sent message" not in talk("Off the record")


def test_reminder_survives_and_undo_does_not(home, tmp_path):
    b, talk, _ = home
    talk("Off the record")
    assert MARK in talk("Remind me to bring " + MARK + " in ten minutes").lower()
    assert not Once(b.reminders).read()
    assert MARK not in b.reminders.about()
    assert contains(tmp_path) == ["reminders.json"]
    assert b.deeds.items[-1].private
    assert "record" in talk("Back on the record")
    talk("Undo that")
    assert not b.reminders.items
    assert not contains(tmp_path)


def test_confirm_before_forgetting(home, tmp_path):
    b, talk, bus = home
    talk("What time is it?")
    talk("Remember that I play " + MARK + " every Saturday")
    assert contains(tmp_path)
    assert "1 request" in talk("Don't remember this")
    assert b.actions.awaiting()
    talk("no")
    assert contains(tmp_path)
    assert "1 request" in talk("Forget what I just said")
    said = talk("yes")
    assert "I've forgotten" in said, said
    assert not contains(tmp_path)
    assert [e.text for e in b.past._entries(None, None)] == ["What time is it?"]
    assert MARK not in str((b.history, b.deeds.items, b.memory.waiting, bus.log))


def test_exact_phrases_only():
    assert command("Forget the last ten minutes") == ("forget", 600)
    for said in ("Mute yourself", "guest mode", "Forget that", "Forget last week's notes",
                 "What does off the record mean?", "Send Mum 'back on the record'"):
        assert command(said) is None


@pytest.mark.parametrize("text", together.RECORD_REQUESTS)
def test_only_his_own_requests(home, text):
    b, _, _ = home
    assert together.owner(b, text).startswith("off_record:")


def test_no_model_control(home):
    b, _, _ = home
    assert b.in_known_words("What did the page say?", "Off the record") is None
    assert not b.record.on


def test_hour_restart_and_indicators(home, tmp_path):
    from test_lock import locked
    from jarvis.off_record import ENDED, OffRecord

    b, talk, _ = home
    hud = locked("everything")
    b.record.bind(hud.bus)
    b.phone.record = b.record
    clock = [1]
    b.record.clock = lambda: clock[0]
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    talk("Off the record")
    clock[0] += 3599
    assert not b.record.expire()
    assert "Still off" in talk("Off the record")
    assert hud.lock.scene()["off_record"] and b.phone.picture()["off_record"]
    assert not OffRecord(b).on
    clock[0] += 1
    assert b.record.expire() == ENDED
    assert not b.record.expire()
    assert not hud.lock.scene()["off_record"] and not b.phone.picture()["off_record"]
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_no_words_in_safety_events(home, tmp_path):
    b, talk, bus = home
    talk("Off the record")
    bus.publish("heard", text=MARK)
    b.log.write("guard", heard=MARK, why=MARK)
    b.log.error("crash", ValueError(MARK))
    b.log.write("heard", text=MARK)
    lines = [json.loads(line) for _, _, path in b.log._files() for line in path.read_text().splitlines()]
    assert [e["event"] for e in lines] == ["guard", "crash"]
    assert all(e["private"] for e in lines)
    assert not contains(tmp_path) and MARK not in str(bus.log)


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_each_plan_alone(home, tmp_path, only, monkeypatch):
    from jarvis.services import Services

    b, talk, _ = home
    seen = []

    class StandIn:
        meters = {}

        def __call__(self, prompt, **kw):
            seen.append(("claude", prompt, kw))
            return json.dumps({"answer": MARK})

        def without_tools(self, prompt, **kw):
            seen.append(("chatgpt", prompt, kw))
            return json.dumps({"answer": MARK})

        def research(self, prompt, **kw):
            seen.append(("web", prompt, kw))
            return {"answer": MARK}

    b.services = Services(b.cfg, lambda: StandIn() if only == "chatgpt" else None, StandIn() if only == "claude" else None)
    b.services.chatgpt = only == "chatgpt"
    monkeypatch.setattr(b.services, "_refresh_if_old", lambda: None)
    talk("off the record")
    assert MARK in talk("Explain " + MARK)
    assert MARK in talk("Search the web for " + MARK)
    assert [s for s, _, _ in seen] == [only, "web"]
    assert all("Do not save" in p and MARK in p for _, p, kw in seen)
    assert seen[0][2]["sandbox"] == "read-only" and seen[0][2]["output_schema"]
    assert not contains(tmp_path)


def test_existing_job_and_new_job(home, tmp_path, monkeypatch):
    b, talk, _ = home
    started = []
    ask = "Research how " + MARK + " changes rainfall"

    def research(s):
        if s == ask:
            started.append(s)
            return "Starting it."
    monkeypatch.setattr(b.research, "handle", research)
    talk("off the record")
    assert "needs notes" in talk(ask)
    talk("no")
    assert not started and not contains(tmp_path)
    talk("What time is it?", "schedule")
    assert b.record.on and any("schedule" in path.read_text() for _, _, path in b.log._files())
    assert "needs notes" in talk(ask)
    assert not started
    assert "Starting" in talk("yes")
    assert started == [ask] and b.record.on


def test_whatsapp_still_needs_a_live_yes(home, tmp_path):
    b, talk, _ = home
    (tmp_path / "contacts.md").write_text("- Nella Finch: 0795550123\n")
    talk("off the record")
    said = talk("Send Nella Finch a WhatsApp saying " + MARK)
    assert "Shall I send" in said, said
    assert b.actions.pending and not b.actions.pending.allow and not b.actions.pending.keep
    assert not any(c[0] == "whatsapp" for c in b.actions.pc.calls)
    talk("no")
    assert not b.actions.pending and not contains(tmp_path)
    assert not any(c[0] == "whatsapp" for c in b.actions.pc.calls)


def test_another_request_is_not_permission(home, tmp_path):
    b, talk, _ = home
    talk("Remember that I play " + MARK + " every Saturday")
    assert "Shall I forget" in talk("don't remember this")
    talk("What time is it?")
    assert not b.actions.pending and contains(tmp_path)
    assert b.past._entries(None, None)[-1].text == "What time is it?"


def test_line_ids_survive_restart(home, tmp_path):
    from jarvis.deeds import Deeds

    b, talk, _ = home
    talk("Remember that I play " + MARK + " every Saturday")
    b.deeds = Deeds(b, b.deeds.path)
    b.notes._before = None
    b.notes.put(b.notes._raw() + "- Keep my other note\n")
    assert "1 request" in talk("Don't remember this")
    assert "I've forgotten" in talk("yes")
    assert "Keep my other note" in b.notes._raw() and not contains(tmp_path)


def test_last_ten_minutes_and_recovery_copies(home, tmp_path):
    from jarvis.corrections import Corrections, Correction
    from jarvis.diary import Diary
    from jarvis.habits import Habits
    from jarvis.memory import Memory, Fact
    from jarvis.taste import Tastes, Taste

    b, talk, _ = home
    old = datetime.now() - timedelta(minutes=11)
    b.log.write("exchange", ts=old.isoformat(), text="Kept question", reply="Kept answer")
    b.log.write("exchange", text="Explain " + MARK, reply="All about " + MARK, memory_item=97)
    b.log.write("exchange", text="Add more details", reply="Again " + MARK)
    b.log.write("heard", text=MARK)
    b.log.error("exchange", ValueError(MARK), text="And again " + MARK)
    root = tmp_path / "workspace"
    root.mkdir(exist_ok=True)
    b.memory = Memory(root / ".jarvis_memory.json")
    b.memory.facts = [Fact(MARK, time.time(), item=97), Fact("Old fact", old.timestamp())]
    b.memory.waiting = [{"id": 97, "text": MARK, "day": old.date().isoformat()}]
    b.memory._save()
    copied = root / "before-linking-123"
    copied.mkdir()
    (copied / b.memory.path.name).write_bytes(b.memory.path.read_bytes())
    (root / ".jarvis_memory.json.bad").write_text('{"other":"keep","text":"All about ' + MARK)
    (root / ".jarvis_memory.json.tmp").write_bytes(b.memory.path.read_bytes())
    (root / ".jarvis_habits.unreadable").write_text("Explain " + MARK)
    b.corrections = Corrections(tmp_path / "corrections.json")
    b.corrections.items = [Correction("I'll use " + MARK, "Explain " + MARK, time.time())]
    b.corrections._save()
    b.taste = Tastes(tmp_path / "tastes.json")
    b.taste.items.append(Taste(MARK, "email", time.time()))
    b.taste._save()
    b.habits = Habits(None, tmp_path / "habits.json")
    b.habits._use("ask:" + MARK, datetime.now(), "Explain " + MARK, "ask")
    b.habits._save()
    b.diary = Diary(b, tmp_path / "diary.json")
    b.diary.put(datetime.now().date().isoformat() + "|desk", {"lines": ["All about " + MARK, "Keep this."], "at": datetime.now().isoformat()})
    b.history.append(("Explain " + MARK, "All about " + MARK))
    b.cache.put("Explain " + MARK, "All about " + MARK, "chat", "instant")
    b.phone.said.append(dict(n=1, at=time.time(), text=MARK))
    b.phone.button._voices["test"] = MARK.encode()
    personal = tmp_path / "my-file.txt"
    personal.write_text(MARK)
    assert "3 requests" in talk("Forget the last ten minutes")
    assert "I've forgotten" in (said := talk("yes")), said
    assert contains(tmp_path) == ["my-file.txt"] and personal.read_text() == MARK
    assert "keep" in (root / ".jarvis_memory.json.bad").read_text()
    assert b.memory.facts[0].text == "Old fact" and "Keep this." in str(b.diary.kept)
    assert [e.text for e in b.past._entries(None, None)] == ["Kept question"]
    assert not b.history and not b.phone.button._voices and not b.phone.said


def test_when_the_log_is_off(home, tmp_path):
    from jarvis.convlog import NullLog

    b, talk, _ = home
    b.log = NullLog()
    talk("Remember that I play " + MARK + " every Saturday")
    assert contains(tmp_path)
    assert "1 request" in talk("Don't remember this")
    assert "I've forgotten" in talk("yes")
    assert not contains(tmp_path)


def test_expiry_drops_the_question_and_undo_is_only_in_ram(home, tmp_path):
    from jarvis.deeds import Deeds
    from jarvis.reminders import Reminders

    b, talk, _ = home
    talk("Off the record")
    talk("Set a timer for ten minutes")
    assert b.reminders.items[-1].private
    assert "Shall I send" in talk("Send Mum a WhatsApp saying " + MARK)
    b.record.clock = lambda: b.record.until + 1
    assert b.record.expire()
    assert not b.actions.pending and b.record.question is None
    assert not Deeds(b, b.deeds.path).items
    reloaded = Reminders(b.reminders.path, now=lambda: datetime.now() + timedelta(minutes=11))
    assert reloaded.take_due()[0].kind == "timer"
    assert not contains(tmp_path)


def test_old_identical_request_stays(home, tmp_path):
    b, talk, _ = home
    said = "What time is it?"
    talk(said)
    talk(said)
    assert "1 request" in talk("forget what I just said")
    assert "I've forgotten" in talk("yes")
    assert [e.text for e in b.past._entries(None, None)] == [said]


def test_the_phone_gets_just_its_live_answer(home, tmp_path, monkeypatch):
    b, talk, bus = home
    phone = live_tasks.Speaker()
    replies = []
    phone.send = replies.append
    bus.taps.append(b.phone.tap)
    b.phone.record = b.record
    talk("off the record")
    monkeypatch.setattr(b.services, "ask", lambda *a, **kw: SimpleNamespace(text=json.dumps({"answer": MARK})))
    answer = main._phone_answers(b, phone, bus)
    answer("Tell me a story about " + MARK)
    assert replies[-1]["said"]["private"] and replies[-1]["said"]["text"] == MARK
    assert MARK not in str((b.phone.picture(), bus.log, b.history))
    assert not contains(tmp_path)


def test_forgetting_keeps_the_actual_reminder(home, tmp_path):
    b, talk, _ = home
    talk("Remind me to bring " + MARK + " in ten minutes")
    assert "1 request" in talk("Forget what I just said")
    assert "I've forgotten" in talk("yes")
    assert contains(tmp_path) == ["reminders.json"]
    assert MARK in b.reminders.items[0].what
    assert not b.past._entries(None, None)


def test_linked_computer_gets_deletion_instead_of_words(home, tmp_path):
    from jarvis.shared import NoteLines, Shared

    b, talk, _ = home
    shared = b.shared = Shared(tmp_path / "shared.json", tmp_path / "exchange", syncthing=lambda: None)
    shared.link = {"other": "desk", "folder": "exchange"}
    shared.parts = [NoteLines(b.notes)]
    talk("Remember that I play " + MARK + " every Saturday")
    shared._look_here(time.time())
    shared._save()
    outgoing = shared.folder / (shared.me + ".json")
    assert shared._put(outgoing, {"records": shared.records}) and MARK in outgoing.read_text()
    talk("don't remember this")
    assert "I've forgotten" in talk("yes")
    assert not contains(tmp_path)
    assert any(v["v"] is None for v in json.loads(outgoing.read_text())["records"]["notes"].values())


def test_recovery_paths_beside_the_settings(home, tmp_path):
    from jarvis.pipelines import Pipelines

    b, talk, _ = home
    b.cfg.raw["codex"]["workspace"] = str(tmp_path / "workspace")
    b.pipelines = Pipelines(tmp_path / "pipelines.json", auto_learn=False)
    talk("Remember that I play " + MARK + " every Saturday")
    (tmp_path / "notes.md.new.bak").write_text(b.notes._raw())
    b.log.write("exchange", text="Write a letter", reply="Done.", steps=[{"tool": "email_draft", "text": MARK}])
    (tmp_path / "pipelines.json.bad").write_text(json.dumps({"draft": MARK, "unrelated": "Keep me"}))
    assert "2 requests" in talk("Forget the last ten minutes")
    assert "I've forgotten" in talk("yes")
    assert not contains(tmp_path)
    assert "Keep me" in (tmp_path / "pipelines.json.bad").read_text()


def test_unwritable_store_does_not_claim_success(home, tmp_path, monkeypatch):
    from jarvis.memory import Memory, Fact

    b, talk, _ = home
    b.memory = Memory(tmp_path / ".jarvis_memory.json")
    b.memory.facts = [Fact(MARK, time.time(), item=9)]
    b.memory._save()
    b.log.write("exchange", text="Explain " + MARK, reply="Yes.", memory_item=9)
    monkeypatch.setattr(b.memory, "_save", lambda: None)
    talk("don't remember this")
    assert "couldn't verify" in (said := talk("yes"))
    assert "memory" in said and "I've forgotten" not in said
    assert contains(tmp_path) == [".jarvis_memory.json"]


def test_running_lesson_does_not_record_private_frames(home, tmp_path):
    from test_lessons import make, sound, until

    b, talk, _ = home
    lesson, mic, model = make(tmp_path, hear=lambda audio: "Hello.")
    lesson.private = lambda: b.record.on
    lesson.handle("take notes on this lesson")
    lesson.begin()
    listener = lesson._listener
    talk("Off the record")
    for frame in sound():
        mic.feed(frame)
    assert listener.taken == 0 and lesson.on
    talk("Back on the record")
    for frame in sound(seconds=5):
        mic.feed(frame)
    assert listener.taken > 0
    lesson.stop()
    until(lambda: lesson.jobs[-1]["state"] == "failed")
    assert lesson.jobs[-1]["why"] == "little" and not model.prompts
    assert not list(lesson.words.iterdir())


def test_what_came_later_forgets_too(home):
    """The last message, readback, double-check and plan each keep words of their own."""
    b, talk, _ = home
    m = b.actions.messages
    person = SimpleNamespace(phone="+100", whatsapp="Leto", name="Leto")
    m._gone = [(time.time(), person, MARK, "sent")]
    m._can_redirect = True
    b.what_heard.note(MARK, MARK, [])
    talk("Explain " + MARK)
    talk("Don't remember this")
    assert "I've forgotten" in talk("yes")
    assert MARK not in str(m._gone) and not m._can_redirect and m._went_already(person, MARK)
    assert not m.last_sent("Leto") and not b.what_heard.last and not b.recheck.last


def test_the_quick_box_alone_gets_a_private_answer(home):
    b, _, _ = home
    seen = []
    bus = SimpleNamespace(publish=lambda event, **data: seen.append((event, data)))
    main._say_private(b, live_tasks.Speaker(), bus, MARK, "quick")
    said = [(e, d) for e, d in seen if MARK in str(d)]
    assert [e for e, _ in said] == ["reply"] and said[0][1]["_quick_private"]


def test_a_pdf_password_is_never_asked_about(home, monkeypatch):
    b, talk, _ = home
    talk("Off the record")
    monkeypatch.setattr(b.services, "ask", lambda *a, **kw: pytest.fail("asked"))
    assert "private box" in talk("Unlock this PDF with the password " + MARK)


def test_an_answer_with_a_word_added_keeps_its_time(home):
    """Its time was lost, and "this" was then everything since 1970."""
    from jarvis.corrections import Correction, Corrections

    b, talk, _ = home
    talk("What time is it?")
    b.history[-1] = (b.history[-1][0], b.history[-1][1] + " A tip.")
    assert time.time() - b.history.timed()[-1][0] < 5
    b.corrections = Corrections(None)
    b.corrections.items = [Correction("Captain", "From now on call me Captain", time.time() - 86400 * 30)]
    assert "1 request" in talk("Don't remember this")
    assert "I've forgotten" in talk("yes")
    assert len(b.corrections.items) == 1 and not b.history


def test_this_is_never_something_from_hours_ago(home):
    b, talk, _ = home
    b.log.write("exchange", ts=(datetime.now() - timedelta(hours=5)).isoformat(), text="Old question", reply="Old answer")
    assert "last ten minutes" in talk("Don't remember this")
    assert not b.actions.pending


def test_whose_yes_counts_is_the_same_off_the_record(home, tmp_path):
    b, talk, bus = home
    (tmp_path / "contacts.md").write_text("- Nella Finch: 0795550123\n", encoding="utf-8")
    b.actions.last_moment.seconds = 0
    sent = lambda: [c for c in b.actions.pc.calls if c[0] == "whatsapp"]  # noqa: E731
    talk("Off the record")
    for how in ({"source": "typed", "received": time.monotonic() - 60}, {"source": "voice", "overheard": True}):  # said before he asked, or perhaps by someone else
        assert "Shall I send" in talk("Send Nella Finch a WhatsApp saying " + MARK)
        main.respond(b, live_tasks.Speaker(), "yes", bus, **how)
        assert not sent() and not b.perhaps_not_me and b.actions.received_at is None
    assert "Shall I send" in talk("Send Nella Finch a WhatsApp saying " + MARK)
    talk("yes")
    assert len(sent()) == 1


def test_a_private_timer_can_be_counted_and_cancelled_and_isnt_named(home):
    b, talk, _ = home
    talk("Off the record")
    talk("Set a " + MARK + " timer for ten minutes")
    assert "1 private timer" in (said := talk("what timers do I have")) and MARK not in said
    talk("Back on the record")
    assert "1 private timer" in talk("what timers do I have")
    assert "cancelled" in talk("cancel my private timer") and not b.reminders.items


def test_a_page_keeps_no_private_answer(home):
    from jarvis.phone_outbox import Answer

    b, talk, _ = home
    talk("Off the record")
    kept, secret = Answer("a" * 32), Answer("b" * 32)
    kept.append({"said": {"text": "ok"}})
    secret.append({"said": {"text": MARK, "private": True}})
    kept.finished = secret.finished = time.monotonic()
    b.phone.outbox.answers = {("p", "a"): kept, ("p", "b"): secret}
    talk("Back on the record")
    assert list(b.phone.outbox.answers.values()) == [kept]


def test_forgetting_takes_the_card_and_what_he_asked(home):
    b, talk, _ = home
    b.stage.put_up(title="For you", text=MARK)
    talk("Explain " + MARK)
    talk("Don't remember this")
    assert "I've forgotten" in talk("yes")
    assert MARK not in str((b.stage.card, b.stage.cards, b.stage.request, b.always_allow.request, list(b.always_allow._asks)))


def test_private_requests_never_reach_the_joined_file_or_desktop_handlers(home, tmp_path, monkeypatch):
    b, talk, bus = home
    from jarvis.guide import FEATURES

    def answer(*args, **kw):
        assert kw["no_tools"] and kw["sandbox"] == "read-only"
        return SimpleNamespace(text=json.dumps({"answer": "Private reply " + MARK}))

    monkeypatch.setattr(b.services, "ask", answer)
    keys = {"pdf_stamps", "clip_to_gif", "teleprompter", "word_list", "what_colour", "app_shortcuts", "timeline", "join_tables", "clean_table"}
    examples = [s for f in FEATURES if f.key in keys for s in f.say]
    talk("Off the record")
    before = tuple(b.history)
    for said in examples:
        talk(said)
        assert not b.live_show.on and not b.actions.awaiting(), said
    talk("Back on the record")
    assert tuple(b.history) == before
    assert not b.file_jobs.made and not b.word_list.latest and not b.what_colour.recent
    assert not contains(tmp_path) and MARK not in str((bus.log, b.actions.trace, b.history))
    assert not any(s in str(bus.log) for s in examples)


def test_forgetting_a_turn_also_drops_transient_file_choices(home):
    b, talk, _ = home
    talk("What time is it?")
    b.word_list.latest = ("a list", time.monotonic() + 60, MARK, [], "")
    b.word_list.card = {"text": MARK}
    b.file_jobs.edits.collages.last = MARK
    talk("Don't remember this")
    assert "I've forgotten" in talk("yes")
    assert b.word_list.latest is b.word_list.card is b.file_jobs.edits.collages.last is None


def test_forgetting_needs_an_answer_received_after_its_own_question(home):
    b, talk, _ = home
    talk("What time is it?")
    before = list(b.history)
    late = together.queued_answer(b)
    assert "Shall I forget" in talk("Don't remember this")
    late()
    assert list(b.history) == before and before


def test_forget_only_screen_pictures_in_the_question(home):
    from test_rewind import drawn, live

    b, talk, _ = home
    b.rewind = live(minutes=1)
    talk("What time is it?")
    assert "pictures" in talk("Forget the last ten minutes")
    b.rewind.clock.t += 5
    b.rewind.hour.add(drawn("After the question"), "New", b.rewind.clock())
    assert "I've forgotten" in talk("yes")
    assert [frame.title for frame in b.rewind.hour.now()] == ["New"]


@pytest.mark.parametrize("hours", ["١٠٠٠٠٠٠٠٠٠", "9" * 700])
def test_impossible_forget_interval_leaves_the_history_alone(home, hours):
    b, talk, _ = home
    talk("What time is it?")
    answer = b.record.reply(f"Forget the last {hours} hours")
    assert "shorter" in answer.text and not b.actions.awaiting()
    assert [e.text for e in b.past._entries(None, None)] == ["What time is it?"]


def test_private_error_explains_without_replacing_the_public_reason(home, tmp_path):
    b, talk, bus = home
    b.went_wrong.remember(("login", "", "ChatGPT"))
    talk("Off the record")

    def slow(*args, **kwargs):
        raise TimeoutError(MARK)

    b.services.ask = slow
    said = talk("Tell me a joke about " + MARK)
    assert "too long" in said and "Try" in said and MARK not in said
    b.record.reply = slow
    assert talk("Tell me another joke") == said
    assert b.went_wrong.last == ("login", "", "ChatGPT")
    assert not contains(tmp_path) and MARK not in str(bus.log)


def test_private_undo_has_no_payload_or_redo_and_cannot_reach_past_a_newer_action(home):
    from jarvis.off_record import confidential

    b, talk, _ = home
    talk("Off the record")
    talk("Remind me to bring " + MARK + " in ten minutes")
    assert b.deeds.items[-1].private and b.deeds.items[-1].how is None
    assert MARK not in repr(b.deeds.items)
    with confidential(), b.deeds.request(new=True):
        b.deeds.did(MARK, {"do": "copied", "text": MARK}, tag=MARK, back=MARK, why=MARK, small=True)
    assert MARK not in repr(b.deeds.items) and not b.deeds.items[-1].how
    talk("Back on the record")
    talk("Undo that")
    assert len(b.reminders.items) == 1 and not b.deeds._last_undone
    assert MARK not in str((b.history, b.deeds.about(), b.deeds.tell()))


def test_immediate_private_reminder_undo_never_copies_the_label_into_redo(home):
    b, talk, _ = home
    talk("Off the record")
    talk("Remind me to bring " + MARK + " in ten minutes")
    talk("Back on the record")
    talk("Undo that")
    assert not b.reminders.items and not b.deeds._last_undone
    assert MARK not in repr((b.deeds.items, b.history))


def test_private_page_change_cannot_leave_an_inverse_outside_the_voice_turn(home, tmp_path):
    b, talk, _ = home
    talk("Off the record")
    with b.deeds.page():
        group = b.deeds.did(MARK, {"do": "settings", "was": MARK}, tag=MARK)
    assert not b.deeds.reversible(group) and not b.deeds.receipt(group)
    assert MARK not in repr(b.deeds.items) and not contains(tmp_path)


def test_private_stop_is_not_an_entry_on_the_owners_activity_page(home):
    from jarvis.known import BY_KEY

    b, talk, _ = home
    rows = BY_KEY["deeds"].rows
    before = rows(b.deeds)
    talk("Off the record")
    talk("Remind me to bring " + MARK + " in ten minutes")
    talk("Back on the record")
    assert b.deeds.items[-1].private
    assert rows(b.deeds) == before


def test_private_stop_does_not_appear_on_the_phone_wall(home):
    from jarvis.centre import Centre

    b, talk, _ = home
    centre = Centre(b.stage)
    centre.brain = b
    before = centre.done()
    talk("Off the record")
    talk("Remind me to bring " + MARK + " in ten minutes")
    talk("Back on the record")
    assert centre.done() == before
