"""No account or clock needed. Percentages are the plans' own, including use by other programs."""
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import together
from test_claude import Fake, alone, pair

from jarvis.codex_backend import CodexError
from jarvis.conversation import hidden, shown
from jarvis.services import CHATGPT, CLAUDE, LUNA
from jarvis.usage import Meter, Pacing, codex_meters


@pytest.fixture
def plans(tmp_path):
    class Plans:
        now = datetime(2026, 3, 27, 10, tzinfo=ZoneInfo("Europe/London"))  # Friday
        file = tmp_path / "shares.json"
        _, services, gpt, claude = pair()

        def restart(self):
            self.pacing = self.services.pacing = Pacing(self.file, lambda: self.now)

        def ask(self, text="make my usage last until sunday"):
            return self.services.pacing_reply(text)

        def set(self, percent, client=None, reset=None):
            end = reset or self.now + timedelta(days=6)
            (client or self.gpt).meters = {"week": Meter("weekly_all", percent, end.timestamp())}

    p = Plans()
    p.restart()
    p.set(40)
    p.set(70, p.claude)
    return p


def test_both_shares_and_another_program_using_the_plan(plans):
    p = plans
    said = p.ask()
    assert "60% left" in said and "share is 20%" in said and "share is 10%" in said
    assert "sending" in said and "marking" in said
    p.gpt.meters["week"].percent = 57
    p.restart()
    assert "3% still" in p.ask("how's my chatgpt usage going")
    assert "Claude" not in p.ask("how's my chatgpt usage going")
    p.gpt.meters["week"].percent = 61
    assert "used up" in p.services.notice()
    p.restart()
    assert not p.services.notice()
    p.now += timedelta(days=1)
    assert "share is 19.5%" in p.services.notice()
    assert not p.services.notice()
    assert "normally" in p.ask("use claude normally again")
    assert p.pacing.names() == [CHATGPT]
    p.ask("use it normally again")
    p.restart()
    assert not p.pacing.active()


def test_sunday_means_today_even_at_night_and_expiry_is_local(plans):
    p = plans
    p.now = p.now.replace(day=29, hour=23, minute=59)
    assert "share is 60%" in p.ask("make my chat gpt usage last until sunday")
    assert p.pacing.names() == [CHATGPT]
    p.now += timedelta(minutes=1)
    assert not p.pacing.active()
    p.restart()
    assert not p.pacing.active()


@pytest.mark.parametrize("month,day", [(3, 27), (10, 23)])  # both clock changes
def test_local_days_and_reset_at_midnight(plans, month, day):
    p = plans
    p.now = p.now.replace(month=month, day=day)
    p.set(40, reset=(p.now + timedelta(days=3)).replace(hour=0))
    assert "share is 20%" in p.ask("make my chatgpt plan last until tuesday")
    p.now += timedelta(days=2)
    assert "share is 60%" in p.ask("how is my usage going")


def test_early_reset_increase_and_an_expired_reading(plans):
    p = plans
    end = p.now + timedelta(days=1)
    p.set(60, reset=end)
    assert "share is 20%" in p.ask("make my chatgpt usage last until sunday")
    p.gpt.meters["week"].percent = 50
    assert "share is 25%" in p.ask("how is my usage going")
    p.now = end
    assert "can't read" in p.ask("how is my usage going")
    p.set(4)
    assert "share is 48%" in p.ask("how is my usage going")
    p.set(0, reset=p.now + timedelta(hours=2))
    p.ask("make my usage last until it resets on chatgpt")
    p.now += timedelta(hours=2)
    assert not p.pacing.active()


def test_zero_and_missing_figures_are_different(plans):
    p = plans
    p.set(100)
    assert "nothing left" in p.ask("make my chatgpt plan last until sunday")
    assert not p.services.notice()
    p.gpt.read_usage = lambda: (_ for _ in ()).throw(CodexError("private details", "login"))
    said = p.ask("how's my usage going")
    assert "signed out" in said and "can't read" in said and "%" not in said and "private" not in said
    p.claude.meters = {"opus": Meter("weekly_scoped", 5, model="Opus")}
    assert "can't read" in p.ask("make my claude usage last until friday")
    p.claude.meters = {"all": Meter("weekly_all", 25)}
    assert "reset time unknown" in p.ask("how is my claude usage going")
    assert "can't set" in p.ask("make my claude usage last until it resets")
    assert not p.pacing.active(CLAUDE)
    assert not codex_meters({"rateLimits": {"primary": {"resetsAt": 50}, "secondary": {"usedPercent": -1}}})


