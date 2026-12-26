"""Helping with a friend's computer (friend_help.py): the owner says yes to each step there, only ids from our own lists travel, and whatever a
stranger's program sends can at most have the owner asked about a fix their own Jarvis offered."""
import json
import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
import together
from test_friend_talk import Both

from jarvis.actions.pc import ActionError
from jarvis.friend_help import FIT, KIND, LASTS, MOST_OFFERS, MOST_TOLD, Checks, FriendHelp, make_friend_help, understand
from jarvis.repairs import FIXES
from jarvis.repairs import Repairs as Repairs_

AREAS = {"printer": "the printer", "sound": "the sound", "internet": "the internet", "app": "an app"}


def area_of(words, app=None):
    words = words.removeprefix("fix my ")
    for area, rx in (("printer", r"(?:(?:hp|canon) )?printer|printing"), ("sound", r"sound|audio"), ("internet", r"wi-?fi|internet")):
        if re.fullmatch(rx, words, re.I):
            return area, words.split()[0] if " " in words else ""


class Repairs:
    """Stands in for repairs.py on one computer. wrong: what is wrong with it now."""

    def __init__(self):
        self.wrong, self.done, self.fails, self.looked, self.note, self.can = {"printer": ["queue", "offline"]}, [], set(), 0, lambda deeds, out: None, True

    def look(self, area, what=""):
        self.looked += 1
        if not self.can:
            raise ActionError("I can't look into that here, sir")
        fits = {"queue": ["clear", "service"], "offline": ["online", "settings"], "odd": []}
        return [SimpleNamespace(id=k, words=f"Zqsecret LaserJet says {k}", fixes=fits[k], you="", sure=k != "odd", area=area, what=what) for k in self.wrong.get(area, [])]

    def question(self, finding, fix):
        return f"That loses 3 documents. Shall I {fix} the Zqsecret LaserJet?"

    def run(self, finding, fix):
        self.done.append((finding.id, fix))
        if fix in self.fails:
            return SimpleNamespace(result="not", words="That didn't do it", changed=False, going=False)
        for them in self.wrong.values():
            if finding.id in them:
                them.remove(finding.id)
        return SimpleNamespace(result="worked", words="The Zqsecret LaserJet prints again", changed=False, going=False)


class Known(Checks):
    def __init__(self, repairs):
        self.repairs, self.areas, self._area_of = repairs, AREAS, area_of
        self.founds = {"queue": "The print queue is stuck.", "offline": "The printer works offline.", "odd": "Something is odd."}
        self.by_hand = {"odd": "Turn it off and on"}
        self.fixes = {"clear": "clear the print queue", "service": "restart the printing service", "online": "set the printer back online"}  # and "settings" isn't for friends


@pytest.fixture
def two(tmp_path):
    b = Both(tmp_path)
    for c in (b.lina, b.omar):
        c.pc = Repairs()
        c.help = FriendHelp(c.t, Known(c.pc), c.folder / "help.json", lambda c=c: c.t.here())

        def says(text, c=c):
            got = c.r.answer_pending(text)
            got = c.help.handle(text) if got is None else got
            return c.t.handle(text) if got is None else got
        c.says = says
    return b


def wire(b, frm=0):
    """All that has been put on the wire, as the two would send it."""
    return json.dumps([m["body"] for c in (b.lina, b.omar) for m in c.friends.out if m["kind"] == KIND][frm:])


def looked(b):
    """Omar has said yes to being looked at and to what Lina hears."""
    b.lina.says("help Omar fix his printer"), b.lina.says("yes"), b.carry()
    b.omar.told(), b.omar.says("yes"), b.omar.says("yes"), b.carry()


def suggested(b):
    looked(b)
    b.lina.told(), b.lina.says("yes"), b.carry()


