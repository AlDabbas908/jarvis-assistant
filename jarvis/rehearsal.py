"""Everything he can be asked, asked of a copy of him that can't do any harm: python -m jarvis.rehearsal <a folder of its own> -- run by self_test.py, at night.

The copy runs beside him as a program of its own, from the same files, packages and settings, with an empty memory and nobody's accounts. Each sentence his
guide gives as an example is said to it, and he looks whether his own code fails on the way. Most of what is new in him is found out here first, as what
works on the computer he was made on may not on this one.

Nothing gets out of it. Before any part of him is loaded, Python itself is made to refuse, for good (fence):

- reaching another computer or this one's servers, starting a program, and writing anywhere but in its folder (fix_guard.py);
- every package that isn't on a short list. So there is no Outlook, sound, mouse, keyboard or browser in it;
- every function of the system that isn't known only to look.

What was refused on the way counts for nothing, for or against him: that sentence is told as "held". It asks no model anything, and nothing of what it
says is kept but how it went.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

SECONDS = 60                # for one sentence. None of them takes a second when all is well
STUCK = 4                   # the code this ends with when one never came back
# What he may have from outside Python's own library. All of it works on what it is handed, and none of it reaches the computer.
PACKAGES = {"jarvis", "yaml", "_yaml", "numpy", "PIL", "docx", "pptx", "pypdf", "xlsxwriter", "lxml", "manifold3d", "psutil", "tzdata", "cryptography", "_cffi_backend", "cffi", "typing_extensions", "pypdfium2", "pypdfium2_raw", "websocket"}
_LOOKS = re.compile(r"(?:Get|Is|Query|Enum|Find|GlobalMemory|Monitor|MultiByte|WideChar|Format|Dwm(?:Get|Is))\w*|Py\w*|FPDF\w*|strlen|wcslen|memcpy|memmove|memset|str\w*cpy|localtime\w*|gmtime\w*")

_SPOKEN = {"ActionError", "Trouble", "MaybeSent"}   # what his own parts raise for him to say aloud: "I can only do that on Windows."


class Fence:
    """What was refused since `count` was last looked at tells whether a sentence got to its end."""
    count = 0


def fence(folder: Path):
    """From now on, in this program, for good."""
    import ctypes, sqlite3, ssl  # noqa: E401,F401  they bring parts of their own, which are Python's as well

    from .fix_guard import hold

    own = str(folder)

    def refuse(what: str):
        raise PermissionError(f"This is only a rehearsal: {what}")

    def look(event: str, args: tuple):
        if event == "import":
            top = str(args[0]).partition(".")[0]
            if top not in PACKAGES and top not in sys.stdlib_module_names or top == "winsound":
                Fence.count += 1
                raise ImportError(f"This is only a rehearsal, without {top}", name=top)
        elif event == "ctypes.dlsym" and (not isinstance(args[1], (str, bytes)) or not _LOOKS.fullmatch(os.fsdecode(args[1]))):
            Fence.count += 1
            refuse(f"calling {args[1]}")
        elif event in ("os.kill", "signal.pthread_kill"):
            Fence.count += 1
            refuse("ending a program")

    class Refused:
        """In the place of a function of the system that does something. His parts look up what they may need as they are made, which is no harm: calling it is."""
        argtypes = restype = errcheck = None

        def __init__(self, name):
            self._called = name

        def __call__(self, *a, **k):
            Fence.count += 1
            refuse(f"calling {self._called}")
    found = ctypes.CDLL.__getitem__
    ctypes.CDLL.__getitem__ = lambda dll, name: found(dll, name) if isinstance(name, str) and _LOOKS.fullmatch(name) else Refused(name)
    sys.addaudithook(look)  # for every other way to one
    hold(True, own, own, own, refused=lambda: setattr(Fence, "count", Fence.count + 1))


class NoModel:
    """In the place of Claude: signed in, as far as he can tell, and never there."""
    streams = False

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        return self

    def __call__(self, *a, **kw):
        Said.asked += 1
        from .codex_backend import CodexError

        raise CodexError("This is only a rehearsal, and no model is asked.", "down")


class Said:
    asked = 0   # how often a model was wanted


def settings(raw: dict, folder: Path) -> dict:
    """His settings for the copy: the same, with folders of its own."""
    more = {"codex": {"workspace": str(folder / "workspace")}, "vaults": {"folders": [str(folder / "notes")]}, "quiz": {"notes_folder": str(folder / "notes")},
            "debug_log": {"enabled": False}, "phone": {"enabled": False}}
    out = {**raw, "notes_file": str(folder / "notes.md"), "assistant_name": "Jarvis"}
    for k, v in more.items():
        out[k] = {**(out.get(k) if isinstance(out.get(k), dict) else {}), **v}
    return out


def put_settings(raw: dict, folder: Path) -> Path:
    """The folder made ready for a copy, with those settings and a note to look things up in. The file."""
    import yaml

    for name in ("notes", "workspace"):
        (folder / name).mkdir(exist_ok=True)
    (folder / "notes" / "Lanterns.md").write_text("# Lanterns\n\nAn oil lantern burns for nine hours.\n", encoding="utf-8")
    file = folder / "config.yaml"
    file.write_text(yaml.safe_dump(settings(raw, folder), allow_unicode=True, sort_keys=False), encoding="utf-8")
    return file


def make(cfg_file: Path):
    """The copy itself."""
    from . import config, supervisor

    config.ROOT = supervisor.ROOT = cfg_file.parent  # what he keeps beside his own files goes there too
    from .brain import Brain
    from .config import load_config
    from .focus import make_focus
    from .gaming import make_gaming
    from .headsup import make_headsup
    from .hud import EventBus
    from .hud.stage import Stage
    from .notes import Notes
    from .own_sound import OwnSound
    from .reminders import Reminders
    from .weather import WeatherService

    cfg, wrong = load_config(cfg_file), []
    from .convlog import NullLog

    log = NullLog()
    model = NoModel()
    notes = Notes(cfg.path(cfg.raw["notes_file"]))
    reminders = Reminders(None, user=cfg.raw.get("user_name", "sir"))
    brain = Brain(cfg, claude=model, weather=WeatherService("London"), notes=notes, log=log, reminders=reminders, focus=make_focus(cfg, reminders))
    brain.ask = lambda prompt, **kw: model(prompt, **kw)
    brain.show_on(Stage(EventBus()))
    brain.headsup, brain.gaming = make_headsup(cfg, brain, muted=lambda: True), make_gaming(cfg)
    brain.use_own_sound(OwnSound(EventBus()))
    if health := getattr(brain.actions, "health", None):  # adding up everything on the disk takes minutes, and he says how it went later
        health.announce, health.storage.start = lambda *a, **k: None, lambda *a, **k: True
    log.noticed = lambda event, data: wrong.append(data)
    return brain, wrong


def said_to(brain, text: str):
    """As main does with what is typed, up to the answer."""
    if brain.command(text):
        return None
    return brain.instant(text) or brain.answer(text)


def errors_in(wrong: list[dict], reply) -> list[dict]:
    """[{"error", "traceback"}] of what failed in his code on the way."""
    rows = [*wrong, *(getattr(reply, "details", None) or {}).get("steps", [])]
    rows += [s for r in wrong for s in r.get("steps") or []]
    return [{"error": str(r.get("error", "")), "traceback": str(r["traceback"])} for r in rows if isinstance(r, dict) and r.get("traceback")]


def main(argv: list[str]) -> int:
    folder, first = Path(argv[0]).resolve(), int(argv[1]) if len(argv) > 1 else 0
    os.environ.update({k: str(folder) for k in ("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA")})
    sys.dont_write_bytecode = True
    say = sys.__stdout__
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8", errors="replace")  # what he prints may say what is in his settings
    fence(folder)
    import traceback

    from .guide import FEATURES

    def tell(**row):
        say.write(json.dumps(row) + "\n")
        say.flush()

    asked = [(f, t) for f in FEATURES for t in f.say]
    brain, wrong, of, spoilt = None, [], None, False  # spoilt: something was refused to this brain already, which can break what comes after
    for n, (f, text) in enumerate(asked):
        if n < first:
            continue
        done: dict = {}

        def go():
            nonlocal brain, wrong, of, spoilt
            making = of != f.key
            Fence.count = Said.asked = 0
            try:
                if making:  # one feature leaves nothing behind for the next: a quiz would take every sentence for an answer
                    brain, wrong = make(folder / "config.yaml")
                    of, making, spoilt = f.key, False, False
                if brain.guide.missing(f) is not None:
                    done["how"] = "not here"
                    return
                wrong.clear()
                Fence.count = Said.asked = 0
                found = errors_in(wrong, said_to(brain, text))
                done.update(how="held" if Fence.count else "model" if Said.asked else "answered", errors=[] if Fence.count else found)
            except Exception as e:
                row = {"error": f"{type(e).__name__}: {e}", "traceback": "".join(traceback.format_exception(e))}
                if making:  # which says nothing about the sentence, and everything about this copy
                    done["unmade"] = row
                elif Fence.count or isinstance(e, PermissionError):
                    done["how"] = "held"
                elif type(e).__name__ in _SPOKEN or getattr(e, "kind", None) is not None:  # he says so aloud, which is an answer
                    done["how"] = "model" if Said.asked else "answered"
                else:
                    done.update(how="failed", errors=[row])
            if (done.get("errors") or done.get("how") == "failed") and spoilt:  # once more, with a brain that nothing was refused to
                of = None
                done.clear()
                return go()
            spoilt = spoilt or Fence.count > 0

        t0 = time.monotonic()
        t = threading.Thread(target=go, daemon=True)
        t.start()
        t.join(SECONDS)
        if t.is_alive():
            at = [f"{Path(s.filename).name}:{s.lineno}" for s in traceback.extract_stack(sys._current_frames().get(t.ident)) if "jarvis" in s.filename]
            tell(n=n, key=f.key, how="stuck", errors=[], where=" ".join(at[-6:]))
            say.flush()
            os._exit(STUCK)
        if "unmade" in done:
            tell(**done["unmade"])
            os._exit(1)
        if done.get("errors"):
            done["how"] = "failed"
        tell(n=n, key=f.key, took=round(time.monotonic() - t0, 2), **{"errors": [], **done})
    tell(n=len(asked), over=True)
    say.flush()
    os._exit(0)  # threads of his are still waiting for something


if __name__ == "__main__":
    try:
        code = main(sys.argv[1:])
    except Exception as e:  # he can't even be put together
        import traceback

        print(json.dumps({"error": f"{type(e).__name__}: {e}", "traceback": "".join(traceback.format_exception(e))}), file=sys.__stdout__, flush=True)
        code = 1
    sys.exit(code)
