"""Opening something Jarvis misheard. From a real log: "Toddle" was heard as Taldun, Todel and Todl."""
import pytest

from jarvis.actions import pc as pc_module
from jarvis.actions.apps import closest, find_website
from jarvis.actions.pc import ActionError, WindowsPC
from jarvis.actions.runner import Action, ActionRunner, Plan
from jarvis.school import fix_levels

TODDLE = "https://web.toddleapp.com"
APPS = [{"Name": n, "AppID": n} for n in ("Spotify", "Google Chrome", "Word", "Notepad", "Discord", "Steam", "Calculator", "Telegram", "Photos")]


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(pc_module.webbrowser, "open", urls.append)
    return urls


def hands(tmp_path):
    return ActionRunner(WindowsPC(cache_file=tmp_path / ".jarvis_apps.json"), None, settle_seconds=0)


@pytest.mark.parametrize("heard, meant", [
    ("Can you open Taldun for me?", "Can you open Toddle for me?"),
    ("Todel, no, no, Todel, Todel, Todel", "Toddle, no, no, Toddle, Toddle, Toddle"),
    ("Can you open Todl on my school Chrome account?", "Can you open Toddle on my school Chrome account?"),
    ("Where is Taldun?", "Where is Taldun?"), ("Tell me a tall tale", "Tell me a tall tale"),
    ("Czechtoddle.", "Check Toddle."), ("Checktoddle", "Check Toddle"), ("Czechtadel", "Check Toddle"), ("Check Toddle", "Check Toddle"),
    ("Open Tidal", "Open Tidal"), ("Open Toddle", "Open Toddle"),
])
def test_toddle_is_heard(heard, meant):
    assert fix_levels(heard) == meant


def test_closest_name():
    for said in ("Taldun", "Todel", "Todal", "Taddle app"):
        assert closest(said, APPS) == "Toddle"
    assert closest("Spotifly", APPS) == "Spotify" and closest("Discard", APPS) == "Discord"
    for said in ("the essay", "zoom", "Minecraft", "Blender", "my homework folder", "cat", "Photoshop", "Obsidian", "Roblox"):
        assert closest(said, APPS) is None, said
    assert find_website("toddle app") == TODDLE


@pytest.mark.parametrize("answer", ["Yes.", "Yeah, Toddle.", "Toddle!", "No, no, Toldun, Toldun.", "Can you open Toldun for me?", "I said Toddle"])
def test_it_asks_then_opens_and_remembers(tmp_path, opened, answer):
    r = hands(tmp_path)
    assert r.quick("Can you open Toldun for me?") == "I can't find Toldun. Did you mean Toddle?"
    assert opened == []
    assert r.answer_pending(answer) == "Opening Toddle." and opened == [TODDLE]
    again = hands(tmp_path)  # after a restart it opens straight away
    assert again.quick("Open Toldun") and opened == [TODDLE, TODDLE] and not again.awaiting()


def test_no_opens_nothing_and_learns_nothing(tmp_path, opened):
    r = hands(tmp_path)
    r.quick("Open Toldun")
    r.answer_pending("No.")
    assert opened == [] and not r.awaiting() and r.pc.resolve("Toldun") is None


def test_another_request_instead_of_an_answer(tmp_path, opened):
    r = hands(tmp_path)
    r.quick("Open Toldun")
    assert r.answer_pending("What's the weather?") is None and opened == [] and not r.awaiting()


def test_the_rest_of_a_plan_waits_for_the_answer(tmp_path, opened):
    r = hands(tmp_path)
    said = r.run(Plan("Opening both.", [Action("open", "Toldun"), Action("search_web", "padel")]))
    assert said == "I can't find Toldun. Did you mean Toddle?" and opened == []
    r.answer_pending("yes")
    assert opened[0] == TODDLE and "padel" in opened[1]


def test_vague_things_still_go_to_the_model(tmp_path):
    r = hands(tmp_path)
    assert r.quick("open the thing I was working on") is None
    assert r.quick("open todal") is None  # not said as a name
    with pytest.raises(ActionError):
        r.pc.open("Blender")
