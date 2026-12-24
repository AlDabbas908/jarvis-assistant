"""An older copy keeps the settings config.yaml used to have (carried.py)."""
import yaml

from jarvis.carried import MARK, carry
from jarvis.config import ROOT, on_top, read_settings


def copy(tmp_path, used=True, own=None, edit=lambda text: text):
    (tmp_path / "config.yaml").write_text(edit((ROOT / "config.yaml").read_text("utf-8")), encoding="utf-8")
    if own:
        (tmp_path / "settings.yaml").write_text(yaml.safe_dump(own), encoding="utf-8")
    work = tmp_path / "workspace"
    work.mkdir()
    if used:
        (work / ".jarvis_memory.json").write_text("{}", encoding="utf-8")
    return work


def test_a_copy_in_use_keeps_what_it_had(tmp_path):
    work = copy(tmp_path)
    assert carry(work, tmp_path) == ["messages.country_code", "quiz.level", "debate.level", "paper.sections"]
    now = on_top(yaml.safe_load((tmp_path / "config.yaml").read_text("utf-8")), read_settings(tmp_path))
    assert now["messages"]["country_code"] == 962 and now["quiz"]["level"] == "IB Diploma" and now["quiz"]["questions"] == 5 and now["paper"]["sections"][0] == "home"


def test_only_once_and_never_over_a_choice_of_the_users(tmp_path):
    work = copy(tmp_path, own={"quiz": {"level": ""}, "user_name": "boss"}, edit=lambda t: t.replace('country_code: ""', "country_code: 44"))
    assert carry(work, tmp_path) == ["debate.level", "paper.sections"]
    assert read_settings(tmp_path)["quiz"] == {"level": ""} and read_settings(tmp_path)["user_name"] == "boss"
    (tmp_path / "settings.yaml").unlink()
    assert carry(work, tmp_path) == [] and not (tmp_path / "settings.yaml").exists()


def test_a_new_copy_starts_neutral(tmp_path):
    work = copy(tmp_path, used=False)
    assert carry(work, tmp_path) == [] and (work / MARK).exists() and not (tmp_path / "settings.yaml").exists()
    (work / ".jarvis_memory.json").write_text("{}", encoding="utf-8")
    assert carry(work, tmp_path) == []


def test_settings_that_cannot_be_read_are_left_alone(tmp_path):
    work = copy(tmp_path)
    (tmp_path / "settings.yaml").write_text("a: [", encoding="utf-8")
    assert carry(work, tmp_path) == [] and not (work / MARK).exists() and (tmp_path / "settings.yaml").read_text("utf-8") == "a: ["
