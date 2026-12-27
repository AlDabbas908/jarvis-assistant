"""Never making the user say it twice. The email case replays 2026-12-22, 13:21 to 13:23."""
import json
import threading
import types

import pytest
from test_actions import FakeOutlook, FakePC

from jarvis import main as jmain
from jarvis.actions import ActionRunner, planner_prompt, quick_actions
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.conversation import Conversation
from jarvis.notes import Notes
from jarvis.personality import weather_place
from jarvis.router import build_router_prompt
from jarvis.stream import SpeechStream

BODY = "Hi Abbas,\n\nCongratulations on getting a 7 in Chemistry HL!\n\nBest,"


def email(body=BODY, target="", to="Abbas Hourani"):
    return {"tool": "email_draft", "target": target, "text": body, "to": to, "subject": "Well done", "count": 0}


def act(tool, target="", text=""):
    return {"tool": tool, "target": target, "text": text, "to": "", "subject": "", "count": 0}


def plan(*actions, say="Certainly, sir.", sign_as=""):
    return json.dumps({"say": say, "actions": list(actions), "sign_as": sign_as})


class Model:
    """Gives the planned replies in order, and keeps the prompts. The chat model and the planner may be asked at the same time:
    each gets the first reply that is for it."""

    def __init__(self, *replies):
        self.replies, self.prompts, self._one = list(replies), [], threading.Lock()

    def __call__(self, prompt, **kw):
        with self._one:  # or the other takes a reply between finding one and taking it, and there is none left at that place
            self.prompts.append(prompt)
            mine = (i for i, r in enumerate(self.replies) if r.startswith("{") == bool(kw.get("output_schema")))
            return self.replies.pop(next(mine, 0))


def jarvis(tmp_path, *replies, real="Mohammed"):
    cfg = load_config()
    cfg.raw["user_real_name"] = real
    cfg.router["mode"] = "rules"
    runner = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0, real_name=real)
    model = Model(*replies)
    return Brain(cfg, ask=model, actions=runner, notes=Notes(tmp_path / "notes.md")), model


def say(brain, text, route="pc"):
    from jarvis.router import Decision

    quick = brain.instant(text)
    return quick.text if quick else brain.answer(text, Decision(route, "test")).text


def drafts(brain):
    return [c[3] for c in brain.actions.outlook.calls if c[0] == "draft"]


# ---------- the name at the end of an email ----------
def test_the_full_name_asked_for_is_kept_the_first_time_and_for_later_emails(tmp_path):
    """The model did write it, twice, and Jarvis cut it back to "Mohammed" both times."""
    brain, _ = jarvis(tmp_path, plan(email()), plan(say="What full name would you like, sir?"),
                      plan(email(BODY + "\nMohammed Alsalem", "open")), plan(email()))
    say(brain, "Send an email to Abbas Hourani congratulating him on getting a 7 in Chemistry HL.")
    assert drafts(brain)[-1].endswith("Best,\nMohammed")
    say(brain, "Eh, yes, but could you just put the best hammer in the burst, my full name at the end?")
    say(brain, "mohammed alsalem")
    assert drafts(brain)[-1].endswith("Best,\nMohammed Alsalem")
    say(brain, "Yes, send it")
    say(brain, "Email Omar that I'm late")
    assert drafts(brain)[-1].endswith("Best,\nMohammed Alsalem")

    later, model = jarvis(tmp_path, plan(email()))  # after a restart
    say(later, "Email Omar that I'm late")
    assert drafts(later)[-1].endswith("Best,\nMohammed Alsalem")
    assert 'signed "Mohammed Alsalem"' in model.prompts[0]


def test_sign_as_is_enough_without_the_name_in_the_body(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email(), sign_as="Mohammed Alsalem"))
    say(brain, "Email Abbas well done and sign it Mohammed Alsalem")
    assert drafts(brain) == [BODY + "\nMohammed Alsalem"]


def test_a_name_the_user_never_said_is_still_replaced(tmp_path):
    for real, want in (("Mohammed", BODY + "\nMohammed"), ("", BODY)):
        brain, _ = jarvis(tmp_path, plan(email(BODY + "\nMoSalem"), sign_as="MoSalem"), real=real)
        say(brain, "Email Abbas well done")
        assert drafts(brain) == [want]
    assert "MoSalem" not in (tmp_path / "notes.md").read_text() if (tmp_path / "notes.md").exists() else True


def test_the_recipient_never_becomes_the_signature(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email(BODY + "\nAbbas Hourani")), real="")
    say(brain, "Email Abbas Hourani well done")
    assert drafts(brain) == [BODY]


