"""Whether a document is saved (jarvis/saved.py), with a made-up Word and a folder of made-up files."""
import os
from datetime import datetime, timedelta

import pytest

from jarvis.actions import Action, ActionRunner, Plan, planner_prompt
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.files import Files, Index
from jarvis.saved import Office, Open, Saved, asked
from jarvis.school import fix_levels

from test_actions import FakeOutlook, FakePC

NOW = datetime(2026, 12, 23, 1, 40)
TREE = {
    "Documents/Mohammed TOK essay draft 2026-11-10.docx": timedelta(minutes=2),
    "Documents/Budget.xlsx": timedelta(minutes=1),
    "Downloads/TOK Title 5 - Revised Essay.docx": timedelta(days=2),
    "Downloads/Friends/TOK essay Omar.docx": timedelta(seconds=30),
    "Documents/English essay.docx": timedelta(days=30),
}


class Word:
    """Office with these documents open."""
    def __init__(self, *docs, silent=()):
        self.docs, self.silent = list(docs), list(silent)

    def open_now(self):
        return self.docs


@pytest.fixture
def home(tmp_path_factory, monkeypatch):
    monkeypatch.setattr("jarvis.files._created", lambda st: st.st_mtime)
    folder = tmp_path_factory.mktemp("u")
    for name, ago in TREE.items():
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(name.encode())
        t = (NOW - ago).timestamp()
        os.utime(p, (t, t))
    return folder


def saved(home, *docs, silent=()):
    files = Files(Index([home / "Documents", home / "Downloads"], fresh_seconds=0), lambda p: None, lambda p: None, now=lambda: NOW)
    return Saved(files, Word(*docs, silent=silent), now=lambda: NOW)


@pytest.mark.parametrize("said,what", [
    ("Did you save the newest draft of my TOK essay?", "the newest draft of my tok essay"),
    ("Is my TOK essay saved?", "my tok essay"), ("Has my document been saved?", ""), ("Did it save?", ""),
    ("Did you save it in Word?", ""), ("So, did you save that?", ""), ("Is it saved yet?", ""), ("Where did you save it?", ""),
    ("Have you actually saved my economics IA?", "my economics ia"), ("Can you check if my essay is saved?", "my essay"),
    ("Is my presentation saved in my Documents folder?", "my presentation"),
    ("Save this song", None), ("Did you save this song?", None), ("Is my playlist saved?", None), ("Did you save the email?", None),
    ("Save my essay", None), ("What did I save yesterday?", None), ("How much money have I saved?", None), ("Did you save me a seat?", None),
])
def test_what_is_asked(said, what):
    assert asked(said) == what


def test_saved_and_closed(home):
    s = saved(home)
    said = s.handle("Did you save the newest draft of my TOK essay?")
    assert said == "Yes. Mohammed TOK essay draft 2026 11 10 is saved in your Documents, last changed today at 1:38 AM."
    assert s.files.just_found().name.startswith("Mohammed")  # "open it" opens that one


def test_open_with_changes(home):
    path = str(home / "Documents/Mohammed TOK essay draft 2026-11-10.docx")
    s = saved(home, Open("Word", os.path.basename(path), path, True, True))
    said = s.handle("is my TOK essay saved?")
    assert said.startswith("Not all of it.") and "aren't saved yet" in said and "today at 1:38 AM" in said
    assert s.handle("did it save?").startswith("Not all of it.")
    assert s.changed_in_office(path) is True and s.changed_in_office(str(home / "Documents/English essay.docx")) is None
    s.office.docs[0].changed = False
    assert "open in Word with nothing unsaved" in s.handle("is my TOK essay saved?")


def test_never_saved_online_and_gone(home):
    assert saved(home, Open("Word", "Document1", "", True, True)).handle("is it saved?") == \
        "No. Document1 is open in Word, but it has never been saved."
    online = Open("Word", "History essay.docx", "https://d.docs.live.net/x/History essay.docx", False, True)
    assert "saved online" in saved(home, online).handle("is my history essay saved?")
    assert saved(home, Open("Word", "Gone.docx", str(home / "Gone.docx"), False, True)).handle("is it saved?").startswith("I'm not sure.")


def test_nothing_to_go_on(home):
    s = saved(home)
    assert s.handle("did it save?") is None  # "it" could be anything
    assert "Which one" in s.check("")
    assert s.handle("Is my geography essay saved?") == "I can't find your geography essay saved in your folders, and it isn't open."
    assert "Word isn't answering" in saved(home, silent=["Word"]).handle("Is my TOK essay saved?")


