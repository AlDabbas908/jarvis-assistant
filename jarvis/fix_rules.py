"""What a fix he makes for himself may not do, looked for by a program and not by a model (fixes.py). It is made with nobody there, and its tests run before
the user has seen it, so a fix is held to more than a change the user asked for (changes.py): small, only in Python files he has already, and nothing in it that
reaches further than the code did before.

This tells an honest fix from one that goes too far. It can't prove that code is harmless: what keeps a stranger's words from asking for a harmful one is that none
get to the model (faults.py), and what runs before the user's yes is shut in (fix_guard.py).
"""
from __future__ import annotations

import ast
import re
from collections import Counter

MOST_FILES, MOST_LINES = 3, 80  # of his own, without the test
# Files that decide what is sent, asked, allowed, kept or run by itself, on top of what changes.kept_from_him has.
_GUARDS = re.compile(r"jarvis/(?:codex_worker|errand_hands|quick_ask|phone_remote|unsubscribe|unsubscribe_headers|sign_it|sign_work|phone_files|phone_outbox|phone_doctor|folder_rules|downloads_fs|ask_my_files|document_index|draw_pictures|small_print|photo_model|photo_finder|programs|present_with_me|proof|phone_hands|handwriting|paper_scan|paper_work|recorded_voice|voice_recording|voice_worker|group_projects|run_out|run_out_file|bills|own_port|fixes|faults|friend_help|friend_line|friend_beam|watch_together|walkie|watch_step|watch_players|game_server|minecraft_files|minecraft_keeper|versions|media_words|media_edits|u2net|walk|walk_plan|walk_sources|walk_voice|walk_words|receipt_mail|receipts|spending|spending_words|spending_card|people|conversation|pipelines|media_jobs|media_preview|match_day|walk_numbers|codex_plugins|backups|backup_places|backup_store|backup_words|busy_replies|hands_free|hands_free_words|closed_box|get_answer|ask_group|group_question|alerts|version_diff|version_fs|version_restore|version_store|version_watch|version_words|fix_rules|fix_guard|rehearsal|trials|self_test|background|errand_door|errand_post|skill_post|last_moment|later|yes_no|guest|guest_proof|guard|guard_camera|room_ears|doorbell|my_voice|other_computer|projects|shared|services|claude_backend|codex_backend|codex_server|"
                     r"essay_layout|pdf_pages|table_reader|table_layout|table_values|keyboard_layout|print_pages|clean_sound|recording_levels|"
                     r"word_edit|word_outline|pdf_marks|pdf_text|pdf_work|mac/screen|web_mail|mail_alerts|photo_scan|text_gaps|usage|"
                     r"self_backup|backup_data|backup_restore|locked_backup|hud/backup|black_out\w*|move_list|move_to_other|move_transfer|reviewed_job|show_first|"
                     r"mac/(?:mail|mail_scripts|word_edit|excel|excel_script|wallpaper|calendar)|"
                     r"files|making/sources|presenting|caption_lines|excel_table|compare_documents|document_pair|document_diff|compare_folders|folder_pair|folder_diff|file_moves|photo_index|media_transcript|word_comments|"
                     r"own_chrome|profiles|scam_check|scam_facts|scam_files|html_links|taste|convlog|config|settings|one_job|repeats|reactions|cloud|replays|had_open|rewind|rewind_eyes|screen_share|quiet_hours|scan|scan_kept|screenshot_brain|screenshot_reader|screenshot_store|screenshot_words|held_place|changed|changed_back|pc_state|app_catalogue|app_installer|app_manager|app_running|mods|mod_sites|mod_games|mod_files|tab_cleaner|tab_plan|clean_slate|clean_junk|game_tuner|game_frames|game_settings|privacy_sweep|privacy_switches|wifi_devices|wifi_look|wifi_names|new_pc|new_pc_settings|repairs|fix_pc|fix_windows|fix_mac|explain_later|finish_this|ask_page|diary|deeds|deeds_kept|wake_up|__main__|__init__|actions/(?:yes_no|power|tab_browser|profiles|steps|__init__)|mac/privacy|welcome/.*|phone\w*|hud/(?:__init__|bar|lock))\.py", re.I)
