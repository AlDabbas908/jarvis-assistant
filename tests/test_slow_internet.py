"""What Jarvis actually asks over a slow link, including where a second try could do harm."""
import time
import urllib.error
import urllib.request
from datetime import date

import pytest

import cafe
from jarvis import (app_catalogue, heavens, leaving, lyrics, minecraft_files, mod_sites, new_pc, news, online,
                    page_look, pictures, planes, scam_facts, scoreboard, slow_internet as slow, weather)

board = scoreboard._fetch  # conftest blocks the real scoreboard
really_slow = online.slow  # and the real check of the connection


@pytest.fixture
def line(request, monkeypatch):
    server = cafe.Cafe()
    try:
        server.line(monkeypatch, request.param)
        monkeypatch.setattr(online, "slow", lambda seconds=2.0: request.param in ("slow", "stall", "dns"))
        monkeypatch.setattr(urllib.request, "urlopen", server.open)
        monkeypatch.setattr(urllib.request, "build_opener", lambda *args: server)
        yield server
    finally:
        server.close()


@pytest.fixture
def heard(line):
    lines = []
    with slow.exchange({}, lines.append) as turn:
        turn.after = 0.05 if line.mode in ("slow", "stall", "dns") else 3
        turn.limit = 0.8
        yield lines


READS = {
    "weather": lambda url: weather._get_json(url),
    "traffic": lambda url: leaving._get_json(url, {}),
    "flights": planes._fetch,
    "sky": heavens._fetch,
    "headlines": news._get,
    "lyrics": lambda url: lyrics._ask("get"),
    "scores": lambda url: board(date(2030, 1, 1)),
    "site record": lambda url: scam_facts._get(url, "application/json"),
    "page": lambda url: page_look.Looker()._get(url, lambda _: None),
    "picture": pictures.fetch,
    "game": lambda url: minecraft_files._json(minecraft_files.VERSIONS),
    "mod": lambda url: mod_sites.fetch("https://api.modrinth.com/v2/search"),
    "store": lambda url: app_catalogue._ask_store("Sketch"),
    "app": lambda url: new_pc._store_name("test"),
}


@pytest.mark.parametrize("line", cafe.MODES + ("short",), indirect=True)
@pytest.mark.parametrize("site", READS)
def test_lookups(line, site, heard, monkeypatch):
    if site == "app":
        line.data = b'{"Data":{"PackageIdentifier":"test","Versions":[{"DefaultLocale":{"PackageName":"Clear"}}]}}'
    monkeypatch.setattr(pictures, "public", lambda url: url)
    monkeypatch.setattr(mod_sites, "_open", line)
    start = time.monotonic()
    try:
        got = READS[site](line.url)
    except (OSError, page_look.Trouble, minecraft_files.Trouble):
        got = None
    assert time.monotonic() - start < 2
    assert bool(got) == (line.mode in ("slow", "drop"))
    assert line.names == (1 if line.mode in ("slow", "login") else 2)
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "stall", "dns") else [])
    if not got:
        assert slow.failure() == (slow.SIGN_IN if line.mode == "login" else slow.FAILED)


@pytest.mark.parametrize("line", ["drop"], indirect=True)
def test_no_retry_of_a_post(line, heard):
    with pytest.raises(OSError):
        slow.fetch(urllib.request.Request(line.url, b"draft"), 2, 100)
    assert line.names == 1


@pytest.mark.parametrize("code", [401, 403, 404, 429, 503])
def test_no_retry_of_a_refusal_or_a_retry_after(code):
    calls = []
    def read():
        calls.append(1)
        raise urllib.error.HTTPError("", code, "", {"Retry-After": "60"}, None)
    with pytest.raises(urllib.error.HTTPError):
        slow.lookup(read)
    assert calls == [1]


