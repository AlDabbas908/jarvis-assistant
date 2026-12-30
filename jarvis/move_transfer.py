"""Deliver only the entries on a reviewed list, over OtherComputer's sealed requests and checked file blobs."""
from __future__ import annotations

import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import downloads_fs, file_io
from .actions.pc import ActionError
from .move_list import document, fingerprint, ordinary, page
from .other_computer import ARRIVE, MOST_BYTES, MOST_FILES, MOST_WAIT, CantDo, _free

_ID = re.compile("[0-9a-f]{16}")
_SHA = re.compile("[0-9a-f]{64}")


def check(items):
    """Validate the whole list before the first open, even though the request is sealed."""
    if not isinstance(items, list) or not 1 <= len(items) <= 500:
        raise CantDo("I can move up to 500 things at once.")
    copies, versions = [], set()
    for item in items:
        if (not isinstance(item, dict) or not _SHA.fullmatch(str(item.get("version"))) or item["version"] in versions
                or not isinstance(item.get("app"), str) or type(item.get("front")) is not bool):
            raise CantDo("I couldn't verify that list.")
        versions.add(item["version"])
        if "url" in item:
            if set(item) != {"app", "version", "front", "url", "title"} or not page(item["url"], item["title"]):
                raise CantDo("That isn't an ordinary web page.")
        else:
            if (set(item) != {"app", "version", "front", "name", "size", "root", "relative", "place"}
                    or not document(item["name"]) or type(item["size"]) is not int or item["size"] < 0
                    or type(item["place"]) is not int or not 0 <= item["place"] <= 2**31 - 1
                    or not isinstance(item["root"], str) or not isinstance(item["relative"], str)):
                raise CantDo("That isn't a document I can open.")
            if not item["root"]:
                copies.append(item)
    if len(copies) > MOST_FILES or sum(d["size"] for d in copies) > MOST_BYTES:
        raise CantDo(f"I can copy up to {MOST_FILES} files and {MOST_BYTES // 1_000_000} MB in one move. Leave some out first.")
    return copies


@dataclass
class Receipt:
    """One move may have several fresh requests, for example if the answer never arrived."""
    digest: str
    until: float
    folder: Path | None = None
    saved: dict = field(default_factory=dict)
    opened: set = field(default_factory=set)
    before: set | None = None
    result: dict | None = None


