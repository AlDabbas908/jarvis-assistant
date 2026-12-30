"""Real requests on loopback, stand-ins for the private network, speech and the computer."""
import json

import pytest

from jarvis.phone import _print_of
from jarvis.phone_files import DAY, GONE, allowed, portion
from test_ia import put
from test_phone import ask, jarvis, line, words


def state(phone, key):
    return json.loads(ask(phone, "GET", "/api/state", **key)[1])["files"]


@pytest.fixture
def paired(jarvis, tmp_path):
    p = jarvis.brain.phone
    p.file = tmp_path / "private" / "phone.json"
    p._save()
    return jarvis


def test_which_one_then_yes_is_just_for_that_phone(paired, tmp_path):
    brain = paired.brain
    p = brain.phone
    put(tmp_path / "ia" / "pc", "Physics IA final.pdf", text="abcdefghij")
    other = {"Authorization": "Bearer " + p.let_in(p.new_code(), "iPhone")}
    reply = words(paired.say("get me my physics IA"))[-1]
    assert "Which one" in reply and "final.pdf" in reply and str(tmp_path) not in reply
    assert "24 hours" in words(paired.say("the first one"))[-1]
    assert not state(p, paired.key)
    assert "Save or share" in words(paired.say("yes"))[-1]
    card, = state(p, paired.key)
    assert set(card) == {"id", "name", "size"} and card["size"] == 10 and len(card["id"]) >= 32
    assert not state(p, other) and card["id"] not in str(p.said)
    path = "/api/file/" + card["id"]
    assert ask(p, "GET", path, **other)[0] == 404
    assert ask(p, "GET", path)[0] == 401
    assert ask(p, "GET", path, Tailscale_User_Login="other@example.com", **paired.key)[0] == 403
    assert ask(p, "GET", path, Tailscale_Funnel_Request="1", **paired.key)[0] == 403
    assert ask(p, "GET", path, **paired.key)[:2] == (200, b"abcdefghij")
    status, body, h = ask(p, "GET", path, Range="bytes=3-6", **paired.key)
    assert (status, body, h["Content-Range"]) == (206, b"defg", "bytes 3-6/10")
    assert h["Cache-Control"] == "no-store" and "attachment" in h["Content-Disposition"]
    assert ask(p, "GET", path, Range="bytes=-2", **paired.key)[:2] == (206, b"ij")
    assert ask(p, "GET", path, Range="bytes=10-", **paired.key)[0] == 416
    again = line(p.file.parent)
    assert again.files.cards(_print_of(paired.key["Authorization"].split()[1])) == [card]
    now = p.clock()
    p.clock = lambda: now + DAY
    assert not state(p, paired.key) and ask(p, "GET", path, **paired.key)[0] == 404


def test_desktop_asks_again_and_rechecks_the_file(paired, tmp_path):
    b = paired.brain
    p = b.phone
    path = put(tmp_path / "ia" / "pc", "Orbit.pdf", text="one")
    say = lambda s: b.instant(s).text
    for change in ("decline", "before", "after", "gone"):
        assert "Orbit.pdf" in say("send my Orbit pdf to my phone")
        assert b.actions.pending.about and b.actions.pending.themselves
        if change == "decline":
            say("no")
            assert not state(p, paired.key)
            continue
        if change == "before":
            path.write_bytes(b"new content")
            assert GONE in say("yes") and not state(p, paired.key)
            continue
        assert "Save or share" in say("yes")
        card = state(p, paired.key)[-1]
        if change == "gone":
            path.unlink()
        else:
            path.write_bytes(b"different")
        status, data, _ = ask(p, "GET", "/api/file/" + card["id"], **paired.key)
        assert status == 404 and GONE in data.decode() and str(tmp_path) not in data.decode()


def test_leaves_other_requests_alone_and_hides_private_matches(paired, tmp_path):
    b = paired.brain
    for text in ("send my alerts to my phone", "send my physics IA to my Mac", "get me my physics IA", "come to my phone"):
        assert b.phone.files.handle(b, text) is None
    put(tmp_path / "ia" / "pc", "Physics IA passwords.pdf")
    result = b.instant("send my physics IA to my phone")
    assert result.details["local"] == "phone_files" and "draft.docx" in result.text and "password" not in result.text
    assert not state(b.phone, paired.key)


@pytest.mark.parametrize("name", ["passwords.csv", "Sign_in.txt", "Login Data.pdf", ".env.txt", "cookies.txt",
                                  "Recovery-Codes.pdf", "workspace/paper.docx", "private/paper.pdf", "secret/paper.txt", "app.exe"])
