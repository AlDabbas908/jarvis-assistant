"""Inventory of the Python call sites that can ask ChatGPT or Claude.

Each row names the enclosing function, callee and (when fixed) response
schema. Repeated calls in one function count separately. Include both the
feature's injected callback and the code that supplies it. No line numbers.
"""
import ast
from collections import Counter
from pathlib import Path


class Calls(ast.NodeVisitor):
    def __init__(self):
        self.scope = ""
        self.calls = []

    def visit_ImportFrom(self, node):
        for alias in node.names:
            if alias.asname and alias.name in {"run_codex", "ClaudeCode", "CodexServer"}:
                self.calls.append(self.scope + ":alias/" + alias.name)

    def visit_FunctionDef(self, node):
        before = self.scope
        self.scope = (before + "." + node.name).strip(".")
        self.generic_visit(node)
        self.scope = before

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
        kw = {k.arg: k.value for k in node.keywords}
        if (name in {"ask", "ask_fn", "ask_", "research", "ask_session", "read_session", "with_connectors",
                     "without_tools", "only_web", "_shut_in", "run_codex", "look_up_", "claude", "codex",
                     "model", "judge", "think", "ask_model", "ask_claude", "ask_chatgpt", "run_claude", "ask_llm"}
                or kw.keys() & {"output_schema", "schema", "only_web", "no_tools"} or "model" in kw and "effort" in kw
                or name == "_collect" and isinstance(fn, ast.Attribute) and (fn.value.id if isinstance(fn.value, ast.Name) else "") in ("self", "server")
                or name in ("look", "_ask", "_have", "_run") and any(
                    isinstance(a, ast.Name) and a.id in {"SCHEMA", "CHANGE", "TURN", "CHECK", "ADVICE", "SORTED"} for a in node.args)
                or name in ("_json", "draft", "find") and any(isinstance(a, ast.Name) and a.id.isupper() for a in node.args[1:])
                or name in ("search", "web") and isinstance(fn, ast.Attribute) and getattr(fn.value, "id", "") in ("self", "services")
                or isinstance(fn, ast.BoolOp) and any(getattr(v, "attr", "") == "ask" for v in fn.values)
                or name in {"_ask", "_send", "_request", "plan", "draft", "search", "find", "write", "look_up", "call", "edit", "_ask_for_plan", "_think", "work"}
                and any(isinstance(a, ast.Name) and a.id.startswith("prompt") for a in node.args)
                or name in ("_told_by", "generate_content", "invoke_model") or name == "create" and getattr(getattr(fn, "value", None), "attr", "") in ("completions", "messages", "responses")
                or name == "_send" and isinstance(fn, ast.Attribute) and getattr(fn.value, "id", "") == "services"):
            schema = kw.get("output_schema", kw.get("schema"))
            if not schema:
                schema = next((a for a in node.args[1:] if isinstance(a, ast.Name) and a.id.isupper()
                               or isinstance(a, ast.Attribute) and a.attr.isupper()), None)
            field = ast.unparse(schema) if isinstance(schema, (ast.Name, ast.Attribute)) else ""
            label = self.scope + ":" + ast.unparse(fn).replace(" ", "")
            if name == "ask_fn" and len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                label += "/" + node.args[1].value
            if field and field.rpartition(".")[2].isupper() and name != "ask_fn":
                label += "=" + field
            self.calls.append(label)
        self.generic_visit(node)


def found():
    root = Path(__file__).resolve().parents[1] / "jarvis"
    for path in sorted(root.rglob("*.py")):
        code = path.read_text(encoding="utf-8")
        visitor = Calls()
        visitor.visit(ast.parse(code))
        if visitor.calls:
            yield path.relative_to(root).with_suffix("").as_posix(), Counter(visitor.calls)

