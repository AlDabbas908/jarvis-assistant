import json
import time
import types

import pytest

from jarvis.actions import ActionError, ActionRunner, Plan, Action, parse_plan, planner_prompt, quick_actions
from jarvis.actions.apps import closest, find_app, find_folder, find_setting, find_website
from jarvis.actions.pc import parse_keys
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.router import local_route

CFG = load_config()

START_APPS = [
    {"Name": "Spotify", "AppID": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"},
    {"Name": "Word", "AppID": "Microsoft.Office.WINWORD.EXE.15"},
    {"Name": "WordPad", "AppID": "wordpad"},
    {"Name": "Google Chrome", "AppID": "Chrome"},
    {"Name": "Microsoft Edge", "AppID": "MSEdge"},
    {"Name": "Visual Studio Code", "AppID": "vscode"},
    {"Name": "Steam", "AppID": "steam"},
]


class FakePC:
    def spotify_playlists(self):
        return []

    def spotify_playing(self):
        return False

    def __init__(self):
        self.calls, self.running_apps = [], {"spotify": ["Spotify.exe"]}

    def resolve(self, what):
        a = find_app(what, START_APPS)
        return ("app", a["Name"], a["AppID"]) if a else (("folder", what, "x") if find_folder(what) else None)

    def closest(self, what, an_app=False):
        return closest(what, START_APPS)

    def open(self, what):
        found = self.resolve(what)
        if not found:
            raise ActionError(f"I couldn't find an app, folder or site called {what}.")
        self.calls.append(("open", found[2]))
        return found[1]

    def running(self, name):
        return self.running_apps.get(name.lower(), [])

    def locked(self):
        return False

    def game_asked(self, text):  # these only look. No games here
        return None

    def game(self, what):
        return None

    def look_for(self, what):
        return None

    def volume_now(self):
        return None

    def front_title(self):
        return ""

    def windows_now(self):
        return {}

    def __getattr__(self, name):  # record any other call
        def rec(*args):
            self.calls.append((name, *args))
            return True if name == "switch_to" else "your Pictures, Screenshots folder"
        return rec


class FakeOutlook:
    def __init__(self):
        self.calls, self.has_draft = [], False

    def unread(self, n):
        self.calls.append(("unread", n)); return "You have 2 unread emails."

    def draft(self, to, subject, body, again=False):
        self.calls.append(("draft", to, subject, body)); self.has_draft = True
        return "The draft is open on screen. Shall I send it?"

    def send_draft(self):
        self.calls.append(("send",)); self.has_draft = False; return "Sent to Ahmed."

    def discard_draft(self):
        self.calls.append(("discard",)); self.has_draft = False

    def open_draft(self):
        return None

    def shown_draft(self):
        return None

    def sent_since(self, seconds):
        return False

    def last_sent(self):
        return None

    def about_last(self):
        return ""

    def calendar(self, day):
        self.calls.append(("calendar", day)); return "Nothing on your calendar today."


def runner():
    return ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)


@pytest.mark.parametrize("said,app", [
    ("spotify", "Spotify"), ("word", "Word"), ("chrome", "Google Chrome"), ("edge", "Microsoft Edge"),
    ("vs code", "Visual Studio Code"), ("spotfy", "Spotify"), ("zoom", None),
])
def test_find_app(said, app):
    a = find_app(said, START_APPS)
    assert (a["Name"] if a else None) == app


def test_find_app_with_the_maker_said_first():
    assert find_app("Microsoft Word", START_APPS)["Name"] == "Word"
    assert find_app("MS Word", START_APPS)["Name"] == "Word"
    assert find_app("Microsoft Paint", START_APPS) is None


def test_find_other_things():
    assert find_folder("my downloads") == "shell:Downloads"
    assert find_setting("wifi settings") == "ms-settings:network-wifi"
    assert find_setting("spotify") is None
    assert find_website("youtube") == "https://www.youtube.com"
    assert find_website("bbc.co.uk") == "https://bbc.co.uk"


