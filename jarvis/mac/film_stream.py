"""ScreenCaptureKit on macOS 13+. Imported only for an explicitly requested recording."""
from __future__ import annotations

import threading
import time
from collections import deque
from functools import cache

from .. import screen_video
from ..actions.pc import ActionError
from ..app_icon import BUNDLE
from ..windows_capture import GONE
from . import film

FAILED = "Mac screen capture stopped. Check Screen Recording for Terminal."
AUDIO = "I couldn't capture Mac sound. Check Screen & System Audio Recording for Terminal."


class Mix(screen_video.Voice):
    """Two independent clocks for the existing mic tap and the system mix. One mono track for playback and edits."""

    def __init__(self, speaking, clock):
        super().__init__(speaking, clock)
        self.system = screen_video.Voice(lambda: False, clock)

    def listen(self, since):
        super().listen(since)
        self.system.listen(since)

    def through(self, seconds, put):
        import numpy as np

        at = self.samples
        mic, mac = [], []
        super().through(seconds, lambda data, _: mic.append(data))
        self.system.through(seconds, lambda data, _: mac.append(data))
        if mic:
            mixed = np.concatenate(mic).astype(np.int32) + np.concatenate(mac).astype(np.int32)
            put(np.clip(mixed, -32768, 32767).astype(np.int16), at)


def _audio(cm, sample):
    """SCStream delivers uncompressed mono Float32. Refuse an unexpected format instead of writing noise."""
    import numpy as np

    desc = cm.CMAudioFormatDescriptionGetStreamBasicDescription(cm.CMSampleBufferGetFormatDescription(sample))
    rate, kind, flags, _, _, _, channels, bits, _ = desc
    if kind != int.from_bytes(b"lpcm", "big") or not flags & 1 or flags & 2 or bits != 32 or channels != 1 or rate != screen_video.RATE:
        raise ActionError(AUDIO)
    block = cm.CMSampleBufferGetDataBuffer(sample)
    count = cm.CMSampleBufferGetNumSamples(sample)
    if not block or not 0 < count <= screen_video.RATE:
        raise ActionError(AUDIO)
    error, data = cm.CMBlockBufferCopyDataBytes(block, 0, count * 4, None)
    if error:
        raise ActionError(AUDIO)
    pcm = np.frombuffer(data, "<f4")
    if not np.isfinite(pcm).all():
        raise ActionError(AUDIO)
    return (pcm.clip(-1, 1) * 32767).astype(np.int16)


def _frame(q, pixel):
    import av
    import numpy as np

    if q.CVPixelBufferGetPixelFormatType(pixel) != q.kCVPixelFormatType_32BGRA or q.CVPixelBufferLockBaseAddress(pixel, 1):
        raise ActionError(FAILED)
    try:
        h, w, stride = q.CVPixelBufferGetHeight(pixel), q.CVPixelBufferGetWidth(pixel), q.CVPixelBufferGetBytesPerRow(pixel)
        data = q.CVPixelBufferGetBaseAddress(pixel).as_buffer(h * stride)
        pixels = np.ndarray((h, w, 4), np.uint8, buffer=data, strides=(stride, 4, 1))
        return av.VideoFrame.from_ndarray(pixels, format="bgra")
    finally:
        q.CVPixelBufferUnlockBaseAddress(pixel, 1)


@cache
def _output_class():
    import objc
    from Foundation import NSObject

    class JarvisFilmOutput(NSObject, protocols=[objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]):
        def stream_didOutputSampleBuffer_ofType_(self, stream, sample, kind):
            if (owner := self.owner) is not None:
                owner.receive(sample, kind)

        def stream_didStopWithError_(self, stream, error):
            if (owner := self.owner) is not None:
                owner.error = FAILED

    return JarvisFilmOutput


