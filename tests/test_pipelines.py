import json

import pytest

from jarvis.actions import Action
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.pipelines import (HABITS_SCHEMA, LEARN_SCHEMA, Pipelines, make_pipelines, match_trigger, proven_instant, usable_trigger)

from test_actions import START_APPS, runner

CFG = load_config()
WORD = START_APPS[1]["AppID"]


def plan(*actions, say="Done."):
    return json.dumps({"say": say, "actions": list(actions)})


def note(text):
    return plan({"tool": "open", "target": "word"}, {"tool": "type_text", "text": text})


def email(text="Hi Omar, running late.", to="Omar"):
    return plan({"tool": "email_draft", "to": to, "subject": "Late", "text": text})


class Model:
    """Hands out planner replies and learned pipelines in order; keeps the prompts."""
    def __init__(self, plans=(), learned=()):
        self.plans, self.learned, self.planned, self.studied, self.routed = list(plans), list(learned), [], [], 0

    def __call__(self, prompt, **kw):
        schema = kw.get("output_schema")
        if schema is LEARN_SCHEMA or schema is HABITS_SCHEMA:
            self.studied.append(prompt)
            reply = self.learned.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, str) else json.dumps(reply)
        if schema and "route" in schema["properties"]:
            self.routed += 1
            return '{"route": "pc", "reason": "pc thing"}'
        self.planned.append(prompt)
        return self.plans.pop(0)


def make(tmp_path, plans=(), learned=(), **kw):
    ask = Model(plans, learned)
    pipes = Pipelines(tmp_path / "pipelines.json", ask=ask, background=False, **kw)
    return Brain(CFG, ask=ask, actions=runner(), pipelines=pipes), ask, pipes


def say(brain, text):
    """One request, the way main.py handles it."""
    return brain.instant(text) or brain.answer(text, brain.route(text))


NOTE_PIPELINE = {"name": "typing into Word", "triggers": ["open a word page about {topic}"], "preferences": [],
                 "steps": [{"tool": "open", "target": "word"}, {"tool": "type_text", "text": "{topic}"}]}


def learned_note(tmp_path, **kw):
    brain, ask, pipes = make(tmp_path, [note("Rome"), note("Egypt"), *kw.pop("plans", [])], [kw.pop("learned", NOTE_PIPELINE)])
    say(brain, "open a word page about Rome")
    say(brain, "please open a word page about Egypt")
    return brain, ask, pipes


def test_a_repeated_task_becomes_a_pipeline_that_needs_no_model(tmp_path):
    brain, ask, pipes = learned_note(tmp_path)
    assert len(ask.planned) == 2 and len(ask.studied) == 1 and pipes.items[0].instant
    reply = say(brain, "Hey Jarvis, open a Word page about Queen Zenobia.")
    assert reply.decision.reason == "pipeline: typing into Word" and reply.model == "instant"
    assert len(ask.planned) == 2  # no new model call
    assert brain.actions.pc.calls[-2:] == [("open", WORD), ("type_text", "Queen Zenobia")]


def test_he_says_so_once_when_he_has_learned_something(tmp_path):
    brain, ask, _ = make(tmp_path, [note("Rome"), note("Egypt"), note("x")], [NOTE_PIPELINE])
    say(brain, "open a word page about Rome")
    said = say(brain, "open a word page about Egypt").text
    assert "learned a pipeline for typing into Word" in said
    assert "learned" not in say(brain, "type something else in my word page").text


def test_once_is_not_enough(tmp_path):
    brain, ask, pipes = make(tmp_path, [note("Rome")])
    say(brain, "open a word page about Rome")
    assert ask.studied == [] and pipes.items == [] and pipes.watching


