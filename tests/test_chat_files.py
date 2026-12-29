"""The file in front, never a name read from a page. All apps, contacts and devices are stand-ins."""
from types import SimpleNamespace

import pytest
from test_chats import reader
from test_file_jobs import Front
from test_phone import jarvis as paired_phone  # noqa: F401
from test_whatsapp_files import ask, hands

from jarvis import whatsapp_files
from jarvis.conversation import hidden, shown
from jarvis.file_jobs import FileJobs


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_this_photo_is_settled_before_the_question(tmp_path, only):
    import live_tasks

    work = tmp_path / "work"
    work.mkdir()
    b, _ = live_tasks.make(work, only, ask=lambda *a, **k: pytest.fail("no model needed"))
    b.always_allow._since = b.always_allow.now()
    app = b.actions.messages.whatsapp
    app.people.append("Dad")
    first, other = tmp_path / "رحلة العقبة.jpg", tmp_path / "Next.jpg"
    first.write_bytes(b"one")
    other.write_bytes(b"two")
    front = Front(first)
    b.actions.file_jobs = b.file_jobs = FileJobs(in_front=front)
    said = b.instant("Send this photo to Dad").text
    assert all(s in shown(said) for s in (first.name, "a picture", "Dad", "WhatsApp", "Shall I send it?"))
    assert first.name not in hidden(said) + str(list(b.history)) + b.actions.pending.question + b.actions.pending.about
    assert not b.actions.pending.allow and b.actions.pending.leaving
    sent = lambda: [c for c in b.actions.pc.calls if c[0] == "whatsapp"]
    assert not sent()
    front.paths[:] = [str(other)]
    b.instant("yes")
    b.instant("yes")
    assert sent() == [("whatsapp", "Dad", first)]
    assert first.name not in b.deeds.about() + str(b.actions.trace)


def test_pick_one_file_then_one_person_then_confirm(tmp_path):
    r, app = reader(tmp_path, people=["Omar East", "Omar West"], known="")
    first, second = tmp_path / "Notes.docx", tmp_path / "Orbit.pdf"
    first.write_bytes(b"notes")
    second.write_bytes(b"essay")
    front = Front(first, second)
    r.file_jobs = FileJobs(in_front=front)
    which = ask(r, "this file", "send")
    assert "Which file" in which and first.name in which and second.name in which and not app.searched
    assert second.name not in hidden(which) + str(r.trace) + r.pending.question
    front.paths.clear()
    assert "Which Omar" in r.answer_pending("the second one") and not app.sent
    said = r.answer_pending("West")
    assert all(s in said for s in ("Orbit.pdf", "a PDF", "Omar West", "Shall I send it?"))
    assert not app.sent and not r.pending.allow
    r.answer_pending("yes")
    assert app.sent == [("Omar West", second)]


def test_same_contact_name_needs_a_number_and_then_a_yes(tmp_path):
    r, app = reader(tmp_path, people=["Omar", "Omar"], known="")
    mine = tmp_path / "Diary.pdf"
    mine.write_bytes(b"mine")
    r.file_jobs = FileJobs(in_front=Front(mine))
    assert "number" in ask(r, "this file", "send")
    said = r.answer_pending("079 555 0123")
    assert "Omar" in said and mine.name in said and "Shall I send it?" in said and not app.sent
    r.answer_pending("yes")
    assert app.sent == [("962795550123", mine)]


def test_only_pictures_fit_and_the_choice_is_bound_before_the_answer(tmp_path, monkeypatch):
    r, app = hands(tmp_path, monkeypatch)
    files = [tmp_path / name for name in ("Notes.pdf", "شاطئ.jpg", "جبال.jpg")]
    for path in files:
        path.write_bytes(b"picture")
    r.file_jobs = FileJobs(in_front=Front(*files))
    said = ask(r, "this photo", "send")
    assert "Notes.pdf" not in said and "شاطئ.jpg" in said and "جبال.jpg" in said
    files[2].write_bytes(b"changed")
    assert "changed" in r.answer_pending("جبال") and not app.sent
    r.file_jobs = FileJobs(in_front=Front(*files[:2]))
    assert "Shall I send it?" in ask(r, "this picture", "send")
    r.answer_pending("yes")
    assert app.sent == [("Omar", files[1])]


