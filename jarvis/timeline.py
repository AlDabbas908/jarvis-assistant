"""“Make a timeline of this.” Read a single local document and write new, matching files."""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from . import failures
from . import file_io, version_fs
from .actions.pc import ActionError, NO_WINDOW
from .actions.runner import plain
from .conversation import unkept
from .document_diff import KINDS, CannotRead, Passage
from .personality import normalize
from .timeline_dates import HIJRI, UNCLEAR, Event, events, selected

_HERE = "Ask me at the unlocked computer with your screen private."
_PICK = "Open or select one saved Word document, PDF, text or Markdown file, then ask again."
_DOC = r"(?:word (?:document|file)|document|doc|file|pdf|paper|essay|chapter|passage|text|article|notes)"
_THIS = rf"(?:(?:this|that|it|these)(?: {_DOC})?|the (?:(?:open|selected|highlighted) )?{_DOC}|what i(?: ve|'ve| have)? (?:highlighted|selected)|my selection)"
_LINE = r"(?:a |the )?(?:visual |simple |picture |power ?point )?time ?line(?: slide)?"
_SLIDE = r"(?:a |one )?(?:power ?point(?: slide)?|slide|pptx)"
_ALSO = rf"(?: (?:as|on|in|with|and|and (?:make(?: it)?|give me|put it on|save it as|turn it into|as|on)) (?:a png and )?{_SLIDE}(?: too| as well)?| as a (?:png|picture|image))?"
_ASK = re.compile(rf"(?:(?:(?:make|create|draw|build|give)(?: me)? )?{_LINE} (?:of|from|for|out of) (?:the dates in )?{_THIS}"
                  rf"|(?:turn|make|put|convert) (?:the dates (?:in|from) )?{_THIS} (?:into|on|onto) {_LINE}){_ALSO}")

_BARE = re.compile(rf"\b(?:of|from|for|out of|turn|make|put|convert|in) (?:this|that|it|these)\b(?! {_DOC}\b)")


def request(text):
    """Only a request about this document. Leave plans, a mission's timeline and multi-step requests alone."""
    if "زمني" in text:
        from .arabic import plain as arabic

        t = arabic(text)
        if re.fullmatch(r"(?:اعمل|ارسم|انشئ|سوي)(?: ?لي)? خطا? زمنيا? (?:لهذا|من هذا)(?: الملف| المستند| النص)?(?: و ?شريحه)?", t):
            return "شريحه" in t, False
    if not re.search(r"\btime ?line\b", text, re.I):
        return None
    t = normalize(plain(text))
    if _ASK.fullmatch(t):
        return bool(re.search(r"slide|pptx|power ?point", t)), bool(re.search(r"highlighted|selection|what i.*selected", t))


def _saved(path):
    proc = subprocess.run([sys.executable, "-m", "jarvis.timeline_dates"], cwd=Path(__file__).resolve().parent.parent,
                          input=json.dumps(str(path)).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=30, check=True, creationflags=NO_WINDOW)
    result = json.loads(proc.stdout)
    if "error" in result:
        raise CannotRead(result["error"])
    note = " I used the text after tracked changes." if result["tracked"] else ""
    if result["blank"]:
        note += " Some PDF pages had no selectable text."
    return [Event(**row) for row in result["rows"]], note


def _source(b, highlight):
    from .quick_ask import current, label

    if highlight:
        text = b.word_count._highlighted()
        if not text:
            raise CannotRead("Highlight the passage first, then ask again.")
        if len(text) > 100_000:
            raise CannotRead("Highlight a shorter passage, up to 100,000 characters.")
        parts = [line for line in text.splitlines() if line.strip()]
        return "Selection", events(Passage(f"Paragraph {n}", s) for n, s in enumerate(parts, 1)), ""
    # Resolve the current window, never the last search result or an unrelated recent file.
    front = b.file_jobs.in_front
    kind, paths = front.look() if front else ("", None)
    if kind != "files" or not paths or len(paths) != 1:
        raise CannotRead(_PICK)
    path = Path(paths[0])
    if path.suffix.lower() not in KINDS:
        raise CannotRead(_PICK)
    if path.suffix.lower() in (".docx", ".docm") and b.file_jobs.unsaved(str(path)):
        raise CannotRead("Save your Word changes first so the timeline matches what you see.")
    mark = version_fs.mark(path)
    rows, note = _saved(path)
    if version_fs.mark(path) != mark:
        raise CannotRead("That document changed. Please ask again.")
    if (req := current.get()) and req.look() != (kind, paths):
        raise CannotRead("The selection changed. Please ask again.")
    return label(path.stem), rows, note


