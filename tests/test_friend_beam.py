"""Files straight to a friend's Jarvis (friend_beam.py), between two of them over a real line on this computer: nothing goes or comes without a yes on either side,
it arrives whole or not at all, goes on after a break, and what a friend's copy says can't make anything else happen."""
import hashlib
import os
import time
from collections import namedtuple
from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("iroh")
from test_friend_talk import Both

from jarvis import friend_beam
from jarvis.files import File
from jarvis.friend_beam import KIND, FriendBeam, kind_of, not_taken, read_offer, said_size, understand
from jarvis.friend_line import CHUNK, LineLost, Lines


# ---------- understanding ----------
@pytest.mark.parametrize("said,want", [
    ("Beam this clip to Omar", "send Omar 'this clip'"),
    ("Hey Jarvis, can you beam it over to Omar please", "send Omar 'it'"),
    ("beam Omar my Rocket League clip", "send Omar 'my Rocket League clip'"),
    ("beam over these files to Omar and Sara", "send Omar + Sara 'these files'"),
    ("send my physics video to Omar's Jarvis", "send Omar 'my physics video'"),
    ("send Omar's Jarvis my physics video", "send Omar 'my physics video'"),
    ("send my essay to Omar's computer", "send Omar 'my essay'"),
    ("send this clip to Omar", "send Omar 'this clip' ?"),
    ("share the selected files with Omar", "send Omar 'the selected files' ?"),
    ("how's the clip to Omar going?", "how Omar 'the clip'"),
    ("has Omar got the file yet?", "how Omar 'the file'"),
    ("how long is left?", "how  ''"),
    ("stop sending the clip to Omar", "stop Omar 'sending the clip'"),
    ("cancel the transfer", "stop  'the transfer'"),
    ("take what Omar sent", "take Omar ''"),
    ("open what Omar sent me", "open Omar ''"),
])
def test_what_is_asked(said, want):
    assert repr(understand(said)) == want


@pytest.mark.parametrize("said", [
    "send this clip to Omar on WhatsApp", "send that clip to Omar on Discord", "send this file to Omar by email", "send this clip to the boys", "beam me up", "beam this to my Mac", "send this file to my other computer",
    "send my study routine to Omar's Jarvis", "send a message to Omar's Jarvis", "show me a beam with a weight on it", "send it to Omar", "stop the music", "open my physics IA", "tell Omar's Jarvis I'm late", "send the email to Omar",
    "my physics IA is about a beam", "ask Omar's Jarvis if he has the file", "send an invitation to Omar's Jarvis"])
def test_what_is_left_alone(said):
    assert understand(said) is None


def test_what_things_are():
    assert kind_of("a.MP4") == "a video" and kind_of("a.pdf") == "a PDF" and kind_of("a") == "a file" and kind_of("a.xyz") == "a file"
    assert all(kind_of(f"holiday.{x}").startswith("a program") for x in ("exe", "mp4.exe", "SCR", "docm", "iso", "dmg", "ps1"))
    assert all(map(not_taken, ("a.lnk", "photos.pdf.LNK", "desktop.ini", "a.url", "x.library-ms", "a.webloc", "autorun.inf"))) and not not_taken("a.mp4")
    assert [said_size(n) for n in (5, 3e6, 1.24e9, 1e9, 4.96e10)] == ["less than a megabyte", "3 megabytes", "1.2 gigabytes", "1 gigabyte", "50 gigabytes"]


def test_an_offer_is_read_strictly():
    f = {"name": "a.mp4", "size": 5}
    assert read_offer({"files": [f]}) == [f]
    for files in (None, [], [f] * 21, ["a"], [{"name": "a"}], [{"name": 1, "size": 5}], [{"name": "a", "size": -1}], [{"name": "a", "size": True}], [{"name": "a", "size": 1 << 60}], [{"name": "a", "size": 1.5}], {"a": 1}):
        assert read_offer({"files": files}) is None
    names = [f["name"] for f in read_offer({"files": [{"name": n, "size": 1} for n in ("../../x.exe", "C:\\Windows\\a.dll", "NUL.txt", "a\u202egpj.exe", "..", "a:b.txt", ".bashrc")]})]
    assert names == ["x.exe", "a.dll", "_NUL.txt", "a gpj.exe", "file", "a_b.txt", "bashrc"]


