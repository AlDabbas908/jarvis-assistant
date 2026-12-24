"""`python -m jarvis.mac.setup`: has macOS ask for everything Jarvis needs, once, while the user is there to say yes.

He works without any of them, and says which one is missing when something needs it.
"""
from __future__ import annotations

import time

from ..actions.pc import ActionError
from . import TERMINAL, native, osa


def _microphone() -> bool:
    import sounddevice as sd

    heard = []
    with sd.InputStream(samplerate=16000, channels=1, dtype="int16", callback=lambda data, *_: heard.append(bool(data.any()))):
        for _ in range(120):  # until the question is answered
            time.sleep(0.25)
            if any(heard):
                return True
    return False


def _apps() -> bool:
    osa('tell application "System Events" to get name', timeout=60)
    osa('tell application "Finder" to get name', timeout=60)
    return True


def _calendar() -> bool:
    from .calendar import _Store

    _Store()
    return True


def _keys() -> bool:
    import ApplicationServices as A

    return bool(A.AXIsProcessTrustedWithOptions({A.kAXTrustedCheckOptionPrompt: True}))


def _screen() -> bool:
    return native.may_see() or bool(native.quartz().CGRequestScreenCaptureAccess())


STEPS = (("the microphone, to hear you", _microphone), ("Finder and other apps, to work them for you", _apps), ("your calendar", _calendar),
         ("Accessibility, to type and move windows", _keys), ("Screen Recording, to see your screen", _screen))


def main():
    print(f"\nmacOS will now ask about a few things. Say Allow to each. Where it opens System Settings instead, switch on {TERMINAL}.\n")
    for what, ask in STEPS:
        try:
            ok = ask()
        except (ActionError, Exception) as e:
            print(f"   ({e})")
            ok = False
        print(f" {'✓' if ok else '○'} {what}{'' if ok else ': not yet. Once you have switched it on, it counts from the next start'}")


if __name__ == "__main__":
    main()
