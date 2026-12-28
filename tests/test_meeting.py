"""Where the new things of 1.1.0 and 1.1.1 meet: a question of one of them, and what another is asked meanwhile."""
import io
import re
import time
import types
from pathlib import Path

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


def _message(him) -> list:
    """A message to Omar that waits for a yes."""
    sent = []
    him.actions._ask("To Omar: see you at six. Shall I send it?", lambda: sent.append(1) or "Sent.", sending=True)
    return sent


@pytest.mark.parametrize("errands", [True, False])
def test_whats_waiting_reports_the_message_without_authorising_it(him, errands):
    if not errands:
        him.errands = None
    sent = _message(him)
    waiting = him.actions.pending
    said = owner(him, "What's waiting for my yes?")
    assert "Omar" in said and "see you at six" in said and "Nothing is waiting" not in said
    assert him.actions.pending is waiting and not sent
    owner(him, "yes")
    assert not sent
    owner(him, "send it")
    assert sent == [1]


@pytest.mark.parametrize("meanwhile", ["Show off", "What's waiting to go?", "Cancel the scheduled message to Dad", "What's waiting for my yes?", "Set up the cloud", "Sign in to GitHub",
                                       "Show me your settings", "Set your pace to 1.3", "Cancel the shutdown", "Only ask the council when I ask", "Any news on my bug reports?"])
def test_a_yes_after_something_else_sends_no_message(him, meanwhile):
    sent = _message(him)
    owner(him, meanwhile)
    owner(him, "yes")
    assert not sent
    owner(him, "send it")
    assert sent


@pytest.mark.parametrize("asked, into", [("Quiz me on chemistry", "_quiz_answer"), ("Homework should be banned, prove me wrong", "_argue"), ("When do Barcelona play?", "_match_reply")])
def test_a_yes_in_a_quiz_or_a_debate_sends_no_message(him, monkeypatch, asked, into):
    sent = _message(him)
    monkeypatch.setattr(him, into, lambda *a, **k: None)
    him.answer(asked, him.local_route(asked))
    owner(him, "yes")
    assert not sent


def test_a_yes_still_sends_it_when_only_the_question_was_said_again(him):
    sent = _message(him)
    him.history.append(("tell Omar six", "To Omar: see you at six. Shall I send it?"))
    owner(him, "say that again")
    owner(him, "yes")
    assert sent


def test_the_command_centres_list_of_jobs_leaves_a_missions_alone():
    """Both call it "work". The centre's rules pushed what a mission's jobs are called to the far right, cut off."""
    static = Path(__file__).parent.parent / "jarvis/hud/static"
    assert '<ul class="work">' in (static / "centre.js").read_text(encoding="utf-8") and '<div class="work">' in (static / "mission.js").read_text(encoding="utf-8")
    assert not re.search(r"(?<!ul)\.work\b", (static / "centre.css").read_text(encoding="utf-8"))


# ---------- 1.1.1 ----------
def test_a_house_party_takes_the_question_along(him):
    """As party mode does: "house party protocol" is a mood, not another subject."""
    sent = _message(him)
    owner(him, "House party protocol")
    him.house_party.end()
    owner(him, "yes")
    assert sent


@pytest.mark.parametrize("meanwhile", ["What time is it?", "Why is the sky blue?"])
def test_an_offer_to_look_for_less_is_over_once_something_else_is_said(him, meanwhile):
    begun = []
    him.deals._offered, him.deals._later = ("Kindle", time.monotonic()), {"topic": "Kindle"}
    him.deals._begin = lambda *a, **k: begun.append(1) or "I'll look."
    owner(him, meanwhile)
    owner(him, "yes")
    assert not begun


def test_a_yes_straight_after_it_begins(him):
    begun = []
    him.deals._offered, him.deals._later = ("Kindle", time.monotonic()), {"topic": "Kindle"}
    him.deals._begin = lambda *a, **k: begun.append(1) or "I'll look."
    owner(him, "yes")
    assert begun


@pytest.mark.parametrize("what", ["subtitles", "partner", "coach"])
def test_he_leaves_himself_alone_while_they_are_at_something_together(what):
    """Nobody touches the mouse during a film with subtitles. That is no sign that the computer is left alone."""
    from jarvis.main import _together

    assert _together(types.SimpleNamespace(**{what: types.SimpleNamespace(on=True)}))
    assert not _together(types.SimpleNamespace(**{what: types.SimpleNamespace(on=False)}))


def test_a_party_only_counts_while_it_is_on_this_screen():
    """Escape takes it off, and it may be forgotten for days: he'd never try himself out again."""
    from jarvis.main import _together

    house, stage = types.SimpleNamespace(on=True), types.SimpleNamespace(party=True)
    assert _together(types.SimpleNamespace(house_party=house, stage=stage))
    stage.party = False
    assert not _together(types.SimpleNamespace(house_party=house, stage=stage))