class Transfer:
    def __init__(self, other, eyes):
        self.other, self.eyes = other, eyes
        self.receipts = {}
        self.expected = None

    def _check_guest(self):
        if self.other.visiting():
            raise CantDo("Guest mode is on. End the visit first.")

    def returning(self, message):
        """A pull travels out as 'bring' and comes back as an ordinary transfer, even while we're waiting for it."""
        return bool(self.expected and message.get("back") is True and message.get("op") == "open"
                    and self.expected == (message.get("trip"), fingerprint(message.get("items")))
                    and "move" in self.other._waiting.values())

    def send(self, work, items, trip, telling, link, *, back=False, retry=False):
        other = self.other
        self._check_guest()
        blobs, files = [], {}
        try:
            for item in check(items):
                version = item["version"]
                path = work.paths[version]
                token = secrets.token_hex(8)
                tmp = other.shared.path.with_name(f".jarvis_{token}.blob")
                blobs.append((tmp, f"{other.me}.{token}.blob"))
                sha = other._copy(path, tmp, checked_size=item["size"])
                if fingerprint([str(path), downloads_fs.stamp(path)]) != version or tmp.stat().st_size != item["size"]:
                    raise CantDo("A file changed before I could send it. Ask me for a fresh list.")
                files[version] = dict(blob=token, sha=sha)
            other.ready()
            self._check_guest()
            if other.move._link() != link:
                raise CantDo("The computer link changed. Nothing moved.")
            return other._send("move", telling, blobs, quietly=back, op="open", trip=trip, items=items, files=files, back=back, retry=retry)
        finally:
            # _send owns blobs in transit, including while it waits in the background.
            # A staging copy can still be here if the link was busy or failed before acknowledgement.
            for tmp, _ in blobs:
                tmp.unlink(missing_ok=True)

    def receive(self, m):
        self._check_guest()
        other, items, trip = self.other, m["items"], m["trip"]
        if not _ID.fullmatch(trip) or (m["back"] and not self.returning(m)):
            raise CantDo("That isn't the move I asked for.")
        copies = check(items)
        if set(m["files"]) != {d["version"] for d in copies} or any(
                not _ID.fullmatch(f["blob"]) or not _SHA.fullmatch(f["sha"]) for f in m["files"].values()):
            raise CantDo("Those files don't match the list.")
        digest = fingerprint([items, {v: f["sha"] for v, f in m["files"].items()}])
        self.receipts = {k: r for k, r in self.receipts.items() if r.until > other.clock()}
        if m.get("retry") and trip not in self.receipts:
            raise CantDo("I no longer know how far that move got. Please check what is open.")
        receipt = self.receipts.setdefault(trip, Receipt(digest, other.clock() + 2 * MOST_WAIT))
        if receipt.digest != digest:
            raise CantDo("That list has changed.")
        if receipt.result:
            return receipt.result
        roots = self.eyes.roots() if any(d.get("root") for d in items) else {}
        for d in items:
            if d.get("root"):
                self.eyes.shared_file(d, roots)  # check all shared paths before copying or opening anything
        if copies:
            self._save(m, copies, receipt)
        return self._open(m, receipt, roots)

    def _save(self, m, copies, receipt):
        other = self.other
        if not receipt.folder:
            into = other.downloads or downloads_fs.downloads()
            if shutil.disk_usage(into).free < 2 * sum(d["size"] for d in copies) + 200_000_000:
                raise CantDo("There isn't enough room for the copies.")
            host = "Windows PC" if other.shared.mac else "Mac"
            folder = _free(into, f"Work from {host} {datetime.fromtimestamp(other.clock()):%Y-%m-%d %H-%M}")
            folder.mkdir(mode=0o700)
            receipt.folder = folder
        until = other.clock() + ARRIVE
        for item in copies:
            version = item["version"]
            if version in receipt.saved:
                continue
            f = m["files"][version]
            there = other.incoming(m["id"], f["blob"], item["size"], until)
            if not other._only_them() or there.is_symlink() or receipt.folder.is_symlink():
                raise CantDo("I couldn't verify that transfer.")
            # Only publish a verified file, exclusively, even if a newer one arrives at the last moment.
            part = receipt.folder / f".{secrets.token_hex(12)}.part"
            try:
                if other._copy(there, part, checked_size=item["size"]) != f["sha"]:
                    raise CantDo("A copy was damaged on the way.")
                dest = _free(receipt.folder, item["name"])
                file_io.sync(part)
                if not other._only_them() or receipt.folder.is_symlink():
                    raise CantDo("I couldn't verify that transfer.")
                self._check_guest()
                file_io.claim(part, dest)
            finally:
                part.unlink(missing_ok=True)
            receipt.saved[version] = (dest, ordinary(dest))

    def _open(self, m, receipt, roots):
        other, items = self.other, m["items"]
        self._check_guest()
        pages = [d for d in items if "url" in d]
        docs = [d for d in items if "name" in d]
        active = next((d for d in items if d["front"]), None)
        # Preserve tab order. A foreground document opens last, a foreground tab is selected in place.
        order = sorted(docs, key=lambda d: d["front"])
        order = order + pages if active in pages else pages + order
        if pages and receipt.before is None and self.eyes.browser:
            receipt.before = {t.identity for t in self.eyes.browser.scan()[0]}
        for d in order:
            key = d["version"]
            if key in receipt.opened:
                continue
            if m["id"] not in other._there or other._stop.is_set() or m["from"] != other._them or not other._only_them():
                raise CantDo("The link changed during the move.")
            self._check_guest()
            if "url" in d:
                other.open_page(d["url"])
            else:
                if d["root"]:
                    path = self.eyes.shared_file(d, roots)
                else:
                    path, stamp = receipt.saved[key]
                    if not self.eyes.allowed(path) or downloads_fs.stamp(path) != stamp:
                        raise CantDo("A copy changed here. I've left it alone.")
                self._check_guest()
                other.open_file(str(path))
            receipt.opened.add(key)
            if d is active and d.get("place") and self.eyes.place:
                for _ in range(6):  # the application may still be opening the document
                    self._check_guest()
                    if self.eyes.place.go_to(str(path), d["place"]):
                        break
                    time.sleep(.2)
        focus, signin = True, False
        if pages:
            focus, signin = self._tabs(receipt.before, pages, active if active in pages else None)
        receipt.result = dict(moved=True, focus=focus, copies=len(receipt.saved), pages=len(pages), signin=signin)
        return receipt.result

    def _tabs(self, before, pages, active):
        """Look only among newly opened tabs for a sign-in prompt and the requested foreground page."""
        focus = not active or active is pages[-1]
        browser = self.eyes.browser
        if not browser or before is None:
            return focus, False
        try:
            for _ in range(5):
                self._check_guest()
                fresh = [t for t in browser.scan()[0] if t.identity not in before]
                if len(fresh) >= len(pages):
                    break
                time.sleep(.1)
            signin = any(re.search(r"sign[ -]?in|log[ -]?in|\bsso\b|accounts?\.", t.title + " " + t.url, re.I) for t in fresh)
            if not focus and hasattr(browser, "focus"):
                i = pages.index(active)
                # Windows only gives the address of a selected tab. Check the expected slot first.
                if i < len(fresh):
                    fresh.insert(0, fresh.pop(i))
                self._check_guest()
                focus = any(browser.focus(t, active["url"]) for t in fresh if not t.url or t.url == active["url"])
            return focus, signin
        except (ActionError, OSError, RuntimeError, ValueError):
            return focus, False
