"""The work behind file_jobs.py: joining and making PDFs, making files smaller and editing media.

It runs as a program of its own, so that a damaged file can't take Jarvis down with it, and because the PDF library
mustn't be used from two threads at once:
    python -m jarvis.file_work   with {"job": "join", "shrink", "pages", "word" or "edit", ...} on its input, and the outcome as JSON on its output
It only writes new files. What it was given is only read.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from . import file_io

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
WORD = {".doc", ".docx", ".docm", ".odt", ".rtf"}
SHEETS = {".xls", ".xlsx", ".xlsm", ".xlsb", ".ods"}
SLIDES = {".ppt", ".pptx", ".pptm", ".ppsx", ".odp"}
VIDEOS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"}
ZIPPED = {".docx", ".docm", ".pptx", ".pptm", ".ppsx", ".xlsx", ".xlsm"}  # these are zip files with the pictures inside
TO_PDF = {".pdf"} | PICTURES | WORD | SLIDES
SMALLER = {".pdf"} | (PICTURES - {".gif"}) | VIDEOS | ZIPPED
A4 = 842            # points along its long side
SHARP = 2600        # pixels along the long side of a photo on a page
OFFICE_WAIT = 90.0  # seconds for Word or PowerPoint to open one document and save it
QUALITY = ((150, 75), (120, 60), (95, 45))  # (dots an inch, JPEG quality), gentlest first
PICTURE_SIZES = ((2560, 82), (2000, 75), (1600, 65), (1200, 55), (900, 45))
LEAST_VIDEO = 280_000  # bits a second, sound included: any less isn't worth watching


class CantDo(Exception):
    """Speakable: why it isn't being done."""


# ---------- pictures ----------
def picture(path: Path):
    """An upright Pillow image."""
    from PIL import Image, ImageOps

    try:
        if path.suffix.lower() in (".heic", ".heif"):
            with _as_jpeg(path) as jpeg:
                im = Image.open(jpeg)
                im.load()
        else:
            im = Image.open(path)
            im.load()
        return ImageOps.exif_transpose(im)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise CantDo(f"I couldn't open {path.name}. It may be damaged") from e


@contextmanager
def _as_jpeg(path: Path):
    """An iPhone's photo as a JPEG, made by the system itself."""
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "photo.jpg"
        if sys.platform == "darwin":
            command = ["sips", "-s", "format", "jpeg", str(path), "--out", str(out)]
        else:
            command = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                       "$ErrorActionPreference='Stop'; Add-Type -AssemblyName PresentationCore;"
                       "$in=[IO.File]::OpenRead($env:JARVIS_IN);"
                       "$d=[Windows.Media.Imaging.BitmapDecoder]::Create($in,'PreservePixelFormat','OnLoad');"
                       "$e=New-Object Windows.Media.Imaging.JpegBitmapEncoder; $e.QualityLevel=92;"
                       "$e.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($d.Frames[0]));"
                       "$o=[IO.File]::Create($env:JARVIS_OUT); $e.Save($o); $o.Close(); $in.Close()"]
        try:
            subprocess.run(command, capture_output=True, timeout=60, creationflags=NO_WINDOW, check=True,
                           env={**os.environ, "JARVIS_IN": str(path), "JARVIS_OUT": str(out)})
        except (OSError, subprocess.SubprocessError) as e:
            raise CantDo(f"I can't open {path.name}, as this computer can't read HEIC photos. The HEIF extension from the Microsoft Store adds that") from e
        yield out


def _flat(im):
    """Without see-through parts, which neither a JPEG nor a page can have: they become white."""
    from PIL import Image

    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        im = im.convert("RGBA")
        white = Image.new("RGB", im.size, "white")
        white.paste(im, mask=im.getchannel("A"))
        return white
    return im if im.mode in ("RGB", "L") else im.convert("RGB")


def _jpeg(im, quality: int, **more) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality, optimize=True, **more)
    return out.getvalue()


def _picture_pdf(path: Path) -> bytes:
    """A page the shape of the picture, as long as a sheet of A4. A scan of several pages gives them all."""
    from PIL import ImageSequence

    im, pages = picture(path), []
    for frame in ImageSequence.Iterator(im) if path.suffix.lower() in (".tif", ".tiff") else (im,):
        page = _flat(frame.copy())
        page.thumbnail((SHARP, SHARP))
        pages.append(page)
    parts = [io.BytesIO() for _ in pages]
    for page, out in zip(pages, parts):
        page.save(out, "PDF", resolution=max(page.size) * 72 / A4, quality=88)
    return parts[0].getvalue() if len(parts) == 1 else _merged([p.getvalue() for p in parts])


