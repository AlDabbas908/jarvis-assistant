"""Local requests, a pretend connection and a clock we can advance without waiting."""
import io
import threading
from types import SimpleNamespace

import pytest

from jarvis import main, online, recovery
from jarvis.actions import Action, Plan
from jarvis.actions import outlook as ol
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.conversation import hidden, unkept
from jarvis.offline_later import OfflineLater
from jarvis.services import Services
from test_convlog import Ask, Speaker, brain_with_log
from test_later import Desk
from test_messages import make
from test_outlook import Mail, office  # noqa: F401



def test_hotel_and_one_site_down(monkeypatch):
    replies = []
    urls = []

    def open_page(request, timeout):
        urls.append(request.full_url)
        status, body, redirected = replies.pop(0)
        r = io.BytesIO(body)
        r.status = status
        r.geturl = lambda: "https://hotel.example.com/login" if redirected else request.full_url
        return r

    monkeypatch.setattr(online.urllib.request, "build_opener", lambda handler: SimpleNamespace(open=open_page))
    login = (200, b"<html>Sign in for free Wi-Fi</html>", False)
    replies.extend([login, login, (204, b"", True), (200, b"Microsoft Connect Test extra", False)])
    assert not online.verified()
    assert not online.verified()
    replies.extend([login, (200, b"Microsoft Connect Test", False), (204, b"", False)])
    assert online.verified() and online.verified()
    assert all(url.startswith("https://") for url in urls if "msftconnecttest" not in url)  # Microsoft's has no certificate for its name


def test_only_the_checks_own_page_out_of_reach_is_not_an_outage(monkeypatch):
    s = Services(load_config(), lambda: None, None)
    r, said = recovery.Recovery(s), []
    r.later, s.check_connection = SimpleNamespace(waiting=False), lambda: False
    monkeypatch.setattr(online, "reachable", lambda: True)
    r.poll(said.append, lambda: False, threading.Event())
    assert not s.offline_since and not said
    monkeypatch.setattr(online, "reachable", lambda: False)
    r.poll(said.append, lambda: False, threading.Event())
    assert s.offline_since and "seems to be down" in said[0]


def test_one_outage_and_only_a_sustained_return(monkeypatch):
    s = Services(load_config(), lambda: None, None)
    r = recovery.Recovery(s)
    said, released = [], []
    monkeypatch.setattr(online, "reachable", lambda: False)
    r.later = SimpleNamespace(waiting=True, step=lambda: released.append(t))
    monkeypatch.setattr(recovery, "time", SimpleNamespace(time=lambda: 10000 + t, monotonic=lambda: t))
    for t, there in enumerate([False, True, False, True, True, False, True, False, True, True, True]):
        s.check_connection = lambda: there
        r.poll(said.append, lambda: False, threading.Event(), look=1)
    assert released == [10] and not s.offline_since
    assert len(said) == 2 and "internet seems to be down" in said[0] and "internet is back" in said[1]


CONTACT = "- Rima Nassar: 079 555 0112\n"
SAVE = "Do it when the internet is back"
LIST = "What are you keeping for later?"


def start(d):
    b = d.brain
    q = OfflineLater(b, d.folder / "offline.json", now=lambda: d.t.timestamp())
    q.tell, q.do = d.said.append, d.done.append
    d.q = b.offline_later = b.recovery.later = b.actions.offline_later = q
    d.runner.pending = None
    return q


def keep(d, words):
    d.brain.services.offline_since = d.t.timestamp()
    assert "keep" in d.q.failed(words, d.t.timestamp(), True)
    return d.tell(SAVE)


def back(d):
    d.brain.services.offline_since = 0
    d.q.step()


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.online.reachable", lambda: False)
    d = Desk(tmp_path, known=CONTACT)
    d.done = []
    start(d)
    d.brain.services.offline_since = d.t.timestamp()
    return d