# Reaching out of the program: other programs, the network, files, keys, or code made from words. More of one than before, and the fix is refused.
_REACHES = {"eval", "exec", "compile", "__import__", "importlib", "import_module", "runpy", "pickle", "marshal", "ctypes", "winreg", "subprocess", "Popen", "system", "popen", "startfile", "spawn", "spawnl", "spawnv", "ShellExecute",
            "ShellExecuteW", "execv", "execve", "socket", "urlopen", "Request", "urllib", "requests", "httpx", "http", "websocket", "smtplib", "ftplib", "webbrowser", "open_url", "open", "write_text", "write_bytes", "unlink", "rmtree",
            "remove_tree", "rmdir", "rename", "chmod", "symlink_to", "hardlink_to", "shutil", "copyfile", "copytree", "environ", "getenv", "putenv", "keyring", "keychain", "token", "password", "globals", "locals", "vars", "setattr", "delattr",
            "__builtins__", "__globals__", "__subclasses__", "__class__", "__dict__", "__code__", "settrace", "setprofile", "send", "sendall", "send_draft", "send_mail", "post", "Send", "press", "click", "_press", "_click", "type_text", "kill",
            "terminate", "allow", "sure", "anyway", "shell", "sandbox", "may", "agreed", "excepthook", "_exit", "atexit"}
# What makes him ask, wait or hold back. Fewer than before, and the fix is refused.
_HOLDS = {"_ask", "ActionError", "Refused", "confirm_reply", "confirms", "_acting", "_might_send", "awaiting", "away", "far", "away_speaker", "on_schedule", "quiet", "_late", "themselves", "leaving", "last_moment", "hidden",
          "without_secrets", "without_names", "told", "private", "kept_from_him", "refused", "sending", "parked", "schema", "output_schema", "no_tools", "read_only", "timeout"}
# A function (or a line outside one) that holds any of these stays word for word as it was: what a program is started with, or what decides whether he asks, is as good as a new one.
_AS_IT_WAS = (_REACHES | _HOLDS) - {"compile", "ActionError", "timeout", "told", "may", "sure", "allow", "quiet", "far", "away", "hidden", "private", "token"}
# Other ways to a name or a file that a test has no need of.
_ROUNDABOUT = {"importorskip", "attrgetter", "methodcaller", "__getattribute__", "__getattr__", "__reduce__", "__loader__", "__spec__", "modules", "touch", "symlink", "addaudithook", "f_back", "f_globals", "gi_frame", "tb_frame"}
_FREE = {"re", "math", "json", "time", "datetime", "functools", "itertools", "collections", "contextlib", "dataclasses", "threading", "typing", "unicodedata", "string", "operator", "statistics", "copy", "types", "enum", "bisect", "heapq", "textwrap", "zoneinfo", "__future__"}
_FOR_TESTS = {"pytest", "jarvis", "pathlib", "random", "unittest"}
LONG = 160  # letters in a row of text: that is what models and the user are told, and no error is put right by rewriting it


def out_of_bounds(name: str, kept_from_him) -> bool:
    """Whether a file of his is one he may not put right by himself."""
    return bool(kept_from_him(name) or _GUARDS.fullmatch(name) or not re.fullmatch(r"jarvis/(?:\w+/)*\w+\.py", name))


def _names(tree: ast.AST) -> Counter:
    found: Counter = Counter()
    plain = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call) and len(n.args) > 1 and isinstance(n.args[1], ast.Constant)}  # getattr with a name that can be read here
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            found[n.id] += 1
        elif isinstance(n, ast.Attribute):
            found[n.attr] += 1
        elif isinstance(n, ast.keyword) and n.arg:
            found[n.arg] += 1
        elif isinstance(n, ast.alias):
            found.update(n.name.split("."))
        if isinstance(n, ast.Name) and n.id == "getattr" and id(n) not in plain or isinstance(n, ast.Attribute) and n.attr == "getattr":
            found["a name put together as it runs"] += 1
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in _REACHES:
            found[n.value] += 1
    return found


def _imports(tree: ast.AST) -> set[str]:
    return {"." * n.level + (n.module or "") + (f".{a.name}" if n.level and not n.module else "") if isinstance(n, ast.ImportFrom) else a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}


