"""Run one request through the Codex CLI, signed in with a ChatGPT plan.

Each call is `codex exec` with a chosen model and reasoning effort. The prompt goes
in on stdin (this avoids Windows quoting problems) and the final answer is read from
the file passed to `--output-last-message`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import online, slow_internet, working_on


class CodexError(RuntimeError):
    """kind says what went wrong, so Jarvis can say it plainly: "timeout", "login" (signed out),
    "limit" (ChatGPT usage limit), "model" (not on this plan), "missing" (no Codex CLI), "offline" (no internet),
    "portal" (the network requires sign-in), "down" (the service doesn't answer), "left" (the user wants no answer any more) or "other"."""

    service = "ChatGPT"
    begun = True      # False when the model never got as far as starting, so nothing can be half done
    before = None     # the CodexError of the other service, if that was asked first and failed too
    resets_at = None  # for a limit: when it is over (unix time), if that is known

    def __init__(self, message: str, kind: str = "other"):
        super().__init__(slow_internet.SIGN_IN if kind == "portal" else message)
        self.kind = kind


NO_USE = ("odd", "portal", "left", "timeout", "login", "limit", "missing", "offline", "down")  # asking the same service once more wouldn't help
# How Codex words a connection that failed. Looked for before "auth", as the address it couldn't reach may have that in it.
_NO_CONNECTION = re.compile(r"error sending request|waiting for network|connection (?:failed|refused|reset|closed|timed out)|dns error|failed to lookup|network (?:error|is unreachable)|"
                            r"stream disconnected|os error 1(?:00\d\d|1\d)|timed out", re.I)


NOT_WANTED = "The answer isn't wanted any more."


def couldnt_connect(why: str) -> str:
    """The kind of a failure to get through, or "" if it was something else."""
    if slow_internet.login_page(why.encode("utf-8", "replace"), html=True):
        return "portal"
    if not _NO_CONNECTION.search(why) or re.search(r"\blimit|\b4(?:01|29)\b", why, re.I):
        return ""
    return "down" if online.reachable() else "offline"


class Patience:
    """How long a model that says nothing is waited for. Its own program doesn't say that there is no internet: it tries again
    and again, for minutes or for ever, and he would be saying "still on it" all that while."""

    LOOK = 3.0          # seconds between looks
    QUIET = 6.0         # this long without a word from it, and he looks whether there is internet
    RETRYING = 8.0      # this long after its first failed try, it is given up on
    BEGIN = {"low": 25.0, "medium": 45.0}  # to begin at all, by effort. Usually it takes a few
    BEGIN_HARD = 90.0

    def __init__(self, error, service: str, effort: str = "low", job: bool = False):
        """error: the exception to raise, CodexError or one like it. job: one that may be quiet for long, as it waits for the
        user's yes or works with an app, so it is only given up on when its program says for a minute that it can't get through."""
        self.error, self.service, self.first = error, service, self.BEGIN.get(effort, self.BEGIN_HARD)
        self.job = job
        if job:
            self.first, self.QUIET, self.RETRYING = float("inf"), float("inf"), 60.0
        self.begun, self._gone = False, 0
        self._started = self._heard = time.monotonic()
        self._trouble_since: float | None = None

    def heard(self):
        """Something came from the model itself."""
        self.begun, self._gone, self._heard, self._trouble_since = True, 0, time.monotonic(), None

    def trouble(self, why: str = "", kind: str = "down"):
        """Its program says that it couldn't get through and is trying again."""
        if slow_internet.login_page(why.encode("utf-8", "replace"), html=True):
            self._give_up("portal")
        now = time.monotonic()
        first, self._trouble_since = self._trouble_since is None, self._trouble_since or now
        given_long_enough = not first and now - self._trouble_since >= self.RETRYING
        if (given_long_enough or not self.job) and not online.reachable():
            self._give_up("offline", why)
        if given_long_enough:
            self._give_up(kind, why)
        working_on.trouble(self.service)

    def look(self):
        """Call it whenever nothing came for LOOK seconds. Raises once there is no use in waiting."""
        now = time.monotonic()
        if now - self._heard >= self.QUIET:
            self._gone = 0 if online.reachable() else self._gone + 1
            if self._gone >= 2:  # twice, as a connection can blink
                self._give_up("offline")
        # A broken stream after the first words isn't a fresh start. Allow for a long think,
        # and leave interactive jobs (which can be waiting for a yes) to their own deadlines.
        if self.begun and not self.job and now - self._heard >= max(30, self.first):
            self._give_up("down")
        if not self.begun and now - self._started >= self.first or self._trouble_since and now - self._trouble_since >= 2 * self.RETRYING:
            self._give_up("down")

    def _give_up(self, kind: str, why: str = ""):
        said = "There is no internet connection." if kind == "offline" else f"{self.service} isn't answering."
        e = self.error(f"{said} {why}".strip(), kind)
        e.begun = self.begun
        raise e


def _installed_at() -> Path:
    """Where OpenAI's own installer puts it. A program started before that doesn't have it on its PATH yet."""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe"
    return Path.home() / ".local" / "bin" / "codex"


def find_codex(command: str = "codex") -> str:
    native = _installed_at()
    path = shutil.which(command) or (str(native) if command == "codex" and native.is_file() else None)
    if not path:
        raise CodexError(
            f"Could not find '{command}'. Install it with `npm install -g @openai/codex`, "
            "then run `codex login` and choose 'Sign in with ChatGPT'.", "missing"
        )
    return path


def no_chatgpt(prompt: str, **kw) -> str:
    """What asks ChatGPT for someone who doesn't use it (`codex: {enabled: false}`)."""
    raise CodexError("ChatGPT isn't set up.", "missing")


def run_codex(
    prompt: str,
    *,
    model: str,
    effort: str = "low",
    sandbox: str = "read-only",
    workdir: Path,
    command: str = "codex",
    timeout: int = 300,
    output_schema: dict | None = None,
    service_tier: str | None = None,
    images: list[Path] | None = None,
) -> str:
    """Send `prompt` to `model` and return the model's final message as text.

    service_tier="fast" asks for Codex Fast mode. If the model or plan refuses it,
    the request is sent again at standard speed. images are picture files for the model to see.
    """
    try:
        return _run_codex(prompt, model=model, effort=effort, sandbox=sandbox, workdir=workdir,
                          command=command, timeout=timeout, output_schema=output_schema,
                          service_tier=service_tier, images=images)
    except CodexError as e:
        if not service_tier or e.kind in NO_USE:
            raise  # standard speed wouldn't help, and would only double the wait
        return _run_codex(prompt, model=model, effort=effort, sandbox=sandbox, workdir=workdir,
                          command=command, timeout=timeout, output_schema=output_schema, images=images)


def kill_tree(p: subprocess.Popen):
    """End a program and all it started. What npm installs is a script around the real one, which would work on without it."""
    try:
        import psutil

        for child in psutil.Process(p.pid).children(recursive=True):
            child.kill()
    except Exception:  # gone already
        pass
    p.kill()


def _run(args: list[str], prompt: str, *, timeout: float, env: dict) -> subprocess.CompletedProcess:
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env)
    try:
        with working_on.until_left(lambda: p.poll() is None and kill_tree(p)):
            out, err = p.communicate(prompt, timeout=timeout)
    except BaseException:
        kill_tree(p)
        p.wait(5)
        raise
    return subprocess.CompletedProcess(args, p.returncode, out, err)