# ---------- two of them ----------
class Two(Both):
    """Lina and Omar, each with a FriendBeam over a real line."""

    def __init__(self, tmp_path, **more):
        super().__init__(tmp_path, **more)
        self.tmp, self.last = tmp_path, None
        for c in (self.lina, self.omar):
            self.put_in(c)

    def put_in(self, c):
        c.down = c.folder / "Downloads"
        c.down.mkdir(exist_ok=True)
        c.game, c.selected, c.opened, c.shown, c.done = None, [], [], [], []
        c.clips = getattr(c, "clips", None) or SimpleNamespace(last=None, clock=lambda: 0.0)
        c.f = SimpleNamespace(opener=c.opened.append, reveal=c.shown.append, found=lambda f: setattr(c, "just", f), just_found=lambda: getattr(c, "just", None), to_send=lambda what, use: None)
        c.just = None
        c.lines = Lines(c.friends, relay=None)
        c.beam = FriendBeam(c.t, c.lines, c.folder / "beams.json", lambda: c.clips, lambda: c.f, lambda: c.selected, lambda: c.game, downloads=c.down, finished=lambda what, files: c.done.append((what, files)))
        talk = c.t.handle
        c.t.handle = lambda text: c.beam.handle(text) or talk(text)

    def restart(self, c):
        c.beam.close()
        c.start()
        self.put_in(c)

    def until(self, sure, seconds=15):
        end = time.monotonic() + seconds
        while not sure():
            assert time.monotonic() < end, (self.lina.beam.beams, self.omar.beam.beams)
            self.carry()
            for c in (self.lina, self.omar):
                c.beam.tend()
            time.sleep(0.02)

    def file(self, name="film.mp4", size=3 * CHUNK + 7):
        p = self.tmp / name
        p.write_bytes(os.urandom(size))
        return p

    def offer(self, *paths, yes=True):
        self.lina.selected = [str(p) for p in paths]
        said = self.lina.says("beam these files to Omar")
        if yes:
            self.lina.says("yes")
            self.carry()
        return said

    def here(self):
        return self.omar.beam.beams and self.omar.beam.beams[-1]["state"] == "here"

    def landed(self):
        return sorted(p.name for p in self.omar.down.rglob("*") if p.is_file())


@pytest.fixture
def b(tmp_path):
    two = Two(tmp_path)
    yield two
    two.lina.beam.close(), two.omar.beam.close()


def same(a, b):
    return hashlib.sha256(a.read_bytes()).digest() == hashlib.sha256(b.read_bytes()).digest()


def test_a_clip_goes_there_whole(b):
    film = b.file("clip 4.mp4", 5 * CHUNK + 3)
    b.lina.clips.last = SimpleNamespace(path=film, game="Rocket League", called="your Rocket League clip", at=0.0)
    said = b.lina.says("send this clip to Omar")
    assert said == "Your Rocket League clip, 5.2 megabytes, would go straight to Omar's Jarvis, at full quality. The two computers connect directly for that, so each learns the other's internet address. Shall I send it?"
    b.carry()
    assert not b.omar.beam.beams  # nothing before the yes
    assert b.lina.says("yes").startswith("Offered, sir. It goes once Omar says yes")
    b.carry()
    asked = b.omar.told()
    assert asked == ("Lina wants to send you a video, called clip 4, 5.2 megabytes. The two computers connect directly for that, so each learns the other's internet address. "
                     "It goes into Downloads, and I won't open it. Shall I take it?")
    assert not b.landed() and b.lina.says("how's the clip to Omar going?").startswith("Omar hasn't said yes")
    assert b.omar.says("yes").startswith("Taking it")
    b.until(b.here)
    b.until(lambda: not b.lina.beam.beams)
    there = b.omar.down / "From Lina" / "clip 4.mp4"
    assert same(film, there) and b.landed() == ["clip 4.mp4"]
    assert b.lina.told() == "Omar has your Rocket League clip now, sir."
    assert b.omar.told() == "What Lina sent is here, sir: a video, called clip 4. It's in Downloads, in From Lina."
    assert not b.omar.opened and b.omar.just.path == str(there) and b.omar.done == [("took a video from Lina", [there])]
    assert b.omar.says("open what Lina sent me") == "Here it is, sir." and b.omar.opened == [str(there)]
    # The next time the address needn't be said again, and nothing is written over.
    assert "internet address" not in b.offer(film)
    assert "internet address" not in b.omar.told()
    b.omar.says("yes")
    b.until(b.here)
    b.until(lambda: len(b.landed()) == 2)
    assert b.landed() == ["clip 4 (2).mp4", "clip 4.mp4"]