def save(folder, output):
    """Reserve the same stem for the picture, table and optional slide. Never replace an existing file."""
    version_fs.local(folder)
    folder.mkdir(parents=True, exist_ok=True)
    key = version_fs.folder_key(folder)
    for n in range(1, 10001):
        base = "Timeline" if n == 1 else f"Timeline {n}"
        if not any((folder / (base + ext)).exists() for ext in (".png", ".xlsx", ".pptx")):
            # Finish every file, including delayed disk errors, before showing any of the set.
            with ExitStack() as stack:
                ready = []
                for ext, data in output.items():
                    path = folder / (base + ext)
                    part = stack.enter_context(file_io.temporary(path))
                    if part.write_bytes(data) != len(data):
                        raise OSError("short write")
                    file_io.sync(part)
                    ready.append((part, path))
                if version_fs.folder_key(folder) != key:
                    raise OSError("folder changed")
                for part, path in ready:
                    file_io.claim(part, path)
            return base
    raise OSError("No available name")


def _here(b):
    from .given_files import shared_file

    return b.at_unlocked_computer() and not (shared_file.get() or b.screenshots.covered())


def handle(b, text):
    wanted = request(text)
    if wanted is None or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
        return None
    slide, highlight = wanted
    if not _here(b):
        return _HERE
    front = b.file_jobs.in_front
    if _BARE.search(normalize(plain(text))) and (front.look() if front else ("",))[0] != "files":
        return None  # "turn that into a timeline" about his last answer, with no document there to mean
    b.actions.moved_on()
    b.actions.trace, b.actions.heard, b.actions.changing = [], text, None
    if b.files:
        b.files.moved_on()
    try:
        title, rows, note = _source(b, highlight)
    except CannotRead as e:
        return str(e)
    except (OSError, ActionError, ValueError, version_fs.Unsafe, subprocess.SubprocessError) as e:
        if failures.kind(e) != "other":
            return "I couldn't read that document. " + failures.caught(e)
        return "I couldn't read that document safely. Check that it's local, saved and unlocked."
    if not rows:
        return "I found no dates in the text I could read. I made no files. Select a dated passage." + note

    from .maker import documents
    from .timeline_picture import files

    try:
        configured = (b.cfg.raw.get("making") or {}).get("folder")
        folder = b.cfg.path(configured) if configured else documents() / "Made for you"
        keep = selected(rows)
        output = files(rows, title, slide, keep)
        if not _here(b):
            return _HERE
        base = save(folder, output)
    except Exception as e:
        return "I couldn't finish the timeline files. " + failures.caught(e)

    b.deeds.finished("saved a timeline", [folder / (base + ext) for ext in output], b.deeds.group, local=True)
    count = len(rows)
    what = "PNG, Excel table and one PowerPoint slide" if slide else "PNG and Excel table"
    said = f"I saved {base} in {unkept(folder.name)} as a {what}. I found {count} date{'s' if count != 1 else ''}."
    if count > len(keep):
        said += f" I left {count-len(keep)} out of the picture. All {count} are in the table."
    if any(r.section == HIJRI for r in rows):
        said += " Hijri dates have their own section."
    if any(r.section == UNCLEAR for r in rows):
        said += " I listed dates whose order is unclear separately."
    if b.stage and _here(b):
        png = "data:image/png;base64," + base64.b64encode(output[".png"]).decode()
        b.stage.put_up("Timeline", unkept(title), kind="timeline", key="timeline", figures=[png], private=True)
    return said + note