def test_parse_keys():
    assert parse_keys("ctrl+shift+s") == [0x11, 0x10, ord("S")]
    assert parse_keys("alt tab") == [0x12, 0x09]
    with pytest.raises(ActionError):
        parse_keys("hyper+q")


@pytest.mark.parametrize("said,tool,target", [
    ("Hey Jarvis, open Spotify", "open", "spotify"),
    ("could you launch the calculator app please", "open", "calculator"),
    ("play lofi beats on youtube", "search_youtube", "lofi beats"),
    ("google best shawarma in amman", "search_web", "best shawarma in amman"),
    ("turn the volume up", "volume", "up"),
    ("set the volume to 40 percent", "volume", "set"),
    ("mute", "volume", "mute"),
    ("next song", "media", "next"),
    ("pause the music", "media", "pause"),
    ("take a screenshot", "screenshot", ""),
    ("lock my pc", "lock_pc", ""),
    ("close chrome", "close_app", "chrome"),
    ("Now open Chrome on this computer.", "open", "chrome"),
    ("pause the music on this PC", "media", "pause"),
    ("check my email", "email_unread", ""),
    ("do I have any new emails?", "email_unread", ""),
    ("what's on my calendar tomorrow", "calendar", "tomorrow"),
    ("restart the computer", "power", "restart"),
])
def test_quick_actions(said, tool, target):
    steps = quick_actions(said)
    assert steps and steps[0].tool == tool and steps[0].target == target


@pytest.mark.parametrize("said", [
    "open spotify and play my liked songs", "what is the capital of france",
    "write me a poem about the sea", "close the door", "how do I open a jar",
])
def test_not_quick(said):
    assert quick_actions(said) is None


@pytest.mark.parametrize("said", ["google it", "Google that for me", "search it up", "search that up please", "play it on YouTube", "search that on YouTube",
                                  "search for a file called essay", "search for the folder named taxes"])
def test_what_it_is_isnt_searched_for_as_a_word(said):
    assert quick_actions(said) is None


def test_searching_something_up():
    assert quick_actions("search up padel rules") == [Action("search_web", "padel rules")]
    assert quick_actions("google how to set up a tent") == [Action("search_web", "how to set up a tent")]


def test_quick_open_runs_and_unknown_app_goes_to_model():
    r = runner()
    assert r.quick("open spotify") == "Opening Spotify."
    assert r.pc.calls == [("open", START_APPS[0]["AppID"])]
    assert r.quick("open the thing I had yesterday") is None


@pytest.mark.parametrize("said", ["switch to dark mode", "go back to the last song", "close the curtains", "exit the game"])
def test_what_is_no_window_or_app_is_left_to_the_model(said):
    r = runner()
    r.pc.switch_to = lambda what: False
    assert r.quick(said) is None
    assert not r.trace and not r.undone() and not r.awaiting()
    assert r.quick("switch to spotify") == "I couldn't find a spotify window. Is it open?"  # an app he knows


def test_closing_an_app_waits_for_yes():
    r = runner()
    q = r.quick("close spotify")
    assert q.startswith("Close spotify?") and r.awaiting()
    assert not any(c[0] == "close" for c in r.pc.calls)
    assert r.answer_pending("yes, close it") == "Closed spotify."
    assert ("close", "spotify") in r.pc.calls and not r.awaiting()


def test_no_cancels_and_other_talk_drops_the_question():
    r = runner()
    r.quick("close spotify")
    assert "cancelled" in r.answer_pending("no, leave it").lower()
    r.quick("close spotify")
    assert r.answer_pending("what's the weather") is None and not r.awaiting()
    assert not any(c[0] == "close" for c in r.pc.calls)


def test_email_draft_needs_yes_before_sending():
    r = runner()
    plan = Plan("Drafting it now.", [Action("email_draft", to="Ahmed", subject="Late", text="Hi Ahmed, running late.")])
    said = r.run(plan)
    assert said.endswith("Shall I send it?")
    assert r.outlook.calls == [("draft", "Ahmed", "Late", "Hi Ahmed, running late.")]
    assert r.answer_pending("send it") == "Sent to Ahmed."
    assert r.outlook.calls[-1] == ("send",)


