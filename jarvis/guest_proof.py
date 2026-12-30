"""Local proof for guest mode. Only the worker touches LocalAuthentication or receives a PIN."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path

# Windows PowerShell 5.1 can await WinRT operations through System.Runtime.WindowsRuntime.
_HELLO = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$verifier = [Windows.Security.Credentials.UI.UserConsentVerifier,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]
$task = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
"""
_CHECK = """
$type = [Windows.Security.Credentials.UI.UserConsentVerifierAvailability,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]
$op = $verifier::CheckAvailabilityAsync()
"""
_VERIFY = """
$type = [Windows.Security.Credentials.UI.UserConsentVerificationResult,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]
$op = $verifier::RequestVerificationAsync('End Jarvis guest mode')
"""
_RESULT = """
$result = $task.MakeGenericMethod($type).Invoke($null, @($op)).GetAwaiter().GetResult()
[Console]::Write($result.ToString())
"""


def _run(args, expected, timeout, data=None):
    try:
        result = subprocess.run(args, input=data, stdin=subprocess.DEVNULL if data is None else None,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
                                cwd=Path(__file__).resolve().parents[1], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.returncode == 0 and result.stdout == expected
    except (OSError, subprocess.SubprocessError):
        return False


def biometric(check=False):
    timeout = 8 if check else 45
    if sys.platform == "win32":
        import ctypes

        system = ctypes.create_unicode_buffer(32768)
        if not ctypes.windll.kernel32.GetSystemDirectoryW(system, len(system)):
            return False
        exe = Path(system.value) / "WindowsPowerShell/v1.0/powershell.exe"
        return _run([str(exe), "-NoProfile", "-NonInteractive", "-Command", _HELLO + (_CHECK if check else _VERIFY) + _RESULT],
                    b"Available" if check else b"Verified", timeout)
    if sys.platform == "darwin":
        return _worker("check" if check else "touch", timeout)
    return False


def _worker(what, timeout, data=None):
    return _run([sys.executable, "-m", "jarvis.guest_proof", what], b"Verified", timeout, data)


def pin(digits, kept):
    # Neither the typed digits nor the guard's hash belongs on a command line.
    return _worker("pin", 8, json.dumps([digits, kept]).encode())


def _context():
    # Use the PyObjC installed with Quartz. As in mac/photos.py, describe the completion block.
    import objc

    objc.loadBundle("LocalAuthentication", {}, bundle_path="/System/Library/Frameworks/LocalAuthentication.framework", scan_classes=False)
    objc.registerMetaDataForSelector(b"LAContext", b"canEvaluatePolicy:error:", {
        "retval": {"type": b"Z"}, "arguments": {3: {"type_modifier": b"o"}}})
    block = {"retval": {"type": b"v"}, "arguments": {0: {"type": b"^v"}, 1: {"type": b"Z"}, 2: {"type": b"@"}}}
    objc.registerMetaDataForSelector(b"LAContext", b"evaluatePolicy:localizedReason:reply:", {
        "arguments": {4: {"type": b"@?", "callable": block}}})
    return objc.lookUpClass("LAContext").alloc().init()


def _touch(check):
    context = _context()
    if not context.canEvaluatePolicy_error_(2, None)[0]:
        return False
    if check:
        return True
    done = threading.Event()
    verified = False

    def reply(success, error):
        nonlocal verified
        verified = bool(success) and error is None
        done.set()

    context.evaluatePolicy_localizedReason_reply_(2, "End Jarvis guest mode", reply)
    return done.wait(40) and verified


if __name__ == "__main__":
    if sys.argv[1] == "pin":
        from .guard import is_pin

        ok = is_pin(*json.load(sys.stdin))
    else:
        ok = _touch(sys.argv[1] == "check")
    if ok:
        sys.stdout.write("Verified")