@pytest.mark.parametrize("service", ["Claude", "ChatGPT"])
def test_failure_is_offered_but_never_kept_by_itself(tmp_path, monkeypatch, service):
    monkeypatch.setattr(online, "reachable", lambda: False)
    ask, speaker = Ask(CodexError("No connection", "offline")), Speaker()
    b, log = brain_with_log(tmp_path, ask=ask, actions=make(tmp_path))
    if service == "Claude":
        ask.meters, ask.read_usage = {}, lambda: []
        b.services.chatgpt, b.services.claude = False, ask
    q = b.offline_later
    first = "Tell me something about the history of Rome in detail"
    main.respond(b, speaker, first)
    assert "do it when the internet is back" in speaker.said[-1] and not q.waiting
    main.respond(b, speaker, first)
    assert sum("seems to be down" in line for line in speaker.said) == 1
    main.respond(b, speaker, SAVE)
    assert [i.text for i in q.items] == [first] and not b.failed
    monkeypatch.setattr(online, "reachable", lambda: True)
    ask.answer = "It grew from a settlement."
    q.do = lambda text: main.respond(b, speaker, text, source="offline")
    b.services.offline_since = 0
    q.step()
    q.step()
    assert not q.waiting and speaker.said.count(ask.answer) == 1 and b.services.answered == service


def test_kept_in_order_once_across_restart_and_two_days(desk):
    d = desk
    words = "Explain a prism in three sentences, please."
    keep(d, words)
    assert "already" in keep(d, words)
    keep(d, "What's the weather tonight?")
    keep(d, "Explain why leaves change colour")
    start(d)
    assert d.q.items[0].at == d.t.timestamp()
    d.off(days=2)
    for _ in range(4):
        back(d)
    assert d.done == [words, "Explain why leaves change colour"]
    assert len(d.said) == 1 and "tonight" in d.said[0] and "passed" in d.said[0]
    assert not start(d).waiting


def test_list_is_private_and_forgetting_needs_yes(desk):
    d = desk
    keep(d, "Describe a quartz crystal")
    keep(d, "Describe a ruby")
    shown = d.tell(LIST)
    assert "ruby" in shown and "ruby" not in hidden(shown) and "ruby" not in str(list(d.brain.history))
    assert "ruby" in d.tell("forget that one")
    d.tell("no")
    assert len(d.q.items) == 2
    d.tell(LIST)
    assert "quartz" in d.tell("forget the first one")
    d.tell("yes")
    assert [i.text for i in start(d).items] == ["Describe a ruby"]
    back(d)
    assert d.done == ["Describe a ruby"]


@pytest.mark.parametrize("words", ["Send a note to Rima", "Buy a tent", "Delete the old draft", "Submit the project",
                                    "Remind me in ten minutes to check the weather"])
def test_reread_and_wait_for_live_yes(desk, words):
    d = desk
    keep(d, words)
    d.off(minutes=12 if "minutes" in words else 61)
    back(d)
    assert not d.done and d.runner.awaiting() and words in d.said[-1]
    d.q.step()
    assert len(d.said) == 1
    d.tell("yes")
    back(d)
    assert d.done == [words]


def message(d, words="Practice starts soon"):
    assert d.tell("Message Rima on WhatsApp that " + words).endswith("Shall I send it?")
    assert "once" in d.tell("yes")
    assert not d.sent


def test_an_edit_offline_requires_a_new_readback_and_a_new_yes(desk):
    d = desk
    d.tell("Message Rima on WhatsApp that practice starts soon")
    first = d.runner.pending
    assert d.q.accepts(first)
    original = first.answer
    first.answer = lambda words: None
    assert not d.q.accepts(first)
    first.answer = original
    revised = d.tell("Change the text to meet at the gate")
    assert "Meet at the gate" in revised and revised.endswith("Shall I send it?")
    assert d.runner.pending is not first and not d.q.waiting and not d.sent
    assert "once" in d.tell("yes") and not d.sent
    back(d)
    assert d.sent == [("962795550112", "Meet at the gate")]


def test_the_yes_is_for_those_words_and_that_number_only(desk):
    d = desk
    message(d)
    start(d)
    (d.folder / "contacts.md").write_text("- Rima Nassar: 079 555 0199\n", encoding="utf-8")
    d.off(minutes=59)
    back(d)
    back(d)
    assert d.sent == [("962795550112", "Practice starts soon")] and not d.runner.awaiting()
    assert not start(d).waiting


@pytest.mark.parametrize("words,minutes", [("Practice starts soon", 61), ("Practice is tonight", 2 * 1440), ("Be here in ten minutes", 12)])
def test_the_message_is_read_back_when_the_yes_is_old_or_the_words_are(desk, words, minutes):
    d = desk
    message(d, words)
    d.off(minutes=minutes)
    start(d)
    back(d)
    assert d.runner.awaiting() and not d.sent and words in d.said[-1] and "Rima Nassar" in d.said[-1]
    d.tell("yes")
    back(d)
    assert d.sent == [("962795550112", words)]