def test_a_no_tells_them_nothing(b):
    b.offer(b.file())
    b.omar.told()
    sent = b.kinds()
    assert b.omar.says("no").startswith("Then I've left it")
    b.carry()
    assert b.kinds() == sent and not b.omar.beam.beams and not b.landed() and b.lina.beam.beams[0]["state"] == "offered"
    b.now += timedelta(days=4)
    b.lina.beam.tend()
    assert "never took film.mp4" in b.lina.told() and not b.lina.beam.beams


def test_no_here_sends_nothing(b):
    b.offer(b.file(), yes=False)
    b.lina.says("no")
    b.carry()
    assert not b.lina.beam.beams and not b.omar.beam.beams


def test_several_and_an_empty_one(b):
    files = [b.file("a.txt", 0), b.file("b.bin", CHUNK), b.file("c.pdf", 10)]
    assert b.offer(*files).startswith("3 files, 1 megabyte,")
    assert "wants to send you 3 files, 1 megabyte." in b.omar.told()
    b.omar.says("yes")
    b.until(b.here)
    assert b.landed() == ["a.txt", "b.bin", "c.pdf"] and all(same(f, b.omar.down / "From Lina" / f.name) for f in files)
    assert b.omar.says("open what Lina sent") == "Here's where it is, sir." and b.omar.shown and not b.omar.opened


def test_programs_are_said_and_never_started(b):
    b.offer(b.file("holiday.mp4.exe", 100))
    said = b.omar.told()
    assert "a program, or something that can run one, called holiday.mp4.exe" in said and "only take it if you expected it" in said
    b.omar.says("yes")
    b.until(b.here)
    b.omar.told()
    assert "I leave opening it to you" in b.omar.says("open what Lina sent") and b.omar.shown and not b.omar.opened and b.omar.just is None


def test_a_shortcut_goes_neither_way(b):
    assert "only a shortcut" in b.offer(b.file("a.lnk", 10), yes=False)
    b.lina.friends.send(b.lina.friends.find("Omar"), KIND, {"do": "offer", "id": "ab" * 8, "files": [{"name": "photos.lnk", "size": 10}]})
    b.carry()
    assert "so I won't take it" in b.omar.told() and not b.omar.r.awaiting() and not b.omar.beam.beams


def broken_after(monkeypatch, pieces):
    """The line goes, once, after so many pieces have been sent."""
    left, real = [pieces], friend_beam.FriendBeam._hold_back

    def hold(self, b, n):
        left[0] -= 1
        if left[0] == 0:
            for line in list(self.lines._open.values()):
                line.close()
        real(self, b, n)
    monkeypatch.setattr(friend_beam.FriendBeam, "_hold_back", hold)


def test_it_goes_on_after_a_break(b, monkeypatch):
    monkeypatch.setattr(friend_beam, "WAITS", (0, 0, 0))
    starts, pour = [], FriendBeam._pour
    monkeypatch.setattr(FriendBeam, "_pour", lambda self, x, line, i, f, start: starts.append((i, start)) or pour(self, x, line, i, f, start))
    broken_after(monkeypatch, 24)  # both sides count
    films = [b.file("a.mp4", 2 * CHUNK), b.file("b.mp4", 20 * CHUNK + 1)]
    b.offer(*films)
    b.omar.told(), b.omar.says("yes")
    b.until(b.here)
    b.until(lambda: not b.lina.beam.beams)
    assert starts[:2] == [(0, 0), (1, 0)] and starts[-1][1] > 0  # from where it was
    assert all(same(f, b.omar.down / "From Lina" / f.name) for f in films) and b.landed() == ["a.mp4", "b.mp4"]


def test_it_goes_on_after_both_were_off(b, monkeypatch):
    monkeypatch.setattr(friend_beam, "WAITS", (0, 3600))
    broken_after(monkeypatch, 12)
    film = b.file(size=20 * CHUNK)
    b.offer(film)
    b.omar.told(), b.omar.says("yes")
    b.until(lambda: any(p.suffix == ".part" and p.stat().st_size for p in b.omar.down.rglob("*")) and not b.omar.lines._open and not b.omar.beam._ringing)
    b.restart(b.lina), b.restart(b.omar)
    b.until(b.here)
    assert same(film, b.omar.down / "From Lina" / film.name)


