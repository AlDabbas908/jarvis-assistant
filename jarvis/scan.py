"""Scan it: a film of a real thing, taken on the phone from all sides, becomes a hologram. "Scan this", said to his page on the phone or iPad,
opens the steps there (hud/static/phone/scan.js). The page takes some fifty pictures out of the film and sends only those. The shape is worked
out on this computer (scan_shape.py), by a program of its own that takes a few minutes. No model of ChatGPT or Claude sees any of it.

What comes out is a design of the workshop (workshop.py), so it turns, takes a handle, goes on the holo table, is saved for a 3D printer and is
undone like any other. A scan off a phone is a good likeness, never an exact copy, and he says how well each one went.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path

from . import failures
from . import scan_kept, u2net
from .codex_backend import CodexError
from .file_work import CantDo
from .workshop import QUEUE, _bad, _name, _plain, _say
from .workshop_shapes import LARGEST

FEWEST, MOST = 16, 64           # pictures out of one film
SIDES = (320, 2048)             # pixels, of a picture
TAKES = 25 * 60                 # seconds before he gives up on one
AGAIN = (5, 30, 90)             # seconds before a download that failed is tried again
UNKNOWN = 100                   # mm, along its longest side, when they don't say how big it is

# COLMAP (BSD), which finds where the phone was. It isn't in the lock files, as it has no build for older Macs and those would stop installing.
# From its page on PyPI, version 4.2.1: (Python, system) -> size, SHA-256, where.
VERSION = "4.2.1"
KIT = {
    ("312", "win"): (23973043, "b6a562b33bcbf0757c7b28c33b9166e095fa5451f9a4b38236018cf8a8d49380", "80/ab/bc60b841c8be56354bfad1b4c7b1f9b15ba92e4f2285f394b3a5dbaa27c7/pycolmap-4.2.1-cp312-cp312-win_amd64.whl"),
    ("312", "mac"): (20785309, "1cacb57103909bb0adec666b06122add8ea8024682d83fc5903145e01297f243", "5a/1c/a3a80bb2a2b705b2e94074498fcd8a9de031f16a14fedaeb9a3628e7abb0/pycolmap-4.2.1-cp312-cp312-macosx_14_0_arm64.whl"),
    ("312", "linux"): (38191187, "711cef7bd0d30326a5d75967043371c98667f24db305b8cd5cd19339d02a7073", "a5/9a/a76e54e33730eceecb5da7eca38ad939cd6c69633339b3a53cf7299f7ea9/pycolmap-4.2.1-cp312-cp312-manylinux_2_28_x86_64.whl"),
    ("313", "win"): (23974670, "2aa586acd21154ed92c1d674d5da9b1b05e1dd9e2156627caf0ae42278423f02", "1e/bb/f3c05e127281989ca7bb792a1acdbe788757d8cf2b029caad14288c001b4/pycolmap-4.2.1-cp313-cp313-win_amd64.whl"),
    ("313", "mac"): (20785214, "a9bcc24a5980f34293f899d5bff2c0abfe4e33d9a73c54b7d2c748c224d20659", "1e/33/37c56b31f8678e12453f82f661f587d62c7d1dd14884a75afc2026194ac4/pycolmap-4.2.1-cp313-cp313-macosx_14_0_arm64.whl"),
    ("313", "linux"): (38190144, "e5cc476b6cf787b49b644b802a1790db3cb074039e903eb91197740e60f296c9", "93/e0/80777090908de12600f6179cde9f52e246e07fa6223a2efe1d890a2ae69a/pycolmap-4.2.1-cp313-cp313-manylinux_2_28_x86_64.whl"),
    ("314", "win"): (24685176, "db0f5d7f3a90869bbaf798a726a9fac5850e114a3cc317c2ae915698c52316ce", "26/ed/c6dc48fc07fdbb83e78d2a659c8f97417def4b2e922a064078aa5a2b0428/pycolmap-4.2.1-cp314-cp314-win_amd64.whl"),
    ("314", "mac"): (20801481, "19a07d12d0e8a08f072d61161abed3898c96d618c3806c748b9e90c0f134e7bd", "dd/af/d4595d1551ddb15b34180205fa2b2ffa77007de15114a7354ec41bc78da7/pycolmap-4.2.1-cp314-cp314-macosx_14_0_arm64.whl"),
    ("314", "linux"): (38201358, "7fe254ce4d810d3dfc1602fcf6773fc588778e44c54dfa9886266cfecf10d8c1", "aa/98/4dfb5f6a977376fa409d557d9c8df4c44c3e6398666a1dd9586a529068cf/pycolmap-4.2.1-cp314-cp314-manylinux_2_28_x86_64.whl"),
}
FROM = "https://files.pythonhosted.org/packages/"
HOSTS = ("files.pythonhosted.org",)

# ---------- what is said ----------
_LEAD = r"(?:(?:i want to|i'd like to|i wanna|let me|let's|help me(?: to)?|how do i|how can i|can i) )?"
_THIS = r"(?:this|it|that|something|a thing|an object)"
_START = re.compile(rf"{_LEAD}(?:(?:3d )?scan (?:in )?(?P<a>.+?)|(?:make|create|get|do|take)(?: me)? (?:a |an )?(?:3d )?(?:scan|hologram) (?:of|from) (?P<b>(?:my|this|that|these|the|something) ?.*?|it)|"
                    rf"(?:turn|make) (?P<c>(?:my|this|that|these|the) ?.*?) into (?:a |an )?(?:3d )?hologram|(?:make|do|start|take) (?:a |another |a new )(?:3d )?scan)(?: (?:in 3d|into (?:a |an )?(?:3d )?(?:hologram|model|scan)|as a hologram|with my (?:i ?phone|phone|i ?pad|camera)))?")
_OUTRIGHT = re.compile(r"\b(?:3d|hologram)\b")
_THING = re.compile(rf"(?:{_THIS}|(?:this|that|my|these|the|a|an) .+)")
# "Scan my essay" and "scan the QR code" are about other things.
_NOT_THIS = re.compile(r"\b(?:docs?|documents?|pdfs?|papers?|pages?|essays?|homework|worksheets?|notes?|notebooks?|books?|letters?|receipts?|invoices?|bills?|passports?|ids?|cards?|forms?|contracts?|qr|codes?|bar ?codes?|tickets?|signatures?|text|words?|"
                       r"pcs?|computers?|laptops?|mac|desktop|disks?|drives?|system|viruses|virus|malware|files?|folders?|downloads?|e-?mails?|inbox|messages?|networks?|wi-?fi|ports?|web(?:site)?s?|internet|news|screen|sky|calendar|"
                       r"articles?|chapters?|paragraphs?|slides?|whiteboards?|blackboards?|board(?! games?)|questions?|problems?|answers?|assignments?|exams?|tests?|quiz|timetables?|schedules?|textbooks?|reports?|posters?|work|(?:hand)?writing|menus?|tables? of|"
                       r"photos?|pictures?|images?|sketch(?:es)?|drawings?|doodles?|diagrams?|videos?|clips?|for)\b")
_ALIVE = re.compile(r"\b(?:me|us|myself|face|head|body|hands?|feet|foot|(?:my )?(?:mum|mom|dad|brother|sister|friend|son|daughter|baby|wife|husband)|dogs?|cats?|puppy|kitten|hamsters?|rabbits?|birds?|parrots?|pets?|fish)\b(?! (?:bowl|bed|house|box|collar))")
_MODEL = re.compile(r"\b(?:toys?|models?|plush|stuffed|lego|figures?|figurines?|statues?|miniature|wooden|ceramic|plastic)\b")  # a toy dog keeps still
_ROOMS = re.compile(r"(?:(?:my|the|this|that|a|our) )?(?:(?:bed|living |bath|class)?rooms?|house|home|flat|apartment|kitchen|garden|street|car|bike|school)")
_HOW = re.compile(r"(?:how's|how is|is|what about) (?:my |the |that |your )?(?:3d )?(?:scan(?:ning)?)(?: of .+)? ?(?:coming(?: along| on)?|going|doing|getting on|ready|done|finished)?(?: yet)?")
_STOP = re.compile(r"(?:stop|cancel|abandon|forget)(?: (?:my|the|that))? (?:3d )?scan(?:ning)?(?: (?:it|that|this|of .+))?")
_SHOW = re.compile(r"(?:open|show me|show|bring up|put up|get)(?: me)? (?:my |the |that )(?:last |latest |newest |3d )*(?P<all>scans?)(?: again)?|what have (?:i|you) scanned|(?:list|which are) my scans")

AT = {"places": "finding where your phone was", "outlines": "telling it from what is round it", "shape": "shaping it", "surface": "measuring its surface"}
WHY = {
    "lost": "I couldn't tell from the film where your phone was. Put it on something with a pattern, such as a newspaper or a rug, in good light, and walk round it slowly",
    "nothing": "I couldn't tell it from what is round it. Have it in the middle of the picture the whole time, all of it in view, with nothing else close by",
    "oneside": "the film only shows one side of it. Walk all the way round it",
    "download": "I couldn't fetch the part of me that scans. Check the internet and try again",
    "kernel": "I'm missing the part of me that builds solid things, which comes with my next update",
    "gone": "its pictures aren't there any more, so film it again", "timeout": "it took too long. Try a shorter film",
    "other": "I don't know why it stopped. I'll wait. Try filming it in better light",
}


def wanted(text: str) -> tuple[str, str] | None:
    """("scan", what) if something real is to be scanned, ("no", why not) if it can't be, or None if it is about something else."""
    t = _plain(text)
    m = _START.fullmatch(t)
    if not m or len(t.split()) > 16:
        return None
    what = (m["a"] or m["b"] or m["c"] or "this").strip()
    what = re.sub(r" (?:in 3d|in|as a|into a)$", "", what)
    if more := re.search(r" ?\b(?:and|so|to|then)\b .*", what):
        if not re.search(r"\b(?:3 ?d|hologram|print|spin|turn)\b", more[0]):
            return None  # "scan this and tell me what it says" is about words
        what = what[:more.start()] or "this"
    if re.match(r"the\b", m["b"] or m["c"] or "") and "scan" not in t:
        return None  # "a hologram of the Eiffel Tower" is one of his own (solids.py)
    if not _THING.fullmatch(what) and not (_OUTRIGHT.search(t) and m["a"]) and not _ALIVE.fullmatch(what):
        return None
    if _NOT_THIS.search(what):
        return None
    if _ALIVE.search(what) and not _MODEL.search(what):
        return "no", "I can only scan what keeps still"
    if _ROOMS.fullmatch(what):
        return "no", "I can only scan what you can walk round with your phone, up to the size of a chair or so"
    what = re.sub(r"^(?:this|that|my|these|the|an?|some)\b ?", "", what)
    return "scan", "" if re.fullmatch(r"(?:it|something|thing|object|one)?", what) else what