@pytest.mark.parametrize("bad", [
    {"steps": [{"tool": "open", "target": "word"}, {"tool": "type_text", "text": "Rome"}]},       # ignores the slot
    {"steps": [{"tool": "open", "target": "excel"}, {"tool": "type_text", "text": "{topic}"}]},   # wrong app
    {"steps": [{"tool": "run_shell", "target": "del"}, {"tool": "type_text", "text": "{topic}"}]},
    {"triggers": ["write about {topic}"]},                                                       # never said
])
def test_a_wrong_pipeline_from_the_model_never_runs_by_itself(tmp_path, bad):
    brain, ask, pipes = learned_note(tmp_path, learned={**NOTE_PIPELINE, **bad}, plans=[note("Petra")])
    assert not pipes.items[0].instant
    assert [s["tool"] for s in pipes.items[0].steps] == ["open", "type_text"]
    say(brain, "open a word page about Petra")
    assert len(ask.planned) == 3 and "typing into Word" in ask.planned[-1]


def test_extra_work_in_the_request_goes_to_the_planner(tmp_path):
    brain, ask, _ = learned_note(tmp_path, plans=[note("Petra")])
    say(brain, "open a word page about Petra and then email it to Sara")
    assert len(ask.planned) == 3


def test_emails_are_learned_only_after_yes_and_still_ask_every_time(tmp_path):
    brain, ask, pipes = make(tmp_path, [email(), email(), email(), email("Hi Sara", "Sara")])
    say(brain, "email Omar saying I'm late")
    assert pipes.watching == {}
    say(brain, "no")
    assert pipes.watching == {}
    for _ in range(2):
        say(brain, "email Omar saying I'm late")
        assert "Sent" in say(brain, "yes").text
    assert pipes.items[0].name == "sending an email" and not pipes.items[0].instant
    sent = brain.actions.outlook.calls.count(("send",))
    reply = say(brain, "email Sara saying hello and thanks")
    assert reply.decision.route == "pc" and ask.routed == 0 and ask.studied == []  # nothing was corrected, nothing to study
    assert reply.text.endswith("Shall I send it?")  # nothing tacked on after the question
    assert brain.actions.outlook.calls.count(("send",)) == sent


def test_corrections_become_preferences(tmp_path):
    brain, ask, pipes = make(tmp_path, [email(), email(), email("Long"), email("Short"), email()],
                             [{"habits": ["Keep emails under three sentences."]}])
    for _ in range(2):
        say(brain, "email Omar saying I'm late"); say(brain, "yes")
    say(brain, "email Omar saying I'm late")
    say(brain, "yes, but make it shorter")
    assert ask.studied == []
    say(brain, "yes")
    assert "yes, but make it shorter" in ask.studied[0]
    assert pipes.items[0].examples[-1]["request"] == "email Omar saying I'm late"
    say(brain, "email Omar saying I'm late")
    assert "For any email: Keep emails under three sentences." in ask.planned[-1]


def test_calendar_dates_are_never_replayed():
    steps = [{"tool": "calendar_add", "subject": "Gym", "target": "2026-12-22T16:00"}]
    ex = [{"request": "add my gym session", "steps": steps}] * 2
    assert not proven_instant(["add my gym session"], steps, ex)
    typed = [{"tool": "type_text", "text": "Monday"}]
    assert proven_instant(["type out monday heading"], typed, [{"request": "type out monday heading", "steps": typed}] * 2)
    assert not proven_instant(["type out today heading"], typed, [{"request": "type out today heading", "steps": typed}] * 2)


def test_teaching_by_voice_saves_without_doing_it(tmp_path):
    school = plan({"tool": "open", "target": "word"}, {"tool": "open", "target": "spotify"})
    brain, ask, pipes = make(tmp_path, [school])
    said = say(brain, "Jarvis, when I say school time, open Word and Spotify.").text
    assert said.startswith("Learned") and brain.actions.pc.calls == [] and ask.routed == 0
    say(brain, "School time!")
    assert [c[0] for c in brain.actions.pc.calls] == ["open", "open"] and len(ask.planned) == 1
    assert say(brain, "run the school time pipeline").decision.reason == "pipeline: school time"


