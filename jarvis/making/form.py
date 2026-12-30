"""A form the user has to fill in: where its blanks are, and a copy with the answers in them.

A PDF's own boxes, and in Word the lines of underscores, empty cells beside a question, tick boxes and "Name:" with nothing after it. Every
blank gets a number, which stands where it is: [[3]] in the words and a red 3 on a picture of a PDF's page, so whoever answers sees what each
one is for. The form itself is never changed. It is opened by a process of its own, as sources.py does and for the same reason.
"""
from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .. import file_io

PDF, WORD = ".pdf", ".docx"
MOST_PAGES, MOST_BLANKS = 30, 600
SECONDS = 180
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
_LINE = re.compile(r"_{3,}(?:[ \t]*_{3,})*|\.{5,}|…{2,}|(?<=\s)-{6,}")
_BOXES = "☐□❏❑▢"
_TICKED = "☒"


@dataclass
class Blank:
    n: int
    kind: str                                         # text, tick or choice
    name: str = ""                                    # what the file calls it
    options: list[str] = field(default_factory=list)  # for a choice
    most: int = 0                                     # letters that fit, 0 for any number
    now: str = ""                                     # what is in it already
    long: bool = False                                # a box for several lines
    page: int = 0
    near: str = ""                                    # in a PDF, the words it seems to belong to
    line: str = ""                                    # and all that stands on its line


@dataclass
class Form:
    path: Path
    blanks: list[Blank] = field(default_factory=list)
    text: str = ""
    pictures: list[Path] = field(default_factory=list)
    why: str = ""                                     # why it can't be filled in: "damaged", "none" (no blanks), "scan"


def _apart(job: dict, module="jarvis.making.form") -> dict:
    quiet = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        done = subprocess.run([sys.executable, "-m", module], input=json.dumps(job).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              cwd=Path(__file__).resolve().parent.parent.parent, timeout=SECONDS, **quiet).stdout
        result = json.loads(done.splitlines()[-1])
        if result.get("file_error") in file_io.MESSAGES:
            raise file_io.Problem(result["file_error"])
        return result
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return {}


def read(path: Path, scratch: Path) -> Form:
    """The form with its blanks numbered. scratch: a folder for the pictures of its pages."""
    scratch.mkdir(parents=True, exist_ok=True)
    got = _apart({"do": "read", "path": str(path), "scratch": str(scratch)})
    if not got:
        return Form(Path(path), why="damaged")
    return Form(Path(path), [Blank(**b) for b in got["blanks"]], got["text"], [Path(p) for p in got["pictures"]], got["why"])


def fill(path: Path, answers: dict[int, str], to: Path) -> bool:
    """A copy of the form at `to` with these in its blanks. A tick is "yes". True if it could be done."""
    # The parent owns the temporary file, even when a broken form times out in the worker.
    with file_io.temporary(Path(to)) as part:
        result = _apart({"do": "fill", "path": str(path), "answers": {str(n): a for n, a in answers.items()}, "to": str(part)})
        if not result.get("done") or not part.stat().st_size:
            return False
        file_io.publish(part, to)
        return True


