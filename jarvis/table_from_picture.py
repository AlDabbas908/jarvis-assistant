"""“Put this table in Excel.” No planner, uploads, clipboard, automatic opening or saving over a file."""
from __future__ import annotations

import io
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .request_words import after_preface
from . import file_io
from . import downloads_fs as fs, screenshot_reader, table_reader
from .actions.pc import ActionError
from .actions.runner import tidy
from .conversation import unkept
from .file_work import PICTURES, picture
from .files import _NTH, _PICK
from .mac import IS_MAC
from .making.sheet import from_picture
from .making.write import free
from .personality import normalize
from .table_layout import combine
from .table_values import typed

_SOURCE = r"(?:from|in|on|of) (?:(?:a|an|this|these|the|that|my|selected|open) )*(?:photos?|pictures?|images?|screenshots?|pdf|screen)"
_CELL = r"(?:(?:starting )?(?:at|in|from) (?:the |my )?(?:active cell|current cell|selected cell|cell i(?:'m| am) on))"
_REQUEST = re.compile(
    rf"(?:put|make|turn|convert|copy|import|save|move|export) (?:me )?(?:the |this |that )?table"
    rf"(?: {_SOURCE})? (?:(?:in|into|to|as|on) )?(?:a |an |the |my |this )?(?:(?:open|current|new) )?"
    rf"(?:excel(?: (?:sheet|file|spreadsheet|workbook))?|spreadsheet|workbook|csv(?: file)?|sheet|{_CELL}(?: in excel)?)"
    rf"(?: {_SOURCE})?(?: {_CELL})?")
_HERE = "Ask me at the computer with the picture, PDF or table in front of you."


def request(text):
    if "table" not in text.lower():
        return None
    said = normalize(tidy(after_preface(text)).replace("’", "'"))
    if not _REQUEST.fullmatch(said):
        return None
    source = "screen" if "screen" in said.split() else "pdf" if "pdf" in said.split() else "photo" if re.search(_SOURCE, said) else ""
    current = re.search(r"\b(?:open|current|this) (?:excel|sheet|workbook|spreadsheet)|\bcell\b", said)
    return source, "open" if current else "csv" if "csv" in said else "xlsx"


