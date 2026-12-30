"""Email through Outlook on the web, against a stand-in page in a real browser. tests/live_web_mail.py tries the real one."""
import json
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from stand_ins.browser_clock import BrowserClock, TimedChrome

from jarvis.actions.pc import ActionError
from jarvis.mac.calendar import MacCalendar
from jarvis.own_chrome import OwnChrome, _chrome
from jarvis.web_mail import _JS, WebMail, fits, goes_to

SITE = Path(__file__).with_name("outlook_site.html")
CHROME = _chrome() or next((p for p in ["/opt/pw-browsers/chromium"] if Path(p).is_file()), None)
needs_chrome = pytest.mark.skipif(not CHROME, reason="needs Chrome")


def mail_browser(tmp_path, monkeypatch):
    clock = BrowserClock()
    monkeypatch.setattr("jarvis.web_mail.time", clock)
    monkeypatch.setattr("jarvis.gmail_web.time", clock)
    folder = tmp_path / "chrome"
    folder.mkdir()
    return TimedChrome(folder, CHROME, clock, reuse=True)


@pytest.fixture
def mail(tmp_path, monkeypatch):
    pytest.importorskip("websocket")
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(SITE.read_bytes())

        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(204); self.end_headers()

        def log_message(self, *a): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    chrome = mail_browser(tmp_path, monkeypatch)
    w = WebMail(chrome, sleep=chrome.clock.sleep, site=f"http://127.0.0.1:{server.server_port}", load_seconds=15, send_seconds=5, settle=0.15)
    w.sent = got
    yield w
    chrome.let_go()
    server.shutdown()
    server.server_close()


@needs_chrome
def test_checking_the_inbox(mail):
    said = mail.unread(2)
    assert said.startswith("You have 3 unread emails. The latest 2: from Sara Haddad, about Re: Lab report, ") and "from Omar Khalil, about Padel" in said


@needs_chrome
def test_unread_ones_further_down_are_found(mail):
    assert "Bulletin 20" in mail.unread(5)
    found = mail.unread_since(datetime.now() - timedelta(days=1))
    assert [(m["sender"], m["subject"]) for m in found] == [("Sara Haddad", "Re: Lab report"), ("Omar Khalil", "Padel")]
    assert all(abs(datetime.now() - m["at"]) < timedelta(hours=3) for m in found)


@needs_chrome
@pytest.mark.parametrize("date", ["${pad(d.getMonth() + 1)}/${pad(d.getDate())}/${d.getFullYear()}", "${d.getDate()}/${d.getMonth() + 1}/${d.getFullYear()}"])
def test_a_mailbox_that_writes_dates_another_way(mail, monkeypatch, tmp_path, date):
    page, iso = SITE.read_text(encoding="utf-8"), "`Mon ${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} "
    assert iso in page
    (tmp_path / "site.html").write_text(page.replace(iso, "`${d.toDateString().slice(0, 3)} " + date + " "), encoding="utf-8")
    monkeypatch.setattr(__import__(__name__), "SITE", tmp_path / "site.html")
    found = mail.unread_since(datetime.now() - timedelta(days=1))
    assert [(m["sender"], m["subject"]) for m in found] == [("Sara Haddad", "Re: Lab report"), ("Omar Khalil", "Padel")]
    assert all(abs(datetime.now() - m["at"]) < timedelta(hours=3) for m in found)
    with mail._page() as p:
        read = lambda s: p.eval("(() => {" + _JS + f"return stamp({json.dumps(s)})}})()")
        assert read("Tue 1/5/2027 5:44 PM") == read("Tue 5/1/2027 17:44") == read("Tue 2027-01-05 5:44 PM") == "2027-01-05T17:44"


@needs_chrome
def test_reading_one_leaves_out_the_older_ones_below_it(mail):
    said = mail.read("Sara")
    assert "subject Re: Lab report. It says: Friday works. Bring the graphs. Sara 1 file attached." in said and "older" not in said


@needs_chrome
def test_the_one_he_read_is_marked_as_read_and_no_other(mail):
    mail.read("Omar Khalil")  # not the one at the top
    assert [s[:3] for s in mail.sent] == [["marked", "Padel", "read"]]


@needs_chrome
def test_a_name_inside_another_is_not_taken_for_it(mail):
    assert "Your reply to Lina Odeh" in mail.reply("Lina", "Yes")
    assert "Your reply to Lin Barakat" in mail.reply("Lin", "Yes")  # further down, and Lina isn't Lin
    assert "Your reply to Omar Khalil" in mail.reply("Khal", "Yes")  # nobody else fits


