"""Where the new things of 1.1.0 meet: a question of one of them, and what another is asked meanwhile."""
import io
import types

import pytest

from together import everything, owner


def _photo() -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (640, 480), (200, 210, 190)).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def him(tmp_path, monkeypatch):
    return everything(tmp_path, monkeypatch)[0]


def test_interpreting_begins_with_the_camera_open(him):
    him.away_speaker = types.SimpleNamespace(computer=False, driving=False, far=True)
    him.vision.ready()
    him.photos.take(_photo(), live=True)
    assert him._past_the_camera("Interpret between English and Spanish") and not him._photo_decision("Interpret between English and Spanish", surely=True)
    assert him._photo_decision("What is this?", surely=True)


@pytest.mark.parametrize("meanwhile", ["Help me practise my presentation", "How did your self-test go?", "Make my own character", "Mark my past paper"])
def test_a_yes_is_no_answer_to_an_older_question_about_an_episode(him, meanwhile):
    owner(him, "Make me a 10 minute episode on ionic bonding")
    assert him.podcasts.waiting()
    owner(him, meanwhile)
    assert not him.podcasts.waiting()


@pytest.mark.parametrize("said", ["Mark my past paper", "Interpret between English and Spanish", "Test yourself", "Dear diary, we won the final", "Help me practise my presentation", "Throw a ball at 30 metres per second", "Quiz me on physics"])
def test_the_question_who_your_character_is_leaves_other_requests_alone(him, said):
    owner(him, "Make my own character")
    assert him.maker_of_characters.waiting
    assert not him.for_character(said)


def test_somebody_may_be_called_mark(him):
    owner(him, "Make my own character")
    him.maker_of_characters._for = "name"
    assert him.for_character("Mark") and not him.for_character("Mark my past paper")


def test_a_question_about_the_character_is_what_a_yes_is_to(him, monkeypatch):
    moved = []
    monkeypatch.setattr(him.actions, "moved_on", lambda *a: moved.append(1))
    him._about_character("make my own character")
    assert moved


def test_nothing_is_read_out_during_a_practised_talk(him):
    paused = []
    him.aloud = types.SimpleNamespace(on=True, pause=lambda: paused.append(1), on_phone=False)
    owner(him, "Help me practise my presentation")
    assert him.coach.on and paused
