"""Keys to read, never to press. No real window, account, speaker or input device."""
from datetime import date
from types import SimpleNamespace

import pytest
import together

from jarvis.actions.windows import Window
from jarvis.app_shortcuts import app_name, matching, understand
from jarvis.codex_backend import CodexError
from jarvis.codex_server import as_messages
from jarvis.conversation import hidden, shown
from jarvis.hud.blocks import blocks
from jarvis.in_front import InFront
from jarvis.mac.native import exe_of
from jarvis.quick_ask import current
from jarvis.services import SOL
from jarvis.shortcut_lists import CHECKED, PAGES, SHORTCUTS

HERE = "What are the shortcuts here?"
PRIVATE = "Send a message to 079 555 0123"
PAGE = "https://help.lumino.example/keys"


def front(brain, exe, mac=False):
    brain.app_shortcuts.mac = mac
    brain.app_shortcuts.front = InFront(SimpleNamespace(
        front=lambda: 5, windows=lambda: [Window(3, "Another window", "chrome.exe"), Window(5, PRIVATE, exe, "/private/notes")]))


def table(card):
    return next(b["rows"] for b in blocks(shown(card["text"])) if b["t"] == "table")


def test_every_list_has_a_source_and_distinct_keys_on_each_supported_platform():
    assert date.fromisoformat(CHECKED)
    assert set(PAGES) == set(SHORTCUTS)
    for name, rows in SHORTCUTS.items():
        assert PAGES[name] and all(page.startswith("https://") for page in PAGES[name])
        assert len(rows) == (3 if name == "Steam" else 10)
        assert len({row[0] for row in rows}) == len(rows)
        for i, absent in [(1, ("Notes", "Finder", "Safari", "macOS")), (2, ("Windows", "Notepad", "File Explorer"))]:
            keys = [row[i] for row in rows if row[i]]
            assert len(keys) == len(set(keys)) == (0 if name in absent else len(rows)), name
            assert all(("Cmd" not in key and "Option" not in key) if i == 1 else ("Win" not in key and "Alt" not in key) for key in keys)
            for row in rows:
                assert matching([(r[0], r[i]) for r in rows], row[0]) == [(row[0], row[i])]


@pytest.mark.parametrize("exe,app", [
    ("WINWORD.EXE", "Word"), ("POWERPNT.EXE", "PowerPoint"), ("EXCEL.EXE", "Excel"), ("olk.exe", "Outlook"),
    ("msedge.exe", "Edge"), ("explorer.exe", "File Explorer"), ("Code.exe", "VS Code"), ("ms-teams.exe", "Teams"),
    ("SteamWebHelper.exe", "Steam"), ("AcroRd32.exe", "Adobe Reader"), ("Acrobat.exe", "Adobe Reader"),
    ("Adobe Premiere Pro.exe", "Premiere Pro"), ("Photoshop.exe", "Photoshop"), ("WhatsApp.Root.exe", "WhatsApp"),
])
def test_windows_names(exe, app):
    assert app_name(exe, False) == app


@pytest.mark.parametrize("name,app", [
    ("Finder", "Finder"), ("Microsoft Word", "Word"), ("Microsoft PowerPoint", "PowerPoint"), ("Google Chrome", "Chrome"),
    ("Visual Studio Code", "VS Code"), ("Notes", "Notes"), ("Safari", "Safari"), ("Microsoft Teams", "Teams"),
    ("zoom.us", "Zoom"), ("Adobe Photoshop 2026", "Photoshop"), ("Adobe Acrobat Reader DC", "Adobe Reader"),
])
def test_mac_names(name, app):
    assert app_name(exe_of(name), True) == app


@pytest.mark.parametrize("said", [
    "Show me your keyboard shortcuts", "What shortcuts do I have?", "Run my Homework shortcut", "My Apple shortcuts",
    "Change the quick box shortcut to Option Space", "Create a shortcut here", "What are the shortcuts?",
    "Press Ctrl T", "Open a new tab here", "Where do I click to export this?", "Show me how to turn on dark mode",
    "How do I solve this question here?", "How do I fix this error here?", "How do I start this exercise here?", "How do I get here?",
    "Tell Mum what are the shortcuts here", "What are the shortcuts here and send this?", "How do I copy here and then delete it?",
])
def test_leave_other_requests_alone(said):
    assert understand(said) is None


@pytest.fixture
def desk(tmp_path, monkeypatch):
    return together.everything(tmp_path, monkeypatch)


@pytest.mark.parametrize("mac", [False, True])
def test_card_and_voice_are_different(desk, mac):
    brain, did = desk
    front(brain, "chrome.exe", mac)
    reply = brain.instant(HERE)
    assert reply.details == {"local": "app_shortcuts"}
    assert "Chrome" in reply.card["title"] and ("macOS" if mac else "Windows") in reply.card["title"]
    assert len(table(reply.card)) == 10
    assert ("Cmd+Shift+T" if mac else "Ctrl+Shift+T") in reply.card["text"]
    assert ("Command" if mac else "Control") in reply.spoken
    assert "Reopen" in reply.spoken and "Open a new tab" in reply.spoken
    assert "Find on the page" not in reply.spoken and "Close the tab" not in reply.spoken
    assert PRIVATE not in repr(reply)
    assert not did.calls and not did.menus.pressed and not did.opened


