"""A search index of the user's notes, so a question finds its passages in a fraction of a second.

The notes (Obsidian vaults, or any folder of notes) are only ever read. The index is a file of Jarvis's own,
workspace/.jarvis_vaults.db, and is brought up to date by a separate low-priority process that reads what is new
or changed: `python -m jarvis.vault_index`. The quiz and vault_answers.py both search it.

What is left out: past papers (thousands of questions, not notes), folders starting with "_" or ".", other
people's work ("Work/Ryan - ...", an `author:` that isn't the user, "Friends Work"), and, where the folder holds
vaults, whatever beside them isn't one. In the vaults Jarvis has made himself (vault_maker.py) everything is the user's.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from . import arabic_names, file_io

VERSION = 2             # a change to what is stored: raise it and the index is made afresh
PASSAGE = 1100          # characters in each
MAX_TEXT, MAX_DOCUMENT = 8_000_000, 120_000_000  # bytes: a book in Markdown; a file with pictures in it
MAX_PAGES = 600
SKIP = ("past papers", "friends work", "node_modules")
WORK = {"work", "my work"}
KINDS = ("note", "own", "course", "book")  # their notes, their own work, what the teacher gave out, textbooks
WEIGHT = {"note": 1.6, "own": 1.2, "course": 1.2, "book": 0.8}
TEXT, SLIDES, WORD, PDF = {".md", ".txt"}, ".pptx", ".docx", ".pdf"
_LISTS = re.compile(r"^(?:home|work|my work|past papers?|toddle\b.*|.*\bindex|.*\bguide|scanned documents.*|.*\blogistics)(?: \d)?$", re.IGNORECASE)
_LINK = re.compile(r"\[\[([^\]|#\n]+)")
_COPY = re.compile(r"(?: \d| \(\d\)| copy)$")  # what a sync or a download calls a second copy

_STOP = set("""a about according also am an and any anything are aren't as at be been book books but by can chapter check class consult could
cover covers covering course did do does doesn't don't explain file files find for from get give go got had has have he help her here him his how i if in
into is isn't it its jarvis just know let like look lot make material may me mention mentions mentioned my need no not note notes obsidian of ok okay on one
or our out page please quick quickly read really right said say says saying search see she should show sir slide slides so some something summarise summarize
teacher teacher's tell textbook textbooks than that the their them then there these they thing things this those through to um uh up us vault vaults
want was we were what what's when where which who why will with would write written wrote you your
ask couple drill easy fire five four hard harder more new quiz quizzes questions question round start ten test three throw topic topics two again another
hl sl ib exam exams tomorrow today tonight revision revise subject weak""".split())
ALIASES = {"bio": "biology", "chem": "chemistry", "econ": "economics", "compsci": "computer science", "maths": "math", "mathematics": "math",
           "business": "business management", "politics": "global politics", "polsci": "global politics"}


@dataclass
class Passage:
    text: str
    title: str    # the note's or file's name, as you'd say it
    place: str    # the heading, page or slide it is under
    vault: str
    kind: str     # one of KINDS
    path: str
    score: float = 0.0
    cover: float = 1.0  # how much of what was asked about it has, 0 to 1


def words_of(text: str) -> list[str]:
    """What a request is about: its words without the ones every request has."""
    said = re.findall(r"[^\W_]+(?:'[^\W_]+)?", arabic_names.spelling(text).lower().replace("’", "'"))
    said = [w.removesuffix("'s") for w in said]
    return list(dict.fromkeys(w for w in said if w not in _STOP and (len(w) > 1 or w.isdigit())))


def subject_in(words: list[str], vaults) -> tuple[str, list[str]]:
    """The vault a request names ("chem" or "computer science"), and the words left over. "" if it names none."""
    joined = " ".join(words)
    short = {**ALIASES, **{"".join(p[0] for p in v.lower().split()): v.lower() for v in vaults if len(v.split()) > 1}}
    for vault in sorted(vaults, key=len, reverse=True):
        v = vault.lower()
        plain = re.sub(r" \w{1,2}$", "", v)  # "Arabic B", "Math AA", "Chemistry HL"
        names = {v, plain, *(s for s, full in short.items() if full in (v, plain))}
        for name in sorted(names, key=len, reverse=True):
            if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", joined):
                return vault, re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", " ", joined).split()
    return "", words


def is_list(title: str) -> bool:
    """Whether a note only lists others, by its name: "Home", "Unit 2 index"."""
    return bool(_LISTS.match(title))


# ---------- which files, and whose ----------
def is_me(name: str, me: str) -> bool:
    """Whether the name on a file is the user's: "Mhd" is Mohammed."""
    a, b = (re.sub(r"[^\w]", "", x.lower()) for x in (name, me))
    if not a or not b:
        return False
    if a == b:
        return True
    letters = iter(b)  # his name without some of its letters
    return len(a) >= 3 and a[0] == b[0] and not set(a) & set("aeiou") and all(c in letters for c in a)