@pytest.mark.parametrize("line", cafe.MODES, indirect=True)
@pytest.mark.parametrize("provider", ["ChatGPT", "Claude"])
@pytest.mark.parametrize("web", [False, True])
def test_one_plan_and_its_web_connection(line, provider, web, heard, monkeypatch, tmp_path):
    """The actual CLI collectors. The stand-in feeds the same events a CLI would."""
    import queue
    import threading
    from types import SimpleNamespace

    import test_one_plan
    from jarvis import main
    from jarvis.claude_backend import ClaudeCode, ClaudeError
    from jarvis.codex_backend import CodexError, Patience
    from jarvis.codex_server import AppServer

    monkeypatch.setattr(Patience, "LOOK", 0.05)
    monkeypatch.setattr(Patience, "BEGIN", {"low": 0.5, "medium": 0.5})
    stopped = []

    class Plan:
        meters = {}

        def __call__(self, prompt, *, model, **kw):
            box = queue.Queue()

            def receive():
                try:
                    raw = line.read()
                    why = raw.decode() if raw.startswith(b"<") else ""
                except OSError:
                    why = "connection reset"
                if provider == "Claude":
                    box.put(dict(type="result", result=why or "Clear", is_error=bool(why)))
                else:
                    if not why:
                        box.put(dict(method="item/completed", params=dict(item=dict(type="agentMessage", text="Clear"))))
                    turn = dict(status="failed" if why else "completed", error=dict(message=why))
                    box.put(dict(method="turn/completed", params=dict(turn=turn)))
            threading.Thread(target=receive, daemon=True).start()
            if provider == "Claude":
                process = SimpleNamespace(send=lambda *a: None, lines=box)
                return ClaudeCode(workdir=tmp_path)._collect(process, prompt, model, 2, patience=Patience(ClaudeError, provider))["result"]
            server = SimpleNamespace(_interrupt=lambda *a: stopped.append(True))
            return AppServer._collect(server, box, "thread", "turn", model, 2, None, Patience(CodexError, provider))

        def research(self, *a, **kw):
            return {"answer": self(*a, **kw)}

    s = test_one_plan.made(**{"claude" if provider == "Claude" else "codex": Plan()})
    route = s.cfg.routes["chat"]
    try:
        answer = test_one_plan.look(s)["answer"] if web else s.ask(route, s.options(route)[provider], "sky", sandbox="read-only").text
    except CodexError as e:
        assert line.mode in ("stall", "dns", "login")
        assert "strangers" not in str(e)
        assert e.kind == ("portal" if line.mode == "login" else "down")
        assert main.spoken_error(e, "sir").count(".") == 1
        if provider == "ChatGPT" and line.mode != "login":
            assert len(stopped) == 2
    else:
        assert answer == "Clear" and line.mode in ("slow", "drop")
    assert line.names == (1 if line.mode in ("slow", "login") else 2)
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "dns", "stall") else [])


@pytest.mark.parametrize("line", cafe.MODES, indirect=True)
@pytest.mark.parametrize("service", ["Outlook", "Calendar", "Mac Calendar"])
def test_desktop_mail_and_calendar(line, service, heard):
    from concurrent.futures import ThreadPoolExecutor
    from jarvis.actions.outlook import Outlook
    from jarvis.actions.pc import ActionError
    from jarvis.mac.calendar import MacCalendar

    def read(*a):
        data = line.read()
        slow.check_page(data)
        return "Clear"

    if service == "Mac Calendar":
        mail = MacCalendar(timeout=0.5, store=object())
    else:
        mail = Outlook(timeout=0.5)
        mail._pool = ThreadPoolExecutor(1)
    mail._calendar = mail._unread = read
    try:
        if line.mode in ("slow", "drop"):
            assert (mail.unread() if service == "Outlook" else mail.calendar()) == "Clear"
        else:
            with pytest.raises(ActionError, match="answering|connection|sign in"):
                mail.unread() if service == "Outlook" else mail.calendar()
    finally:
        line.release.set()
        mail._pool.shutdown()
    assert line.names == (2 if line.mode == "drop" else 1)
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "dns", "stall") else [])