# ---------- PDFs ----------
def _open(source, name: str = ""):
    import pypdfium2 as pdfium

    try:
        return pdfium.PdfDocument(source)
    except pdfium.PdfiumError as e:
        raise CantDo(f"{name} has a password on it, so I can't open it" if "password" in str(e).lower() else f"I couldn't open {name}. It may be damaged") from e


def _merged(sources: list) -> bytes:
    import pypdfium2 as pdfium

    new = pdfium.PdfDocument.new()
    for s in sources:
        new.import_pages(_open(s))
    out = io.BytesIO()
    new.save(out)
    return out.getvalue()


def join(paths: list[Path], dst: Path) -> dict:
    """One PDF of them all, in this order."""
    import pypdfium2 as pdfium

    new = pdfium.PdfDocument.new()
    with tempfile.TemporaryDirectory() as folder:
        docs = []
        for i, path in enumerate(paths):
            ext, source = path.suffix.lower(), path
            if ext in PICTURES:
                source = _picture_pdf(path)
            elif ext in WORD | SLIDES:
                source = Path(folder) / f"{i}.pdf"
                office_pdf(path, source, ext in SLIDES)
            elif ext != ".pdf":
                raise CantDo(f"I can't put {path.name} in a PDF, only PDFs, pictures, Word documents and presentations")
            doc = _open(source, path.name)
            if doc.get_formtype():  # what was filled in goes on the page itself, or it would be lost
                doc.init_forms()
                for page in doc:
                    page.flatten()
            new.import_pages(doc)
            docs.append(doc)
        pages = len(new)
        new.save(str(dst))
        new.close()
        for doc in docs:  # or Windows won't let the folder go
            doc.close()
    return {"pages": pages, "size": dst.stat().st_size}


def _shrink_pdf(src: Path, dst: Path, limit: int | None):
    """Its pictures again with fewer dots. Text and drawings stay as they are, and so does any page that would come out looking different."""
    was, best = src.stat().st_size, None
    for i, (dots, quality) in enumerate(QUALITY):
        data = _lighter(src, dots, quality)
        if best is None or len(data) < len(best):
            best = data
        if len(best) <= limit if limit else len(best) < was * 0.7 or i:  # with no size said, one gentle go, or two
            break
    dst.write_bytes(best)


def _lighter(src: Path, dots: int, quality: int) -> bytes:
    import pypdfium2.raw as raw

    before, doc = _open(src, src.name), _open(src, src.name)
    find = lambda page: page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE])
    data = lambda image: bytes(image.get_data(decode_simple=False))
    uses = Counter(hash(data(image)) for page in before for image in find(page))  # a logo on every page is kept once
    leave = set()
    while True:
        for n, page in enumerate(doc):
            if n in leave:
                continue
            changed = False
            for image in list(find(page)):
                old = data(image)
                new = _fewer_dots(image, dots, quality) if len(old) > 20_000 else None
                if new and len(new) * uses[hash(old)] < len(old) * 0.9:
                    image.load_jpeg(io.BytesIO(new), pages=[page], inline=True)
                    changed = True
            if changed:
                page.gen_content()
        out = io.BytesIO()
        doc.save(out)
        after = _open(out.getvalue(), src.name)
        spoilt = {n for n in range(len(before)) if n not in leave and _differs(before[n], after[n])}
        if not spoilt:
            return out.getvalue()
        leave |= spoilt
        doc = _open(src, src.name)


def _fewer_dots(image, dots: int, quality: int) -> bytes | None:
    import pypdfium2 as pdfium

    about = image.get_metadata()
    if about.bits_per_pixel == 1:  # a black and white scan is small already, and a JPEG would only blur it
        return None
    try:
        im = image.get_bitmap(render=False).to_pil()
    except (pdfium.PdfiumError, ValueError):
        return None
    scale = min(1.0, dots / max(about.horizontal_dpi, about.vertical_dpi, 1))
    im = _flat(im)
    if scale < 0.95:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))))
    return _jpeg(im, quality)


def _differs(a, b) -> bool:
    """Whether a page looks different now, as when a picture had see-through parts."""
    from PIL import ImageChops, ImageStat

    small = lambda p: p.render(scale=min(1.0, 500 / max(p.get_size()))).to_pil().convert("RGB").reduce(4)
    apart = ImageChops.difference(small(a), small(b))
    return max(ImageStat.Stat(apart).mean) > 4 or sum(apart.convert("L").histogram()[60:]) > 0.005 * apart.width * apart.height


