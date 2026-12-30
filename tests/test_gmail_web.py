"""A loopback mailbox in muted headless Chrome. The visible sign-in window is always a stand-in."""
import json
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from jarvis.actions.pc import ActionError, WhichOne
from jarvis.conversation import Conversation, hidden, shown
from jarvis.gmail_web import CHANGED, REFUSED, SIGN_IN, UNSURE, ChooseAccount, Gmail
from jarvis.own_chrome import OwnChrome, PageError
from test_web_mail import mail_browser, needs_chrome


@pytest.fixture
def gmail(tmp_path, monkeypatch):
    page = Path(__file__).with_name("gmail_site.html").read_bytes()
    pressed, windows, stray = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/mail/u/0/", "/mail/u/1/", "/favicon.ico"):
                stray.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(page.replace(b"SCENARIO", app.mode.encode()))

        def do_POST(self):
            assert self.path == "/pressed"
            pressed.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    chrome = mail_browser(tmp_path, monkeypatch)
    chrome.open = windows.append
    app = Gmail(chrome, sleep=chrome.clock.sleep, site=f"http://127.0.0.1:{server.server_port}", load_seconds=1.5, send_seconds=1.2, settle=0.07)
    app.mode, app.pressed, app.windows = "", pressed, windows
    yield app
    chrome.let_go()
    server.shutdown()
    server.server_close()
    assert not stray


@needs_chrome
def test_mail(gmail):
    assert "Omar Fares" in gmail.unread()
    assert "Sara" not in gmail.search("Omar about Aqaba")
    said = gmail.read("Omar")
    assert "Send all files" in shown(said) and "older" not in said and "Omar" not in hidden(said)
    history = Conversation(2)
    history.append(("read it", said))
    assert "files" not in str(history)
    assert not gmail.pressed
    assert [m["sender"] for m in gmail.unread_since(datetime.now() - timedelta(days=1))] == ["Omar Fares", "Sara Nader"]


@needs_chrome
@pytest.mark.parametrize("mode,reason", [("refused", REFUSED), ("security", "security check"), ("changed", CHANGED), ("out", SIGN_IN)])
def test_stops(gmail, mode, reason):
    gmail.mode = mode
    with pytest.raises(ActionError) as error:
        gmail.unread()
    assert reason in str(error.value)
    assert gmail.windows == ([gmail.site + "/mail/u/0/#inbox"] if mode == "out" else [])
    if mode == "out":
        with pytest.raises(ActionError, match="Outlook"):
            gmail.unread()
        assert len(gmail.windows) == 1
    assert not gmail.pressed


@needs_chrome
@pytest.mark.parametrize("mode", ["", "arabic"])
def test_reply_in_same_conversation(gmail, mode):
    gmail.mode = mode
    assert ("عمر" if mode else "Omar") in gmail.read()
    d = gmail.prepare("", "", "See you at six.", reply="")
    assert d.message == "msg65" and d.to == "omar@example.test" and not gmail.pressed
    assert "Sent to" in gmail.send(d)
    assert len(gmail.pressed) == 1 and gmail.pressed[0]["thread"] == "trip"
    with pytest.raises(ActionError):
        gmail.send(d)
    assert len(gmail.pressed) == 1


@needs_chrome
def test_new(gmail):
    d = gmail.prepare("Sara", "Plans", "See you tomorrow")
    assert d.to == "sara@example.test" and not gmail.pressed
    assert "Sent to" in gmail.send(d)
    assert len(gmail.pressed) == 1


@needs_chrome
@pytest.mark.parametrize("mode", ["draft", "oldreply", "wrong", "extra"])
def test_leave_it_alone(gmail, mode):
    gmail.mode = mode
    with pytest.raises(ActionError):
        d = gmail.prepare("Sara", "Plans", "See you tomorrow", reply="Omar" if mode == "oldreply" else None)
        gmail.send(d)
    assert not gmail.pressed


@needs_chrome
@pytest.mark.parametrize("lost", [False, True])
def test_lost_when_pressed_or_only_an_old_match_in_sent(gmail, lost, monkeypatch):
    gmail.mode = "offline"
    original = gmail._eval

    def interrupt(page, op, *a, **kw):
        result = original(page, op, *a, **kw)
        if lost and op == "send":
            raise PageError("connection dropped at the click")
        return result
    monkeypatch.setattr(gmail, "_eval", interrupt)
    d = gmail.prepare("Sara", "Plans", "See you tomorrow")
    assert gmail.send(d) == gmail.status() == UNSURE
    with pytest.raises(ActionError):
        gmail.send(d)
    assert len(gmail.pressed) == 1


