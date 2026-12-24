"""The files of a vault Jarvis makes for the user (vault_maker.py): how it is laid out, and how a note gets longer.

    <Subject>/
      .obsidian/            so that Obsidian opens it, with links that keep working. He never needs Obsidian himself
      .jarvis-vault.json    what he has read and written, for the next time files are added
      Home.md               every topic and every file
      _Vault Guide.md       how it works, for the user and for any assistant that opens it
      Topics/               a note for each topic, each fact with a link to the file and page it came from
      Course Files/         copies of what the user gave him. Theirs stay where they are, as they are
      Attachments/  My Work/

A note is only ever added to: add() puts new lines between the ones there are, and takes none away, so what the user
has changed or written in it stays. Nothing here deletes anything.

Files are read by a process of its own (read_apart), as the PDF reader can't be used by two threads at once and a
damaged PDF can take the whole process with it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from itertools import islice
from pathlib import Path

from .vault_index import PDF, SKIP, SLIDES, TEXT, WORD, files_in

READ = TEXT | {SLIDES, WORD, PDF}
OTHER = {".doc", ".ppt", ".rtf", ".odt", ".odp", ".pages", ".key", ".epub", ".gdoc", ".gslides", ".png", ".jpg", ".jpeg", ".heic", ".webp", ".tif", ".tiff"}  # may be notes, but not to him
TOPICS, COURSE, KEPT = "Topics", "Course Files", ".jarvis-vault.json"
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.I)
_SETTINGS = {
    "app.json": {"attachmentFolderPath": "Attachments", "newLinkFormat": "relative", "useMarkdownLinks": False, "alwaysUpdateLinks": True},
    "graph.json": {"showAttachments": True},
}
_GUIDE = """# How this vault works

Jarvis made it from files you gave him, and answers from it when you ask about your notes.

- **Topics** holds a note for each topic. Every point ends with the file it came from, and its page or slide. He writes only
  what those files say, but he can misread them, so check anything that matters against the file.
- **Course Files** holds copies of the files you gave him. Yours are where they were, unchanged.
- **My Work** is for anything of your own. He reads it to answer you, and never writes there.
- Change, rename or add whatever you like. When you give him more files he adds to the notes and takes nothing away. The
  `jarvis` line at the top of a note is how he knows it again.
- To add files: "add this folder to my {subject} vault".

