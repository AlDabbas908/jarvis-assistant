"""A change to Jarvis himself, made because the user asked for it, and offered to those who make him as a pull request on the public
GitHub page this copy came from. Only a copy that reports there has this (reports.py), and he never starts it by himself.

    "Change yourself so that timers show the seconds", "fix that in yourself", "make a pull request that adds Deezer"

1. He says what it takes, and starts on a yes. In the background he downloads the newest version of himself into a folder of its own and has
   Claude or ChatGPT change the files there. The Jarvis in use isn't touched, and doesn't get the change: that comes with an update, if it is accepted.
2. He runs the tests that have to do with it in that copy, and once more has it put right if one fails that didn't before.
3. The display shows what it does in plain words, and every line that would become public. Another yes sends it from the user's own GitHub
   account (github.py): a copy of the page there, a branch in it and a pull request. "Report it instead" sends only the idea.

Whether it goes in is up to those who run the page. Files that decide what runs by itself, what is sent out or how he is updated are never his to
change (kept_from_him). The model can't run commands, but the tests run what it wrote, as this user, like all of Jarvis: they get neither the user's
folders nor any key by way of their surroundings, which isn't the same as being locked up.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from . import failures
from . import in_public
from .background import Background
from .codex_backend import CodexError
from .github import API, SITE, GitHubError, send
from .hud.stage import MAX_CARD
from .reports import _WHOM, Draft
from .suggestions import OFFER_SECONDS, _words

MINUTES, TEST_MINUTES = 30, 30
ROUNDS = 2                       # one go, and one to put right what a test found
MOST_FILES, MOST_LINES = 25, 1500
MOST_BYTES = 120 * 1024 * 1024   # of the version he downloads
FORK_SECONDS = 120
TOLD = "OFFER.json"              # where the model says what it did
ALWAYS = ("tests/test_guide.py", "tests/test_together.py")
_HIS_OWN = re.compile(r"(?:\.github|installer|tools|\.release)/|(?:CLAUDE|SECURITY|LICENSE|NOTICE|CODEOWNERS)(?:\.\w+)?$|(?:requirements[\w.-]*\.txt|release\.json|project_links\.yaml|\.git\w+)$|[^/]+\.(?:bat|command|sh|ps1|toml|cfg|ini)$|"
                      r"jarvis/(?:ask_group|group_question|chat_files|in_front|whatsapp|whatsapp_files|whatsapp_audio|voice_send|voice_requests|voice_note|"
                      r"unsubscribe_history|unsubscribe_review|unsubscribe_rules|copy_picture|picture_reader|video_captions|went_wrong|recheck|spreadsheet|excel_com)\.py$|jarvis/lab_results/|"
                      r"jarvis/(?:essay|essay_word|pdf_page_jobs|table_from_picture|keyboard_field|wrong_keyboard|clean_recording|print_jobs|print_queue|printing|offline_later|recording|recording_files|hud/recording|screen_video|windows_capture|mac/hearing)\.py$|"
                      r"jarvis/mac/(?:film|film_stream|film_frameworks|film_sign|silent_film|photos|presentations)\.py$|"
                      r"jarvis/(?:app_menus|mac/(?:menus|contacts)|mac_contacts|gmail_page|gmail_web|mailboxes|double_photos|photo_bin|double_files|copy_bin|copy_scan|reusable_texts|pdf_jobs|hud/quick_(?:capture|webview|windows))\.py$|"
                      r"jarvis/(?:unreadable|file_moves|same_letter|letter_list|letter_template|maker|making/speaker_notes)\.py$|"
                      r"jarvis/hud/static/phone/(?:phone|outbox)\.js$|"
                      r"jarvis/(?:another_way|right_name|what_heard|chase_emails|mail_thread|recording_notes|teacher_comments)\.py$|jarvis/references/|"
                      r"(?:workspace/)?[.]jarvis_shortcuts[.]json$|jarvis/mac/(?:apple_apps|shortcuts|airdrop|notes_app)\.py$|"
                      r"tests/conftest\.py$|jarvis/(?:codex_worker|errand_hands|errand_door|skill_post|quick_ask|hud/static/quick|handwriting|paper_scan|paper_work|unsubscribe|unsubscribe_headers|sign_it|sign_work|phone_files|phone_outbox|phone_doctor|folder_rules|downloads_fs|ask_my_files|document_index|draw_pictures|small_print|photo_model|photo_finder|programs|present_with_me|proof|recorded_voice|voice_recording|voice_worker|group_projects|run_out|run_out_file|bills|mind_map|own_port|updates|release_updates|release|supervisor|certificates|start|removal|github|changes|reports|report_writer|suggestions|in_public|plain_words|secrets_out|always_allow|phone|discord_call|discord_voice|phone_button|phone_car|phone_watch|phone_remote|phone_hands|own_hand|other_computer|hud/(?:__init__|bar)|known|pipeline_files|tricks|shown|friends|friend_talk|friend_tricks|friend_plans|friend_help|friend_line|friend_beam|watch_together|walkie|watch_step|watch_players|game_server|minecraft_files|minecraft_keeper|cloud|reactions|busy_replies|hands_free|hands_free_words|closed_box|hand_in|fixes|faults|fix_rules|fix_guard|repairs|fix_pc|fix_windows|fix_mac|rehearsal|trials|self_test|gadgets|gadget_page|gadget_apps|app_page|app_face|rewind|rewind_eyes|screen_share|quiet_hours|guest|guest_proof|guard|guard_camera|scan|backups|clean_slate|clean_junk|backup_places|backup_store|scan|app_catalogue|app_installer|app_manager|app_running|mods|mod_sites|mod_games|mod_files|changed_back|game_settings|new_pc|new_pc_settings|privacy_sweep|privacy_switches|mac/privacy|wifi_devices|wifi_look|wifi_names|scam_check|scam_facts|scam_files)(?:\.py$|/)|jarvis/(?:toddle_hand_in|hud/static/(?:guest|gadgets))\.js$|jarvis/(?:changes_tests\.txt|welcome/)", re.I)
_TEXT = {".py", ".js", ".css", ".html", ".yaml", ".yml", ".md", ".json", ".txt", ".svg"}

_SELF = r"(?:yourself|you|jarvis|your(?: own)? (?:code|program(?:ming)?|source(?: code)?))"
_ME = r"(?:yourself|your(?: own)? (?:code|program(?:ming)?|source(?: code)?))"
_PR = r"(?:pull request|pr)"
_ASKS = [re.compile(p, re.I) for p in (
    rf"(?:change|improve|rewrite|modify|reprogram|edit) {_ME}(?:,|:)? (?:so(?: that)?|to be able to|and|:) ?(?P<what>\S+(?: \S+){{2,}})",
    rf"(?:add|build|put|write|code|program) (?P<what>\S+(?: \S+)*?) (?:in|into|to|in to) {_ME}",
    rf"(?:fix|repair|correct|solve) (?P<what>(?!(?:that|this|it)\b)\S+(?: \S+)+?) in {_ME}",
    rf"(?:make|open|create|write|do|send(?: in)?) (?:a|an|another) {_PR}(?: (?:to|on|for|with) (?:{_WHOM}|{_SELF}))?(?: (?:for|that|to|which|so that|with|about) (?P<what>\S+(?: \S+)*))?")]
_THAT = re.compile(rf"(?:fix|repair|correct|solve|change) (?:that|this|it) (?:in {_ME}|yourself)|(?:make|open|create) (?:a|another) {_PR} (?:for|about) (?:that|this|it)|fix {_ME}", re.I)
_AGAIN = re.compile(r"(?:offer|show(?: me)?|send|open) (?:that|the|my|your|this) (?:change|pull request)(?: (?:again|now|to github|you made))?", re.I)
_HOW = re.compile(r"(?:how(?:'s| is)|what about|any news (?:on|about)|is) (?:that|the|my|your) (?:change|pull request)(?: (?:going|coming along|doing|done|ready|finished))?(?: yet)?", re.I)
_STOP = re.compile(r"(?:stop|cancel|drop|forget|leave|abandon|throw away|delete) (?:that|the|my|your|working on (?:that|the|my)) (?:change|pull request)", re.I)
_IDEA = re.compile(r"(?:(?:no|just|please|then|yes|but) )*(?:report|post|suggest|send|make) (?:it|that)(?: as)?(?: (?:only|just))?(?: (?:an?|the) (?:idea|suggestion|issue|report))?(?: instead)?")


class Trouble(Exception):
    """Why a change came to nothing. kind: one of WHY."""

    def __init__(self, kind: str, more: str = ""):
        super().__init__(more or kind)
        self.kind = kind


WHY = {
    "limit": "the plan's limit was reached", "login": "I've been signed out of {service}", "timeout": "it took too long", "missing": "I can't find {service} on this computer",
    "closed": "I was closed before it was done", "offline": "I couldn't reach GitHub", "nothing": "I couldn't find a way to do it", "his": "it touches how I'm updated or what I send out, and that is for the people who make me",
    "big": "it grew far too big to be looked over", "tests": "it broke something that worked before", "untested": "I couldn't test it, and I don't offer what I haven't tested",
}


def kept_from_him(name: str) -> bool:
    """Files that decide what runs by itself, what leaves the computer or how he is updated, installed and reported on."""
    return bool(_HIS_OWN.match(name)) or PurePosixPath(name).suffix.lower() not in _TEXT


# ---------- the copy ----------
def download(repository: str, sha: str, to: Path):
    ask = urllib.request.Request(f"https://codeload.github.com/{repository}/zip/{sha}", headers={"User-Agent": "jarvis-voice"})
    try:
        with urllib.request.urlopen(ask, timeout=120) as r, open(to, "wb") as f:
            got = 0
            while piece := r.read(1 << 20):
                got += len(piece)
                if got > MOST_BYTES:
                    raise Trouble("big", "the download")
                f.write(piece)
    except OSError as e:
        raise GitHubError("offline", str(e)) from None


def unpack(zipped: Path, to: Path) -> dict[str, str]:
    """GitHub's zip file without the folder everything in it is in. Returns the hash of each file."""
    shutil.rmtree(to, ignore_errors=True)
    hashes = {}
    with zipfile.ZipFile(zipped) as z:
        if sum(i.file_size for i in z.infolist()) > 4 * MOST_BYTES:
            raise Trouble("big", "the download")
        for i in z.infolist():
            name = i.filename.partition("/")[2]
            p = PurePosixPath(name)
            if not name or i.is_dir() or stat.S_ISLNK(i.external_attr >> 16) or p.is_absolute() or ".." in p.parts or re.search(r'[\\:*?"<>|]', name):
                continue
            at = to / name
            at.parent.mkdir(parents=True, exist_ok=True)
            data = z.read(i)
            at.write_bytes(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


def changed(folder: Path, before: dict[str, str], old) -> dict[str, bytes | None]:
    """What is different in the copy: {file: what is in it now, or None if it's gone}. old(name): what was in it."""
    found: dict[str, bytes | None] = {n: None for n in before if not (folder / n).is_file()}
    for at in sorted(folder.rglob("*")):
        name = at.relative_to(folder).as_posix()
        if name == TOLD or "__pycache__" in name or name.startswith((".git/", ".codex/", ".claude/")) or at.is_dir() and not at.is_symlink():
            continue
        if at.is_symlink():
            raise Trouble("his", name)
        data = at.read_bytes()
        if hashlib.sha256(data).hexdigest() == before.get(name):
            continue
        if b"\r\n" in data and not (name in before and b"\r\n" in old(name)):  # Windows, not a change
            data = data.replace(b"\r\n", b"\n")
            if name in before and data == old(name):
                continue
        found[name] = data
    return found


def as_diff(files: dict[str, bytes | None], old) -> str:
    out = []
    for name, data in sorted(files.items()):
        a, b = (x.decode("utf-8", "replace").splitlines() for x in (old(name), data or b""))
        out += [f"--- {name if a else '(new)'}", f"+++ {name if data is not None else '(deleted)'}", *list(difflib.unified_diff(a, b, lineterm="", n=2))[2:]]
    return "\n".join(out)


def added(diff: str) -> str:
    return "\n".join(line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++ "))


def private_in(text: str, names) -> list[str]:
    """What in it looks private: names of people he knows, addresses, folders, passwords."""
    found = [n for n in dict.fromkeys([*names, *in_public.this_computer()]) if in_public.without_names(text, [n]) != text]
    found += [m[0] for p in (in_public._MAIL, in_public._PATH) for m in p.finditer(text) if not re.search(r"@example\.|(?:Users|home)[\\/]+(?:sam|you|me|user|name)\b", m[0], re.I)]
    if any(in_public.without_secrets(line) != line for line in text.splitlines()):
        found.append("something like a password")
    return list(dict.fromkeys(found))[:8]


# ---------- trying it ----------
def tests_for(folder: Path, files) -> list[str]:
    """The tests that have to do with these files: those that name one of them, and the two that look at everything together."""
    stems = {PurePosixPath(n).stem if not n.endswith("__init__.py") else PurePosixPath(n).parent.name for n in files if n.startswith("jarvis/")}
    pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, sorted(stems)))})\b") if stems else None
    found = [t for t in files if re.fullmatch(r"tests/test_\w+\.py", t) and (folder / t).is_file()]
    for at in sorted((folder / "tests").glob("test_*.py")):
        name = f"tests/{at.name}"
        if name in ALWAYS or pattern and (at.stem[5:] in stems or any(pattern.search(line) for line in at.read_text("utf-8", "replace").splitlines() if "import" in line or "jarvis." in line)):
            found.append(name)
    return list(dict.fromkeys(found))