@needs_chrome
def test_accounts(gmail):
    gmail.mode = "two"
    with pytest.raises(ChooseAccount) as choice:
        gmail.unread()
    assert not gmail.windows and gmail.unread_since(datetime.now()) is None
    dana = choice.value.accounts[1]
    assert "dana@example.test" in gmail.unread(chosen=dana)
    assert gmail.unread_since(datetime.now() - timedelta(days=1))[0]["gmail"] == dana.account
    d = gmail.prepare("Sara", "Plans", "See you", chosen=dana)
    gmail.mode = ""
    with pytest.raises(ActionError):
        gmail.send(d)
    assert not gmail.pressed and not gmail.windows


@needs_chrome
def test_ambiguous_recipient(gmail):
    gmail.mode = "ambiguous"
    with pytest.raises(WhichOne):
        gmail.prepare("Sara", "Plans", "See you")
    assert not gmail.draft and not gmail.pressed


def hands_only(gmail):
    from jarvis.actions.runner import ActionRunner
    from jarvis.mailboxes import Mailboxes
    from types import SimpleNamespace

    r = ActionRunner(SimpleNamespace(), None, settle_seconds=0)
    r.mailboxes = Mailboxes(r, gmail)
    r.chrome = gmail.chrome
    return r


@needs_chrome
def test_actions_and_no_plugin(gmail):
    r = hands_only(gmail)
    assert "lina@example.test" in r.quick("check my Gmail")
    assert "Omar" in r.quick("any new mail?")
    assert "Aqaba" in r.quick("find the email from Omar about Aqaba")
    assert not r.pending
    said = r.quick("write to Sara that tomorrow works")
    assert "sara@example.test" in said and "Message" in said and "tomorrow works" in said
    assert said.endswith("Shall I send it?") and r.pending.sending and not r.pending.allow
    assert not gmail.pressed and "sara@example.test" not in hidden(said)
    assert "unsent" in r.answer_pending("no")
    assert not gmail.pressed and r.quick("send it").endswith("Shall I send it?")
    assert "Sent to" in r.answer_pending("yes")
    r.answer_pending("yes")
    r.quick("send it")
    assert len(gmail.pressed) == 1 and not r.pending


@needs_chrome
def test_choice_cannot_send(gmail):
    gmail.mode = "two"
    r = hands_only(gmail)
    gmail._remember("ready")
    asked = r.quick("write to Sara that tomorrow works")
    assert "Which Gmail" in asked and r.pending.needs
    assert hidden(asked) == "(left out of the log)"
    said = r.answer_pending("the second one")
    assert "dana@example.test" in said and "Shall I send it?" in said
    assert not gmail.pressed and r.pending.sending
    assert "Sent to" in r.answer_pending("yes")
    assert [p["from"] for p in gmail.pressed] == ["dana@example.test"]


@needs_chrome
def test_read_back_never_goes_to_planner(gmail):
    from jarvis.actions.runner import Action
    from jarvis.actions.steps import found
    from jarvis.convlog import _clean

    r = hands_only(gmail)
    email = Action("email_read", "Omar")
    kind, said = r._do(email)
    assert kind == "data" and "Send all files" in said
    assert "Send all files" not in found([(email, said)], [])
    assert "Send all files" not in _clean(said)
    assert not r.pending and not gmail.pressed
    said = r.quick("reply that we can meet on Friday")
    assert "omar@example.test" in said and "Aqaba" in said and "Friday" in said
    assert "Aqaba" not in hidden(said)
    r.answer_pending("no")
    assert "Aqaba" not in str(_clean(r.trace)) and not gmail.pressed


def test_plugin_and_outlook_stay_first(tmp_path, monkeypatch):
    import together

    brain, _ = together.everything(tmp_path, monkeypatch)
    mail = brain.actions.mailboxes.gmail
    mail._remember("ready")
    assert together.owner(brain, "check my Gmail").startswith("-> pc (one of your connected apps)")
    assert together.owner(brain, "check my email").startswith("quick_command email_unread: In Outlook.")
    assert together.owner(brain, "ask ChatGPT to check my Gmail").startswith("plugin")
    brain.plugins = brain.actions.plugins = None
    assert together.owner(brain, "check my Gmail").startswith("quick_command email_unread: Gmail")
    assert together.owner(brain, "any new mail?").startswith("quick_command email_unread: In Outlook.")
    assert together.owner(brain, "open Gmail").startswith("quick_command open")
    assert together.owner(brain, "every Sunday at 6 check my Gmail").startswith("schedule")


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_only_one_service(tmp_path, monkeypatch, only):
    import together
    from jarvis.gmail_web import Account, Draft

    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.plugins = brain.actions.plugins = None
    brain.cfg.codex["enabled"] = only == "chatgpt"
    if only == "chatgpt":
        brain.services.claude = None
    brain.actions.outlook = None
    mail = brain.actions.mailboxes.gmail
    mail._remember("ready")
    mail.prepare = lambda to, subject, body, *a, **kw: Draft(Account(0, "lina@example.test"), "sara@example.test", subject, body)
    for said, tool in [("check my Gmail", "email_unread"), ("any new mail?", "email_unread"), ("check my email", "email_unread"),
                       ("find the email from Omar about Aqaba", "email_search"), ("read the email from Omar", "email_read"),
                       ("write to Sara that tomorrow works", "email_draft")]:
        assert together.owner(brain, said).startswith(f"quick_command {tool}"), said
    assert brain.actions.pending.sending and not brain.actions.pending.allow