# ---------- a PDF ----------
def _widgets(reader):
    """(number, page, the field, its box on the page, the state a button's box stands for) for every blank, in reading order. A question with
    several round buttons is one blank, and a field that shows in several places is too."""
    from pypdf.generic import NameObject

    seen, n = {}, 0
    for at, page in enumerate(reader.pages[:MOST_PAGES]):
        here = []
        for a in page.get("/Annots") or []:
            a = a.get_object()
            if a.get("/Subtype") != "/Widget" or int(a.get("/F", 0)) & 2:
                continue
            f = a
            while "/FT" not in f and "/Parent" in f:
                f = f["/Parent"].get_object()
            if "/FT" not in f:
                continue
            top = f if "/T" in f or "/Parent" not in f else f["/Parent"].get_object()
            here.append((a, top, f["/FT"], [float(x) for x in a["/Rect"]]))
        here.sort(key=lambda x: (-round(max(x[3][1], x[3][3]) / 8), min(x[3][0], x[3][2])))
        for a, f, kind, box in here:
            flags = int(f.get("/Ff", a.get("/Ff", 0)) or 0)
            if flags & 1 or kind == "/Sig" or kind == "/Btn" and flags & (1 << 16):  # read only, a signature, a push button
                continue
            on = ""
            if kind == "/Btn":
                on = next((str(k) for k in (a.get("/AP") or {}).get("/N", {}) if k != NameObject("/Off")), "/Yes")
            key = id(f) if f.indirect_reference is None else f.indirect_reference.idnum
            if key not in seen:
                n += 1
                seen[key] = n
            yield seen[key], at, page, f, a, kind, flags, box, on


def _round(kind: str, flags: int) -> bool:
    return kind == "/Btn" and bool(flags & (1 << 15))


def _beside(page, boxes: list[tuple], at: int, tick: bool) -> tuple[str, str]:
    """(the words a blank belongs to, all the words on its line), by where they are. A PDF doesn't say what is a label of what, so this errs towards too many."""
    l, b, r, t = boxes[at]
    others = [o for n, o in enumerate(boxes) if n != at and o != boxes[at]]
    level = [o for o in others if o[1] < t - 1 and o[3] > b + 1]
    under, over = [o[3] for o in others if o[3] <= b + 1 and o[2] > l], [o[1] for o in others if o[1] >= t - 1 and o[0] < r and o[2] > l]
    says = lambda x0, y0, x1, y1: re.sub(r"\s+", " ", page.get_text_bounded(left=x0, bottom=y0, right=x1, top=y1)).strip() if x1 > x0 and y1 > y0 else ""
    before = says(max([o[2] for o in level if o[2] <= l + 1], default=-9999), b - 3, l, t + 3)
    right = min([o[0] for o in level if o[0] >= r - 1], default=99999)
    low, line = max([b - 30, *under]), says(-9999, b - 3, 99999, t + 3)
    if tick:
        after = says(r, low, right, t + 3)
        first = min([l, *(o[0] for o in level)])
        return (after if after and not says(-9999, b - 3, first, t + 3) else f"{before} {after}").strip(), line
    return " ".join(x for x in (before, says(l, max(low, b - 14), r, b), says(l, t, r, min([t + 14, *over]))) if x), line


def _full_name(f) -> str:
    out = []
    while f is not None:
        if f.get("/T"):
            out.insert(0, str(f["/T"]))
        f = f["/Parent"].get_object() if "/Parent" in f else None
    return ".".join(out)


def _options(f) -> list[tuple[str, str]]:
    """(what is kept, what is shown) for a list to pick from."""
    out = []
    for o in f.get("/Opt") or []:
        o = o.get_object() if hasattr(o, "get_object") else o
        out.append((str(o[0]), str(o[1])) if isinstance(o, list) and len(o) > 1 else (str(o), str(o)))
    return out