@pytest.fixture
def ready(him):
    """He has asked what the legion is to do."""
    him.subtitles._listen = lambda *a, **k: None
    him.topics = []
    him.legion.start = lambda topic, **k: him.topics.append(topic) or "Sending the legion."
    assert "What shall I send them to do?" in owner(him, "Send the legion")
    return him


@pytest.mark.parametrize("said", ["subtitles off", "join my Discord call", "party's over", "find me this cheaper", "make my highlight reel", "plan my exam season", "what did he just say?", "quiz me on physics",
                                  "remember that my locker is 1234", "read this to me", "note this down: buy milk", "wait a second", "let me think", "practise Spanish with me"])
def test_what_is_for_another_part_of_him_isnt_sent_with_the_legion(ready, said):
    owner(ready, said)
    assert not ready.topics


@pytest.mark.parametrize("said", ["compare three cities for October", "the best laptop for school under 700 dollars", "find me a gaming PC under 700 dinars"])
def test_a_job_for_the_legion_still_goes(ready, said):
    owner(ready, said)
    assert ready.topics == [said]


def test_thinking_about_it_keeps_the_legion_ready_only_for_that(ready):
    owner(ready, "What time is it?")
    owner(ready, "the best laptop for school under 700 dollars")
    assert not ready.topics


def test_a_question_about_a_message_isnt_about_the_video_in_the_browser(him):
    him.ask_video.front = lambda: ("https://www.youtube.com/watch?v=abcdefghijk", "Levers")
    assert him._of_a_video("what does she say about friction?")[0]
    him.history.append(("read me my emails", "Mrs Khan wrote about the lab report."))
    assert him._of_a_video("what does she say about the deadline?")[0] is None
    assert him._of_a_video("what does she say about friction in this video?")[0]


def test_a_reel_is_what_was_talked_of_for_ten_minutes(him):
    asked = []
    him.reels.handle = lambda text, fresh=False: asked.append(fresh)
    him.history.append(("", "Your highlight reel is ready, sir."))
    him.reels.told_at = time.monotonic()
    him._about_reels("make it shorter")
    him.reels.told_at = time.monotonic() - 601
    him._about_reels("make it shorter")
    assert asked == [True, False]


def _practising(him):
    him.partner.turns, him.partner._last, him.partner.paused = [("hola", "¿Qué tal?")], time.time(), False
    him.partner.side = him.partner.speaks.side("es")
    assert him.partner.on


def test_a_debate_and_a_talk_take_over_from_practising(him):
    from jarvis.brain import Decision

    _practising(him)
    him.debate = types.SimpleNamespace(on=True, last=None, card=None, side="", pause=lambda: None)
    him.debate.last = None
    him._debated("zoos are cruel", "Then who would save the oryx?", Decision("debate", "a debate"), "x")
    assert not him.partner.on
    him.debate = None
    _practising(him)
    owner(him, "Help me practise my presentation")
    assert him.coach.on and not him.partner.on


@pytest.mark.parametrize("where", ["wrist", "driving"])
def test_a_language_isnt_practised_through_siri(him, where):
    him.away_speaker = types.SimpleNamespace(**{"computer": False, "wrist": False, "driving": False, where: True})
    assert "Siri" in owner(him, "Practise Spanish with me") and not him.partner.on
    _practising(him)
    assert him._bout() is not him.partner


def test_subtitles_go_off_in_the_middle_of_practising(him):
    _practising(him)
    off = []
    him.subtitles.handle = lambda text, away=False: off.append(text) or "They're off."
    him.partner.aside = True
    assert him._about_subtitles("subtitles off") and off
    him.partner.aside = False
    assert him._about_subtitles("subtitles off") is None


def test_a_yes_is_heard_in_english_while_practising(him):
    from jarvis.main import _practising as heard_as

    _practising(him)
    assert heard_as(him)
    _message(him)
    assert heard_as(him) is None


def test_the_report_is_the_last_one_of_all_three(him):
    """Research, the legion and the deal hunt all have one."""
    done = lambda at: [{"state": "done", "ended": at}]
    him.deals.jobs, him.legion.jobs = done("2027-01-02T00:00:00"), done("2027-01-01T00:00:00")
    assert not him.deals._older(him.deals.jobs[0])
    him.legion.jobs = done("2027-01-03T00:00:00")
    assert him.deals._older(him.deals.jobs[0])


def test_the_party_on_a_phone_stays_behind_its_other_pages():
    css = (Path(__file__).parent.parent / "jarvis/hud/static/phone/party.css").read_text(encoding="utf-8")
    assert '.steps #house, .table #house, body[data-state="pair"] #house { display: none; }' in css