@needs_chrome
def test_one_too_old_for_the_list_is_searched_for(mail):
    assert "Please pay by Sunday." in mail.read("Lina trip money")
    assert mail.read("Zed") == "I found no email matching Zed."


@needs_chrome
def test_searching(mail):
    said = mail.search("Omar", 5)
    assert "In your inbox: from Omar Khalil, about Padel" in said and "from Omar Nasser, about Notes" in said and "In Sent Items: to Omar Khalil, about Old one" in said
    with pytest.raises(ActionError, match="no Outbox"):
        mail.search("Omar", 5, "outbox")


@needs_chrome
def test_saving_what_is_attached(mail, tmp_path):
    whose, saved = mail.save_attachments("Sara", folder=tmp_path / "Downloads")
    assert whose.startswith("from Sara Haddad") and [p.name for p in saved] == ["Lab graphs.txt"] and saved[0].read_text() == "graphs"


@needs_chrome
def test_an_email_goes_only_when_told_to(mail):
    said = mail.draft("Sara", "Friday & after", "Hi Sara,\n\nSee you at 4 + 1.\n\nMohammed")
    assert said.startswith("It's to Sara Haddad, about Friday & after. It says: See you at 4 + 1.") and said.endswith("Shall I send it?")
    assert mail.has_draft and not mail.sent
    assert mail.send_draft() == "Sent to Sara Haddad."
    assert [(to, about) for to, about, _ in mail.sent] == [("sara.haddad@school.edu", "Friday & after")] and "See you at 4 + 1." in mail.sent[0][2]
    assert not mail.has_draft and mail.sent_since(60) and "already gone" in mail.email_status()
    with pytest.raises(ActionError, match="no draft"):
        mail.send_draft()


@needs_chrome
def test_a_reply_goes_into_its_own_conversation(mail):
    assert "Your reply to Omar Khalil, about Padel. It says: Six is good. Shall I send it?" == mail.reply("Padel", "Six is good.")
    assert not mail.sent and mail.send_draft() == "Sent to Omar Khalil."
    assert mail.sent[0][:2] == ["omar.k@school.edu", "Re: Padel"] and mail.sent[0][2].startswith("Six is good.")


@needs_chrome
def test_an_address_of_someone_outlook_knows(mail):
    said = mail.draft("omar.n@school.edu", "Notes", "Thanks.")
    assert "Omar Nasser, at omar.n@school.edu" in said  # the address is read back too
    assert mail.send_draft() and mail.sent[-1][0] == "omar.n@school.edu"


@needs_chrome
def test_it_never_goes_to_someone_else(mail, monkeypatch):
    compose = mail._compose
    monkeypatch.setattr(mail, "_compose", lambda d: compose(d) + "&wrong=1")  # Outlook shows xzed@x.com, which has zed@x.com in it
    mail.draft("zed@x.com", "Hello", "Hi")
    with pytest.raises(ActionError, match="haven't sent it"):
        mail.send_draft()
    assert [s[0] for s in mail.sent] == ["discarded"] and mail.has_draft  # nothing of his is left in Drafts, and he can try again


@needs_chrome
def test_a_reply_that_came_out_wrong_is_thrown_away(mail, monkeypatch):
    mail.reply("Padel", "Six is good.")
    monkeypatch.setattr("jarvis.web_mail.goes_to", lambda *_, **__: False)
    with pytest.raises(ActionError, match="haven't sent it"):
        mail.send_draft()
    assert [s[:2] for s in mail.sent] == [["discarded", "Re: Padel"]]


def test_who_an_email_goes_to():
    sara, me = ("sara.h@school.edu", "Sara Haddad"), ("nobody@example.invalid", "nobody@example.invalid")
    by_name, by_address = ["UnknownSara Haddad", "\uf619\n\u200b\nSara Haddad\n\ue6d3"], ["nobody@example.invalid", "nobody@example.invalid"]
    assert goes_to([by_name], [sara]) and goes_to([by_address], [me]) and goes_to([by_address, by_name], [sara, me])
    assert goes_to([["Sara Haddad <sara.h@school.edu>", ""]], [("sara.h@school.edu", "S")])
    assert not goes_to([by_address], [("body@example.invalid", "body@example.invalid")])  # only the end of the address
    assert not goes_to([by_name], [("ara@x.com", "Sara")]) and not goes_to([], [sara])
    assert not goes_to([by_name], [("", "")]) and not goes_to([by_name], []) and not goes_to([], [])
    assert not goes_to([by_name], [sara, me]) and not goes_to([by_name], [sara, sara])
    assert not goes_to([by_name, by_address], [sara]) and goes_to([by_name, by_address], [sara], more=True)  # a reply to everyone