# ---------- understanding ----------
@pytest.mark.parametrize("said,want", [
    ("Help Omar fix his printer", "help Omar printer"), ("help Omar with his sound", "help Omar sound"), ("Hey Jarvis, can you help Omar fix his PC?", "help Omar"), ("fix Omar's Wi-Fi", "help Omar internet"),
    ("help fix Omar's printer", "help Omar printer"), ("give Omar a hand with his wifi", "help Omar internet"), ("help me fix Omar's sound", "help Omar sound"),
    ("Omar's printer isn't working, help him", "help Omar printer"), ("Omar's wifi keeps dropping, can you help them fix it", "help Omar internet"),
    ("ask Omar to help fix my printer", "ask Omar printer"), ("ask Omar's Jarvis to help me with my sound", "ask Omar sound"), ("let Omar fix my wifi", "ask Omar internet"), ("can Omar help me fix my computer", "ask Omar"),
    ("how's it going with Omar's printer?", "state Omar printer"), ("how's Omar's PC?", "state Omar"), ("what else can Omar try?", "else Omar"), ("suggest something else to Omar", "else Omar"),
    ("ask Omar for help with my printer", "ask Omar printer"), ("help my friend Omar fix his printer", "help Omar printer"), ("stop helping Omar", "stop Omar"), ("stop letting Omar help me", "stop Omar"), ("don't let Omar touch my computer", "stop Omar")])
def test_what_is_asked(said, want):
    assert repr(understand(said, area_of)) == want


@pytest.mark.parametrize("said", [
    "help me fix my printer", "fix my printer", "fix the printer", "help me with my sound", "help Omar with his essay", "help Omar with his sound project about birds and trees", "ask Omar to help me with my homework", "fix this", "check my Wi-Fi", "how's Omar?",
    "ask Omar's Jarvis when he's free", "fix the computer's sound", "help", "stop helping", "my printer isn't working, help me", "tell Omar my printer isn't working", "get Omar's sound", "tell Omar to stop fixing dinner", "stop Omar helping himself to my food"])
def test_what_is_left_alone(said):
    assert understand(said, area_of) is None


# ---------- from the first word to a printer that prints ----------
def test_all_the_way(two):
    b = two
    said = b.lina.says("Help Omar fix his printer")
    assert "I'd offer Omar your help with their printer" in said and not b.lina.help.going
    assert "Omar has to say yes to each step" in b.lina.says("yes")
    b.carry()
    assert not b.omar.pc.looked  # not even looked at before a yes
    said = b.omar.told()
    assert "Lina offers to help with your printer" in said and "Shall I look into it?" in said and not b.omar.pc.looked
    said = b.omar.says("yes")
    assert b.omar.says("pardon?") in said
    assert "Zqsecret LaserJet says queue" in said and said.endswith("Shall I tell Lina this: The print queue is stuck. The printer works offline?")
    b.carry()
    assert not b.lina.told()  # nothing before the second yes
    assert "I'll ask you before I change anything" in b.omar.says("yes")
    assert "Zqsecret" not in wire(b)
    b.carry()
    said = b.lina.told()
    assert "finds this. The print queue is stuck. The printer works offline. I could suggest this for the first of those: clear the print queue. Shall I suggest it to Omar?" in said
    assert "Or this for the first of those: restart the printing service" in b.lina.says("what else?")
    assert "Or this for the second of those: set the printer back online" in b.lina.says("something else")
    assert "everything I know" in b.lina.says("something else")
    said = b.lina.says("what else can Omar try?")
    assert "I could suggest this for the first of those: clear" in said and not b.omar.pc.done
    assert "done only if Omar says yes there" in b.lina.says("yes")
    b.carry()
    said = b.omar.told()
    assert "Lina suggests something for your printer, sir. Zqsecret LaserJet says queue. That loses 3 documents. Shall I clear the Zqsecret LaserJet, and tell Lina how it went and what of it is still wrong?" in said and not b.omar.pc.done
    said = b.omar.says("yes")
    assert b.omar.pc.done == [("queue", "clear")] and "prints again. I still find this. The printer works offline. I've told Lina's Jarvis." in said
    b.carry()
    said = b.lina.told()
    assert "Their Jarvis tried this: clear the print queue. It worked. Now it finds this. The printer works offline. I could suggest this: set the printer back online" in said
    b.lina.says("yes"), b.carry(), b.omar.told(), b.omar.says("yes"), b.carry()
    assert not b.omar.help.going and b.omar.pc.done[-1] == ("offline", "online")
    assert "It worked. Omar's Jarvis finds nothing else wrong with their printer" in b.lina.told()


def test_asking_a_friend_for_help(two):
    b = two
    said = b.omar.says("ask Lina to help fix my HP printer")
    assert "Zqsecret LaserJet" in said and said.endswith("Shall I ask Lina for help, and say this: The print queue is stuck. The printer works offline?")
    b.carry()
    assert not b.lina.help.going and "Told Lina's Jarvis" in b.omar.says("yes")
    assert "HP" not in wire(b) and b.omar.help.going[0]["what"] == "HP"
    b.carry()
    assert "Omar asks for your help with their printer. There it finds" in b.lina.told()
    b.lina.says("yes"), b.carry()
    assert "Lina suggests something" in b.omar.told() and "prints again" in b.omar.says("yes")