@pytest.mark.parametrize("text,want", [
    ("when I say school time open Toddle and Outlook", ("school time", "open Toddle and Outlook")),
    ("when I say let's play, open Steam", ("let's play", "open Steam")),
    ("whenever I say movie night, you should turn the volume up", ("movie night", "turn the volume up")),
    ("learn a pipeline called homework that opens Toddle and Word", ("homework", "opens Toddle and Word")),
    ("create a workflow for onboarding new staff", None),
    ("when I say hello what do you say", None),
    ("what happens when I say please", None),
])
def test_teaching_phrases(text, want):
    assert Pipelines.teaching(text) == want


def test_a_command_word_cannot_be_a_pipeline(tmp_path):
    brain, _, pipes = make(tmp_path, [plan({"tool": "lock_pc"})])
    assert "another name" in say(brain, "when I say goodnight, lock my PC").text and pipes.items == []


def test_save_list_and_forget(tmp_path):
    brain, ask, pipes = make(tmp_path, [note("Rome"), note("Rome")])
    assert "haven't done" in say(brain, "save that as a pipeline called rome notes").text
    say(brain, "open a word page about Rome")
    assert "Learned" in say(brain, "save that as a pipeline called rome notes").text
    say(brain, "rome notes")
    assert len(ask.planned) == 1 and brain.actions.pc.calls[-1] == ("type_text", "Rome")
    assert "rome notes" in say(brain, "what pipelines do you have?").text
    assert "Forgotten" in say(brain, "forget the rome notes pipeline").text
    assert say(brain, "what have you learned?").text.startswith("No pipelines")
    say(brain, "open a word page about Rome")  # back to the planner, and not learned again
    assert len(ask.planned) == 2 and not pipes.active()


@pytest.mark.parametrize("text", ["save this as a pdf", "remember that Lina is my cousin", "forget it",
                                  "start the washing machine", "what have you learned about Rome"])
def test_ordinary_requests_are_not_pipeline_commands(tmp_path, text):
    _, _, pipes = make(tmp_path)
    assert pipes.command(text) is None and pipes.teaching(text) is None and pipes.match(text) is None


def test_a_failing_pipeline_is_planned_afresh_and_repaired(tmp_path):
    brain, ask, pipes = make(tmp_path, [plan({"tool": "open", "target": "word"}), plan({"tool": "open", "target": "edge"})])
    say(brain, "when I say writing time, open Word")
    apps = START_APPS.pop(1)
    try:
        gone = START_APPS.pop(1)  # WordPad would match "word" too
        try:
            say(brain, "writing time")
        finally:
            START_APPS.insert(1, gone)
    finally:
        START_APPS.insert(1, apps)
    assert "Last time these steps failed" in ask.planned[-1]
    assert brain.actions.pc.calls == [("open", "MSEdge")]
    assert pipes.items[0].steps == [{"tool": "open", "target": "Microsoft Edge"}] and pipes.items[0].failures == 0
    say(brain, "writing time")
    assert len(ask.planned) == 2 and brain.actions.pc.calls[-1] == ("open", "MSEdge")


def test_a_failed_task_teaches_nothing(tmp_path):
    brain, _, pipes = make(tmp_path, [plan({"tool": "open", "target": "zoom"})] * 4)  # each time he looks for another way too, and is given the same one
    for _ in range(2):
        say(brain, "get me into my video lesson on this pc")
    assert pipes.items == [] and pipes.watching == {} and pipes.last is None


def test_new_wording_for_the_same_steps_is_picked_up(tmp_path):
    word = plan({"tool": "open", "target": "word"})
    learned = {"name": "essay setup", "triggers": ["get my essay ready"], "preferences": [],
               "steps": [{"tool": "open", "target": "word"}]}
    brain, ask, pipes = make(tmp_path, [word] * 3, [learned])
    say(brain, "get my essay ready"); say(brain, "get my essay ready")
    say(brain, "set up essay writing")
    say(brain, "set up essay writing")
    assert len(ask.planned) == 3 and "set up essay writing" in pipes.items[0].triggers