def test_an_address_outlook_shows_a_name_for():
    sara = ["UnknownSara Haddad", "\uf619\nSara Haddad\n\ue6d3"]
    only = lambda address: goes_to([sara], [(address, address)])
    assert only("sara.haddad@school.edu") and only("haddad_sara@school.edu")
    assert not only("omar.haddad@school.edu") and not only("sara@school.edu") and not only("sara.h@school.edu")  # it may be another Sara
    assert not goes_to([sara], [("sara.haddad@school.edu", "Omar Nasser")])  # a name was given, and it's another one


@needs_chrome
def test_a_half_written_reply_is_left_alone(mail):
    mail.reply("Omar Nasser notes", "Thanks.")
    with pytest.raises(ActionError, match="half-written"):
        mail.send_draft()
    assert not mail.sent


@needs_chrome
def test_the_newest_isnt_a_pinned_one(mail):
    assert "From Sara Haddad" in mail.read()


@needs_chrome
def test_two_people_of_one_name_or_nobody(mail):
    assert "Which Omar do you mean" in mail.draft("Omar", "Padel", "At six?") and not mail.has_draft
    assert "What is their address" in mail.draft("Zed", "Hello", "Hi") and not mail.has_draft
    assert mail.draft("zed@x.com", "Hello", "Hi", again=True).startswith("It's to zed@x.com") and mail.has_draft


@needs_chrome
def test_signed_out(mail, monkeypatch):
    opened = []
    monkeypatch.setattr(mail.chrome, "open", lambda url, sign_in=False: opened.append((url, sign_in)))
    monkeypatch.setitem(__import__("jarvis.web_mail", fromlist=["x"]).FOLDERS, "inbox", "/out")
    assert mail.unread_since(datetime.now()) is None and not opened  # nothing pops up by itself
    with pytest.raises(ActionError, match="not signed in"):
        mail.unread()
    assert opened == [(mail.site + "/mail/", True)]


@pytest.mark.parametrize("host, out", [("login.microsoftonline.com", True), ("login.live.com", True), ("account.live.com", True), ("www.microsoft.com", True),
                                       ("outlook.live.com", False), ("outlook.office.com", False), ("outlook.cloud.microsoft", False)])
def test_where_he_is_signed_out(tmp_path, host, out):
    """A personal account's email is at outlook.live.com, which is no sign-in page however slow it is."""
    w = WebMail(OwnChrome(tmp_path, chrome="x"))
    assert w._signed_out({"host": host, "password": False, "ready": False}) is out


class Pages:
    """His Chrome, for a mailbox that is only at `home`."""
    chrome = "x"

    def __init__(self, folder, home, **state):
        self.folder, self.home, self.at, self.went, self.opened = folder, home, "", [], []
        self.state = {"rows": [], "list": True, "ready": True, "empty": True, "password": False, "unread": 0, "lang": "en-us", **state}

    def page(self, **kw):
        import contextlib

        return contextlib.nullcontext(self)

    def call(self, *a, **kw): pass
    def open(self, url, sign_in=False): self.opened.append(url)

    def go(self, url):
        self.went.append(url)
        self.at = url.split("/")[2]

    def eval(self, code):
        here = self.at == self.home
        return {**self.state, "host": self.at if here else "login.microsoftonline.com", "ready": here, "empty": here}


def test_a_personal_mailbox_is_found_and_remembered(tmp_path):
    c = Pages(tmp_path, "outlook.live.com")
    WebMail(c, sleep=lambda s: None)._page().__enter__()
    assert c.went == ["https://outlook.office.com/mail/", "https://outlook.live.com/mail/"] and not c.opened
    c.went.clear()
    WebMail(c, sleep=lambda s: None)._page("sent").__enter__()
    assert c.went == ["https://outlook.live.com/mail/sentitems"]


def test_a_mailbox_in_another_language_is_named(tmp_path):
    c = Pages(tmp_path, "outlook.office.com", lang="ar", list=False)
    with pytest.raises(ActionError, match="isn't in English"):
        with WebMail(c, sleep=lambda s: None)._page():
            pass


def test_which_emails_fit():
    row = {"who": "Haddad, Sara", "address": "sara.h@school.edu", "subject": "Lab report"}
    assert fits(row, "Ms Sara") and fits(row, "sara haddad") and fits(row, "lab") and fits(row, "") and not fits(row, "sara physics")


