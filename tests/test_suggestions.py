"""Jarvis offering to report trouble to his own project. The conversations marked "real" are from Mohammed's log."""
import pytest

from jarvis import main as jmain
from jarvis import suggestions as mod
from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.claude_backend import ClaudeError
from jarvis.config import load_config
from jarvis.suggestions import Suggestions

from test_projects import FakeClaude, make as make_projects


@pytest.fixture
def clock(monkeypatch):
    t = [1_800_000_000.0]
    monkeypatch.setattr(mod.time, "time", lambda: t[0])
    return t


def make(**kw):
    claude = FakeClaude()
    s = Suggestions(make_projects(claude), "Jarvis", **kw)
    s.sent = claude.sent
    s.claude = claude
    return s


def ex(text, reply="Very well, sir.", **kw):
    return {"text": text, "reply": reply, "route": "chat", "model": "m", "reason": "r", **kw}


def step(tool, **kw):
    return {"tool": tool, **kw}


CRASH = step("email_search", error="AttributeError: GetNamespace", traceback="...")


# --- when he offers --------------------------------------------------------------
@pytest.mark.parametrize("said", [
    "Why can't you send it?",                                            # real
    "Alright, could you redraft it? Why do I have to say that to you?",  # real
    "No, that's not what I asked for", "Jarvis, you didn't send it", "I already told you that", "You keep doing that",
    "This is so annoying",
])
def test_a_complaint_is_enough(said):
    offer = make().after(ex(said))
    assert "Jarvis project" in offer and "sir" in offer


@pytest.mark.parametrize("said", [
    "Write an email to Sam saying you didn't open the file", "Why do cats purr?", "Why don't you tell me a joke",
    "What does useless mean?", "Why do you think Rome fell?", "How do I tell him that's not what I meant",
    "Tell me why you can't divide by zero", "I meant the red one",
])
def test_ordinary_talk_is_not_trouble(said):
    assert make().after(ex(said)) is None


def test_a_crash_is_offered_once():  # real: the email search
    s = make()
    assert s.after(ex("Search my Outlook for it", "Something went wrong.", steps=[CRASH]))
    s._quiet_until = 0
    assert s.after(ex("Search my Outlook for it", "Something went wrong.", steps=[CRASH])) is None


def test_two_milder_signs_add_up():  # real: correcting "chemistry at CHAD"
    s = make()
    assert s.after(ex("I meant Chemistry HL as in higher level but...", "To correct it, say it all again.")) is None
    assert s.after(ex("No, it currently says Hadd, I meant H-L", "To fix it, say it all again."))


def test_the_same_request_again_and_a_refusal_add_up():  # real
    s = make()
    assert s.after(ex("Go ahead and send it.", "Sent to Abbas.", local="confirmation", steps=[{"confirmed": "?"}])) is None
    assert s.after(ex("Please check it went", "I'll look into that.")) is None
    assert s.after(ex("Please check it went.", "I can't confirm that from here."))


def test_old_trouble_is_forgotten(clock):
    s = make()
    s.after(ex("I meant HL"))
    clock[0] += mod.WINDOW + 1
    assert s.after(ex("I meant HL again")) is None


@pytest.mark.parametrize("kind", ["limit", "login", "missing", "timeout"])
def test_limits_and_sign_ins_are_not_his_to_improve(kind):
    s = make()
    for _ in range(3):
        assert s.after({"text": f"tell me about {_}", "error": "CodexError: x", "error_kind": kind}) is None


def test_corrections_that_worked_and_repeated_commands_are_fine():
    s = make()
    for _ in range(4):
        assert s.after(ex("volume up", "Volume up.", local="quick_command", steps=[step("volume", result="done")])) is None
        assert s.after(ex("I meant Chemistry HL", "It's open.", steps=[step("email_draft", result="ask")])) is None


def test_waits_for_a_better_moment():
    s = make()
    assert s.after(ex("Why can't you send it?"), hold=True) is None
    assert s.after(ex("Omar", "Which Omar, sir?")) is None
    assert "earlier trouble" in s.after(ex("Omar Hijazi"))


def test_does_not_nag(clock):
    s = make(wait_minutes=10)
    assert s.after(ex("Why can't you send it?"))
    assert s.handle("no thanks, not now") is None or not s.waiting()
    assert s.after(ex("Why won't you send it?")) is None
    clock[0] += 601
    assert s.after(ex("Why won't you send it?")) is None  # they said no: not again for a good while
    clock[0] += mod.AFTER_NO
    assert s.after(ex("Why won't you send it?"))
    s.offer = None  # neither yes nor no
    clock[0] += 601
    assert s.after(ex("Why won't you send it?"))


# --- going round in circles, and patience running out -----------------------------
def test_the_same_answer_three_times_is_a_loop():
    s = make()
    assert s.after(ex("Put my playlist on", "Which playlist do you mean, sir")) is None
    assert s.after(ex("The gym one", "Which playlist do you mean, sir.")) is None
    assert s.after(ex("Gym, the one for the gym", "Which playlist do you mean, sir."))