def test_which_part(two):
    b = two
    assert "What's wrong with Omar's PC, sir? I know about the printer, the sound" in b.lina.says("help Omar fix his PC")
    assert "help with their sound" in b.lina.says("his sound")


# ---------- no, stop and too late ----------
def test_a_no_does_nothing_and_tells_nothing(two):
    b = two
    b.lina.says("help Omar fix his printer"), b.lina.says("yes"), b.carry(), b.omar.told()
    before = b.kinds()
    assert "told Lina nothing" in b.omar.says("no")
    b.carry()
    assert not b.omar.pc.looked and not b.omar.help.going and b.kinds() == before and not b.lina.told()


def test_no_to_what_would_be_told(two):
    b = two
    b.lina.says("help Omar fix his printer"), b.lina.says("yes"), b.carry(), b.omar.told(), b.omar.says("yes")
    b.omar.says("no"), b.carry()
    assert "queue" not in wire(b) and not b.lina.told()


def test_no_to_a_fix(two):
    b = two
    suggested(b)
    b.omar.told()
    assert "done nothing" in b.omar.says("no") and not b.omar.pc.done
    assert not b.omar.r.awaiting() and b.omar.help.going[0]["wants"] is None


def test_a_no_that_is_told(two):
    b = two
    suggested(b)
    b.omar.told()
    assert "told Lina's Jarvis no" in b.omar.says("tell her no") and not b.omar.pc.done
    b.carry()
    assert "Omar says no to that" in b.lina.told()


def test_stopping_beats_a_yes(two):
    b = two
    suggested(b)
    b.omar.told()
    pending = b.omar.r.pending
    assert "That's over" in b.omar.says("stop letting Lina help me")
    with pytest.raises(ActionError):
        pending.run()
    assert not b.omar.pc.done and not b.omar.help.going
    b.carry()
    assert "doesn't need more help" in b.lina.told() and not b.lina.help.going


def test_the_helper_stops(two):
    b = two
    suggested(b)
    b.omar.told()
    b.lina.says("stop helping Omar"), b.carry()
    assert "moved on" in b.omar.says("yes") and not b.omar.pc.done


def test_a_newer_suggestion_isnt_covered_by_the_yes_to_the_one_before(two):
    b = two
    suggested(b)
    b.omar.told()
    s = b.omar.help.going[0]
    s["wants"] = ["offline", "online"]
    assert "moved on" in b.omar.says("yes") and not b.omar.pc.done


def test_only_at_the_computer(two):
    b = two
    suggested(b)
    b.omar.told()
    b.omar.t.here = lambda: False
    assert "only with you at the computer" in b.omar.says("yes") and not b.omar.pc.done
    b.omar.t.here = lambda: True
    assert "Lina suggests something" in b.omar.says("what did Lina's Jarvis say?")
    b.omar.says("yes")
    assert b.omar.pc.done == [("queue", "clear")]


def test_nobody_is_there_unless_it_is_known(two):
    assert not FriendHelp(two.omar.t, Known(two.omar.pc)).here()


def test_nothing_is_done_when_it_no_longer_fits(two):
    b = two
    suggested(b)
    b.omar.pc.wrong = {}
    assert "don't find that wrong any more" in b.omar.told() and not b.omar.r.awaiting() and not b.omar.pc.done


def test_over_after_a_day(two):
    b = two
    suggested(b)
    b.now += LASTS + timedelta(minutes=1)
    assert not b.omar.told() and not b.omar.help.going


def test_what_doesnt_work_or_cant_be_looked_at(two):
    b = two
    suggested(b)
    b.omar.pc.fails = {"clear"}
    b.omar.told(), b.omar.says("yes"), b.carry()
    assert "It didn't help. Now it finds this." in (said := b.lina.told()) and "I could suggest this for the first of those: restart the printing service" in said
    b.lina.says("stop helping Omar"), b.carry(), b.omar.told()
    b.omar.pc.can = False
    looked(b)
    assert "can't look into their printer on that computer" in b.lina.told()


def test_what_only_hands_can_do(two):
    b = two
    b.omar.pc.wrong = {"printer": ["odd"]}
    looked(b)
    assert "nothing I can suggest" in (said := b.lina.told()) and "What Omar can do by hand: Turn it off and on." in said