@pytest.mark.parametrize("exe,mac,task,expected", [
    ("winword.exe", False, "make this bold", "Ctrl+B"), ("excel.exe", True, "insert a new sheet", "Shift+F11"),
    ("chrome.exe", False, "reopen the tab I just closed", "Ctrl+Shift+T"), ("msedge.exe", True, "open downloads", "Cmd+Option+L"),
    ("powerpnt.exe", True, "insert a new slide", "Cmd+Shift+N"), ("ms-teams.exe", False, "mute myself", "Ctrl+Shift+M"),
    ("zoom.us.exe", True, "raise my hand", "Option+Y"), ("explorer.exe", True, "make a new folder", "Cmd+Shift+N"),
    ("Code.exe", False, "comment out a line", "Ctrl+/"), ("Photoshop.exe", True, "duplicate a layer", "Cmd+J"),
    ("notepad.exe", False, "find and replace", "Ctrl+H"), ("outlook.exe", True, "forward a message", "Cmd+J"),
    ("WINWORD.EXE", True, "paste without formatting", "Cmd+Shift+V"), ("chrome.exe", False, "zoom in", "Ctrl+Plus"),
    ("steamwebhelper.exe", False, "drop a marker", "Ctrl+F12"),
    ("AcroRd32.exe", False, "go to the last page", "End"), ("chrome.exe", True, "switch to the next tab", "Cmd+Option+Right"),
])
def test_how_do_i_only_answers_one(desk, exe, mac, task, expected):
    brain, did = desk
    front(brain, exe, mac)
    reply = brain.instant(f"How do I {task} here?")
    assert reply and reply.details["local"] == "app_shortcuts"
    assert expected in reply.text and expected in reply.card["text"] and len(table(reply.card)) == 1
    assert not did.calls and not did.menus.pressed


def test_quick_box_uses_original_window(desk):
    brain, _ = desk
    front(brain, "excel.exe")
    token = current.set(SimpleNamespace(front=SimpleNamespace(window=3), files=[], id="here"))
    try:
        assert "Chrome" in brain.instant(HERE).card["title"]
    finally:
        current.reset(token)


@pytest.mark.parametrize("said", [
    "How do I find the derivative here?", "How do I show my working here?", "how do I add up these numbers here", "How do I open a bank account here?",
    "how do I send money here", "How do I turn on the heating here?", "How do I save money here?", "what's the shortcut to the airport from here"])
def test_a_question_about_the_page_or_the_town_is_not_about_keys(desk, said):
    brain, _ = desk
    front(brain, "chrome.exe")
    assert not brain.app_shortcuts.request(said)


def test_save_as_is_not_save(desk):
    brain, did = desk
    front(brain, "WINWORD.EXE")
    brain.app_shortcuts.look_up = False
    assert "Ctrl+S" in brain.instant("How do I save here?").text
    assert brain.instant("What's the shortcut to save as here?").card is None
    assert not did.calls


def test_system_shortcuts_even_with_no_front_window(desk):
    brain, _ = desk
    brain.app_shortcuts.front = None
    assert "Win+Shift+S" in brain.instant("Show me the Windows shortcuts").card["text"]
    assert "Cmd+Shift+5" in brain.instant("What are the keyboard shortcuts for macOS?").card["text"]
    assert "identify" in brain.instant(HERE).text


@pytest.mark.parametrize("source", ["phone", "whatsapp", "computer", "locked", "unsure"])
def test_front_window_stays_local(desk, source):
    brain, _ = desk
    brain.actions.last_moment.source = source if source in ("phone", "whatsapp", "computer") else "voice"
    if source == "phone":
        brain.away_speaker = SimpleNamespace(computer=False)
    brain.actions.pc.locked = lambda: source == "locked"
    brain.perhaps_not_me = source == "unsure"
    brain.app_shortcuts.front = SimpleNamespace(_window=lambda: pytest.fail("looked at the desktop"))
    reply = brain.instant(HERE)
    assert reply.card is None and "unlocked" in reply.text


@pytest.mark.parametrize("exe", ["bitwarden.exe", "applicationframehost.exe", "C:/private/name.exe", "Mail\nDelete.exe", ""])
def test_never_look_up_private_or_missing_windows(desk, exe):
    brain, _ = desk
    front(brain, exe)
    assert "identify" in brain.instant(HERE).text


class Search:
    def __init__(self, source=PAGE):
        self.asked = []
        self.rows = [{"action": f"Select brush {i}", "keys": f"Ctrl+F{i}"} for i in range(1, 13)]
        self.source = self.page = source

    def research(self, prompt, **kw):
        self.asked.append((prompt, kw["model"]))
        for msg in as_messages({"type": "webSearch", "id": "1", "results": [{"title": PRIVATE, "url": self.source}]}):
            kw["on_message"](msg)
        return {"url": self.page, "shortcuts": self.rows}


