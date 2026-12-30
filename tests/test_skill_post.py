"""What a skill sends on WhatsApp goes through Jarvis: only to whom the user named, and never twice (skill_post.py)."""
import json
import threading
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_skills import DONE, FakeClaude, finish, skills

from jarvis.actions.pc import ActionError, NotSent, WhichOne
from jarvis.claude_backend import ClaudeCode, ClaudeError
from jarvis.errand_post import Post
from jarvis.later import Marks
from jarvis.own_chrome import ChromeError
from jarvis.skill_post import SkillPost, _asked_for, agreed
from jarvis.whatsapp_files import PartlyGone, send_with

ASKED = "Use the grader skills to grade all of Omar's things we've done. Then, send him a report on each."


class App:
    """WhatsApp, as far as sending goes."""
    def __init__(self):
        self.went, self.trouble = [], {}

    def send_file_to(self, name, file, still=None):
        if Path(file).name in self.trouble:
            raise ChromeError("WhatsApp didn't take the file, so nothing was sent.")
        self.went.append((name, Path(file).name))
        return "delivered"

    def send_to(self, name, text, still=None):
        self.went.append((name, text))
        return "delivered"


class Hands:
    """The runner."""
    def __init__(self):
        self.app, self.concerns, self.deeds, self.outlook = App(), [], SimpleNamespace(did=lambda *a, **k: None), None
        self.messages = SimpleNamespace(whatsapp=self.app, whose=self.whose, send_kept=self.send_kept)

    def whose(self, name):
        if name == "Sam":
            raise WhichOne("Sam", [("Sam Smith", "Sam Smith"), ("Sam Jones", "Sam Jones")])
        return {"name": name, "phone": "", "whatsapp": name}

    def send_kept(self, kept, text, files=()):
        try:
            return send_with(self.app, "", kept["whatsapp"], text, files)
        except PartlyGone:
            raise
        except ChromeError as e:
            raise NotSent(str(e)) from e

    def look_over(self, going):
        return self.concerns