def test_a_name_in_arabic_letters_isnt_everyones():
    row = {"who": "\u0633\u0627\u0631\u0629 \u062d\u062f\u0627\u062f", "address": "s.h@school.edu", "subject": "Lab"}  # Sara Haddad
    assert fits(row, "\u0633\u0627\u0631\u0629") and not fits(row, "\u0639\u0645\u0631")  # Sara, Omar
    assert not fits({**row, "who": "Omar Khalil"}, "\u0633\u0627\u0631\u0629")


def test_on_a_mac_email_goes_this_way(tmp_path):
    w = WebMail(OwnChrome(tmp_path / "none", chrome="/x/chrome"))
    c = MacCalendar(store=object(), mail=w)
    assert c.unread_since(datetime.now()) is None  # never signed in, so nothing is started for the briefing
    assert not c.has_draft and not c.out_of_sight and c.last_sent() is None and c.open_draft() is None
    with pytest.raises(ActionError, match="whole conversation"):
        c.find_email("Sara")
    with pytest.raises(ActionError, match="need Google Chrome"):
        MacCalendar(store=object()).unread()


def test_no_internet_is_said_as_that(monkeypatch):
    from jarvis.own_chrome import or_offline

    assert or_offline("It didn't open.", "nothing was sent") == "It didn't open."
    monkeypatch.setattr("jarvis.online.reachable", lambda seconds=2.0: False)
    assert "no internet just now, so nothing was sent" in or_offline("It didn't open.", "nothing was sent")


def test_an_office_mailbox_that_is_signed_out_does_not_turn_into_the_personal_one(tmp_path, monkeypatch):
    monkeypatch.setattr(WebMail, "_until", lambda self, look, seconds: look())
    c = Pages(tmp_path, "outlook.office.com")
    m = WebMail(c, sleep=lambda s: None)
    m._page().__enter__()
    c.home = "outlook.live.com"  # the office's sign-in has run out, and there is a personal account in that browser too
    with pytest.raises(ActionError):
        m._page(patient=True).__enter__()
    assert m.site.endswith("office.com") and not any("live.com" in url for url in c.went)
    with pytest.raises(ActionError):
        m._page().__enter__()  # now a window to sign in in is opened
    assert c.opened == ["https://outlook.office.com/mail/"]
    m._page().__enter__()  # and that is the account they chose there
    assert m.site == "https://outlook.live.com"


def test_after_a_personal_account_one_of_a_school_can_be_used(tmp_path, monkeypatch):
    monkeypatch.setattr(WebMail, "_until", lambda self, look, seconds: look())
    c = Pages(tmp_path, "outlook.live.com")
    m = WebMail(c, sleep=lambda s: None)
    m._page().__enter__()
    c.home = "nowhere"
    with pytest.raises(ActionError):
        m._page().__enter__()
    c.home = "outlook.office.com"
    m._page().__enter__()
    assert m.site == "https://outlook.office.com"


def test_a_matching_name_does_not_override_a_different_address():
    expected = [("june@example.com", "June Birch")]
    shown = [["June Birch <other@example.com>", "June Birch"]]
    assert not goes_to(shown, expected)
    assert not goes_to(shown, expected, more=True)
    assert goes_to([["June Birch <JUNE@example.com>", "June Birch"]], expected)


def test_ambiguous_or_partially_visible_address_blocks_a_name_match():
    expected = [("june@example.com", "June Birch")]
    assert not goes_to([["June Birch", "other@"]], expected)
    assert not goes_to([["June Birch"], ["June Birch"]], expected, more=True)


@needs_chrome
def test_follow_up_on_the_sent_row(mail, monkeypatch, tmp_path):
    # Local page only. A reply stays in the same conversation, as on Outlook.
    site = SITE.read_text(encoding="utf-8").replace("id: at, who: to", "id: 's0', who: to")
    site = site.replace("Omar Khalil", "Nila Vale").replace("omar.k@school.edu", "nila@example.com")
    (tmp_path / "site.html").write_text(site, encoding="utf-8")
    monkeypatch.setattr(__import__(__name__), "SITE", tmp_path / "site.html")
    sent, = mail.sent_mail()
    assert sent.conversation == "s0"
    assert mail.mail_responses([sent]) == ["waiting"] and not mail.sent
    assert mail.follow_up(sent, "Hello,\nAny news?") == "sent"
    assert mail.sent == [["nila@example.com", "Re: Old one", "Hello,\nAny news?"]]