@pytest.mark.parametrize("reply", [CodexError("limit", "limit"), "sorry, no", {"name": ""}])
def test_learning_failures_are_harmless_and_retried(tmp_path, reply):
    brain, ask, pipes = make(tmp_path, [note("Rome"), note("Egypt"), note("Petra")], [reply, NOTE_PIPELINE])
    for t in ("Rome", "Egypt"):
        assert say(brain, f"open a word page about {t}").text == "Done."
    assert pipes.items == []
    say(brain, "open a word page about Petra")
    assert pipes.items[0].instant


def test_pipelines_survive_a_restart_and_only_known_actions_load(tmp_path):
    learned_note(tmp_path)
    f = tmp_path / "pipelines.json"
    again = Pipelines(f)
    assert again.instant_steps("open a word page about Mars")[1][1] == Action("type_text", text="Mars")
    data = json.loads(f.read_text(encoding="utf-8"))
    data["pipelines"][0]["steps"][0] = {"tool": "run_shell", "target": "calc"}
    f.write_text(json.dumps(data), encoding="utf-8")
    assert Pipelines(f).items == []


def test_a_broken_file_is_kept_aside(tmp_path):
    f = tmp_path / "pipelines.json"
    f.write_text("{oops", encoding="utf-8")
    assert Pipelines(f).items == [] and (tmp_path / "pipelines.json.bad").read_text(encoding="utf-8") == "{oops"


def test_trigger_matching():
    assert match_trigger("email {person} saying {message}", "Email Ms Haddad saying I'm ill.") == \
        {"person": "Ms Haddad", "message": "I'm ill"}
    assert match_trigger("open my essay", "open my essay folder") is None
    assert usable_trigger("start my essay") and not usable_trigger("open {app}") and not usable_trigger("do that thing again")


def test_switches_and_hand_made_actions(tmp_path):
    cfg = load_config()
    cfg.raw["pipelines"] = {"enabled": False}
    assert make_pipelines(cfg, None) is None
    assert Brain(CFG, ask=Model(), actions=runner()).pipelines is None
    brain, ask, pipes = make(tmp_path, [note("Rome"), note("Egypt")], auto_learn=False)
    say(brain, "open a word page about Rome"); say(brain, "open a word page about Egypt")
    assert ask.studied == [] and pipes.watching == {}


def test_learning_in_the_background_does_not_hold_up_the_reply(tmp_path):
    import threading
    import time

    go, ask = threading.Event(), Model([note("Rome"), note("Egypt")], [NOTE_PIPELINE])

    def slow(prompt, **kw):
        if kw.get("output_schema") is LEARN_SCHEMA:
            go.wait(5)
        return ask(prompt, **kw)
    pipes = Pipelines(tmp_path / "pipelines.json", ask=slow)
    brain = Brain(CFG, ask=slow, actions=runner(), pipelines=pipes)
    say(brain, "open a word page about Rome")
    assert say(brain, "open a word page about Egypt").text == "Done." and pipes.items == []
    go.set()
    for _ in range(100):
        if pipes.items:
            break
        time.sleep(0.02)
    assert pipes.items[0].instant
    assert "learned a pipeline" in say(brain, "open a word page about Petra").text


def test_reminder_times_are_never_replayed_or_shown_as_a_recipe(tmp_path):
    steps = [{"tool": "reminder", "target": "2026-12-22T16:00", "text": "call mum"}]
    assert not proven_instant(["remind me about mum"], steps, [{"request": "remind me about mum", "steps": steps}] * 2)
    _, _, pipes = make(tmp_path)
    pipes._add("gym booking", [{"tool": "calendar_add", "target": "2026-12-22T16:00", "count": 60}], triggers=["gym booking"])
    assert "2026-12-22" not in pipes.recipes("gym booking") and '"count": 60' in pipes.recipes("gym booking")