def surroundings(home: Path, tools: Path) -> dict[str, str]:
    """For the tests: what a program needs to run at all, a home folder with nothing in it, and none of the user's keys."""
    keep = {"PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "LANG", "LC_ALL", "DISPLAY"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    for name in ("", "tmp", "roaming", "local"):
        (home / name).mkdir(parents=True, exist_ok=True)
    here = str(home)
    return {**env, "HOME": here, "USERPROFILE": here, "APPDATA": str(home / "roaming"), "LOCALAPPDATA": str(home / "local"), "TEMP": str(home / "tmp"), "TMP": str(home / "tmp"), "TMPDIR": str(home / "tmp"),
            "PYTHONPATH": str(tools), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "HF_HUB_OFFLINE": "1"}


def get_pytest(tools: Path):
    """The program that runs the tests isn't in an installed copy. It goes into a folder of its own, each file of it checked."""
    if (tools / "pytest").is_dir():
        return
    done = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-input", "--disable-pip-version-check", "--no-deps", "--only-binary", ":all:", "--require-hashes", "--target", str(tools),
                           "-r", str(Path(__file__).with_name("changes_tests.txt"))], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, stdin=subprocess.DEVNULL, **_quiet())
    if done.returncode:
        raise Trouble("untested", done.stderr.strip()[-300:])