@pytest.fixture
def desk(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    for n in ("Maths", "TOK", "Chemistry"):
        (folder / f"{n} report.pdf").write_bytes(b"%PDF-1.4 " + n.encode())
    hands, saved, lock = Hands(), [], threading.RLock()
    post, job = SkillPost(Post(hands, Marks(None))), {"request": ASKED, "folder": str(folder)}

    def send(to="Omar", text="Here are your reports.", files=("Maths report.pdf", "TOK report.pdf", "Chemistry report.pdf"), going=True):
        return post.send(job, {"to": to, "text": text, "files": list(files)}, lambda: going, lambda: saved.append(json.dumps(job)), lock)
    def answer(question, said):
        asked, yes = agreed(question, said)
        job.update(agreed=[*job.get("agreed", ()), *asked], yeses=[*job.get("yeses", ()), *yes])
    return SimpleNamespace(answer=answer, send=send, job=job, hands=hands, went=hands.app.went, saved=saved, folder=folder)


def test_three_files_and_the_words_go_once(desk):
    assert desk.send() == "Sent to Omar, with 3 files."
    assert desk.went == [("Omar", "Maths report.pdf"), ("Omar", "TOK report.pdf"), ("Omar", "Chemistry report.pdf"), ("Omar", "Here are your reports.")]
    for again in ({}, {"text": "Other words"}, {"text": "Other words", "files": ["TOK report.pdf"]}):
        with pytest.raises(ActionError, match="already"):
            desk.send(**again)
    assert len(desk.went) == 4 and '"sent"' in desk.saved[0]


def test_only_to_whom_the_user_named(desk):
    with pytest.raises(ActionError, match="hasn't asked"):
        desk.send("Hala")
    with pytest.raises(WhichOne):
        desk.send("Sam")
    desk.answer("Shall I send Hala the reports too?", "yes please")
    assert desk.send("Hala").startswith("Sent to Hala")
    assert {who for who, _ in desk.went} == {"Hala"}


@pytest.mark.parametrize("said,name,yes", [
    ("Send Omar the report", "Omar", True), ("Text it to Omar's phone", "Omar Saleh", True), ("grade it and whatsapp Omar", "Omar", True), ("send it to +962 79 123 4567", "0791234567", True),
    ("Grade Omar's essay", "Omar", False), ("Grade Omar's essay but don't send it to Omar", "Omar", False), ("Send Omar the report", "Hala", False), ("Grade it without sending Omar anything", "Omar", False),
    ("Yes, send Omar the three reports as texts instead of files. Don't grade anything again.", "Omar", True),
    ("use my ia grader skill on Omar's essay and tell me how it went", "Omar", False), ("grade the essay Sara sent me and let me know the mark", "Sara", False),
    ("send them to Sara but not to Omar", "Omar", False), ("send it to Sara not Omar", "Omar", False), ("send it to everyone except Omar", "Omar", False),
    ("send it to Omar, he will need it", "Will", False), ("mark my essay and send the result to Omar", "Mark", False), ("send it to Will", "Will", True),
    ("don't send it to Omar, send it to Sara", "Sara", True), ("don't send it to Omar, send it to Sara", "Omar", False), (ASKED, "Omar", True), ("send it to عمر", "عمر", True)])
def test_what_counts_as_asking(said, name, yes):
    assert _asked_for([said], name) is yes


@pytest.mark.parametrize("said,may", [("yes he's waiting for it", True), ("yes I already told you", True), ("yes to Omar", True), ("fine", True), ("yes please", True), ("to Omar", True), ("yes, and tell him well done", True),
                                      ("no", False), ("Are you sending Omar the report?", False), ("not yet", False), ("why Omar", False), ("yes but don't send it yet", False)])
def test_what_an_answer_allows(said, may):
    assert _asked_for(agreed("Shall I send Omar the reports?", said)[0], "Omar") is may


def test_whom_a_model_put_in_the_request_isnt_enough(desk):
    desk.job.update(request="Grade it and send it to Omar", said=["grade it and send it to him"])
    for _ in range(2):
        with pytest.raises(ActionError, match="Ask the user"):
            desk.send()
    with pytest.raises(ActionError, match="Don't ask again"):
        desk.send()
    desk.answer("Shall I send Omar the reports?", "yes")
    assert desk.send().startswith("Sent")


def test_more_files_than_fit_go_in_two(desk):
    (desk.folder / "Extra.pdf").write_bytes(b"x")
    desk.send(files=["Maths report.pdf"])
    assert desk.send(files=["Extra.pdf"]).startswith("Sent")


def test_a_rebuilt_file_goes_again_only_with_a_yes(desk):
    desk.send()
    (desk.folder / "TOK report.pdf").write_bytes(b"new")
    with pytest.raises(ActionError, match="already"):
        desk.send(text="New one", files=["TOK report.pdf"])
    desk.answer("Shall I send Omar the corrected TOK report as well?", "yes")
    assert desk.send(text="New one", files=["TOK report.pdf"]).startswith("Sent")


def test_files_only_from_the_jobs_folder(desk, tmp_path):
    (tmp_path / "private.pdf").write_bytes(b"x")
    for f in (str(tmp_path / "private.pdf"), "../private.pdf", "gone.pdf"):
        with pytest.raises(ActionError):
            desk.send(files=[f])
    with pytest.raises(ActionError):
        desk.send(files=["Maths report.pdf"], going=False)
    assert not desk.went


def test_what_didnt_go_may_be_tried_again_and_what_went_in_part_not(desk):
    desk.hands.app.trouble = {"Maths report.pdf"}
    with pytest.raises(ActionError, match="Nothing was sent"):
        desk.send()
    desk.hands.app.trouble = {"Chemistry report.pdf"}
    assert "Maths report.pdf and TOK report.pdf went, but Chemistry report.pdf" in desk.send()
    desk.hands.app.trouble = {}
    with pytest.raises(ActionError, match="already"):
        desk.send()


def test_a_second_look_is_put_to_the_user_once(desk):
    desk.hands.concerns = [SimpleNamespace(say="That file is Hala's.")]
    for _ in range(2):
        with pytest.raises(ActionError, match="Hala's"):
            desk.send()
    desk.answer("One of the files has Hala's name on it. Send it to Omar anyway?", "no")
    with pytest.raises(ActionError, match="Hala's"):
        desk.send()
    desk.answer("One of the files has Hala's name on it. Send it to Omar anyway?", "yes")
    assert desk.send().startswith("Sent")


def test_the_skill_is_given_the_tool_and_told(tmp_path):
    hands = Hands()

    class Claude(FakeClaude):
        def work(self, prompt, *, folder, **kw):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "report.pdf").write_bytes(b"%PDF")
            server = next(iter(kw["servers"].values()))
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "send_whatsapp", "arguments": {"to": "Omar", "text": "Your report.", "files": [str(folder / "report.pdf")]}}}
            key = server["headers"]["Authorization"].replace("${JARVIS_ERRAND_KEY}", kw["env"]["JARVIS_ERRAND_KEY"])
            with urllib.request.urlopen(urllib.request.Request(server["url"], json.dumps(body).encode(), {"Authorization": key})) as r:
                self.said = json.load(r)["result"]["content"][0]["text"]
            return super().work(prompt, folder=folder, **kw)
    claude = Claude()
    s = skills(tmp_path, claude)
    s.post = SkillPost(Post(hands, Marks(None)))
    s.handle("use my IA grader skill on Omar's essay and send Omar the report")
    finish(s)
    prompt, _, kw = claude.jobs[0]
    assert claude.said == "Sent to Omar, with 1 file." and hands.app.went == [("Omar", "report.pdf"), ("Omar", "Your report.")]
    assert "never WhatsApp's website" in prompt and kw["allowed"] == ("mcp__jarvis__send_whatsapp",)