def vaults_in(folder: Path) -> list[tuple[str, Path]]:
    """(name, folder) of each vault in a folder. A folder with no vaults in it counts as one itself."""
    try:
        inside = sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith((".", "_", "$")))
    except OSError:
        return []
    double = [(p.name, p / p.name) for p in inside if (p / p.name).is_dir()]  # Physics/Physics, each a vault
    if len(double) > 1:
        return double
    single = [(p.name, p) for p in inside if (p / ".obsidian").is_dir()]
    if single:  # and the loose folders beside them stay out
        return single
    return [(p.name, p) for p in inside] + [("", folder)]


def files_in(vault: Path, top: bool = True):
    """(path, size, changed) of everything worth reading."""
    for at, dirs, names in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "_", "$")) and d.lower() not in SKIP) if top else []
        for name in sorted(names):
            ext = os.path.splitext(name)[1].lower()
            if name.startswith((".", "_", "~$")) or ext not in TEXT | {SLIDES, WORD, PDF}:
                continue
            path = Path(at, name)
            try:
                info = path.stat()
            except OSError:
                continue
            if 0 < info.st_size <= (MAX_TEXT if ext in TEXT else MAX_DOCUMENT):
                yield path, info.st_size, info.st_mtime


def author_of(name: str) -> str:
    """Whose a file is by its name: "Ryan - IA draft.docx"."""
    m = re.match(r"([^\W\d_]{2,20}) - ", name)
    return m[1] if m else ""


def kind_of(inside: Path, me: str, others=(), mine: bool = False) -> str:
    """One of KINDS for a file at this path in its vault, or "" for someone else's work. others: names known to be classmates'.
    mine: nobody but the user has this vault."""
    folders = [p.lower() for p in inside.parts[:-1]]
    author = author_of(inside.name)
    if WORK & set(folders):
        return "own" if mine or is_me(author, me) else ""
    if author in others and not mine and not is_me(author, me):
        return ""
    if "ib library" in folders or "textbooks" in folders:
        return "book"
    return "course" if "course files" in folders or "attachments" in folders or inside.suffix.lower() not in TEXT else "note"


# ---------- reading ----------
def _xml_text(z: zipfile.ZipFile, name: str, para: str, text: str) -> str:
    if z.getinfo(name).file_size > 30_000_000:
        return ""
    root = ElementTree.fromstring(z.read(name))
    return "\n".join("".join(t.text or "" for t in p.iter(text)) for p in root.iter(para))


def word_part(z: zipfile.ZipFile) -> str:
    """Where a Word file keeps its text. Word on the web calls it document2.xml."""
    names = z.namelist()
    return "word/document.xml" if "word/document.xml" in names else \
        next((n for n in names if re.fullmatch(r"word/document\d*\.xml", n)), "word/document.xml")


def _markdown(text: str) -> str:
    text = re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)|<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"^\*\*Related:\*\*.*$", "", text, flags=re.MULTILINE)


def plain(path: Path) -> str:
    raw = path.read_bytes()  # Notepad can save as UTF-16 too
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")