def test_declining_a_send_keeps_the_draft_unsent():
    r = runner()
    r.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="x", text="y")]))
    assert "left it" in r.answer_pending("no").lower()
    assert ("send",) not in r.outlook.calls and r.outlook.calls[-1] == ("discard",)


def test_plan_opens_then_types_and_reads_data():
    r = runner()
    said = r.run(Plan("Opening Word and typing that.", [Action("open", "word"), Action("type_text", text="Dear Sara")]))
    assert said == "Opening Word and typing that."
    assert r.pc.calls[-1] == ("type_text", "Dear Sara")
    assert r.run(Plan("Checking.", [Action("email_unread", count=3)])) == "Checking. You have 2 unread emails."


def test_failure_is_spoken_instead_of_the_plan_line():
    r = runner()
    said = r.run(Plan("Opening Zoom.", [Action("open", "zoom"), Action("type_text", text="hi")]))
    assert said == "I couldn't find an app, folder or site called zoom. " \
                   "The rest isn't done yet. Say carry on and I'll do it."
    assert not any(c[0] == "type_text" for c in r.pc.calls)


def test_parse_plan_ignores_unknown_tools():
    p = parse_plan(json.dumps({"say": "Done.", "actions": [
        {"tool": "open", "target": "Steam", "text": "", "to": "", "subject": "", "count": 0},
        {"tool": "run_shell", "target": "del C:\\", "text": "", "to": "", "subject": "", "count": 0}]}))
    assert [a.tool for a in p.actions] == ["open"]
    assert parse_plan("not json").actions == []


def test_planner_prompt_lists_tools_and_request():
    p = planner_prompt("email sara", user="sir", name="Jarvis", history=[("hi", "Hello.")])
    assert "email_draft" in p and "Request: email sara" in p and "User: hi" in p


class PlanAsk:
    def __init__(self, plan):
        self.plan, self.calls = plan, []

    def __call__(self, prompt, **kw):
        self.calls.append((prompt, kw))
        return self.plan


def test_brain_pc_route_plans_then_acts():
    r = runner()
    plan = json.dumps({"say": "Drafting it.", "actions": [
        {"tool": "email_draft", "target": "", "text": "Hi Omar, I'll be ten minutes late.", "to": "Omar",
         "subject": "Running late", "count": 0}]})
    ask = PlanAsk(plan)
    brain = Brain(CFG, ask=ask, actions=r)
    d = brain.route("email Omar and tell him I'll be ten minutes late")
    assert d.route == "pc"
    reply = brain.answer("email Omar and tell him I'll be ten minutes late", d)
    assert reply.text.endswith("Shall I send it?")
    _, kw = ask.calls[-1]
    assert kw["output_schema"]["required"] == ["say", "sign_as", "actions", "tied", "later"] and kw["sandbox"] == "read-only"
    yes = brain.instant("yes")
    assert yes.text == "Sent to Ahmed." and yes.decision.route == "pc"


def test_brain_quick_command_needs_no_model():
    ask = PlanAsk("{}")
    brain = Brain(CFG, ask=ask, actions=runner())
    reply = brain.instant("Jarvis, open Spotify")
    assert reply.text == "Opening Spotify." and ask.calls == []
    assert brain.instant("what time is it").model == "instant"  # ordinary instant answers still work


def test_brain_without_actions_still_works():
    brain = Brain(CFG, ask=PlanAsk("Forty two."), actions=None)
    assert brain.instant("open spotify") is None


def test_cancel_pending_from_stop_phrases():
    brain = Brain(CFG, ask=PlanAsk("{}"), actions=runner())
    assert brain.cancel_pending() is None
    brain.instant("close spotify")
    assert "cancelled" in brain.cancel_pending().lower()
    after = brain.instant("yes")
    assert after is None or "Closed" not in after.text


from jarvis.actions.runner import fix_signoffs, sign