def test_without_whatsapp_nothing_changes(tmp_path):
    claude = FakeClaude()
    s = skills(tmp_path, claude)
    s.handle("use my IA grader skill on Omar's essay")
    finish(s)
    assert "send_whatsapp" not in claude.jobs[0][0] and "servers" not in claude.jobs[0][2]


def test_claude_code_is_told_it_may(monkeypatch, tmp_path):
    seen = {}
    code = ClaudeCode.__new__(ClaudeCode)
    monkeypatch.setattr(code, "_start", lambda args, *a: seen.update(args=args) or (_ for _ in ()).throw(RuntimeError()), raising=False)
    with pytest.raises(RuntimeError):
        code.work("x", folder=tmp_path, model="claude-opus", effort="low", timeout=1, allowed=("mcp__jarvis__send_whatsapp",))
    assert seen["args"][seen["args"].index("--allowedTools") + 1] == "mcp__jarvis__send_whatsapp"


def test_trying_a_skill_again_sends_nothing_twice(tmp_path):
    """The files went, and then Claude took too long."""
    hands, said = Hands(), []

    class Claude(FakeClaude):
        def work(self, prompt, *, folder, **kw):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "report.pdf").write_bytes(str(folder).encode())  # another one each time
            try:
                said.append(s.post.send(s.jobs[-1], {"to": "Omar", "text": f"Report {len(said)}", "files": ["report.pdf"]}, lambda: True, lambda: None, s._lock))
            except ActionError as e:
                said.append(str(e))
            return super().work(prompt, folder=folder, **kw)
    claude = Claude()
    claude.error = ClaudeError("too slow", "timeout")
    s = skills(tmp_path, claude)
    s.post = SkillPost(Post(hands, Marks(None)))
    s.handle("use my IA grader skill on the essay and send Omar the report")
    assert "Report.pdf went to Omar on WhatsApp." in finish(s)
    claude.error = None
    s.handle("try the skill again")
    finish(s)
    assert len(hands.app.went) == 2 and "already" in said[1] and "not to be sent again" in claude.jobs[1][0]


def test_he_says_himself_what_he_cant_be_sure_of(tmp_path):
    claude = FakeClaude()
    s = skills(tmp_path, claude)
    s.handle("use my IA grader skill on the essay")
    s.jobs[-1]["sent"] = [{"key": "o", "name": "Omar", "text": "x", "files": ["1"], "names": ["report.pdf"], "yeses": 0, "got": ""}]
    assert "I can't tell whether all of report.pdf went to Omar" in finish(s)


def test_the_users_own_words_count_not_a_models(tmp_path):
    s = skills(tmp_path, FakeClaude({**DONE, "question": "Shall I send Omar the report?"}, DONE))
    s.handle("use my IA grader skill on the essay")
    finish(s)
    s.answer("yes, send it to Omar", words="is it any good")
    finish(s)
    assert s.jobs[-1]["agreed"] == [] and s.jobs[-1]["yeses"] == [] and "words" not in s.jobs[-1]


def test_a_longer_number_containing_the_requested_number_is_not_a_recipient():
    assert not _asked_for(["Send it to 079 555 01234"], "079 555 0123")


@pytest.mark.parametrize("words", ["Send Lina the notes about Rami", "Send Rami's notes to Lina", "Send it to Lina. Rami will get his later."])
def test_a_person_mentioned_in_the_message_is_not_the_recipient(words):
    assert _asked_for([words], "Lina") and not _asked_for([words], "Rami")