def test_asking_again_and_getting_the_same_answer_is_enough():
    s = make()
    assert s.after(ex("Put my gym playlist on", "I didn't find that playlist.")) is None
    assert s.after(ex("Put my gym playlist on", "I didn't find that playlist."))


def test_a_loop_of_questions_is_offered_after_the_last_one():
    s = make()
    for said in ("Put my playlist on", "The gym one", "The one for the gym"):
        assert s.after(ex(said, "Which playlist do you mean, sir?")) is None  # one question at a time
    assert s.after(ex("Never mind then", "Very good, sir."))


def test_one_answer_that_goes_round():
    assert make().after(ex("Tell me about Rome", "Rome is a city in Italy. " * 5))


def test_doing_the_same_thing_again_is_no_loop():
    s = make()
    for _ in range(5):
        assert s.after(ex("volume up", "I've turned the volume up.", local="quick_command", steps=[step("volume", result="done")])) is None
    for _ in range(2):
        assert s.after(ex("how long is left", "There are four minutes left, sir.", local="reminder")) is None


@pytest.mark.parametrize("said", [
    "You're so useless", "What is wrong with you?", "For the third time, open Spotify", "Are you even listening?", "Bro you're stupid", "Stop repeating yourself", "You already said that",
    "Ugh, you are such an idiot", "Stupid Jarvis", "How many times do I have to say it"])
def test_out_of_patience_with_him(said):
    assert make().after(ex(said))


def test_letting_off_steam_takes_two():
    s = make()
    assert s.after(ex("Oh my god", "Quite, sir.")) is None
    assert s.after(ex("Ugh, forget it", "Very good, sir."))


@pytest.mark.parametrize("said", [
    "Is he stupid?", "What does it mean when you give up?", "Tell Omar he's useless at padel", "Come on Eileen", "What is wrong with my essay?", "Are you broken up about it?",
    "Write that you are so annoying in the message", "How many times did Brazil win the World Cup?"])
def test_words_like_it_that_are_not_about_him(said):
    assert make().after(ex(said)) is None


def test_what_was_not_said_to_him_is_no_trouble():
    assert make().after(ex("You're so useless", not_for_me=True)) is None


# --- what is sent, and the answer ---------------------------------------------------
def offered():
    s = make()
    s.after(ex("Draft an email to Abbas", "The draft is open.", misheard="Draft an email to a bus",
               steps=[step("email_draft", result="ask", text="SECRET BODY", to="a@b.c")]))
    s.after(ex("What's in my inbox", "PRIVATE MAIL", steps=[step("email_unread", result="data")]))
    assert s.after(ex("Find it in Outlook", "Something went wrong.", steps=[CRASH]))
    return s


def test_the_report_has_what_happened_and_no_diagnosis(clock):  # a clock that stands still, as Windows' can
    s = offered()
    assert "I'll tell you" in s.handle("Yes please") or s.sent
    message = s.sent[0][1]
    assert '"Find it in Outlook"' in message and "failed: AttributeError: GetNamespace" in message
    assert "none of this is a diagnosis" in message and "Something I did failed unexpectedly" in message
    assert "PRIVATE MAIL" not in message
    assert "Draft an email to Abbas" not in message  # only from just before the trouble
    assert not s.waiting()


def test_email_text_is_left_out_and_mishearing_kept():
    s = make()
    s.after(ex("Why can't you do it?", "It's open.", misheard="Why can't Ewe do it",
               steps=[step("email_draft", result="ask", text="SECRET BODY", to="a@b.c")]))
    s.handle("yes")
    message = s.sent[0][1]
    assert "SECRET" not in message and "a@b.c" not in message
    assert "Step email_draft: asked first" in message and "Why can't Ewe do it" in message


@pytest.mark.parametrize("said", ["Yes", "Yes, please do.", "Go ahead", "By all means", "Sure, suggest it", "Yes, send it to the project", "Yes, andat.",
                                  "Please do", "You may"])
def test_yes_sends(said):
    s = offered()
    assert "Sent to the Jarvis project" in s.handle(said) and len(s.sent) == 1


@pytest.mark.parametrize("said", ["No", "No, leave it", "Not now", "Don't bother"])
def test_no_drops_it(said):
    s = offered()
    assert "leave it" in s.handle(said) and not s.sent and not s.waiting()


@pytest.mark.parametrize("said", ["What's the weather?", "Send the email", "Yes, send the email", "No, I meant Omar",
                                  "Yes, but tell Sam I'm late"])
def test_anything_else_moves_on(said):
    s = offered()
    assert s.handle(said) is None and not s.sent and not s.waiting()


def test_adding_to_it():
    s = offered()
    s.handle("Yes, and say it should search the sent folder too")
    assert 'The user added: "it should search the sent folder too"' in s.sent[0][1]


def test_the_offer_runs_out(clock):
    s = offered()
    clock[0] += mod.OFFER_SECONDS + 1
    assert s.handle("yes") is None and not s.sent


def test_asking_what_would_be_sent():
    s, up = offered(), []
    s.stage = type("Stage", (), {"put_up": lambda self, title, text: up.append(text)})()
    assert "on your display" in s.handle("What would you send them?")
    assert "GetNamespace" in up[0] and s.waiting()
    s.handle("yes")
    assert s.sent