def test_another_name_is_for_that_email_only_unless_said_to_last(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email(), sign_as="Your Captain"), plan(email(target="open")), plan(email()),
                      plan(email(), sign_as="Mo"), plan(email()))
    say(brain, "Email Abbas well done and sign it your captain")
    assert drafts(brain)[-1].endswith("\nYour Captain")
    say(brain, "make it warmer")
    assert drafts(brain)[-1].endswith("\nYour Captain")
    say(brain, "Email Omar that I'm late")
    assert drafts(brain)[-1].endswith("\nMohammed")
    say(brain, "Email Omar again, and always sign my emails Mo")
    say(brain, "Email Omar that I'm early")
    assert drafts(brain)[-1].endswith("\nMo")


def test_lines_asked_for_under_the_name_are_kept(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email(BODY + "\nMohammed\nGrade 12\nAcme Corp")))
    say(brain, "Email Abbas well done and put grade 12 under my name")
    assert drafts(brain)[-1].endswith("Best,\nMohammed\nGrade 12")


def test_the_sign_off_can_be_told_or_written_in_the_notes(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email()))
    say(brain, "Remember that I sign my emails as Mohammed Alsalem")
    say(brain, "Email Abbas well done")
    assert drafts(brain)[-1].endswith("\nMohammed Alsalem")


# ---------- every step of a request ----------
STEPS = plan(email(), act("open", "Spotify"), act("volume", "mute"))


def test_steps_after_a_question_are_done_once_it_is_answered(tmp_path):
    brain, _ = jarvis(tmp_path, STEPS)
    say(brain, "Email Abbas well done, then open Spotify and mute the sound")
    assert not brain.actions.pc.calls
    said = say(brain, "Yes, send it")
    assert said.startswith("Sent to Ahmed.") and "Opening Spotify" in said
    assert [c[0] for c in brain.actions.pc.calls] == ["open", "volume"]


def test_no_to_one_step_still_does_the_others_but_cancel_drops_them(tmp_path):
    brain, _ = jarvis(tmp_path, STEPS, STEPS)
    say(brain, "Email Abbas well done, then open Spotify and mute the sound")
    say(brain, "No, don't send it")
    assert [c[0] for c in brain.actions.pc.calls] == ["open", "volume"]
    brain.actions.pc.calls.clear()
    say(brain, "Email Abbas well done, then open Spotify and mute the sound")
    assert "the rest" in say(brain, "Cancel that")
    assert not brain.actions.pc.calls


def test_two_questions_in_one_request(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email(), act("close_app", "Spotify"), act("volume", "mute")))
    say(brain, "Email Abbas well done, close Spotify and mute the sound")
    assert "Close Spotify?" in say(brain, "Yes, send it")
    say(brain, "Yes")
    assert [c[0] for c in brain.actions.pc.calls] == ["volume", "close"]  # what needs no yes wasn't held up by the question


def test_talking_about_something_else_keeps_the_steps(tmp_path):
    brain, _ = jarvis(tmp_path, STEPS, "Four, sir.")
    say(brain, "Email Abbas well done, then open Spotify and mute the sound")
    say(brain, "what's two plus two", "chat")
    say(brain, "send it")
    assert [c[0] for c in brain.actions.pc.calls] == ["open", "volume"]


def test_enter_after_typing_is_still_asked_about_when_carrying_on(tmp_path):
    brain, _ = jarvis(tmp_path, plan(act("close_app", "Spotify"), act("open", "Steam"), act("type_text", text="hi"),
                                     act("press_keys", "enter")))
    say(brain, "Close Spotify, then open Steam, type hi and press enter")
    assert "press enter?" in say(brain, "yes")
    assert ("press", "enter") not in brain.actions.pc.calls


def test_enter_is_asked_about_when_the_typing_was_before_the_question(tmp_path):
    brain, _ = jarvis(tmp_path, plan(act("open", "Steam"), act("type_text", text="hi"), act("close_app", "Spotify"),
                                     act("press_keys", "enter")))
    say(brain, "Open Steam, type hi, close Spotify and press enter")
    assert "press enter?" in say(brain, "yes")


def test_a_step_that_fails_does_not_lose_the_rest(tmp_path):
    brain, model = jarvis(tmp_path, plan(act("switch_to", "Teams"), act("volume", "mute")),
                          plan(act("open", "Spotify")))
    brain.actions.pc.switch_to = lambda what: False
    said = say(brain, "Switch to Teams and mute the sound")
    assert said == "Muted. One thing didn't work: I couldn't find a Teams window. Is it open?"
    assert brain.local_route("carry on").route == "pc"
    assert brain.local_route("do the rest").route == "pc"
    say(brain, "carry on")
    assert "haven't been done" in model.prompts[-1] and '"switch_to"' in model.prompts[-1] and '"volume"' not in model.prompts[-1]
    assert brain.local_route("carry on").route == "chat"  # nothing left over now