def test_no_send_during_the_undo_window(tmp_path, monkeypatch):
    r, app = hands(tmp_path, monkeypatch)
    path = tmp_path / "Beach.png"
    path.write_bytes(b"photo")
    r.file_jobs = FileJobs(in_front=Front(path))
    ask(r, "this file", "send")
    r.last_moment.hold = lambda leaving: False
    assert "Stopped" in r.answer_pending("yes") and not app.sent
    # Like other stopped messages this now waits for "send it". A stray yes cannot release it.
    r.last_moment.hold = lambda leaving: True
    assert r.pending.parked and r.answer_pending("yes") is None and not app.sent
    path.write_bytes(b"changed")
    assert "changed" in r.answer_pending("send it")
    assert not app.sent and not r.awaiting()


@pytest.mark.parametrize("how", ["edit", "replace", "delete", "link"])
def test_check_again_after_yes(tmp_path, monkeypatch, how):
    r, app = hands(tmp_path, monkeypatch)
    mine, other = tmp_path / "Trip.png", tmp_path / "Other.png"
    mine.write_bytes(b"abc")
    other.write_bytes(b"xyz")
    r.file_jobs = FileJobs(in_front=Front(mine))
    assert mine.name in ask(r, "this photo", "send")
    if how == "edit":
        mine.write_bytes(b"def")
    elif how == "replace":
        other.replace(mine)
    else:
        mine.unlink()
        if how == "link":
            mine.symlink_to(other)
    assert "changed or is no longer there" in r.answer_pending("yes")
    assert not app.sent and not r.awaiting()


def test_no_selection_never_uses_the_last_match_or_a_page(tmp_path, monkeypatch):
    from jarvis import which_file
    from jarvis.in_front import InFront
    from jarvis.saved import Open

    r, app = hands(tmp_path, monkeypatch)
    mine = tmp_path / "Photo.jpg"
    mine.write_bytes(b"photo")
    monkeypatch.setattr(which_file, "one", lambda *args: pytest.fail("no name lookup"))
    r.file_jobs = FileJobs(in_front=Front())
    assert "Which file" in ask(r, "this file", "send") and r.awaiting()
    r.file_jobs.in_front.paths.append(str(mine))
    r.answer_pending("yes")
    assert not app.sent
    w = SimpleNamespace(id=5, exe="chrome.exe", title="Photo.jpg - Google Chrome")
    desk = SimpleNamespace(front=lambda: 5, windows=lambda: [w], page=lambda w: SimpleNamespace(address="https://example.org/Photo.jpg"))
    doc = Open("Word", "Document1", "", True, True)
    front = InFront(desk, files=SimpleNamespace(index=SimpleNamespace(files=lambda: pytest.fail("no window titles"))),
                    office=SimpleNamespace(open_now=lambda: [doc]))
    r.file_jobs = FileJobs(in_front=front)
    assert "Which picture" in ask(r, "this picture", "send")
    w.exe, w.title = "outlook.exe", "Photo.jpg - Outlook"
    assert "Which file" in ask(r, "this file", "send")
    w.exe = "WINWORD.EXE"
    assert "never been saved" in ask(r, "this document", "send")
    doc.path = str(tmp_path / "Report.docx")
    assert "unsaved" in ask(r, "this file", "send")
    assert not app.sent and not app.searched


@pytest.mark.parametrize("name", ["workspace/notes.pdf", "sign-ins/notes.pdf", "Passwords.csv", "logins.txt", "notes.lnk",
                                  "notes.url", "notes.webloc", "folder.pdf", "link.pdf", "export.csv", ".env.txt", "large.pdf"])
def test_not_offered(tmp_path, monkeypatch, name):
    r, app = hands(tmp_path, monkeypatch)
    mine = tmp_path / name
    mine.parent.mkdir(exist_ok=True)
    if name == "folder.pdf":
        mine.mkdir()
    elif name == "link.pdf":
        other = tmp_path / "other.pdf"
        other.write_bytes(b"x")
        mine.symlink_to(other)
    elif name == "large.pdf":
        with mine.open("wb") as f:
            f.truncate(whatsapp_files.TOO_BIG + 1)
    else:
        mine.write_text("site,user,password" if name == "export.csv" else "x")
    r.file_jobs = FileJobs(in_front=Front(mine))
    said = ask(r, "this file", "send")
    assert ("can't send" in said or "too big" in said) and mine.name not in said
    assert not r.awaiting() and not app.sent and not app.readied