@pytest.mark.parametrize("line", cafe.MODES, indirect=True)
def test_spotify_album_cover(line, heard, monkeypatch):
    from types import SimpleNamespace
    from jarvis.mac import cover

    class Connection:
        def __init__(self, host, timeout):
            assert host == "i.scdn.co"

        def request(self, method, path):
            assert method == "GET"

        def getresponse(self):
            self.reply = line.open()
            return self.reply

        def close(self):
            if hasattr(self, "reply"):
                self.reply.close()

    line.data = b"\x89PNG" + b"x" * 200
    monkeypatch.setattr(cover, "HTTPSConnection", Connection)
    monkeypatch.setattr(cover, "osa", lambda *a, **k: "https://i.scdn.co/image/" + "a" * 40)
    got = cover.cover(SimpleNamespace(app="Spotify", title="April Sun"))
    assert got == (line.data if line.mode in ("slow", "drop") else b"")
    assert line.names == (1 if line.mode in ("slow", "login") else 2)
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "dns", "stall") else [])


@pytest.mark.parametrize("line", cafe.MODES, indirect=True)
@pytest.mark.parametrize("app", ["WhatsApp", "Gmail", "Outlook web"])
def test_loading_the_inbox(line, app, heard, tmp_path):
    """Chrome runs separately. A stalled browser gets no more than the remaining time."""
    import threading
    from concurrent.futures import Future
    from contextlib import contextmanager
    from jarvis import gmail_web, own_chrome, web_mail, whatsapp
    from jarvis.actions.pc import ActionError

    class Browser:
        folder = tmp_path
        kept = False

        @contextmanager
        def page(self, **kw):
            yield self

        def call(self, *args, **kw):
            pass

        def go(self, url):
            result = Future()

            def navigate():
                try:
                    result.set_result(line.read())
                except OSError as e:
                    result.set_exception(e)
            threading.Thread(target=navigate, daemon=True).start()
            data = result.result(slow.remaining(0.45))
            if slow.login_page(data):
                raise own_chrome.ChromeError(slow.SIGN_IN)

    chrome = Browser()
    if app == "WhatsApp":
        client = whatsapp.WhatsApp(chrome)
        client._chats = lambda page: None
        client._leave = lambda page: False
        read = client.check
    elif app == "Gmail":
        client = gmail_web.Gmail(chrome)
        client._wait = lambda *a: {"account": "wren@example.test", "index": 0}

        def read():
            with client._page(gmail_web.Account(0, "wren@example.test")):
                pass
    else:
        client = web_mail.WebMail(chrome)
        client._ready = lambda page: None

        def read():
            with client._page():
                pass

    with slow.application(1):
        if line.mode in ("slow", "drop"):
            read()
        else:
            with pytest.raises((ActionError, own_chrome.ChromeError), match="sign in|too slow"):
                read()
    assert line.names == (1 if line.mode in ("slow", "login") else 2)
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "stall", "dns") else [])


@pytest.mark.parametrize("line", cafe.MODES, indirect=True)
def test_updater_check_only(line, heard, tmp_path):
    """No checkout, update or change to the updater. Git gets the café as its remote."""
    import subprocess
    import threading
    from concurrent.futures import Future
    from jarvis.actions.runner import Action, ActionRunner
    from jarvis.updates import Updates

    runner = ActionRunner(None, None)
    updates = runner.updates = Updates(tmp_path, url=line.url)
    updates._ready = lambda: None

    def run(*args, timeout=60):
        if args[0] == "fetch":
            assert timeout == 90 and line.url in args
            result = Future()

            def git():
                try:
                    result.set_result(line.read() == cafe.GOOD)
                except OSError:
                    result.set_result(False)
            threading.Thread(target=git, daemon=True).start()
            try:
                ok = result.result(timeout / 180)
            except TimeoutError:
                raise subprocess.TimeoutExpired("fetch", timeout) from None
            return subprocess.CompletedProcess(args, int(not ok), b"", b"")
        assert args[0] in ("rev-parse", "show")
        return subprocess.CompletedProcess(args, 0, b"1234", b"")

    updates._run = run
    runner.heard = "Is there an update?"
    kind, said = runner._own_version(Action("own_version", "check"))
    assert kind == "data" and updates.job is None
    assert ("up to date" in said) == (line.mode == "slow")
    assert "strangers" not in said and line.names == 1
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "stall", "dns") else [])


