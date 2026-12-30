"""The user's own Claude skills done by ChatGPT, while Claude can't (skills.py).

A skill is a text that says how something is to be done, and often that is all there is to it. Such a one ChatGPT can follow as well, with the tools
it has on a longer job: the user's files to read, the web, sums, and documents, slides and sheets that Jarvis makes (errand_hands.py). One that brings
scripts, or turns out to need the user's Chrome or their connected apps, waits for Claude, and he says that this is why.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from . import file_io, model_answers
from .claude_backend import ClaudeError
from .codex_backend import CodexError
from .errand_hands import Hands
from .services import CHATGPT
from .services import LUNA as LIGHT  # the free plan has the lighter one only

SCRIPTS = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".ps1", ".bat", ".rb"}
MOST_FILES = 3000


def folders(home: Path) -> dict[str, Path]:
    """Every skill on this computer by the names it goes by, "humanizer" and "plugin:humanizer", with the folder it is in. The user's own first, then what comes from their Claude
    account. A folder that is only being fetched, or was thrown away, starts with a dot."""
    base, out = Path(home) / ".claude", {}

    def add(pattern: str, plugin: bool = False):
        found = []
        for f in base.glob(pattern):
            try:
                if not any(p.startswith(".") for p in f.relative_to(base).parts):
                    found.append((f.stat().st_mtime, f.parent))
            except OSError:
                pass
        for _, at in sorted(found, key=lambda x: -x[0]):  # the same one can be there twice, as `name` and `name~g2`: the newest
            if plugin:
                out.setdefault(f"{_plugin(at.parent.parent)}:{at.name}".lower(), at)
            out.setdefault(at.name.lower(), at)
    add("skills/*/SKILL.md")
    add("skills/synced/*/*/SKILL.md")
    add("plugins/synced/*/*/skills/*/SKILL.md", plugin=True)
    return out


def _plugin(at: Path) -> str:
    """What a plugin calls itself. Some are in a folder that has only a number for a name."""
    try:
        return str(json.loads((at / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["name"])
    except (OSError, ValueError, KeyError, TypeError):
        return at.name.split("~")[0]


def has_scripts(at: Path) -> bool:
    for n, f in enumerate(at.rglob("*")):
        if f.suffix.lower() in SCRIPTS and "node_modules" not in f.parts or n > MOST_FILES:
            return True
    return False


def with_leftover(schema: dict) -> dict:
    """SCHEMA, with a word for when it can't be done without Claude."""
    return {**schema, "properties": {**schema["properties"], "needs_claude": {"type": "string", "description": "Only when the skill can't be followed properly without running a program, the user's browser or their "
            "connected apps: which of these, in a few words such as \"it has to run a script\". Then nothing else counts. Otherwise empty"}}, "required": [*schema["required"], "needs_claude"]}


