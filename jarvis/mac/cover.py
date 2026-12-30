"""One cover per song, only in party mode. Music gives the picture itself, Spotify gives an address."""
from __future__ import annotations

import re
from http.client import HTTPException, HTTPSConnection

from .. import slow_internet
from ..actions.pc import ActionError
from . import osa

LIMIT = 2_000_000


def cover(track) -> bytes:
    app = track.app
    if app not in ("Spotify", "Music"):
        return b""
    what = "artwork url" if app == "Spotify" else "raw data of artwork 1"
    try:
        art = osa(f'if application "{app}" is not running then return ""\nset expected to item 1 of argv\n'
                  f'tell application "{app}"\ntry\n'
                  'if name of current track is not expected then return ""\n'
                  f'return {what} of current track\nend try\nend tell', track.title, timeout=3)
        if app == "Music":  # AppleScript's «data ....» has a four-letter type before the bytes
            if art.startswith("«data ") and art.endswith("»") and len(art) < 2 * LIMIT + 11:
                picture = bytes.fromhex(art[10:-1])
                if picture.startswith((b"\xff\xd8", b"\x89PNG")):
                    return picture
            return b""
        # Neither an arbitrary address supplied by another app nor a redirect. No search, title or account.
        match = re.fullmatch(r"https://i\.scdn\.co(/image/[a-fA-F0-9]{40})", art)
        if match:
            return slow_internet.lookup(lambda: _picture(match[1]), 3)
    except (ActionError, ValueError, HTTPException, OSError):
        pass  # the player can be closed between getting the name and asking for the cover
    return b""


def _picture(path):
    client = HTTPSConnection("i.scdn.co", timeout=3)
    try:
        client.request("GET", path)
        reply = client.getresponse()
        if reply.status == 200:
            picture = slow_internet.body(reply, LIMIT)
            if len(picture) < LIMIT and picture.startswith((b"\xff\xd8", b"\x89PNG")):
                return picture
        return b""
    finally:
        client.close()