def test_changing_the_email_tells_the_planner_what_is_still_to_do(tmp_path):
    brain, model = jarvis(tmp_path, STEPS, plan(email(target="open"), act("open", "Spotify"), act("volume", "mute")))
    say(brain, "Email Abbas well done, then open Spotify and mute the sound")
    say(brain, "make it shorter")
    assert "haven't been done" in model.prompts[-1] and '"Spotify"' in model.prompts[-1]
    say(brain, "Yes, send it")
    assert [c[0] for c in brain.actions.pc.calls] == ["open", "volume"]


# ---------- remembering what was said ----------
def test_the_users_own_words_outlast_the_last_six_exchanges(tmp_path):
    brain, model = jarvis(tmp_path, "Noted.", plan(say="ok"))
    brain.history.append(("My cousin's surname is Khoury", "Noted, sir."))
    for i in range(8):
        brain.history.append((f"question {i}", f"answer {i}"))
    assert len(brain.history) == 6
    say(brain, "and so?", "chat")
    say(brain, "email my cousin", "pc")
    for prompt in model.prompts:
        assert "Khoury" in prompt and "question 0" in prompt and "answer 0" not in prompt


def test_old_words_are_let_go():
    c = Conversation(maxlen=1)
    now = [1000.0]
    c.clock = lambda: now[0]
    c.append(("secret plan", "ok")); c.append(("(a timer came due)", "Time's up")); c.append(("next", "ok"))
    assert c.earlier() == ["secret plan"]
    now[0] += 3 * 3600
    assert c.earlier() == []


def test_the_router_sees_what_was_just_said():
    prompt = build_router_prompt("the second one", load_config(), recent=[("Which Omar?", "Daoud or Hijazi?")])
    assert "Daoud or Hijazi?" in prompt


# ---------- "say it like this" ----------
class Speaker:
    def __init__(self):
        self.said, self.speaking, self.last_interrupted = [], threading.Event(), False

    def say(self, text):
        self.said += [text] if isinstance(text, str) else list(text)


def respond(brain, text):
    speaker = Speaker()
    log = []
    brain.log = types.SimpleNamespace(write=lambda event, **d: log.append(d), error=lambda *a, **k: None, enabled=False)
    jmain.respond(brain, speaker, text)
    return speaker.said, log[-1]


def test_a_job_that_reaches_the_chat_model_is_done_not_explained(tmp_path):
    brain, model = jarvis(tmp_path, "[[do]]", plan(act("volume", "mute"), say="Muted, sir."))
    said, entry = respond(brain, "silence the thing for me")
    assert said[-1] == "Muted, sir." and "[[" not in " ".join(said)
    assert entry["route"] == "pc" and entry["handed_over"] == "chat"
    assert [h[0] for h in brain.history] == ["silence the thing for me"]
    asked = next(p for p in model.prompts if "[[do]]" in p)  # the chat model: the plan is asked for at the same time
    assert "never say they will have to tell you again" in asked
    for old in ("in one go", "say it like this", "Say: email"):
        assert old not in asked


def test_an_answer_begun_while_routing_can_hand_over_too(tmp_path):
    cfg_replies = {"router": '{"route": "chat", "reason": "x"}'}
    brain, _ = jarvis(tmp_path)
    brain.cfg.router["mode"] = "llm"

    def ask(prompt, output_schema=None, **kw):
        if output_schema and "route" in output_schema["properties"]:
            return cfg_replies["router"]
        return plan(act("volume", "mute"), say="Muted, sir.") if output_schema else "[[do]]"
    brain.ask = ask
    said, entry = respond(brain, "silence the thing for me")
    assert said[-1] == "Muted, sir." and entry["handed_over"] == "chat"
    assert brain.actions.pc.calls == [("volume", "mute", 0)]


def test_the_marker_is_never_spoken():
    s = SpeechStream()
    for piece in ("Certainly, sir. ", "[[", "do]]"):
        s.feed(piece)
    s.close()
    assert list(s) == ["Certainly, sir."]


def test_without_actions_there_is_nothing_to_hand_over_to(tmp_path):
    brain = Brain(load_config(), ask=Model("x"), actions=None)
    assert "[[do]]" not in brain.build_prompt("open spotify")


def test_the_planner_is_told_to_do_every_step_and_not_ask_twice():
    p = planner_prompt("x", user="sir", name="Jarvis", earlier=["My cousin's surname is Khoury"])
    assert "every step" in p and "already said" in p and "Khoury" in p


@pytest.mark.parametrize("said", [
    "switch to Teams and mute the sound", "search for flights to London and then open Spotify",
    "google the best shawarma and email the list to Omar"])
def test_a_shortcut_never_swallows_the_second_step(said):
    assert quick_actions(said) is None


def test_the_weather_shortcut_leaves_the_second_step_to_the_planner():
    assert weather_place("what's the weather tomorrow and email it to Sam") is None
    assert weather_place("what's the weather tomorrow") == ""
    assert quick_actions("search for salt and pepper")[0].target == "salt and pepper"
