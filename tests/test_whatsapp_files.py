"""Files out of a WhatsApp chat and into one, against the stand-in page in a temporary headless browser."""
import pytest
from test_messages import CHROME, browser, site  # noqa: F401

from jarvis import whatsapp_files
from jarvis.own_chrome import ChromeError
from jarvis.whatsapp import NotThere
from jarvis.whatsapp_files import PartlyGone, choose, send_with

CHAT = {"id": "4@lid", "name": "Omar", "group": False, "unread": 0, "at": "5:44 PM"}


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_takes_files_out_of_a_chat(tmp_path, site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(whatsapp_files, "STARTS", 2)
    w, to = browser(tmp_path, site[0] + "/files"), tmp_path / "to"
    [(m, path)] = w.files(CHAT, "the chem IA", to)
    assert (m["who"], path.name, path.read_text()) == ("Omar", "Chem IA.docx", "inside Chem IA.docx")
    assert w.files(CHAT, "chem", to)[0][1].name == "Chem IA (2).docx"  # never over the first
    assert w.files(CHAT, "physics notes", to)[0][1].read_text() == "inside Physics notes.pdf"
    assert w.files(CHAT, "essay", to)[0][1].name == "My essay.docx"
    assert w.files(CHAT, "menu notes", to)[0][1].read_text() == "inside Menu notes.docx"
    assert w.files(CHAT, "locked notes", to)[0][1] is None and w.files(CHAT, "menu notes", to)[0][1].name == "Menu notes (2).docx"  # its menu has no Download, and is closed again
    assert w.files(CHAT, "maths", to) == []
    assert w.files(CHAT, "", to)[0] == (w.files(CHAT, "broken", to)[0][0], None)  # the newest, which never comes
    photos = w.files(CHAT, "photos", to)
    assert [p.name for _, p in photos] == ["Photo from Omar.png", "Photo from Omar (2).png"] and all(p.read_bytes().startswith(b"\x89PNG") for _, p in photos)
    assert not site[1]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_file_goes_in_through_the_paperclip(tmp_path, site):  # noqa: F811
    w = browser(tmp_path, site[0] + "/clip")
    for name in ("Essay.docx", "Clip.mp4"):
        (tmp_path / name).write_bytes(b"x" * 50)
        assert w.send_file_to("Abbas Khalil", tmp_path / name) == "delivered"
    assert site[1] == [("Abbas Khalil", "file Essay.docx 50 by Document"), ("Abbas Khalil", "file Clip.mp4 50 by Photos & videos")]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_takes_just_the_files_of_those_messages(tmp_path, site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(whatsapp_files, "STARTS", 2)
    w, to = browser(tmp_path, site[0] + "/files"), tmp_path / "to"
    got = w.take(CHAT, ["d2", "p2", "d4", "gone"], to)
    assert got["d2"].read_text() == "inside Physics notes.pdf" and got["p2"].read_bytes().startswith(b"\x89PNG") and got["d4"] is None and got["gone"] is None
    assert sorted(p.name for p in to.iterdir()) == ["Photo from Omar.png", "Physics notes.pdf"]
    with pytest.raises(NotThere):
        w.take({**CHAT, "id": "5@lid"}, ["d2"], to)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_what_is_pinned_to_a_chat_goes_only_there(tmp_path, site):  # noqa: F811
    (tmp_path / "Report.docx").write_bytes(b"x" * 50)
    name, id, text = "Omar Daoud", "chat-10@lid", "Jarvis: two things:\n\n• one 50% off\n• two"
    w = browser(tmp_path, site[0] + "/pinned")
    assert w.send_to(name, text, lambda row: True, direct=id) == "delivered"
    assert w.send_file_to(name, tmp_path / "Report.docx", lambda row: True, direct=id) == "delivered"
    assert [n for n, _ in site[1]] == [name] * 2 and "".join(site[1][0][1].split()) == "".join(text.split())
    site[1].clear()
    for go in (lambda **k: w.send_to(name, text, **k), lambda **k: w.send_file_to(name, tmp_path / "Report.docx", **k)):
        with pytest.raises(NotThere):
            go(direct="chat-11@lid")
        with pytest.raises(NotThere):  # it stopped being wanted after the chat was opened
            asked = iter([True, False])
            go(direct=id, still=lambda row: next(asked))
    assert not site[1]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page", ["strayed", "list"])  # another chat of that name is open, or nothing says whose it is
def test_nothing_pinned_goes_to_a_chat_that_cannot_be_told(tmp_path, site, page):  # noqa: F811
    (tmp_path / "Report.docx").write_bytes(b"x" * 50)
    w, id = browser(tmp_path, f"{site[0]}/{page}"), "chat-10@lid" if page == "strayed" else "10@lid"
    with pytest.raises(NotThere):
        w.send_file_to("Omar Daoud", tmp_path / "Report.docx", direct=id)
    with pytest.raises(NotThere):
        browser(tmp_path / "2", f"{site[0]}/{page}").send_to("Omar Daoud", "Jarvis: hello", direct=id)
    assert not site[1]


def m(id, file="", mine=False, photo=False):
    return {"id": id, "mine": mine, "who": "" if mine else "Omar", **({"file": file} if file else {}), **({"photo": True} if photo else {})}


def test_which_files_are_meant():
    talk = [m("1", "Old lab.pdf"), m("2"), m("3", "Chem IA.docx"), m("4", "Essay.docx", mine=True), m("5", photo=True)]
    ids = lambda words, there=talk: [x["id"] for x in choose(there, words)[0]]
    assert ids("") == ["3"] and ids("the last file") == ["3"]
    assert ids("old lab") == ["1"] and ids("essay") == ["4"] and ids("the photo") == ["5"] and ids("all") == ["1", "3"] and ids("the files") == ["1", "3"]
    assert choose(talk, "") == ([talk[2]], True) and choose(talk, "biology") == ([], False)
    assert choose([talk[3]], "") == ([], False)  # the user's own is only taken by its name, or when there is no other


class Wa:
    def __init__(self, *got):
        self.got, self.did = list(got), []

    def _next(self, *a):
        self.did.append(a)
        g = self.got.pop(0)
        if isinstance(g, Exception):
            raise g
        return g

    def send_file(self, phone, file): return self._next("file", phone, file)
    def send_file_to(self, name, file): return self._next("file to", name, file)
    def send(self, phone, text): return self._next("text", phone, text)
    def send_to(self, name, text): return self._next("text to", name, text)


def test_what_has_gone_is_never_said_not_to_have():
    w = Wa("sent", "delivered")
    assert send_with(w, "", "Omar", "Here", ["a.docx"]) == "delivered" and w.did == [("file to", "Omar", "a.docx"), ("text to", "Omar", "Here")]
    with pytest.raises(ChromeError) as e:
        send_with(Wa(ChromeError("nothing was sent")), "962", "", "Here", ["a.docx"])
    assert not isinstance(e.value, PartlyGone)
    with pytest.raises(PartlyGone, match="a.docx went"):
        send_with(Wa("sent", ChromeError("nothing was sent")), "962", "", "Here", ["a.docx"])
    with pytest.raises(PartlyGone, match="can't tell"):
        send_with(Wa(""), "962", "", "Here", ["a.docx"])
    with pytest.raises(PartlyGone, match="a.docx went"):
        send_with(Wa("sent", "failed"), "962", "", "Here", ["a.docx"])
    assert send_with(Wa("failed"), "962", "", "Here", ["a.docx"]) == "failed"


# ---------- asked of Jarvis himself ----------
def hands(tmp_path, monkeypatch, *chats, has=()):
    from test_chats import reader

    from jarvis import chat_files

    monkeypatch.setattr(chat_files.noted, "saved", lambda hands, paths: None)
    monkeypatch.setattr(chat_files, "downloads", lambda: tmp_path / "Downloads")
    r, app = reader(tmp_path, *chats, people=["Omar"], known='- Omar: whatsapp "Omar"\n')
    app.has = list(has)
    return r, app


def ask(r, words, text="save", to="Omar"):
    from jarvis.actions.runner import Action, Plan

    return r.run(Plan(actions=[Action("whatsapp_file", words, text=text, to=to)]))


def test_he_saves_a_file_and_asks_before_a_chat_shows_as_read(tmp_path, monkeypatch):
    from test_messages import chat

    r, app = hands(tmp_path, monkeypatch, chat("Omar"), has=["Essay.docx", "broken.zip"])
    assert ask(r, "essay") == "Saved Essay.docx to your Downloads, from your chat with Omar." and (tmp_path / "Downloads" / "Essay.docx").exists()
    assert "wouldn't let me download it" in ask(r, "broken") and "I see no file called maths" in ask(r, "maths") and "I can't find Hala" in ask(r, "", to="Hala")
    app.opened.clear()
    app.chats = [chat("Omar", "Essay.docx", 1)]
    assert "shows Omar you've read it. Shall I?" in ask(r, "") and not app.opened
    assert "Saved" in r.answer_pending("yes") and app.opened == ["Omar"]


def test_he_sends_one_of_the_users_files_after_a_yes(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from test_messages import chat

    from jarvis import which_file

    r, app = hands(tmp_path, monkeypatch, chat("Omar"))
    mine = tmp_path / "Physics IA.docx"
    mine.write_text("x")
    monkeypatch.setattr(which_file, "one", lambda said, files, ias=None: SimpleNamespace(path=str(mine), name=mine.name) if "physics" in said else None)
    said = ask(r, "my physics IA", "send")
    assert "Physics IA.docx" in said and "Shall I send it?" in said and "Omar" in said and not app.sent
    r.answer_pending("yes")
    assert app.sent == [("Omar", mine)]
    assert "couldn't find my zebra" in ask(r, "my zebra", "send") and "not to a group" in ask(r, "my physics IA", "send", to="the group") and len(app.sent) == 1


@pytest.mark.parametrize("photo", [True, False])
def test_a_file_that_arrives_during_the_download_is_never_replaced(tmp_path, monkeypatch, photo):
    from types import SimpleNamespace
    from jarvis import whatsapp_files as files

    path = tmp_path / "Receipt.pdf"
    page = SimpleNamespace(eval=lambda js: ["image/png", "YWJj"], call=lambda *a, **kw: None)

    def claim(*args):
        path.write_bytes(b"mine")
        return path

    def download(folder):
        got = folder / "Receipt.pdf"
        got.write_bytes(b"other")
        return got

    monkeypatch.setattr(files, "_put", claim)
    monkeypatch.setattr(files, "_from_menu", lambda *a: False)
    monkeypatch.setattr(files, "_click", lambda *a: True)
    monkeypatch.setattr(files, "_come", download)
    files.fetch(page, dict(id="m", photo=photo, file="Receipt.pdf", mine=True), tmp_path)
    assert path.read_bytes() == b"mine"


def test_a_lost_file_send_click_is_uncertain_and_must_not_be_retried(monkeypatch):
    from jarvis import whatsapp

    class Page:
        previews = iter([None, {"x": 1, "y": 2, "count": 1}])

        def eval(self, expression):
            assert expression == whatsapp.PREVIEW
            return next(self.previews, {"x": 1, "y": 2, "count": 1})

        def call(self, command, **kw):
            if kw["type"] == "mouseReleased":
                raise whatsapp.PageError("connection lost")

    monkeypatch.setattr(whatsapp, "attach", lambda page, file: True)
    app = whatsapp.WhatsApp(None, sleep=lambda _: None)
    assert app._drop_in(Page(), "Notes.docx", {}) == ""


def test_a_moving_send_button_never_gets_a_file_click(monkeypatch):
    from jarvis import whatsapp

    class Page:
        count = 0
        clicked = []

        def eval(self, expression):
            self.count += 1
            return None if self.count == 1 else {"x": self.count, "y": 2, "count": 1}

        def call(self, command, **kw):
            self.clicked.append(command)

    monkeypatch.setattr(whatsapp, "FILE_SECONDS", 0.01)
    monkeypatch.setattr(whatsapp, "attach", lambda page, file: True)
    app = whatsapp.WhatsApp(None, sleep=lambda _: None)
    monkeypatch.setattr(app, "_gone", lambda *args: "sent")
    with pytest.raises(ChromeError):
        app._drop_in(Page(), "Notes.docx", {})
    assert not Page.clicked


def test_a_queued_choice_cannot_open_a_different_whatsapp_chat(tmp_path, monkeypatch):
    from test_messages import chat

    r, app = hands(tmp_path, monkeypatch, chat("Mina Dawn"), chat("Mina Dale"), has=["Notes.docx"])
    assert "Which" in ask(r, "notes", to="Mina")
    r.received_at = 0
    r.answer_pending("the first one")
    assert not app.opened