# ---------- the rest that can be smaller ----------
def _shrink_picture(src: Path, dst: Path, limit: int | None):
    if dst.suffix.lower() == ".png" and limit:
        from .media_photo import smaller_png

        return smaller_png(src, dst, limit)
    im = _flat(picture(src))
    exif = im.getexif().tobytes() if im.getexif() else b""
    for side, quality in PICTURE_SIZES if limit else PICTURE_SIZES[1:2]:
        small = im.copy()
        small.thumbnail((side, side))
        data = _jpeg(small, quality, exif=exif)
        if not limit or len(data) <= limit:
            break
    dst.write_bytes(data)


def _shrink_zipped(src: Path, dst: Path, limit: int | None):
    """A Word, PowerPoint or Excel file with its pictures made lighter, each under its own name and in its own format, and nothing else touched."""
    try:
        for side, quality in ((1920, 78), (1400, 62), (1000, 48)):
            with zipfile.ZipFile(src) as old, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as new:
                for item in old.infolist():
                    data = old.read(item)
                    ext = os.path.splitext(item.filename.lower())[1]
                    if "/media/" in item.filename and ext in (".jpg", ".jpeg", ".png") and len(data) > 60_000:
                        data = _lighter_media(data, ext, side, quality)
                    new.writestr(item, data, zipfile.ZIP_DEFLATED)
            if not limit or dst.stat().st_size <= limit:
                break
    except (zipfile.BadZipFile, RuntimeError) as e:  # RuntimeError: a password
        raise CantDo(f"I couldn't open {src.name}. It may be damaged, or have a password") from e


def _lighter_media(data: bytes, ext: str, side: int, quality: int) -> bytes:
    from PIL import Image

    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        turned = im.getexif()  # the document goes by this, so it stays
        im.thumbnail((side, side))
        if ext == ".png":
            out = io.BytesIO()
            im.save(out, "PNG", optimize=True)
            new = out.getvalue()
        else:
            new = _jpeg(im if im.mode in ("RGB", "L", "CMYK") else im.convert("RGB"), quality, exif=turned.tobytes() if turned else b"")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return data
    return new if len(new) < len(data) else data


def _shrink_video(src: Path, dst: Path, limit: int | None):
    from . import clip_video

    try:
        import av

        seconds = clip_video.length(src)
        limit = limit or int(src.stat().st_size * 0.4)
        if seconds * LEAST_VIDEO / 8 > limit:
            raise CantDo(f"{src.name} is too long to be that small and still worth watching. It would come to about {max(1, round(seconds * LEAST_VIDEO / 8e6))} megabytes at the very least")
        clip_video.shrink(src, dst, limit / 1e6)
    except (ValueError, IndexError, av.FFmpegError) as e:
        raise CantDo(f"I couldn't make {src.name} smaller") from e


def shrink(src: Path, dst: Path, limit: int | None = None) -> dict:
    """A smaller copy, of at most `limit` bytes if that can be done. "size" is what it came to."""
    ext = src.suffix.lower()
    how = _shrink_pdf if ext == ".pdf" else _shrink_picture if ext in PICTURES else _shrink_video if ext in VIDEOS else _shrink_zipped if ext in ZIPPED else None
    if how is None or ext == ".gif":
        raise CantDo(f"I can't make {src.name} smaller, only PDFs, photos, videos and Office files")
    how(src, dst, limit)
    return {"size": dst.stat().st_size}


# ---------- Word and PowerPoint ----------
def office_pdf(src: Path, dst: Path, slides: bool):
    if sys.platform == "win32":
        _windows_office(src, dst, slides)
    elif sys.platform == "darwin":
        _mac_office(src, dst, slides)
    else:
        raise CantDo("I can only turn Word documents into PDFs on Windows or a Mac")
    if not dst.is_file():
        raise CantDo(f"I couldn't make a PDF of {src.name}. It may be protected")


def _until_ctrl_is_up(held=None, most: float = 60.0):
    """Office that is started while Ctrl is held asks on their screen whether it should start in safe mode."""
    if held is None:
        import ctypes

        held = lambda: ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000
    until = time.monotonic() + most
    while held() and time.monotonic() < until:
        time.sleep(0.1)