def test_a_damaged_beginning_starts_again(b, monkeypatch):
    film = b.file()
    b.offer(film)
    b.omar.told()
    x = b.omar.beam.beams[0]
    part = b.omar.beam._part(x, 0)
    part.parent.mkdir()
    part.write_bytes(b"not it" * 1000)
    b.omar.says("yes")
    b.until(b.here)
    assert same(film, b.omar.down / "From Lina" / film.name)


def test_a_file_that_changed_is_not_sent(b):
    film = b.file()
    b.offer(film)
    b.omar.told()
    film.write_bytes(b"other")
    b.omar.says("yes")
    b.until(lambda: not b.lina.beam.beams and not b.omar.beam.beams)
    b.until(lambda: not b.landed())
    assert "has changed or gone" in b.lina.told() and "has changed there" in b.omar.told()


def test_changed_before_the_yes(b):
    film = b.file()
    b.offer(film, yes=False)
    film.write_bytes(b"other")
    assert "sent nothing" in b.lina.says("yes") and not b.lina.beam.beams


class Liar:
    """The other end of a line, that says what it likes."""
    direct = True

    def __init__(self, *says):
        self.says, self.said, self.closed = list(says), [], False

    def say(self, words, timeout=0):
        self.said.append(words)

    send = say

    def hear(self, timeout=0):
        if not self.says:
            raise LineLost("over")
        return self.says.pop(0)


@pytest.mark.parametrize("says", [
    [{"file": 0, "from": 0}, b"x" * 11],                                 # more than was offered
    [{"file": 0, "from": 0}, b"x" * 10, b"y"],
    [{"file": 0, "from": 5}],                                            # leaving a hole
    [{"file": 0, "from": -1}], [{"file": 1, "from": 0}], [{"file": 0, "from": "0"}], [b"x"], [{}],
    [{"file": 0, "from": 0}, b"x" * 10, {"sha": "00"}, {"file": 0, "from": 0}, b"x" * 10, {"sha": "00"}],  # not what they say it is
    [{"file": 0, "from": 0}, b"x" * 10, {"sha": None}],
    [{"file": 0, "from": 0}, b"x" * 10],
])
def test_a_lying_sender_leaves_nothing_with_a_name(b, says):
    b.offer(b.file("a.bin", 10))
    b.omar.told()
    x = b.omar.beam.beams[0]
    x["state"] = "taking"
    with pytest.raises(LineLost):
        b.omar.beam._over_the_line(x, Liar(*says))
    assert all(n.endswith(".part") for n in b.landed()) and x["state"] == "taking" and all(p.stat().st_size <= 10 for p in b.omar.down.rglob("*.part"))


@pytest.mark.parametrize("have", [None, [], [0, 0], ["0"], [-1], [11], [True]])
def test_a_lying_receiver_gets_nothing(b, have):
    b.offer(b.file("a.bin", 10))
    line = Liar({"have": have})
    with pytest.raises(LineLost):
        b.lina.beam._over_the_line(b.lina.beam.beams[0], line)
    assert not line.said


def test_what_comes_by_letter_is_bounded(b):
    lina, find = b.lina.friends, lambda: b.lina.friends.find("Omar")
    for n in range(6):
        lina.send(find(), KIND, {"do": "offer", "id": f"{n:016x}", "files": [{"name": "a.txt", "size": 1}]})
    for body in ({}, {"do": "offer"}, {"do": "offer", "id": "../x", "files": []}, {"do": "got", "id": "0" * 16}, {"do": "take", "id": "0" * 16}, {"do": "offer", "id": "0" * 16, "files": [{"name": "b.exe", "size": 9}]}):
        lina.send(find(), KIND, body)
    b.carry()
    assert [(x["id"][-1], x["files"][0]["name"], x["state"]) for x in b.omar.beam.beams] == [("0", "a.txt", "came"), ("1", "a.txt", "came"), ("2", "a.txt", "came")]


def test_called_off(b):
    b.offer(b.file())
    b.omar.told()
    assert b.lina.says("stop sending the file to Omar").startswith("Stopped, sir. Nothing more goes")
    b.carry()
    assert not b.omar.beam.beams and "Lina has called off a video" in " ".join(b.omar.t.news)
    assert "gone" in b.omar.says("yes") and not b.landed()