def _quiet() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def _kill(p: subprocess.Popen):
    try:
        import psutil

        for child in psutil.Process(p.pid).children(recursive=True):
            child.kill()
    except Exception:  # gone already
        pass
    p.kill()


def run_tests(folder: Path, tests: list[str], tools: Path, *, minutes: float = TEST_MINUTES, on_start=None, guard: tuple = ()) -> tuple[set[str], str]:
    """(the tests that failed, the end of what pytest said). guard: (strict or loose, his own folder), for a fix nobody has seen yet (fix_guard.py)."""
    begin = [str(Path(__file__).with_name("fix_guard.py")), guard[0], str(folder.parent), str(guard[1]), str(Path.home()), "--"] if guard else ["-m", "pytest"]
    calm = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if guard and sys.platform == "win32" else _quiet()
    with open(folder.parent / "tests.log", "w+", encoding="utf-8", errors="replace") as log:
        p = subprocess.Popen([sys.executable, *begin, "-q", "--tb=short", "-rfE", "-p", "no:cacheprovider", *tests], cwd=folder, env=surroundings(folder.parent / "home", tools),
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **calm)
        if on_start:
            on_start(lambda: _kill(p))
        try:
            p.wait(60 * minutes)
        except subprocess.TimeoutExpired:
            _kill(p)
            raise Trouble("timeout", "the tests") from None
        log.seek(0)
        said = log.read()
    failed = set(re.findall(r"^(?:FAILED|ERROR) (tests/.+?)(?: - .*)?$", said, re.M))
    if p.returncode not in (0, 1) and not failed or p.returncode == 1 and not failed:
        raise Trouble("untested", said[-300:])
    return failed, said[-6000:]


