"""Run one request through the Codex CLI, signed in with a ChatGPT plan.

Each call is `codex exec` with a chosen model and reasoning effort. The prompt goes
in on stdin (this avoids Windows quoting problems) and the final answer is read from
the file passed to `--output-last-message`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


class CodexError(RuntimeError):
    """kind says what went wrong, so Jarvis can say it plainly: "timeout", "login" (signed out),
    "limit" (ChatGPT usage limit), "model" (not on this plan), "missing" (no Codex CLI) or "other"."""

    service = "ChatGPT"

    def __init__(self, message: str, kind: str = "other"):
        super().__init__(message)
        self.kind = kind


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
        if not service_tier or e.kind in ("timeout", "login", "limit", "missing"):
            raise  # standard speed wouldn't help, and would only double the wait
        return _run_codex(prompt, model=model, effort=effort, sandbox=sandbox, workdir=workdir,
                          command=command, timeout=timeout, output_schema=output_schema, images=images)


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
            "-c", "apps._default.default_tools_approval_mode=prompt",  # as in codex_server.NO_APPS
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
            proc = subprocess.run(
                args,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired as e:
            raise CodexError(f"{model} took longer than {timeout} seconds.", "timeout") from e

        answer = out_file.read_text(encoding="utf-8").strip() if out_file.exists() else ""
        if proc.returncode != 0 or not answer:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
            hint, kind = "", "other"
            joined = "\n".join(detail).lower()
            if "login" in joined or "auth" in joined or "401" in joined:
                hint, kind = " Run `codex login` and sign in with ChatGPT.", "login"
            elif "limit" in joined or "429" in joined:
                hint, kind = " You may have hit your ChatGPT plan's usage limit. Run `codex` then `/status` to check.", "limit"
            elif "model" in joined:
                hint, kind = f" Your plan may not include {model}. Run `codex debug models` to see what you can use.", "model"
            raise CodexError(f"Codex failed (exit {proc.returncode}).{hint}\n" + "\n".join(detail), kind)
        return answer