def test_a_failed_send_can_be_tried_again():
    s = offered()
    s.claude.fail = ClaudeError("x", "login")
    assert "signed out" in s.handle("yes") and s.waiting()
    s.claude.fail = None
    assert "Sent" in s.handle("yes")


@pytest.mark.parametrize("said", [
    "Suggest that to the project", "Hey Jarvis, report this problem", "Can you pass this on to the Jarvis project?",
    "Well, take this chat log and go to the Jarvis project in Claude and let it improve this",  # real
])
def test_asking_outright(said):
    s = make()
    assert "nothing to suggest" in s.handle(said)
    s.after(ex("What time is it in Petra"))
    assert s.handle(said).endswith("Shall I?") and not s.sent
    s.handle("yes")
    assert "What time is it in Petra" in s.sent[0][1] and "asked me to report" in s.sent[0][1]


# --- through Jarvis ----------------------------------------------------------------
class Speaker:
    last_interrupted = False

    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text if isinstance(text, str) else " ".join(text))


class Outlook:
    """An email open and waiting."""
    has_draft = True
    sent = 0

    def send_draft(self):
        self.sent += 1
        return "Sent to Sam."

    def discard_draft(self):
        self.has_draft = False

    def sent_since(self, seconds):
        return False

    def open_draft(self):
        return None

    def shown_draft(self):
        return None


@pytest.fixture
def jarvis():
    cfg = load_config()
    cfg.raw["projects"] = {"links": {"Jarvis": "https://claude.ai/code/session_1"}}
    cfg.raw["router"]["mode"] = "rules"
    claude = FakeClaude()
    answers = ["It's Lima, sir."]

    def ask(prompt, **kw):
        if isinstance(answers[0], Exception):
            raise answers[0]
        return answers[0]
    b = Brain(cfg, ask=ask, claude=claude, actions=ActionRunner(None, Outlook(), settle_seconds=0))
    b.services.claude = None  # answers come from `ask`; the project still goes through `claude`
    b.speaker, b.fake, b.answers = Speaker(), claude, answers

    def say(text):
        b.speaker.said.clear()
        jmain.respond(b, b.speaker, text)
        return b.speaker.said
    b.say = say
    return b


def test_offer_follows_the_answer_and_yes_sends(jarvis):
    said = jarvis.say("Why can't you tell me the capital of Peru?")
    assert "It's Lima, sir." in said[-2] and "Jarvis project" in said[-1]
    assert jarvis.history[-1][1].endswith(said[-1])  # so "carry on" and the next prompt know
    assert not jarvis.fake.sent
    assert "Sent to the Jarvis project" in jarvis.say("Yes")[-1]
    assert "capital of Peru" in jarvis.fake.sent[0][1]


def test_no_offer_when_all_is_well(jarvis):
    assert jarvis.say("What's the capital of Peru?")[-1] == "It's Lima, sir."


def test_an_error_is_spoken_then_offered(jarvis):
    jarvis.answers[0] = RuntimeError("boom")
    assert "Jarvis project" in jarvis.say("What's the capital of Peru?")[-1]
    jarvis.say("yes")
    assert "RuntimeError: boom" in jarvis.fake.sent[0][1]


def test_yes_to_the_offer_does_not_send_a_waiting_email(jarvis):
    a = jarvis.actions
    a._ask("Shall I send it?", a.outlook.send_draft, sending=True)
    said = jarvis.say("Why can't you tell me the capital of Peru?")  # the email is put aside, not dropped
    assert "Jarvis project" in said[-1]
    jarvis.say("Yes")
    assert jarvis.fake.sent and not a.outlook.sent and a.awaiting()
    assert jarvis.say("Send it")[-1] == "Sent to Sam."


def test_never_mind_drops_only_the_offer(jarvis):
    a = jarvis.actions
    a._ask("Shall I send it?", a.outlook.send_draft, sending=True)
    jarvis.say("Why can't you tell me the capital of Peru?")
    assert jmain.handle_command("stop", "never mind", jarvis, jarvis.speaker)
    assert "leave it" in jarvis.speaker.said[-1] and a.awaiting() and a.outlook.has_draft


def test_not_offered_when_cut_off(jarvis):
    jarvis.speaker.last_interrupted = True
    assert "It's Lima, sir." in jarvis.say("Why can't you tell me the capital of Peru?")[-1]


def test_off_without_his_own_project_or_when_switched_off():
    cfg = load_config()
    cfg.raw["projects"] = {"links": {"Website": "https://claude.ai/code/session_1"}}
    kw = dict(ask=lambda *a, **k: "", claude=FakeClaude())
    assert Brain(cfg, actions=ActionRunner(None, None), **kw).suggestions is None
    cfg.raw["suggestions"] = {"project": "Website"}
    assert Brain(cfg, actions=ActionRunner(None, None), **kw).suggestions.project == "Website"
    cfg.raw["suggestions"]["enabled"] = False
    assert Brain(cfg, actions=ActionRunner(None, None), **kw).suggestions is None