def _read_pdf(path: Path, scratch: Path) -> dict:
    import pypdfium2 as pdfium
    from PIL import ImageDraw, ImageFont
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        return {"blanks": [], "text": "", "pictures": [], "why": "damaged"}
    blanks: dict[int, Blank] = {}
    marks: dict[int, list] = {}
    ons: dict[int, list] = {}
    for n, at, page, f, a, kind, flags, box, on in _widgets(reader):
        if n > MOST_BLANKS:
            break
        marks.setdefault(at, []).append((n, box, on))
        if on and on not in ons.setdefault(n, []):
            ons[n].append(on)
        if n in blanks:
            if blanks[n].kind == "choice" and kind == "/Btn" or len(ons.get(n, [])) > 1:  # boxes that share a name and mean different things are one question
                blanks[n].kind, blanks[n].options = "choice", [o[1:] for o in ons[n]]
                blanks[n].now = "" if (was := str(f.get("/V") or "")) == "/Off" else was.lstrip("/")
            continue
        now = f.get("/V", a.get("/V"))
        now = "" if now is None or str(now) == "/Off" else str(now)
        name = str(f.get("/TU") or _full_name(f))
        if kind == "/Btn":
            radio = _round(kind, flags)
            blanks[n] = Blank(n, "choice" if radio else "tick", name, [on[1:]] if radio else [], 0, now.lstrip("/") if radio else "yes" if now else "", False, at + 1)
        elif kind == "/Ch":
            blanks[n] = Blank(n, "choice" if not flags & (1 << 18) else "text", name, [s for _, s in _options(f)][:80], 0, now, False, at + 1)
        else:
            wide, tall = abs(box[2] - box[0]), abs(box[3] - box[1])
            long = bool(flags & (1 << 12)) and tall > 24
            room = int(wide / 5) * (int(tall / 13) if long else 1)  # about what can be read in the box
            blanks[n] = Blank(n, "text", name, [], min(room, int(f.get("/MaxLen", 0) or 0) or room), now, long, at + 1)
    words, pictures = [], []
    pdf = pdfium.PdfDocument(str(path))
    for at in range(min(len(pdf), MOST_PAGES)):
        page = pdf[at]
        said = page.get_textpage()
        words.append(f"[page {at + 1}]\n" + said.get_text_bounded().replace("\r\n", "\n"))
        if at in marks:
            boxes = [(min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])) for _, b, _ in marks[at]]
            for i, (n, _, _) in enumerate(marks[at]):
                near, line = _beside(said, boxes, i, blanks[n].kind != "text")
                blanks[n].near, blanks[n].line = f"{blanks[n].near} {near}".strip()[:600], f"{blanks[n].line} {line}".strip()[:600]
        said.close()
        if at in marks:
            w, h = page.get_size()
            scale = min(2.0, 1600 / max(w, h, 1))
            im = page.render(scale=scale).to_pil().convert("RGB")
            draw, font = ImageDraw.Draw(im), ImageFont.load_default(max(11, int(9 * scale)))
            x0, y0, _, _ = [float(v) for v in reader.pages[at].cropbox]
            for n, box, on in marks[at]:
                on = on if blanks[n].kind == "choice" else ""
                l, r = sorted((box[0] - x0, box[2] - x0))
                b, t = sorted((box[1] - y0, box[3] - y0))
                corners = [int(l * scale), int((h - t) * scale), int(r * scale), int((h - b) * scale)]
                draw.rectangle(corners, outline=(220, 0, 0), width=1)
                draw.text((corners[0] + 2, corners[1] - (font.size + 2 if on else -1)), f"{n}{':' + on[1:] if on else ''}", fill=(220, 0, 0), font=font)
            pictures.append(scratch / f"form page {at + 1}.jpg")
            im.save(pictures[-1], "JPEG", quality=85)
        page.close()
    pdf.close()
    text = "\n\n".join(words)
    why = "" if blanks else "scan" if len(re.sub(r"\W|page", "", text)) < 40 else "none"
    return {"blanks": [asdict(b) for b in blanks.values()], "text": text, "pictures": [str(p) for p in pictures], "why": why}