@pytest.mark.parametrize("service", [CHATGPT, CLAUDE])
def test_one_plan_only_and_no_change_of_service(service):
    cfg, client, s = alone(service)
    client.meters = {"all": Meter("weekly_all", 35)}
    other = CLAUDE if service == CHATGPT else CHATGPT
    assert other not in s.pacing_reply("make my usage last until sunday")
    assert s.pacing.names() == [service]
    assert "isn't set up" in s.pacing_reply(f"make my {other.lower()} plan last until tomorrow")
    assert s.only == "" and s.defer("memory") and s.defer("taste")
    route = cfg.routes["writing"]
    chosen = s.choose(route)[0]
    small = s.for_request(chosen, "Write me a short poem about stars")
    assert small.service == service and not small.fast and small.effort == "low"
    assert small.model == (LUNA if service == CHATGPT else "claude-sonnet")
    assert "haiku" not in small.model
    for text in ("Check this link for safety", "Send a joke", "Write a poem about my bank", "Mark my homework", "Pay the bill"):
        assert s.for_request(chosen, text) is chosen
    for name in ("pc", "scam_check", "marks", "coding", "research", "router", "second_look", "ia"):
        protected = replace(chosen, name=name)
        assert s.for_request(protected, "Tell me a joke") is protected
    s.pacing_reply("use it normally again")
    assert s.for_request(chosen, "Write me a short poem about stars") is chosen and not s.defer("memory")