@pytest.mark.parametrize("body,want", [
    ("Hi Omar,\n\nRunning late.\n\nBest,\nMoSalem", "Hi Omar,\n\nRunning late.\n\nBest,\nMohammed"),
    ("Hi Omar,\n\nRunning late.\n\nThanks, MoSalem", "Hi Omar,\n\nRunning late.\n\nThanks,\nMohammed"),
    ("Hi Omar,\n\nRunning late.\n\nKind regards,", "Hi Omar,\n\nRunning late.\n\nKind regards,\nMohammed"),
    ("Hi Omar,\n\nRunning late.", "Hi Omar,\n\nRunning late.\n\nBest,\nMohammed"),
    ("Hi Sara,\n\nThanks for everything!", "Hi Sara,\n\nThanks for everything!\n\nBest,\nMohammed"),
])
def test_sign_uses_real_name(body, want):
    assert sign(body, "Mohammed") == want


def test_sign_without_a_name_drops_account_names():
    assert sign("Hi,\n\nSee you.\n\nCheers,\nMoSalem", "") == "Hi,\n\nSee you.\n\nCheers,"
    assert sign("Hi,\n\nSee you there.", "") == "Hi,\n\nSee you there."


def test_fix_signoffs_in_writing_answers():
    text = "Here's a draft:\n\nDear Ms Lee,\n\nThank you.\n\nKind regards,\nMoSalem\n\nWant it more formal?"
    out = fix_signoffs(text, "Mohammed")
    assert "MoSalem" not in out and "Kind regards,\nMohammed\n\nWant it more formal?" in out
    assert fix_signoffs("Thanks for the help.", "Mohammed") == "Thanks for the help."


def test_drafted_email_is_signed_with_real_name():
    r = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0, real_name="Mohammed")
    r.run(Plan(actions=[Action("email_draft", to="Omar", subject="Late", text="Hi Omar,\n\nLate.\n\nBest,\nMoSalem")]))
    assert r.outlook.calls[0][3].endswith("Best,\nMohammed")


def test_planner_prompt_names_real_name_and_forbids_account_names():
    p = planner_prompt("email omar", user="sir", name="Jarvis", real_name="Mohammed")
    assert "The user's name is Mohammed" in p and "Never use a name from an" in p


def test_writing_route_answer_is_signed_with_real_name():
    import copy

    cfg = copy.copy(CFG)
    cfg.raw = {**CFG.raw, "user_real_name": "Mohammed"}
    brain = Brain(cfg, ask=PlanAsk("Dear landlord,\n\nThe boiler is fixed, thank you.\n\nBest,\nMoSalem"), actions=None)
    from jarvis.router import Decision

    r = brain.answer("draft an email to my landlord thanking him", Decision("writing", "test"))
    assert r.text.endswith("Best,\nMohammed")


from jarvis.actions.runner import confirm_reply


@pytest.mark.parametrize("said,kind", [
    ("yes", "yes"), ("Yes please.", "yes"), ("send it", "yes"), ("yeah go ahead and send it", "yes"),
    ("sure thing", "yes"), ("okay, do it now, sir", "yes"), ("yes, close it", "yes"),
    ("no", "no"), ("no, leave it", "no"), ("don't send it", "no"), ("not yet", "no"), ("cancel that", "no"),
    ("yes, but change the subject to lunch", "change"), ("sure, but make it shorter", "change"),
    ("no, send it to Sarah instead", "change"), ("wait, add that I'll be ten minutes late", "change"),
    ("what's the weather", None), ("open spotify", None),
])
def test_confirm_reply(said, kind):
    assert confirm_reply(said) == kind


def test_yes_but_change_never_sends_and_redoes_the_draft():
    r = runner()
    r.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="Late", text="Hi Ahmed, running late.\n\nBest,")]))
    assert r.awaiting()
    assert r.answer_pending("yes, but say I'll be twenty minutes late") is None
    assert ("send",) not in r.outlook.calls and r.outlook.calls[-1] == ("discard",)
    assert "Subject: Late" in r.changing and "running late" in r.changing


