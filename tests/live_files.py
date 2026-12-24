"""File jobs with the real Word, PowerPoint and folder window, on files made for it in a folder of its own.

    python tests/live_files.py               Word and PowerPoint, out of sight
    python tests/live_files.py window        also opens that folder with two files selected, and closes nothing
    python tests/live_files.py photo.heic    also turns a copy of an iPhone photo into a PDF

Nothing of the user's is changed, nothing is sent and there is no sound.
"""
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from jarvis.file_jobs import FileJobs, run_work


def word_file(path: Path):
    """The least a Word file can be."""
    import zipfile

    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Jarvis file test</w:t></w:r></w:p></w:body></w:document>')


def main():
    folder = Path(tempfile.mkdtemp(prefix="jarvis file jobs "))
    word_file(folder / "Essay 1.docx")
    for n in (1, 2):
        Image.linear_gradient("L").resize((1200, 900)).convert("RGB").save(folder / f"Photo {n}.jpg")
    began = time.time()
    print("Word:", run_work({"job": "join", "files": [str(folder / "Essay 1.docx"), str(folder / "Photo 1.jpg")], "to": str(folder / "Joined.pdf")}, 120), f"{time.time() - began:.1f} s")
    if sys.platform == "win32":
        import win32com.client

        show = win32com.client.DispatchEx("PowerPoint.Application")
        already = show.Presentations.Count
        deck = show.Presentations.Add(False)
        deck.Slides.Add(1, 12)
        deck.SaveAs(str(folder / "Slides.pptx"))
        deck.Close()
        if not already:
            show.Quit()
        began = time.time()
        print("PowerPoint:", run_work({"job": "join", "files": [str(folder / "Slides.pptx")], "to": str(folder / "Slides.pdf")}, 120), f"{time.time() - began:.1f} s")
    for heic in (a for a in sys.argv[1:] if a.lower().endswith((".heic", ".heif"))):
        shutil.copy2(heic, folder)
        print("HEIC:", run_work({"job": "join", "files": [str(folder / Path(heic).name)], "to": str(folder / "Photo.pdf")}, 120))
    if "window" in sys.argv:
        from jarvis.actions.pc import PC
        from jarvis.in_front import make_in_front

        subprocess.Popen(f'explorer.exe /select,"{folder / "Photo 1.jpg"}"' if sys.platform == "win32" else ["open", "-R", str(folder / "Photo 1.jpg")])
        time.sleep(4)
        front = make_in_front(PC())
        print("Selected:", FileJobs(None, front)._selected(), "in", front.folder())
        print(FileJobs(None, front).act("these", "name", "Wadi Rum"))
    print("Made in", folder, sorted(p.name for p in folder.iterdir()))


if __name__ == "__main__":
    main()