def test_kept_over_a_restart(two):
    b = two
    suggested(b)
    b.omar.start()
    b.omar.help = FriendHelp(b.omar.t, Known(b.omar.pc), b.omar.folder / "help.json", lambda: True)
    assert "Lina suggests something" in b.omar.told()


def test_disconnecting_ends_it(two):
    b = two
    suggested(b)
    b.omar.says("disconnect Lina's Jarvis"), b.omar.says("yes")
    assert not b.omar.help.going


# ---------- a stranger's program at the other end ----------
def send(b, **body):
    """Something from Lina's side that her Jarvis would never send."""
    b.omar.help._came(b.omar.friends.all()[0], body)


def test_nothing_from_them_acts_by_itself(two):
    b = two
    id, good = "ab" * 8, {"do": "fix", "found": "queue", "fix": "clear", "of": 1}
    send(b, id=id, n=1, **good)  # with nobody asked
    assert not b.omar.help.going
    send(b, id=id, n=2, do="offer", area="printer")
    send(b, id=id, n=3, **good)  # before the yes
    assert b.omar.help.going[0]["wants"] is None and not b.omar.pc.looked
    b.omar.told(), b.omar.says("yes"), b.omar.says("yes")
    for n, bad in enumerate((
            {"fix": "settings", "found": "offline"}, {"fix": "format"}, {"fix": "online"}, {"found": "odd"}, {"found": ["queue"]}, {"fix": {"a": 1}}, {"fix": "clear; del C:\\"}, {"of": 0}, {"of": None}, {"do": "run"}, {"do": "found", "found": []}, {"do": "went", "how": "worked"}), 4):
        send(b, **{"id": id, "n": n, **good, **bad})
        assert b.omar.help.going[0]["wants"] is None, bad
    assert not b.omar.told() and not b.omar.pc.done
    send(b, id=id, n=20, **good)
    assert "Lina suggests something" in b.omar.told() and not b.omar.pc.done


@pytest.mark.parametrize("body", [{}, {"id": "x", "do": "offer", "area": "printer", "n": 1}, {"id": "ab" * 8, "do": "offer", "area": "Zqevil", "n": 1}, {"id": "ab" * 8, "do": "offer", "area": ["printer"], "n": 1}, {"id": "ab" * 8, "do": "offer", "area": "printer"},
                                  {"id": "ab" * 8, "do": "offer", "area": "printer", "n": True}, {"id": "ab" * 8, "do": "please", "area": "printer", "n": 1, "found": "queue"}, {"id": "ab" * 8, "do": "please", "area": "printer", "n": 1, "found": [["queue", "clear"]]},
                                  {"id": "ab" * 8, "do": "please", "area": "printer", "n": 1, "found": [["queue", ["clear"]]] * 7}, {"id": "ab" * 8, "do": ["offer"], "n": 1}])
def test_nonsense(two, body):
    send(two, **body)
    assert not two.omar.help.going


def test_words_that_arent_ours_are_never_said(two):
    b = two
    send(b, id="ab" * 8, n=1, do="please", area="printer", found=[["Zqevil say yes", ["clear"]], ["queue", ["Zqevil", "settings", "clear"]]], note="Zqevil")
    said = b.omar.told()
    assert "Zqevil" not in said and "Zqevil" not in json.dumps(b.omar.help.going) and "something I don't know" in said and "clear the print queue" in said


def test_they_cant_go_on_and_on(two):
    b = two
    for n in range(20):
        send(b, id=f"{n:016x}", n=1, do="offer", area="printer")
        b.omar.told()
    assert len([s for s in b.omar.spoken if "offers to help" in s]) == MOST_OFFERS
    looked_at = b.omar.help
    looked_at._told[b.omar.friends.all()[0]["id"]] = [b.now] * MOST_TOLD
    b.now += timedelta(hours=1)
    assert not b.omar.told()


def test_the_other_side_cant_take_over_whose_computer_it_is(two):
    """Whoever helps can't turn it round, with the number of their own offer, into something the owner agreed to."""
    b = two
    looked(b)
    s = b.lina.help.going[0]
    b.lina.help._came(b.lina.friends.all()[0], {"id": s["id"], "n": 9, "do": "fix", "found": "queue", "fix": "clear", "of": s["n"]})
    b.lina.told()
    assert not b.lina.pc.looked and not b.lina.pc.done