def test_brain_sends_a_change_to_the_planner_with_the_draft():
    plans = []

    def ask(prompt, **kw):
        plans.append(prompt)
        return json.dumps({"say": "Redrafted.", "actions": [
            {"tool": "email_draft", "target": "", "text": "Hi Ahmed, twenty minutes late.", "to": "Ahmed",
             "subject": "Late", "count": 0}]})

    brain = Brain(CFG, ask=ask, actions=runner())
    brain.actions.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="Late", text="Hi Ahmed, running late.")]))
    said = "yes but say twenty minutes"
    assert brain.instant(said) is None
    d = brain.route(said)
    assert d.route == "pc"
    reply = brain.answer(said, d)
    assert "running late" in plans[-1] and "nothing was sent" in plans[-1]
    assert ("send",) not in brain.actions.outlook.calls
    assert reply.text.endswith("Shall I send it?") and brain.actions.changing is None


@pytest.mark.parametrize("said", ["okay, never mind", "ok leave it", "yeah no", "okay stop", "ok, forget it",
                                  "okay wait", "sure, hold on", "don’t send it"])
def test_a_refusal_that_starts_with_okay_is_not_a_yes(said):
    assert confirm_reply(said, sending=True) == "no"


def test_close_it_does_not_send_an_email():
    assert confirm_reply("close it", sending=True) == "no" and confirm_reply("close it") == "yes"


@pytest.mark.parametrize("said", ["make a new email to Sara saying I can't come", "Yes, and write another email to Sara saying I can't come"])
def test_one_more_email_isnt_written_over_the_one_that_waits(said):
    def ask(prompt, **kw):
        return json.dumps({"say": "", "actions": [{"tool": "email_draft", "target": "", "text": "Hi Sara,", "to": "Sara", "subject": "Padel", "count": 0}]})
    brain, over = Brain(CFG, ask=ask, actions=runner()), []
    draft = brain.actions.outlook.draft
    brain.actions.outlook.draft = lambda to, subject, body, again=False: (over.append(again), draft(to, subject, body))[1]
    brain.actions.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="Late", text="Hi Ahmed, running late.")]))
    assert brain.instant(said) is None
    brain.answer(said, brain.route(said))
    assert over == [False, False]


def test_of_two_emails_in_a_changed_request_only_the_first_is_the_old_one():
    r, over = runner(), []
    draft = r.outlook.draft
    r.outlook.draft = lambda to, subject, body, again=False: (over.append(again), draft(to, subject, body))[1]
    r.redoing = True
    r.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="Late", text="Hi Ahmed"), Action("email_draft", to="Sara", subject="Late", text="Hi Sara")]))
    r.answer_pending("no")
    assert over == [True, False]


def test_send_it_isnt_a_yes_to_closing_an_app():
    r = runner()
    r.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="x", text="y")]))
    assert r.quick("close spotify").startswith("Close spotify?")
    r.outlook.open_draft = lambda: setattr(r.outlook, "has_draft", True) or {"to": "Ahmed", "subject": "x", "body": "y"}
    assert r.answer_pending("send it") is None and not any(c[0] == "close" for c in r.pc.calls)
    assert r.quick("send it") == "The email to Ahmed, subject x is open and not sent. Shall I send it?"
    assert r.answer_pending("yes") == "Sent to Ahmed."


def test_other_talk_parks_a_draft_until_send_it():
    r = runner()
    r.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="x", text="y")]))
    assert r.answer_pending("what's the time") is None
    assert r.answer_pending("yes") is None and ("send",) not in r.outlook.calls
    assert r.answer_pending("okay, send it") == "Sent to Ahmed."


def test_try_again_after_a_failed_change_still_knows_the_draft():
    prompts = []

    def ask(prompt, **kw):
        prompts.append(prompt)
        raise RuntimeError("offline")

    brain = Brain(CFG, ask=ask, actions=runner())
    brain.actions.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="Late", text="Hi, running late.")]))
    said = "yes, but make it shorter"
    assert brain.instant(said) is None
    with pytest.raises(RuntimeError):
        brain.answer(said)
    brain.failed = said
    again = brain.retry("try again")
    assert brain.instant(again) is None and brain.route(again).route == "pc"
    with pytest.raises(RuntimeError):
        brain.answer(again)
    assert "running late" in prompts[-1]