def test_stopped_by_the_one_who_takes_it(b, monkeypatch):
    b.omar.game, b.omar.beam.pace = "Rocket League", 2.0  # slow enough to stop halfway
    b.offer(b.file(size=20 * CHUNK))
    b.omar.told(), b.omar.says("yes")
    b.until(lambda: any(p.stat().st_size > CHUNK for p in b.omar.down.rglob("*.part")))
    assert b.omar.beam.handle("stop the video") is None and b.omar.beam.handle("stop it") is None and b.omar.beam.handle("cancel the download") is None  # any video's
    said = b.omar.says("how's it going")
    assert "percent there" in said and "holding it back while you play" in said
    at = time.monotonic()
    assert "Nothing more comes" in b.omar.says("stop the transfer")
    assert time.monotonic() - at < 0.4  # he doesn't wait for the disk
    b.until(lambda: not b.lina.beam.beams and not b.landed() and not (b.omar.down / "From Lina").exists())
    assert "Omar has stopped taking film.mp4" in b.lina.told()


def test_no_room(b, monkeypatch):
    usage = namedtuple("usage", "total used free")
    free = [10**9 + 5]
    monkeypatch.setattr(friend_beam.shutil, "disk_usage", lambda p: usage(0, 0, free[0]))
    film = b.file()
    b.offer(film)
    b.omar.told()
    assert "enough room" in b.omar.says("yes") and b.omar.beam.beams[0]["state"] == "came"
    free[0] = 10**12
    assert b.omar.says("take what Lina sent").endswith("Shall I take it?")
    b.omar.says("yes")
    b.until(b.here)
    assert same(film, b.omar.down / "From Lina" / film.name)


def test_the_disk_fills_on_the_way(b, monkeypatch):
    b.offer(b.file())
    b.omar.told()
    real = b.omar.beam._one_in

    def full(*a):
        raise OSError(28, "No space left on device")
    b.omar.beam._one_in = full
    b.omar.says("yes")
    said = []  # it is told a moment after it is written down
    b.until(lambda: said.append(b.omar.told()) or "The disk is full" in said[-1])
    assert b.omar.beam.beams[0]["state"] == "came" and not b.omar.told()
    b.omar.beam._one_in = real
    b.omar.says("take what Lina sent"), b.omar.says("yes")
    b.until(b.here)


def test_a_friend_who_is_gone(b):
    b.offer(b.file())
    b.omar.told()
    b.omar.says("disconnect Lina's Jarvis"), b.omar.says("yes")
    assert not b.omar.beam.beams and not b.omar.beam.known and not b.omar.lines._agreed


def test_not_connected_or_nothing_to_send(b):
    assert b.lina.says("beam this clip to Sara").startswith("I'm not connected with Sara's Jarvis")
    assert b.lina.beam.handle("send this clip to Sara") is None and b.lina.beam.handle("send this clip to Omar") is None  # the old way then
    assert "haven't made a clip" in b.lina.says("beam this clip to Omar") and "don't see which file" in b.lina.says("beam this file to Omar")
    assert "couldn't find my rocks" in b.lina.says("beam my rocks to Omar") and not b.lina.r.awaiting()
    assert "not a whole folder" in b.offer(b.tmp, yes=False)


def test_the_one_he_just_found(b):
    film = b.file()
    b.lina.just = File(str(film), 0, 0)
    assert b.lina.says("beam it to Omar").startswith("Film.mp4, 3.1 megabytes")


@pytest.mark.parametrize("said", ["how's it going", "stop it", "is it there yet", "open what Lina sent me", "take what Lina sent", "how long is left", "is the video done", "how's the download going", "stop the video", "cancel the download",
                                  "send my number to Omar's Jarvis", "beam the lights to red", "don't send it to Omar"])
def test_small_talk_stays_small_talk(b, said):
    b.offer(b.file())
    assert b.lina.beam.handle(said) is None