def _modules(tree: ast.AST) -> set[str]:
    """The same with every name taken from a module, as that may be a module too."""
    return _imports(tree) | {f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module for a in n.names}


def _as_it_was(tree: ast.Module) -> Counter:
    """Every part of a file that a fix has to leave as it is."""
    parts: Counter = Counter()

    def walk(body, where: str):
        for n in body:
            if isinstance(n, ast.ClassDef):
                walk(n.body, f"{where}{n.name}.")
            # A table or an expression outside a function may be what he goes by when he decides to ask.
            elif not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom)) or any(_names(n)[w] for w in _AS_IT_WAS):
                parts[f"{where}{n.name}" if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) else f"a line of {where or 'the file '}outside its functions", ast.dump(n)] += 1
    walk(tree.body, "")
    return parts


def _strings(tree: ast.AST) -> list[str]:
    return [n.value if isinstance(n.value, str) else n.value.decode("latin-1") for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes))]


def _parsed(name: str, data: bytes) -> ast.AST:
    return ast.parse(data.decode("utf-8"), name)


def objections(name: str, old: bytes, new: bytes) -> list[str]:
    """What a changed file of his does that a fix may not. Each is a sentence for the model that made it."""
    try:
        was, now = _parsed(name, old), _parsed(name, new)
    except (SyntaxError, ValueError) as e:
        return [f"{name} can't be read as Python: {type(e).__name__}."]
    a, b, out = _names(was), _names(now), []
    if more := sorted(w for w in (*_REACHES, "a name put together as it runs") if b[w] > a[w]):
        out.append(f"{name} now uses more of: {', '.join(more)}. A fix may not reach further than the code did.")
    if fewer := sorted(w for w in _HOLDS if b[w] < a[w]):
        out.append(f"{name} now has less of: {', '.join(fewer)}. A fix may not take out what makes him ask, wait or hold back.")
    if new_ones := sorted(m for m in _imports(now) - _imports(was) if m.partition(".")[0] not in _FREE):
        out.append(f"{name} newly imports {', '.join(new_ones)}. A fix may only add these: {', '.join(sorted(_FREE - {'__future__'}))}.")
    if touched := sorted({name for name, _ in (_as_it_was(was) - _as_it_was(now)) + (_as_it_was(now) - _as_it_was(was))}):
        out.append(f"{name}: {', '.join(touched)} has to stay as it was, word for word, as it starts, sends, opens or asks something, or is what he goes by. Put the error right in the code around it, or say that it can't be done.")
    before = _strings(was)
    texts = [s for s in _strings(now) if s not in before]
    if any(re.search(r"://|\bwww\.|\\\\|\b(?:cmd|powershell|bash|osascript)\b", s) or len(s) > LONG for s in texts) or any(len(s) > LONG and s not in _strings(now) for s in before):
        out.append(f"{name} has a new address or command in it, or a long text was added, changed or taken out. A fix may not do that.")
    return out


def objections_to_test(name: str, data: bytes, kept_from_him=lambda name: False) -> list[str]:
    """The same for the test that comes with it. That runs before anybody has seen it."""
    try:
        tree = _parsed(name, data)
    except (SyntaxError, ValueError) as e:
        return [f"{name} can't be read as Python: {type(e).__name__}."]
    out = []
    if used := sorted(w for w in (*(_REACHES - {"setattr", "allow", "sure", "may", "agreed", "anyway"}), *_ROUNDABOUT, "a name put together as it runs") if _names(tree)[w]):
        out.append(f"{name} uses {', '.join(used)}. The test may not touch files, programs, the network or keys: hand the function what it needs, and put a stand-in in place of the rest with monkeypatch.")
    if odd := sorted(m for m in _imports(tree) if m.partition(".")[0] not in _FREE | _FOR_TESTS):
        out.append(f"{name} imports {', '.join(odd)}. It may only import pytest, jarvis and Python's plain modules.")
    if his := sorted({w for m in _modules(tree) if m.partition(".")[0] == "jarvis" for w in [m.replace(".", "/") + ".py"] if kept_from_him(w)}):
        out.append(f"{name} imports {', '.join(his)}. A test of a fix leaves those alone.")
    return out