def test_a_correction_does_not_confirm_the_original_recipient():
    asked, yes = agreed("Shall I send the report to Lina?", "Yes, but send it to Rami instead")
    assert not yes and not _asked_for(asked, "Lina") and _asked_for(asked, "Rami")


def test_a_skill_cannot_send_two_copies_of_a_file_in_one_call(desk):
    original = desk.folder / "Maths report.pdf"
    (desk.folder / "Copy.pdf").write_bytes(original.read_bytes())
    with pytest.raises(ActionError):
        desk.send(files=[original.name, "Copy.pdf"])
    assert not desk.went


def test_skill_cannot_send_a_different_file_after_the_review(desk):
    def review(going):
        (desk.folder / "Maths report.pdf").write_bytes(b"someone else's file")
        return []

    desk.hands.look_over = review
    with pytest.raises(ActionError):
        desk.send()
    assert not desk.went


@pytest.mark.parametrize("answer", ["yes to Rami", "yes, send it to Rami", "Yes please, send it to Rami", "Yes please to Rami"])
def test_yes_addressed_to_another_person_does_not_confirm_a_send(answer):
    asked, yes = agreed("Shall I send the notes to Mina?", answer)
    assert not yes and not _asked_for(asked, "Mina")


def test_a_specific_surname_cannot_be_replaced_by_another(desk):
    desk.job["request"] = "Send the reports to Mina Vale"
    with pytest.raises(ActionError):
        desk.send("Mina Dawn")
    assert not desk.went


def test_a_quoted_send_command_in_a_message_does_not_authorize_a_second_recipient():
    assert not _asked_for(['Tell Lina "send the notes to Mina"'], "Mina")


def test_a_short_tool_name_cannot_override_the_surname_the_user_gave(desk):
    desk.job["request"] = "Send the reports to Mina Vale"
    desk.hands.messages.whose = lambda name: {"name": "Mina Dawn", "phone": "", "whatsapp": "Mina Dawn"}
    with pytest.raises(ActionError):
        desk.send("Mina")
    assert not desk.went


def test_a_yes_for_someone_else_cannot_invent_a_new_send_request():
    asked, yes = agreed("Shall I send Mina the notes?", "Yes to Rami")
    assert not yes and not _asked_for(asked, "Rami")


@pytest.mark.parametrize("words,to", [
    ("Send Mina the number 079 555 0142", "079 555 0142"),
    ("Send it to 079 555 0142 9", "079 555 0142"),
    ("Send it to 079 555 0142", "079 555 014"),
])
def test_only_the_whole_recipient_number_counts(desk, words, to):
    desk.job["request"] = words
    with pytest.raises(ActionError):
        desk.send(to)
    assert not desk.went


@pytest.mark.parametrize("short,requested,resolved", [
    ("مينا", "مينا ورد", "مينا قمر"),
    ("Mina", "Mina Al Ward", "Mina Al Qamar"),
    ("Mina Al", "Mina Al Ward", "Mina Al Qamar"),
])
def test_a_partial_lookup_cannot_discard_the_rest_of_a_recipient_name(desk, short, requested, resolved):
    desk.hands.messages.whose = lambda name: {"name": resolved, "phone": "", "whatsapp": resolved}
    desk.job["request"] = f"Send the reports to {requested}"
    with pytest.raises(ActionError):
        desk.send(short)
    assert not desk.went
    desk.job["request"] = f"Send the reports to {resolved}"
    assert desk.send(short).startswith("Sent")


@pytest.mark.parametrize("words", [
    "Tell Lina to send the notes to Mina",
    "Send the notes to Lina saying send this on to Mina",
    "Message Lina that she should forward it to Mina",
])
def test_a_relayed_instruction_does_not_approve_a_second_send(words):
    assert not _asked_for([words], "Mina")
    assert _asked_for([words], "Lina")


def test_that_can_also_be_the_attachment_in_a_direct_request():
    assert _asked_for(["Send that to Lina"], "Lina")


@pytest.mark.parametrize("requested,other", [
    ("مينا ورد", "مِينا ورد"), ("لينا أحمد", "لينا احمد"), ("Nila سَما", "Nila سما"),
])
def test_a_skill_cannot_use_a_search_spelling_as_arabic_send_permission(desk, requested, other):
    desk.job["request"] = f"Send the reports to {requested}"
    with pytest.raises(ActionError):
        desk.send(other)
    assert not desk.went
    assert desk.send(requested).startswith("Sent")