def _windows_office(src: Path, dst: Path, slides: bool):
    """With an Office program of his own, out of sight, that never touches what the user has open."""
    import psutil
    import pythoncom
    import pywintypes
    import win32com.client
    import win32process

    excel = src.suffix.lower() in SHEETS
    name = "Excel" if excel else "PowerPoint" if slides else "Word"
    exe = "excel.exe" if excel else "powerpnt.exe" if slides else "winword.exe"
    running = lambda: {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == exe}
    before, late = running(), threading.Event()
    own = None

    def give_up():
        """It is asking something nobody can see. Only the one started here is ended."""
        late.set()
        if own is not None:  # another process that appeared meanwhile may be the user's
            try:
                own.kill()
            except psutil.Error:
                pass
    pythoncom.CoInitialize()
    watch = threading.Timer(OFFICE_WAIT, give_up)
    watch.daemon = True
    app = None
    watch.start()
    try:
        _until_ctrl_is_up()
        app = win32com.client.DispatchEx(f"{name}.Application")
        try:
            _, pid = win32process.GetWindowThreadProcessId(app.HWND)
            if pid in running() - before:
                own = psutil.Process(pid)
        except (pywintypes.error, pywintypes.com_error, AttributeError, psutil.Error):
            pass  # in doubt, never close a process by its name
        app.AutomationSecurity = 3  # its macros don't run
        if excel:
            app.DisplayAlerts = app.EnableEvents = False
            doc = app.Workbooks.Open(str(src), UpdateLinks=0, ReadOnly=True, Password="x", IgnoreReadOnlyRecommended=True, AddToMru=False)
            try:
                doc.ExportAsFixedFormat(0, str(dst))
            finally:
                doc.Close(False)
        elif slides:
            app.DisplayAlerts = 1
            doc = app.Presentations.Open(f"{src}::x::", True, False, False)  # a made-up password, so that a file with one fails instead of asking
            try:
                doc.SaveAs(str(dst), 32)
            finally:
                doc.Close()
        else:
            app.DisplayAlerts = 0
            doc = app.Documents.Open(str(src), False, True, False, "x")
            try:
                doc.ExportAsFixedFormat(str(dst), 17)
            finally:
                doc.Close(0)
    except (pywintypes.com_error, AttributeError) as e:
        print(f"[file_work] {name}: {e}", file=sys.stderr)
        if app is None and not late.is_set():
            raise CantDo(f"I need {name} on this PC to turn {src.name} into a PDF") from e
        raise CantDo(f"{name} {'took too long over' if late.is_set() else 'would not open'} {src.name}. It may have a password") from e
    finally:
        watch.cancel()
        if app is not None and (not slides or not before):  # there is only ever one PowerPoint, so it may be the user's
            try:
                app.Quit()
            except (pywintypes.com_error, AttributeError):
                pass


def _mac_office(src: Path, dst: Path, slides: bool):
    from .actions.pc import ActionError
    from .mac import osa

    theirs, own = ("Microsoft PowerPoint", "Keynote") if slides else ("Microsoft Word", "Pages")
    excel = src.suffix.lower() in SHEETS
    if excel:
        theirs, own = "Microsoft Excel", "Numbers"
    have = next((a for a in (theirs, own) if any(Path(p, f"{a}.app").exists() for p in ("/Applications", str(Path.home() / "Applications")))), None)
    if not have:
        raise CantDo(f"I need {theirs} or {own} on this Mac to turn {src.name} into a PDF")
    if have == own:
        opened = "set d to open (POSIX file (item 1 of argv))"
        export = "export d to (POSIX file (item 2 of argv)) as PDF"
    elif excel:
        opened = "set d to open workbook workbook file name (item 1 of argv) update links 0 read only true"
        export = "save workbook as d filename (item 2 of argv) file format PDF file format"
    elif slides:
        opened = "open (POSIX file (item 1 of argv))\nset d to active presentation"
        export = "save d in (POSIX file (item 2 of argv)) as save as PDF"
    else:
        opened = "open (POSIX file (item 1 of argv))\nset d to active document"
        export = "save as d file name (item 2 of argv) file format format PDF"
    do = f"{opened}\ntry\n{export}\non error msg number n\nclose d saving no\nerror msg number n\nend try\nclose d saving no"
    try:
        with tempfile.TemporaryDirectory() as folder:  # a copy, so the one the user may have open isn't the one closed
            copy = Path(folder) / f"jarvis {time.time_ns()}{src.suffix}"
            shutil.copy2(src, copy)
            osa(f'tell application "{have}"\n{do}\nend tell', str(copy), str(dst), timeout=OFFICE_WAIT)
    except ActionError as e:
        raise CantDo(str(e).rstrip(".")) from e