def _fill_pdf(path: Path, answers: dict[int, str], to: Path):
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, TextStringObject

    writer = PdfWriter(clone_from=str(path))
    found = list(_widgets(writer))
    means: dict[int, set] = {}
    for n, *_, on in found:
        means.setdefault(n, set()).add(on)
    for n, _, page, f, a, kind, flags, _, on in found:
        if n not in answers:
            continue
        said = answers[n]
        if kind == "/Btn":
            one_of = _round(kind, flags) or len(means[n] - {""}) > 1
            state = NameObject(on if (said == on[1:] if one_of else said == "yes") else "/Off")
            a[NameObject("/AS")] = state
            if state != "/Off" or not one_of:
                f[NameObject("/V")] = state
            continue
        kept = next((k for k, s in _options(f) if s == said), said) if kind == "/Ch" else said
        try:
            writer.update_page_form_field_values(page, {_full_name(f): kept}, auto_regenerate=None)
        except Exception as e:  # what it looks like is then left to the program that shows it
            print(f"[form] {e.__class__.__name__}: {e}", file=sys.stderr)
        f[NameObject("/V")] = TextStringObject(kept)
    writer.set_need_appearances_writer(True)
    with open(to, "wb") as out:
        writer.write(out)


# ---------- Word ----------
def _q(t: str) -> str:
    return f"{{{_W}}}{t}"


def _said(el) -> str:
    return "".join(t.text or "" for t in el.iter(_q("t")))


def _own(p) -> list:
    """The words of a paragraph that are its own, not those of a text box in it."""
    return [t for t in p.iter(_q("t")) if next(a for a in t.iterancestors(_q("p"))) is p]


def _put(p, a: int, b: int, text: str):
    """Letters a to b of a paragraph become this, in the look of the first of them."""
    at, first = 0, True
    for t in _own(p):
        said = t.text or ""
        start, end, at = at, at + len(said), at + len(said)
        if end <= a and not (end == a == b) or start >= b and not first:
            continue
        x, y = max(a - start, 0), min(b - start, len(said))
        t.text = said[:x] + (text if first else "") + said[max(x, y):]
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        first = False
        if end >= b:
            break