class PictureTables:
    def __init__(self, brain, folder):
        self.brain, self.folder = brain, folder
        self.picture = table_reader.picture

    def _allowed(self, speaker, mark):
        b = self.brain
        if not speaker:
            return b.spreadsheet.here()
        return (b.away_speaker is speaker and getattr(speaker, "page_mark", "") == mark and b.photos and b.photos.there()
                and not (b.actions._locked() or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in
                         or b.actions.last_moment.source == "computer"))

    def handle(self, text):
        b = self.brain
        wanted = request(text)
        if not wanted or b.quizzing() or b.noting() or b.dictation and b.dictation.on or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        source, target = wanted
        runner = b.actions
        runner.moved_on()
        runner.trace, runner.heard, runner.changing = [], text, None
        speaker = b.away_speaker
        mark = getattr(speaker, "page_mark", "")
        if not self._allowed(speaker, mark) or speaker and (target == "open" or source in ("pdf", "screen")):
            return _HERE
        try:
            grids = combine(self._read(text, source))
        except ActionError as e:
            return str(e)
        except Exception:
            return "I couldn't read that here. Try a clearer picture or an unlocked PDF, and check the local text reader."
        if not grids:
            return "I couldn't find a table there."

        def use(grid):
            if not self._allowed(speaker, mark):
                return _HERE
            table = typed(grid.rows, grid.rtl)
            if target == "open":
                return self._open(table)
            return self._save(table, target)

        if len(grids) == 1:
            return use(grids[0])

        def pick(reply):
            said = normalize(tidy(reply)).replace("table ", "number ").removesuffix(" table")
            if match := _PICK.fullmatch(said):
                i = _NTH[match["nth"]]
            elif said.isdecimal() and len(said) < 5 and int(said):
                i = int(said) - 1
            else:
                return None
            if isinstance(i, int) and i < len(grids):
                return lambda: use(grids[i])

        choices = ", ".join(f"{i} on page {g.page} ({len(g.rows)} by {len(g.rows[0])})" for i, g in enumerate(grids[:8], 1))
        question = runner._ask(f"I found {len(grids)} tables, in order from top left. {choices}. Which table number?", lambda: "", themselves=True)
        runner.pending.answer, runner.pending.needs = pick, True
        return question

    def _read(self, text, source):
        b = self.brain
        if b.away_speaker:
            if not b.photos.new or b.photos.live:
                raise ActionError("Include a still photo of the table with your request.")
            with b.photos.shots() as paths:
                pages = [self.picture(path.read_bytes()) for path in paths]
            b.photos.answered(text)
            return pages
        names = b.file_jobs.in_front_now() if source != "screen" and b.file_jobs else []
        paths = [Path(p) for p in names if Path(p).suffix.lower() in PICTURES | {".pdf"}]
        if paths:
            if len(paths) != len(names) or len(paths) > 20:
                raise ActionError("Select just the pictures or PDF pages of one table, up to 20.")
            pages = []
            for path in paths:
                pdf = path.suffix.lower() == ".pdf"
                if source and pdf != (source == "pdf"):
                    raise ActionError("Select the file you mean first.")
                mark = fs.stamp(path)
                if mark.size > 50 * 1024 * 1024:
                    raise ActionError("Select a file under 50 MB.")
                data = screenshot_reader.pixels(path, mark)
                if pdf:
                    pages.extend(table_reader.pdf_pages(data))
                elif path.suffix.lower() in (".heic", ".heif"):
                    with TemporaryDirectory() as tmp:
                        local = Path(tmp) / "picture.heic"
                        local.write_bytes(data)
                        pages.append(table_reader.image_tables(picture(local)))
                else:
                    pages.append(self.picture(data))
                if len(pages) > 20:
                    raise ActionError("Select up to 20 pages at a time.")
            return pages
        if source in ("photo", "pdf") or not b.screen_help:
            raise ActionError("Open or select the PDF or photo first.")
        with b.screen_help.look() as (shot, _):
            return [self.picture(shot.read_bytes())]

    def _save(self, table, target):
        csv = target == "csv"
        try:
            output = io.BytesIO()
            from_picture(table, output, csv=csv)
            self.folder.mkdir(exist_ok=True, parents=True)
            path = free(self.folder, "Table", "." + target)
            file_io.write(path, output.getbuffer())
        except Exception as e:
            return file_io.message(e, "I couldn't write a new file in the folder for finished files.")
        self.brain.deeds.finished("saved a table from a picture", [path], self.brain.deeds.group)
        report = table.report(colour=not csv)
        if csv:
            report += " CSV can't keep colours or merged cells."
        return f"I made {path.name} in {unkept(self.folder.name)}. {report}"

    def _open(self, table, ready=False):
        b = self.brain
        excel = b.spreadsheet.excel
        if not b.spreadsheet.here():
            return _HERE
        if IS_MAC:
            return "I can make a new workbook here. Filling an open one needs Windows desktop Excel."
        if not ready and not excel.front():
            return b.actions._ask("Bring Windows Excel to the front and select the first cell. Ready for me to check the range?",
                                  lambda: self._open(table, ready=True), themselves=True)
        try:
            dest = excel.preview_picture(table)
        except ActionError as e:
            return str(e)

        report = table.report(dest.top, dest.left, dest.reverse)
        question = f"That would cover {dest.address} on the current sheet. {report} Shall I put it there?"
        return b.spreadsheet.put(question, "put a table in Excel", lambda: excel.put_picture(table, dest))


def make_picture_tables(cfg, brain):
    if not (cfg.raw.get("table_from_picture") or {}).get("enabled", True):
        return None
    from .maker import documents

    folder = (cfg.raw.get("making") or {}).get("folder")
    return PictureTables(brain, cfg.path(str(folder)) if folder else documents() / "Made for you")