def test_an_email_can_wait_while_something_else_happens(tmp_path):
    """The email counts when *it* is confirmed, not when a yes answers another question."""
    _, _, pipes = make(tmp_path)
    draft = [Action("email_draft", to="Omar", text="Hi")]
    pipes.observe("email Omar saying hi", draft, [{"tool": "email_draft", "result": "ask"}], "Shall I send it?")
    pipes.settle([], "what time is it", "Shall I send it?")
    pipes.observe("open word on my pc", [Action("open", "word")], [{"tool": "open", "result": "done"}])
    pipes.settle([{"confirmed": "Close spotify?"}], "yes", "Shall I send it?")
    assert "email_draft" not in pipes.watching
    pipes.settle([{"confirmed": "Shall I send it?"}], "send it")
    assert pipes.watching["email_draft"][0] == {"request": "email Omar saying hi",
                                                "steps": [{"tool": "email_draft", "text": "Hi", "to": "Omar"}]}
    pipes.observe("email Omar saying hi", draft, [{"tool": "email_draft", "result": "ask"}], "Shall I send it?")
    pipes.settle([], "what time is it")
    pipes.settle([{"confirmed": "Shall I send it?"}], "yes")
    assert len(pipes.watching["email_draft"]) == 1


def screen_job(goal, *ends):
    """observe() arguments for a job done on the screen; ends: the status after each look."""
    return ([Action("use_screen", text=goal)],
            [{"tool": "use_screen", "text": goal, "result": "data"}, *({"screen": e} for e in ends)])


def test_different_screen_jobs_are_different_tasks(tmp_path):
    _, ask, pipes = make(tmp_path)
    due = "Read out what is due on Toddle"
    pipes.observe("check what's due on Toddle", *screen_job(due, "working", "done"))
    pipes.observe("play my liked songs in Spotify", *screen_job("Play liked songs in Spotify", "done"))
    assert pipes.items == [] and len(pipes.watching) == 2
    pipes.observe("check what's due on Toddle", *screen_job(due, "done"))
    assert ask.studied == [] and len(pipes.watching) == 1  # the same steps twice: nothing to write up
    assert Pipelines(pipes.path).instant_steps("Check what's due on Toddle?")[1][0].text == due


@pytest.mark.parametrize("ends", [("working",), ("working", "stuck"), ()])
def test_a_stopped_or_stuck_screen_job_teaches_nothing(tmp_path, ends):
    _, _, pipes = make(tmp_path)
    pipes.observe("check what's due on Toddle", *screen_job("Read it", *ends))
    assert pipes.watching == {} and pipes.last is None


def test_a_screen_job_with_two_questions_counts_once_finished(tmp_path):
    _, _, pipes = make(tmp_path)
    actions, _ = screen_job("Post it")
    pipes.observe("post my update on Teams", actions, [{"tool": "use_screen", "result": "ask"}, {"screen": "working"}], "One?")
    pipes.settle([{"confirmed": "One?"}, {"screen": "working"}], "yes", "Two?")
    assert pipes.watching == {}
    pipes.settle([{"confirmed": "Two?"}, {"screen": "done"}], "yes")
    assert len(pipes.watching) == 1


def test_a_stuck_screen_pipeline_is_planned_afresh_next_time(tmp_path):
    _, _, pipes = make(tmp_path)
    pipes.teach("toddle check", "read what is due", [Action("use_screen", text="Read what is due on Toddle")])
    p, _ = pipes.instant_steps("toddle check")
    assert pipes.ran(p, [{"tool": "use_screen", "result": "data"}, {"screen": "working"}]) and p.runs == p.failures == 0
    pipes.ran(p, [{"tool": "use_screen", "result": "data"}, {"screen": "stuck"}])
    assert pipes.instant_steps("toddle check") is None and pipes.match("toddle check")