def test_it_is_what_he_has_just_saved_with_the_mouse(home):
    s = saved(home)
    s._job = (NOW - timedelta(minutes=3)).timestamp()
    s.job_said = 'I saved a copy in your Documents as "Mohammed TOK essay draft 2026-11-10".'
    assert "Mohammed TOK essay" in s.handle("Did you save it?")  # not the budget, changed since


def test_a_friends_ia_does_not_pass_for_his(home):
    import test_ia

    ias, _ = test_ia.helper(home / "ia")
    test_ia.put(home / "ia" / "pc", "Mhd - Physics IA V5.docx", 9)
    test_ia.put(home / "ia" / "pc", "Physics IA V8.docx", 1)
    test_ia.put(home / "ia" / "pc", "Tariq Economics IA final.docx", 1)
    s = Saved(ias.files, Word())
    s.ias = ias
    said = s.handle("is my physics IA saved?")
    assert "Physics IA V5" in said and "not certain" not in said
    assert "Physics IA V5" in s.handle("did you save the newest draft of my physics IA?")
    assert "I'm not certain that one is yours" in s.handle("is my economics IA saved?")


def test_words_run_together():
    assert fix_levels("save that as the most recent draft of my TOKSA") == "save that as the most recent draft of my TOK essay"


# ---------- in a conversation ----------
class Screen:
    def run(self, goal, granted="", history=None):
        import types
        return types.SimpleNamespace(kind="done", text='I saved it in your Documents as "Mohammed TOK essay draft 2026-11-10". It opens fine in Word.')


def brain(home, *plans):
    cfg = load_config()
    prompts, plans = [], list(plans)

    def ask(prompt, *a, **k):
        prompts.append(prompt)
        return plans.pop(0)
    b = Brain(cfg, ask=ask, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0, screen=Screen()))
    s = saved(home)
    b.files = b.actions.files = s.files
    b.actions.saved = s
    return b, prompts


SAVE = '{"say": "", "sign_as": "", "actions": [{"tool": "use_screen", "target": "", "text": "Save the attachment", "to": "", "subject": "", "count": 0}]}'


def test_he_knows_what_he_has_done(home):
    from jarvis.router import Decision

    b, prompts = brain(home, SAVE, "Quite, sir.")
    b.answer("Please save that as the most recent draft of my TOK essay", Decision(b.actions_route, "test"))
    prompt = b.build_prompt("Hm.")
    assert "It opens fine in Word.\n(Steps that ran on the PC: use screen.)" in prompt and "Never take it back" in prompt
    b.actions.saved._job = (NOW - timedelta(minutes=3)).timestamp()
    reply = b.instant("Did you save it?")
    assert reply.details["local"] == "saved" and reply.text.startswith("Yes. Mohammed TOK essay")


def test_a_claim_with_no_steps_is_not_vouched_for(home):
    from jarvis.router import Decision

    b, _ = brain(home, '{"say": "Word saved it.", "sign_as": "", "actions": []}')
    b.answer("you opened it in word and it saved my document", Decision(b.actions_route, "test"))
    assert "Steps that ran" not in b.build_prompt("Hm.") and "Never take it back" not in b.build_prompt("Hm.")


def test_a_step_that_failed_is_not_vouched_for(home):
    from jarvis.router import Decision

    b, _ = brain(home, '{"say": "", "sign_as": "", "actions": [{"tool": "switch_to", "target": "Nowhere", "text": "", "to": "", "subject": "", "count": 0}]}')
    b.actions.pc.switch_to = lambda name: False
    b.answer("switch to Nowhere", Decision(b.actions_route, "test"))
    assert "Steps that ran" not in b.build_prompt("Hm.")


def test_the_planner_can_check(home):
    r = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)
    r.saved = saved(home)
    assert r.run(Plan(say="Word saved it.", actions=[Action("saved_check", "my TOK essay")])).startswith("Yes. Mohammed TOK essay")
    assert "saved_check" in planner_prompt("did it save?", user="sir", name="Jarvis")


def test_away_from_windows_nothing_is_open(monkeypatch):
    monkeypatch.setattr("jarvis.saved.IS_WINDOWS", False)
    assert Office().open_now() == []