def _filter(sc, content, desk, config):
    """A desktop-independent window never includes a covering window. Regions are in display points."""
    t = desk.target
    if t.window:
        window = next((w for w in content.windows() if w.windowID() == t.window and w.owningApplication()
                       and w.owningApplication().processID() == t.pid), None)
        if window is None:
            raise ActionError(GONE)
        frame = window.frame()
        w, h = int(frame.size.width), int(frame.size.height)
        result = sc.SCContentFilter.alloc().initWithDesktopIndependentWindow_(window)
    else:
        display = next((d for d in content.displays() if d.displayID() == t.display), None)
        if display is None:
            raise ActionError(FAILED)
        omit = [a for a in content.applications() if a.processID() == desk.sign_pid or film.excluded(a.applicationName() or "", a.processID())
                or a.bundleIdentifier() in {BUNDLE, "com.apple.notificationcenterui", "com.apple.UserNotificationCenter"}]
        desk.omitted = {a.processID() for a in omit}
        result = sc.SCContentFilter.alloc().initWithDisplay_excludingApplications_exceptingWindows_(display, omit, [])
        left, top, right, bottom = desk.crop
        w, h = right - left, bottom - top
        if desk.crop != t.full:
            config.setSourceRect_(((left, top), (w, h)))
    if w <= 0 or h <= 0 or result is None:
        raise ActionError(FAILED)
    width, height = screen_video.size(w, h)
    config.setWidth_(width)
    config.setHeight_(height)
    return result


def _wait(start, check):
    done, answer = threading.Event(), []

    def complete(*args):
        answer.extend(args)
        done.set()

    start(complete)
    until = time.monotonic() + 4
    while not done.wait(0.08):
        if time.monotonic() >= until:
            raise ActionError(FAILED)
        check()
    if not answer or answer[-1] is not None:
        raise ActionError(FAILED)
    return answer[0]


class Stream:
    def __init__(self, desk, sound, check):
        import Quartz as q
        import objc

        from . import film_frameworks

        sc, cm = film_frameworks.load()
        self.cm, self.q, self.sc = cm, q, sc
        self.sound, self.error = sound, ""
        self.frames = deque(maxlen=1)  # don't hold the compositor's pool, even if encoding falls behind
        self.last_audio = None
        with objc.autorelease_pool():
            content = _wait(lambda callback: sc.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
                False, False, callback), check)
            config = sc.SCStreamConfiguration.alloc().init()
            which = _filter(sc, content, desk, config)
            config.setPixelFormat_(q.kCVPixelFormatType_32BGRA)
            config.setMinimumFrameInterval_(cm.CMTimeMake(1, screen_video.FPS))
            config.setShowsCursor_(True)
            config.setCapturesAudio_(bool(sound))
            kinds = [sc.SCStreamOutputTypeScreen]
            if sound:
                config.setExcludesCurrentProcessAudio_(True)
                config.setSampleRate_(screen_video.RATE)
                config.setChannelCount_(1)
                kinds.append(sc.SCStreamOutputTypeAudio)
            self.queue = sc.dispatch_queue_create(b"local.jarvis.recording", None)
            self.output = _output_class().alloc().init()
            self.output.owner = self
            self.stream = sc.SCStream.alloc().initWithFilter_configuration_delegate_(which, config, self.output)
            try:
                for kind in kinds:
                    ok, error = self.stream.addStreamOutput_type_sampleHandlerQueue_error_(self.output, kind, self.queue, None)
                    if not ok or error:
                        raise ActionError(AUDIO if sound else FAILED)
                check()
                _wait(self.stream.startCaptureWithCompletionHandler_, check)
                self.last_audio = time.monotonic()
            except BaseException:
                self.close()
                raise

    def receive(self, sample, kind):
        try:
            if kind == self.sc.SCStreamOutputTypeScreen:
                pixel = self.cm.CMSampleBufferGetImageBuffer(sample)
                if pixel is not None:
                    self.frames.append(pixel)
            elif kind == self.sc.SCStreamOutputTypeAudio and self.sound:
                self.sound.tap(_audio(self.cm, sample))
                self.last_audio = time.monotonic()
        except Exception:
            self.error = AUDIO if kind == self.sc.SCStreamOutputTypeAudio else FAILED

    def read(self):
        if self.error:
            raise ActionError(self.error)
        if self.sound and time.monotonic() - self.last_audio > 4:
            raise ActionError(AUDIO)
        return _frame(self.q, self.frames.pop()) if self.frames else None

    def close(self):
        self.output.owner = None
        done = threading.Event()
        try:
            self.stream.stopCaptureWithCompletionHandler_(lambda error: done.set())
            if not done.wait(3):
                raise ActionError(FAILED)
        finally:
            self.frames.clear()
            self.stream = None