def test_a_change_without_a_pc_route_does_not_block_later_answers():
    brain = Brain(CFG, ask=PlanAsk("{}"), actions=runner())
    brain.actions_route = "missing"
    brain.instant("close spotify"); brain.instant("yes but close chrome")
    assert brain.instant("what time is it")


def test_closing_an_app_never_reaches_codex_or_web_views():
    from jarvis.actions.pc import match_processes
    running = ["Code.exe", "codex.exe", "msedge.exe", "msedgewebview2.exe", "notepad++.exe", "steamwebhelper.exe"]
    assert match_processes("code", running) == ["Code.exe"]
    assert match_processes("code", ["codex.exe"]) == []
    assert match_processes("msedge", running) == ["msedge.exe"]
    assert match_processes("steam", running) == ["steamwebhelper.exe"]


def _typed(app, *keys, text="I'm late"):
    r = runner()
    r.pc.resolve = lambda what: ("app", what, what)
    said = r.run(Plan(actions=[Action("open", app), Action("type_text", text=text), *[Action("press_keys", k) for k in keys]]))
    return r, said


def test_a_typed_message_is_not_sent_without_a_yes():
    r, said = _typed("WhatsApp", "enter")
    assert "Shall I press enter?" in said and ("press", "enter") not in r.pc.calls
    assert r.answer_pending("yes") and ("press", "enter") in r.pc.calls
    r, _ = _typed("WhatsApp", "ctrl+enter")
    r.answer_pending("no")
    assert not any(c[0] == "press" for c in r.pc.calls)


def test_line_breaks_ask_first_except_in_an_editor():
    r, said = _typed("WhatsApp", text="hi\nI'm late")
    assert "line breaks" in said and not any(c[0] == "type_text" for c in r.pc.calls)
    r, said = _typed("Notepad", "enter", text="eggs\nmilk")
    assert not r.awaiting() and ("press", "enter") in r.pc.calls


def test_shut_down_without_naming_the_pc_asks_which():
    r = runner()
    r.heard = "right then, shut it all down for the night would you"
    assert r.run(Plan(actions=[Action("power", "shutdown")])) == "Do you mean the whole PC, or just me?"
    assert r.asking_to_shut_down() and not r.pc.calls
    assert "Shutting down" in r.answer_pending("the whole PC") and ("power", "shutdown") in r.pc.calls
    r.heard = "shut down the computer"
    assert r.run(Plan(actions=[Action("power", "shutdown")])).startswith("Shut down the PC?")


@pytest.mark.parametrize("said", [
    "Hey, uh, hey, Jarvis, listen, uh, what is the name? Write an email to Amr.",  # from the user's log
    "Write an email to Omar", "Draft a quick email to my teacher about the summary report",
    "Can you write me a short polite email to Mrs Haddad", "Compose an email", "Send it", "okay, send that to Omar",
])
def test_writing_an_email_goes_where_it_can_be_sent(said):
    assert local_route(said, CFG).route == "pc"


@pytest.mark.parametrize("said", [
    "How do I write an email to a professor?", "Rewrite this email to sound nicer", "Write an email template for clubs",
    "Write a letter to my landlord", "Write a python function that checks an email address",
])
def test_other_writing_stays_off_the_pc_route(said):
    d = local_route(said, CFG)
    assert d is None or d.route != "pc"


def test_answers_to_the_planners_question_go_back_to_it():


    plans = iter([
        {"say": "Which Omar, sir: Daoud or Hijazi?", "actions": []},
        {"say": "And what should it say?", "actions": []},
        {"say": "Here it is.", "actions": [dict(tool="email_draft", target="", text="Hi Omar,\n\nI'm late.\n\nThanks,",
                                                to="Omar Hijazi", subject="Late", count=0)]},
    ])
    prompts = []

    def ask(prompt, model, effort, **kw):
        prompts.append(prompt)
        return json.dumps(next(plans))

    notes = types.SimpleNamespace(text=lambda: "- Omar Hijazi - classmate", remember=lambda t: None, signature=lambda: "")
    b = Brain(CFG, ask=ask, actions=runner(), notes=notes)
    for said in ("Write an email to Omar", "The first one, Hijazi, Hijazi", "Tell him I'm late, that's the plan"):
        b.instant(said)
        d = b.local_route(said)
        assert d and d.route == "pc", said
        b.answer(said, d)
    assert "Omar Hijazi - classmate" in prompts[0] and "Which Omar" in prompts[1]
    assert b.actions.awaiting() and b.actions.pending.sending
    assert b.local_route("why is the sky blue").route == "chat"  # the job is done, so back to normal