def test_a_no_after_two_days_means_never(desk):
    d = desk
    message(d)
    d.off(days=2)
    back(d)
    d.tell("no")
    back(d)
    assert not d.sent and not start(d).waiting


def test_an_uncertain_send_and_a_crash_both_prevent_a_second_attempt(desk):
    d = desk
    message(d)

    def maybe(phone, words):
        d.wa.sent.append((phone, words))
        raise OSError("lost the response")
    d.wa.send = maybe
    back(d)
    assert len(d.sent) == 1 and "can't tell" in d.said[-1]
    start(d)
    back(d)
    assert len(d.sent) == 1
    keep(d, "Buy a tent")
    assert d.q.marks.take(d.q.items[0].id)
    start(d)
    back(d)
    assert not d.done and "check" in d.said[-1]


def test_an_edited_snapshot_cannot_inherit_permission(desk):
    d = desk
    message(d)
    file = d.q.path
    file.write_text(file.read_text(encoding="utf-8").replace("Practice", "Meeting"), encoding="utf-8")
    assert start(d).unreadable
    back(d)
    assert not d.sent


def test_send_it_at_six_is_still_later(desk):
    d = desk
    d.tell("Message Rima on WhatsApp that practice is on")
    assert "at 6 PM" in d.tell("send it at 6")
    assert d.later.items and not d.q.waiting and not d.sent


@pytest.mark.parametrize("changed", [False, True])
def test_outlook_draft_is_checked_again_before_sending(desk, office, changed, monkeypatch):
    monkeypatch.setattr(Mail, "Attachments", SimpleNamespace(Count=0), raising=False)
    d = desk
    d.runner.outlook = ol.Outlook()
    d.runner.outlook.sent_check_seconds = 0.02
    question = d.runner.run(Plan(actions=[Action("email_draft", to="Rima Nassar", subject="Practice", text="See you soon")]))
    assert "Shall I send it" in question
    assert "once" in d.tell("yes")
    start(d)
    if changed:
        office.folders[ol.DRAFTS].mails[-1].Body = "Another body"
    back(d)
    assert len(office.folders[ol.SENT].mails) == int(not changed)


def test_no_stored_answers_secrets_or_somebody_elses_words(desk):
    d = desk
    for text in ("yes", "send it", "my password is expensive", unkept("Buy a tent")):
        d.q.failed(text, d.t.timestamp(), True)
        assert not d.q.offer
    d.q.failed("Send a message to Rima", d.t.timestamp(), False)
    assert not d.q.offer
    assert "no failed request" in d.tell(SAVE)


def test_local_features_and_neighbours_when_offline(tmp_path, monkeypatch):
    from together import everything, owner

    b, did = everything(tmp_path, monkeypatch)
    b.services.offline_since = 1
    b.dictation.can_hear = True
    answer = owner(b, "What still works?")
    for part in ("timers", "reminders", "music files", "opening", "files", "notes", "dictation"):
        assert part in answer
    b.dictation.can_hear = False
    assert "dictation" not in owner(b, "What still works?")
    for words, feature in (("Set a timer for ten minutes", "reminder"), ("Note this down: bring milk", "my_note"),
                           ("Open Spotify", "quick_command"), ("What's waiting to go?", "send_later"),
                           ("Save this for later", "explain_later"), ("What are you keeping for later?", "offline_later")):
        assert owner(b, words).startswith(feature), words


def test_a_browser_search_waits_but_a_timer_does_not(tmp_path, monkeypatch):
    from together import everything, without_internet

    b, did = everything(tmp_path, monkeypatch)
    without_internet(b)
    speaker = Speaker()
    search = "Search the web for coffee beans"
    main.respond(b, speaker, search)
    assert b.offline_later.offer.text == search and not did.opened
    main.respond(b, speaker, SAVE)
    main.respond(b, speaker, "Set a timer for five minutes")
    assert len(b.offline_later.items) == 1 and speaker.said[-1] == "5 minutes, starting now."


def test_a_single_service_failing_is_not_an_outage(tmp_path):
    ask = Ask(CodexError("no answer", "down"))
    b, _ = brain_with_log(tmp_path, ask=ask, actions=make(tmp_path))
    speaker = Speaker()
    main.respond(b, speaker, "Tell me something about the history of Rome in detail")
    assert not b.services.offline_since and not b.offline_later.offer
    assert "isn't answering" in speaker.said[-1]