def test_marked_as_from_the_internet(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(friend_beam, "IS_MAC", True)
    monkeypatch.setattr(friend_beam.subprocess, "run", lambda cmd, **k: asked.append(cmd))
    friend_beam.from_the_internet(tmp_path / "a.part")
    assert asked[0][:3] == ["/usr/bin/xattr", "-w", "com.apple.quarantine"]


@pytest.mark.parametrize("said", ["open the link Lina sent me", "play the song Lina sent me", "show me the photo Lina sent", "play Lina's video", "show me the email Lina sent"])
def test_what_else_a_friend_sent_is_left_alone(b, said):
    b.offer(b.file())
    b.omar.told(), b.omar.says("yes")
    b.until(b.here)
    assert b.omar.beam.handle(said) is None and b.omar.beam.handle("open the video Lina sent me") == "Here it is, sir."


def test_a_question_about_something_else_keeps_its_answer(b):
    b.offer(b.file())
    b.lina.r._ask("Shall I send your message to Omar?", lambda: "Sent.", sending=True)
    assert b.lina.beam.handle("stop sending it to Omar") is None and b.lina.beam.handle("how's the clip to Omar going?") is None and b.lina.beam.beams


def test_nothing_stays_agreed_to_afterwards(b):
    for n in range(2):
        b.offer(b.file(size=5))
        b.omar.told(), b.omar.says("yes")
        b.until(lambda: b.here() and not b.lina.beam.beams)
        b.omar.told()
    assert not b.lina.lines._agreed and not b.omar.lines._agreed and not b.lina.beam._done and not b.omar.beam._done


def test_the_line_goes_at_the_very_end(b):
    b.offer(b.file("a.bin", 10))
    b.omar.told()
    x = b.omar.beam.beams[0]
    x["state"] = "taking"

    class Gone(Liar):
        def say(self, words, timeout=0):
            if "ok" in words:
                raise LineLost("gone")
    data = (b.tmp / "a.bin").read_bytes()
    with pytest.raises(LineLost):
        b.omar.beam._over_the_line(x, Gone({"file": 0, "from": 0}, data, {"sha": hashlib.sha256(data).hexdigest()}))
    assert b.here() and b.landed() == ["a.bin"] and b.omar.done
    b.lina.beam.beams[0]["state"] = "going"
    b.carry()
    assert not b.lina.beam.beams  # it has heard by letter


def test_stopped_with_one_of_them_here(b):
    b.offer(b.file("a.bin", 10), b.file("b.bin", 10))
    b.omar.told()
    x = b.omar.beam.beams[0]
    x["state"] = "taking"
    data = (b.tmp / "a.bin").read_bytes()
    with pytest.raises(LineLost):
        b.omar.beam._over_the_line(x, Liar({"file": 0, "from": 0}, data, {"sha": hashlib.sha256(data).hexdigest()}, {"file": 1, "from": 0}, b"123"))
    assert "here whole stay in Downloads" in b.omar.says("stop the transfer from Lina")
    assert b.landed() == ["a.bin"] and [w for w, _ in b.omar.done] == ["took 1 of the files Lina was sending"]


def test_next_to_nothing_is_not_kept_going(b):
    b.offer(b.file("a.bin", 5000))
    b.omar.told()
    x, clock = b.omar.beam.beams[0], [0.0]
    x["state"] = "taking"
    b.omar.beam.clock = lambda: clock.__setitem__(0, clock[0] + 59) or clock[0]
    line = Liar({"file": 0, "from": 0}, *[b"x"] * 4000)
    with pytest.raises(LineLost, match="next to nothing"):
        b.omar.beam._over_the_line(x, line)
    assert len(line.says) > 3900


def test_asking_for_it_over_and_over(b):
    b.offer(b.file("a.bin", 10))
    x = b.lina.beam.beams[0]
    x["given"] = 10**9
    b.lina.beam._over_the_line(x, Liar({"have": [0]}))
    assert not b.lina.beam.beams and "keeps asking" in b.lina.told()


def test_it_ends_after_its_time_even_with_a_line_on(b):
    b.offer(b.file())
    b.omar.told()
    x = b.omar.beam.beams[0]
    x["state"] = "taking"
    b.omar.lines._open[x["who"], KIND, x["id"]] = SimpleNamespace(close=lambda: None)
    b.now += timedelta(days=3, minutes=5)
    b.omar.beam.tend()
    assert not b.omar.beam.beams


def test_a_name_taken_at_the_last_moment(b, monkeypatch):
    part, there = b.tmp / ".x.part", b.tmp / "a.txt"
    part.write_text("theirs"), there.write_text("mine")
    real, asked = friend_beam._free, []
    monkeypatch.setattr(friend_beam, "_free", lambda folder, name: there if not asked and not asked.append(1) else real(folder, name))
    assert b.omar.beam._name_it(part, "a.txt").name == "a (2).txt" and there.read_text() == "mine" and not part.exists()


def test_windows_still_looking_at_it(b, monkeypatch):
    part, times = b.tmp / ".x.part", []
    part.write_text("theirs")
    rename = os.rename

    def busy(a, z):
        times.append(1)
        if len(times) < 3:
            raise PermissionError("in use")
        rename(a, z)
    monkeypatch.setattr(friend_beam, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(friend_beam.os, "rename", busy)
    b.omar.beam.sleep = lambda s: None
    assert b.omar.beam._name_it(part, "a.txt").read_text() == "theirs" and len(times) == 3