# ---------- as a program of its own ----------
def publish(part: Path, dst: Path):
    """Claim a new name atomically, even if somebody else saved a file while we were encoding."""
    try:
        file_io.publish(part, dst)
    except FileExistsError as e:
        raise CantDo(f"There's a file called {dst.name} there already") from e


def edit(asked, dst, progress):
    from .media_edits import MOVIES, check_size, checked, ending

    paths = [Path(p) for p in asked["files"]]
    try:
        if asked.get("job") == "collage":
            from .collage_grid import make

            return make(paths, dst, asked["collage"], progress)
        if asked.get("job") in ("clean", "compare"):
            from . import clean_recording, clean_sound

            if asked["job"] == "compare":
                return clean_sound.preview(paths, asked["times"], dst)
            options = asked["cleanup"]
            if len(paths) != 1 or clean_recording.check(paths[0], options) != dst.suffix:
                raise CantDo("I need one sound or video file.")
            return clean_sound.clean(paths[0], dst, options, progress)
        ops = checked(asked["edits"])
        if ending(paths, ops) != dst.suffix.lower():
            raise CantDo("That file ending doesn't match the edit")
        check_size(paths)
        from . import media_photo

        progress("Reading the original")
        if paths[0].suffix.lower() in MOVIES:
            from . import media_video

            return media_video.edit(paths, dst, ops, asked.get("model"), progress)
        return media_photo.save(media_photo.photo(paths[0]), dst, ops, asked.get("model"), progress)
    except ImportError as e:
        raise CantDo(f"I need {'PyAV' if e.name == 'av' else 'Pillow' if e.name == 'PIL' else 'the media libraries'} on this computer for that edit") from e
    except (CantDo, PermissionError, MemoryError):
        raise
    except Exception as e:
        if getattr(e, "errno", None) == 28:
            raise CantDo("The disk is full") from e
        raise CantDo("I couldn't read or save that file. It may be damaged or have the wrong file ending") from e


def _single(asked, progress):
    for path in asked["files"]:
        file_io.ready(path)
    dst = Path(asked["to"])
    with file_io.temporary(dst) as part:
        if asked["job"] == "for_print":
            from .print_pages import for_print

            done = for_print(Path(asked["files"][0]), part, asked["first"], asked["last"])
        elif asked["job"] in ("edit", "clean", "compare", "collage"):
            done = edit(asked, part, progress)
        elif asked["job"] == "join":
            done = join([Path(p) for p in asked["files"]], part)
        elif asked["job"] == "word":
            from .pdf_to_word import convert

            from .pdf_work import identity

            src = Path(asked["files"][0])
            before = identity(src)
            if before != asked.get("expected", before):
                raise file_io.Problem("changed")
            done = convert(src, part)
            if identity(src) != before:
                raise file_io.Problem("changed")
        else:
            done = shrink(Path(asked["files"][0]), part, asked.get("limit"))
            if done["size"] >= os.path.getsize(asked["files"][0]) * 0.95:
                done["same"] = True
        if not done.get("same") and (asked["job"] != "collage" or "preview" in done):
            try:
                publish(part, dst)
            except CantDo:
                if asked["job"] == "word":
                    raise CantDo("Another file already has that name, so I left it alone") from None
                raise
        return done


def main():
    asked = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if asked["job"] == "pdf":
        from .pdf_work import work

        sys.stdout.buffer.write(json.dumps(work(asked)).encode())
        return
    last = 0.0

    def progress(detail, fraction=None):
        nonlocal last
        if asked.get("watch") and (fraction is None or time.monotonic() - last >= .25):
            last = time.monotonic()
            sys.stdout.buffer.write(json.dumps({"progress": fraction, "detail": detail}).encode() + b"\n")
            sys.stdout.flush()

    try:
        if asked["job"] == "pages":
            from .pdf_pages import make

            done = make(Path(asked["files"][0]), asked["change"], asked.get("agreed", False), asked.get("expected"))
        else:
            done = _single(asked, progress)
    except CantDo as e:
        done = {"error": file_io.message(e, str(e))}
    except OSError as e:
        done = {"error": file_io.message(e)}
    except MemoryError:
        done = {"error": "It's too big for me to work on"}
    sys.stdout.flush()  # what was printed on the way comes first: the outcome is the last line
    sys.stdout.buffer.write(b"\n" + json.dumps(done).encode("utf-8"))


if __name__ == "__main__":
    # Use the same CantDo class as the editing modules which import jarvis.file_work.
    from .file_work import main as worker

    worker()
