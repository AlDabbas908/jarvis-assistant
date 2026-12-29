"""Open Apple's AirDrop picker for one file. The user chooses a recipient in the Mac's own window."""
from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from ..actions.pc import ActionError
from ..conversation import unkept
from ..phone_files import allowed

# NSSharingService is asynchronous. Keep its run loop alive while the picker is open.
_PICKER = '''
ObjC.import('AppKit')
let finished = false
ObjC.registerSubclass({
    name: 'AirDropDelegate',
    protocols: ['NSSharingServiceDelegate'],
    methods: {
        'sharingService:didShareItems:': {
            types: ['void', ['id', 'id']], implementation: function () { finished = true }
        },
        'sharingService:didFailToShareItems:error:': {
            types: ['void', ['id', 'id', 'id']], implementation: function () { finished = true }
        }
    }
})
function run(argv) {
    const app = $.NSApplication.sharedApplication
    const service = $.NSSharingService.sharingServiceNamed($.NSSharingServiceNameSendViaAirDrop)
    const files = $([$.NSURL.fileURLWithPath(argv[0])])
    if (!service || !service.canPerformWithItems(files)) throw Error('AirDrop unavailable')
    const delegate = $.AirDropDelegate.alloc.init
    service.delegate = delegate
    app.activateIgnoringOtherApps(true)
    service.performWithItems(files)
    const end = Date.now() + 300000
    while (!finished && Date.now() < end)
        $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.2))
}
'''


def open_picker(path):
    try:
        proc = subprocess.Popen(["/usr/bin/osascript", "-l", "JavaScript", "-e", _PICKER, str(path)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if proc.wait(timeout=1):
            raise ActionError("I couldn't open AirDrop. Check Wi-Fi and Bluetooth on your Mac.")
    except subprocess.TimeoutExpired:
        threading.Thread(target=proc.wait, daemon=True).start()
    except OSError:
        raise ActionError("I couldn't open AirDrop on this Mac.") from None
    return "Choose the device in AirDrop on your Mac. I haven't sent anything."


def offer(brain, what, front, workspace, ask):
    from .. import which_file

    if what.casefold() in ("this", "this file", "this document", "the selected file"):
        kind, paths = front.look() if front else ("", None)
        if kind != "files" or len(paths) != 1:
            return "Select just one file in Finder, then ask me again."
        path = Path(paths[0])
    else:
        file = which_file.one(what, brain.files, brain.ias)
        if not file:
            return "I couldn't find that file. Select it in Finder and ask me again."
        path = Path(file.path)
    stamp = allowed(path, workspace)
    if not stamp:
        return "I can't offer that file over AirDrop."

    def open_it():
        if allowed(path, workspace) != stamp:
            return "That file changed or went away, so I left it alone."
        return open_picker(path)

    return ask(f"Open AirDrop with {unkept(path.name)} in {unkept(path.parent.name)} ({stamp[2]:,} bytes) so you can choose the device?", open_it)