def test_spelled_out_dates_and_cut_off_text_are_never_replayed():
    from jarvis.pipelines import MAX_FIELD, replayable

    assert not replayable([{"tool": "use_screen", "text": "Read what is due on Monday 21 December"}])
    assert not replayable([{"tool": "type_text", "text": "a" * MAX_FIELD}])
    assert replayable([{"tool": "use_screen", "text": "Read what may be due"}])


# ---------- what really went wrong on the user's PC, 2026-12-22 ----------
def test_a_message_topic_never_becomes_a_habit(tmp_path):
    """He learned "congratulating Abbas by email" and "Refer to the course as Chemistry HL"."""
    draft = lambda **kw: plan({"tool": "email_draft", "to": "Abbas Hourani", "subject": "Congratulations on your Chemistry HL 7",
                               "text": "Hi Abbas, well done.", **kw})
    brain, ask, pipes = make(tmp_path, [draft(), draft(), draft(target="open"), draft(target="open"), draft()],
                             [{"habits": ["Refer to the course as Chemistry HL.", "Write a little more than the bare minimum."]}])
    say(brain, "Could you draft an email to Abbas Hourani? Just congratulate him on getting a 7 in Chemistry HL.")
    say(brain, "Go ahead and send it.")
    say(brain, "Send an email to Abbas Hourani congratulating him on getting a 7 in Chemistry HL.")
    say(brain, "Hmmm, could you make it a bit longer? I feel like it's a bit too short.")
    say(brain, "No, Abbas, and it's chemistry HL")
    say(brain, "Yes, please send it.")
    p = pipes.items[0]
    assert (p.name, p.steps, p.preferences) == ("sending an email", [{"tool": "email_draft"}],
                                                ["Write a little more than the bare minimum."])
    assert p.examples[-1]["request"].startswith("Send an email to Abbas") and len(p.examples[-1]["corrections"]) == 2
    say(brain, "email Omar that padel is at six")
    assert "For any email: Write a little more" in ask.planned[-1] and "Chemistry" not in ask.planned[-1].split("Recent conv")[0]


def test_what_an_older_version_learned_is_cleaned_up(tmp_path):
    ex = {"request": "Send an email congratulating him on a 7 in Chemistry at Jal",
          "steps": [{"tool": "email_draft", "to": "Abbas Hourani", "subject": "Your Chemistry HL 7"}]}
    sent = {"request": "tell the Jarvis project to fix that", "steps": [{"tool": "project_send", "target": "Jarvis", "text": "Fix it"}]}
    f = tmp_path / "pipelines.json"
    f.write_text(json.dumps({"watching": {"project_send": [sent]}, "pipelines": [
        {"name": "message to project", "kind": "project_send", "steps": sent["steps"], "examples": [sent],
         "preferences": ["Don't make me repeat myself on multi-step instructions."]},
        {"name": "congratulating Abbas by email", "kind": "email_draft", "steps": [{**ex["steps"][0], "target": "open"}],
         "examples": [ex], "runs": 2, "preferences": ["Refer to the course as Chemistry HL.", "Keep it friendly."]}]}), encoding="utf-8")
    pipes = Pipelines(f)
    assert [(p.name, p.runs, p.preferences) for p in pipes.items] == [("sending an email", 2, ["Keep it friendly."])]
    assert pipes.watching == {}


def test_passing_on_a_message_is_not_a_pipeline(tmp_path):
    _, _, pipes = make(tmp_path)
    for _ in range(3):
        pipes.observe("tell the Jarvis project to add a button", [Action("project_send", "Jarvis", "Add a button")],
                      [{"tool": "project_send", "result": "done"}])
    assert pipes.items == [] and pipes.watching == {}


@pytest.mark.parametrize("said", [
    "And now open Spotify", "Oh, sorry, could you open Spotify for me real quick?", "alright so um open up Spotify please",
    "okay open Spotify then", "can you open Spotify quickly", "could you get Spotify up when you have a sec",
    "Hey, uh, hey Jarvis, open Spotify again", "Right, bring Spotify up"])
