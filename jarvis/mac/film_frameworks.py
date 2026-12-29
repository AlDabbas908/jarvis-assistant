"""Only the macOS 13+ recording calls missing from our installed Quartz and Cocoa bridges.

Let PyObjC handle ownership, Objective-C methods and CoreVideo. Describe the C functions,
sample types and asynchronous blocks that the Objective-C runtime can't infer itself.
"""
from functools import cache
from types import SimpleNamespace


def _block(objects):
    args = {0: {"type": b"^v"}}  # the block itself, then the completion handler's arguments
    args.update({i + 1: {"type": b"@"} for i in range(objects)})
    return {"callable": {"retval": {"type": b"v"}, "arguments": args}}


def _screen(objc):
    register = objc.registerMetaDataForSelector
    # Both output methods are optional protocol methods. PyObjC otherwise guesses object arguments.
    register(b"NSObject", b"stream:didOutputSampleBuffer:ofType:", {
        "retval": {"type": b"v"}, "arguments": {2: {"type": b"@"}, 3: {"type": b"^{opaqueCMSampleBuffer=}"}, 4: {"type": b"q"}}})
    register(b"NSObject", b"stream:didStopWithError:", {
        "retval": {"type": b"v"}, "arguments": {2: {"type": b"@"}, 3: {"type": b"@"}}})
    register(b"SCShareableContent", b"getShareableContentExcludingDesktopWindows:onScreenWindowsOnly:completionHandler:",
             {"arguments": {2: {"type": b"Z"}, 3: {"type": b"Z"}, 4: _block(2)}})
    for name in (b"startCaptureWithCompletionHandler:", b"stopCaptureWithCompletionHandler:"):
        register(b"SCStream", name, {"arguments": {2: _block(1)}})
    register(b"SCStream", b"addStreamOutput:type:sampleHandlerQueue:error:",
             {"retval": {"type": b"Z"}, "arguments": {5: {"type_modifier": b"o"}}})
    for name in (b"setShowsCursor:", b"setCapturesAudio:", b"setExcludesCurrentProcessAudio:"):
        register(b"SCStreamConfiguration", name, {"arguments": {2: {"type": b"Z"}}})
    classes = ("SCShareableContent", "SCStreamConfiguration", "SCContentFilter", "SCStream")
    found = {name: objc.lookUpClass(name) for name in classes}
    # libdispatch is part of libSystem. A serial queue releases each sample before the next callback.
    objc.loadBundleFunctions(None, found, [
        ("dispatch_queue_create", b"@^t@", "", {"retval": {"already_retained": True},
         "arguments": {0: {"c_array_delimited_by_null": True, "type_modifier": b"n"}}}),
    ])
    return SimpleNamespace(**found, SCStreamOutputTypeScreen=0, SCStreamOutputTypeAudio=1)


def _media(objc, bundle):
    sample, block, desc = b"^{opaqueCMSampleBuffer=}", b"^{OpaqueCMBlockBuffer=}", b"^{opaqueCMFormatDescription=}"
    found = {}
    for ref, encoding in (("CMSampleBuffer", sample), ("CMBlockBuffer", block), ("CMFormatDescription", desc)):
        getter = ref + "GetTypeID"
        objc.loadBundleFunctions(bundle, found, [(getter, b"Q")])
        objc.registerCFSignature(ref + "Ref", encoding, found[getter]())
    objc.loadBundleFunctions(bundle, found, [
        ("CMTimeMake", b"{CMTime=qiIq}qi"),
        ("CMSampleBufferGetImageBuffer", b"^{__CVBuffer=}" + sample),
        ("CMSampleBufferGetFormatDescription", desc + sample),
        ("CMSampleBufferGetDataBuffer", block + sample),
        ("CMSampleBufferGetNumSamples", b"q" + sample),
        ("CMAudioFormatDescriptionGetStreamBasicDescription", b"^{AudioStreamBasicDescription=dIIIIIIII}" + desc,
         "", {"retval": {"deref_result_pointer": True}}),
        ("CMBlockBufferCopyDataBytes", b"i" + block + b"QQ^v", "",
         {"arguments": {3: {"c_array_length_in_arg": 2, "type_modifier": b"o"}}}),
    ])
    return SimpleNamespace(**found)


@cache
def load():
    import objc
    from Foundation import NSBundle

    def framework(name):
        bundle = NSBundle.bundleWithPath_(f"/System/Library/Frameworks/{name}.framework")
        if bundle is None or not bundle.load():
            raise ImportError(name)
        return bundle

    framework("ScreenCaptureKit")
    media = _media(objc, framework("CoreMedia"))
    return _screen(objc), media