def test_a_fresh_yes_to_a_request_does_not_answer_the_actual_send_question(desk):
    d = desk
    keep(d, "Message Rima on WhatsApp that practice is on")
    d.off(days=2)
    d.q.do = d.tell
    back(d)
    d.tell("yes")
    back(d)
    assert d.runner.awaiting() and d.runner.pending.sending and not d.sent
    assert "Rima" in d.runner.pending.question and "Practice is on" in d.runner.pending.question
    d.tell("no")
    assert not d.sent


def test_control_words_in_a_note_or_a_message_stay_there(tmp_path, monkeypatch):
    from together import everything, owner

    b, _ = everything(tmp_path, monkeypatch)
    assert owner(b, "Note this down: do it when the internet is back").startswith("my_note")
    assert "offline_later" not in owner(b, "Message Rima on WhatsApp that what still works?")
    assert "offline_later" not in owner(b, "What still works in my program?")


def test_mac_web_draft_keeps_the_address_and_no_reply_is_replanned(desk):
    from jarvis.mac.calendar import MacCalendar
    from jarvis.web_mail import WebMail

    d, sent = desk, []
    mail = WebMail(SimpleNamespace(chrome="stand-in"))
    mail._address = lambda name: ("rima@example.com", name)
    mail.send_kept = lambda data: sent.append(data) or "sent"
    d.runner.outlook = MacCalendar(store=object(), mail=mail)
    try:
        question = d.runner.run(Plan(actions=[Action("email_draft", to="Rima Nassar", subject="Practice", text="See you soon")]))
        assert "Shall I send it" in question
        assert "once" in d.tell("yes")
        start(d)
        back(d)
        assert len(sent) == 1 and sent[0]["people"] == [["rima@example.com", "Rima Nassar"]]
        # The email writer punctuates a sign-off before reading it back.
        assert sent[0]["body"] == "See you soon," and sent[0]["body"] in question and sent[0]["offline"]
    finally:
        d.runner.outlook._pool.shutdown()


def test_an_unheard_question_never_leaves_a_yes_waiting(desk, monkeypatch):
    d, b = desk, desk.brain
    sent = []
    monkeypatch.setattr(b.recovery, "run", lambda *a: None)
    monkeypatch.setattr(main, "_bad_moment", lambda *a: False)
    monkeypatch.setattr(main, "_offered", threading.Event())
    monkeypatch.setattr(main, "_shutdown", threading.Event())

    def announce(line, check=None, **kw):
        if sent and check():
            sent.append(line)
            return True  # the checked announcement was delivered
        return False
    main._watch_internet(b, Speaker(), main.NullBus(), announce)
    keep(d, "Delete the empty folder")
    back(d)
    assert not d.runner.awaiting() and d.q.waiting
    sent.append("the user is here")
    back(d)
    assert d.runner.awaiting() and "Delete the empty folder" in sent[-1]
    d.tell("no")
    assert not start(d).waiting


def test_a_damaged_queue_can_be_forgotten(desk):
    d = desk
    d.q.path.write_text("[", encoding="utf-8")
    assert start(d).unreadable
    assert "couldn't read" in d.tell(LIST)
    assert d.brain.known.delete("offline_later")["ok"]
    assert not start(d).unreadable


def test_nothing_runs_if_the_receipt_cannot_be_written(desk, monkeypatch):
    d = desk
    message(d)

    def full(key):
        raise OSError("full")
    monkeypatch.setattr(d.q.marks, "take", full)
    with pytest.raises(OSError):
        back(d)
    assert not d.sent and start(d).waiting
    back(d)
    assert len(d.sent) == 1


def test_away_only_an_exact_fresh_message_can_go_and_the_receipt_waits(desk):
    d = desk
    message(d)
    keep(d, "Buy a tent")
    d.q.free, d.q.can_send = lambda: False, lambda: True
    back(d)
    back(d)
    assert len(d.sent) == 1 and not d.said and not d.done and not d.runner.awaiting()
    d.later.step()
    assert "has gone" in d.said[-1]
    d.q.free = lambda: True
    back(d)
    assert "Buy a tent" in d.said[-1] and d.runner.awaiting()