def test_a_plain_command_is_instant_however_it_is_said(tmp_path, said):
    brain, ask, _ = make(tmp_path)
    assert say(brain, said).text == "Opening Spotify." and ask.planned == [] and ask.routed == 0


@pytest.mark.parametrize("said", ["don't open Spotify", "no, not Spotify", "so how do I open Spotify", "well I opened Spotify",
                                  "get my brother up", "okay, thanks", "right click that"])
def test_talk_about_a_command_is_not_one(tmp_path, said):
    brain, _, _ = make(tmp_path)
    brain.instant(said)
    assert brain.actions.pc.calls == []


def test_the_same_job_in_different_words_needs_no_model_at_all(tmp_path):
    school = plan({"tool": "open", "target": "word"}, {"tool": "open", "target": "spotify"})
    brain, ask, pipes = make(tmp_path, [school, school])
    pipes.observe("set me up for homework", [Action("open", "word"), Action("open", "spotify")],
                  [{"tool": "open", "result": "done"}] * 2)
    pipes.observe("get the homework stuff ready", [Action("open", "word"), Action("open", "spotify")],
                  [{"tool": "open", "result": "done"}] * 2)
    assert ask.studied == [] and pipes.items[0].instant and pipes.items[0].name == "open word and open spotify"
    for said in ("Hey Jarvis, um, set me up for homework please", "okay get the homework stuff ready"):
        assert say(brain, said).model == "instant"
    assert ask.planned == []


def test_an_answer_to_his_question_never_starts_a_pipeline(tmp_path):
    _, _, pipes = make(tmp_path)
    for _ in range(2):
        pipes.observe("the big monitor", [Action("open", "display settings")], [{"tool": "open", "result": "done"}], alone=False)
    assert pipes.items == [] or not pipes.items[0].triggers


def test_a_habit_can_be_told_outright(tmp_path):
    brain, ask, pipes = make(tmp_path, [email()])
    assert say(brain, "From now on, keep my emails short and friendly.").text.startswith("Noted")
    say(brain, "email Omar saying I'm late")
    assert "- For any email: Keep my emails short and friendly." in ask.planned[-1]
    assert Pipelines(pipes.path).items[0].told == ["Keep my emails short and friendly."]


@pytest.mark.parametrize("said", ["always sign my emails as Mohammed Alsalem", "from now on call me Mohammed",
                                  "never mind the email", "I always forget to email Omar", "from now on email Omar every day at six"])
def test_other_wishes_are_not_email_habits(tmp_path, said):
    _, _, pipes = make(tmp_path)
    assert pipes.command(said) is None


def test_two_names_for_an_app_are_one_task(tmp_path):
    """One model said "Microsoft Word" and the other "Word", so the task was counted as two."""
    both = lambda word: plan({"tool": "open", "target": word}, {"tool": "open", "target": "Spotify"})
    brain, ask, pipes = make(tmp_path, [both("Microsoft Word"), both("Word")])
    say(brain, "Set me up for revision, so that's Word and Spotify")
    say(brain, "Hey, um, set me up for revision, so that's Word and Spotify please")
    assert [p.instant for p in pipes.items] == [True]
    say(brain, "okay set me up for revision, so that's Word and Spotify")
    assert len(ask.planned) == 2  # the third time needs no model


def test_a_routine_from_when_gta_had_a_tool_of_its_own_still_loads(tmp_path):
    learned_note(tmp_path)
    f = tmp_path / "pipelines.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    old = [{"tool": "open", "target": "Discord"}, {"tool": "gta", "target": "5", "text": "gym"}]
    data["pipelines"][0].update(name="game night", triggers=["game night"], steps=old)
    f.write_text(json.dumps(data), encoding="utf-8")
    steps = Pipelines(f).items[0].steps
    assert [(s["tool"], s["target"]) for s in steps] == [("open", "Discord"), ("game", "GTA 5"), ("play_music", "gym playlist")]