def _kit_key() -> tuple[str, str] | None:
    """Which build of COLMAP is for this computer, or None if there is none."""
    chip, version = platform.machine().lower(), "".join(map(str, sys.version_info[:2]))
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        return None
    system = "win" if sys.platform == "win32" and chip in ("amd64", "x86_64") else "linux" if sys.platform == "linux" and chip == "x86_64" else ""
    if sys.platform == "darwin" and chip == "arm64" and int((platform.mac_ver()[0] or "0").split(".")[0]) >= 14:
        system = "mac"
    return (version, system) if (version, system) in KIT else None


class Scanner:
    """The scans in the workshop's queue. A job of his has "scan": the folder with its pictures, named by the job."""

    def __init__(self, workshop, folder: Path, voices: Path):
        self.workshop, self.folder, self.model, self.kits = workshop, folder, voices / "u2net.onnx", voices / "scanning"
        self.tell = None                # sends a line to the page that is being talked to (phone.py)
        self.connected = lambda: True   # whether a phone or iPad is there at all
        self.user = workshop.user
        self._open = threading.Lock()
        scan_kept.folder = folder / "shapes"

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        t = _plain(text)
        job = next((j for j in reversed(self.workshop.jobs) if j.get("scan") and j["state"] in ("waiting", "running")), None)
        if job and _HOW.fullmatch(t):
            return f"I'm still on it, {self.user}: I'm {job.get('at') or 'getting started'}. It takes a few minutes." if job["state"] == "running" else f"Your scan is next in line, {self.user}."
        if job and _STOP.fullmatch(t):
            return self.workshop.cancel(job)
        if m := _SHOW.fullmatch(t):
            return self._show(not m["all"] or m["all"] == "scans")
        got = wanted(text)
        if not got:
            return None
        kind, what = got
        if kind == "no":
            return f"{what}, {self.user}. A mug, a shoe or a model works well."
        if _bad(what):
            return f"I won't scan that one, {self.user}."
        if why := self.why_not():
            return f"{why[:1].upper()}{why[1:]}, {self.user}."
        if self.tell:
            self.tell({"scan": "open", "name": _name(what)})
            return f"Put {f'your {what}' if what else 'it'} on something with a pattern, {self.user}, and film it slowly from all sides."
        if not self.connected():
            return f"I scan with your phone's camera, {self.user}, and it isn't connected yet. Say connect my phone, then ask me there."
        return f"I need your phone's camera for that, {self.user}. Open my page on it, say scan this there, and I'll show you how."

    def _show(self, every: bool) -> str | None:
        w = self.workshop
        mine = [k for k, it in reversed(w.designs.items()) if scan_kept.scans_in(w._now(it)["design"])]
        if not mine:
            return f"You haven't scanned anything yet, {self.user}. Open my page on your phone and say scan this."
        if not every or len(mine) == 1:
            return w.open(mine[0])
        names = [w.designs[k]["name"].lower() for k in mine]
        return f"You have {len(names)} scans, {self.user}: {', '.join(names[:-1][:5])} and {names[-1] if len(names) < 7 else f'{len(names) - 5} more'}. Say open, and its name."

    # ---------- what it takes ----------
    def why_not(self) -> str:
        if self.workshop.stage is None:
            return "my display is switched off, and that's where scans go"
        return "" if _kit_key() else "scanning needs Windows on an ordinary PC, or a Mac with Apple's own chip and macOS 14 or newer" if not _kit_key() and sys.platform in ("win32", "darwin") else "scanning doesn't work on this computer"

    def kit(self) -> Path:
        return self.kits / f"pycolmap-{VERSION}-{'-'.join(_kit_key())}"

    def _needs_model(self) -> bool:
        return not (self.model.is_file() and self.model.stat().st_size == u2net.SIZE)

    def to_fetch(self) -> int:
        """MB still to be downloaded, once and for all."""
        return round(((u2net.SIZE if self._needs_model() else 0) + (0 if self.kit().is_dir() else KIT[_kit_key()][0])) / 1e6)

    def state(self) -> dict:
        """For the page."""
        why = self.why_not()
        jobs = [{"id": j["id"], "name": j["name"], "state": j["state"], "at": j.get("at") or "", "part": j.get("part") or 0, "design": j.get("design") or "", "said": self._wrong(j) if j["state"] == "failed" else j.get("outcome") or ""} for j in self.workshop.jobs if j.get("scan")]
        return {"why": f"{why[:1].upper()}{why[1:]}." if why else "", "mb": 0 if why else self.to_fetch(), "jobs": jobs[-3:]}

    # ---------- a new one ----------
    def begin(self, sent: dict) -> dict:
        """What the page sends: the pictures out of the film, what it is, how tall, and whether what is missing may be fetched."""
        def no(why):
            return {"ok": False, "why": why}
        if why := self.why_not():
            return no(f"{why[:1].upper()}{why[1:]}.")
        name = _name(sent.get("name")) or "Scan"
        if _bad(_plain(name)):
            return no("I won't scan that one.")
        if self.to_fetch() and sent.get("download") is not True:
            return no("I have to download the part of me that scans first.")
        try:
            tall = float(sent.get("tall") or 0) * 10
            tall = tall if 4 <= tall <= LARGEST else 0
        except (TypeError, ValueError, OverflowError):
            tall = 0
        given = sent.get("pictures")
        if not isinstance(given, list) or not FEWEST <= len(given) <= MOST:
            return no("That film is too short. Take 20 seconds or more to walk round it.")
        w = self.workshop
        if sum(j["state"] in ("waiting", "running") for j in w.jobs) >= QUEUE:
            return no("I have enough to do already. Let me finish one first.")
        if not self._open.acquire(blocking=False):  # two at once would be two whole films in memory
            return no("One at a time, please.")
        id_ = uuid.uuid4().hex[:12]
        try:
            self._put_down(given, self._work(id_) / "pictures")
        except Exception as e:  # Pillow has some of its own for a picture that says it is enormous
            print(f"[scan] {e.__class__.__name__}: {e}")
            shutil.rmtree(self._work(id_), ignore_errors=True)
            return no("I couldn't read that film. Try it once more.")
        finally:
            self._open.release()
        job = {"id": id_, "scan": True, "request": f"a scan of {name}", "name": name, "change": "", "tall": tall, "part": 0}
        if said := w._add(job):
            shutil.rmtree(self._work(id_), ignore_errors=True)
            return no(said)
        return {"ok": True, "id": id_}

    def _work(self, id_: str) -> Path:
        return self.folder / id_

    @staticmethod
    def _put_down(given: list, to: Path):
        from PIL import Image

        to.mkdir(parents=True)
        size = None
        for n, one in enumerate(given):
            with Image.open(io.BytesIO(base64.b64decode(str(one), validate=True)), formats=["JPEG"]) as im:
                if size is None:
                    size = im.size
                if im.size != size or not SIDES[0] <= min(size) or max(size) > SIDES[1]:  # one film, one camera
                    raise ValueError("pictures of different or odd sizes")
                im.convert("RGB").save(to / f"{n:03d}.jpg", quality=92)

    # ---------- the work, in the workshop's queue ----------
    def do(self, job: dict):
        w, work = self.workshop, self._work(job["id"])

        def there() -> bool:
            return any(j is job for j in w.jobs) and not w._closing

        def at(what: str, part: float = 0):
            job.update(at=what, part=part)
            w.on_jobs()
        try:
            if not (work / "pictures").is_dir():
                raise CodexError("The pictures are gone.", "gone")
            for wait in (*AGAIN, None):  # their film would be lost with it, so not at the first hitch
                try:
                    self._fetch(at, there)
                    break
                except (CantDo, OSError) as e:
                    if not there():
                        return
                    if wait is None:
                        raise CodexError(f"The download failed: {e}", "download") from e
                    print(f"[scan] the download failed, and is tried again: {e}")
                    until = time.monotonic() + wait
                    while there() and time.monotonic() < until:
                        time.sleep(0.2)
            if not there():
                return
            got = self._run(job, work, at)
            if not there():
                return
            if got is None or "error" in got:
                raise CodexError(f"No shape: {(got or {}).get('error', 'it stopped')}", (got or {}).get("error") or "other")
            self._finish(job, work, got)
        finally:
            if not w._closing:  # else it goes on after a restart
                shutil.rmtree(work, ignore_errors=True)

    def _fetch(self, at, there):
        class Stopped(CantDo):
            pass

        def going(_, part):
            if not there():
                raise Stopped("stopped")
            at("fetching the part of me that scans", part)
        if self._needs_model():
            u2net.fetch(self.model, going)
        kit = self.kit()
        if kit.is_dir():
            return
        size, sha, where = KIT[_kit_key()]
        self.kits.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.kits, prefix=".new-") as part:
            file, digest, count = Path(part) / "kit.whl", hashlib.sha256(), 0
            with urllib.request.urlopen(FROM + where, timeout=20) as response, file.open("wb") as out:
                while data := response.read(1 << 18):
                    count += len(data)
                    if count > size:
                        break
                    digest.update(data)
                    out.write(data)
                    going("", count / size)
            if count != size or digest.hexdigest() != sha:
                raise CantDo("what came isn't what was asked for")
            with zipfile.ZipFile(file) as z:
                z.extractall(Path(part) / "kit")
            (Path(part) / "kit").replace(kit)
            for old in self.kits.glob("pycolmap-*"):
                if old != kit:
                    shutil.rmtree(old, ignore_errors=True)

    def _run(self, job: dict, work: Path, at) -> dict | None:
        """scan_shape.py, in a program of its own. It is given places inside its own folder, as COLMAP can't read every letter a user's name may have."""
        root = Path(__file__).resolve().parent.parent
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (root, self.kit()))), "PYTHONIOENCODING": "utf-8", "GLOG_minloglevel": "3"}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        with (work / "log.txt").open("wb") as log:
            p = subprocess.Popen([sys.executable, "-P", "-m", "jarvis.scan_shape", ".", str(self.model.resolve())], cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, creationflags=flags)
        self.workshop._stopper(job)(p.kill)
        late = threading.Timer(TAKES, p.kill)
        late.daemon = True
        late.start()
        done = None
        try:
            for line in p.stdout:
                try:
                    got = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(got, dict):
                    continue
                if "done" in got:
                    done = got["done"]
                elif got.get("at") in AT:
                    at(AT[got["at"]], got["part"])
            p.wait()
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()
            timed_out = late.finished.is_set()
            late.cancel()
        if done is None and any(j is job for j in self.workshop.jobs) and not self.workshop._closing:
            print(f"[scan] it stopped: {(work / 'log.txt').read_text(encoding='utf-8', errors='replace')[-800:]}")
            if timed_out:
                raise CodexError("It took too long.", "timeout")
        return done

    def _finish(self, job: dict, work: Path, got: dict):
        from .workshop_solid import NoKernel, build, tidy

        w, long = self.workshop, max(got["size"])
        tall = job["tall"] or UNKNOWN / long
        tall = min(tall, LARGEST * 0.99 / long)
        scan_kept.keep(job["id"], work / "shape.npz")
        how, said = verdict(got)
        design = tidy({"name": job["name"], "about": f"A scan of {'something' if job['name'] == 'Scan' else f'''your {job['name'].lower()}'''}. {how}", "stands": True, "scale": 1,
                       "sizes": [{"name": "height", "value": round(tall, 1), "unit": "mm", "side": "height"}],
                       "parts": [{"name": job["name"], "piece": "", "tone": "gold", "shapes": [f"scan scan_{job['id']} at 0 0 0 high height"]}]})
        try:
            built = build(design)
        except NoKernel as e:
            raise CodexError(str(e), "kernel") from e
        size = "" if job["tall"] else f" A film doesn't show how big it is, so I made it {_say(max(built.size))} at its longest. Tell me how tall it is and I'll put that right."
        outcome = f"{how}{said}{size}"
        with w._lock:
            if not any(j is job for j in w.jobs) or w._closing:
                return
            key = w._start(job["request"], design, built)
            job.update(state="done", ended=w.now().isoformat(timespec="seconds"), design=key, name=w.designs[key]["name"], outcome=outcome, part=1, at="")
            w._save()
        w.finished(job, key, None, f"scanned your {job['name'].lower()}")

    def _wrong(self, job: dict) -> str:
        what = "do that scan" if job["name"].lower().startswith("scan") else f"scan your {job['name'].lower()}"
        return f"I couldn't {what}, {self.user}: {WHY.get(job.get('why'), failures.reason(job.get('why')))}."

    def told(self, job: dict) -> str:
        """How it went, to be said aloud."""
        w, name = self.workshop, job["name"].lower()
        if job["state"] == "failed":
            return self._wrong(job)
        if job.get("design") not in w.designs:
            return f"Your {name} is done, {self.user}."
        w._about(job["design"])
        return f"Your {name} is {'a hologram on my screen' if w.showing() == job['design'] else 'a hologram now'}, {self.user}. {job['outcome']}"

    def drop(self, job: dict):
        """Called off. One he is in the middle of is cleared up by do()."""
        if job.get("scan") and job["state"] == "waiting":
            shutil.rmtree(self._work(job["id"]), ignore_errors=True)

    def clear_up(self):
        """Films whose job is gone, as he was closed in the middle of one that was called off."""
        going = {j["id"] for j in self.workshop.jobs if j.get("scan") and j["state"] in ("waiting", "running")}
        try:
            for f in self.folder.iterdir() if self.folder.is_dir() else ():
                if re.fullmatch(r"[0-9a-f]{12}", f.name) and f.name not in going:
                    shutil.rmtree(f, ignore_errors=True)
        except OSError as e:
            print(f"[scan] {e}")


def verdict(got: dict) -> tuple[str, str]:
    """How well it went, in plain words: (in general, what to know or do better)."""
    sure = got["measured"]
    how = "It came out well, though small details are soft." if sure >= 0.85 else "It's a fair likeness, but parts of it are only an outline." if sure >= 0.6 else "It's a rough likeness: little of its surface could be measured, so most of it is only an outline."
    said = ""
    if got["gap"] > 75:
        said += " One side wasn't filmed, so that side is a guess."
    if got["low"] > 32:
        said += " You filmed it from above only, so its lower part is a guess: go round once more with the phone low."
    elif sure < 0.6:
        said += " Things that are plain, shiny or see-through do that."
    return how, said


def make_scan(cfg, workshop) -> Scanner | None:
    """From `scan:` in config.yaml. On unless it, the workshop or the phone is switched off."""
    if workshop is None:
        return None
    here = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_scans"
    scan_kept.folder = here / "shapes"  # those made before scanning was switched off are designs still
    if not all((cfg.raw.get(part) or {}).get("enabled", True) for part in ("scan", "phone")):
        return None
    it = Scanner(workshop, here, Path(cfg.path((getattr(cfg, "voice", None) or {}).get("voices_dir", "./voices"))))
    workshop.scanner = it
    return it