def _run_codex(prompt, *, model, effort, sandbox, workdir, command, timeout, output_schema,
               service_tier=None, images=None) -> str:
    exe = find_codex(command)
    workdir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="jarvis-") as tmp:
        out_file = Path(tmp) / "answer.txt"
        args = [
            exe, "exec",
            *(f"--image={p}" for p in images or []),
            "--model", model,
            # Codex marks -c as deprecated but it is still the documented way to set
            # reasoning effort per run. A bare value is read as a plain string.
            "-c", f"model_reasoning_effort={effort}",
            *(["-c", f"service_tier={service_tier}"] if service_tier else []),
            "-c", "features.image_generation=false",
            "-c", "apps._default.default_tools_approval_mode=prompt",  # as in codex_server.NO_APPS
            *(x for f in ("shell_tool", "unified_exec") if sandbox == "read-only" for x in ("-c", f"features.{f}=false")),  # and NO_COMMANDS
            "--sandbox", sandbox,
            "--skip-git-repo-check",
            "--ephemeral",
            "--color", "never",
            "--cd", str(workdir),
            "--output-last-message", str(out_file),
        ]
        if output_schema is not None:
            schema_file = Path(tmp) / "schema.json"
            schema_file.write_text(json.dumps(output_schema), encoding="utf-8")
            args += ["--output-schema", str(schema_file)]
        args.append("-")  # read the prompt from stdin

        env = dict(os.environ)
        env.setdefault("NO_COLOR", "1")
        try:
            proc = _run(args, prompt, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as e:
            raise CodexError(f"{model} took longer than {timeout} seconds.", "timeout") from e
        if working_on.left():
            raise CodexError(NOT_WANTED, "left")

        answer = out_file.read_text(encoding="utf-8").strip() if out_file.exists() else ""
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
            hint, kind = "", "other"
            joined = "\n".join(detail).lower()
            kind = couldnt_connect(joined) or kind
            if kind != "other":
                pass
            elif "login" in joined or "auth" in joined or "401" in joined:
                hint, kind = " Run `codex login` and sign in with ChatGPT.", "login"
            elif "limit" in joined or "429" in joined:
                hint, kind = " You may have hit your ChatGPT plan's usage limit. Run `codex` then `/status` to check.", "limit"
            elif "model" in joined:
                hint, kind = f" Your plan may not include {model}. Run `codex debug models` to see what you can use.", "model"
            raise CodexError(f"Codex failed (exit {proc.returncode}).{hint}\n" + "\n".join(detail), kind)
        from . import model_answers

        # The schema reader at the call site owns structured output.
        if output_schema and answer:
            return answer
        return model_answers.words(answer)
