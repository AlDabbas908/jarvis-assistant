"""Only the native bin. In particular FOF_ALLOWUNDO alone permits a permanent delete on Windows."""
from __future__ import annotations

import sys
from pathlib import Path


def location(root: Path) -> Path:
    """The only place undo may look for a binned file. Never take a path out of the journal."""
    if sys.platform == "darwin":
        return Path.home() / ".Trash"
    if sys.platform != "win32" or root.drive.startswith("\\\\"):
        raise OSError("no local bin")
    import win32api
    import win32security as security
    import win32file

    if win32file.GetDriveType(root.anchor) != 3:  # fixed local disk
        raise OSError("not a local disk")
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), 8)
    try:
        sid, _ = security.GetTokenInformation(token, security.TokenUser)
    finally:
        token.Close()
    return Path(root.anchor) / "$Recycle.Bin" / security.ConvertSidToStringSid(sid)


class _RecycleOnly:
    """Veto any operation for which the Shell has dropped the recycle flag, including a retry."""
    _public_methods_ = ("StartOperations FinishOperations PreRenameItem PostRenameItem PreMoveItem PostMoveItem "
                        "PreCopyItem PostCopyItem PreDeleteItem PostDeleteItem PreNewItem PostNewItem UpdateProgress "
                        "ResetTimer PauseTimer ResumeTimer").split()
    result = None
    recycled = False

    def __init__(self, path, check):
        from win32com.shell import shell
        self._com_interfaces_ = [shell.IID_IFileOperationProgressSink]
        self.path, self.check = path, check

    def PreDeleteItem(self, flags, item):
        from win32com.shell import shellcon
        from win32com.server.exception import COMException

        try:
            if flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE and item.GetDisplayName(shellcon.SIGDN_FILESYSPATH) == str(self.path) and self.check():
                return
        except Exception:
            pass
        raise COMException(desc="Recycle Bin unavailable", scode=-2147467260)  # E_ABORT

    def PostDeleteItem(self, flags, item, hr, new):
        from win32com.shell import shellcon
        if hr >= 0 and new:  # the Shell says 0x270008 (S_DONT_PROCESS_CHILDREN) for a file it has recycled, not S_OK
            self.recycled = True
            try:
                self.result = Path(new.GetDisplayName(shellcon.SIGDN_FILESYSPATH))
            except Exception:
                pass  # no file name in COM error output

    def _nothing(self, *args):
        pass

    StartOperations = FinishOperations = PreRenameItem = PostRenameItem = PreMoveItem = PostMoveItem = _nothing
    PreCopyItem = PostCopyItem = PreNewItem = PostNewItem = UpdateProgress = ResetTimer = PauseTimer = ResumeTimer = _nothing


def _veto(sink):
    """pywin32 can implement this callback but has no Python client class for it. Keep the native interface as IUnknown."""
    import pythoncom
    from win32com.server.util import wrap
    from win32com.shell import shell

    return wrap(sink).QueryInterface(shell.IID_IFileOperationProgressSink, pythoncom.IID_IUnknown)


def _windows(path, check):
    import pythoncom
    from win32com.shell import shell, shellcon as sc

    pythoncom.CoInitialize()
    try:
        sink = _RecycleOnly(path, check)
        veto = _veto(sink)
        op = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IFileOperation)
        op.SetOperationFlags(0x80000 | sc.FOFX_EARLYFAILURE | sc.FOF_NO_UI | sc.FOF_NO_CONNECTED_ELEMENTS |
                             sc.FOF_NORECURSION)  # FOFX_RECYCLEONDELETE
        item = shell.SHCreateItemFromParsingName(str(path), None, shell.IID_IShellItem)
        op.DeleteItem(item, veto)
        op.PerformOperations()
        if op.GetAnyOperationsAborted() or not sink.recycled:
            raise OSError("Recycle Bin unavailable")
        return sink.result
    finally:
        pythoncom.CoUninitialize()


def recycle(path: Path, check) -> Path | None:
    """None means a confirmed Shell recycle with no physical name. Use the original file ID."""
    try:
        if sys.platform == "darwin":
            from .mac.downloads import recycle as trash
            if check():
                return trash(path)
        elif sys.platform == "win32" and sys.getwindowsversion().major >= 10:
            return _windows(path, check)
    except Exception as e:
        raise OSError("couldn't use the bin") from e
    raise OSError("no bin")