# ---------- the job ----------
PROMPT = """You are changing Jarvis, a voice assistant written in Python. The folder you are in is a copy of its whole source, only for this. Someone who uses it asked for this change:

{request}

Read the code it concerns first, then make the smallest change that does it well, in the style the code around it has. Add or adjust a test in tests/ for it. If it adds something the user can ask for, list it in jarvis/guide.py, as tests/test_guide.py checks, and on the page of docs/ it belongs to.

- Work only inside this folder. You can't run anything here; the tests are run after you.
- These are not yours to change: .github, installer, tools, CLAUDE.md, licence and requirements files, start-up scripts, tests/conftest.py, jarvis/welcome, and in jarvis/ the files updates, release, release_updates, supervisor, removal, github, changes, reports, report_writer, suggestions, in_public, plain_words, secrets_out, always_allow, fixes, faults, fix_rules, fix_guard, rehearsal, trials and self_test. If it can't be done without them, or not at all, change nothing and say so.
- Send nothing anywhere that isn't sent already, and add no new packages.
- All of it becomes public. Put nothing in it about the person who asked: no names, places, addresses or folders of theirs. In tests use made-up things.

When you are done, write {told} in the top folder: {{"title": "at most 60 letters, what changes", "summary": "two to four plain sentences for someone who doesn't program: what Jarvis does differently now, and anything he does less well", "cannot": "only if you changed nothing: why, in one sentence"}}"""
PUT_RIGHT = """You are changing Jarvis, a voice assistant written in Python. The folder you are in is a copy of its source in which this was just done, at the request of someone who uses it:

{request}

{trouble}

Put that right with the smallest change, inside this folder only. You can't run anything. Don't weaken or remove a test that was there before. All of it becomes public, so put nothing in it about the person who asked. Then write {told} in the top folder again: {{"title": "...", "summary": "..."}}, as it was unless what it says has changed:

{said}"""