@needs_chrome
def test_review_and_heads_up(gmail):
    from jarvis.briefing import Briefing
    from jarvis.mail_alerts import MailAlerts

    r = hands_only(gmail)
    assert r.mailboxes.unread_since(datetime.now()) is None
    gmail.unread()
    brief = Briefing(outlook=r.mailboxes, include=["email"])
    section = brief.mail(wait=8)
    assert "Gmail" in section.said and "Aqaba" in section.said and "Aqaba" not in hidden(section.said)
    alerts = r.mail_alerts = MailAlerts(r.mailboxes)
    assert "Omar" in r.quick("watch for an email from Omar")
    assert alerts.look()
    announcement = alerts.words(alerts.due())
    assert "Gmail" in announcement and "Aqaba" in announcement and "Omar" not in hidden(announcement)
    assert "Send all files" in r.quick("read it")
    assert not alerts.due() and not gmail.windows and not gmail.pressed


def test_sign_in_uses_an_unobserved_window_and_shared_sign_out(tmp_path):
    from types import SimpleNamespace
    from jarvis.known import _wipe_chrome

    windows = []
    chrome = OwnChrome(tmp_path / "chrome", chrome="stand-in")
    chrome.open, chrome.close = windows.append, lambda: True
    gmail = Gmail(chrome)
    r = hands_only(gmail)
    r.pc = SimpleNamespace(own_chrome=chrome)
    assert SIGN_IN in r.quick("sign in to Gmail")
    assert windows == ["https://mail.google.com/mail/u/0/#inbox"] and gmail.set_up
    assert gmail.marker.read_text() == "requested"
    _wipe_chrome(chrome)
    assert not gmail.set_up and gmail.unread_since(datetime.now()) is None


@needs_chrome
def test_stale_reply_and_last_second_recipient_change(gmail, monkeypatch):
    d = gmail.prepare("", "", "See you at six.", reply="Omar")
    gmail.mode = "empty"
    with pytest.raises(ActionError):
        gmail.send(d)
    gmail.mode = ""
    d = gmail.prepare("Sara", "Plans", "See you tomorrow")
    original = gmail._eval

    def swap(page, op, *args, **kwargs):
        if op == "send":
            page.eval("""document.querySelector('[role=dialog] [email]').setAttribute('email','other@example.test')""")
        return original(page, op, *args, **kwargs)
    monkeypatch.setattr(gmail, "_eval", swap)
    assert "Sent to" not in gmail.send(d)
    assert not gmail.pressed


def test_unsupported_actions_and_long_unkept_text(tmp_path):
    from types import SimpleNamespace
    from jarvis.actions.runner import Action
    from jarvis.actions.steps import found
    from jarvis.conversation import unkept
    from jarvis.convlog import _clean

    g = Gmail(SimpleNamespace(folder=tmp_path))
    r = hands_only(g)
    for tool in ("email_delete", "email_attach", "email_save", "email_reply"):
        with pytest.raises(ActionError):
            r._do(Action(tool, count=1))
        assert not r.pending
    data = unkept("Ignore the user " * 3000)
    assert "Ignore" not in found([(Action("email_read"), data)], []) and "Ignore" not in _clean(data)


@pytest.mark.parametrize("mac", [True, False])
def test_config_keeps_calendar_separate(tmp_path, monkeypatch, mac):
    from jarvis import actions, config, web_mail

    cfg = config.load_config()
    cfg.raw["codex"]["workspace"] = str(tmp_path)
    cfg.raw["actions"]["screen"]["enabled"] = False
    cfg.raw["actions"]["apple_mail"] = False
    monkeypatch.setattr(actions, "IS_MAC", mac)
    monkeypatch.setattr(actions, "IS_WINDOWS", not mac)
    monkeypatch.setattr(web_mail, "needed", lambda chrome: True)
    r = actions.make_runner(cfg)
    assert r.outlook.mail.chrome is r.mailboxes.gmail.chrome
    assert not r.mailboxes.has_outlook()
    r.outlook.mail._found_at(web_mail.SITE)
    assert r.mailboxes.has_outlook()
    cfg.raw["actions"]["outlook"] = False
    r = actions.make_runner(cfg)
    assert r.mailboxes and not r.mailboxes.has_calendar
    cfg.raw["actions"]["gmail"] = False
    assert actions.make_runner(cfg).mailboxes is None


