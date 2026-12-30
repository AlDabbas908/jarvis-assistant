"""A recording is kept in Videos or Movies. Only its own file, unchanged since it was saved, can be shared or binned."""
from __future__ import annotations

import os
import re
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from . import clip_video, clips, file_io
from .actions.pc import ActionError
from .conversation import unkept
from .downloads_fs import stamp as file_version
from .mac import IS_MAC
from .messages import app_named


def videos() -> Path:
    from win32com.shell import shell

    return Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Videos, 0, None))


def movies() -> Path:
    return Path.home() / "Movies"


def local(brain):
    return not (brain.on_schedule or brain.away_speaker is not None or brain.perhaps_not_me or brain.always_allow.standing_in
                or brain.actions and brain.actions.last_moment.source not in ("", "voice", "typed"))


def new_file(folder: Path, *, source: Path | None = None, staging=False) -> Path:
    # The capture guard accepts only ordinary, non-hidden files. Leave interrupted fragments recoverable.
    label = "Screen recording in progress" if staging else "Screen recording"
    stem = f"{label} {datetime.now():%Y-%m-%d %H-%M-%S}"
    for n in range(100):
        path = folder / (stem + (f" ({n})" if n else "") + (source.suffix if source else ".mp4"))
        try:
            if source:
                file_io.publish(source, path)  # completed movie, never replace another file
            else:
                path.touch(mode=0o600, exist_ok=False)
            return path
        except FileExistsError:
            pass
    raise ActionError("I couldn't make a new file for that recording.")


def _stamp(path: Path) -> list[int]:
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def _receipt():
    """The installed pywin32 implements this callback on the server side only, so pass it through IUnknown."""
    import pythoncom
    import winerror
    from win32com.server.exception import COMException
    from win32com.server.util import wrap
    from win32com.shell import shell, shellcon

    class Receipt:
        _com_interfaces_ = [shell.IID_IFileOperationProgressSink]
        _public_methods_ = ["PreDeleteItem", "PostDeleteItem"]
        item = None

        def PreDeleteItem(self, flags, item):
            if not flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE:
                raise COMException(scode=winerror.E_ABORT)

        def PostDeleteItem(self, flags, item, result, recycled):
            if recycled:
                self.item = [part.hex() for part in shell.SHGetIDListFromObject(recycled)]

    receipt = Receipt()
    return receipt, wrap(receipt, pythoncom.IID_IUnknown)


def recycle(path: Path):
    """Ask the Shell for the actual recycled item's ID. Refuse an operation that would bypass the bin."""
    if IS_MAC:
        from .mac.downloads import recycle as trash

        trash(path)
        return None  # Finder handles restoring it
    import pythoncom
    from win32com.shell import shell, shellcon

    pythoncom.CoInitialize()
    try:
        operation = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IFileOperation)
        operation.SetOperationFlags(0x80000 | 0x20000000 | shellcon.FOF_ALLOWUNDO | shellcon.FOFX_EARLYFAILURE | shellcon.FOF_NOERRORUI |
                                    shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT | shellcon.FOF_WANTNUKEWARNING)
        receipt, sink = _receipt()
        item = shell.SHCreateItemFromParsingName(str(path), None, shell.IID_IShellItem)
        operation.DeleteItem(item, sink)
        operation.PerformOperations()
        if operation.GetAnyOperationsAborted() or path.exists():
            raise ActionError("I couldn't put that recording in the Recycle Bin.")
        return receipt.item
    finally:
        pythoncom.CoUninitialize()


def restore(path: Path, item):
    import pythoncom
    from win32com.shell import shell, shellcon

    pythoncom.CoInitialize()
    try:
        recycled = shell.SHCreateItemFromIDList([bytes.fromhex(part) for part in item], shell.IID_IShellItem)
        folder = shell.SHCreateItemFromParsingName(str(path.parent), None, shell.IID_IShellItem)
        operation = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IFileOperation)
        operation.SetOperationFlags(shellcon.FOFX_EARLYFAILURE | shellcon.FOF_NOERRORUI | shellcon.FOF_SILENT)
        operation.MoveItem(recycled, folder, path.name, None)
        operation.PerformOperations()
        if operation.GetAnyOperationsAborted() or not path.is_file():
            raise ActionError("I couldn't restore that screen recording.")
    finally:
        pythoncom.CoUninitialize()