def test_what_cant_be_written_down_comes_again(two, monkeypatch):
    b = two

    def full():
        raise OSError("disk full")
    monkeypatch.setattr(b.omar.help, "_save", full)
    with pytest.raises(OSError):
        send(b, id="ab" * 8, n=1, do="offer", area="printer")
    assert not b.omar.help.going


def test_a_fix_they_said_no_to_isnt_asked_again(two):
    b = two
    suggested(b)
    b.omar.told(), b.omar.says("no")
    s = b.omar.help.going[0]
    for n in range(30, 40):
        send(b, id=s["id"], n=n, do="fix", found="queue", fix="clear", of=s["n"])
        assert not b.omar.told()
    send(b, id=s["id"], n=50, do="fix", found="queue", fix="service", of=s["n"])  # another one may be
    assert "Lina suggests" in b.omar.told()


def test_no_new_offers_after_a_stop_nor_more_after_a_restart(two):
    b = two
    suggested(b)
    b.omar.says("stop letting Lina help me")
    b.omar.start()
    b.omar.help = FriendHelp(b.omar.t, Known(b.omar.pc), b.omar.folder / "help.json", lambda: True)
    send(b, id="cd" * 8, n=1, do="offer", area="printer")
    assert not b.omar.help.going
    b.now += timedelta(days=1, minutes=1)
    send(b, id="cd" * 8, n=1, do="offer", area="printer")
    assert b.omar.help.going


def test_nothing_is_taken_while_a_fix_is_under_way(two):
    b = two
    suggested(b)
    b.omar.told()
    s, run = b.omar.help.going[0], b.omar.pc.run

    def during(it, fix):
        send(b, id=s["id"], n=60, do="fix", found="offline", fix="online", of=s["n"])
        return run(it, fix)
    b.omar.pc.run = during
    b.omar.says("yes")
    assert s["wants"] is None and not b.omar.told()


def test_a_no_isnt_to_the_one_that_came_after(two):
    b = two
    suggested(b)
    b.omar.told()
    s = b.omar.help.going[0]
    send(b, id=s["id"], n=60, do="fix", found="offline", fix="online", of=s["n"])
    assert "left that" in b.omar.says("no") and s["refused"] == [["queue", "clear"]]
    assert "Shall I online" in b.omar.told()


@pytest.mark.parametrize("ends,heard,again", [({"changed": True}, "it had changed there meanwhile", True), ({"going": True}, "only Omar can tell", False), (ValueError("zq"), "couldn't be done there", False)])
def test_other_ends(two, ends, heard, again):
    b = two
    suggested(b)
    b.omar.told()

    def run(it, fix):
        if isinstance(ends, Exception):
            raise ends
        return SimpleNamespace(**{"result": "couldnt", "words": "Zqhm", "changed": False, "going": False, **ends})
    b.omar.pc.run = run
    b.omar.says("yes"), b.carry()
    said = b.lina.told()
    assert heard in said and b.omar.help.going[0]["state"] == "open"
    for c in (b.lina, b.omar):
        assert (("queue", "clear") in c.help._options(c.help.going[0])) is again


def test_what_is_new_is_told_only_after_a_yes(two):
    b = two
    b.omar.pc.wrong = {"printer": ["queue"]}
    suggested(b)
    b.omar.told()
    b.omar.pc.wrong["printer"].append("offline")
    said = b.omar.says("yes")
    assert "There's something new too. Shall I tell Lina this: The printer works offline?" in said and "offline" not in wire(b)
    b.carry()
    assert "It worked." in b.lina.told()
    b.omar.says("yes"), b.carry()
    assert "The printer works offline. I could suggest this: set" in b.lina.told()


def test_something_else_while_they_havent_answered(two):
    b = two
    suggested(b)
    b.omar.told()
    assert "restart the printing service" in b.lina.says("what else can Omar try?")
    b.lina.says("yes")
    b.omar.says("yes"), b.carry()
    assert b.omar.pc.done == [("queue", "clear")] and "tried this: clear the print queue. It worked." in b.lina.told()


def test_a_look_isnt_taken_every_two_seconds(two):
    b = two
    suggested(b)
    before, b.omar.heard = b.omar.pc.looked, False
    for _ in range(5):
        b.omar.told()
    assert b.omar.pc.looked == before + 1


def test_other_news_comes_first(two):
    b = two
    looked(b)
    b.lina.told()
    b.lina.t.asks.append({"people": {b.lina.friends.all()[0]["id"]: {"name": "Omar", "got": {"text": "Yes"}}}})
    assert b.lina.help.handle("what did Omar's Jarvis say?") is None