class Changes(Background):
    NAME, NOUN, TO_SAY = "changes", "the change to myself", ("asking", "failed")

    def __init__(self, reports, *, folder: Path, edit, service=lambda: "ChatGPT", version: str = "", fetch=send, download=download, test=run_tests, tools=get_pytest, minutes: float = MINUTES, **kw):
        super().__init__(**kw)
        self.reports, self.folder, self.edit, self.service, self.version = reports, folder, edit, service, version
        self.fetch, self.download, self.test, self.tools, self.minutes = fetch, download, test, tools, minutes
        self._wish: tuple[str, float] | None = None   # what they asked for, waiting for a yes ("" while he asks what)
        self._offer: tuple[dict, float] | None = None  # the change on the display, waiting for a yes

    # ---------- what they say ----------
    def asking(self) -> bool:
        """The next thing they say is what to change."""
        return bool(self._wish and not self._wish[0] and time.time() < self._wish[1])

    def waiting(self) -> bool:
        return any(x and time.time() < x[1] for x in (self._wish, self._offer))

    def handle(self, text: str) -> str | None:
        wish, offer = (x if x and time.time() < x[1] else None for x in (self._wish, self._offer))
        said = _words(text)
        kind = self.reports._yes_or_no(said) if wish or offer else None
        if wish or offer:
            self._wish = self._offer = None  # whatever they say, it is about this or they have moved on
        if wish and not wish[0]:
            if kind == "no":
                return f"Very good, {self.user}."
            if kind is None and len(said.split()) > 2 and not text.rstrip().endswith("?"):
                return self._propose(text.strip())
        elif wish:
            if kind == "yes":
                return self._begin(wish[0])
            if kind == "no":
                return f"Very good, {self.user}. I'll stay as I am."
            if _IDEA.fullmatch(said):
                return self._as_idea(wish[0])
        elif offer:
            job = offer[0]
            if kind == "yes" and job["state"] == "asking":
                return self._agreed(job)
            if _IDEA.fullmatch(said) or kind == "yes":
                return self._as_idea(job["request"], job.get("summary", ""))
            if kind == "no":
                return f"Very good, {self.user}. I'll keep it here. Say offer my change if you think again." if job["state"] == "asking" else f"Very good, {self.user}. I'll leave it."
        return self._asked(text)

    def _asked(self, text: str) -> str | None:
        said = " ".join(text.replace("’", "'").split()).rstrip(".?! ")
        said = re.sub(r"^(?:(?:hey|ok|okay|yes|no|so|and|please|jarvis|can you|could you|would you|will you|i want you to|i'd like you to|go ahead and)\b[ ,]*)+", "", said, flags=re.I)
        if _AGAIN.fullmatch(said):
            job = next((j for j in reversed(self.jobs) if j["state"] == "asking"), None)
            return self._show_offer(job) if job else self._state() if self.jobs else \
                f"I haven't changed anything to offer, {self.user}. Tell me what you'd like different about me." if re.search(r"\bmy\b", said, re.I) else None
        if _HOW.fullmatch(said):
            return self._state() if self.jobs else None
        if _STOP.fullmatch(said):
            return self._drop()
        if _THAT.fullmatch(said):
            wish = self._last_trouble()
        else:
            m, whole = next(((m, 0 < i < 3) for i, p in enumerate(_ASKS) if (m := p.fullmatch(said))), (None, False))
            if not m:
                return None
            wish = (m["what"] or "").strip()
            if whole and wish.lower() not in ("that", "this", "it"):
                wish = said  # "add ..." or "fix ..." is part of it
            elif wish.lower() in ("that", "this", "it"):
                wish = self._last_trouble()
        if self.busy():
            return f"I'm still on the last change, {self.user}. One at a time. Say stop the change to drop it."
        if self.reports._full():
            return f"That's three for my GitHub page today, {self.user}, which is as many as I do in a day. Ask me again tomorrow."
        if not wish:
            self._wish = ("", time.time() + 5 * OFFER_SECONDS)  # they may have to think what it was
            return f"What should I change, {self.user}?"
        return self._propose(wish)

    def _last_trouble(self) -> str:
        """What went wrong last, as a report would put it, so with nothing private in it."""
        r = self.reports
        if not r._recent:
            return ""
        r._make(r._troubles[0].n if r._troubles else r._recent[-1].n, [t.what for t in r._troubles])
        d, r.offer = r.offer, None
        f = d.fields()
        return "" if d.empty else f"{f['title']}\n{f['what']}\n{f['details']}"

    def _propose(self, wish: str) -> str:
        self._wish = (wish, time.time() + OFFER_SECONDS)
        account = "" if self.reports.github and self.reports.github.login else \
            " You'd have to sign in to GitHub before it goes." if self.reports.github and self.reports.github.available else ""
        if not account and not self._can_offer():
            self._wish = None
            self.reports._finish(Draft("suggestion", sure=True))
            return "I can't offer changes from this version of me, but I can pass it on as an idea. " + self.reports._told(wish.splitlines()[0])
        return (f"I can try that in a copy of myself, {self.user}, and test it. The one you're using stays as it is. It may take half an hour, and uses your {self.service()} plan. "
                f"Then I show you what I'd offer to the people who make me, on GitHub, and nothing goes without another yes.{account} Shall I start?")

    def _can_offer(self) -> bool:
        g = self.reports.github
        return bool(g and (g.login or g.available) and self.reports.stage)

    def _begin(self, wish: str) -> str:
        now = self.now().isoformat(timespec="seconds")
        with self._lock:
            self.jobs.append({"state": "waiting", "asked": now, "told": False, "tries": 0, "step": "make", "request": wish[:2000], "ref": uuid.uuid4().hex[:8]})
            self._save()
            self._go()
        return f"I'm on it, {self.user}. Carry on as usual. I'll tell you when there's something to see."

    def _as_idea(self, wish: str, summary: str = "") -> str:
        self.reports._finish(Draft("suggestion", sure=True))
        return self.reports._told(summary or wish.splitlines()[0])

    def _state(self) -> str:
        job = self.jobs[-1]
        if job["state"] == "asking":
            return self._show_offer(job)
        if job["state"] == "failed":
            return self._why(job)
        if job["state"] == "done":
            return f"It's on GitHub as number {job['number']}, {self.user}. I'll tell you when there's an answer." if job.get("number") else f"There's no change under way, {self.user}."
        return f"I'm {job.get('at') or 'about to start'}, {self.user}."

    def _drop(self) -> str | None:
        with self._lock:
            job = next((j for j in reversed(self.jobs) if j["state"] in ("waiting", "running", "asking")), None)
            if not job:
                return None
            if job.get("step") == "offer" and job["state"] == "running":
                return f"It's on its way to GitHub already, {self.user}. You can close it there."
            self.jobs.remove(job)
            stop = self._stops.get(id(job)) if job["state"] == "running" else None
            self._save()
        if stop:
            stop()
        else:
            self._clear(job)
        return f"Dropped, {self.user}."

    def moved_on(self):
        """Something else is being asked now: a yes isn't about the change any more."""
        self._wish = self._offer = None

    def tell(self):
        if not self.reports.waiting():  # one question at a time
            super().tell()

    # ---------- one he made for himself ----------
    def pass_on(self, title: str, summary: str, checked: str, by: str, files: dict[str, bytes], diff: str, version: str) -> str:
        """Offer a fix he put in himself (fixes.py) to the page as well. version: a release's tag or a commit there, which it was made for."""
        if self.busy():
            return f"I'm still on the last change, {self.user}. Ask me again when that's done."
        if self.reports._full():
            return f"That's three for my GitHub page today, {self.user}, which is as many as I do in a day. Ask me again tomorrow."
        if not self._can_offer():
            return f"I can't offer changes from this version of me, {self.user}."
        ref = uuid.uuid4().hex[:8]
        for name, data in files.items():
            at = self.folder / ref / "offer" / name
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_bytes(data)
        (self.folder / ref / "change.diff").write_text(diff, encoding="utf-8")
        with self._lock:
            self.jobs.append({"state": "waiting", "asked": self.now().isoformat(timespec="seconds"), "told": False, "tries": 0, "step": "own fix", "request": title, "ref": ref, "version": version, "by": by, "title": title,
                              "summary": summary, "checked": checked, "files": {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}})
            self._save()
            self._go()
        return f"I'll get it ready for the people who make me, {self.user}, and show you first."

    def _take_in(self, job: dict):
        self._at(job, "getting my fix ready to offer")
        page = self.reports.page.repository
        branch = str(self._get(f"/repos/{page}")["default_branch"])
        base = str(self._get(f"/repos/{page}/commits/{job['version']}")["sha"])
        if not re.fullmatch(r"[0-9a-f]{40}", base):
            raise GitHubError("other", "no version")
        private = private_in(added((self.folder / job["ref"] / "change.diff").read_text(encoding="utf-8")), self.reports._names())
        with self._lock:
            if job not in self.jobs or self._closing:
                raise Trouble("closed")
            job.update(state="asking", told=False, ended=self.now().isoformat(timespec="seconds"), base=base, branch=branch, private=private)
            self._save()

    # ---------- making it ----------
    def _do(self, job: dict):
        {"offer": self._send_it, "own fix": self._take_in}.get(job.get("step"), self._make)(job)

    def _at(self, job: dict, doing: str):
        with self._lock:
            job["at"] = doing
            if job not in self.jobs or self._closing:
                raise Trouble("closed")
            self._save()

    def _get(self, path: str):
        """What the page has, read as anyone can."""
        return self.fetch(f"{API}{path}")

    def _make(self, job: dict):
        page, work = self.reports.page.repository, self.folder / job["ref"]
        self._clear(job)
        work.mkdir(parents=True)
        self._at(job, "fetching the newest version of myself")
        branch = str(self._get(f"/repos/{page}")["default_branch"])
        base = str(self._get(f"/repos/{page}/commits/{branch}")["sha"])
        if not re.fullmatch(r"[0-9a-f]{40}", base):
            raise GitHubError("other", "no version")
        zipped, copy = work / "before.zip", work / "jarvis"
        self.download(page, base, zipped)
        before = unpack(zipped, copy)
        with zipfile.ZipFile(zipped) as z:
            top = z.namelist()[0].partition("/")[0]

            def old(name: str) -> bytes:
                return z.read(f"{top}/{name}") if name in before else b""
            told, files, diff, checked, private = self._write(job, work, copy, before, old)
        offer = work / "offer"
        for name, data in files.items():
            if data is not None:
                (offer / name).parent.mkdir(parents=True, exist_ok=True)
                (offer / name).write_bytes(data)
        (work / "change.diff").write_text(diff, encoding="utf-8")
        for n in ("jarvis", "before", "home"):
            shutil.rmtree(work / n, ignore_errors=True)
        zipped.unlink(missing_ok=True)
        clean = lambda key, most: in_public.told(str(told.get(key) or ""), self.reports._names())[:most]
        with self._lock:
            if job not in self.jobs or self._closing:
                raise Trouble("closed")
            job.update(state="asking", told=False, ended=self.now().isoformat(timespec="seconds"), base=base, branch=branch, title=clean("title", 70) or "A change to Jarvis", summary=clean("summary", 900),
                       files={n: hashlib.sha256(d).hexdigest() if d is not None else "" for n, d in files.items()}, checked=checked, private=private, by=job["by"])
            self._save()

    def _write(self, job, work: Path, copy: Path, before: dict, old):
        """Have it made, tested and put right. (what the model says of it, the files, the difference, how it was tested, what may be private)."""
        prompt, private = PROMPT.format(request=job["request"], told=TOLD), []
        for go in range(ROUNDS):
            self._at(job, "writing the change" if not go else "putting right what the tests found")
            job["by"] = self.service()
            self.edit(prompt, copy, 60 * self.minutes, self._stopper(job))
            told = _told_by(copy)
            files = changed(copy, before, old)
            if not files:
                raise Trouble("nothing", str(told.get("cannot") or ""))
            if any(kept_from_him(n) for n in files):
                raise Trouble("his", next(n for n in files if kept_from_him(n)))
            diff = as_diff(files, old)
            if len(files) > MOST_FILES or sum(line.startswith(("+", "-")) for line in diff.splitlines()) > MOST_LINES:
                raise Trouble("big")
            private = private_in("\n".join([added(diff), *files, str(told.get("title")), str(told.get("summary"))]), self.reports._names())
            self._at(job, "testing it")
            tests = tests_for(copy, files)
            if not tests:
                raise Trouble("untested")
            tools = self.folder / "pytest"
            self.tools(tools)
            failed, said = self.test(copy, tests, tools, on_start=self._stopper(job))
            already: set[str] = set()
            if failed:  # some may fail on this computer whatever is changed
                unpack(work / "before.zip", work / "before")
                old_tests = sorted({t.split("::")[0] for t in failed if (work / "before" / t.split("::")[0]).is_file()})
                already = self.test(work / "before", old_tests, tools, on_start=self._stopper(job))[0] if old_tests else set()
            new = sorted(failed - already)
            if not new and not (private and go + 1 < ROUNDS):
                checked = f"{len(tests)} test files run, none of which found anything new." if not already & failed else f"{len(tests)} test files run. {len(already & failed)} of the tests fail on this computer without the change too; no others do."
                return told, files, diff, checked, private
            trouble = "These tests passed before and fail now:\n" + "\n".join(new[:20]) + f"\n\nThe end of what they said:\n{said}" if new else ""
            if private:
                trouble += "\n\nThis would be public, and has what looks private in it. Replace it with something made up: " + "; ".join(private)
            prompt = PUT_RIGHT.format(request=job["request"], trouble=trouble.strip(), told=TOLD, said=json.dumps({k: told.get(k) for k in ("title", "summary")}, ensure_ascii=False))
        raise Trouble("tests", ", ".join(new[:3]))

    def _failed(self, job: dict, e: Exception):
        kind = getattr(e, "kind", "")
        print(f"[changes] {e.__class__.__name__} {kind}: {str(e)[:300]}")
        with self._lock:
            if job not in self.jobs or self._closing:
                gone = job not in self.jobs
            else:
                gone = False
                if job.get("step") == "offer":  # what was made is still good
                    job.update(state="asking", told=False, trouble=kind or "other")
                else:
                    job.update(state="failed", told=False, ended=self.now().isoformat(timespec="seconds"), why=kind or failures.kind(e), said=in_public.told(str(e), self.reports._names())[:200] if kind == "nothing" and str(e) != kind else "")
                self._save()
        if gone or job["state"] == "failed":
            self._clear(job)

    def _clear(self, job: dict):
        shutil.rmtree(self.folder / job["ref"], ignore_errors=True)

    def resume(self):
        """After a restart: what was being made is lost, and what was on its way is asked about again."""
        with self._lock:
            for j in self.jobs:
                if j["state"] in ("waiting", "running"):
                    if j.get("step") == "offer":
                        j.update(state="asking", told=False, trouble="closed")
                    else:
                        j.update(state="failed", why="closed", told=False, ended=self.now().isoformat(timespec="seconds"))
            self._save()

    # ---------- showing it ----------
    def _why(self, job: dict) -> str:
        why = WHY.get(job.get("why"), failures.reason(job.get("why"))).format(service=job.get("by") or self.service())
        return f"I couldn't make that change, {self.user}: {why}.{' ' + job['said'] if job.get('said') else ''}"

    def _tell(self, job: dict) -> str:
        job["told"] = True
        self._save()
        if job["state"] == "failed":
            self._offer = (job, time.time() + OFFER_SECONDS)
            return f"{self._why(job)} Nothing has been sent. Shall I pass it on as an idea instead?"
        trouble, first = job.pop("trouble", ""), "My fix is ready to offer" if job.get("version") else "The change you asked for is ready"
        if trouble:
            first = {"out": "Your GitHub sign-in has ended, so the change hasn't gone", "offline": "I couldn't reach GitHub, so the change may not have gone", "closed": "I was closed while I was sending your change",
                     "behind": "Your own copy of my page on GitHub is out of date. Press Sync fork on it, then I can offer the change"}.get(trouble, "GitHub didn't take the change")
        return self._show_offer(job, first)

    def _show_offer(self, job: dict, first: str = "Here is the change") -> str:
        self.card = self._card(job)
        if self.reports.stage:
            self.reports.stage.put_up(**self.card)
        self._offer = (job, time.time() + OFFER_SECONDS)
        care = f" Do look at it first: it has {job['private'][0]} in it, which may be private." if job.get("private") else ""
        return f"{first}, {self.user}. {job['summary'].split('. ')[0].rstrip('.')}. It's all on your display.{care} My GitHub page is public. Shall I offer it there?"

    def _pr(self, job: dict) -> dict[str, str]:
        """The pull request, word for word."""
        why = "to put right an error of his own, and it runs in his copy now" if job.get("version") else "because someone who uses him asked for it"
        return {"title": job["title"], "body": f"### What changes\n\n{job['summary']}\n\n### How it was tested\n\n{job['checked']}\n\n### Where it comes from\n\n"
                f"Written by Jarvis {self.version or '(version unknown)'} with {job['by']}, {why}. They were shown it before it was sent. No programmer has looked at it yet.\n\nReference: {job['ref']}"}

    def _card(self, job: dict) -> dict:
        pr, work = self._pr(job), self.folder / job["ref"]
        try:
            diff = (work / "change.diff").read_text(encoding="utf-8")
        except OSError:
            diff = "(the change can't be read any more)"
        look = "**Look at this first.** It may be private: " + ", ".join(job["private"]) + "\n\n" if job.get("private") else ""
        who = self.reports.github.login if self.reports.github else ""
        copy = f" Your copy: {SITE}/{job['fork']}" if job.get("fork") else ""
        text = (f"{look}**{pr['title']}**\n\n{pr['body']}\n\n---\n\nThis would go to github.com/{self.reports.page.repository} as a pull request{' from ' + who if who else ', from your own GitHub account'}, "
                f"with a copy of the page in that account.{copy} Anyone can read it. Those who make me decide whether it goes in.\n\n**Every line that changes, in {len(job['files'])} file{'s' if len(job['files']) > 1 else ''}:**\n\n")
        diff, room = diff.replace("```", "'''"), MAX_CARD - len(text) - 400
        return {"title": "A change to offer", "key": "change", "text": text + (f"```\n{diff}\n```" if len(diff) <= room else f"This is the first part. All of it is in {work / 'change.diff'}\n\n```\n{diff[:room]}\n```")}

    # ---------- sending it ----------
    def _agreed(self, job: dict) -> str:
        r = self.reports
        if r.far():
            return f"I'll need you at your computer for that, {self.user}, where you can see it. Say offer my change when you're back."
        if r._full():
            return f"That's three for my GitHub page today, {self.user}, which is as many as I do in a day. Say offer my change tomorrow."
        if not r.github or not r.github.login:
            if not r.github or not r.github.available:
                return self._as_idea(job["request"], job["summary"])
            return r.sign_in(then=lambda: self._go_ahead(job))
        return self._go_ahead(job)

    def _go_ahead(self, job: dict) -> str:
        with self._lock:
            if job not in self.jobs or job["state"] != "asking":
                return ""
            self._offer = None
            job.update(state="waiting", step="offer", told=True)
            self._save()
            self._go()
        return f"I'm sending the change to GitHub now, {self.user}."

    def _send_it(self, job: dict):
        call, page, ref = self.reports.github.call, self.reports.page.repository, job["ref"]
        self._at(job, "sending the change to GitHub")
        files = {}
        for name, sha in job["files"].items():
            at = self.folder / ref / "offer" / name
            files[name] = at.read_bytes() if sha else None
            if sha and hashlib.sha256(files[name]).hexdigest() != sha:
                raise GitHubError("other", "the files aren't those that were shown")
        me = call("GET", "/user")
        login, branch = str(me["login"]), f"jarvis-{ref}"
        there = call("GET", f"/repos/{page}/pulls?state=all&head={login}:{branch}")  # it arrived the last time after all
        if there:
            self._sent(job, int(there[0]["number"]))
            return
        fork = str(call("POST", f"/repos/{page}/forks", {"default_branch_only": True})["full_name"])
        if fork.lower() == page.lower() or not fork.lower().startswith(f"{login.lower()}/"):
            raise GitHubError("other", "no copy in their own account")
        job["fork"] = fork
        self._until_there(call, fork, job["branch"])
        try:
            tree = str(call("GET", f"/repos/{page}/git/commits/{job['base']}")["tree"]["sha"])
            rows = []
            for name, data in files.items():
                sha = call("POST", f"/repos/{fork}/git/blobs", {"content": base64.b64encode(data).decode(), "encoding": "base64"})["sha"] if data is not None else None
                rows.append({"path": name, "mode": "100644", "type": "blob", "sha": sha})
            new = call("POST", f"/repos/{fork}/git/trees", {"base_tree": tree, "tree": rows})["sha"]
            # Their address as GitHub hides it, or it would use the real one.
            who = {"name": login, "email": f"{int(me['id'])}+{login}@users.noreply.github.com"}
            commit = call("POST", f"/repos/{fork}/git/commits", {"message": f"{job['title']}\n\nReference: {ref}", "tree": new, "parents": [job["base"]], "author": who, "committer": who})["sha"]
            try:
                call("POST", f"/repos/{fork}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
            except GitHubError as e:
                if e.status != 422:
                    raise
                call("PATCH", f"/repos/{fork}/git/refs/heads/{branch}", {"sha": commit, "force": True})  # left from a try that was cut off
        except GitHubError as e:
            if e.status in (403, 404, 409, 422):  # a copy from long ago doesn't have the newest version in it
                raise GitHubError("behind", str(e), e.status) from None
            raise
        got = call("POST", f"/repos/{page}/pulls", {**self._pr(job), "head": f"{login}:{branch}", "base": job["branch"], "maintainer_can_modify": True})
        self._sent(job, int(got["number"]))

    def _until_there(self, call, fork: str, branch: str):
        """GitHub makes the copy in its own time. One that was there already is brought up to date."""
        until = time.monotonic() + FORK_SECONDS
        while True:
            try:
                call("GET", f"/repos/{fork}/git/ref/heads/{branch}")
                break
            except GitHubError as e:
                if e.status not in (404, 409) or time.monotonic() > until:
                    raise
                time.sleep(3)
        try:
            call("POST", f"/repos/{fork}/merge-upstream", {"branch": branch})
        except GitHubError as e:
            if e.kind in ("offline", "out"):
                raise
            print(f"[changes] their copy couldn't be brought up to date: {e.status}")  # it may have all that's needed all the same

    def _sent(self, job: dict, n: int):
        d = Draft("change", what=job["title"], own=True, ref=job["ref"])
        self.reports._keep(d, mine=True, n=n)
        with self._lock:
            job.update(state="done", number=n, told=True, ended=self.now().isoformat(timespec="seconds"))
            self._save()
        self._clear(job)
        if self.reports.stage:
            self.reports.stage.put_up("Offered", f"**Number {n}:** {job['title']}\n\n{self.reports.page.link(n)}", key="change")
        if self.announce:
            self.announce(f"Your change is on GitHub, {self.user}, as number {n}. I'll tell you when it's answered.")


def _told_by(copy: Path) -> dict:
    """What the model wrote down about it."""
    from . import model_answers

    at = copy / TOLD
    try:
        if at.is_symlink() or at.stat().st_size > model_answers.MAX_JSON:
            raise model_answers.OddAnswer()
        got = model_answers.read(at.read_text(encoding="utf-8"), {
            "properties": {key: {"type": "string"} for key in ("title", "wrong", "summary", "cannot")},
            "additionalProperties": False})
        if not (got.get("cannot") or got.get("title") and got.get("summary")):
            raise model_answers.OddAnswer()
        for value in got.values():
            if value:
                model_answers.words(value)
        return got
    except (OSError, UnicodeError, model_answers.OddAnswer):
        raise Trouble("nothing", model_answers.SORRY) from None
    finally:
        at.unlink(missing_ok=True)


def make_changes(cfg, services, reports) -> Changes | None:
    """For a copy that reports to the public page. From `changes:` in config.yaml, which is about how, as it only ever starts when asked."""
    c = cfg.raw.get("changes") or {}
    route = cfg.routes.get(str(c.get("route") or "coding"))
    if not reports or not c.get("enabled", True) or route is None:
        return None
    from .codex_backend import run_codex
    from .services import CLAUDE

    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    pick = lambda: services.choose(route)[0]

    def edit(prompt: str, folder: Path, timeout: float, on_start):
        r = pick()
        if r.service == CLAUDE:
            services.claude.edit(prompt, folder=folder, model=r.model, effort=r.effort, timeout=timeout, on_start=on_start)
        else:
            on_start(lambda: None)
            try:
                run_codex(prompt, model=r.model, effort=r.effort, sandbox="workspace-write", workdir=folder, command=cfg.codex.get("command", "codex"), timeout=int(timeout))
            except CodexError:
                if not (folder / TOLD).is_file():  # it may do the work and then say nothing
                    raise
    quiet = cfg.raw.get("headsup") or {}
    return Changes(reports, folder=workspace / "changes", edit=edit, service=lambda: pick().service, version=reports.version, minutes=float(c.get("minutes", MINUTES)), path=workspace / ".jarvis_changes.json",
                   user=str(cfg.raw.get("user_name", "sir")), quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"))