class Recording(clips.Clip):
    def __init__(self, path: Path, seconds: int, *, what="screen recording"):
        super().__init__(path, "", seconds, time.time())
        self.what = what
        self.stamp = _stamp(path)
        self.version = self._version(path)
        self.copy = self.small_stamp = None

    @property
    def called(self) -> str:
        return f"your {self.what}"

    def protect(self, runner):
        """Do not allow a standing approval or a parked question to release a movie."""
        from .personality import normalize

        runner.bind_message()
        p = runner.pending
        original, until, approved = p.run, p.expires, False

        def check(text):
            nonlocal approved
            approved = runner.pending is p and not p.parked and normalize(text) in ("yes", "yes please")

        def go():
            nonlocal approved
            if not approved or p.parked or time.time() > until:
                return "Please ask again and say yes to that recording."
            approved = False
            return original()

        p.adjust, p.run, p.allow = check, go, ""

    def _version(self, path):
        try:
            return file_version(path)
        except OSError:
            raise ActionError(f"That {self.what} has changed or is no longer available.") from None

    def check(self):
        if not self.path.is_file():
            raise ActionError(f"That {self.what} isn't there any more.")
        if self._version(self.path) != self.version:
            raise ActionError(f"That {self.what} has changed since I saved it, so I've left it.")

    def forget_copy(self):
        if self.copy:
            self.copy.cleanup()
            self.copy = self.small = self.small_stamp = None

    def attachment(self) -> Path:
        if self.small is None:
            return self.path
        if not self.small.is_file() or self.small.is_symlink() or self._version(self.small) != self.small_stamp:
            raise ActionError("The smaller copy has changed, so I didn't send it.")
        return self.small


_WHICH = re.compile(r"\b(?:my|the|that|this)(?: last| latest)? (?:screen |window )?recording\b", re.I)
_CUT = re.compile(r"(?:cut|cut off|trim off) (?:the )?first [\w .-]+? ?(?:seconds?|minutes?|secs?|mins?|s)(?: off)?", re.I)
_DELETE = re.compile(r"(?:delete|remove|bin|throw away|trash) the clip", re.I)
_SHOW = re.compile(r"show me|(?:show me|play|open|let me see) (?:it|that|this)", re.I)


def mentions(said, fresh):
    if _WHICH.search(said):
        return True
    if fresh:
        return bool(_SHOW.fullmatch(said) or _CUT.fullmatch(said) or any((m := rx.fullmatch(said)) and m["what"].lower() in ("this", "that", "it") for rx in clips._TO))
    return False