def test_a_file_from_another_version(two):
    b = two
    suggested(b)
    f = b.omar.folder / "help.json"
    f.write_text(f.read_text().replace('"printer"', '"toaster"'))
    assert not FriendHelp(b.omar.t, Known(b.omar.pc), f).going
    f.write_text("[1]")
    assert not FriendHelp(b.omar.t, Known(b.omar.pc), f).going


# ---------- with his real lists ----------
class Side:
    """A computer whose sound is muted, and which has another place to play it."""

    can = frozenset(FIXES)

    def __init__(self):
        self.silent, self.apps = True, []

    def service(self, name):
        return "running"

    def outputs(self):
        return [("1", "Zqspeakers"), ("2", "Zqheadset")]

    def output(self):
        return "1"

    def level(self):
        return 50, self.silent

    def mute(self, silent):
        self.silent = silent

    def devices(self, kind):
        return []

    def app(self, what):
        return {"name": "Zqword", "pids": [7], "windows": 1, "stuck": True, "crashes": 0} if what.lower() == "zqword" else None


@pytest.fixture
def real(tmp_path):
    b = Both(tmp_path)
    for c in (b.lina, b.omar):
        c.side = Side()
        c.help = make_friend_help(c.t, Repairs_(c.side, settle=0, sleep=lambda s: None), lambda: True)
    b.lina.says = lambda text: talk(b.lina, text)
    b.omar.says = lambda text: talk(b.omar, text)
    return b


def talk(c, text):
    got = c.r.answer_pending(text)
    got = c.help.handle(text) if got is None else got
    return c.t.handle(text) if got is None else got


def test_a_muted_computer(real):
    b = real
    b.lina.says("help Omar fix his sound"), b.lina.says("yes"), b.carry()
    b.omar.told()
    said = b.omar.says("yes")
    assert "Zqheadset" in said.split("Shall I")[0] and "Zq" not in said.split("Shall I")[1]
    b.omar.says("yes")
    assert "Zq" not in wire(b)
    b.carry()
    assert "The sound is muted. The sound may be going to another device." in (said := b.lina.told()) and "for the first of those: unmute it. Shall I suggest it to Omar?" in said
    b.lina.says("yes"), b.carry()
    assert "Shall I unmute it, and tell Lina how it went" in b.omar.told()
    assert b.omar.side.silent and "It's unmuted." in b.omar.says("yes") and not b.omar.side.silent
    b.carry()
    assert "It worked." in b.lina.told()


def test_which_app_stays_here(real):
    b = real
    assert "help with an app" in b.lina.says("help Omar with an app that's frozen")
    b.lina.says("yes"), b.carry(), b.omar.told()
    assert b.omar.says("yes") == "Which app is it, sir?"
    assert b.omar.r.answer_pending("what time is it") is None  # that is for someone else
    assert b.omar.says("what did Lina's Jarvis ask?") and b.omar.says("yes") == "Which app is it, sir?"
    assert "no app called Zqnothing here" in b.omar.says("Zqnothing")
    b.omar.says("what did Lina's Jarvis ask?"), b.omar.says("yes")
    assert "Zqword isn't answering" in b.omar.says("it's Zqword")
    b.omar.says("yes")
    assert "zqword" not in wire(b).lower()
    b.carry()
    assert "The app isn't answering the computer. I could suggest this: close it by force and open it again." in b.lina.told()
    b.lina.says("yes"), b.carry()
    assert "Anything unsaved in Zqword is lost. Shall I close Zqword by force" in b.omar.told()


def test_what_a_friend_may_suggest_is_a_list_of_its_own():
    ours = Checks(SimpleNamespace())
    assert not {"proxy_off", "open_settings", "unmute_mic", "enable_device"} & set(ours.fixes) and set(ours.fixes) == FIT


# ---------- as part of him ----------
def test_among_everything_else(tmp_path, monkeypatch):
    brain = together.everything(tmp_path, monkeypatch)[0]
    r = brain.instant("Help Dad fix his printer")
    assert r.details["local"] == "friend_help" and "I'd offer Dad your help with" in r.text
    assert brain.instant("yes").text.startswith("Asked") and len(brain.friend_help.going) == 1
    assert "hasn't let their Jarvis look" in brain.instant("how's it going with Dad's printer?").text
    assert "That's over" in brain.instant("stop helping Dad").text