It opens in Obsidian with "Open folder as vault", but needs nothing except Jarvis.
"""


def clean_name(name: str, most: int = 80) -> str:
    """A name any computer takes and Obsidian can link to. "" if nothing is left of it."""
    name = re.sub(r"[<>\"|?*\\/:\[\]^\x00-\x1f]", " ", name.replace("#", "No."))
    name = re.sub(r"\s+", " ", name).strip(" .")[:most].strip(" .")
    return f"{name} file" if _RESERVED.fullmatch(name) else name


def link(path: str, shown: str = "", up: bool = False, at: str = "") -> str:
    """A link to a file at this path in the vault. up: from a note one folder down. at: "page 3"."""
    to = re.sub(r"[ ()#%]", lambda m: f"%{ord(m[0]):02X}", path)
    page = re.fullmatch(r"page (\d+)", at) if path.lower().endswith(PDF) else None
    shown = (shown or path.rsplit("/", 1)[-1]) + (f", {at}" if at else "")
    return f"[{shown.replace('[', '(').replace(']', ')')}]({'../' if up else ''}{to}{f'#page={page[1]}' if page else ''})"


# ---------- what the user gives ----------
def gather(paths, inside: Path, most: int) -> tuple[list[tuple[Path, str]], list[str]]:
    """([(file, where it goes under Course Files)], names of those of a kind he can't read). inside: his folder of vaults, which isn't
    searched. most: he looks no further once there is more than this many."""
    found, others = [], []
    for given in map(Path, paths):
        if given.is_dir():
            files = list(islice((p for p, _, _ in files_in(given) if inside not in p.parents or inside in given.parents), most + 1))
            for at, dirs, names in os.walk(given) if len(files) <= most else ():
                dirs[:] = [d for d in dirs if not d.startswith((".", "_", "$")) and d.lower() not in SKIP and Path(at, d) != inside]
                others += [n for n in names if os.path.splitext(n)[1].lower() in OTHER and not n.startswith((".", "~$"))]
        else:
            files = [given] if given.suffix.lower() in READ else []
            others += [] if files else [given.name]
        for p in files:
            folders = [clean_name(x, 40) for x in p.relative_to(given).parts[:-1][-2:]] if p != given else []  # not deeper, as Windows only takes so long a path
            stem = clean_name(p.stem) or "File"
            found.append((p, "/".join([*(f for f in folders if f), stem + p.suffix.lower()])))
    return found, others


def read_apart(paths, look: bool = False, run=subprocess.run) -> dict[str, dict]:
    """{path: {"parts": [[place, text]]} or {"why": what went wrong}} for each file. look: {"words": about how many} instead."""
    out, left = {}, [str(p) for p in paths]
    quiet = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    while left:
        try:
            done = run([sys.executable, "-m", "jarvis.vault_files", "look" if look else "read"], input=json.dumps(left).encode(), stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parent.parent, timeout=60 + 15 * len(left), **quiet).stdout
        except subprocess.TimeoutExpired as e:
            done = e.stdout or b""
        for line in done.splitlines():
            try:
                got = json.loads(line)
                out[got.pop("path")] = got
            except (ValueError, KeyError):  # cut off
                pass
        left = [p for p in left if p not in out]
        if left:  # the reader died on this one, or never finished it
            out[left.pop(0)] = {"why": "damaged"}
    return out


def _look(path: Path) -> int:
    """About how many words are in a file. For a long PDF, going by a few of its pages."""
    from .vault_index import read

    if path.suffix.lower() != PDF:
        return sum(len(text.split()) for _, text in read(path)[1])
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    try:
        few = sorted({round(i * (len(pdf) - 1) / 7) for i in range(8)}) if len(pdf) else []
        words = 0
        for i in few:
            words += len(pdf[i].get_textpage().get_text_bounded().split())
        return round(words * len(pdf) / len(few)) if few else 0
    finally:
        pdf.close()


def _reader(look: bool):
    from .vault_index import read

    for name in json.loads(sys.stdin.buffer.read()):
        try:
            got = {"words": _look(Path(name))} if look else {"parts": read(Path(name))[1]}
        except ImportError:
            got = {"why": "no pdfs"}
        except PermissionError:
            got = {"why": "open"}
        except Exception as e:
            got = {"why": "locked" if "password" in str(e).lower() else "damaged"}
        print(json.dumps({"path": name, **got}), flush=True)


def fingerprint(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            h.update(piece)
    return h.hexdigest()[:20]


# ---------- a note, longer than it was ----------
def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """(line, level, words) of each heading that isn't inside a block of code."""
    out, code = [], False
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            code = not code
        m = None if code else re.match(r"(#{1,6}) +(.+?)\s*#*\s*$", line)
        if m:
            out.append((i, len(m[1]), re.sub(r"[*_`]", "", m[2]).strip().lower()))
    return out


def add(text: str, heading: str, new: list[str], before: str = "") -> str:
    """`text` with these lines at the end of the section with this heading, which is made if there is none: before the one
    called `before`, or last. A line that is there already isn't added again. No line of `text` is changed or lost."""
    lines = text.split("\n")
    have = {x.strip() for x in lines}
    new = [x for x in dict.fromkeys(new) if x.strip() and x.strip() not in have]
    if not new:
        return text
    heads = _headings(lines)
    k = next((k for k, h in enumerate(heads) if h[2] == heading.strip().lower()), None)
    if k is None:
        at = next((i for i, _, words in heads if words == before.lower()), len(lines)) if before else len(lines)
        block = [f"## {heading}", "", *new]
    else:
        at = next((i for i, level, _ in heads[k + 1:] if level <= heads[k][1]), len(lines))
        block = new
    end = at
    while end > 0 and not lines[end - 1].strip():
        end -= 1
    gap = lines[end:at]  # the blank lines that were there stay, after what is new
    close = end > 0 and k is not None and re.match(r"\s*(?:[-*+]|\d+[.)]) ", lines[end - 1])  # carries on a list
    start = [] if close or end == 0 else [""]
    tail = gap or ([""] if at < len(lines) else [])
    return "\n".join([*lines[:end], *start, *block, *tail, *lines[at:]])


def read_note(path: Path) -> tuple[str, str]:
    """(text with plain line ends, the line end it uses). Raises ValueError if it isn't text he could write back as it was."""
    raw = path.read_bytes().decode("utf-8")
    end = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n") if end == "\r\n" else raw
    if text.replace("\n", end) != raw:
        raise ValueError("mixed line ends")
    return text, end


def write_note(path: Path, text: str, end: str = "\n"):
    """All of it or none: a crash never leaves half a note."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.part")
    part.write_bytes(text.replace("\n", end).encode("utf-8"))
    os.replace(part, path)


# ---------- the vault ----------
class Vault:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.about: dict = {"files": {}, "topics": {}, "todo": []}
        # files: {fingerprint: {"path", "why" (if it couldn't be read), "sorted": its passages have been given to topics}}
        # topics: {title: {"what", "path"}}. todo: [{"title", "passages": [[fingerprint, number]]}], notes still to be written
        try:
            kept = json.loads((self.folder / KEPT).read_text(encoding="utf-8"))
            if isinstance(kept, dict) and all(isinstance(kept.get(k), type(v)) for k, v in self.about.items()):
                self.about = kept
        except (OSError, ValueError):
            pass

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def files(self) -> dict:
        return self.about["files"]

    @property
    def topics(self) -> dict:
        return self.about["topics"]

    @property
    def unfinished(self) -> bool:
        return bool(self.about["todo"]) or any(not f.get("sorted") and not f.get("why") for f in self.files.values())

    def save(self):
        self._still_there()
        write_note(self.folder / KEPT, json.dumps(self.about, ensure_ascii=False, indent=1))

    def make(self, today: date):
        """Everything but the notes. What is there already is left as it is."""
        for f in (".obsidian", TOPICS, COURSE, "Attachments", "My Work"):
            (self.folder / f).mkdir(parents=True, exist_ok=True)
        for name, what in _SETTINGS.items():
            if not (self.folder / ".obsidian" / name).exists():
                (self.folder / ".obsidian" / name).write_text(json.dumps(what, indent=2), encoding="utf-8")
        if not (self.folder / KEPT).exists():
            write_note(self.folder / "_Vault Guide.md", _GUIDE.format(subject=self.name))
            write_note(self.folder / "Home.md", f"# {self.name}\n\n*Made by Jarvis on {today.day} {today:%B %Y}. How it works: [[_Vault Guide|the guide]].*\n")
            self.save()

    def _still_there(self):
        if not self.folder.is_dir():
            raise FileNotFoundError(f"{self.folder} is gone")  # the user has taken it away meanwhile: don't make it again

    def take(self, src: Path, name: str) -> str:
        """Copy a file in, unless it is there already under any name. Returns its fingerprint."""
        self._still_there()
        print_ = fingerprint(src)
        known = self.files.get(print_)
        if known and (self.folder / known["path"]).exists():
            return print_
        to = self.folder / COURSE / name
        n = 2
        while to.exists():
            to, n = to.with_name(f"{Path(name).stem} ({n}){to.suffix}"), n + 1
        to.parent.mkdir(parents=True, exist_ok=True)
        part = to.with_name(f".{to.name}.part")
        shutil.copyfile(src, part)
        os.replace(part, to)
        self.files[print_] = {**(known or {}), "path": to.relative_to(self.folder).as_posix()}
        return print_

    # --- notes ---
    def marked(self) -> dict[str, Path]:
        """{topic: its note}, wherever the user has moved it and whatever they call it now."""
        out = {}
        for path in sorted(self.folder.rglob("*.md")):
            if any(p.startswith(".") for p in path.relative_to(self.folder).parts):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    top = f.read(2000)
            except (OSError, ValueError):
                continue
            m = re.match(r"\ufeff?---\n.*?^jarvis: *[\"']?(.+?)[\"']? *$.*?^---$", top, re.S | re.M)
            if m:
                out.setdefault(m[1], path)
        for title, t in self.topics.items():  # or without the line at the top that says so
            at = self.folder / t["path"] if t.get("path") else None
            if title not in out and at and at.is_file() and at not in out.values():
                out[title] = at
        return out

    def link_to(self, title: str, notes: dict[str, Path], shown: str = "") -> str:
        at = notes[title].relative_to(self.folder).with_suffix("").as_posix() if title in notes else f"{TOPICS}/{title}"
        return f"[[{at}|{shown or title}]]"

    def write(self, title: str, sections: list[tuple[str, list[str]]], summary: str, sources: list[str], related: list[str]):
        """Add to a topic's note, or make it. sections: [(heading, lines)]. sources: fingerprints of the files. related: other topics."""
        self._still_there()
        notes = self.marked()
        path, end = notes.get(title), "\n"
        others = [self.link_to(t, notes) for t in related if t != title]
        if path:
            try:
                text, end = read_note(path)
            except ValueError:
                path = None
        if not path:
            path, n = self.folder / TOPICS / f"{title}.md", 2
            while path.exists():  # one of the user's own, which isn't his to add to
                path, n = path.with_name(f"{title} ({n}).md"), n + 1
            text = f"---\njarvis: {title}\n---\n**Related:** {' · '.join(['[[Home]]', *others])}\n\n{summary}".rstrip() + "\n"
            self.topics.setdefault(title, {})
            self.topics[title]["path"] = path.relative_to(self.folder).as_posix()
            self._home("Topics", [f"- {self.link_to(title, {title: path})}" + (f": {self.topics[title]['what']}" if self.topics[title].get("what") else "")])
        else:
            missing = [o for o in others if o.split("|")[0] not in text]
            text = re.sub(r"^(\*\*Related:\*\* .*)$", lambda m: " · ".join([m[1], *missing]), text, count=1, flags=re.M) if missing else text
        files = "Where this came from"
        for heading, lines in sections:
            text = add(text, heading, lines, before=files)
        deep = "../" * (len(path.relative_to(self.folder).parts) - 1)
        text = add(text, files, [f"- {link(self.files[s]['path'])}".replace("](", f"]({deep}") for s in sources])
        write_note(path, text, end)

    def list_files(self, prints):
        """Put new files on the Home page."""
        good = [self.files[p] for p in prints if not self.files[p].get("why")]
        self._home("Course files", [f"- {link(f['path'])}" for f in good])
        bad = [self.files[p] for p in prints if self.files[p].get("why")]
        self._home("Files Jarvis couldn't read", [f"- {link(f['path'])}: {WHY.get(f['why'], WHY['damaged'])}" for f in bad])

    def _home(self, heading: str, lines: list[str]):
        path = self.folder / "Home.md"
        try:
            text, end = read_note(path) if path.exists() else (f"# {self.name}\n", "\n")
        except ValueError:
            return  # not text any more: leave it be
        order = ["Topics", "Course files", "Files Jarvis couldn't read"]
        after = next((h for h in order[order.index(heading) + 1:] if any(w == h.lower() for _, _, w in _headings(text.split("\n")))), "")
        new = add(text, heading, lines, before=after)
        if new != text:
            write_note(path, new, end)


WHY = {"scan": "it is pictures of pages, with no text in it", "empty": "there is hardly any text in it", "locked": "it needs a password",
       "damaged": "it is damaged, or not what its name says", "open": "it was open in another program", "no pdfs": "PDFs need pypdfium2, which isn't installed"}


if __name__ == "__main__":
    _reader(sys.argv[1:] == ["look"])