class OnChatGPT:
    def __init__(self, errands, home: Path | None = None):
        """errands: an Errands, whose ChatGPT, web look-ups and file maker these are."""
        self.errands, self.home = errands, home or Path.home()

    def cant(self, names: list[str]) -> str:
        """Why ChatGPT can't do these skills now, to say after "it" for the skill, or "" if it can."""
        e = self.errands
        if not e.chatgpt or not names:
            return "ChatGPT isn't set up for it" if names else "ChatGPT can't tell which skill it is"
        if why := e._cant(CHATGPT):
            return f"ChatGPT {why}"
        there = folders(self.home)
        for n in names:
            at = self._at(there, n)
            if at is None:
                return "ChatGPT can't read that skill here"
            if has_scripts(at):
                return "that skill runs programs, which only Claude can"
        return ""

    @staticmethod
    def _at(there: dict[str, Path], name: str) -> Path | None:
        """"anthropic-skills:x" is how Claude Code names one from the account, which is in a folder of its own name."""
        plugin, _, bare = name.lower().rpartition(":")
        return there.get(name.lower()) or (there.get(bare) if plugin in ("", "anthropic-skills", bare) else None)  # another plugin's by the same name is another skill

    def failed(self, e: Exception):
        if self.errands.services and isinstance(e, CodexError):
            self.errands.services._failed(_route(self.errands), e)

    def work(self, job: dict, prompt: str, names: list[str], schema: dict, *, minutes: float, door, stopper, mine) -> dict:
        """One go. door: what the skill has of Jarvis's own besides (skill_post.py), or None. stopper: hands over what stops it. mine(): whether it is still wanted."""
        e, stops, over = self.errands, [], threading.Event()

        def stop():
            over.set()
            for each in list(stops):
                each()

        def on_start(each):
            stops.append(each)
            if over.is_set():
                each()
        stopper(stop)
        there, web = folders(self.home), e.services.web if e.services else None

        def look_up(question: str) -> dict:
            had = []
            try:
                return e._found(web, question, lambda each: (had.append(each), on_start(each)))
            finally:
                for each in had:
                    stops.remove(each)

        def do(name: str, given: dict) -> str:
            return self._make(job, given, on_start) if name == "make_file" else door.use(name, given)
        tools = {**(door.tools if door else {}), **self._maker()}
        hands = Hands(folder=Path(job["folder"]), home=self.home, tools=tools, do=do, look_up=look_up if web else None, find=e.files_named, given="\n".join([*(job.get("said") or [job["request"]]), *job.get("agreed", ())]),
                      places=e.places(), skills={n.split(":")[-1]: self._at(there, n) for n in names})

        def use(name: str, given: dict):
            if not mine() or over.is_set():
                raise CodexError("The user has stopped this. Finish now.")
            return hands.use(name, given)
        model = e._model(CHATGPT)
        try:
            got = e.chatgpt.work(prompt, folder=Path(job["folder"]), model=model, effort=e.gpt_effort, timeout=60 * minutes, schema=with_leftover(schema), tools=hands.tools, use=use, on_start=on_start)
        except CodexError as err:
            if err.kind != "model" or model == LIGHT:
                raise
            got = e.chatgpt.work(prompt, folder=Path(job["folder"]), model=LIGHT, effort=e.gpt_effort, timeout=60 * minutes, schema=with_leftover(schema), tools=hands.tools, use=use, on_start=on_start)
        model_answers.checked(got, with_leftover(schema))
        if why := str(got.pop("needs_claude", "") or "").strip():
            raise NeedsClaude(re.sub(r"\s+", " ", why)[:200])
        return got

    def _maker(self) -> dict:
        maker = getattr(self.errands.brain, "maker", None)
        if not maker:
            return {}
        about, takes = self.errands._tools({"uses": [], "grants": [], "parts": [], "by": ""})["make_file"]
        return {"make_file": (about, {**takes, "properties": {k: v for k, v in takes["properties"].items() if k != "instead_of"}})}

    def _make(self, job: dict, a: dict, on_start) -> str:
        """A document, slides or sheet, which ends up beside whatever else the skill makes."""
        from .actions.pc import ActionError
        from .closed_box import _free
        try:
            got = self.errands.brain.maker.make(str(a.get("request") or ""), kind=a.get("kind"), files=[str(Path(job["folder"]) / f) for f in a.get("files") or []], web=False, on_start=on_start)
        except CodexError as e:
            raise ActionError(f"It couldn't be made: {e}. Make it as plain text yourself.") from e
        folder, files = Path(job["folder"]), []
        for source in map(Path, got.get("files") or []):
            dest = source
            if source.parent != folder:
                dest = _free(folder / source.name)
                try:
                    file_io.copy(source, dest)
                except OSError as e:
                    raise ActionError(file_io.message(e)) from e
            files.append(str(dest))
        return f"{got.get('say') or 'Made.'}\nFiles: {', '.join(files) or 'none'}" + (f"\nWhat the user still has to check, so tell them: {'; '.join(map(str, got['missing']))}" if got.get("missing") else "")


class NeedsClaude(ClaudeError):
    """What the skill needs that ChatGPT hasn't."""

    def __init__(self, why: str):
        super().__init__(why, "needs_claude")


def _route(errands):
    from .config import Route

    return Route("skills", "", errands._model(CHATGPT), errands.gpt_effort, service=CHATGPT)