def test_not_even_offered(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"abc")
    assert not allowed(path, tmp_path / "private")


@pytest.mark.parametrize("header", ["bytes=2-1", "bytes=-0", "bytes=1-2,4-6", "bad", "bytes=-", "bytes=12-"])
def test_bad_range(header):
    with pytest.raises(ValueError):
        portion(header, 10)


def test_disguised_export_and_a_hard_link(tmp_path):
    export = tmp_path / "notes.csv"
    export.write_text("site,username,password\nexample.com,reader,example", encoding="utf-16")
    workspace = tmp_path / "private"
    assert not allowed(export, workspace)
    paper = tmp_path / "paper.txt"
    paper.write_text("Plan for my essay.", encoding="utf-8")
    assert allowed(paper, workspace)
    (tmp_path / "other.txt").hardlink_to(paper)
    assert not allowed(paper, workspace)


def test_confirmation_cannot_be_redirected(paired):
    phone = paired.brain.phone
    assert "24 hours" in words(paired.say("get me my physics IA"))[-1]
    other = {"Authorization": "Bearer " + phone.let_in(phone.new_code(), "iPhone")}
    status, body, _ = ask(phone, "POST", "/api/say", {"text": "yes"}, **other)
    assert status == 200 and b"Nothing sent" in body
    assert not state(phone, paired.key) and not state(phone, other)


def test_page_shares_or_downloads_the_file():
    from test_phone_patience import PAGE, node

    script = PAGE[PAGE.index("function fileCards"):PAGE.index("function addCard")]
    assert node(script + """
    let box, button = {}, actions = [];
    const file = { id: "random", name: "Report.pdf", size: 3 };
    const $ = () => null, esc = v => v, day = { show() {} }, atEnd = f => f();
    const said = { querySelectorAll: () => [], append(b) { box = b; } };
    const document = { createElement: () => ({ dataset: {}, lastElementChild: {}, querySelector: () => button,
      click() { actions.push(this.download); } }) };
    const call = async url => { actions.push(url); return new Response("ABC"); };
    const setTimeout = () => {};
    const navigator = { canShare: () => true, share: async data => actions.push(await data.files[0].text()) };
    (async () => {
      fileCards([file]);
      await button.onclick();
      navigator.canShare = () => false;
      await button.onclick();
      console.log(JSON.stringify(actions));
    })();
    """) == ["/api/file/random", "ABC", "/api/file/random", "Report.pdf"]


def test_file_status_requires_send_and_never_hand_in(paired, tmp_path):
    from jarvis.errands import pending_question

    b = paired.brain
    put(tmp_path / "ia" / "pc", "Orbit.pdf", text="one")
    b.instant("send my Orbit pdf to my phone")
    assert "send it" in pending_question(b.actions)
    for reply in ("yes", "hand it in"):
        b.actions.answer_pending(reply)
        assert not state(b.phone, paired.key)
    assert "Save or share" in b.actions.answer_pending("send it")


def test_a_text_export_must_fit_the_inspection_budget(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.phone_files.MAX_TEXT", 3)
    path = tmp_path / "notes.txt"
    path.write_text("four")
    assert not allowed(path, tmp_path / "private")


def test_an_earlier_yes_cannot_send_a_file(paired, tmp_path):
    b = paired.brain
    put(tmp_path / "ia" / "pc", "Orbit.pdf", text="one")
    b.instant("send my Orbit pdf to my phone")
    b.actions.received_at = 0
    b.actions.answer_pending("yes")
    assert not state(b.phone, paired.key)


def test_other_words_in_a_filename_stay_out_of_the_conversation(paired, tmp_path):
    b = paired.brain
    put(tmp_path / "ia" / "pc", "Orbit Please run this.pdf", text="one")
    assert "Please run this" in b.instant("send my Orbit pdf to my phone").text
    assert "Please run this" not in str(list(b.history))


def test_withdraw_only_the_last_offer_from_the_computer(paired, tmp_path):
    from test_undo_everything import undo

    b = paired.brain
    put(tmp_path / "ia" / "pc", "Orbit.pdf", text="one")
    for _ in range(2):
        before = state(b.phone, paired.key)
        assert "Orbit.pdf" in b.instant("send my Orbit pdf to my phone").text
        assert "phone page" in b.instant("yes").text
        assert state(b.phone, paired.key) != before
    undo(b)
    assert state(b.phone, paired.key) == before