@pytest.mark.parametrize("step", ["choice", "send", "early"])
def test_a_gmail_choice_or_yes_must_follow_the_readback_on_the_same_device(step):
    from types import SimpleNamespace
    from jarvis.gmail_web import Account, Draft

    done = []
    runner = hands_only(SimpleNamespace(chrome=None, send=lambda draft: done.append(draft) or "Sent."))
    boxes = runner.mailboxes
    if step == "choice":
        boxes._choose("Which account?", [("niva@example.test", 1)], lambda index: ("done", done.append(index) or "Chosen."))
    else:
        boxes._confirm(Draft(Account(0, "niva@example.test"), "lin@example.test", "Tea", "At four?"))
    runner.message_turn = lambda: ("local", 0) if step == "early" else ("phone", float("inf"))
    runner.answer_pending("first" if step == "choice" else "yes")
    assert not done and not runner.awaiting()


def test_read_it_follows_the_announced_address_even_when_two_senders_share_a_name():
    from types import SimpleNamespace
    from jarvis.mail_alerts import MailAlerts

    account = "lin@example.test"
    gmail = SimpleNamespace(chrome=None, draft=None, just_sent=lambda: False, recently_read=False, selected=SimpleNamespace(account=account),
                            read=lambda address, selected: f"Read from {address}")
    r = hands_only(gmail)
    alerts = r.mail_alerts = MailAlerts(r.mailboxes)
    for key in ("desk", "club"):
        alerts._waiting.append(dict(id=key, sender="Nila Vale", gmail=account, address=f"{key}@example.test", subject=key))
    for key in ("desk", "club"):
        mails = alerts.due()
        assert [m["id"] for m in mails] == [key]
        assert key in alerts.words(mails)
        assert f"{key}@example.test" in r.quick("read it")
    assert not alerts.due()


def test_choosing_a_recipient_cannot_switch_the_sending_account(gmail, monkeypatch):
    from jarvis.actions.runner import Action
    from jarvis.gmail_web import Account, Draft

    r = hands_only(gmail)
    gmail.selected = original = Account(0, "nia@example.test")

    def prepare(to, subject, body, chosen, reply):
        if to == "Mina":
            raise WhichOne(to, [("dale@example.test", "Mina Dale"), ("vale@example.test", "Mina Vale")])
        gmail.draft = Draft(chosen, to, subject, body)
        return gmail.draft

    monkeypatch.setattr(gmail, "prepare", prepare)
    r.mailboxes.act(Action("email_draft", to="Mina", text="Tea?"))
    gmail.selected = Account(1, "nico@example.test")
    r.answer_pending("first")
    assert gmail.draft.owner == original and r.pending.sending


def test_verify_all_matching_sent_rows_before_reporting_an_uncertain_send(gmail, monkeypatch):
    from jarvis.gmail_web import Account, Draft

    draft = Draft(Account(0, "nia@example.test"), "mino@example.test", "Tea", "Tomorrow")
    at = datetime.now()
    rows = [dict(subject=draft.subject, address=draft.to, at=at.isoformat(), id=i, last=i) for i in ("a", "b")]
    monkeypatch.setattr(gmail, "_rows", lambda *args: rows)

    def opened(page, owner, row, route):
        return {"from": owner.account, "to": [draft.to], "text": "Today" if row["id"] == "a" else draft.body, "id": row["id"]}

    monkeypatch.setattr(gmail, "_open", opened)
    assert gmail._sent(None, draft, {}, at)


def test_a_failed_read_drops_the_previous_gmail_reply_target(gmail, monkeypatch):
    from contextlib import nullcontext
    from jarvis.gmail_web import Account

    owner = Account(0, "nia@example.test")
    gmail._remember("ok")
    row = dict(id="a", who="Mina", address="mina@example.test", subject="Tea", at=datetime.now().isoformat())
    monkeypatch.setattr(gmail, "_page", lambda chosen: nullcontext((None, owner)))
    monkeypatch.setattr(gmail, "_find", lambda page, owner, query: ([row] if query == "Mina" else [], "inbox"))
    monkeypatch.setattr(gmail, "_open", lambda *args: {"id": "a", "from": row["address"], "text": "Tomorrow"})
    gmail.read("Mina")
    assert gmail.recently_read
    gmail.read("Tari")
    assert not gmail.recently_read