def look(brain, said=HERE):
    assert brain.instant(said) is None  # no slow search in instant, and no general planner
    decision = brain.local_route(said)
    assert decision.route == brain.route(said).route == "app_shortcuts" and not brain.can_stream(decision)
    return brain.answer(said, decision)


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_lookup_with_one_service_and_no_planner_or_log(tmp_path, monkeypatch, only):
    brain, did = together.everything(tmp_path, monkeypatch, only=only)
    front(brain, "lumino.exe")
    search = Search()
    brain.services.chatgpt = only == "chatgpt"
    if only == "claude":
        brain.services.claude.research = search.research
    else:
        brain.services._codex = lambda: search
    reply = look(brain)
    [(prompt, model)] = search.asked
    assert "Lumino" in prompt and "Windows" in prompt and PRIVATE not in prompt and "/private" not in prompt
    assert model == ("claude-sonnet" if only == "claude" else SOL)
    assert "looked it up" in reply.spoken and "brush 2" in reply.spoken and "brush 3" not in reply.spoken
    assert len(table(reply.card)) == 10 and "help.lumino.example" in reply.card["text"]
    assert not did.calls and not did.menus.pressed
    brain.stage.answered(HERE, reply)
    assert did.calls == [("card", reply.card["title"], reply.card["text"])]
    assert brain.stage.card["private"] and "brush" not in brain.stage.card["about"]
    for value in (reply.text, reply.spoken, reply.card["text"]):
        assert "brush" not in hidden(value)
    assert "brush" not in str(brain.history) and "brush" not in brain._plan_prompt("Next")
    assert "brush" not in str(reply.details) and not did.menus.pressed


def test_one_missing_action_and_untrusted_page(desk):
    brain, did = desk
    front(brain, "winword.exe")
    search = Search(PAGES["Word"][0])
    brain.services.claude.research = search.research
    search.rows = [{"action": PRIVATE, "keys": "Ctrl+A\nEnter"}, {"action": "Bad | row", "keys": "Ctrl+A"},
                   {"action": "Mac only", "keys": "Cmd+A"}, {"action": "Indent", "keys": "Ctrl+M"}, *search.rows]
    reply = look(brain, "What's the shortcut to indent here?")
    assert len(table(reply.card)) == 1 and "Ctrl+M" in reply.text and "looked it up" in reply.spoken
    assert PRIVATE not in repr(reply) and not did.calls
    search.page = "https://invented.example/keys"
    assert look(brain, "What's the shortcut to indent here?").card is None
    search.source = search.page
    assert look(brain, "What's the shortcut to indent here?").card is None  # seen, but not Microsoft's


def test_no_web_or_search_failure_never_invents_keys(desk):
    brain, did = desk
    front(brain, "lumino.exe")
    brain.services.claude.research = lambda *a, **kw: (_ for _ in ()).throw(CodexError(PRIVATE))
    reply = look(brain)
    assert reply.card is None and "tried" in reply.text and PRIVATE not in reply.text
    brain.services.claude = None
    assert "can't look it up" in look(brain).text
    brain.app_shortcuts.look_up = False
    assert "checked" in brain.instant(HERE).text
    assert not did.calls


def test_shortcut_disclosure_follows_the_lookup_setting(desk):
    from jarvis.known import LEAVES

    brain, _ = desk
    disclosure = next(g for g in LEAVES if g.to.startswith("Keyboard shortcut searches"))
    assert disclosure.on(brain) and "app name" in disclosure.what
    brain.app_shortcuts.look_up = False
    assert not disclosure.on(brain)


def test_spoken_lookup_delivers_the_card_and_logs_only_a_placeholder(desk):
    from live_tasks import Speaker
    from jarvis.main import respond

    brain, did = desk
    front(brain, "lumino.exe")
    search = Search()
    brain.services.claude.research = search.research
    speaker = Speaker()
    entry = respond(brain, speaker, HERE)
    assert entry["local"] == "app_shortcuts" and len(search.asked) == 1
    speech = " ".join(speaker.said)
    assert "looked it up" in speech and "brush 2" in speech and "brush 3" not in speech
    assert "brush 10" in brain.stage.card["text"]
    assert "brush" not in str(entry) and "Lumino" not in str(entry)
    assert [call[0] for call in did.calls] == ["card"]


def test_switch_off_hides_the_feature():
    from jarvis.brain import Brain
    from jarvis.config import load_config
    from test_actions import runner

    cfg = load_config()
    cfg.raw["app_shortcuts"] = {"enabled": False}
    brain = Brain(cfg, actions=runner(), ask=lambda *a, **k: pytest.fail("model"), claude=None)
    assert not brain.app_shortcuts
    assert "app_shortcuts" not in {f.key for f in brain.guide.features()}
    assert brain.instant(HERE) is None


def test_a_single_web_result_still_has_to_match_the_requested_action(desk):
    brain, did = desk
    front(brain, "winword.exe")
    search = Search(PAGES["Word"][0])
    brain.services.claude.research = search.research
    search.rows = [{"action": "Delete selection", "keys": "Delete"}]
    reply = look(brain, "What's the shortcut to indent here?")
    assert reply.card is None and "Delete" not in shown(reply.text) and not did.menus.pressed