def test_never_mind_drops_the_planners_question():
    b = Brain(CFG, ask=lambda *a, **k: '{"say": "To whom, sir?", "actions": []}', actions=runner())
    b.answer("write an email", b.local_route("write an email"))
    assert b.local_route("hello there").route == "pc"
    b.cancel_pending()
    assert b.local_route("hello there").route == "chat"


def test_chat_is_told_jarvis_can_send_email():
    prompt = Brain(CFG, ask=lambda *a, **k: "", actions=runner()).build_prompt("hi")
    assert "send email in Outlook" in prompt and "never say you can't" in prompt


def test_chat_knows_about_an_email_that_is_waiting():
    b = Brain(CFG, ask=lambda *a, **k: "", actions=runner())
    assert "Right now you are waiting" not in b.build_prompt("hi")
    b.actions.run(Plan(actions=[Action("email_draft", to="Omar", subject="Late", text="Ten minutes late.")]))
    assert b.instant("why can't you send it?") is None
    asked = b.build_prompt("why can't you send it?")
    assert "has not been sent" in asked and "Ten minutes late." in asked and '"send it"' in asked
    assert b.instant("send it").text and "Right now you are waiting" not in b.build_prompt("hi")


def _pc_that_starts(monkeypatch):
    from jarvis.actions.pc import WindowsPC

    pc, started = WindowsPC(), []
    monkeypatch.setattr(pc, "_listed", lambda: [])
    monkeypatch.setattr(pc, "_start", started.append)
    return pc, started


def test_a_document_is_opened_by_its_path(tmp_path, monkeypatch):
    pc, started = _pc_that_starts(monkeypatch)
    (tmp_path / "essay.pdf").write_text("x")
    pc.open(str(tmp_path / "essay.pdf"))
    pc.open(str(tmp_path))
    assert started == [str(tmp_path / "essay.pdf"), str(tmp_path)]


@pytest.mark.parametrize("name", ["setup.exe", "notes.pdf.lnk", "run.bat", "page.hta", "thing", "Tool.app"])
def test_a_program_is_never_started_by_its_path(tmp_path, monkeypatch, name):
    pc, started = _pc_that_starts(monkeypatch)
    (tmp_path / name).mkdir() if name.endswith(".app") else (tmp_path / name).write_text("x")
    with pytest.raises(ActionError, match="leave starting"):
        pc.open(str(tmp_path / name))
    assert started == []


@pytest.mark.parametrize("where", [r"\\files.example.com\share\essay.pdf", "//files.example.com/share/essay.pdf", r"\\?\UNC\files.example.com\share"])
def test_a_computer_somewhere_else_is_not_even_asked(monkeypatch, where):
    """Only looking whether it is there would send it the user's Windows sign-in."""
    pc, started = _pc_that_starts(monkeypatch)
    looked = []
    monkeypatch.setattr("jarvis.actions.pc.Path.exists", lambda self: looked.append(self) or True)
    with pytest.raises(ActionError):
        pc.open(where)
    assert started == [] and not any("example.com" in str(p) for p in looked)


def test_closing_an_app_never_reaches_another_whose_name_begins_the_same():
    from jarvis.actions.pc import match_processes
    running = ["Microsoft.Photos.exe", "Photoshop.exe", "notepad++.exe", "WhatsApp.Root.exe"]
    assert match_processes("photos", running) == ["Microsoft.Photos.exe"]
    assert match_processes("photos", ["Photoshop.exe"]) == [] == match_processes("notepad", running)
    assert match_processes("photoshop", running) == ["Photoshop.exe"] and match_processes("notepad++", running) == ["notepad++.exe"]
    assert match_processes("whatsapp", running) == ["WhatsApp.Root.exe"]