def _add(p, text: str):
    """These words at the end of a paragraph, or in an empty one, in its own look but not bold."""
    from lxml import etree

    runs = p.findall(_q("r"))
    r = etree.SubElement(p, _q("r"))
    like = runs[-1].find(_q("rPr")) if runs else None
    if like is None and p.find(_q("pPr")) is not None:
        like = p.find(_q("pPr")).find(_q("rPr"))
    if like is not None:
        like = copy.deepcopy(like)
        like.tag = _q("rPr")
        for x in [*like.findall(_q("b")), *like.findall(_q("bCs"))]:
            like.remove(x)
        r.append(like)
    for i, line in enumerate(text.split("\n")):
        if i:
            etree.SubElement(r, _q("br"))
        t = etree.SubElement(r, _q("t"))
        t.text = line
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _walk(root):
    """(Blank, how to fill it) for each blank in reading order, and the form's words with their numbers in them."""
    out, text, n = [], [], 0

    def blank(kind, do, **k):
        nonlocal n
        n += 1
        out.append((Blank(n, kind, **k), do))
        return f"[[{n}]]"

    def control(sdt) -> str | None:
        """One of Word's own boxes. None if it isn't one to fill in."""
        pr = sdt.find(_q("sdtPr"))
        box = pr.find(f"{{{_W14}}}checkbox") if pr is not None else None
        inside = sdt.find(_q("sdtContent"))
        if pr is None or inside is None:
            return None
        name = next((pr.find(_q(k)).get(_q("val")) or "" for k in ("alias", "tag") if pr.find(_q(k)) is not None), "")
        if box is not None:
            state = box.find(f"{{{_W14}}}checked")
            on = box.find(f"{{{_W14}}}checkedState")

            def tick(said):
                if said == "yes":
                    if state is not None:
                        state.set(f"{{{_W14}}}val", "1")
                    for t in inside.iter(_q("t")):
                        t.text = chr(int(on.get(f"{{{_W14}}}val"), 16)) if on is not None else _TICKED
            return blank("tick", tick, name=name, now="yes" if state is not None and state.get(f"{{{_W14}}}val") in ("1", "true") else "")
        if pr.find(_q("showingPlcHdr")) is None or not list(inside.iter(_q("t"))):
            return None
        pick = next((x for x in (pr.find(_q("dropDownList")), pr.find(_q("comboBox"))) if x is not None), None)
        options = [i.get(_q("displayText")) or i.get(_q("value")) or "" for i in pick.findall(_q("listItem")) if i.get(_q("value"))] if pick is not None else []

        def write(said):
            pr.remove(pr.find(_q("showingPlcHdr")))
            ts = list(inside.iter(_q("t")))
            for t in ts:
                r = t.getparent()
                if r.find(_q("rPr")) is not None and r.find(_q("rPr")).find(_q("rStyle")) is not None:
                    r.find(_q("rPr")).remove(r.find(_q("rPr")).find(_q("rStyle")))
                t.text = said if t is ts[0] else ""
        return blank("choice" if options and pr.find(_q("dropDownList")) is not None else "text", write, name=name or _said(inside)[:80], options=options)

    def old_boxes(p, said: str) -> str:
        """The boxes of old forms (FORMTEXT, FORMCHECKBOX)."""
        for data in p.iter(_q("ffData")):
            tick = data.find(_q("checkBox"))
            if tick is not None:
                def on(ans, tick=tick):
                    from lxml import etree
                    if ans == "yes":
                        x = tick.find(_q("checked"))
                        (x if x is not None else etree.SubElement(tick, _q("checked"))).set(_q("val"), "1")
                said += blank("tick", on)
            elif data.find(_q("textInput")) is not None:
                run = next(data.iterancestors(_q("r")))

                def write(ans, run=run):
                    after, inside, ts = run.getnext(), False, []
                    while after is not None:
                        c = after.find(_q("fldChar"))
                        if c is not None and c.get(_q("fldCharType")) == "separate":
                            inside = True
                        elif c is not None and c.get(_q("fldCharType")) == "end":
                            break
                        elif inside:
                            ts += after.findall(_q("t"))
                        after = after.getnext()
                    for t in ts:
                        t.text = ans if t is ts[0] else ""
                said += blank("text", write)
        return said

    def paragraph(p, cell=False) -> str:
        own = _own(p)
        said = "".join(t.text or "" for t in own)
        for sdt in p.iter(_q("sdt")):
            marked = control(sdt)
            if marked:
                inner = _said(sdt)
                said = said.replace(inner, marked, 1) if inner.strip() and inner in said else said + " " + marked
        said = old_boxes(p, said)
        spots = [(m.start(), m.end(), "text") for m in _LINE.finditer("".join(t.text or "" for t in own))]
        plain_ = "".join(t.text or "" for t in own)
        if not list(p.iter(_q("sdt"))):
            spots += [(i, i + 1, "tick") for i, c in enumerate(plain_) if c in _BOXES]
        spots.sort()
        if spots and said == plain_:
            shift = {"by": 0}
            marked, last = "", 0
            for a, b, kind in spots:
                def write(ans, a=a, b=b, kind=kind):
                    if kind == "tick" and ans != "yes":
                        return
                    new = _TICKED if kind == "tick" else f" {ans} " if a and plain_[a - 1] not in " \t" else f"{ans} " if b < len(plain_) else ans
                    _put(p, a + shift["by"], b + shift["by"], new)
                    shift["by"] += len(new) - (b - a)
                marked += plain_[last:a] + blank(kind, write, long=kind == "text" and not plain_[:a].strip() and b >= len(plain_.rstrip()))
                last = b
            said = marked + plain_[last:]
        elif not spots and said == plain_ and re.search(r"[:：؟?]\s*$", plain_) and len(plain_) < 200 and not cell:
            said += f" {blank('text', lambda ans: _add(p, ('' if plain_.endswith(' ') else ' ') + ans), long=False)}"
        return said

    def go(parent):
        lines_before = None  # the blank that underscores on lines of their own belong to
        for el in parent:
            if el.tag == _q("p"):
                own = "".join(t.text or "" for t in _own(el))
                if own.strip() and not _LINE.sub("", own).strip() and lines_before is not None:  # one answer, several lines
                    more, (b, do) = el, lines_before

                    def both(ans, do=do, more=more):
                        do(ans)
                        more.getparent().remove(more)
                    lines_before = (b, both)
                    out[b.n - 1] = lines_before
                    b.long = True
                    continue
                before = len(out)
                text.append(paragraph(el))
                bare = own.strip() and not _LINE.sub("", own).strip()
                lines_before = out[-1] if bare and len(out) == before + 1 else None
                if bare and before and len(out) == before + 1 and re.search(r"\[\[\d+\]\]$", text[-2] if len(text) > 1 else "") and out[before - 1][0].n == before and re.search(r"[:：?؟] \[\[", text[-2]):
                    # "Why do you want to join?" and lines under it: the lines are its blank
                    out.pop(before - 1)
                    last = out[-1]
                    n_ = before
                    last[0].n = n_
                    text[-2] = re.sub(r" \[\[\d+\]\]$", "", text[-2])
                    text[-1] = f"[[{n_}]]"
                    count_from(n_)
            elif el.tag == _q("tbl"):
                lines_before = None
                table(el)
            elif el.tag == _q("sdt") and el.find(_q("sdtContent")) is not None:
                inside = el.find(_q("sdtContent"))
                marked = control(el) if inside.find(_q("p")) is not None and len(inside) == 1 else None
                if marked:
                    text.append(marked)
                else:
                    go(inside)

    def count_from(x):
        nonlocal n
        n = x

    def table(tbl):
        rows = [r.findall(_q("tc")) for r in tbl.iter(_q("tr")) if next(r.iterancestors(_q("tbl"))) is tbl]
        heads = [_said(c).strip() for c in rows[0]] if rows else []
        for y, cells in enumerate(rows):
            shown = []
            for x, c in enumerate(cells):
                said = _said(c).strip()
                if said or list(c.iter(_q("sdt"))) or list(c.iter(_q("ffData"))) or c.find(f".//{_q('drawing')}") is not None:
                    if c.find(_q("tbl")) is not None:
                        go(c)
                        continue
                    shown.append(" / ".join(x for x in (paragraph(p, True) for p in c.findall(_q("p"))) if x.strip()))
                    continue
                left, over = any(_said(o).strip() for o in cells[:x]), y > 0 and x < len(heads) and heads[x]
                p = c.find(_q("p"))
                shown.append(blank("text", lambda ans, p=p: _add(p, ans), name=over or "") if p is not None and (left or over) else "")
            text.append(" | ".join(shown))

    go(root)
    return out, "\n".join(text)