def test_tonight_is_still_relevant_on_the_same_afternoon(desk):
    keep(desk, "Will it rain tonight?")
    desk.off(minutes=75)
    back(desk)
    assert desk.done == ["Will it rain tonight?"]


@pytest.mark.parametrize("other", ["phone", "linked", "unsure", "locked", "earlier"])
def test_a_reconnected_send_needs_a_fresh_answer_at_this_computer(desk, other, monkeypatch):
    d = desk
    message(d)
    d.off(hours=2)
    back(d)
    assert d.runner.awaiting() and not d.sent
    with monkeypatch.context() as m:
        if other == "phone":
            m.setattr(d.brain, "away_speaker", SimpleNamespace(message_turn=("phone", float("inf"))))
        elif other == "linked":
            m.setattr(d.runner.last_moment, "source", "computer")
        elif other == "unsure":
            m.setattr(d.brain, "perhaps_not_me", True)
        elif other == "locked":
            m.setattr(d.runner, "_locked", lambda: True)
        else:
            m.setattr(d.runner, "received_at", 0)
        d.runner.answer_pending("yes")
    back(d)
    assert not d.sent and d.q.waiting


def test_interrupted_readback_does_not_authorize_the_next_yes(desk, monkeypatch):
    d = desk
    monkeypatch.setattr(d.brain.recovery, "run", lambda *args: None)
    monkeypatch.setattr(main, "_bad_moment", lambda *args: False)
    monkeypatch.setattr(main, "_shutdown", threading.Event())
    speaker = Speaker()
    speaker.last_interrupted = True
    heard = []

    def announce(text, check, **options):
        assert check()
        heard.append(text)
        return True

    main._watch_internet(d.brain, speaker, main.NullBus(), announce)
    message(d)
    d.off(hours=2)
    back(d)
    assert heard and not d.runner.awaiting()
    d.runner.answer_pending("yes")
    back(d)
    assert not d.sent and d.q.waiting


@pytest.mark.parametrize("away", ["linked", "locked", "standing in"])
def test_offline_list_is_private_at_this_computer(desk, away, monkeypatch):
    keep(desk, "Explain the tides")
    start(desk)  # reload the saved queue without a recent selection
    b = desk.brain
    if away == "linked":
        b.actions.last_moment.source = "computer"
    elif away == "locked":
        monkeypatch.setattr(b.actions, "_locked", lambda: True)
    else:
        monkeypatch.setattr(b.always_allow, "standing_in", "list my requests")
    reply = b.instant(LIST)
    assert not reply or "Explain the tides" not in reply.text
    assert not desk.q._recent and desk.q.waiting


@pytest.mark.parametrize("early", [True, False])
def test_only_a_yes_typed_after_reconnection_may_approve_the_readback(desk, early, monkeypatch):
    message(desk)
    desk.off(hours=2)
    if not early:
        back(desk)
    # Pause the HUD worker with the real queue populated.
    hud = SimpleNamespace(bus=main.NullBus(), requests=SimpleNamespace(get=iter(["yes"]).__next__))
    queued = []
    voice = Speaker()
    with monkeypatch.context() as m:
        m.setattr(main.threading, "Thread", lambda target, args, daemon: SimpleNamespace(start=lambda: queued.append(args[0])))
        with pytest.raises(StopIteration):
            main._serve_typed_requests(hud, desk.brain, voice)
    if early:
        back(desk)
    assert desk.runner.awaiting()
    work = SimpleNamespace(get=iter([queued[0].get_nowait()]).__next__)
    with pytest.raises(StopIteration):
        main._answer_typed(work, hud, desk.brain, voice)
    back(desk)
    assert bool(desk.sent) is not early and desk.q.waiting == early


@pytest.mark.parametrize("answer", ["send the message", "yes, send the message", "send it"])
def test_ordinary_words_answer_the_readback_once_back(desk, answer):
    d = desk
    message(d)
    d.off(hours=2)
    back(d)
    assert d.runner.awaiting() and not d.sent
    d.tell(answer)
    back(d), back(d)
    assert len(d.sent) == 1 and not d.q.waiting and not d.runner.awaiting()


def test_a_message_changed_at_the_readback_is_not_kept_as_well(desk):
    d = desk
    message(d)
    d.off(hours=2)
    back(d)
    d.runner.answer_pending("send it to Sara instead")
    assert not d.runner.awaiting() and not d.q.waiting and not d.sent