@pytest.mark.parametrize("said, program", [("Paint", "mspaint.exe"), ("Task Manager", "Taskmgr.exe"), ("Outlook", "olk.exe"), ("Outlook", "OUTLOOK.EXE")])
def test_apps_that_run_under_another_name_are_seen_running(monkeypatch, said, program):
    import types

    import psutil

    pc, _ = _pc_that_starts(monkeypatch)
    monkeypatch.setattr(psutil, "process_iter", lambda *a: [types.SimpleNamespace(info={"name": n}) for n in ("svchost.exe", program)])
    assert pc.running(said) == [program]


def test_an_empty_answer_from_windows_does_not_wipe_the_list_of_apps(tmp_path, monkeypatch):
    from jarvis.actions import pc as pc_py

    kept = tmp_path / "apps.json"
    kept.write_text('[{"Name": "Zoom Workplace", "AppID": "zoom"}]')
    pc = pc_py.WindowsPC(kept)
    pc._load_cached_apps()
    monkeypatch.setattr(pc_py, "IS_WINDOWS", True)
    monkeypatch.setattr(pc, "_powershell", lambda script, timeout=15: "")
    pc.refresh_apps()
    assert pc.resolve("zoom")[0] == "app" and "Zoom" in kept.read_text()


def test_an_app_installed_since_he_started_is_found(monkeypatch):
    from jarvis.actions import pc as pc_py

    pc, ran = pc_py.WindowsPC(), []
    pc._apps = [{"Name": "Paint", "AppID": "paint"}]
    monkeypatch.setattr(pc_py, "IS_WINDOWS", True)
    monkeypatch.setattr(pc, "_powershell", lambda script, timeout=15: '[{"Name": "Zoom Workplace", "AppID": "zoom"}]')
    monkeypatch.setattr(pc_py.subprocess, "Popen", lambda args, **k: ran.append(args[-1]))
    assert pc.open("zoom") == "Zoom Workplace" and ran == ["shell:AppsFolder\\zoom"]


def test_closing_the_window_in_front_never_closes_his_own_display(monkeypatch):
    """ "Close this window", typed on the display itself."""
    import ctypes
    import types

    pc, _ = _pc_that_starts(monkeypatch)
    front, closed = {}, []

    class Function:
        def __init__(self, does):
            self.does = does

        def __call__(self, *a):
            return self.does(*a)
    user32 = types.SimpleNamespace(
        GetForegroundWindow=Function(lambda: 7), PostMessageW=Function(lambda w, *a: closed.append(w)),
        GetWindowTextW=Function(lambda w, into, n: setattr(into, "value", front["title"])), GetClassNameW=Function(lambda w, into, n: setattr(into, "value", front["kind"])),
        GetWindowThreadProcessId=Function(lambda w, pid: 0))
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **k: user32, raising=False)
    monkeypatch.setattr(pc, "_need_windows", lambda: None)
    for title in ("Jarvis", "Jarvis - Google Chrome"):
        front.update(title=title, kind="Chrome_WidgetWin_1")
        assert pc.close_front() == "" and not closed
    front.update(title="Jarvis", kind="CabinetWClass")  # a folder of that name
    assert pc.close_front() == "Jarvis" and closed == [7]


def test_a_yes_right_after_a_question_he_raised_himself_counts():
    """The microphone opens as soon as he has asked, and that is when a recording is dated."""
    r = runner()
    r._ask("Shall I send it now?", lambda: "Sent.")
    r.pending.unasked = True
    r.pending.opened = time.monotonic() + 60  # not asked yet
    r.received_at = time.monotonic()
    assert "before my question" in r.answer_pending("yes") and r.pending
    r.spoken()
    r.received_at, r.came = time.monotonic() + 0.05, time.time() + 1.5
    assert r.answer_pending("yes") == "Sent." and not r.pending