@pytest.mark.parametrize("line", ["drop", "stall"], indirect=True)
def test_whatsapp_lost_acknowledgement_is_a_question_not_a_resend(line, heard, tmp_path):
    import test_messages

    runner = test_messages.make(tmp_path, known="- Wren Moss: 079 555 0168\n")
    app = runner.messages.whatsapp
    attempts = []

    def send(phone, words):
        attempts.append((phone, words))
        try:
            with line.open(timeout=0.4) as result:
                result.read()
        except OSError:
            return ""
        return "sent"
    app.send = send
    assert "Shall I send" in test_messages.say(runner, "whatsapp", "Wren")
    assert not attempts
    said = runner.answer_pending("yes")
    assert "not sure" in said and said.endswith("?")
    assert runner.pending.message_source and not runner.pending.allow
    assert "won't send" in runner.answer_pending("yes")
    runner.answer_pending("yes")
    assert len(attempts) == 1 and line.names == 1


@pytest.mark.parametrize("line", ["drop"], indirect=True)
def test_web_mail_loses_the_reply_to_send(line, heard, tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from jarvis.actions.runner import ActionRunner
    from jarvis.own_chrome import PageError
    from jarvis.web_mail import WebMail

    mail = WebMail(SimpleNamespace(folder=tmp_path))
    mail._draft = {"people": [("wren@example.test", "Wren Moss")], "subject": "Lunch", "reply": True}
    mail._resolved = lambda d: d
    mail._write = lambda *a: None

    def click(code):
        try:
            line.read()
        except OSError:
            raise PageError("lost the return from the page") from None
        return True
    mail._page = lambda **kw: nullcontext(SimpleNamespace(eval=click))
    mail.email_status = lambda: "checked"
    runner = ActionRunner(None, mail)
    runner._ask("Shall I send it?", runner._send_draft, sending=True)
    assert "Shall I check" in runner.answer_pending("yes")
    assert not mail.has_draft
    runner.answer_pending("yes")
    runner.answer_pending("yes")
    assert line.names == 1


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_connection_phrases_still_belong_to_their_features(tmp_path, monkeypatch, only):
    import together

    brain, _ = together.everything(tmp_path, monkeypatch, only=only)
    for text, expected in together.SLOW_INTERNET_NEIGHBOURS:
        assert together.owner(brain, text).startswith(expected), text


@pytest.mark.parametrize("line", ["stall"], indirect=True)
@pytest.mark.parametrize("spoken", [True, False])
def test_bells_and_the_next_voice_during_a_stalled_weather_report(line, tmp_path, monkeypatch, spoken):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import test_convlog
    import test_going_on
    from jarvis import main

    brain, _ = test_convlog.brain_with_log(tmp_path)
    brain.weather = weather.WeatherService("Fair Vale")
    monkeypatch.setitem(brain.cfg.raw, "slow_internet", {"notice_seconds": 0.1})
    monkeypatch.setattr(main, "ALARM_TIMES", 1)
    monkeypatch.setattr(main, "_shutdown", threading.Event())
    speaker = test_convlog.Speaker()
    announce = main.announcer(brain, speaker)
    own, play, _ = test_going_on.listening()
    going = own.begin() if spoken else None

    with ThreadPoolExecutor(2) as pool:
        reply = pool.submit(main.respond, brain, speaker, "What's the weather?", going=going,
                            source="voice" if spoken else "typed")
        try:
            assert line.arrived.wait(3)
            for bell in ("timer", "alarm"):
                pool.submit(announce, bell, **{bell: True}).result(timeout=0.7)
                assert bell in speaker.said and not reply.done()
            until = time.monotonic() + 1
            while slow.NOTICE not in speaker.said and time.monotonic() < until:
                time.sleep(0.01)
            assert speaker.said.count(slow.NOTICE) == 1
            if spoken:
                own.clock.now += 6
                play(*test_going_on.TALK, *test_going_on.QUIET)
                assert going.queued
            else:
                assert slow.listening()
            assert reply.result(timeout=0.65)["reply"] == slow.FAILED
            if spoken:
                assert len(going.end()) > 0
            assert line.names == 1 and not slow.listening()
        finally:
            line.release.set()


@pytest.mark.parametrize("line", cafe.MODES, indirect=True)
def test_spotify_windows_search(line, heard, monkeypatch):
    import subprocess
    import threading
    from concurrent.futures import Future
    from types import SimpleNamespace
    from jarvis.actions import spotify_app
    from jarvis.actions.pc import ActionError

    def powershell(script, timeout):
        assert timeout == 12
        # As with the real subprocess, the parent enforces the limit, including DNS.
        result = Future()

        def search():
            try:
                result.set_result(line.read())
            except OSError as e:
                result.set_exception(e)
        threading.Thread(target=search, daemon=True).start()
        try:
            data = result.result(timeout / 30)
        except TimeoutError:
            raise ActionError("Timed out") from subprocess.TimeoutExpired("Search", timeout)
        if slow.login_page(data):
            raise ActionError(slow.SIGN_IN)
        return '{"rows":["April Sun"]}'

    monkeypatch.setattr(spotify_app, "_window", lambda pc: 1)
    pc = SimpleNamespace(_powershell=powershell)
    if line.mode in ("slow", "drop"):
        assert spotify_app._run(pc, spotify_app._RESULTS, query="April Sun")["rows"] == ["April Sun"]
    else:
        with pytest.raises(ActionError, match="isn't answering|sign in"):
            spotify_app._run(pc, spotify_app._RESULTS, query="April Sun")
    assert line.names == (1 if line.mode in ("slow", "login") else 2)
    assert heard == ([slow.NOTICE] if line.mode in ("slow", "stall", "dns") else [])


def test_an_ordinary_sign_in_link_and_quoted_html_are_not_a_portal():
    slow.check_page(b"<html><title>News</title><a>sign in</a><form>search</form>", html=True)
    slow.check_page(b'{"description":"<html> is a tag"}')
    with pytest.raises(slow.LoginPage):
        slow.check_page(cafe.PAGE, html=True)


@pytest.mark.parametrize("line", ["stall"], indirect=True)
def test_parallel_news_gives_way_to_the_same_voice(line, heard):
    import threading

    def cut_in():
        assert line.arrived.wait(2)
        time.sleep(0.1)
        slow.listening()

    listener = threading.Thread(target=cut_in)
    listener.start()
    started = time.monotonic()
    stories, missing = news.gather(sections=("world", "technology"))
    listener.join()
    assert time.monotonic() - started < 0.7
    assert not stories and len(missing) == 2
    assert line.names == 2 and heard == [slow.NOTICE]


@pytest.mark.parametrize("line", ["drop"], indirect=True)
def test_gmail_checks_the_same_attempt_only_after_another_yes(line, heard, tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from jarvis.actions.runner import ActionRunner
    from jarvis.gmail_web import Account, Draft, Gmail
    from jarvis.mailboxes import Mailboxes

    mail = Gmail(SimpleNamespace(folder=tmp_path))
    mail._remember("ready")
    owner = Account(0, "wren@example.test")
    draft = mail.draft = Draft(owner, "fern@example.test", "Lunch", "See you at noon")
    runner = ActionRunner(None, None)
    boxes = Mailboxes(runner, mail)
    checks = []
    mail._page = lambda chosen, ask: nullcontext((object(), chosen))
    mail._rows = lambda *args: [{"id": "old", "last": "earlier"}]
    mail._write = lambda *args: {}

    def click(page, action, chosen):
        assert chosen is owner and action == "send"
        line.read()

    def sent(page, which, before, when):
        checks.append((which, before))
        return True

    mail._eval, mail._sent = click, sent
    assert boxes._confirm(draft)[0] == "ask" and not line.names
    assert "Shall I check" in runner.answer_pending("yes")
    assert not mail.draft and not checks and line.names == 1
    assert "found" in runner.answer_pending("yes")
    runner.answer_pending("yes")
    assert checks == [(draft, {"old": "earlier"})] and line.names == 1


@pytest.mark.parametrize("line", ["drop"], indirect=True)
def test_closed_outlook_draft_without_a_receipt_is_unknown(line, heard, tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from jarvis.web_mail import WebMail

    mail = WebMail(SimpleNamespace(folder=tmp_path))
    clicked = []
    mail._page = lambda path: nullcontext(object())
    mail._write = lambda *args: None
    mail._send_once = lambda page: clicked.append(True) or True
    mail._until = lambda *a: True
    mail._look = lambda page, sending: line.read()
    assert mail.send_kept({"people": [("wren@example.test", "Wren Moss")], "subject": "Lunch", "reply": True}) == ""
    assert clicked == [True] and line.names == 1


def test_a_cli_retry_notice_cannot_repeat_or_quote_the_login_page():
    from jarvis.codex_backend import CodexError, Patience

    with pytest.raises(CodexError) as problem:
        Patience(CodexError, "ChatGPT").trouble(cafe.PAGE.decode())
    assert problem.value.kind == "portal" and str(problem.value) == slow.SIGN_IN


def test_browser_traffic_cannot_extend_the_limit_or_change_the_next_calls_timeout():
    from types import SimpleNamespace
    from jarvis.own_chrome import ChromeError, Page

    class Socket:
        timeout = 2
        sent = 0

        def settimeout(self, seconds):
            self.timeout = seconds

        def gettimeout(self):
            return self.timeout

        def send(self, payload):
            self.sent += 1

        def recv(self):
            assert 0 < self.timeout <= 0.1
            time.sleep(0.01)
            return '{"method":"Page.loading"}'

    socket = Socket()
    page = Page(SimpleNamespace(create_connection=lambda *a, **kw: socket), "ws://127.0.0.1")
    with slow.application(0.1):
        with pytest.raises(ChromeError, match="too slow"):
            page.call("Page.navigate")
        with pytest.raises(ChromeError, match="too slow"):
            page.call("Input.insertText")
    assert socket.timeout == 2 and socket.sent == 1


def one_request(wait=0.15, **kw):
    """What he says about it during one request that waits that long."""
    lines = []
    with slow.exchange({}, lines.append) as turn:
        turn.after = 0.03
        with slow.waiting(**kw):
            time.sleep(wait)
    return lines


def test_a_model_that_thinks_for_long_is_not_the_internet():
    assert [one_request(model=True) for _ in range(3)] == [[], [], []]


def test_chatgpt_and_claude_wait_as_models(monkeypatch):
    from types import SimpleNamespace

    from jarvis import services

    lines = []
    thinking = SimpleNamespace(still_offline=lambda: time.sleep(0.15))
    with slow.exchange({}, lines.append) as turn:
        turn.after = 0.03
        with pytest.raises(AttributeError):  # it has got past the wait, and there is no model here
            services.Services.ask(thinking, SimpleNamespace(name="chat"), None, "Hello")
    assert lines == []


def test_a_slow_app_on_a_good_connection_is_not_the_internet_either():
    assert one_request() == [slow.STILL]


def test_slow_internet_is_told_once_and_not_at_every_request(monkeypatch):
    monkeypatch.setattr(online, "slow", lambda seconds=2.0: True)
    assert one_request(model=True) == [slow.NOTICE]
    assert [one_request(model=True) for _ in range(3)] == [[], [], []]
    assert one_request() == [slow.STILL]
    monkeypatch.setattr(slow, "_said_at", time.monotonic() - slow.AGAIN - 1)
    assert one_request() == [slow.NOTICE]


def test_a_look_up_after_a_long_think_is_still_told_of():
    lines = []
    with slow.exchange({}, lines.append) as turn:
        turn.after = 0.03
        with slow.waiting(model=True):
            time.sleep(0.1)
            assert lines == []
            with slow.waiting():
                time.sleep(0.1)
    assert lines == [slow.STILL]


def test_an_answer_during_the_check_is_not_talked_over(monkeypatch):
    monkeypatch.setattr(online, "slow", lambda seconds=2.0: time.sleep(0.15) or True)
    lines = one_request(0.08)
    time.sleep(0.2)
    assert lines == [] and slow._said_at is None


@pytest.mark.parametrize("line, is_slow", [("slow", False), ("stall", True), ("drop", False), ("login", False), ("dns", True)], indirect=["line"])
def test_the_check_of_the_connection(line, is_slow):
    assert really_slow(0.5) is is_slow  # "slow" is 0.15 seconds here


def test_no_connection_is_not_a_slow_one(monkeypatch):
    def refused(*args, **kw):
        raise urllib.error.URLError(ConnectionRefusedError())
    monkeypatch.setattr(urllib.request, "urlopen", refused)
    assert really_slow(0.5) is False