def read(path: Path) -> tuple[str, list[tuple[str, str]]]:
    """(author, [(place, text)]) of a file. Raises whatever goes wrong."""
    ext = path.suffix.lower()
    if ext == WORD:
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        with zipfile.ZipFile(path) as z:
            return "", [("", _xml_text(z, word_part(z), f"{w}p", f"{w}t"))]
    if ext == SLIDES:
        a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        with zipfile.ZipFile(path) as z:
            slides = sorted((int(m[1]), n) for n in z.namelist() if (m := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", n)))
            return "", [(f"slide {i}", _xml_text(z, n, f"{a}p", f"{a}t")) for i, n in slides]
    if ext == PDF:
        return "", _pdf(path)
    text = plain(path)
    if ext == ".txt":
        return "", [("", text)]
    author, front = "", re.match(r"---\n(.*?)\n---(?:\n|\Z)", text, re.DOTALL)
    if front:
        text = text[front.end():]
        named = re.search(r"^author:[ \t]*[\"']?([^\n\"']+)", front[1], re.MULTILINE)
        author = named[1].strip() if named else ""
    parts, place = [], ""
    for piece in re.split(r"^(?=#{1,6} )", _markdown(text), flags=re.MULTILINE):
        m = re.match(r"#{1,6} +([^\n]*)\n?", piece)
        place = re.sub(r"[*_`#]", "", m[1]).strip() if m else place
        parts.append((place, piece[m.end():] if m else piece))
    return author, parts


def _pdf(path: Path) -> list[tuple[str, str]]:
    from .pdf_text import page_text
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    try:
        out = []
        for i in range(min(len(pdf), MAX_PAGES)):
            page = pdf[i]
            words = page.get_textpage()
            out.append((f"page {i + 1}", page_text(page, words)))
            words.close()
            page.close()
        return out
    finally:
        pdf.close()


def can_read_pdfs() -> bool:
    from importlib.util import find_spec

    return find_spec("pypdfium2") is not None


def passages(parts: list[tuple[str, str]], minimum: int = 41) -> list[tuple[str, str]]:
    """(place, text) pieces of about PASSAGE characters, short sections kept together under the first one's heading."""
    out, at, piece = [], "", ""

    def put():
        if len(re.sub(r"\W+", "", piece)) >= minimum:
            out.append((at, piece.strip()))
    for place, text in parts:
        new = True
        for para in re.split(r"\n\s*\n", text):
            para = re.sub(r"[ \t\f]+", " ", para).strip()
            if not para:
                continue
            para = f"{place}: {para}" if new and place and piece and not re.match(r"page|slide", place) else para
            new = False
            while para:
                if piece and len(piece) + len(para) > PASSAGE:
                    put()
                    piece = ""
                if not piece:
                    at = place
                cut = len(para)
                if cut > PASSAGE * 1.4:  # one enormous paragraph: at the end of a line or sentence, if there is one
                    cut = max(para.rfind(mark, PASSAGE // 2, PASSAGE) + 1 for mark in ("\n", ". ", " ")) or PASSAGE
                piece, para = f"{piece}\n{para[:cut]}".strip(), para[cut:].strip()
        if piece and re.match(r"page|slide", place):  # so that a page number is always the right one
            put()
            piece = ""
    put()
    return out


# ---------- the index ----------
class Library:
    """Searches the index, and keeps it up to date."""

    def __init__(self, path: Path, folders=(), me: str = "", own: Path | None = None):
        """own: where the vaults Jarvis makes are kept. It needn't be there yet."""
        self.path, self.given, self.me, self.own = Path(path), [Path(f) for f in folders], me, Path(own) if own else None
        self._worker: subprocess.Popen | None = None
        self._looked = 0.0
        self._closed = False
        self._lock = threading.Lock()

    @property
    def folders(self) -> list[Path]:
        """Where the notes are. The user's first vault may be made while he runs."""
        return [*self.given, *([self.own] if self.own and self.own not in self.given and vaults_made(self.own) else [])]

    def _identity(self):
        return repr((VERSION, sorted(map(str, self.given)), self.me))

    def _open(self, write: bool = False) -> sqlite3.Connection:
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        elif not self.path.exists():
            raise sqlite3.OperationalError("no index yet")
        db = sqlite3.connect(self.path, timeout=30 if write else 5, isolation_level=None)
        if write:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            stands_for = self._identity()  # not his own, or a first vault would have him read all the others again
            db.execute("CREATE TABLE IF NOT EXISTS about (name TEXT PRIMARY KEY, value TEXT)")
            was = db.execute("SELECT value FROM about WHERE name='made for'").fetchone()
            if not was or was[0] != stands_for:
                db.executescript("""BEGIN IMMEDIATE; DROP TABLE IF EXISTS files; DROP TABLE IF EXISTS spans; DROP TABLE IF EXISTS words; DROP TABLE IF EXISTS links; DELETE FROM about;
                    CREATE TABLE files (id INTEGER PRIMARY KEY, path TEXT UNIQUE, size INTEGER, changed REAL, vault TEXT, title TEXT, kind TEXT);
                    CREATE TABLE spans (id INTEGER PRIMARY KEY, file INTEGER, print TEXT);
                    CREATE INDEX by_file ON spans(file); CREATE INDEX by_print ON spans(print);
                    CREATE VIRTUAL TABLE words USING fts5(title, place, body, labels, variants, tokenize='porter unicode61 remove_diacritics 2'); COMMIT;""")
                db.execute("INSERT OR REPLACE INTO about VALUES ('made for', ?)", (stands_for,))
            db.execute("CREATE TABLE IF NOT EXISTS links (file INTEGER PRIMARY KEY, names TEXT)")  # came later: an index without it is still good
        return db

    # --- searching ---
    @property
    def ready(self) -> bool:
        """Whether everything has been read at least once."""
        try:
            with closing(self._open()) as db:
                return db.execute("SELECT 1 FROM about WHERE name='complete'").fetchone() is not None
        except sqlite3.Error:
            return False

    def vaults(self) -> list[str]:
        try:
            with closing(self._open()) as db:
                return [v for v, in db.execute("SELECT DISTINCT vault FROM files WHERE vault != ''")]
        except sqlite3.Error:
            return []

    @staticmethod
    def _has_links(db) -> bool:
        return db.execute("SELECT 1 FROM sqlite_master WHERE name = 'links'").fetchone() is not None  # not until the first look for changes after an update

    def mark(self) -> tuple:
        """Changes when what contents() gives does."""
        try:
            with closing(self._open()) as db:
                links = db.execute("SELECT count(*), max(file) FROM links").fetchone() if self._has_links(db) else ()
                return (*db.execute("SELECT count(*), max(id) FROM files").fetchone(), *links)
        except sqlite3.Error:
            return ()

    def contents(self) -> list[tuple[str, str, int, str]]:
        """(path, vault, passages, the names it links to, one a line) of every file an answer can come from."""
        try:
            with closing(self._open()) as db:
                names, joined = ("coalesce(names, '')", "LEFT JOIN links ON links.file = files.id") if self._has_links(db) else ("''", "")
                return db.execute(f"SELECT path, vault, n, {names} FROM files JOIN (SELECT file, count(*) AS n FROM spans GROUP BY file) AS s ON s.file = files.id "
                                  f"{joined} ORDER BY path").fetchall()
        except sqlite3.Error:
            return []

    def search(self, request: str, n: int = 8, kinds=KINDS, per_file: int = 3) -> list[Passage]:
        """The passages that best match a request, from the vault it names if it names one."""
        vault, words = subject_in(words_of(request), self.vaults())
        if not words:
            return self._any_of(vault, n) if vault else []
        try:
            with closing(self._open()) as db:
                found = self._ranked(db, words, vault, kinds)
                if not found and vault:
                    found = self._ranked(db, words, "", kinds)
        except sqlite3.Error as e:
            print(f"(your notes couldn't be searched: {e})")
            return []
        out, count, kept = [], {}, []
        for p in found:
            has = set(p.text.lower().split())
            if any(path != p.path and len(has & other) > 0.6 * min(len(has), len(other)) for path, other in kept):
                continue  # nearly the same words, from another copy or version of it
            kept.append((p.path, has))
            count[p.path] = count.get(p.path, 0) + 1
            if count[p.path] <= per_file:
                out.append(p)
            if len(out) == n:
                break
        return out

    @staticmethod
    def _ranked(db, words, vault, kinds) -> list[Passage]:
        found: dict[int, Passage] = {}
        quoted = [f'"{arabic_names.key(w)}"' for w in (x.replace('"', "") for x in words)]
        words = [arabic_names.key(w) for w in words]
        # Books are looked through apart, or their sheer length would crowd the notes out.
        groups = [g for g in ([k for k in kinds if k != "book"], [k for k in kinds if k == "book"]) if g]
        for joined in dict.fromkeys((" AND ".join(quoted), " OR ".join(quoted))):
            if len(found) >= 6:
                break
            for group in groups:
                rows = db.execute(
                    "SELECT words.rowid, bm25(words, 5.0, 3.0, 1.0) AS s, words.title, place, body, vault, kind, path FROM words "
                    "JOIN spans ON spans.id = words.rowid JOIN files ON files.id = spans.file "
                    f"WHERE words MATCH ? AND kind IN ({','.join('?' * len(group))}) {'AND vault = ?' if vault else ''} ORDER BY s LIMIT 80",
                    (joined, *group, *([vault] if vault else []))).fetchall()
                for i, s, title, place, body, v, kind, path in rows:
                    if i in found:
                        continue
                    everything = arabic_names.key(f"{title} {place} {body}")
                    had = sum(w[:max(4, len(w) - 3)] in everything for w in words) / len(words)
                    score = -s * WEIGHT[kind] * had ** 2 * (0.4 if _LISTS.match(title) else 0.9 if _COPY.search(title) else 1)
                    if len(words) > 1 and " ".join(words) in everything:
                        score *= 1.4
                    found[i] = Passage(body, title, place, v, kind, path, score, had)
        return sorted(found.values(), key=lambda p: -p.score)

    def _any_of(self, vault: str, n: int) -> list[Passage]:
        """A few passages from a whole subject, for "quiz me on chemistry"."""
        try:
            with closing(self._open()) as db:
                rows = []
                for group in (("note",), ("course", "own"), ("book",)):
                    rows += [r for r in db.execute(
                        "SELECT body, words.title, place, vault, kind, path FROM spans JOIN files ON files.id = spans.file JOIN words ON words.rowid = spans.id "
                        f"WHERE vault = ? AND kind IN ({','.join('?' * len(group))}) ORDER BY random() LIMIT 60", (vault, *group)) if not _LISTS.match(r[1])]
                    if len(rows) >= n:
                        break
                return [Passage(*r) for r in rows[:n]]
        except sqlite3.Error:
            return []

    # --- keeping up to date ---
    def _command(self):
        return [sys.executable, "-m", "jarvis.vault_index", str(self.path), self.me, *([f"{_OWN}{self.own}"] if self.own else []), *map(str, self.given)]

    def refresh(self, every: float = 300.0):
        """Look for new and changed notes in a process of its own, unless that was done `every` seconds ago."""
        with self._lock:
            if self._closed or not self.folders or time.time() - self._looked < every or (self._worker and self._worker.poll() is None):
                return
            self._looked = time.time()
            quiet = {"creationflags": 0x08000000 | 0x00000040} if sys.platform == "win32" else {}  # no window, only when the PC is idle
            try:
                self._worker = subprocess.Popen(
                    self._command(),
                    cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)
            except OSError as e:
                print(f"(your notes couldn't be read: {e})")

    def keep_fresh(self, hold=lambda: False, every: float = 1800.0):
        """Look now and every half an hour, except while hold() (a game)."""
        def run():
            while not self._closed:
                try:
                    if hold():
                        time.sleep(60)
                        continue
                    self.refresh(every=60)
                except Exception as e:  # his notes would never be read again until he is restarted
                    print(f"(your notes couldn't be read: {e.__class__.__name__}: {e})")
                time.sleep(every)
        threading.Thread(target=run, daemon=True).start()

    def update(self, tell=lambda *a: None, only_own: bool = False) -> dict:
        """Read everything new or changed, notes before books and PDFs. Takes minutes the first time, then seconds.
        only_own: just the vaults he has made, which is quick, for when he has only now written in one."""
        done = {"read": 0, "kept": 0, "gone": 0, "failed": 0}
        folders = [f for f in self.folders if not only_own or f == self.own]
        with closing(self._open(write=True)) as db:
            pdfs = can_read_pdfs()
            known = {p: (s, c) for p, s, c in db.execute("SELECT path, size, changed FROM files")}
            seen, todo = set(), []
            for folder in folders:
                copies, mine = _text_copies(folder), folder == self.own
                vaults = [(v, at, list(files_in(at, top=at != folder))) for v, at in vaults_in(folder)]
                # Whoever has something in a Work folder is a person, so "Ryan - ..." anywhere else is theirs too.
                others = {author_of(p.name) for _, at, files in vaults for p, _, _ in files
                          if WORK & {x.lower() for x in p.relative_to(at).parts[:-1]}} - {"", *(v for v, _, _ in vaults)}
                for vault, at, files in vaults:
                    for path, size, changed in files:
                        kind = kind_of(path.relative_to(at), self.me, others, mine)
                        copy = copies.get((vault.lower(), path.name.lower())) if path.suffix.lower() not in TEXT else None
                        if not kind or (path.suffix.lower() == PDF and not pdfs and not copy):
                            continue
                        seen.add(str(path))
                        if known.get(str(path)) == (size, changed):
                            done["kept"] += 1
                        else:
                            order = (path.suffix.lower() not in TEXT, KINDS.index(kind), size)
                            todo.append((order, path, size, changed, vault, kind, copy, mine))
            for _, path, size, changed, vault, kind, copy, mine in sorted(todo, key=lambda t: t[0]):
                try:
                    file_io.ready(copy or path, wait=0)  # background indexing never downloads a vault
                except OSError as e:
                    tell(path, file_io.message(e))
                    done["failed"] += 1
                    continue  # leave the existing index alone and try again next time
                if path.suffix.lower() == PDF and not copy:  # noted first: one that crashes the reader isn't tried again
                    self._put(db, path, size, changed, vault, kind, [])
                try:
                    author, parts = read(copy or path)
                    pieces = passages(parts) if not author or mine or is_me(author, self.me) else []
                    done["read"] += 1
                except Exception as e:  # damaged, locked, a password on it, or not what its name says
                    tell(path, repr(e))
                    done["failed"] += 1
                    if isinstance(e, PermissionError):
                        continue  # open in Word, say: next time
                    pieces = []
                self._put(db, path, size, changed, vault, kind, pieces)
            for gone in set(known) - seen:
                if any(f.is_dir() for f in (*folders, *([self.own] if self.own else [])) if Path(gone).is_relative_to(f)):  # not just a drive that is unplugged
                    self._drop(db, gone)
                    done["gone"] += 1
            self._link(db)
            if all(f.is_dir() for f in folders) and (folders == self.folders or not self.given):
                db.execute("INSERT OR REPLACE INTO about VALUES ('complete', ?)", (str(time.time()),))
        return done

    @staticmethod
    def _link(db):
        """Which notes link to which, for the star map: read once for each note, and again when it changes."""
        for i, path in db.execute("SELECT id, path FROM files WHERE path LIKE '%.md' AND id IN (SELECT file FROM spans) AND id NOT IN (SELECT file FROM links)").fetchall():
            try:
                text = Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue  # next time
            names = dict.fromkeys(re.split(r"[\\/]", n)[-1].strip().lower().removesuffix(".md") for n in _LINK.findall(text))
            db.execute("INSERT OR REPLACE INTO links VALUES (?, ?)", (i, "\n".join(n for n in names if n)))

    @staticmethod
    def _drop(db, path: str):
        for i, in db.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchall():
            db.execute("DELETE FROM words WHERE rowid IN (SELECT id FROM spans WHERE file = ?)", (i,))
            db.execute("DELETE FROM spans WHERE file = ?", (i,))
            db.execute("DELETE FROM links WHERE file = ?", (i,))
            db.execute("DELETE FROM files WHERE id = ?", (i,))

    def _put(self, db, path: Path, size: int, changed: float, vault: str, kind: str, pieces, *, keep_copies=False):
        title = re.sub(r"[_\s]+", " ", path.stem).strip()
        db.execute("BEGIN IMMEDIATE")
        try:
            self._drop(db, str(path))
            i = db.execute("INSERT INTO files (path, size, changed, vault, title, kind) VALUES (?,?,?,?,?,?)",
                           (str(path), size, changed, vault, title, kind)).lastrowid
            for place, text in pieces:
                mark = hashlib.sha1(re.sub(r"\W+", "", text.lower()).encode()).hexdigest()[:16]
                if not keep_copies and db.execute("SELECT 1 FROM spans WHERE print = ?", (mark,)).fetchone():
                    continue  # the same words in another copy
                at = db.execute("INSERT INTO spans (file, print) VALUES (?,?)", (i, mark)).lastrowid
                # Additional search terms only. Passages and titles always come back verbatim.
                db.execute("INSERT INTO words (rowid, title, place, body, labels, variants) VALUES (?,?,?,?,?,?)",
                           (at, title, place, text, arabic_names.variants(title + " " + place), arabic_names.variants(text)))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise


def _text_copies(folder: Path) -> dict[tuple[str, str], Path]:
    """Text already taken from teachers' files (scans read by OCR included): _Claude/Text Copies/<vault>/.../<file>.txt"""
    out = {}
    root = folder / "_Claude" / "Text Copies"
    for at, _, names in os.walk(root):
        inside = Path(at).relative_to(root).parts
        for name in names if inside else ():
            if name.lower().endswith(".txt"):
                out[(inside[0].lower(), name[:-4].lower())] = Path(at, name)
    return out


USUAL = Path.home() / "Vaults"
_OWN = "--own="


def own_folder(cfg) -> Path | None:
    """Where the vaults Jarvis makes for the user are kept: in his own folder, unless `vaults: build: folder:` says otherwise."""
    s = cfg.raw.get("vaults")
    b = (s.get("build") if isinstance(s, dict) else None) or {}
    return cfg.path(str(b.get("folder") or "./vaults")) if b.get("enabled", True) else None


def vaults_made(own: Path | None) -> list[Path]:
    """The vaults in there."""
    try:
        return sorted(p for p in own.iterdir() if (p / ".obsidian").is_dir() and not p.name.startswith((".", "_"))) if own else []
    except OSError:
        return []


def note_folders(cfg) -> list[Path]:
    """`vaults: folders:`, or the quiz's `notes_folder`, or a folder called Vaults in the user's home when neither is set."""
    s, q = cfg.raw.get("vaults"), cfg.raw.get("quiz")
    folders = (s.get("folders") if isinstance(s, dict) else None) or (q.get("notes_folder") if isinstance(q, dict) else None) or []
    if not folders and USUAL.is_dir():
        return [USUAL]
    return [cfg.path(str(f)) for f in ([folders] if isinstance(folders, str) else folders)]


def make_library(cfg) -> Library | None:
    """None if switched off, or without a folder of notes (see note_folders) and if he may not make vaults either."""
    s = cfg.raw.get("vaults")
    s = s if isinstance(s, dict) else {}
    folders, own = note_folders(cfg), own_folder(cfg)
    if not s.get("enabled", True) or not (folders or own):
        return None
    return Library(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_vaults.db", folders,
                   me=str(s.get("my_name") or cfg.raw.get("user_real_name") or ""), own=own)


if __name__ == "__main__":
    if len(sys.argv) > 3:
        lib = Library(Path(sys.argv[1]), [a for a in sys.argv[3:] if not a.startswith(_OWN)], me=sys.argv[2],
                      own=next((a.removeprefix(_OWN) for a in sys.argv[3:] if a.startswith(_OWN)), None))
    else:
        from .config import load_config

        lib = make_library(load_config())
    if lib is None:
        sys.exit("No notes folder is set: see `vaults:` in config.yaml.")
    began = time.time()
    print(lib.update(tell=lambda *a: print(*a)), f"in {time.time() - began:.1f} s")