def test_beside_everything_else(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    for said in ("Make my usage last until Sunday", "How's it going?", "How's my usage going?", "Use it normally again"):
        answer = b.instant(said)
        assert answer.details == {"local": "pacing"} and hidden(answer.text) != shown(answer.text)
    assert not b.services.pacing.active()
    for said in ("make my battery last until sunday", "use both again", "how is my research going",
                 "how much memory usage is normal", "make my usage last until sunday and send an email"):
        assert b.services.pacing_reply(said) is None
    assert together.owner(b, "How much usage do I have left?").startswith("usage:")
    assert together.owner(b, "Use both again").startswith("which_ai:")
    assert together.owner(b, "How's the research going?").startswith("research:")


def test_large_answer_waits_for_the_user_and_learns_only_its_own_cost(tmp_path):
    from test_ahead import make
    from jarvis.router import Decision

    class Client(Fake):
        def __call__(self, prompt, **kw):
            self.meters["week"].percent += 5
            return super().__call__(prompt, **kw)

    client = Client("It comes to seven.")
    client.meters["week"] = Meter("weekly_all", 45, (datetime.now() + timedelta(days=6)).timestamp())
    b, _ = make(client)
    b.services.pacing.path = tmp_path / "usage.json"
    b.instant("Make my usage last until Sunday")

    def ask():
        return b.answer("Think carefully about the puzzle with seven doors", Decision("reasoning", "a puzzle"))

    assert "don't know yet" in ask().text and not client.calls
    assert b.actions.pending.themselves and not b.actions.pending.allow
    b.instant("no")
    assert not client.calls and not b.actions.awaiting()
    assert "don't know yet" in ask().text
    assert "seven" in shown(b.instant("yes").text)
    assert len(client.calls) == 1 and client.calls[0]["effort"] == "high"
    assert "a tenth" in ask().text
    b.instant("no")
    assert "don't know yet" in b.answer("write code in Python", Decision("coding", "code")).text
    stored = b.services.pacing.path.read_text()
    assert "seven" not in stored and "puzzle" not in stored
    again = Pacing(b.services.pacing.path)
    again.observe(CHATGPT, client.read_usage())
    assert "a tenth" in again.warning(CHATGPT, "reasoning")
    assert "don't know yet" in again.warning(CHATGPT, "coding")


def test_research_is_not_queued_before_yes(tmp_path, monkeypatch):
    from test_research import Web

    b, _ = together.everything(tmp_path, monkeypatch)
    meter = Meter("weekly_all", 45, (datetime.now() + timedelta(days=5)).timestamp())
    b.services.claude.read_usage = lambda: [meter]
    web = Web()

    def look(*args):
        with b.services.pacing.using(CLAUDE):
            meter.percent += 5
            return web(*args)
    b.research.ask = look
    b.research._go = b.research._work
    b.instant("Make my Claude usage last until Sunday")
    topic = "Look into electric scooters"
    assert "don't know yet" in b.instant(topic).text
    assert not b.research.jobs and b.actions.pending.themselves
    b.instant("no")
    assert not b.research.jobs and not web.prompts
    b.instant(topic)
    b.instant("yes")
    assert len(web.prompts) == 1 and b.research.jobs[0]["state"] == "done"
    assert "a tenth" in b.instant("Look into electric bicycles").text
    b.instant("no")
    assert len(web.prompts) == 1


def test_no_price_from_zero_missing_or_replenished_meter(plans):
    p = plans
    p.ask()
    old = p.gpt.meters["week"]
    for new in (old, replace(old, percent=20), replace(old, percent=60, resets_at=None),
                replace(old, percent=60, resets_at=old.resets_at + 1), replace(old, percent=55, kind="session")):
        p.pacing.record(CHATGPT, "coding", old, new)
    assert not p.pacing.costs
    with p.pacing.measure([CHATGPT], "coding", p.services.refresh):
        with p.pacing.measure([CHATGPT], "research", p.services.refresh), p.pacing.using(CHATGPT):
            old.percent += 8
    assert not p.pacing.costs


def test_a_small_answer_on_a_paced_plan_and_no_speculation():
    from test_ahead import make, Quiet, UNCLEAR, Ask
    from jarvis import main
    from jarvis.router import Decision

    client = Fake("It's Paris.")
    b, _ = make(client)
    b.instant("Make my ChatGPT usage last until Sunday")
    b.answer("What is the capital of France?", Decision("chat", "a small question"))
    assert client.calls[0]["model"] == LUNA and "service_tier" not in client.calls[0]
    b.answer("Check if this link is safe", Decision("chat", "check"))
    assert client.calls[1]["model"] == b.cfg.routes["chat"].model
    assert b.services.pacing.active()
    b.ask = Ask(route="chat", chat="It's a bright evening.")
    entry = main.respond(b, Quiet(), UNCLEAR)
    assert not b.ask.plans and not entry.get("early_answer")


@pytest.mark.parametrize("said,worker", [
    ("Use my humanizer skill on this", "skills"),
    ("Send the legion to compare electric cars", "legion"),
    ("Make me slides about volcanoes", "maker"),
    ("Find me a better price for wireless headphones", "deals"),
])
def test_background_work_waits_for_a_yes(tmp_path, monkeypatch, said, worker):
    b, _ = together.everything(tmp_path, monkeypatch)
    it = getattr(b, worker)
    it._go = lambda: None
    b.instant("Make my usage last until Sunday")
    before = len(it.jobs)
    reply = b.instant(said)
    assert reply and "don't know yet" in reply.text
    assert b.actions.pending.themselves and len(it.jobs) == before
    b.instant("no")
    assert len(it.jobs) == before
    b.instant(said)
    b.instant("yes")
    assert len(it.jobs) == before + 1


def test_original_send_question_still_waits_after_agreeing_to_usage(tmp_path, monkeypatch):
    from jarvis.actions.runner import Action, Plan

    b, _ = together.everything(tmp_path, monkeypatch)
    b.research._go = lambda: None
    b.instant("Make my usage last until Sunday")
    hands = b.actions
    sent = []
    real = hands._do

    def do(step):
        if step.tool == "email_send":
            return "ask", hands._ask("Shall I send the email?", lambda: sent.append(True), sending=True)
        return real(step)
    monkeypatch.setattr(hands, "_do", do)
    plan = Plan(actions=[Action("research", "start", "electric cars"), Action("email_send")])
    assert "don't know yet" in hands.run(plan)
    assert hands.pending.themselves and not hands.pending.sending
    assert "send the email?" in hands.answer_pending("yes")
    assert hands.pending.sending and not sent
    hands.answer_pending("no")
    assert not sent


def test_asking_for_a_later_job_doesnt_start_it_on_confirmation(tmp_path, monkeypatch):
    from test_one_job import EVENING

    b, _ = together.everything(tmp_path, monkeypatch)
    b.one_jobs.now = b.research.now = lambda: EVENING
    b.research._go = lambda: None
    b.instant("Make my usage last until Sunday")
    assert "don't know yet" in b.instant("At 1 tonight, research electric cars").text
    assert not b.research.jobs and not b.one_jobs.coming()
    b.instant("yes")
    assert b.research.jobs[0]["not_before"] == "2026-12-25T01:00:00"
    assert b.research.jobs[0]["approved_plan"] == CLAUDE
    assert b.one_jobs.holds(b.research.jobs[0])


def test_one_morning_and_one_warning_even_across_restart(plans):
    p = plans
    p.now = p.now.replace(hour=6)
    p.ask()
    assert not p.services.notice()
    p.now += timedelta(hours=2)
    assert "a little ahead" in p.services.notice()
    p.restart()
    assert not p.services.notice()
    p.claude.meters["week"].percent = 95
    assert "Running short" in p.services.notice()
    p.restart()
    p.claude.meters["week"].percent = 99
    assert not p.services.notice()
    assert "1% left" in p.ask("how is my usage going")


def test_a_named_plan_leaves_the_other_plan_alone(plans):
    p = plans
    s = p.services
    s.only = CLAUDE
    p.ask("make my chatgpt plan last through sunday")
    assert not s.defer("memory")
    route = s.choose(s.cfg.routes["writing"])[0]
    assert s.for_request(route, "Write a short poem about clouds") is route
    assert s.only == CLAUDE and not p.gpt.calls and not p.claude.calls
    p.ask("use it normally again")
    assert s.only == CLAUDE


def test_disabled_and_reworded_instructions_cannot_start_pacing(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    b.always_allow.standing_in = "someone else wrote this"
    b.instant("Make my usage last until Sunday")
    assert not b.services.pacing.active()
    b.services.pacing.enabled = False
    assert b.services.pacing_reply("make my usage last until sunday") is None
    assert not b.services.pacing.active()


def test_reset_time_correction_and_a_new_window_before_the_deadline(plans):
    p = plans
    p.ask("make my chatgpt usage last")
    p.set(45, reset=p.now + timedelta(hours=3))
    assert "share is 55%" in p.ask("how is my usage going")
    p.restart()
    p.set(1, reset=p.now + timedelta(days=7))
    assert "normally" in p.ask("how is my usage going")
    assert not p.pacing.active()


def test_partial_report_does_not_turn_session_into_week_or_price(plans):
    p = plans
    p.ask("make my chatgpt usage last until sunday")
    weekly = p.gpt.meters["week"]
    p.pacing.record(CHATGPT, "coding", replace(weekly, percent=35), weekly)
    p.gpt.meters = {"short": Meter("session", 25, (p.now + timedelta(hours=1)).timestamp())}
    said = p.ask("how is my usage going")
    assert "75% left this session" in said and "can't read the weekly balance" in said and "share is" not in said
    assert "don't know yet" in p.pacing.warning(CHATGPT, "coding")
    p.gpt.meters = {}
    said = p.ask("how is my usage going")
    assert "%" not in said and "can't read" in said


def test_queued_lookup_stays_on_the_plan_approved_even_when_usage_changes(plans, monkeypatch):
    p, calls = plans, []
    monkeypatch.setattr("jarvis.usage.time.time", lambda: p.now.timestamp())  # Meter.now uses the system clock
    p.gpt.research = lambda *a, **kw: calls.append(CHATGPT)
    p.claude.research = lambda *a, **kw: calls.append(CLAUDE)
    p.ask()
    web = p.services.web
    assert web.plan() == CLAUDE
    p.set(99, p.claude)
    assert web.plan() == CHATGPT
    with p.pacing.measure([CLAUDE], "research", p.services.refresh, web=CLAUDE):
        web.research("A topic", model="claude-opus", effort="medium", schema={}, timeout=100)
        p.services.only = CHATGPT
        with pytest.raises(CodexError, match="agreed"):
            web.research("A topic", model="claude-opus", effort="medium", schema={}, timeout=100)
    assert calls == [CLAUDE] and not p.pacing.approved_web() and p.services.only == CHATGPT


def test_chatgpt_errand_waits_for_its_own_yes_and_uses_the_right_meter(plans, tmp_path):
    from types import SimpleNamespace
    from test_errands_chatgpt import ChatGPT, both
    from jarvis.usage import BigJobs

    p = plans
    p.ask("make my chatgpt usage last until sunday")
    worker = both(tmp_path, None, ChatGPT())
    assert p.pacing.active(CHATGPT) and not p.pacing.active(CLAUDE)
    runner = worker.runner
    worker.budget = BigJobs(SimpleNamespace(services=p.services, actions=runner, on_schedule=False,
                                            perhaps_not_me=False, always_allow=SimpleNamespace(standing_in=False)))
    runner._ask("Shall I send it?", lambda: "sent", sending=True)
    first = runner.pending
    request = "Compare three rackets and make a table"
    assert "earlier question" in worker.start(request)[1]
    assert runner.pending is first and not worker.prompts
    runner.answer_pending("no")
    assert "ChatGPT" in worker.start(request)[1]
    assert runner.pending.themselves and not worker.prompts
    runner.answer_pending("no")
    assert not worker.jobs and not worker.prompts

    def finish(job):
        p.gpt.meters["week"].percent += 2
        job["state"] = "done"

    worker._do = finish
    worker.budget.run(worker, {"uses": [], "on": CHATGPT, "parts": []})
    assert p.pacing.costs == {f"{CHATGPT}/errand/weekly_all": [2]}


@pytest.mark.parametrize("service", [CHATGPT, CLAUDE])
def test_a_lookup_with_only_service_settings_needs_no_pacing_file(service):
    from types import SimpleNamespace
    from jarvis.services import Services

    client = Fake("a source")
    cfg = SimpleNamespace(codex={"enabled": service == CHATGPT}, claude={})
    s = Services(cfg, lambda: client, client if service == CLAUDE else None)
    assert s.available() == [service] and not s.pacing.active()
    s.pacing_reply("make my usage last until sunday")
    assert s.pacing.active(service) and s.defer("memory")