MODEL_CALLS = {
    "actions/__init__": "_make_screen:services.ask_fn/screen _make_screen:functools.partial",
    "actions/runner": "_carry_out:self.projects.ask",
    "actions/screen": "_loop:self._think _think.work:self.ask=STEP_SCHEMA",
    "always_allow": "covers:self.ask=SCHEMA make_always_allow:brain.services.ask_fn/always_allow",
    "app_shortcuts": "_lookup:web.research=_SCHEMA",
    "app_menus": "_suggest:ask=_SCHEMA make_app_menus:brain.services.ask_fn/app_menus make_app_menus.choose:ask",
    "ask_my_files": "handle:b.services.ask=_SCHEMA",
    "ask_page": "answer:self.ask=SCHEMA make_ask_page:services.ask_fn/ask_page make_ask_page.ask:fn shared_page:web.research",
    "ask_video": "answer:self.ask=SCHEMA make_ask_video:services.ask_fn/ask_video make_ask_video.ask:fn",
    "between": "_model.ask:self.ask=_SCHEMA make_between:ask",
    "black_out": "_model:self.brain.services.ask_fn/black_out _model:ask",
    "black_out_words": "quotes:ask=_QUOTES",
    "brain": (
        "_act:self._ask_for_plan _work:self.brain.services.ask=PLAN_SCHEMA __init__:self.services.ask*9 __init__.ask_chat:self.services.ask "
        "__init__:functools.partial __init__:self.services.ask_fn/pipelines __init__:self.services.ask_fn/languages "
        "__init__:self.services.ask_fn/memory __init__:self.services.ask_fn/corrections __init__:self.services.ask_fn/taste "
        "__init__:self.services.ask_fn/lessons __init__:self.services.ask_fn/interpreting "
        "__init__:self.services.ask_fn/discord_call __init__:self.services.ask_fn/replays "
        "__init__:self.services.ask_fn/shown __init__:self.services.ask_fn/diary _make_character.ask:self.services.ask "
        "_join_reactions:self.services.ask _sheet_answer.ask:self.services.ask _read_ia.ask:self.services.ask "
        "_make_cards.ask:self.services.ask _mock_reply.ask:self.services.ask _quiz_answer.ask:self.services.ask "
        "_sit.ask:self.services.ask _draw_mind_map.ask:self.services.ask=SCHEMA _review.ask:self.services.ask "
        "_practise.ask:self.services.ask _argue.ask:self.services.ask "
        "_use_hands_free.without_tools:self.services.ask_fn/hands_free _use_hands_free.without_tools:self.services.ask_fn(roomy(section),'hands_free') "
        "_use_hands_free.web:self.services.ask_fn/hands_free _use_hands_free:without_tools*2 _use_hands_free:web "
        "_from_photo:self.services.ask _scanned_paper.look:self.services.ask _typed_notes.look:self.services.ask=SCHEMA "
        "_marked_paper.ask:self.services.ask _from_sketch.ask:self.services.ask _dates_from_photo:self.services.ask=SCHEMA "
        "_circled:self.services.ask _draw.ask:self.services.ask=SCHEMA route:self.services.ask_fn/router "
        "_answer.yes:self._ask _ask:self.services.ask*2 _change_selection:self.services.ask "
        "asked_for:self.services.ask=abilities.CHECK_SCHEMA _ask_for_plan:self.services.ask=PLAN_SCHEMA*2"),
    "caption_lines": "translate.ask:ask",
    "card_sources": "_link:web.research=PAGE",
    "changes": "_write:self.edit _write:_told_by make_changes.edit:services.claude.edit make_changes.edit:run_codex",
    "character_maker": "make:askorself.ask=SCHEMA",
    "chase_emails": "_draft:self.draft=DRAFT make_chase_emails.draft:services.ask",
    "chats": "_gists:ask=GISTS _answer:self.ask=ANSWER",
    "claude_backend": (
        "__call__:self._collect research:self._collect edit:self._collect list_skills:self._collect work:self._collect "
        "with_connectors:self._collect ask_session:self._collect read_session:self._collect read_usage:self._collect"),
    "closed_box": "_json:self.ask=_WORK work:self.search",
    "cloud": "link:self.e.claude.read_session _look:self.e.claude.read_session",
    "codex_backend": "run_codex:_run_codex*2",
    "codex_plugins": "work:server._collect",
    "codex_server": (
        "ask:self._collect __call__:self._ask __call__:self.fallback without_tools:self._shut_in only_web:self._shut_in "
        "_shut_in:server.ask research:server.ask _ask:server.ask*2"),
    "codex_worker": "work:server._collect",
    "copy_picture": "_offer.confirmed:pr.model=_SCHEMA",
    "corrections": "learn:self.ask=SCHEMA make_corrections.learn:ask",
    "council": "answer:ask",
    "deals": "_do:self.ask make_deals.ask:web.research=SCHEMA",
    "debate": "answer:ask _weigh:ask=VERDICT_SCHEMA",
    "diary": "write:self.ask=SCHEMA make_diary.write:ask",
    "discord_call": "_answer_one.ask:self._ask make_discord_call:ask_fn make_discord_call.answer:ask",
    "draw_pictures": "allowed:client.without_tools=CHECK generate:client._shut_in",
    "dream": "build:self._have=SCHEMA change:self._have=CHANGE _have:self.ask*2 make_dreams.ask:services.ask",
    "errands": (
        "_turn:self._run=TURN _checked:self._run=CHECK _planned:self.plan _run:self.claude.work _on_chatgpt:self.chatgpt.work _found:web.research=FOUND "
        "make_errands:services.ask_fn/errands make_errands:ask"),
    "explain_later": "teach:ask teach.ask:brain.services.ask=SCHEMA",
    "finish_this": "_answer:self.ask make_finisher:services.ask_fn/finish_this make_finisher.ask:fn",
    "fix_pc": "_thought:self.think=SCHEMA make_pc_fixer:brain.services.ask_fn/fix_pc make_pc_fixer.ask:fn",
    "fixes": "_write:self.edit _write:_told_by make_fixes.edit:services.claude.edit",
    "flashcards": "make:ask=DECK",
    "friend_plans": "_other_part:self.talk._json=PART",
    "friend_talk": "_put_question:self._json=WORDS _json:self.ask _other_windows:self._json=FREE",
    "gadgets": "_do:self.ask=SCHEMA make_gadgets:services.ask_fn/little_tools make_gadgets.ask:ask_",
    "gather": "_json:self.ask _reword:self._json=REWORDED _judge:self._json=ANSWERS",
    "get_answer": "_json:self.ask _written:self._json=PLAN _judge:self._json=ANSWER",
    "group_projects": "_with_ideas:self.ask=IDEAS",
    "guest": "answer:self.ask",
    "had_open": "by_model:self.ask make_had_open:services.ask_fn/had_open make_had_open.call:fn",
    "hands_free": "_listen:self._json=TALK _answer:self._json=TALK _json:self.think _web:self.search _first:self._json=FIRST",
    "ia": "look:ask=SCHEMA",
    "inbox": "act:self._json=SORTED _json:self.ask _draft:self._json=DRAFT",
    "interpreter": "_model:self.ask=_SCHEMA make_tongues:ask*2",
    "lab_results/__init__": "photo:b.services.ask=SCHEMA",
    "legion": (
        "_do:self.think=PLAN _do:self.think=JOINED _one:self.ask make_legion:services.ask_fn/legion "
        "make_legion.ask:web.research=SCHEMA make_legion.think:call"),
    "lessons": "_do:self.ask=SCHEMA _write_call:self.ask=call_notes.SCHEMA make_lessons.write:ask",
    "maker": "make_maker:services.ask_fn/making make_maker.ask:ask_ make_maker.look_up:web.research",
    "making/pictures": "make_finder.find:ask=_WHICH",
    "making/speaker_notes": "_draft:job.ask=_NOTES _draft:job.ask=_CHECK _picture:job.ask=_DESCRIBE",
    "making/translate": "_words:job.ask=_WORDS _pdf:job.ask=_PAGE",
    "making/write": (
        "ask:self.m.ask_ _plan:self.ask=PLAN _look_up:self.m.look_up_=FOUND _material:self.ask=TAKEN "
        "_pile.take:self.ask=ROWS _pile:self.ask=ABOUT_ROWS _write:self.ask _checked:self.ask=CHECK _checked:self.ask "
        "_again:self.ask*2 form:self.ask=FILLED*2 form:self.ask=CHECK"),
    "marks": "_fixes:self.ask=FIXES",
    "memory": "learn:self.ask=LEARN_SCHEMA make_memory.learn:ask",
    "mind_map": "_grow:self.ask _asked:ask make_mind_maps:services.ask_fn make_mind_maps:call=SCHEMA",
    "mock_exam": "answer.ask:model _set:ask=SET _read:ask=pp.READ_SCHEMA _mark:ask=GRADE",
    "off_record": "answer:b.services.web.research=ANSWER answer:b.services.ask=ANSWER",
    "on_watch": "_look:self.ask=STEP make_on_watch:services.ask_fn/screen_watch make_on_watch.look:ask",
    "orders": "look:self.codex.work",
    "page_watch": "_settle:self.find=FOUND make_page_watch.find:web.research",
    "palace": "_do:self.ask=SCHEMA make_palaces:services.ask_fn/memory_palace make_palaces.ask:ask_",
    "paper_scan": "scan:look=SCHEMA",
    "partner": "answer:ask*2",
    "past_papers": "_read:ask=READ_SCHEMA _mark_some:ask=MARK_SCHEMA",
    "pdf_jobs": "_quotes:brain.services.ask=QUOTES",
    "people": "_read:self.ask=FOUND",
    "phone_share": "_read:brain.services.ask=_ANSWER",
    "picture_reader": "model:b.services.ask",
    "pictures": "_videos:self.find=VIDEO make_pictures.find:web.research",
    "pipelines": "_study:self.ask=LEARN_SCHEMA _study_habits:self.ask=HABITS_SCHEMA make_pipelines.study:ask",
    "playlist_maker": "_run:self.ask=ANSWER make_playlist_maker.ask:claude.with_connectors",
    "plugins": "_ask:self.claude.work=sk.SCHEMA",
    "podcast": "_write_it:self.ask _plan:self.ask make_podcasts:services.ask_fn/podcast make_podcasts.ask:write",
    "presenting": "_weigh:ask=ANSWERS_SCHEMA review:ask=REVIEW_SCHEMA",
    "project_room": "_read:self.claude.ask_session _draw:self.claude=DRAWN",
    "projects": "_look:self.claude.ask_session",
    "quick_ask": "answer_material:brain.services.ask=ANSWER_SCHEMA",
    "quiz": "_start:ask=ROUND_SCHEMA _judge:ask=MARK_SCHEMA",
    "reactions": "_judge:self.ask=JUDGE",
    "recheck": "_ask:services.ask _web:web.research=_WEB _compare:_ask=_COMPARE answer.check:_ask=_ANSWER",
    "recording_notes": "finish:self.ask=SCHEMA make_recordings:services.ask_fn make_recordings.writer:ask",
    "references/essay": "untangle:model",
    "references/lookup": "search:self.web.research _check:self.search",
    "replays": "_do:self.ask=FIND _do:self.ask=TELL make_replays.look:ask",
    "replies": "_json:self.ask _sort:self._json=OWED _again:self._json=DRAFT _suggest:self._json=IDEAS",
    "report_writer": "write.work:ask=SCHEMA make_writer:services.ask_fn/report make_writer:ask",
    "research": "_look_up:self.ask make_research.ask:web.research=SCHEMA",
    "reviewed_job": "prepare:ask _part:e._run=TURN",
    "router": "choose_route:ask",
    "scam_check": (
        "_sort:self.judge=JUDGE _do:self.ask make_scam_check:services.ask_fn/scam_check make_scam_check.judge:fn "
        "make_scam_check.ask:web.research=SCHEMA"),
    "services": (
        "research:there[name].research __call__:self.services.ask_fn/looked_up __call__:ask _send:ask _request:self._send ask:self._request*3 "
        "ask_fn.ask:self.ask public_answer:self.services.ask_fn/guest public_answer:ask"),
    "show_first": "_ask_model:b.services.ask",
    "show_how": "_plan:self.ask=STEP_SCHEMA _certain:self.ask=CHECK_SCHEMA make_show_how:services.ask_fn make_show_how.ask:call",
    "shown": "_write_up:self.ask=SCHEMA make_shown.write:ask",
    "sketch": "_flat:ask=SCHEMA*2 _solid:ask=SOLID_SCHEMA*2",
    "skill_on_chatgpt": "work:e.chatgpt.work*2",
    "skills": "run:self.claude.work _on_chatgpt:self.other.work=SCHEMA _ask.work:self.claude.work=SCHEMA",
    "small_print": "_image:ask=READ _review:ask=REVIEW",
    "solids": "make:self.ask=SCHEMA*2 make_solids.ask:services.ask",
    "spreadsheet": "prepare:ask=SCHEMA",
    "taste": "learn:self.ask=SCHEMA make_tastes.learn:ask",
    "teacher_comments": "_suggest:brain.services.ask=word_edit._SCHEMA",
    "the_rest": "_infer.ask:self.shown.ask=SCHEMA",
    "trials": "_model.ask:services._send",
    "tricks": "written:ask=SCHEMA",
    "updates": "_in_words.work:self.ask make_updates:services.ask_fn/updates make_updates:fn",
    "vault_maker": "_sort:self._ask=SORTED _ask:self.ask make_vault_maker:services.ask_fn/vault_maker make_vault_maker:write",
    "vision": "look.work:self.services.ask",
    "voice_messages": "answer:ask=ANSWER",
    "walk_sources": "_repair:self._ask=SCHEMA prepare:self._ask=SCHEMA advise:self._ask=ADVICE _ask:self.claude prepare:self.claude.research=SCHEMA",
    "welcome/accounts": "_try:self._askorself.ask ask:run_codex ask:claude",
    "whiteboard/__init__": "make:ask*2",
    "word_list": "extract:ask=SCHEMA",
    "word_edit": "rewrite:brain.services.ask=_SCHEMA",
    "workshop": "_do:self.ask=SCHEMA make_workshop:services.ask_fn/workshop make_workshop.ask:ask_",
}

