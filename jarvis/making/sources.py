"""What the user gives him to work from: Word, PowerPoint, Excel, CSV, PDF, text and Markdown as text, tables included, and photos and scans as
pictures for the model to read.

Files are read by a process of its own, as a damaged one can take its reader with it, and nothing in them runs: they are only text here.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import islice
from pathlib import Path
from xml.etree import ElementTree

from .. import file_io
from ..vault_index import MAX_DOCUMENT, PDF, SLIDES, TEXT, WORD

SHEETS, PHOTOS = {".xlsx", ".xlsm"}, {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
KINDS = TEXT | SHEETS | PHOTOS | {WORD, SLIDES, PDF, ".csv", ".tsv"}
MOST_LETTERS = 600_000  # of one file
MOST_ROWS = 20_000
SCAN_PAGES = 20         # of one scanned PDF
FEW_LETTERS = 40        # a page of a scan has no more than this
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
WHY = {"damaged": "it's damaged or locked with a password", "empty": "there's nothing in it", "kind": "it's not a kind of file I can read",
       "big": "it's too big", "gone": "it isn't there any more", "photo": "this computer can't open that kind of photo"}

WHY.update({code: line.rstrip(".") for code, line in file_io.MESSAGES.items()})


@dataclass
class Source:
    path: Path
    parts: list[tuple[str, str]] = field(default_factory=list)  # (place, text): "page 3", "slide 2", a sheet's name
    pictures: list[Path] = field(default_factory=list)          # JPEGs to be looked at, for a photo or a scan
    why: str = ""                                               # why it couldn't be read, or ""
    cut: str = ""                                               # what of it was left out, or ""

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def text(self) -> str:
        return "\n\n".join(f"[{place}]\n{text}" if place else text for place, text in self.parts)


def in_folders(paths, most: int = 400) -> tuple[list[Path], list[str]]:
    """The files in what was given that he can read, in the order a person would list them, and the names of the others."""
    out, others = [], []
    key = lambda p: [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", str(p).lower()) if x]
    for given in map(Path, paths):
        inside = sorted((p for p in given.rglob("*") if p.is_file() and not any(x.startswith((".", "~$", "_Files to add")) for x in p.relative_to(given).parts)), key=key) if given.is_dir() else [given]
        for p in inside:
            if p.suffix.lower() in KINDS:
                out.append(p)
            elif p.name.lower() not in ("thumbs.db", "desktop.ini"):
                others.append(p.name)
            if len(out) > most:
                return out, others
    return list(dict.fromkeys(out)), others


# ---------- by a process of its own ----------
def read(paths, scratch: Path, run=subprocess.run, *, all_pages=False, readings=False, all_scans=False) -> list[Source]:
    """Each file, in this order. scratch: a folder for the pictures of scans and photos."""
    got, left = {}, [str(p) for p in paths]
    scratch.mkdir(parents=True, exist_ok=True)
    quiet = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    flags = [name for name, on in (("pages", all_pages), ("readings", readings), ("scans", all_scans)) if on]
    while left:
        try:
            done = run([sys.executable, "-m", "jarvis.making.sources", str(scratch), *flags], input=json.dumps(left).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       cwd=Path(__file__).resolve().parent.parent.parent, timeout=900 if all_scans else min(900, 60 + 20 * len(left)), **quiet).stdout
        except subprocess.TimeoutExpired as e:
            done = e.stdout or b""
        for line in done.splitlines():
            try:
                one = json.loads(line)
                got[one["path"]] = Source(Path(one["path"]), [tuple(p) for p in one["parts"]], [Path(p) for p in one["pictures"]], one["why"], one["cut"])
            except (ValueError, KeyError, TypeError):  # cut off
                pass
        left = [p for p in left if p not in got]
        if left:  # it died on this one, or never finished it
            got[left[0]] = Source(Path(left.pop(0)), why="damaged")
    return [got[str(p)] for p in paths]


def _reader(scratch: Path):
    out = sys.stdout.buffer
    for n, name in enumerate(json.loads(sys.stdin.buffer.read())):
        s = one(Path(name), scratch, n, all_pages="pages" in sys.argv[2:], readings="readings" in sys.argv[2:], all_scans="scans" in sys.argv[2:])
        out.write(json.dumps({"path": name, "parts": s.parts, "pictures": [str(p) for p in s.pictures], "why": s.why, "cut": s.cut}).encode() + b"\n")
        out.flush()


def one(path: Path, scratch: Path | None, n: int = 0, *, all_pages=False, readings=False, all_scans=False) -> Source:
    s, ext = Source(path), path.suffix.lower()
    try:
        if not file_io.ready(path).is_file():
            s.why = "gone"
        elif path.stat().st_size > MAX_DOCUMENT:
            s.why = "big"
        elif ext in PHOTOS and scratch is not None:
            s.pictures = [_photo(path, scratch / f"{n} photo.jpg")]
        elif ext == PDF:
            _pdf(s, scratch, n, all_pages, all_scans=all_scans)
        elif ext == WORD:
            s.parts = _word(path)
        elif ext == SLIDES:
            s.parts = _slides(path)
        elif ext in SHEETS:
            _workbook(s, readings)
        elif ext in (".csv", ".tsv"):
            text = _plain(path)
            s.parts = [("", (_readings if readings else _table)(list(islice(csv.reader(io.StringIO(text), delimiter="\t" if ext == ".tsv" else delimiter(text)), MOST_ROWS))))]
        elif ext in TEXT:
            s.parts = [("", _plain(path))]
        else:
            s.why = "kind"
    except _CantOpen:
        s.why = "photo"
    except Exception as e:
        s.why = file_io.reason(e) or "damaged"
    s.parts = [(place, text) for place, text in s.parts if text.strip()]
    left = MOST_LETTERS
    for i, (place, text) in enumerate(s.parts):
        if len(text) > left:
            s.parts, s.cut = [*s.parts[:i], (place, text[:left])], s.cut or "only the first part of it was read, as it is very long"
            break
        left -= len(text)
    if not s.why and not s.parts and not s.pictures:
        s.why = "empty"
    return s


class _CantOpen(Exception):
    pass


def _photo(path: Path, to: Path) -> Path:
    from ..file_work import CantDo, picture

    try:
        im = picture(path)
    except CantDo as e:
        raise _CantOpen(str(e)) from e
    im = im.convert("RGB")
    im.thumbnail((1800, 1800))
    im.save(to, "JPEG", quality=88)
    return to


def _pdf(s: Source, scratch: Path | None, n: int, all_pages=False, *, data=None, all_scans=False):
    from ..pdf_text import page_text
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(s.path if data is None else data)
    try:
        # For a translated copy we need the original layout of every page, even those with selectable text.
        if all_pages and len(pdf) > 100:
            s.why = "big"
            return
        blank = []
        for i in range(min(len(pdf), 600)):
            page = pdf[i]
            words = page.get_textpage()
            text = page_text(page, words)
            words.close()
            page.close()
            s.parts.append((f"page {i + 1}", text))
            if all_pages or len(re.sub(r"\W", "", text)) < FEW_LETTERS:
                blank.append(i)
        if len(pdf) > 600:
            s.cut = "only its first 600 pages were read"
        if scratch is None:  # A text index never renders scans.
            return
        for i in (blank if all_pages or all_scans else blank[:SCAN_PAGES]):  # a scan, or a page that is all picture
            page = pdf[i]
            w, h = page.get_size()
            to = scratch / f"{n} page {i + 1}.jpg"
            page.render(scale=min(2.2, 1700 / max(w, h, 1))).to_pil().convert("RGB").save(to, "JPEG", quality=85)
            page.close()
            s.pictures.append(to)
        if not (all_pages or all_scans) and len(blank) > SCAN_PAGES:
            s.cut = f"it is a scan, and only {SCAN_PAGES} of its {len(blank)} pages were looked at"
    finally:
        pdf.close()


def _plain(path: Path) -> str:
    return decode(path.read_bytes())


def decode(data: bytes) -> str:
    for code in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return data.decode(code)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def delimiter(text: str) -> str:
    first = text[:4000].split("\n", 1)[0]
    return max(",;\t|", key=first.count) if any(c in first for c in ",;\t|") else ","


def _readings(rows):
    """Lossless cell boundaries for numerical work. No guessing at multiline cells."""
    if any(any(ch in cell for ch in "\r\n\t") for row in rows for cell in row):
        raise ValueError("multiline cell")
    return "\n".join("\t".join(row) for row in rows)


def _table(rows) -> str:
    """Rows as lines of cells, with the empty ones at the end left off."""
    out = []
    for r in rows:
        cells = [re.sub(r"\s+", " ", str(c)).strip().replace("|", "/") for c in r]
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            out.append(" | ".join(cells))
    return "\n".join(out)


def _word(path: Path) -> list[tuple[str, str]]:
    """Its text in order, headings and lists marked, tables as rows."""
    from ..vault_index import word_part

    with zipfile.ZipFile(path) as z:
        body = ElementTree.fromstring(z.read(word_part(z))).find(f"{_W}body")
    said = lambda p: "".join(t.text or "" if t.tag == f"{_W}t" else "\t" if t.tag == f"{_W}tab" else "\n" if t.tag in (f"{_W}br", f"{_W}cr") else "" for t in p.iter()).strip()
    out = []

    def go(parent):
        for e in parent:
            if e.tag == f"{_W}p":
                text = said(e)
                pr = e.find(f"{_W}pPr")
                style = pr.find(f"{_W}pStyle") if pr is not None else None
                name = (style.get(f"{_W}val") or "") if style is not None else ""
                if text:
                    m = re.fullmatch(r"Heading ?(\d)", name, re.I)
                    out.append(f"{'#' * (int(m[1]) + 1)} {text}" if m else f"# {text}" if name == "Title" else f"- {text}" if pr is not None and pr.find(f"{_W}numPr") is not None else text)
            elif e.tag == f"{_W}tbl":
                out.append(_table([[" ".join(filter(None, (said(p) for p in c.iter(f"{_W}p")))) for c in r.findall(f"{_W}tc")] for r in e.iter(f"{_W}tr")]))
            elif e.tag in (f"{_W}sdt", f"{_W}sdtContent", f"{_W}ins", f"{_W}smartTag"):
                go(e)
    if body is not None:
        go(body)
    return [("", "\n".join(out))]


def _slide_words(p, numbers=()) -> str:
    return "".join(t.text or "" for t in p.iter(f"{_A}t") if t not in numbers).strip()


def slide_text(root) -> list[str]:
    """Slide text in shapes, groups and tables, without the automatic slide number or notes."""
    said = []
    inside = {p for t in root.iter(f"{_A}tbl") for p in t.iter(f"{_A}p")}
    numbers = {t for f in root.iter(f"{_A}fld") if f.get("type") == "slidenum" for t in f.iter(f"{_A}t")}
    words = lambda p: _slide_words(p, numbers)
    for e in root.iter():
        if e.tag == f"{_A}tbl":
            said.append(_table([[" ".join(filter(None, map(words, c.iter(f"{_A}p")))) for c in r.findall(f"{_A}tc")] for r in e.iter(f"{_A}tr")]))
        elif e.tag == f"{_A}p" and e not in inside and words(e):
            said.append(words(e))
    return said


def _slides(path: Path) -> list[tuple[str, str]]:
    """What each slide says, its tables and its notes."""
    out = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        order = sorted((int(m[1]), n) for n in names if (m := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", n)))
        for i, name in order:
            root = ElementTree.fromstring(z.read(name))
            said = slide_text(root)
            rels = f"ppt/slides/_rels/slide{i}.xml.rels"
            note = re.search(r'notesSlides/(notesSlide\d+\.xml)"', z.read(rels).decode("utf-8", "replace")) if rels in names else None
            if note and f"ppt/notesSlides/{note[1]}" in names:
                notes = [_slide_words(p) for p in ElementTree.fromstring(z.read(f"ppt/notesSlides/{note[1]}")).iter(f"{_A}p")]
                notes = " ".join(t for t in notes if t and not t.isdigit())
                said += [f"Speaker's notes: {notes}"] if notes else []
            out.append((f"slide {i}", "\n".join(said)))
    return out


def _workbook(s: Source, readings=False):
    for name, rows in workbook_rows(s.path, readings):
        if len(rows) >= MOST_ROWS:
            s.cut = f"only its first {MOST_ROWS} rows were read"
        s.parts.append((name, (_readings if readings else _table)(rows)))


def workbook_rows(path, readings=False):
    """Visible sheets in order. Keep cell boundaries and row positions for work with the raw values."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        xml = lambda n: ElementTree.fromstring(z.read(n))
        shared = ["".join(t.text or "" for t in i.iter(f"{_S}t")) for i in xml("xl/sharedStrings.xml").iter(f"{_S}si")] if "xl/sharedStrings.xml" in names else []
        dates, book = _date_styles(xml("xl/styles.xml")) if "xl/styles.xml" in names else set(), xml("xl/workbook.xml")
        from .formulas import EPOCH

        early = (book.find(f"{_S}workbookPr") is not None and book.find(f"{_S}workbookPr").get("date1904") in ("1", "true")) * 1462
        rels = {r.get("Id"): r.get("Target") for r in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        for sheet in book.iter(f"{_S}sheet"):
            target = str(rels.get(sheet.get(rid)) or "")
            target = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            if target not in names or sheet.get("state") in ("hidden", "veryHidden"):
                continue
            rows = []
            for row in xml(target).iter(f"{_S}row"):
                if readings:
                    gap = int(row.get("r", len(rows)+1))-1-len(rows)
                    if gap < 0 or gap >= MOST_ROWS:
                        raise ValueError("row out of range")
                    rows.extend([[]] * gap)
                cells = []
                for c in row.findall(f"{_S}c"):
                    at = re.match(r"[A-Z]+", c.get("r") or "")
                    if at:
                        col = 0
                        for ch in at[0]:
                            col = col * 26 + ord(ch) - 64
                        if readings and (col <= len(cells) or col > 400):
                            raise ValueError("column out of range")
                        cells += [""] * (min(col, 400) - 1 - len(cells))
                    v, kind = c.find(f"{_S}v"), c.get("t")
                    said = "".join(t.text or "" for t in c.iter(f"{_S}t")) if kind == "inlineStr" else (v.text or "") if v is not None else ""
                    if readings and c.find(f"{_S}f") is not None:
                        raise ValueError("give raw readings, not cached formula results")
                    if kind == "s" and said.isdigit() and int(said) < len(shared):
                        said = shared[int(said)]
                    elif kind == "b":
                        said = "TRUE" if said == "1" else "FALSE"
                    elif kind in (None, "n") and said:
                        x = float(said)
                        if int(c.get("s") or 0) in dates and 1 <= x < 2958466:
                            on = EPOCH + timedelta(days=int(x) + early)
                            hours = round((x % 1) * 1440)
                            said = on.isoformat() + (f" {hours // 60:02d}:{hours % 60:02d}" if 0 < hours < 1440 else "")
                        else:
                            said = said if readings else f"{x:.12g}"
                    cells.append(said)
                rows.append(cells)
                if len(rows) >= MOST_ROWS:
                    break
            yield f"sheet {sheet.get('name')}", rows


def _date_styles(styles) -> set[int]:
    """The numbers of the cell styles that show a date."""
    own = {int(f.get("numFmtId")): re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", f.get("formatCode") or "") for f in styles.iter(f"{_S}numFmt")}
    is_date = lambda n: 14 <= n <= 22 or 45 <= n <= 47 or bool(re.search(r"[dy]", own.get(n, ""), re.I))
    kept = styles.find(f"{_S}cellXfs")
    return {i for i, x in enumerate(kept if kept is not None else []) if is_date(int(x.get("numFmtId") or 0))}


if __name__ == "__main__":
    _reader(Path(sys.argv[1]))