def _open_word(path: Path):
    import docx

    return docx.Document(str(path))


def _read_word(path: Path) -> dict:
    blanks, text = _walk(_open_word(path).element.body)
    return {"blanks": [asdict(b) for b, _ in blanks][:MOST_BLANKS], "text": text, "pictures": [], "why": "" if blanks else "none"}


def _fill_word(path: Path, answers: dict[int, str], to: Path):
    d = _open_word(path)
    blanks, _ = _walk(d.element.body)
    for b, do in blanks:
        if answers.get(b.n):
            do(answers[b.n])
    d.save(str(to))


def _main():
    job = json.loads(sys.stdin.buffer.read())
    path, pdf = Path(job["path"]), job["path"].lower().endswith(PDF)
    try:
        file_io.ready(path)
        if job["do"] == "read":
            got = _read_pdf(path, Path(job["scratch"])) if pdf else _read_word(path)
        else:
            (_fill_pdf if pdf else _fill_word)(path, {int(n): a for n, a in job["answers"].items()}, Path(job["to"]))
            got = {"done": True}
    except Exception as e:
        got = {"file_error": file_io.reason(e)} if file_io.reason(e) else {}
    sys.stdout.buffer.write(json.dumps(got).encode() + b"\n")


if __name__ == "__main__":
    _main()