# Same spelling but no model answer, e.g. asking a person, an OS API, or a budget check.
# Exceptions are individual calls so another ask in the same module still fails.

OTHER_CALLS = {
    "actions/his_monitor": "_set_lock:ask*2",
    "actions/nvidia": "replaying:self.ask _capture:self.ask",
    "arabic_ears": "write_down:model transcribe.heard:model",
    "chess": "_undo:self.mind.think _hint:self.mind.think _stand:self.mind.think _reply:self.mind.think*2",
    "claude_backend": "_collect:working_on.claude",
    "codex_server": "ask:self._start_thread _collect:working_on.codex _ask:dict",
    "collect_sources": "handle:self._collect",
    "config": "load_config:Route",
    "deals": "_begin:self.budget.ask make_deals:Deals",
    "discord_voice": "look_up:ask",
    "errands": "_one:threads.ask start:self.budget.ask make_errands:Errands",
    "friend_help": "_ask_suggest.other:ask _put:ask _stands:ask",
    "friend_plans": "_ask_now:ask _again:ask",
    "friend_talk": "_again:ask _tell:ask*2 _news:ask*2",
    "going_on": "_judge:self._own.judge",
    "hud/window": "fill:b.ask*2 page:self.ask window:self.ask",
    "in_public": "this_computer:ask",
    "legion": "start:self.budget.ask make_legion:Legion",
    "lyrics": "find:ask*2",
    "mac/airdrop": "offer:ask",
    "mac/apple_apps": "choose:self.ask",
    "mac/notes_app": "find.selected:ask",
    "mac/pc": "ask_for_control:ask",
    "mac/setup": "main:ask",
    "mac/shortcuts": "request:ask",
    "main": (
        "_welcome:ask _give:bus.publish _respond:entry.update*2 _respond:bus.publish*2 _warn_of_no_copy.offer:ask "
        "_reach_friends.say:ask _hands_free.say:ask _tell_jobs.comparison.install:ask"),
    "maker": "_given:self.research _queue:self.budget.ask _meant:self.research",
    "new_pc_settings": "parameter:ask*2 precision:ask*2",
    "one_job": "add:worker.budget.ask _offer.install:self.ask",
    "orders": "make_orders:Orders",
    "pdf_page_jobs": "act:ask act.run:ask",
    "phone": "listen.do_POST:phone.remote.ask",
    "phone_doctor": "run:self.ask page:self.ask",
    "pictures": "from_commons:_json=COMMONS from_openverse:_json=OPENVERSE look:ask*2 _videos:_json=OEMBED",
    "plugins": "make_plugins:Plugins",
    "podcast": "start:self.budget.ask",
    "printing": "_cups:ask*2",
    "project_room": "make_room:Room",
    "readings": "_snapshot:ask",
    "rehearsal": "make:model",
    "research": "start:self.budget.ask make_research:Research",
    "rewind": "_offer:ask _forget:ask",
    "scam_check": "make_scam_check:ScamCheck",
    "services": "options:replace for_request:replace public_answer:options.update",
    "sign_it": "_confirm_removal:runner._ask",
    "sign_work": "_fields:ask*2",
    "skills": "start:self.budget.ask make_skills:Skills",
    "sound_devices": "_winmm:ask",
    "threads": "_handled:self.ask*2 _named:self.ask _shown:self.ask _told:self.ask _part:self.ask",
    "trials": "_chess:Mind().think",
    "turn_end": "_work:ends.model",
    "vault_maker": "_weigh:self.budget.ask",
    "version_store": "capture:self._collect*2 thin:self._collect delete:self._collect",
    "wifi_look": "_adapters:ask _who_has:ask",
}


def entries(table):
    for module, row in table.items():
        for cell in row.split():
            site, _, count = cell.partition("*")
            yield module, site, int(count or 1)


def inventory():
    expected = {}
    for table in MODEL_CALLS, OTHER_CALLS:
        for module, site, count in entries(table):
            expected.setdefault(module, Counter())[site] += count
    return expected