class Recordings:
    """Remember the last one separately from NVIDIA's last game clip."""

    def __init__(self, brain, announce):
        self.brain, self.announce = brain, announce
        self.limit = float((brain.cfg.raw.get("clips") or {}).get("send_mb", 15))
        self.last: Recording | None = None
        self.preparing = None

    def saved(self, path: Path, seconds: int):
        self.last = Recording(path, seconds)
        self.brain.deeds.finished("saved a screen recording", [path])

    def _here(self):
        if not local(self.brain):
            raise ActionError("Ask me at this computer for that recording.")
        if getattr(getattr(self.brain.stage, "lock", None), "up", False) or self.brain.actions and self.brain.actions._locked():
            raise ActionError("Unlock the computer first.")
        if not self.last:
            raise ActionError("I haven't saved a screen recording since I started.")
        self.last.check()
        return self.last

    def handle(self, said: str, fresh: bool):
        explicit = bool(_WHICH.search(said))
        if not explicit and not (fresh and self.last and time.time() - self.last.at < clips.LATELY):
            return None
        if not explicit and _CUT.fullmatch(said):
            from . import media_words

            edit = media_words.understand(said)
            if edit:
                video = self._here()
                if not self.brain.file_jobs:
                    return "Video editing is off. Turn it on in my settings."
                return self.brain.file_jobs.edits.cut_recording(video, edit[0].text)
        if explicit:
            said = _WHICH.sub("the clip", said)
        if explicit and _DELETE.fullmatch(said):
            video = self._here()
            if not self.brain.actions:
                return "I can't move files just now."
            where = "Trash" if IS_MAC else "the Recycle Bin"
            warning = "I can't undo that in Finder. " if IS_MAC else ""
            question = self.brain.actions._ask(f"{warning}Shall I put your screen recording in {where}?", lambda: self._delete(video))
            self.brain.actions.bind_message()  # an earlier answer cannot authorize moving this file to Trash
            video.protect(self.brain.actions)
            return question
        if (explicit and clips._SHOW.fullmatch(said)) or (not explicit and _SHOW.fullmatch(said)):
            video = self._here()
            if said.lower().startswith("where"):
                return f"Your screen recording is in {unkept(video.path.parent.name)}, called {unkept(video.path.stem)}."
            if not self.brain.actions:
                return "I can't open files just now."
            self.brain.actions.pc._start(str(video.path))
            video.at = time.time()
            return "Here's your screen recording."
        for rx in clips._TO:
            m = rx.fullmatch(said)
            if m and (explicit or m["what"].lower() in ("this", "that", "it")):
                return self._send(self._here(), m["who"].strip(), app_named(m["app"] or ""))
        if explicit and clips._BARE.fullmatch(said):
            return "Tell me who to send your screen recording to."
        return None

    def _delete(self, video):
        if self._here() is not video or self.preparing:
            return "I've left it alone. Ask me again when the recording is ready."
        try:
            item = recycle(video.path)
        except Exception:
            return "I couldn't move that recording to Trash." if IS_MAC else "I couldn't put that recording in the Recycle Bin."
        self.last = None
        if IS_MAC:
            self.brain.deeds.did("moved your screen recording to Trash", why="restore it in Finder")
            video.forget_copy()
            return "It's in Trash. You can put it back in Finder."
        how = {"do": "restore_recording", "path": str(video.path), "seconds": video.seconds, "item": item} if item else None
        self.brain.deeds.did("put your screen recording in the Recycle Bin", how, why="Windows didn't tell me where it went in the Recycle Bin")
        video.forget_copy()
        return "It's in the Recycle Bin." if item else "It's in the Recycle Bin, but you'll have to restore it there."

    def undo(self, how):
        path = Path(how["path"])
        if os.path.lexists(path):
            raise ActionError("There's already a file there, so I've left it alone.")
        try:
            restore(path, how["item"])
            self.last = Recording(path, how["seconds"])
        except Exception:
            raise ActionError("I couldn't restore that recording from the Recycle Bin.") from None
        return "I've restored your screen recording."

    def _send(self, video, who, app):
        if not getattr(self.brain.actions, "messages", None):
            return "Messages are switched off in my settings, so I can't send it."
        if clips._GROUP.fullmatch(who):
            return "I can only send it to one person at a time."
        if self.preparing:
            return "I'm still making a smaller copy."
        if video.path.stat().st_size <= self.limit * 1_000_000 or (video.small and video.small.is_file()):
            return self._offer(video, who, app)
        if video.what == "GIF":
            return "That GIF is over your sending limit. Try a shorter stretch."
        self.preparing = threading.Thread(target=self._shrink, args=(video, who, app), name="smaller recording", daemon=True)
        self.preparing.start()
        return f"I'll make a smaller copy of {video.called} and ask before sending it."

    def _shrink(self, video, who, app):
        try:
            video.forget_copy()
            video.copy = tempfile.TemporaryDirectory(prefix="jarvis-send-", ignore_cleanup_errors=True)
            small = Path(video.copy.name) / video.path.name
            if video.what == "edited photo":
                from .file_jobs import run_work, WAIT

                result = run_work({"job": "shrink", "files": [str(video.path)], "to": str(small), "limit": int(self.limit * 1e6)}, WAIT)
                if result.get("error") or not small.is_file() or small.stat().st_size > self.limit * 1e6:
                    raise ValueError("too large")
            else:
                clip_video.shrink_quietly(video.path, small, self.limit)
            video.small, video.small_stamp = small, video._version(small)
            if self.last is not video:
                video.forget_copy()
                said = "There's a newer file now, so I left the old one unsent."
            elif self.brain.actions.awaiting() or self.brain.show_off.covered:  # with a visitor there, nobody would hear it
                said = f"The smaller copy is ready. Ask me to send {video.called} again."
            else:
                said = self._offer(video, who, app)
        except ActionError as e:
            said = str(e)
        except Exception:
            video.forget_copy()
            said = f"I couldn't make {video.called} small enough to send."
        finally:
            self.preparing = None
        self.announce(said)

    def _offer(self, video, who, app):
        def attachment():
            if self._here() is not video:
                raise ActionError("That's no longer the last recording, so I left it.")
            return video.attachment()

        attachment()
        return clips.send_clip(self.brain.actions, video, who, app, attachment,
                               lambda: self.brain.gaming and self.brain.gaming.playing, confirm_discord=True)