@pytest.mark.parametrize("app", ["explorer.exe", "WINWORD.EXE", "finder.exe", "safari.exe", "preview.exe"])
def test_saved_local_files_in_front(tmp_path, monkeypatch, app):
    from jarvis import in_front
    from jarvis.saved import Open

    r, wa = hands(tmp_path, monkeypatch)
    mine = tmp_path / ("Report.docx" if app == "WINWORD.EXE" else "Beach.jpg")
    mine.write_bytes(b"content")
    w = SimpleNamespace(id=1, exe=app, title="Don't use this name.pdf")
    front = in_front.InFront(SimpleNamespace(front=lambda: 1, windows=lambda: [w]),
                             office=SimpleNamespace(open_now=lambda: [Open("Word", mine.name, str(mine), False, True)]))
    monkeypatch.setattr(in_front, "IS_MAC", app in ("finder.exe", "safari.exe", "preview.exe"))
    monkeypatch.setattr(front, "_tab", lambda w: SimpleNamespace(Document=SimpleNamespace(SelectedItems=lambda: [SimpleNamespace(Path=mine)])))
    monkeypatch.setattr(in_front, "osa", lambda script: str(mine))
    monkeypatch.setattr(front, "_mac_document", lambda w: str(mine))
    r.file_jobs = FileJobs(in_front=front)
    said = ask(r, "this file", "send")
    assert mine.name in said and ("a Word document" if app == "WINWORD.EXE" else "a picture") in said
    assert not wa.sent
    r.answer_pending("no")
    assert not wa.sent and not r.awaiting()


def test_only_the_user_can_choose_the_file(tmp_path, monkeypatch):
    from jarvis import chat_files, which_file

    for words in ("send this file to my Mac", "send this photo to my phone", "send this photo to Dad by email",
                  "send this file to Omar's Jarvis", "send Omar this clip", "send Omar this file on Discord",
                  "send this photo to Dad and Mum", "send a message to Mum saying send Dad this file",
                  "send Dad my physics IA on WhatsApp", "send it to Dad", "send Omar the newest photo"):
        assert chat_files.asked(words) is None
    r, app = hands(tmp_path, monkeypatch)
    monkeypatch.setattr(which_file, "one", lambda *a: pytest.fail("a page can't choose a file"))
    r.heard = "Send this photo to Dad"
    assert "name of the file yourself" in ask(r, "Travel", "send")
    r.heard = "Read Omar's last message"
    assert "name of the file yourself" in ask(r, "Travel", "send")
    assert not app.sent and not r.awaiting()


def test_file_changed_while_whatsapp_loaded(tmp_path, monkeypatch):
    from jarvis.whatsapp import MIDDLE, WhatsApp

    r, wa = hands(tmp_path, monkeypatch)
    mine = tmp_path / "Beach.jpg"
    mine.write_bytes(b"one")
    r.file_jobs = FileJobs(in_front=Front(mine))
    assert mine.name in ask(r, "this photo", "send")

    def load(name, file):
        mine.write_bytes(b"changed")
        page = SimpleNamespace(eval=lambda js: {"x": 0, "y": 0} if js == MIDDLE else None,
                               call=lambda *a, **k: pytest.fail("must stop before the drop"))
        return WhatsApp(None)._drop_in(page, file, {})

    wa.send_file_to = load
    assert "changed" in r.answer_pending("yes") and not wa.sent


def test_only_the_asking_phone_can_confirm(paired_phone):  # noqa: F811
    from test_phone import ask as request, words

    b = paired_phone.brain
    b.file_jobs.in_front.paths = b.file_jobs.in_front.paths[:1]
    other = {"Authorization": "Bearer " + b.phone.let_in(b.phone.new_code(), "iPhone")}
    assert "Shall I send it?" in words(paired_phone.say("Send Mum this file"))[-1]
    status, body, _ = request(b.phone, "POST", "/api/say", {"text": "yes"}, **other)
    assert status == 200 and b"Nothing sent" in body and not any(c[0] == "whatsapp" for c in paired_phone.done.calls)
    assert "Shall I send it?" in words(paired_phone.say("Send Mum this file"))[-1]
    paired_phone.say("yes")
    assert len([c for c in paired_phone.done.calls if c[0] == "whatsapp"]) == 1


def test_quick_box_never_offers_a_file_inferred_from_a_title(tmp_path):
    from jarvis.in_front import InFront
    from jarvis.quick_ask import Front as Snapshot, Request

    inferred = str(tmp_path / "Inferred.pdf")
    attached = str(tmp_path / "Attached.pdf")
    front = InFront(None)
    request = Request("one", "box", "Send this file to Dad", False, Snapshot(kind="files", value=[inferred]))
    with request.here():
        assert front.look() == ("files", [inferred])
        assert front.look(sending=True) == ("", None)
        request.files = (attached,)
        assert front.look(sending=True) == ("files", [attached])
